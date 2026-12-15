import asyncio
from datetime import UTC, datetime

import pytest

from newgrad_engine import filters, models, paths, pipeline, store
from newgrad_engine.models import Fetch
from newgrad_engine.pipeline import (
    _detection_latency,
    _fetch_health_error,
    _parse_iso,
    _partial_reason_counts,
)


def test_board_deadline_releases_a_stuck_fetch(monkeypatch):
    async def slow_fetch(_company, _net):
        await asyncio.sleep(1)
        return []

    monkeypatch.setitem(pipeline.CONNECTORS, "greenhouse", slow_fetch)
    monkeypatch.setattr(pipeline, "BOARD_TIMEOUT_SECONDS", 0.001)
    company = {"name": "Acme", "slug": "acme", "ats": "greenhouse"}

    got_company, result, error = asyncio.run(
        pipeline._fetch_bounded(company, object())
    )

    assert got_company == company
    assert result.complete is False
    assert error == "board deadline exceeded (0.001s)"


class TestParseIso:
    def test_z_suffix_is_utc_aware(self):
        dt = _parse_iso("2026-07-15T21:00:00Z")
        assert dt.tzinfo is not None
        assert dt.utcoffset().total_seconds() == 0

    def test_naive_and_date_only_assumed_utc(self):
        # Some ATS feeds ship timestamps with no offset (or a bare date);
        # they must come back aware or datetime arithmetic explodes.
        for raw in ("2026-07-15T18:00:00", "2026-07-15"):
            dt = _parse_iso(raw)
            assert dt.tzinfo is UTC

    def test_offset_normalized_to_utc(self):
        dt = _parse_iso("2026-07-15T14:00:00-04:00")
        assert dt.hour == 18
        assert dt.tzinfo is not None

    def test_garbage_is_none(self):
        assert _parse_iso("not a date") is None
        assert _parse_iso(None) is None


class TestFetchOutcomes:
    def test_expected_result_cap_is_not_a_health_failure(self):
        result = Fetch(complete=False, incomplete_reason=models.INCOMPLETE_CAPPED)
        assert _fetch_health_error(result, None) is None

    @pytest.mark.parametrize(
        "reason", [models.INCOMPLETE_MALFORMED, models.INCOMPLETE_STALLED],
    )
    def test_malformed_and_stalled_snapshots_are_health_failures(self, reason):
        result = Fetch(complete=False, incomplete_reason=reason)
        assert _fetch_health_error(result, None) == reason

    def test_usable_partial_reasons_are_counted_but_fatal_fetches_are_not(self):
        results = [
            ({}, Fetch(complete=False, incomplete_reason=models.INCOMPLETE_CAPPED), None),
            ({}, Fetch(complete=False, incomplete_reason=models.INCOMPLETE_MALFORMED), None),
            ({}, Fetch(complete=False, incomplete_reason=models.INCOMPLETE_STALLED), "boom"),
        ]
        assert _partial_reason_counts(results) == {
            models.INCOMPLETE_CAPPED: 1,
            models.INCOMPLETE_MALFORMED: 1,
        }


def test_partial_out_of_scope_alias_closes_the_stored_owner():
    existing = {
        "greenhouse:old:1": {
            "id": "greenhouse:old:1",
            "source": "greenhouse",
            "company": "Acme",
            "company_slug": "old",
            "title": "Software Engineer, New Grad",
            "location": "Austin, TX",
            "url": "https://example.com/old",
            "season": "New Grad 2027",
            "is_open": True,
            "first_seen_at": "2026-07-01T00:00:00Z",
            "last_seen_at": "2026-07-01T00:00:00Z",
            "canonical_id": "canonical-1",
            "aliases": ["greenhouse:new:2"],
        },
    }
    alias = models.Job(
        id="greenhouse:new:2", source="greenhouse", company="Acme",
        company_slug="new", title="Software Engineer, New Grad",
        location="Paris, France", url="https://example.com/new",
        canonical_id="canonical-1",
    )
    results = [
        (
            {"ats": "greenhouse", "slug": "new", "name": "Acme"},
            Fetch([alias], complete=False, incomplete_reason=models.INCOMPLETE_CAPPED),
            None,
        ),
    ]

    kept, _ok, complete, seen, *_rest = pipeline._keep_matching(
        results,
        {"cycles": ["New Grad 2027"], "regions": ["US"], "role_scope": "tech"},
        {},
        existing,
    )
    store.upsert(existing, [vars(job) for job in kept], complete, seen_ids=seen)

    assert kept == []
    assert existing["greenhouse:old:1"]["is_open"] is False
    assert existing["greenhouse:old:1"]["closed_reason"] == "out-of-scope"


