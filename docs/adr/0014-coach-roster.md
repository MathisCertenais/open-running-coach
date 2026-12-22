# Coach roster: explicit, revocable athlete grants

Status: accepted and implemented (slices 1–4) on 2026-12-21. Slice 5 stays
out of scope; the open decisions below were settled with the owner's
recommendations: pain flag opt-in per grant, recorded consent version,
re-consent after revoke, no caps, one daily access-log row per grant, and the
sales documents sell roster and flags only.

A coach needs to follow several athletes. The B2B proposal sells that roster
(Coach Starter and above), and issue #9 records that it does not exist. This ADR
adds the smallest thing that makes the offer honest without breaking the
per-identity isolation ADR-0010 built: an athlete **grants** a named coach email
read-only access to a fixed, allow-listed projection of their derived metrics,
and can revoke it at any moment. There is no club workspace, no role, no plan
assignment and no billing.

## Context

### What exists today

- Server mode maps a tunnel-verified email to an isolated workspace,
  `data/users/<sha256(email)>/{coach.db,data/…}`, created on the first
  authenticated request (`app/tenancy.py:124-146`, ADR-0010). The request's
  workspace lives in a `ContextVar` for the length of one request
  (`app/tenancy.py:80-96`, `app/main.py:163-200`). A request without a bound
  workspace in server mode raises instead of falling back
  (`app/tenancy.py:91-96`).
- The identity is an email header only (`app/config.py:88-90`,
  `app/tenancy.py:45-53`). There are no accounts, no roles, no membership and no
  invitation table — the allow-list lives in the Cloudflare Access policy and
  holds at most 50 identities (ADR-0010 lines 75-77, ADR-0012 line 82).
- The raw address never reaches a path, a log line or an error message; the
  domain code never sees it.
- The only way an athlete can share today is a self-initiated export: the
  Markdown/PDF report (`app/report.py`, "exports for a coach, a physiotherapist
  or an archive"; `GET /api/export/markdown`, `GET /report`,
  `app/main.py:1557-1619`) and the whole-workspace ZIP
  (`app/main.py:1760-1795`).
- The word **coach** already means the opt-in LLM assistant in this codebase
  (`app/coach_llm.py`, `/api/coaching/*`, the `Coach` tab of the Coaching view).
  It is disabled in server mode (`app/main.py:81-89`, ADR-0010 lines 103-108).
  A human coach is a new concept and needs a different word on every surface.

### What the offer sells

`docs/SALES_PROPOSAL_B2B.md:50-59` and `docs/SALES_PROPOSAL_ONEPAGE_B2B.md:26-30` already describe
three phases, and only the third is "accounts and roles": Phase 1 is a
self-exported report, Phase 2 is an opt-in read-only roster. The tier table
(`docs/SALES_PROPOSAL_ONEPAGE_B2B.md:40-47`) sells **Coach Starter** (≤15 athletes, roster, alerts, AI
summaries), **Coach Pro** (plan assignment, reports) and **Club/Enterprise**
(roles, SSO, data residency). Phase 2 does not exist either, and the AI
summaries cannot ship in server mode while the LLM coach is disabled there.

### What the change must survive

- **Three users today**, one of them the owner, and a B2B offer that is
  unfunded and unvalidated. The design must cost one pilot, not one platform.
- **Another dependency**: none. FastAPI and uvicorn stay the only runtime
  dependencies (ADR-0003) and the frontend stays vanilla (ADR-0002).
- **Ten times the data**: the roster reads derived metrics; it never copies
  GPS tracks, so its size does not grow with the raw files beyond parsing them.
- **Another athlete or another coach**: the model must not assume one coach per
  athlete or one athlete per coach. It does not: grants are rows, not columns.
- **Another platform**: the phone shell of ADR-0013 stays as it is; the roster
  is a view under More, not a sixth tab.
- **The privacy invariant**: `docs/privacy/NOTICE.fr.md:42-49` tells the user
  "Aucun autre utilisateur n'a accès à tes données", and `i18n.js:671` says the
  same in the app. The moment a grant exists, both statements are false and
  must change. Per-identity isolation is a feature, not an obstacle; the grant
  is an exception the athlete opens explicitly, not a widening of the default.

