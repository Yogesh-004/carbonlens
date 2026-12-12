# CarbonLens Design System (as implemented — Phase 4B)

This document describes the design system **actually shipped** in the codebase
(`frontend/src/style.css` tokens + `frontend/src/components/ui.jsx` components),
not aspirations. Skills consulted: `design-taste-frontend` (design read, dials:
variance 6 / motion 5 / density 5 for a redesign-overhaul of a data product UI),
`high-end-visual-design` (layered depth, tactile buttons, fluid easing),
`redesign-existing-projects` (targeted upgrade sequence, no rewrite),
`industrial-brutalist-ui` from Phase 4 — retained **only** for data-dense
technical tables/metadata (mono labels, tabular figures), per the Phase 4B brief.
No GSAP/motion library is installed; motion is CSS transforms/opacity only
(brief §4: CSS for simple effects; no unnecessary dependencies added).

## Identity

Premium Industrial AI — "Measure. Analyze. Improve. Prove. Finance."
Warm, calm, enterprise: ivory surfaces, deep forest rail, emerald/teal data
accents, soft layered elevation. Red appears only for genuine errors/danger.

## Colour tokens (`:root` in style.css)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#f6f3ec` warm ivory (+ two faint radial washes) | App background |
| `--surface` / `--surface-soft` | `#ffffff` / `#fbfaf5` | Panels, cards |
| `--ink` | `#17352b` | Primary text |
| `--muted` / `--faint` | `#66766d` / `#8a978d` | Secondary text |
| `--line` / `--line-strong` | `#e4ddcb` / `#c9bfa4` | Borders |
| `--forest` | `#0e3b2e` | Sidebar, table headers, hero base |
| `--emerald` / `--emerald-deep` | `#177a5b` / `#0e5940` | Primary actions, data series |
| `--teal` | `#147d7a` | Secondary data accent, eyebrows |
| `--sage` | `#a8c3b2` | Dropzone/timeline accents |
| `--good`(+soft) | `#1e7a46` / `#e9f4ec` | Success |
| `--warn`(+soft) | `#a86a12` / `#faf0da` | Warnings/incomplete |
| `--danger`(+soft) | `#b0483e` / `#faeae7` | Errors/blocked only |

Charts: actuals `#177a5b`, forecast/expected `#b97a1e` (dashed), gridlines `#cfcfc6`.

## Typography

- Display/headings: system sans stack (`--display`), weight 700–800, tight
  tracking (−0.015 to −0.02em), sentence case (no forced uppercase headings).
- Body: `--sans` 14px/1.6. Numbers: tabular figures globally.
- Metadata only: `--mono` (IBM Plex Mono → ui-monospace → Consolas) for stat
  labels, badges, eyebrows, table headers, formulas, IDs — introduced by
  class, never for body copy or headings.

## Geometry, materials, depth

- Radius scale (documented lock): panels 18px, cards/records 14px, inputs/
  table-wraps 12px, buttons/badges/chips pill (999px), dots full.
- Shadows are tinted toward the forest hue, layered (`--shadow-sm/md/lg`);
  panels rest at sm, hoverable cards/stats lift to md, hero/drawer use lg.
- Double-bezel feel on hero stats and primary buttons via inset highlights:
  `inset 0 1px 0 rgba(255,255,255,.28)` + bottom shade line.

## Buttons & interaction (3D)

- **Primary** (`button`, `.btn3d-primary`, `Button3D`): emerald gradient,
  inset top highlight + bottom shade ("extrusion"), soft drop shadow.
  Hover: `translateY(-2px)` + deeper shadow. Active: `translateY(1px) scale(.99)`
  with compressed shadow (physical press). Disabled: 50% opacity, no transform.
- **Secondary** (`.secondary`, `.btn3d-secondary`): ivory gradient surface,
  stone border, gentle lift on hover.
- **Link buttons**: flat, underlined, no elevation (excluded from 3D by design).
- **Nav items**: pill-row hover slide (2px), active = translucent white pill
  with emerald inset bar; icon + label.
- **Cards/stats/action-cards**: hover lift −3px with shadow growth; data
  tables intentionally do not tilt.
- Focus: 3px emerald ring (`:focus-visible`) everywhere.

## Motion

- `pageIn` (0.35s, translateY+fade) on every page via `PageTransition`
  (keyed remount in App); `rise` (0.4s) panel entrances.
- Floating orbs in the dashboard hero (`floaty` 7–12s ease-in-out, transform only).
- `AnimatedNumber`: 400ms ease-out count-up of real API values, clamped
  non-negative for non-negative targets, cancelled on unmount.
- Coverage/finance bars animate `transform: scaleX` over 0.9s from actual values.
- All animation is transform/opacity only; `@media (prefers-reduced-motion: reduce)`
  collapses durations and iteration counts globally; `AnimatedNumber` also
  checks the media query and renders the final value immediately.

## Components (`ui.jsx`)

Existing contract (unchanged behaviour): `Panel`, `Stat`, `Badge`, `Field`,
`TextInput`, `NumberInput`, `Select`, `Empty`, `ErrorNote`, `InfoNote`,
`Loading`, `DataTable`, `fmt`, `money`.
Phase 4B additions: `Button3D`, `AnimatedNumber`, `StatusPill` (Badge alias),
`MetricCard` (Stat alias), `SectionHeader`, `ChartPanel` (Panel wrapper),
`PageTransition`. Iconography: inline 1.8px-stroke SVGs in `App.jsx` (`NavIcon`),
one family, `aria-hidden`, no icon dependency added.

## Layout & responsive

- Desktop: 264px forest sidebar (collapsible to 84px icon rail via
  `.nav-collapsed`), content max 1440px. Tablet ≤1000px: two-column grids stack.
- Mobile ≤820px: sidebar becomes a drawer (closed = `display:none` for
  deterministic rendering; open = fixed panel + scrim, animated in), hamburger
  toggle in the topbar, 44px touch targets, single-column stacking ≤600px.
- Workflow strip wraps instead of horizontal scrolling (overflow fix).

## Accessibility

Skip-link, `aria-current` nav state, labelled controls (Field clones labels),
`role="progressbar"` on the finance bar, focus-visible rings, reduced-motion
support, semantic tones never conveyed by colour alone (labels always present).
