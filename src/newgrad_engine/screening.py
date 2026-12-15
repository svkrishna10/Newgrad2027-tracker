"""Read posting text to settle a role's level — once per posting.

Most entry-level tech roles never say so in the title ("Software Engineer"),
so for those the posting text is the only evidence ("0-1 years of experience",
"recent graduates welcome"). Reading it costs one detail request per posting on
ATSes whose list API carries no description (Greenhouse, Workday, Oracle,
SmartRecruiters, Workable), so the verdict is cached in `data/screened.json`
keyed by job id and never fetched again while the rules version holds.

Two moments use this module:

  1. `screen_unlabeled` runs BEFORE enrichment, on titles with no level at all.
     They are dropped unless their text qualifies — so the far larger rejected
     majority never reaches the (sponsorship) enrichment stage. A per-run
     budget bounds the first-run backlog; whatever is over budget simply waits
     for the next run.
  2. `finalize` runs AFTER enrichment, on everything kept: title-tier roles get
     their text evidence (YOE, degree, clearance, graduating class) and a
     level-I title that turns out to ask 3+ years is dropped.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta

from . import config, enrich, levels, paths, sponsorship
from .models import Job
from .net import Net

_CONCURRENCY = 12
_KEEP_DAYS = 150  # cache entries untouched this long are dropped
_TOUCH_DAYS = 7   # refresh an entry's "seen" date at most weekly (small diffs)


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def load_cache(path: str | None = None) -> dict:
    path = path or paths.SCREENED_PATH
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(cache: dict, path: str | None = None) -> None:
    path = path or paths.SCREENED_PATH
    cutoff = (datetime.now(UTC) - timedelta(days=_KEEP_DAYS)).strftime("%Y-%m-%d")
    live = {k: v for k, v in cache.items()
            if isinstance(v, dict) and (v.get("seen") or "") >= cutoff}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(live, f, indent=0, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _remember(cache: dict, job_id: str, ev: levels.TextEvidence) -> None:
    cache[job_id] = {**ev.to_dict(), "seen": _today()}


def _touch(cache: dict, job_id: str) -> None:
    entry = cache.get(job_id)
    if not entry:
        return
    stale = (datetime.now(UTC) - timedelta(days=_TOUCH_DAYS)).strftime("%Y-%m-%d")
    if (entry.get("seen") or "") < stale:
        entry["seen"] = _today()


def evidence_for(job: Job, cache: dict) -> levels.TextEvidence | None:
    """Text evidence from the job's own description, else the cache."""
    if job.description:
        text = sponsorship.strip_html(job.description)
        if text.strip():
            return levels.screen_text(text, job.title)
    entry = cache.get(job.id)
    ev = levels.TextEvidence.from_dict(entry)
    if ev is not None:
        _touch(cache, job.id)
    return ev


async def screen_unlabeled(jobs: list[Job], cache: dict, cfg: dict,
                           net: Net, workday_net: Net) -> tuple[list[Job], dict]:
    """Keep title-tier roles untouched; decide level-less titles from text.

    Returns (survivors, counters).
    """
    max_yoe = config.max_yoe(cfg)
    budget = config.screen_budget(cfg)
    gate = asyncio.Semaphore(_CONCURRENCY)
    counts = {"screen_fetched": 0, "screen_deferred": 0, "screen_rejected": 0,
              "screen_kept": 0, "screen_failed": 0}

    pending: list[Job] = []
    decided: dict[str, levels.TextEvidence | None] = {}
    for job in jobs:
        if job.level_tier != levels.TIER_UNLABELED:
            continue
        ev = evidence_for(job, cache)
        if ev is not None:
            decided[job.id] = ev
            if job.description and job.source in enrich.FETCHERS:
                _remember(cache, job.id, ev)
        elif job.source in enrich.FETCHERS:
            pending.append(job)
        else:
            decided[job.id] = None  # no description anywhere: cannot qualify

    # Newest postings first: they are the ones worth applying to soonest.
    pending.sort(key=lambda j: j.posted_at or "", reverse=True)
    allowed, deferred = pending[:budget], pending[budget:]
    counts["screen_deferred"] = len(deferred)

    async def fetch(job: Job) -> None:
        use = workday_net if job.source in ("workday", "oracle") else net
        try:
            async with gate:
                job.description = await enrich.fetch_text(job, use)
        except Exception:  # noqa: BLE001 — one dead posting must not stop the run
            counts["screen_failed"] += 1
            return
        counts["screen_fetched"] += 1
        text = sponsorship.strip_html(job.description) if job.description else ""
        if text.strip():
            ev = levels.screen_text(text, job.title)
            _remember(cache, job.id, ev)
            decided[job.id] = ev

    await asyncio.gather(*(fetch(j) for j in allowed))

    deferred_ids = {j.id for j in deferred}
    survivors = []
    for job in jobs:
        if job.level_tier != levels.TIER_UNLABELED:
            survivors.append(job)
            continue
        if job.id in deferred_ids or job.id not in decided:
            continue  # not read yet: no verdict either way this run
        verdict = levels.classify_title(job.title)
        decision = levels.decide(verdict, decided[job.id], max_yoe)
        if not decision.keep:
            counts["screen_rejected"] += 1
            continue
        counts["screen_kept"] += 1
        survivors.append(job)
    return survivors, counts


def finalize(jobs: list[Job], cache: dict, cfg: dict) -> tuple[list[Job], int]:
    """Apply text evidence to every kept role. Returns (kept, rejected count)."""
    max_yoe = config.max_yoe(cfg)
    tracked = {config.class_year(c): c for c in config.cycles(cfg)}
    tracked.pop(None, None)
    kept: list[Job] = []
    rejected = 0
    for job in jobs:
        ev = evidence_for(job, cache)
        if ev is not None and job.description and job.source in enrich.FETCHERS:
            _remember(cache, job.id, ev)
        verdict = levels.classify_title(job.title)
        decision = levels.decide(verdict, ev, max_yoe)
        if not decision.keep:
            rejected += 1
            continue
        job.level_tier = decision.tier
        job.level_evidence = decision.evidence
        job.yoe_conflict = decision.yoe_conflict
        if ev is not None:
            job.yoe_min = ev.yoe_min
            job.yoe_max = ev.yoe_max
            job.degree = ev.degree or job.degree
            job.clearance = ev.clearance
            if job.season_inferred and ev.classes:
                labels = [tracked[y] for y in sorted(tracked, reverse=True)
                          if y in ev.classes]
                # Order by the configured cycle order (primary first).
                labels = [c for c in config.cycles(cfg) if c in labels]
                if labels:
                    job.season = labels[0]
                    job.seasons = labels if len(labels) > 1 else None
                    job.season_inferred = False
        if not job.degree:
            job.degree = levels.degrees(job.title)
        kept.append(job)
    return kept, rejected
