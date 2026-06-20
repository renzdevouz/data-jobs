"""Normalize raw postings (any source) into one clean schema.

Output columns:
  job_id, title, role_category, company, city, region, remote_type,
  contract_type, salary_min, salary_max, salary_avg, posted_date, description, source
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

# Annualization factors for pay quoted at sub-yearly cadences (JobSpy `interval`).
_INTERVAL_MULT = {"yearly": 1, "monthly": 12, "weekly": 52, "daily": 260, "hourly": 2080}

# Map a free-text title to a coarse role category for cross-source comparison.
_ROLE_RULES = [
    ("AI/ML Engineer", r"\b(ml|machine learning|ai)\s*engineer\b|\bmlops\b"),
    ("Data Scientist", r"\bdata scientist\b|\bdata science\b"),
    ("Analytics Engineer", r"\banalytics engineer\b"),
    ("Data Engineer", r"\bdata engineer\b|\bdata engineering\b"),
    ("Business Intelligence Analyst", r"\b(bi|business intelligence)\b"),
    ("Product Analyst", r"\bproduct analyst\b"),
    ("Data Analyst", r"\bdata analyst\b|\bdata analytics\b"),
]


def classify_role(title: str | None) -> str:
    t = (title or "").lower()
    for label, pat in _ROLE_RULES:
        if re.search(pat, t):
            return label
    if "analyst" in t:
        return "Other Analyst"
    return "Other"


def detect_remote(title: str | None, description: str | None) -> str:
    text = f"{title or ''} {description or ''}".lower()
    if re.search(r"\b(fully remote|remote|work from home|wfh)\b", text):
        return "Remote"
    if "hybrid" in text:
        return "Hybrid"
    return "Onsite"


def _first_present(df: pd.DataFrame, *candidates: str) -> pd.Series:
    """Return the first column that exists among candidates, else an empty series."""
    for c in candidates:
        if c in df.columns:
            return df[c]
    return pd.Series([None] * len(df), index=df.index)


def clean(df: pd.DataFrame, source: str) -> pd.DataFrame:
    title = _first_present(df, "title", "job_title", "position").astype("string")
    company = _first_present(df, "company", "company_name", "employer").astype("string")
    location = _first_present(df, "location", "job_location", "city").astype("string")
    region = _first_present(df, "region", "state", "province").astype("string")
    description = _first_present(df, "description", "job_description", "summary").astype("string")
    contract = _first_present(df, "contract_type", "employment_type", "job_type").astype("string")
    posted = _first_present(df, "posted_date", "created", "date_time", "date_posted", "date", "posting_date", "posted_at")

    salary_min = pd.to_numeric(_first_present(df, "salary_min", "min_salary", "min_amount"), errors="coerce")
    salary_max = pd.to_numeric(_first_present(df, "salary_max", "max_salary", "max_amount"), errors="coerce")
    # JobSpy/Indeed report pay at different cadences; annualize via the interval column.
    if "interval" in df.columns:
        mult = df["interval"].map(_INTERVAL_MULT).fillna(1)
        salary_min = salary_min * mult.values
        salary_max = salary_max * mult.values
    # Some sources mix hourly/yearly pay in min/max; prefer an annualized field for the headline metric.
    salary_std = pd.to_numeric(
        _first_present(df, "salary_standardized", "salary_yearly"), errors="coerce"
    )

    out = pd.DataFrame(
        {
            "title": title.str.strip(),
            "company": company.str.strip().replace("", pd.NA).fillna("Unknown"),
            "location": location.str.strip(),
            "region": region.str.strip(),
            "description": description.fillna(""),
            "contract_type": contract.str.lower().str.strip().replace("", pd.NA).fillna("unspecified"),
            "salary_min": salary_min,
            "salary_max": salary_max,
        }
    )

    # City = first token of "City, Region" when a dedicated city field is absent.
    out["city"] = out["location"].fillna("").str.split(",").str[0].str.strip().replace("", pd.NA)
    out["region"] = out["region"].where(out["region"].notna(), out["location"].fillna("").str.split(",").str[-1].str.strip())

    out["role_category"] = out["title"].map(classify_role)
    out["remote_type"] = [detect_remote(t, d) for t, d in zip(out["title"], out["description"])]
    # Prefer an explicit work-from-home / remote flag when the source provides one.
    for flag_col in ("work_from_home", "is_remote"):
        if flag_col in df.columns:
            wfh = df[flag_col].astype("string").str.lower().isin(["true", "1", "yes"])
            out.loc[wfh.values & (out["remote_type"] == "Onsite"), "remote_type"] = "Remote"
    out["salary_avg"] = salary_std.where(salary_std.notna(), out[["salary_min", "salary_max"]].mean(axis=1))
    out["posted_date"] = pd.to_datetime(posted, errors="coerce", utc=True).dt.tz_localize(None)
    out["source"] = source

    # Stable job_id and basic hygiene.
    out = out.dropna(subset=["title"]).reset_index(drop=True)
    out.insert(0, "job_id", np.arange(1, len(out) + 1))
    return out[
        [
            "job_id", "title", "role_category", "company", "city", "region",
            "remote_type", "contract_type", "salary_min", "salary_max",
            "salary_avg", "posted_date", "description", "source",
        ]
    ]
