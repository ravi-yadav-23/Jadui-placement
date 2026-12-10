"""Helpers shared by the eval harnesses."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

from app.core.errors import AppError
from app.llm.client import PROMPT_VERSIONS

CACHE_DIR = Path(__file__).with_name(".cache")  # gitignored


def patient(llm, cache_name: str | None = None, attempts: int = 5, wait_s: int = 30):
    """Make `llm.structured` survive a free-tier quota: wait and retry when every model is busy, and (with
    `cache_name`) keep every answer on disk so a run that stops partway resumes where it stopped.

    Free-tier Gemini often answers 503 "high demand", and the main model allows few requests a day, so one run
    may need several days. The app itself should fail fast (a user is waiting); an eval run should not lose its
    finished calls. A call asked twice with the same input (the stability repeats) is cached per repetition, so
    repeats stay independent answers. `llm.cache_stats` counts reused answers by the model that gave them.
    """
    structured = llm.structured
    path = CACHE_DIR / f"{cache_name}.json" if cache_name else None
    cache = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
    seen: Counter[str] = Counter()
    llm.cache_stats = Counter()

    def ask(prompt_name, schema, variables, *args, **kwargs):
        for attempt in range(attempts):
            try:
                return structured(prompt_name, schema, variables, *args, **kwargs)
            except AppError as error:
                if error.code != "llm_unavailable" or attempt == attempts - 1:
                    raise
                delay = wait_s * (attempt + 1)
                print(f"all models busy, retrying in {delay} s", file=sys.stderr)
                time.sleep(delay)

    def cached(prompt_name, schema, variables, *args, **kwargs):
        if path is None:
            return ask(prompt_name, schema, variables, *args, **kwargs)
        raw = json.dumps([prompt_name, PROMPT_VERSIONS.get(prompt_name), variables, args, sorted(kwargs.items())],
                         sort_keys=True, default=str)
        digest = hashlib.sha256(raw.encode()).hexdigest()[:24]
        seen[digest] += 1
        key = f"{digest}#{seen[digest]}"
        if key in cache:
            llm.cache_stats[cache[key]["model"]] += 1
            return schema.model_validate(cache[key]["result"])
        result = ask(prompt_name, schema, variables, *args, **kwargs)
        cache[key] = {"model": llm.last_model, "result": result.model_dump(mode="json")}
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(cache), encoding="utf-8")  # after every call: a crash keeps what is done
        return result

    llm.structured = cached
    return llm


def cache_note(llm) -> str:
    stats = getattr(llm, "cache_stats", None)
    if not stats:
        return ""
    models = ", ".join(f"{model} {n}" for model, n in stats.most_common())
    return (f"Answers reused from earlier runs (not in the latency table): {sum(stats.values())} ({models}). "
            "Delete `evals/.cache/` for a fresh run.")


def answered_by(db, llm) -> str:
    """Which models really answered: the header names the configured primary model, but busy or over-quota
    models hand calls to the next one, so the numbers may come from several models."""
    counts = Counter(row["model"] for row in db.logs.get("llm_calls", []) if row["ok"])
    counts.update(getattr(llm, "cache_stats", None) or {})
    if not counts:
        return "**Answered by:** no model calls."
    return "**Answered by:** " + ", ".join(f"`{model}` {n}" for model, n in counts.most_common()) + " calls."
