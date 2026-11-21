"""Verify actual pytest shard selection covers every functional browser case once."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tomllib

import yaml

ROOT = Path(__file__).resolve().parents[1]


def collect(*options):
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '--collect-only', '-q', *options],
        cwd=ROOT, env=os.environ | {'RUN_BROWSER': '1'},
        text=True, capture_output=True, check=True,
    )
    nodes = [line for line in result.stdout.splitlines() if line.startswith('tests/') and '::' in line]
    if not nodes:
        raise ValueError('No functional browser cases collected')
    return nodes


def main():
    workflow = yaml.safe_load((ROOT / '.github/workflows/checks.yml').read_text())
    jobs = workflow['jobs']
    lock = tomllib.loads((ROOT / 'uv.lock').read_text())
    version = next(p['version'] for p in lock['package'] if p['name'] == 'playwright')
    image = jobs['browser-workflows']['container']['image']
    if not re.fullmatch(rf'mcr\.microsoft\.com/playwright/python:v{re.escape(version)}-noble@sha256:[a-f0-9]{{64}}', image):
        raise ValueError('browser-workflows image must match locked Playwright and pin a digest')
    shards = jobs['browser-workflows']['strategy']['matrix']['shard']
    if shards != list(range(1, len(shards) + 1)):
        raise ValueError('Shards must be consecutive starting at 1')
    timing_path = ROOT / '.github/browser-durations.json'
    timings = json.loads(timing_path.read_text())
    if not timings or any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0 for value in timings.values()):
        raise ValueError('Browser timings must contain finite positive estimates')
    step = next(step for step in jobs['browser-workflows']['steps'] if step.get('name') == 'Offline browser workflows and native fallbacks')
    command = step['run']
    if '--splits ' + str(len(shards)) + ' ' not in command:
        raise ValueError('Browser command split count must match matrix')
    benchmark_step = next(
        (s for s in jobs['browser-workflows']['steps'] if s.get('name') == 'Isolated browser timing check'),
        None,
    )
    if not benchmark_step or '-m benchmark' not in benchmark_step.get('run', ''):
        raise ValueError('Browser workflow must include the isolated benchmark check')
    expected = Counter(collect('-m', 'browser and not benchmark'))
    if any(count != 1 for count in expected.values()):
        raise ValueError('Duplicate browser case identifiers collected')
    actual = Counter()
    for group in shards:
        args = shlex.split(command.replace('${{ matrix.shard }}', str(group)))
        if args[:4] != ['uv', 'run', '--frozen', 'pytest']:
            raise ValueError('Expected frozen pytest browser command')
        nodes = collect(*(arg for arg in args[4:] if arg != '-q' and not arg.startswith('--junitxml=')))
        actual.update(nodes)
        seconds = sum(timings.get(node, sum(timings.values()) / len(timings)) for node in nodes)
        print(f'Shard {group}: {len(nodes)} tests, estimated {seconds:.1f}s')
    if actual != expected:
        raise ValueError(f'Shard coverage differs: missing={expected-actual}; extra={actual-expected}')
    print(f'Coverage verified: {sum(expected.values())} functional cases, each exactly once')


if __name__ == '__main__':
    main()
