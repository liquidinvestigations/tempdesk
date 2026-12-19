#!/bin/sh
# Downloads the Talos nocloud image of the Image Factory, checks it against the GitHub release,
# and writes it to the root VM's LV (TD_LV of /etc/tempdesk/tempdesk.env). Run as root on the host. Idempotent up to the write: the write
# happens only with --write, and refuses if the LV already holds a Talos STATE partition.
#
# The factory publishes no checksum for its disk images. What is checked:
#   - the kernel /A/vmlinuz in the BOOT partition == vmlinuz-amd64 of the release sha256sum.txt;
#   - the factory initramfs unpacks to the same file tree as the release initramfs-amd64.xz
#     (sha256-checked). The cpio metadata differs, the files don't;
#   - grub.cfg is printed for review. The xz file's sha256 is pinned below once reviewed.
set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
VER=v1.14.8
SCHEMATIC=376567988ad370138ad8b2698212367b8edcb69b5fd68c80be1f2ec7d603b4ba   # no extensions
PINNED_XZ_SHA256=6aae235523bd899249e82e1ba4a615177e4523983f4e892fb655e87e0342ae95
. /etc/tempdesk/tempdesk.env
LV=$TD_LV
DL=${DL:-/var/lib/tempdesk/dl-talos-$VER}

install -d -m 700 "$DL"; cd "$DL"
[ -f nocloud-amd64.raw.xz ] || curl -sSfLo nocloud-amd64.raw.xz "https://factory.talos.dev/image/$SCHEMATIC/$VER/nocloud-amd64.raw.xz"
curl -sSfLo sha256sum.txt "https://github.com/siderolabs/talos/releases/download/$VER/sha256sum.txt"
[ -f initramfs-amd64.xz ] || curl -sSfLO "https://github.com/siderolabs/talos/releases/download/$VER/initramfs-amd64.xz"
grep ' initramfs-amd64.xz$' sha256sum.txt | sha256sum -c -
echo "$PINNED_XZ_SHA256  nocloud-amd64.raw.xz" | sha256sum -c -
[ -f nocloud-amd64.raw ] || xz -dk nocloud-amd64.raw.xz

loop=$(losetup -rPf --show nocloud-amd64.raw)
mnt=$(mktemp -d)
trap 'umount "$mnt" 2>/dev/null; losetup -d "$loop"; rm -rf "$mnt" x-release x-factory' EXIT
mount -o ro "${loop}p3" "$mnt"     # BOOT (xfs): grub.cfg, A/vmlinuz, A/initramfs.xz
k=$(sha256sum "$mnt/A/vmlinuz" | cut -d' ' -f1)
grep -q "^$k  vmlinuz-amd64\$" sha256sum.txt || { echo "kernel does not match the release"; exit 1; }
echo "kernel OK ($k)"
rm -rf x-release x-factory; mkdir x-release x-factory
(cd x-release && zstd -dc ../initramfs-amd64.xz | cpio -id --quiet)
(cd x-factory && zstd -dc "$mnt/A/initramfs.xz" | cpio -id --quiet)
diff -r x-release x-factory >/dev/null || { echo "initramfs tree differs from the release"; exit 1; }
echo "initramfs tree OK"
grep '^ *linux ' "$mnt/grub/grub.cfg"

[ "${1:-}" = --write ] || { echo "verified; rerun with --write to write $LV"; exit 0; }
lvs "$TD_VG/$TD_LV_NAME" >/dev/null 2>&1 || lvcreate -y -n "$TD_LV_NAME" -L "$TD_DISK_SIZE" "$TD_VG"
if blkid -t PARTLABEL=STATE -o device "$LV"* 2>/dev/null | grep -q . || \
   [ "$(sfdisk -l "$LV" 2>/dev/null | grep -c 'Linux filesystem')" -gt 2 ]; then
	echo "$LV already holds an installed Talos; not overwriting"; exit 1
fi
dd if=nocloud-amd64.raw of="$LV" bs=4M oflag=direct conv=fsync status=none
echo "written to $LV"
