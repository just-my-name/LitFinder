"""Extension points reserved for future AI / agent integrations.

LitFinder 1.0 has no AI/agent features and makes no LLM requests.  The core
pipeline is deliberately UI-free, and accepts "post-processors": plain
callables that receive the merged, sorted list of Paper objects and can
return a modified list (e.g. an LLM re-ranker, a summariser, an agent that
fills in missing abstracts, ...).

Example (for a future version — NOT used by the app today)::

    from litfinder.core.pipeline import LiteraturePipeline

    pipeline = LiteraturePipeline(config)
    pipeline.add_post_processor(my_summarizer)
    outcome = pipeline.search(SearchOptions(query="optical tweezers",
                                             source_ids=["openalex", "arxiv"]))

A processor should never raise; if it does, the pipeline ignores it so a
search can not be broken by an extension.  Keep them optional and explicit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol, runtime_checkable

from .models import Paper


@dataclass
class ExtensionContext:
    """Information about the search an extension is attached to."""

    raw_query: str = ""
    query: str = ""
    translated: bool = False
    limits: dict = field(default_factory=dict)


@runtime_checkable
class PaperPostProcessor(Protocol):
    """Callable that transforms the final paper list."""

    name: str

    def __call__(self, papers: list[Paper], context: dict) -> list[Paper]: ...
