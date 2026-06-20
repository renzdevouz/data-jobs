# Answer key — reference solution

This folder is the **reference solution** for the raw dataset in `../raw_dataset/`.
It shows one good end-state after a data professional cleans → processes → models
the raw data and builds a dashboard. Use it to sanity-check or compare work; it is
**not** given to the data professional.

## Contents

- **`data/`** — the cleaned & modeled **star schema** (what "process the raw data"
  should produce), as CSV plus a SQLite copy (`job_market.db`):
  - `dim_job`, `dim_company`, `dim_skill`, `dim_date`, `dim_applicant`
  - `bridge_job_skill` (postings ↔ skills, many-to-many)
  - `fact_application` (recruitment funnel fact)
  - `postings_raw_synthetic.csv`, `postings_clean.csv` — intermediate steps
- **`dashboard/`** — an interactive web dashboard (the Power BI equivalent). Serve
  it locally:
  ```bash
  python -m http.server 8000 --directory answer_key/dashboard
  # open http://localhost:8000
  ```

## How it was produced

From the project root: `python -m src.pipeline --source synthetic --n-synthetic 100`
(fetch → clean → estimate salary → synthetic funnel → star schema → dashboard).
See the top-level `CLAUDE.md` for architecture.

> Note: the dataset is synthetic (PH data/analytics market, Jan–Jun 2026); salaries
> are modeled estimates (₱) and the recruitment funnel is fabricated but fair by
> design (outcomes independent of demographics).
