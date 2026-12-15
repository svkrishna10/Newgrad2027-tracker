"""Text classification shared across the engine: is it tech? where is it? which category?

Whether a role is open to new graduates lives in `levels.py`. These are
deliberately simple, central, and easy to tune.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

# --- tech-role detection -----------------------------------------------------
# We keep ONLY software / data / ML / security roles. A role must match an
# INCLUDE term and must NOT match an EXCLUDE term. The exclude list removes
# non-software engineering (mechanical, aerospace, electrical/hardware, etc.)
# and non-technical roles (recruiting, sales, marketing, ...). Note we do NOT
# treat a bare "engineer" as tech — that word alone lets in mech/aero/civil.
_INCLUDE_RE = re.compile(
    r"\b("
    r"software|developer|swe|full[\s-]?stack|front[\s-]?end|back[\s-]?end|"
    r"web developer|web engineer|ios|android|devops|devsecops|sre|site reliability|"
    r"infrastructure|platform engineer|platform engineering|distributed systems|"
    r"operating system|compiler|embedded|firmware|cloud engineer|cloud engineering|"
    r"database engineer|database engineering|database developer|"
    r"cyber|cybersecurity|appsec|application security|information security|infosec|"
    r"security engineer|"
    r"data science|data scientist|data engineer|data analyst|analytics engineer|"
    r"machine learning|ml|deep learning|ai|artificial intelligence|nlp|computer vision|"
    r"research scientist|applied scientist|research engineer|ml engineer|ai engineer|"
    r"quantitative (?:developer|research|researcher|trading|trader|analyst)|"
    r"quant (?:developer|research|researcher|trading|trader|analyst)|"
    r"computer science|programming|sdet|members? of technical staff|mts"
    r")\b",
    re.IGNORECASE,
)
_CONTEXTUAL_TECH_RE = re.compile(
    r"\b(?:"
    r"mobile\s+(?:app(?:lication)?|software|developer|engineer|engineering)|"
    r"(?:app(?:lication)?|software|developer|ios|android)\s+mobile|"
    r"(?:computer|software|systems?)\s+programming|"
    r"programming\s+(?:language|software|engineer|engineering)"
    r")\b",
    re.IGNORECASE,
)
_ENTERTAINMENT_PROGRAMMING_RE = re.compile(
    r"\b(?:current|television|tv|radio|broadcast|content)\s+programming\b"
    r"|\bprogramming\b[^|/]{0,30}\b(?:television|tv|radio|broadcast|content)\b",
    re.IGNORECASE,
)

# Non-technical intent always wins, including titles that merely mention a
# software product ("Software Sales Intern"). Hardware disciplines are
# separate: an explicit software/embedded/firmware identity is allowed to
# coexist with them ("Embedded Software / Hardware Intern").
_NON_TECH_EXCLUDE_RE = re.compile(
    r"\b("
    r"recruit|recruiting|recruiter|sales|account executive|account manager|"
    r"account management|marketing|marketer|unpaid|"
    r"legal|counsel|accounting|human resources|people operations|people team|"
    # "talent" alone was here and dropped real roles: an "Emerging Talent
    # Software Engineer Intern" is a named early-career PROGRAM, not HR. Only
    # the recruiting senses of the word exclude.
    r"talent acquisition|talent management|talent partner|talent sourcing|"
    r"talent operations|talent development|"
    r"communications|supply chain|business development|product design|product designer|"
    r"product manager|product management|ux design|graphic design|industrial design|"
    # Customer-facing roles that merely mention a technology.
    r"customer service|customer success|customer support representative|"
    r"call center|retail|cashier|driver|technician|mechanic|nurse|nursing|"
    r"teacher|tutor|therapist|data entry|data labeling|data annotation|data rater|"
    r"ai rater|ai trainer|ai data trainer|loan|mortgage|claims|underwriter|"
    r"insurance agent|financial advisor|wealth|paralegal|clinical|"
    r"occupational|environmental|aerosol|toxicolog\w*|epidemiolog\w*|"
    r"bookkeep\w*|payroll|receptionist|warehouse|forklift"
    r")\b",
    re.IGNORECASE,
)
# Chip / electronics hardware: in scope when `include_hardware` is on (new
# college grad hiring at semiconductor companies is overwhelmingly here).
# Mechanical, aerospace, civil, chemical etc. stay out either way.
_HARDWARE_INCLUDE_RE = re.compile(
    r"\b("
    r"hardware engineer\w*|hardware design|hardware verification|hardware validation|"
    r"asic|fpga|rtl|vlsi|silicon|soc|system[\s-]on[\s-]chip|cpu|gpu|npu|"
    r"physical design|design verification|verification engineer|"
    r"(?:pre|post)[\s-]?si(?:licon)?|dft|design for test|"
    r"analog|mixed[\s-]signal|ams|ic design|circuit design|circuit designer|"
    r"semiconductor|electrical engineer\w*|electronics? engineer\w*|"
    r"electrical design|pcb|board design|signal integrity|power integrity|"
    r"power electronics|photonics|optical engineer|chip|custom circuit|"
    r"memory design|sram|dram|packaging engineer|test engineer|validation engineer|"
    r"product engineer|applications engineer|application engineer|"
    r"rf engineer|rf design|antenna|wireless|modem|dsp"
    r")\b",
    re.IGNORECASE,
)
_NON_ELECTRONIC_HW_RE = re.compile(
    r"\b("
    r"mechanical|aerospace|aeronautical|astrodynamics|aerodynamic|propulsion|"
    r"naval|civil|chemical|chemistry|chemist|biology|biological|materials|"
    r"structural|thermal|fluid|manufacturing|industrial engineer|process engineer|"
    r"quality engineer|supplier|construction|environmental|geotechnical|"
    r"mining|petroleum|nuclear|biomedical|hvac|plumbing|facilities|facility|"
    r"powertrain|vehicle|automotive|battery|operations engineer|process|"
    r"launch pad|ground support|propellant|welding|tooling|"
    # Utility / building electrical work is power engineering, not electronics.
    r"power systems?|substation|transmission|distribution engineer|utility|"
    r"utilities|protection (?:and|&) control|building|lighting|mep"
    r")\b",
    re.IGNORECASE,
)
_HARDWARE_EXCLUDE_RE = re.compile(
    r"\b("
    r"mechanical|aerospace|aeronautical|astrodynamics|aerodynamic|propulsion|avionics|"
    r"guidance|navigation|gnc|naval|civil engineer|chemical|chemistry|chemist|"
    r"biology|biological|materials|structural|thermal|fluid|manufacturing|"
    r"industrial engineer|electrical|fpga|asic|pcb|analog|photonics|optical|"
    r"hardware|physical design|silicon|semiconductor|vlsi|rtl"
    r")\b",
    re.IGNORECASE,
)
_SOFTWARE_FIRST_RE = re.compile(
    r"\b(?:software|developer|swe|devops|devsecops|sre|site reliability|"
    r"embedded|firmware|compiler|operating systems?|cloud engineer|"
    r"database engineer|platform engineer|security engineer)\b",
    re.IGNORECASE,
)

def is_hardware(title: str) -> bool:
    """Chip / electronics hardware title (never mechanical, civil, chemical...)."""
    if not title:
        return False
    return bool(_HARDWARE_INCLUDE_RE.search(title)) and not _NON_ELECTRONIC_HW_RE.search(title)


_FRONT_END_RE = re.compile(r"\bfront[\s-]?end\b", re.IGNORECASE)
_FRONT_END_TECH_RE = re.compile(
    r"\b(engineer\w*|developer|dev|web|ui|ux|software|react|javascript|"
    r"typescript|angular|vue|full[\s-]?stack)\b", re.IGNORECASE)

# A level-less title is kept only on posting text, which is the weakest
# evidence we use. So the title itself must name a hands-on technical role,
# not "AI Project Leader", "Enterprise AI Associate" or a support specialist.
_CORE_ROLE_RE = re.compile(
    r"\b(engineer\w*|developer|programmer|scientist|researcher|sdet|"
    r"architect|analyst|quant|technologist|swe|sde)\b", re.IGNORECASE)
_NOT_CORE_RE = re.compile(
    r"\b(freelance|freelancer|contractor|gig|support specialist|"
    r"online data analyst|rater|evaluator|tutor|trainer|"
    r"project leader|product developer)\b", re.IGNORECASE)


def is_core_tech_role(title: str) -> bool:
    """A title that, even without a level, names a hands-on tech job."""
    if not title or _NOT_CORE_RE.search(title):
        return bool(title) and "software" in title.lower() and not re.search(
            r"\b(freelance|freelancer|gig|tutor|trainer|rater|evaluator)\b",
            title, re.IGNORECASE)
    return bool(_CORE_ROLE_RE.search(title))


def is_tech(title: str, allow_hardware: bool = False) -> bool:
    """Keep software/data/ML/security roles (plus chip hardware when allowed);
    reject mechanical/civil/non-tech."""
    if not title:
        return False
    if _NON_TECH_EXCLUDE_RE.search(title):
        return False
    if _ENTERTAINMENT_PROGRAMMING_RE.search(title):
        return False
    if _FRONT_END_RE.search(title) and not _FRONT_END_TECH_RE.search(title):
        return False  # a grocery store's "Front End" is the checkout lanes
    if allow_hardware and is_hardware(title):
        return True
    included = bool(_INCLUDE_RE.search(title) or _CONTEXTUAL_TECH_RE.search(title))
    if not included:
        return False
    if _HARDWARE_EXCLUDE_RE.search(title) and not _SOFTWARE_FIRST_RE.search(title):
        return False
    return True


_CYCLE_RE = re.compile(r"New Grad (20\d\d)")

# "Remote Sensing" is a field of study (satellites), not a work mode — a
# "Remote Sensing Software Engineer" in Pasadena is an on-site job.
_REMOTE_RE = re.compile(r"\bremote\b(?!\s+sensing)", re.IGNORECASE)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.IGNORECASE)


NOT_STATED = "Not stated"
"""Bucket for a real, recent role whose graduating class nobody stated.

