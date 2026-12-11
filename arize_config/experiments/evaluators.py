"""What scores each experiment run. Results are uploaded with the experiment and show in the Arize UI.

    plan_groundedness     LLM judge   same template + model as the Arize "Plan Groundedness" evaluator
    constraint_adherence  LLM judge   same as Arize "Constraint Adherence"; None on rows without expected_behavior
    correct_routing       code        specialists in must_call were called, none in must_not_call
    plan_words            code        reply length in words (lower = tighter)
    latency_s             code        wall-clock seconds for the whole multi-agent run

The three code evaluators exist only here: Arize custom code evals are not available on this
account ("400 Custom code evals are not available for your account"), and the managed regex /
JSON / keyword evaluators cannot express them.
"""

from arize.experiments import EvaluationResult

from arize_config.evaluators.constraint_adherence import judge_adherence
from arize_config.evaluators.plan_groundedness import judge_groundedness


def _agents(csv: str) -> set[str]:
    return {a.strip() for a in (csv or "").split(",") if a.strip()}


def plan_groundedness(dataset_row, experiment_output) -> EvaluationResult:
    out = judge_groundedness(dataset_row["request"], experiment_output["briefs"], experiment_output["plan"])
    if out["label"] is None:
        raise RuntimeError(out["explanation"])  # shows as an evaluator error, not a fake score
    return EvaluationResult(score=out["score"], label=out["label"], explanation=out["explanation"])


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


def plan_words(dataset_row, experiment_output) -> EvaluationResult:
    n = len(experiment_output["plan"].split())
    return EvaluationResult(score=float(n), label="words", explanation=f"{n} words in the reply")


def latency_s(dataset_row, experiment_output) -> EvaluationResult:
    t = experiment_output.get("latency_s")
    return EvaluationResult(score=t, label="seconds", explanation=f"{t}s for the full multi-agent run")


EVALUATORS = [plan_groundedness, correct_routing, constraint_adherence, plan_words, latency_s]
LOCAL_ONLY = ["correct_routing", "plan_words", "latency_s"]
