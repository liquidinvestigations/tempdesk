package main

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestProxyGate(t *testing.T) {
	dir := t.TempDir()
	f := filepath.Join(dir, "secret")
	os.WriteFile(f, []byte("s3cret\n"), 0o600)
	s := &Server{cfg: &Config{ProxySecretFile: f}}
	var seen http.Header
	h := s.proxyGate(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { seen = r.Header; w.WriteHeader(200) }))
	try := func(path, secret string) int {
		r := httptest.NewRequest("GET", path, nil)
		r.Header.Set("X-Tempdesk-User", "ioana")
		r.Header.Set("X-Tempdesk-Groups", "tempdesk-admins")
		if secret != "" {
			r.Header.Set("X-Tempdesk-Proxy-Secret", secret)
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		return w.Code
	}
	if c := try("/", ""); c != 403 {
		t.Fatalf("no secret: %d", c)
	}
	if c := try("/", "wrong"); c != 403 {
		t.Fatalf("wrong secret: %d", c)
	}
	if c := try("/api/desks/x", "s3cre"); c != 403 {
		t.Fatalf("prefix of the secret: %d", c)
	}
	if c := try("/", "s3cret"); c != 200 || seen.Get("X-Tempdesk-Proxy-Secret") != "" {
		t.Fatalf("right secret: %d, header passed on: %q", c, seen.Get("X-Tempdesk-Proxy-Secret"))
	}
	if c := try("/healthz", ""); c != 200 {
		t.Fatalf("health probe: %d", c)
	}
	// no secret file: nothing passes
	s2 := &Server{cfg: &Config{ProxySecretFile: filepath.Join(dir, "missing")}}
	h2 := s2.proxyGate(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(200) }))
	r := httptest.NewRequest("GET", "/", nil)
	r.Header.Set("X-Tempdesk-Proxy-Secret", "")
	w := httptest.NewRecorder()
	h2.ServeHTTP(w, r)
	if w.Code != 403 {
		t.Fatalf("missing secret file must refuse: %d", w.Code)
	}
}

func TestSignout(t *testing.T) {
	m := newManager(&Config{Slots: 3, DataDir: t.TempDir(), IdleDefault: 15}, nil, nil)
	// Starting desks: EndAllOf marks them and launch() would tear them down (no VM in this test).
	for i, owner := range []string{"tom", "ioana", "tom"} {
		d := &Desk{ID: fmt.Sprintf("d%d", i), Slot: i, Owner: owner, Kind: KindNormal, State: StateStarting}
		m.slots[i], m.byID[d.ID] = d, d
	}
	s := &Server{cfg: &Config{}, m: m}
	h := s.user(s.signout)
	post := func(headers map[string]string) *httptest.ResponseRecorder {
		r := httptest.NewRequest("POST", "https://desks.example/signout", nil)
		r.Header.Set("X-Tempdesk-User", "tom")
		for k, v := range headers {
			r.Header.Set(k, v)
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		return w
	}
	if w := post(map[string]string{"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}); w.Code != 403 {
		t.Fatalf("cross-site sign-out: %d", w.Code)
	}
	if w := post(nil); w.Code != 403 {
		t.Fatalf("sign-out without Origin or Sec-Fetch-Site: %d", w.Code)
	}
	if len(m.byID) != 3 {
		t.Fatalf("refused sign-outs ended desks: %d left", len(m.byID))
	}
	w := post(map[string]string{"Origin": "https://desks.example", "Sec-Fetch-Site": "same-origin"})
	if w.Code != 303 || w.Header().Get("Location") != "/logout" {
		t.Fatalf("sign-out: %d %q", w.Code, w.Header().Get("Location"))
	}
	if _, ok := m.byID["d1"]; !ok || len(m.byID) != 1 {
		t.Fatalf("only tom's desks must end: %v", m.byID)
	}
	for _, id := range []string{"d0", "d2"} {
		if e, ok := m.EndedInfo(id); !ok || e.Reason != "signout" {
			t.Fatalf("%s: %+v %v", id, e, ok)
		}
	}
}
