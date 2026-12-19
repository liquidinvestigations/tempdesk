package main

import (
	"crypto/subtle"
	"embed"
	"encoding/json"
	"errors"
	"fmt"
	"html/template"
	"io/fs"
	"log"
	"math"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

//go:embed web/templates/*.html web/icons/*.svg
var webFS embed.FS

//go:embed web/static
var staticFS embed.FS

type Server struct {
	cfg   *Config
	m     *Manager
	snap  *Snapshot
	tmpl  *template.Template
	icons map[string]template.HTML
	loc   *time.Location

	secretMu sync.Mutex
	secret   []byte
	secretAt time.Time
}

func newServer(cfg *Config, m *Manager, snap *Snapshot) *Server {
	s := &Server{cfg: cfg, m: m, snap: snap, icons: map[string]template.HTML{}, loc: time.Local}
	ents, _ := fs.ReadDir(webFS, "web/icons")
	for _, e := range ents {
		b, _ := webFS.ReadFile("web/icons/" + e.Name())
		s.icons[strings.TrimSuffix(e.Name(), ".svg")] = template.HTML(b)
	}
	s.tmpl = template.Must(template.New("").Funcs(template.FuncMap{
		"icon": func(n string) template.HTML { return s.icons[n] },
		"initial": func(n string) string {
			r, _ := utf8.DecodeRuneInString(n)
			if r == utf8.RuneError {
				return "?"
			}
			return string(unicode.ToUpper(r))
		},
		"kindIcon": func(k Kind) string {
			if k == KindPrivate {
				return "path"
			}
			return "globe"
		},
	}).ParseFS(webFS, "web/templates/*.html"))
	return s
}

func (s *Server) routes() http.Handler {
	mux := http.NewServeMux()
	static, _ := fs.Sub(staticFS, "web/static")
	fileServer := http.StripPrefix("/static/", http.FileServer(http.FS(static)))
	mux.Handle("GET /static/", cacheFor(fileServer, 24*time.Hour))
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("ok\n")) })
	mux.HandleFunc("GET /{$}", s.user(s.board))
	mux.HandleFunc("GET /fragment/board", s.user(s.board))
	mux.HandleFunc("GET /events", s.user(s.events))
	mux.HandleFunc("POST /api/desks", s.user(s.action(s.start)))
	mux.HandleFunc("POST /api/desks/{id}/end", s.user(s.action(s.end)))
	mux.HandleFunc("GET /api/desks/{id}", s.user(s.status))
	mux.HandleFunc("GET /settings", s.user(s.settings))
	mux.HandleFunc("POST /settings", s.user(s.saveSettings))
	mux.HandleFunc("POST /signout", s.user(s.signout))
	mux.HandleFunc("GET /d/{id}/{$}", s.user(s.session))
	mux.HandleFunc("GET /d/{id}/vnc/{rest...}", s.user(s.vnc))
	return securityHeaders(s.proxyGate(mux))
}

// proxyGate admits only requests that came through Envoy: Envoy sets X-Tempdesk-Proxy-Secret (the Secret
// desks/desks-proxy-secret) and strips any client copy. Without it no identity header is trusted, because
// pods can reach desks:8080 directly. Only the health probe is exempt. No secret file: nothing passes.
func (s *Server) proxyGate(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/healthz" {
			h.ServeHTTP(w, r)
			return
		}
		want := s.proxySecret()
		got := r.Header.Get("X-Tempdesk-Proxy-Secret")
		if len(want) == 0 || subtle.ConstantTimeCompare([]byte(got), want) != 1 {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		r.Header.Del("X-Tempdesk-Proxy-Secret")
		h.ServeHTTP(w, r)
	})
}

// proxySecret reads the mounted Secret, again at most every 30 s (a rotated Secret is picked up).
func (s *Server) proxySecret() []byte {
	s.secretMu.Lock()
	defer s.secretMu.Unlock()
	if time.Since(s.secretAt) > 30*time.Second {
		b, err := os.ReadFile(s.cfg.ProxySecretFile)
		if err != nil {
			log.Printf("proxy secret: %v", err)
			b = nil
		}
		s.secret, s.secretAt = []byte(strings.TrimSpace(string(b))), time.Now()
	}
	return s.secret
}

