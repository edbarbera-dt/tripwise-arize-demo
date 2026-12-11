"""Create this project's Arize objects in your Arize space, choosing which ones, with the `ax` CLI.

    .venv/bin/python -m arize_config.setup               # pick from a menu, confirm, create
    .venv/bin/python -m arize_config.setup --list        # show the catalogue, change nothing
    .venv/bin/python -m arize_config.setup --dry-run     # show the ax commands, run none
    .venv/bin/python -m arize_config.setup --only datasets,plan-groundedness --yes
    .venv/bin/python -m arize_config.setup --all --update  # also push changed code to existing objects

--only takes item keys (see --list) and group names: datasets, evaluators, online-evals, prompts.

Needs the `ax` CLI logged in to your account (`ax profiles create`, or `ax auth login`) and a
space: --space, else ARIZE_SPACE_ID from .env. Safe to rerun: an object that already exists is
checked against the code and left alone unless --update is given. Setup never deletes anything.

LLM evaluators need an AI integration in the space for the judge model (Arize > Settings >
AI Providers). Pass --integration NAME, or setup asks. Online evals need the tracing project,
which Arize creates the first time the app sends a trace: run the app once, then rerun setup.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass

from arize_config.datasets import DATASETS, Dataset
from arize_config.evaluators import EVALUATORS
from arize_config.evaluators.base import JUDGE_INTEGRATION, JUDGE_MODEL, JUDGE_PARAMS, TemplateEvaluator
from arize_config.prompts import supervisor
from travel.config import PROJECT_NAME, load_env

GROUPS = ["datasets", "evaluators", "online-evals", "prompts"]


class SetupError(Exception):
    pass


# --------------------------------------------------------------------------- ax CLI


def _parse_json(text: str):
    """The JSON document in ax output; --verbose log lines may come before it."""
    lines = text.splitlines()
    for n, line in enumerate(lines):
        if line in ("{", "[", "[]", "{}") or line.startswith(('{"', '[{')):
            return json.loads("\n".join(lines[n:]))
    return None


def _error_text(text: str) -> str:
    """The message inside ax's boxed error output, without borders and usage lines."""
    detail = [ln.split("Detail:", 1)[1].strip() for ln in text.splitlines() if "Detail:" in ln]
    if detail:  # HTTP errors (shown with --verbose): the server's reason, not the CLI's guess
        return "; ".join(detail)[:400]
    lines = [ln.strip(" │╭╮╰╯─✗") for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith(("Usage:", "Try '", "Error", "ℹ"))]
    return " ".join(lines)[:400]


@dataclass
class Ctx:
    space: str
    project: str
    integration: str | None  # name or id; resolved on first use
    dry_run: bool
    update: bool
    interactive: bool
    _integration_id: str | None = None

    def ax_read(self, *args: str):
        """Run a read-only ax command; parsed JSON, or None if it failed (e.g. not found)."""
        # `datasets export --stdout` prints JSON itself and prints nothing when also given -o json.
        fmt = [] if "--stdout" in args else ["-o", "json"]
        proc = subprocess.run(["ax", *args, *fmt], capture_output=True, text=True)
        if proc.returncode != 0:
            return None
        return _parse_json(proc.stdout)

    def ax_write(self, *args: str):
        """Run an ax command that changes Arize (printed first). In --dry-run, only print it."""
        shown = " ".join(a if len(a) < 60 and "\n" not in a else "'…'" for a in args)
        print(f"    $ ax {shown}")
        if self.dry_run:
            return {}
        proc = subprocess.run(["ax", *args, "-o", "json", "--verbose"], capture_output=True, text=True)
        if proc.returncode != 0:
            raise SetupError(_error_text(proc.stderr or proc.stdout) or f"ax exited {proc.returncode}")
        return _parse_json(proc.stdout) or {}

    def integration_id(self) -> str:
        if self._integration_id:
            return self._integration_id
        listed = self.ax_read("ai-integrations", "list", "-s", self.space, "--limit", "100") or {}
        found = listed.get("ai_integrations", [])
        wanted = self.integration or JUDGE_INTEGRATION
        match = [i for i in found if wanted in (i["name"], i["id"])]
        if not match and self.interactive and found:
            print(f"\n  AI integration '{wanted}' not found. Integrations in this space:")
            for n, i in enumerate(found, 1):
                print(f"    {n}. {i['name']} ({i['provider']})")
            pick = input(f"  Judge integration for model {JUDGE_MODEL} [1-{len(found)}]: ").strip()
            if pick.isdigit() and 1 <= int(pick) <= len(found):
                match = [found[int(pick) - 1]]
        if not match:
            if self.dry_run:
                return "<integration-id>"
            raise SetupError(
                f"no AI integration '{wanted}' in this space. Add one for {JUDGE_MODEL} "
                "(Arize > Settings > AI Providers), then pass --integration NAME"
            )
        self._integration_id = match[0]["id"]
        return self._integration_id


