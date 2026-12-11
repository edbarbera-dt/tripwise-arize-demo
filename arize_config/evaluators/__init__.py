"""LLM-as-judge evaluators that setup can create in Arize. One file per evaluator.

    plan_groundedness.py         online eval on travelwise_plan spans + experiments
    city_guide_rag_relevance.py  online eval on RETRIEVER spans
    constraint_adherence.py      experiments (rows with expected_behavior)
    plan_decision_check.py       DISABLED Decision Judge eval, see its docstring (not listed here)

Code evaluators (routing, length, latency) only run locally: arize_config/experiments/evaluators.py.
"""

from arize_config.evaluators import city_guide_rag_relevance, constraint_adherence, plan_groundedness

EVALUATORS = [
    plan_groundedness.EVALUATOR,
    city_guide_rag_relevance.EVALUATOR,
    constraint_adherence.EVALUATOR,
]