### The forces

- Athlete data includes pain and injury check-ins: article 9 GDPR health data
  (`docs/privacy/DATA-FLOW.md:48-50`). A third person reading it needs explicit
  consent, a named recipient, a specific list of what is shared, and an
  immediate way to withdraw.
- The controller is the server owner (`docs/privacy/README.md:13-14`). No new
  processor is introduced by a grant; data does not leave the host or the
  workspace directory.
- The codebase has a sharp seam at `app/tenancy.py` and a hard rule that domain
  modules know nothing about deployment. A second cross-workspace read path must
  attach at that seam, not by threading an `athlete_id` through 40 routes.
- Read paths in this app write. `_rescan` imports connector files and applies
  the auto-shoe rule into the database (`app/main.py:289-320`, calls at 314-317),
  and every read goes through `_ensure_fresh` (`app/main.py:349-355`). Anything
  that runs an existing route against another user's workspace would write into
  that user's database.

## Options considered

### A — Coach receives self-exported reports only (no code)

The athlete downloads `/report` or the Markdown and sends it. This is Phase 1 of
the sales doc, it exists, it costs nothing, and it keeps ADR-0005 intact.
Cost: the athlete repeats the export every week, the coach gets a document per
athlete with no roster, no comparison and no alert, and there is no consent
record or revocation because the file is out of the app's hands once sent.
Failure mode: the offer stays ahead of the product — the exact gap this issue
reports — and a pilot coach cannot run 15 athletes on weekly attachments.

### B — Explicit, revocable athlete grant (read-only roster view)

The athlete names a coach's address in their own workspace; the coach then sees
a derived, read-only roster of everyone who granted them access. Consent is
recorded in the athlete's database, revocation is immediate, and every read is
logged where the athlete can see it. Cost: one table, two new route families, two
new modules, one new view and a notice update. Failure modes: the athlete grants
to a wrong or stale address (the grant follows the address, not a person — the
coach changing jobs keeps access until revoked); the coach's address must already
be admitted by the Access policy, and the app cannot tell the athlete whether it
is. Both are answered with copy and a read stamp, not with machinery.

### C — Shared club workspace (org tenancy)

The coach owns a workspace; athletes are members. This is Phase 3 of the offer
and the only model that makes "club" natural, but it inverts everything the
current data model assumes: one writer becomes many, deletion becomes an
object-level operation inside someone else's database, roles and invitations
appear, and the controller question moves to the club. Cost: schema, membership,
invitations, migrations and a legal review, before any coach has paid. Failure
mode: a multi-writer database is hard to undo once athletes' rows live in it.

### D — Separate roster service, warehouse or external BI

Copy the metrics into a second store and serve the roster from it. Rejected: a
copy of health data outside the workspace directory doubles the retention and
breach surface, conflicts with account deletion being a single `rmtree`
(`app/tenancy.py:193-206`) and with the export being the complete dataset, and
needs a pipeline, a scheduler and a dependency the project does not have
(ADR-0003). At 3 identities and a 50-identity ceiling the derived metrics are
cheap to compute per request; a warehouse buys nothing.

## Decision

**Option B now, staged towards C.** The grant model is additive: when a club
buyer actually needs shared ownership, C becomes a new owner of the same
projection (`app/roster.py`) rather than a rewrite of it. This ADR does not
build C.

Explicitly **not in this ADR**: plan assignment, coach notes or comments, coach
feedback, billing or tier enforcement, SSO, data residency, AI summaries, push
notifications, aggregate team reports, and any club-level entity. Phase 1 is
read-only derived metrics for an athlete who chose to share.

### No role: a coach is an identity that holds a grant

There are no roles, no `is_coach` flag and no role switcher. Any admitted
identity that has at least one active grant gets a roster; everyone else gets an
empty list. Being admitted is still the tunnel policy's job — the app never
invites anyone, and adding an address to a grant does not admit it.

