"""The one way the app talks to an LLM.

    llm = get_llm(db, user_id)
    profile = llm.structured("resume_structure", ResumeProfile, {"resume_text": text})

What `structured()` guarantees:
  1. The prompt comes from a versioned file (prompts/<name>.<version>.md), so every
     stored result records exactly which prompt produced it.
  2. The answer is validated against a Pydantic model. If validation fails, we retry ONCE
     with the validation error appended (models usually fix their own JSON).
  3. Timeouts / 429 / 5xx move straight on to the next provider (Gemini -> second Gemini model -> Groq),
     and the failing model is skipped for LLM_COOLDOWN_SECONDS so later requests don't wait on it again.
     Only the last provider left gets one retry on the same model.
  4. Every attempt is logged to `llm_calls` (tokens, latency, ok/error) - never the prompt text.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from string import Template
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.core.db import Database
from app.core.errors import AppError
from app.demo.guard import AI_OFF_MESSAGE, ai_blocked, is_demo_user
from app.llm.providers import FakeProvider, GeminiProvider, GroqProvider, LLMProviderError, TransientLLMError

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

PROMPTS_DIR = Path(__file__).parent / "prompts"
RETRY_DELAY_SECONDS = 1.0
_cooldown_until: dict[str, float] = {}   # "provider/model" -> time.monotonic() until which it is skipped
_no_search_until: dict[str, float] = {}  # "provider/model" -> until when grounded (search) calls are not tried
SEARCH_BACKOFF_SECONDS = 3600


def _key(provider) -> str:
    return f"{provider.name}/{provider.model}"


def reset_cooldowns() -> None:
    _cooldown_until.clear()
    _no_search_until.clear()

# Bump a version when you change a prompt; old analyses keep the version they were made with.
PROMPT_VERSIONS: dict[str, str] = {
    "resume_structure": "v1",
    "resume_review": "v1",
    "jd_parse": "v1",
    "jd_match": "v1",
    "interview_plan": "v2",   # v2: each question carries 1-2 written follow-ups (no AI call to cross-question)
    "interview_judge": "v1",  # one answer; used when a batch misses a turn
    "interview_judge_batch": "v1",  # all answers of a finished interview, a few turns per call
    "planner_tailor": "v1",
    "coach": "v3",   # v3: + plan-editing tools (hours, target date, topic priority/drop, catch-up week)
}


def _reason(exc: Exception) -> str:
    """Error class plus the start of the provider's message (e.g. "429 RESOURCE_EXHAUSTED ... quota"), so the
    metrics can tell a quota problem from an outage. Provider error messages never contain the prompt."""
    return f"{type(exc).__name__}: {str(exc)[:160]}"


def render_prompt(name: str, variables: dict[str, str]) -> str:
    path = PROMPTS_DIR / f"{name}.{PROMPT_VERSIONS[name]}.md"
    return Template(path.read_text(encoding="utf-8")).substitute(variables)


class LLMClient:
    def __init__(self, providers: list, db: Database | None = None, user_id: str | None = None):
        self.providers = providers
        self.db = db
        self.user_id = user_id
        self.last_model: str | None = None  # which model actually answered (stored on the analysis)
        self.last_searched = False          # whether that answer was grounded in a web search

    def structured(self, prompt_name: str, schema: type[T], variables: dict[str, str], temperature: float = 0.0,
                   search: bool = False) -> T:
        """`search=True` lets a provider that supports it (Gemini) ground the answer in Google Search. Search is
        best effort: if a grounded call fails (e.g. the key's quota has no search), the same model is asked again
        without search, and search is not tried on that model for an hour."""
        if ai_blocked() or is_demo_user(self.user_id):   # the demo account never calls a model (app/demo)
            raise AppError("demo_ai_off", AI_OFF_MESSAGE, 403)
        prompt = render_prompt(prompt_name, variables)
        now = time.monotonic()
        ready = [p for p in self.providers if _cooldown_until.get(_key(p), 0) <= now]
        candidates = ready or self.providers   # everything is cooling down: try anyway rather than fail
        for i, provider in enumerate(candidates):
            retries = 1 if i == len(candidates) - 1 else 0
            grounded = search and provider.name == "gemini" and _no_search_until.get(_key(provider), 0) <= now
            if grounded:
                try:
                    result = self._ask_and_validate(provider, prompt, schema, temperature, prompt_name, True, 0)
                    self.last_model, self.last_searched = provider.model, True
                    return result
                except (TransientLLMError, LLMProviderError, ValidationError) as exc:
                    _no_search_until[_key(provider)] = time.monotonic() + SEARCH_BACKOFF_SECONDS
                    log.warning("LLM %s: search failed for %s, asking without search: %s", _key(provider),
                                prompt_name, exc)
            try:
                result = self._ask_and_validate(provider, prompt, schema, temperature, prompt_name, False, retries)
                self.last_model, self.last_searched = provider.model, False
                return result
            except TransientLLMError as exc:
                _cooldown_until[_key(provider)] = time.monotonic() + settings.LLM_COOLDOWN_SECONDS
                log.warning("LLM %s busy for %s, trying the next one: %s", _key(provider), prompt_name, exc)
            except (LLMProviderError, ValidationError) as exc:
                log.warning("LLM %s failed for %s: %s", _key(provider), prompt_name, exc)
        raise AppError("llm_unavailable", "The AI service is unavailable right now. Please try again.", 503)

    def _ask_and_validate(self, provider, prompt: str, schema: type[T], temperature: float, prompt_name: str,
                          search: bool, retries: int) -> T:
        text = self._ask(provider, prompt, schema, temperature, prompt_name, search, retries)
        try:
            return schema.model_validate_json(_strip_fences(text))
        except ValidationError as first_error:
            repair = (
                f"{prompt}\n\nYour previous answer was not valid for the required JSON schema.\n"
                f"Validation errors:\n{first_error}\nReturn corrected JSON only."
            )
            text = self._ask(provider, repair, schema, temperature, prompt_name, False, 0)
            return schema.model_validate_json(_strip_fences(text))  # a second failure propagates -> next provider

    def _ask(self, provider, prompt: str, schema: type[BaseModel], temperature: float, prompt_name: str,
             search: bool, retries: int) -> str:
        for attempt in range(retries + 1):
            start = time.perf_counter()
            try:
                result = provider.generate_json(prompt, schema, temperature, prompt_name, search=search)
            except TransientLLMError as exc:
                self._log_call(provider, prompt_name, start, ok=False, error=_reason(exc))
                if attempt == retries:
                    raise
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            except Exception as exc:
                self._log_call(provider, prompt_name, start, ok=False, error=_reason(exc))
                raise
            self._log_call(provider, prompt_name, start, ok=True, tokens=(result.input_tokens, result.output_tokens))
            return result.text
        raise AssertionError("unreachable")

    def _log_call(self, provider, prompt_name, start, ok, error=None, tokens=(None, None)) -> None:
        if self.db is None:
            return
        try:
            self.db.log("llm_calls", {
                "user_id": self.user_id,
                "purpose": prompt_name,
                "provider": provider.name,
                "model": provider.model,
                "prompt_version": PROMPT_VERSIONS[prompt_name],
                "input_tokens": tokens[0],
                "output_tokens": tokens[1],
                "latency_ms": int((time.perf_counter() - start) * 1000),
                "ok": ok,
                "error": error,
            })
        except Exception:  # logging must never break the request
            log.exception("could not write llm_calls row")


def get_llm(db: Database | None, user_id: str | None) -> LLMClient:
    if ai_blocked() or is_demo_user(user_id):
        raise AppError("demo_ai_off", AI_OFF_MESSAGE, 403)
    if settings.LLM_PROVIDER == "fake":
        from app.llm.fake_responses import default_responder

        return LLMClient([FakeProvider(default_responder)], db, user_id)

    providers = []
    timeout, thinking = settings.LLM_TIMEOUT_SECONDS, settings.LLM_THINKING_LEVEL
    if settings.GEMINI_API_KEY:
        for model in dict.fromkeys(m for m in (settings.LLM_PRIMARY_MODEL, settings.LLM_SECONDARY_MODEL) if m):
            providers.append(GeminiProvider(settings.GEMINI_API_KEY, model, timeout, thinking))
    if settings.GROQ_API_KEY:
        providers.append(GroqProvider(settings.GROQ_API_KEY, settings.LLM_FALLBACK_MODEL, timeout))
    if not providers:
        raise AppError("llm_not_configured", "No LLM API key configured on the server", 500)
    return LLMClient(providers, db, user_id)


def configured_models() -> list[str]:
    """Which models this server will try, in order (shown on /health; never the keys)."""
    if settings.LLM_PROVIDER == "fake":
        return ["fake"]
    models = []
    if settings.GEMINI_API_KEY:
        models += list(dict.fromkeys(m for m in (settings.LLM_PRIMARY_MODEL, settings.LLM_SECONDARY_MODEL) if m))
    if settings.GROQ_API_KEY:
        models.append(settings.LLM_FALLBACK_MODEL)
    return models


def _strip_fences(text: str) -> str:
    """Grounded answers sometimes come wrapped in ```json fences; the schema check wants bare JSON."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return text.strip()
