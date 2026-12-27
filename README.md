# Coach Running 🏃

[![CI](https://github.com/MathisCertenais/open-running-coach/actions/workflows/ci.yml/badge.svg)](https://github.com/MathisCertenais/open-running-coach/actions/workflows/ci.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)

Local running-tracking dashboard, inspired by Strava. It reads your activity
files in **KMZ** (OpenTracks), **GPX**, **TCX** or **FIT** format (Strava and
watch exports), computes your statistics, and displays the route on a map. Drop
files into `data/running/` (see **Data folders & external connectors** below).

## Hosted instance

Two public addresses serve the project:

- **Vitrine** — <https://running.mathiscertenais.com> : a bilingual FR/EN static
  site in `site/` (14 pages: landing, pilot, privacy notice, 3 guides ×2 and a
  21-term glossary ×2), plain HTML/CSS with **no browser JavaScript** except
  JSON-LD `<script type="application/ld+json">`, no cookie and no external
  request. Deployed with Cloudflare Pages; `site/_worker.js` runs at the edge
  (never in the browser) and 301s `coach-running.pages.dev` and preview hosts to
  the canonical domain. The pilot page is `/pilote` (FR) and `/en/pilot` (EN).
- **Application** — <https://coach.mathiscertenais.com> : the same app in
  `COACH_MODE=server`, behind Cloudflare Access (email one-time PIN, allow-list,
  24 h session) and a named Cloudflare Tunnel. Each verified email gets an
  isolated workspace under `data/users/<sha256(email)>`; the image is built from
  `Dockerfile` and `compose.yaml` (server mode keeps the model registry and wger
  pull disabled; the LLM coach is one admin model — Gemma 4 31B on ragarenn —
  opened only to the addresses in `COACH_LLM_EMAILS`, with a deterministic
  red-flag guard; the local `ollama` service stays dormant behind the
  `local-model` profile for the next host — ADR-0015; the UI and `/report` are
  bilingual EN/FR). `/privacy`
  serves the French privacy notice (`docs/privacy/NOTICE.fr.md`, copied into the
  image). An athlete can grant a named coach address read-only access to an
  allow-listed training summary (ADR-0014); the coach sees a roster from
  **More → Coach roster** and the athlete can revoke at any moment from
  **Profile → Share with a coach**.

The host is a 2014 Mac mini (`Macmini7,1`, Ubuntu Server 24.04.5, Docker CE) with
a LUKS-encrypted 1 TB HDD (passphrase at boot), reachable over the box Wi-Fi;
the compose stack runs `app` + `cloudflared` with no published port and
`restart: unless-stopped`. The app is up as long as the mini, the box and power
are; there is no encrypted backup yet. Commands and open host items are in
`docs/DEPLOYMENT.md`; what is shipped, next or explicitly not promised is in
`docs/ROADMAP.md`.

Deployment contract: `docs/adr/0010-multi-user-deployment.md` (workspaces),
`docs/adr/0011-bilingual-ui.md` (bilingual UI), `docs/adr/0012-hosted-topology.md`
(Cloudflare DNS, Pages, Tunnel, Access, Mac mini host), `docs/adr/0013-mobile-first-pwa.md`
(mobile PWA), `docs/adr/0014-coach-roster.md` (athlete-granted coach roster) and
`docs/privacy/`.

## Features

**Tracking & map**
- 📋 List of all your runs (sorted by date, most recent first)
- 🗺️ Interactive map of the route (OpenStreetMap), colored by speed, with a
  speed legend
- 📊 Statistics: distance, moving time, average pace, elevation, max speed,
  heart rate (when present in the file)
- 📝 Personal notes per run (persisted in `coach.db`)
- ⬆️ **Drag and drop import**: drop KMZ/GPX/TCX/FIT activities, nutrition exports
  or workout files into the Import view. Each zone only accepts the formats its
  importer understands, and a file is parsed before it replaces anything.
- 🗜️ **Strava archives and gzip**: drop a Strava "Download my data" ZIP as it is
  — plain and `.gz` GPX/TCX/FIT members are read, photos and other members are
  ignored, and the report counts imported, duplicates, no-GPS and unreadable
  files. An unreadable activity is skipped, not the archive.
- 🧩 **Exercise-level sessions**: record what you actually did (leg press,
  hip flexor stretch…). Muscle groups are inferred from the name, and a hard
  session in the 48 h before a pain report is surfaced as a possible link.
- 👟 **Shoes**: pick a default pair and have new runs assigned to it
  automatically; record kilometres already run (`initial_km`), edit a pair or
  retire/restore it, and see assigned mileage plus starting kilometres.
- 🩹 **Injury watch**: episodes derived from the pain already reported in each
  run's check-in — nothing to record twice — with the base rate, so a link is
  shown against chance rather than in isolation.
- 🧭 **Load change**: last 7 days against the 28 before them, described as
  *ramping down / steady / ramping up / sharp increase*. Not a risk score, and
  withheld after a break.
- 📍 **Plain load status**: Today and Coaching show one line under the
  load-change band — for example "Load steady (1.0× your baseline)" with the
  next action — or "After a break" / "Not enough history yet". No percentage and
  no injury-risk claim.
- 🏁 **Pre-race block**: when a race plan's date is within 14 days, Today and
  Plan show the distance and countdown, the load status with race-specific
  advice, and the form band (fresh above +5, neutral, tired below −10).
- 🗑️ **Delete or exclude a run**: from an activity, delete its source file and
  stored data, or reversibly exclude it from every running statistic (shown
  greyed in the list, kept on disk and re-includable). A source file holding
  several activities is excluded rather than deleted.
- 🌡️ **Conditions and RPE divergence**: record heat and humidity, and see the
  runs that felt much harder than the pace implies.
- 🧾 **Report export**: a one-page Markdown or print/PDF summary for a coach or
  physiotherapist, generated locally.
- 🤖 **A coach that can look things up**: eleven read-only tools (runs, sessions,
  load series, weights, nutrition, shoes, plans, injuries, period comparison) so
  follow-up questions get answers from your records, not from a summary. Bounded
  and aggregate-only: no coordinates, no full notes.
- 🏁 **Race-day pacing plan**: import the course GPX and get per-kilometre splits
  at constant *effort* — climbs slower, descents faster — solved so the total
  lands on your target time.
- 📈 **Critical speed and fade**: a speed-duration fit from your own efforts
  (no reference table, no heart rate) and the second-half slowdown of your long
  runs, grade-adjusted.
- ⛰️ **Grade handling**: GAP uses the Minetti (2002) energy-cost polynomial with
  the gradient measured over at least 50 m, so GPS altitude noise cannot invent
  a climb.
- 🌙 **Dark theme**: follows the operating system, one click to override; the
  choice is remembered.
- 🔄 Automatic re-read of the `data/` folder (↻ button or reload)

**Advanced analysis (per run)**
- 🔢 **Splits**: pace per kilometer
- 🔁 **Laps**: analysis of the manual segments (your interval workouts)
- 🎨 **Pace zones**: time/distance spent in 6 zones (recovery → sprint)
- ⛰️ **GAP**: grade-adjusted pace (flat-ground equivalent)

**Global views**
- 🔥 **Personal heatmap**: all your routes overlaid
- 🏆 **Records**: best efforts (400 m, 1 km, 1 mile → marathon) + repeated routes
  (matched runs) to track your progression
- 📈 **Monthly statistics**: distance/time/elevation per month + comparison
- 🎯 **Goals**: weekly / monthly / yearly, in distance, time or elevation,
  with a progress bar

**Coaching (pace- and heart-rate-aware)**
- 📊 **Training load**: daily load from heart-rate zones when a run carries
  usable samples and no RPE is logged, otherwise pace zones (zone-weighted
  minutes); session-RPE × duration takes precedence when you log an effort
  (Foster scale, calibrated against pace load after 8 runs, 2.2 before)
- 🏋️ **Fitness / fatigue / form (CTL / ATL / TSB)**: Coggan Performance
  Management Chart with "fresh / neutral / fatigued" bands
- ⚠️ **Load change (ACWR)**: acute:chronic ratio of recent load (7 days vs the
  28 days before, Gabbett 2016) with bands and trend. It describes how fast
  training is changing; it is not an injury risk score
- 🎚️ **Intensity distribution (80/10/10)**: time in easy / moderate / hard
  vs the polarised ideal (Seiler 2010): 80% easy, 10% moderate, 10% hard
- 🫁 **VO2max & race predictor**: effective VO2max (Daniels VDOT) + race-time
  predictions (Riegel), with predicted-vs-actual comparison
- 🗓️ **Training plans**: periodized plan generator (race or weekly-volume
  goal), 80/20 distribution, +10% weekly progression, deload every 4th week,
  plus scheduled strength/mobility/rest support sessions
- 🩹 **Post-run check-in**: RPE, session intent, surface, completion, readiness,
  sleep, stress, legs, a structured pain log (location/side/severity/timing/
  trend) and a race flag — the injury-prevention loop
- 📅 **Plan**: a weekly view merging runs from your files with strength,
  mobility, cross-training and rest sessions (planned/completed/skipped); log,
  edit or delete sessions, and see planned vs done; support load is tracked
  separately from running load
- ⛽ **Fuel & recovery (optional)**: a daily check-in for hydration, energy,
  appetite, **steps**, fueling and supplements (adherence only), linked to your
  weight and training load. Coach insights flag rapid weight loss, low energy
  and **sedentary days** — never medical or dietary prescriptions.
- 🤖 **Assistant coach (optional)**: rule-based insight cards that always work
  offline, plus a conversational coach powered by a local Ollama model or any
  OpenAI-compatible endpoint (on the hosted server: one admin model — Gemma 4
  31B on ragarenn — allow-listed, and silent over active pain or a sharp load
  increase; the derived metrics and recent notes text go to that provider). The
  LLM only receives compact derived metrics and notes text — never your GPS
  coordinates.

**Sharing with a coach (hosted server mode)**
- 🤝 **Athlete-granted coach roster**: an athlete grants a named coach email
  read-only access to an allow-listed projection — summary metrics, derived
  flags and the last 10 activities without GPS — with recorded consent, an
  optional pain flag, a daily access log and immediate revocation (ADR-0014).
  There is no club workspace, roles, coach notes, plan assignment or AI summary.

**Mobile shell & accessibility**
- 📱 **Mobile-first PWA shell**: five bottom tabs — Today, Activities, Coaching,
  Plan, More — with hash routes, dark/light tokens, self-hosted Inter, inline
  SVG icons and an offline banner; the desktop layout keeps a sidebar with
  Stats, Records, Heatmap, Goals and Profile.
- 🔐 **Two modes, one app**: local mode binds `127.0.0.1` with one workspace;
  hosted server mode maps each verified email to an isolated workspace behind
  Cloudflare Access and a tunnel, and serves the French privacy notice at
  `/privacy` in both modes.
- ♿ **Accessible**: WCAG 2.1/2.2 AA-oriented — skip link, landmarks, keyboard
  navigation, ARIA states, visible focus, reduced-motion support and
  contrast-safe colors (automated axe-core audit clean on every view).

**Phone & PWA**
- 📲 **Installable PWA**: install from the browser menu (HTTPS or localhost
  required). A service worker caches the app shell, so the interface still
  opens offline with a banner saying data cannot be refreshed; live data and
  `/api/*` are never cached or served stale.
- 📤 **Android share target**: once installed on Android Chrome, share a GPX,
  TCX, KMZ, FIT or ZIP file from another app straight to Coach Running; the file
  is uploaded to the running import and the result shows on the Import view.
  iOS has no Web Share Target.

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run

```bash
.venv/bin/python run.py
```

Then open <http://127.0.0.1:8000> in your browser.
Set `COACH_TIMEZONE` (an IANA name, e.g. `Europe/Paris`) to override the zone used for local days; it defaults to the machine zone in local mode and `Europe/Paris` in server mode.

Hosted mode (server, no published port, tunnel sidecar):

```bash
printf 'TUNNEL_TOKEN=%s\n' '…' > .env    # mode 600; token from the Cloudflare tunnel
docker compose up -d --build
```

Server mode is configured by `COACH_MODE=server`, `COACH_DATA_ROOT` (workspace
root; compose mounts `/data`), `IDENTITY_HEADER` (default
`Cf-Access-Authenticated-User-Email`, trusted only behind Cloudflare Tunnel +
Access), `TUNNEL_TOKEN` (secret, `.env` mode 600) and `COACH_TIMEZONE`. Host
facts, deploy commands and Cloudflare settings are in `docs/DEPLOYMENT.md` and
ADR-0010 / ADR-0012.

## AI coach (optional)

The app is fully functional offline. The conversational coach is opt-in. Model
metadata lives in **`models.json`** (base URL, model name, roles); **keys live
in `.env`** (gitignored) or your OS environment. The coach panel has a model
selector, so you can switch between your providers.

1. Edit `models.json` with your OpenAI-compatible endpoints (`apiBase`,
   `model`, `apiKeyEnv`).
2. Put the keys in `.env`:
   ```env
   ALBERT_API_KEY=...
   GEMMA_API_KEY=...
   ```
3. Restart and open **Coaching → Coach** (or Home).

A local **Ollama** entry is included (`ollama-local`, no key needed) as an
offline fallback.

Only **derived metrics** are sent (load, CTL/ATL/TSB, ACWR, intensity split,
VO2max, recent summaries) — never raw GPS trackpoints or coordinates. Keys are
resolved server-side and never sent to the browser.

See `docs/AI_MODELS.md` for fields, `chatPath`, roles and troubleshooting. Which
model actually gives the better coaching answers is a separate question:
`docs/AI_BENCHMARK.md` describes the local benchmark that compares them.

> Thinking models (e.g. `qwen3.5`) spend tokens on hidden reasoning before
> answering. Raise `maxTokens` for that model or use a non-thinking model.

## Project structure

```
open-running-coach/
├── data/                 # Your activity files (KMZ / GPX / TCX / FIT); users/<hash>/ in server mode
├── coach.db              # SQLite database (notes, goals) — created automatically
├── .env.example          # Optional LLM coach configuration
├── Dockerfile            # Hosted image (COACH_MODE=server, non-root, no published port)
├── compose.yaml          # app + cloudflared sidecar, no published port
├── run.py                # Local server launcher
├── site/                 # Bilingual FR/EN showcase (Cloudflare Pages); _worker.js = edge 301; tools/build_llms.py
├── requirements.txt
└── app/
    ├── main.py           # FastAPI app + API routes
    ├── tenancy.py        # Per-identity workspace resolution (ADR-0010)
    ├── dates.py          # Local-day helpers (COACH_TIMEZONE) used by every aggregate
    ├── cache.py          # Per-workspace cache of file-only activity results
    ├── privacy.py        # Renders docs/privacy/NOTICE.fr.md as the /privacy HTML page
    ├── sharing.py        # Athlete coach grants: validation, consent, access log
    ├── roster.py         # Coach-facing allow-listed projection (the only coach-readable shape)
    ├── scan.py           # Read-only activity scan shared by rescan and roster reads
    ├── uploads.py        # Upload validation, ZIP/gzip extraction and import reports
    ├── report.py         # One-page Markdown / print HTML report (EN/FR)
    ├── injuries.py       # Pain episodes derived from check-ins + strength correlation
    ├── pacing.py         # Race-day pacing plan from a course GPX
    ├── coach_tools.py    # Read-only tools the LLM coach can call
    ├── exercises.py      # Exercise-line parsing and muscle-group inference
    ├── parsers/          # Format parsers (kmz.py, gpx.py, tcx.py, fit.py, model.py)
    ├── connectors/       # External imports (OpenNutriTracker, generic CSV/JSON)
    ├── activity.py       # Basic statistics (distance, pace, elevation)
    ├── analysis.py       # Advanced analyses (splits, laps, zones, GAP, records…)
    ├── coaching.py       # Coaching analytics (load, fitness, ACWR, 80/20, VO2max, plans)
    ├── coach_llm.py      # Optional LLM coach (prompt + provider call)
    ├── store.py          # SQLite persistence (notes, goals, profile, RPE, feedback, sessions, plans)
    ├── config.py         # Configuration (pace zones, GAP, ACWR bands, upload limits…)
    └── static/           # Frontend (HTML/CSS/JS, i18n EN/FR, PWA shell, vendored Leaflet)
```

## API

| Method | Route | Description |
| --- | --- | --- |
| GET | `/api/summary` | Global totals (runs, distance, time, elevation) |
| GET | `/api/activities` | List of runs (summary) |
| GET | `/api/activities/{id}` | Full detail (trackpoints + markers + analyses) |
| PUT | `/api/activities/{id}/note` | Save a run's note |
| DELETE | `/api/activities/{id}` | Delete a run's source file and its data (400 when the file holds several activities) |
| PUT | `/api/activities/{id}/excluded` | Exclude or re-include a run in running statistics (`{"excluded": bool}`) |
| GET | `/api/heatmap` | Points of all routes (heatmap) |
| GET | `/api/best-efforts` | All-time best efforts over reference distances |
| GET | `/api/matched-runs` | Groups of identical routes |
| GET | `/api/monthly` | Monthly statistics + comparison |
| GET/POST | `/api/goals` | List / create a goal |
| PUT/DELETE | `/api/goals/{id}` | Update / delete a goal |
| GET/POST | `/api/shoes` | List shoes (with mileage, `initial_km`, `total_km`) / add a pair |
| PUT/DELETE | `/api/shoes/{id}` | Update (name, threshold, `initial_km`, retired) / delete a shoe |
| GET/PUT | `/api/shoes/default` | Read / set the default shoe and auto-assign flag |
| PUT | `/api/activities/{id}/shoe` | Assign a shoe to a run |
| PUT | `/api/activities/{id}/rpe` | Set/clear a run's RPE (0–10) |
| GET | `/api/coaching/load` | Daily training-load series |
| GET | `/api/coaching/fitness` | CTL / ATL / Form (TSB) series |
| GET | `/api/coaching/acwr` | Load change (ACWR) series + `status` (plain load band and factor) + `race_status` (pre-race block facts when a race plan is within 14 days) |
| GET | `/api/coaching/intensity` | Intensity distribution (80/10/10 target) |
| GET | `/api/coaching/vo2max` | Effective VO2max + race predictions |
| GET/POST | `/api/coaching/plans` | List / generate a training plan (structured facts: kind, goal distance/date, weekly target) |
| GET/DELETE | `/api/coaching/plans/{id}` | Get / delete a training plan |
| GET/PUT | `/api/activities/{id}/feedback` | Get / save post-run feedback (+ RPE) |
| GET/POST | `/api/sessions` | List / create support sessions |
| PUT/DELETE | `/api/sessions/{id}` | Update / delete a support session |
| GET | `/api/nutrition` | List fuel & recovery check-ins |
| PUT | `/api/nutrition/{date}` | Upsert a daily check-in |
| DELETE | `/api/nutrition/{id}` | Delete a check-in |
| GET/POST | `/api/supplements` | List / add supplements |
| PUT/DELETE | `/api/supplements/{id}` | Update / delete a supplement |
| GET | `/api/coaching/insights` | Rule-based insight cards (offline) |
| GET | `/api/coaching/chat/status` | Whether the LLM coach is configured |
| POST | `/api/coaching/chat` | Ask the coach (session history in the body) |
| POST | `/api/coaching/review` | Generate a structured weekly review |
| POST | `/api/reload` | Re-read the `data/` folder |
| GET/POST | `/api/sharing/grants` | Server mode: list / create an athlete grant to a coach (consent required) |
| DELETE | `/api/sharing/grants/{id}` | Server mode: revoke a grant (immediate) |
| GET | `/api/roster` | Server mode: athletes shared with the calling coach address |
| GET | `/api/roster/{grant_id}` | Server mode: allow-listed athlete view + last 10 activities |
| GET | `/privacy` | French privacy notice HTML (served in both modes) |

## Data format

The app reads four formats and normalises them all to the same internal model:

- **KMZ** (OpenTracks) — a ZIP containing `doc.kml`; trackpoints, speed,
  heart rate, cadence, point type, segments and markers.
- **GPX** — universal export. A Strava "Download my data" archive keeps each
  activity in the format it was uploaded in — often `.fit.gz`, alongside
  `.gpx`, `.gpx.gz` and `.tcx.gz` — not one `.gpx` per activity; the ZIP import
  reads them all. Trackpoints, elevation, time, heart rate/cadence from
  extensions; `<trkseg>` maps to segments. Strava's numeric `<type>` codes are
  mapped (9 → running, 12 → trail running).
- **TCX** (Garmin) — explicit `<Lap>` elements map directly to segments;
  `<Sport>` maps to the activity type; heart rate, cadence and speed.
- **FIT** (Garmin, Coros, Wahoo, Polar, Strava originals) — binary format read
  with the standard library only. Record points carry GPS positions, altitude
  (enhanced or legacy), speed, heart rate and cadence; the session supplies the
  sport and start time. Compressed timestamps are supported, developer fields
  and other messages are skipped, and the header and file CRC are checked so a
  truncated or corrupt file is refused. All record points form one segment
  (FIT laps are not read).

When the same run is present in several files (e.g. OpenTracks KMZ *and* a
Strava GPX), a fingerprint (first/last GPS timestamps + distance) deduplicates
them, keeping the richest copy. Formats without a speed array (GPX) fall back
to positional speed for moving-time detection.

> Heart rate and cadence are often absent; the app only displays them when
> present.

## Data folders & external connectors

Data is split by domain:

```
data/
├── running/     # KMZ / GPX / TCX / FIT (OpenTracks, Strava, Garmin, watches)
├── workout/     # strength / mobility / cross-training exports
└── nutrition/   # nutrition exports (daily macros + weight)
```

Drop files in the matching folder and reload. Imports are **idempotent**: each
file is tracked, so re-importing an unchanged file does nothing.

### Recommended open-source apps (F-Droid first)

| Domain | F-Droid option | Notes |
|---|---|---|
| **Nutrition** | **Waistline** | On F-Droid (GPL-3). **OpenNutriTracker** has the cleaner, documented JSON export but is **not on F-Droid yet** — install it from **GitHub Releases** (e.g. via **Obtainium**, which is on F-Droid) or Google Play. |
| **Workout** | **wger** | On F-Droid, self-hostable, with a REST API. |

> The OpenNutriTracker connector below works with the app regardless of how you
> install it (GitHub APK, Obtainium or Play Store). Waistline's diary CSV uses
> `;` separators with localised headers, so it needs a dedicated adapter.

### Nutrition — OpenNutriTracker

Export from **Settings → Export / Import App Data → Export** (JSON or CSV
bundle) and put the `.zip` in `data/nutrition/`. The connector reads
`user_tracked_day` (daily kcal / protein / carbs / fat) and `weight_log`
(weight history). It only writes the macros and weights, so manual check-in
fields are preserved.

A generic CSV is also accepted (`,` or `;`, English or French headers, ISO
or `DD/MM/YYYY` dates, optional unit suffixes):

```csv
Date;Calories (kcal);Protéines (g);Glucides (g);Lipides (g);Poids (kg)
20/10/2026;2100;120;260;70;72,4
```

That is the **Waistline** diary-export style (semicolon + French headers +
decimal comma), so Waistline works without a per-app adapter.

### Workout — generic CSV/JSON

Export or map any workout app to this CSV (or a JSON list with the same
fields) and put it in `data/workout/`:

```csv
date,kind,title,duration_min,rpe,focus,notes,status
2026-10-21,strength,Upper body,45,6,shoulders|triceps,Imported,completed
2026-10-23,mobility,Hips and calves,20,2,hip|calves,,completed
```

- `kind`: strength · mobility · cross · rest · physio · other
- `focus`: pipe-separated body areas
- `status`: planned · completed · skipped

A **wger-style JSON** is also accepted:

```json
{ "workouts": [ { "name": "Upper body", "sessions": [
  { "date": "2026-10-20", "duration_min": 45, "rpe": 6,
    "focus": ["shoulders", "triceps"],
    "exercises": [ { "name": "Bench press", "sets": 3, "reps": 8, "weight_kg": 60 } ] }
] } ] }
```

`exercises` are summarized into the session notes (e.g. "Bench press 3x8 @ 60 kg").

### wger over its REST API (optional)

Instead of exporting wger by hand, the app can pull an account: **Import →
wger over its REST API → Connect to wger**. It reads weight, nutrition and
strength sessions once — `GET` only, nothing written back — and stores them as
ordinary exports in `data/`, so a second pull replaces the first result.

Mint a key under **User settings → API key** on your wger instance — either the
permanent token or the 120-day JWT refresh token — and put it in `.env`:

```ini
WGER_TOKEN=your-personal-api-key
# Self-hosted instance only:
# WGER_BASE_URL=https://wger.example.org
```

The key stays on the server (never logged, never in the database, never sent to
the browser). From a terminal the same pull is
`.venv/bin/python -m app.connectors.wger_api`. wger has no GPS tracks, so
running files still come from OpenTracks, Strava or Garmin. Details, skipped
items and error messages: [`docs/WGER.md`](docs/WGER.md).

Sample files are included so you can see the result immediately:
`examples/nutrition/waistline-sample.csv` and
`examples/workout/wger-sample.json` — copy them into the matching `data/`
folder to try them. Sessions appear in the **Plan**. Re-importing a changed
file replaces the sessions it previously created.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt   # pytest + ruff
.venv/bin/python -m pytest                      # test suite
.venv/bin/ruff check .                          # lint
.venv/bin/ruff format --check .                 # formatting
python3 site/tools/build_llms.py                # regenerate site/llms*.txt
python3 site/tools/build_llms.py --check        # fail if they are stale
```

The suite covers the coaching models (load, CTL/ATL/TSB, ACWR, intensity, VDOT,
Riegel, plans), the analysis layer (zones, GAP, splits, GPS robustness, matched
runs), every parser and every connector, the hosted workspace and roster rules,
and the showcase site (`tests/test_site_seo.py`: metadata, JSON-LD, `llms.txt`,
sitemap, gallery dialog without script, FR/EN screenshots).

**No real activity data is used.** All fixtures are generated from
`tests/fixtures/`:

| Fixture | Reproduces |
| --- | --- |
| `make_gpx.py` | Strava export: numeric `<type>`, no speed sensor, nested HR extension |
| `make_tcx.py` | Garmin export: one `<Lap>` per lap, `HeartRateBpm`, `TPX/Speed` |
| `make_kmz.py` | OpenTracks export: `<MultiTrack>`, parallel arrays, `IDLE` samples, no HR |
| `make_fit.py` | Watch export: binary header/CRC, definition and data messages, optional compressed timestamps and developer fields |
| `make_nutrition.py` | Waistline CSV (French headers, decimal comma) and JSON: meals, steps, weight |
| `make_workout.py` | wger JSON and generic CSV: sessions with exercise summaries |
| `track.py` | One canonical run rendered into all four activity formats |

`test_formats.py` parses the *same run* from GPX, TCX, KMZ and FIT and asserts
that distance, moving time, pace zones and GAP agree, so a parser cannot drift
away from the shared `Activity` model.

To try the app on synthetic data in a fresh clone:

```bash
.venv/bin/python examples/make_demo_data.py
```

It writes 5 activities across the three formats plus nutrition, weight, steps
and workouts into `data/`. Delete those files when you switch to real data.

CI (`.github/workflows/ci.yml`) runs three jobs: lint and format, the suite on
Python 3.11–3.14, and a smoke job that generates the demo dataset, boots
uvicorn and probes every API endpoint.

## Documentation

- `docs/GETTING_STARTED.md` — quick start for beta testers and hosted pilot users
- `docs/USER_MANUAL.md` — how to use the app
- `docs/ROADMAP.md` — shipped, next and explicitly out-of-scope work
- `docs/AI_MODELS.md` — model registry (`models.json`) and key handling
- `docs/AI_BENCHMARK.md` — comparing models against five prompts and three athlete situations
- `docs/DEPLOYMENT.md` — packaging as a standalone local app, host runbook and releases
- `docs/agents/roles.md` and `docs/agents/` — sub-agent roster, routing, issue tracker
- `docs/design/stitch-mobile/` — mobile design references behind the PWA shell
- `docs/adr/` — architecture decisions, including `0010-multi-user-deployment.md`, `0011-bilingual-ui.md`, `0012-hosted-topology.md`, `0013-mobile-first-pwa.md` and `0014-coach-roster.md`
- `docs/privacy/` — data flows, retention, processors and the French user notice (`NOTICE.fr.md`, served at `/privacy`)
- `docs/SALES_PROPOSAL_B2C.md` / `docs/SALES_PROPOSAL_B2B.md` — product proposals
- `docs/WGER.md` — wger API pull, key handling and errors
- `docs/research/` — cited notes behind every formula (`01`–`11`), including the competitive landscape (`10`)

## Notes & limitations

- **Distance**: the computation rejects aberrant GPS jumps (implied speed
  > 10 m/s) and falls back to the distance integrated from the recorded speed,
  which is more reliable. Some activities contain positional noise that can
  still slightly inflate the distance.
- **Elevation**: GPS altitude is noisy and smoothed before computing. Elevation
  gain is rate-independent: each rise is counted from the last kept altitude
  once it clears 1 m (`ELEVATION_THRESHOLD_M`), through the same
  `elevation_steps` helper used by totals and the per-kilometre table.
- **GAP**: grade-adjusted pace uses the Minetti (2002) energy-cost polynomial to
  express a hilly run as an equivalent flat distance; the gradient is measured
  over at least 50 m. It remains an estimate.
- **Load change (ACWR)**: a descriptive ratio of the last 7 days to the 28 days
  before; not an injury-risk score or a probability prediction. The research
  note (`docs/research/04-acwr.md`) reports a c-statistic around 0.57 and shows
  that random denominators reproduce odds ratios. Coach Running is a training
  tool, not a medical device.
- **Pace zones**: "standard" bounds (adjustable in `app/config.py`,
  `PACE_ZONES`) classify pace-based load when no RPE or heart-rate data applies,
  and the 80/20 intensity distribution (grade-adjusted).
- **Matched runs**: heuristic detection (grid similarity + distance); it may
  group two close-but-not-identical routes.
- **Hosted mode**: there are no encrypted backups yet; the Mac mini disk is
  LUKS-encrypted and its passphrase is typed at boot on a physical keyboard and
  screen (no remote unlock); the app depends on the mini, the box Wi-Fi and
  power. See `docs/DEPLOYMENT.md` and `docs/privacy/README.md`.

## License

Released under the **GNU Affero General Public License v3.0** — see
[`LICENSE`](LICENSE) for the full text.

In short: you may use, study, modify and redistribute this software, including
commercially, provided that derivative works stay under the same license and
that anyone interacting with a modified version over a network is offered its
source code.

Third-party components bundled in `app/static/vendor/` keep their own
licenses (Leaflet: BSD-2-Clause, Leaflet.heat/simpleheat: MIT) — see
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Copyright (c) 2026 Mathis Certenais.

