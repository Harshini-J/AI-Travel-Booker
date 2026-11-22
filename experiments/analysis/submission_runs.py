"""Plan or run final M2 evidence on one explicitly selected clean commit.

Default is a free preflight. --execute spends provider tokens; never changes Git,
settings or the original experiment records. Resume only on the same commit.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from harness import records
from harness.settings import load_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True, help='full reviewed commit SHA')
    parser.add_argument('--arm', default='m2-build-4')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    source = records.source(ROOT)
    if source != {'commit': args.commit, 'dirty': False}:
        parser.error(f'Expected the selected clean code commit; got {source}')
    settings = load_settings()
    commands = []
    for suffix, tasks in [('', sorted((ROOT / 'tasks').glob('t*.yaml'))),
                          ('-s01', sorted((ROOT / 'tasks/sessions').glob('*.yaml')))]:
        arm = args.arm + suffix
        folder = records.arm_dir(arm)
        if folder.exists():
            for record in records.read(folder):
                if record.get('commit') != args.commit or record.get('dirty') is not False:
                    parser.error(f'{folder} contains evidence from different/dirty code; select a new arm')
        commands.append([sys.executable, 'run.py', '--tasks', *[str(t.relative_to(ROOT)) for t in tasks],
                         '--sweeps', '3', '--jobs', '1', '--backend', settings.provider, '--arm', arm])
    print(json.dumps({'commit': args.commit, 'execute': args.execute,
                      'estimated_usd_from_previous_build': 0.32,
                      'cost_is_not_a_cap': True, 'commands': commands}, indent=2), flush=True)
    if not args.execute:
        return
    settings = load_settings()
    if not os.environ.get(settings.api_key_env or 'OPENAI_API_KEY'):
        parser.error('Provider key is not enabled; no calls made')
    for command in commands:
        subprocess.run(command, cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
