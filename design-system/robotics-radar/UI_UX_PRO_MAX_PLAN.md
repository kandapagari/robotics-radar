# Robotics Radar — `ui-ux-pro-max` Design System & Redesign Blueprint

> **Generated via:** `~/.cursor/skills/ui-ux-pro-max/scripts/search.py` (`--design-system` + `--domain style|typography|color|chart|ux`)  
> **Target Project:** `robotics-radar` (`web/index.html`, `web/styles.css`, `web/app.js`)  
> **Scope:** Executive AI + Robotics Research Intelligence & Multi-Model LLM Council Workbench  
> **Contract:** Preserve **100%** of existing views, DOM IDs, API routes, filters, Disagreement Arena, 3-Stage LLM Council, Cross-Domain Bridges, Trends & Recall Audit, Resource Strategy, and the clickable Command Runner / Live Job Monitor.

---

## 1. Current Dashboard Audit (What Feels Plain, Dense, or Generic Today)

Auditing `web/index.html`, `web/styles.css`, and `web/app.js` against `ui-ux-pro-max` surfaced seven specific issues that make the current dashboard read like a generic developer log console instead of a precision research-intelligence workbench:

1. **Generic "Slate + Matrix Green" Developer IDE Palette (No Theme Choice)**
   - The earlier `MASTER.md` was generated under `Category: Developer Tool / IDE` (`#0F172A` + `#22C55E` green CTA). While readable, it lacks executive research authority and offers **no Light/Dark mode toggle**, despite `Data-Dense Dashboard` supporting both modes (`Light supported | Dark supported`). Long-form abstract reading, council syntheses, and strategic briefs benefit enormously from a crisp daylight paper mode alongside a refined deep obsidian dark mode.
2. **Vertical Chrome Fatigue Before the First Paper (~340px Stack)**
   - `Daily Radar` currently stacks 5 horizontal strips before the first artifact card: sticky `.topbar` → 7-card `.stats-strip` → optional `.jobs-drawer` → `.action-strip` → 6-column `.filter-bar` → `.list-meta-bar`.
3. **Primary CTA Inflation & Duplicate Actions (`primary-action` Violation)**
   - Both `#topbar-ingest-match-btn` ("Ingest & Match") and `.action-strip [data-run-action="ingest_and_match"]` ("Ingest & Match") render as bright `.btn-primary` pills simultaneously on screen, violating `ui-ux-pro-max` §4 (`primary-action`: one primary CTA per visual context; subordinate secondary actions).
4. **Monospace Overuse on Prose Headings & Cramped Body Readability**
   - `JetBrains Mono` is currently applied to `.brand-title`, `.page-title`, and `.panel-head h2`, making executive titles feel terminal-bound, while `.muted` sits at `12px` across abstracts/briefs and inline styles in `web/app.js` hardcode hex values like `#FCD34D` (breaking token-driven theming and light-mode contrast).
5. **Monotonous Flat Card Wall & Badge Soup**
   - Every `.card`, `.panel`, and `.arena-card` uses the exact same `#1B2336` fill and `1px solid #2A3650` border with zero semantic left-rail priority indicator, zero bento proportion rhythm, and 5–7 badges jammed inline beside the paper title inside `.card-top`.
6. **Under-Visualized Analytics (`--domain chart` Gaps)**
   - **Trends**: Monochrome 8px flat bars with no Track A vs Track B stacked split, no numeric axis/legend, and no hover/keyboard tooltips.
   - **Disagreement Arena**: 4 grey text `.score-pill` boxes instead of a scannable **multi-juror spread / dumbbell range bar** (0–10 axis with distinct shapes + hues per model family so divergence jumps out in <1 second).
   - **LLM Council**: Plain HTML tables without `.overflow-x-auto` mobile wrapper, Borda visual bars, or a 3-stage connected stepper indicator.
   - **KPI Strip**: 7 equal-weight rectangles with no proportional micro-bars or clickable drill-down filters.
7. **Missing Progressive Loading & Accessibility Polish**
   - No skeleton loaders (`progressive-loading` / `content-jumping`), no `overflow-x: auto` wrapper around `.council-table`, mobile form inputs below `16px` / `44px` tap target, and bare inline styles in `web/app.js`.

---

## 2. Exact `ui-ux-pro-max` Generated Design System

### 2.1 Verbatim Generator Output (`--design-system`)

