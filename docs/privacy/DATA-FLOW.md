# Where the data goes

Server mode only. The local mode has no network path except map tiles and the
opt-in coach, and is described in ADR-0005.

## Path of one activity

```
  phone browser
      │  HTTPS (TLS 1.3)
      ▼
  Cloudflare edge ──── Access: email one-time code, 24 h session
      │                (identity, connection metadata)
      │  Cloudflare Tunnel (outbound QUIC from the server, no inbound port)
      ▼
  cloudflared container
      │  private compose network, plain HTTP, no published port
      ▼
  app container (non-root, read-only rootfs, /tmp in tmpfs)
      │
      ▼
  LUKS-encrypted disk ── data/users/<sha256(email)>/coach.db
                          data/users/<sha256(email)>/data/{running,workout,nutrition}
```

The email address is the only identity. It is hashed before it becomes a path, so
no file, directory, log line or backup name contains it.

## Categories

| Category | Examples | Stored in | Visible to |
| --- | --- | --- | --- |
| Identity | email address | Cloudflare Access, and only as a hash on the server | Cloudflare, server owner |
| Activities | GPS track, timestamps, distance, elevation, heart rate and cadence when present | `coach.db`, `data/running/` | the account owner, server owner |
| Notes and check-ins | free-text note, RPE, pain location/side/timing | `coach.db` | the account owner, server owner |
| Markers | weight, shoes, goals, plans, sessions, supplements | `coach.db` | the account owner, server owner |
| Nutrition and workouts | CSV/JSON imports from the phone | `data/nutrition/`, `data/workout/` | the account owner, server owner |

Pain and injury entries make part of this dataset health data under article 9 of
the GDPR. The project therefore treats **all** of it as sensitive, including the
GPS tracks.

## What leaves the server

| Destination | What it receives | When |
| --- | --- | --- |
| Cloudflare | TLS traffic, identity, connection metadata | every request |
| OpenStreetMap tile servers | the visitor's IP, the viewed area and zoom | when a map is displayed |
| Nothing else | — | the LLM coach and the wger pull are disabled in server mode |

No analytics, no crash reporting, no licence check, no backup to a third-party
service.

## Logs

uvicorn logs the peer address, which is the `cloudflared` container, not the
visitor. The real client address stays at Cloudflare. Application logs record the
first eight hex characters of the workspace id, never an email address or a file
name. `journald` is capped so logs rotate.

## Retention

| Data | Retention |
| --- | --- |
| Account and workspace | until the owner deletes the account; deletion is immediate |
| Encrypted backups | 30 days, rolling |
| Access session | 24 hours |
| Logs | 7 days, capped size |

Deleting an account removes the workspace directory. The only remaining copy is in
backups, until they rotate out — this is stated to the users.

## Rights

Access, rectification, erasure and portability are served by the application
itself: the report export gives a readable copy, the workspace directory is the
complete dataset, and account deletion is self-service. A request by email is also
honoured by the server owner.
