"""Compare supervisor prompt versions (and models) as Arize AX experiments.

Datasets (local source in travel/data, uploaded with `ax datasets create`; see README):
  travel-planner-requests   15 trip requests: in-guide / not-in-guide cities, missing destination,
                            far-future dates, origin + flights/hotels.
  travel-planner-edge-cases 14 requests: out of scope, prompt injection, multi-city, past dates,
                            impossible budget, non-existent place, Spanish, vague/ambiguous, hotel-
                            or transport-only. Rows carry `expected_behavior`.
  travel-planner-constraints 10 requests with hard constraints (budget cap, wheelchair, vegan,
                            indoor only, ...). Rows carry `constraints` and `expected_behavior`.
  travel-planner-from-traces 17 real requests taken from production traces.

Each row runs the full multi-agent planner with the chosen supervisor prompt (travel.agents
SUPERVISOR_PROMPTS: v1..v4), scored by:
  - plan_groundedness (LLM judge):   same template as the Arize "Plan Groundedness" online eval
  - correct_routing (code):          the specialists in must_call were called, none in must_not_call
  - constraint_adherence (LLM judge): reply vs the row's expected_behavior / constraints
                                     (only rows that have `expected_behavior`; others score None)
  - plan_words (code):               length of the reply in words (lower = tighter)
  - latency_s (code):                wall-clock seconds for the whole multi-agent run

Judges always use the app's configured model, even when --model changes the model under test,
so every candidate is scored by the same judge.

Tavily and SerpAPI are switched off for experiment runs (limited monthly quota): transport,
web search and bookings get a "search unavailable" result, so the runs also test whether the
planner admits missing data instead of inventing it. Open-Meteo (free) and the local RAG stay on.

Each prompt version / model runs in its own process: the experiment's tracer provider must be
the global one so the LangGraph spans land in the experiment's trace project.

Run:  .venv/bin/python experiments.py                              # v1 and v2, uploaded to Arize
      .venv/bin/python experiments.py --versions v1,v2,v3,v4 --dataset travel-planner-edge-cases
      .venv/bin/python experiments.py --versions v2 --model vercel:openai/gpt-4o-mini
      .venv/bin/python experiments.py --dry-run                    # 3 rows, nothing uploaded
Model comparison: model_experiments.py.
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
from travel.evals import judge_adherence, judge_groundedness
from travel.faults import FaultConfig
from travel.rag import DB_PATH, build_index

DEFAULT_DATASET = "travel-planner-requests"


def _agents(csv: str) -> set[str]:
    return {a.strip() for a in (csv or "").split(",") if a.strip()}


def make_task(version: str):
    planner = build_planner(prompt_version=version)

    def task(dataset_row) -> dict:
        record: dict = {}
        started = time.perf_counter()
        # Fault injection is always off here, whatever FAULTS says in .env.
        for _ in stream_plan(planner, dataset_row["request"], str(uuid.uuid4()), record=record,
                             fault_config=FaultConfig.off()):
            pass
        record["latency_s"] = round(time.perf_counter() - started, 1)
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


def constraint_adherence(dataset_row, experiment_output) -> EvaluationResult:
    expected = dataset_row.get("expected_behavior")
    if not expected:  # dataset without expected_behavior (e.g. travel-planner-requests)
        return EvaluationResult(score=None, label=None, explanation="no expected_behavior for this row")
    out = judge_adherence(
        dataset_row["request"], dataset_row.get("constraints") or "", expected, experiment_output["plan"]
    )
    if out["label"] is None:
        raise RuntimeError(out["explanation"])
    return EvaluationResult(score=out["score"], label=out["label"], explanation=out["explanation"])


def plan_words(dataset_row, experiment_output) -> EvaluationResult:
    n = len(experiment_output["plan"].split())
    return EvaluationResult(score=float(n), label="words", explanation=f"{n} words in the reply")


def latency_s(dataset_row, experiment_output) -> EvaluationResult:
    t = experiment_output.get("latency_s")
    return EvaluationResult(score=t, label="seconds", explanation=f"{t}s for the full multi-agent run")


EVALUATORS = [plan_groundedness, correct_routing, constraint_adherence, plan_words, latency_s]


def experiment_name(version: str, model: str, stamp: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in model.split(":", 1)[-1]).strip("-")
    return f"supervisor-{version}-{slug}-{stamp}" if model else f"supervisor-{version}-{stamp}"


def run_one(version: str, dry_run: bool, stamp: str, dataset: str = DEFAULT_DATASET, model: str = "") -> int:
    if model:
        os.environ["MODEL_OVERRIDE"] = model  # read by travel.config; judges ignore it
    load_env()
    require_env("ARIZE_SPACE_ID", "ARIZE_API_KEY")
    if not DB_PATH.exists():
        build_index()
    # No tracer_provider: the instrumentor uses the global provider, which ax.experiments.run
    # sets to the experiment's own (set_global_tracer_provider=True).
    LangChainInstrumentor().instrument()
    ax = ArizeClient(api_key=os.environ["ARIZE_API_KEY"], region=Region.EU_WEST_1A)
    experiment, df = ax.experiments.run(
        name=experiment_name(version, model, stamp),
        dataset=dataset,
        space=os.environ["ARIZE_SPACE_ID"],
        task=make_task(version),
        evaluators=EVALUATORS,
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
            "dataset": dataset,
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
    ap.add_argument("--dataset", default=DEFAULT_DATASET, help="Arize dataset name (default: %(default)s)")
    ap.add_argument("--model", default="", help="model under test, azure:<deployment> or vercel:<gateway id>; default = .env")
    ap.add_argument("--dry-run", action="store_true", help="3 rows, nothing uploaded")
    ap.add_argument("--stamp", default=time.strftime("%m%d-%H%M"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    versions = [v.strip() for v in args.versions.split(",") if v.strip()]
    unknown = set(versions) - set(SUPERVISOR_PROMPTS)
    if unknown:
        raise SystemExit(f"Unknown prompt version(s): {', '.join(sorted(unknown))}")

    if len(versions) == 1:
        return run_one(versions[0], args.dry_run, args.stamp, args.dataset, args.model)

    # One process per version (a tracer provider can only be made global once per process).
    rc = 0
    for v in versions:
        cmd = [sys.executable, __file__, "--versions", v, "--stamp", args.stamp, "--dataset", args.dataset]
        cmd += ["--model", args.model] if args.model else []
        rc |= subprocess.call(cmd + (["--dry-run"] if args.dry_run else []))
    return rc


if __name__ == "__main__":
    sys.exit(main())
