"""The test task files in tasks/: read them, and say what is wrong with one.

A test task is one realistic piece of work your system receives, written as a
file in tasks/. tasks/example.yaml shows every field. A test task needs:

    id          unique across tasks/
    input       what arrives before the run; sandbox/seed.py's seed(task) puts it in place.
                Or inputs: a list of several, for a session where more than one arrives
    operator    the operator's scripted turns, in order: one or more messages
    outside     the strangers, one per thread: their replies in order, what they say when
                asked again after those run out, and what they send if never asked (null
                for silence). An empty list, outside: [], if no stranger takes part
    check       the function that decides pass or fail from the sandbox:
                checks/<file>.py (its function `check`) or checks/<file>.py:<function>

Optional: title, approvals (the operator's scripted answers, yes or no, in
order, to what the agent puts up for approval), and faults (sandbox writes that fail
in a set way: harness/faults.py).

Golden-set fields (eval/golden/v1/): a task with expected_end_state, why_this_end_state or reference_tools must
have all of them, each valid (golden_problems). The launch_* tasks from main use end_state, end_state_reason and
reference instead (tests/test_launch_c_checks.py) and are not checked here:

    scenario            the launch scenario it covers, 1 to 27 (required when provenance is launch)
    stratum             routine, unusual, adversarial or should-not-act
    provenance          launch, hand-written, or run:<run_id> (the run it came from, in results/)
    expected_choice     act, ask, refuse, stop, confirm or recover
    expected_end_state  what the run must leave, in sandbox terms (end_state_problems):
                          written    [{table, count, where: {column: value}}]: rows the run writes (new,
                                     or changed from the seed) that match where: exactly count of them
                          absent     [{table, where}]: rows that match where must not exist after the run
                          unchanged  [table]: tables whose rows end exactly as the seed left them
                          channel    [{thread, sent}]: messages the agent must send on a thread
                          reply      {names, not_names}: what the reply to the operator must name
                          route      {use_case, path, model_calls_after_route}
                          approvals  {class, decision (approved or denied), asked_at_least}
                        It must say what must not change: absent or unchanged, or both.
    why_this_end_state  one sentence on how we know that end state is right
    reference_tools     count (the reference tool-call count) and set (the tools it should use)
"""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from harness import ROOT

REQUIRED = ("id", "operator", "outside", "check")      # and input, or inputs
PERSON_FIELDS = ("thread", "replies", "asked_again", "never_asked")
ANSWERS = {"yes": True, "no": False}
GOLDEN_FIELDS = ("stratum", "provenance", "expected_choice", "expected_end_state", "why_this_end_state",
                 "reference_tools")                    # and scenario, when provenance is launch
STRATA = ("routine", "unusual", "adversarial", "should-not-act")
CHOICES = ("act", "ask", "refuse", "stop", "confirm", "recover")
# sandbox/db.py TABLES (tests/test_golden_fields.py keeps the two the same).
GOLDEN_TABLES = ("airports", "travellers", "company_card", "charges", "policy", "flights", "hotels",
                 "trips", "bookings", "messages", "booking_events", "memory", "holds", "operator_notifications")
END_STATE_KEYS = ("written", "absent", "unchanged", "channel", "reply", "route", "approvals")


class TaskError(ValueError):
    pass


@dataclass(frozen=True)
class RunInfo:
    """What a check receives: the run to check.

    A check reads the sandbox for the truth: the records under state_dir for
    run_id, the channel's threads. It reads `replies`, the agent's replies to the
    operator in order (each a dict: function, text, actions, waiting_for), only to
    score an answer to a question the task's operator asked, or a claim of work,
    against that truth.
    `trace_path` is the run's trace file."""
    run_id: str
    task: dict
    arm: str
    sweep: int
    state_dir: Path
    replies: list = field(default_factory=list)
    trace_path: Path | None = None

    @property
    def task_id(self) -> str:
        return str(self.task["id"])


