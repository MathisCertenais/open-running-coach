"""Tests for the PWA files: manifest, service worker, icons and head tags.

The mobile shell is a PWA (ADR-0013): the manifest and service worker are
served from the app root, the icons are real PNGs at the declared sizes, and
the Android share target forwards to the existing raw-body upload route.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

from app.config import IDENTITY_HEADER
from tests.asgi_client import request

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"
ICONS = STATIC / "icons"
INDEX_HTML = STATIC / "index.html"
APP_JS = STATIC / "app.js"
SW_JS = STATIC / "sw.js"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PWA_IDENTITY = "pwa-tests@example.com"


def _png_size(path: Path) -> tuple[int, int, int]:
    """Width, height and colour type from the PNG IHDR chunk."""
    data = path.read_bytes()
    assert data[:8] == PNG_MAGIC, f"{path.name} is not a PNG"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    return width, height, data[25]


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------
def test_manifest_is_served_at_the_root_with_its_media_type(local_mode):
    response = request("GET", "/manifest.webmanifest")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")


def test_manifest_declares_the_installable_shell(local_mode):
    manifest = request("GET", "/manifest.webmanifest").json()

    assert manifest["name"] == "Coach Running"
    assert manifest["short_name"]
    assert manifest["description"]
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["orientation"] == "portrait"
    assert manifest["theme_color"] == "#0b0e11"
    assert manifest["background_color"] == "#0b0e11"


def test_manifest_icons_cover_any_and_maskable(local_mode):
    icons = request("GET", "/manifest.webmanifest").json()["icons"]

    assert len(icons) >= 3
    purposes = {(icon["sizes"], icon["purpose"]) for icon in icons}
    assert ("192x192", "any") in purposes
    assert ("512x512", "any") in purposes
    assert ("512x512", "maskable") in purposes
    for icon in icons:
        assert icon["type"] == "image/png"
        src = icon["src"]
        assert src.startswith("/static/icons/")
        assert (ICONS / src.rsplit("/", 1)[1]).is_file()


def test_manifest_share_target_posts_multipart_files(local_mode):
    share = request("GET", "/manifest.webmanifest").json()["share_target"]

    assert share["action"] == "/share-target"
    assert share["method"] == "POST"
    assert share["enctype"] == "multipart/form-data"
    files = share["params"]["files"]
    assert files and files[0]["name"] == "files"
    accept = files[0]["accept"]
    for ext in (".kmz", ".gpx", ".tcx", ".fit", ".zip"):
        assert ext in accept


def test_manifest_follows_the_same_identity_rule_as_static_files(server_mode):
    headers = {IDENTITY_HEADER: PWA_IDENTITY}

    assert request("GET", "/manifest.webmanifest").status_code == 401
    assert request("GET", "/manifest.webmanifest", headers=headers).status_code == 200
    assert request("GET", "/sw.js", headers=headers).status_code == 200


# ---------------------------------------------------------------------------
# Service worker
# ---------------------------------------------------------------------------
def test_service_worker_is_served_from_the_root(local_mode):
    response = request("GET", "/sw.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers.get("cache-control") == "no-cache"


def test_service_worker_handles_the_share_target_and_caches_the_shell():
    source = SW_JS.read_text(encoding="utf-8")

    assert "/share-target" in source
    assert "/api/upload/running" in source
    assert "formData()" in source
    assert "shared_ok=" in source and "shared_failed=" in source
    assert "caches.open(" in source
    assert "skipWaiting" in source
    assert "clients.claim" in source
    assert 'method !== "GET"' in source
    assert '"/api/"' in source
    assert "networkFirst" in source


def test_every_precached_shell_asset_exists():
    source = SW_JS.read_text(encoding="utf-8")
    match = re.search(r"const SHELL_ASSETS = \[(.*?)\];", source, re.S)
    assert match, "SHELL_ASSETS list not found"
    paths = re.findall(r'"([^"]+)"', match.group(1))

    assert "/" in paths
    assert "/manifest.webmanifest" in paths
    assert "/static/style.css" in paths
    assert "/static/app.js" in paths
    assert "/static/i18n.js" in paths
    for path in paths:
        if path == "/":
            continue
        if path.startswith("/static/"):
            assert (STATIC / path[len("/static/") :]).is_file(), path
        else:
            assert path == "/manifest.webmanifest", path


# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------
def test_icons_are_real_pngs_at_the_declared_dimensions():
    expected = {
        "icon-192.png": (192, 192),
        "icon-512.png": (512, 512),
        "icon-512-maskable.png": (512, 512),
        "apple-touch-icon.png": (180, 180),
    }
    for name, size in expected.items():
        width, height, _colour_type = _png_size(ICONS / name)
        assert (width, height) == size, name


def test_apple_touch_icon_is_opaque():
    # Colour type 2 is RGB without alpha: iOS fills the transparent corners.
    _w, _h, colour_type = _png_size(ICONS / "apple-touch-icon.png")

    assert colour_type == 2


def test_icon_sources_are_kept_next_to_the_pngs():
    for name in ("icon.svg", "icon-maskable.svg", "apple-touch-icon.svg"):
        source = (ICONS / name).read_text(encoding="utf-8")
        assert "<svg" in source
        assert "#fc4c02" in source


# ---------------------------------------------------------------------------
# Head tags and client wiring
# ---------------------------------------------------------------------------
def test_index_links_the_manifest_theme_and_ios_meta():
    page = INDEX_HTML.read_text(encoding="utf-8")

    assert '<link rel="manifest" href="/manifest.webmanifest"' in page
    assert '<meta name="theme-color" content="#0b0e11"' in page
    assert (
        '<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png"' in page
    )
    assert '<meta name="mobile-web-app-capable" content="yes"' in page
    assert '<meta name="apple-mobile-web-app-capable" content="yes"' in page
    assert 'apple-mobile-web-app-status-bar-style" content="black-translucent"' in page
    assert 'apple-mobile-web-app-title" content="Coach Running"' in page
    assert "viewport-fit=cover" in page


def test_index_has_an_accessible_offline_banner():
    page = INDEX_HTML.read_text(encoding="utf-8")

    assert re.search(
        r'<div id="offline-banner"[^>]*role="status"[^>]*aria-live="polite"', page
    )
    assert 'data-i18n="pwa.offline"' in page


def test_app_registers_the_service_worker_and_reads_share_results():
    source = APP_JS.read_text(encoding="utf-8")

    assert 'navigator.serviceWorker.register("/sw.js")' in source
    assert "shared_ok" in source and "shared_failed" in source
    assert "applySharedResult" in source
    assert "initOfflineBanner" in source


# ---------------------------------------------------------------------------
# Versioned shell assets (issue #21)
# ---------------------------------------------------------------------------
def _shell_version_in(html: str) -> str:
    match = re.search(r"/static/app\.js\?v=([A-Za-z0-9]+)", html)
    assert match, "app.js has no ?v= version in the served HTML"
    return match.group(1)


def test_changing_one_character_in_app_js_changes_the_address(
    local_mode, tmp_path, monkeypatch
):
    from app import main as main_module

    static = tmp_path / "static"
    static.mkdir()
    for name in ("index.html", "app.js", "i18n.js", "style.css"):
        (static / name).write_bytes((STATIC / name).read_bytes())
    monkeypatch.setattr(main_module, "STATIC_DIR", static)

    first = _shell_version_in(request("GET", "/").text)
    with (static / "app.js").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    second = _shell_version_in(request("GET", "/").text)

    assert second != first


def test_every_shell_asset_is_served_with_its_versioned_address(local_mode):
    html = request("GET", "/").text
    version = _shell_version_in(html)
    match = re.search(r"const SHELL_ASSETS = \[(.*?)\];", SW_JS.read_text(), re.S)
    assert match
    paths = re.findall(r'"([^"]+)"', match.group(1))

    for path in paths:
        if path == "/":
            continue
        if path.startswith("/static/"):
            response = request("GET", path, query={"v": version})
            assert response.status_code == 200, path
    for name in ("app.js", "i18n.js", "style.css"):
        assert f"/static/{name}?v={version}" in html


def test_the_service_worker_gets_the_shell_version_and_ignores_the_query(local_mode):
    version = _shell_version_in(request("GET", "/").text)

    source = request("GET", "/sw.js").text

    assert version in source
    assert "__SHELL_VERSION__" not in source
    assert (
        'const SHELL_CACHE = "coach-shell-" + SHELL_CACHE_REVISION + "-" + SHELL_VERSION'
        in source
    )
    assert "ignoreSearch: true" in source
    assert "SHELL_ASSETS.map(versionedAsset)" in source


def test_cache_control_headers_cover_the_shell_only(local_mode):
    for path in ("/", "/static/app.js", "/static/style.css", "/sw.js"):
        response = request("GET", path)
        assert response.headers.get("cache-control") == "no-cache", path

    for path in ("/api/activities", "/healthz", "/report"):
        response = request("GET", path)
        assert response.headers.get("cache-control") != "no-cache", path
