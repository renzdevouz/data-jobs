"""Central configuration: paths and runtime settings.

All other modules import paths from here so the project has a single source of
truth for where data lives. Reads optional secrets from a ``.env`` file at the
project root (see ``.env.example``).
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional at import time
    load_dotenv = None

# --- Paths ------------------------------------------------------------------
# Two top-level deliverables:
#   raw_dataset/  -> the messy raw CSVs handed to the data professional
#   answer_key/   -> the reference solution (cleaned data + dashboard)
# The pipeline's working/processed CSVs (flat) live in answer_key/data/.
ROOT = Path(__file__).resolve().parent.parent
ANSWER_DIR = ROOT / "answer_key"
DASHBOARD_DIR = ANSWER_DIR / "dashboard"
DATA = ANSWER_DIR / "data"
RAW = INTERIM = PROCESSED = DATA

DB_PATH = DATA / "job_market.db"

DATA.mkdir(parents=True, exist_ok=True)

# --- Environment / secrets --------------------------------------------------
if load_dotenv is not None:
    load_dotenv(ROOT / ".env")

ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "").strip()
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "").strip()
ADZUNA_COUNTRY = os.getenv("ADZUNA_COUNTRY", "ph").strip().lower()
ADZUNA_QUERIES = [
    q.strip()
    for q in os.getenv(
        "ADZUNA_QUERIES",
        "data analyst,business intelligence,data engineer,analytics engineer,data scientist",
    ).split(",")
    if q.strip()
]
ADZUNA_PAGES = int(os.getenv("ADZUNA_PAGES", "3"))

ADZUNA_CONFIGURED = bool(ADZUNA_APP_ID and ADZUNA_APP_KEY)

# --- JobSpy (live scraping, no signup) --------------------------------------
JOBSPY_QUERIES = [
    q.strip()
    for q in os.getenv(
        "JOBSPY_QUERIES",
        "data analyst,business intelligence,data engineer,data scientist,business analyst",
    ).split(",")
    if q.strip()
]
JOBSPY_LOCATIONS = [
    loc.strip()
    for loc in os.getenv("JOBSPY_LOCATIONS", "Philippines,Metro Manila,Cebu City").split(",")
    if loc.strip()
]
JOBSPY_COUNTRY = os.getenv("JOBSPY_COUNTRY", "Philippines").strip()
# Glassdoor is not available for the Philippines in JobSpy, so the default is
# Indeed + LinkedIn. (Neither exposes PH salaries — that data is simply not free.)
JOBSPY_SITES = [s.strip() for s in os.getenv("JOBSPY_SITES", "indeed,linkedin").split(",") if s.strip()]
JOBSPY_RESULTS = int(os.getenv("JOBSPY_RESULTS", "100"))  # per query, per location
# LinkedIn needs an extra request per job to return its description (for skill
# extraction); slower and more rate-limit-prone, but improves skills coverage.
JOBSPY_LINKEDIN_DESC = os.getenv("JOBSPY_LINKEDIN_DESC", "true").lower() in ("1", "true", "yes")

# Reproducibility: any random generation (synthetic postings + funnel) seeds from this.
RANDOM_SEED = int(os.getenv("RANDOM_SEED", "42"))

# Currency the dashboard formats salaries in (PHP for the PH market; set USD for
# the bundled US Kaggle dataset). Drives the ₱/$ symbol in the web app.
CURRENCY = os.getenv("DASHBOARD_CURRENCY", "PHP").strip().upper()
