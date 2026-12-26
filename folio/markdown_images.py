"""Resolve image references against a single, explicitly selected directory."""

from __future__ import annotations

import base64
import hashlib
import math
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pymupdf as pdf

TYPES = {
    ".svg": "svg+xml",
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".webp": "webp",
    ".avif": "avif",
}
MAX_IMAGE = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024


def relative_image(parent: Path, src: str) -> Path | None:
    """Resolve ../ only while still inside the import. Never accept a filesystem root."""
    try:
        url = urlsplit(src)
        path = Path(unquote(url.path, errors="strict"))
    except ValueError:
        return None
    if (
        url.scheme
        or url.netloc
        or path.is_absolute()
        or path.suffix.lower() not in TYPES
        or "\\" in str(path)
        or ":" in str(path)
        or "\0" in str(path)
    ):
        return None
    parts = []
    for part in (parent / path).parts:
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part.startswith(".") or part == "/":
            return None
        else:
            parts.append(part)
    return Path(*parts)


class References(HTMLParser):
    """Use rendered tags so code examples are ignored and reference-style links work."""

    def __init__(self, html, parent):
        super().__init__()
        self.parent = parent
        self.paths: dict[str, Path] = {}
        self.tags: list[tuple[str, str]] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        attrs = dict(attrs)
        src = attrs.get("src") or ""
        if path := relative_image(self.parent, src):
            self.paths[src] = path
            self.tags.append((src, attrs.get("alt") or ""))

    def load(self, read):
        # Only the caller can open files. A browser upload supplies a dictionary
        # of selected files, and directory sync opens relative to a pinned fd.
        images = {}
        remaining = MAX_TOTAL
        for src, path in self.paths.items():
            limit = min(MAX_IMAGE, remaining)
            data = read(path, limit)
            if data and len(data) <= limit:
                remaining -= len(data)
                mime = TYPES[path.suffix.lower()]
                images[src] = f"data:image/{mime};base64," + base64.b64encode(data).decode("ascii")
        return images


def fingerprint(doc, images):
    """Include the mapping as identical Markdown in two folders can show different figures."""
    digest = hashlib.sha256(doc.encode())
    for src, data in images.items():
        digest.update(src.encode() + b"\0")
        digest.update(hashlib.sha256(data.encode()).digest())
    return digest.hexdigest()


def gallery(images):
    """Print only the approved data URLs, one per page, for a fixed-layout upgrade."""
    return (
        "<style>body{margin:0}img{display:block;width:100%;max-height:245mm;"
        "object-fit:contain}img+img{break-before:page}</style>"
        + "".join(f'<img src="{data}">' for data in images.values())
    )


def _locations(doc, tags, protected):
    """Locate the old printer's bracketed descriptions across Japanese line breaks."""
    pages = []
    for page in doc:
        for link in page.get_links():
            protected[page.number + 1] = protected[link.get("page", -1) + 1] = 0
        lines = []
        for block in page.get_text("dict", flags=0)["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"])
                lines.append(("".join(text.split()), pdf.Rect(line["bbox"])))
        pages.append(lines)

    positions = defaultdict(list)
    start = 0
    for src, alt in tags:
        label = "〔" + "".join(alt.split()) + "〕"
        for p in range(start, len(doc)):
            lines = pages[p]
            text = "".join(s for s, _ in lines)
            offset = text.find(label)
            if offset < 0:
                continue
            end = offset + len(label)
            area = pdf.Rect()
            cursor = 0
            for i, (s, rect) in enumerate(lines):
                if cursor < end and cursor + len(s) > offset:
                    area |= rect
                cursor += len(s)
                if cursor >= end:
                    break
            positions[p].append((src, area, label))
            pages[p] = lines[i + 1 :]
            start = p
            break
        else:
            # No reliable anchor (e.g. empty alt). Still expose the figure.
            positions[len(doc) - 1].append((src, None, label))
    return positions


def _make_space(doc, page, area, label, height, protected):
    """Split only at a standalone old image line, never across a mark or link."""
    bounds = page.rect
    if area and page.mediabox.y1 - protected < area.y0 - 2 and hasattr(page, "clip_to_rect"):
        strip = pdf.Rect(0, area.y0 - 2, bounds.width, area.y1 + 2)
        if "".join(page.get_text(clip=strip).split()) == label:
            top = pdf.Rect(0, 0, bounds.width, strip.y0)
            bottom = pdf.Rect(0, strip.y1, bounds.width, bounds.height)
            delta = max(0, math.ceil(height - strip.height))
            # Keep the original page object and its destinations. Move just
            # the lower fragment, including its selectable text and equations.
            with pdf.open() as fragment:
                fragment.insert_pdf(doc, from_page=page.number, to_page=page.number)
                fragment[0].clip_to_rect(bottom)
                page.clip_to_rect(top)
                for i, (_, _, p, dest) in enumerate(doc.get_toc(simple=False)):
                    point = dest.get("to")
                    if p == page.number + 1 and point and point.y >= bottom.y0:
                        doc.set_toc_item(i, kind=pdf.LINK_GOTO, pno=p, to=point + (0, delta))
                page.set_mediabox(page.mediabox + (0, -delta, 0, 0))
                if fragment[0].get_bboxlog():
                    page.show_pdf_page(bottom + (0, delta, 0, delta), fragment, 0, clip=bottom)
            return strip.y0
    # Extending the lower edge leaves every existing PDF coordinate intact.
    page.set_mediabox(page.mediabox + (0, -height - 24, 0, 0))
    return bounds.height - 12


def restore(old, target, figures, tags, images, protected):
    """Repair an annotated copy without renumbering any page. Called under PDF_LOCK."""
    with pdf.open(old) as doc, pdf.open(figures) as gallery_pdf:
        if len(images) != len(gallery_pdf):
            raise ValueError("Unexpected figure pagination")
        numbers = {src: i for i, src in enumerate(images)}
        chosen = [(src, alt) for src, alt in tags if src in numbers]
        for p, locations in _locations(doc, chosen, protected).items():
            page = doc[p]
            for src, area, label in locations:
                index = numbers[src]
                clip = pdf.Rect()
                for _, box in gallery_pdf[index].get_bboxlog():
                    clip |= pdf.Rect(box)
                clip = (clip + (-1, -1, 1, 1)) & gallery_pdf[index].rect
                height = math.ceil(clip.height)
                anchor = protected.get(p + 1, math.inf) if len(locations) == 1 else 0
                y = _make_space(doc, page, area, label, height, anchor)
                x = (page.rect.width - clip.width) / 2
                page.show_pdf_page(
                    pdf.Rect(x, y, x + clip.width, y + height), gallery_pdf, index, clip=clip
                )
        doc.save(target, garbage=3, deflate=True)
        return len(doc)
