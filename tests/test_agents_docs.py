from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROOT_AGENTS = ROOT / "AGENTS.md"
SUBDIR_AGENTS = (
    ROOT / "src/job_radar/web/AGENTS.md",
    ROOT / "src/job_radar/platform/AGENTS.md",
)
AGENT_GUIDES_DIR = ROOT / "docs/agents"

MAX_ROOT_AGENTS_BYTES = 16 * 1024
MAX_SUBDIR_AGENTS_BYTES = 1024
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _local_links(path: Path) -> list[tuple[str, Path]]:
    links: list[tuple[str, Path]] = []
    for match in LINK_RE.finditer(path.read_text(encoding="utf-8")):
        raw = match.group(1).strip()
        if raw.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = raw.split("#", 1)[0]
        if not target:
            continue
        links.append((raw, (path.parent / target).resolve()))
    return links


def test_root_agents_stays_within_auto_load_budget() -> None:
    size = len(ROOT_AGENTS.read_bytes())
    assert size <= MAX_ROOT_AGENTS_BYTES, (
        f"AGENTS.md is {size} bytes (limit {MAX_ROOT_AGENTS_BYTES}); "
        "move subsystem details into docs/agents/*.md so Codex and Antigravity never truncate it."
    )


def test_subdir_agents_pointers_stay_small() -> None:
    for path in SUBDIR_AGENTS:
        assert path.is_file(), f"Missing subdirectory pointer {path}"
        size = len(path.read_bytes())
        assert size <= MAX_SUBDIR_AGENTS_BYTES, (
            f"{path.relative_to(ROOT)} is {size} bytes (limit {MAX_SUBDIR_AGENTS_BYTES}); "
            "keep subdirectory AGENTS.md files as short pointers."
        )


def test_claude_md_files_only_import_their_agents_md() -> None:
    for agents in (ROOT_AGENTS, *SUBDIR_AGENTS):
        claude = agents.with_name("CLAUDE.md")
        assert claude.is_file(), f"Missing {claude.relative_to(ROOT)} next to {agents.relative_to(ROOT)}"
        size = len(claude.read_bytes())
        assert size <= MAX_SUBDIR_AGENTS_BYTES, (
            f"{claude.relative_to(ROOT)} is {size} bytes (limit {MAX_SUBDIR_AGENTS_BYTES}); "
            "keep instructions in AGENTS.md and only import it from CLAUDE.md."
        )
        body = re.sub(r"<!--.*?-->", "", claude.read_text(encoding="utf-8"), flags=re.DOTALL)
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        assert lines == ["@AGENTS.md"], (
            f"{claude.relative_to(ROOT)} must only import its sibling AGENTS.md, got {lines!r}"
        )


def test_agent_pointer_files_are_excluded_from_package_builds() -> None:
    import tomllib

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    targets = pyproject["tool"]["hatch"]["build"]["targets"]
    for target in ("sdist", "wheel"):
        excludes = set(targets[target].get("exclude", ()))
        assert {"**/AGENTS.md", "**/CLAUDE.md"} <= excludes, (
            f"{target} build must exclude AGENTS.md and CLAUDE.md pointers"
        )


def test_all_agent_guides_are_routed_from_root_agents() -> None:
    guides = sorted(AGENT_GUIDES_DIR.glob("*.md"))
    assert guides, "Expected subsystem guides under docs/agents/"
    routed_targets = {resolved for _, resolved in _local_links(ROOT_AGENTS)}
    missing = [g.relative_to(ROOT).as_posix() for g in guides if g.resolve() not in routed_targets]
    assert not missing, f"Unrouted agent guides in docs/agents/: {missing}"


def test_agent_instruction_markdown_links_resolve() -> None:
    files = [
        ROOT / "README.md",
        ROOT / "SECURITY.md",
        ROOT / "CONTRIBUTING.md",
        ROOT_AGENTS,
        *SUBDIR_AGENTS,
        *sorted((ROOT / "docs").glob("*.md")),
        *sorted(AGENT_GUIDES_DIR.glob("*.md")),
        ROOT / "docs/adr/0092-modular-agent-instructions.md",
    ]
    broken: list[str] = []
    for path in files:
        for raw, resolved in _local_links(path):
            if not resolved.exists():
                broken.append(f"{path.relative_to(ROOT)}: {raw}")
    assert not broken, f"Broken links in documentation: {broken}"
