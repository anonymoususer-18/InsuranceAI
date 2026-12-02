"""Parse knowledge-base markdown files and split them into retrievable chunks.

Each chunk keeps its heading path ("Health plan wordings > Lotus Complete Care > Waiting periods")
and that path is prepended to the text that gets embedded and indexed (a "contextual chunk
header"), so a short section like "Waiting periods" still knows which plan it belongs to.
"""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_CHARS = 1100  # sections longer than this are split on paragraph boundaries


def parse_heading(line: str) -> tuple[int, str] | None:
    """Return (level, title) for a markdown '#'..'###' heading, else None.

    Plain string parsing (linear time) instead of a backtracking regex.
    """
    level = len(line) - len(line.lstrip("#"))
    if not 1 <= level <= 3 or line[level : level + 1] not in (" ", "\t"):
        return None
    title = line[level:].strip()
    return (level, title) if title else None


@dataclass
class Document:
    doc_id: str
    title: str
    category: str
    doc_type: str
    body: str
    content_hash: str
    meta: dict[str, str] = field(default_factory=dict)


@dataclass
class Chunk:
    doc_id: str
    ordinal: int
    heading: str  # "Doc title > Section > Subsection"
    section: str  # last heading only, for display
    text: str  # body text of the chunk (what we show and cite)

    @property
    def indexed_text(self) -> str:
        """What we embed and index: heading path + body."""
        return f"{self.heading}\n{self.text}"


def parse_document(path: Path) -> Document:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    if raw.startswith("---"):
        _, header, body = raw.split("---", 2)
        for line in header.strip().splitlines():
            key, _, value = line.partition(":")
            if key.strip():
                meta[key.strip()] = value.strip()
    title = meta.get("title") or path.stem.replace("-", " ").title()
    return Document(
        doc_id=path.stem,
        title=title,
        category=meta.get("category", "general"),
        doc_type=meta.get("doc_type", "guide"),
        body=body.strip(),
        content_hash=hashlib.sha256(raw.encode()).hexdigest(),
        meta=meta,
    )


def load_corpus(directory: Path) -> list[Document]:
    return [parse_document(p) for p in sorted(directory.glob("*.md"))]


def _split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    parts: list[str] = []
    current = ""
    for para in paragraphs:
        if current and len(current) + len(para) + 2 > limit:
            parts.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        parts.append(current)
    return parts


def chunk_document(doc: Document) -> list[Chunk]:
    """Split on level-2/3 headings; level-1 is the document title."""
    path: list[str] = [doc.title]
    sections: list[tuple[list[str], list[str]]] = []  # (heading path, lines)
    lines: list[str] = []

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            sections.append((list(path), [body]))

    for line in doc.body.splitlines():
        heading = parse_heading(line)
        if heading is None:
            lines.append(line)
            continue
        flush()
        lines = []
        level, title = heading
        if level == 1:
            path = [doc.title]
        elif level == 2:
            path = [doc.title, title]
        else:
            path = [*path[:2], title]
    flush()

    chunks: list[Chunk] = []
    for heading_path, (body,) in sections:
        for part in _split_long(body):
            chunks.append(
                Chunk(
                    doc_id=doc.doc_id,
                    ordinal=len(chunks),
                    heading=" > ".join(heading_path),
                    section=heading_path[-1],
                    text=part,
                )
            )
    return chunks
