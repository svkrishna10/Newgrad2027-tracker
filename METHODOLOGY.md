# Methodology

How every row on this list is chosen, and what each label does and doesn't
claim. If something here doesn't match what the code does, that's a bug:
[open an issue](../../issues/new/choose).

## Where roles come from

Every role is read directly from the employer's own applicant tracking system
(ATS): Greenhouse, Lever, Ashby, Workday, Oracle, SmartRecruiters, Workable,
Breezy, Recruitee, Rippling, Eightfold, and Amazon's jobs API. There are no
aggregator links and no roles copied from other lists. The **Apply** link is
the employer's URL.

The registry of boards (`data/companies.json`) is built by `run.py discover`
and `run.py harvest`, which probe candidate ATS slugs and keep the ones that
respond.

Boards that list every job (Greenhouse, Lever, Ashby, Rippling, Workable…) are
read whole. Boards that only offer keyword search (Workday, Oracle,
SmartRecruiters, Eightfold, Amazon) are searched once per new-grad wording:
*new grad, graduate, university, early career, entry level, associate,
junior*. A search hit only decides what gets **downloaded**; the classifier
below decides what gets **listed**. A company's dedicated university-hiring
site (Salesforce `futureforce_newgradroles`, Autodesk `uni`, AT&T
`ATTCollege`…) is read whole, because everything on it is for students and
graduates.

## The hard part: what counts as "new grad"

Only a small share of entry-level postings say "new grad" in the title. The
rest are *Software Engineer I*, *Associate Developer*, *Junior Data Engineer*,
or a plain *Software Engineer* whose posting asks for "0-1 years". So every
title is sorted into one of four **evidence tiers**, and each tier has its own
section:

| Tier | Section | What put it there |
|---|---|---|
| `new_grad` | 🎓 New Grad & Early Career | The title says new grad, new college grad (NCG), new/recent graduate, university/college grad, early career, entry level, campus hire, or names a graduating class ("2027 Software Engineer"). |
| `program` | 🔁 Graduate Programs | Graduate schemes, rotational and development programs, AI residencies, or a role on a company's dedicated university-hiring site. |
| `level` | 🟢 Level I · Associate · Junior | The title names an entry rung: Engineer I, SDE I, Associate *X* Engineer, Junior/Jr. developer. |
| `text` | 📄 Entry Level by Posting | The title names no level at all; the **posting text** asks for at most `max_yoe` years (default 1) or explicitly welcomes recent graduates. |

Electronics and chip roles (ASIC, FPGA, RTL, physical design, verification,
RF, analog, validation…) at any of those tiers go to their own
**🔌 Hardware & Silicon** section, since EE/CE grads search for them
separately. Turn the section off with `"include_hardware": false`.

### What is always rejected

- **Students, not graduates:** intern, internship, co-op, apprentice, student,
  working student, postdoc, research/teaching assistant, career fairs, info
  sessions, talent pools/communities.
- **Recruiters and program staff:** *Early Careers Recruiter*, *University
  Relations Manager*, *Campus Programs Lead*.
- **Seniority:** senior, staff, principal, lead, manager, director, architect,
  rungs II and above (II, III, 2–6, L4+/E4+). *Member of Technical Staff* is
  not "staff" seniority and is handled separately.
- **Place names:** "University Park, PA" and "University of X" are locations,
  not evidence.
- A **term plus a year** ("Winter 2027", "Jan-Jun 2027") is a start term, not
  a graduating class, so it doesn't count as new-grad evidence on its own.

A strong new-grad phrase beats a rung number: Shield AI titles real new-grad
openings *Engineer II, Software … New Grad*, and those are kept.

### Reading the posting

For roles whose title is level-less, the engine downloads the posting text
(within a per-run budget, newest roles first, cached in `data/screened.json`
so each posting is read about once) and extracts:

- **Years of experience.** "2+ years of professional software experience" is
  a *general* requirement; "1+ year with Kubernetes" is a *specific* one. Each
  value is the requirement's **lower bound** ("1-3 years" counts as 1).
  Company history ("in business for 25 years") and degree lengths are skipped.
