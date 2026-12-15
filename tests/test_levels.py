"""The new-grad classifier, checked against real job-board titles.

Every title here was seen on a live ATS board while building the tracker.
The negative cases matter as much as the positive ones: a recruiter for early
careers, a city called University Park, or a Senior engineer must never land
on a list for people who graduate in 2027.
"""

import pytest

from newgrad_engine import levels

NG, PROG, LEVEL, UNL = (levels.TIER_NEW_GRAD, levels.TIER_PROGRAM,
                        levels.TIER_LEVEL, levels.TIER_UNLABELED)


@pytest.mark.parametrize("title", [
    "Software Engineer, New Grad",
    "2027 New Grad Information Security Engineer",
    "New Graduate Engineer, Software (Starship)",
    "Software Development Engineer - New Graduate",
    "2027 Early Career Software Engineer",
    "Software Engineer- Early Career (Platform)",
    "Entry Level Software Consultant (Data/Databases)",
    "Entry-Level Software Engineer",
    "Software Engineer - University Graduate",
    "Software Engineer, College Grad 2027",
    "ASIC Design Engineer - New College Grad",
    "Hardware Engineer (NCG)",
    "Forward Deployed Software Engineer, New Grad - Commercial",
    "Engineer I, Software - Perception - New Grad - 6135",
    "Software Engineer, Recent Graduate",
    "Quantitative Researcher (Ph.D.) - 2027 Graduate Program - (August Start)",
    # A strong new-grad phrase overrides a rung number: Shield AI titles its
    # new-grad openings "Engineer II ... New Grad".
    "Engineer II, Software - Autonomy Capabilities - New Grad - 6131",
])
def test_new_grad_titles(title):
    assert levels.classify_title(title).tier == NG, title


@pytest.mark.parametrize("title", [
    "Technology Rotational Program - Software Engineering",
    "Software Development Program, Class of 2027",
    "AI Residency Program",
    "Leadership Development Program - Engineering",
])
def test_program_titles(title):
    assert levels.classify_title(title).tier in (PROG, NG), title


@pytest.mark.parametrize("title", [
    "Software Engineer I",
    "Software Development Engineer I",
    "SDE I, AWS",
    "Associate Software Engineer",
    "Associate Data Engineer - Obsidian",
    "Junior NLP Data Scientist",
    "Jr. Business Data Analyst",
    "Power Electronics - Electrical Engineer I",
])
def test_entry_level_titles(title):
    assert levels.classify_title(title).tier == LEVEL, title


@pytest.mark.parametrize("title", [
    # interns, co-ops and other student roles
    "Software Engineer Intern, Summer 2027",
    "Software Engineering Co-op (Fall 2026)",
    "Student Software Developer",
    "Postdoctoral Researcher, Machine Learning",
    # recruiters and events that say "early careers"
    "Early Careers Recruiter",
    "University Recruiting Coordinator",
    "Early Career Talent Community - Engineering",
    # seniority
    "Senior Software Engineer",
    "Staff Machine Learning Engineer",
    "Software Engineer II",
    "Software Engineer III, Payments",
    "Software Engineer 2",
    "Lead Data Engineer",
    "Engineering Manager, Platform",
    "Principal Software Architect",
])
def test_not_new_grad(title):
    assert levels.classify_title(title).tier is None, title


@pytest.mark.parametrize("title", [
    "Software Engineer",
    "Backend Engineer, Payments",
    "Member of Technical Staff",
    "Machine Learning Engineer",
])
def test_unlabeled_titles_wait_for_the_posting(title):
    assert levels.classify_title(title).tier == UNL, title


def test_member_of_technical_staff_is_not_staff_seniority():
    assert levels.classify_title("Member of Technical Staff, New Grad").tier == NG
    assert levels.classify_title("Senior Member of Technical Staff").tier is None


def test_place_names_are_not_new_grad_evidence():
    v = levels.classify_title("Software Engineer - University Park, PA")
    assert v.tier != NG


@pytest.mark.parametrize("title, classes", [
    ("2027 New Grad Software Engineer", {2027}),
    ("New Graduate Engineer, Software - '26/'27 (Starlink)", {2026, 2027}),
    ("Software Engineer, New Grad (Class of 2026)", {2026}),
    ("Software Engineer, New Grad", set()),
])
def test_graduating_class_from_title(title, classes):
    assert set(levels.classify_title(title).classes) == classes


def test_term_year_is_not_a_graduating_class():
    # "Winter 2027" names a start term, not a graduating class.
    v = levels.classify_title("Antenna Associate (Winter 2027)")
    assert v.tier != NG


class TestYearsOfExperience:
    def _general(self, text):
        return levels.years_of_experience(text)[0]

    @pytest.mark.parametrize("text, expected", [
        # Values are each requirement's lower bound.
        ("Requires 0-1 years of professional software experience.", [0]),
        ("1-3 years of experience in software development.", [1]),
        ("1+ years of experience building backend services.", [1]),
        ("Minimum of 2 years of experience in software development.", [2]),
        ("5+ years of industry experience.", [5]),
    ])
    def test_general_requirements(self, text, expected):
        assert sorted(set(self._general(text))) == expected

    def test_no_requirement(self):
        assert self._general("Build great products with a friendly team.") == []

    def test_company_history_is_not_a_requirement(self):
        assert self._general("We have been in business for over 25 years.") == []


class TestTextEvidence:
    def test_degree_and_clearance(self):
        text = ("Bachelor's or Master's degree in Computer Science. "
                "Must hold an active TS/SCI clearance with polygraph.")
        ev = levels.screen_text(text, "Software Engineer")
        assert ev.degree and "BS" in ev.degree and "MS" in ev.degree
        assert ev.clearance and "TS/SCI" in ev.clearance

    def test_grad_class_from_text(self):
        assert 2027 in levels.grad_classes_from_text(
            "Open to students graduating in May 2027 with a BS in CS.")

    def test_new_grad_phrase_in_text(self):
        ev = levels.screen_text("This role is ideal for recent graduates.", "Software Engineer")
        assert ev.ng_text


class TestDecide:
    def _decide(self, title, text, max_yoe=1):
        verdict = levels.classify_title(title)
        ev = levels.screen_text(text, title) if text is not None else None
        return levels.decide(verdict, ev, max_yoe)

    def test_unlabeled_with_low_experience_is_kept_with_evidence(self):
        d = self._decide("Software Engineer", "1+ years of experience required.")
        assert d.keep and d.tier == levels.TIER_TEXT
        assert d.evidence == "posting asks 1+ yr"

    def test_unlabeled_with_high_experience_is_rejected(self):
        assert not self._decide("Software Engineer", "3+ years of experience.").keep

    def test_unlabeled_without_text_is_not_kept(self):
        assert not self._decide("Software Engineer", None).keep

    def test_unlabeled_with_no_evidence_is_not_kept(self):
        assert not self._decide("Software Engineer", "Join our team in Austin.").keep

    def test_new_grad_title_with_high_experience_is_flagged_not_hidden(self):
        d = self._decide("Software Engineer, New Grad", "5+ years of experience required.")
        assert d.keep and d.yoe_conflict

    def test_level_title_with_high_experience_is_rejected(self):
        assert not self._decide("Software Engineer I", "4+ years of experience.").keep

    def test_max_yoe_is_configurable(self):
        text = "2 years of experience preferred."
        assert not self._decide("Software Engineer", text, max_yoe=1).keep
        assert self._decide("Software Engineer", text, max_yoe=2).keep
