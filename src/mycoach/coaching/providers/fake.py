"""Fake provider: canned coaching replies, for dev-safe mode (#301). Calls nothing.

Each coaching operation has one canned reply in ``fake_replies/<operation>.json``
that passes the same validation as a real reply. The operation is read from the
strict response schema the engine sends, which is named after it; the gym
adjustment is the one operation sent without a schema.
"""

from __future__ import annotations

import logging
from importlib import resources

from mycoach.coaching.llm_client import LLMClient, LLMResponse
from mycoach.coaching.prompt_builder import Operation
from mycoach.coaching.strict_schema import ResponseSchema

logger = logging.getLogger(__name__)

FAKE_MODEL = "fake"

# The one operation whose answer has no strict schema (``coach_notes=False``).
_UNSCHEMED_OPERATION = Operation.GYM_ADJUSTMENT


def canned_reply(operation: Operation) -> str:
    """The canned JSON answer for ``operation``."""
    return (
        resources.files(__package__)
        .joinpath("fake_replies", f"{operation.value}.json")
        .read_text(encoding="utf-8")
    )


class FakeLLMClient(LLMClient):
    """An LLM client that answers every call with the operation's canned reply."""

    provider_name = "fake"
    # Nothing is spent, so the evals harness needs no --allow-paid for it.
    billing = "free-tier"

    def call(
        self,
        *,
        system: str,
        user_message: str,
        model: str | None = None,
        max_tokens: int = 4096,
        response_schema: ResponseSchema | None = None,
    ) -> LLMResponse:
        operation = Operation(response_schema.name) if response_schema else _UNSCHEMED_OPERATION
        logger.info("Fake LLM call: canned %s reply", operation.value)
        return LLMResponse(
            content=canned_reply(operation),
            model=model or FAKE_MODEL,
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            estimated_cost_usd=0.0,
            stop_reason="end_turn",
            billing=self.billing,
        )

    @property
    def daily_model(self) -> str:
        return FAKE_MODEL

    @property
    def weekly_model(self) -> str:
        return FAKE_MODEL
