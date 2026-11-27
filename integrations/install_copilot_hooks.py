#!/usr/bin/env python3
"""Install the Gotham hook for Copilot CLI (user level: ~/.copilot/hooks/gotham.json).

    python3 integrations/install_copilot_hooks.py --url http://127.0.0.1:8100

Every Copilot CLI session then reports its tool calls to Gotham. If Gotham is not running,
the hook stays silent and Copilot works as usual. Remove the file to switch it off.
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_VAULT = "/home/kingtyrant/Documents/File-Management/Gotham-City/GothamOS"

# Claude Code event names get Claude Code's field names; subagentStart keeps camelCase fields.
EVENTS = {
    "SessionStart": "session-start",
    "PostToolUse": "post-tool",
    "PostToolUseFailure": "tool-failure",
    "subagentStart": "subagent-start",
    "SubagentStop": "subagent-stop",
    "Stop": "stop",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8100", help="Gotham's address")
    parser.add_argument("--vault", default=os.environ.get("GOTHAM_VAULT", DEFAULT_VAULT))
    parser.add_argument("--token", default="", help="Gotham API token, if it uses one")
    parser.add_argument("--hooks-dir", default=os.path.expanduser("~/.copilot/hooks"))
    args = parser.parse_args()

    env = {"GOTHAM_URL": args.url, "GOTHAM_VAULT": args.vault, "GOTHAM_PROVIDER": "Copilot"}
    if args.token:
        env["GOTHAM_TOKEN"] = args.token
    hook = HERE / "gotham_hook.py"
    config = {
        "version": 1,
        "hooks": {
            name: [{"type": "command", "bash": f'"{sys.executable}" "{hook}" {arg}', "env": env, "timeoutSec": 5}]
            for name, arg in EVENTS.items()
        },
    }
    target = Path(args.hooks_dir) / "gotham.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(config, indent=2) + "\n")
    print(f"Installed {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
