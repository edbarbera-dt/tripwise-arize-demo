"""Compare models on the same planner, prompt and dataset as Arize AX experiments.

Holds the supervisor prompt version and the dataset fixed and changes only the model that runs
the supervisor and all four specialists. Each model runs in its own process (prompt_versions
--model), and every model is scored by the same judge: the app's configured model, never the
model under test (MODEL_OVERRIDE only affects the agents).

Beyond answer quality (plan_groundedness, correct_routing, constraint_adherence) the plan_words
and latency_s evaluators show the cost side: longer replies and slower runs.

Model spec: azure:<Foundry deployment name>  or  vercel:<AI Gateway model id>
  azure:gpt-4.1-mini   azure:gpt-4.1   vercel:openai/gpt-4o-mini   vercel:nvidia/nemotron-3.5-lightning-free
The deployment / key for each provider must exist in .env. Default models: the one in .env plus the
Vercel nemotron model that was the app's previous default (needs VERCEL_AI_GATEWAY_API_KEY).

Run:  .venv/bin/python -m arize_config.experiments.models --dry-run
      .venv/bin/python -m arize_config.experiments.models --models azure:gpt-4.1-mini,azure:gpt-4.1 --prompt v2
      .venv/bin/python -m arize_config.experiments.models --dataset travel-planner-edge-cases --prompt v4
"""

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

from arize_config.datasets import DEFAULT_DATASET
from travel.config import VERCEL_MODEL, base_provider, load_env, model_name

ROOT = Path(__file__).resolve().parents[2]  # repo root, for `python -m` subprocesses
SCORE_RE = re.compile(r"^\s+(\w+)\s+mean\s+(-?[\d.]+)\s+\(n=(\d+)\)")


def default_models() -> list[str]:
    load_env()
    current = f"{base_provider()}:{model_name()}"
    previous = f"vercel:{VERCEL_MODEL}"
    return [current] if current == previous else [current, previous]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="", help="comma-separated model specs (default: .env model + vercel nemotron)")
    ap.add_argument("--prompt", default="v2", help="supervisor prompt version held fixed (default: %(default)s)")
    ap.add_argument("--dataset", default=DEFAULT_DATASET, help="Arize dataset name (default: %(default)s)")
    ap.add_argument("--dry-run", action="store_true", help="3 rows per model, nothing uploaded")
    args = ap.parse_args()
    models = [m.strip() for m in args.models.split(",") if m.strip()] or default_models()
    stamp = time.strftime("%m%d-%H%M")

    table: dict[str, dict[str, float]] = {}
    rc = 0
    for model in models:
        cmd = [
            sys.executable, "-m", "arize_config.experiments.prompt_versions",
            "--versions", args.prompt, "--model", model, "--dataset", args.dataset, "--stamp", stamp,
        ] + (["--dry-run"] if args.dry_run else [])
        print(f"\n##### {model}", flush=True)
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            print(line, end="", flush=True)
            m = SCORE_RE.match(line)
            if m:
                table.setdefault(model, {})[m.group(1)] = float(m.group(2))
        rc |= proc.wait()

    if table:
        cols = sorted({c for row in table.values() for c in row})
        print(f"\n=== model comparison: prompt {args.prompt}, dataset {args.dataset}")
        print(f"{'model':48}" + "".join(f"{c:>22}" for c in cols))
        for model, row in table.items():
            print(f"{model:48}" + "".join(f"{row.get(c, float('nan')):>22.2f}" for c in cols))
    return rc


if __name__ == "__main__":
    sys.exit(main())
