"""Concurrent multi-source search pipeline (pure Python, no Qt)."""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
from typing import Callable, Optional

from .advanced import AdvancedQuery, matches_advanced
from .aggregate import _aliases, merge_results, sort_papers
from .enrichment import enrich_missing_affiliations
from .errors import Cancelled, SourceError
from .glossary import QueryPrep, translate_query
from .models import Paper
from .query_logic import matches_query_plan, parse_query_plan
from .sources import build_sources

SourceDoneCallback = Callable[[str, list[Paper], str], None]
StatusCallback = Callable[[str, str], None]
PostProcessor = Callable[[list[Paper], dict], list[Paper]]


@dataclass
class SearchOptions:
    query: str
    source_ids: list[str] = field(default_factory=list)
    limit: int = 30
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    sort: str = "relevance"  # relevance | latest | cited
    advanced: AdvancedQuery = field(default_factory=AdvancedQuery)


@dataclass
class SearchOutcome:
    options: SearchOptions
    prepared: QueryPrep
    papers: list[Paper] = field(default_factory=list)
    warnings: dict[str, str] = field(default_factory=dict)
    source_counts: dict[str, int] = field(default_factory=dict)
    elapsed: float = 0.0
    cancelled: bool = False


class LiteraturePipeline:
    """Orchestrates sources concurrently, then merges / ranks the results."""

    def __init__(self, config: dict | None = None, sources=None):
        self.config = config or {}
        self.sources = sources if sources is not None else build_sources(self.config)
        self.post_processors: list[PostProcessor] = []

    # --- extension point (future AI / agent integrations) -----------------
    def add_post_processor(self, processor: PostProcessor) -> None:
        self.post_processors.append(processor)

    def prepare_query(self, raw: str) -> QueryPrep:
        return translate_query(raw)

    def source_names(self) -> list[tuple[str, str]]:
        return [(sid, src.name) for sid, src in self.sources.items()]

    # --- main entry --------------------------------------------------------
    def search(
        self,
        options: SearchOptions,
        on_source_done: Optional[SourceDoneCallback] = None,
        on_status: Optional[StatusCallback] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> SearchOutcome:
        started = time.monotonic()
        prepared = self.prepare_query(options.query)
        selected = [sid for sid in self.sources if sid in options.source_ids]

        query_plan = parse_query_plan(prepared.query)
        variants = query_plan.variants() or [prepared.query]

        results: dict[str, list[Paper]] = {}
        warnings: dict[str, str] = {}
        lock = threading.Lock()

        def run_one(sid: str) -> None:
            src = self.sources[sid]
            per_variant: list[list[Paper]] = []
            errors: list[str] = []
            successes = 0
            for variant in variants:
                if cancel_event is not None and cancel_event.is_set():
                    return
                try:
                    sub = src.search(
                        variant,
                        limit=options.limit,
                        year_from=options.year_from,
                        year_to=options.year_to,
                        on_status=(lambda msg: on_status(sid, msg)) if on_status else None,
                        cancel_event=cancel_event,
                        advanced=options.advanced,
                        sort=options.sort,
                    )
                except Cancelled:
                    return
                except SourceError as exc:
                    errors.append(str(exc))
                    continue
                except Exception as exc:
                    errors.append(f"{src.name} 解析失败：{type(exc).__name__}: {exc}")
                    continue
                successes += 1
                per_variant.append(sub)

            if successes == 0:
                msg = "；".join(dict.fromkeys(errors)) or f"{src.name} 未返回结果"
                with lock:
                    results[sid] = []
                    warnings[sid] = msg
                if on_source_done:
                    on_source_done(sid, [], msg)
                return

            # Interleave OR-branch results so no single branch crowds out the others.
            if len(per_variant) == 1:
                combined = list(per_variant[0])
            else:
                combined = []
                max_len = max(len(x) for x in per_variant)
                for i in range(max_len):
                    for sub in per_variant:
                        if i < len(sub):
                            combined.append(sub[i])

            deduped: list[Paper] = []
            seen: set[str] = set()
            for p in combined:
                keys = _aliases(p)
                if keys and any(k in seen for k in keys):
                    continue
                seen.update(keys)
                deduped.append(p)
            deduped = deduped[: max(1, int(options.limit))]
            warn = "；".join(dict.fromkeys(errors)) if errors else ""
            with lock:
                results[sid] = deduped
                if warn:
                    warnings[sid] = warn
            if on_source_done:
                on_source_done(sid, deduped, warn)

        threads: list[threading.Thread] = []
        for sid in selected:
            t = threading.Thread(
                target=run_one, args=(sid,), name=f"litfinder-{sid}", daemon=True
            )
            t.start()
            threads.append(t)

        for t in threads:
            while t.is_alive():
                if cancel_event is not None and cancel_event.is_set():
                    return SearchOutcome(
                        options=options,
                        prepared=prepared,
                        elapsed=time.monotonic() - started,
                        cancelled=True,
                    )
                t.join(0.12)

        if cancel_event is not None and cancel_event.is_set():
            return SearchOutcome(
                options=options,
                prepared=prepared,
                elapsed=time.monotonic() - started,
                cancelled=True,
            )

        ordered: dict[str, list[Paper]] = {}
        for sid in selected:
            ordered[self.sources[sid].name] = results.get(sid, [])
        merged = merge_results(ordered)
        if options.advanced.is_active():
            # Re-check after merging: a field (e.g. abstract) may have been
            # filled in from another source during the merge.
            merged = [p for p in merged if matches_advanced(p, options.advanced)]
        if query_plan.is_multi():
            merged = [p for p in merged if matches_query_plan(p, query_plan)]
        # Broad (e.g. latest-first) queries can return a DOI-bearing record from
        # only one source whose record lacks affiliations.  Fill such gaps by
        # DOI directly; bounded and best-effort (never drops/changes results).
        try:
            enrich_missing_affiliations(merged, self.config, cancel_event=cancel_event)
        except Exception:
            pass
        if cancel_event is not None and cancel_event.is_set():
            return SearchOutcome(
                options=options,
                prepared=prepared,
                elapsed=time.monotonic() - started,
                cancelled=True,
            )
        papers = sort_papers(merged, options.sort)
        counts = {sid: len(results.get(sid, [])) for sid in selected}

        context = {
            "options": options,
            "prepared": prepared,
            "source_counts": counts,
            "raw_query": prepared.raw,
            "query": prepared.query,
            "advanced": options.advanced,
            "query_plan": query_plan,
        }
        for proc in self.post_processors:
            try:
                changed = proc(papers, context)
                if isinstance(changed, list):
                    papers = changed
            except Exception:
                # A misbehaving optional extension must never break search.
                continue

        return SearchOutcome(
            options=options,
            prepared=prepared,
            papers=papers,
            warnings=warnings,
            source_counts=counts,
            elapsed=time.monotonic() - started,
        )
