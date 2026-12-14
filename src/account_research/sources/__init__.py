"""Source connectors: one module per data source (GitHub, job boards, SEC, HN, ...).

Each connector is plain Python that returns JSON-able data through the cached
helpers in `account_research.http`, so it is replayable and testable without an
LLM. Connectors are exposed to the research agent as `LocalTool`s via
`all_tools()`.

Which sources to build, and what each should extract, is still being planned:
see docs/PLANNING.md.
"""

from __future__ import annotations

from ..llm import LocalTool

_REGISTRY: list[LocalTool] = []


def register(tool: LocalTool) -> LocalTool:
    _REGISTRY.append(tool)
    return tool


def all_tools() -> list[LocalTool]:
    from . import bereach  # noqa: F401  (registers its tools)

    return list(_REGISTRY)
