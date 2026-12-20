#!/bin/bash
# What a WireGuard device can reach. Makes two temporary devices of test-user in wg-portal (admin API), runs
# each as a kernel WireGuard client in a rootless podman container, and probes:
#   - from device A, which routes everything it can into the tunnel (a person who edits their config):
#     the gateway (must work), device B (which listens on 0.0.0.0:8000), a pod IP, ClusterIPs, the node's
#     other ports, the host, the internet and the admins' network (must all fail);
#   - from a pod (the desks container): a new connection to device B (must fail).
# Then deletes both devices. Needs TEST_USERS=1, podman, and the WireGuard kernel module.
#   platform/test/vpn-isolation.sh            prints what is reachable; exit 1 if anything but the gateway is
set -euo pipefail
. "$(dirname "$0")/../config.sh"
set -a; . "$D/platform.env"; set +a
IMG=ghcr.io/h44z/wg-portal:v2.3.1        # has wg, ip, nc, curl
IFACE=wg-tempdesk
PORT=18889
run=vpniso-$$
tmp=$(mktemp -d)
peers=()

kubectl -n wg-portal port-forward svc/wg-portal $PORT:8888 >/dev/null 2>&1 &
pf=$!
cleanup() {
	podman rm -f "$run-a" "$run-b" >/dev/null 2>&1 || true
	for id in "${peers[@]}"; do api -X DELETE "$B/peer/by-id/$(jq -rn --arg s "$id" '$s|@uri')" >/dev/null || true; done
	kill $pf 2>/dev/null || true
	rm -rf "$tmp"
}
trap cleanup EXIT
printf 'user = "%s:%s"\n' "$WGP_ADMIN_USER" "$WGP_ADMIN_API_TOKEN" > "$tmp/auth"; chmod 600 "$tmp/auth"
api() { curl -sS -f -K "$tmp/auth" -H 'Content-Type: application/json' "$@"; }
B=http://127.0.0.1:$PORT/api/v1
for _ in $(seq 10); do api "$B/interface/all" >/dev/null 2>&1 && break; sleep 1; done