Command run:
```bash
python3 scripts/search.py "AI research intelligence analytics dashboard" \
  --design-system --density 8 --motion 4 -p "Robotics Radar" -f markdown
```
And dark executive companion run:
```bash
python3 scripts/search.py "financial executive analytics dark dashboard" \
  --design-system --density 8 --motion 3 --variance 6 -p "Robotics Radar" -f markdown
```

- **Page Pattern:** `App Shell (Sidebar + Filterable Data Table + Detail Panel)`
  - **Conversion Focus:** Internal application workflow — optimize for scan speed, keyboard navigation, and data density rather than marketing conversion.
  - **CTA Placement:** Toolbar action buttons (no marketing hero or trial CTA).
  - **Color Strategy:** High-contrast neutral surfaces, crisp 1px borders, semantic status badges.
  - **Section Order:** Sidebar / Top Navigation > Filter & Search Bar > KPI / Status Strip > Primary Data Table > Detail Panel.
- **Primary Style:** `Data-Dense Dashboard` (`data-dense-dashboard`) blended with `Dark Mode (OLED)` (`dark-mode-oled`) + `Bento Box Grid` (`bento-box-grid`) modular card hierarchy for KPI / Council / Strategy grids.
  - **Mode Support:** Light supported | Dark supported (`default: dark` executive obsidian, `optional toggle: light` research paper).
  - **Performance:** `cost:low | drivers:none` (zero backdrop-blur bloat on dense scrolling lists).
  - **Accessibility:** `risk:low | requires: contrast-text-4.5, keyboard, visible-focus, reduced-motion`.
- **Supplementary Domain Searches Verified:**
  - `--domain style`: `Data-Dense Dashboard`, `Bento Box Grid`, `Swiss Modernism 2.0`, `Dark Mode (OLED)`.
  - `--domain typography`: `Dashboard Data` (`Fira Code` + `Fira Sans`), `Web3/Precision Triple Stack` (`Space Grotesk` + `Inter` + `JetBrains Mono`), `Developer Mono` (`JetBrains Mono` + `IBM Plex Sans`).
  - `--domain color`: `Analytics Dashboard` (`#1E40AF` / `#3B82F6` / `#D97706` / `#F8FAFC`), `Research Lab` (`#1E3A5F` / `#2563EB` / `#A16207`), `Financial Dark` (`#020617` / `#0E1223` / `#1A1E2F` / `#334155`).
  - `--domain chart`: Horizontal/Grouped Bar (`Compare Categories`), Dumbbell/Box Spread (`Distribution / Statistical`), Multi-Variable Comparison, Stacked/Line Trend (`Trend Over Time`).
  - `--domain ux`: `Modal Dialog Focus`, `Focus Not Obscured (Minimum)`, `Contextual Live Badge Updates`, `Compact Label Overflow`, `Chip Collection Reflow`, `Table Handling`, `Heading Line Balance`, `Loading Indicators`, `Content Jumping`, `Color Contrast`.

---

### 2.2 Dual-Mode Semantic Color Palette (Tokenized, WCAG AA ≥ 4.5:1)

Synthesized directly from `ui-ux-pro-max`'s `Analytics Dashboard` (`#1E40AF` cobalt + `#D97706` amber), `Research Lab` (`#1E3A5F`), and `Financial Dashboard Dark` (`#020617` obsidian + `#0E1223` surface) — replacing the generic neon-green IDE look with an authoritative **Executive Research Intelligence** palette:

