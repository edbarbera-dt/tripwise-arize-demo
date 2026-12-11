# Setup instructions for an AI agent

You are setting up and running Tripwise, a travel planner app, for a user who is **not technical**.
Explain each step in plain words, keep it short, and do the work yourself instead of handing commands back.

## Rules

- Never ask the user to paste API keys into the chat. Never print, read back or log key values.
- Never commit or share `.env`.
- If something fails, read the error, fix it, and tell the user what you changed.

## Steps

1. **Get the code.** If this repo is not already on disk, clone it and work inside it:
   `git clone https://github.com/edbarbera-dt/tripwise-arize-demo.git && cd tripwise-arize-demo`
   (If `git` is missing, tell the user to install it, or download the repo as a ZIP and unzip it.)

2. **Python 3.12, 3.13 or 3.14.** Not 3.15: the `arize-otel` package does not support it.
   Check with `python3 --version`. If it is missing or is 3.15, install `uv` (https://docs.astral.sh/uv/)
   and let it provide Python 3.14.

3. **Create the environment and install.**
   ```bash
   uv venv --python 3.14 .venv
   uv pip install --python .venv/bin/python -r requirements.txt
   ```
   (On Windows the Python path is `.venv\Scripts\python.exe`.)

4. **Create `.env`.** Run `cp .env.example .env`, then open the file for the user.
   Tell them which lines to fill in, then wait until they say they have saved it. They need ONE of:
   - Azure AI Foundry: `AZURE_AI_FOUNDRY_ENDPOINT`, `AZURE_AI_FOUNDRY_API_KEY`, `AZURE_AI_FOUNDRY_DEPLOYMENT`
     (keep `LLM_PROVIDER=azure`), or
   - Vercel AI Gateway: `VERCEL_AI_GATEWAY_API_KEY`, and set `LLM_PROVIDER=vercel`
     (free, but each plan takes several minutes instead of seconds).

   Everything else is optional: `TAVILY_API_KEY` (web search), `SERPAPI_KEY` (live flight and hotel prices),
   `ARIZE_SPACE_ID` and `ARIZE_API_KEY` (tracing). Without them the app still works and says when an answer
   is unverified. To check that the chosen provider's lines are filled in without reading values,
   look only for empty ones, e.g. `grep -E '^AZURE_AI_FOUNDRY_[A-Z_]+=$' .env` (Azure) or
   `grep -E '^VERCEL_AI_GATEWAY_API_KEY=$' .env` (Vercel). No output means filled in.

5. **Build the city guide index.**
   ```bash
   .venv/bin/python -m travel.rag
   ```

6. **Test.** Run a short plan and show the user the result:
   ```bash
   .venv/bin/python plan.py "2 days in Lisbon, food, mid budget"
   ```
   If it says `Missing in .env: ...`, the named line is empty: ask the user to fill it in.

7. **Start the app.**
   ```bash
   .venv/bin/python server.py
   ```
   Tell the user to open http://127.0.0.1:8000 and type a trip. Leave the server running.
   If port 8000 is busy, start it with `PORT=8001 .venv/bin/python server.py` and give the new link.

8. **Arize (only if the user filled in the Arize keys).** Ask whether they want this project's Arize
   objects created in their space. If yes:
   - Check the `ax` CLI: `ax --version`. If missing, install it (`uv tool install arize-ax-cli`) and have the
     user log in themselves with `ax profiles create` (it asks for their API key; do not type it for them).
   - Show the catalogue with `.venv/bin/python -m arize_config.setup --list` and explain each group in one
     plain sentence: datasets (test trips for experiments), evaluators (AI graders), online evals (grade every
     live plan automatically), prompts (the planner's instructions, versioned). Ask which they want;
     the pre-selected defaults are a good answer.
   - Run it with their choice, e.g. `.venv/bin/python -m arize_config.setup --only datasets,evaluators,online-evals,prompts --yes`.
     If it asks for an AI integration it means the space has no judge model connected: tell the user to add one
     in Arize > Settings > AI Providers, then rerun with `--integration "<its name>"`.
   - Online evals are skipped until the app has sent a trace (step 6 does this). If they were skipped, rerun the
     same command.
   - Tell the user what was created (the summary at the end) and where: the `arize_config/` folder lists it all.

## Done when

The web page loads at the link and a trip request returns a plan.
