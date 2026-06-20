# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Jabee generates a synthetic PH data/analytics job-market dataset and the tooling
to analyze it. There are **two top-level deliverables**:

- **`raw_dataset/`** — intentionally messy raw CSVs (`raw_job_postings.csv`,
  `raw_applications.csv`) + `DATA_DICTIONARY.md`, produced by
  `src/make_raw_dataset.py`. This is handed to a data professional to clean,
  process, model, and build a Power BI dashboard from.
- **`answer_key/`** — the reference solution: the pipeline-built star schema
  (`answer_key/data/`) and an interactive web dashboard
  (`answer_key/dashboard/`) the data pro's output can be compared against.

The ETL pipeline (`src/pipeline.py`) builds the answer key: it combines **job
postings** (synthetic / scraped / CSV) with a **synthetic recruitment funnel**,
models a star schema (CSV + SQLite), and aggregates it into a compact JSON the
dashboard (`answer_key/dashboard/`) reads. The same tables also work in Power BI.

## Commands

```bash
pip install -r requirements.txt

# Generate the RAW handoff dataset for the data professional (-> raw_dataset/)
python -m src.make_raw_dataset --postings 100

# Build the ANSWER KEY as the exact cleaned version of raw_dataset/ (-> answer_key/)
python -m src.build_answer_key

# (Alternative) build an answer key from a different source instead of the raw files
python -m src.pipeline   # --source synthetic|jobspy|csv|adzuna

# Live Philippine postings scraped via JobSpy (no signup; needs internet)
python -m src.pipeline --source jobspy

# Real job postings from any CSV you download
python -m src.pipeline --source csv --csv-path path/to/jobs.csv

# Real postings from the Adzuna API (optional; needs ADZUNA_* keys in .env)
python -m src.pipeline --source adzuna

# Smaller/larger synthetic run
python -m src.pipeline --source synthetic --n-synthetic 1500

# Rebuild only the web dashboard JSON from existing answer_key/data/ tables
python -m src.build_dashboard_data

# Preview the dashboard (browsers block fetch() on file://, so serve over HTTP)
python -m http.server 8000 --directory answer_key/dashboard   # -> http://localhost:8000
```

For large CSVs, a full run is dominated by Faker generating applicant names.
`--funnel-sample N` (default 2000, `0`=all) caps how many postings receive a
synthetic funnel — all postings still land in `dim_job`, so the job-market
analysis keeps the full dataset while the funnel stays a manageable size.

There is no test suite or linter configured. Always run modules as a package
(`python -m src.pipeline`), not as a path (`python src/pipeline.py`) — the
modules use relative imports.

## Architecture

The pipeline is a linear sequence orchestrated by `src/pipeline.py`, each stage
handing a pandas DataFrame to the next:

1. **fetch** (`fetch_postings.py`) — four interchangeable sources (`synthetic` /
   `jobspy` / `csv` / `adzuna`) all return the same *raw* posting shape. `jobspy`
   scrapes live postings (default location Philippines) and tolerates per-query
   failures; `adzuna` silently degrades to `synthetic` if credentials are missing,
   so the pipeline never hard-fails on missing setup. Raw pulls are saved to
   `answer_key/data/`. Note: Indeed PH usually omits salary, so the Salary tab can be
   empty on `jobspy` runs — that's a data limitation, not a bug.
2. **clean** (`clean_postings.py`) — normalizes any raw shape into one canonical
   schema. Key derived fields: `role_category` (rule-based title classification),
   `remote_type` (Remote/Hybrid/Onsite from title+description), `salary_avg`. It
   tolerates varied source column names via `_first_present()`, which is what lets
   an arbitrary Kaggle CSV flow through without code changes.
2b. **estimate salaries** (`salary_estimator.py`) — fills missing `salary_avg`/
   `min`/`max` with MODELED PH pay (annual ₱) from role + seniority + skills +
   location, and sets a `salary_estimated` flag (1=modeled, 0=disclosed). Needed
   because free PH sources rarely publish pay. Estimates are labeled everywhere
   downstream — never present them as scraped facts.
3. **generate funnel** (`generate_funnel.py`) — fabricates `dim_applicant` and
   `fact_application` keyed to each cleaned posting's `job_id`.
4. **build model** (`build_model.py`) — assembles the star schema and writes every
   table to `answer_key/data/` as CSV **and** into `job_market.db`.
5. **build dashboard data** (`build_dashboard_data.py`) — aggregates the star
   schema into `answer_key/dashboard/data/dashboard.json` for the web front-end.

Star schema (joins on `job_id`): `dim_job` (also the job-market grain),
`dim_company`, `dim_skill`, `dim_date`, `dim_applicant`, the `bridge_job_skill`
many-to-many bridge, and the `fact_application` funnel fact.