| Semantic Role | Dark Mode (Default — Obsidian Executive) | Light Mode (`data-theme="light"` — Research Paper) | CSS Variable | Usage |
|---|---|---|---|---|
| **Canvas Background** | `#060A14` | `#F8FAFC` | `--bg-canvas` | App background, deep recessed panes |
| **Sidebar / Rail Surface** | `#0B1120` | `#F1F5F9` | `--bg-sidebar` | Left nav rail, KPI header band, job drawer |
| **Card / Panel Surface** | `#111827` | `#FFFFFF` | `--bg-surface` | Primary cards, panels, council containers |
| **Elevated / Hover Surface** | `#1A2337` | `#F8FAFC` | `--bg-raised` | Active nav, hovered cards, table header |
| **Input / Code Well** | `#090E1A` | `#FFFFFF` | `--bg-input` | Search inputs, selects, YAML editor, logs |
| **Primary Text** | `#F1F5F9` | `#0F172A` | `--text-primary` | Titles, KPI values, primary copy (≥ 14:1) |
| **Secondary Text** | `#CBD5E1` | `#334155` | `--text-secondary` | Abstracts, summaries, claim quotes (≥ 8:1) |
| **Muted Text** | `#94A3B8` | `#475569` | `--text-muted` | Labels, metadata, timestamps (≥ 5.2:1) |
| **Hairline Border** | `#1E293B` | `#E2E8F0` | `--border-subtle` | 1px card/table/panel structure |
| **Strong / Interactive Border** | `#334155` | `#CBD5E1` | `--border-strong` | Inputs, buttons, hovered cards |
| **Primary Action (Cobalt)** | `#3B82F6` (hover `#2563EB`) | `#1E40AF` (hover `#1D4ED8`) | `--accent-primary` | Single primary CTA per view, active tab rail |
| **On Primary** | `#F8FAFC` | `#FFFFFF` | `--accent-on-primary` | Primary CTA text (≥ 4.6:1 dark, ≥ 8.5:1 light) |
| **Signal / Disagreement (Amber)** | `#F59E0B` (text `#FCD34D`) | `#D97706` (text `#92400E`) | `--accent-warn` | High spread, self-bias warning, caveats |
| **Cross-Domain Bridge (Teal)** | `#2DD4BF` (text `#5EEAD4`) | `#0D9488` (text `#115E59`) | `--accent-bridge` | Track B bridges, structural primitive chips |
| **Verified / Deterministic OK** | `#22C55E` (text `#86EFAC`) | `#15803D` (text `#166534`) | `--accent-ok` | 100% quote verified, job completed, active juror |
| **AI / Multi-Model Family** | `#A78BFA` (text `#C4B5FD`) | `#7C3AED` (text `#5B21B6`) | `--accent-ai` | AI Jury / Council attribution pills |
| **Destructive / Unverified** | `#F87171` (text `#FCA5A5`) | `#DC2626` (text `#991B1B`) | `--accent-danger` | Unverified quote flag, job failure, Stop button |
| **Focus Ring** | `#60A5FA` | `#1E40AF` | `--ring-focus` | 2px outline + 2px offset (≥ 3:1 state contrast) |

**Model-Family Colorblind-Safe Categorical Set (Paired with Geometric Shapes — Never Color Alone):**
- **Family A (e.g., Anthropic / Claude):** `#38BDF8` (Sky) + ● Circle marker
- **Family B (e.g., OpenAI / GPT):** `#F59E0B` (Amber) + ◆ Diamond marker
- **Family C (e.g., Google / Gemini):** `#A78BFA` (Violet) + ▲ Triangle marker
- **Family D (Fallback / 4th juror):** `#2DD4BF` (Teal) + ■ Square marker

---

### 2.3 Google Fonts Typography Pairing & Modular Scale

From `ui-ux-pro-max` `--domain typography` (`Web3/Precision Triple Stack` + `Dashboard Data` — combining geometric display clarity with crisp long-form reading and strict tabular monospace figures):

- **Display / Headings (`--font-heading`):** `Space Grotesk` (weights `500, 600, 700`) — geometric, architectural precision for brand mark, page headings, paper titles, panel headers, and KPI numerals.
- **UI & Long-Form Prose (`--font-body`):** `Inter` (weights `400, 500, 600, 700`) — superior legibility for scientific abstracts, quote-anchored claims, peer critiques, and strategic briefs. *(Alternative exact `--design-system` match: `Fira Sans` + `Fira Code`.)*
- **Tabular Data / IDs / Provenance / CLI (`--font-mono`):** `JetBrains Mono` (weights `400, 500, 600`) — strictly scoped to scores, spreads, Borda points, SHA-256 hashes, timestamps, primitive chips, YAML editor, and live command logs.

**Google Fonts `<link>` (replaces existing IBM Plex link in `web/index.html`):**
```html
<link
  href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap"
  rel="stylesheet"
/>
```

