"""Click a Cloudflare Turnstile checkbox with the desk's real pointer.

Turnstile tells a click that CDP synthesizes (Input.dispatchMouseEvent) from one the window
system delivers, and it watches the pointer move before the click. So the checkbox is located
over CDP and clicked with xdotool on the agent browser's X display: the pointer travels to it
in small steps, then one button press. Measured over Tor (congress.gov):
no challenge cleared by itself, and one such click cleared it on most exits.

The Turnstile iframe sits inside a closed shadow root, which page scripts cannot see;
DOM.getDocument with `pierce` returns it with its box.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random

from tempdesk_browser import isolated

log = logging.getLogger(__name__)

XDOTOOL = os.getenv("TEMPDESK_XDOTOOL", "/usr/bin/xdotool")
#: Where the checkbox sits inside the 300 x 65 widget, from its left edge (CSS pixels).
CHECKBOX_X = 28
TURNSTILE_HOSTS = ("challenges.cloudflare.com",)
#: The agent browser's X window class (browser.BRAVE_FLAGS --class).
WINDOW_CLASS = "TempdeskAgentBrowser"
#: One pointer on the screen: clicks from parallel reads take turns.
_POINTER = asyncio.Lock()

#: screenX/screenY and outer sizes read 0 in the agent window, so the page gives only the
#: viewport; where it sits on the screen is measured with the pointer (viewport_origin).
_GEOMETRY_JS = "JSON.stringify([innerWidth, innerHeight, devicePixelRatio, document.visibilityState])"


def _iframes(node, found: list) -> None:
    if node is None:
        return
    if getattr(node, "node_name", "") == "IFRAME":
        attrs = list(getattr(node, "attributes", None) or [])
        src = dict(zip(attrs[::2], attrs[1::2])).get("src", "")
        if any(h in src for h in TURNSTILE_HOSTS):
            found.append(node)
    for child in (getattr(node, "children", None) or []):
        _iframes(child, found)
    for root in (getattr(node, "shadow_roots", None) or []):
        _iframes(root, found)
    _iframes(getattr(node, "content_document", None), found)


async def checkbox_point(tab) -> tuple[float, float, float, float, float] | None:
    """The checkbox of the first visible Turnstile widget in CSS pixels of the viewport, with the
    viewport size and devicePixelRatio: `(x, y, inner_width, inner_height, dpr)`, or None."""
    from nodriver import cdp

    try:
        root = await tab.send(cdp.dom.get_document(depth=-1, pierce=True))
    except Exception as exc:  # noqa: BLE001 - a navigating page
        log.debug("turnstile: no document (%s)", exc)
        return None
    frames: list = []
    _iframes(root, frames)
    for frame in frames:
        try:
            box = await tab.send(cdp.dom.get_box_model(backend_node_id=frame.backend_node_id))
        except Exception:  # noqa: BLE001 - not rendered (display:none)
            continue
        quad = list(box.border)
        xs, ys = quad[0::2], quad[1::2]
        left, top, width, height = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        if width < 40 or height < 20:
            continue
        try:
            remote, _ = await isolated.evaluate(tab, _GEOMETRY_JS)
            iw, ih, dpr, visibility = json.loads(remote.value)
        except Exception as exc:  # noqa: BLE001
            log.debug("turnstile: no viewport size (%s)", exc)
            return None
        if visibility != "visible":
            return None
        return left + min(CHECKBOX_X, width / 2), top + height / 2, iw, ih, dpr
    return None


async def _xdotool(*args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        XDOTOOL, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await proc.communicate()
    return out.decode(errors="replace")


async def raise_window(window_class: str) -> tuple[int, int, int, int] | None:
    """Put the agent browser's window on top, so the pointer lands on it. Its X geometry
    `(x, y, width, height)`, or None when there is no such window."""
    ids = (await _xdotool("search", "--onlyvisible", "--class", window_class)).split()
    if not ids:
        return None
    await _xdotool("windowactivate", "--sync", ids[-1])
    shell = await _xdotool("getwindowgeometry", "--shell", ids[-1])
    geo = dict(line.split("=", 1) for line in shell.split() if "=" in line)
    try:
        return int(geo["X"]), int(geo["Y"]), int(geo["WIDTH"]), int(geo["HEIGHT"])
    except (KeyError, ValueError):
        return None


#: Resolves with the client position of the last pointer move within 400 ms of the first one
#: (or null after 3 s). No global is left behind; the listener removes itself.
_POINTER_JS = """new Promise(done => {
  let last = null, timer = null;
  const on = e => { last = [e.clientX, e.clientY]; if (!timer) timer = setTimeout(finish, 400); };
  const finish = () => { removeEventListener('mousemove', on, true); done(JSON.stringify(last)); };
  addEventListener('mousemove', on, true);
  setTimeout(() => { if (!timer) finish(); }, 3000);
})"""


async def viewport_origin(tab, window: tuple[int, int, int, int], dpr: float) -> tuple[float, float] | None:
    """The screen position of the viewport's top-left corner, measured: the pointer moves to a
    point inside the window and the page reports where that point is in its own coordinates.
    X window geometry alone is off by the window manager's decorations and the toolbars."""
    wx, wy, ww, wh = window
    tx, ty = wx + ww // 2, wy + wh // 2
    waiting = asyncio.ensure_future(isolated.evaluate(tab, _POINTER_JS, await_promise=True))
    await asyncio.sleep(0.15)
    await _xdotool("mousemove", str(tx - 6), str(ty - 4))
    await asyncio.sleep(0.08)
    await _xdotool("mousemove", str(tx), str(ty))
    try:
        remote, _ = await asyncio.wait_for(waiting, 5)
        last = json.loads(remote.value)
    except Exception as exc:  # noqa: BLE001
        log.debug("turnstile: no pointer position from the page (%s)", exc)
        return None
    if not last:
        return None
    return tx - last[0] * dpr, ty - last[1] * dpr


