# Stitch mobile references

Source: Google Stitch project **Coach Running Analytics App**
(ID `1978478760410045541`), exported 2026-12-20/21. The original agent ZIP (six
screens and the design-system note) is kept next to these files as
`stitch_coach_running_analytics_app.zip`.

| File | Stitch screen | Stitch node |
| --- | --- | --- |
| `today.html` | Aujourd'hui | `node_8270421339799734719` |
| `activity-detail.html` | Détail de l'activité | `node_6162154515483167839` |
| `coaching.html` | Coaching | `node_11913264032987734381` |
| `import.html` | Importer | `node_10089463509892117406` |
| `import-results.html` | Importer — Résultats | `node_6862424217276427326` |
| `more.html` | Plus | `node_10669206540724086013` |
| `design-system.md` | Stitch design-system note (colours, type scale, spacing) | — |

These are **visual references only**, not product code: the exports are Tailwind
CDN pages loading Inter and Material Symbols from Google Fonts, while the app is
vanilla CSS/JS with self-hosted Inter (OFL) and inline SVG icons (ADR-0002,
ADR-0003, ADR-0013). They are screenshotted for review, never served.

Palette (kept as the mobile tokens): background `#0b0e11`, surfaces `#14181d` /
`#1c2128`, text `#eff1f5`, muted `#a9abaf`, border `#2e3134`, accent `#fc4c02`,
primary container `#3a0a00` on `#ffb59f`; chart series salmon `#ff8b67` /
`#ffb59f` and blue `#71adff` / `#2692ff`; success `#22c55e`, error `#ef4444`.
Type: Inter, tabular numerals.

Adapted rather than copied: the live "Démarrer la séance" button (the app has no
live session player) becomes "Voir la séance"; the heart-rate column is dropped
(the activity files carry no heart rate); the share button is dropped; the Import
success and error banners become per-family upload statuses; labels go through
the EN/FR dictionary and metric names follow `GLOSSARY.md`.

## Implementation status

The mobile lots 1 and 2 shipped in `v0.2.0` (ADR-0013): tokens and shell
(5 tabs Today / Activities / Coaching / Plan / More, hash routes, dark/light),
Today, Activities and detail, Coaching (including the tab arrows), Import, the
PWA and Android `share_target`, More, Plan, Fuel, Profile / Stats / Records /
Goals / Heatmap, and the tab-arrow and table fixes from #30. The showcase
gallery zoom with numbered text highlights and FR/EN screenshots
(`site/assets/screens`, `site/assets/screens/en`) reuses the same tokens.
