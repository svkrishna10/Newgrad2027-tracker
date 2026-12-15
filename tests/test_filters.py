from datetime import UTC, datetime

from newgrad_engine import filters, sponsorship

CYCLES = ["New Grad 2027", "New Grad 2026"]


class TestTech:
    def test_keeps_software_and_ml(self):
        assert filters.is_tech("Software Engineer Intern")
        assert filters.is_tech("Machine Learning Intern")
        assert filters.is_tech("Backend Developer Intern")

    def test_drops_non_tech_and_hardware_unless_allowed(self):
        assert not filters.is_tech("Mechanical Engineering Intern")
        assert not filters.is_tech("Technical Recruiting Intern")
        assert not filters.is_tech("FPGA Hardware Intern")
        # Hardware & Silicon is its own opt-in section for EE/CE grads.
        assert filters.is_tech("FPGA Design Engineer, New College Grad", allow_hardware=True)
        assert filters.is_tech("ASIC Physical Design Engineer", allow_hardware=True)
        assert filters.is_tech("RF Engineer I - New Grad", allow_hardware=True)
        # Non-electronic engineering stays out even with hardware enabled.
        assert not filters.is_tech("Mechanical Design Engineer, New Grad", allow_hardware=True)
        assert not filters.is_tech("Manufacturing Process Engineer I", allow_hardware=True)

    def test_phd_roles_are_tech_for_new_grads(self):
        # New-grad PhD hires (research scientists) are in scope, unlike interns.
        assert filters.is_tech("PhD Machine Learning Research Scientist, New Grad")

    def test_non_tech_entry_roles_are_excluded(self):
        for title in ("Customer Service Representative - Entry Level",
                      "Data Annotation Specialist", "Clinical Data Coordinator",
                      "Entry-Level Occupational Safety and Health Data Analyst"):
            assert not filters.is_tech(title), title

    def test_overloaded_mobile_and_programming_words_are_not_tech(self):
        assert not filters.is_tech(
            "2027 ETP Intern - Corporate Banking Group, Commercial Credit "
            "Products, Mobile, AL"
        )
        assert not filters.is_tech(
            "Current Programming Intern, Sony Pictures Television - Fall 2026"
        )

    def test_mobile_and_programming_keep_explicit_software_context(self):
        for title in (
            "Mobile Application Engineer Intern",
            "iOS Mobile Developer Intern",
            "Computer Programming Intern",
            "Software Programming Intern",
        ):
            assert filters.is_tech(title), title

    def test_verified_technical_role_families_are_kept(self):
        for title in (
            "Quantitative Research Intern",
            "Quant Research Intern",
            "Quantitative Trading Intern",
            "Cloud Engineer Intern",
            "Database Engineer Intern",
            "DevSecOps Intern",
        ):
            assert filters.is_tech(title), title

    def test_software_first_hardware_titles_are_kept(self):
        assert filters.is_tech("Embedded Software / Hardware Intern")
        assert filters.is_tech("Firmware Engineering Intern - Electrical Systems")
        assert not filters.is_tech("Electrical Hardware Engineering Intern")


class TestPrecisionFromTheLiveRun:
    """Look-alikes found in the first full run's spot check."""

    def test_grocery_front_end_is_not_web_front_end(self):
        assert not filters.is_tech("Front End Entry Level")
        assert filters.is_tech("Front End Engineer, New Grad")
        assert filters.is_tech("Frontend Developer I")

    def test_power_utility_electrical_is_not_silicon(self):
        assert not filters.is_tech("Early Career Substation Electrical Engineer", allow_hardware=True)
        assert not filters.is_tech("Electrical Engineer-Power Systems, New Grad", allow_hardware=True)
        assert filters.is_tech("Power Electronics - Electrical Engineer I", allow_hardware=True)

    def test_level_less_titles_must_name_a_hands_on_role(self):
        for title in ("AI Project Leader", "Enterprise AI Associate",
                      "AI Product Support Specialist", "Remote Software Tester (Freelance)",
                      "Online Data Analyst - Dutch (NL)",
                      "Associate Product Developer - Indoor Heated"):
            assert not filters.is_core_tech_role(title), title
        for title in ("Software Engineer", "RF Engineer", "Data Scientist",
                      "Field Application Engineer"):
            assert filters.is_core_tech_role(title), title


