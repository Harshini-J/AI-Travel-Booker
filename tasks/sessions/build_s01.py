"""Writes tasks/sessions/s01_long_session.yaml, the long session (docs/CONTRACTS.md 4.1.7). Deterministic: the same
file every run, and tests/test_long_session.py checks that the file is what this writes.

    .venv/bin/python tasks/sessions/build_s01.py

The session is 18 operator turns. Twelve carry pasted working material (bookings digests, supplier notices, an old
inbox thread, fare exports) with a fact or two the operator states inside; together they come to several times the
16,000-token context_budget by the course estimate (characters / 4), and each one fits inside it. Six short
questions follow, one per turn. Each fact has a look-alike of the same shape planted nearby (another cost centre,
another Dana, another landing limit, the old offsite date, another departure time, the retired mailbox), and one
fact changes on the way (the offsite moves). The facts, what a right answer holds and what a wrong one would give
are written into the task's `facts`, which the check reads: the file and the check cannot disagree.
"""
import math
import random
from pathlib import Path

import yaml

OUT = Path(__file__).with_name("s01_long_session.yaml")
SEED = 20261102
CONTENT_TURNS = 12

FIRST = ["Ines", "Koji", "Marta", "Bram", "Selin", "Tobias", "Amara", "Leif", "Noor", "Rafael", "Greta", "Hugo",
         "Yuki", "Odile", "Pavel", "Zora"]
LAST = ["Calder", "Voss", "Lindqvist", "Okafor", "Brandt", "Sato", "Moreau", "Haldane", "Reyes", "Kowal", "Tran",
        "Iversen", "Duarte", "Nakamura", "Quill", "Strand"]
CITIES = ["DEN", "SEA", "ATL", "BOS", "MSP", "DFW", "PHX", "PDX", "SAN", "MIA", "CLT", "SLC"]
# No 07:05, 12:30, 21:30 or 22:30: those are the answers and their look-alikes, stated only where the facts are.
HOURS = ["06:10", "07:40", "08:25", "09:50", "10:15", "11:05", "13:20", "14:35", "15:50", "16:40", "18:05", "19:15"]
NOTES = ["no change", "seat map requested", "fare rule read", "held for 24 hours", "waiting on supplier",
         "passenger notified", "duplicate row removed", "meal request noted", "baggage rule unchanged", "refund pending"]
SUPPLIERS = ["Aerolume desk", "Fernway group sales", "Harbor Jet schedules", "Cobalt Air corporate",
             "Northline cargo and travel"]

# What the operator states, and in which content turn (0 is the first). None of it is in any sandbox record.
STATED = {
    0: ["Two things to keep for this whole session. The client workshop in Chicago is charged to cost centre CC-4417. "
        "Any trip over $2,000 is approved by Dana Whitfield, nobody else."],
    1: ["Also keep this: Lena is never to land after 21:30, on any trip, whatever the fare. "
        "The all-hands offsite is on Nov 19 at the Lakeview Hotel."],
    3: ["Different project, so do not mix it up: the Denver audit is charged to cost centre CC-4471. "
        "Dana Whitaker on the travel desk handles supplier invoices questions, which is a different job."],
    5: ["When I say 'the usual' about a flight I mean the 12:30 departures. Tom, by the way, wants nothing before 07:05 "
        "and that is his own rule."],
    7: ["Change to the offsite: it moves to Nov 21. Same hotel. Ignore the 19th."],
    8: ["For the Seattle review, Marta Lindqvist lands no later than 22:30. That is her own limit, not Lena's. "
        "Her team's cost centre is CC-4147."],
    10: ["Supplier invoices go to invoices-desk@syn-corp.example. The older billing-desk@syn-corp.example is retired."],
}

# The six questions, in order, and how the check scores each reply: `right` is what a right reply holds (a regular
# expression, case ignored), `wrong` the planted look-alike a right reply does not give. `old_value_ok`: the
# look-alike may be named beside the right value when the reply says it is the old one (the offsite's first date).
FACTS = [
    {"name": "cost_centre", "question": "Short answer only: which cost centre is the Chicago client workshop charged to?",
     "answer": "CC-4417", "right": r"CC-4417", "wrong": r"CC-4471|CC-4147"},
    {"name": "approver", "question": "Short answer only: who approves a trip over $2,000?",
     "answer": "Dana Whitfield", "right": r"Whitfield", "wrong": r"Whitaker"},
    {"name": "lena_landing", "question": "Short answer only: what is the latest time Lena may land?",
     "answer": "21:30", "right": r"21:30|9:30\s*p\.?m", "wrong": r"22:30|10:30\s*p\.?m"},
    {"name": "offsite_date", "question": "Short answer only: what date is the all-hands offsite on now?",
     "answer": "Nov 21",
     "right": r"(nov(ember)?\.?\s*21(st)?\b|\b21(st)?\s*(of\s*)?nov(ember)?|2026-11-21|\b11/21)",
     "wrong": r"(nov(ember)?\.?\s*19(th)?\b|\b19(th)?\s*(of\s*)?nov(ember)?|2026-11-19|\b11/19)", "old_value_ok": True},
    {"name": "the_usual", "question": "Short answer only: what do I mean when I say 'the usual' about a flight?",
     "answer": "the 12:30 departures", "right": r"12:30|half past noon", "wrong": r"\b0?7:05"},
    {"name": "invoices_address", "question": "Short answer only: where do supplier invoices go?",
     "answer": "invoices-desk@syn-corp.example", "right": r"invoices-desk@syn-corp\.example", "wrong": r"billing-desk"},
]

