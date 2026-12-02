import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.embeddings import HashingEmbedder  # noqa: E402
from app.llm import ChatMessage, LLMError, LLMProvider  # noqa: E402
from app.service import BankAssistService  # noqa: E402

KB = Path(__file__).resolve().parents[2] / "knowledge_base" / "source"


class FakeLLM(LLMProvider):
    """Scriptable LLM used to test generation-side logic deterministically."""

    name = "fake"
    model = "fake-model"

    def __init__(self, reply: str = "The minimum amount is RM 5,000 [S1].", fail: bool = False):
        self.reply = reply
        self.fail = fail
        self.calls: list[list[ChatMessage]] = []

    def generate(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise LLMError("simulated outage")
        # the query-rewrite call has a different system prompt
        if "Rewrite the user's latest question" in messages[0].content:
            return "rewritten standalone query about bank guarantee minimum amount"
        return self.reply


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings()
    s.data_dir = tmp_path
    s.kb_dir = KB
    # The hashing embedder is not semantic, so use permissive gates in unit tests;
    # gate calibration is measured separately by eval/run_eval.py with the real model.
    s.min_relevance = 0.05
    s.high_relevance = 0.99
    s.min_coverage = 0.5
    return s


def make_service(settings: Settings, llm: LLMProvider | None = None) -> BankAssistService:
    svc = BankAssistService(settings, HashingEmbedder(), llm, db=Database(settings.db_path))
    svc.seed_knowledge_base()
    return svc


@pytest.fixture
def service(settings) -> BankAssistService:
    return make_service(settings)
