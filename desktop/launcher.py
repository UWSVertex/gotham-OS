"""Desktop launcher: runs the city server on this machine and opens it in a native window.

Start-up order:
  1. Set environment variables (data dir, workspace, a fresh API token).
  2. Set up Django. Settings read the environment, so this must come first.
  3. Log to <data dir>/logs/agentos.log.
  4. Migrate the database, seed the districts, scan the workspace, start the watcher.
  5. Start Uvicorn on 127.0.0.1 in a background thread, on a free port.
  6. Open a pywebview window. If no GUI backend is available, open the browser instead.

The API token is passed in the URL fragment (#token=...). Browsers never send a
fragment to the server, so it stays out of server logs.

Run it:
  python desktop_app.py                 # window
  python desktop_app.py --headless      # server only, prints the URL
"""
from __future__ import annotations

import argparse
import logging
import os
import secrets
import signal
import socket
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path

HOST = "127.0.0.1"
TITLE = "Gotham Agent OS"
START_TIMEOUT_SECONDS = 20.0
ASGI_APP = "agentos.asgi:application"

log = logging.getLogger("agentos.desktop")


@dataclass
class RunningServer:
    server: object  # uvicorn.Server
    thread: threading.Thread
    port: int

    def stop(self, timeout: float = 10.0) -> None:
        self.server.should_exit = True
        self.thread.join(timeout)


def find_free_port(host: str = HOST) -> int:
    """Ask the OS for an unused port. There is a tiny race before the server binds it."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


TOOL_DIRS = ["~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin"]


def add_tool_folders_to_path(env: dict | None = None) -> None:
    """Add the usual tool folders to PATH. An app opened from Finder gets a minimal PATH,
    so the Copilot CLI (in ~/.local/bin, say) would not be found and mission steps would
    never run. Only folders that exist are added, and the PATH order is otherwise kept."""
    env = os.environ if env is None else env
    parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    for raw in TOOL_DIRS:
        folder = str(Path(raw).expanduser())
        if folder not in parts and Path(folder).is_dir():
            parts.append(folder)
    env["PATH"] = os.pathsep.join(parts)


def configure_environment(
    data_dir: Path | None = None, workspace: Path | None = None, keep_token: bool = False
) -> str:
    """Set the environment Django's settings read. Returns this launch's API token.

    keep_token=True (server mode) keeps AGENTOS_API_TOKEN from the environment, which may
    be empty for no token; otherwise a fresh token is made for every launch.
    """
    if data_dir:
        os.environ["AGENTOS_DATA_DIR"] = str(data_dir)
    if workspace:
        os.environ["AGENTOS_WORKSPACE"] = str(workspace)
    os.environ.setdefault("AGENTOS_DEBUG", "0")
    if keep_token:
        token = os.environ.get("AGENTOS_API_TOKEN", "")
    else:
        token = secrets.token_urlsafe(32)
        os.environ["AGENTOS_API_TOKEN"] = token  # a fresh token every launch
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "agentos.settings")
    return token


def configure_logging(data_dir: Path, console: bool) -> Path:
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "agentos.log"
    handlers: list[logging.Handler] = [logging.FileHandler(log_file, encoding="utf-8")]
    if console and sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    return log_file


def prepare_storage() -> Path:
    """Migrate, seed districts, and bring the city up to date with the workspace folder."""
    from django.conf import settings
    from django.core.management import call_command

    from city.districts import ensure_districts
    from city.sync import WorkspaceSync
    from city.vault import current_workspace_root

    call_command("migrate", interactive=False, verbosity=0)
    ensure_districts()
    root = current_workspace_root()
    root.mkdir(parents=True, exist_ok=True)
    counts = WorkspaceSync(root).full_scan()
    log.info("Workspace %s: %d file(s) synced, %d stale removed", root, counts["synced"], counts["removed"])
    return root


def start_server(port: int, host: str = HOST) -> RunningServer:
    """Run Uvicorn in a background thread and wait until it accepts connections."""
    import uvicorn

    config = uvicorn.Config(
        ASGI_APP,
        host=host,
        port=port,
        log_level="warning",
        lifespan="off",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="agentos-server", daemon=True)
    thread.start()

    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError(f"The server stopped during start-up on port {port}. See the log file.")
        if time.monotonic() > deadline:
            server.should_exit = True
            raise RuntimeError(f"The server did not start within {START_TIMEOUT_SECONDS:.0f}s.")
        time.sleep(0.05)
    log.info("Server ready on http://%s:%d/", host, port)
    return RunningServer(server=server, thread=thread, port=port)


def build_url(port: int, token: str, host: str = HOST) -> str:
    """The page URL. The token sits in the fragment, so the server never receives it."""
    shown = HOST if host in ("0.0.0.0", "::") else host
    return f"http://{shown}:{port}/" + (f"#token={token}" if token else "")


def open_window(url: str) -> bool:
    """Open a native window. Returns False if no GUI backend is available."""
    try:
        import webview
    except ImportError:
        log.warning("pywebview is not installed; opening the browser instead.")
        return False
    try:
        webview.create_window(
            TITLE,
            url,
            width=1440,
            height=900,
            min_size=(900, 600),
            background_color="#05070c",
        )
        webview.start()  # blocks until the window is closed
        return True
    except Exception:
        log.exception("The native window could not start; opening the browser instead.")
        return False


def wait_until_interrupted() -> None:
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="GothamAgentOS", description=TITLE)
    parser.add_argument("--headless", action="store_true",
                        help="Run the server without a window (for agents and debugging).")
    parser.add_argument("--port", type=int, default=0, help="Port to use (0 picks a free one).")
    parser.add_argument("--data-dir", type=Path, help="Where the database and logs live.")
    parser.add_argument("--workspace", type=Path, help="The folder to map into the city.")
    parser.add_argument("--host", default=HOST,
                        help="Address to listen on (default 127.0.0.1; use 0.0.0.0 inside Docker).")
    parser.add_argument("--keep-env-token", action="store_true",
                        help="Server mode: use AGENTOS_API_TOKEN from the environment instead of a new one.")
    return parser.parse_args(argv)


def _stop_on_sigterm() -> None:
    """Docker stops containers with SIGTERM; treat it like Ctrl+C so shutdown is clean."""
    def handler(signum, frame):
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, handler)
    except ValueError:
        pass  # not in the main thread (e.g. under a test runner)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _stop_on_sigterm()
    token = configure_environment(args.data_dir, args.workspace, keep_token=args.keep_env_token)
    add_tool_folders_to_path()  # so the Copilot CLI is found when started from Finder

    import django

    django.setup()
    from django.conf import settings

    configure_logging(Path(settings.DATA_DIR), console=args.headless)
    log.info("Starting Gotham Agent OS. Data folder: %s", settings.DATA_DIR)

    from city.workspace_runtime import WorkspaceRuntime, set_runtime

    runtime = None
    running = None
    try:
        prepare_storage()
        port = args.port or find_free_port()
        running = start_server(port, host=args.host)
        runtime = WorkspaceRuntime()
        runtime.start()  # file watcher and mission runner on the current vault
        set_runtime(runtime)

        url = build_url(port, token, host=args.host)
        if args.headless:
            print(url, flush=True)
            wait_until_interrupted()
        elif not open_window(url):
            print(url, flush=True)
            webbrowser.open(url)
            wait_until_interrupted()
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        log.error("%s", exc)
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if runtime is not None:
            set_runtime(None)
            runtime.stop()
        if running is not None:
            running.stop()
        log.info("Gotham Agent OS stopped.")
    return 0
