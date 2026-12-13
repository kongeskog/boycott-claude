/* Scalable paginated searchable index table + lazy-loaded evidence inspector */
(function () {
  "use strict";

  const PAGE_SIZE = 100;
  let allLibraries = [];
  let librariesBySlug = {};
  let filteredRows = [];
  let currentPage = 1;
  let selectedSlug = null;
  const detailCache = new Map();

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatInt(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  function barColorForScore(score) {
    if (score >= 100) return "var(--data-clean)";
    if (score >= 85) return "var(--data-minimal)";
    if (score >= 60) return "var(--data-moderate)";
    if (score >= 30) return "var(--data-heavy)";
    return "var(--data-severe)";
  }

  function getControls() {
    return {
      q: document.getElementById("filter-q"),
      grade: document.getElementById("filter-grade"),
      eco: document.getElementById("filter-eco"),
      signal: document.getElementById("filter-signal"),
      sort: document.getElementById("filter-sort"),
    };
  }

  function applyQueryParamsFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const c = getControls();
    if (params.get("q") && c.q) c.q.value = params.get("q");
    if (params.get("grade") && c.grade) c.grade.value = params.get("grade");
    if (params.get("eco") && c.eco) c.eco.value = params.get("eco");
    if (params.get("signal") && c.signal) c.signal.value = params.get("signal");
    if (params.get("sort") && c.sort) c.sort.value = params.get("sort");
  }

  function filterAndSort(resetPage) {
    if (resetPage !== false) currentPage = 1;
    const c = getControls();
    const q = (c.q ? c.q.value : "").trim().toLowerCase();
    const grade = c.grade ? c.grade.value : "all";
    const eco = c.eco ? c.eco.value : "all";
    const signal = c.signal ? c.signal.value : "all";
    const sort = c.sort ? c.sort.value : "score_desc";

    filteredRows = allLibraries.filter((lib) => {
      if (grade !== "all" && lib.grade !== grade) return false;
      if (eco !== "all" && !(lib.ecosystems || []).includes(eco)) return false;

      if (signal !== "all") {
        if (signal === "clean" && lib.score !== 100) return false;
        if (signal !== "clean" && !(lib.flags && lib.flags[signal])) return false;
      }

      if (q) {
        const hay = [
          lib.repo,
          lib.description,
          lib.primary_language,
          ...(lib.ecosystems || []),
          ...(lib.categories || []),
          ...(lib.published_packages || []),
          lib.top_reason || "",
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filteredRows.sort((a, b) => {
      if (sort === "score_asc") {
        return a.score - b.score || a.repo.localeCompare(b.repo);
      }
      if (sort === "commits_desc") {
        const ra = a.recent_claude_commit_ratio || 0;
        const rb = b.recent_claude_commit_ratio || 0;
        return rb - ra || a.score - b.score;
      }
      if (sort === "stars_desc") {
        return (b.stars || 0) - (a.stars || 0) || b.score - a.score;
      }
      if (sort === "name_asc") {
        return a.repo.localeCompare(b.repo);
      }
      return b.score - a.score || a.repo.localeCompare(b.repo);
    });

    renderCurrentPage();
  }

  function renderCurrentPage() {
    const tbody = document.getElementById("index-tbody");
    const status = document.getElementById("status-count");
    const pager = document.getElementById("pagination-bar");
    const pageInfo = document.getElementById("page-info");
    const btnPrev = document.getElementById("page-prev");
    const btnNext = document.getElementById("page-next");
    if (!tbody) return;

    const totalMatches = filteredRows.length;
    const totalPages = Math.max(1, Math.ceil(totalMatches / PAGE_SIZE));
    currentPage = Math.max(1, Math.min(currentPage, totalPages));

    const startIdx = (currentPage - 1) * PAGE_SIZE;
    const endIdx = Math.min(totalMatches, startIdx + PAGE_SIZE);
    const slice = filteredRows.slice(startIdx, endIdx);

    if (status) {
      if (totalMatches === 0) {
        status.textContent = `Showing 0 of ${formatInt(allLibraries.length)} indexed libraries`;
      } else {
        status.textContent = `Showing ${formatInt(startIdx + 1)} to ${formatInt(endIdx)} of ${formatInt(totalMatches)} matching (${formatInt(allLibraries.length)} indexed total)`;
      }
    }

    if (pager) {
      pager.style.display = totalPages > 1 ? "flex" : "none";
      if (pageInfo) pageInfo.textContent = `Page ${formatInt(currentPage)} of ${formatInt(totalPages)}`;
      if (btnPrev) btnPrev.disabled = currentPage <= 1;
      if (btnNext) btnNext.disabled = currentPage >= totalPages;
    }

    if (!slice.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="caption">No indexed repositories match the current filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = slice
      .map((lib) => {
        const p = lib.penalties || {};
        const ecos = (lib.ecosystems && lib.ecosystems.length)
          ? lib.ecosystems.join(", ")
          : (lib.primary_language || "n/a");
        const reason = lib.top_reason || "No Claude or Anthropic signals detected";
        const isSel = selectedSlug === lib.repo.toLowerCase();
        const barCol = barColorForScore(lib.score);

        return `
          <tr class="is-clickable ${isSel ? "is-selected" : ""}" tabindex="0" data-repo="${escapeHtml(lib.repo)}">
            <td class="mono" style="white-space: nowrap;">${escapeHtml(lib.repo)}</td>
            <td class="caption" style="white-space: nowrap;">${escapeHtml(ecos)}</td>
            <td class="is-num">
              <span class="micro-score">
                <span class="micro-track"><span class="micro-fill" style="width:${lib.score}%;background:${barCol};display:block;"></span></span>
                <strong>${lib.score}/100</strong>
              </span>
            </td>
            <td style="white-space: nowrap;"><span class="grade-tag g-${lib.grade}">${lib.grade}</span> <span class="caption">${escapeHtml(lib.label)}</span></td>
            <td class="is-num mono">-${p.attribution || 0}</td>
            <td class="is-num mono">-${p.direct_deps || 0}</td>
            <td class="is-num mono">-${p.transitive_deps || 0}</td>
            <td class="is-num mono">-${p.references || 0}</td>
            <td class="caption" style="max-width: 340px;">${escapeHtml(reason)}</td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("tr.is-clickable").forEach((tr) => {
      const slug = tr.getAttribute("data-repo");
      const open = () => openDrawer(slug);
      tr.addEventListener("click", open);
      tr.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }

  async function loadDetail(lib) {
    const key = lib.repo.toLowerCase();
    if (detailCache.has(key)) return detailCache.get(key);
    if (lib.detail_path) {
      const resp = await fetch(`../data/${lib.detail_path}`, { cache: "no-cache" });
      if (resp.ok) {
        const detail = await resp.json();
        detailCache.set(key, detail);
        return detail;
      }
    }
    return lib;
  }

  async function openDrawer(repoSlug) {
    const summaryLib = librariesBySlug[(repoSlug || "").toLowerCase()];
    if (!summaryLib) return;
    selectedSlug = summaryLib.repo.toLowerCase();

    const backdrop = document.getElementById("drawer-backdrop");
    const panel = document.getElementById("drawer-panel");
    const title = document.getElementById("drawer-title");
    const meta = document.getElementById("drawer-meta");
    const body = document.getElementById("drawer-body");
    if (!panel || !body) return;

    title.textContent = summaryLib.repo;
    meta.textContent = `${summaryLib.score}/100 · Grade ${summaryLib.grade} (${summaryLib.label}) · ${formatInt(summaryLib.stars)} stars · scored ${summaryLib.scored_at}`;
    body.innerHTML = `<p class="caption">Loading evidence breakdown...</p>`;

    backdrop.classList.add("is-open");
    backdrop.setAttribute("aria-hidden", "false");
    panel.classList.add("is-open");
    panel.setAttribute("aria-hidden", "false");
    document.getElementById("drawer-close").focus();

    document.querySelectorAll("#index-tbody tr").forEach((tr) => {
      const rSlug = (tr.getAttribute("data-repo") || "").toLowerCase();
      tr.classList.toggle("is-selected", rSlug === selectedSlug);
    });

    let lib = summaryLib;
    try {
      lib = await loadDetail(summaryLib);
    } catch (_) {
      lib = summaryLib;
    }
    if (selectedSlug !== summaryLib.repo.toLowerCase()) return;

    const p = lib.penalties || {};
    const a = lib.attribution || {};
    const d = lib.direct_deps || {};
    const t = lib.transitive_deps || {};
    const r = lib.references || {};

    const reasonsList = lib.reasons || (lib.top_reason ? [lib.top_reason] : []);
    const reasonsHtml = reasonsList.map((x) => `<li>${escapeHtml(x)}</li>`).join("");

    const staffHtml = (a.matched_staff || []).length
      ? `<ul class="plain-list">${a.matched_staff
          .map(
            (s) =>
              `<li><span class="mono">${escapeHtml(s.login)}</span> (${formatInt(s.commits)} commits, ${(s.commit_share * 100).toFixed(1)}%, ${escapeHtml(s.reason)})</li>`
          )
          .join("")}</ul>`
      : `<p class="caption">No matched Anthropic staff profiles among top contributors.</p>`;

    const directItems = [
      ...(d.required || []).map((x) => `Required: ${x}`),
      ...(d.optional || []).map((x) => `Optional: ${x}`),
      ...(d.dev || []).map((x) => `Dev: ${x}`),
      ...(d.api_hits || []).map((x) => `api.anthropic.com in ${x}`),
    ];
    const directHtml = directItems.length
      ? `<ul class="plain-list">${directItems.map((x) => `<li class="mono">${escapeHtml(x)}</li>`).join("")}</ul>`
      : `<p class="caption">No direct Anthropic SDK or API dependencies detected.</p>`;

    const transItems = [
      ...(t.sdk_hits || []).map(
        (h) => `SDK ${h.package} (depth ${h.depth}, ${h.scope}): ${(h.chain || []).join(" -> ")}`
      ),
      ...(t.upstream_hits || []).map(
        (u) => `Upstream ${u.repo} (${u.upstream_score}/100 via ${u.package}, depth ${u.depth}, -${u.penalty_added} pen)`
      ),
    ];
    const transHtml = transItems.length
      ? `<ul class="plain-list">${transItems.map((x) => `<li class="mono">${escapeHtml(x)}</li>`).join("")}</ul>`
      : `<p class="caption">No transitive Anthropic SDK or lower-scoring indexed upstream exposure.</p>`;

    const refItems = [
      ...(r.dot_claude_paths || []).map((x) => `.claude path: ${x}`),
      ...(r.claude_md_paths || []).map((x) => `Instruction file: ${x}`),
      ...(r.workflows || []).map((w) => `Workflow ${w.path}: ${(w.matches || []).join(", ")}`),
      ...(r.sbom_claude_actions || []).map((x) => `SBOM GitHub Action: ${x}`),
      ...(r.source_refs || []).map((x) => `Source ref: ${x}`),
      ...(r.doc_refs || []).map((x) => `Doc ref: ${x}`),
    ];
    const refsHtml = refItems.length
      ? `<ul class="plain-list">${refItems.map((x) => `<li class="mono">${escapeHtml(x)}</li>`).join("")}</ul>`
      : `<p class="caption">No .claude/, CLAUDE.md, Claude CI workflows, or doc/source references found.</p>`;

    const altsHtml = (lib.alternatives || []).length
      ? `<div style="display:flex;flex-direction:column;gap:8px;">${lib.alternatives
          .map(
            (alt) => `
              <div style="display:flex;justify-content:space-between;align-items:baseline;gap:12px;">
                <button type="button" class="tab-btn mono alt-jump" data-repo="${escapeHtml(alt.repo)}">${escapeHtml(alt.repo)}</button>
                <span class="num"><strong class="grade-tag g-${alt.grade}">${alt.score}/100 (${alt.grade})</strong> · <span class="caption">${escapeHtml(alt.category)}</span></span>
              </div>
            `
          )
          .join("")}</div>`
      : `<p class="caption">No curated alternatives yet. Contribute a verified replacement via <a href="https://github.com/kongeskog/boycott-claude/blob/main/CONTRIBUTING.md" target="_blank" rel="noopener noreferrer">CONTRIBUTING.md ↗</a> and <a href="https://github.com/kongeskog/boycott-claude/blob/main/data/alternatives.json" target="_blank" rel="noopener noreferrer">data/alternatives.json ↗</a>.</p>`;

    const SITE_ORIGIN = "https://kongeskog.github.io/boycott-claude";
    const [badgeOwner, badgeRepo] = lib.repo.split("/");
    const badgeSlugLower = `${badgeOwner.toLowerCase()}/${badgeRepo.toLowerCase()}`;
    const badgeLocalSvg = `../badges/${badgeSlugLower}.svg`;
    const badgeSvgUrl = `${SITE_ORIGIN}/badges/${badgeSlugLower}.svg`;
    const badgeJsonUrl = `${SITE_ORIGIN}/badges/${badgeSlugLower}.json`;
    const badgeTargetUrl = `${SITE_ORIGIN}/explorer/?q=${encodeURIComponent(lib.repo)}`;
    const badgeAlt = lib.score >= 100 ? "No Claude Certified" : `Claude Independence ${lib.score}/100`;
    const badgeMd = `[![${badgeAlt}](${badgeSvgUrl})](${badgeTargetUrl})`;
    const shieldsMd = `[![${badgeAlt}](https://img.shields.io/endpoint?url=${encodeURIComponent(badgeJsonUrl)})](${badgeTargetUrl})`;
    const badgeNote =
      lib.score >= 100
        ? "Verified 100/100 Claude-Free. Add this No Claude Certified badge to your GitHub README."
        : lib.score >= 85
          ? `Score ${lib.score}/100 (Grade B). Add your live score badge, or clean up the findings below to unlock No Claude Certified 100/100.`
          : `Auto-updating independence score badge for ${lib.repo}.`;

    const ICON_COPY =
      '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">' +
      '<rect x="5" y="5" width="9" height="9" rx="1" stroke="currentColor" stroke-width="1.4"/>' +
      '<path d="M11 5V3a1 1 0 0 0-1-1H3a1 1 0 0 0-1 1v7a1 1 0 0 0 1 1h2" stroke="currentColor" stroke-width="1.4"/>' +
      "</svg>";
    const ICON_CHECK =
      '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">' +
      '<path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="square" stroke-linejoin="miter"/>' +
      "</svg>";

    body.innerHTML = `
      <div class="drawer-section" style="padding-top: 0;">
        <p class="prose">${escapeHtml(lib.description || "No repository description provided.")}</p>
        <div style="display:flex;flex-wrap:wrap;gap:12px;">
          <a class="btn-pill btn-primary" href="${escapeHtml(lib.url)}" target="_blank" rel="noopener noreferrer">Open on GitHub ↗</a>
          <a class="btn-pill btn-secondary" href="${escapeHtml(lib.report_github_url)}" target="_blank" rel="noopener noreferrer">Raw evidence JSON ↗</a>
        </div>
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">GitHub README badge</h3>
        <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
          <img src="${escapeHtml(badgeLocalSvg)}" alt="${escapeHtml(badgeAlt)}" height="20">
          <span class="caption">${escapeHtml(badgeNote)}</span>
        </div>
        <div class="install-bar">
          <code>${escapeHtml(badgeMd)}</code>
          <button class="copy-btn drawer-copy" type="button" aria-label="Copy README badge Markdown" title="Copy" data-copy="${escapeHtml(badgeMd)}">${ICON_COPY}</button>
        </div>
        <p class="caption">Prefer custom Shields.io styles (<span class="mono">for-the-badge</span>, <span class="mono">flat-square</span>)? <button type="button" class="tab-btn drawer-copy" style="height:24px;padding:0 8px;font-size:12px;margin-left:4px;" data-copy="${escapeHtml(shieldsMd)}" data-text-btn="1">Copy Shields.io Markdown</button></p>
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Penalty breakdown</h3>
        <div class="bar-grid-compact">
          <div class="bar-label">Attribution</div>
          <div class="bar-track"><div class="bar-fill tone-severe" style="width:${p.attribution || 0}%;"></div></div>
          <div class="bar-value mono">-${p.attribution || 0}</div>

          <div class="bar-label">Direct deps</div>
          <div class="bar-track"><div class="bar-fill tone-severe" style="width:${p.direct_deps || 0}%;"></div></div>
          <div class="bar-value mono">-${p.direct_deps || 0}</div>

          <div class="bar-label">Transitive</div>
          <div class="bar-track"><div class="bar-fill tone-heavy" style="width:${p.transitive_deps || 0}%;"></div></div>
          <div class="bar-value mono">-${p.transitive_deps || 0}</div>

          <div class="bar-label">Tooling &amp; refs</div>
          <div class="bar-track"><div class="bar-fill tone-heavy" style="width:${p.references || 0}%;"></div></div>
          <div class="bar-value mono">-${p.references || 0}</div>
        </div>
        <ul class="plain-list" style="margin-top:8px;">${reasonsHtml}</ul>
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Attribution snapshot</h3>
        <div class="kv-grid">
          <div class="kv-item">
            <span class="kv-label">Recent Claude commits</span>
            <span class="kv-val num">${formatInt(a.recent_claude_commits)} / ${formatInt(a.recent_commits_sampled)} (${((a.recent_claude_commit_ratio || 0) * 100).toFixed(1)}%)</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">All-time Claude commits</span>
            <span class="kv-val num">${formatInt(a.all_time_claude_commits)}</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">Merged Claude Code PRs</span>
            <span class="kv-val num">${formatInt(a.merged_claude_prs)} / ${formatInt(a.total_merged_prs)} (${((a.merged_claude_pr_ratio || 0) * 100).toFixed(1)}%)</span>
          </div>
          <div class="kv-item">
            <span class="kv-label">Anthropic org owner</span>
            <span class="kv-val mono">${a.is_anthropic_org ? "true" : "false"} (${escapeHtml(a.owner_login)})</span>
          </div>
        </div>
        ${staffHtml}
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Direct dependencies</h3>
        ${directHtml}
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Transitive exposure (${escapeHtml(t.source || "none")})</h3>
        ${transHtml}
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Claude tooling and references</h3>
        ${refsHtml}
      </div>

      <div class="drawer-section">
        <h3 class="h-minor">Verified higher-score alternatives</h3>
        ${altsHtml}
      </div>
    `;

    body.querySelectorAll(".alt-jump").forEach((btn) => {
      btn.addEventListener("click", () => openDrawer(btn.getAttribute("data-repo")));
    });
    body.querySelectorAll(".drawer-copy").forEach((btn) => {
      let timer = null;
      btn.addEventListener("click", async () => {
        const text = btn.getAttribute("data-copy") || "";
        try {
          await navigator.clipboard.writeText(text);
        } catch (_) {
          return;
        }
        if (timer) clearTimeout(timer);
        if (btn.getAttribute("data-text-btn")) {
          const orig = btn.textContent;
          btn.textContent = "Copied";
          timer = setTimeout(() => {
            btn.textContent = orig;
          }, 1400);
        } else {
          btn.innerHTML = ICON_CHECK;
          btn.classList.add("is-copied");
          btn.title = "Copied";
          timer = setTimeout(() => {
            btn.innerHTML = ICON_COPY;
            btn.classList.remove("is-copied");
            btn.title = "Copy";
          }, 1400);
        }
      });
    });
  }

  function closeDrawer() {
    const backdrop = document.getElementById("drawer-backdrop");
    const panel = document.getElementById("drawer-panel");
    if (backdrop) {
      backdrop.classList.remove("is-open");
      backdrop.setAttribute("aria-hidden", "true");
    }
    if (panel) {
      panel.classList.remove("is-open");
      panel.setAttribute("aria-hidden", "true");
    }
  }

  async function boot() {
    const c = getControls();
    [c.q, c.grade, c.eco, c.signal, c.sort].forEach((el) => {
      if (!el) return;
      el.addEventListener("input", () => filterAndSort(true));
      el.addEventListener("change", () => filterAndSort(true));
    });

    document.getElementById("page-prev")?.addEventListener("click", () => {
      if (currentPage > 1) {
        currentPage -= 1;
        renderCurrentPage();
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    });
    document.getElementById("page-next")?.addEventListener("click", () => {
      const totalPages = Math.max(1, Math.ceil(filteredRows.length / PAGE_SIZE));
      if (currentPage < totalPages) {
        currentPage += 1;
        renderCurrentPage();
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    });

    document.getElementById("reset-filters")?.addEventListener("click", () => {
      if (c.q) c.q.value = "";
      if (c.grade) c.grade.value = "all";
      if (c.eco) c.eco.value = "all";
      if (c.signal) c.signal.value = "all";
      if (c.sort) c.sort.value = "score_desc";
      history.replaceState(null, "", window.location.pathname);
      filterAndSort(true);
    });

    document.getElementById("drawer-close")?.addEventListener("click", closeDrawer);
    document.getElementById("drawer-backdrop")?.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
    });

    applyQueryParamsFromUrl();

    try {
      const resp = await fetch("../data/index-data.json", { cache: "no-cache" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      allLibraries = data.libraries || [];
      librariesBySlug = {};
      allLibraries.forEach((lib) => {
        librariesBySlug[lib.repo.toLowerCase()] = lib;
      });

      const upd = document.getElementById("status-updated");
      if (upd && data.generated_from_updated_at) {
        upd.textContent = `Updated ${data.generated_from_updated_at}`;
      }

      filterAndSort(true);

      const qVal = (c.q ? c.q.value : "").trim().toLowerCase();
      if (qVal && librariesBySlug[qVal]) {
        openDrawer(librariesBySlug[qVal].repo);
      }
    } catch (err) {
      const tbody = document.getElementById("index-tbody");
      if (tbody) {
        tbody.innerHTML = `<tr><td colspan="9" class="caption">Failed to load ../data/index-data.json (${escapeHtml(err.message)}).</td></tr>`;
      }
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
