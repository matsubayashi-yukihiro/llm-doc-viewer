"""Lay out self-contained HTML and Markdown as searchable, fixed pages."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pymupdf as pdf

from .markdown_math import markdown_parser


class PaginationError(Exception):
    """The source cannot be split into a bounded number of pages."""


class BrowserUnavailable(Exception):
    """The HTML printer could not start."""


def render_html(source: Path, target: Path, *, structure=False):
    """Print via Chromium so MathML, SVG and print styles retain their semantics."""
    html = decode(source.read_bytes(), "html")
    return chromium(html, target, "--structure" if structure else None)


class _HtmlFeatures(HTMLParser):
    """Classify the original HTML without loading resources or running scripts."""

    script = controls = content = mathjax = False
    skip = ""

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in {"style", "title", "script", "noscript"}:
            self.skip = tag
        if tag == "script":
            attributes = dict(attrs)
            src = (attributes.get("src") or "").lower()
            kind = (attributes.get("type") or "").split(";")[0].strip().lower()
            self.mathjax |= "mathjax" in src
            self.script |= (not src or src.startswith("data:")) and kind in {
                "", "module", "text/javascript", "application/javascript",
                "text/ecmascript", "application/ecmascript",
            }
        elif tag in {"noscript", "canvas", "input", "select", "button", "output"}:
            self.controls = True
        elif tag in {"img", "svg", "math"}:
            self.content = True

    def handle_endtag(self, tag):
        if self.skip == tag:
            self.skip = ""

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.content = True


# Imported sources are content-addressed. Cache only the two flags, not
# document text, across chat refreshes and reader loads.
@lru_cache(maxsize=256)
def _html_features(source: Path) -> tuple[bool, bool]:
    features = _HtmlFeatures()
    html = decode(source.read_bytes(), "html")
    try:
        features.feed(html)
        features.close()
    except (ValueError, AssertionError):
        return False, False
    # A script on a printable article may be incidental.
    dynamic = features.script and (features.controls or not features.content)
    return dynamic or features.mathjax, features.mathjax


def prefer_interactive(source: Path) -> bool:
    try:
        return source.is_file() and _html_features(source)[0]
    except (OSError, ValueError):
        return False  # Keep the stored PDF readable if the original is unavailable.


def interactive_html(source: Path) -> str:
    html = decode(source.read_bytes(), "html")
    # MathJax CDN loaders cannot run offline. Use the bundled TeX renderer
    # for these documents only, producing native MathML without web fonts.
    if not _html_features(source)[1]:
        return html
    dist = Path(__file__).resolve().parents[1] / "node_modules/katex/dist"
    for name in ("katex.min.js", "contrib/auto-render.min.js"):
        html += "<script>" + (dist / name).read_text(encoding="utf-8") + "</script>"
    return html + r"""
<script>
document.addEventListener("DOMContentLoaded", () => {
  renderMathInElement(document.body, {
    output: "mathml", trust: false, maxSize: 30,
    delimiters: [
      {left: "$$", right: "$$", display: true},
      {left: "\\[", right: "\\]", display: true},
      {left: "\\(", right: "\\)", display: false},
      {left: "$", right: "$", display: false}
    ]
  })
})
</script>"""


def readable_source(source: Path, kind: str):
    """Read one imported file. Keep Markdown syntax and visible HTML structure."""
    text = decode(source.read_bytes(), kind)
    if kind == "markdown":
        md = markdown_parser()
        tokens = md.parse(text)
        if not any(
            item.type in {"html_block", "html_inline"}
            for token in tokens
            for item in [token, *(token.children or [])]
        ):
            return re.sub(r"(?i)data:image/[^\s)]+", "[埋め込み画像]", text)
        # Inline HTML may hide comments, script elements, or non-print content.
        text = md.renderer.render(tokens, md.options, {})
    return chromium(text, "-", "--read")


def chromium(html, target, mode):
    script = Path(__file__).resolve().parents[1] / "scripts" / "render-html.mjs"
    read_output = mode in ("--read", "--structure")
    # Do not pass API keys, model settings or the original filename to the printer.
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH", "PLAYWRIGHT_BROWSERS_PATH")
        if key in os.environ
    }
    try:
        result = subprocess.run(
            ["node", script, target, *([mode] if mode else [])],
            input=html.encode(),
            stdout=subprocess.PIPE if read_output else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=60,
        )
    except FileNotFoundError as exc:
        raise BrowserUnavailable from exc
    if result.returncode == 2:
        raise BrowserUnavailable
    if result.returncode:
        raise ValueError("HTML printing failed or the page has no visible content")
    if read_output:
        return json.loads(result.stdout)


# MuPDF uses points for the page and the body font. Keep code and long URLs
# inside the printable area, including in a narrow table cell.
CSS = """
body { margin: 0; color: #22252a; font-family: sans-serif; line-height: 1.65;
       overflow-wrap: break-word; }