Not a class and never rendered as one. Most new-grad postings never name a
year; they stay on the list under this label instead of a guessed one.
"""


def is_remote(location: str, title: str = "") -> bool:
    """True when the posting itself says remote — in the location OR the title."""
    return bool(_REMOTE_RE.search(location or "")) or bool(_REMOTE_RE.search(title or ""))


def work_mode(location: str, title: str = "") -> str:
    """'Remote', 'Hybrid' or '' (on-site / not stated), from the employer's words."""
    if is_remote(location, title):
        return "Remote"
    if _HYBRID_RE.search(location or "") or _HYBRID_RE.search(title or ""):
        return "Hybrid"
    return ""


def is_cycle_label(value) -> bool:
    """True for a well-formed "New Grad <Year>" label (tracked or not)."""
    return bool(value) and bool(_CYCLE_RE.fullmatch(str(value).strip()))


def recent_enough(posted_at: str | None, max_age_days: int,
                  now: datetime | None = None) -> bool:
    """Posted within `max_age_days` (a day of feed timezone skew tolerated)."""
    if not posted_at:
        return False
    try:
        posted = datetime.strptime(posted_at[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return False
    now = now or datetime.now(UTC)
    age_days = (now - posted).days
    return -1 <= age_days <= max_age_days


# --- location: US / Canada detection -----------------------------------------
# Full state/province names are matched case-insensitively; the 2-letter codes
# are matched case-SENSITIVELY (uppercase) so "OR"/"IN" don't match the words
# "or"/"in" inside a city name.
_US_STATES = [
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
    "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia",
]
_CA_PROVINCES = [
    "ontario", "quebec", "british columbia", "alberta", "manitoba",
    "saskatchewan", "nova scotia", "new brunswick", "newfoundland", "labrador",
    "prince edward island", "yukon", "northwest territories", "nunavut",
]
_US_CODES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC", "US", "USA",
]
_CA_CODES = ["ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE", "YT", "NT", "NU"]

# US country tokens. These MUST be matched as whole tokens, never as substrings:
# "usa" hides inside Lausanne, Jerusalem, Busan, Sausalito and dozens of other
# real ATS locations, and a substring test made every one of them read as the
# US. The lookarounds (rather than \b) are what let "U.S." keep its periods.
_US_COUNTRY_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    r"united\s+states(?:\s+of\s+america)?"
    r"|u\.\s?s\.?\s?a\.?"
    r"|u\.\s?s\.?"
    r"|usa"
    r"|america"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)