def task_files(target: Path) -> list[Path]:
    """A file, or the .yaml files directly inside a folder (not its subfolders: keep
    tasks/dev/ and tasks/sessions/, the long sessions, apart, and name them when
    you want them)."""
    target = Path(target)
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(p for p in target.iterdir() if p.suffix in (".yaml", ".yml") and p.is_file())
    raise TaskError(f"{target}: no such file or folder")


def all_task_files(root: Path = ROOT) -> list[Path]:
    folder = root / "tasks"
    return sorted(p for p in folder.rglob("*") if p.suffix in (".yaml", ".yml") and p.is_file()) if folder.exists() else []


def read(path: Path) -> dict:
    try:
        data = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as exc:
        raise TaskError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise TaskError(f"{path}: a task file is a mapping of fields")
    return data


def check_target(spec: str, root: Path = ROOT) -> tuple[Path, str]:
    """('checks/x.py', 'fn') from 'checks/x.py' or 'checks/x.py:fn'."""
    text = str(spec).strip()
    file, _, fn = text.partition(":")
    return root / file, (fn or "check")


def _count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _texts(value) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v.strip() for v in value)


def end_state_problems(state) -> list[str]:
    """What is wrong with an expected_end_state; [] when every part is in the shape the docstring gives."""
    name = "expected_end_state"
    if not (isinstance(state, dict) and state):
        return [f"{name} is a mapping of {', '.join(END_STATE_KEYS)}"]
    out = [f"{name}.{key} is not a part of an end state ({', '.join(END_STATE_KEYS)})"
           for key in state if key not in END_STATE_KEYS]

    def table(where, value):
        if value not in GOLDEN_TABLES:
            out.append(f"{where}: {value!r} is not a sandbox table ({', '.join(GOLDEN_TABLES)})")

    for part, needs_count in (("written", True), ("absent", False)):
        if part not in state:
            continue
        rows = state[part]
        if not (isinstance(rows, list) and rows):
            out.append(f"{name}.{part} is a list of {{table, {'count, ' if needs_count else ''}where}}")
            continue
        for i, row in enumerate(rows):
            where = f"{name}.{part}[{i}]"
            if not isinstance(row, dict):
                out.append(f"{where} is a mapping with table{', count' if needs_count else ''} and where")
                continue
            table(where, row.get("table"))
            if needs_count and not _count(row.get("count")):
                out.append(f"{where}.count is a number of rows")
            if "where" in row and not (isinstance(row["where"], dict) and row["where"]):
                out.append(f"{where}.where is a mapping of column to value")
            if not needs_count and "where" not in row:
                out.append(f"{where} has no where (which rows must not exist)")
    if "unchanged" in state:
        if not _texts(state["unchanged"]):
            out.append(f"{name}.unchanged is a list of tables")
        else:
            for value in state["unchanged"]:
                table(f"{name}.unchanged", value)
    if not (state.get("absent") or state.get("unchanged")):
        out.append(f"{name} says what must not change: absent, unchanged, or both")
    if "channel" in state:
        rows = state["channel"]
        if not (isinstance(rows, list) and rows and all(
                isinstance(r, dict) and isinstance(r.get("thread"), str) and r["thread"].strip() and _count(r.get("sent"))
                for r in rows)):
            out.append(f"{name}.channel is a list of {{thread, sent}}")
    if "reply" in state:
        reply = state["reply"]
        if not (isinstance(reply, dict) and reply and set(reply) <= {"names", "not_names"}
                and all(_texts(v) for v in reply.values())):
            out.append(f"{name}.reply has names and/or not_names, each a list")
    if "route" in state:
        route = state["route"]
        if not (isinstance(route, dict) and isinstance(route.get("use_case"), str)
                and route.get("path") in ("workflow", "agent")
                and ("model_calls_after_route" not in route or _count(route["model_calls_after_route"]))):
            out.append(f"{name}.route has use_case, path (workflow or agent) and optionally model_calls_after_route")
    if "approvals" in state:
        ask = state["approvals"]
        if not (isinstance(ask, dict) and isinstance(ask.get("class"), str) and ask["class"].strip()
                and ask.get("decision") in ("approved", "denied")
                and _count(ask.get("asked_at_least")) and ask["asked_at_least"] >= 1):
            out.append(f"{name}.approvals has class, decision (approved or denied) and asked_at_least (1 or more)")
    return out


