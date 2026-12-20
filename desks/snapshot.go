package main

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

// The warm snapshot is built on the node (it is CPU-specific) at the first start, or when the guest
// artifact tag changes:
//  1. pull registry/tempdesk/guest:<tag> (kernel + zstd rootfs, an OCI artifact pushed with oras), check
//     every blob's sha256;
//  2. cold-boot it in a jail, wait for the desktop, the browser and the agent app, let it settle;
//  3. drop the guest's caches, pause, write a Full snapshot, and punch the zero pages out of vm.mem
//     (the guest runs with init_on_free=1, so free memory is real zeros).
// Layout under DataDir: guest/<tag>/{vmlinux,rootfs.ext4}, snap/<tag>/{vm.snap,vm.mem,rootfs.ext4,ready}.

type Snapshot struct {
	cfg   *Config
	mu    sync.Mutex
	state string // "preparing", "ready", "failed"
	err   string
	dir   string
	vm    *VM // the builder VM while it runs ("desks exec base …")
}

func (s *Snapshot) BuilderVM() *VM {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.vm
}

const bootArgs = "console=ttyS0 reboot=k panic=1 pci=off init=/usr/sbin/overlay-init quiet loglevel=3 " +
	"systemd.show_status=0 init_on_free=1 ip=10.200.0.2::10.200.0.1:255.255.255.252:tempdesk:eth0:off"

func newSnapshot(cfg *Config) *Snapshot {
	return &Snapshot{cfg: cfg, state: "preparing", dir: filepath.Join(cfg.DataDir, "snap", snapshotKey(cfg))}
}

// snapshotKey names the snapshot: the guest and the machine size it was taken with. A snapshot keeps its
// vCPU count and memory size, so a new DESK_VCPUS or DESK_MEMORY_MIB needs a new snapshot, like a new guest.
func snapshotKey(cfg *Config) string {
	return fmt.Sprintf("%s-c%d-m%d", cfg.GuestTag, cfg.DeskVCPUs, cfg.DeskMemMiB)
}

func (s *Snapshot) Status() (string, string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.state, s.err
}

func (s *Snapshot) set(state, err string) {
	s.mu.Lock()
	s.state, s.err = state, err
	s.mu.Unlock()
}

// Files are the hard links a clone needs in its chroot (the paths the snapshot refers to).
func (s *Snapshot) Files() map[string]string {
	return map[string]string{
		"vm.snap":     filepath.Join(s.dir, "vm.snap"),
		"vm.mem":      filepath.Join(s.dir, "vm.mem"),
		"rootfs.ext4": filepath.Join(s.dir, "rootfs.ext4"),
	}
}

// Ensure makes the snapshot ready, retrying a failed build after a pause.
func (s *Snapshot) Ensure() {
	if s.cfg.GuestTag == "" {
		s.set("failed", "GUEST_TAG is not set")
		return
	}
	for attempt := 1; ; attempt++ {
		if _, err := os.Stat(filepath.Join(s.dir, "ready")); err == nil {
			s.set("ready", "")
			log.Printf("snapshot %s ready", snapshotKey(s.cfg))
			s.cleanOld()
			return
		}
		s.set("preparing", "")
		err := s.build()
		if err == nil {
			continue
		}
		log.Printf("snapshot build failed (attempt %d): %v", attempt, err)
		s.set("failed", err.Error())
		time.Sleep(time.Duration(min(attempt, 10)) * time.Minute)
	}
}

func (s *Snapshot) cleanOld() {
	for sub, keep := range map[string]string{"snap": snapshotKey(s.cfg), "guest": s.cfg.GuestTag} {
		ents, _ := os.ReadDir(filepath.Join(s.cfg.DataDir, sub))
		for _, e := range ents {
			if e.Name() != keep {
				log.Printf("removing old %s/%s", sub, e.Name())
				_ = os.RemoveAll(filepath.Join(s.cfg.DataDir, sub, e.Name()))
			}
		}
	}
}

