"""Plan text without an LLM: the template summary every plan starts with, and the word lists the tailoring step's
checks use (tailor.py). The template stays if the AI text never arrives, so a plan never depends on the LLM."""

from __future__ import annotations

import logging

from app.planner.schemas import PlannerProfile, RoadmapSummary

log = logging.getLogger(__name__)

SUBJECT_WORDS = {"aptitude": ["aptitude"], "hld": ["high-level design", "hld"],
                 "lld": ["low-level design", "lld", "machine coding"]}
ROLE_TECH = {
    "sde": ["Python", "Java", "PostgreSQL", "Redis", "Docker", "REST APIs", "React", "Git"],
    "backend": ["Python", "FastAPI", "Node.js", "Java", "Spring Boot", "PostgreSQL", "Redis", "Docker", "Celery",
                "REST APIs", "Kafka"],
    "frontend": ["JavaScript", "TypeScript", "React", "Next.js", "Tailwind CSS", "Jest", "Playwright"],
    "fullstack": ["TypeScript", "React", "Next.js", "Node.js", "PostgreSQL", "Docker", "REST APIs"],
    "data": ["Python", "Pandas", "SQL", "scikit-learn", "PostgreSQL", "Airflow", "Streamlit"],
}
LEVEL_WORDS = {"entry": "an entry-level role", "mid": "a mid-level (1-3 years) role",
               "senior": "a senior (3-5 years) role"}
ROLE_WORDS = {"sde": "software engineering", "backend": "backend engineering", "frontend": "frontend engineering",
              "fullstack": "full-stack engineering", "data": "data / ML engineering"}


# ---------- Summary ----------

def summary_facts(profile: PlannerProfile, subjects: list[str], labels: dict[str, str], phases: list[dict],
                  cut: list[str]) -> dict:
    return {
        "level": LEVEL_WORDS[profile.level], "target_role": ROLE_WORDS[profile.target_role],
        "company_types": profile.company_types, "status": profile.status, "year": profile.year,
        "subjects": [labels[s] for s in subjects], "phases": phases, "cut": cut[:6],
    }


def template_summary(facts: dict) -> RoadmapSummary:
    focus = ", ".join(facts["subjects"][:4])
    overview = (f"This plan prepares you for {facts['level']} in {facts['target_role']}. "
                f"Most of your time goes to {focus}, with spaced reviews and mock-interview checkpoints so you "
                f"remember what you learn.")
    if facts["cut"]:
        overview += " Some lower-priority topics did not fit in your time; see the note below."
    texts = {
        "Foundation": "Basics and prerequisites first, so later topics have something to build on.",
        "Core": "The main topics of every subject, interleaved across the week.",
        "Advanced": "Harder patterns, design problems and finishing your project.",
        "Final revision and mocks": "No new topics: timed practice, revision and full mock interviews.",
    }
    return RoadmapSummary(overview=overview, source="template",
                          phases=[{"name": p["name"], "text": texts.get(p["name"], "")} for p in facts["phases"]])