def screen_point(origin: tuple[float, float], point: tuple[float, float, float, float, float]) -> tuple[int, int]:
    x, y, _iw, _ih, dpr = point
    return int(round(origin[0] + x * dpr)), int(round(origin[1] + y * dpr))


async def human_click(x: int, y: int) -> None:
    """Move the pointer to (x, y) in a few uneven steps, rest briefly, press once."""
    here = dict(line.split("=", 1) for line in (await _xdotool("getmouselocation", "--shell")).split()
                if "=" in line)
    sx, sy = int(here.get("X", x + 300)), int(here.get("Y", y - 120))
    steps = random.randint(9, 14)
    for i in range(1, steps + 1):
        t = i / steps
        ease = t * t * (3 - 2 * t)
        jitter = 0 if i == steps else random.uniform(-3, 3)
        px = sx + (x - sx) * ease + jitter
        py = sy + (y - sy) * ease + jitter
        await _xdotool("mousemove", str(int(px)), str(int(py)))
        await asyncio.sleep(random.uniform(0.02, 0.06))
    await asyncio.sleep(random.uniform(0.25, 0.6))
    await _xdotool("click", "1")


async def click(tab, window_class: str = WINDOW_CLASS) -> bool:
    """Click the checkbox of the Turnstile widget on `tab`. False when there is none to click."""
    async with _POINTER:
        if await checkbox_point(tab) is None:
            return False
        try:
            await tab.bring_to_front()
        except Exception:  # noqa: BLE001
            pass
        window = await raise_window(window_class)
        await asyncio.sleep(0.3)
        point = await checkbox_point(tab)  # again: raising the window can move the page
        if point is None or window is None:
            return False
        origin = await viewport_origin(tab, window, point[4])
        if origin is None:
            return False
        x, y = screen_point(origin, point)
        log.info("turnstile: clicking at %s,%s", x, y)
        await human_click(x, y)
        return True
