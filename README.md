# Robotics Radar

Local-first, multi-model, provenance-verified AI and cross-domain robotics research intelligence dashboard.

Robotics Radar collects papers, open-source repositories, lab blogs, and social signals deterministically, matches them to structural robotics bottlenecks without an LLM in the recall loop, evaluates top candidates blindly across multiple model families, and surfaces inter-juror disagreements alongside a Karpathy-style 3-stage LLM Council and resource-aware strategy briefs.

---

## What Robotics Radar Does

- **Two-Track Deterministic Ingestion (Zero LLMs in Collection)**
  - **Track A (Robotics-Direct):** arXiv `cs.RO`, flagship robotics conferences (CoRL, ICRA, RSS, IROS via OpenAlex), robotics GitHub queries, and robotics lab RSS feeds.
  - **Track B (Cross-Domain Frontier):** Adjacent disciplines where foundational primitives often originate before reaching robotics—arXiv `cs.LG`, `cs.CV`, `cs.AI`, `eess.SY`, `math.OC`, `q-bio.NC`, `physics.comp-ph`, `cond-mat.dis-nn`, `stat.ML`, flagship ML/CV venues (ICLR, NeurIPS, CVPR, ICML), HuggingFace Daily Papers, frontier AI lab blogs, and manually or batch-imported X/Twitter signals.
- **Deterministic Non-LLM Primitive Matching**
  - Scores every item against `config/bottlenecks.yaml` using exact word-boundary primitive hits, robotics term hits, and corpus TF-IDF cosine similarity (`deterministic_primitive_tfidf`).
  - Automatically flags **Cross-Domain Bridges**—Track B papers whose underlying mathematical, physical, control, or ML primitives map to a robotics bottleneck even when the paper never mentions "robot".
- **Blind Multi-Family Jury Evaluation**
  - Dispatches identical raw title and abstract text in parallel to configured jurors from distinct model families. Jurors never see each other's scores or summaries in Stage 1.
  - External multi-model subagents can also join the exact same jury via `export-cursor-batch` and `import-verdicts`.
- **Deterministic Verbatim Quote & Citation Verification**
  - Every juror claim must include a verbatim quote copied from the stored title or abstract. An automated non-LLM verifier checks every quote character-by-character against raw SQLite text and flags mismatches.
  - Strategic briefs verify every cited `item_id` against the local SQLite database.
- **Disagreement Arena**
  - Ranks evaluated papers by inter-juror score spread (`Robotics`, `Transfer`, `Novelty`, `Action`), bottleneck classification Jaccard disagreement, cross-domain transfer splits, and quote flags. High disagreement is treated as a primary signal rather than averaged away.
- **Karpathy 3-Stage LLM Council**
  - **Stage 1:** Independent blind takes (paper verdicts or strategic briefs).
  - **Stage 2:** Shuffled, anonymized peer review (`Response A / B / C`) with Borda aggregation and **Self-Rank-#1 Bias** tracking.
  - **Stage 3:** Dual distinct-family Chairmen adjudication with deterministic quote and citation verification.
- **Resource Allocation Strategy**
  - Generates blind, side-by-side strategic briefs calibrated to your team size, compute budget, robot hardware, and preferences in `config/resource_profile.yaml`, followed by optional Strategy Council adjudication.

---

## Quick Start (5 Minutes)

### Prerequisites

