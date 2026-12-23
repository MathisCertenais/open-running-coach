# open-running-coach

Local-first running intelligence. Reads GPS activity files from `data/running/`
(OpenTracks **KMZ**, **GPX**, **TCX**, **FIT**), computes statistics and coaching
metrics, and renders them in a vanilla HTML/CSS/JS interface served by FastAPI on
`127.0.0.1`. Two modes: `local` (one user, one machine, no accounts, no telemetry)
and `server` (hosted, one workspace per tunnel-verified email — ADR-0010).

Public addresses: vitrine <https://running.mathiscertenais.com> (bilingual FR/EN
static site in `site/`, Cloudflare Pages) and app
<https://coach.mathiscertenais.com> (`COACH_MODE=server` behind Cloudflare
Access + a named Tunnel). The French privacy notice is at `/privacy`.

## Run

```bash
.venv/bin/python run.py                       # local mode: http://127.0.0.1:8000
.venv/bin/python -m pytest                    # test suite
.venv/bin/ruff check .                        # lint
python3 site/tools/build_llms.py --check      # site llms files up to date
TUNNEL_TOKEN=… docker compose up -d --build   # hosted mode (server + tunnel)
```

## Layout

| Path | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI routes and JSON API |
| `app/tenancy.py` | Identity header → workspace (hashing, per-workspace stores, deletion) |
| `app/config.py` | **All tunable constants** (pace zones, GAP, ACWR bands, TSB bands, plan parameters, upload limits) |
| `app/dates.py` | Local-day helpers (`COACH_TIMEZONE`); every aggregate groups by the runner's day |
| `app/cache.py` | Per-workspace cache of file-only activity results |
| `app/privacy.py` | Renders `docs/privacy/NOTICE.fr.md` as the `/privacy` HTML page |
| `app/activity.py` | Basic statistics: distance, pace, elevation, moving time |
| `app/analysis.py` | Splits, laps, pace zones, GAP, best efforts, matched runs, monthly stats |
| `app/coaching.py` | Training load, CTL/ATL/TSB, ACWR, load status, race status, 80/20, VO2max, race prediction, plan generation |
| `app/sharing.py` | Athlete-side coach grants: validation, consent, cross-workspace read, access log |
| `app/roster.py` | Coach-facing allow-listed projection (the only shape a coach can read) |
| `app/scan.py` | Pure activity scan over a workspace, shared by rescan and roster reads |
| `app/uploads.py` | Upload validation, ZIP/gzip extraction and import reports |
| `app/report.py` | One-page Markdown / print HTML report (EN/FR) |
| `app/coach_tools.py` | Read-only, bounded, aggregate-only tools the LLM coach may call |
| `app/injuries.py` | Pain episodes derived from check-ins and the strength-session link |
| `app/pacing.py` | Race-day pacing plan from a course GPX |
| `app/exercises.py` | Exercise-line parsing and muscle-group inference |
| `app/store.py` | SQLite persistence (stdlib `sqlite3`) |
| `app/parsers/` | Format parsers sharing one `Activity` / `TrackPoint` model (`kmz`, `gpx`, `tcx`, `fit`) |
| `app/connectors/` | File-based imports (OpenNutriTracker, wger-style JSON) |
| `app/coach_llm.py` | Opt-in multi-model LLM client |
| `app/static/` | Frontend: `index.html`, `style.css`, `app.js`, `i18n.js` (EN/FR), PWA shell, vendored Leaflet |
| `site/` | Bilingual FR/EN showcase (14 pages, HTML/CSS, JSON-LD only); `_worker.js` edge 301; `tools/build_llms.py` |
| `tests/test_site_seo.py` | Guards site metadata, JSON-LD, `llms.*`, sitemap, gallery dialog and screenshots |
| `Dockerfile`, `compose.yaml` | Hosted image (`COACH_MODE=server`) + `cloudflared` sidecar, no published port |

## Hard rules

- **Code in English, UI bilingual (EN/FR)** — code, comments, docstrings and
  commit messages stay English. User-facing UI text and the `/report` page are
  bilingual English + French, defaulting to the browser language (ADR-0011):
  French lives only in the `fr` dictionary in `app/static/i18n.js` and the
  French report strings. **French UI copy uses "tu" everywhere** (see
  `CODING_STANDARDS.md`); the showcase site and privacy notice already do.
