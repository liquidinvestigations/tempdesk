#!/bin/sh
# Builds the KasmVNC web client that desks serves: kasmtech/noVNC at the commit KasmVNC 1.5.2 bundles, with
# the patches of this directory, built with npm ci from package-lock.json in a pinned Node image.
# Usage: desks/kasm-client/build.sh <work dir> <output dir>
# The lockfile resolves the dependencies as of the 1.5.2 release (npm install --before=2026-10-24T23:59:59Z):
# without the patches, this build is byte-identical to the client in the 1.5.2 .deb (assets/ui-DKMQOe2K.js).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=$1 out=$2
NOVNC_REPO=https://github.com/kasmtech/noVNC.git
NOVNC_COMMIT=402c0c59d62424ff110bad8f14682deec7d4c780   # the kasmweb submodule of KasmVNC v1.5.2
NODE_IMAGE=docker.io/library/node@sha256:315dfd2667ee8871f17e3ff68ceb3712a85c42f50356853103d1d341e7b5fb70  # node:24-alpine, Node 24.24.0
src=$work/novnc
mkdir -p "$src" "$out"
git -C "$src" init -q
git -C "$src" fetch -q --depth 1 "$NOVNC_REPO" "$NOVNC_COMMIT"
git -C "$src" -c advice.detachedHead=false checkout -q --force FETCH_HEAD
[ "$(git -C "$src" rev-parse HEAD)" = "$NOVNC_COMMIT" ]
git -C "$src" clean -qfdx
for p in "$here"/*.patch; do git -C "$src" apply --whitespace=nowarn "$p"; done
cp "$here/package-lock.json" "$src/"
podman run --rm --network=host -v "$src:/src:Z" -w /src "$NODE_IMAGE" \
	sh -c 'npm ci --no-audit --no-fund --ignore-scripts --loglevel=error >/dev/null && npm run build >/dev/null'
cp -a "$src/dist/." "$out/"
grep -q onrectslost "$out"/assets/ui-*.js
