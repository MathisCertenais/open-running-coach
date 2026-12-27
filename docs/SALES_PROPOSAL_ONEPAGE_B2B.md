# Coach Running for Coaches & Clubs — One-page proposal (B2B)

**See which athletes need attention this week — from the metrics they choose to share with you.**

## The problem

Athletes train on Strava, Garmin and OpenTracks; data is scattered. Coaches lose hours chasing files and miss early warning signs — load spikes, recurring pain, high RPE on easy runs — across 10–50 athletes. Most tools show charts, not priorities.

## The solution

A read-only coach roster on top of the athlete app's analytics engine: each athlete explicitly grants a coach, by email address, access to an allow-listed summary of their training. The athlete can revoke at any moment and sees when the coach last read it.

## How it works

1. **Athletes keep their free app** (KMZ / GPX / TCX files from any device).
2. **The athlete grants you access** in their profile: names your email address, accepts the sharing sentence, and optionally ticks a separate box for the pain indicator.
3. **You get the roster** — read-only, computed from the athlete's data on each request, with a last-read date visible to the athlete.

## What the coach sees

- **Roster** — name, shared since, last run, 7-day runs and distance, CTL/ATL/TSB, ACWR and band, easy share (80/20).
- **Flags** — sharp load increase (ACWR band or >30% week-on-week) and recurring pain (2+ reports in 14 days).
- **Optional pain indicator** — a yes/no flag and the 14-day count, only if the athlete opted in; never where it hurts.
- **Athlete detail** — the same summary plus the last 10 activities: date, distance, moving time, average pace, RPE.
- **Never shared** — GPS track, map, notes, weight, nutrition, shoes, goals, plans, check-in detail, pain location/severity, injury verdicts. No write access.

## Not yet available

Plan assignment and compliance, coach notes, AI summaries/briefings (the hosted coach is one guarded local model exposed to allow-listed accounts only), per-athlete PDF/CSV exports, push/email alerts, billing, paid tiers and caps, roles, SSO, club workspace.

## Phased and honest

- **Phase 1 — athlete report export** (available): the athlete exports a one-page report and sends it.
- **Phase 2 — read-only roster** (available in the hosted pilot): explicit grant, allow-listed summary, logged reads, immediate revocation.
- **Phase 3 — full multi-athlete platform** (not built): plans, AI summaries, billing, club administration.

## Privacy

Explicit per-coach consent (GDPR art. 6(1)(a) and 9(2)(a)), separate opt-in for the pain flag, every read logged and visible to the athlete, immediate revocation, data stays on the host. Local-first app still available for solo athletes.

## Why Coach Running

Analytics already built · device-agnostic · explainable metrics — numbers coaches can defend to athletes · privacy-first: the athlete grants, sees every read, revokes in one gesture.

## Pricing

Pricing is not set. **The pilot is free** while we validate with 5–10 coaches and clubs; nothing is charged and no athlete cap or tier limit is enforced in the application. A paid offer will be announced separately.

## Pilot

We're looking for **5–10 coaches/clubs**. Keep your workflow; get a weekly report from your athletes and the read-only roster, and iterate with us.

> Coach Running is a training tool, not a medical device.
