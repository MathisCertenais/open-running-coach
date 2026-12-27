"""Build ``llms.txt`` and ``llms-full.txt`` from the static HTML pages.

Dev-only, standard library only: the site has no runtime build step. Run it
from the repository after editing a page, then commit the two generated files:

    python site/tools/build_llms.py           # write site/llms.txt + llms-full.txt
    python site/tools/build_llms.py --check   # exit 1 if the committed files differ

Both files follow the llmstxt.org layout: a level-1 title, a blockquote
summary, then link sections. ``llms-full.txt`` reproduces the ``<main>`` text of
every French and English page in Markdown, with language code and canonical URL.
"""

from __future__ import annotations

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parents[1]
SITE = "https://running.mathiscertenais.com"
GITHUB = "https://github.com/MathisCertenais/open-running-coach"
LICENSE = "https://www.gnu.org/licenses/agpl-3.0.html"

# Every indexable page, grouped for llms.txt. Order is the reading order:
# French then English within each section.
SECTIONS: list[tuple[str, list[str]]] = [
    ("Product", ["index.html", "en/index.html"]),
    (
        "Guides",
        [
            "guides/acwr.html",
            "guides/exporter-strava.html",
            "guides/auto-heberger.html",
            "en/guides/acwr.html",
            "en/guides/export-strava.html",
            "en/guides/self-host.html",
        ],
    ),
    ("Glossary", ["lexique.html", "en/glossary.html"]),
    ("Early access", ["pilote.html", "en/pilot.html"]),
    ("Privacy", ["confidentialite.html", "en/privacy.html"]),
]

PAGE_ORDER: list[str] = [page for _, pages in SECTIONS for page in pages]

_HOME_LABELS = {
    "index.html": "Coach Running (français)",
    "en/index.html": "Coach Running (English)",
}

_SUMMARY = (
    "Coach Running is a free, open-source (AGPL-3.0) running analysis and\n"
    "> coaching app. It reads KMZ, GPX, TCX or FIT files, computes training load,\n"
    "> ACWR, CTL/ATL/TSB, 80/20 intensity distribution, VO2max and race\n"
    "> predictions, then builds a periodised race plan. The site is bilingual:\n"
    "> French pages live at the root, English pages under /en/."
)

_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
# Figure captions and the zoom dialog are UI chrome (counters, scroll hint,
# highlight legends): their real text is the alt text, not page copy.
_SKIPPED = {"dialog", "figure", "nav", "script", "style", "svg"}
_BLOCK_END = {"p", "li", "summary", "dt", "dd", "div", "blockquote"}
_HEADINGS = {"h1", "h2", "h3", "h4"}


