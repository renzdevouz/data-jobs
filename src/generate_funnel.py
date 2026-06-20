"""Generate a SYNTHETIC recruitment funnel keyed to the real job postings.

WHY SYNTHETIC: applicant-level data (age, gender, hiring outcomes) is PII and is
never published openly. Rather than misleadingly bolt an unrelated "recruitment"
dataset onto the job postings, we fabricate a transparent, clearly-labeled funnel
whose foreign key (``job_id``) genuinely references the postings dimension.

FAIRNESS BY DESIGN: the hire decision is driven only by merit signals
(skills_match_score, interview_score) plus noise. Demographic attributes
(gender, age) are independent of the outcome, so a "hiring fairness" dashboard
page should show near-parity. This is a deliberate, defensible modeling choice
you can speak to in interviews — not an accident.

Produces two tables: dim_applicant and fact_application.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker

from . import config

_GENDERS = ["Female", "Male", "Non-binary"]
_GENDER_W = [0.46, 0.51, 0.03]
_EDU = ["High School", "Associate", "Bachelor's", "Master's", "PhD"]
_EDU_W = [0.05, 0.12, 0.6, 0.2, 0.03]
_STAGES = ["Applied", "Screened", "Interviewed", "Offer", "Hired"]


def _age_band(age: int) -> str:
    if age < 25:
        return "18-24"
    if age < 35:
        return "25-34"
    if age < 45:
        return "35-44"
    if age < 55:
        return "45-54"
    return "55+"


def generate(jobs: pd.DataFrame, sample: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build the synthetic funnel. With many postings, pass ``sample`` to key the
    funnel to a representative random subset (all postings still live in dim_job;
    not every posting needs applicants)."""
    rng = np.random.default_rng(config.RANDOM_SEED)
    fake = Faker()
    Faker.seed(config.RANDOM_SEED)

    if sample is not None and len(jobs) > sample:
        jobs = jobs.sample(n=sample, random_state=config.RANDOM_SEED).reset_index(drop=True)

    applicants: list[dict] = []
    applications: list[dict] = []
    app_uid = 0

    for job in jobs.itertuples(index=False):
        # More applicants for remote/visible roles; at least a handful each.
        base = {"Remote": 45, "Hybrid": 30, "Onsite": 20}.get(job.remote_type, 25)
        n_app = int(rng.poisson(base)) + 5
        openings = int(rng.integers(1, 3))  # 1-2 hires per posting

        scores = []
        for _ in range(n_app):
            app_uid += 1
            age = int(np.clip(rng.normal(32, 8), 20, 64))
            gender = rng.choice(_GENDERS, p=_GENDER_W)
            education = rng.choice(_EDU, p=_EDU_W)
            experience = int(np.clip(rng.normal((age - 22) * 0.6, 3), 0, 40))

            # Merit signals (0-100). interview correlates with skills match.
            skills_match = float(np.clip(rng.normal(60, 18), 0, 100))
            interview = float(np.clip(0.6 * skills_match + rng.normal(20, 12), 0, 100))
            merit = 0.5 * skills_match + 0.5 * interview + rng.normal(0, 5)

            applicants.append(
                {
                    "applicant_id": app_uid,
                    "full_name": fake.name(),
                    "gender": gender,
                    "age": age,
                    "age_band": _age_band(age),
                    "education": education,
                    "experience_years": experience,
                    "region": job.region if pd.notna(job.region) else "Unknown",
                    "expected_salary": int(np.clip(rng.normal(job.salary_avg or 60000, 15000), 25000, 300000))
                    if pd.notna(job.salary_avg)
                    else None,
                }
            )
            scores.append((app_uid, skills_match, interview, merit))

        # Rank by merit; top `openings` are hired, rest progress partway down the funnel.
        scores.sort(key=lambda s: s[3], reverse=True)
        for rank, (uid, skills_match, interview, merit) in enumerate(scores):
            if rank < openings:
                stage, hired = "Hired", 1
            elif rank < openings + max(1, n_app // 6):
                stage, hired = "Offer" if rng.random() < 0.3 else "Interviewed", 0
            elif rank < n_app // 2:
                stage, hired = "Interviewed" if rng.random() < 0.5 else "Screened", 0
            else:
                stage, hired = "Applied" if rng.random() < 0.7 else "Screened", 0

            applied = pd.to_datetime(job.posted_date) if pd.notna(job.posted_date) else pd.Timestamp("2026-01-01")
            applications.append(
                {
                    "application_id": uid,  # 1:1 with applicant in this model
                    "job_id": job.job_id,
                    "applicant_id": uid,
                    "applied_date": (applied + pd.Timedelta(days=int(rng.integers(0, 21)))).date(),
                    "skills_match_score": round(skills_match, 1),
                    "interview_score": round(interview, 1),
                    "furthest_stage": stage,
                    "hired_flag": hired,
                }
            )

    dim_applicant = pd.DataFrame(applicants)
    fact_application = pd.DataFrame(applications)
    return dim_applicant, fact_application
