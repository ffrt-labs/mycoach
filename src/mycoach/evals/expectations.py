"""What a golden item says the model must or must not write (#226).

The code checks score whether an answer parsed; these score what it says. A
dataset item states them in its ``expected_output`` (see docs/evals.md), each
key optional, each scored only when present:

- ``absent``: phrases that must appear nowhere in the Coach notes
  (``avoids_phrases``);
- ``mentions``: groups of phrases; one string of the answer (a single Coach
  note) must hold a phrase from every group (``mentions``), so the words
  must be said together, not in unrelated notes;
- ``headline_figures``: the only completion figures (``4/5``, ``80%``) the
  headline may quote, i.e. the Completion line's (``headline_completion``).

Phrases match whole words, ignoring case and runs of whitespace. Only the
parsed answer's string values are searched, so field names never match. An
answer that did not parse fails every expectation: there is nothing to judge.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from langfuse import Evaluation

_FRACTION = re.compile(r"\b(\d+)\s*(?:/|of)\s*(\d+)\b", re.IGNORECASE)
_PERCENT = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list | tuple):
        for v in value:
            yield from _strings(v)


def _contains(text: str, phrase: str) -> bool:
    words = (re.escape(w) for w in phrase.split())
    return re.search(r"\b" + r"\s+".join(words) + r"\b", text, re.IGNORECASE) is not None


def _figures(text: str) -> set[str]:
    fractions = {f"{a}/{b}" for a, b in _FRACTION.findall(text)}
    percents = {f"{float(p):g}%" for p in _PERCENT.findall(text)}
    return fractions | percents


def _avoids(text: str, phrases: Sequence[str]) -> bool:
    return not any(_contains(text, p) for p in phrases)


def _mentions(texts: Sequence[str], groups: Sequence[Sequence[str]]) -> bool:
    return any(all(any(_contains(t, p) for p in group) for group in groups) for t in texts)


def _headline_completion(parsed: Any, allowed: Sequence[str]) -> bool:
    headline = parsed.get("headline") if isinstance(parsed, Mapping) else None
    summary = headline.get("summary", "") if isinstance(headline, Mapping) else ""
    return _figures(summary) <= _figures(" ".join(allowed))


def expectation_evaluator(
    *, output: Mapping[str, Any], expected_output: Any = None, **_: Any
) -> list[Evaluation]:
    """The item's stated expectations as BOOLEAN scores (1/0); none when it states none."""
    if not isinstance(expected_output, Mapping):
        return []
    parsed = output.get("parsed")
    texts = list(_strings(parsed))
    text = "\n".join(texts)
    checks = {
        "avoids_phrases": ("absent", lambda v: _avoids(text, v)),
        "mentions": ("mentions", lambda v: _mentions(texts, v)),
        "headline_completion": ("headline_figures", lambda v: _headline_completion(parsed, v)),
    }
    return [
        Evaluation(
            name=name,
            value=1.0 if parsed is not None and check(expected_output[key]) else 0.0,
            data_type="BOOLEAN",
        )
        for name, (key, check) in checks.items()
        if key in expected_output
    ]
