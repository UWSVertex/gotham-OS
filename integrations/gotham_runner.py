#!/usr/bin/env python3
"""Gotham runner: does the crew's work on this machine.

Alfred plans missions inside Gotham; you approve them; this runner picks up each approved
step, runs the agent with its CLI (today: Copilot CLI) in the vault folder, and sends the
agent's report back to Gotham. Alfred then writes the final report for you.

    gotham-runner                     # keep running, checking for work every few seconds
    gotham-runner --once              # run at most one step, then exit

Settings (environment):
    GOTHAM_URL    Gotham's address (default http://127.0.0.1:8100)
    GOTHAM_TOKEN  API token, if Gotham uses one
    GOTHAM_VAULT  the vault folder the agents work in
Uses only the Python standard library.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8100"
DEFAULT_VAULT = "/home/kingtyrant/Documents/File-Management/Gotham-City/GothamOS"
STEP_TIMEOUT = 20 * 60  # seconds
POLL_SECONDS = 3

PROMPT = """Mission step from Alfred (Gotham OS orchestrator).

Task: {instruction}

Work inside this folder. When you finish, your final message is your report to Alfred:
lead with the findings, cite file paths, and say what you could not check."""


DIRECT_PROMPT = """Message from the user, sent to you through Gotham OS Comms.

{instruction}

Work inside this folder. Answer the user directly and conversationally; cite file paths when you used files."""


def _code_mtime() -> float:
    try:
        return os.path.getmtime(os.path.abspath(__file__))
    except OSError:
        return 0.0


def build_command(step: dict) -> list[str]:
    """The CLI call for one step. Only Copilot is supported for now."""
    provider = (step.get("provider") or "").lower()
    if provider != "copilot":
        raise ValueError(f"This runner cannot run {step.get('provider') or 'unknown'} agents yet.")
    template = DIRECT_PROMPT if step.get("mode") == "direct" else PROMPT
    prompt = template.format(instruction=step["instruction"])
    cmd = ["copilot", "--agent", step["cli_id"], "-p", prompt, "-s", "--no-ask-user"]
    for folder in step.get("granted_folders") or []:  # folders you approved for this step
        cmd += ["--add-dir", folder]
    return cmd


def agent_base_name(step: dict) -> str:
    """"Nightwing · Copilot" -> "Nightwing" (the hook adds the provider back)."""
    return (step.get("agent_name") or step.get("cli_id") or "agent").split(" · ")[0]


def _request(url: str, body: dict | None, token: str) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:  # the result call waits for Alfred's report
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}


def run_step(step: dict, vault: str, env: dict) -> tuple[bool, str, str]:
    """Run the agent; returns (ok, report, error)."""
    try:
        cmd = build_command(step)
    except ValueError as exc:
        return False, "", str(exc)
    child_env = {**env, "GOTHAM_AGENT": agent_base_name(step), "GOTHAM_PROVIDER": step.get("provider") or "Copilot"}
    try:
        done = subprocess.run(cmd, cwd=vault, env=child_env, capture_output=True, text=True, timeout=STEP_TIMEOUT)
    except FileNotFoundError:
        return False, "", "The copilot command was not found on this machine."
    except subprocess.TimeoutExpired:
        return False, "", f"The agent did not finish within {STEP_TIMEOUT // 60} minutes."
    output = done.stdout.strip()
    if done.returncode != 0 or not output:
        return False, output, (done.stderr.strip() or f"exit code {done.returncode}")[-2000:]
    return True, output, ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run approved Gotham mission steps on this machine.")
    parser.add_argument("--once", action="store_true", help="run at most one step, then exit")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    base = env.get("GOTHAM_URL", DEFAULT_URL).rstrip("/")
    token = env.get("GOTHAM_TOKEN", "")
    vault = env.get("GOTHAM_VAULT", DEFAULT_VAULT)
    runner = socket.gethostname()
    print(f"Gotham runner on {runner}: waiting for approved mission steps from {base} …", flush=True)
    started_mtime = _code_mtime()

    while True:
        if not args.once and _code_mtime() != started_mtime:
            # Gotham was updated: restart with the new code so prompts are never stale.
            print("Runner code changed: restarting …", flush=True)
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), *(argv if argv is not None else sys.argv[1:])])
        try:
            status, data = _request(f"{base}/api/missions/steps/claim/", {"providers": ["Copilot"], "runner": runner}, token)
        except (urllib.error.URLError, OSError):
            status, data = 0, {}
        if status == 200 and data.get("step"):
            step = data["step"]
            print(f"→ step {step['id']}: {step['agent_name']} — {step['instruction'][:90]}", flush=True)
            ok, output, error = run_step(step, vault, env)
            print(f"  {'done' if ok else 'failed'}{': ' + error[:200] if error else ''}", flush=True)
            _request(f"{base}/api/missions/steps/{step['id']}/result/", {"ok": ok, "output": output, "error": error}, token)
            if args.once:
                return 0
            continue
        if args.once:
            return 0
        try:
            time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
