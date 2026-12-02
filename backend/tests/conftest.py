import os
import sys

# Make `app` and `modules` importable when pytest is run from backend/.
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_llm_cooldowns():
    """A model marked busy in one test must not be skipped in the next."""
    from app.llm.client import reset_cooldowns

    reset_cooldowns()
    yield
