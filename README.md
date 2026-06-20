# Jabee — Job Market & Talent Intelligence (PH)

A synthetic **Philippine data/analytics job-market dataset** plus the tooling to
analyze it. The project is organized as a take-home-style exercise with **two
deliverables**:

```
raw_dataset/   →  hand this to a data professional (raw, messy CSVs only)
answer_key/    →  the reference solution (cleaned data + interactive dashboard)
```

A data professional cleans → processes → models the `raw_dataset/`, then builds a
Power BI dashboard. `answer_key/` is one good end-state to compare against.

> **All data is synthetic.** PH data/analytics market, **Jan–Jun 2026**. Company
> names are fictional Filipino startup-style names (e.g. "Kislap Labs", "Hiraya
> Techworks"). Salaries are **modeled estimates** in ₱. The recruitment funnel is a
> fabricated but **fair-by-design** hiring process (outcomes independent of
> demographics). Nothing here is scraped PII.

## raw_dataset/ — for the data professional

| File | Rows | Notes |
|---|---|---|
| `raw_job_postings.csv` | ~100 | messy: salary as free text, mixed date formats, skills in the description, inconsistent casing, blanks, duplicate rows |
| `raw_applications.csv` | ~2.6k | applicant demographics + interview score + outcome status; joins on `job_id` |
| `DATA_DICTIONARY.md` | — | column descriptions + suggested dashboard deliverables |

Regenerate it:

```bash
pip install -r requirements.txt
python -m src.make_raw_dataset --postings 100      # -> raw_dataset/
```

## answer_key/ — the reference solution

This is the **exact cleaned version of `raw_dataset/`** — it reads the raw CSVs and
performs the cleaning (dedupe, parse free-text salary → annual ₱, normalize
work-setup/gender/education, robust date parsing, extract skills, map application
status → funnel stage), then models the star schema and dashboard:

```bash
python -m src.build_answer_key
```

This writes:
- **`answer_key/data/`** — the cleaned, modeled **star schema** (CSV + `job_market.db`):
  `dim_job`, `dim_company`, `dim_skill`, `dim_date`, `dim_applicant`,
  `bridge_job_skill`, `fact_application`.
- **`answer_key/dashboard/`** — an interactive web dashboard (the Power BI equivalent).

> Order: run `make_raw_dataset` first (creates the raw files), then
> `build_answer_key` (cleans them). To build an answer key from a *different*
> source instead (synthetic / live scrape / your own CSV), use
> `python -m src.pipeline --source …`.

### View the dashboard

Browsers block `fetch()` on `file://`, so serve it over HTTP:

```bash
python -m http.server 8000 --directory answer_key/dashboard
# then open http://localhost:8000
```

Fully interactive: global slicers (role / work / date / salaried) and **click any
bar to cross-filter and drill down** every chart, with filter chips and "Clear all".

### Deploy it (free)

The `answer_key/dashboard/` folder is a self-contained static site — deploy it to
GitHub Pages, Netlify, Vercel, or Cloudflare Pages (publish directory =
`answer_key/dashboard`, no build step). Regenerate
`answer_key/dashboard/data/dashboard.json` and redeploy when data changes.

> Prefer Power BI? Point it at `answer_key/data/` — see `powerbi/README.md`.

## Other data sources (optional)

The pipeline can build the answer key from real data instead of synthetic:

```bash
python -m src.pipeline --source jobspy                       # live PH scrape (Indeed/LinkedIn)
python -m src.pipeline --source csv --csv-path path/to/jobs.csv   # any Kaggle/CSV export
python -m src.pipeline --source adzuna                        # Adzuna API (needs .env keys)
```

Notes: `jobspy` needs internet and is rate-limit-prone; PH listings rarely publish
salary, so the salary estimator fills pay in ₱ (flagged as modeled). The cleaner
auto-maps common CSV column names. See `.env.example` for source settings.

## Project layout

| Path | Purpose |
|---|---|
| `src/make_raw_dataset.py` | generate the messy `raw_dataset/` handoff |
| `src/pipeline.py` | orchestrate the answer-key ETL |
| `src/fetch_postings.py` | postings sources (synthetic / jobspy / csv / adzuna) |
| `src/clean_postings.py` | normalize to one schema, classify role, detect remote |
| `src/salary_estimator.py` | model PH salaries (₱) where missing |
| `src/skills.py` | skill taxonomy + extraction from descriptions |
| `src/generate_funnel.py` | synthetic applicant + application generator |
| `src/build_model.py` | assemble star schema (CSV + SQLite) |
| `src/build_dashboard_data.py` | aggregate to the dashboard's row-level JSON |
| `raw_dataset/` | **deliverable 1** — raw CSVs for the data pro |
| `answer_key/` | **deliverable 2** — reference solution (data + dashboard) |
| `powerbi/` | Power BI connect + dashboard-page guidance |
