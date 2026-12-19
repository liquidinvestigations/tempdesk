#!/bin/sh
# Builds the desks image from the committed desks/ tree and pushes it.
# Usage: desks/build.sh [tag]   (default tag: d-<last commit that changed desks/ other than its docs>, -dirty with uncommitted changes)
# Inputs are the verified downloads of guest/fetch.sh (Firecracker release, KasmVNC .deb).
set -eu
. "$(dirname "$0")/../platform/config.sh"
repo=$root
. "$repo/guest/versions.env"
sha=$(git -C "$repo" log -1 --format=%h --abbrev=7 -- desks ':!*.md')
dirty=$(git -C "$repo" status --porcelain -- desks | grep -q . && echo -dirty || true)
tag=${1:-d-$sha$dirty}
img=$REGISTRY/tempdesk/desks:$tag
ctx=$repo/tmp/desks-build
rm -rf "$ctx"; mkdir -p "$ctx/bin" "$ctx/kasm-www" "$ctx/deb"
fc=$repo/tmp/guest-dl/firecracker/$(basename "$FIRECRACKER_URL")
echo "$FIRECRACKER_SHA256  $fc" | sha256sum -c - >/dev/null
v=$(basename "$FIRECRACKER_URL" | sed 's/^firecracker-\(v[0-9.]*\)-x86_64.tgz$/\1/')
tar -xzf "$fc" -C "$ctx/bin" --strip-components=1 "release-$v-x86_64/firecracker-$v-x86_64" "release-$v-x86_64/jailer-$v-x86_64"
mv "$ctx/bin/firecracker-$v-x86_64" "$ctx/bin/firecracker"; mv "$ctx/bin/jailer-$v-x86_64" "$ctx/bin/jailer"
kd=$repo/tmp/guest-dl/kasmvnc/$(basename "$KASMVNC_URL")
echo "$KASMVNC_SHA256  $kd" | sha256sum -c - >/dev/null
(cd "$ctx/deb" && ar x "$kd" && mkdir root && tar -xf data.tar.* -C root ./usr/share/kasmvnc/www)
cp -a "$ctx/deb/root/usr/share/kasmvnc/www/." "$ctx/kasm-www/"
rm -rf "$ctx/deb"
(cd "$repo" && git ls-files -co --exclude-standard desks | tar -cf - -T -) | tar -xf - -C "$ctx" && mv "$ctx/desks" "$ctx/src"
podman build -q -t "$img" -f "$ctx/src/Containerfile" "$ctx"
podman push -q --authfile "$D/registry-auth.json" "$img"
echo "$img"