script, iframe, object, embed, template, [hidden] { display: none !important; }
h1, h2, h3, h4, h5, h6 { line-height: 1.35; page-break-after: avoid; }
h1 { font-size: 1.85em; padding-bottom: 0.4em; border-bottom: 1pt solid #dfdfdf; }
h2 { font-size: 1.45em; margin-top: 1.35em; }
h3 { font-size: 1.2em; }
p { margin: 0.8em 0; }
blockquote { margin: 1em 0; padding: 0 1em; color: #555b67; border-left: 3pt solid #ed734e; }
code { font-family: monospace; background-color: #f2f4f7; }
pre { white-space: pre-wrap; overflow-wrap: break-word; line-height: 1.45;
      font-size: 0.92em; padding: 0.9em; background-color: #f2f4f7; }
table { width: 100%; border-collapse: collapse; margin: 0.8em 0; }
th, td { padding: 0.4em 0.75em; border: 0.7pt solid #cfd3da; }
th { background: #f2f4f7; }
img, svg { max-width: 100%; }
a { color: #215fa5; }
"""


def decode(raw: bytes, kind: str) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Older Japanese HTML often declares Shift_JIS or EUC-JP.
            charset = re.search(rb"<meta\s[^>]*?charset\s*=\s*[\"']?([\w-]+)", raw[:4096], re.I)
            enc = charset[1].lower().replace(b"_", b"-") if charset else b""
            legacy = {
                b"shift-jis": "cp932",
                b"sjis": "cp932",
                b"windows-31j": "cp932",
                b"euc-jp": "euc_jp",
            }
            if kind != "html" or enc not in legacy:
                raise
            text = raw.decode(legacy[enc])
    if not text.strip() or "\0" in text:
        raise ValueError("Empty or binary document")
    return text


def markdown_html(source: Path) -> tuple[str, bool]:
    return markdown_content(source.read_bytes())


def markdown_content(raw: bytes) -> tuple[str, bool]:
    text = decode(raw, "markdown")
    env = {}
    html = markdown_parser().render(text, env)
    return html, env.get("has_math", False)


def print_markdown(html: str, target: Path, images=None):
    # Chromium handles TeX, SVG images and tables that Story cannot paginate.
    style = (
        CSS
        + """
    td, th { overflow-wrap: anywhere; vertical-align: middle; }
    img { max-height: 245mm; object-fit: contain; break-inside: avoid; }
    p:has(> img:only-child) { break-after: avoid; }
    """
    )
    chromium(
        json.dumps(
            {
                "html": f'<!doctype html><html lang="ja"><style>{style}</style><body>{html}',
                "images": images or {},
            },
            ensure_ascii=False,
        ),
        target,
        "--markdown",
    )


def render_markdown(html: str, target: Path, creator: str) -> int:
    """Called under PDF_LOCK. Only the generated PDF is served to the browser."""
    # An empty archive gives the layout engine no directory or URL to resolve
    # files against. Story lays out text, CSS and embedded images without a JS VM.
    story = pdf.Story(html, user_css=CSS, em=11.5, archive=pdf.Archive())
    paper = pdf.paper_rect("a4")
    content = paper + (48, 46, -48, -46)
    toc = []
    levels = []
    anchors = {}
    links = []

    def page_box(number, filled):
        # An oversized element or a forced break at the very start can keep
        # Story asking for another page forever, sometimes with nonempty bounds.
        if number >= 2000 or (number and pdf.Rect(filled).is_empty):
            raise PaginationError
        return paper, content, None

    def position(item):
        if not item.open_close & 1:
            return
        if item.heading and item.text:
            while levels and levels[-1] >= item.heading:
                levels.pop()
            levels.append(item.heading)
            toc.append([len(levels), item.text, item.page_num, max(0, item.rect[1] - 12)])
            if not item.id:
                slug = re.sub(r"[^\w\s-]", "", item.text.lower()).strip().replace(" ", "-")
                item.id = slug
                i = 1
                while item.id in anchors:
                    item.id = f"{slug}-{i}"
                    i += 1
        if item.id:
            anchors.setdefault(item.id, (item.page_num - 1, pdf.Point(item.rect[:2])))
        if item.href and item.href.startswith("#") and not pdf.Rect(item.rect).is_empty:
            page, rect, name = item.page_num - 1, pdf.Rect(item.rect), unquote(item.href[1:])
            # Story can emit one link per Japanese character. Join adjacent
            # runs on the same line into one clickable area.
            if links:
                last_page, last, last_name = links[-1]
                if (page, name, rect.y0) == (last_page, last_name, last.y0) and abs(
                    rect.x0 - last.x1
                ) < 1:
                    last.include_rect(rect)
                    return
            links.append((page, rect, name))

    # Resolve forward references after pagination. Broken and external links
    # remain readable without becoming PDF actions.
    stream = io.BytesIO()
    with pdf.DocumentWriter(stream) as writer:
        story.write(writer, page_box, positionfn=position)
    with pdf.open(stream=stream, filetype="pdf") as doc:
        if not any(page.get_bboxlog() for page in doc):
            raise ValueError("No visible content")
        for page, rect, name in links:
            if name in anchors:
                dest, point = anchors[name]
                doc[page].insert_link(
                    {"kind": pdf.LINK_GOTO, "from": rect, "page": dest, "to": point}
                )
        if toc:
            doc.set_toc(toc)
        doc.set_metadata({**doc.metadata, "creator": creator})
        doc.subset_fonts()
        doc.save(target, garbage=3, deflate=True)
        return doc.page_count
