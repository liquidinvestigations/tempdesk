"""The desk's metasearch: one `web_search` tool over many engines and sources.

The hosting MCP server of the desk (the browser package) calls :func:`register` with its
FastMCP instance and its browser fetch.
`python -m tempdesk_metasearch "query"` runs the same search from the command line, without a
browser (Google is then skipped).

Importing this package loads only the standard library: the hosting server starts at desk boot
and is part of the warm snapshot, so the HTTP clients and the HTML parser load on first use.
"""

# No `from __future__ import annotations`: FastMCP reads the tool signatures, and `Field` is
# imported inside `register`, so the annotations must be evaluated where they are written.
from typing import Annotated, Any, Awaitable, Callable, Literal

__all__ = ["register", "search"]


async def search(queries: Any, sources: Any = None, max_results: int = 15,
                 timelimit: str | None = None, refresh: bool = False) -> dict:
    """One `web_search` call (see :mod:`.tool`)."""
    from tempdesk_metasearch import tool

    return await tool.run(queries, sources, max_results, timelimit, refresh)


def register(mcp: Any, render_fetch: Callable[..., Awaitable[dict]] | None = None) -> None:
    """Register `web_search` and `list_search_sources` on a FastMCP 2.x instance.

    `render_fetch(url, headers=None)` is an async callable that loads `url` in a tab of a real
    browser and returns `{"status": int, "final_url": str, "html": str}`. Google is fetched
    through it. When it is None or raises, Google is skipped with the reason.
    """
    from pydantic import Field

    from tempdesk_metasearch import fetch as fetch_mod
    from tempdesk_metasearch import tool

    fetch_mod.set_render_fetch(render_fetch)

    @mcp.tool(name="web_search", description=tool.WEB_SEARCH_DESCRIPTION)
    async def web_search(
        queries: Annotated[list[str] | str, Field(description="One or more search queries (at most 5).")],
        sources: Annotated[list[str] | None, Field(description="Optional source names from list_search_sources; omit to search all.")] = None,
        max_results: Annotated[int, Field(description="Results to return, 1 to 40.")] = 15,
        timelimit: Annotated[Literal["d", "w", "m", "y"] | None, Field(description="d, w, m or y: only for the news sources and ddg_api.")] = None,
        refresh: Annotated[bool, Field(description="Search again instead of answering from this desk's 24 h cache.")] = False,
    ) -> dict:
        return await tool.run(queries, sources, max_results, timelimit, refresh)

    @mcp.tool(name="list_search_sources", description=tool.LIST_SOURCES_DESCRIPTION)
    def list_search_sources() -> dict:
        return tool.describe()
