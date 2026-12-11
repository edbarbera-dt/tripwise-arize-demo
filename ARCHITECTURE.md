# Travelwise: how it works

> A travel-planning assistant. One **supervisor** agent delegates to four **specialist** agents,
> and every step is traced and evaluated in **Arize AX**.
>
> Setup lives in [README.md](README.md). This page is the technical map.

**Contents:** [Big picture](#1-big-picture) ·
[Agents](#2-agents) ·
[One turn](#3-one-turn-step-by-step) ·
[Data sources](#4-data-sources-and-fallbacks) ·
[Tracing](#5-tracing) ·
[Evals](#6-online-evals) ·
[Experiments](#7-experiments) ·
[Fault injection](#8-fault-injection) ·
[Commands](#9-commands) ·
[Files](#10-file-map) ·
[Known limits](#11-known-limits)

---

## 1. Big picture

```mermaid
flowchart LR
    U(["Traveller"])
    subgraph App["Travelwise app"]
        UI["Web UI<br/>server.py + web/"]
        CLI["CLI<br/>plan.py"]
        P["travelwise_planner<br/>supervisor + 4 specialists"]
    end
    subgraph Ext["Outside services"]
        LLM["LLM<br/>Azure AI Foundry<br/>or Vercel AI Gateway"]
        APIs["Open-Meteo · Tavily<br/>SerpAPI · DuckDuckGo"]
        RAG[("ChromaDB<br/>city guide")]
    end
    AX["Arize AX<br/>traces · evals · experiments"]

    U --> UI & CLI --> P
    P --> LLM
    P --> APIs
    P --> RAG
    P -. "OpenTelemetry spans" .-> AX
```

| Piece | Choice |
|---|---|
| Orchestration | LangGraph via `langchain.agents.create_agent`, "agents as tools" supervisor pattern |
| Memory | Per chat thread, `InMemorySaver` |
| LLM | `LLM_PROVIDER=azure`: Azure AI Foundry (OpenAI-compatible v1 endpoint). `LLM_PROVIDER=vercel`: `nvidia/nemotron-3.5-lightning-free` via Vercel AI Gateway. Both in `travel/config.py:get_llm` |
| RAG | ChromaDB in `.chroma/`, local ONNX all-MiniLM-L6-v2 embeddings (no API) |
| Tracing | Arize AX (EU endpoint) via `openinference-instrumentation-langchain`. Optional: no Arize keys → runs untraced |
| Speed | ~10 s per plan on Azure (DeepSeek-V4.1-Flash); several minutes on free nemotron fallback |

---

## 2. Agents

```mermaid
flowchart TD
    S{{"travelwise_planner<br/>supervisor"}}

    S -->|ask_weather_agent| W["weather_agent"]
    S -->|ask_transport_agent| T["transport_agent"]
    S -->|ask_travel_advisor| A["travel_advisor"]
    S -->|ask_bookings_agent| B["bookings_agent"]

    W --> wf["weather_forecast<br/>Open-Meteo · free"]
    T --> ws1["web_search<br/>Tavily"]
    A --> cg["city_guide_search<br/>ChromaDB RAG"]
    A --> ws2["web_search<br/>Tavily"]
    B --> fs["flight_search<br/>SerpAPI Google Flights"]
    B --> hs["hotel_search<br/>SerpAPI Google Hotels"]
```

| Specialist | Job | Tools |
|---|---|---|
| `weather_agent` | Per-day forecast + packing advice. Beyond forecast window → seasonal norms, labelled | `weather_forecast` |
| `transport_agent` | Getting there + getting around | `web_search` |
| `travel_advisor` | Things to do by interest + budget. Guide first, web only for unknown cities or dated events | `city_guide_search`, `web_search` |
| `bookings_agent` | 3 best flights + 3–4 stays in budget. Says whether data is live or fallback. Never books | `flight_search`, `hotel_search` |

**Rules every specialist follows:** brief under 200 words · never invent prices or times · max 2 web
searches · list source URLs.

**Supervisor** sees each specialist as one tool, calls independent ones in parallel, then writes the
final Markdown plan. Its prompt has four versions, see [Experiments](#7-experiments).

---

## 3. One turn, step by step

```mermaid
sequenceDiagram
    autonumber
    actor U as Traveller
    participant UI as Web UI / CLI
    participant S as Supervisor
    participant Sp as Specialists
    participant X as APIs + RAG
    participant AX as Arize AX

    U->>UI: "3 days in Lisbon, food + wellness"
    UI->>S: stream_plan() opens travelwise_plan span
    S->>Sp: ask_* calls, in parallel
    Sp->>X: tool calls
    X-->>Sp: data, or fallback result
    Sp-->>S: short factual briefs
    S-->>UI: final plan (Markdown)
    Note over UI: departure board rows flip<br/>standby → running → done
    S-->>AX: spans + briefs + metadata
    AX->>AX: online evals score the turn
```

The web UI gets live progress as an NDJSON stream from `POST /api/plan`: one `call` event when a
specialist starts, one `done` when it returns, then the `answer`.

---

## 4. Data sources and fallbacks

### City guide (RAG)

`travel/data/city_guides.json` → ChromaDB index.

|  | Wellness | Food | Activities | Culture | Nightlife | Outdoors |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| London | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Paris | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Barcelona | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Lisbon | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Tokyo | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| New York | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

Other cities skip retrieval and go to web search.

### Search fallback chain

Each step runs only if the one before it has no key, fails, or is out of quota.

```mermaid
flowchart LR
    F["flight_search<br/>hotel_search"] --> SA["SerpAPI<br/>live prices"]
    SA -- "quota used / error" --> TV
    WS["web_search"] --> TV["Tavily"]
    TV -- "no key / error" --> DDG["DuckDuckGo<br/>keyless snippets"]
    DDG -- "blocked / no results" --> M["LLM own knowledge<br/>flagged UNVERIFIED"]

    classDef live fill:#d8f3dc,stroke:#2d6a4f
    classDef weak fill:#fff3bf,stroke:#b08900
    classDef risky fill:#ffe3e3,stroke:#c92a2a
    class SA,TV live
    class DDG weak
    class M risky
```

| Source | Cost | Notes |
|---|---|---|
| Open-Meteo | free, no key | weather only |
| SerpAPI | paid, monthly quota | free Account API checked before first search |
| Tavily | paid credits | identical queries cached per process (~4–5 searches per plan) |
| DuckDuckGo | free, no key | snippets only, prices indicative |
| LLM knowledge | model call | last resort, typical ranges only, marked UNVERIFIED |

Every result names its source, so the agents (and the traveller) know how far to trust it.
Code: `travel/tools.py`, `travel/serpapi.py`, `travel/fallback.py`.

---

## 5. Tracing

### Span tree of one turn

```
travelwise_plan                      CHAIN   root, one per turn, session.id = chat thread
└── travelwise_planner               LangGraph supervisor
    ├── ask_weather_agent
    │   └── weather_forecast
    │       ├── Open-Meteo geocoding         external-api
    │       └── Open-Meteo forecast          external-api
    ├── ask_travel_advisor
    │   ├── city_guide_search                RETRIEVER
    │   └── web_search
    │       └── Tavily search                external-api
    └── ask_bookings_agent
        └── flight_search
            ├── SerpAPI google_flights       external-api
            └── Tavily search                external-api   (fallback_for = SerpAPI)
```

### What each span carries

| Span | Attributes |
|---|---|
| `travelwise_plan` | `input.value` = traveller message · `output.value` = final plan · `metadata.specialist_briefs` (all briefs in thread) · `metadata.agents_called` · `metadata.prompt_version` · `metadata.faults_*` · `session.id` |
| Any span inside a specialist | `metadata.traveller_message` (traveller's own words) |
| RETRIEVER | `metadata.search_city`, `metadata.search_categories`. Out-of-guide cities skip retrieval, so every RETRIEVER span is a real search |
| Third-party call (`external_call`) | tag `external-api` · `external.service` · `external.operation` · `external.billable` · `external.cache_hit` · `external.result_count` · `external.fallback_for` / `external.fallback_reason` · `external.quota_exhausted` |

**Filter tip:** in Arize, filter on `attributes.external.service` or tag `external-api` to see every
outside call. Span names look like `SerpAPI google_flights`.

---

## 6. Online evals

Run continuously in Arize AX. Judge = **DeepSeek-V4.1-Flash** via the `Azure-LLM-as-a-Judge` integration.

```mermaid
flowchart LR
    R["RETRIEVER spans"] --> E1["City Guide RAG Relevance"]
    TP["travelwise_plan spans<br/>name = 'travelwise_plan'"] --> E2["Plan Groundedness"]
    E1 --> L1(["relevant?"])
    E2 --> L2(["grounded / ungrounded"])
```

| Eval | Runs on | Pass when | Catches |
|---|---|---|---|
| City Guide RAG Relevance | RETRIEVER spans | at least one entry delivers the query's topic without clashing with traveller constraints | bad retrieval |
| Plan Groundedness | `travelwise_plan` spans | every venue, price, flight, hotel, time and weather figure in the plan appears in a specialist brief | supervisor inventing details (e.g. Tavily/SerpAPI down) |
| ~~Plan Decision Check~~ | — | **disabled** | see note below |

- All online evals are defined in [`arize_config/evaluators/`](arize_config/README.md), one file each, with
  their column mappings. Create them in a space with `.venv/bin/python -m arize_config.setup`.
- Groundedness template: `arize_config/evaluators/plan_groundedness.py`. Print it with
  `.venv/bin/python -m arize_config.evaluators.plan_groundedness`.
- Column mapping: `input` → `attributes.input.value`, `context` → `attributes.metadata.specialist_briefs`,
  `output` → `attributes.output.value`.
- **Plan Decision Check** (Decision Judge, `Decision-1.1`): not part of the project's evals for now. Definition
  kept in `arize_config/evaluators/plan_decision_check.py` (nothing imports it). Arize rejects Foundry's `Decision-1.1` on the OPEN_AI
  and AZURE_OPEN_AI integrations, and a LiteLLM proxy workaround did not forward the call. Retry when Arize
  supports Foundry-hosted Decision models.

---

## 7. Experiments

```mermaid
flowchart LR
    D[("Arize dataset")] --> Run
    Pv["Prompt version<br/>v1 · v2 · v3 · v4"] --> Run
    Mv["Model<br/>experiments/models.py"] --> Run
    Run["Full multi-agent planner<br/>per row"] --> Ev["5 evaluators"]
    Ev --> AX["Arize experiment<br/>compare in UI"]
```

- `arize_config/experiments/prompt_versions.py`: one run per supervisor prompt version
  (`SUPERVISOR_PROMPTS` in `arize_config/prompts/supervisor.py`).
- `arize_config/experiments/models.py`: prompt + dataset fixed, models compared (`--models azure:<deployment>,vercel:<gateway id>`).
- Scores: `arize_config/experiments/evaluators.py`.
- Judges always use the app's configured model, so every candidate gets the same judge.
- **Tavily and SerpAPI are off** during experiments (monthly quota). Runs also test whether the planner
  admits missing data. Open-Meteo and local RAG stay on. Fault injection always off.

### Prompt versions

| Version | Adds | Tests |
|---|---|---|
| **v1** | original | baseline (default) |
| **v2** | explicit routing + grounding rules | fewer invented details, right specialists |
| **v3** | v2 + 250-word fixed layout | tighter plans without losing groundedness |
| **v4** | v2 + request triage (out of scope, injection, impossible asks, multi-city) + "Data gaps" section | safe handling of edge cases |

### Datasets

Source in `arize_config/datasets/`, one JSON file per dataset, created with `python -m arize_config.setup`.

| Dataset | Rows | Content |
|---|--:|---|
| `travelwise-requests` | 15 | core scenarios |
| `travelwise-edge-cases` | 14 | out of scope, injection, multi-city, past dates… with `expected_behavior` |
| `travelwise-constraints` | 10 | hard constraints (budget cap, wheelchair, vegan…) with `constraints` + `expected_behavior` |
| `travelwise-from-traces` | 17 | real requests from traces |

### Evaluators

| Evaluator | Kind | Measures |
|---|---|---|
| `plan_groundedness` | LLM judge | same template as online Plan Groundedness |
| `correct_routing` | code | `must_call` specialists called, none in `must_not_call` |
| `constraint_adherence` | LLM judge | reply vs `expected_behavior`; skipped on rows without it |
| `plan_words` | code | reply length in words (lower = tighter) |
| `latency_s` | code | wall-clock seconds for the whole run |

---

## 8. Fault injection

`travel/faults.py` breaks parts of a turn on purpose so Arize receives errors, slow spans and bad plans.
Five types, each with its own switch.

```mermaid
flowchart TD
    S{{"Supervisor"}} --- H["hallucination<br/>skip_specialists or invent"]
    S --- LE1["llm_errors · latency"]
    S --> Sp["Specialists"]
    Sp --- LE2["llm_errors · latency"]
    Sp --> Tools["weather · city guide<br/>flights · hotels"]
    Tools --- BD["bad_data"]
    Tools --> Ext["Third-party APIs"]
    Ext --- TE["tool_errors · latency"]

    classDef fault fill:#ffe3e3,stroke:#c92a2a,color:#000
    class H,LE1,LE2,BD,TE fault
```

| Type | Hits | What happens | Caught by |
|---|---|---|---|
| `tool_errors` | every `external_call` span, `city_guide_search` | simulated 503 / timeout / 429. Span → ERROR, then normal fallback runs (or agent gets an error ToolMessage) | error-rate views, fallback spans |
| `bad_data` | `weather_forecast`, `city_guide_search`, `flight_search`, `hotel_search` | decoy-city weather (e.g. 31 °C storms in December Lisbon), worst-matching guide entries (RETRIEVER gets `metadata.fault_injected`), flights a day early, hotels 2.5–4× budget cap. All labelled live | City Guide RAG Relevance, constraint checks. Groundedness **passes** (plan repeats a bad brief) |
| `hallucination` | supervisor middleware, enforced | `skip_specialists`: tools removed, prompt replaced, plan from memory. `invent`: final plan rewritten by second model call with invented places, prices, hours; figures changed, caveats removed | Plan Groundedness (6/6 ungrounded in testing), `correct_routing` |
| `latency` | model calls, third-party calls | 3–10 s delay | latency views |
| `llm_errors` | one model call per turn | simulated 429 / timeout / 500 on a failed `ChatOpenAI` span. In a specialist the supervisor sees it; in the supervisor the turn fails | error-rate views |

### Switch it on

| Where | How |
|---|---|
| `.env` (default) | `FAULTS=tool_errors,bad_data` · `FAULT_RATE=0.3` |
| Web UI | sidebar fault panel, sent per request as `faults` in `/api/plan` |
| CLI | `plan.py --faults tool_errors,latency --fault-rate 0.5` |
| Experiments | always `FaultConfig.off()` |

### How often

```mermaid
flowchart LR
    T["New turn"] --> Draw{"per enabled type:<br/>random < FAULT_RATE ?"}
    Draw -- no --> Clean["type inactive this turn"]
    Draw -- yes --> Act["type active"]
    Act --> A1["bad_data, hallucination<br/>fire every time"]
    Act --> A2["tool_errors, latency<br/>each point at 0.5<br/>(POINT_RATES)"]
    Act --> A3["llm_errors<br/>at most once"]
```

At 0.5 per point, some calls stay healthy, so fallbacks still run.

### Labels

| Span | Gets |
|---|---|
| Span where fault fired | tag `fault-injected` · `fault.injected` · `fault.type` · `fault.detail` · event `fault_injected` |
| `travelwise_plan` | `metadata.faults_enabled` · `metadata.faults_fired` · `metadata.fault_details` · `metadata.fault_rate` · tag `fault-injected` if any fired |

Judges don't read these fields. To see which faults the evals caught, filter on the tag.
The hallucination override is not a prompt version: `metadata.prompt_version` still shows the real one,
so nothing extra syncs to Arize.

---

## 9. Commands

Build the RAG index (also built automatically on first run; re-run after editing `city_guides.json`):

```bash
.venv/bin/python -m travel.rag
```

One-shot plan from the CLI:

```bash
.venv/bin/python plan.py "3 days in Lisbon next week, into food and wellness, mid budget, flying from London"
```

Interactive CLI chat:

```bash
.venv/bin/python plan.py
```

Web UI at http://127.0.0.1:8000 (set `PORT` to change):

```bash
.venv/bin/python server.py
```

Prompt experiments (default v1 vs v2, uploaded to Arize; add `--dry-run` for 3 rows locally):

```bash
.venv/bin/python -m arize_config.experiments.prompt_versions
```

Create this project's Arize objects in your space (menu; `--list` to browse, `--dry-run` to preview):

```bash
.venv/bin/python -m arize_config.setup
```

---

## 10. File map

```
tripwise-arize-demo/
├── plan.py                  CLI chat
├── server.py                web server: page + NDJSON agent events (/api/plan)
├── web/                     web UI: HTML, CSS, JS, self-hosted fonts
├── arize_config/            EVERYTHING that goes to Arize (see its README)
│   ├── setup.py             pick what to create in your space, via the ax CLI
│   ├── datasets/            experiment datasets, one JSON per Arize dataset
│   ├── evaluators/          LLM judge templates, judge model, online eval tasks
│   ├── prompts/supervisor.py  supervisor prompt v1–v4 (Prompt Hub)
│   └── experiments/         prompt / model experiments and their scores
└── travel/
    ├── agents.py            specialists, supervisor + specialist wiring, stream_plan() (travelwise_plan span)
    ├── tools.py             city_guide_search, weather_forecast, web_search, flight_search, hotel_search
    ├── serpapi.py           SerpAPI client, quota check, fallback signal
    ├── fallback.py          keyless fallbacks: DuckDuckGo, then LLM knowledge
    ├── rag.py               ChromaDB index build + filtered semantic search
    ├── config.py            env loading, get_llm() model factory (Azure or Vercel)
    ├── tracing.py           Arize AX tracing setup, external_call spans
    ├── faults.py            fault injection: types, per-turn draw, middleware, span labels
    └── data/
        └── city_guides.json        RAG source
```

---

## 11. Known limits

- **Fallback quality drops step by step.** SerpAPI → Tavily → DuckDuckGo → LLM knowledge. The last step is
  flagged UNVERIFIED: prices and venue names there may be wrong.
- **Prices are point-in-time.** Live only via SerpAPI; indicative in any fallback. Nothing is booked.
