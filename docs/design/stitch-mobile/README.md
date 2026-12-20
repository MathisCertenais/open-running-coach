# Stitch mobile references

Source: Google Stitch project **Coach Running Analytics App**
(ID `1978478760410045541`), exported 2026-12-20. The original agent ZIP is kept
next to these files as `stitch_coach_running_analytics_app.zip`.

| File | Stitch screen | Stitch node |
| --- | --- | --- |
| `today.html` | Aujourd'hui | `node_8270421339799734719` |
| `activity-detail.html` | Détail de l'activité | `node_6162154515483167839` |
| `coaching.html` | Coaching | `node_11913264032987734381` |

These are **visual references only**, not product code: the exports are Tailwind
CDN pages loading Inter and Material Symbols from Google Fonts, while the app is
vanilla CSS/JS with self-hosted assets (ADR-0002, ADR-0003) and a bilingual EN/FR
dictionary (ADR-0011). They are screenshotted for review, never served.

Palette read from the exports (kept as the mobile tokens): background `#0b0e11`,
surfaces `#14181d` / `#1c2128`, text `#eff1f5`, muted `#a9abaf`, border
`#2e3134`, accent `#fc4c02`; chart series salmon `#ff8b67` / `#ffb59f` and blue
`#71adff`. Type: Inter.

Not carried over into the app, because the features do not exist: the live
"start session" button, the average heart-rate column (the activity files carry
no heart rate), and the share button. Labels go through the EN/FR dictionary
and metric names follow `GLOSSARY.md`.
