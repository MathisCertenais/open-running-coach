# Coach Running for Coaches & Clubs — Sales Proposal (B2B)

**See which athletes need attention this week — from the metrics they choose to share with you.**

---

## Executive summary

Coach Running is a running intelligence app for athletes. It reads activity
files (KMZ, GPX, TCX), computes the metrics that matter — **load change (ACWR),
fitness/fatigue/form, 80/20 intensity, pace zones, best efforts** — and shows
them to the athlete on a phone-first interface.

The hosted instance now includes a **read-only coach roster** in pilot: an
athlete grants a coach, named by email address, read-only access to an
allow-listed summary of their training; the grant is explicit, revocable at any
moment, and every read is logged and visible to the athlete. What is available
today is **the roster and its flags**. Plan assignment, AI summaries, per-athlete
exports and billing are not built yet.

## The problem for coaches

- Athletes train on **different devices**; data is scattered across Strava,
  Garmin, OpenTracks and others.
- Coaches lose hours every week **chasing files and rebuilding spreadsheets**.
- **Early warning signs** — load spikes, recurring pain, high RPE on easy runs —
  are easy to miss across 10–50 athletes.
- Most tools show **charts, not priorities**. Coaches need "who needs attention
  this week?", not another dashboard.
- **Privacy and consent**: athletes and clubs increasingly want control over
  health data.

## What is available today (pilot)

- **Read-only roster**, obtained only through explicit athlete grants. One row
  per athlete: name, shared since, last run date, runs and distance over the
  last 7 days, CTL / ATL / TSB, ACWR and its band, rolling easy share (80/20),
  and flags.
- **Flags on the roster**: `sharp_increase` (ACWR in the sharp-increase band,
  a >30% week-on-week jump) and `recurring_pain` (two or more pain reports in
  the last 14 days). No push or email notification: the flag is shown when you
  open the roster.
- **Athlete detail**: the same summary plus the **last 10 activities** — date,
  distance, moving time, average pace and RPE. Nothing else.
- **Optional pain indicator**: only if the athlete ticks a **separate** consent
  box; the coach then sees a yes/no flag and the number of reports in the last
  14 days — never where it hurts.
- **Athlete-controlled sharing**: the athlete names your email address in their
  profile, accepts the sharing sentence, sees when you last read their data and
  how many times, and can revoke at any moment. Access ends on your next request.
- **Phase 1, already usable**: the athlete can export their own one-page report
  (Markdown or print/PDF) and send it to you directly.

## What the coach sees — and does not see

| View | Content |
|---|---|
| **Roster** | Name, shared since, last run, 7-day runs and distance, CTL/ATL/TSB, ACWR and band, easy share, flags, optional pain flag and 14-day count |
| **Athlete** | The same summary + last 10 activities: date, distance, moving time, average pace, RPE |
| **Phase 1 report** | The athlete's own one-page report, sent by the athlete |

**Never shared, even with an active grant**: GPS track, map and heatmap, route
preview, activity filename, free-text notes, weight, nutrition, supplements,
shoes, goals, plans, strength sessions, check-in detail (sleep, readiness,
stress, legs, conditions), pain location, side, severity, timing and trend,
injury verdicts. **Read-only**: a coach has no write access to the athlete's
workspace, and nothing is copied into the coach's workspace — the roster is
computed from the athlete's data on each request.

## Not yet available

These appear in the long-term offer but are **not built** and must not be sold
as available:

- Plan assignment and compliance tracking.
- Coach notes and feedback.
- AI summaries, team briefings and "triage" (the hosted coach is one guarded
  local model for allow-listed accounts; summaries and briefings are not built).
- Per-athlete or squad PDF/CSV exports (only the athlete's own report export
  exists).
- Push or email alerts.
- Billing, paid tiers, athlete caps, roles, SSO, club workspace.

## The athlete's control

- **Explicit consent per coach**, given in the app at the moment of the grant,
  with the accepted consent version recorded.
- **Pain is a second opt-in**: never on by default, never detailed.
- **Every read is logged**: the athlete sees the date of the last read and the
  number of reads.
- **Revocation is immediate** and does not delete the athlete's account.
- **The grant and its history** stay in the athlete's data until account
  deletion; a revoked grant keeps its revocation date.
- **Data does not leave the host**: the coach reads through the same tunnel and
  the same host, as another identity.

## How athletes' data gets in (phased — honest)

**Phase 1 — Coach report (available).**
The athlete exports a one-page report from the app and sends it. Structured,
comparable data without changing anyone's workflow.

**Phase 2 — Read-only roster (available in the hosted pilot).**
The athlete grants a named coach address read-only access to the allow-listed
summary described above. Explicit consent, immediate revocation, logged reads,
no write access.

**Phase 3 — Full platform (not built).**
Plan assignment, AI summaries once the hosted LLM question is settled, billing
and club administration.

## Privacy & consent

- **Athletes own their data**; sharing with a coach is **opt-in**, per coach,
  revocable at any time.
- **Data minimisation**: only derived metrics and an allow-listed activity
  summary — never raw GPS tracks, notes or health detail.
- **Health data** (pain) is shared only through a separate opt-in checkbox, as
  a boolean and a count.
- **GDPR-minded**: explicit consent (art. 6(1)(a) and 9(2)(a)), access, right to
  withdraw, deletion.
- **Local-first option** for athletes and clubs who do not want a hosted
  instance.

## Why Coach Running

- **Analytics engine already built** — load, ACWR, 80/20, pace zones and best
  efforts are explainable and already on real data.
- **Device-agnostic** — KMZ, GPX, TCX; files come from Strava, Garmin,
  OpenTracks and others.
- **Explainable metrics** — coaches can defend every number to an athlete.
- **Privacy-first** — the athlete grants, sees every read and revokes in one
  gesture. A real differentiator with clubs and athletes.

## Pricing

Pricing is not set. **The pilot is free** while we validate with 5–10 coaches
and clubs. Nothing is charged and **no athlete cap or tier limit is enforced**
in the application. A paid offer will be announced separately once the pilot has
validated what coaches actually use.

## Pilot

We are looking for **5–10 coaches and clubs** to pilot Phases 1–2. You keep your
current workflow; you get a weekly report from your athletes and the read-only
roster, and we iterate with you.

## Roadmap

- Phase 1: athlete report export (available).
- Phase 2: read-only roster via athlete grant (available in the hosted pilot).
- Phase 3 (not built): plan assignment, AI summaries, billing, club
  administration, API integrations.

---

### Appendix — scientific references

- Banister EW, Calvert TW, Savage MV, Bach T (1975). A systems model of training for athletic performance.
- Foster C, et al. (2001). A new approach to monitoring exercise training (session-RPE).
- Gabbett TJ (2016). The training–injury prevention paradox (ACWR).
- Seiler S (2010). Best practice for training intensity and duration distribution.
- Daniels J. Daniels' Running Formula (VDOT).
- Coggan A. Training and Racing with a Power Meter (CTL/ATL/TSB).
- Riegel PS (1981). Athletic records and human endurance.

> Coach Running is a training tool, not a medical device. It does not diagnose or treat injuries.
