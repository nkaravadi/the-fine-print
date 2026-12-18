"""Corpus loading for The Fine Print.

Corpus layout (produced by corpus/fineprint/fetch_corpus.py):
    corpus/fineprint/docs/<site-slug>-<tos|privacy>.txt   raw extracted text
    corpus/fineprint/index.json                           provenance (may lag)

Document text is stored verbatim so quotes can be substring-verified.
This module loads whatever documents exist right now, splits each into
sections with stable labels, and assembles the whole corpus into one
prompt block for a single Savant request.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent


def corpus_dir() -> Path:
    env = os.environ.get("FINEPRINT_CORPUS")
    if env:
        return Path(env)
    # Bundled snapshot committed with the repo (clone-and-run demo).
    bundled = APP_DIR / "corpus" / "fineprint"
    if (bundled / "docs").exists():
        return bundled
    # Dev layout: apps/fine-print/ next to a live corpus/fineprint/ crawl.
    candidate = APP_DIR.parent.parent / "corpus" / "fineprint"
    if candidate.exists():
        return candidate
    return bundled


@dataclass
class Document:
    site: str            # slug, e.g. "google"
    doc: str             # "tos" | "privacy" | other
    path: Path
    source_url: str | None = None
    fetched: str | None = None
    _text: str | None = field(default=None, repr=False)

    @property
    def key(self) -> str:
        return f"{self.site}:{self.doc}"

    @property
    def text(self) -> str:
        if self._text is None:
            self._text = self.path.read_text(encoding="utf-8", errors="replace")
        return self._text

    @property
    def chars(self) -> int:
        return len(self.text)


@dataclass
class Section:
    label: str           # slug used in citations, e.g. "sharing-your-information"
    heading: str
    text: str


_HEADING_NUM = re.compile(r"^(\d+(\.\d+)*)[.)]?\s+\S")
_SENTENCE_END = re.compile(r"[.!?;:,]$")


def _looks_like_heading(line: str) -> bool:
    line = line.strip()
    if not (3 <= len(line) <= 90):
        return False
    if _SENTENCE_END.search(line) and not _HEADING_NUM.match(line):
        return False
    words = line.split()
    if len(words) > 12:
        return False
    # Title Case, ALL CAPS, or numbered headings
    alpha = [w for w in words if any(c.isalpha() for c in w)]
    if not alpha:
        return False
    titled = sum(1 for w in alpha if w[0].isupper())
    return titled / len(alpha) >= 0.6 or _HEADING_NUM.match(line) is not None


def slugify(text: str, max_len: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "section"


def split_sections(text: str) -> list[Section]:
    """Split raw document text into labeled sections by heading lines."""
    sections: list[Section] = []
    heading, buf = "Beginning", []
    seen: dict[str, int] = {}

    def flush():
        body = "\n".join(buf).strip()
        if not body:
            return
        label = slugify(heading)
        seen[label] = seen.get(label, 0) + 1
        if seen[label] > 1:
            label = f"{label}-{seen[label]}"
        sections.append(Section(label=label, heading=heading, text=body))

    for line in text.splitlines():
        if _looks_like_heading(line) and any(b.strip() for b in buf):
            flush()
            heading, buf = line.strip(), []
        else:
            buf.append(line)
    flush()
    if not sections:
        sections = [Section(label="full-text", heading="Full text", text=text.strip())]
    return sections


class Corpus:
    def __init__(self, base: Path | None = None):
        self.base = base or corpus_dir()
        self.documents: list[Document] = []
        self._load()

    def _load(self) -> None:
        docs_dir = self.base / "docs"
        provenance: dict[str, dict] = {}
        index_path = self.base / "index.json"
        if index_path.exists():
            try:
                data = json.loads(index_path.read_text(encoding="utf-8"))
                for entry in data.get("documents", []):
                    if entry.get("status") in ("ok", "cached"):
                        slug = entry.get("slug") or entry.get("site_slug") or slugify(entry.get("site", ""))
                        doc = entry.get("doc_type") or entry.get("doc") or entry.get("type", "")
                        provenance[f"{slug}:{doc}"] = entry
            except (ValueError, OSError):
                provenance = {}
        if docs_dir.exists():
            for path in sorted(docs_dir.glob("*.txt")):
                stem = path.stem
                site, _, doc = stem.rpartition("-")
                if not site:
                    site, doc = stem, "tos"
                prov = provenance.get(f"{site}:{doc}", {})
                self.documents.append(Document(
                    site=site, doc=doc, path=path,
                    source_url=prov.get("source_url") or prov.get("url"),
                    fetched=prov.get("fetch_date") or prov.get("fetched") or prov.get("date"),
                ))

    @property
    def sites(self) -> list[str]:
        return sorted({d.site for d in self.documents})

    @property
    def total_chars(self) -> int:
        return sum(d.chars for d in self.documents)

    @property
    def est_tokens(self) -> int:
        return self.total_chars // 4

    def text_map(self) -> dict[str, str]:
        """'site:doc' -> raw text, for quote verification."""
        return {d.key: d.text for d in self.documents}

    def assemble(self) -> str:
        """Whole corpus as one labeled prompt block.

        Every section is preceded by a [[site:doc:section]] marker so the
        model can cite precisely and we can verify quotes afterwards.
        """
        parts: list[str] = []
        for doc in self.documents:
            parts.append(f"\n===== DOCUMENT {doc.site}:{doc.doc} "
                         f"(source: {doc.source_url or 'unknown'}) =====")
            for sec in split_sections(doc.text):
                parts.append(f"\n[[{doc.site}:{doc.doc}:{sec.label}]] {sec.heading}\n{sec.text}")
        return "\n".join(parts)

    def stats(self) -> dict:
        return {
            "sites": len(self.sites),
            "documents": len(self.documents),
            "chars": self.total_chars,
            "est_tokens": self.est_tokens,
            "corpus_dir": str(self.base),
        }