def test_alias_change_reuses_the_stored_verified_class():
    existing = {
        "greenhouse:old:1": {
            "id": "greenhouse:old:1",
            "source": "greenhouse",
            "company": "Acme",
            "company_slug": "old",
            "title": "Software Engineer, New Grad",
            "location": "Austin, TX",
            "url": "https://example.com/old",
            "season": "New Grad 2027",
            "season_inferred": False,
            "is_open": True,
            "first_seen_at": "2026-07-01T00:00:00Z",
            "last_seen_at": "2026-07-01T00:00:00Z",
            "canonical_id": "canonical-1",
            "aliases": ["greenhouse:new:2"],
        },
    }
    alias = models.Job(
        id="greenhouse:new:2", source="greenhouse", company="Acme",
        company_slug="new", title="Software Engineer, New Grad",
        location="Austin, TX", url="https://example.com/new",
        canonical_id="canonical-1",
    )

    kept, *_rest = pipeline._keep_matching(
        [(
            {"ats": "greenhouse", "slug": "new", "name": "Acme"},
            Fetch([alias], complete=True),
            None,
        )],
        {"cycles": ["New Grad 2027"], "regions": ["US"], "role_scope": "tech"},
        {},
        existing,
    )

    assert len(kept) == 1
    assert kept[0].season == "New Grad 2027"
    assert kept[0].season_inferred is False
    assert kept[0].level_tier == "new_grad"


def _one(title, days_ago=3, location="New York, NY", jid="greenhouse:acme:1",
         site=None):
    from datetime import timedelta

    posted = None
    if days_ago is not None:
        posted = (datetime.now(UTC) - timedelta(days=days_ago)).strftime(
            "%Y-%m-%dT00:00:00Z")
    job = models.Job(id=jid, source="greenhouse", company="Acme",
                     company_slug="acme", title=title, location=location,
                     url="https://x", posted_at=posted)
    company = {"ats": "greenhouse", "slug": "acme", "name": "Acme"}
    if site:
        company = {"ats": "workday", "slug": "acme", "name": "Acme", "site": site}
    return [(company, Fetch([job]), None)]


