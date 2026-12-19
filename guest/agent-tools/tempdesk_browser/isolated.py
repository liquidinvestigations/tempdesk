"""Run the reader's scripts in an isolated world of the page, not in the page's own.

A challenge page (Cloudflare) can replace DOM functions such as `document.querySelector` and
read the call stack of every caller; a script that DevTools evaluates in the main world shows
up there. Measured over Tor (congress.gov): with the bot-check probe evaluated
in the main world, the Turnstile click was rejected in 11 of 11 reads; reading only
`document.title` passed 6 of 9. An isolated world shares the DOM but not the page's JavaScript
objects, so the page's replacements never see these calls (the method Patchright uses).
"""

from __future__ import annotations

WORLD = "tempdesk-reader"


async def evaluate(tab, expression: str, await_promise: bool = False):
    """`Runtime.evaluate` in a fresh isolated world of the tab's main frame: `(remote, exception)`."""
    from nodriver import cdp

    tree = await tab.send(cdp.page.get_frame_tree())
    context = await tab.send(cdp.page.create_isolated_world(frame_id=tree.frame.id_, world_name=WORLD))
    return await tab.send(cdp.runtime.evaluate(expression=expression, context_id=context,
                                               await_promise=await_promise, return_by_value=True))
