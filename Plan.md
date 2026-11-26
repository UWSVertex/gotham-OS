# Role & Goal
You are an expert full-stack systems architect, Python/Django engineer, and Three.js/WebGL graphics developer. Help me design and build **Gotham Agent OS**—a self-hosted, desktop-ready multi-agent workspace where AI agents live, collaborate, and navigate a living 3D Gotham City spatial memory map.

# Core Concept & Visual Metaphor
Instead of a traditional flat file tree or generic 2D dashboard, the workspace renders a dark-noir, stylized **3D Gotham City map** (inspired by 3D force-directed node-graph visualizers like Obsidian Galaxy, anchored onto a stylized architectural city layout):
- **Gotham Districts = Knowledge Domains & Folders:**
  - *Wayne Tower (Midtown):* Core system prompts, orchestrator configs, primary memory indexes.
  - *The Narrows:* Scratchpads, raw logs, ephemeral working notes.
  - *Gotham Docks:* External API connectors, web scrapers, incoming data feeds.
  - *Arkham Island:* Quarantined tasks, error logs, failed runs, debugging notes.
- **3D Skyscrapers / Buildings = Memory Files (`.md`, `.json`, `.py`, etc.):**
  - Building height and neon glow intensity scale dynamically with file size, link degree, or recent access frequency.
  - Clicking a building opens a live inspector panel showing file contents, metadata, and connected links.
- **Glowing Neon Data Arcs / Transit Lines = File Links & Dependencies:**
  - Bidirectional wiki-links (`[[filename]]`), file imports, or semantic relationships render as glowing 3D arcs/beams between buildings.
  - When an agent reads, writes, or traverses between files, animated light particles pulse along the corresponding link arc.
- **Active Beacons / Citizens = Autonomous AI Agents:**
  - Each registered agent (e.g., *Oracle*, *Nightwing*, *Alfred*) has a live status (`idle`, `reading`, `writing`, `executing`, `error`) and moves smoothly across the city from building to building as it executes tasks and accesses memory files.

# Target Tech Stack
1. **Backend (Python + Django):**
   - **Django + Django Channels (ASGI via Uvicorn):** Core data models, REST/JSON APIs, and real-time WebSocket event streaming (`agent.moved`, `file.updated`, `link.pulsed`, `graph.sync`).
   - **Database:** SQLite (stored in an OS user-data directory so it packages cleanly for macOS and Windows desktop builds later).
   - **Filesystem Watcher (`watchdog`):** Monitors a local workspace/memory folder in real time, parses Markdown `[[wikilinks]]` and frontmatter tags, assigns files to Gotham districts, and updates the graph database automatically.
2. **Frontend (3D Spatial City & HUD):**
   - **Three.js / `3d-force-graph` (or React + React Three Fiber):** Smooth 60fps 3D orbit/pan/zoom camera controls, dark noir water/island terrain mesh, glowing extruded building nodes, directional link particles, and holographic hover labels.
   - **Tactical Dark-Noir HUD Overlay:** Live agent roster, activity telemetry log, search/filter bar, and a slide-out Markdown/code file viewer & editor.
3. **Desktop Packaging Readiness (macOS `.app`/`.dmg` & Windows `.exe`):**
   - Structure paths, static assets, ports (`127.0.0.1:<free_port>`), and SQLite storage cleanly so the app can be wrapped as a standalone cross-platform desktop app via **pywebview + PyInstaller** or **Tauri (Python sidecar)**.

# Execution Plan — Start Step by Step
Do not dump the entire codebase at once. Let's build this iteratively in clean, runnable milestones:

1. **Step 1 — Project Structure & Data Models:**
   - Propose the clean directory layout for the repo.
   - Write the Django models (`District`, `MemoryNode`, `MemoryLink`, `Agent`, `AgentEvent`) and explain how spatial coordinates and district clustering work.
2. **Step 2 — Filesystem Watcher & Link Parser:**
   - Implement the `watchdog` service and Markdown `[[wikilink]]` / metadata parser that syncs a local folder into SQLite and broadcasts WebSocket updates.
3. **Step 3 — Django Channels WebSocket Consumer & Agent Telemetry API:**
   - Set up ASGI routing, WebSocket consumers, and lightweight REST/Python hooks so external or local agents (e.g., Ollama, OpenAI-compatible scripts, CLI agents) can report their current file location and actions in real time.
4. **Step 4 — 3D Gotham Memory City Frontend & HUD:**
   - Build the interactive Three.js / `3d-force-graph` scene with the Gotham island baseplane, glowing building nodes, animated link pulses, moving agent beacons, and dark HUD inspector.
5. **Step 5 — Desktop Launcher Wrapper (macOS & Windows):**
   - Create the standalone entry-point script that finds a free local port, runs migrations in the OS app-data folder, starts Uvicorn, and opens the native desktop window.

Start now with **Step 1**: output the complete project folder tree, required dependencies (`requirements.txt`), and the `models.py` + `admin.py` implementation, then ask for my confirmation before moving to Step 2.
