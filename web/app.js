const VIEW_META = {
  radar: {
    title: "Daily Radar",
    sub: "Two-track ingestion with deterministic primitive matching and quote-verified blind verdicts.",
  },
  disagreement: {
    title: "Disagreement Arena",
    sub: "Ranked by inter-juror spread and classification divergence—surfacing where single models fail.",
  },
  council: {
    title: "LLM Council",
    sub: "Karpathy 3-stage protocol: blind takes, anonymized peer review with self-bias tracking, and dual-chairman adjudication.",
  },
  bridges: {
    title: "Cross-Domain Bridges",
    sub: "Non-robotics papers matched deterministically to structural robotics bottlenecks.",
  },
  trends: {
    title: "Trends & Recall Audit",
    sub: "Zero-LLM topic velocity and low-scored/unmatched audit trails so nothing is silently buried.",
  },
  strategy: {
    title: "Resource Strategy",
    sub: "Editable R&D capability profile, X signal intake, and blind citation-verified opportunity briefs.",
  },
  guide: {
    title: "Getting Started",
    sub: "Interactive quickstart workflow, view signal guide, anti-sabotage protocol, and keyboard shortcuts.",
  },
};

const FAMILY_SHAPES = ["●", "◆", "▲", "■"];

const DIVERGENCE_DIMS = [
  { key: "robotics_relevance_score", label: "Robotics" },
  { key: "transfer_potential_score", label: "Transfer" },
  { key: "novelty_score", label: "Novelty" },
  { key: "actionability_score", label: "Action" },
];

