# Arize config: everything this project puts in Arize AX

Every dataset, evaluator, online eval, prompt and experiment that Tripwise uses in Arize is defined
in this folder. Read it to see what will be created in your space; run setup to create the parts you want.

```bash
.venv/bin/python -m arize_config.setup --list      # the catalogue, changes nothing
.venv/bin/python -m arize_config.setup             # pick from a menu, confirm, create
.venv/bin/python -m arize_config.setup --dry-run   # print the ax commands only
```

Setup uses the [`ax` CLI](https://arize.com/docs/ax/reference/cli) (log in first with `ax profiles create`)
and the space in `ARIZE_SPACE_ID` (or `--space`). It is safe to rerun: existing objects are compared with
the code and left alone; `--update` pushes code changes (new evaluator or prompt versions, new dataset rows).
It never deletes anything.

## What's in here

```
arize_config/
├── setup.py                       pick what to create; runs the ax CLI
├── datasets/                      one JSON file per Arize dataset, named after it
│   ├── travel-planner-requests.json
│   ├── travel-planner-edge-cases.json
│   ├── travel-planner-constraints.json
│   └── travel-planner-from-traces.json
├── evaluators/                    one file per LLM-as-judge evaluator: template, labels, online task
│   ├── base.py                    judge model + integration, shared shapes, local judge
│   ├── plan_groundedness.py
│   ├── city_guide_rag_relevance.py
│   ├── constraint_adherence.py
│   └── plan_decision_check.py     disabled, kept for later
├── prompts/
│   └── supervisor.py              supervisor prompt v1–v4 (Prompt Hub)
└── experiments/                   created in Arize when you run them, not by setup
    ├── prompt_versions.py         compare supervisor prompt versions
    ├── models.py                  compare models, prompt fixed
    └── evaluators.py              the 5 scores on every experiment run
```

## Catalogue

| Setup key | Arize object | Type | Default | Defined in |
|---|---|---|:-:|---|
| `travel-planner-requests` | travel-planner-requests | dataset, 15 rows | on | `datasets/travel-planner-requests.json` |
| `travel-planner-edge-cases` | travel-planner-edge-cases | dataset, 14 rows | on | `datasets/travel-planner-edge-cases.json` |
| `travel-planner-constraints` | travel-planner-constraints | dataset, 10 rows | on | `datasets/travel-planner-constraints.json` |
| `travel-planner-from-traces` | travel-planner-from-traces | dataset, 17 rows | off | `datasets/travel-planner-from-traces.json` |
| `plan-groundedness` | Plan Groundedness | LLM evaluator | on | `evaluators/plan_groundedness.py` |
| `city-guide-rag-relevance` | City Guide RAG Relevance | LLM evaluator | on | `evaluators/city_guide_rag_relevance.py` |
| `constraint-adherence` | Constraint Adherence | LLM evaluator | on | `evaluators/constraint_adherence.py` |
| `online-plan-groundedness` | Plan Groundedness | online eval task, `travel_plan` spans | on | `evaluators/plan_groundedness.py` |
| `online-city-guide-rag-relevance` | City Guide RAG Relevance | online eval task, RETRIEVER spans | on | `evaluators/city_guide_rag_relevance.py` |
| `supervisor-prompt` | travel-planner-supervisor | prompt, versions v1–v4 labelled `vN` | on | `prompts/supervisor.py` |

Groups for `--only`: `datasets`, `evaluators`, `online-evals`, `prompts`. Example:
`--only datasets,plan-groundedness,online-plan-groundedness`.

**Not created by setup**

| What | Why |
|---|---|
| Experiments | Created when you run them (below). Need the datasets first. |
| Code evaluators `correct_routing`, `plan_words`, `latency_s` | Arize custom code evals are not available on this account. They run locally and their scores upload with each experiment. |
| Plan Decision Check (Decision Judge) | Disabled: Arize does not accept Foundry's `Decision-1.1`. See the file's docstring. |
| Tracing project `travel-planner` | Arize creates it from the app's first trace. Online eval tasks need it, so run the app once, then setup. |

## Before you run setup

- **Judge model.** Every LLM evaluator uses `DeepSeek-V4.1-Flash` at temperature 0 through an AI integration
  named `Azure-LLM-as-a-Judge` (`evaluators/base.py`). In your own space, add an integration for your model
  (Arize > Settings > AI Providers) and pass `--integration NAME`, or pick it from setup's list. To use another
  model, change `JUDGE_MODEL` in `evaluators/base.py`: the local judge in experiments uses the app's model from `.env`.
- **Online evals** read span attributes that the app sets. The column mappings are in each evaluator file:
  `input` → `attributes.input.value`, `context` → `attributes.metadata.specialist_briefs`, `output` →
  `attributes.output.value` for Plan Groundedness.

## Running experiments

```bash
.venv/bin/python -m arize_config.experiments.prompt_versions --dry-run                 # 3 rows, nothing uploaded
.venv/bin/python -m arize_config.experiments.prompt_versions --versions v1,v2,v3,v4 --dataset travel-planner-edge-cases
.venv/bin/python -m arize_config.experiments.models --models azure:gpt-4.1-mini,azure:gpt-4.1 --prompt v2
```

Tavily and SerpAPI are off during experiments (quota) and fault injection is always off.

## Changing something

| Change | Then |
|---|---|
| Add or edit a dataset row | `setup --only <dataset> --update` appends new rows; edited rows are reported, change them with `ax datasets update-examples` |
| Edit an evaluator template or labels | `setup --only <evaluator> --update` pushes a new evaluator version |
| New prompt version | Add `vN` to `SUPERVISOR_PROMPTS` and `VERSION_NOTES`, then `setup --only prompts`. Never edit an existing version's text: Arize versions are immutable |
| New evaluator | New file in `evaluators/` with a `TemplateEvaluator`, add it to `evaluators/__init__.py` |
| New dataset | New JSON file in `datasets/`, add it to `DATASETS` in `datasets/__init__.py` |
