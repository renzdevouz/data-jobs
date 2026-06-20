"""Skill taxonomy + extraction.

Job-posting skill data is messy free text. We normalize it against a curated
taxonomy so the dashboard can answer questions like "SQL vs Python demand" or
"which skills co-occur". Each canonical skill has a category and a list of
aliases / surface forms matched (case-insensitively, on word boundaries) in the
job description.
"""
from __future__ import annotations

import re
from typing import Iterable

# canonical skill -> (category, [aliases including the canonical form])
SKILL_TAXONOMY: dict[str, tuple[str, list[str]]] = {
    # Programming languages
    "Python": ("Programming", ["python"]),
    "SQL": ("Programming", ["sql"]),
    "R": ("Programming", [r"\bR\b"]),  # tricky single letter; matched as standalone token
    "Scala": ("Programming", ["scala"]),
    "Java": ("Programming", ["java"]),
    "JavaScript": ("Programming", ["javascript", "js"]),
    # BI & visualization
    "Power BI": ("BI & Visualization", ["power bi", "powerbi", "power-bi"]),
    "Tableau": ("BI & Visualization", ["tableau"]),
    "Looker": ("BI & Visualization", ["looker"]),
    "Qlik": ("BI & Visualization", ["qlik", "qlikview", "qlik sense"]),
    "Excel": ("BI & Visualization", ["excel"]),
    "Microsoft Fabric": ("BI & Visualization", ["microsoft fabric", "ms fabric", "fabric"]),
    "DAX": ("BI & Visualization", ["dax"]),
    "Power Query": ("BI & Visualization", ["power query", "power-query"]),
    # Cloud
    "Azure": ("Cloud", ["azure"]),
    "AWS": ("Cloud", ["aws", "amazon web services"]),
    "GCP": ("Cloud", ["gcp", "google cloud"]),
    # Data engineering
    "Spark": ("Data Engineering", ["spark", "pyspark"]),
    "Airflow": ("Data Engineering", ["airflow"]),
    "dbt": ("Data Engineering", ["dbt"]),
    "Kafka": ("Data Engineering", ["kafka"]),
    "Snowflake": ("Data Engineering", ["snowflake"]),
    "Databricks": ("Data Engineering", ["databricks"]),
    "ETL": ("Data Engineering", ["etl", "elt"]),
    # Databases
    "PostgreSQL": ("Database", ["postgresql", "postgres"]),
    "MySQL": ("Database", ["mysql"]),
    "MongoDB": ("Database", ["mongodb", "mongo"]),
    "SQL Server": ("Database", ["sql server", "mssql", "t-sql", "tsql"]),
    # AI / ML
    "Machine Learning": ("AI & ML", ["machine learning", "ml"]),
    "Deep Learning": ("AI & ML", ["deep learning"]),
    "NLP": ("AI & ML", ["nlp", "natural language processing"]),
    "Generative AI": ("AI & ML", ["generative ai", "genai", "gen ai", "llm", "large language model"]),
    "Prompt Engineering": ("AI & ML", ["prompt engineering"]),
    "TensorFlow": ("AI & ML", ["tensorflow"]),
    "PyTorch": ("AI & ML", ["pytorch"]),
    # Methods / tooling
    "Pandas": ("Programming", ["pandas"]),
    "Git": ("Tooling", ["git", "github", "gitlab"]),
    "Statistics": ("Analytics", ["statistics", "statistical"]),
    "Data Modeling": ("Analytics", ["data modeling", "data modelling", "dimensional modeling"]),
}

# Pre-compile one regex per skill. Single-letter / special aliases that already
# contain \b are used as-is; plain words are wrapped in word boundaries.
def _compile(aliases: Iterable[str]) -> re.Pattern[str]:
    parts = []
    for a in aliases:
        parts.append(a if a.startswith(r"\b") else r"\b" + re.escape(a) + r"\b")
    return re.compile("|".join(parts), re.IGNORECASE)


_PATTERNS: dict[str, re.Pattern[str]] = {
    skill: _compile(aliases) for skill, (_cat, aliases) in SKILL_TAXONOMY.items()
}

SKILL_CATEGORY: dict[str, str] = {s: c for s, (c, _a) in SKILL_TAXONOMY.items()}


def extract_skills(text: str | None) -> list[str]:
    """Return the canonical skills mentioned in ``text`` (deduplicated, ordered)."""
    if not text:
        return []
    found = [skill for skill, pat in _PATTERNS.items() if pat.search(text)]
    return found