const state = {
  activeView: "radar",
  bottlenecks: {},
  jurors: [],
  disagreementFamilyFilter: "all",
  lastFocusedBeforeDialog: null,
  currentModalItemId: null,
  jobs: [],
  jobsOpen: false,
  expandedJobIds: new Set(),
  jobDetails: {},
  runningJobIds: new Set(),
  jobsPollTimer: null,
  jobsError: "",
};

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function safeHttpUrl(raw) {
  if (!raw || typeof raw !== "string") return "";
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

function announce(msg) {
  const el = document.getElementById("live-status");
  if (el) el.textContent = msg;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status}: ${txt}`);
  }
  return res.json();
}

function renderSkeletonCards(count = 3) {
  return Array.from({ length: count })
    .map(
      () => `
      <div class="skeleton-card" aria-hidden="true">
        <div class="skeleton-col">
          <div class="skeleton-line w-25"></div>
          <div class="skeleton-line h-lg w-75"></div>
          <div class="skeleton-line w-55"></div>
          <div class="skeleton-line w-95"></div>
        </div>
        <div class="skeleton-box"></div>
      </div>`
    )
    .join("");
}

function wayfinderEmpty(message, command, jobConfig = null) {
  const runBtn = jobConfig
    ? `<button type="button" class="btn-accent-tonal btn-compact wayfinder-run-btn" data-wf-action="${esc(jobConfig.action)}" data-wf-params="${esc(JSON.stringify(jobConfig.params || {}))}">${esc(jobConfig.label)}</button>`
    : "";
  const cmdHtml = command
    ? `<div class="cmd-snippet">
         <code>${esc(command)}</code>
         <button type="button" class="copy-btn btn-compact" data-copy="${esc(command)}">Copy</button>
       </div>`
    : "";
  return `
    <div class="empty-state">
      <p>${esc(message)}</p>
      ${runBtn || cmdHtml ? `<div class="wayfinder-actions">${runBtn}${cmdHtml}</div>` : ""}
    </div>`;
}

async function copyTextWithFeedback(text, btn) {
  const orig = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = "Copied";
    setTimeout(() => {
      btn.textContent = orig;
    }, 1400);
  } catch {
    btn.textContent = "Copy manually";
    setTimeout(() => {
      btn.textContent = orig;
    }, 1800);
  }
}

function wireCopyButtons(container) {
  container.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", () => copyTextWithFeedback(btn.dataset.copy, btn));
  });
  container.querySelectorAll(".wayfinder-run-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const action = btn.dataset.wfAction;
      let params = {};
      try {
        params = JSON.parse(btn.dataset.wfParams || "{}");
      } catch {
        params = {};
      }
      const parentDialog = btn.closest("dialog");
      if (parentDialog?.open) parentDialog.close();
      startJob(action, params, btn);
    });
  });
}

function applyTheme(theme, persist = true) {
  const normalized = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = normalized;
  if (persist) {
    try {
      localStorage.setItem("radar-theme", normalized);
    } catch {
      /* ignore storage errors */
    }
  }
  const btn = document.getElementById("theme-toggle-btn");
  if (btn) {
    const isLight = normalized === "light";
    btn.setAttribute("aria-pressed", String(isLight));
    btn.setAttribute("aria-label", isLight ? "Switch to dark mode" : "Switch to light mode");
    btn.setAttribute("title", isLight ? "Switch to Obsidian Dark mode" : "Switch to Research Paper Light mode");
  }
}

function formatElapsedSeconds(startedAt, finishedAt) {
  const startMs = Date.parse(startedAt);
  if (Number.isNaN(startMs)) return "0.0s";
  const endMs = finishedAt ? Date.parse(finishedAt) : Date.now();
  const sec = Math.max(0, (endMs - startMs) / 1000);
  return `${sec.toFixed(1)}s`;
}

function statusPillForJob(status) {
  if (status === "running") return `<span class="badge det">Running</span>`;
  if (status === "completed") return `<span class="badge ok">Completed</span>`;
  if (status === "cancelled") return `<span class="badge warn">Cancelled</span>`;
  return `<span class="badge danger">Failed</span>`;
}

function updateScrollPadding() {
  const topbar = document.querySelector(".topbar");
  const topbarH = topbar ? topbar.getBoundingClientRect().height : 64;
  document.documentElement.style.scrollPaddingTop = `${Math.ceil(topbarH + 16)}px`;
}

function setJobsDrawerOpen(open) {
  state.jobsOpen = Boolean(open);
  const drawer = document.getElementById("jobs-drawer");
  const toggleBtn = document.getElementById("jobs-toggle-btn");
  if (drawer) drawer.hidden = !state.jobsOpen;
  if (toggleBtn) toggleBtn.setAttribute("aria-expanded", String(state.jobsOpen));
  updateScrollPadding();
}

function updateJobsPolling(hasRunning) {
  if (hasRunning && !state.jobsPollTimer) {
    state.jobsPollTimer = setInterval(() => {
      refreshJobs();
    }, 1500);
  } else if (!hasRunning && state.jobsPollTimer) {
    clearInterval(state.jobsPollTimer);
    state.jobsPollTimer = null;
  }
}

async function fetchJobDetail(jobId) {
  try {
    const detail = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    state.jobDetails[jobId] = detail;
    return detail;
  } catch (err) {
    state.jobDetails[jobId] = { output: `Failed to fetch log: ${err.message}` };
    return state.jobDetails[jobId];
  }
}

function renderJobsDrawer() {
  const runningCount = state.jobs.filter((j) => j.status === "running").length;
  const drawer = document.getElementById("jobs-drawer");
  const countBadge = document.getElementById("jobs-count-badge");
  const summaryPill = document.getElementById("jobs-summary-pill");
  const errBanner = document.getElementById("jobs-error-banner");
  const listEl = document.getElementById("jobs-list");

  if (drawer) {
    drawer.classList.toggle("has-running", runningCount > 0);
  }
  if (countBadge) {
    countBadge.textContent = runningCount > 0 ? `${runningCount} active` : String(state.jobs.length);
    countBadge.classList.toggle("running", runningCount > 0);
  }
  if (summaryPill) {
    if (runningCount > 0) {
      summaryPill.className = "badge det";
      summaryPill.textContent = `${runningCount} Running`;
    } else if (state.jobs.length > 0) {
      summaryPill.className = "badge ok";
      summaryPill.textContent = `${state.jobs.length} Recent`;
    } else {
      summaryPill.className = "badge";
      summaryPill.textContent = "Idle";
    }
  }
  if (errBanner) {
    errBanner.hidden = !state.jobsError;
    errBanner.textContent = state.jobsError;
  }
  if (!listEl) return;

  if (!state.jobs.length) {
    listEl.innerHTML = `<p class="muted">No commands run in this session yet. Click any action button in the dashboard to execute a command.</p>`;
    return;
  }

  listEl.innerHTML = state.jobs
    .map((j) => {
      const expanded = state.expandedJobIds.has(j.id);
      const detail = state.jobDetails[j.id];
      const outputText = detail ? detail.output || "(No output yet)" : "Loading output…";
      const exitBadge =
        j.exit_code !== null && j.exit_code !== undefined
          ? `<span class="badge mono">exit ${j.exit_code}</span>`
          : "";
      const statusClass =
        j.status === "running" || j.status === "completed" || j.status === "cancelled"
          ? j.status
          : "failed";
      return `
        <div class="job-card ${statusClass}" data-job-id="${esc(j.id)}">
          <div class="job-card-head">
            <div class="job-card-meta">
              ${statusPillForJob(j.status)}
              <strong>${esc(j.label)}</strong>
              <code>${esc(j.command_display)}</code>
              <span class="job-elapsed">${formatElapsedSeconds(j.started_at, j.finished_at)}</span>
              ${exitBadge}
            </div>
            <div class="job-card-actions">
              ${
                j.status === "running"
                  ? `<button type="button" class="btn-danger-outline" data-cancel-job="${esc(j.id)}">Stop</button>`
                  : ""
              }
              ${
                expanded
                  ? `<button type="button" class="copy-btn btn-compact" data-copy-job-log="${esc(j.id)}">Copy Log</button>`
                  : ""
              }
              <button type="button" class="btn-secondary btn-compact" data-toggle-output="${esc(j.id)}" aria-expanded="${expanded}">
                ${expanded ? "Hide Log" : "View Log"}
              </button>
            </div>
          </div>
          ${expanded ? `<pre class="job-output">${esc(outputText)}</pre>` : ""}
        </div>`;
    })
    .join("");

  listEl.querySelectorAll("[data-cancel-job]").forEach((btn) => {
    btn.addEventListener("click", () => cancelJob(btn.dataset.cancelJob, btn));
  });
  listEl.querySelectorAll("[data-copy-job-log]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const detail = state.jobDetails[btn.dataset.copyJobLog];
      const text = detail?.output || "";
      copyTextWithFeedback(text || "(No output yet)", btn);
    });
  });
  listEl.querySelectorAll("[data-toggle-output]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.toggleOutput;
      if (state.expandedJobIds.has(id)) {
        state.expandedJobIds.delete(id);
        renderJobsDrawer();
      } else {
        state.expandedJobIds.add(id);
        renderJobsDrawer();
        await fetchJobDetail(id);
        renderJobsDrawer();
      }
    });
  });
}

async function reloadActiveView() {
  const view = state.activeView;
  if (view === "radar") await loadRadar();
  else if (view === "disagreement") await loadDisagreements();
  else if (view === "council") await loadCouncil();
  else if (view === "bridges") await loadBridges();
  else if (view === "trends") await loadTrends();
  else if (view === "strategy") await loadStrategy();
}

async function refreshJobs() {
  try {
    const data = await api("/api/jobs");
    const jobs = data.jobs || [];
    const byId = new Map(jobs.map((j) => [j.id, j]));

    let anyCompleted = false;
    const newlyFinishedExpanded = [];
    for (const prevId of state.runningJobIds) {
      const updated = byId.get(prevId);
      if (updated && updated.status !== "running") {
        if (updated.status === "completed") {
          anyCompleted = true;
          announce(`Job completed: ${updated.label}`);
        } else if (updated.status === "cancelled") {
          announce(`Job cancelled: ${updated.label}`);
        } else {
          announce(`Job failed: ${updated.label}`);
        }
        if (state.expandedJobIds.has(prevId)) {
          newlyFinishedExpanded.push(prevId);
        }
      }
    }

    state.jobs = jobs;
    const currentRunning = new Set(jobs.filter((j) => j.status === "running").map((j) => j.id));
    state.runningJobIds = currentRunning;
    updateJobsPolling(currentRunning.size > 0);

    const detailsToRefresh = [...state.expandedJobIds].filter(
      (id) => currentRunning.has(id) || newlyFinishedExpanded.includes(id) || !state.jobDetails[id]
    );
    if (detailsToRefresh.length > 0) {
      await Promise.all(detailsToRefresh.map((id) => fetchJobDetail(id)));
    }

    renderJobsDrawer();

    if (anyCompleted) {
      renderStats(await api("/api/stats"));
      await reloadActiveView();
    }
  } catch (err) {
    state.jobsError = `Failed to poll jobs: ${err.message}`;
    updateJobsPolling(false);
    renderJobsDrawer();
  }
}

async function startJob(action, params = {}, triggerBtn = null) {
  state.jobsError = "";
  if (triggerBtn) triggerBtn.disabled = true;
  try {
    const job = await api("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, params }),
    });
    state.expandedJobIds.add(job.id);
    state.runningJobIds.add(job.id);
    setJobsDrawerOpen(true);
    announce(`Started command: ${job.label}`);
    await refreshJobs();
  } catch (err) {
    state.jobsError = `Could not start '${action}': ${err.message}`;
    setJobsDrawerOpen(true);
    renderJobsDrawer();
    announce(`Failed to start command: ${err.message}`);
  } finally {
    if (triggerBtn) triggerBtn.disabled = false;
  }
}

async function cancelJob(jobId, btn = null) {
  if (btn) btn.disabled = true;
  state.jobsError = "";
  try {
    const updated = await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    });
    state.jobDetails[jobId] = updated;
    announce(`Cancelled command: ${updated.label}`);
    await refreshJobs();
  } catch (err) {
    state.jobsError = `Cancel failed: ${err.message}`;
    await refreshJobs();
  } finally {
    if (btn) btn.disabled = false;
  }
}

function highlightVerifiedQuotes(abstractText, verdicts) {
  const quotes = [];
  for (const v of verdicts || []) {
    for (const c of v.claims || []) {
      if (c.verified && c.verbatim_quote && c.verbatim_quote.length >= 15) {
        quotes.push(c.verbatim_quote.trim());
      }
    }
  }
  if (!quotes.length) return esc(abstractText);

  const unique = [...new Set(quotes)].sort((a, b) => b.length - a.length);
  let html = esc(abstractText);
  for (const q of unique) {
    const escapedQ = esc(q);
    if (html.includes(escapedQ)) {
      html = html.replace(
        escapedQ,
        `<mark class="verified-highlight" title="Verified verbatim juror quote">${escapedQ}</mark>`
      );
    }
  }
  return html;
}

function renderStats(data) {
  const s = data.stats;
  state.jurors = data.jurors || [];

  const bnSelect = document.getElementById("filter-bottleneck");
  const prev = bnSelect.value;
  bnSelect.innerHTML = '<option value="">All bottlenecks</option>';
  for (const b of data.bottlenecks) {
    state.bottlenecks[b.id] = b;
    const opt = document.createElement("option");
    opt.value = b.id;
    opt.textContent = b.name;
    bnSelect.appendChild(opt);
  }
  bnSelect.value = prev;

  const onlineJurors = state.jurors.filter((j) => j.enabled).length;
  const jurorCountEl = document.getElementById("sidebar-juror-count");
  if (jurorCountEl) {
    jurorCountEl.textContent = `${onlineJurors}/${state.jurors.length} on`;
    jurorCountEl.className = `badge mono ${onlineJurors > 0 ? "ok" : ""}`;
  }

  document.getElementById("sidebar-jurors").innerHTML = state.jurors
    .map(
      (j) => `
      <div class="juror-pill" title="${esc(j.model)}">
        <span class="juror-pill-left">
          <span class="juror-dot ${j.enabled ? "on" : "off"}" aria-hidden="true"></span>
          <span class="juror-pill-name">${esc(j.display_name)}</span>
        </span>
        <span class="mono muted">${esc(j.family.split("-").pop())}</span>
      </div>`
    )
    .join("");

  const total = Math.max(1, s.total_items || 0);
  const directPct = Math.round(((s.direct_items || 0) / total) * 100);
  const crossPct = Math.round(((s.cross_domain_items || 0) / total) * 100);
  const bridgePct = Math.round(((s.cross_domain_bridges || 0) / Math.max(1, s.cross_domain_items || total)) * 100);
  const evalPct = Math.round(((s.evaluated_items || 0) / total) * 100);
  const disPct = Math.round(((s.high_disagreement_items || 0) / Math.max(1, s.evaluated_items || 1)) * 100);
  const verifiedPct =
    s.evaluated_items > 0
      ? Math.max(0, Math.round(((s.evaluated_items - (s.unverified_quote_items || 0)) / s.evaluated_items) * 100))
      : 100;

  const strip = document.getElementById("stats-strip");
  strip.innerHTML = `
    <div class="stat-box accent-primary">
      <div class="stat-head"><span class="stat-label">Corpus Items</span><span class="stat-hint">${directPct}% A / ${crossPct}% B</span></div>
      <div class="stat-val">${s.total_items}</div>
      <div class="stat-meter" aria-hidden="true">
        <span class="stat-meter-fill" style="width:${directPct}%"></span>
        <span class="stat-meter-fill bridge" style="width:${crossPct}%"></span>
      </div>
    </div>
    <button type="button" class="stat-box stat-interactive accent-primary" data-kpi-action="track-direct" aria-label="Filter Daily Radar to Track A Direct items">
      <div class="stat-head"><span class="stat-label">Track A Direct</span><span class="stat-hint">${directPct}%</span></div>
      <div class="stat-val">${s.direct_items}</div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill" style="width:${directPct}%"></span></div>
    </button>
    <button type="button" class="stat-box stat-interactive accent-ai" data-kpi-action="track-cross" aria-label="Filter Daily Radar to Track B Cross-Domain items">
      <div class="stat-head"><span class="stat-label">Track B Cross-Domain</span><span class="stat-hint">${crossPct}%</span></div>
      <div class="stat-val">${s.cross_domain_items}</div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill ai" style="width:${crossPct}%"></span></div>
    </button>
    <button type="button" class="stat-box stat-interactive accent-bridge" data-kpi-action="only-bridges" aria-label="Filter Daily Radar to Primitive Bridges only">
      <div class="stat-head"><span class="stat-label">Primitive Bridges</span><span class="stat-hint">Filter ↗</span></div>
      <div class="stat-val bridge">${s.cross_domain_bridges}</div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill bridge" style="width:${Math.min(100, bridgePct)}%"></span></div>
    </button>
    <button type="button" class="stat-box stat-interactive accent-ok" data-kpi-action="only-evaluated" aria-label="Filter Daily Radar to Jury Evaluated items">
      <div class="stat-head"><span class="stat-label">Blind Verdicts</span><span class="stat-hint">${evalPct}% items</span></div>
      <div class="stat-val ok">${s.verdict_count}<span class="stat-sub">(${s.evaluated_items})</span></div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill ok" style="width:${Math.min(100, evalPct)}%"></span></div>
    </button>
    <button type="button" class="stat-box stat-interactive accent-warn" data-kpi-action="open-disagreement" aria-label="Open Disagreement Arena">
      <div class="stat-head"><span class="stat-label">High Disagreement</span><span class="stat-hint">Arena ↗</span></div>
      <div class="stat-val warn">${s.high_disagreement_items}</div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill warn" style="width:${Math.min(100, disPct)}%"></span></div>
    </button>
    <div class="stat-box ${s.unverified_quote_items > 0 ? "accent-danger" : "accent-ok"}">
      <div class="stat-head"><span class="stat-label">Unverified Quotes</span><span class="stat-hint">${verifiedPct}% clean</span></div>
      <div class="stat-val ${s.unverified_quote_items > 0 ? "danger" : "ok"}">${s.unverified_quote_items}</div>
      <div class="stat-meter" aria-hidden="true"><span class="stat-meter-fill ${s.unverified_quote_items > 0 ? "danger" : "ok"}" style="width:${verifiedPct}%"></span></div>
    </div>
  `;

  strip.querySelectorAll("[data-kpi-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const act = btn.dataset.kpiAction;
      if (act === "open-disagreement") {
        await switchView("disagreement");
        return;
      }
      if (act === "track-direct") {
        resetRadarFilters(false);
        document.getElementById("filter-track").value = "direct";
      } else if (act === "track-cross") {
        resetRadarFilters(false);
        document.getElementById("filter-track").value = "cross_domain";
      } else if (act === "only-bridges") {
        const cb = document.getElementById("only-bridges");
        cb.checked = !cb.checked;
      } else if (act === "only-evaluated") {
        const cb = document.getElementById("only-evaluated");
        cb.checked = !cb.checked;
      }
      if (state.activeView !== "radar") {
        await switchView("radar");
      } else {
        await loadRadar();
      }
    });
  });
}

function hasActiveRadarFilters() {
  return Boolean(
    document.getElementById("search-input").value.trim() ||
      document.getElementById("filter-track").value ||
      document.getElementById("filter-source").value ||
      document.getElementById("filter-bottleneck").value ||
      document.getElementById("only-bridges").checked ||
      document.getElementById("only-evaluated").checked ||
      document.getElementById("sort-by").value !== "score"
  );
}

function syncClearFiltersButton() {
  const btn = document.getElementById("clear-filters-btn");
  if (btn) btn.hidden = !hasActiveRadarFilters();
}

function resetRadarFilters(reload = true) {
  document.getElementById("search-input").value = "";
  document.getElementById("filter-track").value = "";
  document.getElementById("filter-source").value = "";
  document.getElementById("filter-bottleneck").value = "";
  document.getElementById("sort-by").value = "score";
  document.getElementById("only-bridges").checked = false;
  document.getElementById("only-evaluated").checked = false;
  syncClearFiltersButton();
  if (reload) loadRadar();
}

async function loadRadar() {
  syncClearFiltersButton();
  const params = new URLSearchParams();
  const q = document.getElementById("search-input").value.trim();
  const track = document.getElementById("filter-track").value;
  const source = document.getElementById("filter-source").value;
  const bn = document.getElementById("filter-bottleneck").value;
  const sortBy = document.getElementById("sort-by").value;
  if (q) params.set("q", q);
  if (track) params.set("track", track);
  if (source) params.set("source", source);
  if (bn) params.set("bottleneck_id", bn);
  if (document.getElementById("only-bridges").checked) params.set("only_bridges", "true");
  if (document.getElementById("only-evaluated").checked) params.set("only_evaluated", "true");
  params.set("sort_by", sortBy);

  const root = document.getElementById("radar-list");
  const countEl = document.getElementById("radar-count");
  if (!root.children.length) {
    root.innerHTML = renderSkeletonCards(3);
  }

  try {
    const data = await api(`/api/items?${params.toString()}`);
    countEl.textContent = `Showing ${data.items.length} artifact${data.items.length === 1 ? "" : "s"}`;
    if (!data.items.length) {
      root.innerHTML = wayfinderEmpty(
        "No artifacts match the active filters.",
        "uv run radar ingest && uv run radar match",
        { label: "Run Ingest & Match", action: "ingest_and_match", params: {} }
      );
      wireCopyButtons(root);
      return;
    }

    root.innerHTML = data.items
      .map((it) => {
        const dis = it.disagreement;
        const priority =
          dis && dis.disagreement_score >= 3.0
            ? "disagreement"
            : it.is_cross_domain_bridge
              ? "bridge"
              : it.track === "direct"
                ? "direct"
                : "cross";

        const trackBadge =
          it.track === "direct"
            ? `<span class="badge direct">Track A</span>`
            : `<span class="badge cross">Track B</span>`;
        const bridgeBadge = it.is_cross_domain_bridge ? `<span class="badge bridge">Bridge</span>` : "";
        const codeBadge = it.code_url ? `<span class="badge ok">Code</span>` : "";

        let signalHtml = "";
        if (dis) {
          const composite = ((Number(dis.mean_relevance || 0) + Number(dis.mean_transfer || 0)) / 2).toFixed(1);
          const pct = Math.min(100, Math.max(0, Math.round((Number(composite) / 10) * 100)));
          const barClass = dis.disagreement_score >= 3.0 ? "warn" : it.is_cross_domain_bridge ? "bridge" : "ok";
          signalHtml = `
            <div>
              <div class="signal-header">
                <span class="signal-label">AI Signal</span>
                <span class="badge ai">Jury (${dis.juror_count})</span>
              </div>
              <div class="signal-score">${composite}<span class="signal-unit">/10</span></div>
            </div>
            <div class="signal-bar-track" aria-hidden="true">
              <div class="signal-bar-fill ${barClass}" style="width:${pct}%"></div>
            </div>
            <div class="signal-sub">Rel ${dis.mean_relevance} &middot; Trans ${dis.mean_transfer}</div>
            <div class="signal-flags">
              ${
                dis.disagreement_score >= 3.0
                  ? `<span class="badge warn">Spread ${dis.max_score_spread}</span>`
                  : `<span class="badge ok">Aligned</span>`
              }
              ${dis.has_unverified_quotes ? `<span class="badge danger">Quote Flag</span>` : ""}
            </div>
          `;
        } else {
          const pct = Math.min(100, Math.max(0, Math.round((it.top_match_score || 0) * 100)));
          signalHtml = `
            <div>
              <div class="signal-header">
                <span class="signal-label">Det. Match</span>
                <span class="badge det">No LLM</span>
              </div>
              <div class="signal-score">${pct}<span class="signal-unit">%</span></div>
            </div>
            <div class="signal-bar-track" aria-hidden="true">
              <div class="signal-bar-fill ${it.is_cross_domain_bridge ? "bridge" : ""}" style="width:${pct}%"></div>
            </div>
            <div class="signal-sub">${it.bottleneck_matches.length} bottleneck hit${it.bottleneck_matches.length === 1 ? "" : "s"}</div>
          `;
        }

        const chips = it.bottleneck_matches
          .slice(0, 3)
          .map((m) => {
            const bName = state.bottlenecks[m.bottleneck_id]?.name || m.bottleneck_id;
            const prims = m.matched_primitives
              .slice(0, 3)
              .map((p) => `<span class="chip prim">${esc(p)}</span>`)
              .join("");
            return `<span class="chip">${esc(bName)} (${(m.score * 100).toFixed(0)}%)</span>${prims}`;
          })
          .join("");

        return `
          <button type="button" class="card" data-id="${esc(it.id)}" data-priority="${priority}">
            <div class="card-main">
              <div class="card-eyebrow">
                <span class="badge">${esc(it.source)}</span>
                ${trackBadge}
                ${bridgeBadge}
                ${codeBadge}
                <span class="card-date">${esc((it.published_at || "").slice(0, 10))}</span>
              </div>
              <span class="card-title">${esc(it.title)}</span>
              <div class="card-meta mono">
                <span>${esc(it.authors.slice(0, 3).join(", "))}${it.authors.length > 3 ? " et al." : ""}</span>
                ${it.categories?.length ? `<span>${esc(it.categories.slice(0, 3).join(", "))}</span>` : ""}
              </div>
              <p class="card-abstract clamp-2">${esc(it.abstract)}</p>
              ${chips ? `<div class="chips">${chips}</div>` : ""}
            </div>
            <div class="card-signal-col">
              ${signalHtml}
            </div>
          </button>
        `;
      })
      .join("");

    root.querySelectorAll(".card").forEach((el) => {
      el.addEventListener("click", () => openItemModal(el.dataset.id, el));
    });
  } catch (err) {
    root.innerHTML = `<div class="empty-state">Failed to load radar items: <code>${esc(err.message)}</code></div>`;
  }
}

function renderVerdictBox(v) {
  const quoteBadge =
    v.unverified_quote_count === 0 && v.claims.length > 0
      ? `<span class="badge ok">100% Quotes Verified</span>`
      : `<span class="badge danger">${v.unverified_quote_count} Unverified</span>`;

  const claimsHtml = (v.claims || [])
    .map(
      (c) => `
      <div class="claim-item ${c.verified ? "" : "unverified"}">
        <div><strong>${c.verified ? "VERIFIED" : "UNVERIFIED"}</strong> <span class="mono">(${Math.round(c.match_ratio * 100)}%)</span>: ${esc(c.claim)}</div>
        <div class="claim-quote">"${esc(c.verbatim_quote)}"</div>
      </div>`
    )
    .join("");

  return `
    <div class="verdict-box" data-family="${esc(v.model_family)}">
      <div class="verdict-head">
        <div>
          <strong>${esc(v.juror_name)}</strong>
          <div class="muted mono">${esc(v.model_family)} &middot; ${esc(v.origin)}</div>
        </div>
        ${quoteBadge}
      </div>
      <div class="score-row">
        <span class="score-pill">Robotics ${v.robotics_relevance_score}/10</span>
        <span class="score-pill">Transfer ${v.transfer_potential_score}/10</span>
        <span class="score-pill">Novelty ${v.novelty_score}/10</span>
        <span class="score-pill">Action ${v.actionability_score}/10</span>
      </div>
      <p class="prose-copy mb-2">${esc(v.summary)}</p>
      <p class="meta-line"><strong>Core primitive:</strong> ${esc(v.core_primitive)}</p>
      <p class="meta-line"><strong>Bridge hypothesis:</strong> ${esc(v.bridge_hypothesis)}</p>
      <p class="meta-line"><strong>Hardware:</strong> ${esc(v.embodiment_and_hardware)} &middot; <strong>Compute/Data:</strong> ${esc(v.compute_and_data)}</p>
      ${claimsHtml ? `<div class="mt-3"><span class="section-mini-label">Quote-Anchored Claims</span>${claimsHtml}</div>` : ""}
      ${
        v.limitations?.length
          ? `<div class="mt-3"><span class="section-mini-label">Limitations</span><ul class="detail-list muted-list">${v.limitations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
          : ""
      }
      ${
        v.skeptic_flags?.length
          ? `<div class="mt-3"><span class="section-mini-label text-warn">Skeptic Flags</span><ul class="detail-list warn-list">${v.skeptic_flags.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
          : ""
      }
    </div>
  `;
}

function renderDivergenceMatrix(verdicts, familyIndexMap) {
  if (!verdicts || !verdicts.length) return "";

  const legendItems = verdicts
    .map((v) => {
      const famIdx = familyIndexMap.get(v.model_family) ?? 0;
      const shape = FAMILY_SHAPES[famIdx % FAMILY_SHAPES.length];
      return `
        <span class="legend-item">
          <span class="fam-${famIdx % 4}" aria-hidden="true">${shape}</span>
          <span>${esc(v.juror_name)}</span>
        </span>`;
    })
    .join("");

  const rowsHtml = DIVERGENCE_DIMS.map((dim) => {
    const pts = verdicts
      .map((v) => ({
        juror: v.juror_name,
        family: v.model_family,
        famIdx: familyIndexMap.get(v.model_family) ?? 0,
        score: Number(v[dim.key]),
      }))
      .filter((p) => !Number.isNaN(p.score));

    if (!pts.length) return "";
    const scores = pts.map((p) => p.score);
    const minVal = Math.min(...scores);
    const maxVal = Math.max(...scores);
    const spread = Number((maxVal - minVal).toFixed(1));
    const isHigh = spread >= 3;

    const rangeLeft = Math.max(0, Math.min(100, (minVal / 10) * 100));
    const rangeWidth = Math.max(0, Math.min(100 - rangeLeft, ((maxVal - minVal) / 10) * 100));

    const dotsHtml = pts
      .map((p) => {
        const leftPct = Math.max(0, Math.min(100, (p.score / 10) * 100));
        const shape = FAMILY_SHAPES[p.famIdx % FAMILY_SHAPES.length];
        const tooltip = `${p.juror}: ${p.score}/10`;
        return `
          <button
            type="button"
            class="dumbbell-dot fam-${p.famIdx % 4}"
            style="left:${leftPct}%"
            data-tooltip="${esc(tooltip)}"
            aria-label="${esc(dim.label)} — ${esc(tooltip)}"
          >${shape}</button>`;
      })
      .join("");

    return `
      <div class="divergence-row">
        <span class="div-dim-label">${esc(dim.label)}</span>
        <div class="div-track-wrap">
          <div class="div-track">
            <span class="div-tick" style="left:25%" aria-hidden="true"></span>
            <span class="div-tick" style="left:50%" aria-hidden="true"></span>
            <span class="div-tick" style="left:75%" aria-hidden="true"></span>
            <span class="div-range ${isHigh ? "spread-high" : ""}" style="left:${rangeLeft}%;width:${rangeWidth}%" aria-hidden="true"></span>
            ${dotsHtml}
          </div>
        </div>
        <span class="div-spread-val ${isHigh ? "spread-high" : ""}" title="Spread across jurors (${minVal}–${maxVal})">&Delta;${spread}</span>
      </div>`;
  }).join("");

  return `
    <div class="divergence-matrix" role="region" aria-label="Multi-juror score divergence matrix">
      <div class="divergence-head">
        <span class="section-mini-label mb-0">Juror Divergence Matrix (0–10 Scale)</span>
        <div class="divergence-legend">${legendItems}</div>
      </div>
      <div class="divergence-rows">${rowsHtml}</div>
      <div class="div-axis" aria-hidden="true">
        <span></span>
        <div class="div-axis-labels">
          <span>0</span><span>2.5</span><span>5.0</span><span>7.5</span><span>10</span>
        </div>
        <span></span>
      </div>
    </div>`;
}

async function openItemModal(itemId, openerEl) {
  state.lastFocusedBeforeDialog = openerEl || document.activeElement;
  state.currentModalItemId = itemId;
  const dialog = document.getElementById("detail-modal");
  const data = await api(`/api/items/${encodeURIComponent(itemId)}`);
  const it = data.item;

  document.getElementById("modal-id-pill").textContent = `${it.id} · SHA256:${(it.content_hash || "").slice(0, 12)}`;
  document.getElementById("modal-title").textContent = it.title;

  const highlightedAbstract = highlightVerifiedQuotes(it.abstract, data.verdicts);
  const verdictsHtml = data.verdicts.length
    ? `<div class="panel-head mt-5">
         <h2>Blind Juror Verdicts (${data.verdicts.length})</h2>
         <span class="badge ai">AI-Evaluated &middot; Verified quotes highlighted above</span>
       </div>
       <div class="verdict-grid">${data.verdicts.map(renderVerdictBox).join("")}</div>`
    : `<div class="mt-4">${wayfinderEmpty("Not evaluated by the multi-model jury yet.", "uv run radar jury --limit 6", { label: "Run Blind Jury (6)", action: "jury", params: { limit: 6 } })}</div>`;

  const primaryUrl = safeHttpUrl(it.url);
  const pdfUrl = safeHttpUrl(it.pdf_url);
  const codeUrl = safeHttpUrl(it.code_url);

  const body = document.getElementById("modal-body");
  body.innerHTML = `
    <div class="badges mb-3">
      <span class="badge">${esc(it.source)}</span>
      <span class="badge ${it.track === "direct" ? "direct" : "cross"}">${esc(it.track)}</span>
      <span class="badge det">Deterministic Provenance</span>
      ${primaryUrl ? `<a class="badge" href="${esc(primaryUrl)}" target="_blank" rel="noopener noreferrer">Primary Source &nearr;</a>` : ""}
      ${pdfUrl ? `<a class="badge" href="${esc(pdfUrl)}" target="_blank" rel="noopener noreferrer">PDF &nearr;</a>` : ""}
      ${codeUrl ? `<a class="badge ok" href="${esc(codeUrl)}" target="_blank" rel="noopener noreferrer">Code Repo &nearr;</a>` : ""}
    </div>
    <div class="raw-abstract-box">
      <div class="panel-head mb-0">
        <span class="section-mini-label mb-0">Verbatim Stored Abstract</span>
        <span class="muted">Highlighted spans = verified verbatim quotes cited by jurors</span>
      </div>
      <p>${highlightedAbstract}</p>
    </div>
    ${verdictsHtml}
  `;
  wireCopyButtons(body);
  if (!dialog.open) dialog.showModal();
  document.getElementById("modal-close-btn").focus();
}

async function loadDisagreements() {
  const root = document.getElementById("disagreement-list");
  const tuners = document.getElementById("disagreement-tuners");
  if (!root.children.length) {
    root.innerHTML = renderSkeletonCards(2);
  }

  const data = await api("/api/disagreements");
  if (!data.items.length) {
    tuners.innerHTML = "";
    root.innerHTML = wayfinderEmpty(
      "No blind jury verdicts recorded yet.",
      "uv run radar jury --limit 6",
      { label: "Run Blind Jury (6)", action: "jury", params: { limit: 6 } }
    );
    wireCopyButtons(root);
    return;
  }

  const families = [...new Set(data.items.flatMap((it) => it.verdicts.map((v) => v.model_family)))];
  const familyIndexMap = new Map(families.map((fam, idx) => [fam, idx]));

  tuners.innerHTML =
    `<span class="muted mono">Filter family:</span>` +
    [`all`, ...families]
      .map((fam) => {
        const prefix = fam === "all" ? "" : `<span class="fam-${(familyIndexMap.get(fam) ?? 0) % 4}" aria-hidden="true">${FAMILY_SHAPES[(familyIndexMap.get(fam) ?? 0) % FAMILY_SHAPES.length]}</span> `;
        return `<button type="button" class="tuner-btn ${state.disagreementFamilyFilter === fam ? "active" : ""}" data-fam="${esc(fam)}">${prefix}${fam === "all" ? "All Families (Side-by-Side)" : esc(fam)}</button>`;
      })
      .join("");
  tuners.querySelectorAll(".tuner-btn").forEach((b) => {
    b.addEventListener("click", () => {
      state.disagreementFamilyFilter = b.dataset.fam;
      loadDisagreements();
    });
  });

  root.innerHTML = data.items
    .map((it) => {
      const d = it.disagreement;
      const filteredVerdicts =
        state.disagreementFamilyFilter === "all"
          ? it.verdicts
          : it.verdicts.filter((v) => v.model_family === state.disagreementFamilyFilter);
      const matrixHtml = renderDivergenceMatrix(filteredVerdicts, familyIndexMap);

      return `
        <article class="arena-card">
          <div class="card-top">
            <div class="card-title"><a href="#" data-open-id="${esc(it.id)}">${esc(it.title)}</a></div>
            <div class="badges">
              <span class="badge warn">Disagreement ${d.disagreement_score}/10</span>
              <span class="badge">Spread ${d.max_score_spread} pts</span>
              <span class="badge">${d.family_count} families</span>
              ${d.has_unverified_quotes ? `<span class="badge danger">Quote Flag</span>` : `<span class="badge ok">All Quotes Verified</span>`}
              <button type="button" class="btn-secondary btn-compact" data-council-item="${esc(it.id)}">
                <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true"><circle cx="12" cy="7" r="3"/><circle cx="6" cy="17" r="3"/><circle cx="18" cy="17" r="3"/><path d="M9.5 9.5 7.5 14.5M14.5 9.5l2 5M9 17h6"/></svg>
                Run 3-Stage Council
              </button>
            </div>
          </div>
          ${d.reasons?.length ? `<ul class="detail-list warn-list mt-2">${d.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
          ${matrixHtml}
          <div class="verdict-grid">${filteredVerdicts.map(renderVerdictBox).join("")}</div>
        </article>
      `;
    })
    .join("");

  root.querySelectorAll("[data-open-id]").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      openItemModal(a.dataset.openId, a);
    });
  });

  root.querySelectorAll("[data-council-item]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      startJob("council_item", { item_id: btn.dataset.councilItem, chairmen: 2 }, btn);
    });
  });
}

