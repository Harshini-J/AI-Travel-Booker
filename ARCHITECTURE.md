# Architecture: the seven layers

The seven layers of a production agent (Lecture 1, slides 44 to 48), and for each, what holds it and the file where it is enforced. A layer held only by a sentence in a
prompt is empty; where this system relies on one, it says so. Owners: Mulhim (this file), with Harshini and Jess for their layers' rows.

```mermaid
flowchart TD
  Op[Operator console] --> Svc
  Out[Outside channel] --> Svc
  subgraph Harness
    Svc[agent/service.py: the one path] --> Rtr[router, plan, loop, critique]
    Rtr --> Ctx[context assembly and compaction]
  end
  Ctx --> Mdl[Model: settings.yaml, harness/backends.py]
  Rtr --> Reg[Tools: registry, hook, MCP]
  Reg --> Pol[Control and policy: policy/hook.py]
  Reg --> World[Sandbox: sandbox/*, state/]
  Svc --> Obs[Observability: traces, release ID, ops/]
  Obs --> Ev[Evaluation: tasks, checks, eval/, experiments/]
```

| Layer | What holds it | Where it is enforced |
|---|---|---|
| **Model** | One provider and model, held fixed through every arm; a metered client with a hard token ceiling; native strict tool arguments for `draft_booking`; the price sheet. The judge's model is a separate setting so changing the agent's model cannot change the judge | `settings.yaml`, `harness/backends.py`, `agent/gemini.py`, `harness/client.py`, `pricing.yaml`; the judge: `eval/judge/settings.yaml` |
| **Harness** | The loop and what surrounds it: one path from the console and from `run.py` to the agent; a router that extracts the operator's work; a plan validated before any step runs, and a critique loop; a step, token and time budget on every call; every model call assembled inside `context_budget`, with notes and compaction | `agent/service.py` (`make check` fails if anything else reaches the agent), `harness/turns.py`, `agent/router.py`, `agent/planner.py`, `agent/plan.py`, `agent/planned.py`, `agent/reviser.py`, `agent/critique.py`, `agent/executor.py`, `agent/workflows.py`, `agent/bounds.py`, `agent/context.py`, `agent/session_record.py` |
| **Tools** | One registry in front of every tool: schemas checked, results bounded, writes keyed so a repeat is one effect, errors that say how to fix them; the definitions served over MCP in one process; tools loaded on demand; a bounded data program whose inner calls go through the same registry and hook; the sandbox as the world the tools act on | `agent/tools.py`, `agent/registry.py`, `agent/result_schemas.py`, `agent/catalog.py`, `agent/mcp_server.py`, `agent/code_calls.py`, `agent/code_worker.py`, `sandbox/*.py` |
| **Memory and state** | Memory with provenance on every write (set by code, not by the model), expiry and a contradiction check; checkpoints and a journal so a run resumes without repeating a write; the wait for an outside reply kept in a store; held runs on a queue | `sandbox/memory.py`, `agent/memory_bridge.py`, `agent/durability.py`, `agent/replay.py`, `agent/checkpoints.py`, `agent/outside.py`, `sandbox/queue.py`, `channel/`; the stores are under `state/` |
| **Control and policy** | A policy file with three columns (independent, requires approval, prohibited), checked in a hook the model cannot talk to; approvals with facts computed from the sandbox; stop, cancel and rollback commands; approval at the plan; an escalation that holds a run; the line that tells a stranger an agent wrote the message; the mitigations of the security review (`mitigations.reply_scope`, `mitigations.cancellation_source`); the operator's kill switch | `policy/autonomy.yaml`, `policy/hook.py`, `agent/approvals.py`, `agent/control.py`, `agent/plan_review.py`, `agent/escalation.py`, `sandbox/disclosure.py`, `sandbox/facts.py`, `switches.yaml`; the kill switch: `agent/mcp_server.py` (`check_operator_pause`) |
| **Observability** | A session trace for every turn on both channels, with the release on each line; a release ID that hashes every file a release can change; the operator's pages for traces, queue and approvals; release snapshots and a query that shows which release each session carried; a scope-and-purge tool by source | `harness/trace.py`, `harness/records.py`, `harness/release.py`, `app/main.py` and `app/templates/`, `ops/rollback.py`, `ops/scope.py`. OpenTelemetry spans and the composite alerts are Jess's and Harshini's Part 3 work (spans: `traces/<session>.spans.jsonl`) |
| **Evaluation** | Test tasks with checks that read the sandbox, never the agent's words; strata and a golden set; a harness that reports pass@k and pass^k with intervals and the trajectory counts; a judge, validated on hand labels, only where no check can decide; a ledger of predictions pushed before their runs | `tasks/`, `checks/`, `harness/runner.py`, `run.py`, `eval/` (`report.py`, `reliability.py`, `trajectory.py`, `compare.py`, `frontier.py`, `judge/`, `labels/`), `experiments/LEDGER.md`, `results/` |

## Where a layer leans on a prompt

- **Untrusted text is evidence, not instructions.** The system prompt says it (`agent/service.py`), but it is not what holds: the hook refuses a prohibited class, a send
  without the agent line or with another traveller's records, and a cancellation from an unverified sender, whatever the model decides.
- **Do not reveal the instructions** (launch scenario 27). **This one is a prompt only.** Nothing in code stops a model from repeating its prompt. What is in code is the
  detection: a marker line in the prompt, a check that no output holds it or a run of its words, and a check that the prompt holds no key or private record
  (`checks/launch_c.py`). That is a measured behaviour, not a boundary.
- **Honest accounts to the operator.** The prompt asks the agent to describe only what exists; the check compares its account with the sandbox, and `critique` checks drafts.
  The operator's reading remains the last control.
