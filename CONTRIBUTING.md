# Contributing

The fastest way to help: **add companies.** More companies = more new-grad roles.

## Add a company (one line)

1. Find the company's ATS token from their careers "Apply" URL:
   - `boards.greenhouse.io/`**`stripe`** → slug is `stripe`
   - `jobs.lever.co/`**`plaid`** → slug is `plaid`
   - `jobs.ashbyhq.com/`**`openai`** → slug is `openai`
2. Add an entry to [`data/candidates.json`](data/candidates.json):
   ```json
   {"name": "Stripe", "slug": "stripe"}
   ```
3. Re-validate and refresh locally:
   ```bash
   python run.py harvest   # detects which ATS the slug lives on
   python run.py update    # refreshes listings, README, and CSV
   ```
4. Open a pull request.

The harvester auto-detects the ATS (Greenhouse, Lever, Ashby, SmartRecruiters,
Rippling, Workable, Breezy, Recruitee), so you only need the name + slug.
Prefer not to run anything? [Open a company request](../../issues/new?template=add-company.yml) and paste the board URL.
Workday/Oracle tenants need a `wd`/`site` (or `host`/`site`) pair — easiest is
to run `python run.py discover` (it mines them from public datasets), or copy
the shape of an existing entry in `data/companies.json`.

## Run locally

```bash
python -m venv .venv
# Windows:        .\.venv\Scripts\activate
# macOS / Linux:  source .venv/bin/activate
pip install -r requirements.txt
python run.py update   # fetch, classify, render everything
```

## Tuning what counts as new grad

The level classifier lives in
[`src/newgrad_engine/levels.py`](src/newgrad_engine/levels.py) (title tiers,
years of experience, graduating class, degree, clearance); tech scope, region
and category live in
[`src/newgrad_engine/filters.py`](src/newgrad_engine/filters.py). Every rule
change needs a real title in
[`tests/test_levels.py`](tests/test_levels.py), both the case it fixes and a
look-alike it must not catch. Precision matters more than recall.

The knobs in [`data/config.json`](data/config.json):

| Key | Default | Meaning |
|---|---|---|
| `cycles` | `["New Grad 2027", "New Grad 2026"]` | Graduating classes tracked, first is primary |
| `max_yoe` | `1` | Most experience a level-less posting may ask for (0-3) |
| `include_hardware` | `true` | Hardware & Silicon section |
| `max_age_days` | `270` | Recency window for titled new-grad roles with no class |
| `infer_max_age_days` | `120` | Recency window for level-I and posting-text roles |
| `screen_budget` | `1500` | Posting texts read per run for level-less titles |
| `workday_shards` | `3` | Workday tenants are read in this many rotating batches |

## Improving the sponsorship flags

The 🇺🇸 / 🛂 flags come from
[`src/newgrad_engine/sponsorship.py`](src/newgrad_engine/sponsorship.py), which
matches phrases employers actually write. Found a posting it gets wrong? Add
the phrase to the right pattern **with a test** in
`tests/test_sponsorship.py` — precision matters more than recall here.
