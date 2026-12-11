"""Per-topic mastery: an Elo-style rating from every attempt on a topic. Pure functions, no database.

Each piece of evidence is an "attempt" with an outcome (0 = failed .. 1 = easy) against a difficulty b:

    learning / practice session you rated   easy 1.0, OK 0.75, hard 0.35         b = 0.0
    a session you ticked without rating     0.7 (weak evidence)                   b = 0.0
    a review                                again 0, hard 0.5, good 0.85, easy 1  b = 0.5 (recall after days)
    a mock interview score on the subject   score / 100                           b = 0.8 (the real test)

The rating moves towards the evidence: theta += K * (outcome - expected), expected = 1 / (1 + e^-(theta - b)),
like a chess rating; K is smaller for weak evidence. Levels (like Khan Academy's):

    learning    started, not finished
    familiar    finished
    proficient  rating >= 0.45 (recalled well in reviews, or rated easy)
    mastered    rating >= 0.95, with at least one good review or a mock score of 75+
"""

from __future__ import annotations

import math
from collections import defaultdict

from app.planner.schemas import PlanTopic

FELT_OUTCOME = {"easy": 1.0, "ok": 0.75, "hard": 0.35}
RECALL_OUTCOME = {"again": 0.0, "hard": 0.5, "good": 0.85, "easy": 1.0}
PROFICIENT, MASTERED = 0.45, 0.95
STRONG_MOCK = 75


def _expected(theta: float, b: float) -> float:
    return 1 / (1 + math.exp(-(theta - b)))


def ratings(topics: list[PlanTopic], tasks: list[dict], area_scores: dict[str, int]) -> dict[str, dict]:
    """topic id -> {"theta": rating, "strong": has a good review or a strong mock} for topics with evidence."""
    attempts: dict[str, list[tuple[str, float, float, float]]] = defaultdict(list)   # (when, outcome, b, k)
    for task in tasks:
        if task["status"] != "done" or not task.get("topic_id"):
            continue
        when, details = str(task.get("done_at") or task["date"]), task.get("details") or {}
        if task["kind"] == "review":
            grade = details.get("grade") or {"hard": "again", "easy": "easy", "ok": "good"}.get(details.get("felt", ""))
            attempts[task["topic_id"]].append((when, RECALL_OUTCOME[grade] if grade else 0.8, 0.5,
                                               0.7 if grade else 0.3))
        elif details.get("felt"):
            attempts[task["topic_id"]].append((when, FELT_OUTCOME[details["felt"]], 0.0, 0.5))
        else:
            attempts[task["topic_id"]].append((when, 0.7, 0.0, 0.2))
    out: dict[str, dict] = {}
    for topic in topics:
        evidence = sorted(attempts.get(topic.topic_id, []))
        score = area_scores.get(topic.subject)
        if topic.status == "done" and score is not None:
            evidence.append(("~", score / 100, 0.8, 0.4))
        if not evidence:
            continue
        theta = 0.0
        for _, outcome, b, k in evidence:
            theta += k * (outcome - _expected(theta, b))
        strong = any(b == 0.5 and outcome >= 0.85 for _, outcome, b, _ in evidence) or (score or 0) >= STRONG_MOCK
        out[topic.topic_id] = {"theta": round(theta, 3), "strong": strong}
    return out


def level(topic: PlanTopic, rating: dict | None) -> str:
    if topic.status == "done":
        theta = (rating or {}).get("theta", 0.0)
        if theta >= MASTERED and (rating or {}).get("strong"):
            return "mastered"
        return "proficient" if theta >= PROFICIENT else "familiar"
    return "learning" if topic.done_minutes > 0 or topic.status == "in_progress" else "not_started"


def skills(rated: dict[str, dict], topics: list[PlanTopic]) -> dict[str, float]:
    """For picking practice problems: each topic's rating, and "dsa" = the average over finished DSA topics."""
    out = {topic_id: r["theta"] for topic_id, r in rated.items()}
    dsa = [rated[t.topic_id]["theta"] for t in topics if t.subject == "dsa" and t.topic_id in rated]
    if dsa:
        out["dsa"] = round(sum(dsa) / len(dsa), 3)
    return out
