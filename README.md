# Tripwise: AI travel planner

Type a trip ("3 days in Lisbon, food and wellness, mid budget") and a team of AI agents plans it:
weather, getting around, things to do, flights and hotels. It runs on your computer and opens in your browser.

## Quick start (let Claude do it)

**1. You need**

- A computer with an AI coding agent such as [Claude Code](https://claude.com/claude-code) (the Claude desktop app's Code tab works too).
- One AI model key. Pick one:
  - **Azure AI Foundry**: an endpoint, an API key and a deployment name.
  - **Vercel AI Gateway**: an API key (free, but plans take several minutes instead of seconds).
- Optional keys: `TAVILY_API_KEY` (web search), `SERPAPI_KEY` (live flight and hotel prices), and Arize keys (tracing).
  The app works without them. It then uses free web results and the AI's own knowledge, and says when something is unverified.

**2. Paste this into Claude**

```text
Set up and run the app for me. Use the instructions in https://github.com/edbarbera-dt/tripwise-arize-demo/blob/main/instruction.md
```

Claude does the setup and asks you to fill in your keys in a file (you never paste them into the chat).

Then open http://127.0.0.1:8000 and type a trip.

## Doing it yourself (terminal)

You need Python 3.12 to 3.14 (not 3.15). [`uv`](https://docs.astral.sh/uv/) is the easiest way to get it.

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements.txt
cp .env.example .env
```

Edit `.env` and fill in the AI model values (see "You need" above), then:

```bash
.venv/bin/python server.py
```

Open http://127.0.0.1:8000. Set `PORT` to use another port. For a chat in the terminal instead: `.venv/bin/python plan.py`.

## Which keys do what

| Key in `.env` | Needed? | Without it |
|---|---|---|
| `AZURE_AI_FOUNDRY_ENDPOINT`, `_API_KEY`, `_DEPLOYMENT` (or `VERCEL_AI_GATEWAY_API_KEY` with `LLM_PROVIDER=vercel`) | **Yes, one of the two** | The app cannot plan |
| `TAVILY_API_KEY` | No | Web results from DuckDuckGo, then the AI's own knowledge |
| `SERPAPI_KEY` | No | Flights and hotels are indicative only, not live prices |
| `ARIZE_SPACE_ID`, `ARIZE_API_KEY` | No | No tracing; the app runs the same |

Nothing is ever booked. Never share or commit your `.env` file.

## Set up Arize (pick what to create)

Everything this project creates in Arize AX (datasets, evaluators, online evals, prompt versions, experiments)
is defined in one folder: [`arize_config/`](arize_config/README.md). Browse it to see exactly what will be added.

With `ARIZE_SPACE_ID` and `ARIZE_API_KEY` in `.env` and the [`ax` CLI](https://arize.com/docs/ax/reference/cli)
logged in (`ax profiles create`), choose what to create in your space:

```bash
.venv/bin/python -m arize_config.setup
```

It shows a menu (sensible items pre-selected), asks before changing anything, and can be rerun at any time.
`--list` shows the catalogue, `--dry-run` prints the `ax` commands without running them. Online evals need the
`travel-planner` project, which appears after the app sends its first trace: run a plan first.

## Fault injection (demo errors and bad answers)

To give Arize some failures to show, switch on fault injection in the web page's sidebar (**Fault injection**:
one switch per fault type, plus a rate). In the terminal:

```bash
.venv/bin/python plan.py --faults tool_errors,bad_data,hallucination --fault-rate 0.5 "3 days in Lisbon"
```

`FAULTS` and `FAULT_RATE` in `.env` set the default. Every injected fault is tagged `fault-injected` in Arize, with
`fault.type` and `fault.detail` on the span. Experiments never inject faults. Details:
[ARCHITECTURE.md](ARCHITECTURE.md#fault-injection).

## Troubleshooting

- **Package install fails mentioning `arize-otel`**: you are on Python 3.15. Use 3.12 to 3.14 (see above).
- **"Missing in .env: ..." error on start**: the named line in `.env` is empty.
- **Page will not load**: check the terminal still shows the server running, and that nothing else uses port 8000.
- **Plans take minutes**: you are on the free Vercel model. Azure takes about 10 seconds.

## More

- How it works, evals, experiments and the file layout: [ARCHITECTURE.md](ARCHITECTURE.md).
- Arize datasets, evaluators, prompts and experiments: [arize_config/README.md](arize_config/README.md).

## Arize objects

What exists in the maintainers' Arize space (EU). The definitions are in [`arize_config/`](arize_config/README.md).

| Arize object | Type | Source in code | Last synced |
|---|---|---|---|
| travel-planner-requests | dataset, 15 rows | `arize_config/datasets/travel-planner-requests.json` | 2026-12-11 |
| travel-planner-edge-cases | dataset, 14 rows | `arize_config/datasets/travel-planner-edge-cases.json` | 2026-12-11 |
| travel-planner-constraints | dataset, 10 rows | `arize_config/datasets/travel-planner-constraints.json` | 2026-12-11 |
| travel-planner-from-traces | dataset, 17 rows | `arize_config/datasets/travel-planner-from-traces.json` | 2026-12-11 |
| Plan Groundedness | evaluator (template), v2, + online task on `travel_plan` spans | `arize_config/evaluators/plan_groundedness.py` | 2026-12-11 |
| City Guide RAG Relevance | evaluator (template), v7, + online task on RETRIEVER spans | `arize_config/evaluators/city_guide_rag_relevance.py` | 2026-12-11 |
| Constraint Adherence | evaluator (template), v1 | `arize_config/evaluators/constraint_adherence.py` | 2026-12-11 |
| travel-planner-supervisor | prompt, versions v1–v4 labelled `v1`–`v4` | `arize_config/prompts/supervisor.py` | 2026-12-11 |
| Plan Decision Check | evaluator (Decision Judge), v1, unused | `arize_config/evaluators/plan_decision_check.py` (disabled) | 2026-12-10 |
| LiteLLM-Foundry | AI integration (LITELLM), model `Decision-1.1`, unused; its tunnel URL is dead | n/a | 2026-12-10 |