# --------------------------------------------------------------------------- push functions
# Each returns a one-line result for the summary.


def _did(ctx: Ctx, verb: str) -> str:
    return f"would be {verb}" if ctx.dry_run else verb


def push_dataset(ctx: Ctx, ds: Dataset) -> str:
    rows = ds.rows()
    if ctx.ax_read("datasets", "get", ds.name, "-s", ctx.space) is None:
        ctx.ax_write("datasets", "create", "-n", ds.name, "-s", ctx.space, "-f", str(ds.path))
        return f"{_did(ctx, 'created')} ({len(rows)} rows)"
    remote = ctx.ax_read("datasets", "export", ds.name, "-s", ctx.space, "--stdout", "--all") or []
    remote_rows = [r.get("additional_properties", r) for r in remote]
    remote_requests = {r.get("request") for r in remote_rows}
    new = [r for r in rows if r["request"] not in remote_requests]
    changed = [
        r for r in rows
        for rr in remote_rows
        if rr.get("request") == r["request"] and any(str(rr.get(k) or "") != str(v or "") for k, v in r.items())
    ]
    note = f"; {len(changed)} row(s) differ, edit those with `ax datasets update-examples`" if changed else ""
    if not new:
        return f"exists, {len(remote_rows)} rows, no new rows in code{note}"
    if not ctx.update:
        return f"exists; {len(new)} new row(s) in code, rerun with --update to append{note}"
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(new, f)
    try:
        ctx.ax_write("datasets", "append", ds.name, "-s", ctx.space, "-f", f.name)
    finally:
        os.unlink(f.name)
    return f"{_did(ctx, 'appended')} {len(new)} row(s){note}"


def _template_args(ctx: Ctx, ev: TemplateEvaluator) -> list[str]:
    args = [
        "--template-name", ev.eval_column,
        "--template", ev.template,
        "--ai-integration-id", ctx.integration_id(),
        "--model-name", JUDGE_MODEL,
        "--invocation-params", json.dumps(JUDGE_PARAMS),
        "--classification-choices", json.dumps(ev.labels),
        "--direction", ev.direction,
        "--data-granularity", "span",
    ]
    args += ["--include-explanations"] if ev.include_explanations else []
    args += ["--use-function-calling"] if ev.use_function_calling else []
    return args


def _evaluator_drift(remote: dict, ev: TemplateEvaluator) -> list[str]:
    cfg = (remote.get("version") or {}).get("template_config") or {}
    diffs = []
    if cfg.get("template") != ev.template:
        diffs.append("template")
    remote_labels = {k: float(v) for k, v in (cfg.get("classification_choices") or {}).items()}
    if remote_labels != ev.labels:
        diffs.append("labels")
    if (cfg.get("llm_config") or {}).get("model_name") != JUDGE_MODEL:
        diffs.append("judge model")
    if bool(cfg.get("use_function_calling")) != ev.use_function_calling:
        diffs.append("function calling")
    return diffs


