# guest

The desk image: a Firecracker microVM with Debian 13, XFCE in an XP-like look, KasmVNC, Brave and Firefox
ESR with uBlock Origin, LibreOffice, pandoc, ffmpeg, Python with venv and pip, research tools (ExifTool, c2patool,
yt-dlp, subfinder, maigret, sherlock, trafilatura, uv), and the Interpreter Workstation agent app. It boots
once on the node, settles, and is snapshotted. Every desk is a clone of that snapshot, given its own
identity, swap key and LLM key after the restore. What is in it and why:
[docs/architecture.md](../docs/architecture.md#the-guest).

| Path | What |
|---|---|
| [versions.env](versions.env), [fetch.sh](fetch.sh) | every pinned download with its sha256, and the script that fetches and checks them into `tmp/guest-dl/` |
| [kernel/](kernel/) | Linux longterm with Firecracker's CI config plus [tempdesk.config](kernel/tempdesk.config) |
| [cua-driver/](cua-driver/) | builds the agent app's Linux computer-use driver from source; [cua-driver-wrapper](cua-driver/cua-driver-wrapper) adapts it to the app |
| [oiw/](oiw/) | rebuilds the agent app's renderer and main bundles from the release's source with tempdesk's patches ([tempdesk.patch](oiw/tempdesk.patch): no doubled chat items, failed tool groups that close, chat scroll, composer focus, no update checks, file previews on Linux) and puts them into the release's app.asar ([build.sh](oiw/build.sh) lists them) |
| [rootfs/](rootfs/) | the [Containerfile](rootfs/Containerfile) and the files it adds ([rootfs/files/](rootfs/files/)): read-only root with a RAM overlay, the session, browser and LibreOffice policies, the per-clone identity agent, the LLM proxy |
| [rootfs/files/home/desk/.openinterpreter/skills/](rootfs/files/home/desk/.openinterpreter/skills/) | the agent's OSINT skill pack: `osint-investigation` (method, ethics, evidence ledger) is the entry point; each other skill has a SKILL.md and standard-library Python scripts, checked against the live services directly and from a private desk over Tor; `osint-tools` installs extra tools with checksums |
| [xp-look/](xp-look/) | the theme, panel, wallpaper and logo |

Build (podman, no root): `guest/fetch.sh`, then `desks/guest-push.sh`, which builds the kernel, the driver,
the patched agent app and the rootfs in a clean worktree and pushes them as `registry.DOMAIN/tempdesk/guest:g<commit>`.

**Licenses of bundled software.** The image contains:

- Debian packages under their own licenses;
- KasmVNC (GPL-2.0);
- Brave (MPL-2.0);
- uBlock Origin (GPL-3.0);
- the B00merang Windows XP theme (GPL-3.0);
- Interpreter Workstation (Apache-2.0) and its computer-use driver (MIT);
- Node.js (MIT);
- the agent browser tools ([agent-tools/](agent-tools/)): the browser and metasearch packages (AGPL-3.0),
  nodriver (AGPL-3.0), @playwright/mcp (Apache-2.0) with Patchright (Apache-2.0), and their Python and npm
  dependencies under their own licenses;
- the agent's research tools: Deno (MIT), ExifTool (Perl's terms: Artistic or GPL), c2patool (MIT or Apache-2.0), subfinder
  (MIT), uv (MIT or Apache-2.0), yt-dlp (Unlicense), maigret (MIT), sherlock (MIT), trafilatura (Apache-2.0),
  mcp-server-fetch, mcp-server-time and markitdown-mcp (MIT), and their Python dependencies under their own licenses.
