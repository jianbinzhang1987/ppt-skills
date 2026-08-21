#!/usr/bin/env python3
from __future__ import annotations

import re
from pathlib import Path

from select_expressions import ROOT


SKILL = ROOT / "skills" / "ppt" / "SKILL.md"


def validate_all():
    errors = []
    if not SKILL.exists():
        return ["skills/ppt/SKILL.md does not exist"], {"references": 0, "commands": 0}

    text = SKILL.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        errors.append("SKILL.md must begin with YAML frontmatter")
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    if not match:
        errors.append("SKILL.md frontmatter is not closed")
        frontmatter = ""
    else:
        frontmatter = match.group(1)
    if not re.search(r"^name:\s*ppt\s*$", frontmatter, flags=re.MULTILINE):
        errors.append("SKILL.md frontmatter name must be ppt")
    if not re.search(r"^description:\s*\S+", frontmatter, flags=re.MULTILINE):
        errors.append("SKILL.md frontmatter requires non-empty description")

    reference_paths = sorted(set(re.findall(r"`(references/[A-Za-z0-9_.-]+\.md)`", text)))
    for relative in reference_paths:
        path = SKILL.parent / relative
        if not path.exists():
            errors.append(f"SKILL.md references missing file: {relative}")
    expected_refs = {
        "references/workflow.md",
        "references/reference-deck.md",
        "references/brand-system.md",
        "references/resolution.md",
        "references/quality-gates.md",
        "references/compiler-contracts.md",
    }
    missing_refs = expected_refs - set(reference_paths)
    if missing_refs:
        errors.append(f"SKILL.md progressive disclosure is missing reference(s): {sorted(missing_refs)}")

    command_paths = sorted(set(re.findall(r"(?:python3|node)\s+([^\s`\\]+)", text)))
    for command_path in command_paths:
        if command_path.startswith("<"):
            continue
        path = ROOT / command_path
        if not path.exists():
            errors.append(f"SKILL.md command references missing path: {command_path}")

    forbidden = [
        "fit: shrink",
        "generate a replacement image when source is missing",
    ]
    lowered = text.lower()
    for phrase in forbidden:
        if phrase in lowered:
            errors.append(f"SKILL.md contains forbidden renderer/resolution guidance: {phrase}")
    if re.search(r"\b(?:may|can|should)\s+invent\s+missing\b", lowered):
        errors.append("SKILL.md contains affirmative guidance allowing missing content to be invented")
    if not re.search(r"\b(?:do|must)\s+not\s+invent\s+missing\b", lowered):
        errors.append("SKILL.md must explicitly forbid inventing missing content/data/assets")

    return errors, {"references": len(reference_paths), "commands": len(command_paths)}


def main() -> int:
    errors, stats = validate_all()
    if errors:
        print(f"FAIL ppt skill: {stats}")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS ppt skill: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