- Python `3.11+`
- [`uv`](https://docs.astral.sh/uv/)
- An OpenAI-compatible LLM endpoint (optional for deterministic ingestion and primitive matching; required for `jury`, `council`, `strategy`, and `daily`).

### 1. Install Dependencies

```bash
git clone https://github.com/kandapagari/robotics-radar.git
cd robotics-radar
uv sync
```

### 2. Configure Environment & Profiles

Copy `.env.example` to `.env` and point it at your OpenAI-compatible gateway (self-hosted LiteLLM/vLLM, OpenRouter, or any OpenAI-compatible provider):

```bash
cp .env.example .env
```

Example `.env`:

```dotenv
# OpenAI-compatible endpoint referenced by config/jurors.yaml
# (or create gitignored config/jurors.local.yaml for private/custom gateways)
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your-api-key-here

# Optional: raises GitHub Search API rate limits from 60/hr to 5000/hr
GITHUB_TOKEN=

# Optional: override local SQLite database path (default: data/radar.db)
# RADAR_DB_PATH=data/radar.db
```

Then review two YAML configuration files:

- **`config/jurors.yaml`** (or gitignored local override **`config/jurors.local.yaml`**) — Configure 2–3 enabled jurors from distinct model families (`provider: "openai_compatible"`, `base_url_env`, `api_key_env`, and `model`).
- **`config/resource_profile.yaml`** (or gitignored local override **`config/resource_profile.local.yaml`**) — Set your team size, compute budget, hardware access, focus areas, and strategic preferences (also editable directly inside the dashboard's **Resource Strategy** tab).

### 3. Initialize, Ingest, Match, and Launch

```bash
uv run radar init
uv run radar ingest
uv run radar match
uv run radar serve
```

Open **`http://127.0.0.1:8765`** in your browser.

Before running LLM evaluation steps, verify gateway connectivity:

```bash
uv run radar check-models
```

---

## Docker Compose (Recommended for Network / Server Hosting)

`docker-compose.yml` runs two containers from the same image (`robotics-radar:local`):

- **`radar`** — FastAPI web dashboard on port `8765` (with a built-in `/api/stats` healthcheck).
- **`radar-daily`** — lightweight daily scheduler running `radar daily` at `DAILY_SCHEDULE_TIME` (default `07:30`, `TZ=Europe/Berlin`) and teeing output to both container logs and `data/daily.log`.

Secrets and runtime state are never baked into the image—`.env`, `config/*.local.yaml`, `data/`, and `batches/` are excluded via `.dockerignore` and mounted or injected at runtime.

### 1. Match Host File Ownership

Set `RADAR_UID` and `RADAR_GID` in `.env` (or export them) so bind-mounted `./data/radar.db`, `./batches`, and `./config/resource_profile.yaml` remain owned by your host user:

```bash
echo "RADAR_UID=$(id -u)" >> .env
echo "RADAR_GID=$(id -g)" >> .env
```

Optional `.env` overrides: `RADAR_PORT` (default `8765`), `TZ` (default `Europe/Berlin`), `DAILY_SCHEDULE_TIME` (default `07:30`), and `RADAR_ALLOWED_ORIGINS` (comma-separated origins if placed behind a reverse proxy).

### 2. Build & Run

```bash
docker compose up -d --build
```

### 3. Common Operations

```bash
# Check container health and status
docker compose ps

# Follow dashboard and scheduler logs
docker compose logs -f

# Verify LLM gateway connectivity from inside the container
docker compose exec radar /app/.venv/bin/radar check-models

# Trigger the morning pipeline on demand
docker compose exec radar /app/.venv/bin/radar daily

# Stop and remove containers (preserves ./data, ./batches, ./config)
docker compose down
```

---

## How to Use the Dashboard

The dashboard ships with seven views in the left sidebar, an interactive KPI filter strip across the top, a **Light / Dark theme toggle** (Obsidian Dark default and Research Paper Light), and a built-in **Command Dock & Live Job Monitor**.

### Dashboard Views

| Key | View | What It Does & Signals to Watch |
| --- | --- | --- |
| `1` | **Daily Radar** | Searchable corpus feed with Track A / Track B / Bridge / Code badges, interactive KPI filter tiles, and a right-hand tabular signal column (Composite AI Signal or deterministic match %). Click any card to inspect the verbatim abstract with verified juror quotes highlighted inline. |
| `2` | **Disagreement Arena** | Ranked by inter-juror divergence. Includes a **Dumbbell Divergence Matrix** (0–10 across Robotics, Transfer, Novelty, Action), family filter pills, and one-click `Run 3-Stage Council`. Watch for **Spread ≥ 3.0** or **Quote Flag**. |
| `3` | **LLM Council** | Displays the **Council Trust & Peer-Review Leaderboard** (Avg Peer Rank, #1 Wins, **Self-Rank-#1 Bias**, Stage 1 Quote Verification) and session cards with `01 Blind Takes → 02 Anonymized Peer Review → 03 Chairman Adjudication` tabs for both Paper and Strategy Councils. |
| `4` | **Cross-Domain Bridges** | Groups Track B papers by structural bottleneck from `config/bottlenecks.yaml`, showing matched primitives and deterministic match scores so non-robotics breakthroughs surface early. |
| `5` | **Trends & Recall Audit** | Zero-LLM stacked bar charts for bottleneck activity and daily ingestion volume, plus two audit buckets: **Low-Scored by Jury (`< 5.0`)** to spot model omissions and **Unmatched by Primitives** to guide bottleneck vocabulary expansion. |
| `6` | **Resource Strategy** | In-browser YAML editor for `config/resource_profile.yaml`, a quick intake form for X/Twitter signals, and side-by-side blind strategic briefs with verified SQLite citation rates. |
| `7` | **Getting Started** | Interactive in-app field guide with clickable 3-step quickstart actions, view signal cheat sheet, anti-sabotage summary, and keyboard shortcuts. |

### Command Dock & Live Job Monitor

Every pipeline action can be triggered directly from the browser without switching to a terminal:

- Click **Ingest & Match** in the top bar, **Check Models** in the sidebar, or actions inside each view's **Command Dock** (`Run Daily Briefing`, `Run Match`, `Run Blind Jury`, `Export Cursor Batch`, `Run Paper Council`, `Run Strategy Council`, `Generate Blind Briefs`).
- Running any action automatically opens the collapsible **Live Job Monitor** drawer (`Jobs` button in the top bar).
- Watch real-time stdout/stderr logs, inspect elapsed time and exit codes, click **Copy Log** to copy full output, or click **Stop** to cleanly terminate an in-flight job (`SIGTERM`).
- When a job completes, the dashboard refreshes corpus stats and the active view automatically.

### Keyboard Shortcuts

- `1`–`7` — Switch between dashboard views (`Daily Radar` through `Getting Started`)
- `/` — Jump to `Daily Radar` and focus corpus search
- `Esc` — Close the item provenance detail dialog

---

## Daily Morning Automation

### On-Demand Morning Pipeline

Run the full 6-step morning pipeline from the CLI or by clicking **Run Daily Briefing** in the **Daily Radar** Command Dock (or **Getting Started** view):

```bash
uv run radar daily
```

By default `radar daily` executes:
1. Ingest all enabled sources (`--max-per-source 30`)
2. Deterministic primitive & bottleneck matching
3. Blind jury on top unevaluated items (`--jury-limit 8`)
4. Blind jury on top unevaluated Cross-Domain Bridges (`--bridge-jury-limit 6`)
5. 3-Stage LLM Council on up to 2 new high-disagreement items (`disagreement_score >= 3.0`, `--council-top 2`)
6. Blind strategic briefs (`--strategy-days 14`) + Strategy Council (pass `--skip-strategy` to omit)

### Scheduled Morning Run on macOS (`launchd`)

The `scripts/` directory contains a macOS `launchd` template (`scripts/com.robotics-radar.daily.plist.template`) configured for **07:30 daily**. The installer auto-detects your repo path and `uv` binary:

1. Install and load the schedule:

```bash
./scripts/install-daily-schedule.sh
```

3. Check logs in `data/daily.log` (plus `data/launchd-daily.out.log` / `data/launchd-daily.err.log`), or verify status:

```bash
launchctl print "gui/$(id -u)/com.robotics-radar.daily"
```

4. Uninstall cleanly at any time:

```bash
./scripts/install-daily-schedule.sh --uninstall
```

---

## CLI Reference

Run all commands from `<repo-path>` with `uv run radar <command>`:

| Command | Key Flags / Args | Purpose |
| --- | --- | --- |
| `init` | — | Initialize the local SQLite database schema (`data/radar.db`). |
| `status` | — | Print corpus, verdict, disagreement, and bridge counts as JSON. |
| `check-models` | — | Verify connectivity and list available models on configured OpenAI-compatible juror endpoints. |
| `ingest` | `--sources arxiv,hf,conferences,github_labs`, `--max-per-source N` | Run deterministic ingestion across configured Track A and Track B sources. |
| `match` | — | Run non-LLM structural primitive and TF-IDF matching against `config/bottlenecks.yaml`. |
| `jury` | `--limit N`, `--track all\|direct\|cross_domain`, `--bridges-only` | Run blind parallel Stage 1 evaluation across all enabled jurors and verify quotes. |
| `council` | `--item ID` or `--top-disagreed N`, `--chairmen N` | Run the 3-stage LLM Council on a specific item or top disagreed items (default: 2 distinct-family chairmen). |
| `strategy` | `--days N` | Generate blind Stage 1 resource-allocation briefs per enabled juror against `config/resource_profile.yaml`. |
| `council-strategy` | `--chairmen N` | Run Stage 2 anonymized peer review and Stage 3 chairman adjudication over Stage 1 strategic briefs. |
| `daily` | `--max-per-source`, `--jury-limit`, `--bridge-jury-limit`, `--council-top`, `--strategy-days`, `--skip-strategy` | Execute the complete 6-step morning intelligence pipeline and print a structured digest. |
| `export-cursor-batch` | `--limit N`, `--out PATH` | Export top items and high-disagreement candidates to JSON for blind multi-model external/subagent evaluation. |
| `import-verdicts` | `<path.json>` | Import external blind verdicts, run deterministic verbatim quote checks, and recompute disagreement scores. |
| `import-x` | `<path.json>` | Batch-import X/Twitter signals and refresh deterministic bottleneck matching. |
| `serve` | `--host 127.0.0.1`, `--port 8765` | Start the local FastAPI web dashboard. |

---

## Anti-Sabotage Architecture

Single-model research feeds fail silently: one LLM can hallucinate empirical claims, downrank unconventional cross-domain papers, or steer strategy toward its own priors. Robotics Radar enforces five structural guardrails:

1. **Zero-LLM Recall Layer:** Collection (`config/sources.yaml`) and bottleneck matching (`config/bottlenecks.yaml` via exact primitive phrases + TF-IDF cosine similarity) never invoke an LLM. No model can quietly omit a paper from your corpus or bridge list.
2. **Blind Multi-Family Stage 1:** Enabled jurors run concurrently on the exact same raw title and abstract with no visibility into peer outputs. Disagreement across model families (`Spread ≥ 3.0`, bottleneck Jaccard divergence, or transfer splits) is surfaced directly in the Disagreement Arena.
3. **Deterministic Quote & Citation Verification:** Every verdict claim requires a `verbatim_quote` checked deterministically against stored SQLite text (exact normalized match, punctuation-stripped match, or ≥ 0.90 sliding-window similarity). Unverified quotes trigger an explicit `Quote Flag`. Strategic briefs verify every cited `item_id` against SQLite.
4. **Anonymized Stage 2 Peer Review & Dual Chairmen:** During 3-stage Council runs, Stage 1 outputs are shuffled and stripped of model names (`Response A/B/C`) before peer critique. The leaderboard tracks each model's **Self-Rank-#1 Rate** to expose self-preference bias, and Stage 3 defaults to **two distinct-family Chairmen** so no single synthesizer has the final word.
5. **Continuous Recall Audits:** The **Trends & Recall Audit** view exposes items scored `< 5.0` by the jury (omission audit) alongside items that matched no primitives (vocabulary audit for expanding `config/bottlenecks.yaml`).

---

## Development & Testing

```bash
uv run pytest -v
```

Core project layout:

```text
config/                  # sources.yaml, bottlenecks.yaml, jurors.yaml, resource_profile.yaml
scripts/                 # Morning automation wrapper and macOS launchd plist installer
src/robotics_radar/      # CLI, SQLite store, ingestors, deterministic matcher, verifier, jury, council, strategy, web API, job runner
web/                     # Static dashboard (index.html, styles.css, app.js)
tests/                   # Pytest suite covering matching, verification, council, and job execution
```
