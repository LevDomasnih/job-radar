"""Fail-closed PR change classifier for GitHub Actions.

Only pure documentation PRs touching the explicit allowlist qualify for the
docs-only fast path; push events, empty diffs, git failures or any other file
fall back to full CI.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import subprocess
import sys

DOCS_EXACT_FILES = frozenset({
    "README.md",
    "AGENTS.md",
    "src/job_radar/web/AGENTS.md",
    "src/job_radar/platform/AGENTS.md",
    "CLAUDE.md",
    "src/job_radar/web/CLAUDE.md",
    "src/job_radar/platform/CLAUDE.md",
})
DOCS_PREFIXES = ("docs/", "reports/")


def is_docs_only_path(path: str) -> bool:
    normalized = PurePosixPath(path).as_posix().lstrip("./")
    if not normalized or ".." in PurePosixPath(normalized).parts:
        return False
    if normalized in DOCS_EXACT_FILES:
        return True
    return any(normalized.startswith(prefix) for prefix in DOCS_PREFIXES)


def classify_paths(event_name: str, paths: list[str]) -> bool:
    """Return True only for pull_request events whose every changed path is docs-only."""
    if event_name != "pull_request":
        return False
    cleaned = [p.strip() for p in paths if p.strip()]
    if not cleaned:
        return False
    return all(is_docs_only_path(p) for p in cleaned)


def changed_paths(base_sha: str, head_sha: str, cwd: Path | None = None) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", base_sha, head_sha],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    docs_only = False
    if event_name == "pull_request" and len(args) == 2 and all(args):
        try:
            paths = changed_paths(args[0], args[1])
        except (OSError, subprocess.CalledProcessError):
            paths = []
        docs_only = classify_paths(event_name, paths)
    value = "true" if docs_only else "false"
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"docs_only={value}\n")
    print(f"docs_only={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
