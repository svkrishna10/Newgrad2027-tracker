# Roadmap & Features

What's built, and what's next. **Want to help? Pick anything under "To build"
and open a pull request** (see [CONTRIBUTING.md](CONTRIBUTING.md)).

Difficulty: 🟢 easy · 🟡 medium · 🔴 hard

---

## ✅ Done

- [x] Reads **thousands of employer job boards** across **12 ATS platforms**
  (Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Oracle, Amazon,
  Rippling, Workable, Breezy, Recruitee, Eightfold), async, with retries,
  backoff and a circuit breaker for dead boards
- [x] **New-grad classifier with evidence tiers**: new grad / NCG / early
  career / entry level titles, graduate & rotational programs, Level I /
  Associate / Junior rungs, and level-less titles screened by posting text
- [x] **Years-of-experience reading** (general vs skill-specific
  requirements), configurable cap (`max_yoe`)
- [x] **Graduating class** from title and posting text (2027 primary, 2026
  labeled separately); no guessed class when none is stated
- [x] **Hardware & Silicon** section for EE/CE grads (ASIC, FPGA, RF,
  validation…)
- [x] **Clearance, degree and work-mode** columns; ⚠️ when a "new grad" title
  asks 3+ years
- [x] Dedicated **university-hiring sites** (Workday/Oracle) read whole
- [x] 🛂 **Visa-sponsorship flags** from posting text + ✓ H-1B sponsor badge
  from USCIS data
- [x] **README, CSV, RSS, JSON API and live dashboard** with filters for
  evidence tier, class, experience, degree, clearance, sponsorship, remote
- [x] **Accuracy gate** (`tools/verify_accuracy.py`) before every publish
- [x] **GitHub Actions** schedule sized for a free account (see
  `.github/workflows/update.yml`)

---

## 🚧 To build

### Coverage
- [ ] 🟢 Add more companies to `data/candidates.json`
- [ ] 🟡 More university-hiring sites (Workday/Oracle `site` names) and the
  big custom portals (Google, Microsoft, Apple, Meta), which block bots
- [ ] 🟡 Jobvite / iCIMS connectors
- [ ] 🟢 Re-enable the **International** section (coded, gated off)

### Classification
- [ ] 🟢 More real titles in `tests/test_levels.py`, especially look-alikes
  that must stay out
- [ ] 🟡 Read experience **upper** bounds ("1-3 years") and show the range
- [ ] 🟡 Detect "Engineer I/II" postings that hire at both levels and label
  them
- [ ] 🟡 Hand-verified **Drop Radar** months for new-grad hiring at marquee
  employers (`data/known_windows.json`)

### Product
- [ ] 🟡 Resume match score per role
- [ ] 🟡 Application tracker (Kanban) on top of the dashboard's saved roles
- [ ] 🟡 SMS alerts

---

## 🌟 Good first issues
1. **Add companies** to `data/candidates.json`, then `python run.py harvest`.
2. **Report a wrong row** with the posting quote; the fix becomes a test.
3. **Improve the sponsorship classifier** in
   `src/newgrad_engine/sponsorship.py`: find a phrasing it misses, add a
   test, add the pattern.

## How to contribute
Fork → change → `python -m pytest` (all green) → open a PR. Details in
[CONTRIBUTING.md](CONTRIBUTING.md).