The dashboard is scoped to data & analytics roles via `DASHBOARD_ROLES` in
`build_dashboard_data.py` (excludes generic "Other" / "Other Analyst" noise such
as Risk/Credit/Procurement analysts that broad scrapes pull in). Widen or narrow
that list to change dashboard coverage.

### Web dashboard (`answer_key/dashboard/`)

A dependency-free static site: `index.html` + `styles.css` + `app.js` (Chart.js
from CDN). The crucial design point is **client-side cross-filtering**:
`build_dashboard_data.py` ships *row-level, integer-encoded* data
(`postings` and `applications` arrays plus `dims` lookup lists) — **not**
pre-aggregated totals — so `app.js` re-aggregates in the browser on every filter
change. This is what enables global slicers, click-a-bar cross-filtering, and
drilldown. Postings rows are `[roleIx, workIx, monthIx, salary|null, companyIx,
[skillIx…]]`; application rows are `[roleIx, workIx, monthIx, genderIx, ageIx,
eduIx, stageIx, hired]` with job attributes denormalized so job filters apply to
the funnel/fairness views. Keep the column-index constants in `app.js`
(`P_ROLE`, `A_STAGE`, …) in sync with the row layout emitted by
`build_dashboard_data.py`. The company dimension is capped to the top ~60
employers (rest fold into index `-1`) to keep the payload small; salary/skill
filters intentionally don't constrain the applicant-grained funnel/fairness tabs.

### Raw dataset generator (`src/make_raw_dataset.py`)

Separate from the pipeline. Produces the `raw_dataset/` handoff: **intentionally
messy** raw CSVs (`raw_job_postings.csv`, `raw_applications.csv`) + a data
dictionary. Messiness is deliberate (salary as free text, mixed date formats,
inconsistent casing, blanks, duplicate rows, skills buried in the description) so
the data professional has real cleaning work — keep it messy. Company names are
fictional Filipino startup names (`COMPANIES`); applicant outcomes are merit-based
(fair by design).

### Answer key from raw (`src/build_answer_key.py`)

The canonical way to build `answer_key/` so it is the **exact cleaned version of
`raw_dataset/`**. It reads the two raw CSVs and does the data-pro cleaning:
dedupe; parse free-text `salary` → annual ₱ (×13, consistent with the estimator);
normalize work setup / gender / education; robust mixed-format date parsing;
`classify_role` + skill extraction from the description; map application `status`
→ funnel stage + `hired_flag`; estimate pay only where undisclosed. It then keys
applications to the cleaned integer `job_id` (via the preserved `raw_job_id`) and
calls `build_model` + `build_dashboard_data`. `pipeline.py` remains for building
an answer key from synthetic/jobspy/csv/adzuna sources instead.

## Conventions that matter

- **All paths come from `src/config.py`.** Never hardcode a data path; import
  `config.RAW / config.INTERIM / config.PROCESSED / config.DB_PATH`. Importing
  config also creates the data directories and loads `.env`.
- **Reproducibility.** Every random step seeds from `config.RANDOM_SEED`
  (synthetic postings use `random`, the funnel uses `numpy.default_rng` + Faker).
  Keep new randomness seeded from there so runs stay deterministic.
- **The funnel is synthetic on purpose, and fairness is a design property.** The
  hire decision in `generate_funnel.py` depends only on merit signals
  (`skills_match_score`, `interview_score`) plus noise — demographics are
  independent of `hired_flag`, yielding near-parity hire rates. Do not introduce
  demographic terms into the hiring logic; that parity is the point of the
  "hiring fairness" dashboard page and the project's data-ethics story.
- **Salary is annualized into `salary_avg`.** Real sources can mix hourly and
  yearly pay in `salary_min/max`; `clean_postings.py` prefers an annualized field
  (`salary_standardized` / `salary_yearly`) for `salary_avg`, annualizes by
  `interval` (JobSpy), and only falls back to the min/max mean. Treat `salary_avg`
  as the analysis-ready salary measure.
- **Modeled salaries must stay labeled.** `salary_estimated == 1` marks a modeled
  figure (PH sources rarely disclose pay). The dashboard shows currency
  (`config.CURRENCY`, ₱ for PH), a "% of salaries are modeled estimates" header
  note, and a Salary-tab callout. Never drop these disclosures or imply estimates
  are scraped. Tune assumptions in `PH_BASE_MONTHLY` / multipliers in
  `salary_estimator.py`.
- **Skills are matched against a curated taxonomy** in `skills.py`
  (`SKILL_TAXONOMY`): canonical name → (category, aliases). Add new skills there,
  not inline; aliases starting with `\b` are treated as raw regex (e.g. the
  single-letter `R`), everything else is auto-wrapped in word boundaries.

## Power BI

Consume `answer_key/data/` (CSV-folder import is the no-driver path on Windows).
Relationship and dashboard-page guidance lives in `powerbi/README.md`.
