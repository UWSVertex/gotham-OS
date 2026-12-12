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

### Windows, with Gotham in Docker

The Docker image has no Copilot CLI, so Copilot agents need a runner on Windows itself:

1. Install GitHub Copilot CLI and sign in once: `copilot login`.
2. Link the agents: `py -3 integrations\link_copilot_agents.py --vault D:\path\to\vault --agents-dir $HOME\.copilot\agents` (needs Developer Mode for links).
3. Start the runner hidden at every sign-in (use your Gotham port and vault):

   ```powershell
   .\integrations\install_windows_runner.ps1 -Url http://127.0.0.1:2386 -Vault D:\path\to\vault -Start
   ```

   Its output goes to `~\.gotham\runner.log`. Remove it with `.\integrations\install_windows_runner.ps1 -Uninstall`.
