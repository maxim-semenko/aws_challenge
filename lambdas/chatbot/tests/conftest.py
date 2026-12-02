import sys
from pathlib import Path

# Same import layout as the packaged zip: the function module and the shared helpers are top-level modules.
# lambdas/shared/tests holds the shared test doubles (bedrock_stub); it is never packaged.
FUNCTION_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FUNCTION_DIR.parent / "shared" / "tests"))
sys.path.insert(0, str(FUNCTION_DIR.parent / "shared"))
sys.path.insert(0, str(FUNCTION_DIR))


import pytest  # noqa: E402

import envelope  # noqa: E402  (lambdas/shared/tests: spec 14 line checker)


@pytest.fixture(autouse=True)
def log_lines(monkeypatch):
    """AC-14.1, AC-14.4: every line any test of this function writes through obs.emit is checked against spec 14."""
    checker = envelope.install(monkeypatch, "chatbot")
    yield checker
    checker.assert_clean()