func (s *Snapshot) build() error {
	gdir := filepath.Join(s.cfg.DataDir, "guest", s.cfg.GuestTag)
	if _, err := os.Stat(filepath.Join(gdir, "complete")); err != nil {
		t0 := time.Now()
		if err := pullGuest(s.cfg, gdir); err != nil {
			return fmt.Errorf("pull: %w", err)
		}
		log.Printf("guest %s pulled in %s", s.cfg.GuestTag, time.Since(t0).Round(time.Second))
	}
	for _, f := range []string{"vmlinux", "rootfs.ext4"} {
		_ = os.Chmod(filepath.Join(gdir, f), 0o444)
	}
	t0 := time.Now()
	const uid = 29999
	if err := tapUp("tdb0", "10.200.0.1", uid); err != nil {
		return err
	}
	defer run("ip", "link", "del", "tdb0")
	vm, err := spawnVM(s.cfg, "base-"+s.cfg.GuestTag, uid, map[string]string{
		"vmlinux":     filepath.Join(gdir, "vmlinux"),
		"rootfs.ext4": filepath.Join(gdir, "rootfs.ext4"),
	})
	if err != nil {
		return err
	}
	s.mu.Lock()
	s.vm = vm
	s.mu.Unlock()
	defer func() { s.mu.Lock(); s.vm = nil; s.mu.Unlock(); vm.Kill() }()
	steps := []struct {
		m, p string
		b    any
	}{
		{"PUT", "/boot-source", map[string]any{"kernel_image_path": "/vmlinux", "boot_args": bootArgs}},
		{"PUT", "/drives/rootfs", map[string]any{"drive_id": "rootfs", "path_on_host": "/rootfs.ext4", "is_root_device": true, "is_read_only": true}},
		// The swap drive (/swap.img in the jail, relative to each clone's own chroot). Never used before the
		// snapshot: the guest opens it, encrypted, only after a restore.
		{"PUT", "/drives/swap", map[string]any{"drive_id": "swap", "path_on_host": "/swap.img", "is_root_device": false, "is_read_only": false}},
		{"PUT", "/machine-config", map[string]any{"vcpu_count": s.cfg.DeskVCPUs, "mem_size_mib": s.cfg.DeskMemMiB}},
		{"PUT", "/network-interfaces/eth0", map[string]any{"iface_id": "eth0", "host_dev_name": "tdb0", "guest_mac": "06:00:0a:c8:00:02"}},
		{"PUT", "/vsock", map[string]any{"guest_cid": 3, "uds_path": "/v.sock"}},
		{"PUT", "/mmds/config", map[string]any{"version": "V2", "network_interfaces": []string{"eth0"}}},
		// Balloon statistics (guest memory, page cache, swap in/out, faults, OOM kills) for /metrics. The interval
		// is part of the snapshot: it can't be turned on after a restore.
		{"PUT", "/balloon", map[string]any{"amount_mib": 0, "deflate_on_oom": true, "free_page_reporting": true, "stats_polling_interval_s": balloonStatsSeconds}},
		{"PUT", "/actions", map[string]any{"action_type": "InstanceStart"}},
	}
	for _, st := range steps {
		if err := vm.API(st.m, st.p, st.b); err != nil {
			return err
		}
	}
	// Ready: the panel, the person's browser window (Firefox ESR, class firefox-esr; Brave is the agent's and
	// starts on its first use), the agent app's window, and the app's model profile still in its config.toml
	// (its first start can drop it; tempdesk-agent restores it).
	ready := `pgrep -x xfce4-panel >/dev/null && runuser -u desk -- env DISPLAY=:1 xdotool search --onlyvisible --class "firefox" >/dev/null && runuser -u desk -- env DISPLAY=:1 xdotool search --name "^Interpreter$" >/dev/null && grep -q onboarding:custom-tempdesk /home/desk/.openinterpreter/config.toml && curl -fs -o /dev/null -m 2 http://127.0.0.1:6901/ && echo READY`
	deadline := time.Now().Add(4 * time.Minute)
	for {
		out, _ := vm.Run(ready, 15*time.Second)
		if strings.Contains(out, "READY") {
			break
		}
		if time.Now().After(deadline) {
			diag, _ := vm.Run("systemctl --failed --no-legend; systemctl status tempdesk-desktop --no-pager -n 15; pgrep -a -u desk | head -20", 20*time.Second)
			return fmt.Errorf("guest not ready after 4 min: %s", diag)
		}
		time.Sleep(time.Second)
	}
	log.Printf("guest desktop ready %s after cold boot; settling %d s", time.Since(t0).Round(100*time.Millisecond), s.cfg.Settle)
	time.Sleep(time.Duration(s.cfg.Settle) * time.Second)
	if _, err := vm.Run("sync; echo 3 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory", 60*time.Second); err != nil {
		return err
	}
	time.Sleep(3 * time.Second)
	if err := vm.API("PATCH", "/vm", map[string]any{"state": "Paused"}); err != nil {
		return err
	}
	t1 := time.Now()
	if err := vm.API("PUT", "/snapshot/create", map[string]any{"snapshot_type": "Full", "snapshot_path": "/vm.snap", "mem_file_path": "/vm.mem"}); err != nil {
		return err
	}
	log.Printf("snapshot written in %s", time.Since(t1).Round(100*time.Millisecond))
	tmp := s.dir + ".new"
	_ = os.RemoveAll(tmp)
	if err := os.MkdirAll(tmp, 0o755); err != nil {
		return err
	}
	for _, f := range []string{"vm.snap", "vm.mem"} {
		if err := os.Rename(filepath.Join(vm.Root, f), filepath.Join(tmp, f)); err != nil {
			return err
		}
	}
	if err := os.Link(filepath.Join(gdir, "rootfs.ext4"), filepath.Join(tmp, "rootfs.ext4")); err != nil {
		return err
	}
	vm.Kill()
	t2 := time.Now()
	punched, err := digHoles(filepath.Join(tmp, "vm.mem"))
	if err != nil {
		return fmt.Errorf("dig holes: %w", err)
	}
	for _, f := range []string{"vm.snap", "vm.mem"} {
		p := filepath.Join(tmp, f)
		if err := os.Chown(p, 0, 0); err != nil {
			return err
		}
		if err := os.Chmod(p, 0o444); err != nil {
			return err
		}
	}
	var st syscall.Stat_t
	_ = syscall.Stat(filepath.Join(tmp, "vm.mem"), &st)
	info := fmt.Sprintf("tag=%s built=%s vcpus=%d mem_mib=%d punched_mib=%d allocated_mib=%d dig_ms=%d\n", s.cfg.GuestTag,
		time.Now().UTC().Format(time.RFC3339), s.cfg.DeskVCPUs, s.cfg.DeskMemMiB, punched>>20, st.Blocks*512>>20, time.Since(t2).Milliseconds())
	log.Print("snapshot: " + strings.TrimSpace(info))
	if err := os.WriteFile(filepath.Join(tmp, "ready"), []byte(info), 0o444); err != nil {
		return err
	}
	_ = os.RemoveAll(s.dir)
	return os.Rename(tmp, s.dir)
}