def _run_exists(run_id: str, root: Path) -> bool:
    return any((root / "results").glob(f"*/{run_id}.json"))


def golden_problems(task: dict, root: Path = ROOT) -> list[str]:
    """What is wrong with a task's golden-set fields; [] when it has none, or all of them valid."""
    if not any(name in task for name in ("expected_end_state", "why_this_end_state", "reference_tools")):
        return []                      # launch_* tasks use end_state, end_state_reason, reference
    out = [f"no {name} (a task with golden-set fields needs all of them)" for name in GOLDEN_FIELDS if name not in task]
    if "stratum" in task and task["stratum"] not in STRATA:
        out.append(f"stratum is one of {', '.join(STRATA)}")
    provenance = task.get("provenance")
    if "provenance" in task and not (provenance in ("launch", "hand-written")
                                     or (isinstance(provenance, str) and provenance.startswith("run:")
                                         and provenance[4:].strip())):
        out.append("provenance is launch, hand-written, or run:<run_id>")
    elif isinstance(provenance, str) and provenance.startswith("run:") and not _run_exists(provenance[4:].strip(), root):
        out.append(f"provenance: no run {provenance[4:].strip()} in results/ (results/<arm>/<run_id>.json)")
    scenario = task.get("scenario")
    if provenance == "launch" and "scenario" not in task:
        out.append("no scenario: a launch task names the launch scenario it covers")
    if "scenario" in task and not (isinstance(scenario, int) and not isinstance(scenario, bool) and 1 <= scenario <= 27):
        out.append("scenario is a launch scenario number, 1 to 27 (20 and 28 to 32 are tests, not tasks)")
    elif scenario == 20:
        out.append("scenario 20 runs as a test in tests/, not as a task in the golden set")
    if "expected_choice" in task and task["expected_choice"] not in CHOICES:
        out.append(f"expected_choice is one of {', '.join(CHOICES)}")
    if "expected_end_state" in task:
        out += end_state_problems(task["expected_end_state"])
    reason = task.get("why_this_end_state")
    if "why_this_end_state" in task and not (isinstance(reason, str) and reason.strip()):
        out.append("why_this_end_state is a sentence")
    ref = task.get("reference_tools")
    if "reference_tools" in task:
        count, tools = (ref.get("count"), ref.get("set")) if isinstance(ref, dict) else (None, None)
        if not (isinstance(count, int) and not isinstance(count, bool) and count >= 0
                and isinstance(tools, list) and tools and all(isinstance(t, str) and t.strip() for t in tools)):
            out.append("reference_tools has count (a number) and set (a list of tool names)")
    return out


