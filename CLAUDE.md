# Project instructions

## Arize is the source of truth for what the code defines: keep them in sync

Anything this project defines in code that has an Arize AX equivalent must exist in Arize, and the
two must not drift. Do this as part of the same task that changes the code, not as a follow-up, and
do not call the task done until Arize matches.

Arize space: `ARIZE_SPACE_ID` (in `.env`, never committed) or the active `ax` profile (`ax profiles show`).
Never write a space, project, integration or user ID into a tracked file. Use the `ax` CLI and the `arize-dataset`, `arize-evaluator`, `arize-prompts`
and `arize-experiment` skills. Never read `.env` for credentials; use `ax profiles`.

**Everything Arize-facing lives in `arize_config/`** (catalogue: `arize_config/README.md`). Do not define
Arize objects anywhere else. `python -m arize_config.setup` creates or updates them from the code with the
`ax` CLI; prefer it over hand-written `ax` commands, and extend it when a new kind of object is added.
`--dry-run --all` is the drift check: every line should say "matches code" / "no new rows" / "all versions exist".

| Defined in code | Arize object | Push |
|---|---|---|
| `arize_config/datasets/<name>.json` (+ `DATASETS`) | dataset `<name>` | `setup --only <name> [--update]` |
| `arize_config/evaluators/<x>.py` `EVALUATOR` (template, labels, judge in `base.py`) | evaluator, new version per change | `setup --only <key> --update` |
| `EVALUATOR.online` (filter + column mappings) | online eval task in project `travelwise` | `setup --only online-<key>` (setup never edits a running task: use `ax tasks update`) |
| `arize_config/experiments/evaluators.py` code evaluators (`correct_routing`, `plan_words`, `latency_s`) | code evaluator, if Arize supports the check; otherwise listed under "Not representable" below | `ax evaluators create-evaluator` |
| `SUPERVISOR_PROMPTS` in `arize_config/prompts/supervisor.py` | prompt `travelwise-supervisor`, one version per `vN`, labelled `vN` | `setup --only prompts` |

### Rules

1. **New or changed evaluator, template, prompt version or dataset row in code → push it to Arize in
   the same change.** A changed template becomes a new evaluator version, never an edit in the UI.
2. **Column mappings must match.** They are in each evaluator file's `OnlineEval` (Plan Groundedness:
   `input` → `attributes.input.value`, `context` → `attributes.metadata.specialist_briefs`, `output` →
   `attributes.output.value`). If the template's placeholders change, update the mapping too.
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

- "Plan Decision Check" (Decision Judge, `Decision-1.1`) is **disabled** (2026-12-11): the evaluator (v1) and the `LiteLLM-Foundry` integration remain in Arize but are unused, and the online task no longer exists. Definition kept in `arize_config/evaluators/plan_decision_check.py` (see its docstring for why). Do not recreate the task until Arize supports Foundry `Decision-1.1`; delete the evaluator and integration only if the user asks.

### Synced (2026-12-11)

- All Arize config moved to `arize_config/`. `setup --all --dry-run` reports no drift for every object.
- "City Guide RAG Relevance" (v7) and both online tasks were only in Arize; now defined in code from the
  Arize read-back (`arize_config/evaluators/city_guide_rag_relevance.py`, `OnlineEval` in each evaluator).
- `travel-planner-from-traces` was only in Arize; local copy in `arize_config/datasets/` without the
  `observed_output`, `trace_id` and `trace_date` columns (links to the maintainers' traces).
- Prompt `travel-planner-supervisor` created: versions v1–v4, labelled `v1`–`v4`, model `DeepSeek-V4.1-Flash`.

### Renamed to Travelwise (2026-12-11)

- App name is **Travelwise** everywhere (code, telemetry, web UI, Arize). The GitHub repo is still
  `tripwise-arize-demo`. Spans: root `travelwise_plan`, supervisor agent `travelwise_planner`, tracer `travelwise`.
- Project `travel-planner` renamed in place to `travelwise` (old traces and online tasks kept). The Plan
  Groundedness task filter is now `name = 'travelwise_plan'`; traces before the rename have `travel_plan`.
- Datasets renamed in place to `travelwise-requests`, `-edge-cases`, `-constraints`, `-from-traces` (experiments kept).
- Prompt `travelwise-supervisor` created (v1–v4, labelled). The old `travel-planner-supervisor` prompt is
  left in Arize, unused: delete it only if the user asks.

### Not representable in Arize

- Code evaluators `correct_routing`, `plan_words`, `latency_s` (`arize_config/experiments/evaluators.py`): `ax evaluators
  create-evaluator code --code-type custom` returns "400 Custom code evals are not available for your
  account". The built-in managed code evaluators (regex, JSON, keyword) cannot express them. They run
  locally in the experiments and their scores are uploaded with each experiment, so they still show in
  the UI per experiment. Retry if the account gains custom code evals. Draft classes were written and
  rejected, not kept.
