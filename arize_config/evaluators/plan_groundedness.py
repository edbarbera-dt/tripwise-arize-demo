"""Plan Groundedness: is every fact in the supervisor's final plan backed by a specialist brief?

Arize: evaluator "Plan Groundedness" + online eval task on `travelwise_plan` spans (one per turn).
Locally: scores every experiment run (`arize_config/experiments/evaluators.py`), same template and judge.
Catches: the supervisor inventing venues, prices or times (e.g. when Tavily/SerpAPI are down).
"""

from arize_config.evaluators.base import OnlineEval, TemplateEvaluator, run_local_judge

TEMPLATE = """You are checking a trip plan written by the lead agent of a travel-planning assistant. The lead agent does not search anything itself: specialist agents (weather, transport, local advisor, flights and hotels) research the trip and send it briefs, and the lead agent writes the plan from those briefs. Decide whether the plan is grounded in the briefs.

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
A plan that only asks the traveller a clarifying question, or politely declines, contains no facts and is grounded.
If the briefs say "(no specialist was called)" or are empty, any specific travel fact in the plan (venues, routes, fares, journey times, passes, weather, opening hours) comes from the lead agent's own memory and is unsupported: label it ungrounded.
A plan that says data is unavailable, where the briefs also say so, is grounded.

Labels:
- grounded: every specific fact in the plan is supported by a brief.
- ungrounded: at least one specific fact is not in any brief, or the plan contradicts a brief (for example it gives flight prices or hotel names when the bookings brief said no data was available).

Start your explanation with "Unsupported: <fact>; <fact>." listing up to three unsupported facts, or "Unsupported: none." Then add one sentence of reasoning.

Respond with exactly one of these labels: grounded, ungrounded"""

EVALUATOR = TemplateEvaluator(
    source="arize_config/evaluators/plan_groundedness.py",
    name="Plan Groundedness",
    eval_column="plan_groundedness",
    description=(
        "Judges whether every venue, price, flight, hotel, time and weather figure in the supervisor's "
        "final plan comes from the specialist briefs. Runs on travelwise_plan spans."
    ),
    template=TEMPLATE,
    labels={"grounded": 1.0, "ungrounded": 0.0},
    explanation_hint="Starts with 'Unsupported: ...' then one sentence of reasoning.",
    online=OnlineEval(
        task_name="Plan Groundedness",
        query_filter="name = 'travelwise_plan'",
        column_mappings={
            "input": "attributes.input.value",  # traveller message
            "context": "attributes.metadata.specialist_briefs",  # what the specialists found
            "output": "attributes.output.value",  # final plan
        },
    ),
    used_by=["online eval", "experiments"],
)


def judge_groundedness(request: str, briefs: str, plan: str) -> dict:
    """Local judge with the Arize template: {label, score, explanation}."""
    return run_local_judge(
        EVALUATOR, input=request, context=briefs or "(no specialist was called)", output=plan
    )


if __name__ == "__main__":
    print(TEMPLATE)
