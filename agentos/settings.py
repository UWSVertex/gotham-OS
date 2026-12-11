"""Django settings for Gotham Agent OS.

Storage lives in the OS user-data directory so the app packages cleanly for
macOS and Windows later. Override with the AGENTOS_DATA_DIR environment variable.
"""
import os
from pathlib import Path

from platformdirs import user_data_dir

from agentos.secret import load_or_create_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = Path(
    os.environ.get("AGENTOS_DATA_DIR")
    or user_data_dir("GothamAgentOS", appauthor=False)
)
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Set AGENTOS_SECRET_KEY to choose the key; otherwise one is made once and kept in DATA_DIR.
SECRET_KEY = os.environ.get("AGENTOS_SECRET_KEY") or load_or_create_secret_key(DATA_DIR)
DEBUG = os.environ.get("AGENTOS_DEBUG", "1") == "1"
# Add LAN or Tailscale names with AGENTOS_ALLOWED_HOSTS="gotham.local,100.64.0.5" (comma separated).
ALLOWED_HOSTS = ["127.0.0.1", "localhost"] + [
    h.strip() for h in os.environ.get("AGENTOS_ALLOWED_HOSTS", "").split(",") if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "city",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "agentos.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Uvicorn has no Django autoreloader, so Django's default cached template loader
# would keep serving stale templates after an edit. In development, read them fresh.
if DEBUG:
    TEMPLATES[0]["APP_DIRS"] = False
    TEMPLATES[0]["OPTIONS"]["loaders"] = [
        "django.template.loaders.filesystem.Loader",
        "django.template.loaders.app_directories.Loader",
    ]

ASGI_APPLICATION = "agentos.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "gotham.sqlite3",
        # Wait for a busy writer instead of failing immediately.
        "OPTIONS": {"timeout": 20},
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Vendored Three.js and the city app live under city/static/city/.

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# The local folder the watcher mirrors into the city. Override with AGENTOS_WORKSPACE.
WORKSPACE_ROOT = Path(
    os.environ.get("AGENTOS_WORKSPACE") or DATA_DIR / "workspace"
)
WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)

# The folder the vault can be picked from in the HUD (city/vault.py). Docker mounts the
# user's home folder at /host-home and sets AGENTOS_HOME_ROOT to it.
HOME_ROOT = Path(os.environ.get("AGENTOS_HOME_ROOT") or Path.home())
# Other drives the Vault panel can browse: "D:=/host-drive,E:=/mnt/e" (label=path, comma
# separated). Left unset, Gotham offers every other Windows drive; empty offers none.
BROWSE_ROOTS = os.environ.get("AGENTOS_BROWSE_ROOTS")

# How the watcher notices vault changes (city/watcher.py): "auto" checks the folder on a
# timer only on mounts that send no change events (a Windows drive in Docker Desktop);
# "1" always does, "0" never does. AGENTOS_WATCH_POLL_SECONDS sets the timer.
WATCH_POLLING = os.environ.get("AGENTOS_WATCH_POLLING", "auto")
WATCH_POLL_SECONDS = os.environ.get("AGENTOS_WATCH_POLL_SECONDS", "2")

# Optional bearer token for the /api/ endpoints. Leave empty for local-only use.
AGENTOS_API_TOKEN = os.environ.get("AGENTOS_API_TOKEN", "")

# Local model server (Ollama) and speech service (VoiceStudio).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
VOICESTUDIO_URL = os.environ.get("VOICESTUDIO_URL", "http://127.0.0.1:3900")
VOICESTUDIO_API_KEY = os.environ.get("VOICESTUDIO_API_KEY", "")

# In-process channel layer for development. Multi-process setups need Redis.
CHANNEL_LAYERS = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"},
}