### Grants live in the athlete's workspace, in the athlete's database

A `grants` table and a `grant_access` log are added to the schema in
`Store._init_schema` (`app/store.py:27-230`), so every workspace — local mode
included, where the routes are not served — gets them on its next open.

```sql
CREATE TABLE IF NOT EXISTS grants (
    id              TEXT PRIMARY KEY,            -- secrets.token_urlsafe(GRANT_ID_BYTES), opaque
    coach_email     TEXT NOT NULL,               -- normalised address the athlete typed
    coach_id        TEXT NOT NULL,               -- sha256(coach_email) == workspace_id()
    share_pain      INTEGER NOT NULL DEFAULT 0,  -- opt-in pain flag, see below
    consent_version TEXT NOT NULL,               -- version of the consent text accepted
    created_at      TEXT NOT NULL,
    revoked_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_grants_coach ON grants (coach_id);

CREATE TABLE IF NOT EXISTS grant_access (
    grant_id  TEXT NOT NULL,
    day       TEXT NOT NULL,                     -- UTC date
    first_at  TEXT NOT NULL,
    last_at   TEXT NOT NULL,
    reads     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (grant_id, day)
);
```

Why in the athlete's database and not in a server-level registry under
`DATA_USERS_DIR` or in the coach's database:

- **Deletion is already a filesystem operation.** `delete_workspace` removes the
  directory (`app/tenancy.py:193-206`); grants and the access log die with the
  data and there is no second place to clean, no ordering between two files and
  no orphan rows if a step fails.
- **Export is already the complete dataset.** `_write_workspace_archive`
  (`app/main.py:1760-1767`) ships `coach.db`; the athlete's record of who could
  read their data is in their own ZIP.
- **The athlete is the only writer.** Creating and revoking are one
  transaction in their own workspace. A registry in the coach's workspace would
  make revocation a cross-workspace write that can fail halfway, and would tie
  consent to an account the coach can delete.
- **The scan is bounded.** Finding a coach's grants means one indexed query per
  existing workspace. There are at most 50 identities (ADR-0012 line 82) and
  three today. The scan opens each `coach.db` with a read-only connection and
  reads only the `grants` table; a missing table means "no grants". It never
  opens the owner's store, never migrates anyone's schema and never touches the
  activity cache. At the scale where 50 opens per roster request is too slow the
  answer is an index, and this ADR says not to build it yet.

**One new piece of identity data.** `coach_email` stores the address the athlete
typed, so the athlete can see who has access and revoke it. That contradicts
`docs/privacy/DATA-FLOW.md:42` ("email address … only as a hash on the server"),
which must be amended: the address of a coach an athlete chose to share with is
part of that athlete's workspace until the grant is deleted with the account.
The workspace directory, logs and error messages are untouched; the coach's own
workspace is still addressed by hash.

### What the coach sees: an allow-list projection

The roster payload is built field by field in `app/roster.py`; a test asserts the
exact key set, so a field appears only when this ADR is amended.

Per athlete, in the roster list and at the top of the athlete view:

| Field | Source | Notes |
| --- | --- | --- |
| `grant_id` | `grants.id` | opaque; the only handle the coach ever holds |
| `name` | profile `name` | the name the athlete set; fallback "Athlete" |
| `shared_since` | `grants.created_at` | date only |
| `last_run` | activities | UTC date of the last activity |
| `runs_7d`, `distance_7d_m` | activities | last `ROSTER_WINDOW_DAYS` days |
| `ctl`, `atl`, `tsb` | `coaching.fitness_series` | glossary vocabulary |
| `acwr`, `acwr_band` | `coaching.acwr_series` | current value and band |
| `easy_share_pct` | `coaching.intensity_distribution` | rolling window, grade-adjusted pace |
| `flags` | derived | from the ACWR band and the pain flag; no new model |
| `pain_flag`, `pain_reports_14d` | `activity_feedback.pain` | **only when `share_pain = 1`** |

