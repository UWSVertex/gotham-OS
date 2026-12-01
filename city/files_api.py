"""File viewer/editor API used by the HUD inspector.

  GET  /api/files/?path=notes/a.md   metadata, links, and text content
  POST /api/files/?path=notes/a.md   body {"content": "..."} saves the file

Only paths that are tracked in the city graph can be read or written, and the
resolved file must stay inside the current vault folder (no ../ escapes, no symlink escapes).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .api import _error, _not_json, _unauthorised
from .models import MemoryNode
from .services import normalise_path
from .vault import current_workspace_root
from .sync import MAX_PARSE_BYTES, WorkspaceSync

MAX_READ_BYTES = 512 * 1024


def _resolve(rel_path: str) -> tuple[MemoryNode | None, Path | None]:
    """Return (node, absolute path) only when the node exists and the file is inside the root."""
    root = current_workspace_root().resolve()
    node = MemoryNode.objects.select_related("district").filter(path=rel_path).first()
    if node is None:
        return None, None
    target = (root / rel_path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None, None
    return node, target


def _links(node: MemoryNode) -> tuple[list[dict], list[dict]]:
    outgoing = [
        {
            "target": link.target.path if link.target_id else None,
            "target_ref": link.target_ref,
            "kind": link.kind,
        }
        for link in node.outgoing_links.select_related("target")
    ]
    incoming = [
        {"source": link.source.path, "kind": link.kind}
        for link in node.incoming_links.select_related("source")
    ]
    return outgoing, incoming


@csrf_exempt
@require_http_methods(["GET", "POST"])
def file_view(request: HttpRequest) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    rel_path = normalise_path(request.GET.get("path", ""))
    if not rel_path:
        return _error("Query parameter 'path' is required.", 400)

    node, target = _resolve(rel_path)
    if node is None or target is None:
        return _error(f"No tracked file at '{rel_path}'.", 404)

    if request.method == "POST":
        if (bad := _not_json(request)) is not None:
            return bad
        return _save(request, node, target)

    if not target.is_file():
        return _error(f"File '{rel_path}' is missing on disk.", 404)
    size = target.stat().st_size
    truncated = size > MAX_READ_BYTES
    with target.open("rb") as fh:
        raw = fh.read(MAX_READ_BYTES)
    outgoing, incoming = _links(node)
    return JsonResponse({
        "path": node.path,
        "title": node.title,
        "kind": node.kind,
        "district": node.district.slug if node.district_id else None,
        "size_bytes": size,
        "access_count": node.access_count,
        "tags": node.tags,
        "frontmatter": node.frontmatter,
        "last_modified_at": node.last_modified_at.isoformat() if node.last_modified_at else None,
        "links_out": outgoing,
        "links_in": incoming,
        "content": raw.decode("utf-8", errors="replace"),
        "truncated": truncated,
    })


def _save(request: HttpRequest, node: MemoryNode, target: Path) -> JsonResponse:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return _error("Body must be valid JSON.", 400)
    content = data.get("content") if isinstance(data, dict) else None
    if not isinstance(content, str):
        return _error("Body must contain a string 'content'.", 400)
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_PARSE_BYTES:
        return _error("File is too large to save from the editor.", 413)

    # Write to a temp file, then swap it in, so a crash never leaves half a file.
    tmp = target.with_name(f".{target.name}.agentos-tmp")
    tmp.write_bytes(encoded)
    os.replace(tmp, target)

    root = current_workspace_root().resolve()
    WorkspaceSync(root).sync_file(target)  # update the graph now, not after the watcher debounce
    return JsonResponse({"saved": True, "path": node.path, "bytes": len(encoded)})
