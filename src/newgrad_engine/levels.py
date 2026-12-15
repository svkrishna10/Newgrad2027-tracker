"""Is this role open to a new graduate? The classifier that replaced `is_internship`.

Measured against ~100k live titles (Dec 2026), only ~1% of entry-level tech
roles say "new grad" in the title. The rest say "Engineer I", "Associate",
"Junior", or nothing at all, and reveal their level only in the posting text
("0-1 years of experience", "recent graduates welcome"). So the verdict comes
in tiers, each carrying the evidence that put it there:

  new_grad   the title says so: New Grad, NCG, University/College Grad,
             Early Career, Entry Level, Class of 2027, Campus Full Time...
  program    a graduate / rotational / development program or AI residency
  level      an entry-level rung: Engineer I, SDE I, Junior, Associate <tech>
  text       an unlabeled tech title whose posting text asks for at most
             `max_yoe` years (or explicitly welcomes recent graduates)

Everything here is pure text work: no I/O, no config loading. The pipeline
decides what to do with a verdict.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Bump when the TEXT rules change: cached text verdicts carry this version and
# are re-read once after a bump, so a rule fix reaches the whole backlog.
VERSION = 1

TIER_NEW_GRAD = "new_grad"
TIER_PROGRAM = "program"
TIER_LEVEL = "level"
TIER_TEXT = "text"
TIER_UNLABELED = "unlabeled"  # a candidate only: needs posting text to decide

TIERS = (TIER_NEW_GRAD, TIER_PROGRAM, TIER_LEVEL, TIER_TEXT)
TIER_LABELS = {
    TIER_NEW_GRAD: "New Grad",
    TIER_PROGRAM: "Program",
    TIER_LEVEL: "Entry level",
    TIER_TEXT: "Entry level (from posting)",
}

_YEAR_LO, _YEAR_HI = 2024, 2030

# --- pre-cleaning -------------------------------------------------------------
# Place names and phrases that contain trigger words without meaning them.
_NOISE_RE = re.compile(
    r"\buniversity\s+(?:park|place|city|heights|district|avenue|ave|blvd|drive)\b"
    r"|\b(?:college|university)\s+station\b"
    r"|\buniversity\s+of\s+[a-z&.\- ]+?(?=\s*(?:[,)(\-–|/]|\s(?:spring|summer|fall|winter|20\d\d)\b|$))",
    re.IGNORECASE,
)

# --- hard excludes: never a new-grad full-time role --------------------------
_STUDENT_ROLE_RE = re.compile(
    r"\b(?:intern|interns|internship|internships|co[\s-]?op|co[\s-]?ops|"
    r"apprentice\w*|pre[\s-]?apprentice\w*|working\s+student|werkstudent\w*|"
    r"student|students|praktikum|stagiaire|summer\s+(?:analyst|associate|"
    r"engineer|scholar|program|fellow)|"
    r"(?:industrial|industry|year[\s-]in[\s-]industry)\s+placement|placement\s+year|"
    r"sandwich\s+(?:year|placement)|externship|post[\s-]?doc\w*|postdoctoral|"
    r"teaching\s+assistant|research\s+assistant|graduate\s+assistant|"
    r"talent\s+(?:pool|community|network|pipeline)|general\s+application|spontaneous\s+application|"
    r"career\s+fair|info(?:rmation)?\s+session|hiring\s+event|networking\s+event|"
    r"expression\s+of\s+interest|resume\s+drop|future\s+opportunit\w*)\b",
    re.IGNORECASE,
)
# People who HIRE new grads are not new-grad roles.
_RECRUITING_RE = re.compile(
    r"\b(?:recruit\w*|talent\s+(?:acquisition|partner|sourc\w*|intelligence|"
    r"operations|programs?|development|brand|attraction)|sourcer|"
    r"university\s+(?:relations|programs?\s+(?:manager|lead|partner|specialist|"
    r"coordinator))|campus\s+(?:relations|programs?\s+(?:manager|lead|partner))|"
    r"early\s+(?:careers?|talent)\s+(?:program\s+)?(?:manager|lead|partner|"
    r"specialist|coordinator|director|recruit\w*|team|programs?\s+manager))\b",
    re.IGNORECASE,
)

# --- seniority ----------------------------------------------------------------
_SENIOR_RE = re.compile(
    r"\b(?:senior|sr|snr|staff|principal|lead|leads|manager|managers|mgr|director|"
    r"head|vp|svp|evp|vice\s+president|chief|cto|cio|ciso|architect|"
    r"distinguished|fellow|experts?|experienced|mid[\s-]?level|mid[\s-]?senior|"
    r"midlevel|intermediate|journeyman|supervisor|superintendent|"
    r"specialist\s+(?:ii|iii|iv)|team\s+lead|tech\s+lead)\b",
    re.IGNORECASE,
)
# Roman/numeric rungs above I. "I/II" (hire at either level) is handled first.
_HIGH_RUNG_RE = re.compile(
    r"\b(?:II|III|IV|V|VI)\b(?![-/]?\s*(?:I)\b)"
    r"|\b(?i:engineer|developer|scientist|analyst|programmer|sde|swe|technologist|"
    r"administrator|specialist|associate|consultant)\s*[-,]?\s*(?:[2-6])\b(?![.,]\d)"
    r"|\)\s*[2-6]\s*$"
    r"|\b(?i:level)\s*(?:[2-6]|II|III|IV|V)\b"
    r"|\b(?:L[4-9]|E[4-9]|IC[2-9]|P[2-6]|T[3-6]|SDE\s*-?\s*(?:II|III|2|3)|SWE\s*-?\s*(?:II|III|2|3))\b",
)
_YEARS_IN_TITLE_RE = re.compile(
    r"\b(\d{1,2})\s*\+?\s*(?:\+|plus)?\s*(?:yrs?|years?)\b", re.IGNORECASE
)
_MTS_RE = re.compile(r"\bmembers?\s+of\s+(?:the\s+)?technical\s+staff\b", re.IGNORECASE)
_I_OR_II_RE = re.compile(r"\b(?:I\s*/\s*II|1\s*/\s*2|I\s*-\s*II|I\s+or\s+II)\b")

# --- tier 1: the title says new grad ------------------------------------------
# STRONG phrases override seniority words ("Senior Associate (2027 PhD
# graduates)", "New Grad 2027 - Engineer II"). WEAK phrases do not: "Director,
# Early Careers" is a director, "Entry Level Manager" is a manager.
_NG_STRONG_RE = re.compile(
    r"\bnew[\s-]?grad(?:uate)?s?\b"
    r"|\bnew\s+college\s+grad(?:uate)?s?\b|\bNCGs?\b"
    r"|\brecent(?:ly)?[\s-]+grad(?:uate)?(?:s|d)?\b"
    r"|\b(?:university|college|campus)[\s-]+grad(?:uate)?s?\b"
    r"|\b(?:university|campus)\s+(?:hire|hires|hiring|full[\s-]?time)\b"
    r"|\bcampus\s+(?:full[\s-]?time|hire)\b"
    r"|\bclass\s+of\s+['’]?(?:20)?\d{2}\b"
    r"|\bgraduating\s+(?:in\s+|class\s+)?(?:[a-z]+\s+)?['’]?(?:20)?\d{2}\b"
    r"|\b(?:20\d\d|['’]\d\d)\s+(?:grad|grads|graduates?|graduating)\b"
    r"|\b(?:graduates?|grads)\s+(?:of\s+)?(?:20\d\d)\b"
    r"|\b(?:phd|ph\.d\.?|ms|masters?|bs|bachelors?)\s+(?:new\s+)?grad(?:uate)?s?\b",
    re.IGNORECASE,
)
_NG_WEAK_RE = re.compile(
    r"\bearly[\s-]+(?:in[\s-]+)?careers?\b|\bearly[\s-]+talent\b"
    r"|\bentry[\s-]*level\b|\(entry\)|\bentry\s+(?:engineer|developer|role)\b"
    r"|\bgraduate[\s-]+(?:level|hire|role|position|opportunit\w*|trainee)\b"
    r"|\bgraduate\s+(?:software|hardware|engineer|engineering|developer|"
    r"analyst|data|scientist|programmer|researcher|quant\w*|trader|technologist|"
    r"technology|it|cyber|security|ml|ai|machine|devops|cloud|systems?|electrical|"
    r"electronics?|embedded|firmware|asic|fpga|test|qa)\b"
    r"|\b(?:engineer|developer|scientist|analyst|programmer|researcher|trader|"
    r"technologist)\s*(?:[,\-–—(|:]\s*)?graduate\b(?!\s+(?:school|student|degree|"
    r"program\s+manager|recruit\w*|level\s+courses?))",
    re.IGNORECASE,
)

# --- tier 2: programs ---------------------------------------------------------
_PROGRAM_RE = re.compile(
    r"\bgrad(?:uate)?\s+(?:program(?:me)?|scheme|development\s+program(?:me)?|"
    r"rotation(?:al)?\s+program(?:me)?|leadership\s+program(?:me)?|"
    r"training\s+program(?:me)?)\b"
    r"|\brotation(?:al)?\s+(?:program(?:me)?|engineer\w*|analyst|associate|"
    r"developer|scientist)\b|\brotational\b"
    r"|\b(?:technology|technical|engineering|software|data|it|tech|cyber|"
    r"security|leadership|analyst|associate|professional|career|early\s+career|"
    r"new\s+grad|digital|operations)\s+(?:leadership\s+)?(?:development|"
    r"rotation(?:al)?|leadership|launch|accelerat\w*|foundations?)\s+program(?:me)?\b"
    r"|\b(?:TDP|ELDP|TLDP|ITLDP|EDP|LDP|SDP|CTDP)\b"
    r"|\b(?:ai|ml|research|engineering|software|machine\s+learning)\s+residen(?:cy|t|ts)\b"
    r"|\bresidency\s+program\b|\bcampus\s+program\b",
    re.IGNORECASE,
)

# --- tier 3: entry rungs --------------------------------------------------------
_TECH_NOUN = (
    r"(?:software|data|ml|machine\s+learning|ai|cloud|security|cyber\w*|devops|"
    r"qa|quality|test|systems?|application|applications|full[\s-]?stack|"
    r"front[\s-]?end|back[\s-]?end|web|mobile|ios|android|platform|infrastructure|"
    r"network|site\s+reliability|solutions?|research|quant\w*|technology|technical|"
    r"it|programmer|developer|engineer|scientist|analyst|hardware|firmware|"
    r"embedded|asic|fpga|design|verification|validation|silicon|database|"
    r"analytics|product\s+engineer|sre|integration|automation|electrical|"
    r"electronics?|computer|computational)"
)
_LEVEL_RE = re.compile(
    r"\b(?:junior|jr)\b\.?"
    r"|\bassociate\s+" + _TECH_NOUN + r"\b"
    r"|\b(?:engineer|developer|scientist|analyst|programmer|sde|swe|technologist|"
    r"administrator|architect|consultant|specialist|engineering)\s*[-,]?\s*(?:I|1)\b(?![.\d]|\s*[-/]\s*(?:II|2)\b)"
    r"|\b(?:SDE|SWE)\s*-?\s*(?:I|1)\b(?!\s*[-/]\s*(?:II|2))"
    r"|\blevel\s*(?:I|1)\b(?!\s*[-/]\s*(?:II|2))"
    r"|\b(?:engineer|engineering|developer|scientist)\s*,\s*(?:I|1)\b"
    r"|\btrainee\b"
    r"|\b(?:E3|IC1|ICT2|L3)\b(?=\s*\)|\s*$)",
    re.IGNORECASE,
)

# Year tokens in a title.
_YEAR_RE = re.compile(r"(?<![\w#-])(20\d\d)(?![\w-]?\d)")
_SHORT_YEAR_RE = re.compile(r"['’](\d{2})\b")
_RANGE_YEARS_RE = re.compile(r"\b(20\d\d)\s*[-–/]\s*(20\d\d|\d\d)\b")
_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTH_PATTERN = "|".join(sorted(_MONTHS, key=len, reverse=True))
_START_RE = re.compile(
    r"\b(?:(" + _MONTH_PATTERN + r"|spring|summer|fall|autumn|winter)\.?\s+)?"
    r"(20\d\d)\s+start(?:\s+date)?\b"
    r"|\bstart(?:ing|s)?(?:\s+date)?(?:\s+(?:in|on|from))?\s*:?\s*"
    r"(" + _MONTH_PATTERN + r"|spring|summer|fall|autumn|winter)\.?\s+(20\d\d)\b",
    re.IGNORECASE,
)
# "Winter 2027" / "Jan-Jun 2027" beside a bare year is internship-semester
# language; such a year alone is not new-grad evidence.
_TERM_YEAR_RE = re.compile(
    r"\b(?:spring|summer|fall|autumn|winter)\s*['’]?(?:20)?\d{2}\b"
    r"|\b(?:" + _MONTH_PATTERN + r")\.?\s*(?:-|–|to|through)\s*(?:" + _MONTH_PATTERN +
    r")\.?\s*,?\s*(?:20)?\d{2}\b",
    re.IGNORECASE,
)
_TERM_START_MONTH = {"spring": 2, "summer": 6, "fall": 9, "autumn": 9, "winter": 1}


@dataclass
class TitleVerdict:
    tier: str | None            # None = rejected
    evidence: str = ""          # the phrase that decided it (or why rejected)
    strong: bool = False        # an override-grade new-grad phrase
    classes: list[int] = field(default_factory=list)  # grad years the title states
    start: tuple[int, int] | None = None  # (year, month) when the title states a start


def _clean(title: str) -> str:
    return _NOISE_RE.sub(" ", title or "")


def _match_text(m: re.Match | None) -> str:
    return re.sub(r"\s+", " ", m.group(0)).strip() if m else ""


def title_years(title: str) -> list[int]:
    """Plausible class/start years the title mentions, in order of appearance."""
    text = _clean(title)
    found: list[int] = []

    def add(y: int) -> None:
        if _YEAR_LO <= y <= _YEAR_HI and y not in found:
            found.append(y)

    for m in _RANGE_YEARS_RE.finditer(text):
        a = int(m.group(1))
        b = m.group(2)
        b = int(b) if len(b) == 4 else 2000 + int(b)
        if 0 <= b - a <= 2:
            for y in range(a, b + 1):
                add(y)
    for m in _YEAR_RE.finditer(text):
        add(int(m.group(1)))
    for m in _SHORT_YEAR_RE.finditer(text):
        add(2000 + int(m.group(1)))
    return found


def title_start(title: str) -> tuple[int, int] | None:
    m = _START_RE.search(_clean(title))
    if not m:
        return None
    word, year = (m.group(1), m.group(2)) if m.group(2) else (m.group(3), m.group(4))
    month = 0
    if word:
        key = word.lower().rstrip(".")
        month = _MONTHS.get(key) or _TERM_START_MONTH.get(key, 0)
    return int(year), month


def classes_for(years: list[int], start: tuple[int, int] | None) -> list[int]:
    """Graduation classes a set of title years point at.

    A stated START date names when the job begins, not who graduates: a January
    or February 2027 start is a December-2026-graduate role.
    """
    if start:
        year, month = start
        if 1 <= month <= 3:
            return [year - 1]
        return [year]
    return list(years)


def classify_title(title: str) -> TitleVerdict:
    """The title-only verdict. `unlabeled` means: undecided, read the posting."""
    if not title or not title.strip():
        return TitleVerdict(None, "empty title")
    text = _clean(title)
    if m := _STUDENT_ROLE_RE.search(text):
        return TitleVerdict(None, f"student role: {_match_text(m)}")
    if m := _RECRUITING_RE.search(text):
        return TitleVerdict(None, f"recruiting role: {_match_text(m)}")

    years = title_years(title)
    start = title_start(title)
    classes = classes_for(years, start)

    strong = _NG_STRONG_RE.search(text)
    weak = _NG_WEAK_RE.search(text)
    program = _PROGRAM_RE.search(text)
    either_rung = bool(_I_OR_II_RE.search(text))
    # "Member of Technical Staff" is a flat title used at every level (OpenAI,
    # Anthropic, Perplexity...), not the Staff rung.
    senior = _SENIOR_RE.search(_MTS_RE.sub(" MTS ", text))
    high = None if either_rung else _HIGH_RUNG_RE.search(text)
    many_years = next(
        (m for m in _YEARS_IN_TITLE_RE.finditer(text) if int(m.group(1)) >= 3), None
    )

    if strong:
        return TitleVerdict(TIER_NEW_GRAD, _match_text(strong), True, classes, start)
    blocker = senior or high or many_years
    if blocker:
        return TitleVerdict(None, f"seniority: {_match_text(blocker)}")
    if weak:
        return TitleVerdict(TIER_NEW_GRAD, _match_text(weak), False, classes, start)
    if program:
        return TitleVerdict(TIER_PROGRAM, _match_text(program), False, classes, start)
    if years and not _TERM_YEAR_RE.search(text):
        # A full-time tech title that names a recruiting year ("2027 Software
        # Engineer", "Campus Full Time 2027") is a new-grad requisition.
        label = ", ".join(str(y) for y in years)
        return TitleVerdict(TIER_NEW_GRAD, f"{label} in title", False, classes, start)
    if level := _LEVEL_RE.search(text):
        return TitleVerdict(TIER_LEVEL, _match_text(level), False, classes, start)
    if either_rung:
        return TitleVerdict(TIER_LEVEL, _match_text(_I_OR_II_RE.search(text)), False,
                            classes, start)
    return TitleVerdict(TIER_UNLABELED, "", False, classes, start)


# --- posting text --------------------------------------------------------------
_NUM_WORDS = {
    "zero": 0, "no": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
    "fifteen": 15,
}
_NUM = r"(\d{1,2}(?:\.\d)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen)"
_YOE_RE = re.compile(
    r"(?:\b(?:minimum|min\.?|at\s+least|over|more\s+than|up\s+to)\s+(?:of\s+)?)?"
    r"\b" + _NUM + r"(?:\s*\(\d{1,2}\))?\s*"
    r"(?:\+|plus|or\s+more)?\s*"
    r"(?:(?:-|–|—|to)\s*" + _NUM + r"\s*\+?\s*)?"
    r"(?:years?|yrs?)(?:['’]s?)?\b"
    r"(?P<tail>[^.;!?\n]{0,70}?)"
    r"\b(?:experience|exp)\b",
    re.IGNORECASE,
)
# Contexts in which "N years" is not a work-experience requirement.
_YOE_TAIL_SKIP_RE = re.compile(
    r"\b(?:old|of\s+age|ago|degree|program|college|university|school|study|"
    r"coursework|undergrad\w*|graduat\w*|in\s+business|in\s+operation|"
    r"history|founded|anniversary|warranty|contract|term|commitment|"
    r"service\s+agreement|vesting|cliff|tenure|residency)\b",
    re.IGNORECASE,
)
_YOE_LEAD_SKIP_RE = re.compile(
    r"\b(?:for\s+(?:over|more\s+than|nearly|almost|the\s+(?:past|last))|"
    r"(?:past|last|next|over\s+the)|within|founded|since|company\s+with|"
    r"(?:\d|four)[\s-]year)\s*$",
    re.IGNORECASE,
)
# Generic "experience" phrases (as opposed to "2+ years with Kubernetes").
_GENERAL_TAIL_RE = re.compile(
    r"^\s*(?:of\s+)?(?:(?:professional|industry|relevant|related|work|working|"
    r"full[\s-]?time|hands[\s-]on|technical|practical|prior|previous|direct|"
    r"post[\s-]?(?:graduate|grad|college|degree)|engineering|software|"
    r"software\s+(?:development|engineering)|development|programming|coding|"
    r"applicable|demonstrated|progressive|paid|commercial|production|"
    r"non[\s-]internship|total|overall|equivalent)\s*(?:,|and|or|/)?\s*)*$",
    re.IGNORECASE,
)
_NO_EXPERIENCE_RE = re.compile(
    r"\bno\s+(?:prior\s+|previous\s+|professional\s+|industry\s+|work\s+|"
    r"full[\s-]?time\s+)*experience\s+(?:is\s+)?(?:required|necessary|needed)\b"
    r"|\b0\s*(?:-|–|to)\s*[1-2]\s*(?:years?|yrs?)\b",
    re.IGNORECASE,
)
_NG_TEXT_RE = re.compile(
    r"\b(?:new|recent)\s+(?:college\s+|university\s+)?grad(?:uate)?s?\b"
    r"|\brecently\s+graduated\b|\b(?:college|university)\s+graduates?\b"
    r"|\bnew\s+college\s+graduates?\b"
    r"|\bearly[\s-]career\s+(?:candidates?|engineers?|professionals?|talent|"
    r"software|role|position|opportunit\w*)\b"
    r"|\bentry[\s-]level\s+(?:role|position|candidates?|engineers?|opportunit\w*|"
    r"software)\b|\bthis\s+is\s+an\s+entry[\s-]level\b"
    r"|\b(?:graduating|graduation)\s+(?:in|between|by|date|from)\b"
    r"|\bclass\s+of\s+20\d\d\b|\bexpected\s+graduation\b"
    r"|\bbootcamp\s+graduates?\b",
    re.IGNORECASE,
)
_GRAD_TEXT_RE = re.compile(
    r"\b(?:graduat\w*|class\s+of|degree\s+(?:completion|conferred)|"
    r"complet(?:e|ed|ing|ion\s+of)\s+(?:your|their|a|the)?\s*(?:degree|studies))"
    r"(?P<span>[^.;!?\n]{0,90})",
    re.IGNORECASE,
)
_SPAN_RANGE_RE = re.compile(
    r"(?:(" + _MONTH_PATTERN + r"|spring|summer|fall|autumn|winter)\.?\s+)?(20\d\d)"
    r"\s*(?:-|–|—|to|through|thru|and|until)\s*"
    r"(?:(" + _MONTH_PATTERN + r"|spring|summer|fall|autumn|winter)\.?\s+)?(20\d\d)",
    re.IGNORECASE,
)
_SPAN_YEAR_RE = re.compile(r"\b(20\d\d)\b")

_PHD_RE = re.compile(r"\b(?:ph\.?\s?d\.?|doctora(?:l|te))\b", re.IGNORECASE)
_MS_RE = re.compile(
    r"\b(?:master['’]?s?|m\.s\.?|msc|m\.sc\.?|ms\s+(?:degree|in|or)|meng|m\.eng)\b",
    re.IGNORECASE,
)
_BS_RE = re.compile(
    r"\b(?:bachelor['’]?s?|b\.s\.?|bsc|b\.sc\.?|bs\s+(?:degree|in|or)|b\.a\.|"
    r"ba\s+(?:degree|in)|beng|b\.eng|undergraduate\s+degree|4[\s-]year\s+degree|"
    r"four[\s-]year\s+degree)\b",
    re.IGNORECASE,
)
_TITLE_DEGREE_RE = re.compile(
    r"\b(ph\.?d\.?|doctoral|masters?|ms|m\.s\.|bachelors?|bs|b\.s\.|undergrad\w*)\b",
    re.IGNORECASE,
)

_CLEARANCE_LEVELS = (
    ("TS/SCI + Poly", re.compile(
        r"\b(?:ts\s*/\s*sci|top\s+secret\s*/\s*sci|top\s+secret\s+sci)\b[^.\n]{0,60}"
        r"\b(?:poly\w*|ci\s+poly|full[\s-]scope)\b"
        r"|\b(?:full[\s-]scope|ci|counterintelligence)\s+poly\w*\b", re.IGNORECASE)),
    ("TS/SCI", re.compile(
        r"\b(?:ts\s*/\s*sci|top\s+secret\s*/\s*sci|top\s+secret\s+sci|"
        r"sci\s+eligib\w*)\b", re.IGNORECASE)),
    ("Top Secret", re.compile(r"\b(?:top\s+secret|\bts\s+clearance)\b", re.IGNORECASE)),
    ("Secret", re.compile(
        r"\b(?:secret\s+(?:security\s+)?clearance|(?:active|current|interim)\s+secret|"
        r"dod\s+secret|clearance\s+level\s*:?\s*secret)\b", re.IGNORECASE)),
    ("Public Trust", re.compile(r"\bpublic\s+trust\b", re.IGNORECASE)),
    ("Clearance", re.compile(
        r"\b(?:security\s+clearance|(?:obtain|maintain|hold)\s+(?:a|an|the)?\s*"
        r"(?:us\s+|u\.s\.\s+)?(?:government\s+|federal\s+|dod\s+)?clearance)\b",
        re.IGNORECASE)),
)


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    v = value.lower()
    if v in _NUM_WORDS:
        return float(_NUM_WORDS[v])
    try:
        return float(v)
    except ValueError:
        return None


def years_of_experience(text: str) -> tuple[list[float], list[float]]:
    """(general, specific) lower bounds of every work-experience requirement.

    "general" are requirements about experience as such ("2+ years of
    professional software experience"); "specific" name a technology or domain
    ("1+ year with Kubernetes"). The general list is what decides eligibility;
    the specific list is a fallback when a posting only has those.
    """
    general: list[float] = []
    specific: list[float] = []
    if not text:
        return general, specific
    for m in _YOE_RE.finditer(text):
        lo = _num(m.group(1))
        if lo is None or lo > 25:
            continue
        lead = text[max(0, m.start() - 40):m.start()]
        tail = m.group("tail") or ""
        if _YOE_TAIL_SKIP_RE.search(tail) or _YOE_LEAD_SKIP_RE.search(lead):
            continue
        (general if _GENERAL_TAIL_RE.match(tail) else specific).append(lo)
    if _NO_EXPERIENCE_RE.search(text):
        general.append(0.0)
    return general, specific


def grad_classes_from_text(text: str) -> list[int]:
    """Graduation years the posting text targets ("graduating between Dec 2026
    and Aug 2027" -> [2026, 2027]). Ranges are expanded inclusively."""
    found: list[int] = []
    if not text:
        return found

    def add(y: int) -> None:
        if _YEAR_LO <= y <= _YEAR_HI and y not in found:
            found.append(y)

    for m in _GRAD_TEXT_RE.finditer(text):
        span = m.group("span")
        lead = text[max(0, m.start() - 30):m.start()].lower()
        if re.search(r"\b(?:founded|since|established)\b", lead):
            continue
        ranged = False
        for r in _SPAN_RANGE_RE.finditer(span):
            a, b = int(r.group(2)), int(r.group(4))
            if 0 <= b - a <= 4:
                ranged = True
                for y in range(a, b + 1):
                    add(y)
        if not ranged:
            for y in _SPAN_YEAR_RE.findall(span)[:2]:
                add(int(y))
    return found


def degrees(title: str, text: str = "") -> str | None:
    """'BS', 'BS/MS', 'MS/PhD', 'PhD'... title wins; otherwise the posting text."""
    levels: list[str] = []
    for m in _TITLE_DEGREE_RE.finditer(title or ""):
        token = m.group(1).lower().replace(".", "")
        if token.startswith(("phd", "doctoral")):
            levels.append("PhD")
        elif token.startswith(("ms", "master")):
            levels.append("MS")
        elif token.startswith(("bs", "bachelor", "undergrad")):
            levels.append("BS")
    if not levels and text:
        if _BS_RE.search(text):
            levels.append("BS")
        if _MS_RE.search(text):
            levels.append("MS")
        if _PHD_RE.search(text):
            levels.append("PhD")
    ordered = [lvl for lvl in ("BS", "MS", "PhD") if lvl in levels]
    return "/".join(ordered) or None


def clearance(text: str) -> str | None:
    """The highest US security clearance the posting mentions, or None."""
    if not text:
        return None
    for label, pattern in _CLEARANCE_LEVELS:
        if pattern.search(text):
            return label
    return None


@dataclass
class TextEvidence:
    yoe_general: list[float] = field(default_factory=list)
    yoe_specific: list[float] = field(default_factory=list)
    ng_text: str = ""
    classes: list[int] = field(default_factory=list)
    degree: str | None = None
    clearance: str | None = None

    @property
    def yoe_values(self) -> list[float]:
        return self.yoe_general or self.yoe_specific

    @property
    def yoe_min(self) -> float | None:
        return min(self.yoe_values) if self.yoe_values else None

    @property
    def yoe_max(self) -> float | None:
        return max(self.yoe_values) if self.yoe_values else None

    def to_dict(self) -> dict:
        return {
            "v": VERSION,
            "yoe_general": self.yoe_general,
            "yoe_specific": self.yoe_specific,
            "ng_text": self.ng_text,
            "classes": self.classes,
            "degree": self.degree,
            "clearance": self.clearance,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> TextEvidence | None:
        if not isinstance(data, dict) or data.get("v") != VERSION:
            return None
        return cls(
            yoe_general=[float(x) for x in data.get("yoe_general") or []],
            yoe_specific=[float(x) for x in data.get("yoe_specific") or []],
            ng_text=str(data.get("ng_text") or ""),
            classes=[int(x) for x in data.get("classes") or []],
            degree=data.get("degree"),
            clearance=data.get("clearance"),
        )


def screen_text(text: str | None, title: str = "") -> TextEvidence:
    """Every level signal in a posting's (already HTML-stripped) text."""
    text = text or ""
    general, specific = years_of_experience(text)
    ng = _NG_TEXT_RE.search(text)
    return TextEvidence(
        yoe_general=general,
        yoe_specific=specific,
        ng_text=_match_text(ng),
        classes=grad_classes_from_text(text),
        degree=degrees(title, text),
        clearance=clearance(text),
    )


@dataclass
class Decision:
    keep: bool
    tier: str | None
    evidence: str
    yoe_conflict: bool = False


def decide(verdict: TitleVerdict, ev: TextEvidence | None, max_yoe: float = 1.0) -> Decision:
    """Combine the title verdict with posting-text evidence.

    - new_grad / program: kept. Text asking for 3+ years of general experience
      flags `yoe_conflict` (shown with a warning, never hidden silently).
    - level: kept unless the text asks for 3+ years of general experience.
    - unlabeled: kept only on text evidence. Every general experience
      requirement must be <= max_yoe; with no stated years, an explicit
      "new/recent graduates" statement is required. No text = no decision.
    """
    tier = verdict.tier
    if tier is None:
        return Decision(False, None, verdict.evidence)
    general_floor = min(ev.yoe_general) if ev and ev.yoe_general else None
    # With no general requirement, a posting whose every skill-specific
    # requirement is 3+ years ("3+ years of Java") is still asking for 3+.
    if general_floor is None and ev and ev.yoe_specific:
        general_floor = min(ev.yoe_specific)
    if tier in (TIER_NEW_GRAD, TIER_PROGRAM):
        conflict = general_floor is not None and general_floor >= 3
        return Decision(True, tier, verdict.evidence, conflict)
    if tier == TIER_LEVEL:
        if general_floor is not None and general_floor >= 3:
            return Decision(False, None, f"{verdict.evidence}, but asks {general_floor:g}+ yrs")
        return Decision(True, tier, verdict.evidence)
    # unlabeled
    if ev is None:
        return Decision(False, None, "no posting text yet")
    values = ev.yoe_values
    if values:
        if max(values) <= max_yoe:
            # Each value is a requirement's LOWER bound ("1-3 years" -> 1);
            # the largest is the one an applicant must actually clear.
            need = max(values)
            if need == 0:
                return Decision(True, TIER_TEXT, "posting: no experience required")
            unit = "yr" if need == 1 else "yrs"
            return Decision(True, TIER_TEXT, f"posting asks {need:g}+ {unit}")
        return Decision(False, None, f"asks {max(values):g}+ yrs")
    if ev.ng_text:
        return Decision(True, TIER_TEXT, f"posting: {ev.ng_text}")
    return Decision(False, None, "no level evidence")
