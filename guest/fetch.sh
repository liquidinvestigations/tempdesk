#!/bin/sh
# Downloads every pinned input of guest/versions.env into tmp/guest-dl/<name>/ and checks it.
# An empty *_SHA256 prints the hash to pin (trust on first use) and stops.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
. "$repo/guest/versions.env"
dl=$repo/tmp/guest-dl
get() { # name url sha256 [file]
  d=$dl/$1; f=$d/${4:-$(basename "$2")}; mkdir -p "$d"
  [ -s "$f" ] || { curl -fsSL --retry 3 -o "$f.part" "$2" && mv "$f.part" "$f"; }
  if [ -z "$3" ]; then echo "PIN ME: $1 sha256 $(sha256sum "$f" | cut -d' ' -f1)"; exit 1; fi
  echo "$3  $f" | sha256sum -c - >/dev/null && echo "ok  $1"
}
get kernel     "$KERNEL_URL"      "$KERNEL_SHA256"
get fc-kconfig "$FC_KCONFIG_URL"  "$FC_KCONFIG_SHA256"
get firecracker "$FIRECRACKER_URL" "$FIRECRACKER_SHA256"
get kasmvnc    "$KASMVNC_URL"     "$KASMVNC_SHA256"
get oiw        "$OIW_URL"         "$OIW_SHA256"
get cua        "$CUA_URL"         "$CUA_SHA256" "$(basename "$CUA_URL").tar.gz"
get xptheme    "$XPTHEME_URL"     "$XPTHEME_SHA256" windows-xp.tar.gz
get brave      "$BRAVE_URL"         "$BRAVE_SHA256"
get brave      "$BRAVE_KEYRING_URL" "$BRAVE_KEYRING_SHA256"
get ubo        "$UBO_CRX_URL"       "$UBO_CRX_SHA256"
get ubo        "$UBO_XPI_URL"       "$UBO_XPI_SHA256"
