"""Compare supervisor prompt versions as Arize AX experiments.

Dataset `travel-planner-requests` (15 trip requests, source travel/data/experiment_requests.json,
created with `ax datasets create`): in-guide cities, cities outside the guide, missing
destination, far-future dates, and requests with an origin / flights / hotels.

Each row runs the full multi-agent planner with the chosen supervisor prompt (travel.agents
SUPERVISOR_PROMPTS), scored by:
  - plan_groundedness (LLM judge): same template as the Arize "Plan Groundedness" online eval
  - correct_routing (code):        the specialists in must_call were called, none in must_not_call

Tavily and SerpAPI are switched off for experiment runs (limited monthly quota): transport,
web search and bookings get a "search unavailable" result, so the runs also test whether the
planner admits missing data instead of inventing it. Open-Meteo (free) and the local RAG stay on.

Each prompt version runs in its own process: the experiment's tracer provider must be the
global one so the LangGraph spans land in the experiment's trace project.

Run:  .venv/bin/python experiments.py                  # v1 and v2, uploaded to Arize
      .venv/bin/python experiments.py --versions v2    # one version
      .venv/bin/python experiments.py --dry-run        # 3 rows, nothing uploaded
"""

import os

# Paid search off for experiments (set before load_env, which never overrides).
os.environ["TAVILY_API_KEY"] = ""
os.environ["SERPAPI_KEY"] = ""
# grpc's default c-ares resolver fails here ("DNS query cancelled"); use the OS resolver.
os.environ.setdefault("GRPC_DNS_RESOLVER", "native")

import argparse
import subprocess
import sys
import time
import uuid

from arize import ArizeClient, Region
from arize.experiments import EvaluationResult
from openinference.instrumentation.langchain import LangChainInstrumentor

from travel.agents import SUPERVISOR_PROMPTS, build_planner, stream_plan
from travel.config import load_env, model_name, provider, require_env
from travel.evals import judge_groundedness
from travel.rag import DB_PATH, build_index

DATASET_NAME = "travel-planner-requests"


def _agents(csv: str) -> set[str]:
    return {a.strip() for a in (csv or "").split(",") if a.strip()}


def make_task(version: str):
    planner = build_planner(prompt_version=version)

    def task(dataset_row) -> dict:
        record: dict = {}
        for _ in stream_plan(planner, dataset_row["request"], str(uuid.uuid4()), record=record):
            pass
        return record

    return task


def plan_groundedness(dataset_row, experiment_output) -> EvaluationResult:
    out = judge_groundedness(
        dataset_row["request"], experiment_output["briefs"], experiment_output["plan"]
    )
    if out["label"] is None:
        raise RuntimeError(out["explanation"])  # shows as an evaluator error, not a fake score
    return EvaluationResult(score=out["score"], label=out["label"], explanation=out["explanation"])


def correct_routing(dataset_row, experiment_output) -> EvaluationResult:
    called = set(experiment_output["agents_called"])
    missing = _agents(dataset_row["must_call"]) - called
    extra = _agents(dataset_row["must_not_call"]) & called
    ok = not missing and not extra
    problems = [f"missing {', '.join(sorted(missing))}"] if missing else []
    problems += [f"should not call {', '.join(sorted(extra))}"] if extra else []
    return EvaluationResult(
        score=1.0 if ok else 0.0,
        label="correct" if ok else "incorrect",
        explanation=f"called: {', '.join(sorted(called)) or 'none'}"
        + (f" ({'; '.join(problems)})" if problems else ""),
    )


def run_one(version: str, dry_run: bool, stamp: str) -> int:
    load_env()
    require_env("ARIZE_SPACE_ID", "ARIZE_API_KEY")
    if not DB_PATH.exists():
        build_index()
    # No tracer_provider: the instrumentor uses the global provider, which ax.experiments.run
    # sets to the experiment's own (set_global_tracer_provider=True).
    LangChainInstrumentor().instrument()
    ax = ArizeClient(api_key=os.environ["ARIZE_API_KEY"], region=Region.EU_WEST_1A)
    experiment, df = ax.experiments.run(
        name=f"supervisor-{version}-{stamp}",
        dataset=DATASET_NAME,
        space=os.environ["ARIZE_SPACE_ID"],
        task=make_task(version),
        evaluators=[plan_groundedness, correct_routing],
        dry_run=dry_run,
        dry_run_count=3,
        concurrency=3,
        timeout=300,
        set_global_tracer_provider=True,
        metadata={
            "prompt_version": version,
            "llm_provider": provider(),
            "model": model_name(),
            "live_search": "off",
        },
    )
    score_cols = [c for c in df.columns if c.startswith("eval.") and c.endswith(".score")]
    print(f"\n=== supervisor {version}: experiment {getattr(experiment, 'id', None)}, {len(df)} runs")
    for c in score_cols:
        print(f"  {c.split('.')[1]:20} mean {df[c].mean():.2f}  (n={df[c].notna().sum()})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--versions", default="v1,v2", help=f"comma-separated, from {sorted(SUPERVISOR_PROMPTS)}")
    ap.add_argument("--dry-run", action="store_true", help="3 rows, nothing uploaded")
    ap.add_argument("--stamp", default=time.strftime("%m%d-%H%M"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    versions = [v.strip() for v in args.versions.split(",") if v.strip()]
    unknown = set(versions) - set(SUPERVISOR_PROMPTS)
    if unknown:
        raise SystemExit(f"Unknown prompt version(s): {', '.join(sorted(unknown))}")

    if len(versions) == 1:
        return run_one(versions[0], args.dry_run, args.stamp)

    # One process per version (a tracer provider can only be made global once per process).
    rc = 0
    for v in versions:
        cmd = [sys.executable, __file__, "--versions", v, "--stamp", args.stamp]
        rc |= subprocess.call(cmd + (["--dry-run"] if args.dry_run else []))
    return rc


if __name__ == "__main__":
    sys.exit(main())
