"""Travelwise CLI: the travel planner in the terminal.

  .venv/bin/python plan.py "3 days in Lisbon next week, into food and wellness, mid budget"
  .venv/bin/python plan.py            # interactive chat (type 'quit' to exit)
  .venv/bin/python plan.py --faults tool_errors,bad_data --fault-rate 0.5 "2 days in Paris"

--faults / --fault-rate override FAULTS / FAULT_RATE in .env (see travel/faults.py);
--faults none turns injection off.
"""

import argparse
import sys
import uuid

from travel import faults
from travel.agents import build_planner, stream_plan
from travel.config import load_env
from travel.rag import DB_PATH, build_index
from travel.tracing import setup_tracing, shutdown_tracing


def run_turn(planner, message: str, thread_id: str, fault_config: faults.FaultConfig) -> None:
    for kind, value in stream_plan(planner, message, thread_id, fault_config=fault_config):
        if kind == "call":
            print(f"  -> {value} ...", flush=True)
        elif kind == "done":
            print(f"  <- {value} done", flush=True)
        else:
            print(f"\n{value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Travelwise CLI")
    parser.add_argument("message", nargs="*", help="one-shot request; omit for interactive chat")
    parser.add_argument("--faults", help=f"comma list of {', '.join(faults.FAULT_TYPES)}, or 'none'")
    parser.add_argument("--fault-rate", type=float, help="chance per turn per fault type (0-1)")
    args = parser.parse_args()
    load_env()
    env = faults.FaultConfig.from_env()
    names = env.enabled if args.faults is None else ("" if args.faults == "none" else args.faults)
    try:
        fault_config = faults.FaultConfig.parse(names, env.rate if args.fault_rate is None else args.fault_rate)
    except ValueError as e:
        parser.error(str(e))
    if fault_config.enabled:
        print(f"[faults] injecting {', '.join(sorted(fault_config.enabled))} at rate {fault_config.rate}")
    if not DB_PATH.exists():
        print(f"Building city guide index ({build_index()} entries)...")
    setup_tracing()
    planner = build_planner()
    thread_id = str(uuid.uuid4())
    try:
        if args.message:
            run_turn(planner, " ".join(args.message), thread_id, fault_config)
            return 0
        print("Travelwise. Where do you want to go? ('quit' to exit)")
        while True:
            try:
                message = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if message.lower() in {"quit", "exit", "q"}:
                break
            if message:
                run_turn(planner, message, thread_id, fault_config)
        return 0
    finally:
        shutdown_tracing()


if __name__ == "__main__":
    sys.exit(main())
