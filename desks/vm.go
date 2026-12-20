package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

// VM is one Firecracker microVM, started through the jailer: its own chroot under
// DataDir/jail/firecracker/<id>/root, its own uid, Firecracker's seccomp filters. The API socket,
// the vsock socket and the files it may use (hard links of the snapshot) live in that chroot.
type VM struct {
	ID      string
	UID     int
	JailDir string // DataDir/jail/firecracker/<id>
	Root    string // JailDir/root
	Swap    string // SwapDir/<id>.img, bind-mounted at Root/swap.img ("" = none)
	cmd     *exec.Cmd
	done    chan struct{}
	console *ring
	stdin   io.WriteCloser
	serial  sync.Mutex
	http    *http.Client
}

// ring keeps the last part of the serial console, with absolute offsets so callers can wait for output
// that comes after a point.
type ring struct {
	mu   sync.Mutex
	buf  []byte
	base int64 // absolute offset of buf[0]
	max  int
	cond *sync.Cond
}

func newRing(max int) *ring {
	r := &ring{max: max}
	r.cond = sync.NewCond(&r.mu)
	return r
}

func (r *ring) Write(p []byte) (int, error) {
	r.mu.Lock()
	r.buf = append(r.buf, p...)
	if over := len(r.buf) - r.max; over > 0 {
		r.buf = append([]byte(nil), r.buf[over:]...)
		r.base += int64(over)
	}
	r.mu.Unlock()
	r.cond.Broadcast()
	return len(p), nil
}

func (r *ring) End() int64 {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.base + int64(len(r.buf))
}

func (r *ring) Since(off int64) string {
	r.mu.Lock()
	defer r.mu.Unlock()
	if off < r.base {
		off = r.base
	}
	return string(r.buf[off-r.base:])
}

func (r *ring) Tail(n int) string {
	r.mu.Lock()
	defer r.mu.Unlock()
	if len(r.buf) > n {
		return string(r.buf[len(r.buf)-n:])
	}
	return string(r.buf)
}

// spawnVM starts the jailer, which sets up the chroot, drops to uid and execs Firecracker. files are hard
// linked into the chroot first (same filesystem; the snapshot files are root-owned and read-only).
func spawnVM(cfg *Config, id string, uid int, files map[string]string) (*VM, error) {
	base := filepath.Join(cfg.DataDir, "jail")
	v := &VM{ID: id, UID: uid, JailDir: filepath.Join(base, "firecracker", id), console: newRing(256 << 10), done: make(chan struct{})}
	v.Root = filepath.Join(v.JailDir, "root")
	_ = os.RemoveAll(v.JailDir)
	if err := os.MkdirAll(v.Root, 0o755); err != nil {
		return nil, err
	}
	for name, src := range files {
		if err := os.Link(src, filepath.Join(v.Root, name)); err != nil {
			return nil, fmt.Errorf("link %s: %w", name, err)
		}
	}
	// The desk's swap (drive "swap", /dev/vdb in the guest): a file of SwapMiB, preallocated with fallocate on
	// the swap volume (SwapDir), so the disk really backs all of it, and bind-mounted into the jail as
	// /swap.img (the jailer's own bind of the chroot is recursive, so Firecracker sees it). The guest uses it
	// only through dm-crypt with a key of its own (tempdesk-identity). The builder gets one too, so the
	// snapshot's drive list has it; each clone opens its own /swap.img. Kill unmounts and deletes it.
	if cfg.SwapMiB > 0 {
		if err := v.swapUp(cfg, uid); err != nil {
			v.Kill()
			return nil, fmt.Errorf("swap: %w", err)
		}
	}
	// Firecracker creates its API socket, the vsock socket and (for the builder) the snapshot in /.
	if err := os.Chown(v.Root, uid, uid); err != nil {
		return nil, err
	}
	v.cmd = exec.Command(cfg.Jailer,
		"--id", id,
		"--exec-file", cfg.Firecracker,
		"--uid", strconv.Itoa(uid), "--gid", strconv.Itoa(uid),
		"--chroot-base-dir", base,
		"--",
		"--api-sock", "/api.sock", "--level", "Warning")
	in, err := v.cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	v.stdin = in
	v.cmd.Stdout = v.console
	v.cmd.Stderr = v.console
	v.cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	if err := v.cmd.Start(); err != nil {
		return nil, fmt.Errorf("jailer: %w", err)
	}
	go func() { _ = v.cmd.Wait(); close(v.done) }()
	sock := filepath.Join(v.Root, "api.sock")
	v.http = &http.Client{Timeout: 60 * time.Second, Transport: &http.Transport{
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			var d net.Dialer
			return d.DialContext(ctx, "unix", sock)
		}}}
	for i := 0; ; i++ {
		if _, err := os.Stat(sock); err == nil {
			return v, nil
		}
		select {
		case <-v.done:
			return nil, fmt.Errorf("firecracker exited: %s", strings.TrimSpace(v.console.Tail(800)))
		case <-time.After(10 * time.Millisecond):
		}
		if i > 1000 {
			v.Kill()
			return nil, fmt.Errorf("no API socket after 10 s: %s", v.console.Tail(800))
		}
	}
}