// digHoles punches every all-zero 4 KiB page out of the file (like fallocate --dig-holes) and returns the
// bytes punched.
func digHoles(path string) (int64, error) {
	f, err := os.OpenFile(path, os.O_RDWR, 0)
	if err != nil {
		return 0, err
	}
	defer f.Close()
	const page = 4096
	const punchHole, keepSize = 0x02, 0x01
	buf := make([]byte, 1<<20)
	var off, runStart, total int64 = 0, -1, 0
	flush := func(end int64) error {
		if runStart >= 0 && end > runStart {
			if err := syscall.Fallocate(int(f.Fd()), punchHole|keepSize, runStart, end-runStart); err != nil {
				return err
			}
			total += end - runStart
		}
		runStart = -1
		return nil
	}
	for {
		n, err := io.ReadFull(f, buf)
		for i := 0; i+page <= n; i += page {
			if allZero(buf[i : i+page]) {
				if runStart < 0 {
					runStart = off + int64(i)
				}
			} else if err := flush(off + int64(i)); err != nil {
				return total, err
			}
		}
		off += int64(n)
		if err == io.EOF || err == io.ErrUnexpectedEOF {
			break
		}
		if err != nil {
			return total, err
		}
	}
	return total, flush(off - off%page)
}

func allZero(b []byte) bool {
	for _, x := range b {
		if x != 0 {
			return false
		}
	}
	return true
}

