"""Static SEO, metadata and accessibility guard for the showcase site (site/).

Stdlib only, no network and no browser: every HTML page is parsed and the
cross-page contracts (hreflang pairs, sitemap, llms files, IndexNow key) are
checked against the files on disk. Browser checks (no horizontal scroll, no
console error, screenshots) run separately against a local Pages server.
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
ORIGIN = "https://running.mathiscertenais.com"
UPDATED = "2026-12-22"
OG_IMAGE = ORIGIN + "/assets/og.png"

# file -> (served path, language, counterpart served path)
PAGES: dict[str, tuple[str, str, str]] = {
    "index.html": ("/", "fr", "/en/"),
    "en/index.html": ("/en/", "en", "/"),
    "pilote.html": ("/pilote", "fr", "/en/pilot"),
    "en/pilot.html": ("/en/pilot", "en", "/pilote"),
    "confidentialite.html": ("/confidentialite", "fr", "/en/privacy"),
    "en/privacy.html": ("/en/privacy", "en", "/confidentialite"),
    "lexique.html": ("/lexique", "fr", "/en/glossary"),
    "en/glossary.html": ("/en/glossary", "en", "/lexique"),
    "guides/acwr.html": ("/guides/acwr", "fr", "/en/guides/acwr"),
    "en/guides/acwr.html": ("/en/guides/acwr", "en", "/guides/acwr"),
    "guides/exporter-strava.html": (
        "/guides/exporter-strava",
        "fr",
        "/en/guides/export-strava",
    ),
    "en/guides/export-strava.html": (
        "/en/guides/export-strava",
        "en",
        "/guides/exporter-strava",
    ),
    "guides/auto-heberger.html": (
        "/guides/auto-heberger",
        "fr",
        "/en/guides/self-host",
    ),
    "en/guides/self-host.html": ("/en/guides/self-host", "en", "/guides/auto-heberger"),
}
FILE_BY_PATH = {path: file for file, (path, _, _) in PAGES.items()}
GUIDE_FILES = sorted(file for file in PAGES if "guides/" in file)
GLOSSARY_FILES = ["lexique.html", "en/glossary.html"]
HOME_FILES = ["index.html", "en/index.html"]
HOWTO_FILES = [
    "guides/exporter-strava.html",
    "en/guides/export-strava.html",
    "guides/auto-heberger.html",
    "en/guides/self-host.html",
]

EXPECTED_TYPES: dict[str, set[str]] = {}
for _file in PAGES:
    if _file in HOME_FILES:
        EXPECTED_TYPES[_file] = {"WebSite", "SoftwareApplication", "Person", "FAQPage"}
    elif _file in GLOSSARY_FILES:
        EXPECTED_TYPES[_file] = {
            "DefinedTermSet",
            "DefinedTerm",
            "BreadcrumbList",
            "WebPage",
            "Person",
        }
    elif _file in GUIDE_FILES:
        EXPECTED_TYPES[_file] = {"TechArticle", "BreadcrumbList", "Person"}
        if _file in HOWTO_FILES:
            EXPECTED_TYPES[_file].add("HowTo")
    else:
        EXPECTED_TYPES[_file] = {"WebPage", "BreadcrumbList", "Person"}

CRAWLERS = {
    "Googlebot",
    "Bingbot",
    "DuckDuckBot",
    "Applebot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "GPTBot",
    "PerplexityBot",
    "Perplexity-User",
    "ClaudeBot",
    "Claude-User",
    "Claude-SearchBot",
    "Google-Extended",
    "CCBot",
    "meta-externalagent",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


class _Page(HTMLParser):
    """Collect metadata, links, images, scripts and visible text of one page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self.meta: dict[str, str] = {}
        self.links: list[dict[str, str]] = []
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.anchors: list[dict[str, str]] = []
        self.images: list[dict[str, str]] = []
        self.h1: list[str] = []
        self.details: list[dict[str, str]] = []
        self._text_parts: list[str] = []
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_body = False
        self._script: dict[str, str] | None = None
        self._script_parts: list[str] = []
        self._anchor: tuple[dict[str, str], list[str]] | None = None
        self._h1_parts: list[str] | None = None
        self._details_stack: list[dict[str, str]] = []
        self._in_summary = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: value or "" for name, value in attrs}
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link":
            self.links.append(a)
        elif tag == "script":
            self._script = a
            self._script_parts = []
        elif tag == "body":
            self._in_body = True
        elif tag == "img":
            self.images.append(a)
        elif tag == "a":
            self._anchor = (a, [])
        elif tag == "h1":
            self._h1_parts = []
        elif tag == "details":
            self._details_stack.append({"summary": "", "answer": ""})
        elif tag == "summary" and self._details_stack:
            self._in_summary = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
            self.title = _norm("".join(self._title_parts))
        elif tag == "script" and self._script is not None:
            self.scripts.append((self._script, "".join(self._script_parts)))
            self._script = None
            self._script_parts = []
        elif tag == "a" and self._anchor is not None:
            attrs, parts = self._anchor
            attrs["_text"] = _norm("".join(parts))
            self.anchors.append(attrs)
            self._anchor = None
        elif tag == "h1" and self._h1_parts is not None:
            self.h1.append(_norm("".join(self._h1_parts)))
            self._h1_parts = None
        elif tag == "summary" and self._details_stack:
            self._in_summary = False
        elif tag == "details" and self._details_stack:
            block = self._details_stack.pop()
            block["summary"] = _norm(block["summary"])
            block["answer"] = _norm(block["answer"])
            self.details.append(block)
        elif tag == "body":
            self._in_body = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        if self._script is not None:
            self._script_parts.append(data)
            return
        if self._anchor is not None:
            self._anchor[1].append(data)
        if self._h1_parts is not None:
            self._h1_parts.append(data)
        if self._details_stack:
            key = "summary" if self._in_summary else "answer"
            self._details_stack[-1][key] += data
        if self._in_body:
            self._text_parts.append(data)

    @property
    def text(self) -> str:
        return _norm("".join(self._text_parts))

    def links_by_rel(self, rel: str) -> list[dict[str, str]]:
        return [link for link in self.links if link.get("rel") == rel]

    def json_nodes(self) -> list[dict[str, object]]:
        nodes: list[dict[str, object]] = []
        for _, body in self.scripts:
            nodes.extend(_objects(json.loads(body)))
        return nodes