# "Latin America" / "South America" must not read as the US ("america" token).
_AMERICA_NOT_US_RE = re.compile(r"\b(?:south|latin|central)\s+america")

# Countries that appear in ATS location strings and must never read as US, even
# when a state-code lookalike sits next to them ("IN - Bangalore, India" is not
# Indiana). An explicit US token still wins for multi-country strings.
# NOTE on omissions: "georgia" is a US state as well as a country, and
# "england" hides inside "New England" — both are handled below rather than
# listed here, so a US location never loses to a name collision.
_NON_US_COUNTRIES = (
    "india", "united kingdom", "great britain", "scotland", "wales",
    "northern ireland", "ireland", "germany", "france", "poland",
    "netherlands", "spain", "italy", "portugal", "romania", "hungary",
    "bulgaria", "croatia", "serbia", "slovenia", "bosnia", "albania",
    "montenegro", "macedonia", "ukraine", "belarus", "russia", "moldova",
    "lithuania", "latvia", "estonia", "luxembourg", "iceland", "cyprus",
    "malta", "czech", "slovakia", "sweden", "switzerland", "belgium",
    "austria", "denmark", "norway", "finland", "greece", "turkey", "israel",
    "united arab emirates", "saudi arabia", "qatar", "kuwait", "bahrain",
    "oman", "jordan", "lebanon", "iraq", "iran", "afghanistan", "egypt",
    "morocco", "tunisia", "algeria", "nigeria", "ghana", "senegal",
    "ethiopia", "kenya", "tanzania", "uganda", "zimbabwe", "botswana",
    "namibia", "south africa", "brazil", "mexico", "argentina", "colombia",
    "chile", "peru", "bolivia", "paraguay", "uruguay", "venezuela",
    "ecuador", "panama", "costa rica", "guatemala", "honduras", "nicaragua",
    "el salvador", "belize", "dominican republic", "jamaica", "trinidad",
    "japan", "china", "singapore", "korea", "taiwan", "hong kong", "macau",
    "philippines", "indonesia", "vietnam", "thailand", "cambodia",
    "myanmar", "malaysia", "pakistan", "bangladesh", "sri lanka", "nepal",
    "mongolia", "kazakhstan", "uzbekistan", "azerbaijan", "armenia",
    "australia", "new zealand", "fiji",
    # Major foreign tech-hub cities that appear WITHOUT a country in ATS
    # strings ("IN - Jaipur", "Bengaluru").
    "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "chennai",
    "gurgaon", "gurugram", "noida", "new delhi", "delhi", "kolkata",
    "ahmedabad", "jaipur", "kochi", "trivandrum", "coimbatore", "london",
    "dublin", "berlin", "munich", "paris", "amsterdam", "warsaw", "krakow",
    "kraków", "bucharest", "lisbon", "madrid", "barcelona", "zurich",
    "tel aviv", "tokyo", "seoul", "shanghai", "beijing", "shenzhen",
    "manila", "sydney", "melbourne", "sao paulo", "são paulo",
    "buenos aires", "bogota", "bogotá", "mexico city",
)
_NON_US_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in _NON_US_COUNTRIES) + r")\b"
    # "England" is a foreign country only when it isn't "New England".
    r"|(?<!new\s)\bengland\b"
)

