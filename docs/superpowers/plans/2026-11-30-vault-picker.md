# Vault Picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Choose the Obsidian vault with a folder browser inside Gotham, so the Docker install is one line with no `.env`.

**Architecture:** A new `city/vault.py` owns the saved choice (`<DATA_DIR>/vault.json`), path checks and folder listing. A `WorkspaceRuntime` owns the watcher and inline runner and can switch them to a new folder while running. `/api/vault/` endpoints drive a new "Vault" panel in the HUD drawer. Compose mounts the user's home folder at `/host-home`.

**Tech Stack:** Django 6.1 + Channels on Uvicorn, watchdog, vanilla ES modules (no build step), Docker Compose.

**Spec:** [docs/superpowers/specs/2026-11-30-vault-picker-design.md](../specs/2026-11-30-vault-picker-design.md)

## Global Constraints

- Tests: `.venv/bin/python manage.py test` (Django test runner, 112 tests pass today). All must still pass after every task.
- Track progress in `PROGRESS.md` Step 23: tick items as they are done and verified, add a change-log line when the step is done.
- Home mount inside the container: `/host-home`. Setting name: `HOME_ROOT`, env var `AGENTOS_HOME_ROOT`, default `Path.home()` outside Docker.
- Saved choice: `<DATA_DIR>/vault.json`, shape `{"path": "<absolute path>"}`. Secret key file: `<DATA_DIR>/secret_key`, mode `0600`.
- Paths shown to the user use `~` for `HOME_ROOT` (`~/Documents/Vault`). Paths outside `HOME_ROOT` (the default `/vault`) are shown as-is.
- The browser and the pick endpoint never accept a folder outside `HOME_ROOT`, except the default vault (`settings.WORKSPACE_ROOT`) chosen with `{"path": "default"}`.
- Never change or delete files in any vault. Only Gotham's database changes when switching.
- The live Gotham container (port 8100, real vault) must not be touched. Docker checks use a separate Compose project.
- UI follows the existing noir HUD style (`city.css` classes `panel`, `list`, `btn`, `btn primary`).

## Review Focus

1. A path that escapes the home folder (`~/../etc`, `/etc`, a symlink inside home pointing outside): browse and pick answer 400 and nothing is listed or switched.
2. The saved vault folder is later deleted or no longer mounted: Gotham starts on the default vault, and `GET /api/vault/` reports the missing folder so the panel can say so.
3. A folder the container user cannot read: browse answers 403 with a clear message, not a 500.
4. `vault.json` is empty or broken JSON: treated as "nothing picked", no crash at start-up.
5. After a switch, the file viewer serves the new vault, and paths from the old vault answer 404.

Each has a test in the task that owns the code (Tasks 1, 3 and 4).

---

### Task 1: Saved vault choice and path rules (`city/vault.py`)

**Files:**
- Create: `city/vault.py`
- Modify: `agentos/settings.py` (add `HOME_ROOT` after `WORKSPACE_ROOT`, line ~104)
- Test: `city/tests/test_vault.py`

**Interfaces:**
- Produces:
  - `settings.HOME_ROOT: Path` = `Path(os.environ.get("AGENTOS_HOME_ROOT") or Path.home())`
  - `vault_file() -> Path`
  - `saved_vault() -> Path | None`: path from `vault.json`, or None if the file is missing or broken
  - `save_vault(path: Path) -> None` / `clear_vault() -> None`
  - `current_workspace_root() -> Path`: `saved_vault()` if it is a folder, else `settings.WORKSPACE_ROOT`
  - `to_display(path: Path) -> str` / `from_display(text: str) -> Path` (raises `VaultPathError(ValueError)` when the resolved path is outside `HOME_ROOT`)
  - `list_folders(folder: Path) -> list[dict]` with keys `name`, `path` (display form), `obsidian` (bool); raises `PermissionError` unchanged

