"""Generate a realistically MESSY raw dataset for handoff to a data professional.

This is the *input* a data analyst would clean → process → model in Power BI —
NOT a finished star schema. It deliberately contains real-world data-quality
issues (salary as free text, mixed date formats, inconsistent casing, blanks,
duplicates, skills buried in the description) so there is genuine cleaning work.

Outputs (one folder, `raw_dataset/`):
  * raw_job_postings.csv  — one row per posting
  * raw_applications.csv  — one row per application (joins on job_id)
  * DATA_DICTIONARY.md    — column descriptions + notes for the data pro

The data is synthetic (Philippine data/analytics market, Jan–Jun 2026). Company
names are fictional Filipino startup-style names (e.g. "Kislap Labs").

    python -m src.make_raw_dataset --postings 100
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from faker import Faker

from . import config
from .fetch_postings import _PH_CITIES, _ROLE_SKILLS
from .salary_estimator import PH_BASE_MONTHLY

OUTDIR = config.ROOT / "raw_dataset"

# Fictional Filipino startup-style employer names (the Tagalog root is noted).
COMPANIES = [
    "Kislap Labs",              # kislap = spark
    "Alon Digital Ventures",    # alon = wave
    "Siklab Innovations",       # siklab = ignite
    "Bughaw Systems",           # bughaw = blue
    "Tagpo Technologies",       # tagpo = meeting point
    "Hiraya Techworks",         # hiraya = imagination, aspiration
    "Duyan AI Labs",            # duyan = cradle
    "Banwa Digital",            # banwa = community/town
    "Luntian Networks",         # luntian = green
    "Saysay Technologies",      # saysay = meaning, significance
]

ROLES = list(_ROLE_SKILLS)  # the 7 data/analytics roles
_SENIORITY = [("", 1.0), ("Junior ", 0.72), ("Senior ", 1.5), ("Lead ", 1.8)]
_SENIORITY_W = [0.45, 0.2, 0.25, 0.1]
_NCR = {"Metro Manila", "Makati", "Taguig", "Quezon City", "Pasig", "Mandaluyong"}
_PREMIUM_SKILLS = {"Azure", "AWS", "GCP", "Spark", "Machine Learning", "Deep Learning",
                   "PyTorch", "TensorFlow", "Snowflake", "Databricks", "Generative AI"}

_WORK_SETUP = ["Remote", "Hybrid", "Onsite", "On-site", "WFH", "remote", "Hybrid "]
_EMPLOYMENT = ["Full-time", "Full Time", "Permanent", "Contract", "Full-time ", "full-time"]
_GENDER = {"Female": ["Female", "F", "female"], "Male": ["Male", "M", "male"],
           "Non-binary": ["Non-binary", "Prefer not to say"]}
_EDU = {
    "Bachelor's": ["Bachelor's Degree", "Bachelor", "Bachelors", "BS", "B.S."],
    "Master's": ["Master's Degree", "Master", "MS", "M.S."],
    "Associate": ["Associate Degree", "Associate", "Vocational"],
    "High School": ["High School Graduate", "HS Graduate", "Senior High"],
}


def _fmt_date(d: datetime, rng: random.Random) -> str:
    """Return the date in one of several inconsistent formats."""
    return rng.choice([
        d.strftime("%Y-%m-%d"), d.strftime("%m/%d/%Y"),
        d.strftime("%b %d, %Y"), d.strftime("%d-%b-%y"),
    ])


def _salary_text(monthly_low: int, monthly_high: int, rng: random.Random) -> str:
    """Format a monthly PHP salary range as messy free text (or blank/negotiable)."""
    roll = rng.random()
    if roll < 0.18:
        return ""                       # undisclosed
    if roll < 0.24:
        return "Negotiable"
    lo, hi = round(monthly_low, -3), round(monthly_high, -3)
    fmt = rng.choice([
        f"₱{lo:,.0f} - ₱{hi:,.0f} / month",
        f"PHP {lo:,.0f}-{hi:,.0f} monthly",
        f"₱{lo//1000}K - ₱{hi//1000}K /mo",
        f"Up to ₱{hi:,.0f}/month",
        f"{lo:,.0f} to {hi:,.0f} PHP per month",
    ])
    return fmt


def _maybe_blank(value, rng: random.Random, p: float = 0.05):
    return "" if rng.random() < p else value


def generate(n_postings: int, seed: int) -> tuple["pd.DataFrame", "pd.DataFrame"]:
    import pandas as pd

    rng = random.Random(seed)
    nprng = np.random.default_rng(seed)
    fake = Faker()
    Faker.seed(seed)

    start = datetime(2026, 1, 1)
    postings, applications = [], []
    app_id = 0

    for i in range(n_postings):
        role = rng.choice(ROLES)
        sen_label, sen_mult = rng.choices(_SENIORITY, weights=_SENIORITY_W)[0]
        city, region = rng.choice(_PH_CITIES)
        company = rng.choice(COMPANIES)
        # Skills for this posting (buried in the description, like real ads).
        skills = rng.sample(_ROLE_SKILLS[role], k=rng.randint(3, len(_ROLE_SKILLS[role])))

        # Monthly salary band from base × seniority × skill/location premia.
        base = PH_BASE_MONTHLY.get(role, 42_000)
        prem = 1 + min(0.30, 0.04 * sum(s in _PREMIUM_SKILLS for s in skills))
        prem *= 1.12 if city in _NCR else 1.0
        mid = base * sen_mult * prem
        sal_low, sal_high = mid * 0.9, mid * 1.15

        # Spread across H1 2026, clamped so nothing spills past Jun 30 (day 180).
        posted = start + timedelta(days=min(180, int(i * 181 / n_postings) + rng.randint(0, 3)))
        title = f"{sen_label}{role}"
        if rng.random() < 0.3:
            title += rng.choice([" (Remote)", " - Hybrid", " (Urgent)", "  "])  # noise

        desc = (
            f"{company} is looking for a {sen_label}{role} based in {city}. "
            f"Responsibilities include working with {', '.join(skills)}. "
            f"The ideal candidate has strong analytical and communication skills."
        )

        postings.append({
            "job_id": f"JP{i + 1:04d}",
            "job_title": title if rng.random() < 0.85 else title.upper(),
            "company": _maybe_blank(company, rng, 0.03),
            "location": _maybe_blank(f"{city}, {region}", rng, 0.04),
            "work_setup": rng.choice(_WORK_SETUP),
            "employment_type": rng.choice(_EMPLOYMENT),
            "salary": _salary_text(sal_low, sal_high, rng),
            "posted_date": _fmt_date(posted, rng),
            "job_description": desc,
        })

        # --- Applications for this posting -----------------------------------
        n_app = int(nprng.poisson(22)) + 5
        openings = rng.randint(1, 2)
        scored = []
        for _ in range(n_app):
            app_id += 1
            gender = nprng.choice(["Female", "Male", "Non-binary"], p=[0.46, 0.51, 0.03])
            edu = nprng.choice(list(_EDU), p=[0.6, 0.2, 0.13, 0.07])
            age = int(np.clip(nprng.normal(31, 7), 20, 60))
            exp = int(np.clip(nprng.normal((age - 22) * 0.5, 3), 0, 35))
            interview = float(np.clip(nprng.normal(60, 18), 0, 100))
            merit = interview + nprng.normal(0, 6)  # demographics independent → fair
            acity, aregion = rng.choice(_PH_CITIES)
            applied = posted + timedelta(days=rng.randint(0, 20))
            scored.append((app_id, gender, edu, age, exp, interview, merit, acity, applied))

        scored.sort(key=lambda s: s[6], reverse=True)
        for rank, (aid, gender, edu, age, exp, interview, _merit, acity, applied) in enumerate(scored):
            if rank < openings:
                status = "Hired"
            elif rank < openings + 2:
                status = rng.choice(["Offered", "Interviewed"])
            elif rank < n_app * 0.4:
                status = rng.choice(["Interviewed", "Screened"])
            elif rank < n_app * 0.7:
                status = rng.choice(["Screened", "Rejected"])
            else:
                status = rng.choice(["Applied", "Rejected"])

            applications.append({
                "application_id": f"APP{aid:05d}",
                "job_id": f"JP{i + 1:04d}",
                "applicant_name": fake.name(),
                "gender": rng.choice(_GENDER[gender]),
                "age": _maybe_blank(age, rng, 0.05),
                "education": rng.choice(_EDU[edu]),
                "years_experience": exp,
                "city": _maybe_blank(acity, rng, 0.04),
                "date_applied": _fmt_date(applied, rng),
                "interview_score": _maybe_blank(round(interview, 1), rng, 0.08),
                "status": status,
            })

    postings_df = pd.DataFrame(postings)
    applications_df = pd.DataFrame(applications)

    # Inject a few exact-duplicate rows (a classic cleaning task).
    dup_p = postings_df.sample(max(1, n_postings // 25), random_state=seed)
    dup_a = applications_df.sample(max(1, len(applications_df) // 200), random_state=seed)
    postings_df = pd.concat([postings_df, dup_p], ignore_index=True)
    applications_df = pd.concat([applications_df, dup_a], ignore_index=True)
    # Shuffle so duplicates aren't adjacent.
    postings_df = postings_df.sample(frac=1, random_state=seed).reset_index(drop=True)
    applications_df = applications_df.sample(frac=1, random_state=seed).reset_index(drop=True)
    return postings_df, applications_df


DATA_DICTIONARY = """# Raw dataset — data dictionary

