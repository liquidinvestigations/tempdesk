#!/bin/sh
# Installs the host part of the tempdesk root VM (Debian or Ubuntu with KVM). Idempotent. As root, from a copy
# of this directory on the host:
#   sudo sh install-host.sh tempdesk.env        (your copy of tempdesk.env.example; later runs may omit it)
# It adds its own nftables table and systemd units, and changes no other firewall or service of the host.
set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
here=$(cd "$(dirname "$0")" && pwd)
envfile=${1:-/etc/tempdesk/tempdesk.env}
[ -f "$envfile" ] || { echo "usage: install-host.sh <tempdesk.env> (a filled-in copy of tempdesk.env.example)"; exit 1; }
[ -e /dev/kvm ] || { echo "no /dev/kvm: enable virtualization (and nested virtualization if this host is a VM)"; exit 1; }

need=
for p in qemu-system-x86 qemu-utils socat xorriso xz-utils; do
	dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'install ok installed' || need="$need $p"
done
# shellcheck disable=SC2086
[ -z "$need" ] || { apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends $need; }

install -d -m 755 /etc/tempdesk /usr/local/libexec/tempdesk /var/log/tempdesk
install -d -m 700 /var/lib/tempdesk
[ "$envfile" -ef /etc/tempdesk/tempdesk.env ] || install -m 644 "$envfile" /etc/tempdesk/tempdesk.env
install -m 755 "$here/tempdesk-net.sh" "$here/root-vm.sh" /usr/local/libexec/tempdesk/
install -m 644 "$here/tempdesk-net.service" "$here/tempdesk-root-vm.service" /etc/systemd/system/
install -m 644 "$here/tempdesk-logrotate" /etc/logrotate.d/tempdesk
printf 'net.ipv4.ip_forward = 1\n' > /etc/sysctl.d/60-tempdesk.conf

/usr/local/libexec/tempdesk/tempdesk-net.sh check
systemctl daemon-reload
systemctl enable tempdesk-net.service
# Start once, then re-apply in place: a restart would delete the bridge under a running VM.
systemctl start tempdesk-net.service
/usr/local/libexec/tempdesk/tempdesk-net.sh up
# The VM unit is enabled here but started only once the disk and the seed exist (docs/install.md).
systemctl enable tempdesk-root-vm.service
if [ -b "$(. /etc/tempdesk/tempdesk.env; echo "$TD_LV")" ] && [ -f /var/lib/tempdesk/seed.iso ]; then
	systemctl is-active -q tempdesk-root-vm.service || systemctl start tempdesk-root-vm.service
fi
echo "tempdesk host part installed"