@lru_cache(maxsize=None)
def _parsed(file: str) -> _Page:
    parser = _Page()
    parser.feed((SITE / file).read_text(encoding="utf-8"))
    parser.close()
    return parser


def _objects(node: object) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if isinstance(node, dict):
        found.append(node)
        for value in node.values():
            found.extend(_objects(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_objects(item))
    return found


def _types(nodes: list[dict[str, object]]) -> set[str]:
    types: set[str] = set()
    for node in nodes:
        kind = node.get("@type")
        if isinstance(kind, str):
            types.add(kind)
        elif isinstance(kind, list):
            types.update(str(item) for item in kind)
    return types


def _by_type(nodes: list[dict[str, object]], kind: str) -> list[dict[str, object]]:
    return [node for node in nodes if node.get("@type") == kind]


@pytest.mark.parametrize("file", sorted(PAGES))
def test_page_has_exactly_one_h1(file: str) -> None:
    page = _parsed(file)
    assert len(page.h1) == 1
    assert page.h1[0]


@pytest.mark.parametrize("file", sorted(PAGES))
def test_title_description_and_social_metadata(file: str) -> None:
    page = _parsed(file)
    path, lang, _ = PAGES[file]
    assert page.lang == lang
    assert page.title and len(page.title) <= 60
    description = page.meta["description"]
    assert 150 <= len(description) <= 160, (file, len(description))
    for key in ("og:title", "twitter:title"):
        assert page.meta[key] == page.title
    for key in ("og:description", "twitter:description"):
        assert page.meta[key] == description
    assert page.meta["og:locale"] == ("fr_FR" if lang == "fr" else "en_US")
    assert page.meta["og:locale:alternate"] == ("en_US" if lang == "fr" else "fr_FR")
    assert page.meta["og:type"] == ("article" if file in GUIDE_FILES else "website")
    for key in ("og:image", "twitter:image"):
        assert page.meta[key] == OG_IMAGE
    assert page.meta["og:image:width"] == "1200"
    assert page.meta["og:image:height"] == "630"
    assert page.meta["og:image:alt"] and page.meta["twitter:image:alt"]
    assert page.meta["twitter:card"] == "summary_large_image"
    canonical = ORIGIN + path
    assert [link["href"] for link in page.links_by_rel("canonical")] == [canonical]
    assert page.meta["og:url"] == canonical
    assert ".html" not in canonical


@pytest.mark.parametrize("file", sorted(PAGES))
def test_hreflang_triple_is_reciprocal_with_its_counterpart(file: str) -> None:
    page = _parsed(file)
    path, lang, counterpart = PAGES[file]
    fr_path, en_path = (path, counterpart) if lang == "fr" else (counterpart, path)
    expected = {
        "fr-FR": ORIGIN + fr_path,
        "en": ORIGIN + en_path,
        "x-default": ORIGIN + fr_path,
    }
    alternates = {
        link.get("hreflang"): link.get("href")
        for link in page.links_by_rel("alternate")
    }
    assert alternates == expected
    assert counterpart in FILE_BY_PATH
    other = _parsed(FILE_BY_PATH[counterpart])
    other_alternates = {
        link.get("hreflang"): link.get("href")
        for link in other.links_by_rel("alternate")
    }
    assert other_alternates == expected
    assert expected["fr-FR" if lang == "fr" else "en"] == ORIGIN + path


@pytest.mark.parametrize("file", sorted(PAGES))
def test_language_switcher_points_to_the_counterpart(file: str) -> None:
    raw = (SITE / file).read_text(encoding="utf-8")
    path, lang, counterpart = PAGES[file]
    match = re.search(r'<nav class="lang-switch"[^>]*>(.*?)</nav>', raw, re.S)
    assert match, f"{file}: missing language switcher"
    block = match.group(1)
    assert block.count('aria-current="page"') == 1
    own = re.search(rf'<a href="{re.escape(path)}"[^>]*aria-current="page"', block)
    assert own, f"{file}: active language link must carry aria-current"
    assert f'href="{counterpart}"' in block
    assert 'hreflang="fr-FR"' in block and 'hreflang="en"' in block
    assert 'lang="fr"' in block and 'lang="en"' in block


@pytest.mark.parametrize("file", sorted(list(PAGES) + ["404.html"]))
def test_stylesheets_images_and_fonts_are_local_and_images_have_alt(file: str) -> None:
    page = _parsed(file)
    stylesheets = [link["href"] for link in page.links_by_rel("stylesheet")]
    assert stylesheets == ["/style.css"]
    preloads = [link["href"] for link in page.links_by_rel("preload")]
    assert preloads == ["/assets/fonts/inter-latin.woff2"]
    assert [link["href"] for link in page.links_by_rel("icon")] == ["/favicon.svg"]
    if file in HOME_FILES:
        assert page.images, f"{file}: expected at least one screenshot"
    for image in page.images:
        assert image.get("src", "").startswith("/assets/"), image
        assert image.get("alt", "").strip(), f"{file}: image without alt"
    for link in page.links:
        for key in ("href", "src"):
            value = link.get(key, "")
            if link.get("rel") in ("stylesheet", "preload", "icon"):
                assert not value.startswith(("http://", "https://", "//")), value


@pytest.mark.parametrize("file", sorted(list(PAGES) + ["404.html"]))
def test_internal_links_are_extensionless_and_resolve(file: str) -> None:
    page = _parsed(file)
    for anchor in page.anchors:
        href = anchor.get("href", "")
        if not href or href.startswith(("http://", "https://", "mailto:", "tel:")):
            continue
        base = href.split("#", 1)[0]
        assert not base.endswith(".html"), f"{file}: extension link {href}"
        if base:
            assert base.startswith("/"), f"{file}: unexpected link {href}"
            assert base in FILE_BY_PATH, f"{file}: link to unknown page {href}"
    for anchor in page.anchors:
        assert ".pages.dev" not in anchor.get("href", "")


@pytest.mark.parametrize("file", sorted(list(PAGES) + ["404.html"]))
def test_only_json_ld_scripts_without_external_source(file: str) -> None:
    page = _parsed(file)
    for attrs, _ in page.scripts:
        assert attrs.get("type") == "application/ld+json", f"{file}: unexpected script"
        assert "src" not in attrs


@pytest.mark.parametrize("file", sorted(PAGES))
def test_json_ld_parses_and_carries_the_expected_types(file: str) -> None:
    page = _parsed(file)
    assert page.scripts, f"{file}: missing JSON-LD"
    for _, body in page.scripts:
        data = json.loads(body)
        assert data["@context"] == "https://schema.org"
    nodes = page.json_nodes()
    assert EXPECTED_TYPES[file] <= _types(nodes), file
    assert any(node.get("dateModified") == UPDATED for node in nodes), file
    for node in nodes:
        assert "aggregateRating" not in node
        assert "review" not in node


@pytest.mark.parametrize("file", sorted(PAGES))
def test_last_updated_line_is_visible_and_matches_date_modified(file: str) -> None:
    page = _parsed(file)
    _, lang, _ = PAGES[file]
    if lang == "fr":
        assert "Dernière mise à jour : 22 décembre 2026" in page.text
    else:
        assert "Last updated: December 22, 2026" in page.text
    raw = (SITE / file).read_text(encoding="utf-8")
    assert f'<time datetime="{UPDATED}">' in raw


@pytest.mark.parametrize("file", HOME_FILES)
def test_home_structured_data_matches_the_brief(file: str) -> None:
    nodes = _parsed(file).json_nodes()
    software = _by_type(nodes, "SoftwareApplication")[0]
    assert software["applicationCategory"] == "SportsApplication"
    assert software["operatingSystem"] == "Web, Android, iOS"
    assert software["isAccessibleForFree"] is True
    assert software["license"] == "https://www.gnu.org/licenses/agpl-3.0.html"
    assert software["offers"]["price"] == "0"
    features = " ".join(software["featureList"]).lower()
    for word in ("gpx", "fit", "acwr", "ctl", "80/10/10", "vo2max", "plan"):
        assert word in features, word
    person = _by_type(nodes, "Person")[0]
    assert person["name"] == "Mathis Certenais"
    assert set(person["sameAs"]) == {
        "https://github.com/MathisCertenais",
        "https://www.linkedin.com/in/mathiscertenais",
        "https://mathiscertenais.com/",
    }
    website = _by_type(nodes, "WebSite")[0]
    path, lang, _ = PAGES[file]
    assert website["url"] == ORIGIN + path
    assert website["inLanguage"] == ("fr-FR" if lang == "fr" else "en")


@pytest.mark.parametrize("file", HOME_FILES)
def test_faq_page_matches_the_visible_faq_exactly(file: str) -> None:
    page = _parsed(file)
    faq = _by_type(page.json_nodes(), "FAQPage")
    assert len(faq) == 1
    declared = [
        (question["name"], question["acceptedAnswer"]["text"])
        for question in faq[0]["mainEntity"]
    ]
    visible = [(block["summary"], block["answer"]) for block in page.details]
    assert len(visible) == 5
    assert declared == visible


@pytest.mark.parametrize("file", GUIDE_FILES)
def test_guide_article_matches_the_page_and_lists_its_sources(file: str) -> None:
    page = _parsed(file)
    nodes = page.json_nodes()
    articles = _by_type(nodes, "TechArticle")
    assert len(articles) == 1
    article = articles[0]
    assert article["headline"] == page.h1[0]
    assert article["inLanguage"] == ("fr-FR" if page.lang == "fr" else "en")
    assert article["description"] == page.meta["description"]
    assert article["datePublished"] == article["dateModified"] == UPDATED
    assert article["mainEntityOfPage"] == ORIGIN + PAGES[file][0]
    assert article["citation"] and article["isBasedOn"]
    for citation in article["citation"]:
        first_word = citation["name"].split()[0]
        assert first_word in page.text, (file, first_word)
    breadcrumb = _by_type(nodes, "BreadcrumbList")[0]
    items = breadcrumb["itemListElement"]
    assert len(items) >= 2
    assert [item["position"] for item in items] == list(range(1, len(items) + 1))
    assert items[-1]["item"] == ORIGIN + PAGES[file][0]
    assert all(item["name"] and item["item"].startswith(ORIGIN + "/") for item in items)


@pytest.mark.parametrize("file", HOWTO_FILES)
def test_howto_steps_are_visible_on_the_page(file: str) -> None:
    page = _parsed(file)
    howtos = _by_type(page.json_nodes(), "HowTo")
    assert howtos, file
    for howto in howtos:
        assert howto["name"]
        assert len(howto["step"]) >= 3
        for step in howto["step"]:
            assert step["@type"] == "HowToStep"
            assert step["name"] and step["text"]
            assert _norm(step["text"]) in page.text, (file, step["text"])


@pytest.mark.parametrize("file", GLOSSARY_FILES)
def test_glossary_has_21_terms_matching_the_defined_term_set(file: str) -> None:
    page = _parsed(file)
    assert "21 termes" in page.title or "21 terms" in page.title
    raw = (SITE / file).read_text(encoding="utf-8")
    rows = re.findall(r'<dt id="[^"]+">(.*?)</dt>\s*<dd>(.*?)</dd>', raw, re.S)

    def plain(value: str) -> str:
        return _norm(html.unescape(re.sub(r"<[^>]+>", "", value)))

    visible = [(plain(term), plain(definition)) for term, definition in rows]
    assert len(visible) == 21
    nodes = page.json_nodes()
    term_sets = _by_type(nodes, "DefinedTermSet")
    assert len(term_sets) == 1
    term_set = term_sets[0]
    path = PAGES[file][0]
    assert term_set["url"] == ORIGIN + path
    terms = term_set["hasDefinedTerm"]
    assert len(terms) == 21
    assert [(term["name"], term["description"]) for term in terms] == visible
    assert all(term["inDefinedTermSet"] == ORIGIN + path for term in terms)
    assert all(term["@type"] == "DefinedTerm" for term in terms)


def test_french_and_english_pages_mirror_each_other() -> None:
    french = [file for file in PAGES if PAGES[file][1] == "fr"]
    english = [file for file in PAGES if PAGES[file][1] == "en"]
    assert len(french) == len(english) == 7
    for file in french:
        counterpart = PAGES[file][2]
        assert counterpart in FILE_BY_PATH
        other = FILE_BY_PATH[counterpart]
        assert PAGES[other][1] == "en"
        assert PAGES[other][2] == PAGES[file][0]
    assert set(FILE_BY_PATH) == {PAGES[file][0] for file in PAGES}


def test_404_is_bilingual_noindex_and_links_to_both_homes() -> None:
    page = _parsed("404.html")
    assert page.meta.get("robots") == "noindex"
    assert len(page.title) <= 60
    assert 150 <= len(page.meta["description"]) <= 160
    assert len(page.h1) == 1
    assert "n'existe pas" in page.h1[0] and "does not exist" in page.h1[0]
    hrefs = {anchor.get("href", "") for anchor in page.anchors}
    assert {"/", "/en/"} <= hrefs
    assert page.scripts == []
    raw = (SITE / "404.html").read_text(encoding="utf-8")
    assert 'lang="fr"' in raw and 'lang="en"' in raw
    assert 'name="canonical"' not in raw


def test_robots_txt_allows_search_and_ai_crawlers_and_names_the_sitemap() -> None:
    text = (SITE / "robots.txt").read_text(encoding="utf-8")
    groups: dict[str, list[str]] = {}
    current: str | None = None
    sitemap = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            current = value
            groups.setdefault(current, [])
        elif key == "allow" and current:
            groups[current].append(value)
        elif key == "sitemap":
            sitemap = value
    assert CRAWLERS <= set(groups)
    assert "*" in groups
    for agent in CRAWLERS | {"*"}:
        assert "/" in groups[agent], agent
    assert sitemap == ORIGIN + "/sitemap.xml"
    assert "llms.txt" in text


def test_llms_files_exist_and_match_the_generator() -> None:
    llms = SITE / "llms.txt"
    full = SITE / "llms-full.txt"
    assert llms.is_file() and full.is_file()
    result = subprocess.run(
        [sys.executable, str(SITE / "tools" / "build_llms.py"), "--check"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    llms_text = llms.read_text(encoding="utf-8")
    assert llms_text.startswith("# Coach Running\n")
    assert "\n> " in llms_text
    for section in ("Product", "Guides", "Glossary", "Early access", "Privacy"):
        assert f"## {section}" in llms_text
    full_text = full.read_text(encoding="utf-8")
    for file, (path, lang, _) in PAGES.items():
        assert f"({ORIGIN}{path})" in llms_text, path
        assert f"- URL: {ORIGIN}{path}\n" in full_text, path
        assert f"- Language: {lang}\n" in full_text
        assert _parsed(file).h1[0] in full_text, path


def test_sitemap_lists_every_indexable_page_with_hreflang_alternates() -> None:
    namespaces = {
        "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
        "xhtml": "http://www.w3.org/1999/xhtml",
    }
    root = ET.fromstring((SITE / "sitemap.xml").read_bytes())
    urls = root.findall("sm:url", namespaces)
    locs = [url.findtext("sm:loc", namespaces=namespaces) for url in urls]
    expected = {ORIGIN + path for path in FILE_BY_PATH}
    assert set(locs) == expected
    assert len(locs) == len(expected) == 14
    assert all(".html" not in loc and "404" not in loc for loc in locs)
    assert all("pages.dev" not in loc for loc in locs)
    for url in urls:
        loc = url.findtext("sm:loc", namespaces=namespaces)
        path = loc[len(ORIGIN) :]
        _, lang, counterpart = PAGES[FILE_BY_PATH[path]]
        fr_path, en_path = (path, counterpart) if lang == "fr" else (counterpart, path)
        alternates = {
            link.get("hreflang"): link.get("href")
            for link in url.findall("xhtml:link", namespaces)
        }
        assert alternates == {
            "fr-FR": ORIGIN + fr_path,
            "en": ORIGIN + en_path,
            "x-default": ORIGIN + fr_path,
        }
        assert url.findtext("sm:lastmod", namespaces=namespaces) == UPDATED


def test_og_png_exists_and_is_1200_by_630() -> None:
    data = (SITE / "assets" / "og.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    assert (width, height) == (1200, 630)
    assert len(data) < 500 * 1024


def test_indexnow_key_file_exists_and_matches_its_name() -> None:
    candidates = sorted(
        path
        for path in SITE.iterdir()
        if path.is_file() and re.fullmatch(r"[0-9a-f]{32}\.txt", path.name)
    )
    assert len(candidates) == 1
    key_file = candidates[0]
    assert key_file.read_text(encoding="utf-8").strip() == key_file.stem
    assert len(key_file.stem) == 32


def test_css_has_no_external_url_or_import() -> None:
    css = (SITE / "style.css").read_text(encoding="utf-8")
    assert not re.search(r"url\(\s*['\"]?https?://", css)
    assert "@import" not in css


def _first_load_bytes(file: str) -> int:
    page = _parsed(file)
    total = (SITE / file).stat().st_size
    for link in page.links:
        href = link.get("href", "")
        if link.get("rel") in ("stylesheet", "preload") and href.startswith("/"):
            total += (SITE / href.lstrip("/")).stat().st_size
    for image in page.images:
        if image.get("loading") != "lazy":
            total += (SITE / image["src"].lstrip("/")).stat().st_size
    return total


@pytest.mark.parametrize("file", sorted(PAGES))
def test_first_load_weight_stays_under_300_kb(file: str) -> None:
    assert _first_load_bytes(file) < 300 * 1024


def test_guides_are_lighter_than_the_landing_page() -> None:
    landing = _first_load_bytes("index.html")
    assert all(_first_load_bytes(file) < landing for file in GUIDE_FILES)


# ---------------------------------------------------------------------------
# Gallery zoom: single modal <dialog>, invoker commands, radio slides, highlights
# ---------------------------------------------------------------------------
GALLERY_SLUGS = ["today", "activity", "coaching", "import", "more", "coach"]
SCREENS_DIR = SITE / "assets" / "screens"
GALLERY_WORDS = {
    "index.html": {
        "close": "Fermer",
        "prev": "Écran précédent",
        "next": "Écran suivant",
        "hint": "Fais défiler pour voir tout l'écran",
        "dialog": "agrandie",
        "legend": "Zones en surbrillance",
    },
    "en/index.html": {
        "close": "Close",
        "prev": "Previous screen",
        "next": "Next screen",
        "hint": "Scroll to see the whole screen",
        "dialog": "enlarged",
        "legend": "Highlighted zones",
    },
}
GALLERY_IMAGE_PREFIX = {
    "index.html": "/assets/screens/",
    "en/index.html": "/assets/screens/en/",
}
# Slides that carry numbered highlight zones and their text legend.
HIGHLIGHT_COUNTS = {
    "index.html": {
        "today": 3,
        "activity": 2,
        "coaching": 3,
        "import": 0,
        "more": 0,
        "coach": 0,
    },
    "en/index.html": {
        "today": 3,
        "activity": 2,
        "coaching": 3,
        "import": 0,
        "more": 0,
        "coach": 0,
    },
}


def _tags(raw: str, pattern: str) -> list[dict[str, str]]:
    """Parse every tag matching `pattern` into an attribute dictionary."""
    return [
        dict(re.findall(r'([a-z-]+)="([^"]*)"', tag))
        for tag in re.findall(pattern, raw)
    ]


def _webp_size(data: bytes) -> tuple[int, int]:
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", "not a WebP file"
    chunk = data[12:16]
    if chunk == b"VP8 ":
        assert data[23:26] == b"\x9d\x01\x2a", "unexpected VP8 frame header"
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return width, height
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    if chunk == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    raise AssertionError(f"unknown WebP chunk {chunk!r}")


@pytest.mark.parametrize("file", HOME_FILES)
def test_gallery_uses_one_dialog_driven_without_script(file: str) -> None:
    raw = (SITE / file).read_text(encoding="utf-8")
    words = GALLERY_WORDS[file]
    n = len(GALLERY_SLUGS)

    # No executable script: every <script> is a JSON-LD data block.
    scripts = re.findall(r"<script\b[^>]*>", raw)
    assert scripts and all(
        tag == '<script type="application/ld+json">' for tag in scripts
    )
    assert "onclick=" not in raw and "javascript:" not in raw

    # One modal dialog, no leftover popover attributes.
    dialogs = _tags(raw, r"<dialog[^>]*>")
    assert len(dialogs) == 1
    dialog = dialogs[0]
    assert dialog["id"] == "zoom" and dialog["class"] == "zoom"
    assert dialog["aria-labelledby"] == "zoom-title"
    assert "popover" not in dialog and "popovertarget" not in raw
    assert "popovertargetaction" not in raw
    assert 'id="zoom-title"' in raw

    # Every commandfor points at the dialog; commands are show-modal / close.
    commandfor = re.findall(r'commandfor="([^"]+)"', raw)
    assert commandfor and set(commandfor) == {"zoom"}
    commands = re.findall(r'command="([^"]+)"', raw)
    assert set(commands) == {"show-modal", "close"}
    assert len(commands) == len(commandfor) == 1 + n  # + the close button

    # Five real <button type="button"> triggers, one per capture, in slide order.
    triggers = _tags(raw, r'<button[^>]*class="shot-zoom"[^>]*>')
    assert len(triggers) == n
    for trigger in triggers:
        assert trigger.get("type") == "button"
        assert trigger.get("commandfor") == "zoom"
        assert trigger.get("command") == "show-modal"
        assert trigger.get("aria-haspopup") == "dialog"
        assert trigger.get("aria-label", "").strip()

    # One close button inside the dialog: native invoker, labelled, autofocus.
    close_buttons = _tags(raw, r'<button[^>]*class="zoom-btn zoom-close"[^>]*>')
    assert len(close_buttons) == 1
    close = close_buttons[0]
    assert close.get("type") == "button"
    assert close.get("commandfor") == "zoom" and close.get("command") == "close"
    assert close.get("aria-label") == words["close"]
    assert re.search(r"<button[^>]*\bzoom-close\b[^>]*\bautofocus\b", raw)

    # The five radio inputs drive the slides; the first slide is checked.
    radio_tags = re.findall(r'<input[^>]*class="zr"[^>]*>', raw)
    assert len(radio_tags) == n
    radios = [dict(re.findall(r'([a-z-]+)="([^"]*)"', tag)) for tag in radio_tags]
    assert [r.get("id") for r in radios] == [f"zs-{i}" for i in range(1, n + 1)]
    for index, (tag, radio) in enumerate(zip(radio_tags, radios), 1):
        assert radio.get("type") == "radio"
        assert radio.get("name") == "zoom-slide"
        assert radio.get("aria-label", "").strip()
        assert radio.get("hidden") is None
        assert (" checked" in tag) == (index == 1), tag

    # Five slide panels, each with its counter, lazy image, caption, hint,
    # wrap-around prev/next labels and a bottom nav.
    for index, slug in enumerate(GALLERY_SLUGS):
        i = index + 1
        prev_i = n if i == 1 else i - 1
        next_i = 1 if i == n else i + 1
        block = re.search(
            rf'<section class="zslide zslide-{i}"(.*?)</section>', raw, re.S
        )
        assert block, f"{file}: zslide-{i} missing"
        body = block.group(1)
        assert words["dialog"] in body.split(">", 1)[0]
        counter = f"{i} / {n}"
        assert body.count(counter) == 1, (file, slug, counter)
        assert words["hint"] in body

        labels = _tags(body, r"<label[^>]*>")
        assert [lab.get("for") for lab in labels] == [f"zs-{prev_i}", f"zs-{next_i}"]
        assert words["prev"] in body and words["next"] in body

        images = _tags(body, r"<img[^>]*>")
        assert len(images) == 1
        assert images[0].get("src") == f"{GALLERY_IMAGE_PREFIX[file]}{slug}.webp"
        assert images[0].get("alt", "").strip()
        assert images[0].get("loading") == "lazy"
        assert "<figcaption>" in body

        # Highlight zones: numbered overlays plus a numbered text legend.
        zones = HIGHLIGHT_COUNTS[file][slug]
        overlays = re.findall(r'<span class="hl hl-(\d)" style="([^"]+)"', body)
        assert [int(num) for num, _ in overlays] == list(range(1, zones + 1))
        for _, style in overlays:
            for var in ("--l:", "--t:", "--w:", "--h:"):
                assert var in style and "%" in style, (slug, style)
            assert "url(" not in style
        if zones:
            legend_block = re.search(
                r'<ol class="zoom-legend" aria-label="'
                + re.escape(words["legend"])
                + r'">(.*?)</ol>',
                body,
                re.S,
            )
            assert legend_block, f"{file}: {slug} legend missing"
            items = re.findall(
                r'<li><span class="zoom-legend-n" aria-hidden="true">(\d)</span><span>(.+?)</span></li>',
                legend_block.group(1),
            )
            assert [int(num) for num, _ in items] == list(range(1, zones + 1))
            assert all(text.strip() for _, text in items)
        else:
            assert "zoom-legend" not in body

    # Sticky counter/nav rows: one per slide, pointing to the right neighbours.
    bars = re.search(r'<div class="zoom-bars">(.*?)</div>\s*<section', raw, re.S)
    assert bars
    bar_blocks = re.findall(
        r'<div class="zbar zbar-(\d)">(.*?)</div>\s*</div>', bars.group(1), re.S
    )
    assert [int(nb) for nb, _ in bar_blocks] == list(range(1, n + 1))
    for nb, body in bar_blocks:
        i = int(nb)
        prev_i = n if i == 1 else i - 1
        next_i = 1 if i == n else i + 1
        assert f"{i} / {n}" in body
        labels = _tags(body, r"<label[^>]*>")
        assert [lab.get("for") for lab in labels] == [f"zs-{prev_i}", f"zs-{next_i}"]
        assert body.count("<svg") == 2


@pytest.mark.parametrize("file", HOME_FILES)
def test_home_screenshots_are_language_specific_and_780_by_1688(file: str) -> None:
    raw = (SITE / file).read_text(encoding="utf-8")
    prefix = GALLERY_IMAGE_PREFIX[file]
    srcs = re.findall(r'src="(/assets/screens/[^"]+)"', raw)
    lens_urls = re.findall(r"url\('(/assets/screens/[^']+)'\)", raw)
    assert len(srcs) == 2 + 2 * len(GALLERY_SLUGS), f"{file}: hero + gallery + zoom"
    assert lens_urls, f"{file}: expected CSS lens crops"
    for path in srcs + lens_urls:
        assert path.startswith(prefix), f"{file}: {path} is not under {prefix}"
        if prefix == "/assets/screens/":
            assert "/assets/screens/en/" not in path
        asset = SITE / path.lstrip("/")
        assert asset.is_file(), path
        data = asset.read_bytes()
        assert len(data) > 10 * 1024, path
        assert _webp_size(data) == (780, 1688), path
    assert {Path(path).name for path in srcs} == {
        f"{slug}.webp" for slug in GALLERY_SLUGS
    }
    # The lenses reuse the page's own screenshots: no extra image bytes.
    assert {Path(url).name for url in lens_urls} <= {
        f"{slug}.webp" for slug in GALLERY_SLUGS
    }


def test_gallery_zoom_css_keeps_the_accessibility_guards() -> None:
    css = (SITE / "style.css").read_text(encoding="utf-8")
    # Modal dialog, backdrop, open transition and reduced-motion switch-off.
    assert ".zoom[open]" in css
    assert ".zoom::backdrop" in css
    assert "@starting-style" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "@starting-style {\n    .zoom[open]" in css
    # Radio-driven slides and the focus ring drawn on the current counter/nav.
    assert "#zs-1:checked ~ .zoom-bars .zbar-1" in css
    assert "#zs-1:checked ~ .zslide-1" in css
    assert "#zs-5:checked ~ .zslide-5" in css
    assert "#zs-6:checked ~ .zslide-6" in css
    assert "#zs-6:checked ~ .zoom-bars .zbar-6" in css
    assert "#zs-1:focus-visible ~ .zoom-bars .zbar-1" in css
    assert ".shot-zoom:focus-visible" in css
    assert "outline: 3px solid var(--ring)" in css
    assert "@supports selector(:has(*))" in css
    # Highlight zones and their numbered badges.
    assert ".hl {" in css and ".hl-n {" in css and ".zoom-legend-n {" in css
    assert "pointer-events: none" in css
    # The lens callouts and the hover pill are desktop-pointer only.
    assert "@media (min-width: 1040px) and (pointer: fine)" in css
    assert "@media (hover: hover) and (pointer: fine) and (min-width: 961px)" in css
    assert ".shot-pill,\n.lens {\n  display: none;\n}" in css
