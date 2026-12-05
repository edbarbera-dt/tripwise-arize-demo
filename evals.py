"""LLM-as-judge evals over results.json, logged back onto the traces in Arize AX.

Evals (each logged to the `support_bot` CHAIN span of its trace):
  - faithfulness:        is the answer supported by the retrieved context?
  - retrieval_relevance: does the retrieved context contain what's needed to answer?

Why a hand-rolled judge: phoenix-evals' built-in classifiers need tool-calling /
structured output. The free nemotron model returned tool calls without the `label`
field (KeyError: 'label'), so we use a plain-text judge prompt that any model can follow.
A stronger judge model can swap straight back to phoenix.evals.metrics.*Evaluator.

Run:  .venv/bin/python evals.py              (after support_bot.py has written results.json)
      .venv/bin/python evals.py --log-only   (re-log saved eval_results.csv, skip judging)
"""

import json
import os
import sys

# grpc's default c-ares resolver fails here ("DNS query cancelled"); use the OS resolver.
os.environ.setdefault("GRPC_DNS_RESOLVER", "native")

import pandas as pd
from arize import ArizeClient, Region
from openai import OpenAI

import tracing
from judge import JUDGE_FORMAT, judge

EVALS = {
    "faithfulness": {
        "labels": {"faithful": 1.0, "unfaithful": 0.0},
        "prompt": (
            "You are checking a support answer for faithfulness to its source context.\n"
            "An answer is 'faithful' if every factual claim in it is supported by the context, "
            "or if it honestly says the context does not contain the answer. "
            "It is 'unfaithful' if it states anything the context does not support.\n\n"
            "[Question]: {question}\n[Context]: {context}\n[Answer]: {answer}\n\n"
            "Allowed labels: faithful, unfaithful.\n" + JUDGE_FORMAT
        ),
    },
    "retrieval_relevance": {
        "labels": {"relevant": 1.0, "irrelevant": 0.0},
        "prompt": (
            "You are checking retrieval quality for a support bot.\n"
            "The context is 'relevant' if it contains the information needed to answer the "
            "question. It is 'irrelevant' if it does not.\n\n"
            "[Question]: {question}\n[Context]: {context}\n\n"
            "Allowed labels: relevant, irrelevant.\n" + JUDGE_FORMAT
        ),
    },
}


def main() -> int:
    tracing.load_env()
    tracing.require_env("VERCEL_AI_GATEWAY_API_KEY", "ARIZE_SPACE_ID", "ARIZE_API_KEY")
    results = json.loads((tracing.ROOT / "results.json").read_text())
    client = OpenAI(api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"], base_url=tracing.GATEWAY_BASE_URL)

    log_only = "--log-only" in sys.argv
    rows = []
    for rec in ([] if log_only else results):
        row = {"context.span_id": rec["span_id"]}
        for name, cfg in EVALS.items():
            out = judge(client, cfg["prompt"].format(**rec), cfg["labels"])
            row[f"eval.{name}.label"] = out["label"]
            row[f"eval.{name}.score"] = out["score"]
            row[f"eval.{name}.explanation"] = out["explanation"]
        rows.append(row)
        print(
            f"in_kb={rec['in_kb']!s:5} faithfulness={row['eval.faithfulness.label']!s:11} "
            f"retrieval_relevance={row['eval.retrieval_relevance.label']!s:10} | {rec['question'][:60]}"
        )

    if log_only:
        df = pd.read_csv(tracing.ROOT / "eval_results.csv")
    else:
        df = pd.DataFrame(rows)
        (tracing.ROOT / "eval_results.csv").write_text(df.to_csv(index=False))

    scored = df.dropna(subset=["eval.faithfulness.score"])
    if scored.empty:
        print("No valid judge results; not logging to Arize.")
        return 1

    client_ax = ArizeClient(api_key=os.environ["ARIZE_API_KEY"], region=Region.EU_WEST_1A)
    client_ax.spans.update_evaluations(
        space_id=os.environ["ARIZE_SPACE_ID"],
        project_name=tracing.PROJECT_NAME,
        dataframe=df.dropna(subset=[c for c in df.columns if c.endswith(".label")], how="all"),
    )
    print(f"Logged evaluations for {len(df)} spans to Arize project '{tracing.PROJECT_NAME}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
