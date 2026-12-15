"""Render the public-facing README.md (the product) + a CSV tracker.

Sections are the evidence tiers (new grad, programs, level I, posting text)
plus hardware, in that order. Roles are sorted by their PUBLISHED date (newest
on top), and that date is frozen per role so the page behaves like a ladder.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from . import (
    config,
    display,
    filters,
    grouping,
    h1b,
    paths,
    priority,
    radar,
    sponsorship,
)


def _engine_metrics() -> str:
    """One-line observability summary from the last run, if available."""
    try:
        with open(paths.STATS_PATH, encoding="utf-8") as f:
            stats = json.load(f)
    except (OSError, ValueError):
        return ""
    sources = len(stats.get("companies_by_source", {}))
    total = stats.get("companies_total", 0)
    ok = stats.get("fetched_ok", 0)
    # Both denominators, because quoting only the attempted-boards rate reads as
    # "we polled everything" when quarantined endpoints were never tried.
    line = (
        f"_Engine (last run): {ok:,} of {total:,} registered boards returned "
        f"successfully across {sources} ATS platforms "
        f"({int(stats.get('fetch_success_rate', 0) * 100)}% of boards attempted, "
        f"{int(stats.get('fetch_success_rate_registry', 0) * 100)}% of the full "
        f"registry) · completed in {stats.get('duration_seconds', 0)}s"
    )
    partial = stats.get("snapshots_partial")
    if partial:
        line += (
            f" · {partial} board(s) returned a capped result set, so their roles "
            "were not eligible to be closed this run"
        )
    coverage = stats.get("posted_date_coverage")
    if coverage is not None:
        line += f" · employer or source-derived date on {int(coverage * 100)}% of open roles"
    return line + "._"


def _as_of(value: str | None = None) -> datetime:
    try:
        return datetime.strptime((value or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=UTC
        )
    except ValueError:
        return datetime.now(UTC)


def _now_str(data_as_of: str | None = None) -> str:
    return _as_of(data_as_of).strftime("%b %d, %Y at %H:%M UTC")


# GitHub renders the README in a column that is narrower than this table wants
# to be (the repo sidebar takes a chunk of it), and a table can never be
# narrower than the longest unbreakable word in each column. Six such words —
# "Securityriskadvisors", "Telecommunications", "Massachusetts," and friends —
# already add up to more than the column, so the browser pushed the last cell
# off the right edge no matter how much the rest wrapped.
#
# This softening is half the fix and was never enough on its own: with seven
# columns the per-column floors alone exceeded the space, so whatever sat last
# stayed unreachable, and that was Apply. The other half is in _cells: Apply is
# now the third column and Category is gone. Both halves matter: this one keeps
# a single 20-character employer name from dictating the table's width.
#
# A zero-width space is a break opportunity: invisible, copies as nothing, and
# only used if a line actually has to break there. <wbr> says the same thing in
# HTML but GitHub's sanitizer strips it, so U+200B is what survives the render.
ZWSP = "​"

# Runs with no break opportunity in them already (spaces, hyphens and slashes
# are ones the browser can use on its own).
_LONG_RUN = re.compile(r"[^\s\-/–—]{13,}")


def _breakable(text: str, chunk: int = 10) -> str:
    """Let long words wrap, so no single word dictates the table's width."""

    # Never reach into a link: a break inserted inside a URL would be invisible
    # here and a dead Apply button there.
    if "](" in text or "://" in text:
        return text

    def soften(match: re.Match) -> str:
        run = match.group(0)
        # Break at the word's own seams first — "WallStreetQuants" reads fine
        # split after "Wall"; chunking is the fallback for names like
        # "Securityriskadvisors" that offer nothing to break on.
        pieces = []
        for piece in re.sub(r"(?<=[a-z0-9])(?=[A-Z])", ZWSP, run).split(ZWSP):
            while len(piece) > chunk + 2:
                pieces.append(piece[:chunk])
                piece = piece[chunk:]
            pieces.append(piece)
        return ZWSP.join(pieces)

    return _LONG_RUN.sub(soften, text)


