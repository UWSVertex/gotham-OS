# Packaging Gotham Agent OS

The desktop app is built with PyInstaller from `packaging/agentos.spec`.
PyInstaller cannot cross-compile, so build on each target OS.

## Build

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-build.txt
.venv/bin/pyinstaller --noconfirm packaging/agentos.spec
```

- **macOS:** `dist/Gotham Agent OS.app`. Wrap it in a `.dmg` with `hdiutil create` or a tool such as create-dmg.
- **Windows:** `dist\GothamAgentOS\GothamAgentOS.exe`. The window uses WebView2, which ships with Windows 10 and 11.
- **Linux:** `dist/GothamAgentOS/GothamAgentOS`. The window needs Qt or GTK with Python bindings, for example `pip install "pywebview[qt]"`. Without them the app opens the browser instead.

## Where data lives

| What | Where (default) |
|------|-----------------|
| Database and logs | `user_data_dir("GothamAgentOS")`: `~/.local/share/GothamAgentOS` on Linux, `~/Library/Application Support/GothamAgentOS` on macOS, `%LOCALAPPDATA%\GothamAgentOS` on Windows |
| Workspace folder mapped into the city | `<data dir>/workspace` |

Override either with `--data-dir` and `--workspace`, or with the `AGENTOS_DATA_DIR` and `AGENTOS_WORKSPACE` environment variables.

## Smoke test a build without a window

```bash
dist/GothamAgentOS/GothamAgentOS --headless
```

The command prints a URL with the per-launch token in the fragment. Stop it with Ctrl+C.
