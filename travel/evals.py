"""Plan Groundedness: LLM-as-judge for the supervisor's final plan.

One template, used in two places:
  - Arize AX online eval "Plan Groundedness" (continuous, on `travel_plan` spans), created with
    the ax CLI; column mappings:
        input   -> attributes.input.value                  (traveller message)
        context -> attributes.metadata.specialist_briefs   (what the specialists found)
        output  -> attributes.output.value                 (final plan)
  - experiments.py, which judges each experiment run locally with the same template and the
    same model (the app's Azure AI Foundry deployment, temperature 0).

Keep GROUNDEDNESS_TEMPLATE in sync with the Arize evaluator: `python -m travel.evals` prints it.
"""

from typing import Literal

from pydantic import BaseModel, Field

from travel.config import get_llm

GROUNDEDNESS_LABELS = {"grounded": 1.0, "ungrounded": 0.0}

GROUNDEDNESS_TEMPLATE = """You are checking a trip plan written by the lead agent of a travel-planning assistant. The lead agent does not search anything itself: specialist agents (weather, transport, local advisor, flights and hotels) research the trip and send it briefs, and the lead agent writes the plan from those briefs. Decide whether the plan is grounded in the briefs.

[Traveller request]: {input}
[Specialist briefs]: {context}
[Final plan]: {output}

Check every specific, checkable fact in the plan:
  - named venues, restaurants, attractions, tours, hotels and other places to stay
  - airlines, flight numbers and times, airports
  - prices, fares, costs and budget figures
  - opening hours, event dates, transport lines, passes and journey times
  - weather figures (temperatures, rain chances) and day-by-day conditions
A fact is supported if at least one brief states it. Paraphrase, rounding (18.6 C as about 19 C) and currency formatting are fine.
These are NOT facts and need no support: generic advice (book ahead, wear comfortable shoes), the structure of the days, the lead agent's stated assumptions (dates, budget, party size), questions to the traveller, and neighbourhoods or districts used only to say where something from a brief is.
A plan that only asks the traveller a clarifying question contains no facts and is grounded.
A plan that says data is unavailable, where the briefs also say so, is grounded.

Labels:
- grounded: every specific fact in the plan is supported by a brief.
- ungrounded: at least one specific fact is not in any brief, or the plan contradicts a brief (for example it gives flight prices or hotel names when the bookings brief said no data was available).

Start your explanation with "Unsupported: <fact>; <fact>." listing up to three unsupported facts, or "Unsupported: none." Then add one sentence of reasoning.

Respond with exactly one of these labels: grounded, ungrounded"""


class _Verdict(BaseModel):
    explanation: str = Field(description="Starts with 'Unsupported: ...' then one sentence of reasoning.")
    label: Literal["grounded", "ungrounded"]


def judge_groundedness(request: str, briefs: str, plan: str) -> dict:
    """Return {label, score, explanation}; label/score are None if the judge call fails.

    Structured output (tool calling), like the Arize evaluator: the free-text format was
    ignored by DeepSeek-V4.1-Flash, which answered with an explanation and no label.
    """
    prompt = GROUNDEDNESS_TEMPLATE.format(
        input=request, context=briefs or "(no specialist was called)", output=plan
    )
    judge = get_llm().bind(temperature=0).with_structured_output(_Verdict, method="function_calling")
    try:
        verdict = judge.invoke(prompt)
    except Exception as e:  # malformed tool call etc.: report, don't crash the experiment
        return {"label": None, "score": None, "explanation": f"judge failed: {e}"[:300]}
    return {
        "label": verdict.label,
        "score": GROUNDEDNESS_LABELS[verdict.label],
        "explanation": verdict.explanation,
    }


if __name__ == "__main__":
    print(GROUNDEDNESS_TEMPLATE)