// API calls Firecracker's REST API on its unix socket.
func (v *VM) API(method, path string, body any) error {
	var rd io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return err
		}
		rd = bytes.NewReader(b)
	}
	req, err := http.NewRequest(method, "http://localhost"+path, rd)
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := v.http.Do(req)
	if err != nil {
		return fmt.Errorf("%s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	msg, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
	if resp.StatusCode >= 300 {
		return fmt.Errorf("%s %s: %s %s", method, path, resp.Status, strings.TrimSpace(string(msg)))
	}
	return nil
}

// APIGet reads a JSON answer of Firecracker's API into out, with a short timeout (metrics scrapes).
func (v *VM) APIGet(path string, out any) error {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, "GET", "http://localhost"+path, nil)
	if err != nil {
		return err
	}
	resp, err := v.http.Do(req)
	if err != nil {
		return fmt.Errorf("GET %s: %w", path, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 300 {
		msg, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
		return fmt.Errorf("GET %s: %s %s", path, resp.Status, strings.TrimSpace(string(msg)))
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 1<<16)).Decode(out)
}

// Identity sends the per-clone identity to the guest agent (vsock port 52, see guest/README.md):
// KEY=VALUE lines, END, and reads its one-line answer.
func (v *VM) Identity(kv [][2]string) (string, error) {
	c, err := net.DialTimeout("unix", filepath.Join(v.Root, "v.sock"), 5*time.Second)
	if err != nil {
		return "", err
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(20 * time.Second))
	r := bufio.NewReader(c)
	if _, err := io.WriteString(c, "CONNECT 52\n"); err != nil {
		return "", err
	}
	ack, err := r.ReadString('\n')
	if err != nil || !strings.HasPrefix(ack, "OK") {
		return "", fmt.Errorf("vsock connect: %q %v", ack, err)
	}
	var b strings.Builder
	for _, p := range kv {
		fmt.Fprintf(&b, "%s=%s\n", p[0], p[1])
	}
	b.WriteString("END\n")
	if _, err := io.WriteString(c, b.String()); err != nil {
		return "", err
	}
	ans, err := r.ReadString('\n')
	ans = strings.TrimSpace(ans)
	if err != nil && ans == "" {
		return "", fmt.Errorf("identity answer: %w", err)
	}
	if !strings.HasPrefix(ans, "OK") {
		return ans, fmt.Errorf("identity refused: %s", ans)
	}
	return ans, nil
}

// Run types a command into the guest's root shell on the serial console and returns its output.
// Used to build the snapshot (readiness, drop caches) and by "desks exec" for tests.
func (v *VM) Run(cmd string, timeout time.Duration) (string, error) {
	v.serial.Lock()
	defer v.serial.Unlock()
	m := strconv.FormatInt(time.Now().UnixNano(), 36)
	start := v.console.End()
	// The typed line shows ==B""m==; only the output has ==Bm==, so the markers match the output only.
	if _, err := fmt.Fprintf(v.stdin, "echo ==B\"\"%s==; ( %s ) 2>&1; echo ==E\"\"%s==\n", m, cmd, m); err != nil {
		return "", err
	}
	begin, end := "==B"+m+"==", "\n==E"+m+"=="
	deadline := time.Now().Add(timeout)
	for {
		out := strings.ReplaceAll(v.console.Since(start), "\r", "")
		if i := strings.Index(out, end); i >= 0 {
			if j := strings.Index(out, begin+"\n"); j >= 0 && j < i {
				return out[j+len(begin)+1 : i+1], nil
			}
			return out[:i], nil
		}
		if time.Now().After(deadline) {
			return "", fmt.Errorf("timeout running %q", cmd)
		}
		select {
		case <-v.done:
			return "", fmt.Errorf("vm exited")
		case <-time.After(50 * time.Millisecond):
		}
	}
}

// RSSMiB is the resident memory of the Firecracker process.
func (v *VM) swapUp(cfg *Config, uid int) error {
	if err := os.MkdirAll(cfg.SwapDir, 0o700); err != nil {
		return err
	}
	src := filepath.Join(cfg.SwapDir, v.ID+".img")
	_ = os.Remove(src)
	f, err := os.OpenFile(src, os.O_CREATE|os.O_EXCL|os.O_RDWR, 0o600)
	if err != nil {
		return err
	}
	v.Swap = src
	err = syscall.Fallocate(int(f.Fd()), 0, 0, int64(cfg.SwapMiB)<<20)
	f.Close()
	if err != nil {
		return fmt.Errorf("fallocate %d MiB: %w", cfg.SwapMiB, err)
	}
	if err := os.Chown(src, uid, uid); err != nil {
		return err
	}
	dst := filepath.Join(v.Root, "swap.img")
	if err := os.WriteFile(dst, nil, 0o600); err != nil {
		return err
	}
	if err := syscall.Mount(src, dst, "", syscall.MS_BIND, ""); err != nil {
		return fmt.Errorf("bind mount: %w", err)
	}
	return nil
}

// swapDown unmounts the desk's swap from its jail and deletes the file.
func (v *VM) swapDown() {
	if v.Swap == "" {
		return
	}
	_ = syscall.Unmount(filepath.Join(v.Root, "swap.img"), syscall.MNT_DETACH)
	_ = os.Remove(v.Swap)
}

// SwapUsedMiB is how much disk the desk's swap file takes (all of it: the file is preallocated).
func (v *VM) SwapUsedMiB() int {
	var st syscall.Stat_t
	if v == nil || v.Swap == "" || syscall.Stat(v.Swap, &st) != nil {
		return 0
	}
	return int(st.Blocks * 512 >> 20)
}

func (v *VM) RSSMiB() int {
	if v == nil || v.cmd == nil || v.cmd.Process == nil {
		return 0
	}
	b, err := os.ReadFile(fmt.Sprintf("/proc/%d/status", v.cmd.Process.Pid))
	if err != nil {
		return 0
	}
	for _, l := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(l, "VmRSS:") {
			f := strings.Fields(l)
			if len(f) >= 2 {
				kb, _ := strconv.Atoi(f[1])
				return kb / 1024
			}
		}
	}
	return 0
}

