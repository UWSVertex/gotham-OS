#!/usr/bin/env python3
"""Gotham hook for Copilot CLI and Claude Code: report each step an agent takes to Gotham.

The CLI runs this after every tool call (and when sessions or subagents start and stop),
passing the event as JSON on stdin. It turns the event into one Gotham report:

    view / read a file        -> read     (the agent's beacon flies to that building)
    edit / create / write     -> write
    bash / shell commands     -> execute
    grep / glob / search      -> reading  (status only)
    a failed tool call        -> error    (the beacon turns red)

Usage (from a hook file):  python3 gotham_hook.py <event>
    events: session-start, post-tool, tool-failure, subagent-start, subagent-stop, stop

Settings (environment; the hook file's "env" or the launcher sets them):
    GOTHAM_URL       Gotham's address (default http://127.0.0.1:8000)
    GOTHAM_TOKEN     API token, if Gotham uses one
    GOTHAM_VAULT     absolute path of the vault; files outside it are not reported by path
    GOTHAM_PROVIDER  Copilot or Claude (default: Copilot when COPILOT_CLI=1, else Claude)
    GOTHAM_AGENT     name of the agent being run (set by gotham-agent); subagents use their own type

It uses only the Python standard library, never blocks the CLI, and always exits 0.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

TIMEOUT = 2.0
PATH_KEYS = ("path", "file_path", "filePath", "file", "filename", "notebook_path", "target_file")

READ_WORDS = ("view", "read", "cat", "open", "fetch_file")
WRITE_WORDS = ("edit", "write", "create", "replace", "patch", "apply", "delete", "remove", "move", "rename", "insert")
EXEC_WORDS = ("bash", "shell", "powershell", "exec", "run", "command", "terminal")
SEARCH_WORDS = ("grep", "glob", "search", "find", "list", "ls")


# ---------- pure helpers (unit-tested) ----------------------------------------

def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")[:64]


def read_payload(raw: str) -> dict:
    """Normalise Copilot (camelCase) and Claude Code (snake_case) payloads."""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    tool_input = data.get("tool_input", data.get("toolArgs"))
    if isinstance(tool_input, str):  # Copilot sends toolArgs as a JSON string
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            tool_input = {"command": tool_input}
    return {
        "tool": str(data.get("tool_name") or data.get("toolName") or ""),
        "input": tool_input if isinstance(tool_input, dict) else {},
        "agent_type": str(data.get("agent_type") or data.get("agentType") or data.get("agentName") or ""),
        "cwd": str(data.get("cwd") or ""),
        "error": data.get("error") or data.get("tool_response") or data.get("toolResult") or "",
    }


IGNORED_TOOLS = {"todowrite", "todoread", "exitplanmode", "askuserquestion", "report_intent", "think"}


def classify(tool: str) -> str:
    """Map a tool name to read, write, execute, search, other, or ignore."""
    name = tool.lower()
    if name.replace("-", "").replace("_", "") in IGNORED_TOOLS or name in IGNORED_TOOLS:
        return "ignore"
    for kind, words in (("write", WRITE_WORDS), ("read", READ_WORDS), ("search", SEARCH_WORDS), ("execute", EXEC_WORDS)):
        if any(w in name for w in words):
            return kind
    return "other"


def file_in_vault(tool_input: dict, cwd: str, vault: str) -> str | None:
    """The tool's file as a vault-relative POSIX path, or None if it has none or it is outside."""
    if not vault:
        return None
    raw = next((tool_input[k] for k in PATH_KEYS if isinstance(tool_input.get(k), str) and tool_input[k]), None)
    if raw is None:
        return None
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = Path(cwd or os.getcwd()) / path
    try:
        return path.resolve().relative_to(Path(vault).resolve()).as_posix()
    except (ValueError, OSError):
        return None


def agent_identity(payload: dict, env: dict) -> tuple[str, str]:
    """(name, provider) of the agent making this call."""
    provider = env.get("GOTHAM_PROVIDER") or ("Copilot" if env.get("COPILOT_CLI") == "1" else "Claude")
    if payload.get("agent_type"):
        return payload["agent_type"], provider      # a subagent: its own beacon
    if env.get("GOTHAM_AGENT"):
        return env["GOTHAM_AGENT"], provider        # the agent started by gotham-agent
    return "CLI", provider                          # a plain CLI session


def build_reports(event: str, payload: dict, env: dict) -> list[dict]:
    """The Gotham reports for one hook event (usually one)."""
    vault = env.get("GOTHAM_VAULT", "")
    path = file_in_vault(payload["input"], payload["cwd"], vault)
    tool = payload["tool"]
    if event == "post-tool":
        kind = classify(tool)
        if kind == "ignore":
            return []
        if kind in ("read", "write", "execute") and path:
            return [{"action": kind, "path": path, "message": tool}]
        if kind == "execute":
            command = str(payload["input"].get("command", ""))[:120]
            return [{"action": "execute", "message": command or tool}]
        if kind == "search":
            pattern = str(payload["input"].get("pattern") or payload["input"].get("query") or "")[:80]
            return [{"action": "status", "status": "reading", "message": f"{tool} {pattern}".strip()}]
        if kind == "read":
            return [{"action": "status", "status": "reading", "message": tool}]
        if kind == "write":
            return [{"action": "status", "status": "writing", "message": tool}]
        return [{"action": "note", "message": tool}] if tool else []
    if event == "tool-failure":
        detail = payload["error"] if isinstance(payload["error"], str) else json.dumps(payload["error"])[:200]
        return [{"action": "error", **({"path": path} if path else {}), "message": f"{tool} failed: {detail}"[:240]}]
    if event in ("session-start", "subagent-start"):
        return [{"action": "status", "status": "executing", "message": "started"}]
    if event in ("subagent-stop", "stop"):
        return [{"action": "status", "status": "idle", "message": "finished"}]
    return []


# ---------- network ----------------------------------------------------------

def _post(url: str, body: dict, token: str) -> int:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError):
        return 0  # Gotham is not running: stay silent


def send(reports: list[dict], name: str, provider: str, env: dict) -> None:
    base = env.get("GOTHAM_URL", "http://127.0.0.1:8000").rstrip("/")
    token = env.get("GOTHAM_TOKEN", "")
    slug = slugify(f"{provider} {name}")
    for report in reports:
        status = _post(f"{base}/api/agents/{slug}/report/", report, token)
        if status == 404 and not report.get("path"):
            # Unknown agent: register it, then retry once.
            _post(f"{base}/api/agents/", {"name": name, "provider": provider}, token)
            status = _post(f"{base}/api/agents/{slug}/report/", report, token)
        elif status == 404:
            # The agent or the file is unknown (e.g. a brand-new file not synced yet).
            _post(f"{base}/api/agents/", {"name": name, "provider": provider}, token)
            status = _post(f"{base}/api/agents/{slug}/report/", report, token)
            if status == 404:
                _post(f"{base}/api/agents/{slug}/report/", {k: v for k, v in report.items() if k != "path"}, token)


def main(argv: list[str]) -> int:
    event = argv[1] if len(argv) > 1 else "post-tool"
    try:
        payload = read_payload(sys.stdin.read())
        env = dict(os.environ)
        name, provider = agent_identity(payload, env)
        send(build_reports(event, payload, env), name, provider, env)
    except Exception:  # a hook must never break the CLI
        pass
    print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
