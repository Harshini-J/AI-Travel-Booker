"""Run model-authored data programs in a separate restricted process."""
import json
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