func cacheFor(h http.Handler, d time.Duration) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", fmt.Sprintf("public, max-age=%d", int(d.Seconds())))
		h.ServeHTTP(w, r)
	})
}

func securityHeaders(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "same-origin")
		w.Header().Set("X-Frame-Options", "SAMEORIGIN")
		h.ServeHTTP(w, r)
	})
}

// user reads the identity that Envoy put in the headers after the OIDC login. Without it there is no
// access at all.
func (s *Server) user(h func(http.ResponseWriter, *http.Request, User)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		u := parseUser(r.Header.Get("X-Tempdesk-User"), r.Header.Get("X-Tempdesk-Name"), r.Header.Get("X-Tempdesk-Groups"), s.cfg.AdminGroup)
		if u.Name == "" {
			http.Error(w, "Sign in through tempdesk first.", http.StatusUnauthorized)
			return
		}
		h(w, r, u)
	}
}

// action guards the JSON actions against cross-site requests: a custom header can't be sent cross-origin
// without a CORS preflight, which desks never allows.
func (s *Server) action(h func(http.ResponseWriter, *http.Request, User)) func(http.ResponseWriter, *http.Request, User) {
	return func(w http.ResponseWriter, r *http.Request, u User) {
		if r.Header.Get("X-Tempdesk-Action") != "1" || !sameOrigin(r) {
			jsonError(w, http.StatusForbidden, "forbidden")
			return
		}
		h(w, r, u)
	}
}

func sameOrigin(r *http.Request) bool {
	if sfs := r.Header.Get("Sec-Fetch-Site"); sfs != "" && sfs != "same-origin" && sfs != "none" {
		return false
	}
	if o := r.Header.Get("Origin"); o != "" {
		ou, err := url.Parse(o)
		if err != nil || ou.Host != r.Host {
			return false
		}
	}
	return true
}

func jsonError(w http.ResponseWriter, code int, msg string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(map[string]string{"error": msg})
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	json.NewEncoder(w).Encode(v)
}

// ---- views ----

type page struct {
	Title   string
	Nav     string
	User    User
	AppsURL string
	Board   *boardView
	Idle    int
	Slots   int
	PerUser int
	Limits  [3]string
	Saved   bool
	Error   string
	Desk    *Desk
	IdleMin int
	VNCURL  string
	Msg     *message
}

type message struct{ Icon, Title, Body string }

type fact struct{ Text, Class string }

type slotView struct {
	Num, Index int
	Desk       *Desk
	Mine       bool
	Busy       bool
	Ending     bool
	Holder     string
	Facts      []fact
}

type barView struct {
	Label, Value, Limit, Class string
	Pct                        int
}

type usageView struct {
	OK      bool
	Bars    []barView
	Waiting string
}

type boardView struct {
	Slots     []slotView
	Cols      int
	Admin     bool
	AllUsed   bool
	AtLimit   bool
	LimitMsg  string
	Preparing bool
	Error     string
	Flash     string
	Usage     usageView
}

func (s *Server) page(u User, title, nav string) page {
	return page{Title: title, Nav: nav, User: u, AppsURL: "https://auth." + s.cfg.Domain + "/if/user/"}
}

func ago(d time.Duration) string {
	m := int(d.Minutes())
	switch {
	case m < 1:
		return "just now"
	case m < 60:
		return fmt.Sprintf("%d min ago", m)
	case m%60 == 0:
		return fmt.Sprintf("%d h ago", m/60)
	default:
		return fmt.Sprintf("%d h %d min ago", m/60, m%60)
	}
}

