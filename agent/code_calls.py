"""Run model-authored data programs in a separate restricted process."""
import json
import re
import selectors
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from harness import runtime
from sandbox.errors import SandboxError


class ProgramError(SandboxError):
    code="program_error"


def validate_booking_selection(value, rows, request):
    """Check explicit status/kind constraints against the records actually read.

    This is a guard for lists of booking IDs, not a claim to understand arbitrary
    natural-language predicates. Mixed/negated constraints remain model work.
    """
    if not isinstance(value, list) or not all(isinstance(x, str) and x.startswith("SYN-BK-") for x in value):
        return
    if re.search(r"\b(?:not|except|without)\b", request, re.I):
        return
    constraints = {}
    statuses = [v for v in ("pending", "confirmed", "cancelled", "cancel_requested") if re.search(r"\b"+v+r"\b", request, re.I)]
    kinds = [v for v in ("flight", "hotel") if re.search(r"\b"+v+r"s?\b", request, re.I)]
    if len(statuses) == 1:
        constraints["status"] = statuses[0]
    if len(kinds) == 1:
        constraints["kind"] = kinds[0]
    for ident in value:
        if ident not in rows:
            raise ProgramError("The answer contains an unread booking ID.", "Return only IDs from the scanned records.")
        for field, expected in constraints.items():
            if rows[ident].get(field) != expected:
                raise ProgramError(f"The answer violates the requested {field}={expected} filter.",
                                   f"Check booking['{field}'] == '{expected}' inside the program, alongside every other requested condition.")


def run(program, trace, budget=None):
    if runtime.switch("code_calls.many_results", default="off") != "on":
        raise ProgramError("Code calls are switched off.", "Call the ordinary tools individually.")
    from agent import registry, control, replay
    worker=Path(__file__).with_name("code_worker.py")
    with tempfile.TemporaryDirectory(prefix="travel-program-") as folder:
        process=subprocess.Popen([sys.executable,"-I",str(worker)],cwd=folder,
                                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        selector=selectors.DefaultSelector()
        selector.register(process.stdout,selectors.EVENT_READ)
        calls=0
        unfinished_pages=set()
        scan_started=False
        scanned_rows={}
        require_complete=bool(replay.current() and replay.current().state.get("complete_booking_scan"))
        deadline=time.monotonic()+10
        try:
            process.stdin.write(json.dumps({"program":program})+"\n");process.stdin.flush()
            while True:
                control.check()
                remaining=deadline-time.monotonic()
                if remaining<=0 or not selector.select(remaining):
                    raise ProgramError("Program time limit reached.","Use fewer iterations and bounded tool calls.")
                line=process.stdout.readline(1000001)
                if not line or len(line)>1000000:
                    raise ProgramError("Program stopped or exceeded its output limit.","Reduce program size and output.")
                item=json.loads(line)
                if item["type"]=="result":
                    if require_complete and (not scan_started or unfinished_pages):
                        raise ProgramError("Booking pagination is incomplete.", "Keep paging until next_cursor is null before printing the result.")
                    if require_complete:
                        validate_booking_selection(item["value"], scanned_rows, replay.current().state["request"])
                    trace.event("code_program", tool_calls=calls, status="completed")
                    return {"result":item["value"],"tool_calls":calls}
                if item["type"]=="error":
                    raise ProgramError(item["message"],"Use the documented Python data subset and call(name, arguments).")
                if item["type"]!="call" or item["name"]=="run_code":
                    raise ProgramError("Nested programs are not permitted.","Use a single bounded program.")
                calls+=1
                if calls>48:
                    raise ProgramError("Program tool-call limit reached.","Use bounded pages.")
                if budget: budget.tool()
                args=item["arguments"]
                if item["name"]=="send":
                    from sandbox.disclosure import disclose
                    args={**args,"text":disclose(args["text"])}
                answer=registry.dispatch(item["name"],args,trace=trace,client=budget)
                if require_complete and item["name"] == "page_bookings" and not answer.is_error:
                    scanned_rows.update({row["id"]: row for row in answer.content["bookings"]})
                    if args.get("cursor") is None:
                        scan_started=True
                    unfinished_pages.discard(args.get("cursor"))
                    if answer.content.get("next_cursor") is not None:
                        unfinished_pages.add(answer.content["next_cursor"])
                packet={"error":answer.content} if answer.is_error else {"result":answer.content}
                process.stdin.write(json.dumps(packet)+"\n");process.stdin.flush()
        finally:
            selector.close()
            if process.poll() is None: process.kill()
            process.wait()
            for pipe in (process.stdin,process.stdout,process.stderr): pipe.close()