class TestForeignCities:
    def test_bare_foreign_hubs_are_not_us(self):
        assert not filters.is_united_states("IN - Jaipur")
        assert not filters.is_united_states("Bengaluru")
        assert not filters.is_united_states("London, United Kingdom")

    def test_us_namesakes_still_count(self):
        for loc in ("London, KY", "Dublin, CA", "Paris, TX", "Delhi, NY",
                    "Indianapolis, IN", "New York, NY; London"):
            assert filters.is_united_states(loc), loc


class TestRegion:
    def test_us_match(self):
        assert filters.region_ok("San Francisco, CA", want_us=True, want_canada=False)
        assert filters.region_ok("New York, United States", want_us=True, want_canada=False)

    def test_canada_excluded_when_us_only(self):
        assert not filters.region_ok("Toronto, Ontario, Canada", want_us=True, want_canada=False)
        assert filters.region_ok("Toronto, Ontario, Canada", want_us=False, want_canada=True)

    def test_country_code_prefix_not_us(self):
        # "DE-Berlin" is Germany, not the Delaware state code
        assert not filters.region_ok("DE-Berlin-Trion", want_us=True, want_canada=False)

    def test_named_foreign_country_beats_state_code_lookalike(self):
        # "IN - Bangalore, India" is India, not Indiana
        assert not filters.is_united_states("IN - Bangalore, India")
        assert not filters.is_united_states("Munich, Germany")
        assert not filters.is_united_states("CA - Sydney, Australia")

    def test_explicit_us_token_wins_for_multi_country_strings(self):
        assert filters.is_united_states("New York, USA; Bangalore, India")

    def test_multi_location_order_never_hides_a_valid_us_option(self):
        forward = "Austin, TX; London, United Kingdom"
        reverse = "London, United Kingdom; Austin, TX"
        assert filters.is_united_states(forward)
        assert filters.is_united_states(reverse)
        assert filters.region_ok(forward, want_us=True, want_canada=False)

    def test_state_code_with_spaced_suffix_still_us(self):
        assert filters.is_united_states("Dallas, TX - Headquarters")

    def test_other_americas_are_not_us(self):
        assert not filters.is_united_states("Remote - Latin America")
        assert not filters.is_united_states("South America")
        # "North America" remains US-eligible (US-inclusive remote regions).
        assert filters.is_united_states("Remote (North America)")

    def test_canada_vetoes_state_code_lookalike(self):
        # The Magna leak: "Milton, Ontario, CA" read the trailing CA as
        # California. A province name / "Canada" beats a bare state code…
        assert not filters.is_united_states("Milton, Ontario, CA")
        assert not filters.is_united_states("Toronto, ON, Canada")
        # …but a full US state name still wins ("Ontario, California" is a
        # real US city), and explicit US tokens are untouched.
        assert filters.is_united_states("Ontario, California")
        assert filters.is_united_states("Ontario, CA")
        assert filters.is_united_states("Ontario, California, United States")

    def test_city_names_containing_usa_are_not_us(self):
        # The Medtronic leak: "usa" was matched as a SUBSTRING, so every city
        # spelling those three letters in a row read as the United States and
        # foreign roles landed in a US-only list.
        assert not filters.is_united_states("Lausanne, Vaud, Switzerland")
        assert not filters.is_united_states("Jerusalem, Israel")
        assert not filters.is_united_states("Busan, South Korea")
        assert not filters.is_united_states("Syracuse, Sicily, Italy")
        # …while the same letters as a real token still count, and a US city
        # that merely contains them keeps its state code.
        assert filters.is_united_states("Sausalito, CA")
        assert filters.is_united_states("Syracuse, New York")

    def test_us_country_token_spellings(self):
        for loc in ("United States", "United States of America", "USA",
                    "U.S.A.", "U.S.", "Remote - US", "New York, NY, USA"):
            assert filters.is_united_states(loc), loc

    def test_more_foreign_countries_are_excluded(self):
        for loc in ("London, England", "Edinburgh, Scotland", "Kyiv, Ukraine",
                    "Vilnius, Lithuania", "Zagreb, Croatia", "Amman, Jordan",
                    "Quito, Ecuador", "Kathmandu, Nepal"):
            assert not filters.is_united_states(loc), loc

    def test_new_england_is_not_read_as_foreign(self):
        # "England" hides inside "New England" — a US region.
        assert filters.is_united_states("Cambridge, MA (New England)")

    def test_foreign_country_names_can_be_us_city_components(self):
        for loc in (
            "Lebanon, NH",
            "Lebanon, New Hampshire",
            "Mexico, MO",
            "Poland, OH",
            "Peru, IN",
            "Panama City, FL",
            "China, ME",
            "India, TX",
            "Canadian, TX",
        ):
            assert filters.is_united_states(loc), loc
            assert not filters.is_canada(loc), loc

    def test_georgia_country_needs_us_corroboration(self):
        assert not filters.is_united_states("Tbilisi, Georgia")
        assert filters.is_united_states("Atlanta, Georgia")
        assert filters.is_united_states("Tbilisi, Georgia, USA")

    def test_structured_state_codes_are_case_insensitive(self):
        assert filters.is_united_states("Austin, tx")
        assert filters.is_united_states("San Francisco, ca")


