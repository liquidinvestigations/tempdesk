package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

// ---- per-user LLM keys in the Secret llm/llm-user-keys (docs/architecture.md) ----
// One data key per user, "<username>: <api key>". desks adds a random 32-byte key on a user's first desk
// and never deletes keys. RBAC: get, update and patch on that one Secret.

type Keys struct {
	cfg    *Config
	mu     sync.Mutex
	client *http.Client
	host   string
}

var secretKeyRe = regexp.MustCompile(`^[-._a-zA-Z0-9]{1,253}$`)

const saDir = "/var/run/secrets/kubernetes.io/serviceaccount"

func newKeys(cfg *Config) *Keys {
	k := &Keys{cfg: cfg, host: "https://" + net.JoinHostPort(os.Getenv("KUBERNETES_SERVICE_HOST"), os.Getenv("KUBERNETES_SERVICE_PORT"))}
	pool := x509.NewCertPool()
	if ca, err := os.ReadFile(saDir + "/ca.crt"); err == nil {
		pool.AppendCertsFromPEM(ca)
	}
	k.client = &http.Client{Timeout: 15 * time.Second, Transport: &http.Transport{TLSClientConfig: &tls.Config{RootCAs: pool}}}
	return k
}

func (k *Keys) do(method, path, ctype string, body []byte) (int, []byte, error) {
	tok, err := os.ReadFile(saDir + "/token")
	if err != nil {
		return 0, nil, err
	}
	req, err := http.NewRequest(method, k.host+path, bytes.NewReader(body))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Authorization", "Bearer "+strings.TrimSpace(string(tok)))
	req.Header.Set("Accept", "application/json")
	if ctype != "" {
		req.Header.Set("Content-Type", ctype)
	}
	resp, err := k.client.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	return resp.StatusCode, b, nil
}

// Ensure returns the user's key, adding one if the user has none.
func (k *Keys) Ensure(user string) (string, error) {
	if !secretKeyRe.MatchString(user) {
		return "", fmt.Errorf("username %q can't be a Secret key", user)
	}
	k.mu.Lock()
	defer k.mu.Unlock()
	path := fmt.Sprintf("/api/v1/namespaces/%s/secrets/%s", k.cfg.KeysNS, k.cfg.KeysSecret)
	code, body, err := k.do("GET", path, "", nil)
	if err != nil {
		return "", err
	}
	switch code {
	case 200:
		var s struct {
			Data map[string]string `json:"data"`
		}
		if err := json.Unmarshal(body, &s); err != nil {
			return "", err
		}
		if v, ok := s.Data[user]; ok {
			b, err := base64.StdEncoding.DecodeString(v)
			if err == nil && len(b) > 0 {
				return strings.TrimSpace(string(b)), nil
			}
		}
	case 404:
	default:
		return "", fmt.Errorf("get secret: %d %s", code, strings.TrimSpace(string(body)))
	}
	raw := make([]byte, 32)
	if _, err := rand.Read(raw); err != nil {
		return "", err
	}
	key := hex.EncodeToString(raw)
	enc := base64.StdEncoding.EncodeToString([]byte(key))
	if code == 404 {
		// Only if the platform has not created it yet (needs "create" on secrets in that namespace).
		doc, _ := json.Marshal(map[string]any{"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
			"metadata": map[string]any{"name": k.cfg.KeysSecret, "namespace": k.cfg.KeysNS}, "data": map[string]string{user: enc}})
		c, b, err := k.do("POST", fmt.Sprintf("/api/v1/namespaces/%s/secrets", k.cfg.KeysNS), "application/json", doc)
		if err != nil || c >= 300 {
			return "", fmt.Errorf("create secret: %d %s %v", c, strings.TrimSpace(string(b)), err)
		}
		return key, nil
	}
	patch, _ := json.Marshal(map[string]any{"data": map[string]string{user: enc}})
	c, b, err := k.do("PATCH", path, "application/merge-patch+json", patch)
	if err != nil || c >= 300 {
		return "", fmt.Errorf("patch secret: %d %s %v", c, strings.TrimSpace(string(b)), err)
	}
	return key, nil
}

