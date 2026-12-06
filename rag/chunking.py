"""Heading-aware text chunking with hierarchical section provenance."""
from __future__ import annotations

import re

from .config import Settings

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


def chunks(text: str, size: int | None = None, overlap: int | None = None) -> list[tuple[str, str]]:
    settings = Settings.from_env()
    size = int(size or settings.chunk_size)
    overlap = int(settings.chunk_overlap if overlap is None else overlap)
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk overlap")

    sections: list[tuple[str, str]] = []
    heading_stack: list[str] = []
    current_path = "(root)"
    buffer: list[str] = []

    in_fence = False
    fence_marker = ""

    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        fence_match = _FENCE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker and len(fence_match.group(1)) >= 3:
                in_fence = False
                fence_marker = ""

        match = _HEADING.match(stripped) if not in_fence else None
        if match:
            if buffer:
                sections.append((current_path, "".join(buffer)))
                buffer = []
            level = len(match.group(1))
            title = match.group(2).strip()
            heading_stack = heading_stack[: level - 1]
            while len(heading_stack) < level - 1:
                heading_stack.append("(untitled)")
            heading_stack.append(title)
            current_path = " > ".join(heading_stack)
        buffer.append(line)

    if buffer:
        sections.append((current_path, "".join(buffer)))
        

    def _snap_overlap(text_part: str, max_overlap: int) -> str:
        if not max_overlap or not text_part:
            return ""
        raw = text_part[-max_overlap:]
        idx = raw.find(" ")
        return raw[idx + 1 :] if 0 <= idx < len(raw) - 1 else raw


    result: list[tuple[str, str]] = []
    for heading_path, body in sections:
        units = body.splitlines(keepends=True)
        part = ""
        for unit in units:
            if len(part) + len(unit) > size and part:
                result.append((heading_path, part.strip()))
                part = _snap_overlap(part, overlap)
            if len(unit) > size:
                while len(unit) > size:
                    take = size - len(part)
                    if take <= 0:
                        result.append((heading_path, part.strip()))
                        part = ""
                        take = size
                    part += unit[:take]
                    unit = unit[take:]
                    result.append((heading_path, part.strip()))
                    part = _snap_overlap(part, overlap)
            part += unit
        if part.strip():
            result.append((heading_path, part.strip()))
    return [(heading, body) for heading, body in result if body]
