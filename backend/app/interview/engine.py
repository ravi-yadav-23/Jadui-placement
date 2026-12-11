"""The interview state machine, as pure functions (no database, no LLM): easy to test every branch.

Questions come first, scoring comes at the end. After each answer, `next_step()` decides at once what the
interviewer does next (no AI call, so there is no wait between questions):

    main answer, a written follow-up applies -> ask the follow-up (max 1 per question)
    otherwise, more questions in the plan    -> ask the next planned question
    otherwise                                -> finish (the answers are then scored together)

`pick_follow_up()` chooses the cross-question: the first written follow-up whose `unless` terms are all absent
from the answer. Skipping a question never triggers a follow-up.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.interview.schemas import PlannedQuestion


@dataclass(frozen=True)
class Step:
    action: Literal["follow_up", "ask", "finish"]
    question_id: str | None = None
    text: str | None = None


def next_question(plan: list[PlannedQuestion], question_id: str) -> PlannedQuestion | None:
    """The planned question after `question_id`, or None if it was the last one."""
    ids = [q.id for q in plan]
    position = ids.index(question_id) + 1
    return plan[position] if position < len(plan) else None


def next_step(plan: list[PlannedQuestion], turn_kind: str, question_id: str,
              follow_up: str | None, skipped: bool = False) -> Step:
    if turn_kind == "main" and follow_up and not skipped:
        return Step("follow_up", question_id, follow_up)
    upcoming = next_question(plan, question_id)
    if upcoming:
        return Step("ask", upcoming.id, upcoming.question)
    return Step("finish")


def _mentions(text: str, term: str) -> bool:
    """`term` appears in `text`, matching at the start of a word ("synchron" matches "synchronization")."""
    term = term.lower().strip()
    if not term:
        return False
    start = r"(?<![a-z0-9])" if term[0].isalnum() else ""
    return re.search(start + re.escape(term), text) is not None


def pick_follow_up(question: PlannedQuestion, answer: str) -> str | None:
    """The written follow-up to ask after this answer, or None when the answer already covers them all."""
    text = " ".join(answer.lower().split())
    for follow_up in question.follow_ups:
        if not any(_mentions(text, term) for term in follow_up.unless):
            return follow_up.ask
    return None


def question_number(plan: list[PlannedQuestion], question_id: str) -> int:
    """1-based position of a question in the plan ('Question 2 of 5')."""
    return [q.id for q in plan].index(question_id) + 1