**Type Scale & Discipline (`ui-ux-pro-max` §6):**
| Role | Font | Size | Weight | Line-Height | Tracking / Rules |
|---|---|---|---|---|---|
| Page H1 (`#view-heading`) | `Space Grotesk` | `20px` (1.25rem) | `700` | `1.2` | `-0.025em`, `text-wrap: balance` |
| Panel H2 / Dialog Title | `Space Grotesk` | `15px–16px` | `600` | `1.3` | `-0.015em` |
| Artifact Card Title | `Space Grotesk` | `15.5px` | `600` | `1.35` | `-0.01em`, `text-wrap: balance` |
| KPI Hero Figure | `Space Grotesk` + `tabular-nums` | `24px` | `700` | `1.1` | `-0.03em` |
| Body / Abstract / Brief | `Inter` | `14px` (mobile inputs `16px`) | `400` | `1.6` | `max-width: 72ch` |
| Compact Meta / Table Cell | `Inter` | `13px` | `400/500` | `1.45` | `overflow-wrap: anywhere` |
| Eyebrow / Section Label | `JetBrains Mono` | `11px` | `600` | `1.2` | `uppercase`, `+0.07em` |
| Score Pill / Chip / Hash | `JetBrains Mono` | `11px–12px` | `500/600` | `1.2` | `font-variant-numeric: tabular-nums` |

---

### 2.4 Spacing, Radius, Elevation & Z-Index Tokens (`Density = 8/10`)

Retains `ui-ux-pro-max`'s Density-8 compact dashboard scale (4px grid) while introducing crisp elevation layering so surfaces separate clearly without blur-heavy or neon clutter:

```css
/* Density-8 Spacing Scale (from ui-ux-pro-max --density 8) */
--space-xs: 2px;
--space-sm: 4px;
--space-md: 8px;
--space-lg: 12px;
--space-xl: 16px;
--space-2xl: 24px;
--space-3xl: 32px;

/* Consistent Radius Scale */
--radius-sm: 6px;   /* inputs, chips, compact buttons */
--radius-md: 8px;   /* nav items, sub-boxes, job cards */
--radius-lg: 12px;  /* primary cards, panels, filter container */
--radius-xl: 14px;  /* floating <dialog> modal */
--radius-pill: 999px;

/* Elevation Shadows (subtle & disciplined — crisp in light, restrained in dark) */
--shadow-sm: 0 1px 2px rgba(2, 6, 23, 0.18);
--shadow-md: 0 4px 12px rgba(2, 6, 23, 0.24);
--shadow-dialog: 0 24px 64px rgba(2, 6, 23, 0.68);
/* Light mode overrides: rgba(15, 23, 42, 0.06 / 0.10 / 0.24) */

/* Documented Z-Index Layers */
--z-sticky: 10;
--z-sidebar: 20;
--z-drawer: 25;
--z-modal: 40;
```

---

### 2.5 Motion Rules (`Motion = 3–4/10`, No `transition: all`, Reduced-Motion Safe)

- **Named Property Transitions Only:** Never use `transition: all`. Animate only `background-color`, `border-color`, `color`, `opacity`, `transform`.
- **Context-Aware Duration Tokens:**
  - `--dur-fast: 120ms` (`ease-out`) — hover highlights, button press, chip toggle.
  - `--dur-med: 180ms` (`cubic-bezier(0.2, 0.8, 0.2, 1)`) — view fade-in, tab switch, job drawer reveal, dialog open.
  - `--dur-exit: 110ms` (`ease-in`) — exit faster than enter (~60–70% of enter duration per `ui-ux-pro-max` §7).
- **No Layout-Shifting Hovers:** Never scale cards on hover in dense lists; use crisp border-color shift + subtle elevation shadow + left accent rail brightening.
- **No `back.out` Overshoot on Dense Data Tables/Lists:** Per `ui-ux-pro-max` Motion note: *"Don't use `back.out` on dense data tables; the overshoot reads as sloppy on informational UI."*
- **Live Running Job Pulse:** Single subtle `1.8s` opacity pulse on the active-job status dot (`.status-dot-live`), fully disabled under `@media (prefers-reduced-motion: reduce)`.
- **Cancellable View/Tab Transitions:** Switching views or stage tabs updates DOM state immediately; never wait on `animationend`.

---

### 2.6 Chart & Data-Visualization Guidelines (`--domain chart`)

1. **Trends — Stacked Horizontal Bars + Direct Labels + Accessible Table Toggle:**
   - Replace monochrome single bars in `#trend-bottlenecks` and `#trend-volume` with **2-segment stacked bars** (`Track A Direct` in Cobalt `#3B82F6` + `Track B Cross-Domain` in Teal `#2DD4BF` with subtle diagonal hatching pattern on Track B for colorblind parity).
   - Add an inline **visible legend** at the top of each Trends panel, direct numeric totals on the right (`tabular-nums`), and `aria-label` summaries for screen readers.
