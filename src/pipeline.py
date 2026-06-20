"""End-to-end ETL: fetch -> clean -> generate funnel -> build star schema.

Run from the project root:
    python -m src.pipeline                                   # synthetic, no signup/network
    python -m src.pipeline --source csv --csv-path path/to/kaggle_jobs.csv   # real Kaggle data
    python -m src.pipeline --source adzuna                    # real API data (optional, needs .env)
"""
from __future__ import annotations

import argparse

from . import (
    build_dashboard_data,
    build_model,
    clean_postings,
    fetch_postings,
    generate_funnel,
    salary_estimator,
)


def run(source: str, csv_path: str | None, n_synthetic: int, funnel_sample: int | None) -> None:
    print("1/6  Fetching postings…")
    raw = fetch_postings.fetch(source=source, csv_path=csv_path, n_synthetic=n_synthetic)

    print("2/6  Cleaning postings…")
    jobs = clean_postings.clean(raw, source=source)
    print(f"  {len(jobs)} clean postings across {jobs['role_category'].nunique()} role categories")

    print("3/6  Estimating salaries where missing…")
    jobs = salary_estimator.estimate(jobs)
    jobs.to_csv(fetch_postings.config.INTERIM / "postings_clean.csv", index=False)
    print(f"  estimated pay for {int(jobs['salary_estimated'].sum())} of {len(jobs)} postings")

    print("4/6  Generating synthetic recruitment funnel…")
    dim_applicant, fact_application = generate_funnel.generate(jobs, sample=funnel_sample)
    print(f"  {len(dim_applicant)} applicants, {int(fact_application['hired_flag'].sum())} hires")

    print("5/6  Building star schema…")
    build_model.build(jobs, dim_applicant, fact_application)

    print("6/6  Building web dashboard data…")
    build_dashboard_data.main()
    print("Done. Serve answer_key/dashboard (python -m http.server --directory answer_key/dashboard).")


def main() -> None:
    p = argparse.ArgumentParser(description="Jabee job-market ETL pipeline")
    p.add_argument("--source", choices=["synthetic", "jobspy", "csv", "adzuna"], default="synthetic")
    p.add_argument("--csv-path", default=None, help="CSV path when --source csv")
    p.add_argument("--n-synthetic", type=int, default=600, help="postings to fabricate for synthetic source")
    p.add_argument(
        "--funnel-sample",
        type=int,
        default=2000,
        help="cap postings that get a synthetic funnel (0 = all). All postings stay in dim_job.",
    )
    args = p.parse_args()
    run(args.source, args.csv_path, args.n_synthetic, args.funnel_sample or None)


if __name__ == "__main__":
    main()