class TestClassAssignment:
    """Which graduating class a role is filed under, and when it's kept."""

    CFG = {"cycles": ["New Grad 2027", "New Grad 2026"], "regions": ["US"],
           "role_scope": "tech", "infer_undated": True,
           "infer_max_age_days": 45, "max_age_days": 270}

    def _keep(self, results, existing=None, cfg=None):
        kept, *_ = pipeline._keep_matching(results, cfg or self.CFG, {}, existing or {})
        return kept

    def test_title_class_is_used(self):
        kept = self._keep(_one("2027 New Grad Software Engineer"))
        assert [(j.season, j.season_inferred) for j in kept] == [("New Grad 2027", False)]

    def test_untracked_class_in_title_is_dropped(self):
        assert self._keep(_one("New Grad Software Engineer (Class of 2025)")) == []

    def test_fresh_unstated_role_is_kept_without_inventing_a_class(self):
        kept = self._keep(_one("Software Engineer, New Grad"))
        assert [(j.season, j.season_inferred) for j in kept] == [
            (filters.NOT_STATED, True)]

    def test_class_named_on_an_earlier_run_is_sticky(self):
        existing = {"greenhouse:acme:1": {"season": "New Grad 2026",
                                          "season_inferred": False}}
        kept = self._keep(_one("Software Engineer, New Grad", days_ago=300), existing)
        assert [(j.season, j.season_inferred) for j in kept] == [("New Grad 2026", False)]

    def test_titled_role_uses_the_long_window(self):
        assert len(self._keep(_one("Software Engineer, New Grad", days_ago=200))) == 1
        assert self._keep(_one("Software Engineer, New Grad", days_ago=300)) == []

    def test_level_role_uses_the_short_window(self):
        assert len(self._keep(_one("Software Engineer I", days_ago=10))) == 1
        assert self._keep(_one("Software Engineer I", days_ago=60)) == []

    def test_undated_titled_role_is_kept_but_undated_level_role_is_not(self):
        assert len(self._keep(_one("Software Engineer, New Grad", days_ago=None))) == 1
        assert self._keep(_one("Software Engineer I", days_ago=None)) == []

    def test_interns_and_seniors_never_enter(self):
        assert self._keep(_one("Software Engineer Intern, Summer 2027")) == []
        assert self._keep(_one("Senior Software Engineer")) == []

    def test_level_and_evidence_are_recorded(self):
        kept = self._keep(_one("Associate Software Engineer"))
        assert kept[0].level_tier == "level"
        assert kept[0].level_evidence

    def test_university_site_promotes_unlabeled_titles(self):
        kept = self._keep(_one("Software Engineer", site="futureforce_newgradroles"))
        assert [j.level_tier for j in kept] == ["program"]
        assert kept[0].level_evidence == "university careers site"

    def test_hardware_needs_the_hardware_section(self):
        title = "ASIC Design Engineer, New College Grad"
        assert len(self._keep(_one(title), cfg={**self.CFG, "include_hardware": True})) == 1
        assert self._keep(_one(title), cfg={**self.CFG, "include_hardware": False}) == []


class TestRegionConfig:
    """regions config must be honored end-to-end (Canada was silently dropped)."""

    def _keep(self, location, regions):
        cfg = {"cycles": ["New Grad 2027", "New Grad 2026"], "regions": regions,
               "role_scope": "tech"}
        kept, *_ = pipeline._keep_matching(
            _one("Software Engineer, New Grad 2027", location=location), cfg, {}, {})
        return kept

    def test_us_only_drops_canada(self):
        assert self._keep("Toronto, Ontario, Canada", ["US"]) == []

    def test_us_and_canada_keeps_canada(self):
        assert len(self._keep("Toronto, Ontario, Canada", ["US", "Canada"])) == 1

    def test_us_and_canada_still_keeps_us(self):
        assert len(self._keep("New York, NY", ["US", "Canada"])) == 1


class TestWorkdayRotation:
    """Workday is sharded across runs; unread tenants can't close roles."""

    def _boards(self, n):
        return [{"ats": "workday", "slug": f"t{i}", "name": f"T{i}", "wd": "wd1",
                 "site": "External"} for i in range(n)] + [
            {"ats": "greenhouse", "slug": "gh", "name": "GH"}]

    def test_every_tenant_is_read_once_per_rotation(self, monkeypatch):
        boards = self._boards(30)
        seen = set()
        for shard in range(3):
            monkeypatch.setattr(pipeline, "load_stats", lambda s=shard: {"workday_shard": s})
            chosen, *_ = pipeline._workday_rotation(boards, {"workday_shards": 3})
            assert any(c["ats"] == "greenhouse" for c in chosen)
            seen |= {c["slug"] for c in chosen if c["ats"] == "workday"}
        assert seen == {f"t{i}" for i in range(30)}

    def test_one_shard_reads_everything(self, monkeypatch):
        monkeypatch.setattr(pipeline, "load_stats", lambda: {})
        boards = self._boards(5)
        chosen, *_ = pipeline._workday_rotation(boards, {"workday_shards": 1})
        assert len(chosen) == len(boards)


