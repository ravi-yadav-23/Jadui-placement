"""Helpers shared by the eval harnesses."""

from __future__ import annotations

import sys
import time

from app.core.errors import AppError


def patient(llm, attempts: int = 5, wait_s: int = 30):
    """Make `llm.structured` wait and retry when every model is busy, instead of failing the whole eval run.

    Free-tier Gemini often answers 503 "high demand" for a minute or two. The app itself should fail fast (a
    user is waiting); an eval run should not lose an hour of calls to one busy minute. Calls that fell back to
    another model are still logged with that model, so the reports can show the mix.
    """
    structured = llm.structured

    def retrying(*args, **kwargs):
        for attempt in range(attempts):
            try:
                return structured(*args, **kwargs)
            except AppError as error:
                if error.code != "llm_unavailable" or attempt == attempts - 1:
                    raise
                delay = wait_s * (attempt + 1)
                print(f"all models busy, retrying in {delay} s", file=sys.stderr)
                time.sleep(delay)

    llm.structured = retrying
    return llm
