# Gotham integrations

Connect real agents to Gotham so their beacons move on the map as they work.

## Copilot CLI (set up 2026-11-27)

| File | What it does |
|---|---|
| `gotham_hook.py` | Hook run by Copilot CLI (and usable by Claude Code). Turns tool calls into Gotham reports: read, write, execute, error. Stdlib only, never blocks the CLI |
| `install_copilot_hooks.py` | Writes `~/.copilot/hooks/gotham.json` (`--url http://127.0.0.1:8100`) |
| `link_copilot_agents.py` | Links every `*.agent.md` from the vault's `Gotham/Agents/Copilot/` into `~/.copilot/agents/` |
| `gotham-agent` | Runs a vault agent from the vault folder: `gotham-agent nightwing "task"` (or no task for an interactive session). Linked into `~/.local/bin` |

Add a new Copilot agent:
1. Create `Gotham/Agents/Copilot/<name>/<name>.agent.md` in the vault (frontmatter: `name`, `description`, `tools`).
2. Run `python3 integrations/link_copilot_agents.py`.
3. Run `gotham-agent <name> "task"` and watch Gotham.

Turn the hook off: delete `~/.copilot/hooks/gotham.json`.

## Mission runner

Gotham runs approved crew steps itself when the Copilot CLI is installed on the machine (the desktop app and `watch_workspace`). You do not need to start anything else. Set `GOTHAM_INLINE_RUNNER=0` to turn it off.

`gotham-runner` still works for a runner on another machine, or alongside Gotham. Steps are claimed one at a time, so each runs once.
