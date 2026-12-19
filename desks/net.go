package main

import (
	"bytes"
	"fmt"
	"net"
	"os"
	"os/exec"
	"strings"
)

// Networking of the desks, all inside the desks pod's network namespace:
//
//   - each desk has its own tap: tdn<slot> (normal) or tdp<slot> (private), host 10.200.<slot+1>.1/30,
//     guest .2; the snapshot builder uses tdb0 (10.200.0.0/30) with the same NAT as a normal desk;
//   - normal desks: NAT to the internet through the pod's eth0, plus the LLM gateway's ClusterIP. No
//     private, link-local or shared ranges: so no other desk, node, cluster API, pod or service CIDR,
//     host network or tempdesk WireGuard;
//   - private desks: every TCP connection is redirected to Tor's TransPort and DNS to its DNSPort (the tor
//     container of this pod, which shares this netns), except the LLM ClusterIP. Nothing else leaves;
//   - every desk: its source address and interface must match (anti-spoofing), no IPv6, nothing to the
//     pod itself except the Tor ports for private desks.
//
// Tor's TransPort needs the original destination (SO_ORIGINAL_DST from conntrack), which only works when
// the redirect happens in Tor's own netns: that is why Tor runs as a container of this pod.

const (
	torTransPort = 9040
	torDNSPort   = 5353
)

func tapName(kind Kind, slot int) string {
	if kind == KindPrivate {
		return fmt.Sprintf("tdp%d", slot)
	}
	return fmt.Sprintf("tdn%d", slot)
}

// deskNet is the /30 of slot (0-based): 10.200.<slot+1>.0/30.
func deskNet(slot int) (gw, ip string) {
	return fmt.Sprintf("10.200.%d.1", slot+1), fmt.Sprintf("10.200.%d.2", slot+1)
}

func deskMAC(slot int) string { return fmt.Sprintf("06:00:0a:c8:%02x:02", slot+1) }

func run(name string, args ...string) error {
	out, err := exec.Command(name, args...).CombinedOutput()
	if err != nil {
		return fmt.Errorf("%s %s: %v: %s", name, strings.Join(args, " "), err, strings.TrimSpace(string(out)))
	}
	return nil
}

func nft(script string) error {
	cmd := exec.Command("nft", "-f", "-")
	cmd.Stdin = strings.NewReader(script)
	var out bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &out
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("nft: %v: %s", err, strings.TrimSpace(out.String()))
	}
	return nil
}

const ruleset = `
table inet tempdesk
delete table inet tempdesk
table inet tempdesk {
	set normal_src { type ifname . ipv4_addr; }
	set private_src { type ifname . ipv4_addr; }
	set llm { type ipv4_addr; }
	set blocked {
		type ipv4_addr; flags interval;
		elements = { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12,
			192.0.0.0/24, 192.168.0.0/16, 198.18.0.0/15, 224.0.0.0/3 }
	}

	chain guard {
		type filter hook prerouting priority raw; policy accept;
		iifname "td*" meta nfproto ipv6 drop
		iifname "tdn*" iifname . ip saddr != @normal_src drop
		iifname "tdp*" iifname . ip saddr != @private_src drop
	}

	chain nat_pre {
		type nat hook prerouting priority dstnat; policy accept;
		iifname "tdp*" ip daddr @llm tcp dport 80 accept
		iifname "tdp*" udp dport 53 redirect to :%d
		iifname "tdp*" meta l4proto tcp redirect to :%d
	}

	chain nat_post {
		type nat hook postrouting priority srcnat; policy accept;
		ip saddr 10.200.0.0/16 oifname "eth0" masquerade
	}

	chain input {
		type filter hook input priority filter; policy accept;
		iifname "td*" ct state established,related accept
		iifname "tdp*" tcp dport %d accept
		iifname "tdp*" udp dport %d accept
		iifname "td*" drop
		tcp dport %d drop
		udp dport %d drop
	}

	chain forward {
		type filter hook forward priority filter; policy drop;
		ct state established,related accept
		iifname "td*" oifname "td*" drop
		iifname "tdn*" oifname "eth0" ip daddr @llm tcp dport 80 accept
		iifname "tdp*" oifname "eth0" ip daddr @llm tcp dport 80 accept
		iifname "tdn*" oifname "eth0" ip daddr @blocked drop
		iifname "tdn*" oifname "eth0" accept
		# the snapshot builder: KasmVNC's start-up STUN query blocks the X server without the internet
		iifname "tdb*" oifname "eth0" ip daddr @blocked drop
		iifname "tdb*" oifname "eth0" accept
	}
}
`

// netSetup removes every tap of an earlier run and loads the ruleset (replacing the table).
func netSetup() error {
	if err := netCleanTaps(); err != nil {
		return err
	}
	return nft(fmt.Sprintf(ruleset, torDNSPort, torTransPort, torTransPort, torDNSPort, torTransPort, torDNSPort))
}

func netCleanTaps() error {
	ifs, err := net.Interfaces()
	if err != nil {
		return err
	}
	for _, i := range ifs {
		if strings.HasPrefix(i.Name, "td") {
			if err := run("ip", "link", "del", i.Name); err != nil {
				return err
			}
		}
	}
	return nil
}

// netSetLLM points the LLM exception at the gateway's current ClusterIP.
func netSetLLM(ip string) error {
	if net.ParseIP(ip).To4() == nil {
		return fmt.Errorf("bad LLM address %q", ip)
	}
	return nft(fmt.Sprintf("flush set inet tempdesk llm\nadd element inet tempdesk llm { %s }\n", ip))
}

// tapUp creates the tap of a desk, owned by the desk's uid so the jailed Firecracker can open it.
func tapUp(tap, gw string, uid int) error {
	_ = run("ip", "link", "del", tap)
	if err := run("ip", "tuntap", "add", "dev", tap, "mode", "tap", "user", fmt.Sprint(uid), "group", fmt.Sprint(uid)); err != nil {
		return err
	}
	if err := run("ip", "addr", "add", gw+"/30", "dev", tap); err != nil {
		return err
	}
	return run("ip", "link", "set", tap, "up")
}

func deskNetUp(kind Kind, slot, uid int) error {
	tap := tapName(kind, slot)
	gw, ip := deskNet(slot)
	if err := tapUp(tap, gw, uid); err != nil {
		return err
	}
	return nft(fmt.Sprintf("add element inet tempdesk %s_src { %q . %s }\n", kind, tap, ip))
}

func deskNetDown(kind Kind, slot int) {
	tap := tapName(kind, slot)
	_, ip := deskNet(slot)
	_ = nft(fmt.Sprintf("delete element inet tempdesk %s_src { %q . %s }\n", kind, tap, ip))
	_ = run("ip", "link", "del", tap)
}

// tapsLeft lists td* links, for the restart check.
func tapsLeft() []string {
	var l []string
	ifs, _ := net.Interfaces()
	for _, i := range ifs {
		if strings.HasPrefix(i.Name, "td") {
			l = append(l, i.Name)
		}
	}
	return l
}

func init() {
	// nft needs a writable HOME-less environment only; make sure PATH has /usr/sbin for ip/nft.
	if !strings.Contains(os.Getenv("PATH"), "/usr/sbin") {
		os.Setenv("PATH", os.Getenv("PATH")+":/usr/sbin:/sbin")
	}
}
