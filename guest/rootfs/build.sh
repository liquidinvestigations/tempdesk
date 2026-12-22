#!/bin/sh
# Builds the guest rootfs with rootless podman and turns it into a read-only ext4 image.
# Inputs: tmp/guest-dl (guest/fetch.sh), tmp/guest-out/cua-driver (guest/cua-driver/build.sh),
# tmp/guest-out/oiw/app.asar (guest/oiw/build.sh). Output: tmp/guest-out/rootfs.ext4
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
. "$repo/guest/versions.env"
out=$repo/tmp/guest-out; work=$repo/tmp/guest-build/rootfs; mkdir -p "$out" "$work"
podman build --build-arg DEBIAN_IMAGE="$DEBIAN_IMAGE" --build-arg NODE_VERSION="$NODE_VERSION" --build-arg PYTOOLS="$PYTOOLS" \
  --build-arg PYTOOLS_EXCLUDE_NEWER="$PYTOOLS_EXCLUDE_NEWER" \
  --build-arg PLAYWRIGHT_MCP_VERSION="$PLAYWRIGHT_MCP_VERSION" --build-arg PATCHRIGHT_VERSION="$PATCHRIGHT_VERSION" -v "$repo/tmp/guest-dl:/dl:ro" \
  -v "$out/cua-driver:/built/cua-driver:ro" -v "$out/oiw/app.asar:/built/app.asar:ro" \
  --build-arg OIW_ASAR_SHA256="$(sha256sum "$out/oiw/app.asar" | cut -d' ' -f1)" \
  -t localhost/tempdesk-rootfs:latest -f "$repo/guest/rootfs/Containerfile" "$repo/guest"
podman rm -f tempdesk-rootfs-export >/dev/null 2>&1 || true
podman create --name tempdesk-rootfs-export localhost/tempdesk-rootfs:latest /bin/true >/dev/null
podman export tempdesk-rootfs-export -o "$work/rootfs.tar"
podman rm tempdesk-rootfs-export >/dev/null
# Inside the user namespace the files keep their in-image owners (root, desk), which mkfs.ext4 -d copies.
podman unshare sh -euc '
  w=$1; o=$2
  rm -rf "$w/root"; mkdir "$w/root"; tar -xpf "$w/rootfs.tar" -C "$w/root" --numeric-owner
  r=$w/root
  echo tempdesk > $r/etc/hostname
  printf "127.0.0.1 localhost\n127.0.1.1 tempdesk\n::1 localhost ip6-localhost ip6-loopback\n" > $r/etc/hosts
  grep -v "^#" $r/etc/tempdesk/hosts.block >> $r/etc/hosts
  rm -f $r/etc/resolv.conf; echo "nameserver 9.9.9.9" > $r/etc/resolv.conf
  mb=$(( $(du -sm "$r" | cut -f1) * 115 / 100 + 200 ))
  rm -f "$o/rootfs.ext4"
  mkfs.ext4 -q -F -L tempdesk-root -O ^has_journal -m 0 -d "$r" "$o/rootfs.ext4" ${mb}M
  rm -rf "$r"
' sh "$work" "$out"
ls -la "$out/rootfs.ext4"
