"""The agent browser: one Brave of its own on the desk's screen, driven over CDP.

* **One browser for everything.** A desk has one person and ~5 GiB, so one Brave serves
  the reader tabs, the metasearch render tab and the interactive (Playwright) tools.
* **Brave, headed on the desk's display** (DISPLAY, default :1), in its own window with its
  own profile, so the person sees what the agent does and can solve a bot check by hand.
  It is the desk's Brave binary with the flags of /usr/local/bin/tempdesk-brave.
* **Started on first use, stopped after BROWSER_IDLE_SECONDS idle** (default 900), so a desk
  that never browses pays nothing, and the warm snapshot holds no browser.
* **Extensions:** only uBlock Origin, from Brave's external-extension install and the managed
  policy (with the cookie-notice and annoyance lists). No `--load-extension`: with it, Brave
  1.101 (Chromium 159) never opens the --remote-debugging-port, so the browser could not be
  driven at all. Cookie notices are handled by the uBO cookie lists.

Chromium is launched here, not by nodriver: nodriver skips the launch when host and port are
set, and allows only ~2.7 s for startup.
"""

from __future__ import annotations

import asyncio
import atexit
import json
import logging
import os
import shutil
import signal
import socket
import time
import urllib.error
import urllib.request

from tempdesk_browser import netfilter

log = logging.getLogger(__name__)

BRAVE = os.getenv("TEMPDESK_BRAVE", "/usr/bin/brave-browser-stable")
DISPLAY = os.getenv("TEMPDESK_DISPLAY", ":1")
PROFILE_DIR = os.getenv("TEMPDESK_AGENT_PROFILE", "/home/desk/.cache/tempdesk-agent-browser")
NO_SANDBOX = os.getenv("TEMPDESK_BROWSER_NO_SANDBOX") == "1"  # tests outside the desk only
IDLE_SECONDS = float(os.getenv("BROWSER_IDLE_SECONDS", "900"))
MAX_TABS = int(os.getenv("BROWSER_MAX_TABS", "6"))
READER_SLOTS = int(os.getenv("BROWSER_READER_SLOTS", "3"))
START_TIMEOUT = float(os.getenv("BROWSER_START_TIMEOUT", "45"))
WINDOW = os.getenv("BROWSER_WINDOW", "1200,760")

NODE = os.getenv("TEMPDESK_NODE", "/usr/local/bin/node")
PLAYWRIGHT_MCP = os.getenv(
    "PLAYWRIGHT_MCP_CLI", "/opt/tempdesk-tools/playwright-mcp/node_modules/@playwright/mcp/cli.js")
NAV_TIMEOUT_MS = int(float(os.getenv("BROWSER_NAV_TIMEOUT", "30")) * 1000)
ACTION_TIMEOUT_MS = int(float(os.getenv("BROWSER_ACTION_TIMEOUT", "15")) * 1000)

#: The flags of /usr/local/bin/tempdesk-brave, plus what an automated window needs.
#: WebGL in software (SwiftShader), not --disable-gpu: with --disable-gpu Brave has no WebGL at all, which
#: bot checks see. Measured over Tor in a desk (2026-12-20, read_page of congress.gov, a fresh browser per
#: read, variants alternated): --disable-gpu passed Cloudflare 6 of 8, SwiftShader WebGL 8 of 8, same time
#: per read (16-19 s). Compositing stays in software either way.
BRAVE_FLAGS = [
    "--force-renderer-accessibility", "--disable-component-update", "--no-first-run",
    "--no-default-browser-check", "--disable-background-networking", "--renderer-process-limit=3",
    "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-gpu-compositing", "--password-store=basic",
    "--disable-features=BackForwardCache,MediaRouter,OptimizationHints",
    "--class=TempdeskAgentBrowser", "--disk-cache-size=67108864",
    "--disable-backgrounding-occluded-windows", "--window-position=40,30", f"--window-size={WINDOW}",
]

#: The disabled features `launch_args` removes, so site isolation stays on.
SITE_ISOLATION_FEATURES = frozenset({"IsolateOrigins", "site-per-process"})


class BrowserSpawnFailed(RuntimeError):
    pass


def launch_args(args: list[str]) -> list[str]:
    """One `--disable-features` switch with every listed feature except site isolation.
    Chromium reads only the last such switch."""
    prefix = "--disable-features="
    features: list[str] = []
    out: list[str] = []
    place = -1
    for arg in args:
        if not arg.startswith(prefix):
            out.append(arg)
            continue
        if place < 0:
            place = len(out)
        for name in arg[len(prefix):].split(","):
            name = name.strip()
            if name and name not in features and name not in SITE_ISOLATION_FEATURES:
                features.append(name)
    if place >= 0 and features:
        out.insert(place, prefix + ",".join(features))
    return out


