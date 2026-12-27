# Multi-user deployment: one workspace per identity

The app stays a single-user, file-owned application. A hosted deployment is added
as a second mode: several invited people reach one instance through a tunnel, and
each one sees a workspace of their own. Authentication is delegated to the tunnel
identity provider; the app only maps a verified email to a directory.

This supersedes ADR-0005 ("any future feature that requires an account or a server
needs an ADR superseding this one") for the hosted mode. ADR-0005 still governs
the local mode, and remains the reason there is no telemetry, no crash reporting
and no licence check in either mode.

## Context

Three people (the owner and two invited users) upload GPS activities from their
phones and read their own statistics. The data includes pain and injury check-ins,
which makes it health data under article 9 of the GDPR, not merely location data.
The host is a single machine with no inbound port and no public IP — a staging VM
on the owner's laptop first, a Mac mini next (ADR-0012) — running one container
for three accounts.

The existing code assumes exactly one dataset: a module-level `Store(DB_PATH)`, a
module-level activity cache, one watcher thread over `data/`, and path constants
computed at import time. Any multi-tenant design therefore has to introduce a seam
for "whose data is this request about", or rewrite every query.

## Decision

### Two modes, one codebase

`COACH_MODE` is `local` (default) or `server`.

- `local` keeps today's behaviour exactly: bind `127.0.0.1`, one workspace at the
  repository root, no identity, no authentication.
- `server` binds `0.0.0.0` inside the container, requires an identity on every
  request, and resolves a workspace from it.

Nothing in the domain logic (activity, analysis, coaching, report) knows about
modes. The seam sits at the boundary where paths and stores are obtained.

### Identity is an opaque email, supplied by the tunnel

In `server` mode the app reads the email from a single configurable header,
`Cf-Access-Authenticated-User-Email`, after Cloudflare Access has authenticated the
visitor with an email one-time code. There is no password, no session, no reset
flow, no email verification: the identity provider owns all of that.

The domain code never mentions Cloudflare. Only `app/tenancy.py` reads the header,
and only through one constant (`IDENTITY_HEADER`). Swapping the provider later is a
change to that module, not to the data model.

Trusting the header is safe only because of the network topology: the app container
publishes no port, its only peer is `cloudflared` on a private compose network, and
the tunnel is the sole ingress. If that invariant is broken, authentication is
broken. This is an accepted risk, recorded here so it is not rediscovered later.

### One workspace per identity, addressed by a hash

An identity is normalised (trimmed, lower-cased) and hashed:

```
workspace_id = sha256(normalised_email).hexdigest()
root         = DATA_USERS_DIR / workspace_id
```

The directory holds `coach.db` and `data/{running,workout,nutrition}`, the same
layout the local mode uses at the repository root. The raw email never appears in a
path, a log line, a backup filename or an error message: only the first 8 hex
characters are logged, and only to correlate a request with a directory.

A hash of an email is pseudonymisation, not anonymisation. Someone who already
knows an address can confirm that it has an account. This is honest and sufficient
here; it is stated in `docs/privacy/`.

Workspaces are created lazily on the first authenticated request. There is no
registry file, no invitation table and no email column: the allow-list lives in the
tunnel policy, which is the only place that can admit someone.

### Resolution is per request, not per process

A middleware resolves the identity and stores the workspace in a `ContextVar` for
the duration of the request. Helper accessors (`workspace()`, `store()`,
`running_dir()`, …) read that variable.

- SQLite stores are cached per workspace and guarded by a per-store lock.
- The parsed-activity cache is keyed by workspace.
- The background watcher runs in `local` mode only. In `server` mode a workspace is
  scanned on first access and after an upload, which is enough for three people and
  avoids re-reading every user's folder every ten seconds.

This keeps the ~40 existing routes unchanged: they call `store.…` and helpers as
before, and get the right dataset because the context says so.

### The container is the boundary

- Base image `python:3.12-slim`, multi-arch: built for the host (arm64 in the
  staging VM, amd64 on the Mac mini), run as a non-root user.
- No `ports:` published. `cloudflared` joins the same compose network.
- Named volumes for the users directory. The root filesystem is read-only, with
  `tmpfs` for `/tmp` because GPX import writes temporary files.
- `restart: unless-stopped`.

### Archive uploads: security is all-or-nothing, member mistakes are skipped

A running ZIP is validated as a whole before anything reaches the workspace:
unsafe member paths, duplicate activity names, the entry-count caps (activity
files separately from the higher total-entry cap), the expanded-size cap and an
unreadable archive reject it without writing a file. Within that boundary a
single activity member that fails to parse, has no usable GPS points, is a FIT
file not supported yet, or is a gzip member that cannot be decompressed is
skipped and counted in the upload result (imported, duplicates, skipped reasons
and up to five unreadable names). Gzip GPX/TCX members are decompressed in
chunks and count against the same expanded-size cap as plain members; stored
files use the unzipped `.gpx`/`.tcx` name.

### Disabled in server mode

The model registry, the wger pull and every route that writes `.env` are disabled
when `COACH_MODE=server`. They require per-user secrets, outbound calls to third
parties and a consent story that this deployment does not have. They stay
available in local mode.

The LLM coach is the exception, amended by ADR-0015: it may be offered from one
admin-configured local model to the addresses listed in `COACH_LLM_EMAILS`, with
a deterministic red-flag guard before the model is called.

### Deletion is a filesystem operation

"Delete my account" removes the workspace directory. There is no soft delete, no
tombstone and no archive. Backups are purged on a 30-day rotation, which is the
only place deleted data can still exist, and this is stated in the privacy notice.

## Consequences

- No password is ever stored, hashed or reset by this application.
- Cloudflare is a processor for the identity and the transport. It does not receive
  the activity files: the tunnel carries them, Cloudflare's DPA covers that.
- Map tiles remain the only third-party request made by the user's browser.
- The tunnel provider's free tier caps the number of identities. That ceiling is a
  property of the provider, not of the data model; when it is reached, the identity
  module is replaced and workspaces are untouched.
- The local mode must keep working, and the test suite must prove it: a deployment
  feature that breaks the daily-use app is a regression.
- Tests must prove isolation (two identities, two datasets, no leakage), identity
  enforcement (no header, no access in server mode) and the zip import path.