2. **Disagreement Arena — Multi-Juror Spread Dumbbell Plot (SVG / CSS, Zero External Deps):**
   - Above each card's `.verdict-grid`, render a compact **4-row Juror Divergence Matrix** (one row per dimension: `Robotics`, `Transfer`, `Novelty`, `Actionability`, scale `0 → 10`):
     - Horizontal track from `0` to `10` with subtle gridlines at `2.5, 5.0, 7.5`.
     - Highlighted range bar spanning `[min_score, max_score]` (Amber `#F59E0B` when spread ≥ 3, Cobalt `#3B82F6` when tight consensus).
     - Distinct geometric markers per model family (`●`, `◆`, `▲`) positioned at each juror's exact score, with keyboard-focusable `<button>`/`tabindex="0"` tooltips showing `Juror: score/10`.
3. **LLM Council — Borda Score Bars & Self-Bias Meter + 3-Stage Stepper:**
   - Inside `#council-leaderboard`, add inline proportional micro-bars for `Avg Peer Rank` and a clear semantic indicator chip when `Self-Rank-#1 Bias ≥ 50%` (Amber warning icon + text, never color alone).
   - Style `.stage-tabs` as a **numbered 3-Stage Segmented Protocol Bar** (`01 Blind Takes` → `02 Anonymized Peer Review` → `03 Chairman Adjudication`) with completion count pills so users immediately grasp Karpathy's 3-stage pipeline.
4. **KPI Strip — Interactive Bento Metric Cards with Micro-Proportions:**
   - Show subtle 3px proportion strips under key metrics (e.g., Track A vs Track B ratio bar under Corpus Items, Verified vs Flagged ratio under Quote Health) and make key KPIs clickable quick-filters (`Primitive Bridges` → toggles `#only-bridges`; `High Disagreement` → switches to Disagreement Arena; `Blind Verdicts` → toggles `#only-evaluated`).

---

### 2.7 Anti-Patterns to Avoid (`ui-ux-pro-max` Explicit Bans)

- **No emojis as structural icons** — strictly crisp `1.75px`-stroke inline SVGs with `aria-hidden="true"` when decorative.
- **No `transition: all`** — named properties only.
- **No decorative gradients, neon glow text-shadows, or heavy `backdrop-filter` blur** on scrolling dashboards.
- **No hardcoded hex colors in `web/app.js` inline `style=""` attributes** — move every status color (`#FCD34D`, etc.) into semantic CSS classes (`.text-warn`, `.text-danger`, `.text-muted`, `.meta-row`, etc.) so Light and Dark modes stay 100% consistent.
- **No color-only status encoding** — always pair hue with shape, icon, or explicit label text (`VERIFIED`, `UNVERIFIED`, `●/◆/▲`, `Running`, `Failed`).
- **No competing primary CTAs** — one `.btn-primary` per viewport context; secondary buttons stay subtle outlined/tonal.
- **No unwrapped wide tables** — always wrap `.council-table` in `.table-scroll` (`overflow-x: auto`).
- **No layout shift on async loads** — reserve stable heights for KPI strip, jobs count pill (`min-width`), and card skeletons.

---

## 3. Concrete Visual & Layout Blueprint (`web/index.html`, `web/styles.css`, `web/app.js`)

> **Preservation Guarantee:** Every existing view (`view-radar`, `view-disagreement`, `view-council`, `view-bridges`, `view-trends`, `view-strategy`), every filter/form/modal ID (`search-input`, `filter-track`, `filter-source`, `filter-bottleneck`, `sort-by`, `only-bridges`, `only-evaluated`, `profile-editor`, `save-profile-btn`, `x-form`, `detail-modal`, `modal-run-council-btn`, `modal-close-btn`), and every Command Runner / Job Monitor ID (`topbar-ingest-match-btn`, `jobs-toggle-btn`, `jobs-count-badge`, `jobs-drawer`, `jobs-summary-pill`, `jobs-close-btn`, `jobs-error-banner`, `jobs-list`, `btn-check-models`, `radar-jury-limit`, `btn-run-jury`, `council-chairmen`, `btn-run-council-top`, `btn-run-council-strategy`, `btn-run-strategy`, `btn-run-strategy-council`, `[data-run-action]`) MUST remain intact and wired identically.

### 3.1 `web/index.html` — High-Impact Structural Upgrades

