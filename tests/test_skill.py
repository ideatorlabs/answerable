"""The Agent Skill follows the spec at https://agentskills.io/specification (checked 2026-12-04)."""

from __future__ import annotations

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "answerable"


def frontmatter() -> tuple[dict[str, str], str]:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head, body = text[4:].split("\n---\n", 1)
    fields: dict[str, str] = {}
    for line in head.splitlines():
        if line and not line.startswith(" ") and ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields, body


def test_frontmatter_follows_the_spec() -> None:
    fields, _ = frontmatter()
    name = fields["name"]
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64
    assert name == SKILL.name
    assert 1 <= len(fields["description"]) <= 1024
    assert len(fields["compatibility"]) <= 500
    assert set(fields) <= {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}


def test_body_is_short_and_references_exist() -> None:
    _, body = frontmatter()
    assert len(body.splitlines()) < 500
    referenced = set(re.findall(r"`(references/[a-z-]+\.md)`", body))
    assert referenced, "the skill points at its reference files"
    for ref in referenced:
        assert (SKILL / ref).is_file(), ref
    assert {p.name for p in (SKILL / "references").iterdir()} == {Path(r).name for r in referenced}


def test_every_cli_command_in_the_skill_exists() -> None:
    from answerable.cli import build_parser

    sub = next(a for a in build_parser()._actions if a.dest == "command")
    _, body = frontmatter()
    used = set(re.findall(r"`answerable ([a-z]+)", body))
    assert used and used <= set(sub.choices)  # type: ignore[union-attr]
