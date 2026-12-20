"""Tests for the bilingual UI dictionary and the /report?lang= contract (ADR-0011).

The dictionary lives in a classic script with one flat entry per line, so the
key sets can be read without executing JavaScript. Every key referenced from
the HTML or app.js must exist in both languages, and no key may be left unused.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import uploads
from tests.asgi_client import request

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
I18N_JS = STATIC / "i18n.js"
INDEX_HTML = STATIC / "index.html"
APP_JS = STATIC / "app.js"

_KEY_LINE = re.compile(r'^\s{4}"([^"]+)":', re.M)
_JS_T_CALL = re.compile(r'\bt\(\s*"([A-Za-z0-9_.]+)"')
_JS_TN_CALL = re.compile(r'\btn\(\s*"([A-Za-z0-9_.]+)"\s*,\s*"([A-Za-z0-9_.]+)"')
_JS_SERVER_ERROR = re.compile(r'\bserverError\(\s*[^,]+,\s*"([A-Za-z0-9_.]+)"')


def _dictionary_keys() -> tuple[list[str], list[str]]:
    source = I18N_JS.read_text(encoding="utf-8")
    en_start = source.index("\n  en: {\n")
    fr_start = source.index("\n  fr: {\n")
    en_block = source[en_start:fr_start]
    fr_end = source.index("\n  }\n};", fr_start)
    fr_block = source[fr_start:fr_end]
    return _KEY_LINE.findall(en_block), _KEY_LINE.findall(fr_block)


def _html_keys() -> set[str]:
    html = INDEX_HTML.read_text(encoding="utf-8")
    keys = set(re.findall(r'data-i18n="([^"]+)"', html))
    keys.update(re.findall(r'data-i18n-html="([^"]+)"', html))
    for spec in re.findall(r'data-i18n-attr="([^"]+)"', html):
        for pair in spec.split(";"):
            if ":" in pair:
                keys.add(pair.split(":", 1)[1].strip())
    return keys


def _js_keys() -> set[str]:
    source = APP_JS.read_text(encoding="utf-8")
    keys = set(_JS_T_CALL.findall(source))
    for one, other in _JS_TN_CALL.findall(source):
        keys.update({one, other})
    keys.update(_JS_SERVER_ERROR.findall(source))
    return keys


def test_the_dictionary_has_the_same_keys_in_both_languages():
    en, fr = _dictionary_keys()

    assert len(en) == len(set(en)), "duplicate key in the English dictionary"
    assert len(fr) == len(set(fr)), "duplicate key in the French dictionary"
    assert set(en) == set(fr), (
        f"missing in fr: {sorted(set(en) - set(fr))}; "
        f"missing in en: {sorted(set(fr) - set(en))}"
    )


def test_every_key_used_by_the_ui_exists_in_both_languages():
    en, _ = _dictionary_keys()
    used = _html_keys() | _js_keys()

    assert used - set(en) == set(), f"unknown keys: {sorted(used - set(en))}"


def test_no_dictionary_key_is_unused():
    en, _ = _dictionary_keys()
    used = _html_keys() | _js_keys()

    assert set(en) - used == set(), f"unused keys: {sorted(set(en) - used)}"


def test_the_index_serves_french_html_lang_for_lang_fr(local_mode):
    page = request("GET", "/", query={"lang": "fr"}).text

    assert '<html lang="fr"' in page


def test_the_index_defaults_to_english(local_mode):
    page = request("GET", "/").text

    assert '<html lang="en"' in page


def test_the_index_ignores_an_unknown_language(local_mode):
    page = request("GET", "/", query={"lang": "de"}).text

    assert '<html lang="en"' in page


def test_report_defaults_to_english(local_mode):
    page = request("GET", "/report").text

    assert '<html lang="en">' in page
    assert "Training report" in page
    assert "Print / Save as PDF" in page


def test_report_is_french_with_lang_fr(local_mode):
    page = request("GET", "/report", query={"lang": "fr"}).text

    assert '<html lang="fr">' in page
    assert "Rapport d&#x27;entraînement" in page
    assert "Imprimer / Enregistrer en PDF" in page
    assert "Résumé" in page


def test_markdown_export_accepts_lang_fr(local_mode):
    response = request("GET", "/api/export/markdown", query={"lang": "fr"})

    assert response.status_code == 200
    assert "Rapport d'entraînement" in response.text


def test_upload_rejection_message_is_french_when_requested(tmp_path):
    with pytest.raises(uploads.UploadError) as exc:
        uploads.store_upload(
            "running", "notes.txt", b"x", target_dir=tmp_path, lang="fr"
        )

    assert exc.value.status == 415
    assert "accepte" in exc.value.message


def test_upload_error_through_the_api_is_french_when_requested(local_mode):
    response = request(
        "POST",
        "/api/upload/running",
        query={"filename": "notes.txt", "lang": "fr"},
        body=b"x",
    )

    assert response.status_code == 415
    assert "accepte" in response.json()["detail"]