The athlete view adds `activities`: the last `ROSTER_ACTIVITY_LIMIT` rows of
`{date, distance_m, moving_time_s, avg_pace_s_per_km, rpe}` — no activity id
(the id is a content fingerprint), no filename, no coordinates, no route
preview, no map, no note, no feedback row. Nothing from the athlete's workspace
is copied into the coach's workspace; the view is computed per request.

**Excluded by decision (data minimisation):** GPS track and every coordinate,
route thumbnails and the heatmap, activity filenames, free-text notes, pain
location, side, severity, timing and trend, the athlete's injury verdicts,
check-in detail (readiness, sleep, stress, legs, conditions, race flag), weights,
nutrition, supplements, shoes, goals, plans, strength sessions, the report's
injury episodes, and every write. Dates are not excluded: a roster without dates
is not a roster.

Pain is health data with a specific meaning. The default is that a grant shares
metrics only; `share_pain` is a second, separate checkbox with its own sentence,
and the flag it enables is a boolean plus a count — never where it hurts. This
is the minimum that makes the "pain" column and the recurring-pain alert of the
offer possible; whether to offer it at all is the owner's decision below.

### Where the code goes: three seams

- **`app/scan.py`** — the pure file-reading part of `_rescan` moved out:
  `iter_running_files(workspace)` and `scan_activities(workspace)`, returning
  `dict[str, Activity]`. No store, no connector import, no auto-shoe, no cache
  write. `main._rescan` keeps its side effects and calls it, so the owner's path
  behaves exactly as before.
- **`app/sharing.py`** — the grant record and its rules: `create_grant`,
  `revoke_grant`, `list_grants` (owner side, take a `Store`), and
  `iter_active_grants(coach_id)` / `find_active_grant(coach_id, grant_id)` (the
  read-only scan), plus `record_access(grant_id, today)` which upserts the day
  row in `grant_access`. It owns the only read that crosses workspaces.
- **`app/roster.py`** — the projection: `roster_row(activities, store, today)`
  and `athlete_view(activities, store, today, share_pain)`, pure over `coaching.*`,
  `injuries.build_episodes` and `activity_feedback`, no FastAPI, no tenancy, no
  `main`. It takes the workspace's parsed activities and its `Store` as
  arguments and returns the allow-listed dict. This is the seam a club workspace
  (C) would also consume.
- **`app/tenancy.py`** — additive only: `iter_workspaces()` yielding the
  existing `Workspace` objects under `DATA_USERS_DIR` without creating anything,
  and `store_for(workspace_id)` sharing the `_stores` cache and its lock with
  `get_store()` (`app/tenancy.py:178-190`). `workspace_for`, `get_store`,
  `current_workspace` and `delete_workspace` are not changed.

### Authorisation: no context switching

The obvious alternative is a read-only impersonation of the athlete's workspace
inside the request `ContextVar`, so that the existing routes serve the athlete's
data to a coach. This ADR deliberately does not do that:

1. The coach's request stays bound to the coach's own workspace. `current_workspace()`
   and `current_identity()` are the coach's own for the whole request; the
   isolation invariant of `app/tenancy.py` is not widened.
2. The only cross-workspace read path is the roster handlers, which resolve an
   opaque `grant_id` to an athlete workspace and pass that `Workspace` and its
   `Store` **explicitly** to `roster.*`. No existing route is coach-readable,
   and no existing route is touched.
3. Binding the athlete's workspace and calling the existing routes would have
   run `_ensure_fresh` → `_rescan` → connector imports and the auto-shoe rule
   (`app/main.py:289-320`), writing into the athlete's database during a coach's
   read; isolating that would need a read-only store facade and a route
   allow-list that fails open for every new route until someone remembers it.
   The roster projection is an allow-list of fields instead, which fails closed.

Consequences: a coach who calls `PUT /api/profile` edits their own profile; the
athlete's workspace is unreachable from any route other than the two roster
handlers, both of which require an active grant. `GET /api/roster/{grant_id}`
answers 404 — the same answer as an unknown id — when there is no active grant
for the caller, so the route is not an oracle for who granted whom.