- **Runtime dependencies**: `fastapi` and `uvicorn`. Nothing else. Prefer the
  standard library. Dev-only tooling lives in `requirements-dev.txt`.
- **Tunable constants belong in `app/config.py`**, never inline in logic.
- **No frontend framework, no build step.** Vanilla JS, ES modules not required,
  vendored libraries only.
- **`site/` has no browser JavaScript** except `application/ld+json` script
  blocks; no external subresource, no tracker. `site/_worker.js` runs at the edge
  only. SEO guards live in `tests/test_site_seo.py`; regenerate `site/llms.txt`
  and `site/llms-full.txt` with `python3 site/tools/build_llms.py`.
- **API returns structured facts, not stored sentences.** Codes and parameters
  go over the wire; EN/FR sentences are built in `app/static/i18n.js`.
- **Never present ACWR or any metric as an injury-risk prediction or
  probability.** It describes how fast load is changing; the product is a
  training tool, not a medical device (`docs/research/04-acwr.md`).
- **Tests never depend on the wall clock or the machine zone.** Use
  `app.dates.local_today()` / `local_date()` and anchor synthetic fixtures on
  the local day; set `COACH_TIMEZONE=UTC` only when a test is explicitly about
  UTC.
- **Local-first**: no network calls at runtime except map tiles and the
  explicitly opt-in LLM coach. API keys come from environment variables and are
  never written to the database or sent to the browser.
- **Secrets only in the host `.env` (mode 600)**, never in git or the image; no
  published port; `IDENTITY_HEADER` is trusted only behind Cloudflare Tunnel +
  Access.
- **Accessibility is a product requirement**, not a polish pass: WCAG 2.1 AA
  minimum. Keyboard reachable, visible focus, labelled controls, no
  colour-only meaning.

## Data quirks that must keep working

- Heart rate and cadence are declared in the OpenTracks schema but absent from
  current files. Every consumer must tolerate `None`.
- GPS position jumps exist. Use `step_distance()`, which rejects implied speeds
  above `MAX_IMPLIED_SPEED` and falls back to the speed sensor.
- GPS altitude is noisy. Smooth before computing grade or elevation.
- **Elevation gain is rate-independent**: use `elevation_steps` with
  `ELEVATION_THRESHOLD_M` (1 m) from the last kept altitude; totals and the
  per-kilometre table must use the same helper.
- **Local days**: every day/week/month grouping uses the runner's zone through
  `app/dates.py` (`COACH_TIMEZONE`; `Europe/Paris` in server mode). Never read
  UTC or the host clock directly.
- Distance is the robust step distance; moving time excludes `IDLE` points and
  gaps longer than `MAX_MOVING_GAP`.
- A `<Track>` is one manual segment (lap). Multiple tracks = interval session.

## Hosted deployment & releases

Verified 23 December 2026; details and open items in `docs/DEPLOYMENT.md`,
`docs/ROADMAP.md`, `docs/privacy/README.md` and ADR-0012.

- **Host**: 2014 Mac mini (`Macmini7,1`, Intel amd64), Ubuntu Server 24.04.5
  (kernel 6.8.0-139-generic), hostname `breizh`, user `profile`, 4 vCPU, 7.6 GiB
  RAM, 1 TB HDD under LUKS (LVM `ubuntu-vg`, passphrase at boot — a physical
  keyboard and screen are needed; no remote unlock yet). Docker CE 29.10.2,
  Compose v5.8.1. Reached over the box Wi-Fi (`wlp2s0`, Broadcom BCM4360 via
  `broadcom-sta-dkms`); the mini's Ethernet port shows no link.
- **Stack**: repo at `~/open-running-coach`; `.env` mode 600 holds
  `TUNNEL_TOKEN` (never print it); compose services `app` + `tunnel`
  (`cloudflared`, `http2`, no published port, `restart: unless-stopped`); volume
  `coach_coach-data`; workspaces in `data/users/<sha256(email)>`. `/privacy`
  serves `docs/privacy/NOTICE.fr.md`, copied into the image by the Dockerfile
  (`.dockerignore` re-includes only that file). `COACH_TIMEZONE` defaults to
  `Europe/Paris` in server mode. The service is up as long as the mini, the box
  and power are; there are no encrypted backups yet.
