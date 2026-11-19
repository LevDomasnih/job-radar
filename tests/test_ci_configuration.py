"""The CI selection guard must reject missing coverage and stale browser images."""
from pathlib import Path
import runpy

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('fault', [None, 'missing_case', 'duplicate_case', 'image_version', 'split_count'])
def test_ci_guard_fails_closed_before_incomplete_browser_coverage_is_accepted(tmp_path, monkeypatch, fault):
    namespace = runpy.run_path(str(ROOT / 'scripts/check_browser_ci.py'))
    main = namespace['main']
    workflow = yaml.safe_load((ROOT / '.github/workflows/checks.yml').read_text())
    if fault == 'image_version':
        workflow['jobs']['browser-workflows']['container']['image'] = 'mcr.microsoft.com/playwright/python:v0.0.0-noble@sha256:' + 'a' * 64
    if fault == 'split_count':
        workflow['jobs']['browser-workflows']['strategy']['matrix']['shard'] = [1, 2, 3]
    (tmp_path / '.github/workflows').mkdir(parents=True)
    (tmp_path / '.github/workflows/checks.yml').write_text(yaml.safe_dump(workflow))
    (tmp_path / 'uv.lock').write_bytes((ROOT / 'uv.lock').read_bytes())
    cases = [f'tests/example.py::test_case_{i}' for i in range(4)]
    import json
    (tmp_path / '.github/browser-durations.json').write_text(json.dumps(dict.fromkeys(cases, 1)))

    def collect(*args):
        if '--group' not in args:
            return cases
        group = int(args[args.index('--group') + 1])
        if group == 4 and fault == 'missing_case':
            return []
        if group == 4 and fault == 'duplicate_case':
            return [cases[0]]
        return [cases[group - 1]]

    monkeypatch.setitem(main.__globals__, 'ROOT', tmp_path)
    monkeypatch.setitem(main.__globals__, 'collect', collect)
    if fault:
        with pytest.raises(ValueError):
            main()
    else:
        main()
