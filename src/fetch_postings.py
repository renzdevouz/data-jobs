"""Acquire raw job postings.

Four sources, selected by ``--source``:
  * ``synthetic`` – generate realistic placeholder postings so the pipeline
                    always runs end-to-end with zero external setup
  * ``jobspy``    – scrape live postings (default: Philippines) via JobSpy
  * ``csv``       – read a Kaggle (or any) CSV you point --csv-path at
  * ``adzuna``    – pull real postings from the free Adzuna API (needs .env keys)

All return a DataFrame in the same *raw* shape; normalization happens in
``clean_postings.py``. ``adzuna`` automatically degrades to ``synthetic`` when no
credentials are configured.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timedelta

import pandas as pd
import requests

from . import config
from .skills import SKILL_TAXONOMY

ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"


# --- Adzuna -----------------------------------------------------------------
def fetch_adzuna() -> pd.DataFrame:
    rows: list[dict] = []
    for query in config.ADZUNA_QUERIES:
        for page in range(1, config.ADZUNA_PAGES + 1):
            resp = requests.get(
                ADZUNA_URL.format(country=config.ADZUNA_COUNTRY, page=page),
                params={
                    "app_id": config.ADZUNA_APP_ID,
                    "app_key": config.ADZUNA_APP_KEY,
                    "results_per_page": 50,
                    "what": query,
                    "content-type": "application/json",
                },
                timeout=30,
            )
            resp.raise_for_status()
            for r in resp.json().get("results", []):
                loc = r.get("location", {}) or {}
                areas = loc.get("area", []) or []
                rows.append(
                    {
                        "source_id": r.get("id"),
                        "title": r.get("title"),
                        "company": (r.get("company", {}) or {}).get("display_name"),
                        "location": loc.get("display_name"),
                        "region": areas[1] if len(areas) > 1 else (areas[0] if areas else None),
                        "salary_min": r.get("salary_min"),
                        "salary_max": r.get("salary_max"),
                        "contract_type": r.get("contract_time") or r.get("contract_type"),
                        "category": (r.get("category", {}) or {}).get("label"),
                        "posted_date": r.get("created"),
                        "description": r.get("description"),
                        "query": query,
                    }
                )
    df = pd.DataFrame(rows).drop_duplicates(subset="source_id")
    return df


# --- JobSpy (live scrape of Indeed/LinkedIn/Glassdoor, no signup) ------------
def fetch_jobspy() -> pd.DataFrame:
    """Scrape current postings across JOBSPY_LOCATIONS x JOBSPY_QUERIES.

    Imported lazily so the rest of the pipeline works without jobspy installed.
    Each (location, query) is scraped independently and failures are tolerated,
    so a single blocked request doesn't abort the whole run. A short pause
    between calls reduces the chance of rate-limiting.
    """
    try:
        from jobspy import scrape_jobs
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "source='jobspy' needs the scraper: pip install python-jobspy"
        ) from e

    frames: list[pd.DataFrame] = []
    for location in config.JOBSPY_LOCATIONS:
        for query in config.JOBSPY_QUERIES:
            try:
                df = scrape_jobs(
                    site_name=config.JOBSPY_SITES,
                    search_term=query,
                    location=location,
                    results_wanted=config.JOBSPY_RESULTS,
                    country_indeed=config.JOBSPY_COUNTRY,
                    description_format="markdown",
                    linkedin_fetch_description=config.JOBSPY_LINKEDIN_DESC,
                    verbose=0,
                )
                if df is not None and len(df):
                    df["query"] = query
                    df["search_location"] = location
                    frames.append(df)
                    print(f"    {location} / {query}: {len(df)} postings")
            except Exception as exc:  # network/blocking/parse — keep going
                print(f"    ! {location} / {query}: scrape failed ({type(exc).__name__}: {exc})")
            time.sleep(2)  # be polite between requests

    if not frames:
        raise RuntimeError(
            "JobSpy returned no postings (sites may be rate-limiting). "
            "Retry later, reduce JOBSPY_RESULTS/JOBSPY_SITES, or use --source csv."
        )
    out = pd.concat(frames, ignore_index=True)
    # De-duplicate the same listing pulled under multiple locations/queries.
    if "job_url" in out.columns:
        out = out.drop_duplicates(subset="job_url")
    out = out.drop_duplicates(subset=["title", "company", "location"])
    return out.reset_index(drop=True)


# --- CSV (Kaggle / manual) --------------------------------------------------
def fetch_csv(path) -> pd.DataFrame:
    return pd.read_csv(path)


# --- Synthetic fallback -----------------------------------------------------
_ROLE_SALARY = {
    "Data Analyst": (45000, 90000),
    "Business Intelligence Analyst": (60000, 120000),
    "Data Engineer": (80000, 170000),
    "Analytics Engineer": (90000, 160000),
    "Data Scientist": (90000, 180000),
    "AI/ML Engineer": (100000, 200000),
    "Product Analyst": (55000, 110000),
}
_ROLE_SKILLS = {
    "Data Analyst": ["SQL", "Excel", "Power BI", "Python", "Tableau", "Statistics"],
    "Business Intelligence Analyst": ["Power BI", "SQL", "DAX", "Power Query", "Tableau", "Data Modeling"],
    "Data Engineer": ["Python", "SQL", "Spark", "Airflow", "Azure", "Snowflake", "ETL"],
    "Analytics Engineer": ["dbt", "SQL", "Snowflake", "Python", "Data Modeling", "Git"],
    "Data Scientist": ["Python", "Machine Learning", "Statistics", "SQL", "Pandas", "Deep Learning"],
    "AI/ML Engineer": ["Python", "PyTorch", "TensorFlow", "Machine Learning", "NLP", "Generative AI"],
    "Product Analyst": ["SQL", "Python", "Tableau", "Statistics", "Excel"],
}
_PH_CITIES = [
    ("Makati", "Metro Manila"), ("Taguig", "Metro Manila"), ("Quezon City", "Metro Manila"),
    ("Pasig", "Metro Manila"), ("Cebu City", "Central Visayas"), ("Davao City", "Davao Region"),
    ("Mandaluyong", "Metro Manila"), ("Iloilo City", "Western Visayas"),
]
_COMPANIES = [
    "Northwind Analytics", "Pioneer Fintech", "Mabuhay Digital", "Sierra Data Labs",
    "Apex BPO", "Lumina Bank", "Globe Insights", "Maya Tech", "Aboitiz Data", "Union Analytics",
]
_REMOTE = ["Remote", "Hybrid", "Onsite"]


_SENIORITY = ["", "Junior ", "Senior ", "Lead "]
# Postings are dated evenly across H1 2026 (Jan 1 = day 0 .. Jun 30 = day 180).
_H1_START = datetime(2026, 1, 1)
_H1_DAYS = 180


def fetch_synthetic(n: int = 600) -> pd.DataFrame:
    """Generate realistic PH data-role postings spread evenly across Jan–Jun 2026.

    Salary is intentionally left blank so the PH estimator fills it in annual ₱
    (keeps pay consistent with real-data runs and clearly labeled as modeled).
    """
    rng = random.Random(config.RANDOM_SEED)
    rows = []
    for i in range(n):
        role = rng.choice(list(_ROLE_SALARY))
        seniority = rng.choices(_SENIORITY, weights=[0.45, 0.2, 0.25, 0.1])[0]
        city, region = rng.choice(_PH_CITIES)
        remote = rng.choices(_REMOTE, weights=[0.3, 0.45, 0.25])[0]
        # Build a description seeded with this role's skills (plus a little noise).
        skills = rng.sample(_ROLE_SKILLS[role], k=rng.randint(3, len(_ROLE_SKILLS[role])))
        if rng.random() < 0.25:
            skills.append(rng.choice(list(SKILL_TAXONOMY)))
        desc = (
            f"We are hiring a {seniority}{role} ({remote}). You will work with "
            + ", ".join(skills)
            + ". Strong analytical and communication skills required."
        )
        # Even spread across the half-year, with light jitter so dates aren't a perfect ramp.
        day = min(_H1_DAYS, int(i * (_H1_DAYS + 1) / max(n, 1)) + rng.randint(0, 3))
        rows.append(
            {
                "source_id": f"syn-{i:05d}",
                "title": f"{seniority}{role}" + (f" ({remote})" if rng.random() < 0.3 else ""),
                "company": rng.choice(_COMPANIES),
                "location": f"{city}, {region}",
                "region": region,
                "contract_type": rng.choices(["permanent", "contract"], weights=[0.8, 0.2])[0],
                "category": role,
                "posted_date": (_H1_START + timedelta(days=day)).strftime("%Y-%m-%d"),
                "description": desc,
                "query": role,
            }
        )
    return pd.DataFrame(rows)


def fetch(source: str = "adzuna", csv_path=None, n_synthetic: int = 600) -> pd.DataFrame:
    """Dispatch to the requested source, persisting the raw pull to answer_key/data/."""
    if source == "adzuna":
        if not config.ADZUNA_CONFIGURED:
            print("  ! Adzuna credentials not set in .env -> falling back to synthetic postings.")
            df = fetch_synthetic(n_synthetic)
        else:
            df = fetch_adzuna()
    elif source == "jobspy":
        df = fetch_jobspy()
    elif source == "csv":
        if not csv_path:
            raise ValueError("source='csv' requires --csv-path pointing at a CSV file")
        df = fetch_csv(csv_path)
    elif source == "synthetic":
        df = fetch_synthetic(n_synthetic)
    else:
        raise ValueError(f"unknown source: {source!r}")

    out = config.RAW / f"postings_raw_{source}.csv"
    df.to_csv(out, index=False)
    print(f"  fetched {len(df)} postings via '{source}' -> {out.relative_to(config.ROOT)}")
    return df