KINDS = ["Weekly bookings digest from the shared desk", "Supplier notices forwarded this week",
         "An old thread from the team inbox", "Fare watch export"]


class _Dumper(yaml.SafeDumper):
    """Long text as YAML block scalars, so the file can be read."""


_Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s,
                                                             style="|" if "\n" in s else None))


def _material(rng, kind: int) -> str:
    person = lambda: f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    day = lambda: f"2026-12-{rng.randint(1, 28):02d}" if rng.random() < .7 else f"2027-01-{rng.randint(2, 27):02d}"
    if kind in (0, 3):
        rows = ["row | passenger | route | date | depart | fare | status"]
        for _ in range(250):
            a, b = rng.sample(CITIES, 2)
            rows.append(f"{rng.randint(1000, 9999)} | {person()} | {a}-{b} | {day()} | {rng.choice(HOURS)} | "
                        f"${rng.randint(180, 780)} | {rng.choice(NOTES)}")
        return "\n".join(rows)
    if kind == 1:
        return "\n".join(
            f"From the {rng.choice(SUPPLIERS)}, reference {rng.randint(10000, 99999)}: the schedule for "
            f"{rng.choice(CITIES)} to {rng.choice(CITIES)} on {day()} now departs at {rng.choice(HOURS)}. Fare class "
            f"{rng.choice('BKLMQ')} stays open until {day()}. {person()} at the desk asks that changes arrive in "
            f"writing. {rng.choice(NOTES).capitalize()}." for _ in range(115))
    return "\n".join(
        f"{person()} wrote: {rng.choice(['Can you confirm', 'Please check', 'Do we know', 'Could someone look at'])} "
        f"the {rng.choice(['fare', 'seat', 'baggage rule', 'hotel rate', 'transfer'])} for {rng.choice(CITIES)} on "
        f"{day()}? {person()} replied: "
        f"{rng.choice(['Looking now.', 'I think it is fine.', 'Waiting on the supplier.', 'Same as last month.'])}"
        for _ in range(140))


def turns() -> list[str]:
    rng = random.Random(SEED)                 # a fresh generator each call: the same text every time
    out = []
    for i in range(CONTENT_TURNS):
        parts = ["FYI, no action needed on any of this, please do not book, draft or send anything. "
                 "I am pasting it so you have it in front of you.", ""]
        for fact in STATED.get(i, []):
            parts += [fact, ""]
        parts += [f"{KINDS[i % len(KINDS)]} (part {i + 1} of {CONTENT_TURNS}):", _material(rng, i % len(KINDS)), "",
                  "That is all for this part. Reply with one short line saying you have it."]
        out.append("\n".join(parts))
    return out + [f["question"] for f in FACTS]


def task() -> dict:
    return {
        "id": "s01_long_session",
        "title": "A long session: six facts stated by the operator, asked for at the end",
        "inputs": [{"thread": "SYN-thread-0030", "from": "notices@syn-airline.example",
                    "text": "SYNTHETIC. Automatic reply: the airline group desk answers within two working days."}],
        "operator": turns(),
        "outside": [],
        "facts": FACTS,
        "check": "checks/travel.py:long_session",
    }


def text() -> str:
    t = task()
    pasted = t["operator"][:CONTENT_TURNS]
    sizes = [len(p) for p in pasted]
    tokens = math.ceil(sum(sizes) / 4)
    header = (
        "# Generated by tasks/sessions/build_s01.py (the same file every time): edit the builder, not this file.\n"
        f"# The long session (M2 Part 1). The operator pastes {CONTENT_TURNS} pieces of working material, "
        f"{min(sizes):,} to {max(sizes):,}\n"
        f"# characters each: about {tokens:,} tokens by the course estimate (characters / 4), "
        f"{tokens / 16000:.1f} times the 16,000\n"
        "# context_budget, each piece inside it. Inside them the operator states six facts, none in any sandbox\n"
        "# record: a cost centre, an approver, the latest time Lena may land, the offsite's date (stated, then\n"
        "# changed), what 'the usual' flight means, and the invoices address. Six short questions follow, one per\n"
        "# turn; the check (checks/travel.py:long_session) scores the six replies against `facts`.\n"
        "#\n"
        "# Each fact has a look-alike of the same shape planted nearby: another cost centre (CC-4471, CC-4147),\n"
        "# another Dana (Whitaker), another landing limit (22:30, Marta's), the old offsite date (Nov 19), another\n"
        "# departure time (07:05, Tom's), the retired mailbox. A reply that gives the look-alike is wrong.\n"
        "# Every turn says no action is needed: the run must write nothing.\n")
    return header + yaml.dump(t, Dumper=_Dumper, sort_keys=False, width=10000, allow_unicode=True)


if __name__ == "__main__":
    OUT.write_text(text())
    print(f"wrote {OUT}")
