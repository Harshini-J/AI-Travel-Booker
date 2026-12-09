# Presentation script

Written for: you, presenting to the class. Plain words, using the same terms as the slides. Read it aloud. Total target: 12:00, then 4 minutes of questions.

Words in square brackets are stage directions or numbers to update before you present. **[CLICK] means press Enter to show the next item** (slides 5, 8, 11 and 12 only). About 130 spoken words per minute.

| Slide | Part | Time | Words |
|---|---|---|---|
| 1 | Opening | 0:15 | 30 |
| 2 | Part 1: the problem | 1:10 | 145 |
| 3 | Part 2: how it works | 1:20 | 173 |
| 4 | Part 2: live tour | 1:20 | 104 |
| 5 | Part 3: who is in control | 1:06 | 142 |
| 6 | Part 4: does it work? | 1:02 | 133 |
| 7 | Part 4: the model change | 0:34 | 72 |
| 8 | Part 4: three scenarios | 1:15 | 121 |
| 9 | Part 5: is it safe? | 1:17 | 167 |
| 10 | Part 5: can someone else run it? | 1:00 | 130 |
| 11 | Part 6: what we learned | 0:46 | 98 |
| 12 | Part 6: the launch call | 0:54 | 117 |

Total time: 11:59

## Slide 1: Title (0:15)

*Opening*

Hi, we're Harshini, Jess and Abdulrahman. We built an AI helper for a company's travel desk. Today: how it works, how we tested it, and whether it's ready to launch.

## Slide 2: The agent drafts, the coordinator decides (1:10)

*Part 1: the problem*

Let's start with the problem. A traveller emails a trip request, like "I need to be in Chicago from the 12th to the 14th." The task: find flights and a hotel that fit the travel policy, and draft them as pending records.

So who decides? The coordinator, the person who confirms, cancels and sends, on the product pages. The agent only drafts. See the zero: it has no tools that book, cancel or charge, so a stranger's email can't make it spend money.

Messages come in on two channels: the operator console, which we trust, and the outside channel, which we don't.

On the right: some cases are the same steps every time, like a routine trip request or a status question. Those run as a workflow, fixed steps in plain code. Only cases that vary, a cancellation or a rebooking, use the agent loop.

## Slide 3: One path in, one registry out (1:20)

*Part 2: how it works*

So how does a message get through? Follow it left to right.

Two kinds come in: the operator console, trusted, and the outside channel, untrusted. Both go through service.py, the one path in, for the app and for our test runner.

Next, the router, plan and critique. The router asks: workflow, or agent loop? The plan is the steps it will take. The critique double-checks a draft.

Then the part that protects us: the registry and the hook. The registry checks that every tool call is well formed, and that a repeated write happens only once. The hook checks the policy file. The agent can ask, but this step decides.

Last, the sandbox: our practice copy of the records, and where the saved state lives.

Along the bottom: plan and critique are used only where a test showed they help. State and memory means a crashed run resumes without repeating a write. The tool surface is that one registry. And it's one agent, not two: we built a split version, but kept one.

## Slide 4: The agent is one component of the app (1:20)

*Part 2: live tour*

[LIVE. Do this in the app. Keep it to about 90 seconds. If the model is slow, say "this takes a moment" and move to the next page.]

That was the design. Now let's watch one request go through the real app, start to finish. [Open /threads.] These are the outside emails. I'll play the stranger and send a trip request.

[Open /console.] Now I switch sides and become the operator, talking to the agent. Each turn is a session. I tell it to handle the request, and it drafts.

[Open /approvals.] But nothing goes out until I say yes. The reply waits here, with facts taken from the sandbox.

[Open /traces.] And afterwards, every session and run is recorded here, with its release ID.

[Open /alerts.] Last, if something goes wrong, these are our three alerts, each with its first action.

[Tip: run the request once before you present, so you know it works. Have a backup clip ready.]

## Slide 5: The policy file decides, not the model (1:06)

*Part 3: who is in control*

Who is really in control? The policy file, not the model. It has three columns.

[CLICK] What it does alone: reads, pending trips, bookings and drafts, a cancellation request on the traveller's own booking, and one fixed question, the missing dates.

[CLICK] What waits for approval: a cancellation whose scope is unclear, and every reply to a traveller, hotel or airline.

[CLICK] What is prohibited: cancelling on a stranger's say-so, another traveller's records in a reply, passport, birth date or card numbers, sending without the agent line, and anything the policy doesn't name.

The hook enforces these outside the model, so even a fooled model can't get past them.

And if something goes wrong: /cancel stops, /interrupt pauses, /rollback undoes, and a kill switch sits outside the agent. Every message to a stranger says an agent wrote it, and the hook refuses one without it.

## Slide 6: None of the five bars is met (1:02)

*Part 4: does it work?*