- **New-grad phrases** in the text ("recent graduates", "new college
  graduates welcome").
- **Graduating class** ("graduating between Dec 2026 and Aug 2027").
- **Degree** (BS / MS / PhD) and **security clearance** (Secret, TS, TS/SCI,
  polygraph).

Then:

| Title tier | Posting asks… | Result |
|---|---|---|
| new_grad / program | anything | Listed. 3+ years gets a ⚠️ flag rather than being hidden: the title is the employer's own claim, and the conflict is shown to you. |
| level | under 3 years, or nothing | Listed. |
| level | 3+ years | Not listed. |
| no level in title | every requirement ≤ `max_yoe` | Listed in the posting-text section, with the requirement quoted. |
| no level in title | no years, but a new-grad phrase | Listed, phrase quoted. |
| no level in title | anything else, or text unavailable | Not listed. |

The filters are precision-first: we would rather miss a role than list one
that wastes your application.

## Graduating class: stated vs not stated

| Label | What it means |
|---|---|
| `Class of 2027` | The **employer named it**, in the title ("2027 New Grad", "'26/'27") or the posting text. A posting naming two classes shows both. |
| no class | Most postings never name a year. They are listed with **no class** rather than a guessed one. |

Roles with no class are kept only on recency: titled new-grad and program
roles within `max_age_days` (default 270; undated ones are kept too), level
and posting-text roles within `infer_max_age_days` (default 120, and they
need a real date). A title that names a class we don't track ("New Grad
2025") is never listed.

The tracker follows the **2027** class first and also lists **2026** roles
(December 2026 graduates), labeled separately. Change `cycles` in
`data/config.json` to retarget it.

## Dates

`posted_at` is the employer's own publication date wherever the board exposes
one, with a `posted_at_source`:

| `posted_at_source` | Meaning |
|---|---|
| `exact` | A real timestamp from the source. |
| `date_only` | The source published a calendar day, no clock time. |
| `relative_derived` | Computed from relative text ("Posted 6 Days Ago"); replaced when the detail page yields a real date. |

A role's date is frozen the first time we see it, except that a more precise
date replaces a less precise one.

## Open vs closed

A role closes for one of two reasons, recorded in `closed_reason`:

- **`gone-from-feed`**: two consecutive complete reads of the employer's
  board no longer return it.
- **`out-of-scope`**: it's still posted but no longer passes the filters.

Many ATS cap search results, and a capped response looks identical to "no
more roles". Every connector reports whether its snapshot was **complete**,
and a partial snapshot never closes anything. Workday tenants are read in
rotating shards (`workday_shards`, default 3); a tenant not read this run
can't have its roles closed by absence.

## Visa sponsorship, clearance, degree

Sponsorship is read from the posting's own text, never inferred from the
company:

| Verdict | Meaning |
|---|---|
| `citizens-only` 🇺🇸 | Requires US citizenship, a clearance, or ITAR/US-person status. |
| `no-sponsorship` 🛂 | The posting says it won't sponsor a work visa. |
| `offers` | The posting explicitly offers sponsorship. |
| `unknown` | The text says nothing conclusive. **This is most postings.** |

🔒 marks a required security clearance; 🎓PhD marks a PhD requirement. Both
come from the posting text, so a posting that doesn't mention them has no
mark.

## The ✓ H-1B badge

✓ means USCIS approved a meaningful number of H-1B petitions for that employer
in the published fiscal-year window
([H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub)).
It is **a history, not a promise**: it says nothing about this role or
current policy. No ✓ only means we couldn't confidently match the employer.

## "N openings" on a row

Employers often open the same job several times, each with its own
requisition. A row saying **"3 openings"** means three separate live
requisitions for the same title, place and class; every one is linked
(`Apply`, `#2`, `#3`). Different locations, work modes or classes are always
separate rows. Counts still count requisitions, and the CSV and API carry
one record per requisition.

## Counts you'll see

| Where | Number | Denominator |
|---|---|---|
| Hero / API | open roles | every open role in the store |
| README sections | per-tier counts | US roles in that section |
| README tables | "listed below" | after a per-company display cap (`max_per_company`) |
| `newgrad.csv` | every open role | no cap, never grouped |

## Verifying it yourself

```bash
python -m pytest                  # the full test suite, no network
python tools/verify_accuracy.py   # every open role against every invariant
```

`verify_accuracy.py` runs in CI **before** anything is published: every open
role must still read as new grad or entry level, carry its evidence, respect
`max_yoe`, be in region, and be recent enough if no class was named. If it
fails, the run stops and the previous build stays live.

## Known limitations

- Titles are matched by patterns. Unusual wordings can be missed, and an
  occasional mid-level role with a level-less title and a vague posting can
  slip through the posting-text tier. Report it and the rule gets a test.
- Experience values are lower bounds; a "1-3 years" posting is listed at
  `max_yoe` 1.
- The posting-text screen has a per-run budget; on a large first run some
  level-less roles wait for a later run to be read.
- Workday blocks many datacenter IPs; without a `WORKDAY_PROXY` secret some
  Workday tenants can't be read from GitHub Actions.
- Most postings never mention sponsorship, so `unknown` dominates.
- The H-1B data lags by fiscal years and matches on employer name.