_US_NAME_RE = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in _US_STATES) + r")\b", re.IGNORECASE
)
_CA_NAME_RE = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in _CA_PROVINCES) + r")\b", re.IGNORECASE
)
# case-sensitive; (?!-) avoids matching country-style prefixes like "DE-Berlin"
# (Germany) as the US state code DE (Delaware).
_US_CODE_RE = re.compile(r"\b(" + "|".join(_US_CODES) + r")\b(?!-)")
_CA_CODE_RE = re.compile(r"\b(" + "|".join(_CA_CODES) + r")\b(?!-)")

_LOCATION_PART_RE = re.compile(r"[,;|]+")
_LOCATION_OPTION_RE = re.compile(r"[;|]+")
_GEORGIA_COUNTRY_CITIES = {
    "tbilisi", "batumi", "kutaisi", "rustavi", "gori", "zugdidi",
}


def _location_parts(location: str) -> list[str]:
    return [part.strip() for part in _LOCATION_PART_RE.split(location) if part.strip()]


def _structured_signal(
    parts: list[str], names: list[str], codes: list[str]
) -> tuple[int, str, str] | None:
    """Rightmost state/province component as ``(index, kind, value)``."""
    by_length = sorted(names, key=len, reverse=True)
    for index in range(len(parts) - 1, -1, -1):
        low = parts[index].lower().strip()
        for name in by_length:
            if re.fullmatch(
                rf"{re.escape(name)}(?:\s+(?:[-–—(]).*)?", low, re.IGNORECASE
            ) or re.search(
                rf"(?:^|\s[-–—]\s){re.escape(name)}$", low, re.IGNORECASE
            ):
                return index, "name", name
        for code in codes:
            # A structured component accepts lowercase ("Austin, tx"), but a
            # country-style prefix such as "DE-Berlin" deliberately does not.
            if re.fullmatch(
                rf"{re.escape(code)}(?:\s+(?:[-–—(]).*)?", parts[index], re.IGNORECASE
            ):
                return index, "code", code
    return None