**Synthetic** data for the Philippine data/analytics job market, **Jan–Jun 2026**.
Intended as a *raw* input: clean, process, model, and build a Power BI dashboard
from it. Company names are fictional Filipino startup-style names (e.g. "Kislap
Labs"). The recruitment data is a synthetic hiring funnel — there is no real
applicant PII.

## raw_job_postings.csv (one row per posting)
| column | notes |
|---|---|
| job_id | posting id (e.g. JP0001); links to applications. **Has duplicate rows to remove.** |
| job_title | role + seniority; inconsistent casing, stray "(Remote)"/whitespace |
| company | employer (fictional Filipino startup names); a few blanks |
| location | "City, Region" free text; some blanks |
| work_setup | Remote/Hybrid/Onsite — inconsistent spellings (On-site, WFH, trailing spaces) |
| employment_type | Full-time/Permanent/Contract — inconsistent casing/spacing |
| salary | **free text**, monthly PHP ranges in mixed formats; some blank or "Negotiable" |
| posted_date | **mixed date formats** (ISO, US, "Jan 15, 2026", "15-Jan-26") |
| job_description | free text; **skills are embedded here** (extract them) |

## raw_applications.csv (one row per application)
| column | notes |
|---|---|
| application_id | application id (e.g. APP00001) |
| job_id | foreign key to raw_job_postings.job_id |
| applicant_name | full name (synthetic) |
| gender | inconsistent: Male/Female/M/F/male/female/Non-binary/Prefer not to say |
| age | some blanks |
| education | inconsistent: Bachelor's/Bachelor/BS/B.S./… |
| years_experience | integer |
| city | applicant city; some blanks |
| date_applied | mixed date formats; on/after the posting date |
| interview_score | 0–100; some blanks |
| status | furthest stage: Applied/Screened/Interviewed/Offered/Hired/Rejected |

## Suggested deliverables for the Power BI dashboard
- **Market:** postings by role, work setup, top employers, postings over time
- **Skills:** in-demand skills (parse from job_description), skill co-occurrence
- **Salary:** parse `salary` → numeric monthly ₱ → median by role/skill
- **Recruitment funnel:** Applied → Screened → Interviewed → Offered → Hired
- **Hiring fairness:** hire rate by gender / age band / education (note: outcomes
  were generated independent of demographics, so expect near-parity)
"""


def main() -> None:
    p = argparse.ArgumentParser(description="Generate a messy raw dataset for handoff")
    p.add_argument("--postings", type=int, default=100)
    p.add_argument("--seed", type=int, default=config.RANDOM_SEED)
    p.add_argument("--outdir", default=str(OUTDIR))
    args = p.parse_args()

    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    postings_df, applications_df = generate(args.postings, args.seed)
    postings_df.to_csv(out / "raw_job_postings.csv", index=False)
    applications_df.to_csv(out / "raw_applications.csv", index=False)
    (out / "DATA_DICTIONARY.md").write_text(DATA_DICTIONARY, encoding="utf-8")
    print(f"wrote {len(postings_df)} postings + {len(applications_df)} applications -> {out}/")
    print("  files: raw_job_postings.csv, raw_applications.csv, DATA_DICTIONARY.md")


if __name__ == "__main__":
    main()
