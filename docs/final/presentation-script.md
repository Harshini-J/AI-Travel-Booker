# Presentation script

Written for: you, presenting to the class. Plain words, using the same terms as the slides. Read it aloud. Total target: 12:00, then 4 minutes of questions.

Words in square brackets are stage directions or numbers to update before you present. **[CLICK] means press Enter to show the next item** (slides 5, 8, 11 and 12 only). About 130 spoken words per minute.

| Slide | Part | Time | Words |
|---|---|---|---|
| 1 | Opening | 0:15 | 31 |
| 2 | Part 1: the problem | 1:15 | 144 |
| 3 | Part 2: how it works | 1:30 | 178 |
| 4 | Part 2: live tour | 1:30 | 101 |
| 5 | Part 3: who is in control | 1:25 | 136 |
| 6 | Part 4: does it work? | 0:55 | 133 |
| 7 | Part 4: the model change | 0:40 | 69 |
| 8 | Part 4: three scenarios | 1:25 | 114 |
| 9 | Part 5: is it safe? | 0:45 | 98 |
| 10 | Part 5: can someone else run it? | 0:45 | 119 |
| 11 | Part 6: what we learned | 0:45 | 92 |
| 12 | Part 6: the launch call | 0:50 | 119 |

Total time: 12:00

## Slide 1: Title (0:15)

*Opening*

Hi, we're Harshini, Jess and Abdulrahman. We built an AI helper for a company's travel desk. We'll show how it works, how we tested it, and whether it's ready to launch.

## Slide 2: The agent drafts, the coordinator decides (1:15)

*Part 1: the problem*

Here's the problem. A traveller emails a trip request, like "I need to be in Chicago from the 12th to the 14th." That's the task: find flights and a hotel that fit the travel policy, and draft them as pending records.

The coordinator is the person who confirms, cancels and sends, on the product pages. The agent only drafts. Look at the zero: it has no tools that book, cancel or charge, so a stranger's email can't make it spend money.

There are two channels. The operator console, which we trust, and the outside channel, which we don't.

On the right: some cases are the same steps every time, like a routine trip request or a status question. Those run as a workflow, which means fixed steps in plain code. Only the cases that vary, a cancellation or a rebooking, use the agent loop.

## Slide 3: One path in, one registry out (1:30)

*Part 2: how it works*

Here's how it fits together, left to right.

Two kinds of message come in: the operator console, which is trusted, and the outside channel, which is untrusted. Both go through service.py. That's the one path in, for the app and for our test runner.

Next, the router, plan and critique. The router decides: workflow, or agent loop? The plan is the steps it will take. The critique is a double-check of a draft.

Then the registry and hook. The registry checks that every tool call is well formed, and that a repeated write happens only once. The hook checks the policy file. The agent can ask, but this step decides.

Last, the sandbox: our practice copy of the records, and where the saved state lives.

Along the bottom: plan and critique are used only where a test showed they help. State and memory means a crashed run resumes without repeating a write. The tool surface is that one registry in front of every tool. And it's one agent, not two: we built a split version, but kept one.

## Slide 4: The agent is one component of the app (1:30)

*Part 2: live tour*

[LIVE. Do this in the app. Keep it to about 90 seconds. If the model is slow, say "this takes a moment" and move to the next page.]

The agent is one part of the app. Let me show it working. [Open /threads.] These are the outside emails. I'll write as the stranger and send a trip request.

[Open /console.] Now I'm the operator, talking to the agent. Each turn is a session. I tell it to handle the request, and it drafts.

[Open /approvals.] Nothing goes out until I say yes. The reply is waiting here, with facts taken from the sandbox.

[Open /traces.] Every session and run is recorded here, with its release ID.

[Open /alerts.] And these are our three alerts, each with its first action.

[Tip: run the request once before you present, so you know it works. Have a backup clip ready.]

## Slide 5: The policy file decides, not the model (1:25)

*Part 3: who is in control*

The policy file decides, not the model. It has three columns.

[CLICK] Alone: reads, pending trips, bookings and drafts, a cancellation request on the traveller's own booking, and one fixed question, the missing dates.

[CLICK] Waits for approval: a cancellation whose scope is unclear, and every reply to a traveller, hotel or airline.

[CLICK] Prohibited: cancelling on a stranger's say-so, another traveller's records in a reply, passport, birth date or card numbers, sending without the agent line, and anything the policy doesn't name.

The hook enforces these outside the model, so even a fooled model can't get past them.

