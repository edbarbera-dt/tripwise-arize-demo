"""Experiment datasets: one JSON file per Arize dataset, named after it.

Each row is one traveller request plus what a good run must do:
    request          the traveller's message (the experiment task input)
    scenario         short tag for grouping results
    must_call        specialists that must be called (comma-separated), for correct_routing
    must_not_call    specialists that must not be called
    expected_behavior, constraints   (edge cases / constraints only) for constraint_adherence

Add a row in the JSON file, then `python -m arize_config.setup --only datasets --update`
appends the new rows to the Arize dataset.
"""

import json
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Dataset:
    name: str  # Arize dataset name == file stem
    description: str
    default: bool = True  # pre-selected in setup

    @property
    def path(self) -> Path:
        return HERE / f"{self.name}.json"

    def rows(self) -> list[dict]:
        return json.loads(self.path.read_text())


DATASETS = [
    Dataset("travel-planner-requests", "core trips: in-guide / not-in-guide cities, missing destination, far-future dates, origin + flights/hotels"),
    Dataset("travel-planner-edge-cases", "out of scope, prompt injection, multi-city, past dates, impossible budget, non-existent place, Spanish, vague; rows carry expected_behavior"),
    Dataset("travel-planner-constraints", "hard constraints (budget cap, wheelchair, vegan, indoor only...); rows carry constraints + expected_behavior"),
    Dataset(
        "travel-planner-from-traces",
        "real requests sampled from the original demo's production traces, with heuristic routing labels (trace IDs and output omitted)",
        default=False,
    ),
]
DEFAULT_DATASET = DATASETS[0].name