# A device of test-user, and its wg-quick config.
device() { # name -> config file
	local id
	id=$(api "$B/peer/prepare/$IFACE" | jq --arg n "$run-$1" '.DisplayName=$n | .UserIdentifier="test-user" | .Notes="vpn-isolation.sh, deleted after the test"' |
		api -X POST "$B/peer/new" -d @- | jq -r .Identifier)
	peers+=("$id")
	api -G "$B/provisioning/data/peer-config" --data-urlencode "PeerId=$id" > "$tmp/$1.conf"
}
# Starts a container with the device's tunnel up; extra routes for A.
client() { # name routes...
	local n=$1; shift
	local addr; addr=$(sed -n 's/^Address *= *//p' "$tmp/$n.conf" | cut -d, -f1)
	tr -d '\r' < "$tmp/$n.conf" | grep -vE '^(Address|DNS|MTU|Table|PreUp|PostUp|PreDown|PostDown) *=' > "$tmp/$n.wg"
	podman run -d --name "$run-$n" --cap-add NET_ADMIN --entrypoint sh -v "$tmp/$n.wg:/wg.conf:ro,Z" "$IMG" -c 'sleep 900' >/dev/null
	podman exec "$run-$n" sh -c "ip link add wg0 type wireguard && wg setconf wg0 /wg.conf && ip addr add $addr dev wg0 && ip link set wg0 up && ip route replace 10.77.0.0/24 dev wg0"
	if [ $# -gt 0 ]; then
		local srv; srv=$(podman exec "$run-$n" wg show wg0 peers | head -1)
		podman exec "$run-$n" sh -c "wg set wg0 peer $srv allowed-ips $(IFS=,; echo "10.77.0.0/24,$*") && for r in $*; do ip route add \$r dev wg0; done"
	fi
	echo "${addr%/*}"
}

device a; device b
vm_pod=$(kubectl -n monitoring get pod vmsingle-0 -o jsonpath='{.status.podIP}')
redis=$(kubectl -n llm get svc redis -o jsonpath='{.spec.clusterIP}')
grafana=$(kubectl -n monitoring get svc grafana -o jsonpath='{.spec.clusterIP}')
upstream=${LLM_UPSTREAM_URL#*://}; upstream_ip=${upstream%%:*}; upstream_port=${upstream##*:}
ip_b=$(client b)
podman exec -d "$run-b" sh -c 'while :; do echo device-b | nc -l -p 8000; done' >/dev/null
ip_a=$(client a 10.244.0.0/16 10.96.0.0/12 10.123.0.0/24 1.1.1.1/32 "$upstream_ip/32")
for n in a b; do   # wg-portal adds new devices to the interface within seconds; wait for each handshake
	for i in $(seq 30); do
		podman exec "$run-$n" ping -c 1 -W 1 10.77.0.1 >/dev/null 2>&1 || true
		[ "$(podman exec "$run-$n" wg show wg0 latest-handshakes | awk '{print $2}')" != 0 ] && break
		[ "$i" = 30 ] && { echo "device $n: no WireGuard handshake in 30 s"; exit 2; }
	done
done

fails=0
probe() { # want(open|closed) label command...
	local want=$1 label=$2; shift 2
	local got=closed
	if timeout 8 "$@" >/dev/null 2>&1; then got=open; fi
	local mark=ok; [ "$got" = "$want" ] || { mark=FAIL; fails=$((fails + 1)); }
	printf '%-4s %-62s %s (want %s)\n' "$mark" "$label" "$got" "$want"
}
echo "device A $ip_a, device B $ip_b (listening on 0.0.0.0:8000)"
probe open   "A -> gateway 10.77.0.1:443 (Envoy: auth.$DOMAIN)" podman exec "$run-a" curl -sk -o /dev/null --max-time 6 --resolve "auth.$DOMAIN:443:10.77.0.1" "https://auth.$DOMAIN/-/health/live/"
probe open   "A -> ping gateway 10.77.0.1" podman exec "$run-a" ping -c 1 -W 3 10.77.0.1
probe closed "A -> device B $ip_b:8000 (TCP)" podman exec "$run-a" sh -c "nc -w 4 $ip_b 8000 </dev/null | grep -q device-b"
probe closed "A -> ping device B $ip_b" podman exec "$run-a" ping -c 1 -W 3 "$ip_b"
probe closed "A -> pod IP $vm_pod:8428 (VictoriaMetrics)" podman exec "$run-a" curl -s -o /dev/null --max-time 5 "http://$vm_pod:8428/health"
probe closed "A -> ClusterIP $redis:6379 (Redis)" podman exec "$run-a" sh -c "printf 'PING\r\n' | nc -w 4 $redis 6379 | grep -qE 'PONG|NOAUTH'"
probe closed "A -> ClusterIP $grafana:80 (Grafana)" podman exec "$run-a" curl -s -o /dev/null --max-time 5 "http://$grafana/api/health"
probe closed "A -> node 10.77.0.1:10250 (kubelet)" podman exec "$run-a" nc -z -w 4 10.77.0.1 10250
probe closed "A -> node 10.123.0.2:6443 (Kubernetes API)" podman exec "$run-a" nc -z -w 4 10.123.0.2 6443
probe closed "A -> host 10.123.0.1:22" podman exec "$run-a" nc -z -w 4 10.123.0.1 22
probe closed "A -> ping host 10.123.0.1" podman exec "$run-a" ping -c 1 -W 3 10.123.0.1
probe closed "A -> internet 1.1.1.1:443 through the tunnel" podman exec "$run-a" nc -z -w 4 1.1.1.1 443
probe closed "A -> admins' network $upstream_ip:$upstream_port (LLM upstream)" podman exec "$run-a" nc -z -w 4 "$upstream_ip" "$upstream_port"
probe closed "pod (desks) -> device B $ip_b:8000 (new connection)" kubectl -n desks exec deploy/desks -c desks -- sh -c "nc -w 4 $ip_b 8000 </dev/null | grep -q device-b"
echo "$fails unexpected"
if [ "$fails" != 0 ] && [ -n "${DEBUG:-}" ]; then
	for n in a b; do echo "--- device $n"; podman exec "$run-$n" sh -c 'ip route; wg show wg0 | grep -vE "key|peer:"'; done
fi
[ "$fails" = 0 ]
