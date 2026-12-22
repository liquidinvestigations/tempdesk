#!/bin/sh
# Builds the desk's agent app (Interpreter Workstation) with tempdesk's patches. The release .deb stays the base:
# this rebuilds only its renderer (dist/) and Electron main/preload bundles (dist-electron/) from the source of the
# same tag, patched, with the release's official product config, and puts them into the release app.asar
# (repack-asar.mjs keeps every other entry and app.asar.unpacked as released). The Containerfile installs the
# .deb, then replaces /opt/Interpreter/resources/app.asar with the output.
#
# Patches:
#   tempdesk.patch             transcript items no longer shown twice during a turn (the 2.5 s history refresh
#                              skips the turn the live stream shows); failed tool groups/cards open once and can
#                              be closed; chat follows new content instantly (not smooth); any click in the
#                              composer box focuses the text; no app or oo-editors update checks; file previews
#                              on Linux (server/linuxThumbnails.ts: pdftoppm, LibreOffice, ffmpeg, type cards)
#   use-stick-to-bottom.patch  a scroll up (scrollbar drag, keys) leaves the bottom while the agent is working
#
# Inputs: tmp/guest-dl/oiw/ and tmp/guest-dl/oiw-src/ (guest/fetch.sh). Output: tmp/guest-out/oiw/app.asar
# Checks (typecheck and the tests of the patched files) run with: guest/oiw/build.sh --check
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
. "$repo/guest/versions.env"
check=${1:-}
out=$repo/tmp/guest-out/oiw; work=$repo/tmp/guest-build/oiw; mkdir -p "$out" "$work/pnpm-store"
podman unshare rm -rf "$work/src"; mkdir "$work/src"  # files made in the container belong to its users
tar -xzf "$repo/tmp/guest-dl/oiw-src/$(basename "$OIW_SRC_URL").tar.gz" -C "$work/src" --strip-components=1
podman run --rm -v "$work/src:/src" -v "$work/pnpm-store:/pnpm-store" -v "$repo/guest/oiw:/patches:ro" \
  -v "$repo/tmp/guest-dl/oiw:/deb:ro" -v "$out:/out" -w /src \
  -e CI=1 -e ELECTRON_SKIP_BINARY_DOWNLOAD=1 -e PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 -e PUPPETEER_SKIP_DOWNLOAD=1 \
  -e PNPM_VERSION="$OIW_PNPM_VERSION" -e DEB="$(basename "$OIW_URL")" -e CHECK="$check" "$OIW_BUILD_IMAGE" sh -euc '
    corepack enable && corepack prepare "pnpm@$PNPM_VERSION" --activate >/dev/null
    git apply --verbose /patches/tempdesk.patch
    pnpm config set store-dir /pnpm-store >/dev/null
    pnpm install --frozen-lockfile --reporter=append-only | tail -3
    git apply --verbose --directory="$(realpath --relative-to=. node_modules/use-stick-to-bottom)" /patches/use-stick-to-bottom.patch
    if [ "$CHECK" = --check ]; then
      npm install -g --silent bun@1.2.20
      pnpm typecheck
      bun test agent/components/ComposerArea.test.ts agent/components/prompt-kit/thread-messages.test.ts \
        agent/components/prompt-kit/tool-fallback.test.ts src/hooks/use-chat-reducer.test.ts src/hooks/use-chat.test.ts
      pnpm exec vitest run --config vitest.config.ts agent/components/ComposerArea.voice-while-working.ui.test.tsx \
        agent/components/composer/ agent/components/prompt-kit/thread-messages.virtualization.vitest.test.ts \
        agent/components/prompt-kit/tool-fallback.auto-collapse.ui.test.tsx src/hooks/use-chat.ui.test.tsx
    fi
    node scripts/with-distribution-config.mjs distribution/product.official.json -- \
      sh -c "pnpm run build:renderer && NODE_ENV=production node build-electron.mjs" >/tmp/build.log 2>&1 \
      || { tail -40 /tmp/build.log; exit 1; }
    mkdir /tmp/deb && dpkg-deb -x "/deb/$DEB" /tmp/deb
    node /patches/repack-asar.mjs /tmp/deb/opt/Interpreter/resources/app.asar /src /tmp/app.asar
    cp /tmp/app.asar /out/app.asar'
ls -la "$out/app.asar"
