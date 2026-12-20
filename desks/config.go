package main

import (
	"os"
	"strconv"
	"strings"
)

// Config comes from the environment (desks/deploy/desks.yaml, filled in from config.env by deploy/apply.sh).
// DOMAIN, LLM_MODEL and GUEST_TAG are required; the defaults of the rest follow docs/architecture.md.
type Config struct {
	Listen         string
	MetricsListen  string // Prometheus /metrics, a port of its own that the Service does not expose
	DataDir        string // hostPath on the node: guest artifacts, the warm snapshot, the jails, settings.json
	Domain         string
	AdminGroup     string
	Slots          int
	PerUser        int
	DeskMemMiB     int
	DeskVCPUs      int
	IdleDefault    int    // minutes
	ReserveMiB     int    // node memory kept free on top of the desks' caps
	SwapMiB        int    // each desk's swap file (preallocated, encrypted in the guest); 0 = none
	SwapDir        string // where the swap files live (hostPath on the node's local-path volume)
	DiskReserveMiB int    // disk kept free on SwapDir's filesystem after a new desk's swap (the platform's PVCs share it)
	Settle         int    // seconds the cold-booted guest settles before the snapshot

	RegistryURL  string // where desks pulls the guest artifact from (in-cluster zot)
	RegistryAuth string // a podman/docker auth.json with credentials for RegistryHost
	RegistryHost string // the key of that auth.json
	GuestRepo    string
	GuestTag     string

	LLMHost      string // resolved to the gateway's ClusterIP at each start; guests have no cluster DNS
	LLMModel     string
	KeysNS       string
	KeysSecret   string
	VMURL        string // VictoriaMetrics (Prometheus API)
	VMUser       string // its basic auth (Secret desks-vm-auth, platform/install.sh)
	VMPassword   string
	UsageQueries [3]string
	Limits       [3]float64

	Jailer      string
	Firecracker string
	KasmWWW     string // the KasmVNC web client, served by desks itself (same version as in the guest)
	NormalDNS   string

	ProxySecretFile string // desks/desks-proxy-secret, key "secret" (docs/architecture.md)
}

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

func envInt(k string, d int) int {
	if v, err := strconv.Atoi(os.Getenv(k)); err == nil {
		return v
	}
	return d
}

func envFloat(k string, d float64) float64 {
	if v, err := strconv.ParseFloat(os.Getenv(k), 64); err == nil {
		return v
	}
	return d
}

func loadConfig() Config {
	c := Config{
		Listen:          env("LISTEN", ":8080"),
		MetricsListen:   env("METRICS_LISTEN", ":9090"),
		DataDir:         env("DATA_DIR", "/var/lib/tempdesk"),
		Domain:          env("DOMAIN", ""),
		AdminGroup:      env("ADMIN_GROUP", "tempdesk-admins"),
		Slots:           envInt("SLOTS", 3),
		PerUser:         envInt("DESKS_PER_USER", 2),
		DeskMemMiB:      envInt("DESK_MEMORY_MIB", 3584),
		DeskVCPUs:       envInt("DESK_VCPUS", 5),
		IdleDefault:     envInt("IDLE_MINUTES", 15),
		ReserveMiB:      envInt("RESERVE_MIB", 768),
		SwapMiB:         envInt("SWAP_MIB", 7168),
		SwapDir:         env("SWAP_DIR", "/var/lib/tempdesk-swap"),
		DiskReserveMiB:  envInt("DISK_RESERVE_MIB", 2048),
		Settle:          envInt("SETTLE_SECONDS", 60),
		RegistryURL:     strings.TrimRight(env("REGISTRY_URL", "http://zot.registry.svc.cluster.local:5000"), "/"),
		RegistryAuth:    env("REGISTRY_AUTH_FILE", "/etc/tempdesk/registry/auth.json"),
		RegistryHost:    env("REGISTRY_HOST", ""),
		GuestRepo:       env("GUEST_REPO", "tempdesk/guest"),
		GuestTag:        env("GUEST_TAG", ""),
		LLMHost:         env("LLM_HOST", "llm.llm.svc.cluster.local"),
		LLMModel:        env("LLM_MODEL", ""),
		KeysNS:          env("LLM_KEYS_NAMESPACE", "llm"),
		KeysSecret:      env("LLM_KEYS_SECRET", "llm-user-keys"),
		VMURL:           strings.TrimRight(env("VM_URL", "http://vmsingle.monitoring.svc.cluster.local:8428"), "/"),
		VMUser:          env("VM_USER", ""),
		VMPassword:      env("VM_PASSWORD", ""),
		Jailer:          env("JAILER", "/usr/local/bin/jailer"),
		Firecracker:     env("FIRECRACKER", "/usr/local/bin/firecracker"),
		KasmWWW:         env("KASM_WWW", "/usr/share/kasmvnc/www"),
		NormalDNS:       env("NORMAL_DNS", "9.9.9.9"),
		ProxySecretFile: env("PROXY_SECRET_FILE", "/etc/tempdesk/proxy/secret"),
	}
	if c.RegistryHost == "" {
		c.RegistryHost = "registry." + c.Domain
	}
	// The user's tokens this hour, one PromQL query per limit class; {{user}} is replaced by the username.
	c.UsageQueries = [3]string{
		os.Getenv("USAGE_QUERY_INPUT"),
		os.Getenv("USAGE_QUERY_CACHED"),
		os.Getenv("USAGE_QUERY_OUTPUT"),
	}
	c.Limits = [3]float64{
		envFloat("LIMIT_INPUT", 21_600_000),
		envFloat("LIMIT_CACHED", 540_000_000),
		envFloat("LIMIT_OUTPUT", 1_080_000),
	}
	return c
}
