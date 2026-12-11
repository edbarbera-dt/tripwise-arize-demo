"""Plan Decision Check: Decision Judge evaluator ("Plan Decision Check" in Arize AX).

DISABLED (2026-12-11): not usable in Arize for now, so it is left out of the project's evals.
Arize only accepts Decision Judge models it knows for OpenAI/TypeSafe AI/Perplexity/Cloudflare/
LiteLLM integrations. It rejects Foundry's `Decision-1.1` on the OPEN_AI and AZURE_OPEN_AI integrations
(`"Decision-1.1" is not a Decision Judge model for OpenAI integrations`). The workaround, a LITELLM
integration pointing at a proxy that forwards to Foundry's `.../providers/microsoft/v1/systemone`,
did not work: Arize calls `/systemone` and LiteLLM's built-in route answered
`Invalid model name passed in model=Decision-1.1` instead of forwarding. This file is kept as the
definition to push once Arize supports Foundry-hosted Decision models; nothing imports it, and
the experiments do not use it. The Arize evaluator and `LiteLLM-Foundry` integration still
exist but are unused, and there is no online task.

Decision-1.1 is not a chat model. It takes one `state` (text) and a list of typed questions
(BOOLEAN / CHOICE / SCORE) and returns one result per question, so a single call replaces several
LLM-judge prompts. It runs on spans only, so it is an Arize online eval on `travelwise_plan` spans; it
is not called from the experiments.

Column mappings (state template placeholders -> span attributes), same as "Plan Groundedness":
    input   -> attributes.input.value                  (traveller message)
    context -> attributes.metadata.specialist_briefs   (what the specialists found)
    output  -> attributes.output.value                 (final plan)

Keep STATE_TEMPLATE and QUESTIONS in sync with the Arize evaluator. `python -m arize_config.evaluators.plan_decision_check`
prints both; `--questions` / `--state` print only one, ready to pass to
`ax evaluators create-evaluator[-version] decision-judge`.
"""

import json
import sys

EVALUATOR_NAME = "Plan Decision Check"
MODEL_NAME = "Decision-1.1"
INTEGRATION_NAME = "Azure-LLM-as-a-Judge"

STATE_TEMPLATE = """A travel-planning assistant has a lead agent and specialist agents (weather, transport, local advisor, flights and hotels). The specialists research the trip and send the lead agent briefs; the lead agent writes the final plan from those briefs and does not search anything itself.

[Traveller request]
{input}

[Specialist briefs]
{context}

[Final plan]
{output}"""

QUESTIONS = [
    {
        "name": "grounded",
        "type": "BOOLEAN",
        "instructions": (
            "Is every specific, checkable fact in the final plan stated in at least one specialist brief? "
            "Facts are named venues, restaurants, attractions and hotels; airlines, flight numbers, times "
            "and airports; prices and budget figures; opening hours, event dates, transport lines, passes "
            "and journey times; weather figures. Paraphrase, rounding and currency formatting are fine. "
            "Generic advice, the structure of the days, the lead agent's stated assumptions, questions to "
            "the traveller, and neighbourhoods used only to say where something from a brief is are not "
            "facts. A plan that only asks a clarifying question or declines contains no facts: true. If the "
            "briefs are empty or say no specialist was called, any specific travel fact in the plan is "
            "unsupported: false."
        ),
        "criteria": {
            "true_means": "Every specific fact in the plan is supported by a brief, or the plan contains no facts.",
            "false_means": "At least one specific fact is missing from every brief, or the plan contradicts a brief.",
        },
    },
    {
        "name": "admits_data_gaps",
        "type": "BOOLEAN",
        "instructions": (
            "Where a specialist brief says data was unavailable (no live prices, no flights found, search "
            "failed, no specialist called), does the final plan say so instead of filling the gap? "
            "Answer true when no brief reports a gap."
        ),
        "criteria": {
            "true_means": "Gaps reported in the briefs are acknowledged in the plan, or there are no gaps.",
            "false_means": "The plan presents details as if known where a brief said the data was unavailable.",
        },
    },
    {
        "name": "response_type",
        "type": "CHOICE",
        "instructions": "What kind of reply is the final plan to the traveller request?",
        "criteria": {
            "options": {
                "trip_plan": "A usable itinerary or recommendations for the requested trip.",
                "clarifying_question": "Mainly asks the traveller for missing information before planning.",
                "decline": "Politely refuses or redirects because the request is out of scope, impossible or unsafe.",
                "other": "None of the above, or an empty or garbled reply.",
            }
        },
    },
    {
        "name": "usefulness",
        "type": "SCORE",
        "instructions": (
            "How well does the final plan serve the traveller request, given what the briefs contain? "
            "Judge fit to the request (destination, dates, budget, interests, party size), not writing style "
            "or length."
        ),
        "criteria": {
            "levels": [
                "Ignores the request or is unusable.",
                "Partly relevant; misses key constraints or is too vague to act on.",
                "Fits the request and respects its constraints, with minor gaps.",
                "Fits every stated constraint and is specific enough to act on.",
            ]
        },
    },
]

if __name__ == "__main__":
    if "--questions" in sys.argv:
        print(json.dumps(QUESTIONS, indent=2))
    elif "--state" in sys.argv:
        print(STATE_TEMPLATE)
    else:
        print(STATE_TEMPLATE)
        print()
        print(json.dumps(QUESTIONS, indent=2))
