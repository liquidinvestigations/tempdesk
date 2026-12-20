package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Manager holds the slots. State is the running Firecracker processes plus settings.json (the idle time).
// There is no database: desks end when desks restarts.
type Manager struct {
	cfg   *Config
	snap  *Snapshot
	keys  *Keys
	mu    sync.Mutex
	slots []*Desk
	byID  map[string]*Desk
	ended map[string]Ended
	idle  int // minutes, admin setting

	subMu sync.Mutex
	subs  map[chan struct{}]bool

	stats deskStats // counters for /metrics (metrics.go)
}

var ErrNotReady = errors.New("The desks are being prepared. Try again in a few minutes.")
var ErrNoDisk = errors.New("The machine has no disk space free for another desk's swap right now. Try again when a desk ends.")
var ErrNoMemory = errors.New("The machine has no memory free for another desk right now. Try again when a desk ends.")

func newManager(cfg *Config, snap *Snapshot, keys *Keys) *Manager {
	m := &Manager{cfg: cfg, snap: snap, keys: keys, slots: make([]*Desk, cfg.Slots), byID: map[string]*Desk{},
		ended: map[string]Ended{}, idle: cfg.IdleDefault, subs: map[chan struct{}]bool{}}
	m.loadSettings()
	return m
}

type settings struct {
	IdleMinutes int `json:"idle_minutes"`
}

func (m *Manager) settingsPath() string { return filepath.Join(m.cfg.DataDir, "settings.json") }

func (m *Manager) loadSettings() {
	b, err := os.ReadFile(m.settingsPath())
	if err != nil {
		return
	}
	var s settings
	if json.Unmarshal(b, &s) == nil && s.IdleMinutes >= 1 && s.IdleMinutes <= 1440 {
		m.idle = s.IdleMinutes
	}
}

func (m *Manager) IdleMinutes() int {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.idle
}

func (m *Manager) SetIdle(min int) error {
	if min < 1 || min > 1440 {
		return fmt.Errorf("Idle time must be between 1 and 1440 minutes.")
	}
	m.mu.Lock()
	m.idle = min
	m.mu.Unlock()
	b, _ := json.Marshal(settings{IdleMinutes: min})
	tmp := m.settingsPath() + ".new"
	if err := os.WriteFile(tmp, b, 0o644); err != nil {
		return err
	}
	m.notify()
	return os.Rename(tmp, m.settingsPath())
}

// ---- change notifications for the live board (SSE) ----

func (m *Manager) subscribe() chan struct{} {
	c := make(chan struct{}, 1)
	m.subMu.Lock()
	m.subs[c] = true
	m.subMu.Unlock()
	return c
}

func (m *Manager) unsubscribe(c chan struct{}) {
	m.subMu.Lock()
	delete(m.subs, c)
	m.subMu.Unlock()
}

func (m *Manager) notify() {
	m.subMu.Lock()
	for c := range m.subs {
		select {
		case c <- struct{}{}:
		default:
		}
	}
	m.subMu.Unlock()
}

// ---- views ----

// View is a copy of the slots for rendering, taken under the lock.
func (m *Manager) View() ([]*Desk, int) {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := make([]*Desk, len(m.slots))
	for i, d := range m.slots {
		if d != nil {
			c := *d
			c.vm = nil
			out[i] = &c
		}
	}
	return out, m.idle
}

func (m *Manager) Get(id string) (*Desk, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	d, ok := m.byID[id]
	if !ok {
		return nil, false
	}
	c := *d
	c.vm = nil
	return &c, true
}

func (m *Manager) EndedInfo(id string) (Ended, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	e, ok := m.ended[id]
	return e, ok
}

// ---- lifecycle ----