func (s *Server) boardView(u User, flash string) *boardView {
	slots, idle := s.m.View()
	now := time.Now()
	b := &boardView{Cols: min(len(slots), 3), Admin: u.Admin, Flash: flash, AllUsed: true}
	st, serr := s.snap.Status()
	b.Preparing = st != "ready"
	if st == "failed" {
		b.Error = "The desks are not ready: " + serr
	}
	owned := 0
	for i, d := range slots {
		v := slotView{Num: i + 1, Index: i, Desk: d}
		if d == nil {
			b.AllUsed = false
		} else {
			v.Mine = d.Owner == u.Name
			if v.Mine && d.State != StateEnding {
				owned++
			}
			v.Holder = d.OwnerName
			if v.Mine {
				v.Holder = "You"
			}
			switch d.State {
			case StateStarting:
				v.Busy = true
				v.Facts = []fact{{"Starting", "status-dot status-dot--busy"}}
			case StateEnding:
				v.Busy, v.Ending = true, true
				v.Facts = []fact{{"Ending", "status-dot status-dot--busy"}}
			default:
				v.Facts = []fact{{"Started " + ago(now.Sub(d.Started)), ""}}
				if v.Mine || u.Admin {
					if idl := idleFor(d, now); idl >= time.Minute {
						v.Facts = append(v.Facts, fact{fmt.Sprintf("Idle %d min", int(idl.Minutes())), "slot-fact--idle"})
					} else if v.Mine {
						v.Facts = append(v.Facts, fact{fmt.Sprintf("Ends after %d min idle", idle), ""})
					}
				}
			}
		}
		b.Slots = append(b.Slots, v)
	}
	if owned >= s.cfg.PerUser {
		b.AtLimit = true
		b.LimitMsg = UserLimitError{s.cfg.PerUser}.Error()
	}
	b.Usage = s.usageView(u)
	return b
}

func (s *Server) usageView(u User) usageView {
	us := userUsage(s.cfg, u.Name)
	v := usageView{OK: us.OK}
	full := false
	for i := range 3 {
		pct := 0
		if us.Limits[i] > 0 {
			pct = int(math.Round(100 * us.Values[i] / us.Limits[i]))
		}
		pct = max(0, min(pct, 100))
		bar := barView{Label: us.Labels[i], Value: fmtM(us.Values[i]), Limit: fmtM(us.Limits[i]), Pct: pct}
		switch {
		case us.Values[i] >= us.Limits[i]:
			bar.Class, full = " bar--full", true
		case pct >= 80:
			bar.Class = " bar--near"
		}
		v.Bars = append(v.Bars, bar)
	}
	if full {
		// The gateway's limits count per clock hour: requests pass again at the next full hour.
		v.Waiting = time.Now().In(s.loc).Truncate(time.Hour).Add(time.Hour).Format("15:04")
	}
	return v
}

func (s *Server) render(w http.ResponseWriter, name string, p page) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	if err := s.tmpl.ExecuteTemplate(w, name, p); err != nil {
		log.Printf("render %s: %v", name, err)
	}
}

func (s *Server) board(w http.ResponseWriter, r *http.Request, u User) {
	p := s.page(u, "Desks", "desks")
	flash := r.URL.Query().Get("flash")
	if len(flash) > 200 {
		flash = flash[:200]
	}
	p.Board = s.boardView(u, flash)
	s.render(w, "board", p)
}

// events tells the board that something changed (Server-Sent Events); the page then fetches the board.
func (s *Server) events(w http.ResponseWriter, r *http.Request, u User) {
	fl, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "streaming unsupported", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Accel-Buffering", "no")
	c := s.m.subscribe()
	defer s.m.unsubscribe(c)
	fmt.Fprint(w, "retry: 3000\n\n")
	fl.Flush()
	keep := time.NewTicker(25 * time.Second)
	defer keep.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case <-c:
			fmt.Fprint(w, "data: changed\n\n")
		case <-keep.C:
			fmt.Fprint(w, ": keep-alive\n\n")
		}
		fl.Flush()
	}
}

func (s *Server) start(w http.ResponseWriter, r *http.Request, u User) {
	var req struct {
		Kind string `json:"kind"`
		Slot int    `json:"slot"`
	}
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096)).Decode(&req); err != nil {
		jsonError(w, http.StatusBadRequest, "bad request")
		return
	}
	d, err := s.m.Start(u, Kind(req.Kind), req.Slot)
	if err != nil {
		var le UserLimitError
		code := http.StatusConflict
		if !errors.Is(err, ErrAllInUse) && !errors.As(err, &le) && !errors.Is(err, ErrNotReady) && !errors.Is(err, ErrNoMemory) && !errors.Is(err, ErrNoDisk) {
			code = http.StatusBadRequest
		}
		jsonError(w, code, err.Error())
		return
	}
	log.Printf("desk %s: started by %s (%s) in slot %d", d.ID, u.Name, d.Kind, d.Slot+1)
	writeJSON(w, map[string]string{"id": d.ID})
}