1. **Swap Google Fonts `<link>`** in `<head>` to load `Space Grotesk` + `Inter` + `JetBrains Mono` (and add `data-theme="dark"` default on `<html>` with instant pre-paint theme hydration from `localStorage`).
2. **Add Compact Theme Toggle Button in `.topbar-right`** (`id="theme-toggle-btn"`, `aria-label="Switch color theme"`, crisp Sun/Moon SVG icon) beside `#refresh-btn` so researchers can switch between Dark Obsidian and Light Paper mode seamlessly.
3. **Eliminate Primary CTA Duplication in `Daily Radar`:**
   - Keep `#topbar-ingest-match-btn` as the single global `.btn-primary` in `.topbar-right` (always reachable from any view!).
   - Inside `#view-radar .action-strip`, style `[data-run-action="ingest_and_match"]` as `.btn-secondary.btn-compact` (or visually highlight `#btn-run-jury` as the Radar-specific tonal accent `.btn-accent-tonal`) so there aren't two identical primary buttons stacked 120px apart.
4. **Upgrade Sidebar Visual Polish & Section Grouping:**
   - Add a compact uppercase group label (`Intelligence Views`) above `#nav-tabs` and keep `#sidebar-jurors` in a neat recessed card (`.sidebar-card`) with an active-count summary badge (`3/3 online` style) and `#btn-check-models` anchored cleanly below.
   - Add a crisp left-edge active indicator bar (`3px` Cobalt `--accent-primary`) on `.nav-item.active` so the current destination pops immediately without heavy borders.
5. **Tighten Topbar & Filter Ergonomics:**
   - Wrap the Search input (`#search-input`) with an inline left magnifying-glass SVG icon and right-aligned `/` `<kbd>` hint pill inside the input container, reducing label bloat while keeping `<label for="search-input">` visible and accessible.
   - Add a subtle `Clear filters` ghost button (`id="clear-filters-btn"`, hidden unless a filter is active) inside `.list-meta-bar` for instant filter reset.
6. **Accessible Table Scroll Wrappers:**
   - Ensure `#council-leaderboard` and Stage 2 peer ranking tables render inside `<div class="table-scroll">` with sticky headers.

---

### 3.2 `web/styles.css` — High-Impact Token & Component Upgrades

1. **Dual-Theme Token Layer (`:root` dark default + `:root[data-theme="light"]`):**
   - Replace the slate+green variables with the Section 2.2 Obsidian/Cobalt/Amber/Teal dark ramp and Research-Paper light ramp.
   - Add semantic utility classes (`.text-warn`, `.text-danger`, `.text-ok`, `.text-muted`, `.stack-sm`, `.split-between`, `.clamp-2`) so `web/app.js` uses zero hardcoded colors or inline layout styles.
2. **Compact, High-Signal KPI Bento Strip (`.stats-strip`):**
   - Compact `grid-template-columns: repeat(auto-fit, minmax(150px, 1fr))` with tighter padding (`10px 14px`), subtle top-border accent per KPI role (`--accent-primary`, `--accent-bridge`, `--accent-ok`, `--accent-warn`, `--accent-danger`), interactive hover state on clickable KPI cards (`cursor: pointer`), and a 3px `.stat-meter` progress bar along the bottom edge.
3. **2-Zone Intelligence Artifact Card (`.card` in Daily Radar):**
   - Upgrade `.card` from a flat stacked block to a **2-column CSS Grid** (`grid-template-columns: minmax(0, 1fr) 172px` on desktop, collapsing to 1 column `< 720px`):
     - **Left Accent Rail:** `3px` colored left border encoding track/status (`--accent-primary` for Track A Direct, `--accent-bridge` for Track B Bridge, `--accent-warn` when High Disagreement ≥ 3.0).
     - **Left Main Zone:** Crisp eyebrow row (`source` · `Track A/B` · `date` · `Code` pill), `Space Grotesk` balanced title (`text-wrap: balance`), muted authors/categories line, 2-line clamped abstract (`-webkit-line-clamp: 2`), and wrapped primitive `.chips`.
     - **Right Signal Column (`.card-signal-col`):** Recessed right rail displaying the **Composite / Relevance Score** in bold `20px` tabular numerals, an inline mini score bar, Jury count / Deterministic match %, and explicit `Spread` or `Quote Flag` alert pill. This eliminates top-row badge soup completely.