func (v *VM) pid() int {
	if v == nil || v.cmd == nil || v.cmd.Process == nil {
		return 0
	}
	return v.cmd.Process.Pid
}

// procCPU is the CPU time of the Firecracker process (all its threads) from /proc/<pid>/stat, in seconds:
// total = utime + stime, guest = the part spent running the guest's vCPUs (guest_time, included in utime).
// The jailer execs Firecracker in place, so the pid is Firecracker's.
func procCPU(pid int) (total, guest float64, ok bool) {
	b, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", pid))
	if err != nil {
		return 0, 0, false
	}
	s := string(b)
	i := strings.LastIndexByte(s, ')') // comm may contain spaces
	if i < 0 {
		return 0, 0, false
	}
	f := strings.Fields(s[i+1:]) // f[0] is field 3 (state)
	if len(f) < 41 {
		return 0, 0, false
	}
	ut, _ := strconv.ParseFloat(f[11], 64) // field 14
	st, _ := strconv.ParseFloat(f[12], 64) // field 15
	gt, _ := strconv.ParseFloat(f[40], 64) // field 43
	const hz = 100                         // USER_HZ on Linux
	return (ut + st) / hz, gt / hz, true
}

// procMem reads the memory lines of /proc/<pid>/status that matter for a desk, in bytes: RssAnon (the
// pages this desk wrote: its real cost), RssFile (pages of the shared snapshot memory file), RssShmem, VmSwap.
func procMem(pid int) map[string]float64 {
	b, err := os.ReadFile(fmt.Sprintf("/proc/%d/status", pid))
	if err != nil {
		return nil
	}
	want := map[string]string{"RssAnon:": "rss_anon", "RssFile:": "rss_file", "RssShmem:": "rss_shmem", "VmSwap:": "swap"}
	out := map[string]float64{}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(l)
		if len(f) >= 2 {
			if k, ok := want[f[0]]; ok {
				kb, _ := strconv.ParseFloat(f[1], 64)
				out[k] = kb * 1024
			}
		}
	}
	return out
}

