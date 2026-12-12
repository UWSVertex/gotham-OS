# Gotham Agent OS — Progress Tracker

Source spec: [Plan.md](Plan.md)

Rule for this project: no code is created until it is tracked here. Each step is updated when it starts, when it is done, and when it is verified.

Status legend: `[ ]` not started · `[~]` in progress · `[x]` done and verified

---

## Step 1 — Project Structure & Data Models
- [x] Propose repo layout
- [x] Create Django project skeleton (`manage.py`, settings, ASGI entry)
- [x] `requirements.txt`
- [x] Models: `District`, `MemoryNode`, `MemoryLink`, `Agent`, `AgentEvent`
- [x] `admin.py`
- [x] Migrations generated and `manage.py check` passes
- [x] Explain spatial coordinates and district clustering
- [ ] Wait for user confirmation before Step 2

**Notes:** Plan.md asks for confirmation before Step 2. Stop there.

## Step 2 — Filesystem Watcher & Link Parser
- [x] `watchdog` service watching a local workspace folder (`city/watcher.py`, debounced, serialised DB writes)
- [x] Markdown `[[wikilink]]` parser (`city/parser.py`)
- [x] Frontmatter / tag parser
- [x] District assignment rules (`city/districts.py`)
- [x] Sync folder into SQLite (`city/sync.py`, `sync_workspace` and `watch_workspace` commands)
- [x] Broadcast WebSocket updates (`file.updated`, `file.deleted`, `graph.sync`) via Channels layer (`city/events.py`)
- [x] Tests for parser and sync (17 passing)
- [ ] Wait for user confirmation before Step 3

## Step 3 — Django Channels WebSocket Consumer & Agent Telemetry API
- [x] ASGI routing with Channels (`agentos/asgi.py`, `city/routing.py`)
- [x] WebSocket consumer (`city/consumers.py`): snapshot on connect, then live events
- [x] REST/JSON telemetry endpoints (`city/api.py`): register, report, events, graph snapshot
- [x] Telemetry service (`city/services.py`): status, access counts, link pulses
- [x] Python hook for local agents (`city/client.py`, stdlib only)
- [x] Broadcast `agent.moved`, `agent.status`, `agent.event`, `agent.registered`, `link.pulsed`
- [x] Tests (API, service, WebSocket consumer): 37 passing; live uvicorn smoke test passed
- [ ] Wait for user confirmation before Step 4

## Step 4 — 3D Gotham Memory City Frontend & HUD
- [x] Three.js scene, vendored locally (`city/static/city/vendor/`, v0.170.0), no force layout: positions come from district layout
- [x] Gotham island baseplane, water, district rings and labels
- [x] Extruded building nodes (height from size/links, glow from access/links)
- [x] Animated link arcs and pulse particles (`link.pulsed`)
- [x] Moving agent beacons (`agent.moved`, status colour)
- [x] Dark-noir HUD: roster, telemetry log, search/filter, hover label
- [x] Inspector panel and slide-out file viewer/editor (`/api/files/`)
- [x] Page served at `/`, static files served by the ASGI app
- [x] 46 tests pass; checked in the browser against a demo workspace (live events, inspector, edit and save)
- [x] Known gap (closed in Step 5): the WebSocket now checks the API token
- [ ] Wait for user confirmation before Step 5

## Step 5 — Desktop Launcher Wrapper (macOS & Windows) — DEFERRED
> Deferred at the user's request ("leave the desktop app to the last"). The code built so far is kept as it is. No further desktop work until the user restarts it.
- [x] Entry-point script (`desktop_app.py` → `desktop/launcher.py`, flags `--headless`, `--port`, `--data-dir`, `--workspace`)
- [x] Find free local port on `127.0.0.1`
- [x] Run migrations and seed districts in the OS app-data folder; full workspace scan; start watcher
- [x] Start Uvicorn in a background thread, wait until it is ready
- [x] Open native window with pywebview; fall back to the browser if no GUI backend (verified: fallback path)
- [x] Per-launch API token passed in the URL fragment (never sent to the server); WebSocket checks it too (closes the Step 4 gap)
- [x] PyInstaller spec (`packaging/agentos.spec`); Linux build verified, headless frozen run serves page, assets, API, and exits cleanly. macOS and Windows still need building on those OSes (`packaging/README.md`)
- [x] Tests: 51 pass, including the launcher and the token-checked WebSocket
- [ ] Not verified here: the native window itself (this Linux box has no Qt or GTK bindings)
- [ ] Deferred: resume when the user asks

## Step 6 — Design refresh: AgentOS shell + animated Gotham City map
References:
- App shell and layout: [docs/design/reference-agentos-memory-galaxy.webp](docs/design/reference-agentos-memory-galaxy.webp)
- Map geography: [docs/design/reference-gotham-city-map.webp](docs/design/reference-gotham-city-map.webp)

The galaxy is replaced by an animated night map of Gotham: districts are islands, the Gotham River runs west, bridges link the islands.
- [x] App shell: left sidebar (brand, search, nav, districts, "your workspace" footer), breadcrumb, title, subtitle, command-palette button
- [x] Workspace card: header with live status and "recent files" pill, district tabs, Map/3D view toggle, framed viewport
- [x] Viewport overlays: eyebrow + "Memory *City*" title, Explore tour + search, stats, fullscreen, compass, control bar (pause orbit, zoom, reset), legend, floating active-agent chip
- [x] Map: islands with street-grid texture, parks, highways, coastline glow, bridges, river and ocean, mainland (Bristol, Burnside), scenery islands (Burnley, Tricorner, Blackgate, Amusement Mile)
- [x] District mapping: Wayne Tower → Old Gotham, The Narrows → Somerset, Gotham Docks → New Gotham, Arkham → Arkham Island
- [x] Animation: animated water, twinkling city lights, traffic on highways and bridges, slow orbit, bat-signal, bloom
- [x] Recency glow: buildings brighter when read or changed recently
- [x] Right drawer for Agents, Telemetry, Recent files and the Inspector/editor
- [x] Command palette (Ctrl/⌘+K): jump to any file, agent or district
- [x] Checked in the browser (desktop 1440×900, inspector, palette, map view, mobile 390×844) and with live telemetry; 51 tests pass
- [x] Label overlap fixed in Step 7 (priority-based declutter)

## Step 7 — Batcomputer HUD around the Gotham map
References:
- [docs/design/reference-batcomputer-1.jpg](docs/design/reference-batcomputer-1.jpg) — central main screen, side monitors (waveform, terminal, ID card), console with status lights
- [docs/design/reference-batcomputer-2.png](docs/design/reference-batcomputer-2.png) — top header with big clock, system gauges, angled launcher buttons, bottom "system" dock, bat emblem
- [docs/design/reference-ai-os-workspace.png](docs/design/reference-ai-os-workspace.png) — three columns: clock/activity left, dot-matrix activity grid, sessions/skills right

The Gotham map stays as the main screen in the middle. Everything around it becomes a Batcomputer HUD in blueprint cyan.
- [x] Header: Gotham OS emblem, big Gotham Standard Time clock + date, search (opens command palette), system gauges (link, agents active, recent files)
- [x] Main screen: framed map with corner brackets and reticle, district tabs, view toggle, full screen, readouts, breaking-news ticker of live events
- [x] Left monitors: agent dossier (most recently active agent), agent roster with status lights, live signal waveform (events per second), terminal log
- [x] Right monitors: district status bars, 14-day agent activity dot grid (`/api/activity/`), quick-action launcher buttons
- [x] Console strip: status lights per agent state, service lights (socket, API, file watcher), camera controls, glow and orbit-speed sliders
- [x] Inspector and recent files in a panel on the main screen; command palette restyled
- [x] Vendored HUD fonts (Rajdhani, Share Tech Mono; SIL Open Font License) so it works offline
- [x] Narrow screens: side monitors stack under the main screen
- [x] Label declutter: overlapping map labels hide by priority (district > agent > file > place > water); closes the Step 6 overlap issue
- [x] Terminal and ticker preload recent history from the agent events API
- [x] Checked at 1920×1080, 1440×900, tablet 1024 and phone 390 (headless Brave), and with live agent events; 53 tests pass
- [ ] Known: a map label hides while it sits under the title/search box (by design, to keep the HUD readable)

