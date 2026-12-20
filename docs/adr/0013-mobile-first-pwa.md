# Mobile-first PWA shell

The app was grown desktop-first: one top navigation bar, a two-pane layout and a
single 860 px breakpoint. It is now opened mainly from phones — activity files
are exported on the phone and uploaded from it — and the hosted instance is
reached by three people on iOS and Android. The phone experience must feel
professional and familiar: the metric density of Garmin Connect, the activity
list and detail grammar of Strava, and the platform conventions people already
know (safe areas, bottom tabs, back gesture).

Constraints already in force: no frontend framework and no build step (ADR-0002),
runtime dependencies `fastapi` + `uvicorn` only (ADR-0003), bilingual EN/FR UI
(ADR-0011), WCAG 2.1 AA as a product requirement. The development machine has
neither Xcode nor the Android SDK, and no native app is wanted.

## Decision

### A mobile-first PWA, not a native app

The phone target is the same app made mobile-first and installable as a PWA
(manifest, service worker, standalone display, icons). It keeps one codebase,
one deployment and the existing Cloudflare Access session; there is no app store,
no native code and no second authentication path. Accepted limits: no HealthKit
or Health Connect, no widgets, no push notifications, no background sync.

### Shell: five bottom tabs on phones, the sidebar stays on desktop

- Below 1024 px the top header becomes a compact app bar (current view title, a
  back button on the activity detail, a `+` action on Today) and a **fixed bottom
  tab bar** carries five destinations: **Today** (home), **Activities** (list and
  detail), **Coaching**, **Plan** (planner), **More** (import, fuel, stats,
  records, heatmap, goals, profile and settings). The global summary strip is not
  shown in the app bar. Theme and language controls move into More; the desktop
  sidebar keeps them in its header.
- From 1024 px the existing header + sidebar layout remains, re-themed with the
  same tokens; the tab bar is hidden.
- Between 768 and 1023 px: bottom tabs with content centred at 720 px.
- The eleven `<section id="view-…">` blocks and their ids stay; `switchView(name)`
  is extended to update the tab bar, the app-bar title and the scroll position.
  A minimal hash route (`#/home`, `#/activities`, `#/coach`, `#/plan`, `#/more`,
  `#/activity/<id>`) drives history so the back gesture and deep links work; no
  router library.
- The analysis tabs stay the same and become horizontally scrolling segmented
  controls; `initTabs` and all business logic are untouched.

### Visual language

- **Dark-first.** When no stored or forced theme exists the app starts in dark
  mode; the toggle and `?theme=` still win. Light is derived from the same
  semantic tokens.
- **Tokens**: background `#0b0e11`, surfaces `#14181d` / `#1b2128` / `#232b34`,
  borders `#2a333d` / `#3a4652`; text `#f2f4f7` / `#9aa4b2` / `#7b8794`; single
  accent `#fc4c02` for data, charts and active states. Primary buttons carry
  **dark** text on orange (5.7:1) instead of white on orange (3.4:1, fails AA).
  Semantic success `#34d399`, warning `#fbbf24`, danger `#f87171` (darker in
  light). Radius 16 px cards, 12 px controls, 999 px pills; 4 pt spacing grid;
  touch targets at least 44 pt / 48 dp; tab bar 64 px plus safe-area inset.
- **Typography**: self-hosted Inter (variable latin-subset woff2, OFL, in
  `app/static/vendor/inter/`, no runtime request) with the system stack as
  fallback; display 32–34 px, title 22/28, section 17/24 (600), body 15/22,
  secondary 13/18, caption 12/16; `font-variant-numeric: tabular-nums` on every
  figure.
- **Icons**: inline SVG strokes (Lucide-style, ISC), embedded; no icon font.
- **Density** (from the Stitch references in `docs/design/stitch-mobile/`):
  Garmin-style training status on Today — CTL and ATL as rings on an explicit
  0–100 scale, Forme (TSB) as a ring on −30…+30, each with an aria-label naming
  its scale, plus the ACWR chip and the easy-share ring; Strava-style activity
  rows with a route thumbnail, distance, pace and RPE; a map hero on the
  activity detail; bottom sheets via native `<dialog>` for check-in and filters.
- Tokens live in `style.css` as a token layer (`:root` light,
  `[data-theme="dark"]` dark) with the old named variables mapped onto them so
  views not yet restyled keep working.

### PWA scope (lot 1)

- `manifest.webmanifest`: name `Coach Running`, `short_name` Coach,
  `display: standalone`, `start_url: /`, `orientation: portrait`,
  `theme_color`/`background_color` `#0b0e11`, icons 192 and 512 px plus a 512 px
  maskable icon; `apple-touch-icon` 180 px PNG.
- Service worker: versioned cache of the app shell (`/`, `style.css`, `app.js`,
  `i18n.js`, icons); `/api/*` goes network-first and is never written offline; a
  failed request shows an offline banner. No push, no background sync, no upload
  queue in lot 1.
- iOS meta: `viewport-fit=cover`, `apple-mobile-web-app-capable`,
  `apple-mobile-web-app-status-bar-style: black-translucent`; safe-area padding
  through `env(safe-area-inset-*)`.

### Two lots

- **Lot 1**: tokens, shell, Today, Activities (list + detail), Coaching, Import,
  PWA files and tests.
- **Lot 2**: Plan, Fuel, Stats, Records, Heatmap, Goals, Profile/settings.

## Consequences

- One codebase, no new runtime dependency, no build step; Python tests keep
  passing, and a new `tests/test_pwa.py` checks the manifest fields, icons and
  that the page references the manifest and theme colour.
- Accessibility: tab buttons with `aria-current`, AA contrast (dark text on the
  primary orange), touch targets, reflow at 200 % zoom, visible focus.
- Verification: Playwright MCP at 390×844 (iPhone) and 412×915 (Pixel), dark and
  light, plus 1440×900 desktop; a real-phone pass on `coach.mathiscertenais.com`
  closes each lot.
- Desktop stays usable; Cloudflare Access, ADR-0010 workspaces and the API are
  untouched. A native app remains out of scope.
