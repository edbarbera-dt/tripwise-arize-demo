"""Web UI for the travel planner: a small Starlette server plus a static page in web/.

  .venv/bin/python server.py            # http://127.0.0.1:8000
  PORT=8080 .venv/bin/python server.py

POST /api/plan {"message", "thread_id", "faults"?: {"enabled": [...], "rate": 0.3}}
(faults omitted = the FAULTS / FAULT_RATE defaults from .env; see travel/faults.py)
streams one turn as newline-delimited JSON:
  {"type": "call",   "agent": "weather_agent", "request": "<brief the supervisor sent>"}
  {"type": "done",   "agent": "weather_agent"}
  {"type": "answer", "markdown": "...", "html": "..."}
  {"type": "error",  "message": "..."}
"""

import asyncio
import json
import os
import threading
from functools import lru_cache
from pathlib import Path

from markdown_it import MarkdownIt
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from travel import faults
from travel.agents import build_planner, stream_plan
from travel.config import load_env
from travel.rag import CATEGORIES, DB_PATH, build_index, known_cities
from travel.tracing import setup_tracing

WEB = Path(__file__).parent / "web"
# html=False escapes any raw HTML the model writes; links open as normal anchors.
md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table")


@lru_cache(maxsize=1)
def get_planner():
    load_env()
    if not DB_PATH.exists():
        build_index()
    setup_tracing()  # once per server process
    return build_planner()


async def index(_: Request):
    return FileResponse(WEB / "index.html")


async def meta(_: Request):
    return JSONResponse({
        "cities": known_cities(),
        "categories": CATEGORIES,
        "faults": {"types": list(faults.FAULT_TYPES), "default": faults.FaultConfig.from_env().as_dict()},
    })


async def plan(request: Request):
    body = await request.json()
    message = str(body.get("message", "")).strip()
    thread_id = str(body.get("thread_id", "")).strip()
    if not message or not thread_id:
        return JSONResponse({"error": "message and thread_id are required"}, status_code=400)
    try:
        requested = body.get("faults")
        fault_config = (faults.FaultConfig.from_env() if requested is None
                        else faults.FaultConfig.parse(requested.get("enabled"), requested.get("rate")))
    except (AttributeError, TypeError, ValueError) as exc:
        return JSONResponse({"error": f"bad faults: {exc}"}, status_code=400)

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def emit(event: dict):
        loop.call_soon_threadsafe(queue.put_nowait, event)

    def run():
        # The whole turn runs on one thread so the travelwise_plan span opens and closes
        # in the same OpenTelemetry context.
        try:
            planner = get_planner()
            briefs: dict[str, list[str]] = {}
            on_call = lambda agent, request: briefs.setdefault(agent, []).append(request)
            for kind, value in stream_plan(planner, message, thread_id, on_call=on_call,
                                           fault_config=fault_config):
                if kind == "answer":
                    emit({"type": "answer", "markdown": value, "html": md.render(value)})
                elif kind == "call":
                    queued = briefs.get(value) or [""]
                    emit({"type": "call", "agent": value, "request": queued.pop(0)})
                else:
                    emit({"type": kind, "agent": value})
        except Exception as exc:  # surfaced to the page, which shows it on the board
            emit({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            emit(None)

    threading.Thread(target=run, daemon=True).start()

    async def events():
        while (event := await queue.get()) is not None:
            yield json.dumps(event) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})


app = Starlette(routes=[
    Route("/", index),
    Route("/api/meta", meta),
    Route("/api/plan", plan, methods=["POST"]),
    Mount("/static", StaticFiles(directory=WEB), name="static"),
])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
