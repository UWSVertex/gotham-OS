# PyInstaller spec for Gotham Agent OS.
#
# Build from the project root with the build requirements installed:
#   pyinstaller --noconfirm packaging/agentos.spec
#
# Output:
#   Linux / Windows: dist/GothamAgentOS/GothamAgentOS(.exe)
#   macOS:           dist/Gotham Agent OS.app   (and a .dmg if you wrap it, see packaging/README.md)
#
# PyInstaller cannot cross-compile, so build each platform on that platform.
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # noqa: F821  (SPECPATH is set by PyInstaller)

# Django loads apps, migrations and the settings module by name, so PyInstaller
# cannot see them through static imports. List them explicitly.
hiddenimports = []
for package in ("agentos", "city", "desktop", "channels", "uvicorn", "watchdog", "yaml"):
    hiddenimports += collect_submodules(package)

datas = [
    (os.path.join(ROOT, "city", "templates"), os.path.join("city", "templates")),
    (os.path.join(ROOT, "city", "static"), os.path.join("city", "static")),
]

a = Analysis(  # noqa: F821
    [os.path.join(ROOT, "desktop_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GothamAgentOS",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # no terminal window; logs go to the data folder
    disable_windowed_traceback=False,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="GothamAgentOS",
)

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="Gotham Agent OS.app",
        bundle_identifier="com.gotham.agentos",
        info_plist={
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
