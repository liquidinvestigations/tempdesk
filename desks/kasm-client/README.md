# desks/kasm-client

The KasmVNC web client that desks serves at `/d/<id>/vnc/`. [build.sh](build.sh) (run by
[../build.sh](../build.sh)) checks out kasmtech/noVNC at `402c0c59`, the client KasmVNC 1.5.2 bundles, applies
the patches below, and builds it with `npm ci` from [package-lock.json](package-lock.json) in a pinned Node
image. The lockfile resolves the dependencies as of the 1.5.2 release (`npm install --before=2026-10-24T23:59:59Z`).
Without the patches the build is byte-identical to the client in the 1.5.2 .deb.

| Patch | What |
|---|---|
| 0001, 0002 | [kasmtech/noVNC#237](https://github.com/kasmtech/noVNC/pull/237) (open upstream), without its tests. Rects dropped before reaching the canvas are asked for again, and a full frame queue waits for the oldest frame's decodes instead of discarding them. Without it, areas stay stale or black after a burst of updates, more often at high resolutions. |
| 0003 | ours: the client asks for at most 3.0 megapixels (`MAX_SCREEN_PIXELS` in `core/display.js`), keeping the window's aspect ratio; the browser scales the picture up. A size the server sets itself is shown as it is. Only the client enforces it: the server accepts any size. |

To change a patch: check out `402c0c59`, `git am` the patches, commit, and
`git format-patch --no-signature --zero-commit 402c0c59..HEAD` into this directory.
