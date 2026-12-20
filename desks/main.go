// desks: the one service tempdesk writes. The slots board, the desk lifecycle (Firecracker clones of one
// warm snapshot), the session proxy and the per-user LLM keys. See desks/README.md.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"
	_ "time/tzdata"
)

const adminSock = "/run/desks/admin.sock"

func main() {
	log.SetFlags(log.LstdFlags | log.LUTC)
	if len(os.Args) > 1 && os.Args[1] != "serve" {
		os.Exit(cli(os.Args[1:]))
	}
	cfg := loadConfig()
	if cfg.Domain == "" || cfg.LLMModel == "" || cfg.GuestTag == "" {
		log.Fatal("DOMAIN, LLM_MODEL and GUEST_TAG must be set")
	}
	if err := os.MkdirAll(cfg.DataDir, 0o755); err != nil {
		log.Fatal(err)
	}
	// Reconcile: nothing of an earlier run survives. Kill orphan VMs, remove their jails and taps.
	if n := killStrays(&cfg); n > 0 {
		log.Printf("killed %d orphan jailer/firecracker processes", n)
	}
	if err := netSetup(); err != nil {
		log.Fatalf("network: %v", err)
	}
	log.Printf("network ready; taps left: %d", len(tapsLeft()))
	snap := newSnapshot(&cfg)
	m := newManager(&cfg, snap, newKeys(&cfg))
	go snap.Ensure()
	go m.idleLoop()
	go adminServer(m)
	go metricsServer(m)
	srv := newServer(&cfg, m, snap)
	if tz := os.Getenv("TZ"); tz != "" {
		if loc, err := time.LoadLocation(tz); err == nil {
			srv.loc = loc
		}
	}
	hs := &http.Server{Addr: cfg.Listen, Handler: srv.routes(), ReadHeaderTimeout: 10 * time.Second}
	go func() {
		ch := make(chan os.Signal, 1)
		signal.Notify(ch, syscall.SIGTERM, syscall.SIGINT)
		<-ch
		log.Print("shutting down: ending every desk")
		views, _ := m.View()
		for _, d := range views {
			if d != nil {
				_ = m.End(d.ID, User{Name: d.Owner}, false)
			}
		}
		killStrays(&cfg)
		_ = netCleanTaps()
		os.Exit(0)
	}()
	log.Printf("desks listening on %s: %d slots of %d MiB, guest %s", cfg.Listen, cfg.Slots, cfg.DeskMemMiB, cfg.GuestTag)
	log.Fatal(hs.ListenAndServe())
}

// adminServer answers "desks list" and "desks exec" on a unix socket inside the container (tests and
// debugging through kubectl exec; nothing outside the pod reaches it).
func adminServer(m *Manager) {
	_ = os.MkdirAll("/run/desks", 0o700)
	_ = os.Remove(adminSock)
	l, err := net.Listen("unix", adminSock)
	if err != nil {
		log.Printf("admin socket: %v", err)
		return
	}
	_ = os.Chmod(adminSock, 0o600)
	for {
		c, err := l.Accept()
		if err != nil {
			continue
		}
		go func(c net.Conn) {
			defer c.Close()
			var req struct{ Cmd, ID, Run string }
			if json.NewDecoder(c).Decode(&req) != nil {
				return
			}
			switch req.Cmd {
			case "list":
				views, idle := m.View()
				fmt.Fprintf(c, "idle_minutes=%d snapshot=%s mem_available_mib=%d disk_free_mib=%d taps=%s\n", idle, func() string { s, e := m.snap.Status(); return s + " " + e }(), memAvailableMiB(), diskFreeMiB(m.cfg.DataDir), strings.Join(tapsLeft(), ","))
				for _, d := range views {
					if d != nil {
						rss, swap := 0, 0
						if vm := m.VMByID(d.ID); vm != nil {
							rss, swap = vm.RSSMiB(), vm.SwapUsedMiB()
						}
						fmt.Fprintf(c, "slot=%d id=%s owner=%s kind=%s state=%s clients=%d rss_mib=%d swap_disk_mib=%d started=%s\n", d.Slot+1, d.ID, d.Owner, d.Kind, d.State, d.Clients, rss, swap, d.Started.Format(time.RFC3339))
					}
				}
			case "exec":
				vm := m.VMByID(req.ID)
				if req.ID == "base" {
					vm = m.snap.BuilderVM()
				}
				if vm == nil {
					fmt.Fprintln(c, "no such desk")
					return
				}
				out, err := vm.Run(req.Run, 120*time.Second)
				fmt.Fprint(c, out)
				if err != nil {
					fmt.Fprintln(c, "error:", err)
				}
			}
		}(c)
	}
}

func cli(args []string) int {
	req := map[string]string{"cmd": args[0]}
	switch {
	case args[0] == "list":
	case args[0] == "exec" && len(args) >= 3:
		req["id"], req["run"] = args[1], strings.Join(args[2:], " ")
	default:
		fmt.Fprintln(os.Stderr, "usage: desks [serve] | desks list | desks exec <desk-id> <shell command>")
		return 2
	}
	c, err := net.Dial("unix", adminSock)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	defer c.Close()
	json.NewEncoder(c).Encode(req)
	sc := bufio.NewScanner(c)
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	for sc.Scan() {
		fmt.Println(sc.Text())
	}
	return 0
}