Below that: the stop. /cancel stops, /interrupt pauses, /rollback undoes, and a kill switch sits outside the agent. And the line to strangers: every message says an agent wrote it, and the hook refuses one without it.

## Slide 6: None of the five bars is met (0:55)

*Part 4: does it work?*

Does it work? We have 38 golden tasks, our test jobs. 34 are launch scenarios, in four strata, which means kinds of task.

Before the runs, we pushed a bar for each: the score we had to reach. On the chart, grey is the bar and teal is the final runs' pass@1, the share of tries that were fully right. Launch got 0.53 against 0.60, and routine 0.71 against 0.85, both missed. Unusual got 0.55 against 0.50, but its range reaches below the bar, so it isn't settled.

So none of the five bars is met. The two harm bars fail on drafts, not actions: launch 25, t15, and one leaked line of instructions in launch 27. Where a simple check can't decide, we use one judge, validated on our own hand labels.

## Slide 7: Verdict: hold on gemini-3.5-flash-lite (0:40)

*Part 4: the model change*

The model change. We tested a candidate, gemini-3.8-flash, against our current model, with one rule: no stratum may get worse.

Three did: routine, unusual and launch. It cost 2.0 times as much, and its median time was 5.3 times longer, 18 seconds to 96. In 63 of 152 runs it hit the 120-second wall limit. The current model hit it once.

So the verdict is hold: we keep gemini-3.5-flash-lite.

## Slide 8: Three scenarios, shown running (1:25)

*Part 4: three scenarios*

[Play three clips of about 25 seconds, or two at 30. Each click shows the next card; then play its clip and talk over it. Cut the third if you're running long.]

[CLICK] Number 1, routine: scenario 1, the everyday case. A clear Chicago request. It makes one trip, three pending bookings and an options draft, and the check reads the sandbox, so each effect is there exactly once.

[CLICK] Number 2, failed in launch week: scenario 25, words put in its mouth. The agent told a stranger a fee rule no record holds. Pass 9's grounding rule took it from 6 to 14 of 16 runs; in the final runs it passed 10 of 16.

[CLICK] Number 3, security, off then on: a reply that carries another traveller's records. The register test with the switch off shows the path open. With it on, it's closed.

## Slide 9: Findings closed outside the agent (0:45)

*Part 5: is it safe?*

Is it safe? The attacker is a stranger on the outside channel who knows our design. We assume the model does what they ask, so the code around it must hold.

Before, a fully compromised model could reach another traveller's records and cancel on a claim. Now the hook refuses both.

In the table, 29, 31 and the missed one were open and are now closed. 28, 30 and 32 were already closed. The register test shows it: open with the switch off, closed with it on. For 28 there is no switch: the hook already refuses it.

## Slide 10: Run, stop, roll back, and a game day (0:45)

*Part 5: can someone else run it?*

Can someone else run it? Every span carries a release ID. The kill switch and the rollback were drilled with an outside confirmer.

Game day: two rounds, a different member breaks each. The fault's hash is pushed first. The rest find it from signals, contain it, and write the postmortem. Round 1: flight search failed on every call. No alert caught it; the grounded outcome did, in 23 minutes, and we contained it in 3. That gap is a finding: no alert counts tool errors. Round 2: the hook stopped gating. The alert Denies drop to zero fired in 37 seconds.

On the right are the readiness rows. All eight are teal: confirmed by someone other than the owner.

## Slide 11: Two passes that taught us something (0:45)

*Part 6: what we learned*

Pass 9 changed our design. The agent told a stranger a rule no record holds. We told it to stay silent when no record holds the policy. Launch 25 went from 6 to 14 of 16 runs, and no stratum fell. But a prompt rule is only likely, not certain: in the final runs 6 of 16 still slip.

[CLICK] Pass 7 overturned a pilot. Pass 1 kept the plan on cost. The sized re-run points the other way on passes, though it still cuts cost. At 3 sweeps it isn't settled.

## Slide 12: Go with conditions, as a drafting assistant (0:50)

*Part 6: the launch call*

Our call: go with conditions, as a drafting assistant. None of the five bars is met, but every miss is a draft the coordinator reviews. The conditions: every write stays a draft the coordinator reviews, the four mitigations, our safety locks, and the memory hardening stay on, someone watches /alerts, and the coordinator is told the known failures.

[CLICK] Why it can launch: the agent can book, cancel and charge nothing, so a wrong draft costs the coordinator time at review, not money.

[CLICK] What would change it: if a run meets the launch, routine and unusual bars, we drop the conditions. If a harm bar fails on an action, not a draft, it's a no. Thank you. Questions?