// tapBytes reads a tap's byte counters (host side, in this pod's netns): the tap's rx is what the guest
// sent, its tx what the guest received.
func tapBytes(tap string) (guestRx, guestTx float64, ok bool) {
	rd := func(n string) (float64, error) {
		b, err := os.ReadFile("/sys/class/net/" + tap + "/statistics/" + n)
		if err != nil {
			return 0, err
		}
		return strconv.ParseFloat(strings.TrimSpace(string(b)), 64)
	}
	tx, err1 := rd("tx_bytes")
	rx, err2 := rd("rx_bytes")
	return tx, rx, err1 == nil && err2 == nil
}

func (v *VM) Exited() bool {
	select {
	case <-v.done:
		return true
	default:
		return false
	}
}

// Kill stops the VM at once (a desk has nothing worth saving) and removes its jail.
func (v *VM) Kill() {
	if v.cmd != nil && v.cmd.Process != nil {
		_ = syscall.Kill(-v.cmd.Process.Pid, syscall.SIGKILL)
		_ = v.cmd.Process.Kill()
		select {
		case <-v.done:
		case <-time.After(10 * time.Second):
		}
	}
	if v.stdin != nil {
		_ = v.stdin.Close()
	}
	v.swapDown()
	_ = os.RemoveAll(v.JailDir)
}

// killStrays ends every jailer/Firecracker process left in this container (a desks restart in a living
// container) and removes all jails. Desks don't survive a restart of desks.
func killStrays(cfg *Config) int {
	n := 0
	ents, _ := os.ReadDir("/proc")
	self := os.Getpid()
	for _, e := range ents {
		pid, err := strconv.Atoi(e.Name())
		if err != nil || pid == self || pid == 1 {
			continue
		}
		comm, err := os.ReadFile(filepath.Join("/proc", e.Name(), "comm"))
		if err != nil {
			continue
		}
		c := strings.TrimSpace(string(comm))
		if strings.HasPrefix(c, "firecracker") || c == "jailer" {
			_ = syscall.Kill(pid, syscall.SIGKILL)
			n++
		}
	}
	// Swap bind mounts left by an earlier run in this container, then the jails and every swap file.
	if mi, err := os.ReadFile("/proc/self/mountinfo"); err == nil {
		jail := filepath.Join(cfg.DataDir, "jail") + "/"
		for _, l := range strings.Split(string(mi), "\n") {
			if f := strings.Fields(l); len(f) > 4 && strings.HasPrefix(f[4], jail) {
				_ = syscall.Unmount(f[4], syscall.MNT_DETACH)
			}
		}
	}
	_ = os.RemoveAll(filepath.Join(cfg.DataDir, "jail"))
	if ents, err := os.ReadDir(cfg.SwapDir); err == nil {
		for _, e := range ents {
			if strings.HasSuffix(e.Name(), ".img") {
				_ = os.Remove(filepath.Join(cfg.SwapDir, e.Name()))
			}
		}
	}
	return n
}
