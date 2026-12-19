#!/bin/sh
# Builds the tempdesk guest kernel (uncompressed vmlinux for Firecracker) in a Debian 13 container.
# Inputs: tmp/guest-dl/{kernel,fc-kconfig} (guest/fetch.sh). Output: tmp/guest-out/vmlinux + vmlinux.config
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
. "$repo/guest/versions.env"
out=$repo/tmp/guest-out; src=$repo/tmp/guest-build/kernel; mkdir -p "$out" "$src"
podman run --rm -v "$repo:/repo:ro" -v "$src:/src" -v "$out:/out" -w /src "$DEBIAN_IMAGE" sh -euc "
  apt-get update -qq && apt-get install -y -qq --no-install-recommends \
    build-essential bc bison flex libelf-dev libssl-dev xz-utils cpio python3 >/dev/null
  [ -d linux-$KERNEL_VERSION ] || tar -xJf /repo/tmp/guest-dl/kernel/linux-$KERNEL_VERSION.tar.xz
  cd linux-$KERNEL_VERSION
  cp /repo/tmp/guest-dl/fc-kconfig/microvm-kernel-ci-x86_64-6.18.config .config
  scripts/kconfig/merge_config.sh -m .config /repo/guest/kernel/tempdesk.config >/dev/null
  make olddefconfig >/dev/null
  for o in CRYPTO_ZSTD ZSWAP_COMPRESSOR_DEFAULT_ZSTD VMGENID VIRTIO_VSOCKETS OVERLAY_FS BLK_DEV_DM DM_CRYPT ZSWAP CRYPTO_XTS; do
    grep -q \"^CONFIG_\$o=y\" .config || { echo \"missing CONFIG_\$o\"; exit 1; }; done
  ! grep -q '^CONFIG_ZRAM=' .config || { echo 'zram still on'; exit 1; }
  make -j\$(nproc) vmlinux >/dev/null
  cp vmlinux /out/vmlinux && cp .config /out/vmlinux.config
"
ls -la "$out/vmlinux"; sha256sum "$out/vmlinux"
