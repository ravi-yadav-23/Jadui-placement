"""The ONE place the planner uses an LLM: tailoring a plan built from the syllabus (plan §7, v2).

    tailoring, text = tailor(llm, profile, built_topics, resume_facts, phases)

The plan itself is built by code from the hand-written syllabus (curriculum/*.yaml). This step sends the model
a compact catalog of the ids in that plan (and the optional "pool" topics) plus the candidate's facts, and asks
it, in a single call, to:
  * focus / skip / mark review-only subtopics, and add up to three pool topics (current demand; Gemini may
    check with Google Search)
  * explain the plan (overview + phase texts) and suggest project ideas
Code then checks every choice, so the model can only pick from what is written in the syllabus:
  * ids must exist; skip never removes a core subtopic; review-only needs evidence that is really on the resume
  * text: no digits, only subjects in the plan; projects: tech from an allowed list, not a copy of a resume project
Results are cached in memory for a week by their input, so editing an unrelated answer twice doesn't pay twice.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass

from rapidfuzz import fuzz

from app.core.config import settings
from app.planner.curriculum import CURRICULUM_VERSION, all_topics, load_curriculum
from app.planner.schemas import (
    PlannerProfile,
    PlanTopic,
    ProjectIdea,
    RoadmapSummary,
    TailorDraft,
    Tailoring,
)
from app.planner.selection import allowed_depths, eligible
from app.planner.text import LEVEL_WORDS, ROLE_WORDS, SUBJECT_WORDS, role_tech

log = logging.getLogger(__name__)

MAX = {"focus": 12, "skip": 10, "review": 8, "add": 3, "demand": 4}
CACHE_SECONDS = 7 * 24 * 3600
_cache: dict[str, tuple[float, Tailoring, dict]] = {}

COMPANY_WORDS = {"service": "service companies (TCS, Infosys, Wipro...)", "product": "product companies / startups",
                 "top_product": "top product companies (FAANG-level)"}
HISTORY_WORDS = {"none": "has not interviewed yet", "oa_failed": "did not clear online coding tests",
                 "interview_failed": "cleared tests but was rejected in interviews",
                 "offers": "has offers and wants a better one"}
SEARCH_INSTRUCTION = ("\nIf you can search the web, first look up what interviews for this candidate's target role, "
                      "level and companies asked in the last year (recent interview experiences, official hiring "
                      "pages) and use it.\n")
DEPTH_LETTER = {"core": "c", "deep": "d", "extra": "x"}
TITLE_CHARS = 48


@dataclass
class TailorText:
    summary: RoadmapSummary | None
    projects: list[ProjectIdea]


def resume_facts(resume_profile: dict | None) -> dict:
    """Only what the candidate wrote: skills, project names with their tech, job titles."""
    if not resume_profile:
        return {}
    return {
        "skills": (resume_profile.get("skills") or [])[:30],
        "projects": [{"name": p.get("title"), "tech": (p.get("tech") or [])[:8]}
                     for p in (resume_profile.get("projects") or [])[:6]],
        "jobs": [" at ".join(x for x in (e.get("title"), e.get("org")) if x)
                 for e in (resume_profile.get("experience") or [])[:5]],
    }


def candidate_facts(profile: PlannerProfile, weeks: float) -> dict:
    facts = {
        "status": profile.status, "target_role": ROLE_WORDS[profile.target_role], "level": LEVEL_WORDS[profile.level],
        "company_types": [COMPANY_WORDS[c] for c in profile.company_types],
        "target_companies": profile.target_companies, "worries": profile.worries,
        "interview_history": HISTORY_WORDS[profile.interview_history], "weeks_available": round(weeks),
        "dsa_language": profile.language,
    }
    if profile.project_worries:
        facts["project_worries"] = profile.project_worries
    if profile.problems_solved != "0" and profile.strong_areas:
        facts["dsa_solved_most"] = profile.strong_areas
    if profile.status == "student":
        facts["year_of_study"] = profile.year
        facts["goal"] = profile.goal
        if profile.graduation:
            facts["graduating"] = profile.graduation
    if profile.status == "professional":
        facts["experience_years"] = profile.experience_years
        facts["current_role"] = profile.current_role
        facts["stack"] = profile.stack
    return facts


def catalog_text(catalog_: dict) -> str:
    """The catalog as short lines (about a quarter of the tokens of the same data as indented JSON):
        T os.processes Processes, threads and context switching
        - fork d fork/exec, zombie and orphan processes          (full id: os.processes/fork)
        P role.cloud Cloud basics (AWS, GCP or Azure)"""
    lines = []
    for topic in catalog_["topics"]:
        lines.append(f"T {topic['topic']} {topic['title'][:TITLE_CHARS]}")
        lines += [f"- {s['id'].split('/', 1)[1]} {DEPTH_LETTER[s['depth']]} {s['title'][:TITLE_CHARS]}"
                  for s in topic["subtopics"]]
    lines += [f"P {p['id']} {p['title'][:TITLE_CHARS]}" for p in catalog_["pool"]]
    return "\n".join(lines)


def catalog(profile: PlannerProfile, topics: list[PlanTopic]) -> dict:
    """The ids the model may choose from: every subtopic of the topics in the plan, and eligible pool topics."""
    syllabus = all_topics()
    depths = allowed_depths(profile)
    out, in_plan = [], {t.topic_id for t in topics}
    for topic in topics:
        source = syllabus.get(topic.topic_id)
        if source is None or not source.subtopics:
            continue
        out.append({"topic": topic.topic_id, "title": topic.title, "subtopics": [
            {"id": f"{source.id}/{s.id}", "title": s.title, "depth": s.depth, "in_plan": s.depth in depths}
            for s in source.subtopics]})
    pool = [{"id": t.id, "title": t.title} for t in syllabus.values()
            if t.pool and t.id not in in_plan and t.subject in {x.subject for x in topics} and eligible(t, profile)]
    return {"topics": out, "pool": pool}


def tailor(llm, profile: PlannerProfile, topics: list[PlanTopic], resume: dict, phases: list[str],
           weeks: float, cut: list[str]) -> tuple[Tailoring, TailorText]:
    labels = {s: sub.label for s, sub in load_curriculum().items()}
    subjects = list(dict.fromkeys(t.subject for t in topics))
    allowed_tech = role_tech(profile, [*profile.stack, *resume.get("skills", [])])
    payload = {
        "candidate": candidate_facts(profile, weeks), "resume_facts": resume, "catalog": catalog(profile, topics),
        "phases": phases, "subjects": [labels[s] for s in subjects], "allowed_tech": allowed_tech,
        "topics_left_out_for_time": cut[:6], "plan_depths": sorted(allowed_depths(profile)),
    }
    facts = {k: v for k, v in payload.items() if k != "catalog"}
    key = hashlib.sha256(json.dumps([payload, CURRICULUM_VERSION, settings.LLM_PRIMARY_MODEL],
                                    sort_keys=True).encode()).hexdigest()
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1], _text_from(hit[2], payload, subjects, phases)

    search = settings.PLANNER_WEB_SEARCH
    draft = llm.structured("planner_tailor", TailorDraft, {
        "input_json": json.dumps(facts, separators=(",", ":"), ensure_ascii=False),
        "catalog": catalog_text(payload["catalog"]),
        "search_instruction": SEARCH_INSTRUCTION if search else "",
        "project_count": "3",
    }, temperature=0.3, search=search)
    tailoring = check_tailoring(draft, payload["catalog"], resume)
    tailoring.searched = getattr(llm, "last_searched", False)
    tailoring.model = llm.last_model
    raw_text = {"overview": draft.overview, "phases": [p.model_dump() for p in draft.phases],
                "projects": [p.model_dump() for p in draft.projects]}
    _cache[key] = (time.time(), tailoring, raw_text)
    return tailoring, _text_from(raw_text, payload, subjects, phases)


def check_tailoring(draft: TailorDraft, catalog_: dict, resume: dict) -> Tailoring:
    depth = {s["id"]: s["depth"] for t in catalog_["topics"] for s in t["subtopics"]}
    pool = {p["id"] for p in catalog_["pool"]}
    evidence_words = {w.lower() for w in resume.get("skills", [])}
    for project in resume.get("projects", []):
        evidence_words.add((project.get("name") or "").lower())
        evidence_words.update(t.lower() for t in project.get("tech", []))
    evidence_words.discard("")

    def picks(items, allowed, limit):
        out: dict[str, str] = {}
        for item in items:
            if item.id in allowed and item.id not in out:
                out[item.id] = _clean(item.reason)
            if len(out) == limit:
                break
        return out

    focus = picks(draft.focus, depth, MAX["focus"])
    skip = picks(draft.skip, {i for i, d in depth.items() if d != "core" and i not in focus}, MAX["skip"])
    proven = [r for r in draft.review_only if r.evidence.strip().lower() in evidence_words]
    review = picks(proven, {i for i in depth if i not in skip and i not in focus}, MAX["review"])
    add = picks(draft.add_topics, pool, MAX["add"])
    demand = [_clean(n) for n in draft.demand_notes if n.strip() and not re.search(r"\d", n)][:MAX["demand"]]
    return Tailoring(focus=focus, skip=skip, review=review, add=add, demand=demand)


def _text_from(raw: dict, payload: dict, subjects: list[str], phases: list[str]) -> TailorText:
    summary = None
    texts = {p["name"]: p["text"].strip() for p in raw["phases"] if p.get("name") in phases}
    all_text = " ".join([raw["overview"], *texts.values()])
    lower = all_text.lower()
    mentions_missing = any(s not in subjects and any(w in lower for w in words) for s, words in SUBJECT_WORDS.items())
    if raw["overview"].strip() and not re.search(r"\d", all_text) and not mentions_missing:
        summary = RoadmapSummary(overview=raw["overview"].strip(), source="ai",
                                 phases=[{"name": n, "text": texts.get(n, "")} for n in phases])
    projects = []
    if "projects" in subjects:
        allowed = {t.lower(): t for t in payload["allowed_tech"]}
        existing = [p.get("name") or "" for p in payload["resume_facts"].get("projects", [])]
        for raw_idea in raw["projects"][:3]:
            idea = ProjectIdea.model_validate(raw_idea)
            tech = [allowed[t.lower()] for t in idea.tech if t.lower() in allowed]
            duplicate = any(fuzz.ratio(idea.title.lower(), p.lower()) >= 80 for p in existing)
            if len(tech) >= 2 and not duplicate and len(idea.milestones) >= 3:
                projects.append(idea.model_copy(update={"tech": tech[:6], "milestones": idea.milestones[:6]}))
    return TailorText(summary, projects)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:200]


def reset_cache() -> None:
    _cache.clear()


def describe(tailoring: Tailoring) -> dict:
    """Ids -> readable titles, for the "Tailored for you" card."""
    syllabus = all_topics()

    def item(key: str, reason: str) -> dict:
        topic_id, _, sub_id = key.partition("/")
        topic = syllabus.get(topic_id)
        if topic is None:
            return {"title": key, "reason": reason}
        topic_title = topic.title.replace("{language} ", "")
        sub = next((s for s in topic.subtopics if s.id == sub_id), None)
        return {"title": sub.title, "topic": topic_title, "reason": reason} if sub else \
            {"title": topic_title, "reason": reason}

    def items(picks: dict[str, str]) -> list[dict]:
        return [item(k, v) for k, v in picks.items()]

    return {"focus": items(tailoring.focus), "skipped": items(tailoring.skip), "review": items(tailoring.review),
            "added": items(tailoring.add), "demand": tailoring.demand, "searched": tailoring.searched}
