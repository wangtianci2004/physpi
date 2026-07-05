#!/usr/bin/env python3
"""Skill content lint (docs/06 §6.3) — CI-runnable, zero deps beyond stdlib.

Checks: frontmatter present (name/description), token budget, include targets
exist, snippet references resolve. Token budget uses a chars/4 estimate
(good enough for a hard ceiling).
"""

from __future__ import annotations

import os
import re
import sys

SKILLS_DIR = os.path.join(os.path.dirname(__file__), "..", "packages", "agent", "skills")

# per-skill budgets from docs/06 §3.3 (tokens)
BUDGETS = {
    "genesis-authoring": 2500,
    "camera-direction": 1200,
    "self-evaluation": 1500,
    "physics-debugging": 2000,
}
DEFAULT_BUDGET = 800  # scene-recipes/*


def est_tokens(text: str) -> int:
    return len(text) // 4


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        return {}, text
    fm: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "-")):
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm, m.group(2)


def main() -> int:
    failures: list[str] = []
    found = 0
    for root, _dirs, files in os.walk(SKILLS_DIR):
        if "SKILL.md" not in files:
            continue
        found += 1
        name = os.path.basename(root)
        path = os.path.join(root, "SKILL.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        fm, body = parse_frontmatter(text)

        if not fm.get("name"):
            failures.append(f"{name}: frontmatter missing 'name'")
        elif fm["name"] != name:
            failures.append(f"{name}: frontmatter name '{fm['name']}' != dir name")
        desc = fm.get("description", "")
        if len(desc) < 40:
            failures.append(f"{name}: description too thin to act as a loading trigger")

        budget = BUDGETS.get(name, DEFAULT_BUDGET)
        toks = est_tokens(body)
        if toks > budget:
            failures.append(f"{name}: ~{toks} tokens > budget {budget} — cut prose or move to snippets")

        for rel in re.findall(r"snippets/[\w./-]+", body):
            if not os.path.isfile(os.path.join(root, rel)):
                failures.append(f"{name}: referenced {rel} does not exist")
        for rel in re.findall(r"^include:\s*$", text, re.M):
            failures.append(f"{name}: include mechanism present but not supported until M3 ({rel})")

    if found == 0:
        failures.append(f"no skills found under {SKILLS_DIR}")

    if failures:
        print("SKILL LINT FAILED")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"skill lint ok ({found} skills)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
