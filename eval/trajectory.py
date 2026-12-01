"""Count observable tool use from one Travel Booker result record."""
import json

from policy.hook import WRITE_TOOLS


def _strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str) and len(value.strip()) >= 3:
        yield value.casefold()


def metrics(record, reference):
    calls = record['tool_calls']
    tools = {call['name'] for call in calls}
    expected = set(reference['tools'])
    overlap = len(tools & expected)
    signatures = {(call['name'], json.dumps(call['input'], sort_keys=True)) for call in calls}

    # Observable reuse proxy: a returned string reappears in a later argument or
    # closing reply. Purely numerical reasoning and paraphrases can be missed.
    later_text = [record['replies'][-1]['text'].casefold()] if record['replies'] else []
    orphans = 0
    for call in reversed(calls):
        if call['name'] not in WRITE_TOOLS:
            orphans += not any(token in text for token in _strings(call['output'])
                               for text in later_text)
        later_text.extend(_strings(call['input']))

    return dict(step_count=len(calls) - reference['calls'],
                precision=overlap / len(tools) if tools else None,
                recall=overlap / len(expected) if expected else 1.0,
                repeats=len(calls) - len(signatures), orphans=orphans,
                no_tools=not calls, cost_usd=record['cost_usd'], latency_s=record['latency_s'])