- [ ] **Step 1: Write the failing tests** in `city/tests/test_vault.py` (`SimpleTestCase` with `override_settings(DATA_DIR=tmp, HOME_ROOT=tmp_home, WORKSPACE_ROOT=tmp_default)`):
  - `test_no_choice_uses_default`: `current_workspace_root() == WORKSPACE_ROOT`
  - `test_saved_choice_is_used`: `save_vault(home/"V")` → `current_workspace_root() == home/"V"`
  - `test_missing_saved_folder_falls_back`: save, `rmdir`, → default; `saved_vault()` still returns the path
  - `test_broken_json_means_no_choice`: write `"{"` to `vault_file()` → `saved_vault() is None`
  - `test_clear_vault`: save then clear → default
  - `test_display_round_trip`: `to_display(home/"a"/"b") == "~/a/b"`, `from_display("~/a/b") == (home/"a"/"b").resolve()`, `from_display("~") == home.resolve()`
  - `test_from_display_rejects_escape`: `~/../x`, `/etc`, and a symlink `home/"out" -> outside_dir` all raise `VaultPathError`
  - `test_list_folders`: home holds `B/`, `a/` (with `a/.obsidian/`), `.hidden/`, `file.md`, symlink `out -> outside` → `[{"name":"a","path":"~/a","obsidian":True},{"name":"B","path":"~/B","obsidian":False}]` (case-insensitive sort, no hidden, no files, no escaping symlinks)

- [ ] **Step 2: Run** `.venv/bin/python manage.py test city.tests.test_vault`. Expected: FAIL, `ModuleNotFoundError: city.vault`.

- [ ] **Step 3: Implement** `city/vault.py` and `HOME_ROOT` in settings. Read settings at call time (not import time) so `override_settings` works. Write `vault.json` atomically (write a temp file, then `os.replace`).

- [ ] **Step 4: Run** the same command. Expected: PASS. Then the full suite: OK.

- [ ] **Step 5: Commit**
```bash
git add city/vault.py city/tests/test_vault.py agentos/settings.py
git commit -m "Vault choice saved in the data folder, with home-folder path rules"
```

### Task 2: Use the current vault everywhere at run time

**Files:**
- Modify: `city/files_api.py:30,116`, `city/views.py:29`, `city/runner_worker.py:85-92`, `city/management/commands/sync_workspace.py:17`, `watch_workspace.py:17`, `seed_demo.py:71`, `desktop/launcher.py:108`
- Test: `city/tests/test_files_and_page.py`, `city/tests/test_runner_worker.py`

**Interfaces:**
- Consumes: `current_workspace_root()` (Task 1)
- Produces: `start_inline_runner(vault: Path | None = None) -> InlineRunner | None`. `vault=None` means `os.environ.get("GOTHAM_VAULT") or current_workspace_root()`.

- [ ] **Step 1: Write the failing tests**
  - `test_files_api_reads_from_saved_vault` (in `test_files_and_page.py`): sync a file in a second folder, `save_vault(second)`, `GET /api/files/?path=<rel>` → 200 with that file's content.
  - `test_page_shows_saved_vault_name`: `GET /` contains the saved folder's name.
  - `test_inline_runner_uses_given_vault` (in `test_runner_worker.py`): with the runner enabled (patch as the existing tests do), `start_inline_runner(Path(x)).vault == Path(x)`; stop it.
- [ ] **Step 2: Run** those tests. Expected: FAIL.
- [ ] **Step 3: Replace** each `settings.WORKSPACE_ROOT` read listed above with `current_workspace_root()`. In the management commands, keep the `--root`/`--vault` flags, with `current_workspace_root()` as the default. `settings.WORKSPACE_ROOT` stays as the default vault.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit** `"Read the vault folder at run time instead of from settings"`

### Task 3: Secret key made once, and switching the vault while running

**Files:**
- Create: `agentos/secret.py`, `city/workspace_runtime.py`
- Modify: `agentos/settings.py:20-22`, `desktop/launcher.py` (`configure_environment`, `main`)
- Test: `city/tests/test_workspace_runtime.py`, `desktop/tests/test_launcher.py`

