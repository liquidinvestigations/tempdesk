#!/bin/sh
# Builds the guest from guest/ as committed at a commit (default HEAD) in a clean worktree, and pushes it as
# the OCI artifact registry.<DOMAIN>/tempdesk/guest:g<commit> (vmlinux + rootfs.ext4.zst).
# desks pulls it and builds the warm snapshot on the node. Usage: desks/guest-push.sh [commit]
# A worktree that already has tmp/guest-out/{vmlinux,cua-driver,oiw/app.asar} reuses them; otherwise they are built.
set -eu
. "$(dirname "$0")/../platform/config.sh"
repo=$root
# The tag names the last commit that changed guest/ other than its docs (other commits keep the same artifact).
c=$(git -C "$repo" log -1 --format=%h --abbrev=7 "${1:-HEAD}" -- guest ':!*.md')
w=$repo/tmp/guest-src/$c
[ -d "$w" ] || git -C "$repo" worktree add --detach "$w" "$c" >/dev/null
mkdir -p "$w/tmp/guest-out"
ln -sfn "$repo/tmp/guest-dl" "$w/tmp/guest-dl"
(cd "$w" && sh guest/fetch.sh >/dev/null)
[ -s "$w/tmp/guest-out/vmlinux" ] || (cd "$w" && sh guest/kernel/build.sh)
[ -s "$w/tmp/guest-out/cua-driver" ] || (cd "$w" && sh guest/cua-driver/build.sh)
[ -s "$w/tmp/guest-out/oiw/app.asar" ] || (cd "$w" && sh guest/oiw/build.sh)
(cd "$w" && sh guest/rootfs/build.sh)
o=$w/tmp/guest-out
zstd -q -T0 -6 -f "$o/rootfs.ext4" -o "$o/rootfs.ext4.zst"
sha256sum "$o/vmlinux" "$o/rootfs.ext4" | sed "s#$o/##" > "$o/SHA256SUMS"
ref=$REGISTRY/tempdesk/guest:g$c
cd "$o"
oras push --registry-config "$D/registry-auth.json" \
  --artifact-type application/vnd.tempdesk.guest.v1 \
  --annotation "org.opencontainers.image.revision=$(git -C "$repo" rev-parse "$c")" \
  --annotation "org.opencontainers.image.source=guest/" \
  "$ref" vmlinux:application/vnd.tempdesk.guest.kernel.v1 rootfs.ext4.zst:application/vnd.tempdesk.guest.rootfs.v1+zstd \
  SHA256SUMS:text/plain
echo "$ref"