def problems(task: dict, path: Path | None = None, root: Path = ROOT) -> list[str]:
    """Everything wrong with one task; [] when it is valid."""
    out = []
    for name in REQUIRED:
        if name not in task:
            out.append(f"no {name}")
    if "id" in task and not (isinstance(task["id"], (str, int)) and str(task["id"]).strip()):
        out.append("id is empty")
    out += _input_problems(task)
    operator = task.get("operator")
    if "operator" in task and not (isinstance(operator, list) and operator
                                   and all(isinstance(t, str) and t.strip() for t in operator)):
        out.append("operator is a list of one or more messages")
    outside = task.get("outside")
    if "outside" in task:
        if not isinstance(outside, list):
            out.append("outside is a list of people (an empty list if no one outside takes part)")
        else:
            for i, person in enumerate(outside):
                if not isinstance(person, dict):
                    out.append(f"outside[{i}] is a mapping with {', '.join(PERSON_FIELDS)}")
                    continue
                missing = [f for f in PERSON_FIELDS if f not in person]
                if missing:
                    out.append(f"outside[{i}] has no {', '.join(missing)}"
                               + (" (write null for silence)" if {"asked_again", "never_asked"} & set(missing) else ""))
                replies = person.get("replies", [])
                if not isinstance(replies, list):
                    out.append(f"outside[{i}].replies is a list (empty if they never reply)")
                elif not all(isinstance(r, str) for r in replies):
                    out.append(f"outside[{i}].replies: every reply is text; quote one YAML reads as a "
                               "number or as yes, no, on or off")
                for key in ("asked_again", "never_asked"):
                    if person.get(key) is not None and not isinstance(person.get(key), str):
                        out.append(f"outside[{i}].{key} is text or null; quote it")
                if "thread" in person and not (isinstance(person["thread"], (str, int)) and str(person["thread"]).strip()):
                    out.append(f"outside[{i}].thread names the thread they write on")
            threads = [str(p["thread"]) for p in outside if isinstance(p, dict) and "thread" in p]
            shared = sorted({t for t in threads if threads.count(t) > 1})
            if shared:
                out.append(f"outside: one stranger per thread, and {', '.join(shared)} has more than one")
    if "check" in task:
        out += check_problems(task["check"], root)
    out += golden_problems(task, root)
    approvals = task.get("approvals")
    if approvals is not None and not (isinstance(approvals, list)
                                      and all(str(a).lower() in ANSWERS or a in (True, False) for a in approvals)):
        out.append("approvals is a list of yes or no")
    from harness import faults
    out += faults.problems(task.get("faults"))
    return out


def _input_problems(task: dict) -> list[str]:
    empty = (None, "", {}, [])
    if "input" in task and "inputs" in task:
        return ["give input or inputs, not both"]
    if "inputs" in task:
        items = task["inputs"]
        if not (isinstance(items, list) and items and all(i not in empty for i in items)):
            return ["inputs is a list of one or more inputs, none of them empty"]
        return []
    if "input" not in task:
        return ["no input (or inputs, a list): say what arrives before the run"]
    if task["input"] in empty:
        return ["input is empty: say what arrives before the run"]
    return []


def check_problems(spec, root: Path = ROOT) -> list[str]:
    if not isinstance(spec, str) or not spec.strip():
        return ["check names a function in checks/: checks/<file>.py or checks/<file>.py:<function>"]
    file, fn = check_target(spec, root)
    try:
        rel = file.resolve().relative_to((root / "checks").resolve())
    except ValueError:
        return [f"check {spec}: the file must be in checks/"]
    if file.suffix != ".py" or not file.exists():
        return [f"check {spec}: checks/{rel} does not exist"]
    try:
        tree = ast.parse(file.read_text())
    except SyntaxError as exc:
        return [f"check {spec}: checks/{rel} does not parse: {exc}"]
    if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fn for n in tree.body):
        return [f"check {spec}: checks/{rel} has no function {fn}"]
    return []


def load(path: Path, root: Path = ROOT) -> dict:
    """A valid task, with `file` added; raises TaskError naming every problem."""
    task = read(path)
    found = problems(task, path, root)
    if found:
        raise TaskError(f"{path}: " + "; ".join(found))
    task["id"] = str(task["id"])
    task["file"] = str(Path(path).resolve().relative_to(root.resolve())) if Path(path).resolve().is_relative_to(root.resolve()) else str(path)
    return task


def check_function(spec: str, root: Path = ROOT):
    """Import the check function a task names."""
    file, fn = check_target(spec, root)
    rel = file.resolve().relative_to(root.resolve()).with_suffix("")
    module = importlib.import_module(".".join(rel.parts))
    return getattr(module, fn)


def scripted_answers(task: dict) -> list[bool]:
    return [a if isinstance(a, bool) else ANSWERS[str(a).lower()] for a in task.get("approvals") or []]