def write_profile_prefs(profile_dir: str) -> None:
    """WebRTC may send UDP only through a proxy (none here), so pages cannot learn addresses
    through STUN."""
    folder = os.path.join(profile_dir, "Default")
    os.makedirs(folder, exist_ok=True)
    prefs = {"webrtc": {"ip_handling_policy": "disable_non_proxied_udp",
                        "multiple_routes_enabled": False, "nonproxied_udp_enabled": False},
             "browser": {"has_seen_welcome_page": True}}
    with open(os.path.join(folder, "Preferences"), "w", encoding="utf-8") as fh:
        json.dump(prefs, fh)


PID_FILE = PROFILE_DIR.rstrip("/") + ".pid"


def kill_leftover() -> None:
    """Kill a browser that an earlier server left running with our profile (its process group,
    from PID_FILE), so two browsers never share the profile folder."""
    try:
        pgid = int(open(PID_FILE).read().strip())
    except (OSError, ValueError):
        return
    try:
        with open(f"/proc/{pgid}/cmdline", "rb") as fh:
            mine = PROFILE_DIR.encode() in fh.read()
    except OSError:
        mine = False
    if mine:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pgid, sig)
            except ProcessLookupError:
                break
            time.sleep(1.5)
    try:
        os.remove(PID_FILE)
    except OSError:
        pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AgentBrowser:
    """The one agent browser of this desk. All methods are coroutine-safe."""

    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.browser = None  # nodriver.Browser
        self.cdp_port = 0
        self.started_at = 0.0
        self.last_used = time.monotonic()
        self.busy = 0
        self._lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(READER_SLOTS)
        self._reaper: asyncio.Task | None = None
        self.sidecar = None  # fastmcp.Client over stdio
        self._sidecar_lock = asyncio.Lock()

    # ------------------------------------------------------------------ lifecycle
    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None and self.browser is not None

    def touch(self) -> None:
        self.last_used = time.monotonic()

    async def ensure(self):
        """The running nodriver Browser, started if needed."""
        self.touch()
        if self.alive():
            return self.browser
        async with self._lock:
            if self.alive():
                return self.browser
            await self._stop_locked()
            await self._start_locked()
            if self._reaper is None or self._reaper.done():
                self._reaper = asyncio.create_task(self._reap())
            return self.browser

    async def _start_locked(self) -> None:
        import nodriver

        os.environ.setdefault("DISPLAY", DISPLAY)
        await asyncio.to_thread(kill_leftover)
        shutil.rmtree(PROFILE_DIR, ignore_errors=True)
        os.makedirs(PROFILE_DIR, exist_ok=True)
        write_profile_prefs(PROFILE_DIR)
        self.cdp_port = _free_port()
        config = nodriver.Config(headless=False, user_data_dir=PROFILE_DIR,
                                 browser_executable_path=BRAVE, sandbox=not NO_SANDBOX,
                                 host="127.0.0.1", port=self.cdp_port)
        # Without --remote-allow-origins=* a page cannot open the CDP socket of its browser;
        # nodriver and playwright send no Origin header, so they still connect.
        config._default_browser_args = [a for a in config._default_browser_args
                                         if not a.startswith("--remote-allow-origins")]
        for flag in BRAVE_FLAGS:
            config.add_argument(flag)
        config.add_argument(f"--proxy-pac-url={netfilter.pac_data_url()}")
        args = launch_args(list(config()))
        env = dict(os.environ, ACCESSIBILITY_ENABLED="1")
        self.proc = await asyncio.create_subprocess_exec(
            BRAVE, *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True, env=env)
        with open(PID_FILE, "w") as fh:
            fh.write(str(self.proc.pid))
        if not await self._wait_for_cdp(START_TIMEOUT):
            await self._stop_locked()
            raise BrowserSpawnFailed(f"Brave did not answer on 127.0.0.1:{self.cdp_port} "
                                     f"within {START_TIMEOUT:g} s (DISPLAY={os.environ.get('DISPLAY')})")
        try:
            self.browser = await nodriver.Browser.create(config)
        except Exception as exc:
            await self._stop_locked()
            raise BrowserSpawnFailed(f"could not attach to Brave: {exc}") from exc
        self.started_at = time.monotonic()
        log.info("agent browser up: cdp %s", self.cdp_port)

    async def _wait_for_cdp(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout

        def probe() -> bool:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.cdp_port}/json/version", timeout=2) as r:
                    return bool(json.loads(r.read()).get("webSocketDebuggerUrl"))
            except (urllib.error.URLError, OSError, ValueError):
                return False

        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.returncode is not None:
                return False
            if await asyncio.to_thread(probe):
                return True
            await asyncio.sleep(0.4)
        return False

    async def stop(self) -> None:
        async with self._lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        await self._stop_sidecar()
        browser, self.browser = self.browser, None
        if browser is not None:
            try:
                browser.stop()
            except Exception:  # noqa: BLE001 - tearing down
                pass
        proc, self.proc = self.proc, None
        if proc is not None:
            for sig, wait in ((signal.SIGTERM, 6.0), (signal.SIGKILL, 2.0)):
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    await asyncio.wait_for(proc.wait(), timeout=wait)
                    break
                except asyncio.TimeoutError:
                    continue
        shutil.rmtree(PROFILE_DIR, ignore_errors=True)
        try:
            os.remove(PID_FILE)
        except OSError:
            pass

    def kill_now(self) -> None:
        """Synchronous stop for process exit (atexit, signals): the whole process group."""
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            try:
                signal.signal(sig, signal.SIG_IGN)  # a second signal must not interrupt cleanup
            except (ValueError, OSError):
                pass  # not the main thread
        proc = self.proc
        if proc is not None and proc.returncode is None:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    break
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    try:
                        os.killpg(proc.pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.1)
                else:
                    continue
                break
        shutil.rmtree(PROFILE_DIR, ignore_errors=True)
        try:
            os.remove(PID_FILE)
        except OSError:
            pass

    async def _reap(self) -> None:
        """Stop the browser after IDLE_SECONDS without a call (and no call in flight)."""
        while True:
            await asyncio.sleep(min(30.0, max(1.0, IDLE_SECONDS / 4)))
            if not self.alive():
                return
            if self.busy == 0 and time.monotonic() - self.last_used > IDLE_SECONDS:
                log.info("agent browser idle for %.0f s: stopping", IDLE_SECONDS)
                await self.stop()
                return

    # ------------------------------------------------------------------ tabs
    async def new_tab(self):
        """A fresh tab (about:blank) for one read or fetch. Close it with `close_tab`."""
        browser = await self.ensure()
        await self.enforce_tab_cap(MAX_TABS - 1)
        return await browser.get("about:blank", new_tab=True)

    async def close_tab(self, tab) -> None:
        try:
            await tab.close()
        except Exception:  # noqa: BLE001 - already closed
            pass

    async def page_tabs(self) -> list:
        browser = self.browser
        if browser is None:
            return []
        try:
            await browser.update_targets()
        except Exception:  # noqa: BLE001
            return []
        return [t for t in getattr(browser, "tabs", [])
                if getattr(getattr(t, "target", None), "type_", "") == "page"]

    async def enforce_tab_cap(self, max_tabs: int = MAX_TABS) -> int:
        """Close the oldest page tabs beyond `max_tabs`."""
        pages = await self.page_tabs()
        excess = len(pages) - max(1, max_tabs)
        closed = 0
        for tab in pages[:max(0, excess)]:
            await self.close_tab(tab)
            closed += 1
        return closed

    def slot(self):
        """At most READER_SLOTS reads or fetches at once."""
        return _Slot(self)

    # ------------------------------------------------------------------ sidecar
    async def sidecar_client(self):
        """The @playwright/mcp client attached to this browser (started on first use)."""
        await self.ensure()
        async with self._sidecar_lock:
            if self.sidecar is not None:
                return self.sidecar
            from fastmcp import Client
            from fastmcp.client.transports import StdioTransport

            args = [PLAYWRIGHT_MCP, "--cdp-endpoint", f"http://127.0.0.1:{self.cdp_port}",
                    "--timeout-navigation", str(NAV_TIMEOUT_MS), "--timeout-action", str(ACTION_TIMEOUT_MS),
                    "--caps", "vision", "--blocked-origins", netfilter.blocked_origins(),
                    "--output-dir", os.path.join(PROFILE_DIR, "playwright-output")]
            transport = StdioTransport(command=NODE, args=args, keep_alive=True)
            client = Client(transport, timeout=max(60.0, NAV_TIMEOUT_MS / 1000 + 15))
            await client.__aenter__()
            self.sidecar = client
            return client

    async def _stop_sidecar(self) -> None:
        client, self.sidecar = self.sidecar, None
        if client is not None:
            try:
                await client.__aexit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass

    def describe(self) -> dict:
        return {"running": self.alive(), "cdp_port": self.cdp_port if self.alive() else None,
                "pid": self.proc.pid if self.proc else None,
                "sidecar": self.sidecar is not None,
                "idle_seconds": round(time.monotonic() - self.last_used, 1)}


class _Slot:
    def __init__(self, owner: AgentBrowser) -> None:
        self.owner = owner

    async def __aenter__(self):
        await self.owner._slots.acquire()
        self.owner.busy += 1
        self.owner.touch()
        return self

    async def __aexit__(self, *exc):
        self.owner.busy -= 1
        self.owner.touch()
        self.owner._slots.release()


#: The process-wide browser. It never outlives the server process.
BROWSER = AgentBrowser()
atexit.register(BROWSER.kill_now)