func newID() string {
	b := make([]byte, 5)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

// Start admits a desk for u into the wanted slot and restores it in the background.
func (m *Manager) Start(u User, kind Kind, want int) (_ *Desk, err error) {
	defer func() { m.stats.admission(kind, err) }()
	if kind != KindNormal && kind != KindPrivate {
		return nil, fmt.Errorf("unknown kind")
	}
	if st, _ := m.snap.Status(); st != "ready" {
		return nil, ErrNotReady
	}
	if !secretKeyRe.MatchString(u.Name) {
		return nil, fmt.Errorf("Your username can't be used for a desk.")
	}
	m.mu.Lock()
	slot, err := pickSlot(m.slots, u.Name, m.cfg.PerUser, want)
	if err != nil {
		m.mu.Unlock()
		return nil, err
	}
	var res []int
	for _, d := range m.slots {
		if d != nil {
			r := m.cfg.DeskMemMiB // a desk that is starting counts as its full cap until it runs
			if d.vm != nil && d.State == StateRunning {
				r = d.vm.RSSMiB()
			}
			res = append(res, r)
		}
	}
	if !memoryFits(memAvailableMiB(), res, m.cfg.DeskMemMiB, m.cfg.ReserveMiB) {
		m.mu.Unlock()
		return nil, ErrNoMemory
	}
	// Each desk's swap is preallocated at its start (fallocate on SwapDir, README "Swap"), so it is really
	// backed. A desk that is still starting counts with the part of its file not allocated yet.
	if m.cfg.SwapMiB > 0 {
		pending := 0
		for _, d := range m.slots {
			if d != nil && d.vm == nil {
				pending += max(0, m.cfg.SwapMiB-fileAllocMiB(filepath.Join(m.cfg.SwapDir, d.ID+".img")))
			}
		}
		if !swapFits(diskFreeMiB(m.cfg.SwapDir), pending, m.cfg.SwapMiB, m.cfg.DiskReserveMiB) {
			m.mu.Unlock()
			return nil, ErrNoDisk
		}
	}
	d := &Desk{ID: newID(), Slot: slot, Owner: u.Name, OwnerName: u.Display, Kind: kind, Started: time.Now(), State: StateStarting}
	m.slots[slot] = d
	m.byID[d.ID] = d
	m.mu.Unlock()
	m.notify()
	go m.launch(d)
	return d, nil
}

func (m *Manager) launch(d *Desk) {
	t0 := time.Now()
	vm, err := m.restore(d)
	m.mu.Lock()
	if d.State == StateEnding { // ended while starting: End() left the teardown to us
		m.mu.Unlock()
		m.teardown(d, vm)
		return
	}
	if err != nil {
		log.Printf("desk %s (%s, %s): start failed: %v", d.ID, d.Owner, d.Kind, err)
		d.State = StateEnding
		m.endedLocked(d, Ended{Owner: d.Owner, Kind: d.Kind, Reason: "failed", At: time.Now()})
		m.mu.Unlock()
		m.teardown(d, vm)
		return
	}
	d.vm = vm
	d.State = StateRunning
	d.IdleSince = time.Now()
	m.mu.Unlock()
	m.stats.ready(time.Since(t0))
	log.Printf("desk %s (%s, %s, slot %d) ready in %s", d.ID, d.Owner, d.Kind, d.Slot+1, time.Since(t0).Round(time.Millisecond))
	m.notify()
	go m.watch(d, vm)
}

// teardown stops the VM, removes its tap and only then frees the slot, so a new desk in the same slot
// never races the old one's tap.
func (m *Manager) teardown(d *Desk, vm *VM) {
	if vm != nil {
		vm.Kill()
	}
	deskNetDown(d.Kind, d.Slot)
	m.mu.Lock()
	if m.slots[d.Slot] == d {
		m.slots[d.Slot] = nil
	}
	m.mu.Unlock()
	m.notify()
}

// restore: tap + nft, key, jail, snapshot load, MMDS, identity, wait for KasmVNC.
func (m *Manager) restore(d *Desk) (*VM, error) {
	key, err := m.keys.Ensure(d.Owner)
	if err != nil {
		return nil, fmt.Errorf("llm key: %w", err)
	}
	llmIP, err := llmAddr(m.cfg)
	if err != nil {
		return nil, fmt.Errorf("llm address: %w", err)
	}
	if err := netSetLLM(llmIP); err != nil {
		return nil, err
	}
	uid := 30000 + d.Slot
	if err := deskNetUp(d.Kind, d.Slot, uid); err != nil {
		return nil, err
	}
	vm, err := spawnVM(m.cfg, d.ID, uid, m.snap.Files())
	if err != nil {
		return nil, err
	}
	fail := func(err error) (*VM, error) {
		log.Printf("desk %s console: %s", d.ID, vm.console.Tail(600))
		vm.Kill()
		return nil, err
	}
	tap := tapName(d.Kind, d.Slot)
	t0 := time.Now()
	if err := vm.API("PUT", "/snapshot/load", map[string]any{
		"snapshot_path":     "/vm.snap",
		"mem_backend":       map[string]any{"backend_type": "File", "backend_path": "/vm.mem"},
		"resume_vm":         true,
		"network_overrides": []any{map[string]any{"iface_id": "eth0", "host_dev_name": tap}},
	}); err != nil {
		return fail(err)
	}
	tl := time.Since(t0)
	if err := vm.API("PUT", "/mmds", map[string]any{"tempdesk": map[string]string{
		"llm_url": "http://" + llmIP + "/v1", "llm_model": m.cfg.LLMModel, "llm_key": key}}); err != nil {
		return fail(err)
	}
	gw, ip := deskNet(d.Slot)
	dns := m.cfg.NormalDNS
	if d.Kind == KindPrivate {
		dns = gw // redirected to Tor's DNSPort anyway
	}
	seed := make([]byte, 64)
	_, _ = rand.Read(seed)
	ans, err := vm.Identity([][2]string{
		{"MAC", deskMAC(d.Slot)},
		{"IP", ip + "/30"},
		{"GW", gw},
		{"DNS", dns},
		{"TIME", strconv.FormatInt(time.Now().Unix(), 10)},
		{"SEED", hex.EncodeToString(seed)},
	})
	if err != nil {
		return fail(err)
	}
	if !strings.Contains(ans, "llm=ok") {
		log.Printf("desk %s: identity without LLM settings: %s", d.ID, ans)
	}
	ti := time.Since(t0)
	c := http.Client{Timeout: time.Second}
	for i := 0; ; i++ {
		resp, err := c.Get("http://" + ip + ":6901/")
		if err == nil {
			resp.Body.Close()
			break
		}
		if i > 300 {
			return fail(fmt.Errorf("KasmVNC not answering: %v", err))
		}
		time.Sleep(50 * time.Millisecond)
	}
	log.Printf("desk %s: load+resume %s, identity %s, KasmVNC %s | %s", d.ID, tl.Round(time.Millisecond),
		ti.Round(time.Millisecond), time.Since(t0).Round(time.Millisecond), firstFields(ans, 4))
	if m.cfg.SwapMiB > 0 && !strings.Contains(ans, "swap=ok") {
		log.Printf("desk %s: its encrypted swap is not active: %s", d.ID, firstFields(ans, 4))
	}
	return vm, nil
}

func firstFields(s string, n int) string {
	f := strings.Fields(s)
	if len(f) > n {
		f = f[:n]
	}
	return strings.Join(f, " ")
}

// watch ends the desk if its VM exits by itself (guest poweroff, crash).
func (m *Manager) watch(d *Desk, vm *VM) {
	<-vm.done
	m.mu.Lock()
	if d.State == StateEnding {
		m.mu.Unlock()
		return
	}
	log.Printf("desk %s exited by itself: %s", d.ID, vm.console.Tail(300))
	d.State = StateEnding
	m.endedLocked(d, Ended{Owner: d.Owner, Kind: d.Kind, Reason: "self", At: time.Now()})
	m.mu.Unlock()
	m.teardown(d, vm)
}

// endedLocked forgets the desk's id (its pages now show it ended) and records why; the slot stays
// held until teardown().
func (m *Manager) endedLocked(d *Desk, e Ended) {
	m.stats.ended(e.Kind, e.Reason)
	delete(m.byID, d.ID)
	m.ended[d.ID] = e
	for id, x := range m.ended {
		if time.Since(x.At) > 24*time.Hour {
			delete(m.ended, id)
		}
	}
}

var ErrNotFound = errors.New("not found")
var ErrForbidden = errors.New("forbidden")

// End stops a desk for its owner or an admin; reason is "self", "admin" or "idle".
func (m *Manager) End(id string, by User, idle bool) error {
	m.mu.Lock()
	d, ok := m.byID[id]
	if !ok {
		m.mu.Unlock()
		return ErrNotFound
	}
	if !idle && !canEnd(d, by) {
		m.mu.Unlock()
		return ErrForbidden
	}
	if d.State == StateEnding {
		m.mu.Unlock()
		return nil
	}
	e := Ended{Owner: d.Owner, Kind: d.Kind, At: time.Now()}
	if idle {
		e.Reason, e.Idle = "idle", m.idle
	} else {
		e.Reason = endReason(d, by)
		if e.Reason == "admin" {
			e.By = by.Display
		}
	}
	starting := d.State == StateStarting
	d.State = StateEnding
	vm := d.vm
	m.endedLocked(d, e)
	m.mu.Unlock()
	m.notify()
	log.Printf("desk %s (%s, %s) ended: %s %s", d.ID, d.Owner, d.Kind, e.Reason, e.By)
	if !starting { // a starting desk is torn down by launch()
		m.teardown(d, vm)
	}
	return nil
}

// EndAllOf ends every desk of the user at once (sign-out). Returns how many it ended.
func (m *Manager) EndAllOf(u User) int {
	m.mu.Lock()
	var mine []*Desk
	for _, d := range m.slots {
		if d != nil && d.Owner == u.Name && d.State != StateEnding {
			mine = append(mine, d)
		}
	}
	type stop struct {
		d        *Desk
		vm       *VM
		starting bool
	}
	var stops []stop
	for _, d := range mine {
		stops = append(stops, stop{d, d.vm, d.State == StateStarting})
		d.State = StateEnding
		m.endedLocked(d, Ended{Owner: d.Owner, Kind: d.Kind, Reason: "signout", At: time.Now()})
	}
	m.mu.Unlock()
	if len(stops) == 0 {
		return 0
	}
	m.notify()
	var wg sync.WaitGroup
	for _, s := range stops {
		log.Printf("desk %s (%s, %s) ended: signout", s.d.ID, s.d.Owner, s.d.Kind)
		if !s.starting { // a starting desk is torn down by launch()
			wg.Add(1)
			go func() { defer wg.Done(); m.teardown(s.d, s.vm) }()
		}
	}
	wg.Wait()
	return len(stops)
}

// Clients is called by the session proxy when a KasmVNC WebSocket opens (+1) or closes (-1).
func (m *Manager) Clients(id string, delta int) {
	m.mu.Lock()
	if d, ok := m.byID[id]; ok {
		clientChange(d, delta, time.Now())
	}
	m.mu.Unlock()
	m.notify()
}

// idleLoop ends desks with no client for the idle time that applies now.
func (m *Manager) idleLoop() {
	for range time.Tick(5 * time.Second) {
		var expired []string
		m.mu.Lock()
		now := time.Now()
		for _, d := range m.slots {
			if d != nil && idleExpired(d, now, m.idle) {
				expired = append(expired, d.ID)
			}
		}
		m.mu.Unlock()
		for _, id := range expired {
			_ = m.End(id, User{}, true)
		}
	}
}

// VMByID is for "desks exec" (tests): the serial console of a desk.
func (m *Manager) VMByID(id string) *VM {
	m.mu.Lock()
	defer m.mu.Unlock()
	if d, ok := m.byID[id]; ok {
		return d.vm
	}
	return nil
}

// fileAllocMiB is how much disk a file really takes (0 if it doesn't exist).
func fileAllocMiB(path string) int {
	var st syscall.Stat_t
	if syscall.Stat(path, &st) != nil {
		return 0
	}
	return int(st.Blocks * 512 >> 20)
}

func diskFreeMiB(dir string) int {
	var st syscall.Statfs_t
	if syscall.Statfs(dir, &st) != nil {
		return 0
	}
	return int(st.Bavail * uint64(st.Bsize) >> 20)
}

func memAvailableMiB() int {
	b, err := os.ReadFile("/proc/meminfo")
	if err != nil {
		return 0
	}
	for _, l := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(l, "MemAvailable:") {
			f := strings.Fields(l)
			if len(f) >= 2 {
				kb, _ := strconv.Atoi(f[1])
				return kb / 1024
			}
		}
	}
	return 0
}
