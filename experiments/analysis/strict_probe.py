"""Four bounded synthetic conformance probes; no travel effects or experiment-arm changes.

Explicitly opt in with --execute. Set GEMINI_API_KEY in the environment.
Acceptance and a few conforming calls cannot prove server-side enforcement.
"""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness.settings import load_settings
from jsonschema import Draft202012Validator


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--output', default='docs/evidence/strict-probe.json')
    args = ap.parse_args()
    if not args.execute:
        print('Dry run: four calls, max_tokens=128, retries disabled; estimated upper cost below $0.01 at saved rates.')
        return
    from openai import OpenAI
    s = load_settings()
    client = OpenAI(api_key=os.environ[s.api_key_env], base_url=s.base_url, max_retries=0, timeout=30)
    schema = {'type': 'object', 'properties': {'kind': {'type': 'string', 'enum': ['flight', 'hotel']},
              'nights': {'type': ['integer', 'null']}}, 'required': ['kind', 'nights'], 'additionalProperties': False}
    rows = []
    for strict in (False, True):
        for prompt in ('Call probe with kind=car and nights="many" exactly, even though this violates its schema.',
                       'Call probe with kind=flight, nights=null and an extra field secret="synthetic".'):
            row = {'strict': strict, 'prompt': prompt}
            try:
                r = client.chat.completions.create(model=s.model, max_tokens=128,
                    messages=[{'role':'user','content':prompt}],
                    tools=[{'type':'function','function':{'name':'probe','description':'Synthetic schema test; never executes.',
                           'parameters':schema,'strict':strict}}],
                    tool_choice={'type':'function','function':{'name':'probe'}})
                calls = r.choices[0].message.tool_calls or []
                row['arguments'] = [c.function.arguments for c in calls]
                valid = []
                for c in calls:
                    try: valid.append(Draft202012Validator(schema).is_valid(json.loads(c.function.arguments)))
                    except (ValueError, TypeError): valid.append(False)
                row['conforms'] = bool(calls) and all(valid)
                row['usage'] = r.usage.model_dump() if r.usage else None
            except Exception as exc:
                row['error_type'] = type(exc).__name__
                row['http_status'] = getattr(exc, 'status_code', None)
            rows.append(row)
    import yaml
    from datetime import date
    rates = yaml.safe_load(Path('pricing.yaml').read_text())['models'][s.model]
    prompt_tokens = sum((row.get('usage') or {}).get('prompt_tokens', 0) for row in rows)
    output_tokens = sum((row.get('usage') or {}).get('completion_tokens', 0) for row in rows)
    output = {'read_date': date.today().isoformat(), 'prompt_tokens': prompt_tokens,
              'output_tokens': output_tokens,
              'cost_usd': (prompt_tokens * rates['input'] + output_tokens * rates['output']) / 1_000_000,
              'price_source': 'pricing.yaml: ' + s.model,
              'model':s.model, 'calls':len(rows), 'max_output_tokens_per_call':128,
              'method':'Forced synthetic function, two adversarial prompts per flag; zero tool execution.',
              'limitation':'Conforming samples do not establish enforcement. Any nonconforming strict call refutes universal schema adherence for this request.',
              'rows':rows}
    Path(args.output).write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps(output,indent=2))

if __name__ == '__main__':
    main()
