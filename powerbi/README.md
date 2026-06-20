# Power BI: connecting & dashboard plan

## Connect

**Option A — SQLite database (recommended, single file):**
Power BI doesn't ship a native SQLite connector. Easiest path on Windows:
*Get Data → Folder →* select `answer_key/data/` and load the **CSV files**. (No
driver install required.) The SQLite `job_market.db` is provided for tools that
prefer a DB, but CSV-folder import is the friction-free route.

**Option B — CSV files directly:**
*Get Data → Text/CSV* for each table in `answer_key/data/`, or *Get Data → Folder*
to bring them in together.

## Model (relationships)

Build these relationships in the Model view (single-direction unless noted):

```
dim_company (company_id) 1 ──► * dim_job (company_id)
dim_date    (date_key)   1 ──► * dim_job (posted_date → date_key)*
dim_job     (job_id)     1 ──► * bridge_job_skill (job_id)
dim_skill   (skill_id)   1 ──► * bridge_job_skill (skill_id)
dim_job     (job_id)     1 ──► * fact_application (job_id)
dim_applicant (applicant_id) 1 ──► * fact_application (applicant_id)
dim_date    (date_key)   1 ──► * fact_application (applied_date → date_key)*
```

\* Create a numeric `date_key` (yyyymmdd) column or relate on the date directly.
`bridge_job_skill` is a many-to-many bridge (a posting lists several skills) —
set its skill relationship to **both-directional** if you want skill slicers to
filter the job measures.

## Suggested pages

1. **Executive overview** — active postings, avg salary, hire rate, remote %.
2. **Skills demand** — top skills (via bridge), skill category mix, skill
   co-occurrence matrix (e.g. SQL + Power BI).
3. **Salary analysis** — salary by role / city / remote type; does a skill lift pay?
4. **Recruitment funnel** — Applied → Screened → Interviewed → Offer → Hired.
5. **Hiring fairness** — hire rate by gender / age band / education. By design
   this should show near-parity; that's the talking point.

## Example DAX

```DAX
Total Postings   = DISTINCTCOUNT( dim_job[job_id] )
Avg Salary       = AVERAGE( dim_job[salary_avg] )
Hires            = SUM( fact_application[hired_flag] )
Applications     = COUNTROWS( fact_application )
Hire Rate %      = DIVIDE( [Hires], [Applications] )
Remote Share %   = DIVIDE(
                     CALCULATE([Total Postings], dim_job[remote_type] = "Remote"),
                     [Total Postings]
                   )
```
