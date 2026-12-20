package main

import (
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Prometheus metrics of desks, on their own port (METRICS_LISTEN, :9090), which the desks Service does not
// expose: Envoy routes desks.<domain> to the Service, so nothing outside the cluster reaches /metrics.
// VictoriaMetrics scrapes it (platform/values/vmsingle.yaml). Everything is measured from the host side:
// the guest runs nothing for it. docs/architecture.md, "Metrics".
//
// Per desk, labelled slot, owner and kind (no desk id, so a slot's series continue across desks):
//   - /proc/<firecracker pid>/stat and status: CPU time (total and guest vCPU time), memory (RssAnon is what
//     the desk wrote, RssFile the shared snapshot pages it touched);
//   - its tap's counters: the guest's network bytes;
//   - Firecracker's balloon statistics (the guest's virtio-balloon driver reports them every
//     balloonStatsSeconds): guest memory, page cache (which includes the tmpfs root), swap in/out, faults,
//     OOM kills. Snapshots built before this existed have no statistics; those series are then missing.

const balloonStatsSeconds = 10

// deskStats counts admissions and ends since desks started (counters reset with a restart).
type deskStats struct {
	mu       sync.Mutex
	started  map[Kind]float64
	refused  map[string]float64
	endedBy  map[[2]string]float64 // kind, reason
	readySum float64
	readyN   float64
	noStats  bool // balloon statistics missing: logged once per desks process
}

func (s *deskStats) admission(kind Kind, err error) {
	reason := ""
	var ul UserLimitError
	switch {
	case err == nil:
	case errors.Is(err, ErrNotReady):
		reason = "not_ready"
	case errors.Is(err, ErrAllInUse):
		reason = "all_in_use"
	case errors.As(err, &ul):
		reason = "user_limit"
	case errors.Is(err, ErrNoMemory):
		reason = "memory"
	case errors.Is(err, ErrNoDisk):
		reason = "disk"
	default:
		return // invalid requests
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.started == nil {
		s.started, s.refused, s.endedBy = map[Kind]float64{}, map[string]float64{}, map[[2]string]float64{}
	}
	if reason == "" {
		s.started[kind]++
	} else {
		s.refused[reason]++
	}
}

func (s *deskStats) ended(kind Kind, reason string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.endedBy == nil {
		s.started, s.refused, s.endedBy = map[Kind]float64{}, map[string]float64{}, map[[2]string]float64{}
	}
	s.endedBy[[2]string{string(kind), reason}]++
}

func (s *deskStats) ready(d time.Duration) {
	s.mu.Lock()
	s.readySum += d.Seconds()
	s.readyN++
	s.mu.Unlock()
}

// ---- a minimal Prometheus text exposition writer (no third-party modules) ----

type family struct {
	name, help, typ string
	lines           []string
}

type expo struct {
	order []string
	fams  map[string]*family
}

func newExpo() *expo { return &expo{fams: map[string]*family{}} }

// add records one sample. labels are name/value pairs.
func (e *expo) add(name, typ, help string, v float64, labels ...string) {
	f, ok := e.fams[name]
	if !ok {
		f = &family{name: name, help: help, typ: typ}
		e.fams[name] = f
		e.order = append(e.order, name)
	}
	var b strings.Builder
	b.WriteString(name)
	if len(labels) > 0 {
		b.WriteByte('{')
		for i := 0; i+1 < len(labels); i += 2 {
			if i > 0 {
				b.WriteByte(',')
			}
			b.WriteString(labels[i])
			b.WriteString(`="`)
			b.WriteString(escapeLabel(labels[i+1]))
			b.WriteByte('"')
		}
		b.WriteByte('}')
	}
	b.WriteByte(' ')
	b.WriteString(strconv.FormatFloat(v, 'g', -1, 64))
	f.lines = append(f.lines, b.String())
}

func escapeLabel(s string) string {
	return strings.NewReplacer(`\`, `\\`, "\n", `\n`, `"`, `\"`).Replace(s)
}

func (e *expo) write(w io.Writer) {
	for _, n := range e.order {
		f := e.fams[n]
		fmt.Fprintf(w, "# HELP %s %s\n# TYPE %s %s\n", f.name, f.help, f.name, f.typ)
		for _, l := range f.lines {
			io.WriteString(w, l+"\n")
		}
	}
}

// ---- collection ----

type deskSample struct {
	d  Desk
	vm *VM
}

// metricsView copies the slots with their VMs (the VM may end while it is read: reads then just fail).
func (m *Manager) metricsView() ([]deskSample, int) {
	m.mu.Lock()
	defer m.mu.Unlock()
	var out []deskSample
	for _, d := range m.slots {
		if d != nil {
			out = append(out, deskSample{d: *d, vm: d.vm})
		}
	}
	return out, m.idle
}

func (m *Manager) writeMetrics(w io.Writer) {
	e := newExpo()
	desks, idle := m.metricsView()

	e.add("tempdesk_slots", "gauge", "Desk slots on the node (SLOTS).", float64(m.cfg.Slots))
	e.add("tempdesk_desks_per_user_limit", "gauge", "Desks one person may hold at once (DESKS_PER_USER).", float64(m.cfg.PerUser))
	e.add("tempdesk_idle_minutes", "gauge", "Idle time after which a desk without a viewer ends (admin setting).", float64(idle))
	ready := 0.0
	if st, _ := m.snap.Status(); st == "ready" {
		ready = 1
	}
	e.add("tempdesk_snapshot_ready", "gauge", "1 when the warm snapshot is ready and desks can start.", ready)
	e.add("tempdesk_node_memory_available_bytes", "gauge", "MemAvailable of the node.", float64(memAvailableMiB())*(1<<20))
	e.add("tempdesk_volume_free_bytes", "gauge", "Free space for desks' swap files and for desks' data.", float64(diskFreeMiB(m.cfg.SwapDir))*(1<<20), "volume", "swap")
	e.add("tempdesk_volume_free_bytes", "gauge", "", float64(diskFreeMiB(m.cfg.DataDir))*(1<<20), "volume", "data")

	m.stats.mu.Lock()
	for _, k := range []Kind{KindNormal, KindPrivate} {
		e.add("tempdesk_desks_started_total", "counter", "Desks admitted, by kind.", m.stats.started[k], "kind", string(k))
	}
	for _, r := range []string{"not_ready", "all_in_use", "user_limit", "memory", "disk"} {
		e.add("tempdesk_desks_refused_total", "counter", "Desk starts refused, by reason.", m.stats.refused[r], "reason", r)
	}
	keys := make([][2]string, 0, len(m.stats.endedBy))
	for k := range m.stats.endedBy {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool { return keys[i][0]+keys[i][1] < keys[j][0]+keys[j][1] })
	for _, k := range keys {
		e.add("tempdesk_desks_ended_total", "counter", "Desks ended, by kind and reason (self, admin, idle, signout, failed).", m.stats.endedBy[k], "kind", k[0], "reason", k[1])
	}
	e.add("tempdesk_desk_ready_seconds_sum", "counter", "Time from admission to a desk ready to view (sum).", m.stats.readySum)
	e.add("tempdesk_desk_ready_seconds_count", "counter", "Desks that became ready.", m.stats.readyN)
	m.stats.mu.Unlock()

	for _, s := range desks {
		d := s.d
		l := []string{"slot", strconv.Itoa(d.Slot + 1), "owner", d.Owner, "kind", string(d.Kind)}
		e.add("tempdesk_desk", "gauge", "One series per occupied slot, with its state (starting, running, ending).", 1, append(l, "state", string(d.State))...)
		e.add("tempdesk_desk_start_time_seconds", "gauge", "When the desk was admitted (Unix time).", float64(d.Started.Unix()), l...)
		e.add("tempdesk_desk_clients", "gauge", "Viewer connections open to the desk.", float64(d.Clients), l...)
		if s.vm == nil || d.State != StateRunning {
			continue
		}
		pid := s.vm.pid()
		if total, guest, ok := procCPU(pid); ok {
			e.add("tempdesk_desk_cpu_seconds_total", "counter", "CPU time of the desk's Firecracker process (vCPUs and device emulation).", total, l...)
			e.add("tempdesk_desk_guest_cpu_seconds_total", "counter", "CPU time spent running the guest's vCPUs.", guest, l...)
		}
		mem := procMem(pid)
		for _, k := range []string{"rss_anon", "rss_file", "rss_shmem", "swap"} {
			if v, ok := mem[k]; ok {
				e.add("tempdesk_desk_memory_bytes", "gauge", "Host memory of the desk's Firecracker process: rss_anon (its own pages), rss_file (shared snapshot pages), rss_shmem, swap.", v, append(l, "type", k)...)
			}
		}
		if rx, tx, ok := tapBytes(tapName(d.Kind, d.Slot)); ok {
			e.add("tempdesk_desk_network_receive_bytes_total", "counter", "Bytes the guest received on its network interface.", rx, l...)
			e.add("tempdesk_desk_network_transmit_bytes_total", "counter", "Bytes the guest sent on its network interface.", tx, l...)
		}
		var bs map[string]float64
		err := s.vm.APIGet("/balloon/statistics", &bs)
		if _, ok := bs["total_memory"]; err != nil || !ok {
			m.stats.mu.Lock()
			if !m.stats.noStats {
				m.stats.noStats = true
				log.Printf("desk %s: no guest values in the balloon statistics (%v %v); the guest_* series stay empty", d.ID, bs, err)
			}
			m.stats.mu.Unlock()
		} else {
			for _, k := range []string{"total_memory", "free_memory", "available_memory", "disk_caches"} {
				if v, ok := bs[k]; ok {
					e.add("tempdesk_desk_guest_memory_bytes", "gauge", "Guest memory as the guest reports it (balloon statistics); disk_caches includes the tmpfs root.", v, append(l, "type", strings.TrimSuffix(k, "_memory"))...)
				}
			}
			for _, k := range []string{"swap_in", "swap_out"} {
				if v, ok := bs[k]; ok {
					e.add("tempdesk_desk_guest_swap_bytes_total", "counter", "Bytes the guest swapped in and out (its encrypted swap, behind zswap).", v, append(l, "direction", strings.TrimPrefix(k, "swap_"))...)
				}
			}
			for _, k := range []string{"major_faults", "minor_faults"} {
				if v, ok := bs[k]; ok {
					e.add("tempdesk_desk_guest_page_faults_total", "counter", "Guest page faults.", v, append(l, "type", strings.TrimSuffix(k, "_faults"))...)
				}
			}
			if v, ok := bs["oom_kill"]; ok {
				e.add("tempdesk_desk_guest_oom_kills_total", "counter", "Processes the guest's OOM killer ended.", v, l...)
			}
			if v, ok := bs["alloc_stall"]; ok {
				e.add("tempdesk_desk_guest_alloc_stalls_total", "counter", "Guest allocations that stalled for direct reclaim.", v, l...)
			}
		}
	}
	e.write(w)
}

// metricsServer serves /metrics on cfg.MetricsListen.
func metricsServer(m *Manager) {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /metrics", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
		m.writeMetrics(w)
	})
	hs := &http.Server{Addr: m.cfg.MetricsListen, Handler: mux, ReadHeaderTimeout: 10 * time.Second}
	log.Printf("metrics on %s", m.cfg.MetricsListen)
	if err := hs.ListenAndServe(); err != nil {
		log.Printf("metrics server: %v", err)
	}
}