class TestStatsState:
    def test_stats_write_is_atomic_and_preserves_fetch_time(self, tmp_path, monkeypatch):
        path = tmp_path / "stats.json"
        monkeypatch.setattr(paths, "STATS_PATH", str(path))
        stats = {"generated_at": "2026-08-06T20:00:00Z", "open_total": 1}

        pipeline.write_stats(stats)

        loaded = pipeline.load_stats(str(path))
        assert loaded["fetched_at"] == "2026-08-06T20:00:00Z"
        assert not any(tmp_path.glob("*.tmp"))

    def test_corrupt_stats_are_fatal_instead_of_replaced_with_now(self, tmp_path):
        path = tmp_path / "stats.json"
        path.write_text("{}", encoding="utf-8")
        with pytest.raises(pipeline.StatsCorrupt):
            pipeline.load_stats(str(path))


class TestDetectionLatency:
    # A fixed "now" so the window is measured against the fixtures, not the
    # day the suite happens to run.
    NOW = datetime(2026, 7, 16, tzinfo=UTC)

    def test_mixed_naive_and_aware_does_not_crash(self):
        # Regression: a single offset-less posted_at next to a Z-suffixed
        # first_seen_at crashed every run with TypeError (2026-07-15 outage).
        existing = {
            "a": {"posted_at": "2026-07-15T18:00:00",   # naive from the ATS
                  "first_seen_at": "2026-07-15T21:00:00Z"},
            "b": {"posted_at": "2026-07-15T10:00:00Z",
                  "first_seen_at": "2026-07-15T11:00:00Z"},
        }
        out = _detection_latency(existing, now=self.NOW)
        assert out["sample_size"] == 2
        assert out["median_minutes"] == 120.0  # median of 180 and 60

    def test_empty_store(self):
        out = _detection_latency({})
        assert out["median_minutes"] is None
        assert out["p95_minutes"] is None
        assert out["sample_size"] == 0
        assert out["window_days"] == 7

    def test_old_postings_outside_window_excluded(self):
        # The window bounds when the role was PUBLISHED. It used to bound the
        # detection delay instead, so a role published in January and first
        # seen in July counted as a 6-day "detection".
        existing = {
            "old": {"posted_at": "2026-01-01T09:30:00Z",
                    "first_seen_at": "2026-01-07T09:30:00Z"},
        }
        assert _detection_latency(existing, now=self.NOW)["sample_size"] == 0

    def test_date_only_timestamps_are_excluded(self):
        # A bare date is assumed midnight; measuring minutes against it invents
        # up to 24h of latency. These roles are out of the metric entirely.
        existing = {
            "dateonly": {"posted_at": "2026-07-15",
                         "first_seen_at": "2026-07-15T18:00:00Z"},
            "midnight": {"posted_at": "2026-07-15T00:00:00Z",
                         "first_seen_at": "2026-07-15T18:00:00Z"},
            "exact": {"posted_at": "2026-07-15T10:00:00Z",
                      "first_seen_at": "2026-07-15T11:00:00Z"},
        }
        out = _detection_latency(existing, now=self.NOW)
        assert out["sample_size"] == 1
        assert out["median_minutes"] == 60.0

    def test_reports_p95_alongside_median(self):
        existing = {
            str(i): {"posted_at": "2026-07-15T10:00:00Z",
                     "first_seen_at": f"2026-07-15T10:{i:02d}:00Z"}
            for i in range(1, 21)
        }
        out = _detection_latency(existing, now=self.NOW)
        assert out["sample_size"] == 20
        assert out["p95_minutes"] >= out["median_minutes"]


class TestDateSourceMigration:
    def test_legacy_records_get_a_shape_derived_label(self):
        from newgrad_engine.pipeline import _migrate_date_sources
        existing = {
            "a": {"posted_at": "2026-06-01T08:00:00-04:00"},          # real time
            "b": {"posted_at": "2026-06-01T00:00:00Z"},               # a day
            "c": {"posted_at": None},
            "d": {"posted_at": "2026-06-02T10:00:00Z",
                  "posted_at_source": "relative_derived"},            # labeled: kept
        }
        _migrate_date_sources(existing)
        assert existing["a"]["posted_at_source"] == "exact"
        assert existing["b"]["posted_at_source"] == "date_only"
        assert "posted_at_source" not in existing["c"]
        assert existing["d"]["posted_at_source"] == "relative_derived"