def _absolute(href: str) -> str | None:
    """Return the URL to print for an anchor, or None to keep only its text."""
    if not href or href.startswith("#"):
        return None
    if href.startswith("/"):
        return SITE + href
    if href.startswith(("http://", "https://", "mailto:")):
        return href
    return None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class _PageParser(HTMLParser):
    """Collect page metadata and turn the ``<main>`` block into Markdown."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.canonical = ""
        self.description = ""
        self.title = ""
        self.h1 = ""
        self.blocks: list[str] = []
        self._in_title = False
        self._title_buf: list[str] = []
        self._in_main = False
        self._skip = 0
        self._heading = 0
        self._skip_h1 = 0
        self._pre = False
        self._pre_buf: list[str] = []
        self._lists: list[str] = []
        self._buf: list[str] = []
        self._formats: list[tuple[int, str, str]] = []

    # -- parsing hooks -------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {name: value or "" for name, value in attrs}
        if tag == "html":
            self.lang = attr.get("lang", "")
        elif tag == "link" and attr.get("rel") == "canonical":
            self.canonical = attr.get("href", "")
        elif tag == "meta" and attr.get("name") == "description":
            self.description = attr.get("content", "")
        elif tag == "title":
            self._in_title = True
            self._title_buf = []
        elif tag == "main":
            self._in_main = True
            return
        if not self._in_main:
            return
        if self._skip:
            if tag not in _VOID:
                self._skip += 1
            return
        if tag in _SKIPPED:
            self._skip = 1
            return
        if tag in _HEADINGS:
            self._heading = int(tag[1])
            self._buf = []
            if tag == "h1" and not self.h1:
                self._skip_h1 = 1
            return
        if tag == "pre":
            self._pre = True
            self._pre_buf = []
            return
        if tag in ("ul", "ol"):
            self._lists.append(tag)
            return
        if tag == "a":
            href = _absolute(attr.get("href", ""))
            if href is not None:
                self._formats.append((len(self._buf), "link", href))
            return
        if tag in ("strong", "b"):
            self._formats.append((len(self._buf), "wrap", "**"))
            return
        if tag in ("em", "i"):
            self._formats.append((len(self._buf), "wrap", "*"))
            return
        if tag == "code" and not self._pre:
            self._formats.append((len(self._buf), "wrap", "`"))
            return
        if tag == "br":
            self._buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
            self.title = _clean("".join(self._title_buf))
            return
        if tag == "main":
            self._in_main = False
            return
        if not self._in_main:
            return
        if self._skip:
            if tag not in _VOID:
                self._skip -= 1
            return
        if tag in _HEADINGS:
            text = self._take()
            level, self._heading = self._heading, 0
            if self._skip_h1:
                self._skip_h1 = 0
                self.h1 = text
                return
            if text:
                self._emit("#" * min(level, 6) + " " + text)
            return
        if tag == "pre":
            self._pre = False
            code = "".join(self._pre_buf).strip("\n")
            self._pre_buf = []
            if code:
                self._emit("```\n" + code + "\n```")
            return
        if tag in ("ul", "ol"):
            if self._lists:
                self._lists.pop()
            return
        if tag == "a":
            if self._formats and self._formats[-1][1] == "link":
                start, _, href = self._formats.pop()
                inner = self._take(start)
                self._buf.append(f"[{inner}]({href})")
            return
        if tag in ("strong", "b", "em", "i", "code"):
            if self._formats and self._formats[-1][1] == "wrap":
                start, _, marker = self._formats.pop()
                inner = self._take(start)
                self._buf.append(f"{marker}{inner}{marker}")
            return
        if tag in _BLOCK_END:
            text = self._take()
            if not text:
                return
            if tag == "li":
                ordered = bool(self._lists) and self._lists[-1] == "ol"
                self._emit(("1. " if ordered else "- ") + text)
            elif tag == "summary":
                self._emit(f"**{text}**")
            elif tag == "dt":
                self._emit(f"**{text}**")
            else:
                self._emit(text)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_buf.append(data)
        elif self._in_main and not self._skip:
            if self._pre:
                self._pre_buf.append(data)
            else:
                self._buf.append(data)

    # -- helpers -------------------------------------------------------------

    def _take(self, start: int | None = None) -> str:
        index = 0 if start is None else start
        text = _clean("".join(self._buf[index:]))
        del self._buf[index:]
        return text

    def _emit(self, block: str) -> None:
        self.blocks.append(block)

    @property
    def markdown(self) -> str:
        return "\n\n".join(self.blocks)


def _parse(path: Path) -> dict[str, str]:
    raw = path.read_text(encoding="utf-8")
    parser = _PageParser()
    parser.feed(raw)
    parser.close()
    updated = re.search(
        r'<p class="updated">.*?<time datetime="(\d{4}-\d{2}-\d{2})">', raw, re.S
    )
    return {
        "file": path.relative_to(SITE_DIR).as_posix(),
        "lang": parser.lang or "fr",
        "canonical": parser.canonical or SITE + "/",
        "title": parser.title,
        "description": parser.description,
        "h1": parser.h1,
        "markdown": parser.markdown,
        "updated": updated.group(1) if updated else "",
    }


def _label(page: dict[str, str]) -> str:
    if page["file"] in _HOME_LABELS:
        return _HOME_LABELS[page["file"]]
    suffix = " — Coach Running"
    title = page["title"]
    return title[: -len(suffix)] if title.endswith(suffix) else title


def build_llms(pages: dict[str, dict[str, str]]) -> str:
    lines = ["# Coach Running", "", f"> {_SUMMARY}", ""]
    for name, files in SECTIONS:
        lines += [f"## {name}", ""]
        for file in files:
            page = pages[file]
            lines.append(
                f"- [{_label(page)}]({page['canonical']}): {page['description']}"
            )
        lines.append("")
    lines += [
        "## Source code",
        "",
        f"- [open-running-coach on GitHub]({GITHUB}): source code under AGPL-3.0, README, ADRs and research notes.",
        f"- [AGPL-3.0 licence]({LICENSE}): the licence the application and this site's content ship under.",
        f"- [Full text of every page]({SITE}/llms-full.txt): plain Markdown of the French and English pages, with their canonical URLs.",
        "",
    ]
    return "\n".join(lines)


def build_llms_full(pages: dict[str, dict[str, str]]) -> str:
    lines = [
        "# Coach Running — full text (FR + EN)",
        "",
        "> Generated from the HTML pages by site/tools/build_llms.py. Each page is",
        "> reproduced in its own language; its language code and canonical URL",
        "> precede the text.",
        "",
        f"Site: {SITE}/ · Source: {GITHUB}",
        "",
    ]
    for file in PAGE_ORDER:
        page = pages[file]
        lines += [
            "---",
            "",
            f"## {page['lang']} · {_label(page)}",
            "",
            f"- Language: {page['lang']}",
            f"- URL: {page['canonical']}",
            f"- Title: {page['title']}",
        ]
        if page["updated"]:
            lines.append(f"- Last updated: {page['updated']}")
        lines += ["", f"# {page['h1']}", "", page["markdown"], ""]
    return "\n".join(lines)


def _pages() -> dict[str, dict[str, str]]:
    return {file: _parse(SITE_DIR / file) for file in PAGE_ORDER}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare with the committed files instead of writing them",
    )
    args = parser.parse_args(argv)
    pages = _pages()
    outputs = {
        "llms.txt": build_llms(pages),
        "llms-full.txt": build_llms_full(pages),
    }
    stale: list[str] = []
    for name, text in outputs.items():
        target = SITE_DIR / name
        if args.check:
            current = target.read_text(encoding="utf-8") if target.exists() else None
            if current != text:
                stale.append(name)
        else:
            target.write_text(text, encoding="utf-8")
    if args.check:
        if stale:
            print("out of date: " + ", ".join(stale), file=sys.stderr)
            return 1
        print("llms.txt and llms-full.txt are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
