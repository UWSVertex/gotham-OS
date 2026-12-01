# Pick the vault folder inside Gotham (short design)

Date: 2026-11-30 · Size: small change

## Why

Installing with Docker should be one line: clone, `docker compose up`, open the page. Today the user must create `.env`, set `GOTHAM_VAULT` and a secret key first. Choosing the vault inside Gotham removes that step.

Target install:

```bash
git clone https://github.com/UWSVertex/gotham-OS.git && cd gotham-OS && docker compose up -d --build
```

## Goals

- First open with no vault chosen: a "Choose your vault" panel opens in the HUD.
- The user clicks through folders, starting at their home folder, and picks one.
- Gotham switches to that folder at once, with no container restart, and remembers it.
- The same panel can change the vault later.
- No `.env` is needed to install. The secret key is made automatically.

## Non-goals

- Auto-detecting vaults (`.obsidian` search). Considered and not chosen.
- Typing a path by hand.
- Browsing outside the home folder.
- Desktop app (pywebview) native folder dialog. Step 5 (desktop) is still deferred.

## Anti-goals

- The browser API must never list or expose anything outside the mounted home folder (no `../`, no symlink escapes).
- Switching vaults must never delete or change files in either folder. Only Gotham's own database changes.

## Approaches considered

1. Auto-detect vaults plus a browser: fewest clicks, most work.
2. **Folder browser only: chosen by the user.** Simple to build and easy to understand.
3. Type a path: least code, but error-prone and barely better than `.env`.

## Design

**Docker (compose.yaml)**
- Mount the user's home folder read-write at a fixed path: `${HOME}:/host-home`. A fixed path works the same on Linux, Mac and Windows (a Windows path cannot be a Linux mount target). The UI shows it as `~/…`.
- Keep the existing `${GOTHAM_VAULT:-./vault}:/vault` mount. It stays the default vault when none has been picked, so current `.env` setups keep working.
- Remove the `change-me-in-dot-env` default for `AGENTOS_SECRET_KEY`. Instead, the launcher creates a random key once and saves it in `/data`, so sessions survive restarts. A key set in `.env` still wins.

**Where the vault path comes from**
- A small JSON file in the data folder (`/data/vault.json`) holds the chosen path.
- One function, `current_workspace_root()`, returns: the saved choice if it exists and is a folder, otherwise `settings.WORKSPACE_ROOT` (today's default). Every place that reads `settings.WORKSPACE_ROOT` or `GOTHAM_VAULT` at run time switches to it (file API, home view's workspace name, mission runner, sync commands).
- Precedence: the in-app choice beats the `.env`/default folder. To go back to the default, pick it in the panel (it is listed as "Default vault").

**Switching the vault while running**
- A small controller in the launcher owns the watcher and the inline runner. `switch_vault(path)`: stop the watcher and runner, save the choice, run `WorkspaceSync(path).full_scan()` (it already drops buildings whose files are gone), start a new watcher and runner, broadcast `graph.sync` so open pages redraw.
- Only one switch runs at a time (a lock).

**API (token-protected like the other `/api/` endpoints)**
- `GET /api/vault/` returns the current vault (shown as `~/…`), whether one has been picked, and the default.
- `GET /api/vault/browse/?path=~/Documents` lists the subfolders of that folder (names only, folders only, hidden folders left out), plus whether each one has a `.obsidian` folder, so the panel can mark it "Obsidian vault". Paths are resolved and must stay inside `/host-home`.
- `POST /api/vault/` with `{"path": "~/Documents/MyVault"}` validates the same way, then calls `switch_vault`.

**HUD panel (hud.js / index.html)**

```
┌ CHOOSE YOUR VAULT ────────────────────────┐
│ ~ / Documents /                           │
│  ▸ ..                                     │
│  ▸ Gotham Vault        [Obsidian vault]   │
│  ▸ Projects                               │
│  ▸ Receipts                               │
│                                           │
│ Current: (default) /vault                 │
│               [ Use this folder ]         │
└───────────────────────────────────────────┘
```

- Opens automatically when no vault has been picked and the default vault is empty. It also opens from a "Vault" button in the HUD.
- Click a folder to go into it, `..` to go up. "Use this folder" picks the folder being shown.
- Same noir HUD style as the other panels.

**Docs**
- `docs/docker.md` leads with the one-liner and the "choose your vault" step. `.env` becomes optional (Ollama, VoiceStudio, network access, a fixed vault).

## Constraints and risks

- The container gets read-write access to the whole home folder. The user accepted this. The docs say so plainly.
- File ownership: the container user is uid 1000. If the host user has another uid, writes into the vault fail. The docs say how to set `user:` in compose for that case. (Most single-user Linux, Mac and Windows setups are uid 1000 or are mapped by Docker Desktop.)
- Large home folders: browsing lists one folder at a time, so it stays fast.

## Left to the builder

- Exact JSON shape of the endpoints and the panel's styling.
- Where the controller lives (`desktop/launcher.py` or a new module) and how views reach it.
- Tests: path-escape checks on browse and pick, `current_workspace_root()` precedence, switching re-scans and drops old buildings.
