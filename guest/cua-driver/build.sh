#!/bin/sh
# Builds the Linux computer-use driver of the desk's agent app (Interpreter Workstation).
# The app's Linux packages do not ship it (electron-builder.yml copies cua-driver only for macOS), so
# it is built here from the exact interpreter-cua commit that the app release pins as a submodule.
# Inputs: tmp/guest-dl/cua/ (guest/fetch.sh). Output: tmp/guest-out/cua-driver
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
. "$repo/guest/versions.env"
out=$repo/tmp/guest-out; work=$repo/tmp/guest-build/cua; mkdir -p "$out" "$work"
rm -rf "$work/src"; mkdir "$work/src"
tar -xzf "$repo/tmp/guest-dl/cua/$(basename "$CUA_URL").tar.gz" -C "$work/src" --strip-components=1
mkdir -p "$work/cargo-home" "$work/target"
podman run --rm -v "$work/src:/src:ro" -v "$work/target:/target" -v "$work/cargo-home:/usr/local/cargo/registry" \
  -e CARGO_TARGET_DIR=/target -e RUSTUP_TOOLCHAIN=1.97.1 -w /src/libs/cua-driver/rust "$RUST_IMAGE" sh -euc '
    apt-get update -qq && apt-get install -y -qq --no-install-recommends pkg-config libx11-dev libxi-dev libxtst-dev \
      libxkbcommon-dev libdbus-1-dev >/dev/null
    cargo build --locked --release -p cua-driver --bin cua-driver
    strip /target/release/cua-driver'
install -m 0755 "$work/target/release/cua-driver" "$out/cua-driver"
ls -la "$out/cua-driver"
