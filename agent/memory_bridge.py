"""Service-side reads and explicit operator writes for A's memory store."""
import re
from sandbox import memory, travellers


def recall(threads, trace):
    import channel
    subjects = {"operator"}
    for item in threads:
        for message in channel.messages(item["thread_id"]):
            if message.from_outside:
                traveller = travellers.find_traveller(message.sender)
                if traveller:
                    subjects.add(traveller["id"])
    records = []
    for subject in sorted(subjects):
        # One extra record detects a truncated subject without displacing another.
        if subject != "operator" and memory.expire_obsolete_home_airport(subject):
            trace.event("memory_expired", subject=subject, slot="home_airport", source="traveller_profile")
        found = memory.recall(subject=subject, for_planner=True, limit=21)
        records.extend(found[:20])
        trace.event("memory_recall", subject=subject, records=found[:20], truncated=len(found)>20)
        for record in found[:20]:
            trace.progress(f"Memory {record['id']}: {record['value']} (source: {record['source']}; age: {record['age_days']} days).")
    return records


def earliest_departure(records, traveller_id):
    harden = memory.hardened()                       # mitigations.memory_hardening
    values = [r["value"] for r in records if r["subject"] == traveller_id and r["slot"] == "earliest_departure"
              and (not harden or (r["confirmed"] and r["source"] != "stranger"))]
    return next((v for v in values if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", v)), None)


def remember_operator(text, trace):
    """An explicit, code-parsed fact; no model-inferred or outside text is saved.

    Supported console form: /remember SYN-TRV-0001 earliest_departure=09:00
    or /remember operator no_red_eye=true. The general extraction/escalation
    interface can call memory.remember with the same provenance contract.
    """
    match = re.fullmatch(r"\s*/remember\s+(operator|SYN-TRV-\d+)\s+([a-z_]+)=(.{1,200})\s*", text)
    if not match:
        return None
    subject, slot, value = match.groups()
    if subject != "operator":
        travellers.get_traveller(subject)
    kind = "rules" if subject == "operator" else "preferences"
    if slot == "earliest_departure" and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("earliest_departure must be HH:MM")
    evidence = f"{trace.path}:operator:/remember"
    record = memory.remember(kind, subject, slot, value, source="operator", origin="ingested",
                             confirmed=True, evidence=evidence)
    trace.event("operator_memory_written", record=record)
    return record
