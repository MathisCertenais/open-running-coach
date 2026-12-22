"""Render the French privacy notice Markdown as a self-contained HTML page.

The source is ``docs/privacy/NOTICE.fr.md``. Only the standard library is used:
the notice needs headings, bullet lists, bold text, paragraphs and links, and
the page must work without JavaScript (issue #19).
"""

from __future__ import annotations

import re
from html import escape

_TITLE = "Information sur le traitement de tes données"
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_AUTOLINK = re.compile(r"https?://[^\s<]+")
_TRAILING_PUNCTUATION = ".,;:!?"

_STYLE = """
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0 auto; max-width: 46rem; padding: 20px 16px 48px;
    font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 16px; line-height: 1.6; color: #1f2937; background: #ffffff;
  }
  h1 { font-size: 1.6rem; line-height: 1.25; margin: 0 0 1rem; }
  h2 { font-size: 1.2rem; margin: 1.8rem 0 .6rem; }
  h3 { font-size: 1.05rem; margin: 1.4rem 0 .5rem; }
  p, li { overflow-wrap: anywhere; }
  ul { padding-left: 1.25rem; }
  li { margin: .35rem 0; }
  a { color: #9a3412; }
  strong { font-weight: 650; }
  @media (min-width: 640px) { body { padding: 36px 24px 64px; } }
  @media (prefers-color-scheme: dark) {
    body { color: #e5e7eb; background: #0b0e11; }
    a { color: #fb923c; }
  }
""".strip()


def _autolink(text: str) -> str:
    """Turn bare http(s) URLs into links, keeping trailing punctuation out."""

    def replace(match: re.Match) -> str:
        url = match.group(0)
        trailing = ""
        while url and url[-1] in _TRAILING_PUNCTUATION:
            trailing = url[-1] + trailing
            url = url[:-1]
        if not url:
            return match.group(0)
        return f'<a href="{url}">{url}</a>{trailing}'

    return _AUTOLINK.sub(replace, text)


def _inline(text: str) -> str:
    """Render one line/paragraph of inline Markdown (escape first)."""
    out = escape(text)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    out = _LINK.sub(r'<a href="\2">\1</a>', out)
    out = _autolink(out)
    return out


def _paragraph(lines: list[str]) -> str:
    return f"<p>{_inline(' '.join(line.strip() for line in lines))}</p>"


def _list(items: list[list[str]]) -> str:
    rendered = "".join(
        f"<li>{_inline(' '.join(part.strip() for part in item))}</li>" for item in items
    )
    return f"<ul>{rendered}</ul>"


def render_notice(markdown_text: str) -> str:
    """Convert the notice Markdown subset into a complete HTML document."""
    blocks = re.split(r"\n\s*\n", markdown_text.strip())
    body: list[str] = []
    for block in blocks:
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        first = lines[0].strip()
        if first.startswith("#"):
            level = len(first) - len(first.lstrip("#"))
            level = max(1, min(6, level))
            body.append(f"<h{level}>{_inline(first[level:].strip())}</h{level}>")
        elif first.startswith("- "):
            items: list[list[str]] = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("- "):
                    items.append([stripped[2:]])
                elif items:
                    items[-1].append(stripped)
            body.append(_list(items))
        else:
            body.append(_paragraph(lines))
    content = "\n".join(body)
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(_TITLE)}</title>
<style>
{_STYLE}
</style>
</head>
<body>
<main>
{content}
</main>
</body>
</html>
"""