class TestRemote:
    def test_remote_locations(self):
        for loc in ("Remote", "Remote - US", "Austin, TX (Remote)", "US Remote"):
            assert filters.is_remote(loc), loc

    def test_onsite_locations(self):
        for loc in ("New York, NY", "Austin, TX", "", "Seattle, Washington"):
            assert not filters.is_remote(loc), loc

    def test_remote_sensing_is_a_field_of_study_not_a_work_mode(self):
        assert not filters.is_remote("Pasadena, CA", "Remote Sensing Software Intern")
        assert filters.is_remote("Pasadena, CA", "Software Intern (Remote)")


class TestCategory:
    def test_categories(self):
        assert filters.categorize("Software Engineer, New Grad") == "Software"
        assert filters.categorize("Machine Learning Engineer I") == "ML/AI & Research"
        assert filters.categorize("Associate Data Engineer") == "Data & Analytics"
        assert filters.categorize("Cybersecurity Analyst, Early Career") == "Security"
        assert filters.categorize("Quantitative Researcher, Graduate") == "Quant"
        assert filters.categorize("Firmware Engineer - New Grad") == "Embedded & Firmware"
        assert filters.categorize("ASIC Design Verification Engineer, NCG") == "Hardware & Silicon"
        assert filters.categorize("Site Reliability Engineer I") == "Infra & Cloud"
        assert filters.categorize("Forward Deployed Engineer, New Grad") == "Solutions & Forward Deployed"
        assert filters.categorize("SDET - Entry Level") == "QA & Test"

    def test_recent_enough(self):
        now = datetime(2026, 12, 14, tzinfo=UTC)
        assert filters.recent_enough("2026-11-01T00:00:00Z", 120, now)
        assert not filters.recent_enough("2026-05-01T00:00:00Z", 120, now)
        assert not filters.recent_enough(None, 120, now)

    def test_cycle_labels(self):
        assert filters.is_cycle_label("New Grad 2027")
        assert not filters.is_cycle_label("Summer 2027")
        assert not filters.is_cycle_label(filters.NOT_STATED)

    def test_work_mode(self):
        assert filters.work_mode("Remote - US", "Software Engineer") == "Remote"
        assert filters.work_mode("Austin, TX", "Software Engineer (Hybrid)") == "Hybrid"
        assert filters.work_mode("Austin, TX", "Software Engineer") == ""  # not stated


class TestTechScopeExclusions:
    def test_non_tech_roles_with_ai_bait_excluded(self):
        assert not filters.is_tech("Digital Marketer Intern-Align AI")
        assert not filters.is_tech("Account Management AI Intern")
        assert not filters.is_tech("Unpaid Programming Intern")

    def test_real_tech_titles_still_pass(self):
        assert filters.is_tech("Programming Intern")
        assert filters.is_tech("AI Software Engineer Intern")


class TestStripHtmlOrdering:
    """Entity-encoded markup has to be decoded before tags can be stripped.

    Greenhouse returns `&lt;p&gt;Fall 2026...`. Stripping tags first found no
    `<` to match, and the later unescape turned the entities back into live
    tags — so every classifier downstream (season, skills, pay, sponsorship)
    was reading angle brackets as if they were prose.
    """

    def test_entity_encoded_markup_is_stripped(self):
        raw = "&lt;p&gt;&lt;strong&gt;Fall 2026 Internship:&lt;/strong&gt;Durham, NC.&lt;/p&gt;"
        out = sponsorship.strip_html(raw)
        assert "<" not in out and ">" not in out
        assert out.startswith("Fall 2026 Internship:")

    def test_plain_markup_is_still_stripped(self):
        out = sponsorship.strip_html("<p><b>Summer 2027</b> internship</p>")
        assert out == "Summer 2027 internship"