4. **Live Job Monitor & Command Dock Polish (`.jobs-drawer`, `.action-strip`, `.job-card`):**
   - Give `.action-strip` a sleek "Command Dock" appearance: subtle recessed container (`--bg-sidebar`), vertical divider between grouped commands, crisp icon alignment, and compact inline parameter pill (`.action-control`).
   - Give `.jobs-drawer` a subtle `2px` top Cobalt accent border when running, a pulsing `.status-dot-live` beside `Live Job Monitor`, and upgrade `.job-output` into a sharp terminal well (`--bg-input`, custom subtle scrollbar, monospace `11.5px`, copy-log button in `.job-card-actions`).
   - Add smooth `height`/opacity reveal without layout jank, and ensure `#jobs-count-badge` has a fixed `min-width` so toolbar buttons never shift horizontally when job counts change (`content-jumping`).
5. **Disagreement Arena Dumbbell Divergence Visualizer (`.divergence-matrix`):**
   - Compact recessed card block inside each `.arena-card` with 4 rows (`Robotics`, `Transfer`, `Novelty`, `Action`), `0–10` scale track, min→max range highlight bar, and positioned geometric family markers (`●`, `◆`, `▲`) with high-contrast borders and focusable value tooltips.
6. **3-Stage LLM Council Stepper (`.stage-tabs`) & Leaderboard Table:**
   - Style `.stage-tabs` as a connected segmented control with numbered mono step badges (`01`, `02`, `03`) and Cobalt active state.
   - Style `.council-table` with alternating subtle row tint (`--bg-raised` on hover), `38px` comfortable row height, right-aligned numeric columns (`tabular-nums`), and `.table-scroll` (`overflow-x: auto`).
7. **Detail `<dialog>` Provenance Split View:**
   - Keep native `<dialog>` (`width: min(1140px, 95vw)`), elevate with `--shadow-dialog` and subtle scrim (`rgba(2, 6, 23, 0.72)`), add a sticky dialog header, and refine `.raw-abstract-box` with a left quote-verification border and crisp `<mark class="verified-highlight">` contrast in both dark and light themes.
8. **Skeleton Loading Cards & Mobile Ergonomics (`375px / 768px / 1024px / 1440px`):**
   - Add `.skeleton-card` shimmer placeholder (static subtle fill under `prefers-reduced-motion`) while `/api/items` or `/api/council` loads.
   - Enforce `min-height: 40px` (desktop) / `44px` (mobile `< 768px`) on primary buttons and inputs, `font-size: 16px` on mobile inputs (preventing iOS zoom), `min-height: 100dvh` on `.app-shell`, and zero horizontal overflow at `375px`.

---

### 3.3 `web/app.js` — Focused Rendering & Interaction Enhancements

1. **Theme Toggle Persistence:**
   - Wire `#theme-toggle-btn` to toggle `document.documentElement.dataset.theme` (`dark` ↔ `light`), persist to `localStorage.setItem("radar-theme", theme)`, update `aria-pressed` and icon glyph, and announce via `announce(...)`.
2. **Strip Inline Hex Styles → Semantic CSS Classes:**
   - Replace hardcoded `style="...color:#FCD34D..."` and layout `style="display:flex..."` strings in `renderVerdictBox`, `loadDisagreements`, `loadCouncil`, `loadBridges`, and `loadStrategy` with semantic classes (`.warn-list`, `.danger-list`, `.meta-line`, `.card-row-head`) so Light and Dark modes both pass WCAG AA 4.5:1.
3. **Render the 2-Zone Radar Card (`loadRadar`):**
   - Emit the `.card` with `.card-main` + `.card-signal-col` structure and `data-priority="disagreement|bridge|direct|cross"` attribute so CSS renders the semantic left rail and right tabular signal block cleanly while preserving `data-id` click handling.
   - Add `#clear-filters-btn` visibility toggle and click handler to reset search/selects/checkboxes in one click.
   - Render 3 `.skeleton-card` placeholders on initial load before `api("/api/items")` resolves.
4. **Render Interactive KPI Micro-Bars & Quick Drill-Down (`renderStats`):**
   - Add proportional `.stat-meter` bars (Track A/B split, Evaluated %, Verified Quote health) and optional click-to-filter handlers on `Primitive Bridges`, `Blind Verdicts`, and `High Disagreement` KPI boxes (with `button` semantics and `aria-label` so keyboard users can activate them).