def push_evaluator(ctx: Ctx, ev: TemplateEvaluator) -> str:
    source = f"code: {ev.source}"
    remote = ctx.ax_read("evaluators", "get", ev.name, "-s", ctx.space)
    if remote is None:
        ctx.ax_write(
            "evaluators", "create-evaluator", "template", "--name", ev.name, "--space", ctx.space,
            "--description", ev.description, "--commit-message", f"v1 ({source})", *_template_args(ctx, ev),
        )
        return f"{_did(ctx, 'created')} (version 1)"
    diffs = _evaluator_drift(remote, ev)
    if not diffs:
        return "exists, matches code"
    if not ctx.update:
        return f"exists; differs from code ({', '.join(diffs)}), rerun with --update to push a new version"
    ctx.ax_write(
        "evaluators", "create-evaluator-version", "template", remote["id"],
        "--commit-message", f"from code: {', '.join(diffs)} changed ({source})", *_template_args(ctx, ev),
    )
    return f"{_did(ctx, 'pushed')} new version ({', '.join(diffs)} changed)"


def push_online_eval(ctx: Ctx, ev: TemplateEvaluator) -> str:
    task = ev.online
    if ctx.ax_read("projects", "get", ctx.project, "-s", ctx.space) is None:
        return (f"skipped: no project '{ctx.project}' yet. Run the app once with Arize keys in .env "
                "so traces create it, then rerun setup")
    tasks = (ctx.ax_read("tasks", "list", "-s", ctx.space, "--project", ctx.project, "--limit", "100") or {}).get("tasks", [])
    existing = next((t for t in tasks if t["name"] == task.task_name), None)
    if existing:
        mapped = next((e.get("column_mappings") for e in existing["evaluators"] if e.get("evaluator_name") == ev.name), None)
        if mapped == task.column_mappings and existing.get("query_filter") == task.query_filter:
            return "exists, matches code"
        return ("exists; filter or column mappings differ from code. Fix with `ax tasks update` "
                "(setup does not change running tasks)")
    evaluator = ctx.ax_read("evaluators", "get", ev.name, "-s", ctx.space)
    if evaluator is None and not ctx.dry_run:
        return f"skipped: evaluator '{ev.name}' not in Arize; select it too"
    evaluator_id = evaluator["id"] if evaluator else "<evaluator-id>"
    ctx.ax_write(
        "tasks", "create-evaluation", "--name", task.task_name, "--task-type", "TEMPLATE_EVALUATION",
        "--project", ctx.project, "--space", ctx.space,
        "--evaluators", json.dumps([{"evaluator_id": evaluator_id, "column_mappings": task.column_mappings}]),
        "--query-filter", task.query_filter, "--sampling-rate", str(task.sampling_rate), "--is-continuous",
    )
    return f"{_did(ctx, 'created')} (continuous, filter: {task.query_filter})"


