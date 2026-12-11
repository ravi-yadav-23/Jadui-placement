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
# Ecosystem-specific tech: only offered for project ideas when it matches your coding language (or you already use it)
LANGUAGE_TECH = {"python": ["Python", "FastAPI", "Celery", "Pandas", "scikit-learn", "Airflow", "Streamlit"],
                 "java": ["Java", "Spring Boot"], "javascript": ["Node.js"], "go": ["Go"], "cpp": ["C++"]}
ROLE_TITLES = {"sde": "Software Engineer (SDE)", "backend": "Backend Engineer", "frontend": "Frontend Engineer",
               "fullstack": "Full-stack Engineer", "data": "Data / ML Engineer"}
LEVEL_WORDS = {"entry": "an entry-level role", "mid": "a mid-level (1-3 years) role",
               "senior": "a senior (3-5 years) role"}
ROLE_WORDS = {"sde": "software engineering", "backend": "backend engineering", "frontend": "frontend engineering",
              "fullstack": "full-stack engineering", "data": "data / ML engineering"}


def role_tech(profile: PlannerProfile, known: list[str]) -> list[str]:
    """Tech a project idea may use: what you already know, then the role's usual tech minus other languages'
    ecosystems (a Java user isn't sent to FastAPI). JavaScript stays for frontend and full-stack roles."""
    mine = {t.lower() for t in known}
    foreign = {t for lang, techs in LANGUAGE_TECH.items() if lang != profile.language for t in techs}
    if profile.target_role in ("frontend", "fullstack"):
        foreign -= set(LANGUAGE_TECH["javascript"])
    if profile.target_role == "data":            # data roles are Python and SQL whatever your DSA language is
        foreign -= set(LANGUAGE_TECH["python"])
    usual = [t for t in ROLE_TECH[profile.target_role] if t not in foreign or t.lower() in mine]
    lang = LANGUAGE_TECH[profile.language]       # your language first (frontend stays JavaScript, data stays Python)
    own = [] if profile.target_role in ("frontend", "data") else \
        [lang[0], *(t for t in lang[1:] if t in ROLE_TECH[profile.target_role])]
    return list(dict.fromkeys([*known, *own, *usual]))


def planner_role(db, user_id: str) -> str | None:
    """A blank target role (mock interview, resume review) means the role in your study plan, not a generic one."""
    row = db.find_one("planner_profiles", user_id)
    return role_title(row["answers"]) if row else None


def role_title(answers: dict | None) -> str | None:
    """The role from your planner answers, as a job title ("Backend Engineer intern"), or None without a plan."""
    if not answers or answers.get("target_role") not in ROLE_TITLES:
        return None
    intern = answers.get("status") == "student" and answers.get("goal") == "internship"
    return ROLE_TITLES[answers["target_role"]] + (" intern" if intern else "")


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


