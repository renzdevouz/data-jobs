"""Build the answer key as the EXACT cleaned version of raw_dataset/.

Reads the messy handoff files (`raw_dataset/raw_job_postings.csv`,
`raw_applications.csv`), performs the cleaning a data professional would do, and
produces the same star schema + dashboard the rest of the project expects — so
`answer_key/` is the cleaned/modeled version of the very rows in `raw_dataset/`.

Cleaning performed:
  postings    — dedupe, trim/case-normalize, parse free-text salary → annual ₱,
                normalize work setup, robust date parsing, classify role, extract
                skills from the description, estimate pay only where undisclosed.
  applications— dedupe, normalize gender/education, age→band, map status → funnel
                stage + hired flag, robust date parsing, key to the cleaned jobs.

    python -m src.build_answer_key
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import build_dashboard_data, build_model, config, salary_estimator
from .clean_postings import classify_role
from .fetch_postings import _PH_CITIES
from .generate_funnel import _age_band

RAW_DIR = config.ROOT / "raw_dataset"
_MONTHS_PER_YEAR = salary_estimator._MONTHS_PER_YEAR  # keep annualization consistent

# Region lookup so cleaned applicants get a region from their city.
_CITY_REGION = {city: region for city, region in _PH_CITIES}

# raw application status -> (funnel stage, hired flag)
_STATUS_MAP = {
    "hired": ("Hired", 1),
    "offered": ("Offer", 0),
    "interviewed": ("Interviewed", 0),
    "screened": ("Screened", 0),
    "applied": ("Applied", 0),
    "rejected": ("Applied", 0),  # rejected = entered pipeline but did not advance
}


# --- field-level cleaners ---------------------------------------------------
def parse_salary_text(s) -> tuple[float, float]:
    """'₱45,000 - ₱60,000 / month' / '₱55K-₱75K /mo' / 'Up to ₱80,000' -> (lo, hi) monthly."""
    if not isinstance(s, str) or not s.strip() or "negotiab" in s.lower():
        return (np.nan, np.nan)
    nums = []
    for m in re.finditer(r"(\d[\d,]*\.?\d*)\s*([kK])?", s):
        val = float(m.group(1).replace(",", ""))
        if m.group(2):
            val *= 1000
        nums.append(val)
    if not nums:
        return (np.nan, np.nan)
    return (nums[0], nums[0]) if len(nums) == 1 else (nums[0], nums[1])


def norm_work_setup(s) -> str:
    t = str(s).strip().lower()
    if "remote" in t or "wfh" in t:
        return "Remote"
    if "hybrid" in t:
        return "Hybrid"
    return "Onsite"


def norm_gender(s) -> str:
    t = str(s).strip().lower()
    if t in ("female", "f"):
        return "Female"
    if t in ("male", "m"):
        return "Male"
    return "Non-binary"


def norm_education(s) -> str:
    t = str(s).strip().lower()
    if t.startswith("master") or t in ("ms", "m.s."):
        return "Master's"
    if t.startswith("bachelor") or t in ("bs", "b.s."):
        return "Bachelor's"
    if "associate" in t or "vocational" in t:
        return "Associate"
    if "high school" in t or "senior high" in t or t == "hs graduate":
        return "High School"
    return "Bachelor's"


def _dates(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", format="mixed")


# --- table cleaners ---------------------------------------------------------
def clean_postings(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.drop_duplicates().copy()
    df["title"] = df["job_title"].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    df["company"] = df["company"].astype("string").str.strip().replace("", pd.NA).fillna("Unknown")
    loc = df["location"].astype("string").fillna("")
    df["city"] = loc.str.split(",").str[0].str.strip().replace("", pd.NA)
    df["region"] = loc.str.split(",").str[-1].str.strip().replace("", pd.NA)
    df["remote_type"] = df["work_setup"].map(norm_work_setup)
    df["contract_type"] = df["employment_type"].astype("string").str.strip().str.lower()
    df["role_category"] = df["title"].map(classify_role)
    df["posted_date"] = _dates(df["posted_date"])
    df["description"] = df["job_description"].astype("string").fillna("")

    sal = df["salary"].map(parse_salary_text)
    df["salary_min"] = [lo * _MONTHS_PER_YEAR if pd.notna(lo) else np.nan for lo, _ in sal]
    df["salary_max"] = [hi * _MONTHS_PER_YEAR if pd.notna(hi) else np.nan for _, hi in sal]
    df["salary_avg"] = df[["salary_min", "salary_max"]].mean(axis=1)

    df = df.dropna(subset=["title"]).reset_index(drop=True)
    df["raw_job_id"] = df["job_id"]
    df["job_id"] = np.arange(1, len(df) + 1)
    df["source"] = "raw_dataset"

    # Estimate pay only where the posting disclosed none (blank / "Negotiable").
    df = salary_estimator.estimate(df)
    return df


def clean_applications(raw: pd.DataFrame, jobid_map: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.drop_duplicates().copy()
    df = df[df["job_id"].isin(jobid_map)].reset_index(drop=True)  # drop orphans

    df["clean_job_id"] = df["job_id"].map(jobid_map)
    df["gender"] = df["gender"].map(norm_gender)
    df["education"] = df["education"].map(norm_education)
    df["age"] = pd.to_numeric(df["age"], errors="coerce")
    df["age_band"] = df["age"].map(lambda a: _age_band(int(a)) if pd.notna(a) else "Unknown")
    df["experience_years"] = pd.to_numeric(df["years_experience"], errors="coerce")
    df["interview_score"] = pd.to_numeric(df["interview_score"], errors="coerce")
    df["applied_date"] = _dates(df["date_applied"]).dt.date
    df["region"] = df["city"].map(lambda c: _CITY_REGION.get(c, "Unknown"))

    stage_hired = df["status"].astype("string").str.strip().str.lower().map(_STATUS_MAP)
    df["furthest_stage"] = [sh[0] if isinstance(sh, tuple) else "Applied" for sh in stage_hired]
    df["hired_flag"] = [sh[1] if isinstance(sh, tuple) else 0 for sh in stage_hired]

    df = df.reset_index(drop=True)
    df["applicant_id"] = np.arange(1, len(df) + 1)

    dim_applicant = df[[
        "applicant_id", "applicant_name", "gender", "age", "age_band",
        "education", "experience_years", "region",
    ]].rename(columns={"applicant_name": "full_name"})
    dim_applicant["expected_salary"] = np.nan

    fact_application = pd.DataFrame({
        "application_id": df["applicant_id"],
        "job_id": df["clean_job_id"],
        "applicant_id": df["applicant_id"],
        "applied_date": df["applied_date"],
        "skills_match_score": np.nan,
        "interview_score": df["interview_score"],
        "furthest_stage": df["furthest_stage"],
        "hired_flag": df["hired_flag"],
    })
    return dim_applicant, fact_application


def main() -> None:
    postings_raw = pd.read_csv(RAW_DIR / "raw_job_postings.csv")
    applications_raw = pd.read_csv(RAW_DIR / "raw_applications.csv")
    print(f"read raw: {len(postings_raw)} postings, {len(applications_raw)} applications")

    jobs = clean_postings(postings_raw)
    jobid_map = dict(zip(jobs["raw_job_id"], jobs["job_id"]))
    print(f"  cleaned -> {len(jobs)} unique postings "
          f"({int(jobs['salary_estimated'].sum())} had undisclosed pay -> estimated)")

    dim_applicant, fact_application = clean_applications(applications_raw, jobid_map)
    print(f"  cleaned -> {len(dim_applicant)} applications, "
          f"{int(fact_application['hired_flag'].sum())} hires")

    build_model.build(jobs, dim_applicant, fact_application)
    build_dashboard_data.main()
    print("Done. answer_key/ is now the cleaned version of raw_dataset/.")


if __name__ == "__main__":
    main()
