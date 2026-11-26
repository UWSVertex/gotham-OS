"""Assign memory files to Gotham districts by their path.

Rules are checked in order; the first match wins. Matching is done on path
tokens (split on / . _ - and spaces), so "logs" matches but "catalog" does not.
Files that match nothing go to The Narrows, the working-notes district.
"""
import re

from .models import District

# Anchor positions and radii are on the city plane (x, z), in world units.
# North is -z. The layout follows the classic Gotham map: Old Gotham in the south,
# Somerset (The Narrows) in the middle, New Gotham (the Docks) to the east, and
# Arkham Island off the west coast in the Gotham River.
DISTRICT_SPECS: dict[str, dict] = {
    District.Kind.MIDTOWN: {
        "name": "Wayne Tower (Midtown)",
        "color": "#5ad1ff",
        "anchor": (60.0, 330.0),
        "radius": 150.0,
    },
    District.Kind.NARROWS: {
        "name": "The Narrows",
        "color": "#ffb454",
        "anchor": (40.0, -40.0),
        "radius": 120.0,
    },
    District.Kind.DOCKS: {
        "name": "Gotham Docks",
        "color": "#4fe0a5",
        "anchor": (440.0, 100.0),
        "radius": 105.0,
    },
    District.Kind.ARKHAM: {
        "name": "Arkham Island",
        "color": "#ff5d73",
        "anchor": (-300.0, -270.0),
        "radius": 80.0,
    },
}

# Checked top to bottom. Arkham first so a failed prompt still lands in quarantine.
RULES: list[tuple[str, frozenset[str]]] = [
    (
        District.Kind.ARKHAM,
        frozenset({"error", "errors", "failed", "failure", "quarantine", "quarantined",
                   "debug", "crash", "arkham", "bug", "bugs"}),
    ),
    (
        District.Kind.DOCKS,
        frozenset({"connector", "connectors", "scraper", "scrapers", "scrape", "feed",
                   "feeds", "ingest", "inbox", "webhook", "api"}),
    ),
    (
        District.Kind.MIDTOWN,
        frozenset({"prompt", "prompts", "system", "config", "configs", "orchestrator",
                   "index", "core"}),
    ),
    (
        District.Kind.NARROWS,
        frozenset({"scratch", "scratchpad", "draft", "drafts", "tmp", "temp", "log",
                   "logs", "note", "notes", "ephemeral", "working"}),
    ),
]
DEFAULT_KIND = District.Kind.NARROWS

# Top-level vault folders win over the word rules above. Leading numbers are ignored,
# so "04 Programming Documentation" matches "programming documentation".
TOP_FOLDER_RULES: dict[str, str] = {
    "home": District.Kind.MIDTOWN,
    "projects": District.Kind.MIDTOWN,
    "business": District.Kind.MIDTOWN,
    "work": District.Kind.NARROWS,
    "everyday life": District.Kind.NARROWS,
    "gotham": District.Kind.NARROWS,
    "programming documentation": District.Kind.DOCKS,
    "inbox": District.Kind.DOCKS,
    "archive": District.Kind.ARKHAM,
}
_PREFIX_RE = re.compile(r"^[\d\s._-]+")


def _top_folder_key(rel_path: str) -> str | None:
    parts = rel_path.split("/")
    if len(parts) < 2:
        return None  # a file at the vault root has no folder
    return _PREFIX_RE.sub("", parts[0]).strip().lower()

_SPLIT_RE = re.compile(r"[\s/._\-]+")


def district_kind_for_path(rel_path: str) -> str:
    """Return the District.Kind value for a workspace-relative path."""
    folder = _top_folder_key(rel_path)
    if folder in TOP_FOLDER_RULES:
        return TOP_FOLDER_RULES[folder]
    tokens = {t.lower() for t in _SPLIT_RE.split(rel_path) if t}
    for kind, keywords in RULES:
        if tokens & keywords:
            return kind
    return DEFAULT_KIND


def ensure_districts() -> dict[str, District]:
    """Create the four Gotham districts, or move them to the current map layout.

    Returns them keyed by kind. When an existing district's geometry changes, the
    caller should re-run the layout (WorkspaceSync.full_scan does this).
    """
    result: dict[str, District] = {}
    for kind, spec in DISTRICT_SPECS.items():
        ax, az = spec["anchor"]
        wanted = {
            "name": spec["name"],
            "kind": kind,
            "color": spec["color"],
            "anchor_x": ax,
            "anchor_z": az,
            "radius": spec["radius"],
        }
        district, created = District.objects.get_or_create(slug=kind, defaults=wanted)
        if not created:
            changed = [k for k, v in wanted.items() if getattr(district, k) != v]
            if changed:
                for k in changed:
                    setattr(district, k, wanted[k])
                district.save(update_fields=changed)
        result[kind] = district
    return result


def district_for_path(rel_path: str) -> District:
    kind = district_kind_for_path(rel_path)
    return ensure_districts()[kind]
