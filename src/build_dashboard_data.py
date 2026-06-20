"""Aggregate the processed star schema into a compact JSON the web dashboard
loads. To support client-side cross-filtering and drilldown, we ship *row-level*
data (integer-encoded against dimension lists) rather than pre-aggregated totals
— the browser filters and re-aggregates live. Output is minified.

    python -m src.build_dashboard_data   ->  answer_key/dashboard/data/dashboard.json
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from . import config

WEB_DATA = config.DASHBOARD_DIR / "data"
STAGE_ORDER = ["Applied", "Screened", "Interviewed", "Offer", "Hired"]
WORK_ORDER = ["Remote", "Hybrid", "Onsite"]
TOP_COMPANIES = 60  # cap company dimension; rarer employers fold into "Other"
# Restrict the dashboard to a single role_category. answer_key/data/ keeps every
# role, so the Power BI path is unaffected; only the web payload is narrowed.
# The dashboard covers data & analytics roles (excludes generic "Other" /
# "Other Analyst" noise like Risk/Credit/Procurement analysts).
DASHBOARD_ROLES = [
    "Data Analyst", "Business Intelligence Analyst", "Data Scientist",
    "Data Engineer", "Analytics Engineer", "AI/ML Engineer", "Product Analyst",
]


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(config.PROCESSED / f"{name}.csv")


def _index_map(values: list) -> dict:
    return {v: i for i, v in enumerate(values)}


def build() -> dict:
    job = _read("dim_job")
    company = _read("dim_company")
    skill = _read("dim_skill").sort_values("skill_name").reset_index(drop=True)
    bridge = _read("bridge_job_skill")
    applicant = _read("dim_applicant")
    fact = _read("fact_application")

    # --- Restrict to data & analytics roles, cascading to every job-keyed table -------
    job = job[job["role_category"].isin(DASHBOARD_ROLES)].reset_index(drop=True)
    keep_jobs = set(job["job_id"])
    bridge = bridge[bridge["job_id"].isin(keep_jobs)]
    fact = fact[fact["job_id"].isin(keep_jobs)]
    applicant = applicant[applicant["applicant_id"].isin(set(fact["applicant_id"]))]

    # --- Dimensions ---------------------------------------------------------
    roles = sorted(job["role_category"].dropna().unique().tolist())
    works = [w for w in WORK_ORDER if w in set(job["remote_type"])]
    job["ym"] = pd.to_datetime(job["posted_date"], errors="coerce").dt.to_period("M").astype(str)
    months = sorted([m for m in job["ym"].dropna().unique().tolist() if m != "NaT"])
    skills = skill["skill_name"].tolist()
    skill_cats = skill["skill_category"].tolist()
    genders = sorted(applicant["gender"].dropna().unique().tolist())
    age_bands = sorted(applicant["age_band"].dropna().unique().tolist())
    educations = sorted(applicant["education"].dropna().unique().tolist())

    # Company dimension capped to the busiest employers; the rest map to -1 ("Other").
    comp_counts = job["company_id"].value_counts()
    top_company_ids = comp_counts.head(TOP_COMPANIES).index.tolist()
    cname = company.set_index("company_id")["company_name"]
    companies = [str(cname.get(cid, "Unknown")) for cid in top_company_ids]
    company_idx = {cid: i for i, cid in enumerate(top_company_ids)}

    r_ix, w_ix, m_ix = _index_map(roles), _index_map(works), _index_map(months)
    g_ix, a_ix, e_ix = _index_map(genders), _index_map(age_bands), _index_map(educations)
    skill_id_to_ix = {sid: i for i, sid in enumerate(skill["skill_id"])}
    stage_ix = _index_map(STAGE_ORDER)

    # --- Skills per job (for the postings rows) -----------------------------
    skills_by_job: dict[int, list[int]] = {}
    for jid, sid in zip(bridge["job_id"], bridge["skill_id"]):
        skills_by_job.setdefault(jid, []).append(skill_id_to_ix[sid])

    # --- Postings rows: [roleIx, workIx, monthIx, salary|null, companyIx, [skillIx...]] ---
    postings = []
    for row in job.itertuples(index=False):
        salary = int(row.salary_avg) if pd.notna(row.salary_avg) else None
        postings.append(
            [
                r_ix.get(row.role_category, -1),
                w_ix.get(row.remote_type, -1),
                m_ix.get(row.ym, -1),
                salary,
                company_idx.get(row.company_id, -1),
                skills_by_job.get(row.job_id, []),
            ]
        )

    # --- Application rows (job attrs denormalized so job filters apply) ------
    job_attrs = job.set_index("job_id")[["role_category", "remote_type", "ym"]]
    appl = applicant.set_index("applicant_id")[["gender", "age_band", "education"]]
    fa = fact.join(job_attrs, on="job_id").join(appl, on="applicant_id")
    applications = []
    for row in fa.itertuples(index=False):
        applications.append(
            [
                r_ix.get(row.role_category, -1),
                w_ix.get(row.remote_type, -1),
                m_ix.get(row.ym, -1),
                g_ix.get(row.gender, -1),
                a_ix.get(row.age_band, -1),
                e_ix.get(row.education, -1),
                stage_ix.get(row.furthest_stage, 0),
                int(row.hired_flag),
            ]
        )

    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": str(job["source"].iloc[0]) if len(job) else "unknown",
            "n_postings": len(postings),
            "n_applications": len(applications),
            "currency": config.CURRENCY,
            "salary_estimated_pct": (
                round(100 * job["salary_estimated"].mean()) if "salary_estimated" in job else 0
            ),
        },
        "dims": {
            "roles": roles,
            "works": works,
            "months": months,
            "skills": skills,
            "skillCats": skill_cats,
            "companies": companies,
            "genders": genders,
            "ageBands": age_bands,
            "educations": educations,
            "stages": STAGE_ORDER,
        },
        "postings": postings,
        "applications": applications,
    }


def main() -> None:
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    data = build()
    out = WEB_DATA / "dashboard.json"
    out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    kb = out.stat().st_size // 1024
    print(f"  wrote dashboard data -> {out.relative_to(config.ROOT)} ({kb} KB, "
          f"{data['meta']['n_postings']} postings + {data['meta']['n_applications']} applications)")


if __name__ == "__main__":
    main()