In local mode the new prefixes are added to `_LOCAL_DISABLED_PREFIXES`
(`app/main.py:95`) and answer 404 like the account routes. In server mode
nothing is disabled. The new paths are `/api/sharing/*` and `/api/roster/*`;
they avoid `/api/coach` because `/api/coach` would prefix-match `/api/coaching`
in `_is_local_disabled`, and because "coach" already means the LLM assistant.

### API

Owner side, bound to the caller's own workspace:

- `GET /api/sharing/grants` →
  `{"grants": [{"id", "coach_email", "share_pain", "consent_version", "created_at", "revoked_at", "last_access_at", "reads"}]}`
- `POST /api/sharing/grants` — JSON body
  `{"coach_email": "…", "share_pain": false, "consent": true}` →
  `{"grant": {…}, "coach_known": true|false}`. Refuses (400) without
  `consent: true`, on an address that is not a plain `local@domain` form,
  on the athlete's own address (`workspace_id(email) == workspace.id`), and on
  a duplicate active grant for the same address. `coach_known` is whether a
  directory exists for that address — a spelling hint, not an admission check.
- `DELETE /api/sharing/grants/{grant_id}` → `{"ok": true}` or 404. Sets
  `revoked_at`; the row stays for the athlete's record and export.

Both are state-changing requests under the tunnel's cookie session, so they
reuse the same-origin guard extracted from `api_account_delete`
(`app/main.py:1810-1818`): JSON content type for the POST, and a
`Sec-Fetch-Site` check of `same-origin`/`none` on both.

Coach side:

- `GET /api/roster` → `{"athletes": [roster row, …]}` ordered by whether
  `flags` is non-empty, then name. Empty list for anyone without a grant. Each
  row gets an access log entry for today.
- `GET /api/roster/{grant_id}` → `{"athlete": {…}, "activities": [ … ]}`, with
  the access log entry. 404 without an active grant.

There is no cross-request cache of grants or views: the roster is recomputed
from the workspaces on every request, so a revocation is effective on the next
request in the same process. If a cache is ever added it must be invalidated on
revoke; today it would buy little.

`app/config.py` gains the tunables: `GRANT_ID_BYTES`, `SHARING_CONSENT_VERSION`,
`ROSTER_WINDOW_DAYS`, `ROSTER_ACTIVITY_LIMIT`, `PAIN_FLAG_DAYS`.

### UI

Mobile-first per ADR-0013: tokens, dark-first, 44 pt targets, no sixth tab, no
build step. Two places, both reached from **More**:

- **Athlete: "Share with a coach"**, a panel inside Profile next to "Your data"
  (`index.html:563-580`), which is a Lot 2 view of the mobile plan (ADR-0013
  lines 90-92). It lists active grants (`coach_email`, "Shared since {date}",
  "Last read {date}" or "Never read yet", a "Revoke access" button with a
  confirmation `<dialog>`), the creation form (email, the opt-in pain
  checkbox, an unticked explicit consent checkbox that names the coach, a link
  to the notice), and one sentence of scope: only the metrics on this page are
  shared — GPS tracks, notes, weights, nutrition and check-ins stay private.
  `account.sub` (`i18n.js:671`) and its French twin change from "nobody else
  can read it" to "nobody can read it unless you share it below".