// llmAddr resolves the gateway Service to its ClusterIP: the guests have no cluster DNS.
func llmAddr(cfg *Config) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	ips, err := net.DefaultResolver.LookupIP(ctx, "ip4", cfg.LLMHost)
	if err != nil {
		return "", err
	}
	if len(ips) == 0 {
		return "", fmt.Errorf("no address for %s", cfg.LLMHost)
	}
	return ips[0].String(), nil
}

// ---- the user's LLM usage this hour, from VictoriaMetrics ----

type Usage struct {
	OK     bool
	Values [3]float64 // input not cached, cached input, output
	Limits [3]float64
	Labels [3]string
}

var usageLabels = [3]string{"Input tokens", "Cached input tokens", "Output tokens"}

type usageCache struct {
	mu sync.Mutex
	at map[string]time.Time
	u  map[string]Usage
}

var ucache = usageCache{at: map[string]time.Time{}, u: map[string]Usage{}}

func userUsage(cfg *Config, user string) Usage {
	u := Usage{Limits: cfg.Limits, Labels: usageLabels}
	if cfg.UsageQueries[0] == "" {
		return u
	}
	ucache.mu.Lock()
	if t, ok := ucache.at[user]; ok && time.Since(t) < 10*time.Second {
		c := ucache.u[user]
		ucache.mu.Unlock()
		return c
	}
	ucache.mu.Unlock()
	u.OK = true
	for i, q := range cfg.UsageQueries {
		v, err := promScalar(cfg, strings.ReplaceAll(q, "{{user}}", promEscape(user)))
		if err != nil {
			u.OK = false
			break
		}
		u.Values[i] = v
	}
	ucache.mu.Lock()
	ucache.at[user], ucache.u[user] = time.Now(), u
	ucache.mu.Unlock()
	return u
}

func promEscape(s string) string {
	return strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s)
}

// promScalar runs an instant query and sums the result vector (no series = 0).
func promScalar(cfg *Config, q string) (float64, error) {
	c := http.Client{Timeout: 5 * time.Second}
	req, err := http.NewRequest("GET", cfg.VMURL+"/api/v1/query?query="+url.QueryEscape(q), nil)
	if err != nil {
		return 0, err
	}
	if cfg.VMUser != "" {
		req.SetBasicAuth(cfg.VMUser, cfg.VMPassword)
	}
	resp, err := c.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	var r struct {
		Status string `json:"status"`
		Data   struct {
			Result []struct {
				Value []any `json:"value"`
			} `json:"result"`
		} `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&r); err != nil {
		return 0, err
	}
	if r.Status != "success" {
		return 0, fmt.Errorf("query status %s", r.Status)
	}
	sum := 0.0
	for _, s := range r.Data.Result {
		if len(s.Value) == 2 {
			if str, ok := s.Value[1].(string); ok {
				if f, err := strconv.ParseFloat(str, 64); err == nil && !math.IsNaN(f) {
					sum += f
				}
			}
		}
	}
	return sum, nil
}

// fmtM formats tokens in millions as the design does: "6.2 M", "88 M", "0.41 M", "1.08 M", "540 M".
// Below 1,000 tokens it shows the count ("98"), below 10,000 thousands ("5.8 k"), so a little use doesn't read as "0.00578 M".
func fmtM(x float64) string {
	if x > 0 && x < 1000 {
		return strconv.Itoa(int(math.Round(x)))
	}
	if x >= 1000 && x < 10_000 {
		k := strconv.FormatFloat(x/1e3, 'g', 2, 64)
		if strings.Contains(k, "e") {
			k = strconv.FormatFloat(x/1e3, 'f', 2, 64)
		}
		return k + " k"
	}
	m := x / 1e6
	var s string
	if m >= 1000 {
		s = strconv.FormatFloat(m, 'f', 0, 64)
	} else {
		s = strconv.FormatFloat(m, 'g', 3, 64)
		if strings.Contains(s, "e") {
			s = strconv.FormatFloat(m, 'f', 2, 64)
		}
	}
	if strings.Contains(s, ".") {
		s = strings.TrimRight(strings.TrimRight(s, "0"), ".")
	}
	return s + " M"
}
