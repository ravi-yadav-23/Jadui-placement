"""Spaced reviews with FSRS (Free Spaced Repetition Scheduler, version 5 default parameters). Pure functions.

Each topic you've learned has a memory STATE: stability S (days until recall drops to 90%) and difficulty D (1-10).
A review is due when the chance you still remember it (retrievability R) falls to the target retention (90%, or
93% if you said you forget what you study). Each review is rated:

    1 again  you couldn't recall it      -> S collapses, the review comes back within days
    2 hard   recalled with real effort   -> S grows a little
    3 good   recalled                    -> S grows (the default when a review is just ticked)
    4 easy   recalled instantly          -> S grows a lot

Finishing a topic counts as its first rating (hard if you rated the topic hard, easy if easy, else good).
Reference: https://github.com/open-spaced-repetition/fsrs4anki/wiki/The-Algorithm (FSRS-5).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

W = (0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192, 1.01925, 1.9395, 0.11,
     0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621)
DECAY = -0.5
FACTOR = 19 / 81                 # so that R(t = S) = 0.9
AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
GRADES = {"again": AGAIN, "hard": HARD, "good": GOOD, "easy": EASY}
RETENTION = 0.9
FORGETFUL_RETENTION = 0.93      # "I forget what I study": reviews come a little sooner
MAX_INTERVAL = 365


def _d(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _clamp_d(d: float) -> float:
    return min(max(d, 1.0), 10.0)


def _init_difficulty(grade: int) -> float:
    return W[4] - math.exp(W[5] * (grade - 1)) + 1


def init(grade: int, day: date) -> dict:
    """The state right after learning a topic."""
    return {"s": round(W[grade - 1], 4), "d": round(_clamp_d(_init_difficulty(grade)), 4), "last": day.isoformat(),
            "reps": 0, "lapses": 0}


def retrievability(state: dict, day: date) -> float:
    """Chance you still remember it on `day`."""
    elapsed = max((day - _d(state["last"])).days, 0)
    return (1 + FACTOR * elapsed / state["s"]) ** DECAY


def interval(stability: float, retention: float = RETENTION) -> int:
    days = stability / FACTOR * (retention ** (1 / DECAY) - 1)
    return min(max(round(days), 1), MAX_INTERVAL)


def due(state: dict, retention: float = RETENTION) -> date:
    return _d(state["last"]) + timedelta(days=interval(state["s"], retention))


def review(state: dict, grade: int, day: date) -> dict:
    """The state after a review on `day` rated `grade`."""
    s, d = state["s"], state["d"]
    r = retrievability(state, day)
    delta = -W[6] * (grade - 3)
    new_d = d + delta * (10 - d) / 9
    new_d = _clamp_d(W[7] * _init_difficulty(EASY) + (1 - W[7]) * new_d)
    if grade == AGAIN:
        new_s = min(W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * math.exp(W[14] * (1 - r)), s)
    else:
        bonus = W[15] if grade == HARD else W[16] if grade == EASY else 1.0
        new_s = s * (1 + math.exp(W[8]) * (11 - d) * s ** -W[9] * (math.exp(W[10] * (1 - r)) - 1) * bonus)
    return {"s": round(max(new_s, 0.1), 4), "d": round(new_d, 4), "last": day.isoformat(),
            "reps": state.get("reps", 0) + 1, "lapses": state.get("lapses", 0) + (grade == AGAIN)}


def first_grade(details: dict) -> int:
    """How learning the topic went: from the "felt" rating after its sessions."""
    return HARD if details.get("hard") else EASY if details.get("easy") else GOOD


def state_of(details: dict, learned_on, review_stage: int = 0, retention: float = RETENTION) -> dict | None:
    """A learned topic's memory state: stored after its first review, else worked out from when you learned it
    (plans made before FSRS: each review done so far counts as "good", on its due day)."""
    if details.get("fsrs"):
        return details["fsrs"]
    if not learned_on:
        return None
    state = init(first_grade(details), _d(learned_on))
    for _ in range(review_stage):
        state = review(state, GOOD, due(state, retention))
    return state
