#!/bin/bash
# Creates (once) the tempdesk WireGuard server interface in wg-portal and a peer of wg-portal's local admin,
# and writes the peer's wg-quick config. Idempotent. Uses the wg-portal REST API through a kubectl
# port-forward with the admin API token of platform.env. platform/install.sh runs it.
#   platform/wg/setup.sh [peer-name] [out.conf]      default: install-admin, <DEPLOYMENT_DIR>/wg-admin.conf
set -euo pipefail
. "$(dirname "$0")/../config.sh"
set -a; . "$D/platform.env"; set +a
IFACE=wg-tempdesk
ADDR=10.77.0.1/24
NET=10.77.0.0/24
GW=10.77.0.1/32   # the devices' AllowedIPs: they route (and accept) only Envoy's address, not each other
ENDPOINT=$WG_ENDPOINT
PEER=${1:-install-admin}
OUT=${2:-$D/wg-admin.conf}
PORT=18888

kubectl -n wg-portal port-forward svc/wg-portal $PORT:8888 >/dev/null 2>&1 &
pf=$!; trap 'kill $pf 2>/dev/null' EXIT
auth=$(mktemp); trap 'kill $pf 2>/dev/null; rm -f "$auth"' EXIT; chmod 600 "$auth"
printf 'user = "%s:%s"\n' "$WGP_ADMIN_USER" "$WGP_ADMIN_API_TOKEN" > "$auth"
api() { curl -sS -f -K "$auth" -H 'Content-Type: application/json' "$@"; }
B=http://127.0.0.1:$PORT/api/v1
for _ in 1 2 3 4 5 6 7 8 9 10; do api "$B/interface/all" >/dev/null 2>&1 && break; sleep 1; done

if ! api "$B/interface/all" | jq -e --arg i "$IFACE" 'any(.[]; .Identifier == $i)' >/dev/null; then
	api "$B/interface/prepare" |
		jq --arg i "$IFACE" --arg a "$ADDR" --arg n "$NET" --arg g "$GW" --arg e "$ENDPOINT" \
		   '.Identifier=$i | .DisplayName="tempdesk" | .Mode="server" | .ListenPort=51820 | .Addresses=[$a]
		    | .PeerDefNetwork=[$n] | .PeerDefAllowedIPs=[$g] | .PeerDefEndpoint=$e | .PeerDefPersistentKeepalive=25
		    | .PeerDefDns=[] | .SaveConfig=false | .Disabled=false' |
		api -X POST "$B/interface/new" -d @- | jq -r '"interface \(.Identifier) created, public key \(.PublicKey)"'
else
	echo "interface $IFACE exists"
fi
# Installations before 2026-12: devices routed the whole 10.77.0.0/24. Narrow the default and every device
# to the gateway (their people download the config again; wg-guard blocks device-to-device traffic anyway).
iface=$(api "$B/interface/by-id/$IFACE")
if [ "$(jq -c .PeerDefAllowedIPs <<<"$iface")" != "[\"$GW\"]" ]; then
	jq --arg g "$GW" '.PeerDefAllowedIPs=[$g]' <<<"$iface" | api -X PUT "$B/interface/by-id/$IFACE" -d @- >/dev/null
	echo "interface $IFACE: new devices get AllowedIPs $GW"
fi
api "$B/peer/by-interface/$IFACE" | jq -c --arg g "$GW" '.[] | select(.AllowedIPs.Value != [$g])' |
	while read -r p; do
		id=$(jq -r .Identifier <<<"$p")
		jq --arg g "$GW" '.AllowedIPs.Value=[$g]' <<<"$p" |
			api -X PUT "$B/peer/by-id/$(jq -rn --arg s "$id" '$s|@uri')" -d @- >/dev/null
		echo "device $(jq -r .DisplayName <<<"$p") ($(jq -r .UserIdentifier <<<"$p")): AllowedIPs $GW"
	done

pid=$(api "$B/peer/by-interface/$IFACE" | jq -r --arg p "$PEER" 'first(.[] | select(.DisplayName == $p) | .Identifier) // empty')
if [ -z "$pid" ]; then
	pid=$(api "$B/peer/prepare/$IFACE" |
		jq --arg p "$PEER" --arg u "$WGP_ADMIN_USER" '.DisplayName=$p | .UserIdentifier=$u | .Notes="admin access (tempdesk WG subnet only)"' |
		api -X POST "$B/peer/new" -d @- | jq -r '.Identifier')
	echo "peer $PEER created"
else
	echo "peer $PEER exists"
fi
(umask 077; api -G "$B/provisioning/data/peer-config" --data-urlencode "PeerId=$pid" > "$OUT.new") && mv "$OUT.new" "$OUT"
chmod 600 "$OUT"
echo "config: $OUT ($(grep -E '^(Address|AllowedIPs|Endpoint)' "$OUT" | tr '\n' ' '))"