- **Coach: "Roster"**, a new `<section id="view-roster">` reached from More
  (mobile `index.html:584-647`, desktop More menu) and through the hash
  `#/more/roster` added to `HASH_BY_VIEW` / `VIEW_BY_HASH` / `APPBAR_TITLE_KEYS`
  (`app.js:245-270`). `switchView` is untouched. The list is the athlete
  switcher; each row opens the athlete view, which carries a read-only banner
  ("Read-only — {name} shared these metrics with you. They see each time you
  open this page, and can revoke access at any time."), the metric cards, the
  activity rows and, when shared, the pain flag. Empty state: the athlete must
  add the coach's address from their own app; being here does not invite anyone.

New i18n keys live under `sharing.*` and `roster.*` in both `en` and `fr`
(ADR-0011; `tests/test_i18n.py` enforces parity and no unused key). The proposed
copy, to validate with the notice wording:

| Key | EN | FR |
| --- | --- | --- |
| `sharing.title` | Share with a coach | Partager avec un coach |
| `sharing.sub` | Give a coach read-only access to selected metrics. You can revoke it at any time, and you see when they last looked. | Donne à un coach un accès en lecture seule à certaines mesures. Tu peux le révoquer à tout moment et tu vois quand il a consulté tes données pour la dernière fois. |
| `sharing.coach_email_label` | Coach's email (the address they sign in with) | E-mail du coach (l'adresse avec laquelle il se connecte) |
| `sharing.consent` | I agree to share the metrics listed here with {coach}. | J'accepte de partager les mesures listées ici avec {coach}. |
| `sharing.consent_pain` | Also share a pain flag: whether I reported pain in the last 14 days, with no detail. | Partager aussi un indicateur de douleur : si j'ai signalé une douleur ces 14 derniers jours, sans aucun détail. |
| `sharing.share_button` | Share | Partager |
| `sharing.shared_since` | Shared since {date} | Partagé depuis le {date} |
| `sharing.last_read` | Last read {date} | Dernière consultation le {date} |
| `sharing.never_read` | Never read yet | Pas encore consulté |
| `sharing.revoke` | Revoke access | Révoquer l'accès |
| `sharing.revoke_confirm` | Revoke {coach}'s access? Their access ends immediately. | Révoquer l'accès de {coach} ? Son accès prend fin immédiatement. |
| `sharing.none` | You have not shared with anyone. | Tu n'as partagé avec personne. |
| `sharing.unknown_address` | This address has never signed in here. Check the spelling. | Cette adresse ne s'est jamais connectée ici. Vérifie l'orthographe. |
| `sharing.notice_link` | What is shared, and with whom | Ce qui est partagé, et avec qui |
| `roster.title` | Roster | Athlètes |
| `roster.read_only` | Read-only — {name} shared these metrics with you. They see each time you open this page, and can revoke access at any time. | Lecture seule — {name} t'a partagé ces mesures. Il ou elle voit chaque ouverture de cette page et peut révoquer l'accès à tout moment. |
| `roster.empty` | No athlete has shared with you yet. | Aucun athlète ne t'a encore partagé ses données. |
| `roster.empty_how` | An athlete adds your address from their app. Being listed here does not invite you to the service. | C'est l'athlète qui ajoute ton adresse depuis son application. Figurer ici ne t'invite pas au service. |
| `roster.col_form` | Form | Forme |
| `roster.col_load` | Load | Charge |
| `roster.col_acwr` | Load change | Variation de charge |
| `roster.col_pain` | Pain | Douleur |
| `roster.col_last_run` | Last run | Dernière sortie |
| `roster.pain_reported` | Pain reported | Douleur signalée |
| `roster.pain_none` | None reported | Aucune |

Labels reuse the glossary vocabulary (`GLOSSARY.md`); no screen re-defines
"Form", "Load change" or "Acute:chronic ratio".

### Privacy

- **Purpose and basis.** "Sharing the metrics an athlete selects with a coach
  the athlete names" is a new purpose: explicit consent, art. 6(1)(a) and
  9(2)(a), given per coach at the moment of the grant. Withdrawing it is the
  revoke action, which is immediate and does not delete the account — the
  current notice ties withdrawal to account deletion
  (`docs/privacy/NOTICE.fr.md:30-32`, `README.md:24-25`), and that sentence must
  now say "withdrawing the sharing consent is a revoke; withdrawing the rest
  still means deleting the account".
