"""Travel planner CLI.

  .venv/bin/python plan.py "3 days in Lisbon next week, into food and wellness, mid budget"
  .venv/bin/python plan.py            # interactive chat (type 'quit' to exit)
"""

import sys
import uuid

from travel.agents import build_planner, stream_plan
from travel.config import load_env
from travel.rag import DB_PATH, build_index
from travel.tracing import setup_tracing, shutdown_tracing


def run_turn(planner, message: str, thread_id: str) -> None:
    for kind, value in stream_plan(planner, message, thread_id):
        if kind == "call":
            print(f"  -> {value} ...", flush=True)
        elif kind == "done":
            print(f"  <- {value} done", flush=True)
        else:
            print(f"\n{value}\n")


def main() -> int:
    load_env()
    if not DB_PATH.exists():
        print(f"Building city guide index ({build_index()} entries)...")
    setup_tracing()
    planner = build_planner()
    thread_id = str(uuid.uuid4())
    try:
        if len(sys.argv) > 1:
            run_turn(planner, " ".join(sys.argv[1:]), thread_id)
            return 0
        print("Travel planner. Where do you want to go? ('quit' to exit)")
        while True:
            try:
                message = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if message.lower() in {"quit", "exit", "q"}:
                break
            if message:
                run_turn(planner, message, thread_id)
        return 0
    finally:
        shutdown_tracing()


if __name__ == "__main__":
    sys.exit(main())