def _matching_part_indexes(parts: list[str], pattern: re.Pattern) -> list[int]:
    return [index for index, part in enumerate(parts) if pattern.search(part.lower())]


def is_united_states(location: str) -> bool:
    if not location:
        return False
    # Several connectors preserve every advertised location by joining
    # alternatives with semicolons.  Evaluate each option independently:
    # otherwise a foreign country in the last option can veto a valid US
    # option (and reversing the employer's list changes the answer).
    options = [part.strip() for part in _LOCATION_OPTION_RE.split(location)
               if part.strip()]
    if len(options) > 1:
        return any(is_united_states(option) for option in options)
    low = location.lower()
    stripped = _AMERICA_NOT_US_RE.sub(" ", low)
    if _US_COUNTRY_RE.search(stripped):
        return True
    parts = _location_parts(location)
    us_signal = _structured_signal(parts, _US_STATES, _US_CODES)
    ca_signal = _structured_signal(parts, _CA_PROVINCES, _CA_CODES)
    foreign_indexes = _matching_part_indexes(parts, _NON_US_RE)
    canada_indexes = [
        index for index, part in enumerate(parts)
        if re.search(r"\bcanada\b", part, re.IGNORECASE)
    ]

    if us_signal:
        index, kind, value = us_signal
        # A named country to the right is an actual country qualifier:
        # "IN - Bangalore, India" and "CA - Sydney, Australia" are foreign.
        if any(country_index > index for country_index in foreign_indexes):
            return False
        # "IN - Jaipur": a two-letter code sharing its component with a
        # foreign city is a country prefix, not Indiana.
        if kind == "code" and index in foreign_indexes:
            return False
        if any(country_index > index for country_index in canada_indexes):
            return False
        if value == "georgia" and any(
            city in parts[0].lower() for city in _GEORGIA_COUNTRY_CITIES
        ):
            return False
        if kind == "code" and (ca_signal or canada_indexes):
            # "Milton, Ontario, CA" is Canada; a province outranks the
            # California-looking suffix. A full state name remains decisive,
            # so "Ontario, California" stays correctly American.
            # Ontario, California is commonly abbreviated "Ontario, CA".
            # It is a two-component US city/state location; the Canadian form
            # carries another city/province component ("Milton, Ontario, CA")
            # or an explicit Canada qualifier.
            if (
                value == "CA" and len(parts) == 2
                and parts[0].strip().casefold() == "ontario"
                and not canada_indexes
            ):
                return True
            return False
        return True

    if foreign_indexes:
        return False
    if _US_NAME_RE.search(low):
        return True
    if re.search(r"\b(?:canada|canadian)\b", low) or _CA_NAME_RE.search(low):
        return False
    if _US_CODE_RE.search(location):
        return True
    return False