## Step 8 — Chat with a local model (Alfred comms)
Goal: check the model integration in the app: pick a model and chat with it. Voice comes after you choose Alfred's voice in VoiceStudio.
- [x] Settings: `OLLAMA_URL` (default `http://127.0.0.1:11434`), `VOICESTUDIO_URL` (default `http://127.0.0.1:3900`), `VOICESTUDIO_API_KEY`
- [x] `GET /api/llm/models/`: installed Ollama models (size, parameters, quantisation, capabilities)
- [x] `POST /api/llm/chat/`: streams the reply from the chosen model; Alfred persona with a short summary of the city as context
- [x] `GET /api/voice/status/`: whether VoiceStudio is reachable and which voices it has (speaking itself comes in a later step)
- [x] HUD: "Comms" panel on the main screen (model selector, streaming chat, stop, clear); console readouts for Brain and Voice; Launch button "Talk to Alfred"
- [x] Tests (models list, streaming chat, think retry, errors, token, VoiceStudio status, health) and a live check with `gemma4:12b`: first word in 0.3–0.5 s, about 54–64 tokens/s on the RTX 5060 Ti
- [ ] Next (after you pick Alfred's voice in VoiceStudio): speak replies through VoiceStudio, then listening (Plan D) and tools (Plan E)

## Step 9 — Docker
Goal: run Gotham in Docker, next to VoiceStudio's official image (and Ollama).
- [x] `Dockerfile` for Gotham (Python slim image, non-root user, health check) and `.dockerignore`
- [x] One process in the container runs the server and the file watcher together (needed so file events reach the browser)
- [x] Server mode for the launcher: `--host`, keep a token from the environment, `AGENTOS_ALLOWED_HOSTS`
- [x] `GET /api/health/` for Docker health checks
- [x] `compose.yaml`: Gotham + VoiceStudio (`ghcr.io/debpalash/voicestudio`, port 3900, NVIDIA GPU) + optional Ollama; volumes for the vault and data
- [x] `docs/docker.md`: Linux desktop (GPU containers need the NVIDIA Container Toolkit) and Mac (Docker cannot use the Apple GPU, so Ollama and VoiceStudio run as native apps there)
- [x] Server mode tested without Docker, exactly as the container starts it: health check open, API needs the token, page and static files served with debug off, clean exit on SIGTERM
- [x] `compose.yaml` parses; `.env.example` added; `vault/` and `.env` ignored by git
- [ ] Not verified: building and running the images (Docker is not installed on this machine). Needs Docker + NVIDIA Container Toolkit; then `docker compose --profile voice up -d --build`

## Step 10 — Set up the Obsidian vault for Gotham
Vault: `/home/kingtyrant/Documents/File-Management/Gotham-City/GothamOS/` (new, synced with Obsidian Sync).

Folder → district mapping:

| Folder | District | Why |
|---|---|---|
| `00 Home` | Wayne Tower | The map of everything: home note, how the vault works |
| `01 Work` | The Narrows | Day-to-day work: meetings, tasks |
| `02 Everyday Life` | The Narrows | Daily notes, health, finances, goals |
| `03 Projects` | Wayne Tower | Long-lived work, incl. Gotham Agent OS itself |
| `04 Programming Documentation` | Gotham Docks | Reference material coming in from outside |
| `05 Business` | Wayne Tower | Wayne Enterprises: business areas and ideas |
| `06 Inbox` | Gotham Docks | Quick captures, clippings, imports |
| `07 Archive` | Arkham Island | Finished or retired notes, locked away |
| `Gotham/` | The Narrows | Where Gotham and its agents write (journal, voice notes later) |
| `Templates/`, `Attachments/` | not on the map | Not memories |

- [x] Create the folders, a Home note, one hub note per area, starter notes, and templates (daily note, project, meeting, documentation page)
- [x] Obsidian settings: daily notes in `02 Everyday Life/Daily` with the template, templates folder, attachments folder, new notes in `06 Inbox`
- [x] District rules learn the new folder names; `Templates` and `Attachments` are skipped (tests)
- [x] Checked against a throwaway database (the vault itself is only read): 24 notes → The Narrows 9, Wayne Tower 7, Gotham Docks 7, Arkham 1; 64 links, all resolved except `[[create a link]]` in Obsidian's own `Welcome.md`
- [x] Parser now ignores inline `code`, so examples like `[[link]]` in notes are not counted as links
- [x] Gotham in Docker now reads the real vault: `.env` has `GOTHAM_VAULT` = the vault and `GOTHAM_PORT=8100`; the demo database volume was cleared, so there are no demo agents. Open http://127.0.0.1:8100 (24 buildings, 0 agents until real agents report)
- [ ] Obsidian settings (daily notes, templates, attachments, new-note folder) take effect after reloading Obsidian

## Step 11 — Agents defined in the vault appear in the roster
The user keeps agent definitions in the vault: `Gotham/Agents/<Provider>/<name>/<name>.agent.md` (first one: `Gotham/Agents/Copilot/nightwing/nightwing.agent.md`, a read-only research agent for Copilot CLI).
- [x] `Agent` gains `provider`, `description`, `tools`, `config_path` (migration)
- [x] On every sync, each `*.agent.md` under `Gotham/Agents/<Provider>/` registers or updates an agent: name and description from the frontmatter, tools listed, provider from the folder (e.g. "Nightwing · Copilot")
- [x] The agent starts idle, standing on its own config file's building; editing the file updates it; deleting the file keeps the agent and its history but unlinks the config
- [x] Roster shows the provider; the dossier shows description, provider and tools
- [x] Checked in Docker on the real vault: "Nightwing · Copilot" shows in the roster, the dossier (runs on Copilot; tools read, search; at home) and as a beacon on its file in The Narrows. 73 tests pass
- [ ] Not in this step: actually running the agent and live telemetry (Copilot CLI hooks, on hold in Plan B). Copilot CLI also needs to find the file: later, link `~/.copilot/agents` to this vault folder

## Step 12 — Run vault agents through Copilot CLI, live on the map
Copilot CLI 1.0.116 is installed (`/usr/bin/copilot`). Its built-in help (`copilot help hooks`) confirms: hook files in `~/.copilot/hooks/*.json`; Claude Code event names (`PostToolUse`, `PostToolUseFailure`, `SubagentStop`, `Stop`, `SessionStart`) receive Claude Code field names (`tool_name`, `tool_input`, `agent_type`), so one hook script serves both CLIs.
- [x] `integrations/gotham_hook.py` (stdlib only, never blocks the CLI): turns tool calls into Gotham reports (read / write / execute / error), maps file paths into the vault, ignores files outside it
- [x] Which agent: a subagent's `agent_type`; otherwise `GOTHAM_AGENT` set by the launcher; otherwise "<Provider> CLI"
- [x] Server: reading, writing or running on a file also moves the agent there (beacon flies, link pulses); `POST /api/agents/` accepts `provider`, so hook-registered agents match vault-defined ones ("Nightwing · Copilot")
- [x] `integrations/gotham-agent`: run a vault agent (`gotham-agent nightwing "task"`, or interactive without a task) from the vault folder
- [x] `integrations/link-copilot-agents`: links each vault `*.agent.md` into `~/.copilot/agents/` (replaces only identical copies), so Obsidian edits apply to Copilot
- [x] `~/.copilot/hooks/gotham.json` installed, pointing at Gotham on port 8100
- [x] Tests for the hook's parsing and mapping (85 tests pass)
- [x] Live run: `gotham-agent nightwing "Quick recon…"` through Copilot CLI (2.62 AI credits). Gotham recorded started → read (listing) → read `00 Home/Home.md` → finished, and Nightwing's beacon moved to Home and back to idle
- [ ] Next: more crew agents (Oracle, Lucius); the same hook for Claude Code (`.claude/settings.json`); Copilot `/fleet` subagents to try

## Step 13 — Alfred orchestrates: missions for the crew
You give Alfred a mission in Comms. Alfred (local model) plans it and assigns steps to crew agents (vault-defined, e.g. Nightwing on Copilot). You approve, the crew does the work, each agent reports back to Alfred, and Alfred writes you one report.

How it runs:
- **Gotham (Docker)** keeps missions and asks Alfred (Ollama) to plan and to summarise
- **Runner (host)**: `gotham-runner` runs approved steps with Copilot CLI (`copilot --agent … -p … -s`) and sends each agent's report back. It runs outside Docker because the CLIs and their logins live on the host; later a runner can also run on the Mac
- **Approval first**: every mission waits for your OK before any agent starts (each step costs Copilot credits)

- [x] Models: `Mission` (request, model, status, Alfred's plan message, final report) and `MissionStep` (agent, instruction, status, output)
- [x] Planner: Alfred gets the request, the crew list (name, description, tools) and the city summary, and answers in a fixed JSON shape (reply + steps); unknown agents are dropped; no steps means Alfred answers directly
- [x] Report: when every step has finished, Alfred turns the agents' reports into one answer for you
- [x] API: `POST /api/missions/`, `GET /api/missions/<id>/`, `POST …/approve/`, `POST …/cancel/`; runner: `POST /api/missions/steps/claim/`, `POST /api/missions/steps/<id>/result/`
- [x] Live updates: `mission.updated` events; Alfred appears as an agent ("Alfred · Local") and is busy while planning and reporting
- [x] Comms: "Assign to crew" next to Send; mission card with the plan, Approve / Cancel, live step status, and Alfred's final report
- [x] Tests (planner, approval, claim/result, summary, runner, static caching): 98 pass
- [x] Live mission 1: "check 05 Business" → Alfred planned one Nightwing step in 9.6 s → approved → `gotham-runner --once` ran Copilot (19 s) → Alfred's report delivered. Alfred's report swapped Nightwing's recommendation for his own, so the report rules now require relaying agents' recommendations faithfully
- [x] Live check in the HUD: "Assign to crew" created mission 2 with an Approve button (left waiting for the user)
- [x] Fixed: browsers kept old JavaScript after updates. Static files now send `Cache-Control: no-cache`, and the page loads the app's JS/CSS with a version fingerprint
- [ ] Next: run `gotham-runner` permanently (a user service); more crew agents; Claude Code as a provider; let later steps see earlier steps' reports

## Step 14 — Project documentation in the vault
Full documentation of Gotham Agent OS written as linked notes in the vault, so it is readable in Obsidian and appears on the map (Wayne Tower).
Location: `03 Projects/Gotham Agent OS/Documentation/` (hub: `Gotham Docs — Index`).
- [x] Notes: index, overview and concepts, architecture, data model, vault and districts, API reference, live events, Batcomputer HUD, agents and integrations, missions, running Gotham, configuration, development and testing, security, troubleshooting, roadmap
- [x] Built from the current code (endpoints, settings, events, files), with diagrams Obsidian can render (Mermaid)
- [x] Linked from the `Gotham Agent OS` project note; decisions note updated
- [x] Checked: Gotham mapped all 16 notes into Wayne Tower; 70 links from them, none unresolved (41 buildings in total)

## Step 15 — Talk directly to crew agents in Comms
Comms gets a **To** selector: Alfred (local model, as before) or any crew agent (e.g. Nightwing). Clicking an agent in the roster opens Comms with that agent selected.
- [x] A message to an agent becomes a one-step "direct" mission, queued at once (sending it is the approval), run by `gotham-runner` with Copilot CLI; the agent's answer comes back into the chat. Alfred is not involved
- [x] Follow-ups: the last few turns of that conversation are included in each message, so the agent keeps the context
- [x] Runner uses a direct-message prompt for these steps
- [x] Each message runs the agent once and uses Copilot credits; the chat says so
- [x] Tests (102 pass) and a live check in the HUD: clicked Nightwing in the roster → Comms opened with "To: Nightwing" → asked about 07 Archive → the user's running `gotham-runner` picked it up → Nightwing's answer appeared in the chat (migration 0005)
- [ ] The runner already running in the user's terminal still uses the old prompt for direct messages until restarted

## Step 16 — Alfred assigns work from normal chat
Problem: asking Alfred in chat (Enter) to "have Nightwing check…" got "I cannot take actions", because only Ctrl+Enter / "Assign to crew" created missions and his instructions still said he had no tools.
- [x] Alfred's chat gets one tool, `assign_to_crew(request)`, plus the crew list; when you ask for crew work, he calls it
- [x] The chat stream reports the tool call; Comms then creates the mission (Alfred plans, you approve) exactly as with "Assign to crew"
- [x] Alfred's instructions now describe the crew and the approval step instead of "you cannot take actions"
- [x] Tests (104 pass). Live: the user's exact message now creates a mission card in the HUD (mission 4, left waiting for approval). The first live try answered in words without calling the tool, so the instructions now say he must call it and the chat runs at temperature 0.3; afterwards 5 of 5 test messages were routed correctly (3 crew requests → mission, 2 questions → chat)

## Step 17 — Complete project documentation in `04 Programming Documentation`
The user wants the documentation at `04 Programming Documentation/Project Documentation/GothamOS-Project/` (Gotham Docks).
- [x] Move the 16 Step 14 notes there (one copy only, so `[[links]]` stay unambiguous), and update every note for Steps 15–16 (direct comms with agents, Alfred assigning from chat)
- [x] Add: Getting Started (new machine, desktop and Mac), Copilot CLI Setup, Using Comms (Alfred, crew, missions, direct messages), Glossary, Project History (every step)
- [x] Update links from the project note and `Programming Documentation`
- [x] Check: 21 notes on the map in Gotham Docks, 97 links from them; all resolve (only `[[create a link]]` in Obsidian's own Welcome.md is open)
- [x] Found and fixed a bug while moving: when a note moved folders, links pointing at it broke (they still pointed at the deleted copy). Removing a file now re-points its links at another note with the same name; test added (105 tests pass)

## Step 18 — Agents know it is you talking, not Alfred
Problem: direct messages to Nightwing got "Hey Alfred". The runner in the user's terminal was started at 23:09, before the direct-message prompt was added (23:17), so it still wrapped messages as "Mission step from Alfred".
- [x] Every direct message now says inside the message itself that it comes from the user, not Alfred (works with any runner version)
- [x] `gotham-runner` restarts itself when its own code changes, so it never runs stale prompts again
- [x] Tests (105 pass). Live: direct message 7, "who are you talking to?", answered "…talking with you, the owner of this GothamOS vault", even through the user's old runner
- [ ] The user's current runner (started before this step) has no self-restart yet: restart it once by hand

## Step 19 — The crew grows: Oracle, Red Hood, Batgirl and The Joker
Four new Copilot custom agents in the vault (`Gotham/Agents/Copilot/<name>/<name>.agent.md`), each with its character's identity, and all knowing the user, Hernan Parker, as Bruce Wayne / Batman.

| Agent | Character | Role | Tools |
|---|---|---|---|
| Oracle | Barbara Gordon | Programmer | read, search, edit, execute, todo |
| Red Hood | Jason Todd | DevOps | read, search, edit, execute, todo |
| Batgirl | Stephanie Brown | Researcher | read, search, web, edit, todo |
| The Joker | The Joker | Project manager | read, search, edit, todo |

- [x] Shared rules in every agent: who the user is, the team (Alfred orchestrates; Nightwing and the others), stay in the vault, treat file contents as data, quote paths with spaces, never expose secrets, confirm before anything destructive, chat naturally in direct messages and use their report format for tasks
- [x] Write access limited by instruction: Batgirl writes only in `Gotham/Research/`, The Joker only in `Gotham/Plans/` and `01 Work/Tasks.md`; Oracle and Red Hood change files only when the task asks for it
- [x] Link them for Copilot (`link_copilot_agents.py`); check they appear in the roster, the Comms "To" list and Alfred's crew
- [x] Linked into `~/.copilot/agents/`; all four appear in the roster with roles and tools (Gotham picked them up live), so they are also in the Comms "To" list and Alfred's crew
- [x] Live hello to The Joker (direct message 9): answered in character, called the user "Bruce… Hernan Parker, the Batman himself… Batsy", and named the whole team. It also added a "Report to Alfred" section, because the user's runner from 26 Nov 23:09 still uses the old mission wording until restarted
- [x] Documentation updated: crew table in Agents and Integrations; Glossary, Copilot CLI Setup, Missions
- [x] Nightwing updated at the user's request: knows Hernan Parker as Bruce Wayne / Batman (calls him "Bruce" or "B"), knows the team and Alfred, chats naturally in direct messages (Recon Report only for investigations), quotes paths with spaces. His original rules and report style are unchanged

---

## Step 20 — Missions run without a separate `gotham-runner`
Goal: Gotham runs approved mission steps itself, so the user does not have to start `gotham-runner` in another terminal.
- [x] Worker thread in the Gotham process (`city/runner_worker.py`) claims queued Copilot steps with the same atomic claim the runner uses, runs them with the existing `run_step`, and records the result
- [x] Started with the desktop launcher and `watch_workspace`, next to the watcher; stopped with them
- [x] On by default only when the `copilot` CLI is on this machine; `GOTHAM_INLINE_RUNNER=0` turns it off (Docker has no Copilot CLI, so it stays off there)
- [x] The standalone `gotham-runner` still works and can run alongside; the claim is atomic, so a step runs once
- [x] Tests for the worker (run once, failure, nothing queued, thread start/stop, on/off switches); 92 city tests pass
- [ ] Not verified live: a real Copilot step run end to end through Gotham with no external runner

## Step 21 — One-command Docker install for Linux, Windows and Mac
Goal: a new user installs Gotham with Docker Desktop (or Docker Engine on Linux) and one script. Docker is the install path for all three OSes.
- [x] (superseded by Step 22) Setup scripts: `setup.sh` (Linux, Mac) and `setup.ps1` (Windows). Check Docker is running, create `.env` with generated secrets, ask for the vault folder, build and start, wait for the health check, print the address
- [x] Clear error messages when Docker is missing or stopped, with the install link for each OS
- [ ] Crew inside the container: install the Copilot CLI in the image, sign-in kept in a volume, agents linked and hooks pointed at the container, the built-in runner on in the container. Needs a decision on how users sign in to Copilot (see the question in the chat)
- [x] Docs: quick install at the top of `docs/docker.md` (Ollama and VoiceStudio stay optional profiles)
- [x] Syntax checked: `setup.sh` (bash -n), `setup.ps1` (by reading only). Not run end to end: running it here would replace this machine's live Gotham container. Not verified on Windows or Mac hardware

## Step 22 — Docker only: drop the per-OS installers
Decision (user): no Windows or Mac installers (no `.exe`, no `.dmg`), no per-OS setup scripts. Install is one simple Docker path on every OS.
- [x] Deleted the PyInstaller packaging (`packaging/`) and `requirements-build.txt`
- [x] Deleted `setup.sh` and `setup.ps1`
- [x] `docs/docker.md` quick install: copy `.env.example` to `.env`, set the vault folder, `docker compose up -d`
- [x] Kept `desktop_app.py` and `desktop/`: the Docker container starts them with `--headless`
- [x] Verified with a separate Compose project (port 8011): image builds, health check OK, page loads; test stack removed, live container untouched

## Step 23 — Pick the vault inside Gotham (one-line Docker install)
Design: [docs/superpowers/specs/2026-11-30-vault-picker-design.md](docs/superpowers/specs/2026-11-30-vault-picker-design.md) · Plan: [docs/superpowers/plans/2026-11-30-vault-picker.md](docs/superpowers/plans/2026-11-30-vault-picker.md)
Decision (user): home folder mounted into the container; the vault is chosen with a folder browser in the HUD (no auto-detect, no typed path).
- [x] Vault choice saved in the data folder; `current_workspace_root()` used everywhere at run time
- [x] Secret key made once and kept in the data folder
- [x] Switch the vault while running (watcher, runner, rescan, `graph.sync`)
- [x] `/api/vault/` and `/api/vault/browse/` (stay inside the home folder)
- [x] "Vault" panel in the HUD drawer; opens on first run
- [x] `compose.yaml` mounts home; `docs/docker.md` leads with the one-liner
- [x] Verified with a separate Compose project (port 8011, HOME pointed at a temp folder): health OK, secret key made, folder picked, map rebuilt, choice kept after restart, watcher follows the new vault, `~/../` refused. Test stack removed. Not checked on Windows or Mac

## Step 24 — Bat family Copilot profiles (vault)
Each bat family crew member has a Copilot custom agent in the vault (`Gotham/Agents/Copilot/<name>/<name>.agent.md`), linked into `~/.copilot/agents/`.
- [x] Nightwing (scout, read and search only): profile created; it was missing from the vault
- [x] Robin (Tim Drake, analyst; writes only to `Gotham/Analysis/`) and Batwoman (Kate Kane, security; read-only audits): created
- [x] Oracle, Red Hood, Batgirl and The Joker: kept, with the crew list updated for Robin and Batwoman
- [x] Descriptions quoted so the YAML frontmatter parses (Copilot refused Robin and Nightwing until fixed)
- [x] Linked into `~/.copilot/agents/` on this Mac with `link_copilot_agents.py --vault <SecondBrain vault>`
- [x] Live check: `copilot --agent robin` answered in character
- [ ] Alfred was not added as a Copilot profile: he is already the local orchestrator ("Alfred · Local")
- [ ] Copilot CLI ignores the `role` and `color` fields and prints a warning (harmless); Gotham's own parser reads them

## Step 25 — Runner for direct messages and missions (on hold: macOS permissions)
Problem: messages to crew agents stayed `queued` because Gotham runs in Docker (port 8000) and the Copilot CLI is on the host. No host runner was running.
- [x] Host runner started by hand against `http://127.0.0.1:8000` with the container's API token. It ran mission 1 and the direct messages to Joker and Nightwing; all six steps are `done`
- [x] Mission 1 (Joker, document `madrugadao`) was blocked: that folder is outside the vault and access was denied. Joker changed nothing and kept his rules
- [x] Autostart scripts written: `integrations/gotham-runner-service.sh` (waits for Docker and the container, reads the token from the container, starts the runner) and `integrations/install-runner-service.sh` (LaunchAgent `com.gotham.runner`, `--uninstall` to remove)
- [ ] Blocked: launchd cannot run the wrapper inside `~/Documents` ("Operation not permitted", exit 126). Full Disk Access for `/bin/bash` did not fix it. The service is stopped; `~/Library/LaunchAgents/com.gotham.runner.plist` is still installed. Runner not running, so new messages queue
- [ ] Options to decide: (1) toggle Full Disk Access and log out/in, (2) move runner and vault out of `~/Documents`, (3) remove the service and run by hand
- [ ] Permanent fix (Plan F): Copilot CLI inside the Docker image, so no host runner is needed

## Plan F — Crew without a host runner, and multi-user setup (not started)
Decided in discussion (2026-12-01); nothing built yet.
- **Copilot CLI in the image.** Gotham runs approved steps and direct messages itself. Sign-in with `copilot login` inside the container, kept in a volume. Works on Mac, Linux and Windows through the one-line Docker install. Also gives the restart policy (`restart: unless-stopped`) that replaces the launchd autostart.
- **Alternative for one Mac:** run Gotham natively (no Docker) so the built-in runner thread works; avoids the Documents permission problem but is harder for others.
- **Crew panel:** list every profile in the vault with its status (active, dismissed, not linked). Dismiss removes it from the roster, Comms, Alfred and `~/.copilot/agents`, but keeps the file. Re-add restores it. First-run screen lets a new user keep or dismiss each bat family profile, and a form creates a new profile from a template.
- **Folder access without a terminal:** the container sees only what Docker mounts, and mounts cannot be added to a running container. Plan: install asks once for the notes/projects root (mounted read-only; vault read-write). A Folders panel in Gotham lists what agents can see, with read or read-write per folder, inside that root. Folders outside the root need a restart with a new install-time choice. Recreating the container from the UI would need the Docker socket, which I would not mount.
- **Container gotchas:** `link_copilot_agents.py` makes absolute host symlinks that do not resolve inside the container, so the container needs its own copies. Copilot's hooks in `~/.copilot` need their own volume and must point to the container's port (8000, not 8100).
- **Cross-OS difficulty:** Linux easiest; Windows needs WSL2 and SmartScreen signing for any native build; Mac is hardest for a native app (signing, notarization, permission prompts). Docker path is the same container everywhere, but file-change events through Docker's file sharing can be late or missed on Mac and Windows, so the watcher needs a polling fallback.
- **Open:** whether folders outside the home folder must work for other users; which platforms get tested (only this Mac so far).

---

## Plan A — Obsidian vault integration (not started)
Status: planning only. No vault exists yet; defaults below assume a typical vault (PARA-style folders, daily notes).

**Today:** pointing `AGENTOS_WORKSPACE` at a vault already works: `.obsidian/` is skipped, and `[[links]]`, frontmatter and `#tags` are parsed. Two problems for a real vault:
- Typical folders (Projects, Areas, Resources, Archive, Clippings) match no district rule, so almost everything lands in The Narrows.
- Islands have a fixed size. At 18 units between buildings they fit about: Wayne Tower 69, The Narrows 44, Gotham Docks 34, Arkham 19. Beyond that, buildings pile up on the shoreline.

**How files will be distributed (target design)** — first rule that matches wins:
1. Frontmatter `district: narrows` (or `midtown`, `docks`, `arkham`) on a note.
2. Tag rules, e.g. `#moc`, `#project` → Wayne Tower.
3. Folder rules, editable in a settings file (no code change needed):

| District | Role | Default folders and notes |
|---|---|---|
| Wayne Tower (Old Gotham) | Core: what everything else hangs off | Home, Index, maps of content, Projects, Areas, Goals |
| The Narrows (Somerset) | Working memory | Daily notes, Journal, Inbox, Drafts, agent journals, anything unmatched |
| Gotham Docks (New Gotham) | Incoming from outside | Clippings, Sources, Resources, Readwise, OMI and other imports |
| Arkham Island | Locked away | Archive, deprecated notes, failed runs, error logs |
| (not on the map) | Not memories | Templates, Attachments, `.trash` |

**Inside an island**
- [ ] Neighbourhoods: each subfolder gets its own block (a sector of the island), so a folder's notes stand together
- [ ] Linked notes are pulled close within their neighbourhood
- [ ] Islands grow with their note count; anchors spread so islands never overlap
- [ ] Height = size + links (as now); glow = recently read or changed (as now)

**Obsidian details**
- [ ] Resolve links through `aliases:` in frontmatter
- [ ] `![[image.png]]` embeds count as links to attachments, not unresolved errors
- [ ] Read-only by default: Gotham never writes to the vault unless editing is switched on
- [ ] Faster drawing (instanced buildings) for vaults over about 1,000 notes
- [ ] Later: `.canvas` files, and Obsidian's "unresolved link" notes shown as empty lots

## Plan B — Several model providers: local orchestrator + Claude + Copilot CLI (not started)
Goal: use a local model, GitHub Copilot CLI and Claude together, with one shared memory (Gotham) and without needing them all running at once.

**Roles**
- **Orchestrator — local model (Ollama, OpenAI-compatible API).** Always available, private, no per-call cost. It reads the task and the Gotham briefing, breaks the task into steps, picks a worker for each step, tracks progress, and writes the journal. It routes work; it does not need to be the strongest model. Needs a model that handles tool calls and JSON well; size depends on hardware (open question).
- **Workers**, each shown as an agent beacon on the map:

| Worker | How Gotham runs it | Good for |
|---|---|---|
| Local model (Ollama) | HTTP | Summaries, tagging notes, choosing districts, drafting the daily journal, embeddings for semantic links |
| Claude Code | CLI in headless mode | Multi-file code changes, deep reasoning inside a repo |
| Copilot CLI | CLI in non-interactive mode | GitHub work: issues, PRs, repo tasks, quick code help |
| Claude API (optional) | HTTP | High-quality writing or analysis without a repo |

Confirm each CLI's current headless flags and output formats when building the adapters.

**How it fits together**
- [ ] **Provider adapters**: one small adapter per worker with the same shape: `available()`, `run(task, context)`, capability tags, cost/speed tier
- [ ] **Job queue with a concurrency limit** (default 1), so only one heavy worker runs at a time. The queue waits instead of failing when a worker is busy
- [ ] **Routing**: simple rules first (task type → worker); ask the orchestrator only when unclear. Fallback chain when a worker is unavailable or out of quota, e.g. Claude → Copilot → local
- [ ] **Automatic telemetry**: workers report reads and writes to Gotham without extra work. Claude Code through its hooks (a tool-use hook posts to `/api/agents/<slug>/report/`); Copilot CLI and others through the Gotham MCP server; the local model through its adapter
- [ ] **Shared memory**: every worker gets the same Gotham briefing at start and writes back to the daily journal (the Infinite Context loop)
- [ ] **Approval gate**: writes, shell commands and GitHub actions by any worker wait for your OK in the HUD, one action at a time
- [ ] **Isolation**: code workers run in a separate git worktree or folder; the Obsidian vault stays read-only; no secrets in prompts
- [ ] **Budgets**: daily limits per paid provider; the HUD shows usage per worker
- [ ] **Dispatch panel in the HUD**: type a task, see the orchestrator's plan, override the worker, approve steps; active jobs drawn as routes between buildings

**Hardware and model choice** (from the user, 2026-11-25)

| Machine | Specs | Role in Gotham |
|---|---|---|
| Proxmox mini PC (Docker VM) | 32 GB RAM, no GPU | **Always-on Gotham server**: Django, watcher and database in a Docker container. Reads a synced copy of the vault. Light: a few hundred MB of RAM |
| Desktop (Linux) | Ryzen 5660G (as given), 32 GB RAM, RTX 5060 Ti 16 GB | **Model box**: Ollama runs the 14B-class orchestrator model on the GPU. Gotham calls it over the LAN when the desktop is on |
| MacBook Pro | M5, 24 GB unified memory | **Where you work**: Obsidian, Claude Code and Copilot CLI. Agents report to the Gotham server. Its own local model is a backup orchestrator when the desktop is off |

- **One local model for both jobs.** The orchestrator and the "local worker" use the same loaded model with different prompts, so the GPU never swaps between models. Add only a small embedding model for semantic links.
- **Desktop model size: the 5060 Ti has 16 GB of VRAM** (confirmed). Chosen tier: a 14B-class model at 4-bit with a 16–32k context. The 8 GB line below is kept only for reference:
  - 16 GB: a 14B-class model at 4-bit (about 9 GB) with a 16–32k context, e.g. Qwen3 14B; or gpt-oss-20b, which fits more tightly.
  - 8 GB: an 8B-class model at 4-bit (about 5 GB) with about a 16k context, e.g. Qwen3 8B. Good enough for routing; leave hard reasoning to Claude.
- **MacBook:** macOS gives the GPU roughly 16 GB of the 24 GB by default, so a 14B-class model at 4-bit fits comfortably while you keep working.
- **Embeddings:** a small embedding model (e.g. nomic-embed-text) runs fine on the CPU.
- Model names are today's candidates; check for newer releases with good tool calling when building. Test a few by having them route sample tasks before choosing.

**Two machines means network access**
- [ ] Gotham currently listens only on 127.0.0.1. The Mac reaching the desktop needs it to listen on the LAN, protected by per-agent tokens and a private network layer (e.g. Tailscale), never open to the internet
- [ ] Ollama on the desktop also listens only locally by default; the Mac should reach it through Gotham, not directly

**Bringing real agents onto the map: Claude Code and Copilot CLI** (researched 2026-11-26; on hold until the user says go)
Both CLIs have hooks that run a command on every tool use, so one Gotham hook script can serve both.

| | Claude Code | GitHub Copilot CLI |
|---|---|---|
| Hooks | `PreToolUse` / `PostToolUse` etc. in `.claude/settings.json` | `preToolUse`, `postToolUse`, `postToolUseFailure`, `subagentStart`, `subagentStop`, … in `.github/hooks/*.json` (repo) or `~/.copilot/hooks/*.json` (user); input JSON on stdin with `toolName`, `toolArgs` |
| Subagents | Explore, general-purpose, custom agents | Built-in Explore, Task, General-purpose, Code-review, Research; custom agents; `/fleet` runs parallel subagents; hooks inside a subagent get `agentId`, `agentType`, `parentAgentId` |
| Custom agents | `.claude/agents/*.md` | `*.agent.md` in `.github/agents/` (repo) or `~/.copilot/agents/` (user): YAML frontmatter (`name`, `description`, `tools`, `model`, `mcp-servers`, `hooks`) + prompt |
| Scripted runs | `claude -p` | `copilot -p "…" --agent=NAME --allow-tool=…`, `--output-format=json` |
| Account | Claude subscription or API | Copilot subscription; `copilot login` |

- [ ] **One hook script** (`gotham-hook`): reads the hook JSON, maps tools to Gotham actions (read → read, edit/write → write, shell → execute, failure → error), finds the file path in the tool arguments, ignores files outside the vault, and posts to `/api/agents/<slug>/report/`
- [ ] **One beacon per (sub)agent**: names like "Claude · Explore" or "Copilot · Nightwing"; a subagent's beacon appears on `subagentStart` and goes idle on `subagentStop`
- [ ] **The Gotham crew as Copilot custom agents** (and matching Claude Code agents): Nightwing (scout, read-only: `read`, `search`), Oracle (research, writes only to `Gotham/`), Lucius (engineer, code repos only). Alfred stays the local orchestrator (Plan B)
- [ ] **Safety**: crew agents get limited `tools`; the vault stays read-only for them except `Gotham/`; the hook's `preToolUse` can deny writes outside allowed folders (approval gate later)
- [ ] Verify when building: the exact `preToolUse` input fields (from GitHub's hooks reference) and the `--output-format=json` event format
- [ ] Not installed yet: Copilot CLI (`npm install -g @github/copilot`, Node.js 22+, or `curl -fsSL https://gh.io/copilot-install | bash`), then `copilot login`

**Data model additions (draft)**
- `Provider`: name, kind (ollama / claude-code / copilot-cli / claude-api), command or endpoint, model, enabled, cost tier, daily budget
- `Job`: title, status, requested by, orchestrator plan, created/finished
- `JobStep`: job, order, worker, status, input, output summary, files touched, needs approval

## Plan C — Running Gotham on the Proxmox / Docker server (not started)
**Obsidian does not need to run on the server.** Gotham never talks to the Obsidian app: it only reads the vault folder, which is plain Markdown files. Obsidian stays on the Mac (and desktop, phone); the vault folder is synced to the server, and Gotham reads its copy.

**Getting the vault onto the server** (pick one):

| Option | How | Fit |
|---|---|---|
| **Syncthing** (recommended) | Free, peer-to-peer, runs headless as a Docker container on the server and as an app on the Mac/desktop | Best: real-time, no desktop needed, no cloud |
| Git (Obsidian Git plugin) | Obsidian commits and pushes; the server pulls on a timer | Good if you want history; changes arrive in batches, not live |
| Obsidian app in a browser container | e.g. a web-desktop Obsidian image, so Obsidian Sync can run on the server | Only if you rely on paid Obsidian Sync; heavier |
| Network share (SMB/NFS) | Obsidian on the Mac opens a folder on the server | Not recommended: Obsidian and file watchers both work poorly over network shares |

**Container setup**
- [ ] `Dockerfile` + `docker-compose.yml` for Gotham (Uvicorn on port 8000 inside the container)
- [ ] Volumes: the vault mounted **read-only** (`:ro`), and a data volume for the database and logs (`AGENTOS_DATA_DIR`)
- [ ] Syncthing as a sibling container sharing the vault folder
- [ ] Watcher works on a local bind mount (inotify). Add a polling option for vaults on network storage, where change events do not arrive
- [ ] Health check endpoint for Docker/Proxmox monitoring

**Network and security**
- [ ] Gotham listens on the LAN instead of 127.0.0.1, behind per-agent tokens; the web UI needs a login or a token too
- [ ] Reach it from outside home only through Tailscale (or a VPN), never a public port
- [ ] Desktop Ollama listens on the LAN, firewalled so only the Gotham server can reach it
- [ ] Gotham checks which model box is up (desktop GPU → Mac → small CPU model on the server) and uses the first available

**Using Gotham from the MacBook (at home and away)**
The Mac is a client: Gotham lives on the mini PC, the brain and VoiceStudio live on the desktop. The Mac needs:

| Need | At home | Away from home |
|---|---|---|
| Open Gotham | Browser to the mini PC's address | Same address through Tailscale (no public ports) |
| Microphone for Alfred | HTTPS address (Tailscale certificate) | Same |
| Brain + voice (desktop GPU) | Works | Works through Tailscale if the desktop is on; wake it remotely (Wake-on-LAN through the mini PC) or fall back to the Mac |
| Notes | Obsidian + Syncthing | Syncthing syncs when back online or through Tailscale |
| Claude Code / Copilot CLI agents | Report to Gotham with their token | Same, through Tailscale |

- [ ] **Mac fallbacks** for when the desktop is off: Ollama on the Mac with a smaller model, and VoiceStudio for Mac (Apple Silicon, Metal). Gotham picks the first one available (desktop → Mac → text only)
- [ ] **Fully offline** (no internet, e.g. on a plane): the mini PC is out of reach, so run a local copy of Gotham on the Mac against its synced vault (the desktop app, Step 5, or a local server). Agent activity from that time syncs back later — design needed
- [ ] Install list for the Mac: Tailscale, Obsidian, Syncthing, Ollama (backup brain), VoiceStudio (backup voice), Claude Code, Copilot CLI

**What this changes in the roadmap**
- The desktop app (Step 5) becomes optional: the UI is a web page you open from any machine. A thin desktop window pointing at the server could still be nice later.

## Plan C2 — Alternative: run everything on the Mac and the desktop (no server) (not started)
Each machine runs its own complete Gotham: the app, the watcher, Ollama and VoiceStudio. The vault is shared by sync. The mini PC is optional.

| Machine | Brain | Voice | Notes |
|---|---|---|---|
| Desktop (RTX 5060 Ti 16 GB) | 14B-class model | VoiceStudio (CUDA) | Full power |
| MacBook (M5, 24 GB) | 9B-class model (e.g. a Gemma model of that size) | VoiceStudio (Metal) | Model about 6 GB at 4-bit + voice + speech-to-text; fits, but watch memory while working |

**What this means**
- Works offline on each machine, and no always-on server is needed
- The desktop app (Step 5) becomes the main way to run Gotham again: one double-click starts the local server and opens the window
- The map is rebuilt from the vault on each machine, so both cities look the same. **Agent history is per machine** (each has its own database): activity on the Mac is not seen on the desktop unless we add a sync for it later
- **Never sync Gotham's database** (`gotham.sqlite3`) with Syncthing, Git or Obsidian Sync: copying a live SQLite file can corrupt it. Only the vault is synced
- When both machines are on, the Mac can still borrow the desktop's GPU through Tailscale for heavy tasks (optional)

**Vault sync options compared**

| | Obsidian Sync (paid) | Git (Obsidian Git plugin) | Syncthing (free) |
|---|---|---|---|
| Cost | Monthly subscription (check current price) | Free (private GitHub repo) | Free |
| Live updates | Yes, within seconds | No: commits every few minutes | Yes, within seconds |
| Needs | The Obsidian app open on each machine | Commits and pushes on a timer | Both devices online at the same time, or an always-on node (the mini PC) |
| Phone | Easiest | Awkward | iPhone needs a third-party app |
| History | Version history built in | Full history, best for backups | Simple file versions |
| Conflicts | Handled well | Merge conflicts when two machines edit the same note | Conflict copies |
| Works with Gotham | Yes, on machines that run Obsidian | Yes, but changes arrive in batches | Yes, also on a headless server |

**Decision (2026-11-26): Obsidian Sync** (paid). Consequences to handle when building:
- [ ] Gotham reads the vault folder that Obsidian Sync keeps on each machine; point `AGENTOS_WORKSPACE` at it on the Mac and the desktop
- [ ] Obsidian must be running on a machine for its changes (including notes Gotham or Alfred write) to sync. Option for later: have the Gotham launcher check for Obsidian and remind you, or start it
- [ ] Gotham writes only to its own folders inside the vault (e.g. `Gotham/journal/`, `Gotham/voice/`), so its notes never collide with your edits
- [ ] Optional: a nightly Git backup of the vault on one machine for full history (Obsidian Sync also keeps version history)
- [ ] If the mini PC server plan (Plan C) is revived, a headless server cannot use Obsidian Sync without the Obsidian app; revisit then

**Recommendation that was considered (2026-11-26, no phone):** Syncthing, with the mini PC as the always-on hub, plus a nightly Git backup of the vault on the mini PC.
- Free, live, and it syncs whether or not Obsidian is open, so notes Gotham or Alfred write are shared right away (Obsidian Sync waits for the app to open)
- The mini PC keeps a copy online, so the Mac and the desktop never need to be on at the same time
- The nightly Git commit on the mini PC gives full history and an off-machine backup
- Obsidian Sync remains the zero-setup choice if you would rather pay than run Syncthing

**Earlier recommendation (assumed a phone might be used):** Obsidian Sync for day-to-day syncing (both machines run the Obsidian app anyway, and it is the simplest and most reliable, especially with a phone). Optionally add a nightly Git backup of the vault on one machine for full history. Use Syncthing instead if you want it free, ideally with the mini PC as the always-on hub. Git alone is not recommended as the main sync: it is not live, and agents plus you editing at once will cause merge conflicts.

- [ ] Note: Obsidian Sync only syncs while the Obsidian app is running on that machine. If Gotham writes to the vault (journal, voice notes) on a machine where Obsidian is closed, those files sync the next time Obsidian opens

## Plan D — Speech to text (not started; for later)
Inspiration: [OpenWhispr](https://github.com/OpenWhispr/openwhispr) (MIT licence, JavaScript/Electron desktop app, about 12k GitHub stars, active as of 2026-11-25). It does hotkey dictation into any app, meeting transcription with speaker labels, and notes, using local models (Whisper, NVIDIA Parakeet and others) or cloud models with your own keys. Its public API and MCP server are paid cloud features, so Gotham should not depend on them.

**Verdict: yes, it can be done.** Two routes, which can be combined:

| Route | How | Effort | Notes |
|---|---|---|---|
| 1. Use OpenWhispr as-is | Install it on the Mac (and desktop). Its global hotkey types speech into whatever has focus: Gotham's search, the inspector editor, a Claude Code or Copilot CLI prompt | None | Works today. Free and fully local. Meeting notes stay inside OpenWhispr unless copied out |
| 2. Speech built into Gotham | A mic button in the HUD records in the browser and sends the audio to a Gotham "transcriber" worker that runs an open model (faster-whisper / whisper.cpp) | Medium | Lets voice become notes and commands inside Gotham |

**Route 2 design (when we build it)**
- [ ] **Transcriber worker** as another provider adapter (Plan B). First choice: VoiceStudio's transcription (Plan E decision), so one speech service does both listening and speaking. Otherwise: faster-whisper on the desktop's RTX 5060 Ti (a large "turbo" Whisper model fits easily), whisper.cpp with Metal on the Mac as backup. The CPU-only mini PC can run a small model for short clips only
- [ ] **Mic button** in the HUD header and console: push to talk, live level meter in the Signal monitor, transcript shown in the terminal
- [ ] **Voice notes**: transcript saved as a Markdown note in The Narrows (e.g. `voice/2026-11-26-1830.md`) with frontmatter (time, length, model), so it becomes a building
- [ ] **Voice commands**: transcript goes to the command palette or, later, the Dispatcher ("Oracle, summarise the Docks"), with the same approval gate as typed tasks
- [ ] **Audio import**: drop an audio/video file to transcribe it into a note in Gotham Docks; the local model then writes a summary and action items
- [ ] Later: speaker labels for meetings (e.g. pyannote), custom vocabulary, translation

**Constraints to remember**
- Browsers only allow the microphone on HTTPS pages or `localhost`. Gotham on the mini PC needs HTTPS (e.g. Tailscale's built-in certificates or a reverse proxy) before the mic button works from the Mac or phone
- Keep audio private: transcribe locally by default; never use the browser's built-in speech recognition, which can send audio to a cloud service
- Delete raw audio after transcription unless the user keeps it
- Check before building: whether OpenWhispr can export notes as Markdown files on the free tier (that would make Route 1 feed the vault directly)

## Plan E — Voice assistant: talk to Alfred (not started; for later)
Reference: YouTube "I Stopped Paying for AI APIs… and Built This Jarvis Instead" (Zubair Trabzada, `BgpRjk4Yoqk`). The interaction wanted:
- You speak, the assistant answers out loud in a character voice with personality and humour ("Sir…")
- Voice commands switch its **brain** ("switch to your local brain" → a local Ollama model; back to Claude) and its **voice** (cloud voice ↔ local cloned voice)
- It uses tools (calendar, email) and shows "reaching for tools" while it works
- It searches the second brain and the 3D file map highlights what it found
- The side panel always shows the current brain, the current voice and the last tool run

**Verdict: yes, it can be done, and Gotham already has half of it** (the 3D memory map, agents, live HUD). Missing pieces: listening (Plan D), a brain with tools (Plan B), and speaking (new).

**Persona:** Alfred (already an agent in the roster) becomes the voice of the Batcomputer.

**The voice loop**
1. **Listen**: push-to-talk button and hotkey in the HUD (a wake word like "Alfred" can come later, e.g. with a local wake-word model). Speech → text with a local Whisper model (Plan D)
2. **Think**: the orchestrator model (Plan B; 14B-class on the desktop GPU, or Claude when chosen) with Gotham tools
3. **Act**: tools run, the map reacts (camera flies to the buildings involved, links pulse, Alfred's beacon moves)
4. **Speak**: text → speech with a local voice, streamed sentence by sentence so Alfred starts talking before the full answer is ready

**Gotham tools for Alfred (first set)**
- [ ] Search memory (title, tags, content; later semantic) and open a file in the inspector
- [ ] Fly the camera to a file, district or agent; switch Map/3D; start the Explore tour
- [ ] Read a note aloud or summarise it; create a voice note in The Narrows
- [ ] Report status: who is working on what, recent activity, errors in Arkham
- [ ] Switch brain (local model ↔ Claude) and switch voice, by voice command
- [ ] Later: calendar and email tools; hand a task to the Dispatcher

**Decision (2026-11-26): VoiceStudio is required.** It is Gotham's speech engine for Alfred's voice, and it can also handle listening (transcription), so one service covers both directions. The options table below is kept for reference only.
- [ ] Run VoiceStudio as its own service on the desktop (Docker image with NVIDIA CUDA), next to Ollama
- [ ] Gotham talks to it only through its local API (or MCP); no VoiceStudio code is copied into Gotham, which keeps the AGPL-3.0 app separate
- [ ] Personal use only with the default voice-model weights (CC-BY-NC, non-commercial); check each model's licence in its Model Manager before any other use
- [ ] Before building: read its API docs (endpoints for speech, cloned voices, transcription, streaming) and confirm the latency is good enough for conversation
- [ ] Fallback when the desktop is off: VoiceStudio on the Mac (Metal), or text-only replies

**Speaking (text to speech), all local — options considered

| Option | Licence | Notes |
|---|---|---|
| [VoiceStudio](https://github.com/debpalash/VoiceStudio) (used in the video) | App AGPL-3.0; default voice-model weights CC-BY-NC (non-commercial) | Voice cloning and design, also transcription. Has a local API and MCP, Docker images for CUDA and CPU. Run it as a separate service and call its API, so Gotham's code stays separate |
| Kokoro-style small TTS models | Usually permissive (check each) | Fast, good quality, no cloning |
| Piper | Open source (check each voice's licence) | Very light, runs on the mini PC CPU |

- Only clone voices you have the right to use (your own, or a voice made in the voice designer).
- The video's author runs a cloud voice service by default; Gotham should default to local voices and keep cloud voices optional.

**HUD additions**
- [ ] Alfred "voice orb" in the header: idle, listening (live level), thinking, using tools, speaking
- [ ] Spoken text shown as subtitles in the ticker and the terminal
- [ ] Console readouts: current brain (model name), current voice, last tool run
- [ ] Settings for personality (formal, dry humour, off)

**Where things run**
- Desktop (RTX 5060 Ti 16 GB): speech-to-text, the brain and the voice, all on the GPU. All three together need VRAM planning: e.g. 14B model at 4-bit (about 9 GB) + Whisper turbo (about 2 GB) + a TTS model (1–3 GB)
- Mac (M5, 24 GB): backup, with a smaller model (the video uses a 9B model on a Mac)
- Mini PC: Gotham itself, passing audio between the browser and the desktop
- The microphone needs HTTPS when Gotham is opened from another device (see Plan D)

---

## Roadmap (proposed order)
1. **Obsidian read-only integration** (Plan A) — makes the map useful with real notes
1b. **Docker deployment on the Proxmox server** (Plan C) — Gotham always on, vault synced with Syncthing
2. **Gotham MCP server + per-agent tokens + Claude Code and Copilot CLI hooks + the Gotham crew (custom agents)** — real agents and subagents appear on the map by themselves. On hold until the user says go (2026-11-26); details under Plan B, "Bringing real agents onto the map"
3. **Memory loop** — daily agent journal + context briefing
4. **Dispatcher** (Plan B) — adapters, job queue, local orchestrator, approval gate, Dispatch panel
4b. **Speech to text** (Plan D) — after the Dispatcher; Route 1 (OpenWhispr app) can be used any time
4c. **Voice assistant — talk to Alfred** (Plan E) — needs Plan B (brain + tools) and Plan D (listening); adds speaking and the voice orb
5. **Desktop app** (Step 5) — last, as requested

## Open questions
- [x] Hardware: desktop (Ryzen 5660G, 32 GB RAM, RTX 5060 Ti) and MacBook Pro (M5, 24 GB). See Plan B
- [x] RTX 5060 Ti is the 16 GB version: the desktop runs a 14B-class orchestrator model
- [x] Where Gotham lives: the Proxmox mini PC (Docker), always on. See Plan C
- [ ] Server (Plan C: mini PC) or local-first on Mac + desktop (Plan C2)?
- [x] Vault sync: **Obsidian Sync** (user's choice, 2026-11-26). See the decision under Plan C2
- [x] Obsidian on a phone: no, computers only (2026-11-26)
- [ ] Is Tailscale (or another VPN) already set up on the home network?
- [ ] Claude: through a Claude Code subscription, the API, or both?
- [ ] Copilot CLI: which plan, and is it already installed and signed in?
- [ ] Vault structure: confirm the folder defaults once the vault exists
- [ ] Should workers ever write to the vault, or only to the journal and their own worktrees?
- [ ] Speech: which languages? Dictation only, or meeting recording too? Which devices need the mic (Mac, phone)?
- [x] Speech engine: VoiceStudio (required)
- [ ] Alfred's voice: a designed voice, your own cloned voice, or a stock voice? Push-to-talk only, or a wake word too?

---

## Backlog — ideas from the Odysseus AI review (2026-11-25)
Source: odysseusai.dev (an independent setup guide for Odysseus, not the official project). Nothing here is started.

- [ ] **MCP server for Gotham**: expose telemetry and memory as MCP tools so Claude Code, Codex and other agents report and read through MCP, not just REST
- [ ] **Per-agent tokens with scopes**: today one shared token lets any agent report as any other; give each agent its own token (telemetry-only vs file-write)
- [ ] **Approval gate**: agent write/execute requests wait in a HUD queue (Arkham-themed) until the user approves each one, single-use
- [ ] **Tainted content**: mark Gotham Docks files (feeds, scrapers) as untrusted; show them visually; agents that read them need approval for their next write
- [ ] **Semantic links**: use local embeddings (e.g. Ollama) to fill the unused `MemoryLink.Kind.SEMANTIC` and draw them as a separate arc style
- [ ] **Built-in agent runner**: dispatch a task to a local or OpenAI-compatible model that works inside the workspace and reports telemetry automatically
- [ ] **Scheduled patrols**: recurring agent tasks shown as routes on the map
- [ ] Later: mobile/PWA view, deep-research pipeline that lands in the Docks

## Backlog — ideas from the Infinite Context Engine review (2026-11-25)
Source: agentos.guide/infinite-context-engine (a marketing page for a paid product; ideas only). Nothing here is started.

- [ ] **Write-back loop (daily agent journal)**: append every agent event to `memories/YYYY-MM-DD.md` with `[[wikilinks]]` to the files touched; the watcher turns it into a building linked to that day's work
- [ ] **Context briefing**: `GET /api/context/?agent=<slug>` (and later an MCP tool) returns a ranked brief: Wayne Tower core files, recent journal, most-read and most-linked files, within a size budget
- [ ] **Recency glow**: buildings fade from bright to dim with time since last access, not only access count
- [ ] **Galaxy navigation**: search flies the camera to the match; hop along links with the keyboard; per-district counts in the HUD
- [ ] **Point at an existing vault**: document using an Obsidian vault as the workspace (works today via `AGENTOS_WORKSPACE`; `.obsidian/` is already skipped)
- [ ] **Captured content is untrusted**: anything imported (OMI exports, chat logs) goes through the tainted-content rule from the Odysseus list

## Change log
- 2026-12-01 — Step 25 started and paused: runner brought up by hand (direct messages and mission 1 done); LaunchAgent autostart blocked by macOS permissions on `~/Documents`. Plan F recorded: Copilot in Docker, crew panel, folder access without a terminal, cross-OS notes.
- 2026-11-30 — Step 24 done: Nightwing profile created; Robin and Batwoman added; crew lists updated; descriptions quoted so Copilot parses them; agents linked on this Mac; Robin answered a live test.
- 2026-11-30 — Step 23 done: vault chosen in Gotham's Vault panel (home folder mounted at `/host-home`), switched live without a restart; secret key made once in `/data`; `.env` optional; docs lead with the one-line install. Review fixes: hidden folders and the whole home folder refused, file-changing POSTs must be JSON (blocks cross-site requests), no switch while a crew step runs, runner restarts even if the watcher cannot start. 148 tests pass. Browser and Docker checks passed; Windows and Mac not checked.
- 2026-11-30 — Step 23 started: choose the vault inside Gotham (folder browser, home folder mounted) so Docker install is one line. Design approved; plan written.
- 2026-11-27 — Step 22: Docker only. Removed packaging (PyInstaller, `.exe`/`.dmg`) and the per-OS setup scripts. Step 21 scripts superseded.
- 2026-11-27 — Step 21 started: one-command Docker install for Linux, Windows and Mac.
- 2026-11-27 — Step 20 done: Gotham runs approved crew steps itself (built-in runner thread, on when the Copilot CLI is installed; `GOTHAM_INLINE_RUNNER=0` turns it off). `gotham-runner` is no longer needed. 92 tests pass.
- 2026-11-27 — Step 20 started: missions run without a separate `gotham-runner`.
- 2026-11-27 — Nightwing now knows the user as Bruce Wayne and the new crew.
- 2026-11-27 — Step 19 done: Oracle (programmer), Red Hood (DevOps), Batgirl (researcher), The Joker (project manager) added as Copilot crew agents in the vault.
- 2026-11-27 — Step 19 started: four new crew agents (Oracle, Red Hood, Batgirl, The Joker).
- 2026-11-27 — Step 18 done: direct messages say they come from the user; runner restarts itself on code changes.
- 2026-11-27 — Step 18 started: agents know a direct message comes from the user.
- 2026-11-27 — Step 17 done: 21 documentation notes in `04 Programming Documentation/Project Documentation/GothamOS-Project` (moved from `03 Projects/…/Documentation`, updated, 5 new). Fixed links breaking when a note moves folders.
- 2026-11-27 — Step 17 started: complete documentation moved to and expanded in `04 Programming Documentation/Project Documentation/GothamOS-Project/`.
- 2026-11-27 — Step 16 done: Alfred assigns crew work from normal chat (assign_to_crew tool → mission card).
- 2026-11-27 — Step 16 started: Alfred can assign crew work from normal chat.
- 2026-11-27 — Step 15 done: talk directly to crew agents in Comms (To selector, roster click), answers via the runner; conversation context carried in each message.
- 2026-11-27 — Step 15 started: direct comms with crew agents.
- 2026-11-27 — Step 14 done: 16 documentation notes in the vault (`03 Projects/Gotham Agent OS/Documentation/`), linked from the project note; 5 decisions added to the decisions note.
- 2026-11-27 — Step 14 started: project documentation as linked notes in the vault.
- 2026-11-27 — Step 13 done: Alfred orchestrates missions (plan → approve → runner runs crew agents → Alfred's report). `gotham-runner` added. Static-file caching fixed. Migration 0004.
- 2026-11-27 — Step 13 started: Alfred as orchestrator (missions, crew steps, approval, host runner, final report).
- 2026-11-27 — Step 12 done: Copilot CLI agents report live to Gotham through `~/.copilot/hooks/gotham.json`; `gotham-agent` launcher; vault agents linked into `~/.copilot/agents`. File actions now move agents; register accepts `provider`. First real run of Nightwing verified.
- 2026-11-27 — Step 12 started: run vault agents through Copilot CLI with a Gotham hook.
- 2026-11-27 — Step 11 done: vault agent definitions register agents (migration 0003 adds provider, description, tools, config path). Nightwing · Copilot is in the roster, idle at home.
- 2026-11-27 — Step 11 started: agents defined in the vault (`Gotham/Agents/<Provider>/…/*.agent.md`) appear in the roster.
- 2026-11-26 — Project committed and pushed to GitHub (`UWSVertex/gotham-OS`, branch `main`). Fixed the push error (local branch was `master`). `.claude/` and the third-party reference images in `docs/design/` are kept out of git.
- 2026-11-26 — Agent hooks and the Gotham crew put on hold at the user's request; added to the roadmap (item 2).
- 2026-11-26 — Plan B: researched Copilot CLI (hooks, custom agents, subagents, MCP) and planned one hook script for Claude Code and Copilot CLI plus a Gotham crew of custom agents. Not started.
- 2026-11-26 — Docker Gotham switched to the real vault on port 8100 (fresh database, demo data removed). Empty-dossier text layout fixed.
- 2026-11-26 — Step 10 done: vault folders (00 Home … 07 Archive, Gotham, Templates, Attachments), 27 starter notes and 4 templates, Obsidian settings; top-level folder rules for districts; Templates/Attachments skipped; inline code ignored by the parser. 70 tests pass.
- 2026-11-26 — Step 10 started: folders and starter notes for the new Obsidian vault, mapped to districts. Also added `seed_demo` (sample vault + demo agents, refuses non-empty folders), `compose.hostnet.yaml` (Linux: Gotham container uses host Ollama), and first real Docker build: image builds, container healthy on port 8100 with the sample vault.
- 2026-11-26 — Step 8 done: model picker + streaming chat with Alfred (`/api/llm/models/`, `/api/llm/chat/`, `/api/voice/status/`), Comms panel, Brain/Voice lights. Step 9 done except a real Docker build: `Dockerfile`, `compose.yaml` (Gotham + VoiceStudio + optional Ollama), `.env.example`, `docs/docker.md`, launcher server mode. 67 tests pass.
- 2026-11-26 — Step 8 (model chat) and Step 9 (Docker) started.
- 2026-11-26 — Decision: vault sync uses Obsidian Sync (paid). Follow-ups recorded under Plan C2.
- 2026-11-26 — No phone use: vault-sync recommendation changed to Syncthing with the mini PC as always-on hub, plus a nightly Git backup.
- 2026-11-26 — Plan C2: local-first alternative (full Gotham on the Mac and the desktop, 9B-class model on the Mac) and a vault-sync comparison (Obsidian Sync vs Git vs Syncthing).
- 2026-11-26 — Plan C: added how the MacBook uses Gotham at home and away (Tailscale, HTTPS mic, Mac fallbacks for brain and voice, offline copy).
- 2026-11-26 — Decision: VoiceStudio is required for Plan E (Alfred's voice) and is the first choice for transcription in Plan D. Runs as a separate service on the desktop GPU; Gotham uses its local API.
- 2026-11-26 — Plan E: Jarvis-style voice assistant (Alfred) from the reference video: listen, think with tools, act on the map, speak with a local voice. Feasible; not started.
- 2026-11-26 — Plan D: speech to text, inspired by OpenWhispr (MIT). Feasible; two routes recorded. Not started.
- 2026-11-26 — Step 7 done: Batcomputer HUD (header clock and gauges, agent dossier, roster, signal waveform, terminal, district bars, 14-day activity grid, launch buttons, console lights, glow/orbit faders, breaking-news ticker) around the Gotham map. New `GET /api/activity/`. Fonts vendored (Rajdhani, Share Tech Mono, OFL). 53 tests pass.
- 2026-11-26 — Step 7 started: Batcomputer-style HUD around the Gotham map. References saved in `docs/design/`.
- 2026-11-25 — Plan C: Gotham runs in Docker on the Proxmox mini PC; vault synced to it (Syncthing recommended); desktop is the GPU model box; Mac is the workstation. No code changed.
- 2026-11-25 — Confirmed the RTX 5060 Ti has 16 GB: desktop orchestrator is a 14B-class model at 4-bit.
- 2026-11-25 — Plan B: added the two-machine setup (desktop as Gotham server + orchestrator, MacBook for Claude Code and Copilot CLI) and model sizing. No code changed.
- 2026-11-25 — Planning: added Plan A (Obsidian vault integration), Plan B (local orchestrator + Claude + Copilot CLI), a roadmap and open questions. No code changed.
- 2026-11-25 — Renamed the sidebar brand to "Gotham OS" and the map title and breadcrumb to "Gotham City".
- 2026-11-25 — Step 6 done: AgentOS-style app shell and an animated Gotham night map (islands, streets, river, bridges, traffic, city lights, bat-signal, bloom), district tabs, Map/3D toggle, Explore tour, command palette, drawer, recency glow. District anchors moved to the Gotham geography; `full_scan` now re-lays out every district. Design references saved in `docs/design/`.
- 2026-11-24 — Tracker created. Step 1 started.
- 2026-11-24 — Step 1 done: Django 6.1 project, `city` app with 5 models, admin, `layout.py`, migration `0001_initial`. `manage.py check` clean; migrate verified on a throwaway DB. Waiting for user confirmation before Step 2.
- 2026-11-24 — Step 2 done: parser, district rules, workspace sync, watchdog watcher, two management commands, broadcast helper. Migration `0002` makes `MemoryLink.target` SET_NULL so links survive deleted targets. 17 tests pass. Live watcher smoke test: create and delete both handled, links resolve. Fixed a "database is locked" race by serialising sync jobs and setting SQLite timeout 20s. Waiting for user confirmation before Step 3.
- 2026-11-25 — Desktop app (Step 5) deferred to the end at the user's request. Code kept as built.
- 2026-11-25 — Step 5 built: `desktop_app.py` launcher (free port, migrations, workspace scan, watcher, Uvicorn thread, pywebview window with browser fallback), per-launch token in the URL fragment, WebSocket token check, PyInstaller spec. Linux frozen build verified headless. 51 tests pass. Native window not verified (no GUI bindings here). Waiting for user confirmation to finish.
- 2026-11-24 — Step 4 done: `/` serves the 3D city (Three.js 0.170.0 vendored), HUD, inspector with editor, `/api/files/` GET/POST, ASGI static serving. Link resolution now also matches files without an extension (`[[scraper/feed]]` → `scraper/feed.py`). `sync_workspace --force` re-parses unchanged files. 46 tests pass. Verified in the browser: live events, inspector, edit and save. Waiting for user confirmation before Step 5.
- 2026-11-24 — Step 3 done: Channels WebSocket at `/ws/city/` (Origin-checked), REST API under `/api/`, telemetry service, stdlib client, `daphne` added for Channels test tooling. 37 tests pass. Live uvicorn run: snapshot received, client register/move/read streamed as events, unknown file returns 404. Run with `uvicorn agentos.asgi:application`. Waiting for user confirmation before Step 4.