5. **Render Disagreement Dumbbell Divergence Matrix (`loadDisagreements`):**
   - Add a pure-HTML/CSS helper `renderDivergenceMatrix(verdicts)` computing min/max/per-juror scores across the 4 rubric dimensions (`robotics_relevance_score`, `transfer_potential_score`, `novelty_score`, `actionability_score`), assigning consistent family shape+color classes (`fam-0`, `fam-1`, `fam-2`, `fam-3`) + legend + accessible summary text.
6. **Render Stacked Track A/B Bars in Trends (`loadTrends`):**
   - Upgrade `#trend-bottlenecks` (Direct vs Cross-Domain bridges) and `#trend-volume` (Direct vs Cross-Domain daily counts) to dual-segment `.bar-track-stacked` bars with an inline legend and screen-reader summary.
7. **Job Monitor Quick Copy-Log Affordance (`renderJobsDrawer`):**
   - Add a compact `Copy Log` button alongside `Hide Log` when a job card is expanded, reusing `wireCopyButtons` / clipboard helper without altering any existing `/api/jobs` polling or cancellation behavior.

---

## 4. `ui-ux-pro-max` Pre-Delivery Checklist (Verification Gate)

Every item below must be verified during the implementation pass before declaring completion:

### Process & Verification
- [ ] Run `uv run pytest -v` and confirm all backend/API/job-runner tests pass.
- [ ] Verify `GET /`, `/static/styles.css`, `/static/app.js`, and all `/api/*` endpoints return `200 OK` with zero console errors.
- [ ] Test every view (`1–6`), filter, modal `<dialog>`, Command Runner button, and Live Job Monitor drawer in **both Dark Mode and Light Mode**.
- [ ] Test responsive layouts at **375px**, **768px**, **1024px**, and **1440px** with zero horizontal overflow (`document.documentElement.scrollWidth <= window.innerWidth`).

### Visual Quality & Craft (`ui-ux-pro-max` §4, §6)
- [ ] Zero emojis used as structural UI icons (consistent crisp SVG stroke set only).
- [ ] `cursor: pointer` on all clickable elements (cards, buttons, chips, KPI drill-downs, table sorts).
- [ ] Smooth, named-property hover/focus transitions (`120–200ms`); zero `transition: all` and zero layout-shifting card scales.
- [ ] Semantic CSS tokens used everywhere — zero hardcoded inline hex colors remaining in `web/app.js`.
- [ ] Only one `.btn-primary` CTA per viewport context (no duplicate bright primary buttons stacked in Daily Radar).
- [ ] Tabular numerals (`font-variant-numeric: tabular-nums`) on all KPI values, scores, spreads, Borda points, dates, and job timers.
- [ ] Prose abstracts and council summaries bounded to readable measure (`max-width: 72ch`) with `1.5–1.65` line-height.

### Contrast & Dual-Mode Parity (`ui-ux-pro-max` §1, §6)
- [ ] Normal text contrast ≥ **4.5:1** across every surface, badge, caveat banner, and quote highlight in **both** Dark Mode and Light Mode.
- [ ] Non-text UI borders, icons, focus rings, and chart bars/markers meet ≥ **3:1** contrast in both modes.
- [ ] Color is never the sole indicator — every juror family marker, verification badge, disagreement flag, and job status pairs hue with shape, icon, or text.

### Accessibility & Interaction (`ui-ux-pro-max` §1, §2, §7, §8, §9)
- [ ] Visible `2px` `:focus-visible` outlines (`--ring-focus`) on every interactive element, never obscured by sticky `.topbar` or `.jobs-drawer` (`scroll-padding-top` updated dynamically).
- [ ] Native `<dialog>` traps focus on `showModal()`, closes on `Escape` and backdrop click, and restores focus to the triggering element on close.
- [ ] Decorative SVGs beside visible text carry `aria-hidden="true"`; icon-only buttons (`#menu-toggle`, `#theme-toggle-btn`) have descriptive `aria-label`s.
- [ ] All inputs/selects have visible `<label for="...">` elements; mobile inputs use `16px` font size and `≥ 44px` tap target height.
- [ ] Live status updates (`#live-status`) announce meaningful contextual phrases without stealing focus.
- [ ] `@media (prefers-reduced-motion: reduce)` disables all transitions, skeleton shimmers, and live-job pulse animations.
- [ ] Wide tables (`.council-table`) sit inside `.table-scroll` (`overflow-x: auto`) so mobile viewports never clip or overflow.
- [ ] Async loading states use stable-height skeletons and fixed-width count pills (`#jobs-count-badge`) to prevent Cumulative Layout Shift (CLS).
