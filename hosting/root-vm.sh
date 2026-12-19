#!/bin/sh
# Starts and stops the tempdesk root VM (Talos) with QEMU/KVM. Run by tempdesk-root-vm.service.
set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
. /etc/tempdesk/tempdesk.env

case "${1:-start}" in
start)
	mkdir -p "$(dirname "$TD_QMP")" "$(dirname "$TD_SERIAL_LOG")"
	ip link show "$TD_TAP" >/dev/null 2>&1 || ip tuntap add dev "$TD_TAP" mode tap
	ip link set "$TD_TAP" master "$TD_BRIDGE" up
	seed=
	[ -f "$TD_SEED" ] && seed="-drive file=$TD_SEED,if=virtio,format=raw,readonly=on,media=disk"
	# shellcheck disable=SC2086
	exec qemu-system-x86_64 \
		-name tempdesk-root,process=tempdesk-root \
		-machine q35,accel=kvm -cpu host -smp "$TD_CPUS" -m "$TD_MEM" \
		-nodefaults -no-user-config -display none -vga none \
		-drive file="$TD_LV",if=none,id=root,format=raw,cache=none,aio=native,discard=unmap \
		-device virtio-blk-pci,drive=root,bootindex=1 \
		$seed \
		-netdev tap,id=n0,ifname="$TD_TAP",script=no,downscript=no,vhost=on \
		-device virtio-net-pci,netdev=n0,mac="$TD_VM_MAC" \
		-device virtio-rng-pci \
		-chardev file,id=ser0,path="$TD_SERIAL_LOG",append=on -serial chardev:ser0 \
		-qmp unix:"$TD_QMP",server=on,wait=off
	;;
stop)
	# ACPI power button: Talos shuts down cleanly. systemd kills QEMU after TimeoutStopSec.
	MAINPID="${2:-}"
	printf '{"execute":"qmp_capabilities"}\n{"execute":"system_powerdown"}\n' |
		socat - UNIX-CONNECT:"$TD_QMP" >/dev/null 2>&1 || true
	if [ -n "$MAINPID" ]; then
		while kill -0 "$MAINPID" 2>/dev/null; do sleep 1; done
	fi
	;;
cleanup)
	ip link del "$TD_TAP" 2>/dev/null || true
	;;
esac
