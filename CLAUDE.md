# Project instructions

## Arize is the source of truth for what the code defines: keep them in sync

Anything this project defines in code that has an Arize AX equivalent must exist in Arize, and the
two must not drift. Do this as part of the same task that changes the code, not as a follow-up, and
do not call the task done until Arize matches.

Arize space: see `ARIZE_SPACE_ID` in `.env.example` (non-secret). Use the `ax` CLI and the
`arize-dataset`, `arize-evaluator`, `arize-prompts` and `arize-experiment` skills. Never read `.env`
for credentials; use `ax profiles`.

| Defined in code | Arize object | Command |
|---|---|---|
| `travel/data/*_requests.json` | dataset (name listed in the `experiments.py` docstring) | `ax datasets create` / `append` / `update-examples` |
| `GROUNDEDNESS_TEMPLATE`, `ADHERENCE_TEMPLATE` in `travel/evals.py` | evaluator ("Plan Groundedness", "Constraint Adherence") | `ax evaluators create-evaluator` / `create-evaluator-version` |
| code evaluators in `experiments.py` (`correct_routing`, `plan_words`, `latency_s`) | code evaluator, if Arize supports the check; otherwise listed under "Not representable" below | `ax evaluators create-evaluator` |
| `SUPERVISOR_PROMPTS` in `travel/agents.py` | prompt `travel-planner-supervisor`, one version per `vN`, labelled `vN` | `ax prompts create` / `create-version` / `set-version-labels` |

### Rules

1. **New or changed evaluator, template, prompt version or dataset row in code → push it to Arize in
   the same change.** A changed template becomes a new evaluator version, never an edit in the UI.
2. **Column mappings must match.** The online evaluator maps `input` → `attributes.input.value`,
   `context` → `attributes.metadata.specialist_briefs`, `output` → `attributes.output.value`. If the
   template's placeholders change, update the mapping too.
3. **Code is the source.** If the Arize UI differs from the code, update Arize from the code, unless the
   user says the UI edit is the intended one; then update the code to match and say so.
4. **Verify after pushing.** Read it back (`ax evaluators get`, `ax prompts get`, `ax datasets export
   | jq`) and compare to the code. Report what changed in Arize.
5. **Check for drift before running experiments.** Before a full (non `--dry-run`) experiment, confirm
   the dataset, evaluator and prompt versions in Arize match the code. Fix any difference first.
6. **Creating or changing anything in Arize is an outward action.** Do it when the code change itself
   asks for it, as above. Ask before deleting an Arize object or overwriting a version that has
   experiment results attached.
7. Record each synced object's Arize name and date in a README table "Arize objects" (create it if missing), so the next
   session can see what exists.

### Synced (2026-12-09)

- "Plan Groundedness": version 2 pushed (new template); online task column mappings unchanged.
- "Constraint Adherence": created, version 1. Judge model `DeepSeek-V4.1-Flash` via the "Azure-LLM-as-a-Judge" integration, temperature 0.
- Note: the existing v1 used structured output; the CLI only exposes `--use-function-calling`, so v2 uses function calling (same as the local judge).

- "Plan Decision Check" (Decision Judge, `Decision-1.1`) is **disabled** (2026-12-11): the evaluator (v1) and the `LiteLLM-Foundry` integration remain in Arize but are unused, and the online task no longer exists. Definition kept in `travel/decision_eval.py` (see its docstring for why). Do not recreate the task until Arize supports Foundry `Decision-1.1`; delete the evaluator and integration only if the user asks.

### Still to do (fix, then delete this list)

- Prompts v1–v4 are only in code. Create the `travel-planner-supervisor` prompt and its versions.
- Datasets `travel-planner-requests`, `-edge-cases`, `-constraints`, `-from-traces` exist in Arize. The
  edge-cases pirate row was updated in both places.

### Not representable in Arize

- Code evaluators `correct_routing`, `plan_words`, `latency_s` (`experiments.py`): `ax evaluators
  create-evaluator code --code-type custom` returns "400 Custom code evals are not available for your
  account". The built-in managed code evaluators (regex, JSON, keyword) cannot express them. They run
  locally in `experiments.py` and their scores are uploaded with each experiment, so they still show in
  the UI per experiment. Retry if the account gains custom code evals. Draft classes were written and
  rejected, not kept.
