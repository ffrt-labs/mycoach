"""Put the golden cases in their Langfuse datasets (#226).

``golden_cases.json`` holds dataset items whose acceptance is about what the
model writes: the input is a prompt variable map, the ``expected_output`` the
expectations ``evals.expectations`` scores. Each item keeps its case name as
its Langfuse id, so seeding again updates it in place, and other items in the
dataset are left alone. The file is written from ``tests/test_evals/golden_cases.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mycoach.evals.harness import operation_for_dataset

if TYPE_CHECKING:
    from langfuse import Langfuse

GOLDEN_CASES_PATH = Path(__file__).with_name("golden_cases.json")


@dataclass(frozen=True)
class GoldenCase:
    id: str
    dataset: str
    input: dict[str, str]
    expected_output: dict[str, Any]
    metadata: dict[str, Any]


def load_golden_cases(path: Path = GOLDEN_CASES_PATH) -> list[GoldenCase]:
    cases = [GoldenCase(**raw) for raw in json.loads(path.read_text(encoding="utf-8"))]
    for case in cases:
        operation_for_dataset(case.dataset)  # a dataset the harness can run
    return cases


def seed_golden_cases(client: Langfuse, cases: list[GoldenCase]) -> list[str]:
    """Upsert each case into its dataset, creating the dataset if missing;
    returns the ids written."""
    from langfuse.api import NotFoundError

    for dataset in sorted({c.dataset for c in cases}):
        try:
            client.api.datasets.get(dataset)
        except NotFoundError:
            client.create_dataset(name=dataset, description="Golden coaching cases (docs/evals.md)")
    for case in cases:
        client.create_dataset_item(
            dataset_name=case.dataset,
            id=case.id,
            input=case.input,
            expected_output=case.expected_output,
            metadata=case.metadata,
        )
    return [c.id for c in cases]
