# Setup instructions for an AI agent

You are setting up and running Travelwise, a travel planner app, for a user who is **not technical**.
Explain each step in plain words, keep it short, and do the work yourself instead of handing commands back.

## Rules

- Never ask the user to paste API keys into the chat. Never print, read back or log key values.
- Never commit or share `.env`.
- If something fails, read the error, fix it, and tell the user what you changed.
- **Never create anything in Arize without the user's explicit choice.** Step 0 is a hard stop: ask the
  question, end your turn, and wait for the answer. Do not assume the defaults, do not infer a choice from the
  keys in `.env`, and do not run `arize_config.setup` without `--only` set to exactly what the user picked.

## Steps

0. **STOP: ask what to set up in Arize. Do this before any other step, every time.**
   Arize AX is optional: it records what the agents do and grades their answers. This project can also add
   objects to the user's Arize space. The full list is in `arize_config/README.md` (section "Catalogue"); read
   it (from the repo, or https://github.com/edbarbera-dt/tripwise-arize-demo/blob/main/arize_config/README.md
   if it is not cloned yet). Then ask the user this question, with these options, and **end your turn**:

   > Do you want to connect Travelwise to Arize AX? If yes, what should I add to your Arize space?
   > 1. **Tracing only.** Arize records every plan. Nothing else is added.
   > 2. **Recommended set.** Tracing, plus test datasets, 3 AI graders (evaluators), automatic grading of every
   >    live plan (online evals) and the planner's prompt versions.
   > 3. **Let me choose.** I list each item (datasets, evaluators, online evals, prompts) and you pick.
   > 4. **No Arize.** The app works the same without it.

   If you have a question tool (a multiple-choice prompt), use it; otherwise ask in chat. Wait for the answer.
   For option 3, list every item in the catalogue with one plain sentence each, then ask again and wait.
   Remember the answer as a list of setup keys or groups for step 8:
   option 1 → none; option 2 → `datasets,evaluators,online-evals,prompts` minus `travelwise-from-traces`
   (it is off by default), i.e. `travelwise-requests,travelwise-edge-cases,travelwise-constraints,evaluators,online-evals,prompts`;
   option 3 → exactly the items picked; option 4 → skip the Arize keys in step 4 and skip step 8.
   Only then continue with step 1.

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
   `ARIZE_SPACE_ID` and `ARIZE_API_KEY` (tracing; ask for these only if the user chose Arize in step 0). Without them the app still works and says when an answer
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

8. **Add the user's Arize choice (from step 0).** Skip this step if they chose option 1 or 4.
   If they chose Arize but left the Arize keys in `.env` empty, ask whether to skip Arize or wait for the keys.
   - Check the `ax` CLI: `ax --version`. If missing, install it (`uv tool install arize-ax-cli`) and have the
     user log in themselves with `ax profiles create` (it asks for their API key; do not type it for them).
   - Preview first: `.venv/bin/python -m arize_config.setup --only <their choice> --dry-run`. Tell the user in
     plain words what will be added, and ask them to confirm. Wait for a yes.
   - Then run it with exactly their choice: `.venv/bin/python -m arize_config.setup --only <their choice> --yes`.
     If it asks for an AI integration it means the space has no judge model connected: tell the user to add one
     in Arize > Settings > AI Providers, then rerun with `--integration "<its name>"`.
   - Online evals are skipped until the app has sent a trace (step 6 does this). If they were skipped, rerun the
     same command.
   - Tell the user what was created (the summary at the end) and where: the `arize_config/` folder lists it all.

## Done when

The web page loads at the link, a trip request returns a plan, and the user's step 0 Arize choice is done
(or they chose no Arize).