- **Deploy the app** (`<lan-ip>` is the mini's LAN address):
  ```bash
  ssh profile@<lan-ip> 'cd ~/open-running-coach && git pull --ff-only && docker compose up -d --build'
  ```
- **Deploy the vitrine**:
  ```bash
  WRANGLER_HIDE_BANNER=true npx --yes wrangler pages deploy site --project-name=coach-running --branch=main --commit-dirty=true
  ```
- **Cloudflare**: zone `mathiscertenais.com`; Pages project `coach-running`
  serves `running.mathiscertenais.com`; app `coach.mathiscertenais.com` is a
  named Tunnel target behind Access (One-time PIN, allow-list, 24 h session).
  **Never put `running.mathiscertenais.com` behind an Access application** — an
  Access app created for the Pages hostname also covered the custom domain and
  blocked the public site and sitemap. `site/_worker.js` 301s
  `coach-running.pages.dev` and preview hosts to the canonical domain instead.
  Keep Browser Cache TTL at "Respect Existing Headers" so the app's `no-cache`
  on `/`, `/static/*` and `/sw.js` survives.
- **Releases**: `v0.2.1` is the latest tag (22 Dec 2026); `main` is 5 commits
  ahead and the next tag will include them. Tag `vX.Y.Z` on the release commit,
  push, then `gh release create vX.Y.Z --title "…" --notes-file …`; never move a
  published tag.

## Sub-agents and routing

Sub-agent definitions live in `~/.config/opencode/agents/*.md`, not in this
repo. The roster and required evidence are in `docs/agents/roles.md`.

- `architect` — module boundaries, hosted topology, data model; writes ADRs
  before cross-cutting structure.
- `developer` — `app/` backend, API, persistence, parsers and formulas, with
  tests (pytest + ruff clean).
- `ui` — `app/static/` and `site/` visual, accessibility and browser QA work
  (headless Chrome at phone and desktop widths, dark/light, screenshots read
  back).
- `scientist` — formula and threshold correctness against `docs/research/`;
  pins behaviour with tests and states what a metric cannot tell the user.
- `quality` — independent verification before push: re-run checks and read the
  diff.
- `security` — secrets, privacy, GDPR/health data, dependency and licence
  review.
- `writer` — documentation, manual, release notes, in-product copy; keeps to
  shipped capabilities and the user's vocabulary.
- `marketing` — positioning and sales documents; must stay inside what is
  actually shipped.

Rules:

- Hand each sub-agent a crisp brief: goal, acceptance criteria, files it owns,
  and the report format and evidence expected.
- In parallel, assign disjoint file ownership; no two sub-agents edit the same
  file.
- Nothing is pushed, tagged, released or deployed without owner approval,
  except work covered by the owner's standing approval.
- Owner-only: the Cloudflare dashboard (DNS, Pages, Access, tunnel token), the
  LUKS passphrase, and phone tests.

## Where to look before changing anything

- `GLOSSARY.md` — canonical vocabulary for every metric. Use these exact terms.
- `CODING_STANDARDS.md` — the rules a reviewer will enforce on your diff.
- `docs/adr/` — why the architecture is what it is. Do not "fix" a deliberate
  decision without reading the ADR that made it.
- `docs/research/` — literature notes backing the coaching formulas.
- `docs/privacy/` — where a byte goes in hosted mode and the retention rules.
- `docs/ROADMAP.md` — shipped, next and explicitly out-of-scope work.
- `docs/DEPLOYMENT.md` — packaging, host runbook and release process.
- `docs/design/stitch-mobile/` — mobile design references behind the PWA shell.
- `docs/agents/roles.md` — sub-agent roster, evidence and ownership rules.

## Agent skills

### Issue tracker

GitHub Issues on `MathisCertenais/open-running-coach`, driven with the `gh` CLI.
See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: root `GLOSSARY.md` plus `docs/adr/`. See `docs/agents/domain.md`.
