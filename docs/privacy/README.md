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
| Cloudflare | DNS, tunnel transport, Access identity, edge TLS, static Pages hosting | self-serve DPA to be downloaded and kept with this file |

Cloudflare does not receive activity files in a form it stores; it carries the
tunnel traffic. Cloudflare Pages serves the public vitrine only, which holds no
personal data and sets no cookie. The DPA still covers the connection metadata.

## Security measures

- At rest on the staging host the VM disk is a file on the laptop's APFS volume,
  protected by FileVault; there is no LUKS passphrase inside the VM. When the Mac
  mini becomes the host its disk is LUKS-encrypted, passphrase at boot (ADR-0012).
- No inbound port. The Cloudflare Tunnel is the only ingress; the app container is
  reachable only on a private compose network.
- Access (One-time PIN, allow-list of three addresses, 24 h session) is the gate;
  the identity header is trusted only because of the network topology (ADR-0010).
- Non-root container, read-only root filesystem, `tmpfs` for temporary files.
- The public vitrine on Cloudflare Pages holds no personal data and no cookie.
- No third-party runtime dependency beyond the two declared in `requirements.txt`.

## Open items before the first outside account

- [x] Contact set to the French contact page, above and in `NOTICE.fr.md`.
- [ ] Cloudflare DPA downloaded and stored in this directory.
- [ ] Written consent received from both invited users.
- [ ] Encrypted backups in place (30-day rotation) plus one dated restore test.
- [ ] Retention verified: deletion removes the directory and backups expire in 30 days.
- [ ] Container log rotation capped on the VM.
