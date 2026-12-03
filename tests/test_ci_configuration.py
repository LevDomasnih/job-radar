"""The CI selection guard must reject missing coverage and stale browser images."""
from pathlib import Path
import runpy

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('fault', [None, 'missing_case', 'duplicate_case', 'image_version', 'split_count', 'missing_benchmark'])
def test_ci_guard_fails_closed_before_incomplete_browser_coverage_is_accepted(tmp_path, monkeypatch, fault):
    namespace = runpy.run_path(str(ROOT / 'scripts/check_browser_ci.py'))
    main = namespace['main']
    workflow = yaml.safe_load((ROOT / '.github/workflows/checks.yml').read_text())
    if fault == 'image_version':
        workflow['jobs']['browser-workflows']['container']['image'] = 'mcr.microsoft.com/playwright/python:v0.0.0-noble@sha256:' + 'a' * 64
    if fault == 'split_count':
        workflow['jobs']['browser-workflows']['strategy']['matrix']['shard'] = [1, 2, 3]
    if fault == 'missing_benchmark':
        workflow['jobs']['browser-workflows']['steps'] = [
            s for s in workflow['jobs']['browser-workflows']['steps'] if s.get('name') != 'Isolated browser timing check'
        ]
    (tmp_path / '.github/workflows').mkdir(parents=True)
    (tmp_path / '.github/workflows/checks.yml').write_text(yaml.safe_dump(workflow))
    (tmp_path / 'uv.lock').write_bytes((ROOT / 'uv.lock').read_bytes())
    shards = workflow['jobs']['browser-workflows']['strategy']['matrix']['shard']
    cases = [f'tests/example.py::test_case_{i}' for i in range(len(shards))]
    import json
    (tmp_path / '.github/browser-durations.json').write_text(json.dumps(dict.fromkeys(cases, 1)))

    def collect(*args):
        if '--group' not in args:
            return cases
        group = int(args[args.index('--group') + 1])
        if group == len(shards) and fault == 'missing_case':
            return []
        if group == len(shards) and fault == 'duplicate_case':
            return [cases[0]]
        return [cases[group - 1]]

    monkeypatch.setitem(main.__globals__, 'ROOT', tmp_path)
    monkeypatch.setitem(main.__globals__, 'collect', collect)
    if fault:
        with pytest.raises(ValueError):
            main()
    else:
        main()


def test_production_argon2_defaults_remain_hardened():
    """Tests use fast real Argon2id in conftest.py, while production defaults stay hardened."""
    import conftest

    prod = conftest.PRODUCTION_PASSWORDS
    assert (prod.time_cost, prod.memory_cost, prod.parallelism, prod.salt_len) == (3, 65536, 2, 16)
    encoded = prod.hash("a-long-production-check-password")
    assert encoded.startswith("$argon2id$")
    assert prod.verify(encoded, "a-long-production-check-password")


@pytest.mark.parametrize(
    ("event", "paths", "expected"),
    [
        ("pull_request", ["README.md", "AGENTS.md", "docs/0093-ci.md", "reports/run.md", "src/job_radar/web/AGENTS.md", "src/job_radar/platform/AGENTS.md"], True),
        ("pull_request", ["CLAUDE.md", "src/job_radar/web/CLAUDE.md", "src/job_radar/platform/CLAUDE.md"], True),
        ("pull_request", ["src/job_radar/CLAUDE.md"], False),
        ("push", ["README.md", "docs/index.md"], False),
        ("pull_request", [], False),
        ("pull_request", ["docs/index.md", "src/job_radar/cli.py"], False),
        ("pull_request", ["docs/index.md", "tests/test_agents_docs.py"], False),
        ("pull_request", ["docs/index.md", ".github/workflows/checks.yml"], False),
        ("pull_request", ["docs/index.md", "scripts/classify_ci_changes.py"], False),
        ("pull_request", ["docs/../src/job_radar/cli.py"], False),
        ("pull_request", ["visuals/reference.html"], False),
    ],
)
def test_docs_only_ci_classifier_fails_closed(event, paths, expected):
    namespace = runpy.run_path(str(ROOT / "scripts/classify_ci_changes.py"))
    assert namespace["classify_paths"](event, paths) is expected


def test_docs_only_ci_classifier_cli_fails_closed_on_git_error(tmp_path, monkeypatch):
    namespace = runpy.run_path(str(ROOT / "scripts/classify_ci_changes.py"))
    out = tmp_path / "github_output.txt"
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert namespace["main"](["0" * 40, "1" * 40]) == 0
    assert out.read_text(encoding="utf-8").strip() == "docs_only=false"
