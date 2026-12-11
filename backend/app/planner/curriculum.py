"""The syllabus (curriculum/*.yaml) and the subject weights (curriculum/weights.yaml).

The syllabus is written once, by hand, in this repo: subjects -> topics -> subtopics, with study minutes, depth
(core / deep / extra), prerequisites and resources. Plans are built from it by code; the LLM only tailors a plan
by choosing among the ids written here (see tailor.py), so it can't invent topics or bring back outdated ones.

Loaded once and validated, so a typo fails at startup and in the tests instead of producing a broken plan:
  * topic ids are unique; subtopic ids are unique inside their topic; every prerequisite exists; no cycles
  * a topic has either subtopics or its own `minutes`
  * every weights row adds up to 100 and only names known subjects
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

CURRICULUM_DIR = Path(__file__).parent / "curriculum"
CURRICULUM_VERSION = "v2"
LEVELS = ["entry", "mid", "senior"]

Level = Literal["entry", "mid", "senior"]
Priority = Literal["must", "should", "nice"]
Depth = Literal["core", "deep", "extra"]
CompanyType = Literal["service", "product", "top_product", "core"]


class Resource(BaseModel):
    title: str
    url: str


class Subtopic(BaseModel):
    id: str                                # short, unique inside the topic; full id is "<topic id>/<id>"
    title: str
    minutes: int = Field(gt=0)             # learning time from zero
    depth: Depth = "core"


class Topic(BaseModel):
    id: str
    subject: str = ""                      # filled in from the file
    title: str
    minutes: int = 0                       # learning time from zero; the sum of the subtopics when there are any
    subtopics: list[Subtopic] = Field(default_factory=list)
    problems: dict[str, int] = Field(default_factory=dict)   # DSA: service / product / top_product
    prerequisites: list[str] = Field(default_factory=list)
    levels: list[Level] = Field(default_factory=lambda: list(LEVELS))
    companies: list[CompanyType] = Field(default_factory=list)  # empty = every company type
    priority: Priority = "must"
    pool: bool = False                     # optional topic: only added by the tailoring step
    aliases: list[str] = Field(default_factory=list)          # lowercase phrases used to match skill gaps
    suggested: list[str] = Field(default_factory=list)        # DSA: problems to start with
    resource: Resource | None = None
    roles: list[str] = Field(default_factory=list)            # role add-ons only
    track: Literal["build", "deepen"] | None = None           # projects only
    only_if: Literal["language_basics"] | None = None
    interview: dict | None = None                             # practice topics: which mock interview to open
    kind: Literal["practice", "learn", "mock"] | None = None  # task kind when it isn't the subject's usual one
    branches: list[str] = Field(default_factory=list)         # core subject: only for these branches (ece / eee)

    @model_validator(mode="after")
    def _minutes(self):
        if self.subtopics:
            ids = [s.id for s in self.subtopics]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{self.id}: duplicate subtopic ids")
            self.minutes = sum(s.minutes for s in self.subtopics)
        if self.minutes <= 0:
            raise ValueError(f"{self.id}: give the topic subtopics or its own minutes")
        return self


class Subject(BaseModel):
    subject: str
    label: str
    resource: Resource
    topics: list[Topic]


@lru_cache(maxsize=1)
def load_curriculum() -> dict[str, Subject]:
    subjects: dict[str, Subject] = {}
    for path in sorted(CURRICULUM_DIR.glob("*.yaml")):
        if path.name == "weights.yaml":
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for raw in data.get("subjects", [data]):
            subject = Subject.model_validate(raw)
            for topic in subject.topics:
                topic.subject = subject.subject
            subjects[subject.subject] = subject
    _validate(subjects)
    return subjects


def all_topics() -> dict[str, Topic]:
    return {t.id: t for s in load_curriculum().values() for t in s.topics}


def _validate(subjects: dict[str, Subject]) -> None:
    topics = [t for s in subjects.values() for t in s.topics]
    ids = [t.id for t in topics]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate topic ids: {sorted(duplicates)}")
    by_id = {t.id: t for t in topics}
    for topic in topics:
        missing = [p for p in topic.prerequisites if p not in by_id]
        if missing:
            raise ValueError(f"{topic.id}: unknown prerequisites {missing}")

    # Cycle check: depth-first search; reaching a topic that is still "in progress" means a cycle.
    state: dict[str, str] = {}

    def visit(topic_id: str) -> None:
        if state.get(topic_id) == "done":
            return
        if state.get(topic_id) == "visiting":
            raise ValueError(f"Prerequisite cycle through {topic_id}")
        state[topic_id] = "visiting"
        for prerequisite in by_id[topic_id].prerequisites:
            visit(prerequisite)
        state[topic_id] = "done"

    for topic_id in by_id:
        visit(topic_id)


@lru_cache(maxsize=1)
def load_weights() -> dict:
    weights = yaml.safe_load((CURRICULUM_DIR / "weights.yaml").read_text(encoding="utf-8"))
    rows = [*weights["entry"].values(), weights["mid"], weights["senior"], *weights["student_year"].values()]
    known = set(load_curriculum())
    for row in rows:
        if sum(row.values()) != 100:
            raise ValueError(f"Weights must add up to 100: {row}")
        if set(row) - known:
            raise ValueError(f"Unknown subjects in weights: {set(row) - known}")
    return weights
