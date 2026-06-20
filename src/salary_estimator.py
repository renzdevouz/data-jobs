"""Estimate Philippine salaries for postings that don't disclose pay.

Free PH job sources almost never publish salary, so rather than leave pay blank
we MODEL it from signals in the posting: role, seniority (from the title),
in-demand skills (from the description), and location (NCR premium). Estimates
are produced in annual PHP and **flagged** (`salary_estimated = 1`) so the
dashboard can label them honestly — they are modeled figures, not scraped facts.

Base rates are mid-level monthly PHP ballparks for the PH market (2026); tune
`PH_BASE_MONTHLY` if you have better benchmarks.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .skills import extract_skills

# Mid-level monthly base pay (PHP) by role category.
PH_BASE_MONTHLY = {
    "Data Analyst": 45_000,
    "Business Intelligence Analyst": 60_000,
    "Analytics Engineer": 80_000,
    "Data Engineer": 85_000,
    "Data Scientist": 90_000,
    "AI/ML Engineer": 110_000,
    "Product Analyst": 55_000,
    "Other Analyst": 38_000,
    "Other": 40_000,
}
_DEFAULT_BASE = 42_000

# Seniority multipliers, checked against the title (longest/strongest first).
_SENIORITY = [
    (r"\b(intern|ojt|trainee|apprentice)\b", 0.45),
    (r"\b(head|chief|director|vp|vice president)\b", 2.3),
    (r"\b(manager|lead|principal|staff)\b", 1.8),
    (r"\b(senior|sr\.?|iii|iv)\b", 1.5),
    (r"\b(jr\.?|junior|entry|associate|graduate|i\b)\b", 0.72),
]

# Skills that tend to lift pay; each present one adds a premium (capped).
_PREMIUM_SKILLS = {
    "Spark", "Airflow", "dbt", "Kafka", "Snowflake", "Databricks", "Azure",
    "AWS", "GCP", "Machine Learning", "Deep Learning", "NLP", "Generative AI",
    "Prompt Engineering", "PyTorch", "TensorFlow",
}
# Metro-Manila / NCR business districts carry a pay premium.
_NCR = {
    "metro manila", "makati", "taguig", "bgc", "bonifacio", "manila",
    "quezon city", "pasig", "mandaluyong", "ortigas", "muntinlupa", "alabang",
}

_MONTHS_PER_YEAR = 13  # PH norm includes 13th-month pay


def _seniority_mult(title: str) -> float:
    t = (title or "").lower()
    for pat, mult in _SENIORITY:
        if re.search(pat, t):
            return mult
    return 1.0


def _location_premium(city: str | None, region: str | None) -> float:
    blob = f"{city or ''} {region or ''}".lower()
    return 0.12 if any(loc in blob for loc in _NCR) else 0.0


def _estimate_row(role: str, title: str, description: str, city, region) -> float:
    base = PH_BASE_MONTHLY.get(role, _DEFAULT_BASE)
    n_premium = sum(1 for s in extract_skills(description) if s in _PREMIUM_SKILLS)
    skill_premium = min(0.30, 0.04 * n_premium)
    monthly = base * _seniority_mult(title) * (1 + skill_premium) * (1 + _location_premium(city, region))
    annual = monthly * _MONTHS_PER_YEAR
    return float(round(annual, -3))  # nearest 1,000


def estimate(jobs: pd.DataFrame) -> pd.DataFrame:
    """Fill missing salary_avg/min/max with modeled PH estimates; add a flag."""
    df = jobs.copy()
    missing = df["salary_avg"].isna()
    df["salary_estimated"] = missing.astype(int)

    if missing.any():
        est = df.loc[missing].apply(
            lambda r: _estimate_row(r["role_category"], r["title"], r.get("description", ""), r.get("city"), r.get("region")),
            axis=1,
        )
        df.loc[missing, "salary_avg"] = est
        df.loc[missing, "salary_min"] = (est * 0.85).round(-3)
        df.loc[missing, "salary_max"] = (est * 1.15).round(-3)
    return df
