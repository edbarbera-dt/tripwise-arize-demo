"""Nimbus Drive support bot: retrieve from a tiny KB, answer with an LLM via Vercel AI Gateway.

Trace shape in Arize AX:
  support_bot (CHAIN)
  ├── retrieve (RETRIEVER)   <- documents + scores
  └── ChatCompletion (LLM)   <- auto-instrumented OpenAI call

Run:  .venv/bin/python support_bot.py         (writes results.json for evals.py)
"""

import json
import os
import re
import sys
from collections import Counter

from openai import OpenAI
from openinference.semconv.trace import (
    DocumentAttributes,
    SpanAttributes,
)
from opentelemetry.trace import Status, StatusCode

import tracing
from kb import DOCS, QUESTIONS

# Prompt versions compared in experiments.py. v1 is the baseline; v2 adds grounding rules.
PROMPTS = {
    "v1": (
        "You are a customer support assistant for Nimbus Drive, a cloud storage product. "
        "Use the provided context to answer the customer's question. "
        "Keep the answer to 2-3 sentences."
    ),
    "v2": (
        "You are a customer support assistant for Nimbus Drive, a cloud storage product. "
        "Answer ONLY from the provided context. Do not use outside knowledge, guess, or "
        "infer details the context does not state. If the context does not contain the "
        "answer, reply exactly: \"I don't have that information in our knowledge base. "
        "Please contact support.\" If the question assumes something the context "
        "contradicts, correct the assumption. Keep answers to 1-2 sentences."
    ),
}
SYSTEM_PROMPT = PROMPTS["v1"]
TOP_K = 2
STOPWORDS = set(
    "a an and are as at be by can do does for from how i if in is it my of on or the "
    "to what when which with you your there".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


def retrieve_docs(question: str, k: int = TOP_K) -> list[dict]:
    """Bag-of-words overlap. Deliberately simple: the point is the trace, not the retriever."""
    q = Counter(tokenize(question))
    scored = []
    for doc in DOCS:
        d = Counter(tokenize(doc["title"] + " " + doc["text"]))
        score = sum(min(q[t], d[t]) for t in q)
        if score > 0:
            scored.append({**doc, "score": float(score)})
    return sorted(scored, key=lambda d: d["score"], reverse=True)[:k]


def build_messages(question: str, docs: list[dict], prompt_version: str = "v1") -> list[dict]:
    context = format_context(docs)
    user_msg = f"Context:\n{context or '(no relevant documents found)'}\n\nQuestion: {question}"
    return [
        {"role": "system", "content": PROMPTS[prompt_version]},
        {"role": "user", "content": user_msg},
    ]


def format_context(docs: list[dict]) -> str:
    return "\n\n".join(f"[{d['id']}] {d['title']}: {d['text']}" for d in docs)


def span_ids(span) -> dict:
    ctx = span.get_span_context()
    return {"span_id": format(ctx.span_id, "016x"), "trace_id": format(ctx.trace_id, "032x")}


class SupportBot:
    def __init__(self, tracer_provider):
        self.tracer = tracer_provider.get_tracer("support_bot")
        self.client = OpenAI(
            api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"],
            base_url=tracing.GATEWAY_BASE_URL,
        )

    def retrieve(self, question: str) -> list[dict]:
        with self.tracer.start_as_current_span(
            "retrieve",
            openinference_span_kind="retriever",
        ) as span:
            span.set_attribute(SpanAttributes.INPUT_VALUE, question)
            docs = retrieve_docs(question)
            for i, doc in enumerate(docs):
                prefix = f"{SpanAttributes.RETRIEVAL_DOCUMENTS}.{i}"
                span.set_attribute(f"{prefix}.{DocumentAttributes.DOCUMENT_ID}", doc["id"])
                span.set_attribute(f"{prefix}.{DocumentAttributes.DOCUMENT_CONTENT}", doc["text"])
                span.set_attribute(f"{prefix}.{DocumentAttributes.DOCUMENT_SCORE}", doc["score"])
            return docs

    def answer(self, question: str, prompt_version: str = "v1") -> dict:
        with self.tracer.start_as_current_span(
            "support_bot",
            openinference_span_kind="chain",
        ) as span:
            span.set_attribute(SpanAttributes.INPUT_VALUE, question)
            span.set_attribute("metadata.prompt_version", prompt_version)
            docs = self.retrieve(question)
            context = format_context(docs)

            resp = self.client.chat.completions.create(
                model=tracing.MODEL,
                messages=build_messages(question, docs, prompt_version),
                max_tokens=3000,
            )
            answer = (resp.choices[0].message.content or "").strip()
            if not answer:
                span.set_status(Status(StatusCode.ERROR, "empty completion"))
            span.set_attribute(SpanAttributes.OUTPUT_VALUE, answer)
            return {
                "question": question,
                "answer": answer,
                "context": context,
                "doc_ids": [d["id"] for d in docs],
                **span_ids(span),
            }


def main() -> int:
    tracing.load_env()
    tracing.require_env("VERCEL_AI_GATEWAY_API_KEY")
    provider = tracing.setup_tracing()
    bot = SupportBot(provider)

    results = []
    for i, (question, in_kb) in enumerate(QUESTIONS, 1):
        rec = bot.answer(question)
        rec["in_kb"] = in_kb
        results.append(rec)
        print(f"[{i}/{len(QUESTIONS)}] in_kb={in_kb} docs={rec['doc_ids']}\n  Q: {question}\n  A: {rec['answer']}\n")

    (tracing.ROOT / "results.json").write_text(json.dumps(results, indent=2))
    provider.force_flush()
    provider.shutdown()
    print(f"Wrote results.json ({len(results)} records)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
