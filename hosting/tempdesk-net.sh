#!/bin/sh
# Brings up the bridge of the root VM and the nftables table "inet tempdesk". Idempotent. Run by
# tempdesk-net.service, and by install-host.sh to re-apply the rules in place.
#
#   TD_BRIDGE TD_BRIDGE_ADDR (host)       <->  root VM TD_VM_IP
#   TD_PUBLIC_IF UDP TD_WG_PORT           ->   VM, the tempdesk WireGuard (the only public port)
#   TD_ADMIN_IF TCP 50000, 6443           ->   VM, Talos and Kubernetes API, from TD_ADMIN_NET only
#   VM -> the internet (TD_PUBLIC_IF) and TD_ADMIN_NET (TD_ADMIN_IF), masqueraded
#
# The DNATs happen at prerouting, so these packets are forwarded traffic: other firewalls' input chains on
# this host don't see them. Admin connections are also masqueraded to the bridge address, so the VM's own
# firewall (talos/patch-firewall.yaml) only has to allow the host.
set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
. /etc/tempdesk/tempdesk.env
host=${TD_BRIDGE_ADDR%/*}
net=${host%.*}.0/${TD_BRIDGE_ADDR#*/}    # the bridge network (a /24 or smaller with a .0 base)

rules() {
	cat <<EOF
table inet tempdesk
delete table inet tempdesk
table inet tempdesk {
	chain prerouting {
		type nat hook prerouting priority dstnat - 5; policy accept;
		iifname "$TD_PUBLIC_IF" ip daddr $TD_PUBLIC_ADDR udp dport $TD_WG_PORT counter dnat ip to $TD_VM_IP:51820 comment "tempdesk WireGuard"
EOF
	[ -z "${TD_ADMIN_IF:-}" ] || cat <<EOF
		iifname "$TD_ADMIN_IF" ip saddr $TD_ADMIN_NET ip daddr $TD_ADMIN_ADDR tcp dport { 50000, 6443 } counter dnat ip to $TD_VM_IP comment "Talos and Kubernetes API"
EOF
	cat <<EOF
	}
	chain postrouting {
		type nat hook postrouting priority srcnat - 5; policy accept;
		ip saddr $net oifname "$TD_PUBLIC_IF" counter masquerade
		oifname "$TD_BRIDGE" ip daddr $TD_VM_IP tcp dport { 50000, 6443 } ct status dnat counter snat ip to $host
EOF
	[ -z "${TD_ADMIN_IF:-}" ] || cat <<EOF
		ip saddr $net ip daddr $TD_ADMIN_NET oifname "$TD_ADMIN_IF" counter masquerade
EOF
	cat <<EOF
	}
	chain forward {
		type filter hook forward priority filter - 5; policy accept;
		# Into the VM: replies, and only the DNATs above. Nothing else on this host may open connections to it.
		oifname "$TD_BRIDGE" ct state established,related accept
		oifname "$TD_BRIDGE" ct status dnat accept
		oifname "$TD_BRIDGE" iifname != "$TD_BRIDGE" counter drop
		# Out of the VM: only its own address (not WireGuard devices or pods it would route), and only to
		# the internet and the admin network.
		iifname "$TD_BRIDGE" ip saddr != $TD_VM_IP counter drop
		iifname "$TD_BRIDGE" meta nfproto ipv6 counter drop
		iifname "$TD_BRIDGE" oifname "$TD_PUBLIC_IF" accept
EOF
	[ -z "${TD_ADMIN_IF:-}" ] || cat <<EOF
		iifname "$TD_BRIDGE" oifname "$TD_ADMIN_IF" tcp flags syn tcp option maxseg size set rt mtu
		iifname "$TD_BRIDGE" oifname "$TD_ADMIN_IF" ip daddr $TD_ADMIN_NET accept
EOF
	cat <<EOF
		iifname "$TD_BRIDGE" oifname != "$TD_BRIDGE" counter drop
	}
	chain input {
		# The VM may not open connections to host services (sshd, ...).
		type filter hook input priority filter - 20; policy accept;
		iifname "$TD_BRIDGE" ct state established,related accept
		iifname "$TD_BRIDGE" meta l4proto icmp accept
		iifname "$TD_BRIDGE" counter drop
	}
}
EOF
}

case "${1:-up}" in
check)
	rules | nft -c -f -
	;;
up)
	ip link show "$TD_BRIDGE" >/dev/null 2>&1 || ip link add "$TD_BRIDGE" type bridge stp_state 0
	ip addr replace "$TD_BRIDGE_ADDR" dev "$TD_BRIDGE"
	ip link set "$TD_BRIDGE" up
	echo 1 > /proc/sys/net/ipv4/ip_forward
	rules | nft -f -
	# Docker can switch the iptables FORWARD policy to DROP when it restarts. The nft accept above
	# can't override a drop in another base chain, so put the narrowest accept in DOCKER-USER, the
	# chain Docker keeps for the admin. Only traffic to or from the bridge.
	if iptables -nL DOCKER-USER >/dev/null 2>&1; then
		iptables -C DOCKER-USER -i "$TD_BRIDGE" -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER -i "$TD_BRIDGE" -j ACCEPT
		iptables -C DOCKER-USER -o "$TD_BRIDGE" -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER -o "$TD_BRIDGE" -j ACCEPT
	fi
	;;
down)
	nft delete table inet tempdesk 2>/dev/null || true
	iptables -D DOCKER-USER -i "$TD_BRIDGE" -j ACCEPT 2>/dev/null || true
	iptables -D DOCKER-USER -o "$TD_BRIDGE" -j ACCEPT 2>/dev/null || true
	ip link del "$TD_BRIDGE" 2>/dev/null || true
	;;
esac