def is_canada(location: str) -> bool:
    if not location:
        return False
    options = [part.strip() for part in _LOCATION_OPTION_RE.split(location)
               if part.strip()]
    if len(options) > 1:
        return any(is_canada(option) for option in options)
    if is_united_states(location):
        return False
    low = location.lower()
    if re.search(r"\b(?:canada|canadian)\b", low):
        return True
    if _CA_NAME_RE.search(low):
        return True
    if _CA_CODE_RE.search(location):
        return True
    return False


def is_us_or_canada(location: str) -> bool:
    return is_united_states(location) or is_canada(location)


def region_ok(location: str, want_us: bool, want_canada: bool) -> bool:
    """True if the location matches one of the wanted regions.

    Conservative: a bare "Remote" with no country mentioned matches nothing.
    """
    if want_us and is_united_states(location):
        return True
    if want_canada and is_canada(location):
        return True
    return False


# --- category tagging (first match wins; order = specific before generic) -----
CATEGORIES = (
    "Software", "Data & Analytics", "ML/AI & Research", "Infra & Cloud",
    "Security", "Quant", "Embedded & Firmware", "Hardware & Silicon",
    "QA & Test", "Solutions & Forward Deployed",
)
_CATEGORY_PATTERNS = [
    ("Quant", re.compile(
        r"\b(quant\w*|quantitative|trading|trader|algorithmic trading|market making)\b",
        re.IGNORECASE)),
    ("Security", re.compile(
        r"\b(cyber\w*|infosec|appsec|security|secops|devsecops|threat|"
        r"vulnerability|penetration|incident response|soc analyst)\b", re.IGNORECASE)),
    ("Embedded & Firmware", re.compile(
        r"\b(embedded|firmware|bsp|kernel|device driver|real[\s-]?time|rtos|"
        r"flight software|avionics software|robotics software|controls software)\b",
        re.IGNORECASE)),
    ("Hardware & Silicon", _HARDWARE_INCLUDE_RE),
    ("ML/AI & Research", re.compile(
        r"\b(machine learning|ml|ai|artificial intelligence|deep learning|nlp|llm|"
        r"computer vision|perception|research scientist|research engineer|"
        r"applied scientist|ai engineer|ml engineer|reinforcement learning|"
        r"generative|genai|robotics learning|resident)\b", re.IGNORECASE)),
    ("Data & Analytics", re.compile(
        r"\b(data|analytics|analyst|business intelligence|bi developer|etl|"
        r"database|statistic\w*)\b", re.IGNORECASE)),
    ("Infra & Cloud", re.compile(
        r"\b(devops|sre|site reliability|infrastructure|platform engineer|cloud|"
        r"network engineer|systems engineer|systems administrator|production engineer|"
        r"reliability|kubernetes|it operations|build|release engineer)\b", re.IGNORECASE)),
    ("QA & Test", re.compile(
        r"\b(qa|quality assurance|test|testing|sdet|automation engineer|"
        r"software development engineer in test)\b", re.IGNORECASE)),
    ("Solutions & Forward Deployed", re.compile(
        r"\b(forward[\s-]deployed|solutions? engineer|sales engineer|"
        r"customer engineer|implementation engineer|deployment engineer|"
        r"field engineer|technical consultant|support engineer|"
        r"technology consultant|technical account)\b", re.IGNORECASE)),
    ("Software", re.compile(
        r"\b(software|developer|swe|sde|backend|back[\s-]end|frontend|front[\s-]end|"
        r"full[\s-]?stack|mobile|ios|android|web|compiler|programmer|programming|"
        r"engineer|engineering|computer science|member of technical staff|"
        r"technologist)\b", re.IGNORECASE)),
]


def categorize(title: str) -> str:
    if not title:
        return "Software"
    for name, pattern in _CATEGORY_PATTERNS:
        if pattern.search(title):
            return name
    return "Software"
