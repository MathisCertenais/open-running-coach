# Bilingual UI: English and French at runtime

The app UI and its `/report` page are bilingual English and French, switched at
runtime with no build step and no new runtime dependency. English stays the
default and the fallback; French is chosen from the visitor's browser, a
`?lang=fr` query parameter, or a header toggle persisted in `localStorage`.

This amends rule 1 of `CODING_STANDARDS.md` for user-facing text only: code,
comments, docstrings, test names and commit messages remain English.

## Why

French athletes use the app and explain their own health data in their language.
The French marketing page (`site/`) embeds screenshots of the app that are
currently English; once the UI is bilingual they can be retaken in French. A
translation layer also lets the report a French athlete hands to a coach or
physiotherapist be in French without a second template.

The mechanism must respect the two constraints already in place: no frontend
framework and no build step (ADR-0002), and runtime dependencies stay at
`fastapi` + `uvicorn` (ADR-0003). The app is local-first, so translations cannot
depend on a network call either.

## Decision

### One static dictionary, one helper

`app/static/i18n.js` is a classic script loaded before `app.js` — the page does
not use ES modules (ADR-0002), so a module would be a new pattern for no gain.
It holds a flat `I18N_DICT` with `en` and `fr` entries keyed by stable dotted
strings, plus:

- `t(key, params)` — looks up the active language, falls back to English, then
  to the key itself, and interpolates `{name}` placeholders;
- `tn(oneKey, otherKey, count)` — selects singular or plural and passes
  `{count}`;
- `locale()` — returns `fr-FR` or `en-US` for `toLocaleDateString` and
  `toLocaleTimeString`;
- `setLanguage(lang)` — updates `<html lang>`, persists the choice, drops a
  forced `?lang=` from the URL and re-applies static translations;
- `applyStaticTranslations()` — walks the DOM for the attributes below.

The dictionary is served as a script from `/static`, not fetched as JSON: no
extra request, no flash of untranslated content, and it works offline.

### Markup stays readable without JavaScript

Every static user-visible string in `index.html` carries a key and keeps its
English text as fallback content, so the page is still usable if the script
fails:

- `data-i18n="key"` sets `textContent` (buttons, labels, headings, options);
- `data-i18n-html="key"` sets `innerHTML` for the handful of entries that
  contain inline markup such as `<code>` or `<strong>`;
- `data-i18n-attr="placeholder:key;aria-label:key"` sets attributes
  (placeholders, aria-labels, titles).

Dynamic strings in `app.js` go through `t("…")`. Domain enums that arrive as
identifiers (activity type, ACWR band, session kind/status, body area, pain
location/side, injury reading and trend) are mapped through explicit label
tables so the displayed word follows the active language. Dates and times use
the active locale.

### Language resolution order

1. `?lang=fr` or `?lang=en` in the URL — linkable, like `?theme=`.
2. `localStorage` key `coach-lang`, written by the header toggle.
3. `navigator.language` / `navigator.languages`: a tag starting with `fr` selects
   French, `en` selects English, anything else is ignored.
4. default `en`.

`<html lang>` always follows the active language. The server stamps
`<html lang="fr">` on `/` when `?lang=fr` is present, so the choice is testable
through the ASGI client without executing JavaScript; the script resolves the
browser and stored choice at runtime.

The header holds a native `<select id="lang-select">` with `EN`/`FR` options,
labelled "Language"/"Langue" and visible on keyboard focus like the other
header controls. Changing it calls `setLanguage(lang)` and reloads the page.
A reload is chosen over re-rendering every dynamic view in place: it is simpler
and cannot leave a view stale in the previous language. `setLanguage` removes a
forced `?lang=` so the explicit choice wins on the next load.

### Report and server-side messages

`/report` and `/api/export/markdown` accept `?lang=fr` (default `en`). The
French rendering translates the headings, summary table, section titles, print
button and the not-a-medical-device caveat; the report is otherwise unchanged.
Domain enums printed as words (form band, verdict, location, side, reading,
session kind) are translated. Free text built in the domain layer (injury link
explanations, coaching insights, plan goal descriptions) stays as produced by
the domain.

`app/uploads.py` takes `lang` (default `en`) and localises every `UploadError`
message; `/api/upload/{category}` forwards `?lang=` from the UI and localises its
summary. Other API endpoints keep their response shape and English `detail`;
in French the UI shows its translated fallback message instead of raw English
text.

### Tests pin the contract

`tests/test_i18n.py` parses `i18n.js`, `index.html` and `app.js` statically:
the `en` and `fr` key sets must be equal, every key referenced in the HTML or
JS must exist in both, and no dictionary key may be unused. It also asserts the
`?lang=fr` contract on `/` and `/report`, the English defaults, and a French
upload rejection. English stays the default, so the existing suite and an `en`
browser see the pre-existing behaviour.

## Consequences

- Adding a user-visible string means adding it to both dictionaries and
  referencing it from the HTML or JS, or the parity test fails.
- French vocabulary follows the running terms of the glossary where an
  equivalent exists (charge aiguë/chronique, forme, allure, dénivelé, fractionné,
  endurance facile). The glossary itself remains English.
- Server-generated free text (coaching insights, plan goal descriptions, injury
  link explanations) and user-entered data (notes, shoe names) are not
  translated: they are content, not UI chrome.
- Other validation errors keep English `detail`; the French UI hides that text
  behind a translated fallback.
- The French marketing screenshots can be retaken with `?lang=fr`; `site/` is
  untouched by this decision.
- No new dependency, no build step: one static script and `data-*` attributes.

## Alternatives rejected

- **An i18n framework or a bundler step.** Violates ADR-0002 and adds a toolchain
  for a two-language dictionary.
- **A JSON dictionary fetched at runtime.** Extra request, flash of untranslated
  UI, and a new failure mode offline.
- **Server-side rendering of the whole SPA in the chosen language.** The views
  are built in the browser; duplicating them server-side is a rewrite.
- **Re-rendering every dynamic view in place on toggle.** More code paths to keep
  in sync for no user-visible benefit; a reload rebuilds everything from the
  same dictionary.
