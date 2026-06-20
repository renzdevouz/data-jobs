"""Assemble the star schema and persist it to CSV + SQLite for Power BI.

Tables written to answer_key/data/:
  dim_job, dim_company, dim_skill, dim_date, dim_applicant   (dimensions)
  bridge_job_skill                                           (job <-> skill M:N)
  fact_application                                           (synthetic funnel)

dim_job doubles as the grain for job-market analysis (one row per posting);
fact_application is the recruitment-funnel fact. They join on job_id.
"""
from __future__ import annotations

import sqlite3

import pandas as pd

from . import config
from .skills import SKILL_CATEGORY, extract_skills


def _build_skill_tables(jobs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    bridge_rows = []
    for job in jobs.itertuples(index=False):
        for skill in extract_skills(job.description):
            bridge_rows.append({"job_id": job.job_id, "skill_name": skill})
    bridge = pd.DataFrame(bridge_rows)

    present = sorted(bridge["skill_name"].unique()) if not bridge.empty else []
    dim_skill = pd.DataFrame(
        {
            "skill_id": range(1, len(present) + 1),
            "skill_name": present,
            "skill_category": [SKILL_CATEGORY.get(s, "Other") for s in present],
        }
    )
    if not bridge.empty:
        bridge = bridge.merge(dim_skill[["skill_id", "skill_name"]], on="skill_name")
        bridge = bridge[["job_id", "skill_id", "skill_name"]].drop_duplicates()
    return dim_skill, bridge


def _build_dim_company(jobs: pd.DataFrame) -> pd.DataFrame:
    companies = sorted(jobs["company"].fillna("Unknown").unique())
    return pd.DataFrame({"company_id": range(1, len(companies) + 1), "company_name": companies})


def _build_dim_date(*date_series: pd.Series) -> pd.DataFrame:
    all_dates = pd.concat([pd.to_datetime(s, errors="coerce") for s in date_series]).dropna()
    if all_dates.empty:
        return pd.DataFrame(columns=["date_key", "date", "year", "quarter", "month", "month_name", "day"])
    rng = pd.date_range(all_dates.min().normalize(), all_dates.max().normalize(), freq="D")
    return pd.DataFrame(
        {
            "date_key": rng.strftime("%Y%m%d").astype(int),
            "date": rng,
            "year": rng.year,
            "quarter": rng.quarter,
            "month": rng.month,
            "month_name": rng.strftime("%b"),
            "day": rng.day,
        }
    )


def build(jobs: pd.DataFrame, dim_applicant: pd.DataFrame, fact_application: pd.DataFrame) -> dict[str, pd.DataFrame]:
    dim_skill, bridge_job_skill = _build_skill_tables(jobs)
    dim_company = _build_dim_company(jobs)

    dim_job = jobs.merge(
        dim_company.rename(columns={"company_name": "company"}), on="company", how="left"
    ).drop(columns=["description"])  # description not needed in the model

    dim_date = _build_dim_date(jobs["posted_date"], fact_application["applied_date"])

    tables = {
        "dim_job": dim_job,
        "dim_company": dim_company,
        "dim_skill": dim_skill,
        "dim_date": dim_date,
        "dim_applicant": dim_applicant,
        "bridge_job_skill": bridge_job_skill,
        "fact_application": fact_application,
    }
    _persist(tables)
    return tables


def _persist(tables: dict[str, pd.DataFrame]) -> None:
    with sqlite3.connect(config.DB_PATH) as conn:
        for name, df in tables.items():
            df.to_csv(config.PROCESSED / f"{name}.csv", index=False)
            df.to_sql(name, conn, if_exists="replace", index=False)
    print(f"  wrote {len(tables)} tables -> {config.PROCESSED.relative_to(config.ROOT)}/ (CSV + {config.DB_PATH.name})")