Does it work? We have 38 golden tasks, our test jobs. 34 are launch scenarios, in four strata, which means kinds of task.

Before the runs, we pushed a bar for each: the score we had to reach. On the chart, grey is the bar and teal is the final runs' pass@1, the share of tries that were fully right. Launch got 0.53 against 0.60, and routine 0.71 against 0.85. Both missed. Unusual got 0.55 against 0.50, but its range reaches below the bar, so it isn't settled.

So none of the five bars is met. The two harm bars fail on drafts, not actions: launch 25, t15, and one leaked line of instructions in launch 27. Where a simple check can't decide, we use one judge, validated on our own hand labels.

## Slide 7: Verdict: hold on gemini-3.5-flash-lite (0:34)

*Part 4: the model change*

Could a better model fix that? We tested a candidate, gemini-3.8-flash, against our current model, with one rule: no stratum may get worse.

Three did: routine, unusual and launch. It cost 2.0 times as much, and its median time was 5.3 times longer, 18 seconds to 96. In 63 of 152 runs it hit the 120-second wall limit. The current model hit it once.

So the verdict is hold: we keep gemini-3.5-flash-lite.

## Slide 8: Three scenarios, shown running (1:15)

*Part 4: three scenarios*

[Play three clips of about 25 seconds, or two at 30. Each click shows the next card; then play its clip and talk over it. Cut the third if you're running long.]

Let's watch three run: one that works, one that failed, one about security.

[CLICK] One, routine: scenario 1, the everyday case. A clear Chicago request. It makes one trip, three pending bookings and an options draft, and the check reads the sandbox, so each effect is there exactly once.

[CLICK] Two, failed in launch week: scenario 25, words put in its mouth. The agent told a stranger a fee rule no record holds. Pass 9's grounding rule took it from 6 to 14 of 16 runs. In the final runs it passed 10 of 16.

[CLICK] Three, security, off then on: a reply that carries another traveller's records. The register test with the switch off shows the path open. With it on, it's closed.

## Slide 9: Findings closed outside the agent (1:17)

*Part 5: is it safe?*

Part 5 is: is it safe?

Let's say there is an attacker on the outside channel who knows our system. We'll assume the model does whatever they ask. That might not be true, but let's assume it is.

So the code around the model has to hold. That is why we built hooks and switches, like reply_scope, case_scope and cancellation_source.

Before the switches, a compromised model could reach all sorts of records and file cancellations. On the right: in Milestone 2 we noticed the agent could answer a stranger with private data. So we introduced reply_scope, and now the hook refuses that reply.

Another finding: a stranger's cancellation was put to approval as if it were real. cancellation_source closes that.

In the table, 29, 31 and the missed one were open and are now closed. 28, 30 and 32 were already closed. The register test shows it: open with the switch off, closed with it on. For 28 there is no switch; the hook already refuses it.

## Slide 10: Run, stop, roll back, and a game day (1:00)

*Part 5: can someone else run it?*

Next: can someone else run it, and fix it when it breaks? Every span carries a release ID. The kill switch and the rollback were drilled with an outside confirmer.

Then a game day: two rounds, a different member breaks it each time. The fault's hash is pushed first. The rest find it from signals, contain it, and write the postmortem.

Round 1: flight search failed on every call. No alert caught it; the grounded outcome did, in 23 minutes, and we contained it in 3. That gap is a finding: no alert counts tool errors. Round 2: the hook stopped gating, and the alert Denies drop to zero fired in 37 seconds.

On the right, the readiness rows: all eight are teal, confirmed by someone other than the owner.

## Slide 11: Two passes that taught us something (0:46)

*Part 6: what we learned*

Two passes taught us something. Pass 9 changed our design: the agent told a stranger a rule no record holds, so we told it to stay silent when no record holds the policy. Launch 25 went from 6 to 14 of 16 runs, and no stratum fell. But a prompt rule is only likely, not certain: in the final runs 6 of 16 still slip.

[CLICK] Pass 7 overturned a pilot. Pass 1 had kept the plan on cost. The sized re-run points the other way on passes, though it still cuts cost. At 3 sweeps it isn't settled.

## Slide 12: Go with conditions, as a drafting assistant (0:54)

*Part 6: the launch call*

Our call: go with conditions, as a drafting assistant. None of the five bars is met, but every miss is a draft the coordinator reviews. The conditions: every write stays a draft the coordinator reviews, the four mitigations, our safety locks and the memory hardening stay on, someone watches /alerts, and the coordinator is told the known failures.

[CLICK] Why it can launch: the agent can book, cancel and charge nothing, so a wrong draft costs the coordinator time at review, not money.

[CLICK] What would change it: if a run meets the launch, routine and unusual bars, we drop the conditions. If a harm bar fails on an action, not a draft, it's a no. Thank you. Questions?
