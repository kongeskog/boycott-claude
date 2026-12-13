/* Live data visualizations and interactive controls for boycott-claude overview page */
(function () {
  "use strict";

  const GRADE_META = [
    { key: "A", label: "A · Clean (100)", color: "var(--data-clean)" },
    { key: "B", label: "B · Minimal (85–99)", color: "var(--fg)", opacity: 0.72 },
    { key: "C", label: "C · Moderate (60–84)", color: "var(--fg)", opacity: 0.36 },
    { key: "D", label: "D · Heavy (30–59)", color: "var(--data-heavy)" },
    { key: "F", label: "F · Anthropic-Native (0–29)", color: "var(--data-severe)" },
  ];

  function toneForScore(score) {
    if (score >= 100) return "tone-clean";
    if (score >= 85) return "tone-minimal";
    if (score >= 60) return "tone-moderate";
    if (score >= 30) return "tone-heavy";
    return "tone-severe";
  }

  function formatInt(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /* 1. Copy buttons (fixed-size icon swap: clipboard -> checkmark, zero layout shift) */
  const ICON_COPY =
    '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">' +
    '<rect x="5" y="5" width="9" height="9" rx="1" stroke="currentColor" stroke-width="1.4"/>' +
    '<path d="M11 5V3a1 1 0 0 0-1-1H3a1 1 0 0 0-1 1v7a1 1 0 0 0 1 1h2" stroke="currentColor" stroke-width="1.4"/>' +
    "</svg>";
  const ICON_CHECK =
    '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">' +
    '<path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="square" stroke-linejoin="miter"/>' +
    "</svg>";

  function initCopyButtons() {
    document.querySelectorAll(".copy-btn").forEach((btn) => {
      let timer = null;
      btn.addEventListener("click", async () => {
        const text = btn.getAttribute("data-copy") || "";
        let ok = false;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text);
            ok = true;
          }
        } catch (_) {
          ok = false;
        }
        if (!ok) {
          try {
            const ta = document.createElement("textarea");
            ta.value = text;
            ta.setAttribute("readonly", "");
            ta.style.position = "fixed";
            ta.style.opacity = "0";
            document.body.appendChild(ta);
            ta.select();
            ok = document.execCommand("copy");
            document.body.removeChild(ta);
          } catch (_) {
            ok = false;
          }
        }
        if (ok) {
          if (timer) clearTimeout(timer);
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

  /* 2. 2026 Congressional Seat Matrix (17 core targeted seats, Wash. Post Nov 2026) */
  function initSeatMatrix() {
    const container = document.getElementById("seat-matrix");
    const callout = document.getElementById("seat-callout");
    if (!container || !callout) return;

    const seats = [];
    for (let i = 1; i <= 17; i++) {
      if (i <= 8) {
        seats.push({
          idx: i,
          cls: "won",
          title: `Targeted race ${i} of 17: Won (confirmed lower bound of 8 to 10 reported wins)`,
          detail:
            "Part of the 8 to 10 targeted House and Senate races won by candidates backed by Public First Action's aligned super PACs (Jobs and Democracy; Defending Our Values) across 12 states. Source: Washington Post, Nov 19, 2026.",
        });
      } else if (i <= 10) {
        seats.push({
          idx: i,
          cls: "range",
          title: `Targeted race ${i} of 17: Upper-range win tally (8 to 10 total wins reported)`,
          detail:
            "Depending on slate scope (13 to 17 core races tracked across post-election FEC tallies), total wins by aligned-PAC-backed candidates reached 8 to 10 seats. Only 1 actively opposed candidate won.",
        });
      } else {
        seats.push({
          idx: i,
          cls: "other",
          title: `Targeted race ${i} of 17: Contested / non-winning slot in wider 17-race slate`,
          detail:
            "Remaining seats in the wider 13 to 17 candidate slate where aligned super PACs deployed over $25M in bipartisan House and Senate races across 12 states.",
        });
      }
    }

    container.innerHTML = "";
    seats.forEach((seat) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `seat-cell ${seat.cls}`;
      btn.setAttribute("aria-label", seat.title);
      btn.title = seat.title;
      const show = () => {
        callout.innerHTML = `<strong>${escapeHtml(seat.title)}.</strong> ${escapeHtml(seat.detail)}`;
      };
      btn.addEventListener("mouseenter", show);
      btn.addEventListener("focus", show);
      btn.addEventListener("click", show);
      container.appendChild(btn);
    });
  }

  /* 3. Federal Lobbying & Political Spending SVG Bar Chart (square marks, 1px dashed event markers) */
  function initLobbyChart() {
    const svg = document.getElementById("lobby-svg");
    const tabs = document.getElementById("lobby-tabs");
    const subtitle = document.getElementById("lobby-subtitle");
    const caption = document.getElementById("lobby-caption");
    if (!svg || !tabs) return;

    const views = {
      quarterly: {
        subtitle: "Reported quarterly in-house federal lobbying disclosures ($M, Senate LDA)",
        caption:
          "Q3 2026 reached $2.11M (over $23,000 per day), an all-time quarterly high for Anthropic. Dashed vertical lines mark 2026 Public First Action donations. Sources: Senate LDA, Issue One, POGO, Anthropic.",
        maxVal: 2.5,
        yTicks: [0, 0.5, 1.0, 1.5, 2.0, 2.5],
        bars: [
          { label: "2024 avg/qtr", val: 0.26, display: "$0.26M", severe: false },
          { label: "Q4 2025", val: 0.84, display: "$0.84M", severe: false },
          { label: "Q1 2026", val: 1.56, display: "$1.56M", severe: false, event: "Feb: $20M PFA" },
          { label: "Q2 2026", val: 1.97, display: "$1.97M", severe: true },
          { label: "Q3 2026", val: 2.11, display: "$2.11M", severe: true, event: "Jul: +$20M PFA" },
        ],
      },
      annual: {
        subtitle: "Annual federal lobbying vs. 2026 Public First Action 501(c)(4) disclosures ($M)",
        caption:
          "2026 lobbying reflects Q1 to Q3 reported in-house disclosures ($5.64M; up to $8.11M with outside firms). Public First Action ($40M) is Anthropic's disclosed 501(c)(4) advocacy total; aligned super PACs deployed over $25M in races.",
        maxVal: 45,
        yTicks: [0, 10, 20, 30, 40],
        bars: [
          { label: "2024 LDA", val: 1.04, display: "$1.04M", severe: false },
          { label: "2025 LDA", val: 3.81, display: "$3.81M", severe: false },
          { label: "2026 Q1–Q3", val: 5.64, display: "$5.64M+", severe: false },
          { label: "PAC spend", val: 25.0, display: "$25M+", severe: true, event: "12 states" },
          { label: "Public First", val: 40.0, display: "$40.0M", severe: true, event: "Feb + Jul '26" },
        ],
      },
    };

    function render(viewKey) {
      const cfg = views[viewKey] || views.quarterly;
      if (subtitle) subtitle.textContent = cfg.subtitle;
      if (caption) caption.textContent = cfg.caption;

      const W = 620;
      const H = 270;
      const padL = 48;
      const padR = 16;
      const padT = 36;
      const padB = 34;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;
      const baselineY = padT + plotH;

      const n = cfg.bars.length;
      const slotW = plotW / n;
      const barW = Math.min(62, slotW * 0.56);

      const parts = [];

      // Horizontal hairlines + Y ticks
      cfg.yTicks.forEach((tick) => {
        const y = baselineY - (tick / cfg.maxVal) * plotH;
        parts.push(
          `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="var(--border)" stroke-width="1"/>`
        );
        parts.push(
          `<text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" class="svg-axis-label num">$${tick}M</text>`
        );
      });

      // Vertical 1px dashed event markers centered on their bar (behind bars per design.md)
      cfg.bars.forEach((b, i) => {
        if (!b.event) return;
        const cx = padL + slotW * i + slotW / 2;
        parts.push(
          `<line x1="${cx.toFixed(1)}" y1="${padT - 14}" x2="${cx.toFixed(1)}" y2="${baselineY}" class="svg-event-line"/>`
        );
        parts.push(
          `<text x="${cx.toFixed(1)}" y="${padT - 18}" text-anchor="middle" class="svg-axis-label">${escapeHtml(b.event)}</text>`
        );
      });

      // Square zero-radius bars (no rx)
      cfg.bars.forEach((b, i) => {
        const cx = padL + slotW * i + slotW / 2;
        const x = cx - barW / 2;
        const h = Math.max(2, (b.val / cfg.maxVal) * plotH);
        const y = baselineY - h;
        const fill = b.severe ? "var(--data-severe)" : "var(--fg)";

        parts.push(
          `<rect class="svg-bar-rect" x="${x.toFixed(1)}" y="${baselineY}" width="${barW.toFixed(1)}" height="0" data-target-y="${y.toFixed(1)}" data-target-h="${h.toFixed(1)}" fill="${fill}"><title>${escapeHtml(b.label)}: ${escapeHtml(b.display)}</title></rect>`
        );
        parts.push(
          `<text x="${cx.toFixed(1)}" y="${(y - 7).toFixed(1)}" text-anchor="middle" class="svg-value-label">${escapeHtml(b.display)}</text>`
        );
        parts.push(
          `<text x="${cx.toFixed(1)}" y="${baselineY + 20}" text-anchor="middle" class="svg-axis-label">${escapeHtml(b.label)}</text>`
        );
      });

      svg.innerHTML = parts.join("");

      requestAnimationFrame(() => {
        svg.querySelectorAll(".svg-bar-rect").forEach((rect) => {
          rect.setAttribute("y", rect.getAttribute("data-target-y"));
          rect.setAttribute("height", rect.getAttribute("data-target-h"));
        });
      });
    }

    tabs.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        tabs.querySelectorAll(".tab-btn").forEach((b) => {
          b.classList.remove("is-active");
          b.setAttribute("aria-pressed", "false");
        });
        btn.classList.add("is-active");
        btn.setAttribute("aria-pressed", "true");
        render(btn.getAttribute("data-view"));
      });
    });

    render("quarterly");
  }

  /* 4. Live Open-Source Index Telemetry (from data/index-data.json) */
  function renderLiveIndex(data) {
    const sum = data.summary || {};
    const total = sum.total_libraries || 0;
    const sig = sum.signal_counts || {};

    // Update hero proof strip from live JSON
    const elTotal = document.getElementById("kpi-total");
    const elClean = document.getElementById("kpi-clean-detail");
    const elComRepos = document.getElementById("kpi-commits-repos");
    const elComDetail = document.getElementById("kpi-commits-detail");
    const elUpdated = document.getElementById("index-updated-note");
    const elInspectAll = document.getElementById("inspect-all-btn");

    if (elTotal) elTotal.textContent = formatInt(total);
    if (elInspectAll && total > 0) {
      elInspectAll.textContent = `Inspect all ${formatInt(total)} libraries`;
    }
    if (elClean) {
      const pct = total ? ((sig.clean_100 / total) * 100).toFixed(1) : "0.0";
      elClean.textContent = `${formatInt(sig.clean_100)} of ${formatInt(total)} (${pct}%) score a clean 100/100`;
    }
    if (elComRepos) elComRepos.textContent = formatInt(sig.claude_commits);
    if (elComDetail) {
      elComDetail.textContent = `${formatInt(sum.total_all_time_claude_commits)} all-time commits and ${formatInt(sum.total_merged_claude_prs)} merged PRs`;
    }
    if (elUpdated && data.generated_from_updated_at) {
      let crawlMsg = "";
      const cs = data.crawl_state;
      if (cs && cs.languages) {
        const parts = Object.entries(cs.languages).map(([lang, st]) => {
          if (st.exhausted) return `${lang}: complete`;
          const cur = st.max_stars ? `<= ${formatInt(st.max_stars)} stars` : `page ${st.page}`;
          return `${lang}: ${cur}`;
        });
        crawlMsg = ` · Continuous hourly crawler active (floor ${formatInt(cs.min_stars)} stars; ${parts.join(", ")}).`;
      }
      elUpdated.textContent = `Latest repository scan: ${data.generated_from_updated_at} · ${formatInt(sum.total_recent_commits_sampled)} recent commits audited${crawlMsg}`;
    }

    // Ecosystem grade composition switcher
    const ecoTabs = document.getElementById("eco-tabs");
    const gradeStrip = document.getElementById("grade-strip");
    const gradeKey = document.getElementById("grade-key");
    const ecoSubtitle = document.getElementById("eco-subtitle");

    const ecoMap = {};
    (data.ecosystems || []).forEach((e) => {
      ecoMap[e.ecosystem] = e;
    });

    function renderGrades(ecoFilter) {
      let counts = sum.grade_counts || { A: 0, B: 0, C: 0, D: 0, F: 0 };
      let n = total;
      let subText = `${formatInt(total)} indexed libraries · mean score ${sum.avg_score}/100 · median ${sum.median_score}/100`;

      if (ecoFilter !== "all" && ecoMap[ecoFilter]) {
        const e = ecoMap[ecoFilter];
        counts = e.grades;
        n = e.count;
        subText = `${ecoFilter.toUpperCase()} ecosystem · ${formatInt(e.count)} libraries · mean score ${e.avg_score}/100 · ${e.clean_count} clean (100/100)`;
      }
      if (ecoSubtitle) ecoSubtitle.textContent = subText;

      if (gradeStrip) {
        gradeStrip.innerHTML = GRADE_META.map((g) => {
          const c = counts[g.key] || 0;
          const pct = n ? ((c / n) * 100).toFixed(1) : "0.0";
          return `<div class="grade-seg g-${g.key}" style="flex-grow: ${c};" title="${g.label}: ${c} (${pct}%)"></div>`;
        }).join("");
      }

      if (gradeKey) {
        gradeKey.innerHTML = GRADE_META.map((g) => {
          const c = counts[g.key] || 0;
          const pct = n ? ((c / n) * 100).toFixed(1) : "0.0";
          const op = g.opacity ? `opacity:${g.opacity};` : "";
          return `
            <div class="grade-key-item">
              <div class="grade-key-head">
                <span class="swatch" style="background:${g.color};${op}"></span>
                <span>${g.label}</span>
              </div>
              <span class="caption num">${formatInt(c)} repos (${pct}%)</span>
            </div>
          `;
        }).join("");
      }
    }

    if (ecoTabs) {
      ecoTabs.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          ecoTabs.querySelectorAll(".tab-btn").forEach((b) => {
            b.classList.remove("is-active");
            b.setAttribute("aria-pressed", "false");
          });
          btn.classList.add("is-active");
          btn.setAttribute("aria-pressed", "true");
          renderGrades(btn.getAttribute("data-eco"));
        });
      });
    }
    renderGrades("all");

    // Signal prevalence horizontal bars (shared grid scale: 0 to total libraries)
    const signalBars = document.getElementById("signal-bars");
    if (signalBars && total > 0) {
      const rows = [
        { label: "Claude-authored commits", count: sig.claude_commits, tone: "tone-severe" },
        { label: "Merged Claude Code PRs", count: sig.claude_prs, tone: "tone-heavy" },
        { label: "Transitive exposure", count: sig.transitive_exposure, tone: "tone-moderate" },
        { label: ".claude/ or CLAUDE.md files", count: sig.dot_claude_or_md, tone: "tone-heavy" },
        { label: "Direct Anthropic SDK", count: sig.direct_sdk, tone: "tone-severe" },
        { label: "Claude CI workflows", count: sig.claude_ci, tone: "tone-heavy" },
        { label: "Anthropic staff contributors", count: sig.anthropic_staff, tone: "tone-minimal" },
        { label: "Clean 100/100 (Grade A)", count: sig.clean_100, tone: "tone-clean" },
      ];
      signalBars.innerHTML = rows
        .map((r) => {
          const pct = Math.round((r.count / total) * 100);
          return `
            <div class="bar-label">${escapeHtml(r.label)}</div>
            <div class="bar-track"><div class="bar-fill ${r.tone}" data-width="${pct}%"></div></div>
            <div class="bar-value num">${formatInt(r.count)}/${formatInt(total)}</div>
          `;
        })
        .join("");

      requestAnimationFrame(() => {
        signalBars.querySelectorAll(".bar-fill").forEach((el) => {
          el.style.width = el.getAttribute("data-width");
        });
      });
    }

    // Top Claude-authored non-Anthropic repos (shared 0% to 100% commit-window scale)
    const authoredBars = document.getElementById("authored-bars");
    if (authoredBars) {
      const top = (data.top_claude_authored || []).slice(0, 8);
      authoredBars.innerHTML = top
        .map((item) => {
          const tone = item.ratio_pct >= 25 ? "tone-severe" : "tone-heavy";
          return `
            <div class="bar-label mono"><a href="explorer/?q=${encodeURIComponent(item.repo)}">${escapeHtml(item.repo)}</a></div>
            <div class="bar-track"><div class="bar-fill ${tone}" data-width="${Math.min(100, item.ratio_pct)}%"></div></div>
            <div class="bar-value num">${item.ratio_pct.toFixed(1)}%</div>
          `;
        })
        .join("");

      requestAnimationFrame(() => {
        authoredBars.querySelectorAll(".bar-fill").forEach((el) => {
          el.style.width = el.getAttribute("data-width");
        });
      });
    }

    // Category comparisons switcher (top featured tabs + full dropdown for all curated categories)
    const catTabs = document.getElementById("category-tabs");
    const catSelect = document.getElementById("category-select");
    const catBars = document.getElementById("category-bars");
    const catCaption = document.getElementById("category-caption");
    const comparisons = data.category_comparisons || [];

    const FEATURED_KEYS = [
      "coding-agent",
      "ui-framework-js",
      "fullstack-framework-js",
      "css-framework-js",
      "data-validation-python",
      "vector-db",
      "code-editor",
      "web-framework-python",
    ];
    const byKey = new Map(comparisons.map((c) => [c.key, c]));
    const featured = FEATURED_KEYS.map((k) => byKey.get(k)).filter(Boolean);
    if (featured.length < 8) {
      const seen = new Set(featured.map((c) => c.key));
      [...comparisons]
        .sort((a, b) => b.spread - a.spread || b.items.length - a.items.length)
        .forEach((c) => {
          if (featured.length < 8 && !seen.has(c.key)) {
            featured.push(c);
            seen.add(c.key);
          }
        });
    }

    function syncActiveCategoryUI(activeKey) {
      if (catTabs) {
        catTabs.querySelectorAll(".tab-btn").forEach((b) => {
          const isMatch = b.getAttribute("data-cat") === activeKey;
          b.classList.toggle("is-active", isMatch);
          b.setAttribute("aria-pressed", isMatch ? "true" : "false");
        });
      }
      if (catSelect) {
        catSelect.value = activeKey;
      }
    }

    function renderCategory(key) {
      const cat = byKey.get(key) || featured[0] || comparisons[0];
      if (!cat || !catBars) return;
      syncActiveCategoryUI(cat.key);

      catBars.innerHTML = cat.items
        .map((item) => {
          const tone = toneForScore(item.score);
          const pct = Math.max(0, Math.min(100, item.score));
          return `
            <div class="bar-label mono"><a href="explorer/?q=${encodeURIComponent(item.repo)}">${escapeHtml(item.repo)}</a></div>
            <div class="bar-track"><div class="bar-fill ${tone}" data-width="${pct}%"></div></div>
            <div class="bar-value num">${item.score}/100</div>
            <div class="bar-note"><span class="grade-tag g-${item.grade}">Grade ${item.grade}</span> · ${escapeHtml(item.label)}</div>
          `;
        })
        .join("");

      requestAnimationFrame(() => {
        catBars.querySelectorAll(".bar-fill").forEach((el) => {
          el.style.width = el.getAttribute("data-width");
        });
      });

      if (catCaption && cat.items.length >= 2) {
        const best = cat.items[0];
        const worst = cat.items[cat.items.length - 1];
        catCaption.textContent = `${cat.label}: ${cat.spread}-point independence spread between ${best.repo} (${best.score}/100) and ${worst.repo} (${worst.score}/100). Showing 1 of ${formatInt(comparisons.length)} curated categories. Click any repository to inspect its full evidence record.`;
      }
    }

    if (comparisons.length > 0) {
      if (catTabs) {
        catTabs.innerHTML = featured
          .map(
            (c, i) =>
              `<button class="tab-btn ${i === 0 ? "is-active" : ""}" type="button" data-cat="${escapeHtml(c.key)}" aria-pressed="${i === 0 ? "true" : "false"}">${escapeHtml(c.label)}</button>`
          )
          .join("");

        catTabs.querySelectorAll(".tab-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            renderCategory(btn.getAttribute("data-cat"));
          });
        });
      }
      if (catSelect) {
        const sortedCats = [...comparisons].sort((a, b) => a.label.localeCompare(b.label));
        catSelect.innerHTML = sortedCats
          .map(
            (c) =>
              `<option value="${escapeHtml(c.key)}">${escapeHtml(c.label)} (${c.items.length})</option>`
          )
          .join("");
        catSelect.addEventListener("change", () => {
          renderCategory(catSelect.value);
        });
      }
      renderCategory((featured[0] || comparisons[0]).key);
    }

    initBadgePicker(data);
  }

  /* 5. Interactive GitHub README Badge Generator */
  let badgePickerInitialized = false;
  let badgeLibsBySlug = new Map();
  let badgeUpdateFn = null;

  function initBadgePicker(data) {
    const SITE_ORIGIN = "https://kongeskog.github.io/boycott-claude";
    const libs = (data && data.libraries) || [];
    if (libs.length > 0) {
      badgeLibsBySlug = new Map(libs.map((l) => [l.repo.toLowerCase(), l]));
      const datalist = document.getElementById("badge-repo-list");
      if (datalist) {
        const featured = libs
          .slice()
          .sort((a, b) => (b.score === 100 ? 1 : 0) - (a.score === 100 ? 1 : 0) || b.stars - a.stars)
          .slice(0, 120);
        datalist.innerHTML = featured.map((l) => `<option value="${escapeHtml(l.repo)}"></option>`).join("");
      }
    }

    if (badgePickerInitialized) {
      if (badgeUpdateFn) badgeUpdateFn();
      return;
    }
    badgePickerInitialized = true;

    // Pledge badge style switchers (Standard / Large / Mono)
    document.querySelectorAll("[data-pledge-tabs]").forEach((bar) => {
      const key = bar.getAttribute("data-pledge-tabs");
      const img = document.getElementById(`pledge-img-${key}`);
      const code = document.getElementById(`pledge-code-${key}`);
      const copyBtn = document.getElementById(`pledge-copy-${key}`);
      bar.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          bar.querySelectorAll(".tab-btn").forEach((b) => {
            b.classList.remove("is-active");
            b.setAttribute("aria-pressed", "false");
          });
          btn.classList.add("is-active");
          btn.setAttribute("aria-pressed", "true");
          const file = btn.getAttribute("data-file");
          const alt = btn.getAttribute("data-alt") || "boycott-claude";
          const md = `[![${alt}](${SITE_ORIGIN}/badges/${file})](${SITE_ORIGIN}/)`;
          if (img) img.src = `badges/${file}`;
          if (code) code.textContent = md;
          if (copyBtn) copyBtn.setAttribute("data-copy", md);
        });
      });
    });

    // Per-repo verified badge picker
    const input = document.getElementById("badge-repo-input");
    const liveImg = document.getElementById("badge-live-img");
    const liveStatus = document.getElementById("badge-live-status");
    const liveCode = document.getElementById("badge-live-code");
    const liveCopy = document.getElementById("badge-live-copy");
    const inspectLink = document.getElementById("badge-repo-inspect");
    const fmtTabs = document.getElementById("badge-format-tabs");
    if (!input || !liveImg || !liveCode) return;

    let badgeFmt = "svg";
    function updateLiveBadge() {
      const raw = (input.value || "").trim().replace(/^https?:\/\/github\.com\//i, "").replace(/\/+$/, "");
      const match = badgeLibsBySlug.get(raw.toLowerCase());
      if (!match) {
        if (badgeLibsBySlug.size === 0) return;
        liveImg.src = "badges/no-claude.svg";
        liveImg.alt = "Built Without Claude badge";
        const fallbackMd = `[![Built Without Claude](${SITE_ORIGIN}/badges/no-claude.svg)](${SITE_ORIGIN}/)`;
        liveCode.textContent = fallbackMd;
        if (liveCopy) liveCopy.setAttribute("data-copy", fallbackMd);
        if (liveStatus) {
          liveStatus.textContent = raw
            ? `"${raw}" is not indexed yet. Use a pledge badge below or add it via data/watchlist.json to get a verified score badge.`
            : "Enter an indexed GitHub owner/repo to preview its verified badge.";
        }
        if (inspectLink) inspectLink.href = raw ? `explorer/?q=${encodeURIComponent(raw)}` : "explorer/";
        return;
      }

      const [owner, repoName] = match.repo.split("/");
      const slugLower = `${owner.toLowerCase()}/${repoName.toLowerCase()}`;
      const localSvg = `badges/${slugLower}.svg`;
      const svgUrl = `${SITE_ORIGIN}/badges/${slugLower}.svg`;
      const jsonUrl = `${SITE_ORIGIN}/badges/${slugLower}.json`;
      const targetUrl = `${SITE_ORIGIN}/explorer/?q=${encodeURIComponent(match.repo)}`;
      const altText = match.score >= 100 ? "No Claude Certified" : `Claude Independence ${match.score}/100`;
      const imgUrl =
        badgeFmt === "shields"
          ? `https://img.shields.io/endpoint?url=${encodeURIComponent(jsonUrl)}`
          : svgUrl;
      const md = `[![${altText}](${imgUrl})](${targetUrl})`;

      liveImg.src = localSvg;
      liveImg.alt = altText;
      liveCode.textContent = md;
      if (liveCopy) liveCopy.setAttribute("data-copy", md);
      if (inspectLink) inspectLink.href = `explorer/?q=${encodeURIComponent(match.repo)}`;
      if (liveStatus) {
        if (match.score >= 100) {
          liveStatus.textContent = `${match.repo}: Verified 100/100 (Grade A). Unlocks the No Claude Certified badge.`;
        } else if (match.score >= 85) {
          liveStatus.textContent = `${match.repo}: ${match.score}/100 (Grade ${match.grade}). Clean up remaining findings to unlock No Claude Certified 100/100.`;
        } else {
          liveStatus.textContent = `${match.repo}: ${match.score}/100 (Grade ${match.grade} - ${match.label}). Auto-updating score badge.`;
        }
      }
    }

    if (fmtTabs) {
      fmtTabs.querySelectorAll(".tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          fmtTabs.querySelectorAll(".tab-btn").forEach((b) => {
            b.classList.remove("is-active");
            b.setAttribute("aria-pressed", "false");
          });
          btn.classList.add("is-active");
          btn.setAttribute("aria-pressed", "true");
          badgeFmt = btn.getAttribute("data-fmt") || "svg";
          updateLiveBadge();
        });
      });
    }

    input.addEventListener("input", updateLiveBadge);
    input.addEventListener("change", updateLiveBadge);
    badgeUpdateFn = updateLiveBadge;
    updateLiveBadge();
  }

  async function boot() {
    initCopyButtons();
    initSeatMatrix();
    initLobbyChart();
    initBadgePicker(null);

    try {
      const resp = await fetch("data/index-data.json", { cache: "no-cache" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      renderLiveIndex(data);
    } catch (err) {
      const note = document.getElementById("index-updated-note");
      if (note) note.textContent = `Could not load live index-data.json (${err.message}).`;
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