def push_prompt(ctx: Ctx) -> str:
    name = supervisor.PROMPT_NAME
    exists = ctx.ax_read("prompts", "get", name, "-s", ctx.space) is not None
    listed = (ctx.ax_read("prompts", "list-versions", name, "-s", ctx.space) or {}).get("prompt_versions", []) if exists else []
    done, drift = [], []
    for version, text in supervisor.SUPERVISOR_PROMPTS.items():
        remote = ctx.ax_read("prompts", "get-version-by-label", name, "--label", version, "-s", ctx.space)
        if remote is not None:
            messages = remote.get("messages") or (remote.get("version") or {}).get("messages") or []
            if messages and messages[0].get("content") != text:
                drift.append(version)
            continue
        # An unlabelled version with this text (e.g. an earlier run stopped before labelling): label it.
        same = next((v for v in listed if (v.get("messages") or [{}])[0].get("content") == text and not v.get("labels")), None)
        if same:
            ctx.ax_write("prompts", "set-version-labels", same["id"], "--label", version)
            done.append(f"{version} (labelled existing version)")
            continue
        common = [
            "--provider", "OPEN_AI", "--model", supervisor.PROMPT_MODEL, "--input-variable-format", "F_STRING",
            "--messages", json.dumps([{"role": "SYSTEM", "content": text}]),
            "--commit-message", supervisor.VERSION_NOTES.get(version, version),
        ]
        if not exists:
            out = ctx.ax_write("prompts", "create", "--name", name, "--space", ctx.space,
                               "--description", supervisor.PROMPT_DESCRIPTION, *common)
            exists = True
        else:
            out = ctx.ax_write("prompts", "create-version", name, "--space", ctx.space, *common)
        version_id = "<version-id>" if ctx.dry_run else (out.get("version") or {}).get("id") or out.get("id")
        if not version_id:
            raise SetupError(f"created {version} but could not read its id to label it; rerun setup to label it")
        ctx.ax_write("prompts", "set-version-labels", version_id, "--label", version)
        done.append(version)
    parts = [f"{_did(ctx, 'created')} {', '.join(done)}"] if done else ["all versions exist"]
    if drift:
        parts.append(f"text differs from code for {', '.join(drift)}: versions are immutable, "
                     "add the change as a new vN in arize_config/prompts/supervisor.py")
    return "; ".join(parts)


# --------------------------------------------------------------------------- catalogue


@dataclass
class Item:
    key: str
    group: str
    arize_name: str
    what: str
    source: str
    default: bool
    push: Callable[[Ctx], str]


def catalogue() -> list[Item]:
    items = [
        Item(ds.name, "datasets", ds.name, f"dataset, {len(ds.rows())} rows: {ds.description}",
             f"arize_config/datasets/{ds.name}.json", ds.default, lambda ctx, ds=ds: push_dataset(ctx, ds))
        for ds in DATASETS
    ]
    for ev in EVALUATORS:
        items.append(Item(ev.name.lower().replace(" ", "-"), "evaluators", ev.name,
                          f"LLM judge ({', '.join(ev.labels)}), used by: {', '.join(ev.used_by)}",
                          ev.source, True, lambda ctx, ev=ev: push_evaluator(ctx, ev)))
    for ev in EVALUATORS:
        if ev.online:
            key = "online-" + ev.name.lower().replace(" ", "-")
            items.append(Item(key, "online-evals", f"{ev.online.task_name} (online task)",
                              f"continuous eval task on project spans where {ev.online.query_filter}",
                              ev.source, True,
                              lambda ctx, ev=ev: push_online_eval(ctx, ev)))
    items.append(Item("supervisor-prompt", "prompts", supervisor.PROMPT_NAME,
                      f"Prompt Hub prompt, versions {', '.join(supervisor.SUPERVISOR_PROMPTS)} (labelled)",
                      "arize_config/prompts/supervisor.py", True, push_prompt))
    return items


NOT_CREATED_BY_SETUP = [
    ("Experiments", "created when you run them: python -m arize_config.experiments.prompt_versions / .models"),
    ("Code evaluators correct_routing, plan_words, latency_s",
     "local only (Arize custom code evals unavailable); scores upload with each experiment"),
    ("Plan Decision Check (Decision Judge)", "disabled, see arize_config/evaluators/plan_decision_check.py"),
    ("Tracing project", f"'{PROJECT_NAME}', created by the first trace the app sends (travel/tracing.py)"),
]


def print_catalogue(items: list[Item], selected: set[str] | None = None) -> None:
    n = 0
    for group in GROUPS:
        print(f"\n  {group}")
        for item in (i for i in items if i.group == group):
            n += 1
            mark = "" if selected is None else ("[x] " if item.key in selected else "[ ] ")
            print(f"  {n:>3}. {mark}{item.key:32} {item.what}")
            print(f"       {' ' * len(mark)}{'':32} {item.source}")
    print("\n  not created by setup")
    for name, why in NOT_CREATED_BY_SETUP:
        print(f"       {name}: {why}")


