"""Parse a memory file into frontmatter, tags and outgoing links.

Pure functions only: no database and no filesystem access.

Supported syntax:
- YAML frontmatter between leading `---` lines (`tags:` and `title:` are used).
- Obsidian-style wiki-links: [[Target]], [[Target|label]], [[Target#Heading]], ![[embed]].
- Inline tags: #tag and #nested/tag (not Markdown headings).
- Python imports: `import x.y` and `from x.y import z` (for .py files).

Fenced code blocks are ignored for links and tags.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from .models import MemoryLink, MemoryNode

WIKILINK_RE = re.compile(r"\[\[([^\[\]\|#\n]+?)(?:#[^\[\]\|\n]*)?(?:\|([^\[\]\n]+?))?\]\]")
INLINE_TAG_RE = re.compile(r"(?<![\w&/#])#([A-Za-z][\w\-]*(?:/[\w\-]+)*)")
PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\b|import\s+([\w.]+))", re.M)
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


@dataclass(frozen=True)
class LinkRef:
    target: str
    label: str
    kind: str


@dataclass
class ParsedDocument:
    frontmatter: dict[str, Any] = field(default_factory=dict)
    title: str = ""
    tags: list[str] = field(default_factory=list)
    links: list[LinkRef] = field(default_factory=list)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Return (frontmatter dict, body). Invalid YAML yields an empty dict."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            raw = "".join(lines[1:i])
            body = "".join(lines[i + 1 :])
            try:
                data = yaml.safe_load(raw) or {}
            except yaml.YAMLError:
                data = {}
            if not isinstance(data, dict):
                data = {}
            return data, body
    return {}, text


def strip_code_blocks(text: str) -> str:
    """Blank out fenced code blocks and inline code, keeping line numbers stable."""
    out: list[str] = []
    in_fence = False
    fence_marker = ""
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence, fence_marker = True, m.group(1)
            elif m.group(1) == fence_marker:
                in_fence = False
            out.append("")
            continue
        # Inline `code` is not a link or a tag either.
        out.append("" if in_fence else INLINE_CODE_RE.sub("", line))
    return "\n".join(out)


def _normalise_tags(value: Any) -> list[str]:
    if isinstance(value, str):
        items = [t.strip() for t in re.split(r"[,\s]+", value)]
    elif isinstance(value, list):
        items = [str(t).strip() for t in value]
    else:
        return []
    return [t.lstrip("#") for t in items if t]


def parse_markdown(text: str) -> ParsedDocument:
    frontmatter, body = split_frontmatter(text)
    clean = strip_code_blocks(body)

    tags: list[str] = _normalise_tags(frontmatter.get("tags"))
    tags += INLINE_TAG_RE.findall(clean)
    tags = list(dict.fromkeys(tags))  # dedupe, keep order

    links: list[LinkRef] = []
    for m in WIKILINK_RE.finditer(clean):
        target = m.group(1).strip()
        if not target:
            continue
        label = (m.group(2) or "").strip()
        links.append(LinkRef(target=target, label=label, kind=MemoryLink.Kind.WIKILINK))

    title = str(frontmatter.get("title") or "").strip()
    return ParsedDocument(frontmatter=frontmatter, title=title, tags=tags, links=links)


def parse_python(text: str) -> ParsedDocument:
    links: list[LinkRef] = []
    for m in PY_IMPORT_RE.finditer(text):
        module = m.group(1) or m.group(2)
        if module:
            links.append(LinkRef(target=module, label="", kind=MemoryLink.Kind.IMPORT))
    return ParsedDocument(links=list(dict.fromkeys(links)))


def parse_document(text: str, kind: str) -> ParsedDocument:
    """Dispatch on the node kind. Unknown kinds get an empty parse."""
    if kind == MemoryNode.Kind.MARKDOWN:
        return parse_markdown(text)
    if kind == MemoryNode.Kind.PYTHON:
        return parse_python(text)
    if kind == MemoryNode.Kind.JSON:
        # JSON has no links or tags in v1; the file still becomes a building.
        return ParsedDocument()
    return ParsedDocument()