// ---- the guest artifact (OCI, pushed with oras) ----

type ociManifest struct {
	MediaType string `json:"mediaType"`
	Layers    []struct {
		MediaType   string            `json:"mediaType"`
		Digest      string            `json:"digest"`
		Size        int64             `json:"size"`
		Annotations map[string]string `json:"annotations"`
	} `json:"layers"`
}

func registryAuth(cfg *Config) string {
	b, err := os.ReadFile(cfg.RegistryAuth)
	if err != nil {
		return ""
	}
	var a struct {
		Auths map[string]struct {
			Auth string `json:"auth"`
		} `json:"auths"`
	}
	if json.Unmarshal(b, &a) != nil {
		return ""
	}
	if e, ok := a.Auths[cfg.RegistryHost]; ok {
		if _, err := base64.StdEncoding.DecodeString(e.Auth); err == nil {
			return "Basic " + e.Auth
		}
	}
	return ""
}

func registryGet(cfg *Config, path, accept string) (*http.Response, error) {
	req, err := http.NewRequest("GET", cfg.RegistryURL+path, nil)
	if err != nil {
		return nil, err
	}
	if a := registryAuth(cfg); a != "" {
		req.Header.Set("Authorization", a)
	}
	if accept != "" {
		req.Header.Set("Accept", accept)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != 200 {
		b, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		resp.Body.Close()
		return nil, fmt.Errorf("GET %s: %s %s", path, resp.Status, strings.TrimSpace(string(b)))
	}
	return resp, nil
}

func pullGuest(cfg *Config, dir string) error {
	_ = os.RemoveAll(dir)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	resp, err := registryGet(cfg, "/v2/"+cfg.GuestRepo+"/manifests/"+cfg.GuestTag, "application/vnd.oci.image.manifest.v1+json")
	if err != nil {
		return err
	}
	var m ociManifest
	err = json.NewDecoder(resp.Body).Decode(&m)
	resp.Body.Close()
	if err != nil {
		return err
	}
	want := map[string]bool{"vmlinux": false, "rootfs.ext4": false}
	for _, l := range m.Layers {
		title := filepath.Base(l.Annotations["org.opencontainers.image.title"])
		name := strings.TrimSuffix(title, ".zst")
		if _, ok := want[name]; !ok {
			continue
		}
		if !strings.HasPrefix(l.Digest, "sha256:") {
			return fmt.Errorf("unsupported digest %s", l.Digest)
		}
		part := filepath.Join(dir, title+".part")
		if err := fetchBlob(cfg, l.Digest, part); err != nil {
			return err
		}
		if strings.HasSuffix(title, ".zst") {
			if out, err := exec.Command("zstd", "-q", "-d", "-f", part, "-o", filepath.Join(dir, name)).CombinedOutput(); err != nil {
				return fmt.Errorf("zstd: %v %s", err, out)
			}
			_ = os.Remove(part)
		} else if err := os.Rename(part, filepath.Join(dir, name)); err != nil {
			return err
		}
		want[name] = true
	}
	for n, ok := range want {
		if !ok {
			return fmt.Errorf("artifact has no %s", n)
		}
	}
	return os.WriteFile(filepath.Join(dir, "complete"), []byte(cfg.GuestTag+"\n"), 0o444)
}

func fetchBlob(cfg *Config, digest, path string) error {
	resp, err := registryGet(cfg, "/v2/"+cfg.GuestRepo+"/blobs/"+digest, "")
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	h := sha256.New()
	_, err = io.Copy(io.MultiWriter(f, h), resp.Body)
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		return err
	}
	if got := "sha256:" + hex.EncodeToString(h.Sum(nil)); got != digest {
		return fmt.Errorf("blob %s: got %s", digest, got)
	}
	return nil
}
