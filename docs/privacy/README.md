# Privacy — working file

This directory records how the hosted deployment handles personal data. It is an
engineering record, not legal advice, and it is deliberately conservative: it
assumes the household exemption of article 2(2)(c) GDPR does **not** apply, because
the service is shared with people outside the owner's household, and applies the
obligations anyway.

Read `DATA-FLOW.md` first: it is the single source of truth for where a byte goes.

## Controller

The server owner (Mathis Certenais) is the controller for the hosted instance.
Contact: the French contact page, <https://mathiscertenais.com/fr/contact/>.

## Purposes and legal basis

| Purpose | Data | Basis |
| --- | --- | --- |
| Showing a user their own running statistics and report | activities, notes, markers | explicit consent, art. 6(1)(a) and 9(2)(a) |
| Sharing the metrics an athlete selects with a coach the athlete names | allow-listed projection only (ADR-0014), grant and daily access log | explicit consent, art. 6(1)(a) and 9(2)(a), given per coach at the moment of the grant |
| Authenticating a user | email address | explicit consent, art. 6(1)(a) |
| Keeping the service secure and working | logs, connection metadata | legitimate interest, art. 6(1)(f), limited to what is needed |

Consent is collected in writing from each user before their first account, using
`NOTICE.fr.md`. Sharing with a coach is a separate consent collected in the app at
the moment of the grant: a required checkbox and a recorded `consent_version`
(`SHARING_CONSENT_VERSION` in `app/config.py`). Withdrawing the sharing consent is
the revoke action, immediate and without deleting the account; withdrawing the
rest of the consent still means deleting the account. A new grant to a previously
revoked or removed coach requires the checkbox again: a revoked grant is never
re-enabled, a new row is created.

## Information duty (art. 13)

`NOTICE.fr.md` is the notice given to each user. It is written in French because the
users are in France; the rest of the repository stays in English. The app
serves it at `/privacy` in both modes (`app/privacy.py`, source copied into the
image), and the public showcase site carries the same notice at
`/confidentialite` (FR) and `/en/privacy` (EN). The English notice is a
translation of `NOTICE.fr.md` and awaits owner review (open item below).

## Rights (art. 15–20)

- Access and portability: `GET /report`, `GET /api/export/markdown`, and
  `GET /api/account/export`, which returns the whole workspace as a ZIP.
- Rectification: the application's own edit routes.
- Erasure: `POST /api/account/delete`, immediate and self-service. It erases the
  data, not the access: revoking the address is a tunnel-policy operation, and the
  notice says so.
- Withdrawal of a sharing consent: `DELETE /api/sharing/grants/{grant_id}` in the
  profile, immediate and self-service; the grant row, its consent version and the
  access log stay in the athlete's data until account deletion
  (`GET /api/sharing/grants` lists them with `last_access_at` and the daily read
  count). The account export ZIP contains the grants and their access log.
- A coach reads the roster through `GET /api/roster` and
  `GET /api/roster/{grant_id}`; unknown, revoked or someone else's grant answers
  `404`.
- Restriction and objection: by email to the controller.

No request has to be routed through a third party.

## Processors

| Processor | Role | Instrument |
| --- | --- | --- |
| Cloudflare | DNS, tunnel transport, Access identity, edge TLS, static Pages hosting | self-serve DPA to be downloaded and kept with this file |

Cloudflare does not receive activity files in a form it stores; it carries the
tunnel traffic. Cloudflare Pages serves the public vitrine only, which holds no
personal data and sets no cookie. The DPA still covers the connection metadata.

## Security measures

- At rest the 2014 Mac mini's internal 1 TB HDD is LUKS-encrypted (LVM on LUKS),
  passphrase at boot; the home is physical access to the machine, as the notice
  says (ADR-0012).
- No inbound port. The Cloudflare Tunnel is the only ingress; the app container is
  reachable only on a private compose network.
- Access (One-time PIN, allow-list of three addresses, 24 h session) is the gate;
  the identity header is trusted only because of the network topology (ADR-0010).
- Non-root container, read-only root filesystem, `tmpfs` for temporary files.
- Athlete-initiated sharing grants (ADR-0014): the coach only ever receives the
  allow-listed projection built field by field in `app/roster.py` — no GPS track,
  no map, no route preview, no filename, no activity id, no note, no weight, no
  nutrition, no pain location/side/severity/trend, no verdict, no check-in
  detail. Nothing is copied into the coach's workspace; the view is computed per
  request from the athlete's workspace. A coach read never calls the rescan path
  (no connector import, no auto-shoe) and writes only the mandated daily
  `grant_access` row (first read, last read, count), visible to the athlete.
  Revocation closes both roster routes on the next request without a restart.
  The pain flag is a second opt-in checkbox; the coach sees a boolean and a
  14-day count, never where it hurts.
- The public vitrine on Cloudflare Pages holds no personal data and no cookie.
- No third-party runtime dependency beyond the two declared in `requirements.txt`.

## Open items before the first outside account

- [x] Contact set to the French contact page, above and in `NOTICE.fr.md`.
- [ ] English notice (`running.mathiscertenais.com/en/privacy`, translated from
  `NOTICE.fr.md`) reviewed by the owner.
- [ ] Cloudflare DPA downloaded and stored in this directory.
- [ ] Written consent received from both invited users.
- [ ] Written consent from the pilot coach as a user of the service (ADR-0014,
  slice 4).
- [ ] Encrypted backups in place (30-day rotation) plus one dated restore test.
- [ ] Retention verified: deletion removes the directory and backups expire in 30 days.
- [ ] Container log rotation capped on the VM.
