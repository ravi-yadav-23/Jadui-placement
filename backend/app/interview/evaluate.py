"""Judge answers: the LLM proposes, then code checks the model's claims before anything is scored.

    evaluations = judge_batch(llm, turns, target_role)       # after the interview: BATCH_SIZE turns per call
    evaluation = judge_answer(llm, planned, "main", planned.question, answer, target_role)   # one turn

Checks done by code (not trusted to the model):
  * a key point counts as covered ONLY if its quote really appears in the answer (fuzzy match >= 90,
    the same grounding check the resume screener uses for bullets). Failed quotes are "demoted".
  * only the dimensions defined for this question type are kept (rubrics.yaml).
  * a follow-up is kept only for a main answer that missed at least one key point.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from app.interview.rubric import anchors_text, dimensions_for
from app.interview.schemas import BatchJudgeDraft, CoveredPoint, JudgeDraft, PlannedQuestion, TurnEvaluation
from app.interview.scoring import combine, coverage_score, rubric_score
from app.resume.pipeline.structure import is_grounded, normalize


def judge_answer(llm, question: PlannedQuestion, kind: str, asked: str, answer: str, target_role: str | None,
                 previous: tuple[str, str] | None = None) -> TurnEvaluation:
    """`asked` = the text actually asked (the follow-up text for a follow-up turn).
    `previous` = (question, answer) of the main turn, when judging its follow-up."""
    previous_text = ""
    if previous:
        previous_text = (f"\nEarlier in this question the candidate was asked:\n{previous[0]}\n"
                         f"and answered:\n{previous[1]}\n")
    draft = llm.structured("interview_judge", JudgeDraft, {
        "target_role": target_role or "Software Engineer",
        "question_type": question.type,
        "turn_kind": kind,
        "previous_turn": previous_text,
        "question": asked,
        "key_points_json": json.dumps(question.key_points, indent=1),
        "dimension_names": ", ".join(dimensions_for(question.type)),
        "anchors": anchors_text(question.type),
        "answer": answer,
    })
    return verify_and_score(question, kind, answer, draft)


BATCH_SIZE = 6      # turns per AI call: 15 questions + follow-ups is about 4 calls instead of 25
PARALLEL_CALLS = 3


@dataclass(frozen=True)
class TurnToJudge:
    question: PlannedQuestion
    kind: str                                 # "main" | "follow_up"
    asked: str                                # the text actually asked
    answer: str
    previous: tuple[str, str] | None = None   # (main question, main answer) for a follow-up


def judge_batch(llm, turns: list[TurnToJudge], target_role: str | None) -> list[TurnEvaluation]:
    """Judge every turn, BATCH_SIZE per call (calls run in parallel). A turn the model left out of its batch is
    judged on its own, so every turn always gets an evaluation (or the whole call raises)."""
    batches = [turns[i:i + BATCH_SIZE] for i in range(0, len(turns), BATCH_SIZE)]
    with ThreadPoolExecutor(max_workers=min(PARALLEL_CALLS, len(batches) or 1)) as pool:
        results = list(pool.map(lambda batch: _judge_one_batch(llm, batch, target_role), batches))
    return [evaluation for batch in results for evaluation in batch]


def _judge_one_batch(llm, turns: list[TurnToJudge], target_role: str | None) -> list[TurnEvaluation]:
    types = sorted({t.question.type for t in turns})
    draft = llm.structured("interview_judge_batch", BatchJudgeDraft, {
        "target_role": target_role or "Software Engineer",
        "anchors": "\n".join(f"[{qtype}]\n{anchors_text(qtype)}" for qtype in types),
        "turns": "\n\n".join(_turn_block(i, t) for i, t in enumerate(turns)),
    })
    by_turn = {item.turn: item for item in draft.items}
    out = []
    for i, turn in enumerate(turns):
        item = by_turn.get(i)
        if item is None:   # the model skipped this turn: judge it alone rather than lose it
            out.append(judge_answer(llm, turn.question, turn.kind, turn.asked, turn.answer, target_role, turn.previous))
            continue
        single = JudgeDraft(key_points=item.key_points, dimensions=item.dimensions, feedback=item.feedback)
        out.append(verify_and_score(turn.question, turn.kind, turn.answer, single))
    return out


def _turn_block(index: int, turn: TurnToJudge) -> str:
    previous = ""
    if turn.previous:
        previous = f"Follows the main question: {turn.previous[0]}\nMain answer: {turn.previous[1]}\n"
    return (f"### Turn {index}\n"
            f"Question type: {turn.question.type}\n"
            f"Kind: {turn.kind}\n"
            f"{previous}"
            f"Question asked: {turn.asked}\n"
            f"Dimensions: {', '.join(dimensions_for(turn.question.type))}\n"
            f"Key points (JSON): {json.dumps(turn.question.key_points)}\n"
            f"<answer>\n{turn.answer}\n</answer>")


def verify_and_score(question: PlannedQuestion, kind: str, answer: str, draft: JudgeDraft) -> TurnEvaluation:
    """Pure function: turn the model's raw judgment into a verified, scored evaluation."""
    source = normalize(answer)
    covered_by_index: dict[int, CoveredPoint] = {}
    demoted = 0
    for judgment in draft.key_points:
        in_range = 0 <= judgment.index < len(question.key_points)
        if not (judgment.covered and in_range) or judgment.index in covered_by_index:
            continue
        if judgment.quote and is_grounded(judgment.quote, source):
            covered_by_index[judgment.index] = CoveredPoint(point=question.key_points[judgment.index],
                                                            quote=judgment.quote.strip())
        else:
            demoted += 1

    covered = [covered_by_index[i] for i in sorted(covered_by_index)]
    missed = [p for i, p in enumerate(question.key_points) if i not in covered_by_index]

    expected = dimensions_for(question.type)
    dimensions = []
    for name in expected:  # keep one score per expected dimension, in rubric order
        match = next((d for d in draft.dimensions if d.name == name), None)
        if match:
            dimensions.append(match)

    coverage = coverage_score(len(covered), len(question.key_points))
    rubric = rubric_score(dimensions) if dimensions else coverage  # model skipped all dimensions: coverage only
    follow_up = (draft.follow_up or "").strip() or None
    return TurnEvaluation(
        covered=covered,
        missed=missed,
        dimensions=dimensions,
        rubric=rubric,
        coverage=coverage,
        score=combine(rubric, coverage),
        feedback=draft.feedback.strip(),
        follow_up=follow_up if kind == "main" and missed else None,
        demoted_quotes=demoted,
    )