**Interfaces:**
- Consumes: `save_vault`, `clear_vault`, `current_workspace_root` (Task 1); `start_inline_runner(vault)` (Task 2); `WorkspaceWatcher(root)`, `WorkspaceSync(root).full_scan() -> {"synced","removed"}` (exist)
- Produces:
  - `load_or_create_secret_key(data_dir: Path) -> str` (`agentos/secret.py`). Settings: `SECRET_KEY = os.environ.get("AGENTOS_SECRET_KEY") or load_or_create_secret_key(DATA_DIR)`. Remove the `setdefault("AGENTOS_SECRET_KEY", …)` line from `configure_environment`.
  - `class WorkspaceRuntime(watcher_factory=WorkspaceWatcher, runner_factory=start_inline_runner)` with `start() -> None` (watcher and runner on `current_workspace_root()`), `switch(path: Path | None) -> dict` (`None` = go back to the default; returns the scan counts), `stop() -> None`. A `threading.Lock` makes switches run one at a time.
  - Module functions: `set_runtime(rt: WorkspaceRuntime | None)`, `switch_vault(path: Path | None) -> dict`. When no runtime is set (tests, plain uvicorn), `switch_vault` saves or clears the choice and runs `full_scan` only.

- [ ] **Step 1: Write the failing tests**
  - `test_secret_key_created_once`: two calls with the same tmp dir return the same value, length ≥ 40, and the file mode is `0o600`.
  - `test_switch_stops_old_and_starts_new` (fake factories that record calls): `start()` then `switch(new)` → old watcher and runner stopped, new ones built with `new`, `saved_vault() == new`.
  - `test_switch_rescans_and_drops_old_buildings`: nodes synced from folder A; `switch(B)` → only B's files are in `MemoryNode`; files in A are unchanged on disk.
  - `test_switch_to_default_clears_choice`: `switch(None)` → `saved_vault() is None`, watcher on `WORKSPACE_ROOT`.
  - `test_switch_vault_without_runtime`: `set_runtime(None)`; `switch_vault(B)` saves and scans.
  - Launcher: `test_configure_environment_leaves_secret_key_unset` (no `AGENTOS_SECRET_KEY` added).
- [ ] **Step 2: Run** `.venv/bin/python manage.py test city.tests.test_workspace_runtime desktop.tests.test_launcher`. Expected: FAIL.
- [ ] **Step 3: Implement** `agentos/secret.py` (`secrets.token_urlsafe(48)`, created with `os.open(..., O_CREAT|O_EXCL, 0o600)`) and `WorkspaceRuntime`. Order in `switch`: stop watcher and runner → save or clear → `full_scan` (it broadcasts `graph.sync`) → start the new ones. In `launcher.main`, replace the separate watcher and runner with `rt = WorkspaceRuntime(); rt.start(); set_runtime(rt)`, and call `rt.stop()` in `finally`. `prepare_storage` scans `current_workspace_root()`.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit** `"Switch the vault while running; keep a generated secret key in the data folder"`

### Task 4: Vault API

**Files:**
- Create: `city/vault_api.py`
- Modify: `agentos/urls.py` (after `api/files/`)
- Test: `city/tests/test_vault_api.py`

**Interfaces:**
- Consumes: Task 1 functions, `switch_vault` (Task 3), `_unauthorised`, `_error`, `_body` from `city/api.py`
- Produces (all need the bearer token when `AGENTOS_API_TOKEN` is set):
  - `GET /api/vault/` → `{"current": str, "chosen": bool, "missing": str|null, "default": str, "default_empty": bool, "home": "~"}`. `missing` is the saved path when it is no longer a folder.
  - `GET /api/vault/browse/?path=~/x` (default `~`) → `{"path": "~/x", "parent": "~" | null, "obsidian": bool, "folders": [...list_folders]}`. 400 outside home, 404 not a folder, 403 not readable.
  - `POST /api/vault/` `{"path": "~/x" | "default"}` → the GET shape plus `"scan": {"synced", "removed"}`. 400 outside home or not a folder.

- [ ] **Step 1: Write the failing tests**: GET with no choice; browse `~` lists folders; browse `~/../` → 400; browse a `chmod 000` folder → 403 (skip if running as root); browse a missing folder → 404; POST `~/V` → 200 with `chosen: true`, and `/api/files/` then serves V's files while an old-vault path → 404; POST `default` → `chosen: false`; POST `/etc` → 400; with `AGENTOS_API_TOKEN` set and no header → 401 on all three; a saved-but-deleted folder → `missing: "~/V"`, `chosen: false`.
- [ ] **Step 2: Run** `.venv/bin/python manage.py test city.tests.test_vault_api`. Expected: FAIL (404s).
- [ ] **Step 3: Implement** the views (`@csrf_exempt` and `require_http_methods`, as in `files_api.py`) and the routes `api/vault/` (name `api-vault`) and `api/vault/browse/` (name `api-vault-browse`).
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit** `"Vault API: show, browse and pick the vault folder"`

