#!/usr/bin/env python3
"""Link every vault agent definition into ~/.copilot/agents/, so Copilot CLI can run it and
edits made in Obsidian apply straight away.

    python3 integrations/link_copilot_agents.py [--vault PATH]

Only touches ~/.copilot/agents/<name>.agent.md files that are missing, already links, or
identical copies of the vault file. A different file with the same name is left alone.
"""
import argparse
import filecmp
import os
from pathlib import Path

DEFAULT_VAULT = "/home/kingtyrant/Documents/File-Management/Gotham-City/GothamOS"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vault", default=os.environ.get("GOTHAM_VAULT", DEFAULT_VAULT))
    parser.add_argument("--agents-dir", default=os.path.expanduser("~/.copilot/agents"))
    args = parser.parse_args()

    source_dir = Path(args.vault) / "Gotham" / "Agents" / "Copilot"
    target_dir = Path(args.agents_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(source_dir.rglob("*.agent.md")):
        target = target_dir / source.name
        if target.is_symlink():
            if target.resolve() == source.resolve():
                print(f"ok      {target.name} (already linked)")
                continue
            target.unlink()
        elif target.exists():
            if not filecmp.cmp(source, target, shallow=False):
                print(f"skipped {target.name}: a different file already exists there")
                continue
            target.unlink()  # identical copy: replace it with a link
        target.symlink_to(source)
        print(f"linked  {target.name} -> {source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
