# Roadmap — Coach Running

Last updated: 23 December 2026. `main` is ahead of the `v0.2.1` tag: five code
commits listed below plus the documentation close-out.

## Purpose

One place to read what is shipped, what is being worked on, and what the project
does not promise. The code, tests and release notes are the source of truth; this
file is updated when a tag ships or a scope decision is recorded. Host facts and
open operational items live in [`DEPLOYMENT.md`](DEPLOYMENT.md) and
[`privacy/README.md`](privacy/README.md); architecture decisions live under
[`adr/`](adr/).

## Released

- **`v0.1.0`** (25 Oct 2026) — first public release: local-first running
  dashboard (KMZ/GPX/TCX, map, splits, zones, GAP, records, heatmap), coaching
  analytics, post-run check-in, plan generator and optional LLM coach, with no
  telemetry.
- **`v0.1.1`** (26 Oct 2026) — local AI-coach benchmark and model registry,
  read-only coach tools, race-day pacing, critical speed and fade, Minetti GAP,
  exercise-level sessions and injury watch, automatic shoes.
- **`v0.2.0`** (22 Dec 2026) — mobile-first PWA ([ADR-0013](adr/0013-mobile-first-pwa.md)):
  5 tabs (Today, Activities, Coaching, Plan, More), offline shell and Android
  share target; hosted server mode on a LUKS-encrypted Mac mini behind
  Cloudflare Tunnel + Access ([ADR-0010](adr/0010-multi-user-deployment.md),
  [ADR-0012](adr/0012-hosted-topology.md)); athlete-granted read-only coach
  roster ([ADR-0014](adr/0014-coach-roster.md)); FIT parsing and Strava archives;
  29 issues fixed
  ([#11–#39](https://github.com/MathisCertenais/open-running-coach/issues?q=is%3Aissue+is%3Aclosed)).
- **`v0.2.1`** (22 Dec 2026) — bilingual FR/EN showcase site (14 pages: landing,
  pilot, privacy notice, 3 guides ×2, 21-term glossary ×2), hreflang, JSON-LD,
  sitemap, crawler rules, `llms.txt`/`llms-full.txt` and IndexNow key.
  [Release notes](https://github.com/MathisCertenais/open-running-coach/releases).

## On `main` since `v0.2.1` (untagged)

The next tag will include:

- Plain-language **load status** and **pre-race block** (`e465999`, `c22b6fb`):
  `GET /api/coaching/acwr` returns structured `status` and `race_status` facts;
  Today, Plan and Coaching turn them into text. No percentages and no
  injury-risk claim. Form bands: TSB below −10 reads tired, above +5 reads
  fresh, between reads neutral; the race block appears within 14 days of a race
  plan's date.
- Showcase **gallery zoom** with numbered text highlights and FR/EN screenshots
  (`145d923`): one native `<dialog>` opened with `commandfor`/`command`, radio
  slides, focus trap and return, no browser JavaScript.
- `coach-running.pages.dev` and preview hosts **301** to the canonical domain via
  an edge worker (`site/_worker.js`, `bdcaecc`).
- Tests anchored on the runner's **local day** (`0cafad0`) and this
  documentation refresh.

## Now / next

- Collect pilot feedback from the 3 invited runners and fix what blocks a first
  week of real use.
- Owner validation of the English privacy notice
  (`running.mathiscertenais.com/en/privacy`, translated from
  [`privacy/NOTICE.fr.md`](privacy/NOTICE.fr.md)).
- Confirm the Strava archive wording on a real export: gzip members read, photos
  ignored, counts reported.
- Encrypted backups with 30-day rotation and one dated restore test.
- Download and store the Cloudflare DPA with [`privacy/`](privacy/).
- Written consent from the invited users and the pilot coach.
- Cap container log rotation on the host.
- Optional remote LUKS unlock (`dropbear-initramfs`); today the passphrase at
  boot needs a keyboard and screen on the mini.
- Run a B2B pilot for **roster and flags only** (read-only, athlete-granted).
- Keep the sales documents aligned with what exists; no prices or caps until
  billing exists.

## Later / not built

Ideas, not commitments:

- Coach notes, feedback, plan assignment and AI summaries — the hosted coach
  itself now exists behind an allow-list on a local model (ADR-0015); these
  derived features are still unbuilt.
- Billing, tiers and caps: none exist.
- Club workspace, roles, SSO: only explicit athlete-to-coach grants exist.
- Data residency choices.
- FIT laps parsed as segments (a FIT file currently forms one segment).
- Native app-store packaging; the shipped mobile path is an installable PWA.

## Explicitly out of scope / never promised

- **Injury-risk percentage, probability or prediction.** ACWR is a descriptive
  load-change ratio ([`research/04-acwr.md`](research/04-acwr.md): c-statistic
  ~0.57; random denominators reproduce odds ratios). The product is a training
  tool, not a medical device, and never diagnoses or treats injuries.
- A **server-mode LLM coach** with per-user keys or the model registry; the
  hosted coach is one admin model (Gemma 4 31B on ragarenn), allow-listed and
  guarded against red flags (ADR-0015).
- Tracking, ads, social graphs or telemetry in either mode.
