# Privacy — working file

This directory records how the hosted deployment handles personal data. It is an
engineering record, not legal advice, and it is deliberately conservative: it
assumes the household exemption of article 2(2)(c) GDPR does **not** apply, because
the service is shared with people outside the owner's household, and applies the
obligations anyway.

Read `DATA-FLOW.md` first: it is the single source of truth for where a byte goes.

## Controller

The server owner (Mathis Certenais) is the controller for the hosted instance.
Contact: `[to fill in before the first outside account]`.

## Purposes and legal basis

| Purpose | Data | Basis |
| --- | --- | --- |
| Showing a user their own running statistics and report | activities, notes, markers | explicit consent, art. 6(1)(a) and 9(2)(a) |
| Authenticating a user | email address | explicit consent, art. 6(1)(a) |
| Keeping the service secure and working | logs, connection metadata | legitimate interest, art. 6(1)(f), limited to what is needed |

Consent is collected in writing from each user before their first account, using
`NOTICE.fr.md`. Withdrawing consent means deleting the account.

## Information duty (art. 13)

`NOTICE.fr.md` is the notice given to each user. It is written in French because the
users are in France; the rest of the repository stays in English.

## Rights (art. 15–20)

- Access and portability: `GET /report`, `GET /api/export/markdown`, and
  `GET /api/account/export`, which returns the whole workspace as a ZIP.
- Rectification: the application's own edit routes.
- Erasure: `POST /api/account/delete`, immediate and self-service. It erases the
  data, not the access: revoking the address is a tunnel-policy operation, and the
  notice says so.
- Restriction and objection: by email to the controller.

No request has to be routed through a third party.

## Processors

| Processor | Role | Instrument |
| --- | --- | --- |
| Cloudflare | tunnel transport, Access identity, edge TLS | self-serve DPA to be downloaded and kept with this file |

Cloudflare does not receive activity files in a form it stores; it carries the
tunnel traffic. The DPA still covers the connection metadata.

## Security measures

- LUKS full-disk encryption; passphrase required at boot, so an unattended reboot
  leaves the service offline until someone unlocks it. Accepted.
- No inbound port. The tunnel is the only ingress; the app container is reachable
  only on a private compose network.
- Non-root container, read-only root filesystem, `tmpfs` for temporary files.
- Identity header trusted only because of the network topology (see ADR-0010).
- Encrypted backups, 30-day rotation, one documented restore test.
- No third-party runtime dependency beyond the two declared in `requirements.txt`.

## Open items before the first outside account

- [ ] Contact address filled in above and in `NOTICE.fr.md`.
- [ ] Cloudflare DPA downloaded and stored in this directory.
- [ ] Written consent received from both invited users.
- [ ] Restore test performed and dated.
- [ ] Retention verified: deletion removes the directory, backups rotate in 30 days.