def _md_cell(text: str) -> str:
    return (text or "—").replace("|", "/").replace("\n", " ").strip() or "—"


def _short_location(loc: str, limit: int = 40) -> str:
    loc = _md_cell(loc)
    if len(loc) <= limit:
        return loc
    parts = [p.strip() for p in loc.replace(";", ",").split(",") if p.strip()]
    if len(parts) > 1:
        return f"{parts[0]} +{len(parts) - 1} more"
    return loc[: limit - 1].rstrip() + "…"


def _date_str(record: dict) -> str:
    """The published date string we sort/display by (frozen per role)."""
    # Display only a REAL published date (no first_seen fallback) — undated -> dash.
    return record.get("posted_at") or ""


def _sort_key(record: dict):
    # Dated roles first (newest), undated sink to the bottom; first_seen breaks
    # ties so undated roles still have a stable, newest-first order.
    return ((record.get("posted_at") or "")[:10], (record.get("first_seen_at") or "")[:19])


def _pretty_date(record: dict) -> str:
    iso = _date_str(record)
    if not iso:
        return "—"
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%b %d, %Y")
    except ValueError:
        return iso[:10]


def _is_new(record: dict, hours: int = 48) -> bool:
    # For a grouped row, "new" means any of its openings is new. The row's
    # representative is the oldest member on purpose (stable id), so reading
    # only its own first_seen would hide a requisition added this morning.
    seen = (record.get("opening_newest") or record.get("first_seen_at") or "")[:19]
    if not seen:
        return False
    try:
        seen_dt = datetime.strptime(seen, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return False
    return datetime.now(UTC) - seen_dt <= timedelta(hours=hours)


REMOTE_MARK = "🆁"  # U+1F181 — a squared R, so it reads as a badge, not a word


def _cells(record: dict) -> tuple[str, str, str, str, str, str]:
    company = _breakable(_md_cell(record.get("company")))
    if h1b.badge(h1b.approvals_for(record.get("company") or "")):
        company += " ✓"
    # The remote mark sits beside the H-1B ✓ in the first column, where the eye
    # already goes for row-level markers. Every table row IS one role, so a
    # per-role marker is unambiguous here.
    if filters.is_remote(record.get("location") or "", record.get("title") or ""):
        company += f" {REMOTE_MARK}"
    title = _breakable(_md_cell(record.get("title")))
    is_open = record.get("is_open", True)
    url = record.get("url") or ""
    marks = [sponsorship.flag(record.get("sponsorship")), *display.badges(record),
             "🆕" if _is_new(record) and is_open else ""]
    marks = " ".join(m for m in marks if m)
    if marks:
        title = f"{title} {marks}"
    # The employer opened this same job more than once. Say so on the row and
    # link every requisition, rather than repeating the row N times.
    openings = record.get("openings") or 1
    if openings > 1:
        title += f" _({openings} openings)_"
    # APPLY IS THE THIRD COLUMN, never the last: as the last cell it was the one
    # GitHub's narrow README column pushed off screen.
    apply = "Closed" if not is_open else (f"[Apply]({url})" if url else "—")
    if is_open and url and openings > 1:
        extra = [u for u in (record.get("opening_urls") or []) if u]
        apply = " ".join(
            [f"[Apply]({url})"]
            + [f"[#{i + 2}]({u})" for i, u in enumerate(extra[:6])]
        )
    return (
        company, title, apply,
        _breakable(_short_location(record.get("location"))),
        _breakable(_md_cell(display.why(record))),
        _pretty_date(record),
    )


def _row(record: dict) -> str:
    company, title, apply, location, why, posted = _cells(record)
    return f"| {company} | {title} | {apply} | {location} | {why} | {posted} |"


def _region_label(cfg: dict) -> str:
    if not config.restrict_region(cfg):
        return "Worldwide"
    parts = []
    if config.want_us(cfg):
        parts.append("United States")
    if config.want_canada(cfg):
        parts.append("Canada")
    return " & ".join(parts) if parts else "United States"


def _company_count() -> tuple[int, int]:
    """(board endpoints, unique employers)."""
    try:
        with open(paths.COMPANIES_PATH, encoding="utf-8") as f:
            companies = json.load(f)
    except (OSError, ValueError):
        return 0, 0
    return len(companies), len({(c.get("name") or "").strip().lower() for c in companies})


def _raw_feed_url() -> str:
    """The feed served straight from the repo (no Pages dependency)."""
    return f"https://raw.githubusercontent.com/{config.repo_slug()}/main/docs/feed.xml"


def _email_subscribe_url() -> str:
    """One-click feed-to-email signup, prefilled with our feed."""
    return f"https://feedrabbit.com/subscriptions/new?url={quote(_raw_feed_url(), safe='')}"


def _header(cfg: dict, total_open: int, companies: int, new_week: int,
            employers: int | None = None,
            shown: int | None = None,
            by_section: dict[str, int] | None = None,
            by_class: dict[str, int] | None = None,
            data_as_of: str | None = None) -> list[str]:
    """The README's opening block.

    `total_open` is every open role (what the API and dashboard report); `shown`
    is how many survived the per-company cap in these tables.
    """
    count_phrase = f"{total_open} open roles"
    if shown is not None and shown != total_open:
        count_phrase = f"{total_open} open roles ({shown} listed below)"
    region = _region_label(cfg)
    cycles = config.cycles(cfg)
    pages = config.pages_base()
    repo = config.repo_slug()
    max_yoe = config.max_yoe(cfg)
    stats_url = quote(f"{pages}/api/stats.json", safe="")
    section_line = ""
    if by_section:
        section_line = " · ".join(
            f"[{display.SECTION_SHORT[s]}: {by_section.get(s, 0)}](#{_anchor(s)})"
            for s in display.sections(cfg)
        )
    class_line = ""
    if by_class:
        class_line = " · ".join(
            f"{label}: {by_class.get(label, 0)}"
            for label in [*cycles, filters.NOT_STATED] if by_class.get(label)
        )
    signup = config.signup_endpoint(cfg)
    links = [f"**[🖥️ Live dashboard]({pages}/)**", f"**[📡 RSS]({pages}/feed.xml)**",
             f"**[⚙️ JSON API]({pages}/api/jobs.json)**",
             "**[📊 CSV](data/newgrad.csv)**"]
    if signup:
        links.append(f"**[✉️ Email alerts]({pages}/#subscribe)**")
    return [
        '<div align="center">',
        "",
        "# 🎓 New Grad 2027 Tech Jobs",
        "",
        "**A self-updating engine that finds full-time new-grad and entry-level "
        "tech roles straight from company job boards, and tells you exactly why "
        "each one counts as entry level.**",
        "",
        f"[![CI](https://img.shields.io/github/actions/workflow/status/{repo}/ci.yml"
        f"?branch=main&label=tests&style=flat-square&color=3fb950)]"
        f"(https://github.com/{repo}/actions/workflows/ci.yml)&nbsp;"
        f"[![Open roles](https://img.shields.io/badge/dynamic/json?label=open%20roles"
        f"&query=open_total&url={stats_url}&color=2f81f7&style=flat-square)]({pages}/)&nbsp;"
        "![Updates](https://img.shields.io/badge/updates-every%2030%20min-3fb950"
        "?style=flat-square)&nbsp;"
        f"[![RSS](https://img.shields.io/badge/RSS-subscribe-e67e22?style=flat-square)]"
        f"({pages}/feed.xml)",
        "",
        f"### {count_phrase} · {new_week} new this week",
        "",
        f"{(employers or companies):,} employers tracked · data as of "
        f"{_now_str(data_as_of)}",
        "",
        section_line,
        "",
        (f"_Graduating class named by the employer: {class_line}_" if class_line else ""),
        "",
        " · ".join(links),
        "",
        "</div>",
        "",
        "> [!TIP]",
        "> **⭐ Star this repo** to save it. New roles land at the top of each "
        "section, and the [RSS feed]" f"({pages}/feed.xml) announces them as "
        "they're found.",
        "",
        "## Why this list is different",
        "",
        "Only about **1 in 50** entry-level tech postings says \"new grad\" in "
        "the title. The rest are called *Software Engineer I*, *Associate "
        "Developer*, *Junior Data Engineer*, or just *Software Engineer* with "
        "\"0-1 years of experience\" buried in the description. A keyword list "
        "misses most of them. This engine reads all of them:",
        "",
        "| | |",
        "|---|---|",
        "| 🎓 **Every way employers say \"new grad\"** | New Grad, New College "
        "Grad (NCG), University/College Graduate, Early Career, Entry Level, "
        "Campus Hire, Class of 2027, Graduate Program, Rotational/Development "
        "Program, AI Residency, and more, while rejecting the look-alikes "
        "(\"Early Careers Recruiter\", \"University Park, IL\", interns, "
        "senior roles). |",
        "| 📄 **Reads the posting, not just the title** | A level-less title is "
        f"listed only if its posting asks for at most {max_yoe:g} year(s) of "
        "experience or explicitly welcomes recent graduates. A *New Grad* title "
        "whose posting asks for 3+ years gets a ⚠️ instead of being hidden. |",
        "| 🧾 **Shows its evidence** | Every row's *Why it's here* column quotes "
        "the phrase that put it on the list, the graduating class when the "
        "employer named one, and the experience the posting asks for. |",
        "| 🛂 **Visa & clearance intel** | 🇺🇸 / 🛂 flags read from every "
        "posting, ✓ for employers with a real H-1B record (USCIS data), and 🔒 "
        "when a security clearance is required. |",
        "| ⚙️ **An engine, not a spreadsheet** | "
        f"{companies:,} job-board endpoints ({(employers or companies):,} "
        "employers) across 12 ATS platforms, polled automatically through "
        "GitHub Actions. Full source and tests in this repo. |",
        "",
        "## Scope",
        "",
        "| | |",
        "|---|---|",
        "| **Roles** | Full-time software, data, ML/AI, infrastructure, security, "
        "quant, embedded"
        + (", and hardware/silicon" if config.include_hardware(cfg) else "")
        + " roles open to new graduates |",
        f"| **Graduating classes** | {', '.join(cycles)} (most postings never name "
        "a year; those are shown with no class rather than a guessed one) |",
        f"| **Region** | {region}"
        + (" (primary), with a separate International section"
           if config.include_international(cfg) else "")
        + " |",
        "| **Not included** | Internships, co-ops, senior/staff/manager roles, "
        "and roles whose posting asks for 3+ years |",
        "",
        "## How to read the tables",
        "",
        "<details>",
        "<summary><b>Columns, flags and sections</b> (click to expand)</summary>",
        "",
        "- Each section is **newest posting on top**. *Posted* is the date the "
        "company published the role.",
        "- **Why it's here** is the evidence: the title phrase that matched "
        "(e.g. *New Grad*, *Engineer I*), the graduating class when the employer "
        "stated one (*Class of 2027*), and the experience the posting asks for.",
        f"- **{REMOTE_MARK}** after a company = this role is remote. **✓** = the "
        f"employer had {h1b.BADGE_THRESHOLD}+ H-1B approvals in "
        f"{h1b.window_label() or 'recent fiscal years'} "
        "([USCIS H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub)); "
        "no ✓ means we can't prove it, not that they won't sponsor.",
        "- **Flags after a role:** 🇺🇸 = U.S. citizenship required · 🛂 = won't "
        "sponsor a visa · 🔒 = security clearance required · ⚠️ = titled new "
        "grad but the posting asks for 3+ years · 🎓PhD = PhD required · "
        "🆕 = found in the last 48 hours.",
        "- **_(3 openings)_** = the employer posted the same job several times; "
        "each requisition is linked (**Apply**, **#2**, **#3**).",
        "- Track your applications with [`data/newgrad.csv`](data/newgrad.csv) "
        "(opens in Excel / Google Sheets).",
        "",
        "</details>",
        "",
        "---",
        "",
    ]


def _anchor(section: str) -> str:
    return f"section-{section.replace('_', '-')}"


def _footer() -> list[str]:
    return [
        "---",
        "",
        "## Hiring timeline",
        "",
        "New-grad roles posted per week, from each role's real published date, "
        "redrawn on every run:",
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="docs/trends-dark.svg">',
        '  <img alt="New-grad roles posted per week, drawn from real published dates" '
        'src="docs/trends-light.svg">',
        "</picture>",
        "",
        "## How it stays current",
        "",
        "A small Python engine reads public company hiring feeds directly, keeps "
        "the roles open to new graduates, de-duplicates across sources, records "
        "each role's published date once (so it never shifts), and regenerates "
        "this page through GitHub Actions.",
        "",
        _engine_metrics(),
        "",
        "## How this list is built",
        "",
        "[METHODOLOGY.md](METHODOLOGY.md) documents exactly what every label "
        "claims: how a role qualifies as entry level, what the experience and "
        "class columns mean, what the ✓ H-1B badge does and doesn't mean, how a "
        "role gets closed, and which limitations are known.",
        "",
        "## Contributing",
        "",
        "Adding a company takes one line, see [CONTRIBUTING.md](CONTRIBUTING.md), "
        "or [open a request](../../issues/new?template=add-company.yml) with the "
        "board URL. **Spotted something wrong?** "
        "[Report the exact field](../../issues/new?template=wrong-data.yml) "
        "(wrong level, wrong class, closed role, bad sponsorship flag). Those "
        "reports usually fix a rule, which fixes every other role too.",
        "",
        "Built on the MIT-licensed [internship engine by zshah101]"
        "(https://github.com/zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships), "
        "re-targeted at new-grad hiring. See [ARCHITECTURE.md](ARCHITECTURE.md) · "
        "[SECURITY.md](SECURITY.md) · [PRIVACY.md](PRIVACY.md) · [LICENSE](LICENSE).",
        "",
        "## Note on dates",
        "",
        "The **Posted** column shows when a role was published, with the newest at "
        "the top. Portals that don't expose a date show a dash (—) instead of a "
        "guessed one. Roles can close at any time, so always confirm on the "
        "company's own site before applying.",
        "",
    ]


def _select(rows: list[dict], limit, per_company) -> list[dict]:
    """Pick which rows to show, then order them newest-first for display.

    1) cap each company to `per_company` (variety, newest kept),
    2) if still over `limit`, keep the most sought-after companies first,
    3) display newest on top.
    """
    rows = sorted(rows, key=_sort_key, reverse=True)
    if per_company:
        seen: dict[str, int] = {}
        capped = []
        for r in rows:
            c = (r.get("company") or "").strip().lower()
            if seen.get(c, 0) >= per_company:
                continue
            seen[c] = seen.get(c, 0) + 1
            capped.append(r)
        rows = capped
    if limit and len(rows) > limit:
        rows = sorted(rows, key=lambda r: priority.rank(r.get("company")))[:limit]
    return sorted(rows, key=lambda r: _date_str(r)[:10], reverse=True)


def _region_of(record: dict) -> str:
    return "US" if filters.is_united_states(record.get("location") or "") else "International"


def _new_this_week(open_jobs: list[dict], data_as_of: str | None = None) -> int:
    cutoff = (_as_of(data_as_of) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    return sum(1 for r in open_jobs if (r.get("first_seen_at") or "") >= cutoff)


def _radar_section(store_data: dict, cycle: str, cap: int = 30,
                   data_as_of: str | None = None) -> list[str]:
    """The Drop Radar: when companies usually open new-grad hiring. Empty until
    the engine has observed real posting dates (or verified windows exist)."""
    rows = radar.rows(store_data, cycle, today=_as_of(data_as_of).date())
    if not rows:
        return []
    waiting = [r for r in rows if r["status"] == "waiting" and radar.is_actionable(r)]
    opened = [r for r in rows if r["status"] == "open"]
    dropped = [r for r in rows if r["status"] == "dropped"]
    ordered = waiting + opened[:8] + dropped[:4]

    pages = config.pages_base()
    lines = [
        '<a id="drop-radar"></a>',
        "",
        f"## 📅 Drop Radar: when companies post for {cycle}",
        "",
        "🎯 = the employer's **own posted date** for a role that named this "
        "class, read from their careers API. ✅ = live in the list above. Dates "
        "are projected from what the engine itself observed; treat them as when "
        "to **start watching**.",
        "",
        "| Company | Last time | Expected this cycle | Status |",
        "|---|---|---|---|",
    ]
    for r in ordered[:cap]:
        if r["status"] == "open":
            status = f"✅ [open now]({r['url']})" if r["url"] else "✅ open now"
        elif r["status"] == "dropped":
            status = "🗓️ dropped"
        else:
            status = "⏳ waiting"
        mark = "🎯 " if r.get("source") == "engine" else ""
        lines.append(
            f"| {mark}{_md_cell(r['company'])} | {radar.pretty_last(r)} | "
            f"{radar.pretty_expected(r)} | {status} |"
        )
    lines.extend([
        "",
        f"_{len(rows)} companies on the [full radar]({pages}/#radar)._",
        "",
    ])
    return lines


def _closed_section(store_data: dict, cycles: list[str],
                    days: int = 14, cap: int = 40,
                    data_as_of: str | None = None) -> list[str]:
    """Roles that recently closed, kept visible (collapsed) so nobody wastes an
    application on a listing that just died."""
    cutoff = (_as_of(data_as_of) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    allowed = set(cycles) | {filters.NOT_STATED}
    closed = [
        r for r in store_data.values()
        if not r.get("is_open") and (r.get("closed_at") or "") >= cutoff
        and r.get("season") in allowed
        and r.get("closed_reason") != "out-of-scope"
    ]
    if not closed:
        return []
    closed.sort(key=lambda r: r.get("closed_at") or "", reverse=True)
    closed = closed[:cap]
    lines = [
        "<details>",
        f"<summary><strong>Recently closed</strong>: {len(closed)} roles that "
        f"left the employer's board in the last {days} days</summary>",
        "",
        "_Closed = two consecutive complete reads of the employer's board no "
        "longer returned it._",
        "",
        "| Company | Role | Closed |",
        "|---|---|---|",
    ]
    for r in closed:
        closed_on = (r.get("closed_at") or "")[:10]
        lines.append(
            f"| {_md_cell(r.get('company'))} | {_md_cell(r.get('title'))} | {closed_on} |"
        )
    lines.extend(["", "</details>", ""])
    return lines


_TABLE_HEAD = [
    "| Company | Role | Apply | Location | Why it's here | Posted |",
    "|---|---|---|---|---|---|",
]


def generate(store_data: dict, data_as_of: str | None = None) -> dict:
    cfg = config.load_config()
    cycles = config.cycles(cfg)
    per_company = config.max_per_company(cfg)
    order = display.sections(cfg)

    open_jobs = [r for r in store_data.values() if r.get("is_open")]
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in open_jobs:
        groups.setdefault((_region_of(r), display.section_of(r, cfg)), []).append(r)

    sections: list[tuple[str, str, list[dict]]] = []
    displayed: list[dict] = []
    by_section: dict[str, int] = {}
    for region in ("US", "International"):
        for section in order:
            members = groups.get((region, section)) or []
            if region == "US":
                by_section[section] = len(members)
            # Group BEFORE selecting, so an employer that opened one job eight
            # times spends one row of the per-company budget instead of eight.
            rows = _select(
                grouping.group(members),
                config.section_limit(cfg, section),
                per_company,
            )
            if rows:
                sections.append((region, section, rows))
                displayed.extend(rows)

    shown_total = sum(r.get("openings") or 1 for r in displayed)
    by_class: dict[str, int] = {}
    for r in open_jobs:
        for label in (r.get("seasons") or [r.get("season") or filters.NOT_STATED]):
            by_class[label] = by_class.get(label, 0) + 1

    endpoints, employers = _company_count()
    lines = _header(cfg, len(open_jobs), endpoints,
                    _new_this_week(open_jobs, data_as_of), employers=employers,
                    shown=shown_total, by_section=by_section, by_class=by_class,
                    data_as_of=data_as_of)

    max_yoe = config.max_yoe(cfg)
    yoe_phrase = f"{max_yoe:g} year" if max_yoe == 1 else f"{max_yoe:g} years"
    for region, section, rows in sections:
        heading = display.SECTION_TITLES[section]
        if region != "US":
            heading += " (International)"
        else:
            lines.append(f'<a id="{_anchor(section)}"></a>')
            lines.append("")
        lines.append(f"## {heading}  ({len(rows)})")
        lines.append("")
        lines.append(f"_{display.SECTION_BLURBS[section].format(max_yoe=yoe_phrase)}_")
        lines.append("")
        lines.extend(_TABLE_HEAD)
        lines.extend(_row(r) for r in rows)
        lines.append("")

    if not displayed:
        lines.append(
            "_No matching roles right now; the list fills as companies post. "
            "Star it and check back._"
        )
        lines.append("")

    lines.extend(_radar_section(store_data, cycles[0], data_as_of=data_as_of))
    lines.extend(_closed_section(store_data, cycles, data_as_of=data_as_of))
    lines.extend(_footer())

    with open(paths.README_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # The CSV is the machine-readable export: EVERY open role belongs in it,
    # not just the rows that survived the README's per-company display cap.
    _write_csv(sorted(open_jobs, key=lambda r: _date_str(r)[:10], reverse=True), cfg)

    return {"open": shown_total, "companies": employers}


def _csv_safe(value):
    """Neutralize spreadsheet formula injection.

    Excel, Sheets and LibreOffice all execute a cell that opens with =, +, -
    or @. Job titles and company names come from third parties, so a posting
    titled `=HYPERLINK(...)` would run in the spreadsheet of anyone who opened
    our CSV. Prefixing an apostrophe makes the cell inert text.
    """
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


CSV_FIELDS = [
    "id", "company", "title", "section", "level_tier", "level_evidence",
    "grad_class", "yoe_min", "yoe_max", "yoe_conflict", "degree", "clearance",
    "category", "location", "work_mode", "sponsorship", "h1b_approvals",
    "salary", "skills", "posted_at", "posted_at_source", "first_seen_at", "url",
]


def _write_csv(open_jobs: list[dict], cfg: dict | None = None) -> None:
    cfg = cfg or config.load_config()
    buffer = io.StringIO()
    # Keep committed exports byte-stable on Windows and Linux.
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore",
                            lineterminator="\n")
    writer.writeheader()
    for r in open_jobs:
        row = {k: r.get(k, "") for k in CSV_FIELDS}
        row["section"] = display.section_of(r, cfg)
        row["grad_class"] = display.class_label(r)
        row["yoe_min"] = "" if r.get("yoe_min") is None else f"{r['yoe_min']:g}"
        row["yoe_max"] = "" if r.get("yoe_max") is None else f"{r['yoe_max']:g}"
        row["yoe_conflict"] = "yes" if r.get("yoe_conflict") else ""
        row["h1b_approvals"] = h1b.approvals_for(r.get("company") or "") or ""
        row["skills"] = "; ".join(r.get("skills") or [])
        row["work_mode"] = display.work_mode(r)
        writer.writerow({k: _csv_safe("" if v is None else v) for k, v in row.items()})

    # Written twice: data/ is the repo tracker people clone, docs/ is what
    # GitHub Pages serves.
    text = buffer.getvalue()
    os.makedirs(paths.DOCS_DIR, exist_ok=True)
    for target in (paths.CSV_PATH, os.path.join(paths.DOCS_DIR, "newgrad.csv")):
        with open(target, "w", newline="", encoding="utf-8") as f:
            f.write(text)
