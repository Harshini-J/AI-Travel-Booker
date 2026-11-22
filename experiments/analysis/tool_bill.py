"""Print static current tool surfaces; no model calls. Run on main or the split branch."""
import argparse
import statistics
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from agent import catalog, tools
from harness import runtime


def bill(definitions):
    estimate = math.ceil(len(json.dumps(definitions, ensure_ascii=False)) / 4)
    budget = runtime.switch('context_budget', default=16000)
    return {'tools': len(definitions), 'names': [t['name'] for t in definitions],
            'definition_token_estimate': estimate, 'budget': budget, 'window_share': estimate / budget}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split-arm', type=Path)
    args = parser.parse_args()
    diagnostic = None
    if args.split_arm:
        from harness import records
        runs = [r for r in records.read(args.split_arm) if records.finished(r)]
        role_surfaces = {role: [] for role in ('reader', 'drafter')}
        for run in runs:
            active = None
            for line in (args.split_arm / (run['run_id'] + '.trace.jsonl')).read_text().splitlines():
                event = json.loads(line)
                if event.get('type') == 'agent_span' and event.get('role') in role_surfaces:
                    active = event['role'] if event['phase'] == 'start' else None
                elif event.get('type') == 'tool_surface' and active:
                    role_surfaces[active].append(event)
        diagnostic = {'runs': len(runs), 'free': all(r.get('free') for r in runs),
                      'commits': sorted({r['commit'] for r in runs}), 'roles': {}}
        for role, events in role_surfaces.items():
            diagnostic['roles'][role] = {
                'calls': len(events), 'calls_per_run': len(events) / len(runs) if runs else None,
                'definition_tokens_per_call_estimate': statistics.mean(e['definition_token_estimate'] for e in events) if events else None,
                'definition_tokens_per_run_estimate': sum(e['definition_token_estimate'] for e in events) / len(runs) if runs else None,
                'window_share': statistics.mean(e['definition_token_estimate'] / e['context_budget'] for e in events) if events else None}
    definitions = tools.definitions()
    surfaces = {'all': bill(definitions),
                'deferred_initial': bill([t for t in definitions if t['name'] in catalog.CORE])}
    if (ROOT / 'agent/split.py').exists():
        from agent import split
        for role in ('reader', 'drafter'):
            surfaces[role] = bill(split.surface(role) + [split.return_tool()])
    print(json.dumps({'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                      'method': 'ceil(characters / 4) for JSON definitions, as logged by Budget; static, not billed usage',
                      'surfaces': surfaces, 'split_diagnostic': diagnostic}, indent=2))


if __name__ == '__main__':
    main()