async function loadCouncil() {
  const lbRoot = document.getElementById("council-leaderboard");
  const sessRoot = document.getElementById("council-sessions");
  if (!sessRoot.children.length) {
    sessRoot.innerHTML = renderSkeletonCards(2);
  }

  const data = await api("/api/council");
  if (!data.leaderboard.length) {
    lbRoot.innerHTML = `<p class="muted">No council peer-review rankings yet. Run <code>uv run radar council --top-disagreed 1 --chairmen 2</code> or <code>uv run radar council-strategy --chairmen 2</code>.</p>`;
  } else {
    const maxRank = Math.max(3, ...data.leaderboard.map((r) => Number(r.avg_peer_rank || 1)));
    lbRoot.innerHTML = `
      <div class="table-scroll">
        <table class="council-table">
          <thead>
            <tr>
              <th>Model / Juror</th>
              <th>Family</th>
              <th>Avg Peer Rank (1.0 best)</th>
              <th class="num-col">#1 Wins</th>
              <th>Self-Rank-#1 Bias</th>
              <th class="num-col">Stage 1 Quote Verification</th>
            </tr>
          </thead>
          <tbody>
            ${data.leaderboard
              .map((r) => {
                const rankScore =
                  r.avg_peer_rank != null
                    ? Math.max(15, Math.min(100, Math.round(((maxRank + 1 - Number(r.avg_peer_rank)) / maxRank) * 100)))
                    : 0;
                const selfPct = r.self_preference_rate != null ? Math.round(r.self_preference_rate * 100) : null;
                const selfBiasCell =
                  selfPct == null
                    ? "—"
                    : selfPct >= 50
                      ? `<span class="badge warn" title="High self-preference bias detected">! ${selfPct}% Self-Bias</span>`
                      : `<span class="badge ok">${selfPct}%</span>`;
                return `
                  <tr>
                    <td><strong>${esc(r.juror_name)}</strong></td>
                    <td><span class="badge">${esc(r.model_family)}</span></td>
                    <td class="mono">
                      <span class="rank-cell-wrap">
                        <strong>${r.avg_peer_rank ?? "—"}</strong>
                        ${
                          r.avg_peer_rank != null
                            ? `<span class="mini-bar-track" aria-hidden="true"><span class="mini-bar-fill" style="width:${rankScore}%"></span></span>`
                            : ""
                        }
                        <span class="muted">(${r.sessions_reviewed} runs)</span>
                      </span>
                    </td>
                    <td class="mono num-col">${r.first_place_wins}</td>
                    <td class="mono">${selfBiasCell}</td>
                    <td class="num-col">${r.avg_quote_verification_rate != null ? `<span class="badge ok">${Math.round(r.avg_quote_verification_rate * 100)}%</span>` : "—"}</td>
                  </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  if (!data.sessions.length) {
    sessRoot.innerHTML = wayfinderEmpty(
      "No 3-stage LLM Council sessions recorded yet.",
      "uv run radar council --top-disagreed 1 --chairmen 2",
      { label: "Run Paper Council (Top Disagreed)", action: "council_top", params: { top_disagreed: 1, chairmen: 2 } }
    );
    wireCopyButtons(sessRoot);
    return;
  }

  sessRoot.innerHTML = data.sessions
    .map((s) => {
      const maxBorda = Math.max(1, ...s.peer_ranking.map((r) => Number(r.borda_points || 0)));
      const rankRows = s.peer_ranking
        .map((r) => {
          const bordaPct = Math.round(((Number(r.borda_points || 0)) / maxBorda) * 100);
          return `
            <tr>
              <td class="mono">#${r.position}</td>
              <td><code>${esc(r.label)}</code> &rarr; <strong>${esc(r.juror_name)}</strong></td>
              <td><span class="badge">${esc(r.model_family)}</span></td>
              <td class="mono num-col">${r.avg_rank}</td>
              <td class="mono num-col">
                <span class="rank-cell-wrap">
                  <span>${r.borda_points}</span>
                  <span class="mini-bar-track" aria-hidden="true"><span class="mini-bar-fill" style="width:${bordaPct}%"></span></span>
                </span>
              </td>
            </tr>`;
        })
        .join("");

      const peerCards = s.peer_reviews
        .map((pr) => {
          const rankLabels = pr.ranking
            .map((lbl, i) => `#${i + 1} ${esc(lbl)} (${esc(s.label_map[lbl]?.juror_name || lbl)})`)
            .join(" &rarr; ");
          const critiques = Object.entries(pr.reviews || {})
            .map(([lbl, rev]) => {
              const who = s.label_map[lbl]?.juror_name || lbl;
              return `
                <div class="opp-box">
                  <strong>${esc(lbl)}</strong> <span class="muted">(${esc(who)})</span>
                  <div class="meta-line"><strong>Strengths:</strong> ${esc(rev.strengths)}</div>
                  <div class="meta-line warn-line"><strong>Blind spots / errors:</strong> ${esc(rev.blind_spots_or_errors)}</div>
                </div>`;
            })
            .join("");
          return `
            <div class="verdict-box">
              <div class="verdict-head">
                <div><strong>Reviewer: ${esc(pr.reviewer_name)}</strong><div class="muted mono">${esc(pr.reviewer_family)}</div></div>
                ${pr.self_ranked_first ? `<span class="badge warn">Ranked Self #1</span>` : `<span class="badge ok">Ranked Peer #1</span>`}
              </div>
              <div class="meta-line mb-2"><strong>Ranking:</strong> ${rankLabels}</div>
              <p class="prose-copy">${esc(pr.rationale)}</p>
              ${critiques}
            </div>`;
        })
        .join("");

      const chairmanCards = s.syntheses
        .map((syn) => {
          const body = syn.synthesis;
          if (s.target_type === "item") {
            const claimsHtml = (body.claims || [])
              .map(
                (c) => `
                <div class="claim-item ${c.verified ? "" : "unverified"}">
                  <div><strong>${c.verified ? "VERIFIED" : "UNVERIFIED"}</strong> <span class="mono">(${Math.round(c.match_ratio * 100)}%)</span>: ${esc(c.claim)}</div>
                  <div class="claim-quote">"${esc(c.verbatim_quote)}"</div>
                </div>`
              )
              .join("");
            const sc = body.calibrated_scores || {};
            return `
              <div class="verdict-box">
                <div class="verdict-head">
                  <div><strong>Chairman: ${esc(syn.chairman_name)}</strong><div class="muted mono">${esc(syn.chairman_family)}</div></div>
                  <div class="badges">
                    <span class="action-pill">${esc(body.recommended_action || "review")}</span>
                    <span class="badge ${syn.unverified_count === 0 ? "ok" : "danger"}">Quotes ${Math.round(syn.verification_rate * 100)}%</span>
                  </div>
                </div>
                <div class="score-row">
                  <span class="score-pill">Robotics ${esc(sc.robotics_relevance ?? "—")}/10</span>
                  <span class="score-pill">Transfer ${esc(sc.transfer_potential ?? "—")}/10</span>
                  <span class="score-pill">Novelty ${esc(sc.novelty ?? "—")}/10</span>
                  <span class="score-pill">Action ${esc(sc.actionability ?? "—")}/10</span>
                </div>
                <p class="prose-copy mb-2">${esc(body.consensus_summary)}</p>
                <p class="meta-line"><strong>Next step:</strong> ${esc(body.recommended_next_step)}</p>
                ${
                  body.adjudicated_disagreements?.length
                    ? `<div class="mt-3"><span class="section-mini-label">Adjudicated Disagreements</span><ul class="detail-list">${body.adjudicated_disagreements.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
                    : ""
                }
                ${
                  body.unresolved_uncertainties?.length
                    ? `<div class="mt-3"><span class="section-mini-label text-warn">Still Unresolved (Needs Full PDF/Code)</span><ul class="detail-list warn-list">${body.unresolved_uncertainties.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
                    : ""
                }
                ${claimsHtml ? `<div class="mt-3"><span class="section-mini-label">Verified Evidence Quotes</span>${claimsHtml}</div>` : ""}
              </div>`;
          }

          const betsHtml = (body.adjudicated_bets || [])
            .map(
              (b) => `
              <div class="opp-box">
                <div class="split-between">
                  <strong>${esc(b.title)}</strong>
                  <span class="action-pill">${esc(b.priority || "P1")}</span>
                </div>
                <div class="meta-line"><strong>Council adjudication:</strong> ${esc(b.why_council_converged_or_split)}</div>
                <div class="meta-line"><strong>30-day experiment:</strong> ${esc(b.first_30_day_experiment)}</div>
                <div class="chips">${(b.cited_item_ids || []).map((id) => `<span class="chip">${esc(id)}</span>`).join("")}</div>
              </div>`
            )
            .join("");

          const cd = body.highest_leverage_cross_domain_transfer || {};
          return `
            <div class="verdict-box">
              <div class="verdict-head">
                <div><strong>Chairman: ${esc(syn.chairman_name)}</strong><div class="muted mono">${esc(syn.chairman_family)}</div></div>
                <span class="badge ${syn.unverified_count === 0 ? "ok" : "warn"}">Citations ${Math.round(syn.verification_rate * 100)}%</span>
              </div>
              <p class="prose-copy">${esc(body.council_thesis)}</p>
              ${betsHtml}
              ${
                cd.primitive
                  ? `<div class="opp-box"><strong>Top Cross-Domain Transfer: ${esc(cd.primitive)}</strong><div class="meta-line">${esc(cd.why_now)}</div><div class="chips">${(cd.cited_item_ids || []).map((id) => `<span class="chip prim">${esc(id)}</span>`).join("")}</div></div>`
                  : ""
              }
              ${
                body.dissenting_views_preserved?.length
                  ? `<div class="mt-3"><span class="section-mini-label text-warn">Dissenting Risks Preserved</span><ul class="detail-list warn-list">${body.dissenting_views_preserved.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
                  : ""
              }
              ${
                body.traps_to_avoid?.length
                  ? `<div class="mt-3"><span class="section-mini-label text-danger">Traps to Avoid</span><ul class="detail-list muted-list">${body.traps_to_avoid.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
                  : ""
              }
            </div>`;
        })
        .join("");

      const stage1Count = s.stage1_verdicts?.length || Object.keys(s.label_map || {}).length;
      const stage1Html =
        s.target_type === "item" && s.stage1_verdicts?.length
          ? `<div class="verdict-grid">${s.stage1_verdicts.map(renderVerdictBox).join("")}</div>`
          : `<p class="muted">Inspect all Stage 1 blind strategic briefs side-by-side in the <strong>Resource Strategy</strong> view.</p>`;

      return `
        <article class="arena-card">
          <div class="card-top">
            <div class="card-title">${esc(s.title)}</div>
            <div class="badges">
              <span class="badge ${s.target_type === "strategy" ? "bridge" : "direct"}">${s.target_type === "strategy" ? "Strategy Council" : "Paper Council"}</span>
              <span class="badge">${s.peer_reviews.length} peer reviewers</span>
              <span class="badge ok">${s.syntheses.length} chairmen</span>
            </div>
          </div>
          <div class="stage-tabs" role="tablist" aria-label="3-Stage Council Protocol">
            <button type="button" class="stage-btn" data-pane="s1" role="tab" aria-selected="false">
              <span class="stage-num">01</span>
              <span>Blind Takes</span>
              <span class="stage-count">${stage1Count}</span>
            </button>
            <span class="stage-arrow" aria-hidden="true">&rarr;</span>
            <button type="button" class="stage-btn" data-pane="s2" role="tab" aria-selected="false">
              <span class="stage-num">02</span>
              <span>Anonymized Peer Review</span>
              <span class="stage-count">${s.peer_reviews.length}</span>
            </button>
            <span class="stage-arrow" aria-hidden="true">&rarr;</span>
            <button type="button" class="stage-btn active" data-pane="s3" role="tab" aria-selected="true">
              <span class="stage-num">03</span>
              <span>Chairman Adjudication</span>
              <span class="stage-count">${s.syntheses.length}</span>
            </button>
          </div>
          <div class="stage-pane active" data-pane="s3"><div class="verdict-grid">${chairmanCards}</div></div>
          <div class="stage-pane" data-pane="s2">
            <div class="table-scroll mb-4">
              <table class="council-table">
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>De-anonymized Identity</th>
                    <th>Family</th>
                    <th class="num-col">Avg Rank</th>
                    <th class="num-col">Borda</th>
                  </tr>
                </thead>
                <tbody>${rankRows}</tbody>
              </table>
            </div>
            <div class="verdict-grid">${peerCards}</div>
          </div>
          <div class="stage-pane" data-pane="s1">${stage1Html}</div>
        </article>`;
    })
    .join("");

  sessRoot.querySelectorAll(".arena-card").forEach((card) => {
    card.querySelectorAll(".stage-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        card.querySelectorAll(".stage-btn").forEach((b) => {
          b.classList.remove("active");
          b.setAttribute("aria-selected", "false");
        });
        card.querySelectorAll(".stage-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        btn.setAttribute("aria-selected", "true");
        card.querySelector(`.stage-pane[data-pane="${btn.dataset.pane}"]`).classList.add("active");
      });
    });
  });
}

async function loadBridges() {
  const data = await api("/api/bridges");
  const root = document.getElementById("bridges-grid");
  root.innerHTML = data.bottlenecks
    .map((bn) => {
      const rows = bn.bridges.length
        ? bn.bridges
            .map(
              (b) => `
              <button type="button" class="bridge-row" data-id="${esc(b.item.id)}">
                <div>
                  <div class="bridge-row-title">${esc(b.item.title)}</div>
                  <div class="muted mono mt-1">${esc(b.item.source)} &middot; ${esc(b.item.categories.slice(0, 3).join(", "))}</div>
                  <div class="chips mt-2">
                    ${b.matched_primitives.map((p) => `<span class="chip prim">${esc(p)}</span>`).join("")}
                  </div>
                </div>
                <div class="bridge-signal">
                  <span class="badge bridge">${(b.score * 100).toFixed(0)}%</span>
                  <span class="muted mono">match</span>
                </div>
              </button>`
            )
            .join("")
        : `<p class="muted">No cross-domain bridges matched for this bottleneck yet.</p>`;

      return `
        <section class="panel">
          <div class="panel-head">
            <h2>${esc(bn.name)}</h2>
            <span class="badge det">${bn.bridges.length} bridges</span>
          </div>
          <p class="muted mb-2">${esc(bn.why_it_matters)}</p>
          ${rows}
        </section>`;
    })
    .join("");

  root.querySelectorAll(".bridge-row").forEach((el) => {
    el.addEventListener("click", () => openItemModal(el.dataset.id, el));
  });
}

function renderStackedLegend() {
  return `
    <div class="chart-legend" aria-label="Chart legend">
      <span class="legend-item"><span class="swatch swatch-direct" aria-hidden="true"></span>Track A: Direct</span>
      <span class="legend-item"><span class="swatch swatch-bridge" aria-hidden="true"></span>Track B: Cross-Domain</span>
    </div>`;
}

async function loadTrends() {
  const data = await api("/api/trends");
  const bns = data.trends.bottleneck_counts;
  const maxBn = Math.max(1, ...bns.map((b) => b.match_count));
  const bnEl = document.getElementById("trend-bottlenecks");
  bnEl.innerHTML = bns.length
    ? renderStackedLegend() +
      bns
        .map((b) => {
          const name = state.bottlenecks[b.bottleneck_id]?.name || b.bottleneck_id;
          const directCount = Math.max(0, b.match_count - b.bridge_count);
          const directPct = (directCount / maxBn) * 100;
          const bridgePct = (b.bridge_count / maxBn) * 100;
          return `
            <div class="bar-row" role="group" aria-label="${esc(name)}: ${b.match_count} total, ${directCount} Track A direct, ${b.bridge_count} Track B cross-domain">
              <div class="bar-label">
                <span>${esc(name)}</span>
                <span class="mono">${b.match_count} total <span class="muted">(${directCount} A &middot; ${b.bridge_count} B)</span></span>
              </div>
              <div class="bar-track-stacked" aria-hidden="true">
                ${directCount > 0 ? `<div class="bar-seg-direct" style="width:${directPct}%" title="Track A Direct: ${directCount}"></div>` : ""}
                ${b.bridge_count > 0 ? `<div class="bar-seg-bridge" style="width:${bridgePct}%" title="Track B Cross-Domain: ${b.bridge_count}"></div>` : ""}
              </div>
            </div>`;
        })
        .join("")
    : wayfinderEmpty("No bottleneck matches recorded yet.", "uv run radar match", {
        label: "Run Match",
        action: "match",
        params: {},
      });
  wireCopyButtons(bnEl);

  const vols = data.trends.daily_volume;
  const maxVol = Math.max(1, ...vols.map((v) => v.total));
  document.getElementById("trend-volume").innerHTML = vols.length
    ? renderStackedLegend() +
      vols
        .map((v) => {
          const directPct = (v.direct_count / maxVol) * 100;
          const crossPct = (v.cross_domain_count / maxVol) * 100;
          return `
          <div class="bar-row" role="group" aria-label="${esc(v.day)}: ${v.total} total, ${v.direct_count} Track A direct, ${v.cross_domain_count} Track B cross-domain">
            <div class="bar-label">
              <span class="mono">${esc(v.day)}</span>
              <span class="mono">${v.total} <span class="muted">(${v.direct_count} A &middot; ${v.cross_domain_count} B)</span></span>
            </div>
            <div class="bar-track-stacked" aria-hidden="true">
              ${v.direct_count > 0 ? `<div class="bar-seg-direct" style="width:${directPct}%" title="Track A Direct: ${v.direct_count}"></div>` : ""}
              ${v.cross_domain_count > 0 ? `<div class="bar-seg-bridge" style="width:${crossPct}%" title="Track B Cross-Domain: ${v.cross_domain_count}"></div>` : ""}
            </div>
          </div>`;
        })
        .join("")
    : `<p class="muted">No ingestion volume data yet.</p>`;

  const renderAuditList = (items) =>
    items.length
      ? items
          .map(
            (it) => `
            <button type="button" class="bridge-row audit-row" data-id="${esc(it.id)}">
              <div>
                <div class="bridge-row-title">${esc(it.title)}</div>
                <div class="muted mono mt-1">${esc(it.source)} &middot; ${esc(it.track)} &middot; ${esc((it.published_at || "").slice(0, 10))}</div>
              </div>
              <span class="badge">${esc(it.track === "direct" ? "Track A" : "Track B")}</span>
            </button>`
          )
          .join("")
      : `<p class="muted">None in this audit bucket.</p>`;

  const lowRoot = document.getElementById("audit-low-scored");
  const unmRoot = document.getElementById("audit-unmatched");
  lowRoot.innerHTML = renderAuditList(data.recall_audit.low_scored_by_jury);
  unmRoot.innerHTML = renderAuditList(data.recall_audit.unmatched_by_primitives);
  [lowRoot, unmRoot].forEach((r) =>
    r.querySelectorAll(".bridge-row").forEach((el) =>
      el.addEventListener("click", () => openItemModal(el.dataset.id, el))
    )
  );
}

async function loadStrategy() {
  const data = await api("/api/strategy");
  document.getElementById("profile-editor").value = data.profile_yaml;
  const root = document.getElementById("briefs-grid");
  if (!data.briefs.length) {
    root.innerHTML = wayfinderEmpty("No blind strategic briefs generated yet.", "uv run radar strategy --days 14", {
      label: "Generate Blind Briefs (14d)",
      action: "strategy",
      params: { days: 14 },
    });
    wireCopyButtons(root);
    return;
  }
  root.innerHTML = data.briefs
    .map((b) => {
      const br = b.brief;
      const opps = (br.top_opportunities || [])
        .map(
          (o) => `
          <div class="opp-box">
            <strong>${esc(o.title)}</strong>
            <div class="meta-line"><strong>Why now:</strong> ${esc(o.why_now)}</div>
            <div class="meta-line"><strong>Resource fit:</strong> ${esc(o.fit_for_our_resources)}</div>
            <div class="meta-line"><strong>30-day test:</strong> ${esc(o.first_30_day_experiment)}</div>
            <div class="meta-line warn-line"><strong>Risks:</strong> ${esc(o.risks_and_counterarguments)}</div>
            <div class="chips">${(o.cited_item_ids || []).map((id) => `<span class="chip">${esc(id)}</span>`).join("")}</div>
          </div>`
        )
        .join("");

      return `
        <article class="panel">
          <div class="verdict-head">
            <div>
              <h3 class="sub-heading">${esc(b.juror_name)}</h3>
              <div class="muted mono">${esc(b.model_family)} &middot; ${esc(b.period_label)}</div>
            </div>
            <span class="badge ${b.verified_citation_rate >= 0.9 ? "ok" : "warn"}">
              Citations ${Math.round(b.verified_citation_rate * 100)}%
            </span>
          </div>
          <p class="prose-copy">${esc(br.executive_thesis)}</p>
          ${opps}
          ${
            br.where_not_to_spend_resources?.length
              ? `<div class="mt-3"><span class="section-mini-label text-danger">Where NOT to Spend Resources</span><ul class="detail-list muted-list">${br.where_not_to_spend_resources.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
              : ""
          }
        </article>`;
    })
    .join("");
}

async function switchView(view) {
  state.activeView = view;
  const meta = VIEW_META[view] || VIEW_META.radar;
  document.getElementById("view-heading").textContent = meta.title;
  document.getElementById("view-sub").textContent = meta.sub;

  document.querySelectorAll("#nav-tabs .nav-item").forEach((btn) => {
    const active = btn.dataset.view === view;
    btn.classList.toggle("active", active);
    if (active) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("menu-toggle").setAttribute("aria-expanded", "false");

  announce(`Switched to ${meta.title}`);
  if (view === "radar") await loadRadar();
  if (view === "disagreement") await loadDisagreements();
  if (view === "council") await loadCouncil();
  if (view === "bridges") await loadBridges();
  if (view === "trends") await loadTrends();
  if (view === "strategy") await loadStrategy();
}

function setupEvents() {
  // Sync theme button with pre-paint theme
  applyTheme(document.documentElement.dataset.theme || "dark", false);

  document.getElementById("theme-toggle-btn").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    applyTheme(next, true);
    announce(`Switched to ${next === "light" ? "Research Paper Light" : "Obsidian Dark"} theme.`);
  });

  document.querySelectorAll("#nav-tabs .nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("menu-toggle").addEventListener("click", () => {
    const sb = document.getElementById("sidebar");
    const open = sb.classList.toggle("open");
    document.getElementById("menu-toggle").setAttribute("aria-expanded", String(open));
  });

  document.getElementById("refresh-btn").addEventListener("click", async () => {
    renderStats(await api("/api/stats"));
    await reloadActiveView();
    await refreshJobs();
  });

  // Topbar & Sidebar command buttons + Live Job Monitor toggle
  document.getElementById("topbar-ingest-match-btn").addEventListener("click", (e) => {
    startJob("ingest_and_match", {}, e.currentTarget);
  });

  document.getElementById("btn-check-models").addEventListener("click", (e) => {
    startJob("check_models", {}, e.currentTarget);
  });

  document.getElementById("jobs-toggle-btn").addEventListener("click", async () => {
    setJobsDrawerOpen(!state.jobsOpen);
    if (state.jobsOpen) await refreshJobs();
  });

  document.getElementById("jobs-close-btn").addEventListener("click", () => {
    setJobsDrawerOpen(false);
  });

  // Generic [data-run-action] buttons (Daily Radar strip)
  document.querySelectorAll("[data-run-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const action = btn.dataset.runAction;
      const params = action === "export_cursor_batch" ? { limit: 15 } : {};
      startJob(action, params, btn);
    });
  });

  // Daily Radar: Blind Jury with limit selector
  document.getElementById("btn-run-jury").addEventListener("click", (e) => {
    const limit = Number(document.getElementById("radar-jury-limit").value) || 6;
    startJob("jury", { limit }, e.currentTarget);
  });

  // Clear Filters button
  document.getElementById("clear-filters-btn").addEventListener("click", () => {
    resetRadarFilters(true);
    announce("Cleared all Daily Radar filters.");
  });

  // LLM Council action strip
  document.getElementById("btn-run-council-top").addEventListener("click", (e) => {
    const chairmen = Number(document.getElementById("council-chairmen").value) || 2;
    startJob("council_top", { top_disagreed: 1, chairmen }, e.currentTarget);
  });

  document.getElementById("btn-run-council-strategy").addEventListener("click", (e) => {
    const chairmen = Number(document.getElementById("council-chairmen").value) || 2;
    startJob("council_strategy", { chairmen }, e.currentTarget);
  });

  // Resource Strategy action strip
  document.getElementById("btn-run-strategy").addEventListener("click", (e) => {
    startJob("strategy", { days: 14 }, e.currentTarget);
  });

  document.getElementById("btn-run-strategy-council").addEventListener("click", (e) => {
    startJob("council_strategy", { chairmen: 2 }, e.currentTarget);
  });

  ["search-input", "filter-track", "filter-source", "filter-bottleneck", "sort-by", "only-bridges", "only-evaluated"].forEach(
    (id) => {
      const el = document.getElementById(id);
      el.addEventListener(id === "search-input" ? "input" : "change", loadRadar);
    }
  );

  // Native <dialog> close + focus restoration + item council button
  const dialog = document.getElementById("detail-modal");
  document.getElementById("modal-close-btn").addEventListener("click", () => dialog.close());
  document.getElementById("modal-run-council-btn").addEventListener("click", (e) => {
    if (!state.currentModalItemId) return;
    const itemId = state.currentModalItemId;
    dialog.close();
    startJob("council_item", { item_id: itemId, chairmen: 2 }, e.currentTarget);
  });
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    if (state.lastFocusedBeforeDialog && typeof state.lastFocusedBeforeDialog.focus === "function") {
      state.lastFocusedBeforeDialog.focus();
    }
  });

  // Keyboard navigation shortcuts (/, 1-7) when not typing in an input
  const VIEW_KEYS = ["radar", "disagreement", "council", "bridges", "trends", "strategy", "guide"];
  document.addEventListener("keydown", (e) => {
    if (dialog.open) return;
    const tag = document.activeElement?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.key === "/") {
      e.preventDefault();
      if (state.activeView !== "radar") switchView("radar");
      document.getElementById("search-input").focus();
    } else if (e.key >= "1" && e.key <= "7") {
      switchView(VIEW_KEYS[Number(e.key) - 1]);
    }
  });

  // Getting Started view: jump links & copy buttons
  const guideView = document.getElementById("view-guide");
  if (guideView) {
    wireCopyButtons(guideView);
    guideView.querySelectorAll("[data-jump-view]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.jumpView));
    });
  }

  // Profile editor with in-flight disabled guard
  document.getElementById("save-profile-btn").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const status = document.getElementById("profile-status");
    btn.disabled = true;
    btn.textContent = "Saving…";
    status.textContent = "";
    try {
      await api("/api/strategy/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ yaml_text: document.getElementById("profile-editor").value }),
      });
      status.textContent = "Saved to config/resource_profile.yaml";
      announce("Resource profile saved.");
    } catch (err) {
      status.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = "Save Profile";
    }
  });

  document.getElementById("x-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("x-submit-btn");
    const status = document.getElementById("x-status");
    btn.disabled = true;
    btn.textContent = "Ingesting…";
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/x-signals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      e.target.reset();
      status.textContent = "Ingested and matched against bottlenecks.";
      renderStats(await api("/api/stats"));
      announce("X signal ingested.");
    } catch (err) {
      status.textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = "Ingest X Signal";
    }
  });

  window.addEventListener("resize", updateScrollPadding);
}

(async function init() {
  setupEvents();
  updateScrollPadding();
  renderStats(await api("/api/stats"));
  await Promise.all([loadRadar(), refreshJobs()]);
})();
