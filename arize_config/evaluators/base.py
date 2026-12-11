"""Shapes shared by every evaluator definition, plus the local judge used by experiments.

An evaluator file in this folder defines one `TemplateEvaluator`: the LLM-as-judge template Arize
stores, its labels, and (optionally) the `OnlineEval` task that runs it continuously on traced spans.
`python -m arize_config.setup` reads these objects and creates them in Arize with the `ax` CLI.
"""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import Field, create_model

# The judge model every LLM evaluator uses, in Arize and locally (experiments).
# In Arize it is reached through an AI integration in your space; setup asks which one
# (default: the name below) and stores the model name on the evaluator.
JUDGE_INTEGRATION = "Azure-LLM-as-a-Judge"
JUDGE_MODEL = "DeepSeek-V4.1-Flash"
JUDGE_PARAMS = {"temperature": 0}


@dataclass(frozen=True)
class OnlineEval:
    """An Arize online eval task: runs the evaluator continuously on matching spans of the
    tracing project (`travel-planner`). Column mappings: template placeholder -> span attribute."""

    task_name: str
    query_filter: str
    column_mappings: dict[str, str]
    sampling_rate: float = 1.0


@dataclass(frozen=True)
class TemplateEvaluator:
    """An LLM-as-judge evaluator as Arize stores it (`ax evaluators create-evaluator template`)."""

    name: str  # evaluator name in Arize
    source: str  # file that defines it, shown in the catalogue and Arize commit messages
    eval_column: str  # eval column name in Arize (template_name)
    description: str
    template: str  # placeholders in {braces}
    labels: dict[str, float]  # label -> score
    explanation_hint: str = ""  # what the judge's explanation must start with (local judge)
    use_function_calling: bool = True
    include_explanations: bool = True
    direction: str = "MAXIMIZE"
    online: OnlineEval | None = None
    used_by: list[str] = field(default_factory=list)  # where the code uses it, for the catalogue


def run_local_judge(evaluator: TemplateEvaluator, **variables: str) -> dict:
    """Judge locally with the same template and model as Arize.

    Returns {label, score, explanation}; label/score are None if the judge call fails, so an
    experiment shows an evaluator error instead of a made-up score. Structured output via tool
    calling, like the Arize evaluator: in free text DeepSeek-V4.1-Flash often omitted the label.
    """
    from travel.config import get_judge_llm  # lazy: keeps `--list` and setup free of LLM deps

    verdict_model = create_model(
        "Verdict",
        explanation=(str, Field(description=evaluator.explanation_hint)),
        label=(Literal[tuple(evaluator.labels)], ...),
    )
    judge = get_judge_llm().bind(**JUDGE_PARAMS).with_structured_output(verdict_model, method="function_calling")
    try:
        verdict = judge.invoke(evaluator.template.format(**variables))
    except Exception as e:  # malformed tool call etc.: report, don't crash the experiment
        return {"label": None, "score": None, "explanation": f"judge failed: {e}"[:300]}
    return {"label": verdict.label, "score": evaluator.labels[verdict.label], "explanation": verdict.explanation}
