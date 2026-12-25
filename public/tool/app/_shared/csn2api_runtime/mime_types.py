"""Stable Content-Type for static web assets (Windows often maps .mjs to text/plain)."""

from __future__ import annotations

import mimetypes
from pathlib import Path

_SCRIPT_SUFFIXES = {".js", ".mjs"}
_TEXTUAL_SUFFIXES = {".js", ".mjs", ".css", ".json", ".html", ".htm", ".svg", ".map", ".txt", ".md"}

_SUFFIX_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".html": "text/html",
    ".htm": "text/html",
    ".svg": "image/svg+xml",
    ".map": "application/json",
}


def content_type_for(path: Path | str) -> str:
    name = Path(path).name
    suffix = Path(name).suffix.lower()
    mime = _SUFFIX_TYPES.get(suffix) or mimetypes.guess_type(name)[0] or "application/octet-stream"
    if mime.startswith("text/") or suffix in _TEXTUAL_SUFFIXES or suffix in _SCRIPT_SUFFIXES:
        if "charset=" not in mime:
            mime = f"{mime}; charset=utf-8"
    return mime
