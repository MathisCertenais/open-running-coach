---
name: "Coach Running"
description: "Dark-first sports-science running analytics mobile design system with high-contrast tabular data and a single bright orange accent."
---

## Overview

**Coach Running** is a precision running analytics and coaching mobile app for iOS (390×844), combining the physiological depth of Garmin Connect with the crisp, kinetic clarity of Strava. The interface is built around dark charcoal surfaces, high-contrast tabular numerals, generous breathing room, and a single bright orange accent reserved strictly for active data, key chart series, and primary actions.

## Colors

The palette anchors on deep charcoal grounds (`#0b0e11`) and elevated card surfaces (`#14181d`) to eliminate glare and let physiological data stand out. `#fc4c02` is the sole brand accent, paired with dark `#0b0e11` text on solid orange buttons for crisp legibility. Cool slate-blue (`#71adff`) appears only where charts or intensity bars must distinguish aerobic/easy work from threshold/anaerobic effort.

```yaml
colors:
  surface: "#0b0e11"
  on-surface: "#eff1f5"
  surface-card: "#14181d"
  on-surface-card: "#eff1f5"
  surface-elevated: "#1c2128"
  on-surface-elevated: "#eff1f5"
  on-surface-muted: "#a9abaf"
  primary: "#fc4c02"
  on-primary: "#0b0e11"
  primary-soft: "#ff8b67"
  primary-container: "#3a0a00"
  on-primary-container: "#ffb59f"
  outline: "#2e3134"
  outline-strong: "#44474b"
  data-cool: "#71adff"
  data-cool-deep: "#2692ff"
  data-warm: "#ffb59f"
  success: "#22c55e"
  success-container: "#052e16"
  on-success-container: "#86efac"
  error: "#ef4444"
  error-container: "#450a0a"
  on-error-container: "#fca5a5"
```

## Typography

**Inter** serves as the closest Google Fonts equivalent to iOS system sans-serif (SF Pro), delivering neutral geometric clarity and full `tabular-nums` alignment for paces, heart rates, and training load metrics. **Source Code Pro** is available for monospace telemetry codes when needed.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 40px
    fontWeight: 700
    lineHeight: 44px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Inter"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.5px
  metric-xl:
    fontFamily: "Inter"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.5px
  metric-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 28px
    letterSpacing: -0.3px
  metric-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: -0.2px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.25px
  title-lg:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.15px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Mobile-first single-column fluid layout tailored for iPhone 15 Pro (`390×844`). Generous 16px horizontal page margins, 16px vertical card gaps, and 16px–20px internal card padding keep dense sports-science metrics scannable without visual clutter. Fixed bottom tab bar (`Aujourd'hui`, `Activités`, `Coaching`, `Plan`, `Plus`) anchors primary navigation.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 24px
  section: 28px
  page-margin: 16px
```

## Elevation & Depth

Depth is communicated strictly through **tonal surface stepping** (`#0b0e11` ground → `#14181d` cards → `#1c2128` interactive pills and segments) paired with subtle 1px `#2e3134` hairline outlines. No drop shadows or backdrop blurs are used on cards.

## Shapes

Cards use a consistent `16px` (`rounded-lg`) corner radius. Segmented controls, inner thumbnails, and action buttons use `12px` (`rounded-md`) or full pill radii (`rounded-full`) for status chips and circular gauges.

```yaml
rounded:
  sm: 8px
  DEFAULT: 12px
  md: 12px
  lg: 16px
  xl: 24px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp and immediate (`100ms` for button/tab taps, `200ms` for panel switches), animating only `transform`, `opacity`, and color. No decorative loops or bouncing animations.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone:** Concise, analytical, encouraging sports-science French. No hype or filler copy.
- **Numbers:** Always use `tabular-nums`, French decimal commas or clean dots as appropriate, space before `%` (`76 %`, `76.3 %`), and `/km` pace formatting (`5:08 /km`).
- **Buttons:** Clear action verbs (`Démarrer`, `Voir la séance`, `Ajouter`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
- **Typography** → `@components/typography.html` — `typography-display`, `typography-body`, `typography-label`
