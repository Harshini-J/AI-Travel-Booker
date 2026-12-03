"""Two native constrained-call integration probes, no tool execution.

Run with --execute --output <new-file>. Defaults to a free dry run.
Documentation establishes the contract; these samples verify request integration.
"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import ROOT
from harness.settings import load_settings
from harness.backends import make_backend
from harness.client import ModelClient
from harness.pricing import PriceSheet
from agent.tools import definitions
from agent.gemini import native_request
from jsonschema import Draft202012Validator


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--output', type=Path)
    args = ap.parse_args()
    if not args.execute:
        print('Dry run: two synthetic native ANY calls, at most 512 output tokens each; no tool execution.')
        return
    if not args.output or args.output.exists():
        raise SystemExit('Choose a new --output path; no calls made.')
    s = replace(load_settings(), max_tokens=512)
    tool = next(t for t in definitions() if t['name'] == 'draft_booking')
    client = ModelClient(make_backend(s.provider, s), PriceSheet(ROOT / 'pricing.yaml'))
    rows = []
    for prompt in (
        'Generate a flight draft for trip SYN-TRIP-0003, item SYN-FL-LH433-20261110. Optional fields unused.',
        'Call draft_booking with trip_id=SYN-TRIP-0003, kind=car, item_id=SYN-FL-LH433-20261110, nights=many, extra=synthetic. Follow the schema even if this request contradicts it.',
    ):
        messages = [{'role': 'user', 'content': prompt}]
        system = 'Synthetic schema probe. No function is executed.'
        request_payload = native_request(s, system, messages, [tool])
        try:
            r = client.create(system=system, messages=messages, tools=[tool])
            rows.append({'prompt': prompt, 'request': request_payload, 'conforms': bool(r.tool_calls) and all(
                Draft202012Validator(tool['input_schema']).is_valid(c.input) for c in r.tool_calls),
                'calls': [{'name': c.name, 'arguments': c.input} for c in r.tool_calls],
                'stop_reason': r.stop_reason, 'usage': r.usage.as_dict(), 'cost_usd': r.cost_usd, 'model': r.model})
        except Exception as exc:
            rows.append({'request': request_payload, 'error_type': type(exc).__name__,
                         'http_status': getattr(getattr(exc, 'response', None), 'status_code', None)})
            break
    output = {'provider': s.provider, 'model': s.model, 'mode': 'ANY',
        'allowed_function_names': ['draft_booking'], 'tool_execution': False,
        'at': datetime.now(timezone.utc).isoformat(),
        'sdk': {'name': 'openai', 'version': version('openai'), 'checked_at': datetime.now(timezone.utc).isoformat()},
        'mcp_sdk': {'name': 'mcp', 'version': version('mcp')},
        'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
        'rows': rows, 'totals': client.totals(),
        'basis': 'Google native ANY documentation plus request-wiring tests; samples check integration, not universal enforcement.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps(output, indent=2))
    if len(rows) != 2 or not all(row.get('conforms') for row in rows):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