func (s *Server) end(w http.ResponseWriter, r *http.Request, u User) {
	switch err := s.m.End(r.PathValue("id"), u, false); {
	case errors.Is(err, ErrNotFound):
		jsonError(w, http.StatusNotFound, "This desk has already ended.")
	case errors.Is(err, ErrForbidden):
		jsonError(w, http.StatusForbidden, "Only its owner or an admin can end this desk.")
	case err != nil:
		jsonError(w, http.StatusInternalServerError, err.Error())
	default:
		writeJSON(w, map[string]bool{"ok": true})
	}
}

// signout is the app's "Sign out": it ends every desk of the person at once, then sends the browser to
// Envoy's OIDC logout path, which ends the authentik session (docs/architecture.md, "Logout"). A form POST from
// our own pages only: browsers send Origin / Sec-Fetch-Site with it, so another site can't end someone's desks.
func (s *Server) signout(w http.ResponseWriter, r *http.Request, u User) {
	if !sameOrigin(r) || (r.Header.Get("Origin") == "" && r.Header.Get("Sec-Fetch-Site") == "") {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	n := s.m.EndAllOf(u)
	log.Printf("%s signed out: %d desk(s) ended", u.Name, n)
	w.Header().Set("Cache-Control", "no-store")
	http.Redirect(w, r, "/logout", http.StatusSeeOther)
}

// status is what the session page polls: connected clients and the idle countdown.
func (s *Server) status(w http.ResponseWriter, r *http.Request, u User) {
	id := r.PathValue("id")
	d, ok := s.m.Get(id)
	if !ok {
		if e, ok := s.m.EndedInfo(id); ok && e.Owner == u.Name {
			writeJSON(w, map[string]any{"ended": true, "reason": e.Reason})
			return
		}
		jsonError(w, http.StatusNotFound, "not found")
		return
	}
	if !canOpen(d, u) {
		jsonError(w, http.StatusForbidden, "forbidden")
		return
	}
	idle := s.m.IdleMinutes()
	writeJSON(w, map[string]any{"state": d.State, "clients": d.Clients, "idle_minutes": idle,
		"ends_in_seconds": int(endsIn(d, time.Now(), idle).Seconds())})
}

func (s *Server) settings(w http.ResponseWriter, r *http.Request, u User) {
	if !u.Admin {
		http.NotFound(w, r)
		return
	}
	p := s.page(u, "Settings", "settings")
	p.Idle, p.Slots, p.PerUser = s.m.IdleMinutes(), s.cfg.Slots, s.cfg.PerUser
	p.Limits = [3]string{fmtM(s.cfg.Limits[0]), fmtM(s.cfg.Limits[1]), fmtM(s.cfg.Limits[2])}
	p.Saved = r.URL.Query().Get("saved") == "1"
	p.Error = r.URL.Query().Get("error")
	if len(p.Error) > 200 {
		p.Error = ""
	}
	s.render(w, "settings", p)
}

func (s *Server) saveSettings(w http.ResponseWriter, r *http.Request, u User) {
	if !u.Admin || !sameOrigin(r) || r.Header.Get("Origin") == "" && r.Header.Get("Sec-Fetch-Site") == "" {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	n, err := strconv.Atoi(strings.TrimSpace(r.FormValue("idle")))
	if err == nil {
		err = s.m.SetIdle(n)
	} else {
		err = fmt.Errorf("Idle time must be a number of minutes.")
	}
	if err != nil {
		http.Redirect(w, r, "/settings?error="+url.QueryEscape(err.Error()), http.StatusSeeOther)
		return
	}
	log.Printf("idle time set to %d min by %s", n, u.Name)
	http.Redirect(w, r, "/settings?saved=1", http.StatusSeeOther)
}

// session is the desk page (2.1) for its owner, or the ended page (2.3) once it is gone.
func (s *Server) session(w http.ResponseWriter, r *http.Request, u User) {
	id := r.PathValue("id")
	d, ok := s.m.Get(id)
	if !ok {
		p := s.page(u, "Desk ended", "desks")
		p.Msg = &message{"check", "This desk has ended", "Its files and browser history are deleted."}
		if e, ok := s.m.EndedInfo(id); ok && e.Owner == u.Name {
			p.Msg = endedMessage(e)
		}
		w.WriteHeader(http.StatusOK)
		s.render(w, "message", p)
		return
	}
	if !canOpen(d, u) {
		p := s.page(u, "Desk", "desks")
		p.Msg = &message{"warning", "This desk belongs to someone else", "Only its owner can open it."}
		w.WriteHeader(http.StatusForbidden)
		s.render(w, "message", p)
		return
	}
	if d.State != StateRunning {
		http.Redirect(w, r, "/", http.StatusSeeOther)
		return
	}
	p := s.page(u, d.Kind.Label()+" · tempdesk", "desks")
	p.Desk, p.IdleMin = d, s.m.IdleMinutes()
	p.VNCURL = fmt.Sprintf("/d/%s/vnc/index.html?autoconnect=1&reconnect=1&resize=remote&path=%s", id,
		url.QueryEscape(fmt.Sprintf("d/%s/vnc/websockify", id)))
	s.render(w, "session", p)
}

func endedMessage(e Ended) *message {
	k := e.Kind.Lower()
	switch e.Reason {
	case "idle":
		return &message{"moon", fmt.Sprintf("Your %s ended after %d min idle", k, e.Idle), "No tab was connected. Its files and browser history are deleted."}
	case "admin":
		return &message{"user-minus", fmt.Sprintf("%s ended your %s", e.By, k), "Its files and browser history are deleted."}
	case "failed":
		return &message{"warning", fmt.Sprintf("Your %s could not start", k), "Nothing was kept. Start another one from the desks page."}
	case "signout":
		return &message{"check", fmt.Sprintf("Your %s ended when you signed out", k), "Its files and browser history are deleted."}
	default:
		return &message{"check", fmt.Sprintf("Your %s has ended", k), "Its files and browser history are deleted."}
	}
}

// vnc serves the KasmVNC web client from desks itself and proxies only its WebSocket to the guest, so no
// page or script from inside a desk ever runs on this origin. Owner only; admins don't see other screens.
func (s *Server) vnc(w http.ResponseWriter, r *http.Request, u User) {
	id := r.PathValue("id")
	d, ok := s.m.Get(id)
	if !ok || !canOpen(d, u) || d.State != StateRunning {
		http.NotFound(w, r)
		return
	}
	rest := r.PathValue("rest")
	if rest == "websockify" {
		if !strings.EqualFold(r.Header.Get("Upgrade"), "websocket") || !sameOrigin(r) {
			http.Error(w, "websocket only", http.StatusBadRequest)
			return
		}
		s.proxyWS(w, r, d)
		return
	}
	clean := path.Clean("/" + rest)
	if rest == "" {
		clean = "/index.html"
	}
	f := filepath.Join(s.cfg.KasmWWW, filepath.FromSlash(clean))
	if st, err := os.Stat(f); err != nil || st.IsDir() {
		http.NotFound(w, r)
		return
	}
	if strings.HasPrefix(clean, "/assets/") {
		w.Header().Set("Cache-Control", "public, max-age=86400")
	}
	http.ServeFile(w, r, f)
}

func (s *Server) proxyWS(w http.ResponseWriter, r *http.Request, d *Desk) {
	_, ip := deskNet(d.Slot)
	target := &url.URL{Scheme: "http", Host: ip + ":6901"}
	rp := &httputil.ReverseProxy{
		Rewrite: func(pr *httputil.ProxyRequest) {
			pr.SetURL(target)
			pr.Out.URL.Path = "/websockify"
			pr.Out.URL.RawQuery = ""
			pr.Out.Host = ip + ":6901"
			// Nothing of the user's session goes into the desk.
			for _, h := range []string{"Cookie", "Authorization", "X-Tempdesk-User", "X-Tempdesk-Name", "X-Tempdesk-Groups", "Origin"} {
				pr.Out.Header.Del(h)
			}
			pr.Out.Header.Set("Origin", "http://"+ip+":6901")
		},
		ModifyResponse: func(resp *http.Response) error {
			resp.Header.Del("Set-Cookie")
			return nil
		},
		ErrorLog: log.New(os.Stderr, "proxy: ", 0),
	}
	s.m.Clients(d.ID, +1)
	defer s.m.Clients(d.ID, -1)
	rp.ServeHTTP(w, r)
}
