"""Shared, display-only helpers: which section a role belongs to and how to say
why it is on the list. Used by the README, dashboard, feed, API and alerts so
every surface tells the same story about the same evidence."""

from __future__ import annotations

from . import config, filters, levels

SECTION_TITLES = {
    "new_grad": "🎓 New Grad & Early Career",
    "program": "🔁 Graduate Programs, Rotations & Residencies",
    "level": "🟢 Entry Level: Level I · Associate · Junior",
    "text": "📄 Entry Level by Posting: the posting asks for little or no experience",
    "hardware": "🔌 Hardware & Silicon (New Grad, NCG & Entry Level)",
}
SECTION_SHORT = {
    "new_grad": "New Grad",
    "program": "Program",
    "level": "Entry level",
    "text": "Entry level (posting)",
    "hardware": "Hardware",
}
SECTION_BLURBS = {
    "new_grad": "The employer's own title says new grad, new college grad (NCG), "
                "university/college grad, early career, entry level, or names a "
                "graduating class. The strongest evidence there is.",
    "program": "Structured programs for recent graduates: graduate schemes, "
               "rotational and development programs, AI residencies, and roles "
               "posted on a company's dedicated university-hiring site.",
    "level": "The title names an entry rung (Engineer I, SDE I, Associate "
             "Software Engineer, Junior Developer) and the posting doesn't ask "
             "for 3+ years. Open to new grads in practice, though not "
             "exclusively for them.",
    "text": "The title says nothing about level, but the posting itself asks for "
            "at most {max_yoe} of experience (or explicitly welcomes recent "
            "graduates). Read once from the posting text and cited in the last "
            "column.",
    "hardware": "Chip, electronics, RF, FPGA/ASIC, validation and test roles at "
                "every evidence level above, kept together for EE/CE grads.",
}

TIER_SHORT = {
    levels.TIER_NEW_GRAD: "New Grad",
    levels.TIER_PROGRAM: "Program",
    levels.TIER_LEVEL: "Entry level",
    levels.TIER_TEXT: "From posting",
}


def sections(cfg: dict) -> list[str]:
    order = list(config.SECTIONS)
    if not config.include_hardware(cfg):
        order.remove("hardware")
    return order


def section_of(record: dict, cfg: dict) -> str:
    if (config.include_hardware(cfg)
            and record.get("category") == "Hardware & Silicon"):
        return "hardware"
    tier = record.get("level_tier")
    return tier if tier in config.SECTIONS else "text"


def class_label(record: dict) -> str:
    """'2027', '2026/2027', or '' when the class isn't stated."""
    labels = record.get("seasons") or [record.get("season")]
    years = [str(config.class_year(lbl)) for lbl in labels if config.class_year(lbl)]
    return "/".join(sorted(years))


def yoe_label(record: dict) -> str:
    """The experience the posting requires: its largest stated minimum."""
    hi = record.get("yoe_max")
    if hi is None:
        hi = record.get("yoe_min")
    if hi is None:
        return ""
    if hi == 0:
        return "0 yrs"
    return f"{hi:g}+ yr" if hi == 1 else f"{hi:g}+ yrs"


def why(record: dict) -> str:
    """One compact phrase: the evidence, the class and the experience asked."""
    tier = record.get("level_tier")
    evidence = (record.get("level_evidence") or "").strip()
    parts = []
    if tier == levels.TIER_TEXT:
        if evidence.startswith("posting asks"):
            parts.append("Posting " + evidence.removeprefix("posting "))
        elif evidence:
            parts.append(f"Posting: \"{evidence.removeprefix('posting: ')}\"")
        else:
            parts.append("Posting text")
    elif evidence:
        parts.append(evidence[:40])
    else:
        parts.append(TIER_SHORT.get(tier, ""))
    cls = class_label(record)
    if cls:
        parts.append(f"Class of {cls}")
    yoe = yoe_label(record)
    if yoe and tier != levels.TIER_TEXT:
        parts.append(f"asks {yoe}")
    return " · ".join(p for p in parts if p)


CLEARANCE_MARK = "🔒"
CONFLICT_MARK = "⚠️"


def badges(record: dict) -> list[str]:
    out = []
    if record.get("clearance"):
        out.append(CLEARANCE_MARK)
    if record.get("yoe_conflict"):
        out.append(CONFLICT_MARK)
    if (record.get("degree") or "") == "PhD":
        out.append("🎓PhD")
    return out


def work_mode(record: dict) -> str:
    return filters.work_mode(record.get("location") or "", record.get("title") or "")