### Task 5: "Vault" panel in the HUD drawer

**Files:**
- Create: `city/static/city/vault.js`
- Modify: `city/templates/city/index.html` (drawer tabs ~line 165, add a `<section class="panel" data-panel="vault">`), `city/static/city/app.js` (import and wire, beside the Comms setup), `city/static/city/city.css`

**Interfaces:**
- Consumes: Task 4 endpoints; `api(url, options)` and the drawer opener in `app.js` (the function used at `app.js:804`)
- Produces: `export function createVaultPanel({ api, root, openPanel })` returning `{ refresh(): Promise<void> }`

Panel content (from the spec): breadcrumb of the folder being shown, a `..` row, one row per folder (an "Obsidian vault" tag when `obsidian`), "Current: …" (with "(default)" or "missing: ~/…" notes), a "Use this folder" primary button, and a "Use default vault" button. Clicking a row opens that folder. After a successful pick, show `synced N, removed M` and let the `graph.sync` socket event redraw the map. Errors from the API go in the panel's status line.

- [ ] **Step 1:** Add the tab, the section and `vault.js`. On load, `app.js` calls `GET /api/vault/`; if `!chosen && default_empty`, it opens the drawer on the Vault panel.
- [ ] **Step 2: Verify in the browser.** Start a local dev server with an empty tmp data folder and `AGENTOS_HOME_ROOT` set to a tmp home that contains two folders, one with `.obsidian/`. Open the page: the panel opens by itself, the Obsidian tag shows, going in and up works, "Use this folder" fills the map, and no console errors appear. Take a screenshot for the report.
- [ ] **Step 3:** Full test suite: OK.
- [ ] **Step 4: Commit** `"HUD: Vault panel to browse and pick the vault folder"`

### Task 6: Docker one-liner and docs

**Files:**
- Modify: `compose.yaml`, `.env.example`, `docs/docker.md`, `PROGRESS.md`

- [ ] **Step 1: compose.yaml**: add the volume `- ${HOME:-${USERPROFILE}}:/host-home` and the env `AGENTOS_HOME_ROOT: /host-home`. Change to `AGENTOS_SECRET_KEY: ${GOTHAM_SECRET_KEY:-}`. Keep the `${GOTHAM_VAULT:-./vault}:/vault` mount. Update the header comment.
- [ ] **Step 2: Check** `docker compose config` with no `.env` (run from a temp copy with the real `.env` moved aside, or `--env-file /dev/null`). Expected: valid output, home mounted at `/host-home`, `AGENTOS_SECRET_KEY` empty.
- [ ] **Step 3: .env.example and docs/docker.md**: lead with the one-liner `git clone https://github.com/UWSVertex/gotham-OS.git && cd gotham-OS && docker compose up -d --build`, then "open http://localhost:8000 and choose your vault". Mark `.env` optional and list what it is for. Add a plain note that the container can read and write your home folder, and the uid-1000 note with a `user:` example.
- [ ] **Step 4: Verify end to end** with a separate project: `GOTHAM_PORT=8011 docker compose -p gotham-vaulttest --env-file /dev/null up -d --build`, wait for healthy, open http://localhost:8011, pick a folder in the panel, and see the map fill. Then `docker compose -p gotham-vaulttest down -v`. The live `gotham` project is untouched. Note: the build retags `gotham-os:latest`. The running live container keeps its old image, but say in the report that the live stack picks up the new image at its next `up --build` or recreate.
- [ ] **Step 5:** Tick the Step 23 items in `PROGRESS.md` and add the "Step 23 done" change-log line (tests count, what was verified, and what was not: Windows and Mac not checked).
- [ ] **Step 6: Commit** `"One-line Docker install: home folder mounted, vault chosen in Gotham"`
