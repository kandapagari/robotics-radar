---
name: radar-ux
description: Apply Robotics Radar's unified UX, visual craft, accessibility, and AI-trust design system (combining ui-ux-pro-max tokens and awesome-ux-skills craft, ai-trust-builders, ai-governors, and accessibility). Use when designing, modifying, or reviewing any UI view, CSS token, modal, table, or interaction in the Robotics Radar web dashboard.
---

# Robotics Radar UX & Visual Craft Skill

This project's design system lives in `design-system/robotics-radar/MASTER.md` and `design-system/robotics-radar/tokens.css` (generated via `ui-ux-pro-max` with `--density 8 --motion 2`).

## Core Design Contract

### 1. App Shell & Typography (`ui-ux-pro-max`)
- **Layout**: Dense internal research workbench — persistent left sidebar navigation (`240px`, collapsible on mobile) + sticky top context bar + scannable content area + native `<dialog>` detail drawer.
- **Fonts**: `JetBrains Mono` for headings, IDs, scores, and tabular metrics; `IBM Plex Sans` for body copy.
- **Tabular Metrics**: Every score, spread, count, percentage, and date uses `font-variant-numeric: tabular-nums`.
- **Measure**: Abstracts and prose blocks cap at `max-width: 72ch`.
- **Icons**: Inline SVG icons only (`aria-hidden="true"` when decorative); never use emoji as UI icons.

### 2. Visual Craft (`craft` 12 rules)
- **No gradients** (flat, deliberate semantic colors only).
- **No neon glow** (`box-shadow` is reserved strictly for floating `<dialog>` elevation).
- **No `transition: all`** — animate only named properties (`background-color`, `border-color`, `color`, `transform`, `opacity`) at `140–200ms`.
- **No pure `#000` or `#fff`** — use the calibrated slate dark ramp (`#0F172A` canvas, `#1B2336` card, `#242F47` elevated, `#F1F5F9` primary text, `#94A3B8` secondary text, `#334155` hairline borders).
- **Stacking contexts**: Apply `isolation: isolate` on shell/cards and use only `--z-sticky` and `--z-modal`.
- **Motion**: Respect `@media (prefers-reduced-motion: reduce)` completely.

### 3. AI Trust & Human-in-the-Loop Governors (`ai-trust-builders`, `ai-governors`)
- **Disclosure**: Visually distinguish `Deterministic (No LLM)` metrics/matches from `AI-Evaluated` juror/council outputs.
- **Provenance Footprints**: Always show model family, SHA-256 content hash, and verbatim quote/citation verification rate.
- **Inline Citation Verification**: Highlight verified verbatim quotes directly inside the raw stored abstract in the detail `<dialog>`.
- **Contextual Caveats**: Place concise caveats at decision points (Disagreement Arena, LLM Council, Resource Strategy), never buried in a footer.
- **Wayfinders**: Empty states include concrete, one-click copyable CLI commands.

### 4. Accessibility (`accessibility`, WCAG 2.1 AA)
- Minimum `4.5:1` text contrast across all surfaces and badges.
- Native `<dialog>` (`showModal()`) with focus trap, `Escape` close, and focus return to opener.
- Visible `<label>` elements on all search, filter, and form inputs (never placeholder-only).
- Explicit `2px` `:focus-visible` outlines on every interactive element, plus keyboard shortcuts (`/` search, `1–6` views).

## Pre-Delivery Verification
Run `uv run pytest -v` and verify `GET /`, `/static/styles.css`, `/static/app.js`, and all `/api/*` routes return `200 OK` with zero console errors.