class TestOutOfScopeSweep:
    def test_foreign_open_record_is_closed_from_the_store_alone(self):
        # The Lausanne case: admitted under an older filter, then unreachable
        # by fetch-based closure because Medtronic's board is capped. Scope is
        # our own verdict — no fetch evidence required.
        from newgrad_engine.pipeline import _close_out_of_scope
        cfg = {"regions": ["US"]}
        existing = {
            "a": {"is_open": True, "location": "Lausanne, Vaud, Switzerland"},
            "b": {"is_open": True, "location": "Austin, TX"},
            "c": {"is_open": False, "location": "Paris, France"},   # already closed
            "d": {"is_open": True, "location": "—"},                # no location: leave
        }
        assert _close_out_of_scope(existing, cfg) == 1
        assert existing["a"]["is_open"] is False
        assert existing["a"]["closed_reason"] == "out-of-scope"
        assert existing["b"]["is_open"] is True
        assert existing["d"]["is_open"] is True

    def test_sweep_is_off_when_international_is_included(self):
        from newgrad_engine.pipeline import _close_out_of_scope
        cfg = {"regions": ["US"], "include_international": True}
        existing = {"a": {"is_open": True, "location": "Paris, France"}}
        assert _close_out_of_scope(existing, cfg) == 0
        assert existing["a"]["is_open"] is True


class TestSecondChances:
    """Boards a paused provider turned away are asked again, within budget.

    From 2026-11-22, failing them instead burned all ~1,900 Workday boards
    through one Cloudflare flag per run.
    """

    GOOD = {"ats": "greenhouse", "slug": "fine", "name": "Fine"}
    WD = {"ats": "workday", "slug": "acme", "site": "Careers", "name": "Acme"}

    class _Limiter:
        def __init__(self, waits):
            self.waits = list(waits)

        def next_resume(self):
            return self.waits.pop(0) if self.waits else None

    @staticmethod
    def _results():
        return [
            (TestSecondChances.GOOD, pipeline.models.Fetch([], complete=True), None),
            (TestSecondChances.WD, pipeline.models.Fetch(complete=False),
             "ProviderPaused: provider paused after a bot challenge (40s left)"),
        ]

    @pytest.fixture
    def slept(self, monkeypatch):
        naps = []

        async def nap(seconds):
            naps.append(seconds)

        monkeypatch.setattr(pipeline.asyncio, "sleep", nap)
        return naps

    def test_turned_away_boards_are_asked_again_once_the_pause_ends(self, slept):
        results, asked = self._results(), []

        async def refetch(company):
            asked.append(company["slug"])
            return company, pipeline.models.Fetch([], complete=True), None

        asyncio.run(pipeline._second_chances(results, refetch, self._Limiter([40.0]), float("inf")))
        assert asked == ["acme"]  # the healthy board is not refetched
        assert slept == [40.0]
        assert results[1][2] is None

    def test_it_keeps_trying_through_repeated_pauses(self, slept):
        results, outcomes = self._results(), iter([
            "BotChallenge: bot challenge (429, cf-mitigated) from acme.wd1", None,
        ])

        async def refetch(company):
            return company, pipeline.models.Fetch([], complete=True), next(outcomes)

        asyncio.run(pipeline._second_chances(
            results, refetch, self._Limiter([60.0, 120.0]), float("inf")))
        assert slept == [60.0, 120.0]
        assert results[1][2] is None

    def test_it_stops_when_the_budget_cannot_cover_the_pause(self, slept):
        results = self._results()

        async def refetch(company):  # pragma: no cover - must not be called
            raise AssertionError("asked past the budget")

        async def go():
            deadline = asyncio.get_running_loop().time() + 30
            await pipeline._second_chances(results, refetch, self._Limiter([300.0]), deadline)

        asyncio.run(go())
        assert slept == []
        assert pipeline.net_turned_away(results[1][2])  # still reported as turned away