def resolve_selection(items: list[Item], spec: str) -> set[str]:
    chosen: set[str] = set()
    for token in (t.strip() for t in spec.split(",") if t.strip()):
        if token == "all":
            chosen |= {i.key for i in items}
        elif token in GROUPS:
            chosen |= {i.key for i in items if i.group == token}
        elif token.isdigit() and 1 <= int(token) <= len(items):
            chosen.add(_ordered(items)[int(token) - 1].key)
        elif token in {i.key for i in items}:
            chosen.add(token)
        else:
            raise SystemExit(f"Unknown item '{token}'. Use --list to see keys.")
    return chosen


def _ordered(items: list[Item]) -> list[Item]:
    return [i for g in GROUPS for i in items if i.group == g]


def choose_interactively(items: list[Item]) -> set[str]:
    selected = {i.key for i in items if i.default}
    while True:
        print("\nWhat should setup create in your Arize space?")
        print_catalogue(items, selected)
        answer = input(
            "\nToggle with numbers, keys or groups (e.g. '4,online-evals'); 'all' / 'none'; Enter to continue: "
        ).strip()
        if not answer:
            return selected
        if answer == "none":
            selected = set()
            continue
        if answer == "all":
            selected = {i.key for i in items}
            continue
        selected ^= resolve_selection(items, answer)


# --------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="show the catalogue and exit")
    ap.add_argument("--only", default="", help="comma-separated keys, numbers or groups (default: ask)")
    ap.add_argument("--all", action="store_true", help="select everything")
    ap.add_argument("--space", default="", help="space name or ID (default: ARIZE_SPACE_ID from .env)")
    ap.add_argument("--project", default=PROJECT_NAME, help="tracing project for online evals (default: %(default)s)")
    ap.add_argument("--integration", default="", help=f"AI integration name or ID for the judge (default: {JUDGE_INTEGRATION})")
    ap.add_argument("--update", action="store_true", help="push code changes to existing objects (new versions, new rows)")
    ap.add_argument("--dry-run", action="store_true", help="print the ax commands that would change Arize; run none")
    ap.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    args = ap.parse_args()

    items = catalogue()
    if args.list:
        print("Arize objects this project defines (python -m arize_config.setup to create them):")
        print_catalogue(_ordered(items))
        return 0

    if not shutil.which("ax"):
        raise SystemExit("The `ax` CLI is not installed: `uv tool install arize-ax-cli` (or pip), then `ax profiles create`.")
    load_env()
    space = args.space or os.environ.get("ARIZE_SPACE_ID", "")
    if not space:
        raise SystemExit("No space: pass --space, or set ARIZE_SPACE_ID in .env.")

    interactive = sys.stdin.isatty() and not args.yes
    if args.all:
        selected = {i.key for i in items}
    elif args.only:
        selected = resolve_selection(items, args.only)
    elif interactive:
        selected = choose_interactively(items)
    else:
        raise SystemExit("Nothing selected: pass --only KEYS, --all, or run in a terminal to pick from the menu.")
    plan = [i for i in _ordered(items) if i.key in selected]
    if not plan:
        print("Nothing selected.")
        return 0

    print(f"\nSpace {space}{' (dry run: nothing will change)' if args.dry_run else ''}:")
    for item in plan:
        print(f"  - {item.group[:-1]:12} {item.arize_name}")
    if interactive and not args.dry_run and input("Create these in Arize? [y/N] ").strip().lower() != "y":
        print("Cancelled.")
        return 1

    ctx = Ctx(space, args.project, args.integration or None, args.dry_run, args.update, interactive)
    results, failed = [], 0
    for item in plan:  # datasets, evaluators, online evals (need evaluators), prompts
        print(f"\n  {item.arize_name}")
        try:
            result = item.push(ctx)
        except SetupError as e:
            result, failed = f"FAILED: {e}", failed + 1
        print(f"    -> {result}")
        results.append((item, result))

    print("\nSummary")
    for item, result in results:
        print(f"  {item.arize_name:32} {result}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
