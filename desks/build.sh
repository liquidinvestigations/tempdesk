#!/bin/sh
# Builds the desks image from the committed desks/ tree and pushes it.
# Usage: desks/build.sh [tag]   (default tag: d-<last commit that changed desks/ other than its docs>, -dirty with uncommitted changes)
# Inputs: the verified Firecracker release of guest/fetch.sh, and the KasmVNC web client built by
# kasm-client/build.sh (KasmVNC 1.5.2's client with our patches).
set -eu
. "$(dirname "$0")/../platform/config.sh"
repo=$root
. "$repo/guest/versions.env"
sha=$(git -C "$repo" log -1 --format=%h --abbrev=7 -- desks ':!*.md')
dirty=$(git -C "$repo" status --porcelain -- desks | grep -q . && echo -dirty || true)
tag=${1:-d-$sha$dirty}
img=$REGISTRY/tempdesk/desks:$tag
ctx=$repo/tmp/desks-build
rm -rf "$ctx"; mkdir -p "$ctx/bin" "$ctx/kasm-www" "$ctx/client"
fc=$repo/tmp/guest-dl/firecracker/$(basename "$FIRECRACKER_URL")
echo "$FIRECRACKER_SHA256  $fc" | sha256sum -c - >/dev/null
v=$(basename "$FIRECRACKER_URL" | sed 's/^firecracker-\(v[0-9.]*\)-x86_64.tgz$/\1/')
tar -xzf "$fc" -C "$ctx/bin" --strip-components=1 "release-$v-x86_64/firecracker-$v-x86_64" "release-$v-x86_64/jailer-$v-x86_64"
mv "$ctx/bin/firecracker-$v-x86_64" "$ctx/bin/firecracker"; mv "$ctx/bin/jailer-$v-x86_64" "$ctx/bin/jailer"
sh "$repo/desks/kasm-client/build.sh" "$ctx/client" "$ctx/kasm-www"
rm -rf "$ctx/client"
(cd "$repo" && git ls-files -co --exclude-standard desks | tar -cf - -T -) | tar -xf - -C "$ctx" && mv "$ctx/desks" "$ctx/src"
podman build -q -t "$img" -f "$ctx/src/Containerfile" "$ctx"
podman push -q --authfile "$D/registry-auth.json" "$img"
echo "$img"
