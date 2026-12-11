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

## Arize objects

| Arize object | Type | Source in code | Last synced |
|---|---|---|---|
| Plan Groundedness | evaluator (template), v2 | `travel/evals.py` | 2026-12-09 |
| Constraint Adherence | evaluator (template), v1 | `travel/evals.py` | 2026-12-09 |
| Plan Decision Check | evaluator (Decision Judge), v1, unused | `travel/decision_eval.py` (disabled) | 2026-12-10 |
| LiteLLM-Foundry | AI integration (LITELLM), model `Decision-1.1`, unused; its tunnel URL is dead | n/a | 2026-12-10 |
