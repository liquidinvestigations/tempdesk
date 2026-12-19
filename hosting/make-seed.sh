#!/bin/sh
# Builds the NoCloud seed (ISO 9660, volume label "cidata") of the tempdesk root VM:
#   user-data      = the Talos machine config (secret: keep the ISO mode 600)
#   meta-data      = instance id + hostname
#   network-config = static address of the VM on br-tempdesk (v2), matched by MAC
# Usage: make-seed.sh <tempdesk.env> <controlplane.yaml> <out.iso>      (needs xorriso)
set -eu
. "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cfg=$2 out=$3
gw=${TD_BRIDGE_ADDR%/*}
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
umask 077
cp "$cfg" "$d/user-data"
printf 'instance-id: tempdesk-root\nlocal-hostname: tempdesk-root\n' > "$d/meta-data"
cat > "$d/network-config" <<NET
version: 2
ethernets:
  eth0:
    match:
      macaddress: "$TD_VM_MAC"
    addresses: [$TD_VM_IP/24]
    gateway4: $gw
    nameservers:
      addresses: [1.1.1.1, 9.9.9.9]
NET
xorriso -as mkisofs -quiet -output "$out" -volid cidata -joliet -rock "$d/user-data" "$d/meta-data" "$d/network-config"
chmod 600 "$out"
echo "seed: $out"
