"""Mirror a workspace folder into the SQLite city graph.

WorkspaceSync is the only code that writes MemoryNode / MemoryLink rows from
the filesystem. The watcher and the `sync_workspace` command both call it.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from django.db import transaction
from django.db.models import Count, Q

from . import agent_configs, events
from .districts import district_for_path
from .layout import building_height, position_in_district
from .models import District, MemoryLink, MemoryNode
from .parser import parse_document

logger = logging.getLogger(__name__)

# Files above this size are tracked as buildings but not parsed for links.
MAX_PARSE_BYTES = 2 * 1024 * 1024

KIND_BY_SUFFIX = {
    ".md": MemoryNode.Kind.MARKDOWN,
    ".markdown": MemoryNode.Kind.MARKDOWN,
    ".json": MemoryNode.Kind.JSON,
    ".py": MemoryNode.Kind.PYTHON,
    ".txt": MemoryNode.Kind.TEXT,
    ".log": MemoryNode.Kind.TEXT,
    ".yaml": MemoryNode.Kind.TEXT,
    ".yml": MemoryNode.Kind.TEXT,
}

IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".obsidian", ".trash",
                # Obsidian folders that are not memories
                "Templates", "templates", "Attachments", "attachments"}


class WorkspaceSync:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    # ----- path helpers -------------------------------------------------

    def rel(self, abs_path: str | Path) -> str | None:
        """Workspace-relative POSIX path, or None if the file is not tracked."""
        try:
            path = Path(abs_path).resolve()
            relative = path.relative_to(self.root)
        except (ValueError, OSError):
            return None
        if any(part.startswith(".") or part in IGNORED_DIRS for part in relative.parts):
            return None
        if relative.suffix.lower() not in KIND_BY_SUFFIX:
            return None
        return relative.as_posix()

    def _abs(self, rel_path: str) -> Path:
        return self.root / rel_path

    # ----- public API ---------------------------------------------------

    def sync_file(self, abs_path: str | Path, force: bool = False) -> MemoryNode | None:
        """Create or update the node for one file. Returns None if untracked or gone.

        Unchanged files are skipped unless force=True (used after parser or rule changes).
        """
        rel_path = self.rel(abs_path)
        if rel_path is None:
            return None
        path = self._abs(rel_path)
        if not path.is_file():
            self.remove_file(abs_path)
            return None

        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        existing = MemoryNode.objects.filter(path=rel_path).first()
        if existing and existing.content_hash == digest and not force:
            return existing  # unchanged: nothing to do

        stat = path.stat()
        kind = KIND_BY_SUFFIX[path.suffix.lower()]
        text = data.decode("utf-8", errors="replace") if len(data) <= MAX_PARSE_BYTES else ""
        parsed = parse_document(text, kind)
        district = district_for_path(rel_path)
        old_district_id = existing.district_id if existing else None

        with transaction.atomic():
            node, _ = MemoryNode.objects.update_or_create(
                path=rel_path,
                defaults={
                    "title": parsed.title or path.stem,
                    "district": district,
                    "kind": kind,
                    "size_bytes": len(data),
                    "content_hash": digest,
                    "frontmatter": _jsonable(parsed.frontmatter),
                    "tags": parsed.tags,
                    "last_modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                },
            )
            node.outgoing_links.all().delete()
            for ref in parsed.links:
                MemoryLink.objects.get_or_create(
                    source=node,
                    target_ref=ref.target,
                    kind=ref.kind,
                    defaults={
                        "label": ref.label,
                        "target": self._resolve_ref(ref.target),
                    },
                )
            self._resolve_pending_into(node)

            affected = {district.id}
            if old_district_id and old_district_id != district.id:
                affected.add(old_district_id)
            affected |= self._linked_district_ids(node)
            self._relayout(affected)

        events.broadcast(events.FILE_UPDATED, self._node_payload(node))
        agent_configs.sync_agent_for_node(node)  # agent definitions in Gotham/Agents/
        return node

    def remove_file(self, abs_path: str | Path) -> bool:
        """Delete the node for a file. Links pointing at it look for another file with the same
        name (a note that was moved or copied elsewhere); otherwise they stay unresolved."""
        rel_path = self.rel(abs_path)
        if rel_path is None:
            return False
        node = MemoryNode.objects.filter(path=rel_path).select_related("district").first()
        if node is None:
            return False
        with transaction.atomic():
            district_id = node.district_id
            linked = self._linked_district_ids(node)
            agent_configs.unlink_config(rel_path)
            incoming = list(node.incoming_links.values_list("id", flat=True))
            node.delete()  # outgoing links cascade; incoming links go to target=NULL
            # A moved note: its new copy may already exist under another folder.
            for link in MemoryLink.objects.filter(id__in=incoming, target__isnull=True):
                target = self._resolve_ref(link.target_ref)
                if target is not None:
                    link.target = target
                    link.save(update_fields=["target"])
                    if target.district_id:
                        linked.add(target.district_id)
            self._relayout({district_id} | linked)
        events.broadcast(events.FILE_DELETED, {"path": rel_path})
        return True

    def full_scan(self, force: bool = False) -> dict[str, int]:
        """Sync every tracked file and drop nodes whose files no longer exist."""
        seen: set[str] = set()
        counts = {"synced": 0, "removed": 0}
        for file_path in self._iter_files():
            rel_path = self.rel(file_path)
            if rel_path is None:
                continue
            seen.add(rel_path)
            if self.sync_file(file_path, force=force) is not None:
                counts["synced"] += 1
        for stale in MemoryNode.objects.exclude(path__in=seen).values_list("path", flat=True):
            if self.remove_file(self._abs(stale)):
                counts["removed"] += 1
        # Re-run the layout everywhere, so a change to district anchors moves every building.
        self._relayout(set(District.objects.values_list("id", flat=True)))
        agent_configs.sync_all()
        events.broadcast(events.GRAPH_SYNC, {"nodes": MemoryNode.objects.count()})
        return counts

    # ----- internals ----------------------------------------------------

    def _iter_files(self) -> Iterable[Path]:
        for path in self.root.rglob("*"):
            if path.is_file():
                yield path

    def _resolve_ref(self, ref: str) -> MemoryNode | None:
        """Find the node a [[ref]] points to. Exact path first, then basename."""
        ref = ref.strip()
        if not ref:
            return None
        # A ref may omit the extension: [[scraper/feed]] matches scraper/feed.py.
        extensions = [""] + list(KIND_BY_SUFFIX)
        for ext in extensions:
            node = MemoryNode.objects.filter(path=f"{ref}{ext}").first()
            if node:
                return node
        suffix_q = Q()
        for ext in extensions:
            suffix_q |= Q(path__endswith=f"/{ref}{ext}")
        return MemoryNode.objects.filter(suffix_q).order_by("path").first()

    def _resolve_pending_into(self, node: MemoryNode) -> None:
        """Point earlier unresolved links at this newly created or renamed file."""
        p = Path(node.path)
        without_ext = node.path[: -len(p.suffix)] if p.suffix else node.path
        keys = {node.path, without_ext, p.name, p.stem}
        MemoryLink.objects.filter(target__isnull=True, target_ref__in=keys).update(target=node)

    def _linked_district_ids(self, node: MemoryNode) -> set[int]:
        ids = MemoryLink.objects.filter(
            Q(source=node) | Q(target=node)
        ).values_list("source__district_id", "target__district_id")
        out: set[int] = set()
        for src, tgt in ids:
            if src:
                out.add(src)
            if tgt:
                out.add(tgt)
        return out

    def _relayout(self, district_ids: set[int]) -> None:
        """Recompute x, z and height for every node in the given districts."""
        for district in District.objects.filter(id__in=district_ids):
            nodes = (
                MemoryNode.objects.filter(district=district)
                .annotate(
                    degree=Count("outgoing_links", distinct=True)
                    + Count("incoming_links", distinct=True)
                )
                .order_by("path")
            )
            changed = []
            for index, node in enumerate(nodes):
                x, z = position_in_district(
                    district.anchor_x, district.anchor_z, district.radius, index
                )
                node.x, node.z = x, z
                node.height = building_height(node.size_bytes, node.degree)
                changed.append(node)
            if changed:
                MemoryNode.objects.bulk_update(changed, ["x", "z", "height"])

    @staticmethod
    def _node_payload(node: MemoryNode) -> dict:
        return {
            "path": node.path,
            "title": node.title,
            "district": node.district.slug if node.district_id else None,
            "kind": node.kind,
            "x": node.x,
            "z": node.z,
            "height": node.height,
            "tags": node.tags,
        }


def _jsonable(value):
    """Make frontmatter JSON-safe (YAML can produce dates and other objects)."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
