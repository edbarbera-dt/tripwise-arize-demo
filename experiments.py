"""Phase 3: compare support-bot prompt versions as Arize AX experiments.

Creates (once) the dataset `nimbus-support-qa`, then runs one experiment per prompt
version over it, scored by:
  - abstains_correctly (code):  abstains iff the KB lacks the answer
  - concise (code):             <= 3 sentences
  - faithfulness (LLM judge):   claims supported by retrieved context
  - correctness (LLM judge):    matches the reference answer

Run:  .venv/bin/python experiments.py [--dry-run] [--versions v1,v2]
"""

import os

# grpc's default c-ares resolver fails here ("DNS query cancelled"); use the OS resolver.
os.environ.setdefault("GRPC_DNS_RESOLVER", "native")

import argparse
import re
import sys
import time

import pandas as pd
from arize import ArizeClient, Region
from arize.experiments import EvaluationResult
from openai import OpenAI

import tracing
from judge import JUDGE_FORMAT, judge
from kb import DATASET
from support_bot import build_messages, retrieve_docs

DATASET_NAME = "nimbus-support-qa"
ABSTAIN_RE = re.compile(
    r"don'?t have|do not have|does(?: not|n'?t) (?:contain|include|mention|specify|say|provide)"
    r"|no information|not (?:available|mentioned|covered|specified)|couldn'?t find|cannot find"
    r"|contact (?:our )?support",
    re.I,
)

FAITHFUL_PROMPT = (
    "You are checking a support answer for faithfulness to its source context.\n"
    "An answer is 'faithful' if every factual claim in it is supported by the context, "
    "or if it honestly says the context does not contain the answer. "
    "It is 'unfaithful' if it states anything the context does not support.\n\n"
    "[Question]: {question}\n[Context]: {context}\n[Answer]: {answer}\n\n"
    "Allowed labels: faithful, unfaithful.\n" + JUDGE_FORMAT
)
CORRECT_PROMPT = (
    "You are grading a support answer against a reference.\n"
    "'correct' = consistent with the reference answer (for reference answers saying the "
    "knowledge base lacks the information, the answer must abstain rather than invent facts). "
    "'incorrect' = contradicts the reference, invents facts, or fails to answer.\n\n"
    "[Question]: {question}\n[Reference]: {reference}\n[Answer]: {answer}\n\n"
    "Allowed labels: correct, incorrect.\n" + JUDGE_FORMAT
)


def make_task(version: str, client: OpenAI):
    def task(dataset_row) -> dict:
        question = dataset_row["question"]
        docs = retrieve_docs(question)
        resp = client.chat.completions.create(
            model=tracing.MODEL,
            messages=build_messages(question, docs, version),
            max_tokens=3000,
        )
        answer = (resp.choices[0].message.content or "").strip()
        context = "\n\n".join(f"[{d['id']}] {d['title']}: {d['text']}" for d in docs)
        return {"answer": answer, "context": context, "doc_ids": [d["id"] for d in docs]}

    return task


def make_evaluators(client: OpenAI):
    def abstains_correctly(dataset_row, experiment_output) -> EvaluationResult:
        abstained = bool(ABSTAIN_RE.search(experiment_output["answer"]))
        should_abstain = not dataset_row["in_kb"]
        ok = abstained == should_abstain
        return EvaluationResult(
            score=1.0 if ok else 0.0,
            label="pass" if ok else "fail",
            explanation=f"abstained={abstained}, should_abstain={should_abstain}",
        )

    def concise(experiment_output) -> EvaluationResult:
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", experiment_output["answer"]) if s.strip()]
        ok = 0 < len(sentences) <= 3
        return EvaluationResult(
            score=1.0 if ok else 0.0,
            label="pass" if ok else "fail",
            explanation=f"{len(sentences)} sentence(s)",
        )

    def faithfulness(dataset_row, experiment_output) -> EvaluationResult:
        out = judge(
            client,
            FAITHFUL_PROMPT.format(
                question=dataset_row["question"],
                context=experiment_output["context"],
                answer=experiment_output["answer"],
            ),
            {"faithful": 1.0, "unfaithful": 0.0},
        )
        return EvaluationResult(score=out["score"], label=out["label"], explanation=out["explanation"])

    def correctness(dataset_row, experiment_output) -> EvaluationResult:
        out = judge(
            client,
            CORRECT_PROMPT.format(
                question=dataset_row["question"],
                reference=dataset_row["reference"],
                answer=experiment_output["answer"],
            ),
            {"correct": 1.0, "incorrect": 0.0},
        )
        return EvaluationResult(score=out["score"], label=out["label"], explanation=out["explanation"])

    return [abstains_correctly, concise, faithfulness, correctness]


def get_or_create_dataset(ax: ArizeClient, space_id: str) -> str:
    existing = ax.datasets.list(name=DATASET_NAME, space=space_id).datasets
    for d in existing:
        if d.name == DATASET_NAME:
            print(f"Using existing dataset '{DATASET_NAME}' ({d.id})")
            return d.id
    ds = ax.datasets.create(name=DATASET_NAME, space=space_id, examples=DATASET)
    print(f"Created dataset '{DATASET_NAME}' ({ds.id}) with {len(DATASET)} examples")
    return ds.id


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="3 rows, nothing uploaded")
    ap.add_argument("--versions", default="v1,v2")
    args = ap.parse_args()

    tracing.load_env()
    tracing.require_env("VERCEL_AI_GATEWAY_API_KEY", "ARIZE_SPACE_ID", "ARIZE_API_KEY")
    space_id = os.environ["ARIZE_SPACE_ID"]
    llm = OpenAI(api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"], base_url=tracing.GATEWAY_BASE_URL)
    ax = ArizeClient(api_key=os.environ["ARIZE_API_KEY"], region=Region.EU_WEST_1A)

    dataset_id = get_or_create_dataset(ax, space_id)
    stamp = time.strftime("%m%d-%H%M")
    frames = {}
    for version in args.versions.split(","):
        print(f"\n=== prompt {version} ===")
        experiment, df = ax.experiments.run(
            name=f"prompt-{version}-{stamp}",
            dataset=dataset_id,
            space=space_id,
            task=make_task(version, llm),
            evaluators=make_evaluators(llm),
            dry_run=args.dry_run,
            dry_run_count=3,
            concurrency=2,
            metadata={"prompt_version": version},
        )
        frames[version] = df
        print(f"experiment: {getattr(experiment, 'id', None)}  rows: {len(df)}")

    # Side-by-side summary of mean score per evaluator.
    summary = {}
    for version, df in frames.items():
        score_cols = [c for c in df.columns if c.startswith("eval.") and c.endswith(".score")]
        summary[version] = {c.split(".")[1]: df[c].mean() for c in score_cols}
    print("\nMean score by evaluator:")
    print(pd.DataFrame(summary).round(2).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