- **Notice.** `NOTICE.fr.md` gains a section ("Si tu partages avec un coach"):
  which fields are shared (the list above), that the coach is a named person
  with an account on this service, that each read is recorded and visible to the
  athlete with its date, that revocation ends access on the next request, that
  the grant and its history stay in the athlete's data until the account is
  deleted, and that data does not leave the host. `DATA-FLOW.md` updates its
  "Visible to" column and the identity row (the coach's address as above).
  Draft French to validate — this is copy for the owner to review, not legal
  advice:

  > **Si tu partages avec un coach.** Tu peux donner à une personne nommée,
  > qui se connecte ici avec sa propre adresse, un accès en lecture seule à une
  > partie de tes données : charge, forme, variation de charge, part d'endurance
  > facile, distance hebdomadaire et date de ta dernière sortie, et, si tu
  > l'as accepté, un indicateur de douleur sans détail. Ton tracé GPS, tes
  > notes, ton poids, ta nutrition et tes ressentis restent privés. Chaque
  > consultation est enregistrée et tu vois à quelle date elle a eu lieu. Tu
  > peux révoquer l'accès à tout moment ; il prend fin immédiatement. Ta
  > révocation retire ton consentement au partage sans supprimer ton compte.
  > Le droit de regard sur ces données reste celui du responsable du service.
- **Record.** `consent_version` pins the wording the athlete accepted; the
  version constant changes whenever that wording changes.
- **Audit.** `grant_access` records, per grant and per day, the first and last
  read and the count; the athlete sees `last_access_at` on the revoke screen.
  What exactly was read is not logged beyond "the roster row" or "the athlete
  view".
- **Retention.** Grants, the consent record and the access log live as long as
  the athlete's workspace. Revoking keeps the row and its `revoked_at` for the
  athlete's record; deleting the account removes all of it with the directory.
  Deleting the coach's workspace does not remove a grant: grants follow the
  address, because access is the Access identity, not the workspace. The
  athlete sees a grant that is never read, and can revoke it.
- **DPA.** None new. No processor is added; the coach reads through the same
  tunnel and the same host. The athlete's browser and the coach's browser are
  different devices, which the notice already implies and the sharing section
  states.

## Consequences

- Easy: revoke is one UPDATE in the athlete's own database; deletion and
  export need no change; local mode is untouched; a new metric can be offered to
  coaches by adding one line to the allow-list and naming it in the notice.
- Easy: a club workspace (C) can be built later by giving the same
  `app/roster.py` projection another owner; plan assignment and billing attach
  to a grant that already exists.
- Hard: the roster is recomputed from every workspace per request and parses
  the athletes' running files read-only (`app/scan.py`), so opening a roster of
  15 athletes with a year of files costs parsing work on each open. Acceptable
  for a pilot; the fix, if it is ever needed, is a cached scan keyed by
  workspace, with no change to the projection.
- Hard: grants are address-based. A coach who stops working with an athlete keeps
  access until the athlete revokes; there is no expiry date. An expiry is a
  possible later field, not a phase-1 need.
- Hard: the privacy notice and README must change **before** the feature is
  enabled on the hosted instance, and the copy in `i18n.js` that promises
  "nobody else can read it" is now conditional.
- Accepted contradiction to fix in the same slice: `docs/privacy/DATA-FLOW.md`
  says the email exists only as a hash on the server; a grant stores the coach's
  address in the athlete's database, for the athlete's benefit.

## Rollout slices

Ordered against the mobile lots of ADR-0013; nothing changes its five tabs.

**Slice 1 — schema and modules (no UI).** `grants` and `grant_access` in
`Store._init_schema`; `app/sharing.py`; `app/roster.py`; `app/scan.py` extracted
from `main._rescan`; `tenancy.iter_workspaces` / `store_for`; config constants.
Acceptance: existing suite green; new tests `tests/test_sharing.py` cover —
isolation without a grant (a coach sees nothing of an athlete and their own
`/api/activities` is unchanged); a grant yields only the allow-listed keys
(recursive key check against a forbidden list: `points`, `route`, `location`,
`note`, `weight`, `filename`, `id` inside activities); no write reaches the
athlete's workspace from a coach request; self-grant, malformed address,
duplicate and missing `consent` are refused; revoke closes both roster routes
on the next request without restart; a deleted athlete workspace leaves nothing
and the roster empties; the account export contains the grant; `grant_access`
counts reads. `app/roster.py` is tested on synthetic activities and a `Store`
without HTTP.

**Slice 2 — athlete API and UI.** `/api/sharing/grants` (GET, POST, DELETE) with
the same-origin JSON guard; the panel in Profile; `sharing.*` keys in EN/FR.
Acceptance: the athlete sees the list with `last_access_at`, creates and
revokes with a confirmation, cannot submit without the consent box; Playwright
at 390×844 and 1440×900; keyboard and focus checks; `tests/test_i18n.py` green.
Rides the Lot 2 restyle of Profile.

**Slice 3 — coach API and roster view.** `/api/roster` and
`/api/roster/{grant_id}`; `view-roster`, `#/more/roster`, the read-only banner,
the empty state; `roster.*` keys. Acceptance: roster and athlete view render on
a phone with the tokens from Lot 1; the banner is text, not colour; revoke from
Slice 2 removes the athlete from the roster on the next open.

**Slice 4 — privacy documents and the offer.** `NOTICE.fr.md`, `README.md`
(purposes table, rights), `DATA-FLOW.md` (visible-to, identity, retention),
written consent from the pilot coach as a user of the service, and the sales
documents (`docs/SALES_PROPOSAL_B2B.md`, `docs/SALES_PROPOSAL_ONEPAGE_B2B.md`)
brought in line with what exists. Acceptance: the notice text matches the UI copy and `SHARING_CONSENT_VERSION`;
the owner has confirmed the sales tier wording below. **Nothing is served on the
hosted instance before this slice.**

**Slice 5 — out of scope, separately decided.** Plan assignment, coach notes,
coach feedback, AI summaries (needs the server-mode LLM question solved first,
ADR-0010 lines 103-108), billing and tier caps, SSO, club workspace (C), data
residency.

**Migration.** Additive: `CREATE TABLE IF NOT EXISTS` on the next open of every
existing database; no backfill, no data moved, no route changed. Rollback: remove
the two route families and the panel; the tables stay, inert and empty. No
rollback script is needed because no existing row is rewritten and no other
route reads the new tables.

## Open decisions for the owner

1. **Sales documents now.** Coach Starter sells roster, alerts **and AI
   summaries**; the LLM assistant is disabled in server mode and this ADR does
   not change that. Recommend suspending the tier table and keeping the Phases
   1–2 wording until Slice 4, then selling "roster and alerts" only.
2. **Pain flag.** Keep it opt-in per grant as designed, always on, or drop it
   from phase 1? The recommendation is the opt-in checkbox; a coach never sees
   location, severity or notes.
3. **Consent form.** `docs/privacy/README.md:24-25` says consent is collected
   in writing before the first account. Does an in-app checkbox at the moment
   of the grant satisfy that, and does the notice need a separate signature
   route? Needs the legal review below.
4. **Re-consent.** A second grant to the same coach needs the checkbox again
   (proposed). Confirm that the athlete should not be able to re-enable a
   revoked grant with one tap.
5. **Caps.** No grant cap, no athlete cap and no tier check in phase 1. Confirm
   that the ≤15 of Coach Starter is not enforced in code until billing exists.
6. **Coach read frequency.** One access-log row per grant and per day is shown
   to the athlete as "last read". Confirm that daily granularity is enough
   disclosure, or show the time too.

## Open questions that are not technical

- Is the coach a recipient of the athlete's data under the controller of the
  service, or does the coach become a controller of what they read? This ADR
  assumes recipient; the notice wording depends on the answer, and the athlete
  should be told which one it is.
- Does the sharing notice need the coach's identity spelled out further (for
  example what the coach uses the data for), and does the coach need their own
  notice line as a user who receives shared data?
- The retention of a revoked grant row: keeping it for the athlete's record is
  proposed here; a shorter retention can be chosen, but deleting it removes the
  "who had access until when" evidence from the athlete's own export.

No sources are cited for the legal statements above beyond the repository's
existing privacy files; nothing in the GDPR is asserted here that those files
do not already say.
