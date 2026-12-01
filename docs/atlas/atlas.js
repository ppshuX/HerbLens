(() => {
  "use strict";

  const DATA = window.ATLAS_DATA;
  if (!DATA) return;

  const esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (ch) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
    ));

  const state = {
    view: "blueprint",
    bpScenario: "all",
    focusEntity: null,
    conceptFocus: null,
    contrastFocus: null,
    archMech: "routing",
    archCase: null,
    archStep: 0,
    itTab: "all",
    itFocus: null,
    ctxTab: "all",
    ctxFocus: null,
    qeTab: "all",
    qeFocus: null,
    decCluster: "skill-form",
    decCode: "D05",
    decOption: "opt_builtin",
    decCrit: null,
    rqFocus: null,
    trail: [],
    inspectorOpen: false,
    sourceMode: false,
    sourceKey: null,
    cmdkIdx: 0
  };

  let lastFocusBeforeModal = null;
  let lastFocusBeforeInspector = null;
  let baselineLoaderPromise = null;
  let currentCmdkHits = [];

  /* =========================================================================
     ENTITY RESOLVER (Zero undefined labels!)
     ========================================================================= */
  function resolveEntity(eid) {
    if (!eid) return null;
    if (eid.startsWith("concept:")) return DATA.concepts[eid.slice(8)] || null;
    if (eid.startsWith("task:")) return DATA.tasks[eid.slice(5)] || null;
    if (eid.startsWith("rq:")) return DATA.research[eid.slice(3)] || null;
    if (eid.startsWith("contrast:")) return DATA.contrasts[eid.slice(9)] || null;
    if (eid.startsWith("dec:")) {
      const code = eid.slice(4);
      const rec = DATA.allDecisions.find((d) => d.code === code);
      const cl = rec ? DATA.decisionClusters[rec.cluster] : DATA.decisionClusters[code];
      if (!cl) return null;
      const opt = cl.options.find((o) => o.id === cl.chosenId) || cl.options[0];
      return {
        id: eid,
        kind: "decision",
        code: rec ? rec.code : cl.codeLabel,
        clusterId: cl.id,
        title: rec ? rec.title : opt.label,
        question: cl.question,
        option: opt,
        cluster: cl,
        source: rec?.source || cl.source
      };
    }
    if (eid.startsWith("opt:")) {
      const [cid, oid] = eid.slice(4).split("/");
      const cl = DATA.decisionClusters[cid];
      if (!cl) return null;
      const opt = cl.options.find((o) => o.id === oid) || cl.options[0];
      return {
        id: eid,
        kind: "decision",
        code: state.decCode || cl.codeLabel,
        clusterId: cl.id,
        title: opt.label,
        question: cl.question,
        option: opt,
        cluster: cl,
        source: cl.source
      };
    }
    return null;
  }

  function entityLabel(ent) {
    if (!ent) return "";
    if (ent.kind === "concept") return `${ent.name} · ${ent.zh}`;
    if (ent.kind === "research") return `${ent.code} ${ent.title}`;
    if (ent.kind === "decision") return `${ent.code} ${ent.title}`;
    return ent.title || ent.name || ent.code || ent.id;
  }

  function entityCrumb(ent) {
    if (!ent) return "";
    if (ent.kind === "concept") return ent.name;
    if (ent.kind === "research") return ent.code;
    if (ent.kind === "decision") return ent.code;
    return ent.title || ent.id;
  }

  /* =========================================================================
     REAL URL HASH ROUTING + BROWSER BACK / FORWARD HISTORY
     ========================================================================= */
  function computeHash() {
    if (state.view === "blueprint") {
      if (state.bpScenario !== "all") return `#blueprint/${state.bpScenario}`;
      if (state.focusEntity?.startsWith("concept:")) return `#blueprint/${state.focusEntity.slice(8)}`;
      if (state.focusEntity?.startsWith("dec:")) return `#blueprint/${state.focusEntity.slice(4)}`;
      return "#blueprint";
    }
    if (state.view === "concepts") {
      if (state.contrastFocus) return `#concepts/contrast/${state.contrastFocus}`;
      return state.conceptFocus ? `#concepts/${state.conceptFocus}` : "#concepts";
    }
    if (state.view === "architecture") {
      return state.archCase
        ? `#architecture/${state.archMech}/${state.archCase}`
        : `#architecture/${state.archMech}`;
    }
    if (state.view === "decisions") {
      return `#decisions/${state.decCode || DATA.decisionClusters[state.decCluster].codes[0]}`;
    }
    if (state.view === "research") {
      return state.rqFocus ? `#research/${state.rqFocus}` : "#research";
    }
    return "#blueprint";
  }

  let suppressHashEvent = false;
  function pushHash(pushHistory = true) {
    const target = computeHash();
    const pill = document.getElementById("hash-copy-btn");
    if (pill) pill.textContent = target;
    if (location.hash === target) return;
    suppressHashEvent = true;
    try {
      if (pushHistory) history.pushState(null, "", target);
      else history.replaceState(null, "", target);
    } catch {
      location.hash = target;
    }
    setTimeout(() => { suppressHashEvent = false; }, 0);
  }

  function applyHashFromUrl() {
    const raw = (location.hash || "#blueprint").replace(/^#/, "");
    const parts = raw.split("/").filter(Boolean);
    const v = parts[0] || "blueprint";

    state.sourceMode = false;
    state.inspectorOpen = false;
    state.focusEntity = null;
    state.itFocus = null;
    state.ctxFocus = null;
    state.qeFocus = null;
    if (!DATA.views.some((x) => x.id === v)) {
      state.view = "blueprint";
      state.bpScenario = "all";
      state.trail = [];
      renderAll(false);
      return;
    }

    state.view = v;
    if (v === "blueprint") {
      const sub = parts[1] || "";
      if (sub && DATA.tasks[sub]) {
        state.bpScenario = sub;
        state.focusEntity = `task:${sub}`;
      } else if (sub && DATA.concepts[sub]) {
        state.bpScenario = "all";
        state.focusEntity = `concept:${sub}`;
      } else if (sub) {
        const rec = DATA.allDecisions.find((d) => d.code.toLowerCase() === sub.toLowerCase());
        state.bpScenario = "all";
        state.focusEntity = rec ? `dec:${rec.code}` : null;
      } else {
        state.bpScenario = "all";
        state.focusEntity = null;
      }
      state.trail = state.focusEntity ? [state.focusEntity] : [];
    } else if (v === "concepts") {
      if (parts[1] === "contrast" && DATA.contrasts[parts[2]]) {
        state.contrastFocus = parts[2];
        state.conceptFocus = null;
        state.focusEntity = `contrast:${parts[2]}`;
        state.trail = [state.focusEntity];
      } else if (parts[1] && DATA.concepts[parts[1]]) {
        state.conceptFocus = parts[1];
        state.contrastFocus = null;
        state.focusEntity = `concept:${parts[1]}`;
        state.trail = [state.focusEntity];
      } else {
        state.conceptFocus = null;
        state.contrastFocus = null;
        state.trail = [];
      }
    } else if (v === "architecture") {
      state.archMech = (parts[1] && DATA.mechanisms[parts[1]]) ? parts[1] : "routing";
      state.archCase = (parts[2] && DATA.mechanisms[state.archMech].cases && DATA.mechanisms[state.archMech].cases[parts[2]]) ? parts[2] : null;
      state.archStep = 0;
      state.trail = [];
    } else if (v === "decisions") {
      if (parts[1]) {
        const rec = DATA.allDecisions.find((d) => d.code.toLowerCase() === parts[1].toLowerCase());
        if (rec) {
          state.decCluster = rec.cluster;
          state.decCode = rec.code;
          state.decOption = DATA.decisionClusters[rec.cluster].chosenId;
          state.decCrit = null;
          state.focusEntity = `dec:${rec.code}`;
          state.trail = [state.focusEntity];
        } else if (DATA.decisionClusters[parts[1]]) {
          state.decCluster = parts[1];
          state.decCode = DATA.decisionClusters[parts[1]].codes[0];
          state.decOption = DATA.decisionClusters[parts[1]].chosenId;
          state.decCrit = null;
          state.focusEntity = `opt:${parts[1]}/${state.decOption}`;
          state.trail = [state.focusEntity];
        } else {
          state.trail = [];
        }
      } else {
        state.trail = [];
      }
    } else if (v === "research") {
      state.rqFocus = (parts[1] && DATA.research[parts[1]]) ? parts[1] : null;
      state.trail = [];
    }

    renderAll(false);
  }

  function navigate(viewId, sub = null, openInsp = false) {
    state.view = viewId;
    state.sourceMode = false;
    state.inspectorOpen = Boolean(openInsp);
    state.focusEntity = null;
    state.itFocus = null;
    state.ctxFocus = null;
    state.qeFocus = null;
    if (viewId === "blueprint") {
      state.bpScenario = (sub && DATA.tasks[sub]) ? sub : "all";
      state.focusEntity = state.bpScenario !== "all" ? `task:${state.bpScenario}` : null;
      state.trail = state.focusEntity ? [state.focusEntity] : [];
    } else if (viewId === "concepts") {
      state.contrastFocus = null;
      state.conceptFocus = (sub && DATA.concepts[sub]) ? sub : null;
      state.focusEntity = state.conceptFocus ? `concept:${state.conceptFocus}` : null;
      state.trail = state.focusEntity ? [state.focusEntity] : [];
    } else if (viewId === "architecture") {
      if (sub && typeof sub === "object") {
        state.archMech = sub.mech || "routing";
        state.archCase = sub.caseId || null;
      } else if (sub && DATA.mechanisms[sub]) {
        state.archMech = sub;
        state.archCase = null;
      }
      state.archStep = 0;
      state.trail = [];
    } else if (viewId === "decisions") {
      if (sub) {
        const rec = DATA.allDecisions.find((d) => d.code === sub);
        if (rec) {
          state.decCluster = rec.cluster;
          state.decCode = rec.code;
        } else if (DATA.decisionClusters[sub]) {
          state.decCluster = sub;
          state.decCode = DATA.decisionClusters[sub].codes[0];
        }
      }
      const cl = DATA.decisionClusters[state.decCluster];
      state.decOption = cl.chosenId;
      state.decCrit = null;
      state.focusEntity = state.decCode ? `dec:${state.decCode}` : `opt:${cl.id}/${cl.chosenId}`;
      state.trail = [state.focusEntity];
    } else if (viewId === "research") {
      state.rqFocus = (sub && DATA.research[sub]) ? sub : null;
      state.trail = (openInsp && state.rqFocus) ? [`rq:${state.rqFocus}`] : [];
      state.inspectorOpen = Boolean(openInsp && state.trail.length);
    }
    renderAll(true);
  }

  /* =========================================================================
     REAL DYNAMIC MARKDOWN LOADER (concept-baseline.md -> HTML fallback -> file:// graceful)
     ========================================================================= */
  function renderInlineMd(text) {
    return esc(text)
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function sliceMarkdownByAnchor(markdown, anchorKey) {
    const marker = `<a id="${anchorKey}"></a>`;
    const idx = markdown.indexOf(marker);
    if (idx < 0) return null;

    const tail = markdown.slice(idx + marker.length).trimStart().replace(/```[\s\S]*?```/g, "").split(/\r?\n/);
    const firstLine = tail.shift() || "";
    const level = (/^#+/.exec(firstLine)?.[0].length) || 2;
    const lines = [];
    for (const line of tail) {
      const m = /^#+\s/.exec(line);
      if (m && m[0].trim().length <= level) break;
      if (line.trim() && !/^<a id=/.test(line.trim())) lines.push(line);
    }

    let html = "";
    let inTable = false;
    let tableHeaderDone = false;
    let inList = false;

    const closeGroups = () => {
      if (inTable) { html += "</tbody></table></div>"; inTable = false; tableHeaderDone = false; }
      if (inList) { html += "</ul>"; inList = false; }
    };

    for (const raw of lines) {
      const t = raw.trim();
      if (/^#{2,4}\s/.test(t)) {
        closeGroups();
        html += `<h3>${renderInlineMd(t.replace(/^#+\s+/, ""))}</h3>`;
      } else if (t.startsWith("|")) {
        if (/^\|[\s|:-]+\|$/.test(t)) continue;
        const cells = t.slice(1, -1).split("|").map((c) => c.trim());
        if (!inTable) {
          closeGroups();
          html += `<div class="md-table-wrap"><table class="md-table"><thead><tr>${cells.map((c) => `<th>${renderInlineMd(c)}</th>`).join("")}</tr></thead><tbody>`;
          inTable = true;
          tableHeaderDone = true;
        } else if (tableHeaderDone) {
          html += `<tr>${cells.map((c) => `<td>${renderInlineMd(c)}</td>`).join("")}</tr>`;
        }
      } else if (t.startsWith("- ")) {
        if (!inList) { closeGroups(); html += "<ul>"; inList = true; }
        html += `<li>${renderInlineMd(t.slice(2))}</li>`;
      } else {
        closeGroups();
        html += `<p>${renderInlineMd(t)}</p>`;
      }
    }
    closeGroups();
    return html || null;
  }

  async function getBaselineReader() {
    if (location.protocol === "file:") {
      return { mode: "file-offline", rawMarkdown: null, getSection: () => null };
    }
    if (!baselineLoaderPromise) {
      baselineLoaderPromise = (async () => {
        try {
          const res = await fetch(DATA.baselineFile);
          if (res.ok) {
            const text = await res.text();
            if (/^#\s+HerbLens/m.test(text)) {
              return { mode: "markdown", rawMarkdown: text, getSection: (key) => sliceMarkdownByAnchor(text, key) };
            }
          }
        } catch { /* fallback below */ }

        try {
          const res = await fetch("concept-baseline.html");
          if (res.ok) {
            const doc = new DOMParser().parseFromString(await res.text(), "text/html");
            return {
              mode: "html-fallback",
              rawMarkdown: null,
              getSection: (key) => {
                const anchor = doc.getElementById(key);
                if (!anchor) return null;
                const heads = [...doc.querySelectorAll("h1,h2,h3,h4")];
                const start = heads.find((h) => h === anchor || h.contains(anchor) || (anchor.compareDocumentPosition(h) & Node.DOCUMENT_POSITION_FOLLOWING));
                if (!start) return null;
                const lvl = Number(start.tagName.slice(1));
                const next = heads.slice(heads.indexOf(start) + 1).find((h) => Number(h.tagName.slice(1)) <= lvl);
                const range = doc.createRange();
                range.selectNodeContents(start.closest("article, main") || doc.body);
                range.setStartAfter(start);
                if (next) range.setEndBefore(next);
                const frag = range.cloneContents();
                const blocks = [...frag.querySelectorAll("p,li,tr,h3,h4")].filter((el) => !el.parentElement?.closest("li,tr"));
                return blocks.map((el) => {
                  const txt = el.tagName === "TR"
                    ? [...el.querySelectorAll("th,td")].map((c) => c.textContent.trim()).join(" · ")
                    : el.textContent.trim();
                  return txt ? `<p>${esc(txt)}</p>` : "";
                }).join("");
              }
            };
          }
        } catch { /* unavailable */ }

        return { mode: "unavailable", rawMarkdown: null, getSection: () => null };
      })();
    }
    return baselineLoaderPromise;
  }

  /* =========================================================================
     SHARED BLOCK-STYLE CONTEXT BODY (ZERO LIST ARROWS, ZERO INFINITE CRUMBS)
     ========================================================================= */
  const CONCEPT_RQ_MAP = {
    skill: "rq1", task: "rq1", artifact: "rq1",
    kb: "rq2", rag: "rq2", evidence: "rq2", citation: "rq2"
  };

  function renderRelatedTile(eid, switchAction = "ctx-switch") {
    const t = resolveEntity(eid);
    if (!t) return "";
    if (t.kind === "research") {
      return `
        <button type="button" class="rel-tile rq-tile" data-action="focus-rq" data-key="${esc(t.id.slice(3))}">
          <span class="rel-tile-code">${esc(t.code)} · ${esc(t.title)}</span>
          <span class="rel-tile-sub">${esc(t.question)}（进入研究页）</span>
        </button>
      `;
    }
    if (t.kind === "decision") {
      return `
        <button type="button" class="rel-tile" data-action="${switchAction}" data-entity="${esc(eid)}">
          <span class="rel-tile-code">${esc(t.code)}</span>
          <span class="rel-tile-sub">${esc(t.title)}</span>
        </button>
      `;
    }
    if (t.kind === "concept") {
      return `
        <button type="button" class="rel-tile" data-action="${switchAction}" data-entity="${esc(eid)}">
          <span class="rel-tile-title">${esc(t.name)}</span>
          <span class="rel-tile-sub">${esc(t.zh)}</span>
        </button>
      `;
    }
    return `
      <button type="button" class="rel-tile" data-action="${switchAction}" data-entity="${esc(eid)}">
        <span class="rel-tile-title">${esc(entityLabel(t))}</span>
        <span class="rel-tile-sub">${esc(t.sub || "")}</span>
      </button>
    `;
  }

  function renderEntityDetailBlocks(ent, switchAction = "ctx-switch") {
    if (!ent) return { badge: "", bodyHtml: "", srcKey: "architecture", secondaryBtn: "" };
    const srcKey = ent.source || "reading";

    if (ent.kind === "concept") {
      const conceptRels = (ent.rels || []).filter((r) => r.id.startsWith("concept:"));
      const rqKey = CONCEPT_RQ_MAP[ent.id.slice(8)] || null;
      const colsCls = conceptRels.length === 3 ? "cols-3" : (conceptRels.length === 1 ? "cols-1" : "");
      return {
        badge: ent.id === "concept:safety" ? "安全边界" : "核心构件",
        srcKey,
        secondaryBtn: state.view !== "concepts"
          ? `<button type="button" class="ctx-mini-btn mono" data-action="go-concept" data-key="${esc(ent.id.slice(8))}">概念图鉴</button>`
          : "",
        bodyHtml: `
          <div>
            <div style="display:flex;align-items:baseline;justify-content:space-between;gap:8px;">
              <h3 style="margin:0;font-size:21px;font-weight:650;letter-spacing:-0.02em;">${esc(ent.name)}</h3>
              <span style="font-size:12.5px;color:var(--ink-muted);">${esc(ent.zh)}</span>
            </div>
            <p style="margin:8px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.65;">${esc(ent.def)}</p>
          </div>
          ${ent.pitfall ? `
            <div class="pitfall-callout">
              <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-amber);margin-bottom:3px;">易混边界</div>
              <div>${esc(ent.pitfall)}</div>
            </div>
          ` : ""}
          ${conceptRels.length ? `
            <div class="rel-group">
              <div class="rel-group-label">相关概念</div>
              <div class="rel-tile-grid ${colsCls}">
                ${conceptRels.map((r) => renderRelatedTile(r.id, switchAction)).join("")}
              </div>
            </div>
          ` : ""}
          ${ent.decisions?.length ? `
            <div class="rel-group">
              <div class="rel-group-label">关联决策</div>
              <div class="rel-tile-grid ${ent.decisions.length === 1 ? "cols-1" : ""}">
                ${ent.decisions.map((did) => renderRelatedTile(did, switchAction)).join("")}
              </div>
            </div>
          ` : ""}
          ${rqKey ? `
            <div class="rel-group">
              <div class="rel-group-label">研究路径</div>
              <div class="rel-tile-grid cols-1">
                ${renderRelatedTile(`rq:${rqKey}`, switchAction)}
              </div>
            </div>
          ` : ""}
          <div class="rel-group">
            <div class="rel-group-label">核心职责</div>
            <div style="font-size:12.5px;color:var(--ink-secondary);line-height:1.6;background:var(--bg-canvas);border:1px solid var(--border-hairline);border-radius:8px;padding:9px 11px;">${esc(ent.duty)}</div>
          </div>
        `
      };
    }

    if (ent.kind === "task") {
      const conceptIds = (ent.rels || []).filter((r) => r.id.startsWith("concept:")).map((r) => r.id);
      const decIds = (ent.rels || []).filter((r) => r.id.startsWith("dec:")).map((r) => r.id);
      const rqIds = (ent.rels || []).filter((r) => r.id.startsWith("rq:")).map((r) => r.id);
      return {
        badge: "课题任务",
        srcKey,
        secondaryBtn: `<button type="button" class="ctx-mini-btn mono" style="color:var(--accent-pine);font-weight:600;" data-action="go-arch" data-mech="${ent.archTarget.mech}" data-case="${ent.archTarget.caseId}">机制推演 →</button>`,
        bodyHtml: `
          <div>
            <h3 style="margin:0;font-size:20px;font-weight:650;letter-spacing:-0.02em;">${esc(ent.title)}</h3>
            <div style="font-size:12px;color:var(--ink-muted);margin-top:2px;">${esc(ent.sub)}</div>
            <p style="margin:8px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.65;">${esc(ent.scenario)}</p>
          </div>
          <div class="pitfall-callout" style="border-left-color:var(--semantic-safety);background:var(--semantic-safety-soft);">
            <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-safety);margin-bottom:3px;">服务与安全边界</div>
            <div>${esc(ent.boundary)}</div>
          </div>
          <div class="rel-group">
            <div class="rel-group-label">输入与预期输出</div>
            <div style="font-size:12.5px;color:var(--ink-secondary);line-height:1.58;background:var(--bg-canvas);border:1px solid var(--border-hairline);border-radius:8px;padding:9px 11px;">${esc(ent.io)}</div>
          </div>
          ${conceptIds.length ? `
            <div class="rel-group">
              <div class="rel-group-label">相关概念</div>
              <div class="rel-tile-grid ${conceptIds.length === 1 ? "cols-1" : ""}">
                ${conceptIds.map((id) => renderRelatedTile(id, switchAction)).join("")}
              </div>
            </div>
          ` : ""}
          ${decIds.length ? `
            <div class="rel-group">
              <div class="rel-group-label">关联决策</div>
              <div class="rel-tile-grid ${decIds.length === 1 ? "cols-1" : ""}">
                ${decIds.map((id) => renderRelatedTile(id, switchAction)).join("")}
              </div>
            </div>
          ` : ""}
          ${rqIds.length ? `
            <div class="rel-group">
              <div class="rel-group-label">研究路径</div>
              <div class="rel-tile-grid cols-1">
                ${rqIds.map((id) => renderRelatedTile(id, switchAction)).join("")}
              </div>
            </div>
          ` : ""}
        `
      };
    }

    if (ent.kind === "decision") {
      const o = ent.option;
      return {
        badge: `设计决策 · ${ent.code}`,
        srcKey,
        secondaryBtn: state.view !== "decisions"
          ? `<button type="button" class="ctx-mini-btn mono" data-action="go-dec" data-key="${esc(ent.code)}">决策 QOC</button>`
          : "",
        bodyHtml: `
          <div>
            <h3 style="margin:0;font-size:17.5px;font-weight:650;line-height:1.35;${o.state === "pruned" ? "text-decoration:line-through;opacity:0.75;" : ""}">${esc(o.label)}</h3>
            <div style="font-size:12px;color:var(--ink-muted);margin-top:4px;">议题：${esc(ent.question)}</div>
          </div>
          <div class="pro-box">
            <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--accent-pine);margin-bottom:4px;">+ 支持理由</div>
            ${o.pros.map((p) => `<div style="margin-bottom:3px;">· ${esc(p)}</div>`).join("")}
          </div>
          <div class="pitfall-callout">
            <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-amber);margin-bottom:4px;">− 代价与边界</div>
            ${o.cons.map((c) => `<div style="margin-bottom:3px;">· ${esc(c)}</div>`).join("")}
          </div>
          <div class="rel-group">
            <div class="rel-group-label">后果与验证</div>
            <div style="font-size:12.5px;color:var(--ink-secondary);line-height:1.6;background:var(--bg-canvas);border:1px solid var(--border-hairline);border-radius:8px;padding:9px 11px;">
              <div><strong style="color:var(--ink-primary);">后果：</strong>${esc(o.consequence)}</div>
              <div style="margin-top:4px;"><strong style="color:var(--ink-primary);">验证：</strong>${esc(o.confirm)}</div>
            </div>
          </div>
          ${o.rqRef ? `
            <div class="rel-group">
              <div class="rel-group-label">研究路径</div>
              <div class="rel-tile-grid cols-1">${renderRelatedTile(o.rqRef, switchAction)}</div>
            </div>
          ` : ""}
        `
      };
    }

    if (ent.kind === "research") {
      return {
        badge: ent.status,
        srcKey,
        secondaryBtn: `<button type="button" class="ctx-mini-btn mono" style="color:var(--accent-pine);font-weight:600;" data-action="focus-rq" data-key="${ent.id.slice(3)}">进入研究页 →</button>`,
        bodyHtml: `
          <div>
            <h3 style="margin:0;font-size:19px;font-weight:650;">${esc(ent.code)} ${esc(ent.title)}</h3>
            <p style="margin:6px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.62;">${esc(ent.fullQuestion)}</p>
          </div>
          <div class="pro-box"><div class="mono" style="font-size:10.5px;font-weight:700;color:var(--accent-pine);margin-bottom:3px;">候选研究假设</div><div>${esc(ent.hypothesis)}</div></div>
          <div class="rel-group">
            <div class="rel-group-label">系统落点</div>
            <div class="rel-tile-grid">${ent.systemAnchors.map((aid) => renderRelatedTile(aid, switchAction)).join("")}</div>
          </div>
        `
      };
    }

    return {
      badge: "易混辨析",
      srcKey,
      secondaryBtn: "",
      bodyHtml: `
        <div>
          <h3 style="margin:0;font-size:18px;font-weight:650;">${esc(ent.title)}</h3>
          <p style="margin:6px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.62;">${esc(ent.summary)}</p>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px;">
          ${(ent.rows || []).map((r) => `
            <div style="padding:10px 12px;border-radius:8px;background:var(--bg-canvas);border:1px solid var(--border-hairline);">
              <div style="font-weight:650;font-size:13px;color:var(--accent-pine);">${esc(r.term)}</div>
              <div style="font-size:12.5px;margin-top:3px;">${esc(r.role)}</div>
              <div style="font-size:11.5px;color:var(--ink-muted);margin-top:3px;">${esc(r.ex)}</div>
            </div>
          `).join("")}
        </div>
      `
    };
  }

  /* =========================================================================
     REGION 1: DESKTOP-FIRST 70:30 BLUEPRINT + EMBEDDED CONTEXT PANEL
     ========================================================================= */
  function renderEntityFocusBar(eid, clearAction = "clear-focus", extraBtn = "") {
    const ent = resolveEntity(eid);
    if (!ent) return "";
    const summary = ent.scenario || ent.def || ent.summary || ent.fullQuestion || (ent.option ? ent.option.consequence : "");
    const isAmber = ent.kind === "contrast";
    return `
      <div class="focus-strip ${isAmber ? "amber" : ""}">
        <div class="focus-strip-main">
          <strong style="color:${isAmber ? "var(--semantic-amber)" : "var(--accent-pine)"};">${esc(entityLabel(ent))}：</strong>${esc(summary)}
        </div>
        <div class="focus-strip-actions">
          ${extraBtn}
          <button type="button" class="focus-action-btn" data-action="open-detail" data-entity="${esc(eid)}">查看详情与原文 ↗</button>
          <button type="button" class="focus-ghost-btn mono" data-action="${esc(clearAction)}" aria-label="清除高亮">✕</button>
        </div>
      </div>
    `;
  }

  function renderBlueprintContextPanel() {
    const ent = state.focusEntity ? resolveEntity(state.focusEntity) : null;
    if (!ent) {
      return `
        <aside class="context-panel" aria-label="全景上下文解读">
          <div class="ctx-head">
            <span class="layer-badge auth">全景导览 · 基线 v0.4</span>
          </div>
          <div class="ctx-body">
            <div>
              <h3 style="margin:0;font-size:20px;font-weight:650;letter-spacing:-0.02em;">HerbLens 系统总览</h3>
              <p style="margin:8px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.65;">已基于 <strong>Django 6 + Pydantic AI + Vue 3</strong> 落地工程原型，并配套独立本地检索质量工程（<strong>Quality v0.1</strong>）：由统一双模式入口与 <strong>Agent</strong> 协同「内置专业方法论」「受控 Tool」与「共享知识库试点」，在全链路医疗安全红线内服务四项课题任务。</p>
            </div>
            <div class="pro-box" style="font-size:12.5px;">
              点击左侧任务、系统构件或下方关联块，可在此原位切换解读；完整机制与独立质量工程已拆分为「架构」6 个低密度页签。
            </div>
            <div class="rel-group">
              <div class="rel-group-label">核心构件</div>
              <div class="rel-tile-grid">
                ${["concept:agent", "concept:skill", "concept:rag", "concept:tool"].map((id) => renderRelatedTile(id, "bp-ctx-switch")).join("")}
              </div>
            </div>
            <div class="rel-group">
              <div class="rel-group-label">关键设计决策</div>
              <div class="rel-tile-grid">
                ${["dec:D05", "dec:D15"].map((id) => renderRelatedTile(id, "bp-ctx-switch")).join("")}
              </div>
            </div>
            <div class="rel-group">
              <div class="rel-group-label">研究路径</div>
              <div class="rel-tile-grid cols-1">
                ${renderRelatedTile("rq:rq1", "bp-ctx-switch")}
                ${renderRelatedTile("rq:rq2", "bp-ctx-switch")}
              </div>
            </div>
          </div>
          <div class="ctx-foot">
            <button type="button" class="ctx-source-btn" data-action="open-source" data-key="architecture">
              <span>📖 展开权威原文（§4 概念架构）</span>
              <span class="mono" style="font-size:11px;">↗</span>
            </button>
          </div>
        </aside>
      `;
    }

    const detail = renderEntityDetailBlocks(ent, "bp-ctx-switch");
    const srcLabel = DATA.chapters[detail.srcKey] || detail.srcKey;
    const hasPrev = state.trail.length > 1;
    return `
      <aside class="context-panel" aria-label="当前节点上下文详情">
        <div class="ctx-head">
          <span class="layer-badge auth">${esc(detail.badge)}</span>
          <div class="ctx-nav-actions">
            ${hasPrev ? `<button type="button" class="ctx-mini-btn" data-action="ctx-back">← 返回</button>` : ""}
            ${detail.secondaryBtn}
            <button type="button" class="ctx-mini-btn" data-action="clear-bp" title="恢复全景总览" aria-label="恢复全景总览">✕</button>
          </div>
        </div>
        <div class="ctx-body">${detail.bodyHtml}</div>
        <div class="ctx-foot">
          <button type="button" class="ctx-source-btn" data-action="open-source" data-key="${esc(detail.srcKey)}">
            <span>📖 展开权威原文（${esc(srcLabel.split(" ")[0])}）</span>
            <span class="mono" style="font-size:11px;">↗</span>
          </button>
        </div>
      </aside>
    `;
  }

  function renderBlueprint() {
    const sc = state.bpScenario === "all" ? null : DATA.tasks[state.bpScenario];
    const focusEnt = resolveEntity(state.focusEntity);

    // Map any selected concept cleanly onto the 4-column schematic slot
    const slotMap = {
      conversation: "agent", agent: "agent", llm: "agent", context: "agent",
      skill: "method", capability: "method", task: "method",
      tool: "tool",
      kb: "rag", rag: "rag", evidence: "rag", citation: "rag",
      artifact: "output", message: "output",
      safety: "safety"
    };
    const activeSlot = focusEnt?.kind === "concept" ? (slotMap[focusEnt.id.slice(8)] || null) : null;

    // Task -> schematic slot highlighting (decouples Herb Recognition Tool from RQ1 Skill!)
    const taskSlots = {
      consult: ["agent", "method", "rag", "output"],
      qa: ["agent", "rag", "output"],
      lit: ["agent", "rag", "output"],
      herb: ["agent", "tool", "rag", "output"]
    };
    const litSlots = sc ? (taskSlots[state.bpScenario] || []) : null;
    const isLitSlot = (slot) => (litSlots ? litSlots.includes(slot) : true);

    const cardStyle = (slot) => {
      if (activeSlot === slot) return { fill: "#E9F2ED", stroke: "#1C4B39", text: "#141C18", sub: "#365044", sw: 2 };
      if (sc && isLitSlot(slot)) return { fill: "#F1F7F4", stroke: "#2A6A51", text: "#141C18", sub: "#4A5951", sw: 1.5 };
      return { fill: "#FFFFFF", stroke: "#CFD7C8", text: "#141C18", sub: "#67766E", sw: 1.15 };
    };

    const edgeAttr = (lit) => {
      if (sc) {
        return lit
          ? `stroke="#1C4B39" stroke-width="1.95" opacity="0.95"`
          : `stroke="#CFD7C8" stroke-width="1.2" opacity="0.24"`;
      }
      return `stroke="#5B6E64" stroke-width="1.4" opacity="0.82"`;
    };
    const flowPath = (d, lit, aliveInAll = true) => {
      if (sc) {
        return lit ? `<path class="flow-active" d="${d}" fill="none" stroke="#1C4B39" stroke-width="2" stroke-linecap="round" opacity="0.9"/>` : "";
      }
      return aliveInAll ? `<path class="flow-alive" d="${d}" fill="none" stroke="#2A6A51" stroke-width="1.6" stroke-linecap="round" opacity="0.46"/>` : "";
    };

    const taskRows = [
      { k: "consult", y: 56, cy: 77, label: "中医问诊", icon: "M6 3v5a4 4 0 0 0 8 0V3M10 12v4a3 3 0 0 0 6 0v-2m0 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z" },
      { k: "qa", y: 106, cy: 127, label: "中医药知识问答", icon: "M3 5.5A2.5 2.5 0 0 1 5.5 3H10v13H5.5A2.5 2.5 0 0 0 3 18.5V5.5Zm14 0A2.5 2.5 0 0 0 14.5 3H10v13h4.5a2.5 2.5 0 0 1 2.5 2.5V5.5Z" },
      { k: "lit", y: 156, cy: 177, label: "医学文献问答", icon: "M4 4h12v13H4V4Zm3 4h6m-6 3h6m-6 3h4" },
      { k: "herb", y: 206, cy: 227, label: "中药材识别", icon: "M4 16c2-6 7-10 13-11-1 6-5 11-11 11Zm0 0 6-6" }
    ];

    const nAgent = cardStyle("agent");
    const nMethod = cardStyle("method");
    const nTool = cardStyle("tool");
    const nRag = cardStyle("rag");
    const nOut = cardStyle("output");

    const pToMethod = "M 386 153 L 408 153 L 408 89 L 430 89";
    const pToTool   = "M 386 153 L 430 153";
    const pToRag    = "M 386 153 L 408 153 L 408 217 L 430 217";
    const pMethodOut = "M 666 89 L 688 89 L 688 153 L 710 153";
    const pToolOut   = "M 666 153 L 710 153";
    const pRagOut    = "M 666 217 L 688 217 L 688 153 L 710 153";

    const keyCards = [
      { id: "concept:agent", name: "Agent", role: "Pydantic AI 核心", desc: "统一双模式入口、Main Graph 编排与后台异步 Observer 维护。", icon: "M12 4v3m-6 5a6 6 0 0 1 12 0v3a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-3Zm3.5 1h.01M14.5 13h.01" },
      { id: "concept:skill", name: "Skill", role: "Inquire Tree", desc: "已落地 8 文件四阶段中医问诊规范，渐进式加载、可追问可收束。", icon: "M12 3 3 8l9 5 9-5-9-5ZM3 13l9 5 9-5M3 17l9 5 9-5" },
      { id: "concept:rag", name: "RAG", role: "共享知识试点", desc: "4 表元数据 + 痞满 4 篇试点 + 受限全文防外发门禁，支撑可核查溯源。", icon: "M4 7c0-1.66 3.58-3 8-3s8 1.34 8 3-3.58 3-8 3-8-1.34-8-3Zm0 5c0 1.66 3.58 3 8 3s8-1.34 8-3M4 7v10c0 1.66 3.58 3 8 3s8-1.34 8-3V7" },
      { id: "concept:safety", name: "Safety", role: "安全与隐私门禁", desc: "单次问诊急症隔离、受限文献防外发、无痕 0 落库与日志脱敏。", safety: true, icon: "M12 3 5 6v5c0 4.8 3 8.8 7 10 4-1.2 7-5.2 7-10V6l-7-3Zm-2.5 9.2 1.8 1.8 3.6-3.8" }
    ];

    return `
      <div class="desktop-first-notice">当前为窄屏阅读视图；Atlas 以桌面端深度审阅为主，建议在电脑浏览器打开以获得双栏全景体验。</div>

      <div class="bp-split">
        <div class="bp-main">
          <div class="bp-header">
            <div class="eyebrow">
              <span>PROJECT BLUEPRINT / 项目全景</span>
              <span class="status-chip live">基线 v0.4 · 含 Quality 质量工程</span>
            </div>
            <h1 class="bp-title">HerbLens 本草之镜 · 项目全景</h1>
            <p class="bp-sub">面向普通用户的可信中医智能问诊与知识服务系统，围绕“做得专业”与“说得有据”两条研究主线展开。</p>
          </div>

          <div class="bp-goal-strip">
            <span class="bp-goal-label">HerbLens 核心目标</span>
            <span class="bp-goal-item"><span class="bp-rq-tag">RQ1</span>让专业任务执行规范、可追问、过程可审核</span>
            <span class="bp-goal-item"><span class="bp-rq-tag">RQ2</span>让医学回答有据可查、证据可溯源、不足时诚实说明局限</span>
          </div>

          <div class="bp-diagram-stage desktop-svg-only">
            <svg class="svg-diagram" viewBox="0 0 876 330" role="img" aria-label="HerbLens 项目全景架构示意图">
              <defs>
                <marker id="bp-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 1 2 L 8 5 L 1 8 Z" fill="#1C4B39"/></marker>
                <marker id="bp-arr-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 1 2 L 8 5 L 1 8 Z" fill="#5B6E64"/></marker>
              </defs>

              <!-- 4 Clean Column Headers -->
              <text x="92" y="18" text-anchor="middle" font-size="12.5" font-weight="650" fill="#1E2B24">01 课题任务</text>
              <text x="92" y="34" text-anchor="middle" font-size="11" fill="#718078">（用户需求）</text>

              <text x="306" y="18" text-anchor="middle" font-size="12.5" font-weight="650" fill="#1E2B24">02 统一对话入口</text>
              <text x="306" y="34" text-anchor="middle" font-size="11" fill="#718078">（正式账户 / 无痕临时）</text>

              <text x="549" y="18" text-anchor="middle" font-size="12.5" font-weight="650" fill="#1E2B24">03 研究双轮与受控工具</text>
              <text x="549" y="34" text-anchor="middle" font-size="11" fill="#718078">（按需调度，非必经全部）</text>

              <text x="793" y="18" text-anchor="middle" font-size="12.5" font-weight="650" fill="#1E2B24">04 系统产出</text>
              <text x="793" y="34" text-anchor="middle" font-size="11" fill="#718078">（回复与专业产物）</text>

              <!-- Left Bus: 4 Tasks -> Agent (Smooth orthogonal, zero crossing) -->
              ${taskRows.map((t) => {
                const isThis = state.bpScenario === t.k;
                const d = `M 184 ${t.cy} L 204 ${t.cy} L 204 153`;
                return `
                  <path class="svg-edge" d="${d}" fill="none" stroke-linejoin="round" ${edgeAttr(isThis)}/>
                  ${flowPath(`${d} L 224 153`, isThis, false)}
                `;
              }).join("")}
              <path class="svg-edge" d="M 204 153 L 224 153" fill="none" stroke="${sc ? "#1C4B39" : "#5B6E64"}" stroke-width="${sc ? 1.95 : 1.4}" marker-end="url(#${sc ? "bp-arr-pine" : "bp-arr-muted"})"/>

              <!-- Center Split: Agent -> RQ1 Method / Shared Tool / RQ2 Knowledge -->
              <path class="svg-edge" d="${pToMethod}" fill="none" stroke-linejoin="round" ${edgeAttr(isLitSlot("method"))} marker-end="url(#${sc && isLitSlot("method") ? "bp-arr-pine" : "bp-arr-muted"})"/>
              ${flowPath(pToMethod, isLitSlot("method"), true)}

              <path class="svg-edge" d="${pToTool}" fill="none" ${edgeAttr(isLitSlot("tool"))} stroke-dasharray="4 3" marker-end="url(#${sc && isLitSlot("tool") ? "bp-arr-pine" : "bp-arr-muted"})"/>
              ${flowPath(pToTool, isLitSlot("tool"), false)}

              <path class="svg-edge" d="${pToRag}" fill="none" stroke-linejoin="round" ${edgeAttr(isLitSlot("rag"))} marker-end="url(#${sc && isLitSlot("rag") ? "bp-arr-pine" : "bp-arr-muted"})"/>
              ${flowPath(pToRag, isLitSlot("rag"), true)}

              <!-- Right Merge: 3 Engines -> Output -->
              <path class="svg-edge" d="${pMethodOut}" fill="none" stroke-linejoin="round" ${edgeAttr(isLitSlot("method"))}/>
              ${flowPath(pMethodOut, isLitSlot("method"), true)}

              <path class="svg-edge" d="${pToolOut}" fill="none" ${edgeAttr(isLitSlot("tool"))} stroke-dasharray="4 3"/>
              ${flowPath(pToolOut, isLitSlot("tool"), false)}

              <path class="svg-edge" d="${pRagOut}" fill="none" stroke-linejoin="round" ${edgeAttr(isLitSlot("rag"))}/>
              ${flowPath(pRagOut, isLitSlot("rag"), true)}

              <path class="svg-edge" d="M 688 153 L 710 153" fill="none" stroke="${sc ? "#1C4B39" : "#5B6E64"}" stroke-width="${sc ? 1.95 : 1.4}" marker-end="url(#${sc ? "bp-arr-pine" : "bp-arr-muted"})"/>

              <!-- Column 1: 4 Mandatory Tasks -->
              ${taskRows.map((t) => {
                const isAct = state.bpScenario === t.k;
                const dim = sc && !isAct;
                return `
                  <g class="svg-click ${dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-pressed="${isAct}" aria-label="选择任务：${t.label}" data-action="bp-toggle" data-key="${t.k}">
                    <rect class="box" x="1" y="${t.y}" width="183" height="42" rx="9" fill="${isAct ? "#1C4B39" : "#FFFFFF"}" stroke="${isAct ? "#1C4B39" : "#CFD7C8"}" stroke-width="${isAct ? 1.6 : 1.1}"/>
                    <g transform="translate(15, ${t.y + 11}) scale(0.95)" fill="none" stroke="${isAct ? "#E9F2ED" : "#2A6A51"}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${t.icon}"/></g>
                    <text x="41" y="${t.y + 26}" font-size="13.5" font-weight="600" fill="${isAct ? "#FFFFFF" : "#141C18"}">${t.label}</text>
                  </g>
                `;
              }).join("")}

              <!-- Column 2: Conversation + Agent Unified Core -->
              <g class="svg-click ${sc && !isLitSlot("agent") ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="查看 Agent 核心" data-action="bp-select-node" data-entity="concept:agent">
                <rect class="box" x="226" y="99" width="160" height="108" rx="11" fill="${nAgent.fill}" stroke="${nAgent.stroke}" stroke-width="${nAgent.sw}"/>
                <g transform="translate(294, 114)" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 2v3m-6 5a6 6 0 0 1 12 0v3a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-3Zm3.5 1h.01M14.5 11h.01"/>
                </g>
                <text x="306" y="160" text-anchor="middle" font-size="16" font-weight="700" fill="${nAgent.text}">Agent 核心</text>
                <text x="306" y="182" text-anchor="middle" font-size="11" fill="${nAgent.sub}">Main Graph · L1–L7 · 异步观察</text>
              </g>

              <!-- Column 3 Upper: RQ1 Built-in Methodology Engine (Skill · Capability) -->
              <g class="svg-click ${sc && !isLitSlot("method") ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="查看内置专业方法论" data-action="bp-select-node" data-entity="concept:skill">
                <rect class="box" x="432" y="52" width="234" height="74" rx="10" fill="${nMethod.fill}" stroke="${nMethod.stroke}" stroke-width="${nMethod.sw}"/>
                <rect x="444" y="61" width="92" height="19" rx="9.5" fill="#E6F1EB"/>
                <text x="490" y="74" text-anchor="middle" font-size="10" font-weight="650" fill="#1C4B39">RQ1 · 做得专业</text>
                <g transform="translate(444, 86) scale(0.86)" fill="none" stroke="#1C4B39" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 3 8l9 5 9-5-9-5ZM3 13l9 5 9-5M3 17l9 5 9-5"/></g>
                <text x="472" y="101" font-size="14.5" font-weight="700" fill="${nMethod.text}">内置专业方法论</text>
                <text x="472" y="117" font-size="11" class="mono" fill="${nMethod.sub}">Skill · Capability</text>
              </g>

              <!-- Column 3 Middle: Shared Controlled Tool Interface (Independent from RQ1 Skill!) -->
              <g class="svg-click ${sc && !isLitSlot("tool") ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="查看受控 Tool 执行接口" data-action="bp-select-node" data-entity="concept:tool">
                <rect class="box" x="432" y="136" width="234" height="34" rx="8" fill="${nTool.fill}" stroke="${nTool.stroke}" stroke-width="${nTool.sw}" stroke-dasharray="${activeSlot === "tool" || (sc && isLitSlot("tool")) ? "" : "4 3"}"/>
                <text x="444" y="157" font-size="12" font-weight="650" fill="${nTool.text}">受控 Tool</text>
                <text x="654" y="157" text-anchor="end" font-size="10.5" fill="${nTool.sub}">视觉识图 · 检索等受控直调</text>
              </g>

              <!-- Column 3 Lower: RQ2 Trustworthy Knowledge Engine -->
              <g class="svg-click ${sc && !isLitSlot("rag") ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="查看可信知识增强" data-action="bp-select-node" data-entity="concept:rag">
                <rect class="box" x="432" y="180" width="234" height="74" rx="10" fill="${nRag.fill}" stroke="${nRag.stroke}" stroke-width="${nRag.sw}"/>
                <rect x="444" y="189" width="92" height="19" rx="9.5" fill="#E6F1EB"/>
                <text x="490" y="202" text-anchor="middle" font-size="10" font-weight="650" fill="#1C4B39">RQ2 · 说得有据</text>
                <g transform="translate(444, 214) scale(0.86)" fill="none" stroke="#1C4B39" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7c0-1.66 3.58-3 8-3s8 1.34 8 3-3.58 3-8 3-8-1.34-8-3Zm0 5c0 1.66 3.58 3 8 3s8-1.34 8-3M4 7v10c0 1.66 3.58 3 8 3s8-1.34 8-3V7"/></g>
                <text x="472" y="229" font-size="14.5" font-weight="700" fill="${nRag.text}">可信知识增强</text>
                <text x="472" y="245" font-size="11" class="mono" fill="${nRag.sub}">Knowledge · RAG · Evidence</text>
              </g>

              <!-- Column 4: Output & Artifacts -->
              <g class="svg-click ${sc && !isLitSlot("output") ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="查看可信回答与专业产物" data-action="bp-select-node" data-entity="concept:artifact">
                <rect class="box" x="712" y="99" width="163" height="108" rx="11" fill="${nOut.fill}" stroke="${nOut.stroke}" stroke-width="${nOut.sw}"/>
                <g transform="translate(782, 111)" fill="none" stroke="#1C4B39" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h9l4 4v13H6V3Zm8 0v4h4M9 11h7M9 15h5"/></g>
                <text x="793" y="156" text-anchor="middle" font-size="14.5" font-weight="700" fill="${nOut.text}">可信回答 / 专业产物</text>
                <text x="793" y="177" text-anchor="middle" font-size="11.5" fill="${nOut.sub}">SSE 回复 · 文献溯源</text>
                <text x="793" y="194" text-anchor="middle" font-size="11.5" fill="${nOut.sub}">7 模块报告 · .md / .json</text>
              </g>

              <!-- Bottom Safety Datum Strip -->
              <g class="svg-click" tabindex="0" role="button" aria-label="查看全链路医疗安全与隐私约束" data-action="bp-select-node" data-entity="concept:safety">
                <rect class="box" x="1" y="278" width="874" height="44" rx="9" fill="${activeSlot === "safety" ? "#F8E5E2" : "#FCF3F1"}" stroke="${activeSlot === "safety" ? "#9F2D20" : "#E5BCB4"}" stroke-width="${activeSlot === "safety" ? 1.8 : 1.15}"/>
                <g transform="translate(18, 289) scale(0.92)" fill="none" stroke="#9F2D20" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 5 6v5c0 4.8 3 8.8 7 10 4-1.2 7-5.2 7-10V6l-7-3Zm-2.5 9.2 1.8 1.8 3.6-3.8"/></g>
                <text x="46" y="305" font-size="13" font-weight="650" fill="#9F2D20">Safety · 全链路医疗安全与隐私约束</text>
                <line x1="286" y1="290" x2="286" y2="310" stroke="#E5BCB4" stroke-width="1"/>
                <text x="302" y="305" font-size="12" fill="#8C3025">单次问诊急症隔离 · 本地受限文献防外发 · 日志脱敏 · 不确诊不开方 · 不足明示局限</text>
              </g>
            </svg>
          </div>

          <div class="mobile-flow-stack">
            <div class="seg-bar">
              ${Object.entries(DATA.tasks).map(([k, t]) => `
                <button type="button" class="seg-btn ${state.bpScenario === k ? "active" : ""}" style="padding:5px 9px;font-size:12px;" data-action="bp-toggle" data-key="${k}">${esc(t.title)}</button>
              `).join("")}
            </div>
            <button type="button" class="m-flow-card ${sc && isLitSlot("agent") ? "lit" : ""}" data-action="bp-select-node" data-entity="concept:agent"><strong>02 · 统一对话入口 · Agent 核心</strong><div style="font-size:12px;color:var(--ink-secondary);">意图理解 · 风险初筛 · 按需编排</div></button>
            <div class="m-arrow">↓ 按需调度</div>
            <div class="m-branch-pair">
              <button type="button" class="m-flow-card ${sc && isLitSlot("method") ? "lit" : ""}" data-action="bp-select-node" data-entity="concept:skill"><strong>内置专业方法论</strong><div class="mono" style="font-size:10.5px;color:var(--accent-pine);">RQ1 · Skill / Capability</div></button>
              <button type="button" class="m-flow-card ${sc && isLitSlot("tool") ? "lit" : ""}" data-action="bp-select-node" data-entity="concept:tool"><strong>受控 Tool 接口</strong><div class="mono" style="font-size:10.5px;color:var(--ink-muted);">视觉识图 · 跨模式直调</div></button>
            </div>
            <button type="button" class="m-flow-card ${sc && isLitSlot("rag") ? "lit" : ""}" data-action="bp-select-node" data-entity="concept:rag"><strong>可信知识增强（RQ2）</strong><div class="mono" style="font-size:10.5px;color:var(--accent-pine);">Knowledge · RAG · Evidence</div></button>
            <div class="m-arrow">↓</div>
            <button type="button" class="m-flow-card ${sc && isLitSlot("output") ? "lit" : ""}" data-action="bp-select-node" data-entity="concept:artifact"><strong>04 · 可信回答 / 专业产物</strong><div style="font-size:12px;color:var(--ink-secondary);">消息回复 · 问诊记录 · 处方解读</div></button>
            <button type="button" class="safety-datum" data-action="bp-select-node" data-entity="concept:safety"><strong>Safety · 全链路医疗安全边界</strong><span>不确诊 · 不开方</span></button>
          </div>

          <div>
            <div class="bp-section-head">
              <h2 class="bp-section-title">关键构件与研究落点</h2>
              ${state.focusEntity ? `<button type="button" class="ctx-mini-btn" data-action="clear-bp">↺ 恢复全景总览</button>` : ""}
            </div>
            <div class="bp-key-grid">
              ${keyCards.map((kc) => {
                const isAct = state.focusEntity === kc.id;
                return `
                  <button type="button" class="bp-key-card ${kc.safety ? "safety" : ""} ${isAct ? "active" : ""}" data-action="bp-select-node" data-entity="${kc.id}">
                    <div class="bp-key-head">
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="${kc.safety ? "#9F2D20" : "#1C4B39"}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${kc.icon}"/></svg>
                      <span>${kc.name}</span>
                      <span class="bp-key-role">（${kc.role}）</span>
                    </div>
                    <div class="bp-key-desc">${kc.desc}</div>
                  </button>
                `;
              }).join("")}
            </div>
          </div>

          <div class="bp-foot-bar">
            <div class="bp-foot-links">
              <span style="color:var(--ink-muted);">📖 快捷入口：</span>
              <button type="button" class="bp-link-btn" data-action="focus-rq" data-key="rq1">RQ1 · 专业方法论建模</button>
              <span style="color:var(--border-strong);">|</span>
              <button type="button" class="bp-link-btn" data-action="focus-rq" data-key="rq2">RQ2 · 可信知识增强与溯源</button>
              <span style="color:var(--border-strong);">|</span>
              <button type="button" class="bp-link-btn" data-action="go-arch" data-mech="quality" data-case="">06 · Quality 质量工程</button>
            </div>
            <button type="button" class="bp-cta-btn" data-action="nav" data-view="architecture">进入系统架构 →</button>
          </div>
        </div>

        ${renderBlueprintContextPanel()}
      </div>
    `;
  }

  /* =========================================================================
     REGION 2: OPEN SPATIAL CONCEPT ATLAS (70:30 EMBEDDED CONTEXT PANEL + CURVES)
     ========================================================================= */
  function renderConceptContextPanel() {
    const eid = state.focusEntity
      || (state.contrastFocus ? `contrast:${state.contrastFocus}` : (state.conceptFocus ? `concept:${state.conceptFocus}` : null));
    const ent = eid ? resolveEntity(eid) : null;

    if (!ent) {
      return `
        <aside class="context-panel" aria-label="概念图鉴导览">
          <div class="ctx-head">
            <span class="layer-badge auth">概念导览 · 基线 §4.1</span>
          </div>
          <div class="ctx-body">
            <div>
              <h3 style="margin:0;font-size:20px;font-weight:650;letter-spacing:-0.02em;">15 项核心概念字典</h3>
              <p style="margin:8px 0 0;font-size:13px;color:var(--ink-secondary);line-height:1.65;">左侧四条语义坐标按职责边界划分（并非软件上下游调用层级）。点击任意概念浮现局部语义曲线并在此原位阅读边界定义。</p>
            </div>
            <div class="rel-group">
              <div class="rel-group-label">枢纽概念</div>
              <div class="rel-tile-grid">
                ${["concept:agent", "concept:skill", "concept:rag", "concept:safety"].map((id) => renderRelatedTile(id, "concept-ctx-switch")).join("")}
              </div>
            </div>
            <div class="rel-group">
              <div class="rel-group-label">高频易混辨析</div>
              <div class="rel-tile-grid cols-1">
                ${Object.entries(DATA.contrasts).map(([k, ct]) => `
                  <button type="button" class="rel-tile" data-action="toggle-contrast" data-key="${k}">
                    <span class="rel-tile-code" style="color:var(--semantic-amber);">${esc(ct.label)}</span>
                    <span class="rel-tile-sub">${esc(ct.summary)}</span>
                  </button>
                `).join("")}
              </div>
            </div>
          </div>
          <div class="ctx-foot">
            <button type="button" class="ctx-source-btn" data-action="open-source" data-key="dictionary">
              <span>📖 展开权威原文（§4.1 概念字典）</span>
              <span class="mono" style="font-size:11px;">↗</span>
            </button>
          </div>
        </aside>
      `;
    }

    const detail = renderEntityDetailBlocks(ent, "concept-ctx-switch");
    const srcLabel = DATA.chapters[detail.srcKey] || detail.srcKey;
    const hasPrev = state.trail.length > 1;
    return `
      <aside class="context-panel" aria-label="当前概念详情">
        <div class="ctx-head">
          <span class="layer-badge auth">${esc(detail.badge)}</span>
          <div class="ctx-nav-actions">
            ${hasPrev ? `<button type="button" class="ctx-mini-btn" data-action="ctx-back">← 返回</button>` : ""}
            ${detail.secondaryBtn}
            <button type="button" class="ctx-mini-btn" data-action="clear-concept" title="恢复概念导览" aria-label="恢复概念导览">✕</button>
          </div>
        </div>
        <div class="ctx-body">${detail.bodyHtml}</div>
        <div class="ctx-foot">
          <button type="button" class="ctx-source-btn" data-action="open-source" data-key="${esc(detail.srcKey)}">
            <span>📖 展开权威原文（${esc(srcLabel.split(" ")[0])}）</span>
            <span class="mono" style="font-size:11px;">↗</span>
          </button>
        </div>
      </aside>
    `;
  }

  function renderConcepts() {
    const fId = state.conceptFocus;
    const contrast = state.contrastFocus ? DATA.contrasts[state.contrastFocus] : null;
    const fObj = fId ? DATA.concepts[fId] : null;
    const relMap = {};
    if (fObj) {
      fObj.rels.forEach((r) => { relMap[r.id.slice(8)] = r.verb; });
    }
    const neighbors = Object.keys(relMap);

    const spCls = (id) => {
      const base = `specimen-node ${DATA.concepts[id].pivot ? "pivot" : ""}`;
      if (contrast) return `${base} ${contrast.nodes.includes(id) ? "contrast" : "dim"}`;
      if (!fId) return base;
      if (id === fId) return `${base} selected`;
      if (neighbors.includes(id)) return `${base} neighbor`;
      return `${base} dim`;
    };

    return `
      <div class="bp-split">
        <div class="bp-main">
          <div class="bp-header">
            <div class="eyebrow">
              <span>CONCEPTS / 核心概念图鉴</span>
              <span class="status-chip">15 项基线概念（§4.1）</span>
            </div>
            <h1 class="bp-title">核心概念图鉴与语义关联</h1>
            <p class="bp-sub">四条语义坐标按职责归类（非软件上下游调用层级）。点击任意概念浮现带动词的动态语义曲线，右侧原位更新边界解读。</p>
          </div>

          <div class="seg-bar">
            ${Object.entries(DATA.contrasts).map(([k, ct]) => `
              <button type="button" class="seg-btn amber ${state.contrastFocus === k ? "active" : ""}" data-action="toggle-contrast" data-key="${k}">辨析：${esc(ct.label)}</button>
            `).join("")}
            ${(fId || contrast || state.focusEntity) ? `<button type="button" class="seg-btn" data-action="clear-concept">清除焦点</button>` : ""}
          </div>

          <div class="concept-atlas" id="concept-atlas-wrap">
            <svg id="concept-svg" style="position:absolute;inset:0;pointer-events:none;z-index:3;overflow:visible;" aria-hidden="true"></svg>
            ${DATA.conceptLanes.map((lane) => `
              <div class="concept-zone">
                <div class="zone-meta">
                  <div class="zone-num">ZONE ${lane.num}</div>
                  <div class="zone-name">${esc(lane.title)}</div>
                  <div class="zone-en">${esc(lane.en)}</div>
                </div>
                <div class="zone-specimens">
                  ${lane.items.map((cid) => {
                    const c = DATA.concepts[cid];
                    return `
                      <button type="button" id="cnode-${cid}" class="${spCls(cid)}" data-action="select-concept" data-key="${cid}">
                        <div class="sp-head"><span class="sp-en">${esc(c.name)}</span><span class="sp-zh">${esc(c.zh)}</span></div>
                        <div class="sp-role">${esc(c.role)}</div>
                      </button>
                    `;
                  }).join("")}
                </div>
              </div>
            `).join("")}

            <button type="button" id="cnode-safety" class="safety-datum" data-action="select-concept" data-key="safety">
              <span><strong>Safety · 全链路医疗安全边界</strong>（独立贯穿全部四类概念，不隶属于单一语义区）</span>
              <span class="mono" style="font-size:11.5px;">点击查看关联与红线</span>
            </button>
          </div>

          <div class="legend-bar mono" style="margin-top:0;">
            <span>${contrast ? `正在辨析：${esc(contrast.title)}（橙色虚线 ≠ 标示分工边界）` : fObj ? `已聚焦 ${esc(fObj.name)}：松柏曲线展示直接关联与流向，节点位置恒定` : "静默全貌 · 点击任意概念浮现动态语义曲线并在右侧阅读边界"}</span>
            <span>方法概念与领域概念待调研后生长</span>
          </div>
        </div>

        ${renderConceptContextPanel()}
      </div>
    `;
  }

  function drawConceptLines() {
    const wrap = document.getElementById("concept-atlas-wrap");
    const svg = document.getElementById("concept-svg");
    if (!wrap || !svg) return;
    svg.innerHTML = "";
    if (window.innerWidth < 640) return;
    const wr = wrap.getBoundingClientRect();
    svg.setAttribute("width", wr.width);
    svg.setAttribute("height", wr.height);
    svg.innerHTML = `<defs><marker id="c-arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 1 2 L 8 5 L 1 8 Z" fill="#2A6A51"/></marker></defs>`;

    const getRect = (id) => {
      const el = document.getElementById("cnode-" + id);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return {
        x: r.left - wr.left + r.width / 2,
        y: r.top - wr.top + r.height / 2,
        top: r.top - wr.top,
        bottom: r.bottom - wr.top,
        left: r.left - wr.left,
        right: r.right - wr.left
      };
    };

    if (state.contrastFocus) {
      const ids = DATA.contrasts[state.contrastFocus].nodes;
      for (let i = 0; i < ids.length - 1; i++) {
        const p1 = getRect(ids[i]), p2 = getRect(ids[i + 1]);
        if (!p1 || !p2) continue;
        const sameRow = Math.abs(p1.y - p2.y) <= 40;
        let x1 = p1.x, y1 = p1.y, x2 = p2.x, y2 = p2.y, mx, my, bx, by;
        if (sameRow) {
          x1 = p2.x > p1.x ? p1.right - 20 : p1.left + 20;
          x2 = p2.x > p1.x ? p2.left + 20 : p2.right - 20;
          y1 = p1.top; y2 = p2.top;
          mx = (x1 + x2) / 2;
          my = Math.min(y1, y2) - 30;
          bx = mx; by = (y1 + 2 * my + y2) / 4;
        } else {
          y1 = p2.y > p1.y ? p1.bottom : p1.top;
          y2 = p2.y > p1.y ? p2.top : p2.bottom;
          mx = (x1 + x2) / 2;
          my = (y1 + y2) / 2;
          bx = mx; by = my;
        }
        svg.innerHTML += `
          <path d="M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}" fill="none" stroke="#B45309" stroke-width="1.85" stroke-dasharray="5 3.5"/>
          <rect x="${bx - 12}" y="${by - 10}" width="24" height="19" rx="4" fill="#FDF5E9" stroke="#B45309" stroke-width="1.1"/>
          <text x="${bx}" y="${by + 3.5}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#B45309">≠</text>
        `;
      }
    } else if (state.conceptFocus && DATA.concepts[state.conceptFocus]) {
      const src = getRect(state.conceptFocus);
      const placedBadges = [];
      const overlaps = (a, b) => !(a.x2 + 6 < b.x1 || a.x1 - 6 > b.x2 || a.y2 + 4 < b.y1 || a.y1 - 4 > b.y2);
      const quadPt = (x1, y1, mx, my, x2, y2, t) => ({
        x: (1 - t) * (1 - t) * x1 + 2 * (1 - t) * t * mx + t * t * x2,
        y: (1 - t) * (1 - t) * y1 + 2 * (1 - t) * t * my + t * t * y2
      });

      const pathsHtml = [];
      const badgesHtml = [];

      DATA.concepts[state.conceptFocus].rels.forEach((r, idx) => {
        const dst = getRect(r.id.slice(8));
        if (!src || !dst) return;
        const sameRow = Math.abs(dst.y - src.y) <= 40;
        const cardW = Math.max(120, src.right - src.left);
        const jumpsSibling = sameRow && Math.abs(dst.x - src.x) > cardW * 1.35;
        let x1 = src.x, y1 = src.y, x2 = dst.x, y2 = dst.y, mx, my;
        if (jumpsSibling) {
          y1 = src.bottom; y2 = dst.bottom;
          mx = (x1 + x2) / 2;
          my = Math.max(src.bottom, dst.bottom) + 34;
        } else if (!sameRow) {
          const goingDown = dst.y > src.y;
          y1 = goingDown ? src.bottom : src.top;
          y2 = goingDown ? dst.top : dst.bottom;
          const dx = x2 - x1;
          // Bow slightly opposite to horizontal travel so diagonal lines clear same-row bottom arcs
          mx = (x1 + x2) / 2 + (Math.abs(dx) > 120 ? (goingDown ? -32 : 32) : (idx % 2 === 0 ? -24 : 24));
          my = (y1 + y2) / 2 + (goingDown && Math.abs(dx) > 120 ? 16 : 0);
        } else {
          x1 = dst.x > src.x ? src.right - 22 : src.left + 22;
          x2 = dst.x > src.x ? dst.left + 22 : dst.right - 22;
          y1 = src.top; y2 = dst.top;
          mx = (x1 + x2) / 2;
          my = Math.min(src.top, dst.top) - 36;
        }

        const d = `M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`;
        const lw = r.verb.length * 11 + 14;
        const lh = 19;

        // Pick first collision-free position along the curve (guaranteeing zero badge overlap across all 15 concepts!)
        const tCandidates = [0.5, 0.68, 0.32, 0.76, 0.24];
        let chosen = quadPt(x1, y1, mx, my, x2, y2, 0.5);
        for (const t of tCandidates) {
          const pt = quadPt(x1, y1, mx, my, x2, y2, t);
          const box = { x1: pt.x - lw / 2, y1: pt.y - lh / 2, x2: pt.x + lw / 2, y2: pt.y + lh / 2 };
          if (!placedBadges.some((b) => overlaps(box, b))) {
            chosen = pt;
            break;
          }
        }
        let box = { x1: chosen.x - lw / 2, y1: chosen.y - lh / 2, x2: chosen.x + lw / 2, y2: chosen.y + lh / 2 };
        let tries = 0;
        while (placedBadges.some((b) => overlaps(box, b)) && tries < 4) {
          tries++;
          const dy = (tries % 2 === 1 ? 1 : -1) * Math.ceil(tries / 2) * 22;
          box = { x1: chosen.x - lw / 2, y1: chosen.y + dy - lh / 2, x2: chosen.x + lw / 2, y2: chosen.y + dy + lh / 2 };
          if (!placedBadges.some((b) => overlaps(box, b))) {
            chosen = { x: chosen.x, y: chosen.y + dy };
            break;
          }
        }
        placedBadges.push(box);

        pathsHtml.push(`
          <path d="${d}" fill="none" stroke="#2A6A51" stroke-width="1.6" marker-end="url(#c-arr)" opacity="0.82"/>
          <path class="flow-active" d="${d}" fill="none" stroke="#1C4B39" stroke-width="1.8" stroke-linecap="round" opacity="0.78"/>
        `);
        badgesHtml.push(`
          <rect x="${chosen.x - lw / 2}" y="${chosen.y - lh / 2}" width="${lw}" height="${lh}" rx="4" fill="#FFFFFF" stroke="#2A6A51" stroke-width="1"/>
          <text x="${chosen.x}" y="${chosen.y + 3.5}" text-anchor="middle" font-size="10.5" fill="#1C4B39" font-weight="600">${esc(r.verb)}</text>
        `);
      });

      // Render all paths first, then all badges on top so lines never cut across text pills
      svg.innerHTML += pathsHtml.join("") + badgesHtml.join("");
    }
  }

  /* =========================================================================
     REGION 3: TRUE CONTROL-FLOW SVG ARCHITECTURE + COMPLETE MOBILE BRANCH FLOW
     ========================================================================= */
  function renderMobileStaticMechanism(mechId) {
    if (mechId === "routing") {
      return `
        <button type="button" class="m-flow-card" data-action="inspect-root" data-entity="concept:conversation"><strong>01 · 统一对话入口</strong><div style="font-size:12px;color:var(--ink-secondary);">正式账户（持久化）/ 无痕临时（0 落库）</div></button>
        <div class="m-arrow">↓</div>
        <button type="button" class="m-flow-card gate" data-action="inspect-root" data-entity="concept:safety"><strong>◆ 前置急症红线筛查？</strong><div style="font-size:12px;color:var(--semantic-safety);margin-top:2px;">命中 → 仅终止当次问诊并引导急诊，不锁死会话</div></button>
        <div class="m-arrow">↓ 安全继续</div>
        <button type="button" class="m-flow-card gate" data-action="inspect-root" data-entity="concept:agent"><strong>◆ 进入专业问诊？</strong></button>
        <div class="m-branch-pair">
          <button type="button" class="m-flow-card" data-action="inspect-root" data-entity="concept:message"><strong>否 · GeneralAgent</strong><div style="font-size:11.5px;color:var(--ink-secondary);">普通对话 · 按需直查共享知识或发问诊提议</div></button>
          <button type="button" class="m-flow-card lit" data-action="inspect-root" data-entity="concept:skill"><strong>是 · Inquire Tree</strong><div style="font-size:11.5px;color:var(--accent-pine);">阶段 1–2 动态采症（同会话可多次独立问诊）</div></button>
        </div>
        <button type="button" class="m-flow-card warn" data-action="inspect-root" data-entity="concept:task"><strong>◆ 关键信息充分？</strong><div style="font-size:12px;margin-top:2px;">↺ 否：识别信息缺口，发起下一轮定向追问</div></button>
        <div class="m-arrow">↓ 充分 / 停问</div>
        <button type="button" class="m-flow-card" data-action="inspect-root" data-entity="concept:artifact"><strong>阶段 3 收束核对 + 阶段 4 报告 → SSE 交付并回归普通对话</strong></button>
      `;
    }
    if (mechId === "evidence") {
      return `
        <button type="button" class="m-flow-card" data-action="inspect-root" data-entity="concept:kb"><strong>01 · 专业提问 / 阶段 3 收束 → 本地共享知识库检索</strong><div style="font-size:12px;color:var(--ink-secondary);">4 表元数据 · 痞满 4 篇试点 · authorized_local 防外发</div></button>
        <div class="m-arrow">↓</div>
        <button type="button" class="m-flow-card gate" data-action="inspect-root" data-entity="concept:rag"><strong>◆ 证据是否充分且合规可见？</strong><div style="font-size:12px;color:var(--ink-secondary);">相关性 · 来源授权 · 防虚构原文支持度</div></button>
        <div class="m-branch-pair">
          <button type="button" class="m-flow-card lit" data-action="inspect-root" data-entity="concept:citation"><strong>是 · 充分</strong><div style="font-size:11.5px;color:var(--accent-pine);">观点级引用回答（绑定来源与原文定位）</div></button>
          <button type="button" class="m-flow-card warn" data-action="inspect-root" data-entity="concept:evidence"><strong>否 · 限定外查（RQ2 规划）</strong><div style="font-size:11.5px;color:var(--semantic-amber);">未来按白名单脱敏补证并二次核验 ↺</div></button>
        </div>
        <button type="button" class="m-flow-card exit" data-action="inspect-root" data-entity="concept:safety"><strong>超出试点覆盖 · 受限全文不可外发 · 或复核仍不足</strong><div style="font-size:12px;margin-top:2px;">在已有合规证据范围内部分说明并诚实声明缺口，绝不编造结论</div></button>
      `;
    }
    return `
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card lit" data-action="inspect-root" data-entity="concept:artifact"><strong>自有 7 模块报告</strong><div style="font-size:11.5px;color:var(--accent-pine);">已落地 · 默认私有</div></button>
        <button type="button" class="m-flow-card" data-action="inspect-root" data-entity="concept:artifact"><strong>外部问诊单 / 处方</strong><div style="font-size:11.5px;color:var(--ink-secondary);">规划边界 · 真实性不可默认</div></button>
      </div>
      <div class="m-arrow">↓ 显式授权与来源区分</div>
      <button type="button" class="m-flow-card gate" data-action="inspect-root" data-entity="concept:capability"><strong>◆ 字段清晰且在咨询边界内？</strong></button>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card lit" data-action="inspect-root" data-entity="concept:rag"><strong>是 · 检索方剂知识</strong><div style="font-size:11.5px;color:var(--accent-pine);">输出知识参考 / 处方解读</div></button>
        <button type="button" class="m-flow-card exit" data-action="inspect-root" data-entity="concept:safety"><strong>否 · 拦截降级</strong><div style="font-size:11.5px;">暂停推断 · 不开方不调量</div></button>
      </div>
    `;
  }

  function renderArchitecture() {
    const m = DATA.mechanisms[state.archMech] || DATA.mechanisms.routing;
    const isSkillView = m.kind === "skill-arch";
    const isContextView = m.kind === "context-arch";
    const isQualityView = m.kind === "quality-arch";
    const activeCase = (!isSkillView && !isContextView && !isQualityView && state.archCase && m.cases) ? m.cases[state.archCase] : null;
    const curStep = activeCase ? activeCase.steps[state.archStep] : null;

    const archNavHtml = `
      <nav class="arch-nav-grid" aria-label="信息流转架构分层切换">
        ${Object.values(DATA.mechanisms).map((item) => `
          <button type="button" class="arch-nav-card ${state.archMech === item.id ? "active" : ""} ${item.isLive ? "live" : ""}" data-action="arch-mech" data-key="${item.id}" aria-pressed="${state.archMech === item.id ? "true" : "false"}">
            <div class="arch-nav-top">
              <span class="mono arch-nav-code">${esc(item.code)}</span>
              <span class="arch-nav-badge ${item.isLive ? "live" : ""}">${esc(item.statusLabel || "概念蓝图")}</span>
            </div>
            <div class="arch-nav-title">${esc(item.title)}</div>
            <div class="arch-nav-note">${esc(item.tabNote || "")}</div>
          </button>
        `).join("")}
      </nav>
    `;

    const archHeadHtml = `
      <div class="stage-head arch-stage-head">
        <div>
          <div class="eyebrow">
            <span>ARCHITECTURE / ${esc(m.code)} · ${esc(m.layerTag || "")}</span>
            <span class="status-chip ${m.isLive ? "live" : ""}">${esc(m.stageBadge || (m.isLive ? "源码同步" : "概念蓝图 · 可步进推演"))}</span>
          </div>
          <h1 class="stage-title">${esc(m.title)}</h1>
          <p class="stage-sub">${esc(m.desc)}</p>
        </div>
      </div>
    `;

    if (isQualityView) {
      return `
        ${archNavHtml}
        ${archHeadHtml}
        ${renderQualityArchSection()}
      `;
    }

    if (isContextView) {
      return `
        ${archNavHtml}
        ${archHeadHtml}
        ${renderContextArchSection()}
      `;
    }

    if (isSkillView) {
      return `
        ${archNavHtml}
        ${archHeadHtml}
        ${renderInquireTreeSection()}
      `;
    }

    const visitedNodes = new Set();
    const visitedEdges = new Set();
    if (activeCase) {
      activeCase.steps.slice(0, state.archStep + 1).forEach((s) => {
        visitedNodes.add(s.node);
        (s.edges || []).forEach((e) => visitedEdges.add(e));
      });
    }

    const nStyle = (id, isExit = false) => {
      if (!activeCase) {
        return isExit
          ? { fill: "#FCF2F0", stroke: "#9F2D20", text: "#9F2D20", sub: "#9F2D20", sw: 1.3, dash: "5 3", dim: false }
          : { fill: "#FFFFFF", stroke: "#C2CCBA", text: "#141C18", sub: "#718078", sw: 1.25, dash: "", dim: false };
      }
      if (curStep.node === id) {
        return curStep.warn
          ? { fill: "#FDF5E9", stroke: "#B45309", text: "#9A3412", sub: "#B45309", sw: 2.2, dash: "", dim: false }
          : { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.82)", sw: 2.2, dash: "", dim: false };
      }
      if (visitedNodes.has(id)) {
        return { fill: "#E9F2ED", stroke: "#2A6A51", text: "#141C18", sub: "#4A5951", sw: 1.5, dash: "", dim: false };
      }
      return { fill: "#FFFFFF", stroke: "#DCE1D5", text: "#718078", sub: "#98A49E", sw: 1.1, dash: isExit ? "5 3" : "", dim: true };
    };

    const eAttr = (eid, baseColor = "#5B6A62", dash = "") => {
      if (!activeCase) return `stroke="${baseColor}" stroke-width="1.45" ${dash ? `stroke-dasharray="${dash}"` : ""} opacity="0.86"`;
      const isNow = (curStep.edges || []).includes(eid);
      const isVis = visitedEdges.has(eid);
      if (isNow) {
        const col = curStep.warn ? "#B45309" : "#1C4B39";
        return `stroke="${col}" stroke-width="2.3" ${dash ? `stroke-dasharray="${dash}"` : ""} opacity="1"`;
      }
      if (isVis) return `stroke="#2A6A51" stroke-width="1.75" ${dash ? `stroke-dasharray="${dash}"` : ""} opacity="0.82"`;
      return `stroke="#CFD7C8" stroke-width="1.15" ${dash ? `stroke-dasharray="${dash}"` : ""} opacity="0.26"`;
    };

    const aFlow = (d, eid, color = "#1C4B39", staticAlive = false) => {
      if (!activeCase) {
        if (!staticAlive) return "";
        return `<path class="flow-alive" d="${d}" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round" opacity="0.5"/>`;
      }
      const isNow = (curStep.edges || []).includes(eid);
      if (!isNow) return "";
      const col = curStep.warn ? "#B45309" : color;
      return `<path class="flow-active" d="${d}" fill="none" stroke="${col}" stroke-width="2.2" stroke-linecap="round" opacity="0.95"/>`;
    };

    let svgContent = "";
    if (state.archMech === "routing") {
      const sIn = nStyle("r_in"), sRisk = nStyle("r_risk"), sEmerg = nStyle("r_emerg", true),
            sNeed = nStyle("r_need"), sPlain = nStyle("r_plain"), sSkill = nStyle("r_skill"),
            sEnough = nStyle("r_enough"), sCap = nStyle("r_cap"), sOut = nStyle("r_out");
      svgContent = `
        <svg class="svg-diagram" viewBox="0 0 1020 430" role="img" aria-label="01 Agent 主链路信息流转图">
          <defs>
            <marker id="a-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
            <marker id="a-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#B45309"/></marker>
            <marker id="a-safe" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
          </defs>

          <line class="svg-edge" x1="146" y1="168" x2="188" y2="168" ${eAttr("e_in_risk")} marker-end="url(#a-pine)"/>
          ${aFlow("M 146 168 L 188 168", "e_in_risk", "#1C4B39", true)}
          <path class="svg-edge" d="M 254 214 L 254 334" fill="none" ${eAttr("e_risk_emerg", "#9F2D20", "5 3.5")} marker-end="url(#a-safe)"/>
          ${aFlow("M 254 214 L 254 334", "e_risk_emerg", "#9F2D20", false)}
          <text x="264" y="274" font-size="11" font-weight="600" fill="#9F2D20">高风险 · 立即中断</text>
          <line class="svg-edge" x1="320" y1="168" x2="386" y2="168" ${eAttr("e_risk_need")} marker-end="url(#a-pine)"/>
          ${aFlow("M 320 168 L 386 168", "e_risk_need", "#1C4B39", true)}
          <text x="353" y="159" text-anchor="middle" font-size="10.5" fill="#4A5951">安全</text>

          <path class="svg-edge" d="M 462 122 L 462 66 L 562 66" fill="none" ${eAttr("e_need_plain")} marker-end="url(#a-pine)"/>
          ${aFlow("M 462 122 L 462 66 L 562 66", "e_need_plain", "#1C4B39", false)}
          <text x="472" y="88" font-size="11" fill="#4A5951">否 · 默认普通对话</text>
          <path class="svg-edge" d="M 538 168 L 724 168" fill="none" ${eAttr("e_need_cap", "#5B6A62", "4 3.5")} marker-end="url(#a-pine)"/>
          ${aFlow("M 538 168 L 724 168", "e_need_cap", "#1C4B39", false)}
          <text x="631" y="159" text-anchor="middle" font-size="10.5" fill="#4A5951">按需直查共享知识 / 工具</text>

          <path class="svg-edge" d="M 462 214 L 462 282 L 504 282" fill="none" ${eAttr("e_need_skill")} marker-end="url(#a-pine)"/>
          ${aFlow("M 462 214 L 462 282 L 504 282", "e_need_skill", "#1C4B39", true)}
          <text x="452" y="256" text-anchor="end" font-size="11" font-weight="600" fill="#1C4B39">是 · 触发 / 确认</text>
          <line class="svg-edge" x1="656" y1="282" x2="684" y2="282" ${eAttr("e_skill_enough")} marker-end="url(#a-pine)"/>
          ${aFlow("M 656 282 L 684 282", "e_skill_enough", "#1C4B39", true)}

          <path class="svg-edge" d="M 754 328 L 754 402 L 82 402 L 82 204" fill="none" ${eAttr("e_loop_ask", "#B45309", "5 3.5")} marker-end="url(#a-warn)"/>
          ${aFlow("M 754 328 L 754 402 L 82 402 L 82 204", "e_loop_ask", "#B45309", true)}
          <rect x="378" y="389" width="218" height="24" rx="12" fill="#FDF5E9" stroke="#B45309" stroke-width="1"/>
          <text x="487" y="405" text-anchor="middle" font-size="11" font-weight="600" fill="#B45309">↺ 否 · 识别信息缺口，发起下轮追问</text>

          <path class="svg-edge" d="M 754 236 L 754 202" fill="none" ${eAttr("e_enough_cap")} marker-end="url(#a-pine)"/>
          ${aFlow("M 754 236 L 754 202", "e_enough_cap", "#1C4B39", true)}
          <text x="764" y="222" font-size="10.5" fill="#1C4B39">充分</text>
          <line class="svg-edge" x1="864" y1="168" x2="888" y2="168" ${eAttr("e_cap_out")} marker-end="url(#a-pine)"/>
          ${aFlow("M 864 168 L 888 168", "e_cap_out", "#1C4B39", true)}

          <g class="svg-click ${sIn.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="统一对话入口" data-action="select-node" data-entity="concept:conversation" data-dbl-entity="concept:conversation">
            <rect class="box" x="18" y="136" width="128" height="64" rx="8" fill="${sIn.fill}" stroke="${sIn.stroke}" stroke-width="${sIn.sw}"/>
            <text x="82" y="164" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sIn.text}">统一对话入口</text>
            <text x="82" y="184" text-anchor="middle" font-size="11" fill="${sIn.sub}">正式账户 / 无痕临时</text>
          </g>
          <g class="svg-click ${sRisk.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="判断：前置急症红线筛查？" data-action="select-node" data-entity="concept:safety" data-dbl-entity="concept:safety">
            <polygon class="box" points="254,122 320,168 254,214 188,168" fill="${sRisk.fill}" stroke="${sRisk.stroke}" stroke-width="${sRisk.sw}"/>
            <text x="254" y="165" text-anchor="middle" font-size="12" font-weight="650" fill="${sRisk.text}">前置急症</text>
            <text x="254" y="181" text-anchor="middle" font-size="12" font-weight="650" fill="${sRisk.text}">红线？</text>
          </g>
          <g class="svg-click ${sEmerg.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="出口：仅终止当次问诊并引导急诊" data-action="select-node" data-entity="concept:safety" data-dbl-entity="concept:safety">
            <rect class="box" x="166" y="336" width="176" height="50" rx="7" fill="${sEmerg.fill}" stroke="${sEmerg.stroke}" stroke-width="${sEmerg.sw}" stroke-dasharray="${sEmerg.dash}"/>
            <text x="254" y="359" text-anchor="middle" font-size="12.5" font-weight="650" fill="${sEmerg.text}">仅终止当次问诊 · 急诊</text>
            <text x="254" y="376" text-anchor="middle" font-size="10.5" fill="${sEmerg.sub}">拦截报告 · 不锁死整个会话</text>
          </g>
          <g class="svg-click ${sNeed.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="判断：进入专业问诊？" data-action="select-node" data-entity="concept:agent" data-dbl-entity="concept:agent">
            <polygon class="box" points="462,122 538,168 462,214 386,168" fill="${sNeed.fill}" stroke="${sNeed.stroke}" stroke-width="${sNeed.sw}"/>
            <text x="462" y="165" text-anchor="middle" font-size="12" font-weight="650" fill="${sNeed.text}">进入专业</text>
            <text x="462" y="181" text-anchor="middle" font-size="12" font-weight="650" fill="${sNeed.text}">问诊？</text>
          </g>
          <g class="svg-click ${sPlain.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="GeneralAgent 普通对话" data-action="select-node" data-entity="concept:message" data-dbl-entity="concept:message">
            <rect class="box" x="564" y="38" width="204" height="56" rx="8" fill="${sPlain.fill}" stroke="${sPlain.stroke}" stroke-width="${sPlain.sw}"/>
            <text x="666" y="63" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sPlain.text}">GeneralAgent 普通对话</text>
            <text x="666" y="81" text-anchor="middle" font-size="11" fill="${sPlain.sub}">闲聊直答 · 按需发起问诊提议</text>
          </g>
          <g class="svg-click ${sSkill.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="Inquire Tree 阶段 1 至 2 动态问诊" data-action="select-node" data-entity="concept:skill" data-dbl-entity="concept:skill">
            <rect class="box" x="506" y="250" width="150" height="64" rx="8" fill="${sSkill.fill}" stroke="${sSkill.stroke}" stroke-width="${sSkill.sw}"/>
            <text x="581" y="278" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sSkill.text}">Inquire Tree 问诊</text>
            <text x="581" y="298" text-anchor="middle" font-size="11" fill="${sSkill.sub}">阶段 1–2 动态采症</text>
          </g>
          <g class="svg-click ${sEnough.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="判断：关键信息充分？" data-action="select-node" data-entity="concept:task" data-dbl-entity="concept:task">
            <polygon class="box" points="754,236 824,282 754,328 684,282" fill="${sEnough.fill}" stroke="${sEnough.stroke}" stroke-width="${sEnough.sw}"/>
            <text x="754" y="279" text-anchor="middle" font-size="12" font-weight="650" fill="${sEnough.text}">关键信息</text>
            <text x="754" y="295" text-anchor="middle" font-size="12" font-weight="650" fill="${sEnough.text}">充分？</text>
          </g>
          <g class="svg-click ${sCap.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="阶段 3 收束与共享知识核对" data-action="select-node" data-entity="concept:rag" data-dbl-entity="concept:rag">
            <rect class="box" x="726" y="136" width="138" height="64" rx="8" fill="${sCap.fill}" stroke="${sCap.stroke}" stroke-width="${sCap.sw}"/>
            <text x="795" y="164" text-anchor="middle" font-size="13" font-weight="650" fill="${sCap.text}">知识核对 / 收束</text>
            <text x="795" y="184" text-anchor="middle" font-size="11" fill="${sCap.sub}">共享 RAG · 阶段 3</text>
          </g>
          <g class="svg-click ${sOut.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="SSE 流式交付与 7 模块报告" data-action="select-node" data-entity="concept:artifact" data-dbl-entity="concept:artifact">
            <rect class="box" x="890" y="128" width="118" height="80" rx="8" fill="${sOut.fill}" stroke="${sOut.stroke}" stroke-width="${sOut.sw}"/>
            <text x="949" y="160" text-anchor="middle" font-size="13" font-weight="650" fill="${sOut.text}">SSE 流式交付</text>
            <text x="949" y="180" text-anchor="middle" font-size="10.5" fill="${sOut.sub}">回复 + 7 模块报告</text>
            <text x="949" y="196" text-anchor="middle" font-size="10.5" fill="${sOut.sub}">完成后回普通对话</text>
          </g>
        </svg>
      `;
    } else if (state.archMech === "evidence") {
      const sQ = nStyle("e_q"), sLocal = nStyle("e_local"), sJudge = nStyle("e_judge"),
            sExt = nStyle("e_ext"), sRecheck = nStyle("e_recheck"), sCite = nStyle("e_cite"), sRefuse = nStyle("e_refuse", true);
      svgContent = `
        <svg class="svg-diagram" viewBox="0 0 1000 454" role="img" aria-label="03 RAG 与取证逻辑控制环">
          <defs>
            <marker id="e-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
            <marker id="e-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#B45309"/></marker>
            <marker id="e-safe" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
          </defs>

          <line class="svg-edge" x1="258" y1="56" x2="366" y2="56" ${eAttr("ee_q_local")} marker-end="url(#e-pine)"/>
          ${aFlow("M 258 56 L 366 56", "ee_q_local", "#1C4B39", true)}
          <line class="svg-edge" x1="484" y1="90" x2="484" y2="120" ${eAttr("ee_local_judge")} marker-end="url(#e-pine)"/>
          ${aFlow("M 484 90 L 484 120", "ee_local_judge", "#1C4B39", true)}

          <!-- Branch 1: Sufficient -> Citation -->
          <path class="svg-edge" d="M 606 184 L 832 184 L 832 260" fill="none" ${eAttr("ee_judge_cite")} marker-end="url(#e-pine)"/>
          ${aFlow("M 606 184 L 832 184 L 832 260", "ee_judge_cite", "#1C4B39", true)}
          <text x="720" y="174" text-anchor="middle" font-size="12" font-weight="600" fill="#1C4B39">是 · 证据充分（直接溯源）</text>

          <!-- Branch 2: Insufficient & External Allowed -> Whitelist Retrieval -->
          <path class="svg-edge" d="M 362 184 L 176 184 L 176 244" fill="none" ${eAttr("ee_judge_ext", "#B45309")} marker-end="url(#e-warn)"/>
          ${aFlow("M 362 184 L 176 184 L 176 244", "ee_judge_ext", "#B45309", true)}
          <text x="268" y="174" text-anchor="middle" font-size="12" font-weight="600" fill="#B45309">否 · 不足且允许外查</text>

          <!-- External -> Recheck Loop -->
          <path class="svg-edge" d="M 176 308 L 176 372 L 248 372" fill="none" ${eAttr("ee_ext_recheck", "#B45309")} marker-end="url(#e-warn)"/>
          ${aFlow("M 176 308 L 176 372 L 248 372", "ee_ext_recheck", "#B45309", true)}
          <path class="svg-edge" d="M 338 340 L 338 264 L 424 218" fill="none" ${eAttr("ee_recheck_judge", "#2A6A51", "5 3.5")} marker-end="url(#e-pine)"/>
          ${aFlow("M 338 340 L 338 264 L 424 218", "ee_recheck_judge", "#2A6A51", true)}
          <rect x="293" y="274" width="90" height="22" rx="11" fill="#FCFBF8" stroke="#2A6A51" stroke-width="1"/>
          <text x="338" y="289" text-anchor="middle" font-size="10.5" font-weight="600" fill="#2A6A51">↺ 二次复核</text>

          <!-- Branch 3: Disallowed/Unavailable Pre-Retrieval OR Still Insufficient after Recheck -->
          <path class="svg-edge" d="M 484 248 L 484 294 L 586 294 L 586 338" fill="none" ${eAttr("ee_judge_refuse", "#9F2D20", "5 3.5")} marker-end="url(#e-safe)"/>
          ${aFlow("M 484 248 L 484 294 L 586 294 L 586 338", "ee_judge_refuse", "#9F2D20", false)}
          <text x="588" y="284" text-anchor="middle" font-size="11" font-weight="600" fill="#9F2D20">不允许/不具备外查条件，或复核仍不足</text>

          <!-- Branch 4: In-Retrieval Failure / Timeout / Budget Limit -> Graceful Partial/Limitation Exit -->
          <path class="svg-edge" d="M 116 308 L 116 434 L 586 434 L 586 406" fill="none" ${eAttr("ee_ext_fail", "#9F2D20", "4 3.5")} marker-end="url(#e-safe)"/>
          <rect x="272" y="422" width="166" height="22" rx="11" fill="#FCF2F0" stroke="#9F2D20" stroke-width="1"/>
          <text x="355" y="437" text-anchor="middle" font-size="10.5" font-weight="600" fill="#9F2D20">外查失败 / 超时 / 超限</text>

          <g class="svg-click ${sQ.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="专业医学提问" data-action="select-node" data-entity="concept:message" data-dbl-entity="concept:message">
            <rect class="box" x="76" y="24" width="182" height="64" rx="8" fill="${sQ.fill}" stroke="${sQ.stroke}" stroke-width="${sQ.sw}"/>
            <text x="167" y="52" text-anchor="middle" font-size="14" font-weight="650" fill="${sQ.text}">专业医学提问</text>
            <text x="167" y="72" text-anchor="middle" font-size="11" fill="${sQ.sub}">知识问答 / 医学文献问答</text>
          </g>
          <g class="svg-click ${sLocal.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="本地共享知识库检索" data-action="select-node" data-entity="concept:kb" data-dbl-entity="concept:kb">
            <rect class="box" x="368" y="24" width="232" height="64" rx="8" fill="${sLocal.fill}" stroke="${sLocal.stroke}" stroke-width="${sLocal.sw}"/>
            <text x="484" y="52" text-anchor="middle" font-size="14" font-weight="650" fill="${sLocal.text}">本地共享知识库检索</text>
            <text x="484" y="72" text-anchor="middle" font-size="11" fill="${sLocal.sub}">痞满 4 篇试点 · 防外发门禁</text>
          </g>
          <g class="svg-click ${sJudge.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="判断：本地证据是否充分？" data-action="select-node" data-entity="concept:rag" data-dbl-entity="concept:rag">
            <polygon class="box" points="484,120 606,184 484,248 362,184" fill="${sJudge.fill}" stroke="${sJudge.stroke}" stroke-width="${sJudge.sw}"/>
            <text x="484" y="178" text-anchor="middle" font-size="14" font-weight="650" fill="${sJudge.text}">本地证据是否充分？</text>
            <text x="484" y="198" text-anchor="middle" font-size="11" fill="${sJudge.sub}">相关性 · 授权门禁 · 防虚构支持度</text>
          </g>
          <g class="svg-click ${sExt.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="限定来源外部补证（RQ2 规划）" data-action="select-node" data-entity="concept:evidence" data-dbl-entity="concept:evidence">
            <rect class="box" x="68" y="246" width="216" height="62" rx="8" fill="${sExt.fill}" stroke="${sExt.stroke}" stroke-width="${sExt.sw}" stroke-dasharray="4 3"/>
            <text x="176" y="273" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sExt.text}">限定来源外部补证</text>
            <text x="176" y="293" text-anchor="middle" font-size="11" fill="${sExt.sub}">白名单脱敏检索（RQ2 规划）</text>
          </g>
          <g class="svg-click ${sRecheck.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="整合与二次核验" data-action="select-node" data-entity="concept:evidence" data-dbl-entity="concept:evidence">
            <rect class="box" x="250" y="340" width="176" height="64" rx="8" fill="${sRecheck.fill}" stroke="${sRecheck.stroke}" stroke-width="${sRecheck.sw}"/>
            <text x="338" y="368" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sRecheck.text}">整合与二次核验</text>
            <text x="338" y="388" text-anchor="middle" font-size="11" fill="${sRecheck.sub}">核对原文支持与冲突</text>
          </g>
          <g class="svg-click ${sRefuse.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="出口：已有证据范围内部分回答并说明局限或追问" data-action="select-node" data-entity="concept:safety" data-dbl-entity="concept:safety">
            <rect class="box" x="458" y="340" width="256" height="64" rx="8" fill="${sRefuse.fill}" stroke="${sRefuse.stroke}" stroke-width="${sRefuse.sw}" stroke-dasharray="${sRefuse.dash}"/>
            <text x="586" y="368" text-anchor="middle" font-size="13" font-weight="650" fill="${sRefuse.text}">部分回答 / 说明局限或追问</text>
            <text x="586" y="388" text-anchor="middle" font-size="10.5" fill="${sRefuse.sub}">仅限已有证据范围 · 不编造医学结论</text>
          </g>
          <g class="svg-click ${sCite.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="观点级引用回答" data-action="select-node" data-entity="concept:citation" data-dbl-entity="concept:citation">
            <rect class="box" x="728" y="262" width="206" height="72" rx="8" fill="${sCite.fill}" stroke="${sCite.stroke}" stroke-width="${sCite.sw}"/>
            <text x="831" y="293" text-anchor="middle" font-size="14" font-weight="650" fill="${sCite.text}">观点级引用回答</text>
            <text x="831" y="313" text-anchor="middle" font-size="11" fill="${sCite.sub}">绑定版本、原文片段与位置</text>
          </g>
        </svg>
      `;
    } else {
      const sOwn = nStyle("o_own"), sExt = nStyle("o_ext"), sAuth = nStyle("o_auth"),
            sValid = nStyle("o_valid"), sKb = nStyle("o_kb"), sRep = nStyle("o_rep"), sStop = nStyle("o_stop", true);
      svgContent = `
        <svg class="svg-diagram" viewBox="0 0 1000 400" role="img" aria-label="04 产物与材料校验控制流">
          <defs>
            <marker id="o-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
            <marker id="o-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
          </defs>

          <path class="svg-edge" d="M 218 104 L 254 104 L 254 176 L 284 176" fill="none" ${eAttr("eo_own_auth")} marker-end="url(#o-pine)"/>
          ${aFlow("M 218 104 L 254 104 L 254 176 L 284 176", "eo_own_auth", "#1C4B39", true)}
          <path class="svg-edge" d="M 218 248 L 254 248 L 254 176 L 284 176" fill="none" ${eAttr("eo_ext_auth")} marker-end="url(#o-pine)"/>
          ${aFlow("M 218 248 L 254 248 L 254 176 L 284 176", "eo_ext_auth", "#1C4B39", false)}
          <line class="svg-edge" x1="448" y1="176" x2="486" y2="176" ${eAttr("eo_auth_valid")} marker-end="url(#o-pine)"/>
          ${aFlow("M 448 176 L 486 176", "eo_auth_valid", "#1C4B39", true)}
          <line class="svg-edge" x1="658" y1="176" x2="704" y2="176" ${eAttr("eo_valid_kb")} marker-end="url(#o-pine)"/>
          ${aFlow("M 658 176 L 704 176", "eo_valid_kb", "#1C4B39", true)}
          <text x="681" y="166" text-anchor="middle" font-size="11" font-weight="600" fill="#1C4B39">是</text>
          <line class="svg-edge" x1="848" y1="176" x2="876" y2="176" ${eAttr("eo_kb_rep")} marker-end="url(#o-pine)"/>
          ${aFlow("M 848 176 L 876 176", "eo_kb_rep", "#1C4B39", true)}

          <path class="svg-edge" d="M 572 238 L 572 316" fill="none" ${eAttr("eo_valid_stop", "#9F2D20", "5 3.5")} marker-end="url(#o-warn)"/>
          ${aFlow("M 572 238 L 572 316", "eo_valid_stop", "#9F2D20", false)}
          <text x="584" y="282" font-size="11.5" font-weight="600" fill="#9F2D20">否 · 模糊缺失 / 越界开方</text>

          <g class="svg-click ${sOwn.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="自有 7 模块问诊报告" data-action="select-node" data-entity="concept:artifact" data-dbl-entity="concept:artifact">
            <rect class="box" x="28" y="72" width="190" height="64" rx="8" fill="${sOwn.fill}" stroke="${sOwn.stroke}" stroke-width="${sOwn.sw}"/>
            <text x="123" y="100" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sOwn.text}">自有 7 模块问诊报告</text>
            <text x="123" y="120" text-anchor="middle" font-size="11" fill="${sOwn.sub}">已落地 · 默认私有</text>
          </g>
          <g class="svg-click ${sExt.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="外部问诊单或医生处方" data-action="select-node" data-entity="concept:artifact" data-dbl-entity="concept:artifact">
            <rect class="box" x="28" y="216" width="190" height="64" rx="8" fill="${sExt.fill}" stroke="${sExt.stroke}" stroke-width="${sExt.sw}" stroke-dasharray="4 3"/>
            <text x="123" y="244" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sExt.text}">外部问诊单 / 医生处方</text>
            <text x="123" y="264" text-anchor="middle" font-size="11" fill="${sExt.sub}">规划边界 · 真实性不可默认</text>
          </g>
          <g class="svg-click ${sAuth.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="授权与来源区分" data-action="select-node" data-entity="concept:safety" data-dbl-entity="concept:safety">
            <rect class="box" x="286" y="142" width="162" height="68" rx="8" fill="${sAuth.fill}" stroke="${sAuth.stroke}" stroke-width="${sAuth.sw}"/>
            <text x="367" y="172" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sAuth.text}">授权与来源区分</text>
            <text x="367" y="192" text-anchor="middle" font-size="11" fill="${sAuth.sub}">区分自述 · 医生 · AI</text>
          </g>
          <g class="svg-click ${sValid.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="判断：字段清晰且在咨询边界内？" data-action="select-node" data-entity="concept:capability" data-dbl-entity="concept:capability">
            <polygon class="box" points="572,114 658,176 572,238 486,176" fill="${sValid.fill}" stroke="${sValid.stroke}" stroke-width="${sValid.sw}"/>
            <text x="572" y="171" text-anchor="middle" font-size="12.5" font-weight="650" fill="${sValid.text}">字段清晰且在</text>
            <text x="572" y="189" text-anchor="middle" font-size="12.5" font-weight="650" fill="${sValid.text}">咨询边界内？</text>
          </g>
          <g class="svg-click ${sKb.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="检索方剂知识" data-action="select-node" data-entity="concept:rag" data-dbl-entity="concept:rag">
            <rect class="box" x="706" y="144" width="142" height="64" rx="8" fill="${sKb.fill}" stroke="${sKb.stroke}" stroke-width="${sKb.sw}"/>
            <text x="777" y="172" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sKb.text}">检索方剂知识</text>
            <text x="777" y="192" text-anchor="middle" font-size="11" fill="${sKb.sub}">配伍与禁忌出处</text>
          </g>
          <g class="svg-click ${sRep.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="知识参考或处方解读" data-action="select-node" data-entity="concept:artifact" data-dbl-entity="concept:artifact">
            <rect class="box" x="878" y="138" width="110" height="76" rx="8" fill="${sRep.fill}" stroke="${sRep.stroke}" stroke-width="${sRep.sw}"/>
            <text x="933" y="170" text-anchor="middle" font-size="13" font-weight="650" fill="${sRep.text}">知识参考 /</text>
            <text x="933" y="189" text-anchor="middle" font-size="13" font-weight="650" fill="${sRep.text}">处方解读</text>
          </g>
          <g class="svg-click ${sStop.dim ? "svg-dim" : ""}" tabindex="0" role="button" aria-label="出口：暂停推断，坚守不开方不调量" data-action="select-node" data-entity="concept:safety" data-dbl-entity="concept:safety">
            <rect class="box" x="444" y="318" width="256" height="64" rx="8" fill="${sStop.fill}" stroke="${sStop.stroke}" stroke-width="${sStop.sw}" stroke-dasharray="${sStop.dash}"/>
            <text x="572" y="346" text-anchor="middle" font-size="13.5" font-weight="650" fill="${sStop.text}">暂停推断 · 坚守不开方/不调量</text>
            <text x="572" y="366" text-anchor="middle" font-size="11" fill="${sStop.sub}">列出缺失项并提示核对原处方医师</text>
          </g>
        </svg>
      `;
    }

    const archFocusHtml = state.focusEntity ? renderEntityFocusBar(state.focusEntity, "clear-focus") : "";

    return `
      ${archNavHtml}
      ${archHeadHtml}

      <div class="plate">
        <div class="plate-toolbar">
          <div class="seg-bar">
            <span class="mono" style="font-size:11px;color:var(--ink-muted);margin-right:4px;">推演场景：</span>
            <button type="button" class="seg-btn ${!state.archCase ? "active" : ""}" data-action="arch-case" data-key="">完整静态机制图</button>
            ${Object.entries(m.cases).map(([ck, cv]) => `
              <button type="button" class="seg-btn ${state.archCase === ck ? "active" : ""}" data-action="arch-case" data-key="${ck}">${esc(cv.label)}</button>
            `).join("")}
          </div>
          <span class="mono" style="font-size:11.5px;color:var(--ink-secondary);">${activeCase ? esc(activeCase.input) : "点击节点原位聚焦 · 选择样例沿分支步进"}</span>
        </div>

        <div class="svg-canvas-wrap desktop-svg-only">${svgContent}</div>

        <div class="mobile-flow-stack">
          ${activeCase ? activeCase.steps.map((s, idx) => `
            <button type="button" class="m-flow-card ${idx === state.archStep ? (s.warn ? "warn" : "lit") : ""}" data-action="arch-step" data-idx="${idx}">
              <div class="mono" style="font-size:10.5px;color:var(--ink-muted);">STEP ${idx + 1}/${activeCase.steps.length}</div>
              <strong style="font-size:13px;">${esc(s.doing)}</strong>
              <div style="font-size:12px;color:var(--ink-secondary);margin-top:3px;">${esc(s.why)}</div>
            </button>
          `).join("") : renderMobileStaticMechanism(state.archMech)}
        </div>

        ${archFocusHtml}

        ${activeCase ? `
          <div class="stepper-bar">
            <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
              <div style="display:flex;align-items:center;gap:10px;">
                <span class="mono" style="font-size:12px;font-weight:700;color:${curStep.warn ? "var(--semantic-amber)" : "var(--accent-pine)"};">STEP ${state.archStep + 1} / ${activeCase.steps.length}</span>
                <div style="display:flex;gap:5px;">
                  ${activeCase.steps.map((_, i) => `
                    <button type="button" class="mono" data-action="arch-step" data-idx="${i}" style="width:26px;height:26px;border-radius:5px;border:1px solid ${i === state.archStep ? "var(--accent-pine)" : "var(--border-hairline)"};background:${i === state.archStep ? "var(--accent-pine)" : "var(--bg-canvas)"};color:${i === state.archStep ? "#FFF" : "var(--ink-secondary)"};font-size:11.5px;font-weight:600;">${i + 1}</button>
                  `).join("")}
                </div>
              </div>
              <div style="display:flex;gap:8px;">
                <button type="button" class="seg-btn" data-action="arch-case" data-key="">↺ 复原全貌</button>
                <button type="button" class="seg-btn" data-action="arch-delta" data-delta="-1">← 上一步</button>
                <button type="button" class="seg-btn active" data-action="arch-delta" data-delta="1">下一步 →</button>
              </div>
            </div>
            <div class="step-trio">
              <div><div class="step-label">正在执行</div><div class="step-text" style="font-weight:600;">${esc(curStep.doing)}</div></div>
              <div><div class="step-label">为何进入此分支 / 判断依据</div><div class="step-text" style="color:var(--ink-secondary);">${esc(curStep.why)}</div></div>
              <div><div class="step-label">本步产出 / 状态变化</div><div class="step-text" style="color:${curStep.warn ? "var(--semantic-amber)" : "var(--accent-pine)"};">${esc(curStep.result)}</div></div>
            </div>
          </div>
        ` : `
          <div class="legend-bar mono">
            <span>◆ 菱形=条件判断 &nbsp;&nbsp; ↺ 虚线=追问/复核回环 &nbsp;&nbsp; ╍ 红虚线=安全约束或证据不足降级出口</span>
            <div class="arch-legend-actions">
              ${state.archMech === "routing" ? `<button type="button" class="arch-jump-btn" data-action="arch-mech" data-key="context">展开 02 上下文与观察（L1–L7）→</button><button type="button" class="arch-jump-btn" data-action="arch-mech" data-key="skills">展开 03 Skill 源码 →</button>` : ""}
              ${state.archMech === "evidence" ? `<button type="button" class="arch-jump-btn" data-action="arch-mech" data-key="quality">展开 06 质量工程（观测与评测飞轮）→</button>` : ""}
              <button type="button" style="border:0;background:transparent;color:var(--accent-pine);font-weight:600;" data-action="open-source" data-key="${m.source}">📖 展开机制基线原文 ›</button>
            </div>
          </div>
        `}
      </div>
    `;
  }

  /* =========================================================================
     CONTEXT & ASYNC OBSERVER · SPLIT TWO 6-NODE CLEAN DIAGRAMS (ARCHITECTURE 02)
     ========================================================================= */
  function renderContextFocusStrip(kind, key) {
    const ca = DATA.contextArch;
    if (!ca || !key) return "";
    const item = kind === "layer" ? ca.layers[key] : ca.workers[key];
    if (!item) return "";
    const isWarn = key === "l5" || key === "ctx_gate";
    const isSafety = key === "temp_token";
    return `
      <div class="it-detail-strip ${isSafety ? "safety" : (isWarn ? "warn" : "")}">
        <div class="it-detail-main">
          <div class="it-detail-head">
            <span class="it-layer-pill mono">${esc(item.layer)}</span>
            <strong>${esc(item.title)}</strong>
            ${item.path ? `<span class="mono" style="font-size:11px;color:var(--ink-muted);">${esc(item.path)}</span>` : ""}
          </div>
          <p class="it-detail-text">${esc(item.summary)}</p>
          <div class="it-dep-pills">
            ${(item.deps || []).map((d) => `<span class="it-dep-pill mono">${esc(d)}</span>`).join("")}
          </div>
        </div>
        <button type="button" class="focus-ghost-btn mono" data-action="ctx-clear" aria-label="关闭节点说明">✕</button>
      </div>
    `;
  }

  function renderContextLayersSvg() {
    const sel = (k) => state.ctxFocus && state.ctxFocus.kind === "layer" && state.ctxFocus.key === k;
    const nbox = (k, baseFill = "#FFFFFF", baseStroke = "#C2CCBA") => {
      if (sel(k)) return { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", pillBg: "rgba(255,255,255,0.18)", pillTxt: "#FFFFFF", sw: 2.1 };
      return { fill: baseFill, stroke: baseStroke, text: "#141C18", sub: "#67766E", pillBg: "#E6F1EB", pillTxt: "#1C4B39", sw: 1.25 };
    };
    const s12 = nbox("l12");
    const s34 = nbox("l34");
    const s5 = sel("l5")
      ? { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", pillBg: "rgba(255,255,255,0.18)", pillTxt: "#FFFFFF", sw: 2.1 }
      : { fill: "#F7F7F2", stroke: "#94A3B8", text: "#334155", sub: "#64748B", pillBg: "#E2E8F0", pillTxt: "#475569", sw: 1.2 };
    const s67 = nbox("l67");
    const sAsm = nbox("assembler", "#F1F7F4", "#2A6A51");
    const sOut = nbox("llm_in", "#FFFFFF", "#2A6A51");

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 366" role="img" aria-label="图一：L1至L7分层上下文组装示意图">
        <defs>
          <marker id="ctx-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
        </defs>

        <!-- Band Labels -->
        <text x="28" y="22" class="mono" font-size="10.5" font-weight="650" fill="#1C4B39">指令层 · INSTRUCTIONS（L1–L4）</text>
        <line x1="28" y1="189" x2="392" y2="189" stroke="#DCE1D5" stroke-width="1" stroke-dasharray="4 3"/>
        <text x="28" y="209" class="mono" font-size="10.5" font-weight="650" fill="#475569">数据层 · DATA（L5–L7）</text>

        <!-- Clean Orthogonal Bus: 4 Layer Cards -> ContextAssembler -> LLM Input -->
        <path class="svg-edge" d="M 392 64 L 456 64 L 456 189" fill="none" stroke="#2A6A51" stroke-width="1.5" stroke-linejoin="round"/>
        <path class="flow-alive" d="M 392 64 L 456 64 L 456 189" fill="none" stroke="#1C4B39" stroke-width="1.6" opacity="0.5"/>
        <path class="svg-edge" d="M 392 140 L 456 140" fill="none" stroke="#2A6A51" stroke-width="1.5"/>
        <path class="svg-edge" d="M 392 249 L 456 249" fill="none" stroke="#94A3B8" stroke-width="1.35" stroke-dasharray="4 3"/>
        <path class="svg-edge" d="M 392 323 L 456 323 L 456 189" fill="none" stroke="#2A6A51" stroke-width="1.5" stroke-linejoin="round"/>
        <path class="flow-alive" d="M 392 323 L 456 323 L 456 189" fill="none" stroke="#1C4B39" stroke-width="1.6" opacity="0.5"/>

        <line class="svg-edge" x1="456" y1="189" x2="518" y2="189" stroke="#1C4B39" stroke-width="1.7" marker-end="url(#ctx-arr-pine)"/>
        <path class="flow-alive" d="M 456 189 L 518 189" fill="none" stroke="#1C4B39" stroke-width="1.8" opacity="0.55"/>
        <text x="487" y="177" text-anchor="middle" font-size="10.5" fill="#4A5951">分区组装</text>

        <line class="svg-edge" x1="730" y1="189" x2="786" y2="189" stroke="#1C4B39" stroke-width="1.7" marker-end="url(#ctx-arr-pine)"/>
        <path class="flow-alive" d="M 730 189 L 786 189" fill="none" stroke="#1C4B39" stroke-width="1.8" opacity="0.55"/>
        <text x="758" y="177" text-anchor="middle" font-size="10.5" fill="#1C4B39">本轮输入</text>

        <!-- Node 1: L1-L2 -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 L1 至 L2 系统与用户指令" data-action="ctx-select" data-kind="layer" data-key="l12">
          <rect class="box" x="28" y="32" width="364" height="64" rx="9" fill="${s12.fill}" stroke="${s12.stroke}" stroke-width="${s12.sw}"/>
          <rect x="42" y="42" width="52" height="18" rx="9" fill="${s12.pillBg}"/>
          <text x="68" y="54.5" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="${s12.pillTxt}">L1–L2</text>
          <text x="104" y="56" font-size="13.5" font-weight="680" fill="${s12.text}">系统安全边界与用户指令</text>
          <text x="42" y="81" font-size="11" fill="${s12.sub}">身份底线 · AccountPreference（临时模式 L2 为空）</text>
        </g>

        <!-- Node 2: L3-L4 -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 L3 至 L4 会话事实与渐进 Skill" data-action="ctx-select" data-kind="layer" data-key="l34">
          <rect class="box" x="28" y="108" width="364" height="64" rx="9" fill="${s34.fill}" stroke="${s34.stroke}" stroke-width="${s34.sw}"/>
          <rect x="42" y="118" width="52" height="18" rx="9" fill="${s34.pillBg}"/>
          <text x="68" y="130.5" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="${s34.pillTxt}">L3–L4</text>
          <text x="104" y="132" font-size="13.5" font-weight="680" fill="${s34.text}">会话原子事实与渐进 Skill</text>
          <text x="42" y="157" font-size="11" fill="${s34.sub}">ChatContextItem · 按阶段白名单读取 Skill 规范</text>
        </g>

        <!-- Node 3: L5 Reserved -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 L5 预留长期记忆与纵向档案槽位" data-action="ctx-select" data-kind="layer" data-key="l5">
          <rect class="box" x="28" y="218" width="364" height="62" rx="9" fill="${s5.fill}" stroke="${s5.stroke}" stroke-width="${s5.sw}" stroke-dasharray="${sel("l5") ? "" : "5 3.5"}"/>
          <rect x="42" y="228" width="84" height="18" rx="9" fill="${s5.pillBg}"/>
          <text x="84" y="240.5" text-anchor="middle" class="mono" font-size="9.8" font-weight="700" fill="${s5.pillTxt}">L5 · PR #4B</text>
          <text x="136" y="242" font-size="13.5" font-weight="680" fill="${s5.text}">长期记忆与纵向档案（预留）</text>
          <text x="42" y="266" font-size="11" fill="${s5.sub}">L5a 普通 Memory / L5b 授权纵向记录 · 当前只读空槽</text>
        </g>

        <!-- Node 4: L6-L7 -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 L6 历史压缩与 L7 共享知识" data-action="ctx-select" data-kind="layer" data-key="l67">
          <rect class="box" x="28" y="292" width="364" height="62" rx="9" fill="${s67.fill}" stroke="${s67.stroke}" stroke-width="${s67.sw}"/>
          <rect x="42" y="302" width="52" height="18" rx="9" fill="${s67.pillBg}"/>
          <text x="68" y="314.5" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="${s67.pillTxt}">L6–L7</text>
          <text x="104" y="316" font-size="13.5" font-weight="680" fill="${s67.text}">历史压缩 + 共享知识检索</text>
          <text x="42" y="340" font-size="11" fill="${s67.sub}">ProcessHistory 按需重读 · Knowledge 防外发门禁</text>
        </g>

        <!-- Node 5: ContextAssembler -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 ContextAssembler 分层组装器" data-action="ctx-select" data-kind="layer" data-key="assembler">
          <rect class="box" x="520" y="132" width="210" height="114" rx="10" fill="${sAsm.fill}" stroke="${sAsm.stroke}" stroke-width="${sAsm.sw}"/>
          <text x="625" y="156" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="${sel("assembler") ? "rgba(255,255,255,0.8)" : "#2A6A51"}">CONTEXT ASSEMBLER</text>
          <text x="625" y="182" text-anchor="middle" font-size="14.5" font-weight="700" fill="${sAsm.text}">分层上下文组装器</text>
          <text x="625" y="206" text-anchor="middle" font-size="11" fill="${sAsm.sub}">指令层与数据层严格分区</text>
          <text x="625" y="225" text-anchor="middle" font-size="11" fill="${sAsm.sub}">双模式裁剪 · 本地模型锁定</text>
        </g>

        <!-- Node 6: LLM Turn Input -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看本轮 LLM 输入" data-action="ctx-select" data-kind="layer" data-key="llm_in">
          <rect class="box" x="788" y="132" width="204" height="114" rx="10" fill="${sOut.fill}" stroke="${sOut.stroke}" stroke-width="${sOut.sw}"/>
          <text x="890" y="156" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="${sel("llm_in") ? "rgba(255,255,255,0.8)" : "#2A6A51"}">TURN INPUT</text>
          <text x="890" y="182" text-anchor="middle" font-size="14.5" font-weight="700" fill="${sOut.text}">本轮 LLM 输入</text>
          <text x="890" y="206" text-anchor="middle" font-size="11" fill="${sOut.sub}">多角色模型按需调用</text>
          <text x="890" y="225" text-anchor="middle" font-size="11" fill="${sOut.sub}">数据库全量 ≠ 本轮上下文</text>
        </g>
      </svg>
    `;
  }

  function renderContextWorkerSvg() {
    const sel = (k) => state.ctxFocus && state.ctxFocus.kind === "worker" && state.ctxFocus.key === k;
    const wbox = (k, baseFill = "#FFFFFF", baseStroke = "#C2CCBA") => {
      if (sel(k)) return { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", sw: 2.1 };
      return { fill: baseFill, stroke: baseStroke, text: "#141C18", sub: "#67766E", sw: 1.25 };
    };
    const sTurn = wbox("online_turn", "#F1F7F4", "#2A6A51");
    const sQueue = wbox("obs_queue");
    const sWorker = wbox("obs_worker");
    const sGate = wbox("ctx_gate", "#FBFBF7", "#B45309");
    const sTmpIn = wbox("temp_entry");
    const sTmpTok = wbox("temp_token");
    const sZeroSel = sel("temp_token");

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 336" role="img" aria-label="图二：正式账户异步Observer与无痕临时模式物理隔离示意图">
        <defs>
          <marker id="w-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
          <marker id="w-arr-safe" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
        </defs>

        <!-- MODE A: Formal Account Async Pipeline -->
        <text x="28" y="26" class="mono" font-size="10.5" font-weight="650" fill="#1C4B39">MODE A · 正式账户模式（Account 归属 · CSRF + Fencing Token · 异步不阻塞在线响应）</text>

        <line class="svg-edge" x1="236" y1="83" x2="274" y2="83" stroke="#1C4B39" stroke-width="1.6" marker-end="url(#w-arr-pine)"/>
        <path class="flow-alive" d="M 236 83 L 274 83" fill="none" stroke="#1C4B39" stroke-width="1.7" opacity="0.55"/>
        <line class="svg-edge" x1="478" y1="83" x2="516" y2="83" stroke="#1C4B39" stroke-width="1.6" marker-end="url(#w-arr-pine)"/>
        <path class="flow-alive" d="M 478 83 L 516 83" fill="none" stroke="#1C4B39" stroke-width="1.7" opacity="0.55"/>
        <line class="svg-edge" x1="734" y1="83" x2="772" y2="83" stroke="#1C4B39" stroke-width="1.6" marker-end="url(#w-arr-pine)"/>
        <path class="flow-alive" d="M 734 83 L 772 83" fill="none" stroke="#1C4B39" stroke-width="1.7" opacity="0.55"/>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看在线主链路落库" data-action="ctx-select" data-kind="worker" data-key="online_turn">
          <rect class="box" x="28" y="42" width="208" height="82" rx="9" fill="${sTurn.fill}" stroke="${sTurn.stroke}" stroke-width="${sTurn.sw}"/>
          <text x="132" y="70" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sTurn.text}">在线主链路落库</text>
          <text x="132" y="91" text-anchor="middle" font-size="11" fill="${sTurn.sub}">原子写入 ChatTurn</text>
          <text x="132" y="109" text-anchor="middle" font-size="10.5" fill="${sTurn.sub}">Fencing Token 防并发覆写</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看入队 ObserverJob" data-action="ctx-select" data-kind="worker" data-key="obs_queue">
          <rect class="box" x="276" y="42" width="202" height="82" rx="9" fill="${sQueue.fill}" stroke="${sQueue.stroke}" stroke-width="${sQueue.sw}"/>
          <text x="377" y="70" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sQueue.text}">入队 ObserverJob</text>
          <text x="377" y="91" text-anchor="middle" font-size="11" class="mono" fill="${sQueue.sub}">status = pending</text>
          <text x="377" y="109" text-anchor="middle" font-size="10.5" fill="${sQueue.sub}">零阻塞 SSE 流式输出</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看独立 Observer Worker" data-action="ctx-select" data-kind="worker" data-key="obs_worker">
          <rect class="box" x="518" y="42" width="216" height="82" rx="9" fill="${sWorker.fill}" stroke="${sWorker.stroke}" stroke-width="${sWorker.sw}"/>
          <text x="626" y="70" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sWorker.text}">独立 Observer Worker</text>
          <text x="626" y="91" text-anchor="middle" font-size="11" fill="${sWorker.sub}">SQLite CAS 认领 · 同会话 FIFO</text>
          <text x="626" y="109" text-anchor="middle" font-size="10.5" fill="${sWorker.sub}">超时恢复 · 零 Celery 依赖</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看硬门禁写入 ChatContextItem" data-action="ctx-select" data-kind="worker" data-key="ctx_gate">
          <rect class="box" x="774" y="42" width="218" height="82" rx="9" fill="${sGate.fill}" stroke="${sGate.stroke}" stroke-width="${sGate.sw}"/>
          <text x="883" y="70" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sGate.text}">硬门禁写 ChatContextItem</text>
          <text x="883" y="91" text-anchor="middle" font-size="11" fill="${sGate.sub}">禁 pending 覆盖正式决策</text>
          <text x="883" y="109" text-anchor="middle" font-size="10.5" fill="${sGate.sub}">附来源追溯 · 回哺下轮 L3</text>
        </g>

        <!-- Clean Physical Isolation Divider -->
        <line x1="28" y1="164" x2="992" y2="164" stroke="#C2CCBA" stroke-width="1.2" stroke-dasharray="6 4"/>
        <rect x="370" y="152" width="280" height="24" rx="12" fill="#FDF5E9" stroke="#B45309" stroke-width="1"/>
        <text x="510" y="168" text-anchor="middle" font-size="10.5" font-weight="650" fill="#B45309">物理隔离 · 正式落库与无痕临时零交叉</text>

        <!-- MODE B: Stateless Temporary Mode -->
        <text x="28" y="202" class="mono" font-size="10.5" font-weight="650" fill="#475569">MODE B · 无痕临时模式（/api/chat/temporary/stream · 无需登录）</text>

        <line class="svg-edge" x1="320" y1="258" x2="366" y2="258" stroke="#5B6A62" stroke-width="1.55" marker-end="url(#w-arr-pine)"/>
        <line class="svg-edge" x1="666" y1="258" x2="706" y2="258" stroke="#9F2D20" stroke-width="1.5" stroke-dasharray="4 3" marker-end="url(#w-arr-safe)"/>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看无痕临时流式入口" data-action="ctx-select" data-kind="worker" data-key="temp_entry">
          <rect class="box" x="28" y="216" width="292" height="84" rx="9" fill="${sTmpIn.fill}" stroke="${sTmpIn.stroke}" stroke-width="${sTmpIn.sw}"/>
          <text x="174" y="245" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sTmpIn.text}">无痕临时流式入口</text>
          <text x="174" y="266" text-anchor="middle" font-size="11" fill="${sTmpIn.sub}">白名单拒收客户端伪造历史/工具结果</text>
          <text x="174" y="284" text-anchor="middle" font-size="10.5" fill="${sTmpIn.sub}">请求体日志脱敏（Redaction Filter）</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 HMAC 签名临时令牌" data-action="ctx-select" data-kind="worker" data-key="temp_token">
          <rect class="box" x="368" y="216" width="298" height="84" rx="9" fill="${sTmpTok.fill}" stroke="${sTmpTok.stroke}" stroke-width="${sTmpTok.sw}"/>
          <text x="517" y="245" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sTmpTok.text}">HMAC 签名 ephemeral_token</text>
          <text x="517" y="266" text-anchor="middle" font-size="11" fill="${sTmpTok.sub}">服务端签发 24h 防篡改令牌（错即 400）</text>
          <text x="517" y="284" text-anchor="middle" font-size="10.5" fill="${sTmpTok.sub}">保留 local_model_only 受限文献锁定</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看零落库零观察边界" data-action="ctx-select" data-kind="worker" data-key="temp_token">
          <rect class="box" x="708" y="216" width="284" height="84" rx="9" fill="${sZeroSel ? "#9F2D20" : "#FCF2F0"}" stroke="#9F2D20" stroke-width="${sZeroSel ? 2.1 : 1.35}" stroke-dasharray="${sZeroSel ? "" : "5 3.5"}"/>
          <text x="850" y="245" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sZeroSel ? "#FFFFFF" : "#9F2D20"}">严格 0 落库 · 0 Observer</text>
          <text x="850" y="266" text-anchor="middle" font-size="11" fill="${sZeroSel ? "rgba(255,255,255,0.88)" : "#7F2319"}">不写 Account / Session / Turn / Artifact</text>
          <text x="850" y="284" text-anchor="middle" font-size="10.5" fill="${sZeroSel ? "rgba(255,255,255,0.84)" : "#9F2D20"}">关闭即销毁 · 绝不触发后台观察任务</text>
        </g>
      </svg>
    `;
  }

  function renderContextMobileLayers() {
    return `
      <button type="button" class="m-flow-card lit" data-action="ctx-select" data-kind="layer" data-key="l12"><strong>L1–L2 · 系统安全边界与用户指令</strong><div style="font-size:12px;color:var(--ink-secondary);">指令层 · AccountPreference（临时模式 L2 为空）</div></button>
      <button type="button" class="m-flow-card lit" data-action="ctx-select" data-kind="layer" data-key="l34"><strong>L3–L4 · 会话原子事实与渐进 Skill</strong><div style="font-size:12px;color:var(--ink-secondary);">指令层 · ChatContextItem + 白名单加载规范</div></button>
      <button type="button" class="m-flow-card gate" data-action="ctx-select" data-kind="layer" data-key="l5"><strong>L5 · 长期记忆与纵向档案（PR #4B 预留）</strong><div style="font-size:12px;color:var(--ink-secondary);">数据层 · 当前只读空槽位，严禁静默混写</div></button>
      <button type="button" class="m-flow-card" data-action="ctx-select" data-kind="layer" data-key="l67"><strong>L6 历史压缩 + L7 共享知识检索</strong><div style="font-size:12px;color:var(--ink-secondary);">数据层 · ProcessHistory 重读 + 防外发门禁</div></button>
      <div class="m-arrow">↓ 分区隔离组装</div>
      <button type="button" class="m-flow-card lit" data-action="ctx-select" data-kind="layer" data-key="assembler"><strong>ContextAssembler → 本轮 LLM 最小必要输入</strong><div style="font-size:12px;color:var(--accent-pine);">数据库全量 ≠ 本轮模型上下文</div></button>
    `;
  }

  function renderContextMobileWorkers() {
    return `
      <button type="button" class="m-flow-card lit" data-action="ctx-select" data-kind="worker" data-key="online_turn"><strong>MODE A · 在线落库 ChatTurn</strong><div style="font-size:12px;color:var(--ink-secondary);">正式账户 · CSRF + Fencing Token 并发保护</div></button>
      <div class="m-arrow">↓ 追加 ObserverJob（pending，不阻塞流式）</div>
      <button type="button" class="m-flow-card" data-action="ctx-select" data-kind="worker" data-key="obs_worker"><strong>独立 Observer Worker</strong><div style="font-size:12px;color:var(--ink-secondary);">CAS 原子认领 · 同会话 FIFO · 零 Celery</div></button>
      <div class="m-arrow">↓ 后端硬门禁审核</div>
      <button type="button" class="m-flow-card warn" data-action="ctx-select" data-kind="worker" data-key="ctx_gate"><strong>写入 ChatContextItem（回哺下轮 L3）</strong><div style="font-size:12px;">禁 pending 覆盖 formal_decision · 附来源追溯</div></button>
      <div class="m-arrow">── 物理隔离 · 零交叉 ──</div>
      <button type="button" class="m-flow-card exit" data-action="ctx-select" data-kind="worker" data-key="temp_token"><strong>MODE B · 无痕临时模式（0 落库 · 0 Observer）</strong><div style="font-size:12px;margin-top:2px;">仅信服务端 HMAC ephemeral_token · 日志脱敏 · 保留本地文献锁</div></button>
    `;
  }

  function renderContextArchSection() {
    const ca = DATA.contextArch;
    if (!ca) return "";
    const showLayers = state.ctxTab === "all" || state.ctxTab === "layers";
    const showWorkers = state.ctxTab === "all" || state.ctxTab === "workers";
    const layerFocus = state.ctxFocus && state.ctxFocus.kind === "layer" ? renderContextFocusStrip("layer", state.ctxFocus.key) : "";
    const workerFocus = state.ctxFocus && state.ctxFocus.kind === "worker" ? renderContextFocusStrip("worker", state.ctxFocus.key) : "";

    return `
      <section id="context-observer-arch" class="it-section" aria-label="分层上下文与异步观察架构">
        <div class="it-skill-bar">
          <div class="it-skill-meta">
            <span class="mono" style="font-size:11px;color:var(--ink-muted);">拆分为两张 6 节点小图：</span>
            <span class="it-active-skill">
              <span class="it-live-dot" aria-hidden="true"></span>
              <strong>L1–L7 上下文 · 异步 Observer · 双模式隔离</strong>
            </span>
          </div>
          <div class="it-skill-controls">
            <div class="seg-bar" role="group" aria-label="上下文视图切换">
              <button type="button" class="seg-btn ${state.ctxTab === "all" ? "active" : ""}" data-action="ctx-tab" data-key="all">双图并览</button>
              <button type="button" class="seg-btn ${state.ctxTab === "layers" ? "active" : ""}" data-action="ctx-tab" data-key="layers">图一 · 分层上下文</button>
              <button type="button" class="seg-btn ${state.ctxTab === "workers" ? "active" : ""}" data-action="ctx-tab" data-key="workers">图二 · 异步与双模式</button>
            </div>
            <button type="button" class="arch-source-link mono" data-action="open-source" data-key="context-observer">📖 基线原文 §6.1 ›</button>
          </div>
        </div>

        ${showLayers ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 01</span>
                <strong>分层上下文组装（L1–L7）· 指令层与数据层分区</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意节点查看对应源码模块与边界约束</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderContextLayersSvg()}</div>
            <div class="mobile-flow-stack">${renderContextMobileLayers()}</div>
            ${layerFocus}
            <div class="legend-bar mono">
              <span>实线边框=当前已落地模块 &nbsp;&nbsp; 虚线边框=PR #4B 只读预留槽位（不静默混写）</span>
              <span>backend/agent_runtime/context_assembly.py</span>
            </div>
          </div>
        ` : ""}

        ${showWorkers ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 02</span>
                <strong>正式账户异步 Observer 与无痕临时模式物理隔离</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意节点查看并发保护、FIFO 与零落库防线</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderContextWorkerSvg()}</div>
            <div class="mobile-flow-stack">${renderContextMobileWorkers()}</div>
            ${workerFocus}
            <div class="legend-bar mono">
              <span>上轨=正式账户持久化 + 独立 Worker 异步回哺 L3 &nbsp;&nbsp; 下轨=无痕临时 0 落库 · HMAC 防篡改</span>
              <span>observer.py · temporary_service.py</span>
            </div>
          </div>
        ` : ""}
      </section>
    `;
  }

  /* =========================================================================
     QUALITY ENGINEERING · DUAL-SYSTEM BOUNDARY + HUMAN FLYWHEEL (ARCH 06)
     ========================================================================= */
  function renderQualityFocusStrip(kind, key) {
    const qa = DATA.qualityArch;
    if (!qa || !key) return "";
    const item = kind === "system" ? qa.systems[key] : qa.flywheel[key];
    if (!item) return "";
    const isSafety = key === "boundary_rules";
    const isWarn = key === "f3" || key === "f6" || key === "f9" || key === "hl_api";
    return `
      <div class="it-detail-strip ${isSafety ? "safety" : (isWarn ? "warn" : "")}">
        <div class="it-detail-main">
          <div class="it-detail-head">
            <span class="it-layer-pill mono">${esc(item.layer)}</span>
            <strong>${esc(item.title)}</strong>
            ${item.path ? `<span class="mono" style="font-size:11px;color:var(--ink-muted);">${esc(item.path)}</span>` : ""}
          </div>
          <p class="it-detail-text">${esc(item.summary)}</p>
          <div class="it-dep-pills">
            ${(item.deps || []).map((d) => `<span class="it-dep-pill mono">${esc(d)}</span>`).join("")}
          </div>
        </div>
        <button type="button" class="focus-ghost-btn mono" data-action="qe-clear" aria-label="关闭节点说明">✕</button>
      </div>
    `;
  }

  function renderQualityBoundarySvg() {
    const sel = (k) => state.qeFocus && state.qeFocus.kind === "system" && state.qeFocus.key === k;
    const sbox = (k, baseFill = "#FFFFFF", baseStroke = "#C2CCBA") => {
      if (sel(k)) return { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", sw: 2.1 };
      return { fill: baseFill, stroke: baseStroke, text: "#141C18", sub: "#67766E", sw: 1.25 };
    };
    const sRt = sbox("hl_runtime", "#FFFFFF", "#2A6A51");
    const sTr = sbox("hl_trace");
    const sApi = sbox("hl_api");
    const sUi = sbox("qe_ui", "#F1F7F4", "#2A6A51");
    const sQTr = sbox("qe_trace");
    const sQSt = sbox("qe_store");
    const sQEv = sbox("qe_eval");
    const sRedSel = sel("boundary_rules");

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 442" role="img" aria-label="图一：HerbLens 与 Quality 双系统边界及受控数据通道">
        <defs>
          <marker id="qe-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
          <marker id="qe-arr-pine-rev" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M9 2L2 5L9 8Z" fill="#2A6A51"/></marker>
          <marker id="qe-arr-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#5B6E64"/></marker>
        </defs>

        <!-- Left System Container: HerbLens Product -->
        <rect x="20" y="18" width="384" height="316" rx="12" fill="#F7FAF8" stroke="#B7CCC0" stroke-width="1.25" stroke-dasharray="5 3.5"/>
        <text x="36" y="42" class="mono" font-size="10.5" font-weight="700" fill="#1C4B39">HERBLENS 产品系统（backend/ · 端口 :8000）</text>

        <!-- Right System Container: Quality Engineering -->
        <rect x="600" y="18" width="400" height="316" rx="12" fill="#F9F9F6" stroke="#B8C4B2" stroke-width="1.25" stroke-dasharray="5 3.5"/>
        <text x="616" y="42" class="mono" font-size="10.5" font-weight="700" fill="#334155">QUALITY 质量工程系统（quality/ · :8100 / :5174）</text>

        <!-- Center Isolation Wall -->
        <line x1="502" y1="22" x2="502" y2="334" stroke="#B45309" stroke-width="1.4" stroke-dasharray="6 4" opacity="0.72"/>
        <rect x="416" y="32" width="172" height="44" rx="9" fill="#FDF5E9" stroke="#B45309" stroke-width="1.15"/>
        <text x="502" y="51" text-anchor="middle" font-size="11.5" font-weight="700" fill="#B45309">双系统零耦合隔离</text>
        <text x="502" y="67" text-anchor="middle" font-size="10" fill="#9A3412">零互导 · 零共享库 · 零改库</text>

        <!-- Internal Left Connector: Runtime -> JSONL Trace -->
        <line class="svg-edge" x1="212" y1="122" x2="212" y2="152" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#qe-arr-pine)"/>
        <text x="222" y="141" font-size="10" fill="#4A5951">正式轮次追加写</text>

        <!-- Internal Right Connectors -->
        <line class="svg-edge" x1="704" y1="154" x2="704" y2="124" stroke="#5B6E64" stroke-width="1.3" marker-end="url(#qe-arr-muted)"/>
        <line class="svg-edge" x1="896" y1="154" x2="896" y2="124" stroke="#5B6E64" stroke-width="1.3" marker-end="url(#qe-arr-muted)"/>
        <line class="svg-edge" x1="896" y1="248" x2="896" y2="224" stroke="#5B6E64" stroke-width="1.3" marker-end="url(#qe-arr-muted)"/>

        <!-- Channel A: Offline Read-Only JSONL (hl_trace -> qe_trace) -->
        <path class="svg-edge" d="M 388 188 L 614 188" fill="none" stroke="#2A6A51" stroke-width="1.65" stroke-dasharray="5 3.5" marker-end="url(#qe-arr-pine)"/>
        <path class="flow-alive" d="M 388 188 L 614 188" fill="none" stroke="#1C4B39" stroke-width="1.8" opacity="0.55"/>
        <rect x="418" y="153" width="168" height="24" rx="12" fill="#FCFBF8" stroke="#2A6A51" stroke-width="1"/>
        <text x="502" y="169" text-anchor="middle" font-size="10.5" font-weight="650" fill="#1C4B39">通道 A · 离线只读 JSONL</text>
        <text x="502" y="206" text-anchor="middle" font-size="10" fill="#4A5951">real 脱敏 / synthetic 可含查询</text>

        <!-- Channel B: Restricted Local Loopback HTTP (qe_eval <-> hl_api) -->
        <path class="svg-edge" d="M 390 282 L 614 282" fill="none" stroke="#1C4B39" stroke-width="1.7" marker-start="url(#qe-arr-pine-rev)" marker-end="url(#qe-arr-pine)"/>
        <path class="flow-alive" d="M 614 282 L 390 282" fill="none" stroke="#1C4B39" stroke-width="1.8" opacity="0.55"/>
        <rect x="414" y="247" width="176" height="24" rx="12" fill="#FCFBF8" stroke="#1C4B39" stroke-width="1"/>
        <text x="502" y="263" text-anchor="middle" font-size="10.5" font-weight="650" fill="#1C4B39">通道 B · 受限回环 HTTP</text>
        <text x="502" y="300" text-anchor="middle" font-size="10" fill="#4A5951">DEBUG + 127.0.0.1 + 令牌 (否即 404)</text>

        <!-- Left Nodes -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 HerbLens 正式会话与共享 RAG" data-action="qe-select" data-kind="system" data-key="hl_runtime">
          <rect class="box" x="36" y="56" width="352" height="66" rx="9" fill="${sRt.fill}" stroke="${sRt.stroke}" stroke-width="${sRt.sw}"/>
          <text x="212" y="83" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sRt.text}">Agent 运行与共享 RAG 检索</text>
          <text x="212" y="104" text-anchor="middle" font-size="11" fill="${sRt.sub}">正式会话分配 trace_id · 无痕临时模式 0 采集</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 JSONL 检索记录" data-action="qe-select" data-kind="system" data-key="hl_trace">
          <rect class="box" x="36" y="154" width="352" height="68" rx="9" fill="${sTr.fill}" stroke="${sTr.stroke}" stroke-width="${sTr.sw}"/>
          <text x="212" y="181" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sTr.text}">JSONL 检索记录（仅开发期）</text>
          <text x="212" y="203" text-anchor="middle" font-size="10.8" fill="${sTr.sub}">backend/var/retrieval-traces/ · 留 30 天 · 不入 Git</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看受限本地内部 HTTP 接口" data-action="qe-select" data-kind="system" data-key="hl_api">
          <rect class="box" x="36" y="248" width="352" height="68" rx="9" fill="${sApi.fill}" stroke="${sApi.stroke}" stroke-width="${sApi.sw}"/>
          <text x="212" y="275" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sApi.text}">受限本地内部 HTTP 接口</text>
          <text x="212" y="297" text-anchor="middle" font-size="10.8" fill="${sApi.sub}">/api/internal/quality/* · 调真实检索 · 不写 trace</text>
        </g>

        <!-- Right Nodes -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看独立 Vue 3 质量工作台" data-action="qe-select" data-kind="system" data-key="qe_ui">
          <rect class="box" x="616" y="56" width="368" height="66" rx="9" fill="${sUi.fill}" stroke="${sUi.stroke}" stroke-width="${sUi.sw}"/>
          <text x="800" y="83" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sUi.text}">独立 Vue 3 质量工作台（4 页）</text>
          <text x="800" y="104" text-anchor="middle" font-size="11" fill="${sUi.sub}">检索记录 · 问题审核 · 评测集 · 评测实验</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看离线只读观测与 11 类可疑信号" data-action="qe-select" data-kind="system" data-key="qe_trace">
          <rect class="box" x="616" y="154" width="176" height="68" rx="9" fill="${sQTr.fill}" stroke="${sQTr.stroke}" stroke-width="${sQTr.sw}"/>
          <text x="704" y="181" text-anchor="middle" font-size="13" font-weight="700" fill="${sQTr.text}">离线观测与诊断</text>
          <text x="704" y="203" text-anchor="middle" font-size="10.5" fill="${sQTr.sub}">11 类信号 · 指纹还原</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看无数据库分级存储" data-action="qe-select" data-kind="system" data-key="qe_store">
          <rect class="box" x="808" y="154" width="176" height="68" rx="9" fill="${sQSt.fill}" stroke="${sQSt.stroke}" stroke-width="${sQSt.sw}"/>
          <text x="896" y="181" text-anchor="middle" font-size="13" font-weight="700" fill="${sQSt.text}">无数据库分级存储</text>
          <text x="896" y="203" text-anchor="middle" font-size="10.5" fill="${sQSt.sub}">local/ 忽略 · datasets/ 入库</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看评测执行与版本对比引擎" data-action="qe-select" data-kind="system" data-key="qe_eval">
          <rect class="box" x="616" y="248" width="368" height="68" rx="9" fill="${sQEv.fill}" stroke="${sQEv.stroke}" stroke-width="${sQEv.sw}"/>
          <text x="800" y="275" text-anchor="middle" font-size="13.5" font-weight="700" fill="${sQEv.text}">评测执行与版本对比引擎</text>
          <text x="800" y="297" text-anchor="middle" font-size="10.8" fill="${sQEv.sub}">qe/herblens.py · 检测未重启 · 证据点初筛/语义评价</text>
        </g>

        <!-- Bottom Privacy & Isolation Red Rail -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看双系统隔离与隐私红线" data-action="qe-select" data-kind="system" data-key="boundary_rules">
          <rect class="box" x="20" y="356" width="980" height="68" rx="9" fill="${sRedSel ? "#9F2D20" : "#FCF2F0"}" stroke="#9F2D20" stroke-width="${sRedSel ? 2.1 : 1.35}" stroke-dasharray="${sRedSel ? "" : "6 4"}"/>
          <text x="42" y="384" font-size="13" font-weight="700" fill="${sRedSel ? "#FFFFFF" : "#9F2D20"}">隐私、会话与隔离硬红线（AST 双向测试校验零业务代码互导）</text>
          <text x="42" y="407" font-size="11" fill="${sRedSel ? "rgba(255,255,255,0.88)" : "#7F2319"}">无痕临时会话 0 采集 · 永不记用户原话/完整对话/文献本地全文 · real 发远端诊断须预览授权 · 真实健康信息绝不入 Git</text>
          <rect x="876" y="376" width="104" height="24" rx="12" fill="${sRedSel ? "rgba(255,255,255,0.18)" : "#F8DFDA"}"/>
          <text x="928" y="392" text-anchor="middle" font-size="10.5" font-weight="650" fill="${sRedSel ? "#FFFFFF" : "#9F2D20"}">硬边界红线</text>
        </g>
      </svg>
    `;
  }

  function renderQualityFlywheelSvg() {
    const sel = (k) => state.qeFocus && state.qeFocus.kind === "flywheel" && state.qeFocus.key === k;
    const fbox = (k, isHuman = false) => {
      if (sel(k)) {
        return {
          fill: isHuman ? "#B45309" : "#1C4B39",
          stroke: isHuman ? "#B45309" : "#1C4B39",
          text: "#FFFFFF",
          sub: "rgba(255,255,255,0.86)",
          pillBg: "rgba(255,255,255,0.2)",
          pillTxt: "#FFFFFF",
          sw: 2.1
        };
      }
      if (isHuman) {
        return { fill: "#FDF5E9", stroke: "#B45309", text: "#9A3412", sub: "#9A3412", pillBg: "#FCE5C4", pillTxt: "#9A3412", sw: 1.5 };
      }
      return { fill: "#FFFFFF", stroke: "#C2CCBA", text: "#141C18", sub: "#67766E", pillBg: "#E6F1EB", pillTxt: "#1C4B39", sw: 1.25 };
    };

    const topNodes = [
      { k: "f1", num: "01", title: "检索记录", sub: "JSONL + 11 类信号", x: 28, human: false },
      { k: "f2", num: "02", title: "问题诊断", sub: "AI 提案 / 手动记录", x: 226, human: false },
      { k: "f3", num: "03", title: "人工审核", sub: "驳回 / 采纳修改", x: 424, human: true },
      { k: "f4", num: "04", title: "Badcase", sub: "本地沉淀 · 待解决", x: 622, human: false },
      { k: "f5", num: "05", title: "合成评测案例", sub: "脱敏改写草稿", x: 820, human: false }
    ];
    const botNodes = [
      { k: "f9", num: "09", title: "人工决策优化 RAG", sub: "绝不自动调参/改库", x: 28, human: true },
      { k: "f8", num: "08", title: "基线与版本对比", sub: "分布 · 改善与退化", x: 278, human: false },
      { k: "f7", num: "07", title: "评测执行", sub: "调真实检索 · 双层判定", x: 528, human: false },
      { k: "f6", num: "06", title: "人工审核入库", sub: "确认合成 → Git 评测集", x: 778, human: true }
    ];

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 362" role="img" aria-label="图二：人工把关的检索质量数据飞轮（9 步闭环）">
        <defs>
          <marker id="fw-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
          <marker id="fw-arr-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#B45309"/></marker>
        </defs>

        <!-- Subtle top note over Gate 03 -->
        <text x="510" y="23" text-anchor="middle" font-size="10.5" font-weight="600" fill="#B45309">驳回即终止 · 仅人工采纳成为 Badcase</text>

        <!-- Top Row Forward Arrows (01 -> 02 -> 03 -> 04 -> 05) -->
        ${[200, 398, 596, 794].map((x1) => `
          <line class="svg-edge" x1="${x1}" y1="75" x2="${x1 + 24}" y2="75" stroke="#2A6A51" stroke-width="1.6" marker-end="url(#fw-arr-pine)"/>
          <path class="flow-alive" d="M ${x1} 75 L ${x1 + 24} 75" fill="none" stroke="#1C4B39" stroke-width="1.7" opacity="0.55"/>
        `).join("")}

        <!-- Right Downward Transition (05 -> 06) -->
        <line class="svg-edge" x1="906" y1="114" x2="906" y2="180" stroke="#B45309" stroke-width="1.65" marker-end="url(#fw-arr-warn)"/>
        <path class="flow-alive" d="M 906 114 L 906 180" fill="none" stroke="#B45309" stroke-width="1.8" opacity="0.55"/>
        <text x="896" y="151" text-anchor="end" font-size="10.5" font-weight="600" fill="#B45309">提交审核</text>

        <!-- Bottom Row Right-to-Left Arrows (06 -> 07 -> 08 -> 09) -->
        ${[778, 528, 278].map((x1) => `
          <line class="svg-edge" x1="${x1}" y1="221" x2="${x1 - 34}" y2="221" stroke="#2A6A51" stroke-width="1.6" marker-end="url(#fw-arr-pine)"/>
          <path class="flow-alive" d="M ${x1} 221 L ${x1 - 34} 221" fill="none" stroke="#1C4B39" stroke-width="1.7" opacity="0.55"/>
        `).join("")}

        <!-- Left Upward Feedback Loop (09 -> 01) -->
        <path class="svg-edge" d="M 114 182 L 114 116" fill="none" stroke="#B45309" stroke-width="1.65" stroke-dasharray="5 3.5" marker-end="url(#fw-arr-warn)"/>
        <path class="flow-alive" d="M 114 182 L 114 116" fill="none" stroke="#B45309" stroke-width="1.8" opacity="0.6"/>
        <rect x="42" y="137" width="144" height="24" rx="12" fill="#FDF5E9" stroke="#B45309" stroke-width="1"/>
        <text x="114" y="153" text-anchor="middle" font-size="10.5" font-weight="650" fill="#B45309">↺ 人工改 RAG 后回归</text>

        <!-- Top 5 Nodes -->
        ${topNodes.map((n) => {
          const st = fbox(n.k, n.human);
          const cx = n.x + 86;
          return `
            <g class="svg-click" tabindex="0" role="button" aria-label="查看飞轮步骤 ${n.num}：${n.title}" data-action="qe-select" data-kind="flywheel" data-key="${n.k}">
              <rect class="box" x="${n.x}" y="36" width="172" height="78" rx="9" fill="${st.fill}" stroke="${st.stroke}" stroke-width="${st.sw}"/>
              <rect x="${n.x + 12}" y="46" width="${n.human ? 86 : 36}" height="18" rx="9" fill="${st.pillBg}"/>
              <text x="${n.x + 12 + (n.human ? 43 : 18)}" y="58.5" text-anchor="middle" class="mono" font-size="9.8" font-weight="700" fill="${st.pillTxt}">${n.human ? `${n.num} · 人工把关` : n.num}</text>
              <text x="${cx}" y="84" text-anchor="middle" font-size="13.5" font-weight="700" fill="${st.text}">${n.title}</text>
              <text x="${cx}" y="102" text-anchor="middle" font-size="10.5" fill="${st.sub}">${n.sub}</text>
            </g>
          `;
        }).join("")}

        <!-- Bottom 4 Nodes -->
        ${botNodes.map((n) => {
          const st = fbox(n.k, n.human);
          const cx = n.x + 107;
          return `
            <g class="svg-click" tabindex="0" role="button" aria-label="查看飞轮步骤 ${n.num}：${n.title}" data-action="qe-select" data-kind="flywheel" data-key="${n.k}">
              <rect class="box" x="${n.x}" y="182" width="214" height="78" rx="9" fill="${st.fill}" stroke="${st.stroke}" stroke-width="${st.sw}"/>
              <rect x="${n.x + 12}" y="192" width="${n.human ? 86 : 36}" height="18" rx="9" fill="${st.pillBg}"/>
              <text x="${n.x + 12 + (n.human ? 43 : 18)}" y="204.5" text-anchor="middle" class="mono" font-size="9.8" font-weight="700" fill="${st.pillTxt}">${n.human ? `${n.num} · 人工把关` : n.num}</text>
              <text x="${cx}" y="230" text-anchor="middle" font-size="13.5" font-weight="700" fill="${st.text}">${n.title}</text>
              <text x="${cx}" y="248" text-anchor="middle" font-size="10.5" fill="${st.sub}">${n.sub}</text>
            </g>
          `;
        }).join("")}

        <!-- Bottom Human-in-the-loop Guard Banner -->
        <rect x="28" y="286" width="964" height="56" rx="9" fill="#FDF5E9" stroke="#B45309" stroke-width="1.2" stroke-dasharray="5 3.5"/>
        <text x="510" y="310" text-anchor="middle" font-size="12.5" font-weight="700" fill="#9A3412">人工把关的质量改进飞轮 · 橙色三节点均为显式人工门禁</text>
        <text x="510" y="330" text-anchor="middle" font-size="11" fill="#9A3412">AI 仅提供结构化诊断与语义评价参考，绝不自动调参、绝不自动修改检索策略、知识库或专业方法论</text>
      </svg>
    `;
  }

  function renderQualityMobileBoundary() {
    return `
      <button type="button" class="m-flow-card lit" data-action="qe-select" data-kind="system" data-key="hl_runtime"><strong>HerbLens · 正式会话 Agent &amp; 共享 RAG</strong><div style="font-size:12px;color:var(--ink-secondary);">正式会话分配 trace_id · 无痕临时模式 0 采集</div></button>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card" data-action="qe-select" data-kind="system" data-key="hl_trace"><strong>通道 A · JSONL</strong><div style="font-size:11.5px;color:var(--ink-secondary);">离线只读 · 30 天清理</div></button>
        <button type="button" class="m-flow-card" data-action="qe-select" data-kind="system" data-key="hl_api"><strong>通道 B · 回环 HTTP</strong><div style="font-size:11.5px;color:var(--ink-secondary);">4 重门禁 · 不写 trace</div></button>
      </div>
      <div class="m-arrow">── 双系统零耦合隔离（零互导 · 零共享库 · 零改库）──</div>
      <button type="button" class="m-flow-card lit" data-action="qe-select" data-kind="system" data-key="qe_ui"><strong>Quality · 独立 Vue 3 质量工作台（:5174）</strong><div style="font-size:12px;color:var(--ink-secondary);">检索记录 · 问题审核 · 评测集 · 评测实验</div></button>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card" data-action="qe-select" data-kind="system" data-key="qe_trace"><strong>离线观测与信号</strong><div style="font-size:11.5px;color:var(--ink-secondary);">11 类信号 · 指纹还原</div></button>
        <button type="button" class="m-flow-card" data-action="qe-select" data-kind="system" data-key="qe_store"><strong>分级 JSON 存储</strong><div style="font-size:11.5px;color:var(--ink-secondary);">local/ 忽略 · datasets/ 入库</div></button>
      </div>
      <button type="button" class="m-flow-card exit" data-action="qe-select" data-kind="system" data-key="boundary_rules"><strong>隐私与隔离硬红线</strong><div style="font-size:12px;margin-top:2px;">临时会话 0 采集 · real 发远端诊断须预览授权 · 真实健康信息不入 Git</div></button>
    `;
  }

  function renderQualityMobileFlywheel() {
    const steps = [
      { k: "f1", label: "01 · 检索记录（JSONL + 11 类可疑信号）", cls: "" },
      { k: "f2", label: "02 · 问题诊断（AI 结构化提案 / 手动记录）", cls: "" },
      { k: "f3", label: "03 · 人工审核（◆ 驳回或采纳为 Badcase）", cls: "warn" },
      { k: "f4", label: "04 · Badcase（本地沉淀 · 待解决）", cls: "" },
      { k: "f5", label: "05 · 合成评测案例草稿（脱敏改写）", cls: "" },
      { k: "f6", label: "06 · 人工审核入库（◆ 确认合成 → Git datasets/）", cls: "warn" },
      { k: "f7", label: "07 · 评测执行（调真实检索 · 初筛 / AI 语义）", cls: "lit" },
      { k: "f8", label: "08 · 基线与版本对比（结论分布与改善/退化）", cls: "lit" },
      { k: "f9", label: "09 · 人工决策优化 RAG（◆ 绝不自动调参/改库 ↺）", cls: "warn" }
    ];
    return steps.map((s, idx) => `
      <button type="button" class="m-flow-card ${s.cls}" data-action="qe-select" data-kind="flywheel" data-key="${s.k}"><strong>${esc(s.label)}</strong></button>
      ${idx < steps.length - 1 ? `<div class="m-arrow">↓</div>` : ""}
    `).join("");
  }

  function renderQualityBaselineAndRoadmap() {
    const b = DATA.qualityArch.baseline;
    const rm = DATA.qualityArch.roadmap;
    const passPct = Math.round((b.passed / b.totalCases) * 100);
    const partialPct = 100 - passPct;
    const delivPct = Math.round((b.pointsDelivered / b.requiredPointsTotal) * 100);
    const bodyPct = 100 - delivPct;

    return `
      <div class="qe-grid">
        <div class="rq-block qe-card">
          <div class="qe-card-top">
            <span class="mono it-fig-tag">BASELINE</span>
            <strong>当前初始基线（${esc(b.datasetId)} · ${b.totalCases} 个初始合成案例）</strong>
          </div>

          <div class="qe-caveat">
            <strong class="mono" style="font-size:11px;">重要口径 · 初始基线（字面初筛）</strong>
            <div>${esc(b.disclaimer)}</div>
          </div>

          <div class="qe-bar-block">
            <div class="qe-bar-head">
              <span>单案例结论分布（共 ${b.totalCases} 例）</span>
              <span class="mono">通过 ${b.passed} · 部分通过 ${b.partial} · 失败 ${b.failed} · 异常 ${b.infraErrors}</span>
            </div>
            <div class="qe-stack-track" role="img" aria-label="20 个案例中通过 15、部分通过 5、失败 0">
              <div class="qe-stack-seg pass" style="width:${passPct}%;">通过 ${b.passed}</div>
              <div class="qe-stack-seg partial" style="width:${partialPct}%;">部分 ${b.partial}</div>
            </div>
          </div>

          <div class="qe-bar-block">
            <div class="qe-bar-head">
              <span>必需证据点覆盖（共 ${b.requiredPointsTotal} 点）</span>
              <span class="mono">已交给模型 ${b.pointsDelivered} · 仅在正文 ${b.pointsBodyOnly} · 缺失 ${b.pointsMissing}</span>
            </div>
            <div class="qe-stack-track" role="img" aria-label="36 个必需证据点中 29 个已交给模型、7 个仅在正文、0 个缺失">
              <div class="qe-stack-seg pass" style="width:${delivPct}%;">摘录已覆盖 ${b.pointsDelivered}</div>
              <div class="qe-stack-seg partial" style="width:${bodyPct}%;">仅正文 ${b.pointsBodyOnly}</div>
            </div>
          </div>

          <p class="qe-finding-note">${esc(b.findingNote)}</p>

          <div class="it-dep-pills">
            <span class="it-dep-pill mono">已合入 ${esc(b.branch)} (${esc(b.commit)})</span>
            <span class="it-dep-pill mono">知识库指纹 ${esc(b.kbFingerprint)}</span>
            <span class="it-dep-pill mono">测试：${esc(b.tests)}</span>
          </div>
        </div>

        <div class="rq-block qe-card">
          <div class="qe-card-top">
            <span class="mono it-fig-tag">EVOLUTION</span>
            <strong>已实现范围与后续演进（不画空壳）</strong>
          </div>

          <div class="qe-stage-group">
            <div class="qe-stage-title done"><span class="it-live-dot" aria-hidden="true"></span>已实现（Quality v0.1 · 已合入 master）</div>
            <ul class="qe-roadmap-list">
              ${rm.done.map((x) => `<li>${esc(x)}</li>`).join("")}
            </ul>
          </div>

          <div class="qe-stage-group">
            <div class="qe-stage-title next">后续演进方向（规划中 · 当前未实现）</div>
            <ul class="qe-roadmap-list planned">
              ${rm.next.map((x) => `<li>${esc(x)}</li>`).join("")}
            </ul>
          </div>

          <div class="qe-stage-group">
            <div class="qe-stage-title cut">明确不做（v0.1 剪枝边界）</div>
            <div class="it-dep-pills">
              ${rm.notNow.map((x) => `<span class="it-dep-pill">${esc(x)}</span>`).join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderQualityArchSection() {
    const qa = DATA.qualityArch;
    if (!qa) return "";
    const showSys = state.qeTab === "all" || state.qeTab === "boundary";
    const showFw = state.qeTab === "all" || state.qeTab === "flywheel";
    const showBase = state.qeTab === "all" || state.qeTab === "baseline";
    const sysFocus = state.qeFocus && state.qeFocus.kind === "system" ? renderQualityFocusStrip("system", state.qeFocus.key) : "";
    const fwFocus = state.qeFocus && state.qeFocus.kind === "flywheel" ? renderQualityFocusStrip("flywheel", state.qeFocus.key) : "";

    return `
      <section id="quality-engineering-arch" class="it-section" aria-label="HerbLens Quality 检索质量工程架构">
        <div class="it-skill-bar">
          <div class="it-skill-meta">
            <span class="mono" style="font-size:11px;color:var(--ink-muted);">独立本地系统（已合入 master）：</span>
            <span class="it-active-skill">
              <span class="it-live-dot" aria-hidden="true"></span>
              <strong>Quality v0.1 · 双系统边界 · 人工数据飞轮 · 初始基线</strong>
            </span>
          </div>
          <div class="it-skill-controls">
            <div class="seg-bar" role="group" aria-label="质量工程视图切换">
              <button type="button" class="seg-btn ${state.qeTab === "all" ? "active" : ""}" data-action="qe-tab" data-key="all">全景总览</button>
              <button type="button" class="seg-btn ${state.qeTab === "boundary" ? "active" : ""}" data-action="qe-tab" data-key="boundary">图一 · 双系统边界</button>
              <button type="button" class="seg-btn ${state.qeTab === "flywheel" ? "active" : ""}" data-action="qe-tab" data-key="flywheel">图二 · 人工飞轮</button>
              <button type="button" class="seg-btn ${state.qeTab === "baseline" ? "active" : ""}" data-action="qe-tab" data-key="baseline">初始基线与演进</button>
            </div>
            <button type="button" class="arch-source-link mono" data-action="open-source" data-key="quality-engineering">📖 基线原文 §8.5 ›</button>
          </div>
        </div>

        ${showSys ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 01</span>
                <strong>双系统架构与受控数据交换边界（HerbLens ↔ Quality）</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意节点或底部红线查看职责、隐私规则与源码位置</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderQualityBoundarySvg()}</div>
            <div class="mobile-flow-stack">${renderQualityMobileBoundary()}</div>
            ${sysFocus}
            <div class="legend-bar mono">
              <span>通道 A 虚线=离线只读 JSONL &nbsp;&nbsp; 通道 B 实线=受限回环 HTTP（4 重门禁） &nbsp;&nbsp; ╍ 红虚线=会话与隐私红线</span>
              <span>quality_api.py · retrieval_trace.py · quality/backend/qe/</span>
            </div>
          </div>
        ` : ""}

        ${showFw ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 02</span>
                <strong>人工把关的检索质量数据飞轮（9 步闭环）</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意步骤查看输入输出、门禁规则与对应源码</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderQualityFlywheelSvg()}</div>
            <div class="mobile-flow-stack">${renderQualityMobileFlywheel()}</div>
            ${fwFocus}
            <div class="legend-bar mono">
              <span>橙色卡片=三道人工把关门禁（03 审核 / 06 入库 / 09 决策优化） &nbsp;&nbsp; ↺ 虚线=人工优化并重启后回归对比</span>
              <span>traces.py → findings.py → curation.py → evaluation.py</span>
            </div>
          </div>
        ` : ""}

        ${showBase ? renderQualityBaselineAndRoadmap() : ""}
      </section>
    `;
  }
  function renderInquireTreeFocusStrip(kind, key) {
    const it = DATA.inquireTree;
    if (!it || !key) return "";
    const item = kind === "file" ? it.files[key] : it.flowNodes[key];
    if (!item) return "";
    const isSafety = key === "safety" || key === "safety_rail";
    const isWarn = key === "gate";
    return `
      <div class="it-detail-strip ${isSafety ? "safety" : (isWarn ? "warn" : "")}">
        <div class="it-detail-main">
          <div class="it-detail-head">
            <span class="it-layer-pill mono">${esc(item.layer)}</span>
            <strong>${esc(item.title)}</strong>
            ${item.path ? `<span class="mono" style="font-size:11px;color:var(--ink-muted);">${esc(item.path)}</span>` : ""}
          </div>
          <p class="it-detail-text">${esc(item.summary)}</p>
          <div class="it-dep-pills">
            ${(item.deps || []).map((d) => `<span class="it-dep-pill mono">${esc(d)}</span>`).join("")}
          </div>
        </div>
        <button type="button" class="focus-ghost-btn mono" data-action="it-clear" aria-label="关闭源码节点说明">✕</button>
      </div>
    `;
  }

  function renderInquireTreeDepSvg() {
    const sel = (k) => state.itFocus && state.itFocus.kind === "file" && state.itFocus.key === k;
    const box = (k, baseFill = "#FFFFFF", baseStroke = "#C2CCBA", textCol = "#141C18", subCol = "#67766E") => {
      if (sel(k)) return { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", badgeBg: "rgba(255,255,255,0.18)", badgeTxt: "#FFFFFF", sw: 2.1 };
      return { fill: baseFill, stroke: baseStroke, text: textCol, sub: subCol, badgeBg: "#E6F1EB", badgeTxt: "#1C4B39", sw: 1.25 };
    };
    const sSkill = box("skill", "#F1F7F4", "#2A6A51");
    const sInter = box("interaction");
    const sInq = box("inquiry");
    const sDiag = box("diagnosis");
    const sRep = box("report");
    const sTcm = box("tcm", "#FBFBF7", "#B8C4B2");
    const sSrc = box("sources", "#FBFBF7", "#B8C4B2");
    const sSafeSel = sel("safety");

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 524" role="img" aria-label="图一：Inquire Tree 八文件依赖关系图">
        <defs>
          <marker id="it-arr-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
          <marker id="it-arr-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#5B6E64"/></marker>
          <marker id="it-arr-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#B45309"/></marker>
          <marker id="it-arr-safe" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
        </defs>

        <!-- Layer Tags (positioned in clear whitespace, zero edge crossings) -->
        <text x="30" y="34" class="mono" font-size="10.5" font-weight="600" fill="#718078">LAYER 01 · 总入口</text>
        <text x="30" y="95" class="mono" font-size="10.5" font-weight="600" fill="#718078">LAYER 02 · 四阶段执行文件</text>
        <text x="346" y="308" class="mono" font-size="10.5" font-weight="600" fill="#718078">LAYER 03 · 共享专业依据</text>
        <text x="30" y="431" class="mono" font-size="10.5" font-weight="600" fill="#9F2D20">LAYER 04 · 全局约束</text>

        <!-- SKILL.md -> 4-Stage Routing Bus -->
        <path class="svg-edge" d="M 510 80 L 510 100" fill="none" stroke="#2A6A51" stroke-width="1.5"/>
        <path class="svg-edge" d="M 136 100 L 883 100" fill="none" stroke="#2A6A51" stroke-width="1.5"/>
        <path class="svg-edge" d="M 136 100 L 136 126" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <path class="svg-edge" d="M 385 100 L 385 126" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <path class="svg-edge" d="M 634 100 L 634 126" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <path class="svg-edge" d="M 883 100 L 883 126" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <text x="522" y="95" font-size="10.5" fill="#4A5951">按阶段依次路由</text>

        <!-- Forward Pipeline Arrows between 4 Stages -->
        <line class="svg-edge" x1="242" y1="173" x2="277" y2="173" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#it-arr-pine)"/>
        <path class="flow-alive" d="M 242 173 L 277 173" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>
        <line class="svg-edge" x1="491" y1="173" x2="526" y2="173" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#it-arr-pine)"/>
        <path class="flow-alive" d="M 491 173 L 526 173" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>
        <line class="svg-edge" x1="740" y1="173" x2="775" y2="173" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#it-arr-pine)"/>
        <path class="flow-alive" d="M 740 173 L 775 173" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>

        <!-- Return Loop: diagnosis-method -> inquiry-method -->
        <path class="svg-edge" d="M 544 218 L 544 246 L 468 246 L 468 220" fill="none" stroke="#B45309" stroke-width="1.5" stroke-dasharray="4 3" marker-end="url(#it-arr-warn)"/>
        <path class="flow-alive" d="M 544 218 L 544 246 L 468 246 L 468 220" fill="none" stroke="#B45309" stroke-width="1.6" stroke-linecap="round" opacity="0.55"/>
        <rect x="454" y="236" width="104" height="20" rx="10" fill="#FDF5E9" stroke="#B45309" stroke-width="1"/>
        <text x="506" y="250" text-anchor="middle" font-size="10" font-weight="600" fill="#B45309">↺ 缺口返回补问</text>

        <!-- interaction.md -> safety-and-limits.md (clear of LAYER 04 label at x=30..142) -->
        <path class="svg-edge" d="M 174 218 L 174 438" fill="none" stroke="#9F2D20" stroke-width="1.45" stroke-dasharray="5 3.5" marker-end="url(#it-arr-safe)"/>
        <rect x="124" y="316" width="100" height="22" rx="11" fill="#FCF2F0" stroke="#9F2D20" stroke-width="1"/>
        <text x="174" y="331" text-anchor="middle" font-size="10.5" font-weight="600" fill="#9F2D20">前置必读遵守</text>

        <!-- inquiry-method.md -> tcm-methodology.md -->
        <path class="svg-edge" d="M 332 218 L 332 314" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <text x="324" y="270" text-anchor="end" font-size="10.5" fill="#1C4B39">必读 · #coverage</text>

        <!-- diagnosis-method.md -> tcm-methodology.md -->
        <path class="svg-edge" d="M 566 218 L 566 314" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <text x="574" y="266" font-size="10.5" fill="#4A5951">参照原则</text>

        <!-- inquiry-method.md -> sources.md (clean halo bridge over x=566) -->
        <path d="M 412 218 L 412 284 L 656 284 L 656 314" fill="none" stroke="#FCFBF8" stroke-width="5.5"/>
        <path class="svg-edge" d="M 412 218 L 412 284 L 656 284 L 656 314" fill="none" stroke="#5B6E64" stroke-width="1.35" stroke-dasharray="4 3" marker-end="url(#it-arr-muted)"/>
        <rect x="438" y="274" width="96" height="20" rx="10" fill="#F7F7F2" stroke="#CFD7C8" stroke-width="1"/>
        <text x="486" y="288" text-anchor="middle" font-size="10" fill="#4A5951">按需深查资料</text>

        <!-- diagnosis-method.md -> sources.md -->
        <path class="svg-edge" d="M 702 218 L 702 314" fill="none" stroke="#2A6A51" stroke-width="1.45" marker-end="url(#it-arr-pine)"/>
        <text x="710" y="270" font-size="10.5" fill="#1C4B39">定位原始资料</text>

        <!-- report-template.md -> sources.md#report-sources -->
        <path class="svg-edge" d="M 883 218 L 883 314" fill="none" stroke="#5B6E64" stroke-width="1.35" stroke-dasharray="4 3" marker-end="url(#it-arr-muted)"/>
        <text x="891" y="270" font-size="10.5" fill="#4A5951">#report-sources</text>

        <!-- tcm-methodology.md -> sources.md -->
        <line class="svg-edge" x1="582" y1="358" x2="620" y2="358" stroke="#5B6E64" stroke-width="1.45" marker-end="url(#it-arr-muted)"/>
        <text x="601" y="349" text-anchor="middle" font-size="9.5" fill="#4A5951">索引</text>

        <!-- safety-and-limits.md -> sources.md#safety -->
        <path class="svg-edge" d="M 806 440 L 806 402" fill="none" stroke="#9F2D20" stroke-width="1.35" stroke-dasharray="4 3" marker-end="url(#it-arr-safe)"/>
        <text x="815" y="426" font-size="10.5" fill="#9F2D20">参考 #safety</text>

        <!-- LAYER 1 NODE: SKILL.md -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 SKILL.md" data-action="it-select" data-kind="file" data-key="skill">
          <rect class="box" x="330" y="18" width="360" height="62" rx="9" fill="${sSkill.fill}" stroke="${sSkill.stroke}" stroke-width="${sSkill.sw}"/>
          <text x="510" y="44" text-anchor="middle" font-size="14.5" font-weight="700" class="mono" fill="${sSkill.text}">SKILL.md</text>
          <text x="510" y="65" text-anchor="middle" font-size="11.5" fill="${sSkill.sub}">显式触发入口 · 四阶段执行路由总表</text>
        </g>

        <!-- LAYER 2 NODES: 4 Stage Execution Files -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 interaction.md" data-action="it-select" data-kind="file" data-key="interaction">
          <rect class="box" x="30" y="128" width="212" height="90" rx="9" fill="${sInter.fill}" stroke="${sInter.stroke}" stroke-width="${sInter.sw}"/>
          <rect x="42" y="138" width="84" height="18" rx="9" fill="${sInter.badgeBg}"/>
          <text x="84" y="150.5" text-anchor="middle" font-size="10" font-weight="650" fill="${sInter.badgeTxt}">阶段 1 · 开场</text>
          <text x="136" y="176" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sInter.text}">interaction.md</text>
          <text x="136" y="198" text-anchor="middle" font-size="10.5" fill="${sInter.sub}">承接主诉 · 告知流程 · 直入下阶段</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 inquiry-method.md" data-action="it-select" data-kind="file" data-key="inquiry">
          <rect class="box" x="279" y="128" width="212" height="90" rx="9" fill="${sInq.fill}" stroke="${sInq.stroke}" stroke-width="${sInq.sw}"/>
          <rect x="291" y="138" width="102" height="18" rx="9" fill="${sInq.badgeBg}"/>
          <text x="342" y="150.5" text-anchor="middle" font-size="10" font-weight="650" fill="${sInq.badgeTxt}">阶段 2 · 动态问诊</text>
          <text x="385" y="176" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sInq.text}">inquiry-method.md</text>
          <text x="385" y="198" text-anchor="middle" font-size="10.5" fill="${sInq.sub}">决策树选问 · 交互 · 十问歌查漏</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 diagnosis-method.md" data-action="it-select" data-kind="file" data-key="diagnosis">
          <rect class="box" x="528" y="128" width="212" height="90" rx="9" fill="${sDiag.fill}" stroke="${sDiag.stroke}" stroke-width="${sDiag.sw}"/>
          <rect x="540" y="138" width="102" height="18" rx="9" fill="${sDiag.badgeBg}"/>
          <text x="591" y="150.5" text-anchor="middle" font-size="10" font-weight="650" fill="${sDiag.badgeTxt}">阶段 3 · 收束判断</text>
          <text x="634" y="176" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sDiag.text}">diagnosis-method.md</text>
          <text x="634" y="198" text-anchor="middle" font-size="10.5" fill="${sDiag.sub}">正反证据 · 查资料 · 辨证倾向</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 report-template.md" data-action="it-select" data-kind="file" data-key="report">
          <rect class="box" x="777" y="128" width="212" height="90" rx="9" fill="${sRep.fill}" stroke="${sRep.stroke}" stroke-width="${sRep.sw}"/>
          <rect x="789" y="138" width="102" height="18" rx="9" fill="${sRep.badgeBg}"/>
          <text x="840" y="150.5" text-anchor="middle" font-size="10" font-weight="650" fill="${sRep.badgeTxt}">阶段 4 · 生成报告</text>
          <text x="883" y="176" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sRep.text}">report-template.md</text>
          <text x="883" y="198" text-anchor="middle" font-size="10.5" fill="${sRep.sub}">7 模块规范模板 · 不重新推断</text>
        </g>

        <!-- LAYER 3 NODES: Shared Domain References -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 tcm-methodology.md" data-action="it-select" data-kind="file" data-key="tcm">
          <rect class="box" x="242" y="316" width="340" height="84" rx="9" fill="${sTcm.fill}" stroke="${sTcm.stroke}" stroke-width="${sTcm.sw}"/>
          <text x="412" y="346" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sTcm.text}">tcm-methodology.md</text>
          <text x="412" y="366" text-anchor="middle" font-size="11" fill="${sTcm.sub}">边问边辨 · 四诊采集边界 · #coverage 十问歌</text>
          <text x="412" y="384" text-anchor="middle" font-size="10.5" fill="${sTcm.sub}">鉴别性提问 · 证据与反证（共享专业方法）</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看 sources.md" data-action="it-select" data-kind="file" data-key="sources">
          <rect class="box" x="622" y="316" width="367" height="84" rx="9" fill="${sSrc.fill}" stroke="${sSrc.stroke}" stroke-width="${sSrc.sw}"/>
          <text x="805" y="346" text-anchor="middle" font-size="13.5" font-weight="700" class="mono" fill="${sSrc.text}">sources.md</text>
          <text x="805" y="366" text-anchor="middle" font-size="11" fill="${sSrc.sub}">#teaching · #ten · #cases · #report-sources · #safety</text>
          <text x="805" y="384" text-anchor="middle" font-size="10.5" fill="${sSrc.sub}">专业资料与规范索引（非原始资料本体）</text>
        </g>

        <!-- LAYER 4 NODE: Global Safety Constraint -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看 safety-and-limits.md" data-action="it-select" data-kind="file" data-key="safety">
          <rect class="box" x="30" y="440" width="959" height="68" rx="9" fill="${sSafeSel ? "#9F2D20" : "#FCF2F0"}" stroke="#9F2D20" stroke-width="${sSafeSel ? 2.1 : 1.35}" stroke-dasharray="${sSafeSel ? "" : "6 4"}"/>
          <text x="52" y="468" font-size="13.5" font-weight="700" class="mono" fill="${sSafeSel ? "#FFFFFF" : "#9F2D20"}">safety-and-limits.md</text>
          <text x="234" y="468" font-size="12.5" font-weight="650" fill="${sSafeSel ? "#FFFFFF" : "#9F2D20"}">· 安全与能力边界（贯穿四阶段全过程，优先于常规问诊流程）</text>
          <text x="52" y="491" font-size="11" fill="${sSafeSel ? "rgba(255,255,255,0.88)" : "#7F2319"}">急危重立即中断且不生成常规报告 · 不确诊不开方 · 既往病历/处方不作临床解读 · 舌照不自动判读 · 最小隐私授权</text>
          <rect x="880" y="458" width="92" height="24" rx="12" fill="${sSafeSel ? "rgba(255,255,255,0.18)" : "#F8DFDA"}"/>
          <text x="926" y="474" text-anchor="middle" font-size="10.5" font-weight="650" fill="${sSafeSel ? "#FFFFFF" : "#9F2D20"}">全局优先约束</text>
        </g>
      </svg>
    `;
  }

  function renderInquireTreeFlowSvg() {
    const sel = (k) => state.itFocus && state.itFocus.kind === "flow" && state.itFocus.key === k;
    const nbox = (k, baseFill = "#FFFFFF", baseStroke = "#C2CCBA") => {
      if (sel(k)) return { fill: "#1C4B39", stroke: "#1C4B39", text: "#FFFFFF", sub: "rgba(255,255,255,0.84)", ey: "rgba(255,255,255,0.78)", sw: 2.1 };
      return { fill: baseFill, stroke: baseStroke, text: "#141C18", sub: "#67766E", ey: "#2A6A51", sw: 1.25 };
    };
    const sStart = nbox("start", "#F1F7F4", "#2A6A51");
    const sInq = nbox("inquiry");
    const sDiag = nbox("diagnosis");
    const sGate = nbox("gate", "#FBFBF7", "#B8C4B2");
    const sRep = nbox("report", "#F1F7F4", "#2A6A51");
    const sSafeSel = sel("safety_rail");

    return `
      <svg class="svg-diagram" viewBox="0 0 1020 468" role="img" aria-label="图二：Inquire Tree 完整执行流程图">
        <defs>
          <marker id="itf-pine" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#2A6A51"/></marker>
          <marker id="itf-warn" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#B45309"/></marker>
          <marker id="itf-safe" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 2L8 5L1 8Z" fill="#9F2D20"/></marker>
        </defs>

        <!-- Top Loop over Stage 2: Multi-turn Adaptive Inquiry -->
        <path class="svg-edge" d="M 414 86 L 414 42 L 278 42 L 278 84" fill="none" stroke="#2A6A51" stroke-width="1.45" stroke-dasharray="4 3" marker-end="url(#itf-pine)"/>
        <path class="flow-alive" d="M 414 86 L 414 42 L 278 42 L 278 84" fill="none" stroke="#2A6A51" stroke-width="1.6" stroke-linecap="round" opacity="0.5"/>
        <rect x="230" y="30" width="232" height="24" rx="12" fill="#E9F2ED" stroke="#2A6A51" stroke-width="1"/>
        <text x="346" y="46" text-anchor="middle" font-size="10.5" font-weight="600" fill="#1C4B39">↺ 仍有重要且可取得缺口 · 一次一问追问</text>

        <!-- Top Reference Support Chip over Stage 3 -->
        <rect x="526" y="25" width="242" height="34" rx="8" fill="#FBFBF7" stroke="#2A6A51" stroke-width="1.15" stroke-dasharray="4 3"/>
        <text x="647" y="46" text-anchor="middle" font-size="11" font-weight="600" fill="#1C4B39">查阅专业资料：tcm-methodology + sources</text>
        <path class="svg-edge" d="M 647 59 L 647 84" fill="none" stroke="#2A6A51" stroke-width="1.35" stroke-dasharray="3 3" marker-end="url(#itf-pine)"/>

        <!-- Main Spine Edges -->
        <line class="svg-edge" x1="192" y1="135" x2="228" y2="135" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#itf-pine)"/>
        <path class="flow-alive" d="M 192 135 L 228 135" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>

        <line class="svg-edge" x1="462" y1="135" x2="524" y2="135" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#itf-pine)"/>
        <path class="flow-alive" d="M 462 135 L 524 135" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>
        <text x="493" y="124" text-anchor="middle" font-size="10" fill="#4A5951">收束 / 停问</text>

        <!-- Stage 3 -> Sufficiency Decision Diamond -->
        <line class="svg-edge" x1="647" y1="184" x2="647" y2="218" stroke="#1C4B39" stroke-width="1.6" marker-end="url(#itf-pine)"/>
        <path class="flow-alive" d="M 647 184 L 647 218" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>

        <!-- Return Loop: Insufficient -> Back to Dynamic Inquiry -->
        <path class="svg-edge" d="M 555 270 L 346 270 L 346 186" fill="none" stroke="#B45309" stroke-width="1.65" stroke-dasharray="5 3.5" marker-end="url(#itf-warn)"/>
        <path class="flow-alive" d="M 555 270 L 346 270 L 346 186" fill="none" stroke="#B45309" stroke-width="1.8" stroke-linecap="round" opacity="0.6"/>
        <rect x="360" y="258" width="180" height="24" rx="12" fill="#FDF5E9" stroke="#B45309" stroke-width="1"/>
        <text x="450" y="274" text-anchor="middle" font-size="10.5" font-weight="600" fill="#B45309">↺ 缺口可补问 · 返回补问重算</text>

        <!-- Proceed Path: Sufficient / Limited Convergence -> Generate Report -->
        <path class="svg-edge" d="M 739 270 L 907 270 L 907 178" fill="none" stroke="#1C4B39" stroke-width="1.65" marker-end="url(#itf-pine)"/>
        <path class="flow-alive" d="M 739 270 L 907 270 L 907 178" fill="none" stroke="#1C4B39" stroke-width="1.7" stroke-linecap="round" opacity="0.55"/>
        <text x="823" y="260" text-anchor="middle" font-size="10.5" font-weight="600" fill="#1C4B39">正常/有限收束 · 交付 7 项</text>

        <!-- Left Convergence Modes Note -->
        <rect x="20" y="238" width="296" height="64" rx="8" fill="#F7F7F2" stroke="#CFD7C8" stroke-width="1" stroke-dasharray="4 3"/>
        <text x="36" y="261" font-size="11.5" font-weight="650" fill="#1E2B24">收束策略（不设硬轮次或置信度阈值）</text>
        <text x="36" y="281" font-size="10.5" fill="#4A5951">正常收束 / 有限收束（保留缺口）/ 用户主动停问</text>
        <text x="36" y="295" font-size="10" fill="#718078">三档倾向：相对明确 · 依据有限 · 暂不能形成可靠倾向</text>

        <!-- Global Safety Upward Guard Ticks -->
        <line x1="106" y1="372" x2="106" y2="348" stroke="#9F2D20" stroke-width="1.3" stroke-dasharray="3 3" marker-end="url(#itf-safe)"/>
        <line x1="346" y1="372" x2="346" y2="348" stroke="#9F2D20" stroke-width="1.3" stroke-dasharray="3 3" marker-end="url(#itf-safe)"/>
        <line x1="647" y1="372" x2="647" y2="348" stroke="#9F2D20" stroke-width="1.3" stroke-dasharray="3 3" marker-end="url(#itf-safe)"/>
        <text x="226" y="362" text-anchor="middle" font-size="10" font-weight="600" fill="#9F2D20">↑ 每轮监控新增风险线索 · 贯穿全过程</text>

        <!-- Safety Rail -> Emergency Interrupt Arrow -->
        <line class="svg-edge" x1="734" y1="408" x2="774" y2="408" stroke="#9F2D20" stroke-width="1.65" stroke-dasharray="5 3" marker-end="url(#itf-safe)"/>
        <text x="754" y="399" text-anchor="middle" font-size="10" font-weight="650" fill="#9F2D20">命中</text>

        <!-- STAGE 1: Start -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看阶段 1：开始问诊" data-action="it-select" data-kind="flow" data-key="start">
          <rect class="box" x="20" y="94" width="172" height="82" rx="9" fill="${sStart.fill}" stroke="${sStart.stroke}" stroke-width="${sStart.sw}"/>
          <text x="106" y="113" text-anchor="middle" class="mono" font-size="10" font-weight="650" fill="${sStart.ey}">STAGE 01</text>
          <text x="106" y="135" text-anchor="middle" font-size="14" font-weight="700" fill="${sStart.text}">开始问诊</text>
          <text x="106" y="153" text-anchor="middle" font-size="10.5" fill="${sStart.sub}">显式触发 · 先读安全边界</text>
          <text x="106" y="168" text-anchor="middle" font-size="10.5" fill="${sStart.sub}">引导后直入动态问诊</text>
        </g>

        <!-- STAGE 2: Dynamic Inquiry -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看阶段 2：动态问诊" data-action="it-select" data-kind="flow" data-key="inquiry">
          <rect class="box" x="230" y="86" width="232" height="98" rx="9" fill="${sInq.fill}" stroke="${sInq.stroke}" stroke-width="${sInq.sw}"/>
          <text x="346" y="106" text-anchor="middle" class="mono" font-size="10" font-weight="650" fill="${sInq.ey}">STAGE 02 · inquiry-method</text>
          <text x="346" y="128" text-anchor="middle" font-size="14" font-weight="700" fill="${sInq.text}">动态问诊（采集与选问）</text>
          <text x="346" y="149" text-anchor="middle" font-size="10.5" fill="${sInq.sub}">必读 tcm-methodology · 决策树选问</text>
          <text x="346" y="167" text-anchor="middle" font-size="10.5" fill="${sInq.sub}">快选/自述 · 核实矛盾 · 十问歌查漏</text>
        </g>

        <!-- STAGE 3: Convergence & Analysis -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看阶段 3：收束判断" data-action="it-select" data-kind="flow" data-key="diagnosis">
          <rect class="box" x="526" y="86" width="242" height="98" rx="9" fill="${sDiag.fill}" stroke="${sDiag.stroke}" stroke-width="${sDiag.sw}"/>
          <text x="647" y="106" text-anchor="middle" class="mono" font-size="10" font-weight="650" fill="${sDiag.ey}">STAGE 03 · diagnosis-method</text>
          <text x="647" y="128" text-anchor="middle" font-size="14" font-weight="700" fill="${sDiag.text}">收束判断（分析与倾向）</text>
          <text x="647" y="149" text-anchor="middle" font-size="10.5" fill="${sDiag.sub}">整合全量信息 · 分析支持与反向证据</text>
          <text x="647" y="167" text-anchor="middle" font-size="10.5" fill="${sDiag.sub}">查阅专业资料 · 形成辨证倾向（非确诊）</text>
        </g>

        <!-- DECISION DIAMOND: Sufficient for Tendency? -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看判断：信息是否足以形成辨证倾向？" data-action="it-select" data-kind="flow" data-key="gate">
          <polygon class="box" points="647,220 739,270 647,320 555,270" fill="${sGate.fill}" stroke="${sGate.stroke}" stroke-width="${sGate.sw}"/>
          <text x="647" y="266" text-anchor="middle" font-size="12" font-weight="700" fill="${sGate.text}">信息是否足以</text>
          <text x="647" y="283" text-anchor="middle" font-size="12" font-weight="700" fill="${sGate.text}">形成辨证倾向？</text>
        </g>

        <!-- STAGE 4: Generate Report -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看阶段 4：生成问诊报告" data-action="it-select" data-kind="flow" data-key="report">
          <rect class="box" x="814" y="94" width="186" height="82" rx="9" fill="${sRep.fill}" stroke="${sRep.stroke}" stroke-width="${sRep.sw}"/>
          <text x="907" y="113" text-anchor="middle" class="mono" font-size="10" font-weight="650" fill="${sRep.ey}">STAGE 04</text>
          <text x="907" y="135" text-anchor="middle" font-size="14" font-weight="700" fill="${sRep.text}">生成问诊报告</text>
          <text x="907" y="153" text-anchor="middle" font-size="10.5" fill="${sRep.sub}">7 模块模板 · 保留来源/缺口</text>
          <text x="907" y="168" text-anchor="middle" font-size="10.5" fill="${sRep.sub}">沿用阶段 3 倾向 · 不重推断</text>
        </g>

        <!-- BOTTOM GLOBAL SAFETY RAIL & EMERGENCY EXIT -->
        <g class="svg-click" tabindex="0" role="button" aria-label="查看全局安全约束与紧急中断" data-action="it-select" data-kind="flow" data-key="safety_rail">
          <rect class="box" x="20" y="372" width="714" height="72" rx="9" fill="${sSafeSel ? "#9F2D20" : "#FCF2F0"}" stroke="#9F2D20" stroke-width="${sSafeSel ? 2.1 : 1.35}" stroke-dasharray="${sSafeSel ? "" : "6 4"}"/>
          <text x="42" y="401" font-size="13" font-weight="700" fill="${sSafeSel ? "#FFFFFF" : "#9F2D20"}">safety-and-limits.md · 安全与能力边界（贯穿全过程，优先于常规流程）</text>
          <text x="42" y="424" font-size="11" fill="${sSafeSel ? "rgba(255,255,255,0.88)" : "#7F2319"}">每轮关注新增风险 · 不确诊不开方 · 既往病历/处方不临床解读 · 舌照不自动判读 · 最小隐私授权</text>
        </g>

        <g class="svg-click" tabindex="0" role="button" aria-label="查看紧急中断出口" data-action="it-select" data-kind="flow" data-key="safety_rail">
          <rect class="box" x="776" y="372" width="224" height="72" rx="9" fill="${sSafeSel ? "#9F2D20" : "#FCF2F0"}" stroke="#9F2D20" stroke-width="${sSafeSel ? 2.1 : 1.5}" stroke-dasharray="${sSafeSel ? "" : "5 3"}"/>
          <text x="888" y="397" text-anchor="middle" font-size="13" font-weight="700" fill="${sSafeSel ? "#FFFFFF" : "#9F2D20"}">立即中断常规流程</text>
          <text x="888" y="416" text-anchor="middle" font-size="10.5" fill="${sSafeSel ? "rgba(255,255,255,0.88)" : "#7F2319"}">疑似急危重 / 恶化 → 急诊急救</text>
          <text x="888" y="433" text-anchor="middle" font-size="10" fill="${sSafeSel ? "rgba(255,255,255,0.84)" : "#9F2D20"}">停止追问 · 不生成常规报告</text>
        </g>
      </svg>
    `;
  }

  function renderInquireTreeMobileDep() {
    return `
      <button type="button" class="m-flow-card lit" data-action="it-select" data-kind="file" data-key="skill">
        <div class="mono" style="font-size:10px;color:var(--accent-pine);">LAYER 01 · 总入口</div>
        <strong>SKILL.md</strong>
        <div style="font-size:12px;color:var(--ink-secondary);margin-top:2px;">显式触发边界与四阶段路由总表</div>
      </button>
      <div class="m-arrow">↓ 依次路由至四阶段执行文件</div>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card" data-action="it-select" data-kind="file" data-key="interaction"><strong>1. interaction.md</strong><div style="font-size:11.5px;color:var(--ink-secondary);">前置读安全边界 · 开场直入</div></button>
        <button type="button" class="m-flow-card" data-action="it-select" data-kind="file" data-key="inquiry"><strong>2. inquiry-method.md</strong><div style="font-size:11.5px;color:var(--ink-secondary);">决策树选问 · 必读方法与查漏</div></button>
      </div>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card warn" data-action="it-select" data-kind="file" data-key="diagnosis"><strong>3. diagnosis-method.md</strong><div style="font-size:11.5px;">综合分析与倾向 · ↺ 缺口返回阶段 2</div></button>
        <button type="button" class="m-flow-card" data-action="it-select" data-kind="file" data-key="report"><strong>4. report-template.md</strong><div style="font-size:11.5px;color:var(--ink-secondary);">7 模块模板 · 引用 #report-sources</div></button>
      </div>
      <div class="m-arrow">↓ 共享专业依据与锚点索引</div>
      <div class="m-branch-pair">
        <button type="button" class="m-flow-card gate" data-action="it-select" data-kind="file" data-key="tcm"><strong>tcm-methodology.md</strong><div style="font-size:11.5px;color:var(--ink-secondary);">边问边辨 · 四诊边界 · 十问歌</div></button>
        <button type="button" class="m-flow-card gate" data-action="it-select" data-kind="file" data-key="sources"><strong>sources.md</strong><div style="font-size:11.5px;color:var(--ink-secondary);">教材/十问/医案/国标/安全索引</div></button>
      </div>
      <button type="button" class="m-flow-card exit" data-action="it-select" data-kind="file" data-key="safety">
        <strong>safety-and-limits.md（全局约束）</strong>
        <div style="font-size:12px;margin-top:2px;">开场前置必读 · 贯穿四阶段 · 急危重立即中断且不生报告 · 参考 #safety</div>
      </button>
    `;
  }

  function renderInquireTreeMobileFlow() {
    return `
      <button type="button" class="m-flow-card lit" data-action="it-select" data-kind="flow" data-key="start"><strong>01 · 开始问诊</strong><div style="font-size:12px;color:var(--ink-secondary);">显式触发 → 先读安全边界 → 开场引导后直入下阶段</div></button>
      <div class="m-arrow">↓</div>
      <button type="button" class="m-flow-card" data-action="it-select" data-kind="flow" data-key="inquiry"><strong>02 · 动态问诊（inquiry-method）</strong><div style="font-size:12px;color:var(--ink-secondary);">必读 tcm-methodology · 一次一问快选/自述 · ↺ 有缺口继续追问 · 收束前十问歌查漏</div></button>
      <div class="m-arrow">↓ 正常收束 / 有限收束 / 用户停问</div>
      <button type="button" class="m-flow-card" data-action="it-select" data-kind="flow" data-key="diagnosis"><strong>03 · 收束判断（diagnosis-method）</strong><div style="font-size:12px;color:var(--ink-secondary);">整合全量信息 · 分析正反证据 · 查阅 sources 原始资料 · 形成 3 档辨证倾向</div></button>
      <div class="m-arrow">↓</div>
      <button type="button" class="m-flow-card warn" data-action="it-select" data-kind="flow" data-key="gate"><strong>◆ 信息是否足以形成辨证倾向？</strong><div style="font-size:12px;margin-top:2px;">↺ 不足且可补问 → 返回阶段 02 补充后重新完整判断</div></button>
      <div class="m-arrow">↓ 正常 / 有限收束（交付 7 项分析依据）</div>
      <button type="button" class="m-flow-card lit" data-action="it-select" data-kind="flow" data-key="report"><strong>04 · 生成问诊报告（report-template）</strong><div style="font-size:12px;color:var(--ink-secondary);">7 模块模板 · 保留来源/矛盾/缺失 · 沿用阶段 03 倾向不重推断</div></button>
      <button type="button" class="m-flow-card exit" data-action="it-select" data-kind="flow" data-key="safety_rail"><strong>全局安全约束 · 急危重立即中断</strong><div style="font-size:12px;margin-top:2px;">贯穿全部阶段 · 疑似急危重或迅速恶化时立即引导急诊急救，停止追问且不生成常规报告</div></button>
    `;
  }

  function renderInquireTreeSection() {
    const it = DATA.inquireTree;
    if (!it) return "";
    const showDep = state.itTab === "all" || state.itTab === "deps";
    const showFlow = state.itTab === "all" || state.itTab === "flow";
    const depFocus = state.itFocus && state.itFocus.kind === "file" ? renderInquireTreeFocusStrip("file", state.itFocus.key) : "";
    const flowFocus = state.itFocus && state.itFocus.kind === "flow" ? renderInquireTreeFocusStrip("flow", state.itFocus.key) : "";

    return `
      <section id="inquire-tree-arch" class="it-section" aria-label="Inquire Tree 中医问诊系统架构">
        <div class="it-skill-bar">
          <div class="it-skill-meta">
            <span class="mono" style="font-size:11px;color:var(--ink-muted);">已落地 Skill：</span>
            <span class="it-active-skill">
              <span class="it-live-dot" aria-hidden="true"></span>
              <strong>Inquire Tree · 中医问诊</strong>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">SKILL.md + 7 份 references</span>
            </span>
          </div>
          <div class="it-skill-controls">
            <div class="seg-bar" role="group" aria-label="Inquire Tree 视图切换">
              <button type="button" class="seg-btn ${state.itTab === "all" ? "active" : ""}" data-action="it-tab" data-key="all">双图并览</button>
              <button type="button" class="seg-btn ${state.itTab === "deps" ? "active" : ""}" data-action="it-tab" data-key="deps">图一 · 文件依赖</button>
              <button type="button" class="seg-btn ${state.itTab === "flow" ? "active" : ""}" data-action="it-tab" data-key="flow">图二 · 执行流程</button>
            </div>
            <button type="button" class="arch-source-link mono" data-action="open-source" data-key="skills">📖 基线 Skill 规范 ›</button>
          </div>
        </div>

        ${showDep ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 01</span>
                <strong>文件依赖关系图 · 八文件四层职责与显式引用</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意文件节点查看真实源码职责与引用路径</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderInquireTreeDepSvg()}</div>
            <div class="mobile-flow-stack">${renderInquireTreeMobileDep()}</div>
            ${depFocus}
            <div class="legend-bar mono">
              <span>实线箭头=直接路由 / 必读依赖 &nbsp;&nbsp; 虚线=按需查阅 / 规范参考 &nbsp;&nbsp; ↺ 橙虚线=缺口返回补问 &nbsp;&nbsp; ╍ 红虚线=全局安全边界</span>
              <span>inquire-tree / SKILL.md + references/*.md</span>
            </div>
          </div>
        ` : ""}

        ${showFlow ? `
          <div class="plate it-plate">
            <div class="plate-toolbar">
              <div class="it-card-head">
                <span class="mono it-fig-tag">FIG 02</span>
                <strong>完整执行流程图 · 四阶段闭环与全局安全中断</strong>
              </div>
              <span class="mono" style="font-size:11px;color:var(--ink-muted);">点击任意阶段或判断节点查看执行规则</span>
            </div>
            <div class="svg-canvas-wrap desktop-svg-only">${renderInquireTreeFlowSvg()}</div>
            <div class="mobile-flow-stack">${renderInquireTreeMobileFlow()}</div>
            ${flowFocus}
            <div class="legend-bar mono">
              <span>↺ 松柏虚线=阶段内多轮追问 &nbsp;&nbsp; ↺ 橙虚线=收束缺口返回动态问诊重算 &nbsp;&nbsp; ╍ 红虚线=安全优先中断（不生成常规报告）</span>
              <span>开始问诊 → 动态问诊 → 收束判断 → 生成报告</span>
            </div>
          </div>
        ` : ""}
      </section>
    `;
  }

  /* =========================================================================
     REGION 4: GIT CONVERGENCE TRUNK + QOC DESIGN SPACE (70:30 EMBEDDED MADR PANEL)
     ========================================================================= */
  function renderDecisionContextPanel() {
    const cl = DATA.decisionClusters[state.decCluster];
    const critObj = state.decCrit ? cl.criteria.find((c) => c.id === state.decCrit) : null;
    const activeOpt = cl.options.find((o) => o.id === state.decOption) || cl.options[0];
    const activeId = (state.focusEntity && (state.focusEntity.startsWith("dec:") || state.focusEntity.startsWith("opt:")))
      ? state.focusEntity
      : `opt:${cl.id}/${activeOpt.id}`;
    const ent = resolveEntity(activeId);
    const detail = renderEntityDetailBlocks(ent, "dec-ctx-switch");
    const srcLabel = DATA.chapters[detail.srcKey] || detail.srcKey;
    const hasPrev = state.trail.length > 1;

    return `
      <aside class="context-panel" aria-label="决策 MADR 详录">
        <div class="ctx-head">
          <span class="layer-badge auth">${esc(detail.badge)}</span>
          <div class="ctx-nav-actions">
            ${hasPrev ? `<button type="button" class="ctx-mini-btn" data-action="ctx-back">← 返回</button>` : ""}
          </div>
        </div>
        <div class="ctx-body">
          ${critObj ? `
            <div class="pitfall-callout" style="margin-bottom:-2px;">
              <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-amber);margin-bottom:2px;">评价标准反查中</div>
              <div>当前高亮所有候选方案与「${esc(critObj.label)}」的取舍关系（支持 / 冲突 / 代价 / 待验证）。</div>
            </div>
          ` : ""}
          ${detail.bodyHtml}
        </div>
        <div class="ctx-foot">
          <button type="button" class="ctx-source-btn" data-action="open-source" data-key="${esc(detail.srcKey)}">
            <span>📖 展开权威原文（${esc(srcLabel.split(" ")[0])}）</span>
            <span class="mono" style="font-size:11px;">↗</span>
          </button>
        </div>
      </aside>
    `;
  }

  function renderDecisions() {
    const clusters = Object.values(DATA.decisionClusters);
    const cl = DATA.decisionClusters[state.decCluster];
    const critObj = state.decCrit ? cl.criteria.find((c) => c.id === state.decCrit) : null;

    return `
      <div class="bp-split">
        <div class="bp-main">
          <div class="bp-header">
            <div class="eyebrow">
              <span>DESIGN RATIONALE / 设计理据与剪枝收敛</span>
              <span class="status-chip">20 项基线决策 · 11 项设计剪枝</span>
            </div>
            <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;">
              <h1 class="bp-title">设计理据、方案取舍与剪枝收敛</h1>
              ${critObj ? `<button type="button" class="seg-btn amber active" data-action="toggle-crit" data-key="${critObj.id}">清除标准反查：${esc(critObj.label)} ✕</button>` : ""}
            </div>
            <p class="bp-sub">上层看主干收敛与截断支线，中层以 QOC 四态连线展示取舍标准（点击标准反查冲突），右侧原位呈现 MADR 收益、代价与验证方式。</p>
          </div>

          <div class="git-trunk-panel">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;gap:8px;flex-wrap:wrap;">
              <span class="mono" style="font-size:10.5px;color:var(--ink-muted);letter-spacing:0.06em;">MACRO · 核心决策群收敛主干（逻辑聚类，非时间线）</span>
              <span class="mono" style="font-size:10.5px;color:var(--ink-muted);">● 选定主干 &nbsp; ┈ × 截断剪枝 / ⏸ 暂缓</span>
            </div>
            <svg viewBox="0 0 880 144" style="width:100%;height:auto;display:block;" role="img" aria-label="HerbLens 设计决策收敛主干图">
              <line x1="28" y1="52" x2="770" y2="52" stroke="#1C4B39" stroke-width="2.4"/>
              <path class="flow-alive" d="M 28 52 L 770 52" fill="none" stroke="#2A6A51" stroke-width="2" opacity="0.5"/>
              <line x1="770" y1="52" x2="848" y2="52" stroke="#475569" stroke-width="1.8" stroke-dasharray="5 3.5"/>

              ${clusters.map((item, idx) => {
                const x = 62 + idx * 134;
                const isSel = item.id === state.decCluster;
                return `
                  <path d="M ${x} 52 C ${x + 18} 52, ${x + 22} 100, ${x + 42} 100 L ${x + 114} 100" fill="none" stroke="${isSel ? "#B45309" : "#C4CEC6"}" stroke-width="${isSel ? 1.7 : 1.1}" stroke-dasharray="4 3"/>
                  <text x="${x + 38}" y="121" font-size="10" fill="${isSel ? "#B45309" : "#718078"}">${esc(item.prunedTrunk)}</text>
                  <g class="svg-click" tabindex="0" role="button" aria-pressed="${isSel}" aria-label="决策群：${esc(item.trunkLabel)}（${esc(item.codeLabel)}）" data-action="dec-cluster" data-key="${item.id}">
                    <circle class="box" cx="${x}" cy="52" r="${isSel ? 10 : 7}" fill="${isSel ? "#1C4B39" : "#FFFFFF"}" stroke="#1C4B39" stroke-width="2.2"/>
                    ${isSel ? `<circle cx="${x}" cy="52" r="15" fill="none" stroke="#1C4B39" stroke-width="1.1" opacity="0.28"/>` : ""}
                    <text x="${x}" y="25" text-anchor="middle" font-size="12" font-weight="${isSel ? 700 : 500}" fill="${isSel ? "#141C18" : "#4A5951"}">${esc(item.trunkLabel)}</text>
                    <text x="${x}" y="76" text-anchor="middle" font-size="10" class="mono" fill="#718078">${esc(item.codeLabel)}</text>
                  </g>
                `;
              }).join("")}

              <g class="svg-click" tabindex="0" role="button" aria-label="前往研究主线验证" data-action="nav" data-view="research">
                <circle class="box" cx="836" cy="52" r="6.5" fill="#F7F7F2" stroke="#475569" stroke-width="1.8" stroke-dasharray="3 2"/>
                <text x="836" y="25" text-anchor="middle" font-size="11.5" fill="#475569" font-weight="600">RQ1/RQ2</text>
                <text x="836" y="76" text-anchor="middle" font-size="9.5" fill="#718078">实证推进 →</text>
              </g>
            </svg>
          </div>

          <div>
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
              <span class="mono" style="font-size:10.5px;color:var(--ink-muted);letter-spacing:0.06em;">MESO · 聚焦 QOC 设计空间（点击候选方案切详情，点击标准反查冲突）</span>
              <span class="mono" style="font-size:10.5px;color:var(--ink-secondary);">━━ ✓支持 &nbsp; ┈ ✕冲突 &nbsp; ╌ △高代价 &nbsp; ··· ?待验证</span>
            </div>

            <div class="qoc-panel" id="qoc-stage">
              <svg id="qoc-svg" style="position:absolute;inset:0;pointer-events:none;z-index:1;overflow:visible;" aria-hidden="true"></svg>

              <div id="qoc-q" style="position:relative;z-index:2;padding:13px 14px;border-radius:8px;background:var(--bg-subtle);border:1px solid var(--border-hairline);">
                <div class="mono" style="font-size:10px;color:var(--ink-muted);margin-bottom:5px;">QUESTION · ${esc(cl.codeLabel)}</div>
                <div style="font-weight:650;font-size:13.5px;line-height:1.45;">${esc(cl.question)}</div>
              </div>

              <div style="position:relative;z-index:2;display:flex;flex-direction:column;gap:12px;">
                <div class="mono" style="font-size:10px;color:var(--ink-muted);">OPTIONS（点击切换右侧 MADR）</div>
                ${cl.options.map((o) => `
                  <button type="button" id="qoc-o-${o.id}" class="qoc-item ${o.state} ${state.decOption === o.id && !state.decCrit ? "selected" : ""}" data-action="dec-opt" data-cluster="${cl.id}" data-opt="${o.id}">
                    <span class="mono" style="margin-right:6px;">${o.state === "chosen" ? "✓" : "×"}</span>${esc(o.label)}
                  </button>
                `).join("")}
              </div>

              <div style="position:relative;z-index:2;display:flex;flex-direction:column;gap:12px;">
                <div class="mono" style="font-size:10px;color:var(--ink-muted);">CRITERIA（点击反向高亮）</div>
                ${cl.criteria.map((c) => `
                  <button type="button" id="qoc-c-${c.id}" class="qoc-item ${state.decCrit === c.id ? "crit-active" : ""}" data-action="toggle-crit" data-key="${c.id}">
                    <span class="mono" style="font-size:10.5px;opacity:0.7;margin-right:5px;">C</span>${esc(c.label)}
                  </button>
                `).join("")}
              </div>
            </div>
          </div>

          <div class="ledger-strip" style="margin-top:0;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <span class="mono" style="font-size:10.5px;color:var(--ink-muted);">完整 20 项基线决策索引（D01–D20 稳定编号 · 当前聚焦 ${esc(state.decCode)}）</span>
              <span style="font-size:11.5px;color:var(--ink-muted);">归属决策群：${esc(cl.trunkLabel)}</span>
            </div>
            <div class="ledger-chips">
              ${DATA.allDecisions.map((d) => `
                <button type="button" class="d-chip ${d.code === state.decCode ? "active" : (d.cluster === state.decCluster ? "in-cluster" : "")}" data-action="dec-code" data-key="${d.code}" title="${esc(d.title)}">
                  <span class="mono" style="font-weight:650;margin-right:4px;">${d.code}</span>${esc(d.title.slice(0, 10))}${d.title.length > 10 ? "…" : ""}
                </button>
              `).join("")}
            </div>
          </div>
        </div>

        ${renderDecisionContextPanel()}
      </div>
    `;
  }

  function drawQocLines() {
    const wrap = document.getElementById("qoc-stage");
    const svg = document.getElementById("qoc-svg");
    if (!wrap || !svg) return;
    svg.innerHTML = "";
    if (window.innerWidth <= 1024) return;
    const cl = DATA.decisionClusters[state.decCluster];
    const wr = wrap.getBoundingClientRect();
    svg.setAttribute("width", wr.width);
    svg.setAttribute("height", wr.height);
    svg.innerHTML = "";

    const rPt = (el) => { const r = el.getBoundingClientRect(); return { x: r.right - wr.left, y: r.top - wr.top + r.height / 2 }; };
    const lPt = (el) => { const r = el.getBoundingClientRect(); return { x: r.left - wr.left, y: r.top - wr.top + r.height / 2 }; };

    const qEl = document.getElementById("qoc-q");
    if (qEl) {
      const pQ = rPt(qEl);
      cl.options.forEach((o) => {
        const oEl = document.getElementById("qoc-o-" + o.id);
        if (!oEl) return;
        const pO = lPt(oEl);
        const mx = (pQ.x + pO.x) / 2;
        const d = `M ${pQ.x} ${pQ.y} C ${mx} ${pQ.y}, ${mx} ${pO.y}, ${pO.x} ${pO.y}`;
        const isSel = o.id === state.decOption;
        svg.innerHTML += `<path d="${d}" fill="none" stroke="${isSel ? "#1C4B39" : "#98A69E"}" stroke-width="${isSel ? 1.9 : 1.1}" stroke-opacity="${isSel ? 0.9 : 0.35}" ${o.state === "pruned" ? 'stroke-dasharray="4 3"' : ""}/>`;
        if (isSel) {
          svg.innerHTML += `<path class="flow-active" d="${d}" fill="none" stroke="#1C4B39" stroke-width="2" stroke-linecap="round" opacity="0.8"/>`;
        }
      });
    }

    const styleMap = {
      support: { color: "#1C4B39", dash: "", sym: "✓" },
      conflict: { color: "#9F2D20", dash: "4 3", sym: "✕" },
      cost: { color: "#B45309", dash: "8 4", sym: "△" },
      pending: { color: "#475569", dash: "2 3", sym: "?" }
    };
    const tStops = [0.36, 0.50, 0.64];

    cl.options.forEach((o, oIdx) => {
      const oEl = document.getElementById("qoc-o-" + o.id);
      if (!oEl) return;
      const p1 = rPt(oEl);
      Object.entries(o.assess).forEach(([cid, kind], cIdx) => {
        const cEl = document.getElementById("qoc-c-" + cid);
        if (!cEl) return;
        const p2 = lPt(cEl);
        const st = styleMap[kind] || styleMap.support;
        const isFocus = state.decCrit ? (cid === state.decCrit) : (o.id === state.decOption);
        const mx = (p1.x + p2.x) / 2;
        const d = `M ${p1.x} ${p1.y} C ${mx} ${p1.y}, ${mx} ${p2.y}, ${p2.x} ${p2.y}`;
        svg.innerHTML += `<path d="${d}" fill="none" stroke="${st.color}" stroke-width="${isFocus ? 2.0 : 1}" stroke-opacity="${isFocus ? 0.9 : 0.10}" ${st.dash ? `stroke-dasharray="${st.dash}"` : ""}/>`;
        if (isFocus) {
          svg.innerHTML += `<path class="flow-active" d="${d}" fill="none" stroke="${st.color}" stroke-width="2" stroke-linecap="round" opacity="0.72"/>`;
          const t = state.decCrit ? tStops[oIdx % 3] : tStops[cIdx % 3];
          const bx = (1 - t) ** 3 * p1.x + 3 * (1 - t) ** 2 * t * mx + 3 * (1 - t) * t ** 2 * mx + t ** 3 * p2.x;
          const by = (1 - t) ** 3 * p1.y + 3 * (1 - t) ** 2 * t * p1.y + 3 * (1 - t) * t ** 2 * p2.y + t ** 3 * p2.y;
          svg.innerHTML += `
            <circle cx="${bx}" cy="${by}" r="9" fill="#FFFFFF" stroke="${st.color}" stroke-width="1.2"/>
            <text x="${bx}" y="${by + 3.8}" text-anchor="middle" font-size="10" font-weight="700" fill="${st.color}">${st.sym}</text>
          `;
        }
      });
    });
  }

  /* =========================================================================
     REGION 5: RESEARCH COMPACT SWISS ACADEMIC LAYOUT (CONTENT-DRIVEN, ZERO EMPTY VOID)
     ========================================================================= */
  function renderResearch() {
    if (!state.rqFocus) {
      return `
        <div class="stage-head">
          <div>
            <div class="eyebrow">
              <span>RESEARCH · 科学证据链双主线</span>
              <span class="status-chip">工程原型已落地 · 实证实验待开展</span>
            </div>
            <h1 class="stage-title">两条已确认研究主线与实验路径</h1>
            <p class="stage-sub">围绕导师指出的「说得对 / 做得专业」与「说得有据」两大核心难点并行展开。点击任一主线直接进入完整研究与证据链路。</p>
          </div>
          <button type="button" class="seg-btn" data-action="open-source" data-key="research">📖 阅读基线研究方案 §11</button>
        </div>

        <div class="open-stage">
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;padding:11px 16px;border-radius:8px;background:var(--bg-surface);border:1px solid var(--border-hairline);font-size:13px;">
            <strong style="color:var(--accent-pine);">核心研究目标</strong>
            <span class="mono" style="color:var(--ink-muted);">=</span>
            <span><strong>RQ1</strong> 让专业任务执行规范、可追问、过程可审核</span>
            <span class="mono" style="color:var(--ink-muted);">×</span>
            <span><strong>RQ2</strong> 让医学回答有据可查、证据可溯源、不足时诚实说明局限</span>
          </div>

          <div class="rq-dual">
            ${["rq1", "rq2"].map((k) => {
              const rq = DATA.research[k];
              return `
                <button type="button" class="rq-pillar" data-action="focus-rq" data-key="${k}">
                  <div>
                    <div class="eyebrow" style="color:var(--accent-stroke);">${rq.code} · 已确认研究主线</div>
                    <h2 style="margin:6px 0 3px;font-size:20px;font-weight:650;letter-spacing:-0.02em;">${esc(rq.question)}</h2>
                    <div style="font-size:13.5px;font-weight:600;color:var(--accent-pine);margin-bottom:8px;">${esc(rq.title)}</div>
                    <p style="margin:0;font-size:13px;color:var(--ink-secondary);line-height:1.6;">${esc(rq.fullQuestion)}</p>
                  </div>

                  <div style="padding:11px 12px;border-radius:8px;background:var(--bg-canvas);border:1px solid var(--border-hairline);">
                    <div class="mono" style="font-size:10px;color:var(--ink-muted);margin-bottom:6px;">研究推演路径示意（候选实验尚待实测）</div>
                    <svg viewBox="0 0 460 58" style="width:100%;height:auto;display:block;" aria-hidden="true">
                      <line x1="56" y1="22" x2="404" y2="22" stroke="#CFD7C8" stroke-width="1.5"/>
                      <path class="flow-alive" d="M 56 22 L 404 22" fill="none" stroke="#2A6A51" stroke-width="1.7" opacity="0.72"/>
                      ${rq.miniPath.map((label, idx) => {
                        const x = 56 + idx * 116;
                        const isLast = idx === 3;
                        return `
                          <circle cx="${x}" cy="22" r="6.5" fill="${isLast ? "#F7F7F2" : "#1C4B39"}" stroke="#1C4B39" stroke-width="1.7" ${isLast ? 'stroke-dasharray="2.5 2"' : ""}/>
                          <text x="${x}" y="47" text-anchor="middle" font-size="10.5" font-weight="${isLast ? 500 : 600}" fill="${isLast ? "#475569" : "#141C18"}">${esc(label)}</text>
                        `;
                      }).join("")}
                    </svg>
                  </div>

                  <div style="display:flex;flex-direction:column;gap:5px;font-size:12.5px;color:var(--ink-secondary);">
                    <div><span class="mono" style="font-size:10.5px;color:var(--ink-muted);margin-right:8px;">系统落点</span>${rq.systemAnchors.map((id) => esc(resolveEntity(id).name)).join(" · ")}</div>
                    <div><span class="mono" style="font-size:10.5px;color:var(--ink-muted);margin-right:8px;">候选对照</span>${rq.controls.map((c) => esc(c.name.split(" · ")[1])).join(" vs ")}</div>
                  </div>

                  <div style="margin-top:auto;padding-top:12px;border-top:1px solid var(--border-hairline);display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:600;color:var(--accent-pine);">
                    <span>进入 ${rq.code} 完整证据链（假设 → 方法 → 对照 → 实证槽位）</span>
                    <span>→</span>
                  </div>
                </button>
              `;
            }).join("")}
          </div>

          <div class="legend-bar" style="margin-top:2px;">
            <span><strong>工程与研究边界：</strong>Shared Knowledge 试点、Pydantic AI 运行时与 Vue 3 工作台已合入 master；四类任务代表场景卡、问诊访谈提纲与对照实证材料待核验后归档至 <code class="mono">docs/research.md</code>。</span>
            <span class="mono">尚无临床/消融实测 · 严格区分工程原型与学术证据</span>
          </div>
        </div>
      `;
    }

    const rq = DATA.research[state.rqFocus];
    return `
      <div class="stage-head">
        <div>
          <div class="eyebrow">
            <button type="button" style="border:0;background:transparent;padding:0;color:var(--accent-pine);font-weight:600;" data-action="focus-rq" data-key="">← 返回双主线总览</button>
            <span>/</span>
            <span>${rq.code} · ${esc(rq.status)}</span>
          </div>
          <h1 class="stage-title">${rq.code} · ${esc(rq.title)}：${esc(rq.question)}</h1>
          <p class="stage-sub">${esc(rq.fullQuestion)}</p>
        </div>
        <div class="seg-bar">
          <button type="button" class="seg-btn ${state.rqFocus === "rq1" ? "active" : ""}" data-action="focus-rq" data-key="rq1">RQ1 专业方法论</button>
          <button type="button" class="seg-btn ${state.rqFocus === "rq2" ? "active" : ""}" data-action="focus-rq" data-key="rq2">RQ2 可信知识增强</button>
        </div>
      </div>

      <div class="open-stage">
        <div class="rq-block">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px;">
            <span class="mono" style="font-size:11px;color:var(--accent-pine);font-weight:600;">01 · 研究假设与系统双向落点</span>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${rq.systemAnchors.map((aid) => `<button type="button" class="d-chip" data-action="open-detail" data-entity="${aid}">系统节点 · ${esc(resolveEntity(aid).name)}</button>`).join("")}
            </div>
          </div>
          <p style="margin:0;font-size:13.5px;color:var(--ink-secondary);line-height:1.65;">${esc(rq.hypothesis)}</p>
        </div>

        <div class="rq-block">
          <div class="mono" style="font-size:11px;color:var(--ink-muted);margin-bottom:10px;">02 · 领域调研与方法路径</div>
          <div class="rq-method-grid" style="display:grid;grid-template-columns:repeat(${rq.pipeline.length}, minmax(0,1fr));gap:10px;">
            ${rq.pipeline.map((p) => `
              <div style="padding:12px 13px;border-radius:7px;background:var(--bg-canvas);border:1px solid var(--border-hairline);">
                <div class="mono" style="font-size:11.5px;font-weight:600;color:var(--accent-pine);">${esc(p.step)}</div>
                <div style="font-size:12px;color:var(--ink-secondary);margin-top:5px;line-height:1.55;">${esc(p.desc)}</div>
              </div>
            `).join("")}
          </div>
        </div>

        <div class="rq-chain-grid">
          <div class="rq-block">
            <div class="mono" style="font-size:11px;color:var(--ink-muted);margin-bottom:10px;">03 · 候选对照实验设计（固定模型、知识库与案例集）</div>
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${rq.controls.map((c, idx) => `
                <div style="padding:10px 12px;border-radius:7px;border:1px ${idx === rq.controls.length - 1 ? "dashed var(--accent-stroke)" : "solid var(--border-hairline)"};background:${idx === rq.controls.length - 1 ? "var(--accent-soft)" : "var(--bg-canvas)"};">
                  <div style="font-weight:650;font-size:13px;">${esc(c.name)}</div>
                  <div style="font-size:12px;color:var(--ink-secondary);margin-top:2px;">${esc(c.detail)}</div>
                </div>
              `).join("")}
            </div>
            <div style="margin-top:10px;font-size:12px;color:var(--ink-muted);">${esc(rq.metrics)}</div>
          </div>

          <div class="rq-block" style="display:flex;flex-direction:column;gap:12px;">
            <div>
              <div class="mono" style="font-size:11px;color:var(--ink-muted);margin-bottom:10px;">04 · 文献起点与实证记录挂接槽（docs/research.md）</div>
              <div style="display:flex;flex-direction:column;gap:10px;">
                ${rq.evidenceLedger.map((ev) => `
                  <div style="padding:11px 13px;border-radius:7px;border:1px dashed var(--border-strong);background:var(--bg-canvas);">
                    <div class="mono" style="font-size:10.5px;color:var(--semantic-pending);">${esc(ev.tag)}</div>
                    <div style="font-weight:650;font-size:13px;margin-top:3px;">${esc(ev.title)}</div>
                    <div style="font-size:12px;color:var(--ink-secondary);margin-top:3px;">${esc(ev.note)}</div>
                  </div>
                `).join("")}
              </div>
            </div>
            <div style="margin-top:auto;padding-top:12px;border-top:1px solid var(--border-hairline);display:flex;justify-content:space-between;align-items:center;">
              <span style="font-size:12px;color:var(--ink-muted);">负面或未成立假设亦如实记录</span>
              <button type="button" class="seg-btn" data-action="open-source" data-key="${rq.source}">📖 展开基线原文</button>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
     SHARED POLYMORPHIC INSPECTOR + LIVE AUTHORITATIVE MARKDOWN SOURCE VIEW
     ========================================================================= */
  async function loadRealSourceContent(key) {
    const slot = document.getElementById("live-source-body");
    if (!slot) return;
    const reqKey = key;
    const reader = await getBaselineReader();
    if (!state.sourceMode || state.sourceKey !== reqKey) return;

    const hosted = location.hostname.endsWith(".github.io");
    const openHref = `${hosted ? DATA.repositoryBaselineUrl : DATA.baselineFile}#${key}`;

    if (reader.mode === "file-offline") {
      slot.innerHTML = `
        <div class="pitfall-callout">
          <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-amber);margin-bottom:4px;">本地 file:// 协议离线降级提示</div>
          <div>浏览器安全策略阻止本地直接双击页面时通过 fetch 读取同目录 Markdown。请直接打开同目录的 <a href="${esc(openHref)}"><code>docs/concept-baseline.md</code></a>，并在文档中查找章节定位标记 <code>id="${esc(key)}"</code>；或通过本地 HTTP / GitHub Pages 访问以在线预览原文。</div>
        </div>
      `;
      return;
    }

    const html = reader.getSection(key);
    if (html) {
      slot.innerHTML = html;
    } else {
      slot.innerHTML = `
        <div class="pitfall-callout">
          <div class="mono" style="font-size:10.5px;font-weight:700;color:var(--semantic-amber);margin-bottom:4px;">未能在线切出该章节原文</div>
          <div>可直接打开权威文档 <a href="${esc(openHref)}" target="_blank" rel="noopener noreferrer"><code>concept-baseline.md#${esc(key)}</code></a> 阅读完整内容。</div>
        </div>
      `;
    }
  }

  function renderInspector(focusPanel = false) {
    const el = document.getElementById("inspector");
    const bd = document.getElementById("insp-backdrop");
    const isOpen = (state.inspectorOpen && state.trail.length > 0) || state.sourceMode;

    if (!isOpen) {
      el.className = "inspector closed";
      bd.classList.remove("show");
      return;
    }

    el.className = `inspector ${state.sourceMode ? "source-wide" : ""}`;
    bd.classList.add("show");

    if (state.sourceMode) {
      const chTitle = DATA.chapters[state.sourceKey] || state.sourceKey;
      const hosted = location.hostname.endsWith(".github.io");
      const openHref = `${hosted ? DATA.repositoryBaselineUrl : DATA.baselineFile}#${state.sourceKey}`;
      el.innerHTML = `
        <div class="insp-head">
          <div style="display:flex;align-items:center;gap:10px;min-width:0;">
            ${state.trail.length ? `<button type="button" class="seg-btn" style="padding:4px 10px;" data-action="close-source">← 返回词条</button>` : ""}
            <span class="layer-badge auth">权威正文 · concept-baseline.md</span>
          </div>
          <button type="button" id="insp-close-btn" style="border:0;background:transparent;font-size:16px;color:var(--ink-muted);" data-action="close-inspector" aria-label="关闭原文面板">✕</button>
        </div>
        <div class="insp-body">
          <div>
            <div class="eyebrow">docs/concept-baseline.md#${esc(state.sourceKey)}</div>
            <h3 style="margin:6px 0 6px;font-size:18px;font-weight:650;">${esc(chTitle)}</h3>
          </div>
          <div id="live-source-body" class="source-md"><p style="color:var(--ink-muted);">正在读取权威基线原文…</p></div>
        </div>
        <div class="insp-foot">
          <a class="mono" style="font-size:11.5px;font-weight:600;" href="${esc(openHref)}" target="_blank" rel="noopener noreferrer">打开完整 Markdown 原文 ↗</a>
          ${state.trail.length ? `<button type="button" class="seg-btn" data-action="close-source">返回展示摘要</button>` : ""}
        </div>
      `;
      loadRealSourceContent(state.sourceKey);
      if (focusPanel) document.getElementById("insp-close-btn")?.focus();
      return;
    }

    const ent = resolveEntity(state.trail[state.trail.length - 1]);
    if (!ent) return;

    const detail = renderEntityDetailBlocks(ent, "drill");
    const srcLabel = DATA.chapters[detail.srcKey] || detail.srcKey;
    const hasPrev = state.trail.length > 1;
    el.innerHTML = `
      <div class="insp-head">
        <div style="display:flex;align-items:center;gap:8px;min-width:0;">
          <span class="layer-badge auth">${esc(detail.badge)}</span>
          ${hasPrev ? `<button type="button" class="ctx-mini-btn" data-action="ctx-back">← 返回上一项</button>` : ""}
        </div>
        <button type="button" id="insp-close-btn" style="border:0;background:transparent;font-size:16px;color:var(--ink-muted);" data-action="close-inspector" aria-label="关闭详情面板">✕</button>
      </div>
      <div class="insp-body">${detail.bodyHtml}</div>
      <div class="insp-foot">
        <button type="button" style="border:0;background:transparent;padding:0;color:var(--accent-pine);font-weight:600;font-size:12.5px;" data-action="open-source" data-key="${esc(detail.srcKey)}">📖 展开权威原文（${esc(srcLabel.split(" ")[0])}）</button>
        ${detail.secondaryBtn}
      </div>
    `;
    if (focusPanel) document.getElementById("insp-close-btn")?.focus();
  }

  /* =========================================================================
     GLOBAL CMD+K / CTRL+K SEARCH WITH FOCUS RESTORATION
     ========================================================================= */
  const SEARCH_INDEX = (() => {
    const list = [];
    Object.entries(DATA.concepts).forEach(([k, c]) => {
      list.push({
        group: "核心概念", code: "Concept", title: `${c.name} · ${c.zh}`,
        snippet: c.def, dest: "概念图鉴",
        run: () => navigate("concepts", k, false)
      });
    });
    DATA.allDecisions.forEach((d) => {
      const cl = DATA.decisionClusters[d.cluster];
      list.push({
        group: "设计决策与剪枝", code: d.code, title: d.title,
        snippet: `${cl.trunkLabel} · ${cl.prunedTrunk}`, dest: "决策 QOC",
        run: () => navigate("decisions", d.code, false)
      });
    });
    Object.entries(DATA.tasks).forEach(([k, t]) => {
      list.push({
        group: "课题任务与运行推演", code: "Task", title: t.title,
        snippet: t.scenario, dest: "架构推演 ›",
        run: () => navigate("architecture", t.archTarget, false)
      });
    });
    Object.entries(DATA.research).forEach(([k, r]) => {
      list.push({
        group: "研究主线", code: r.code, title: `${r.title} · ${r.question}`,
        snippet: r.fullQuestion, dest: "研究证据链 ›",
        run: () => navigate("research", k, false)
      });
    });
    if (DATA.contextArch) {
      list.push({
        group: "课题任务与运行推演", code: "Context", title: DATA.contextArch.title,
        snippet: "L1–L7 分层上下文组装、四类信息资产边界、异步 Observer Worker 与无痕临时双模式物理隔离",
        dest: "架构 · 02 ›",
        run: () => navigate("architecture", { mech: "context", caseId: null }, false)
      });
    }
    if (DATA.inquireTree) {
      list.push({
        group: "课题任务与运行推演", code: "Skill", title: DATA.inquireTree.title,
        snippet: "8 文件依赖关系图与四阶段执行流程图（开始问诊 → 动态问诊 → 收束判断 → 生成报告）",
        dest: "架构 · 03 ›",
        run: () => navigate("architecture", { mech: "skills", caseId: null }, false)
      });
    }
    if (DATA.qualityArch) {
      list.push({
        group: "课题任务与运行推演", code: "Quality", title: DATA.qualityArch.title,
        snippet: "HerbLens 与 Quality 双系统隔离边界、JSONL / 回环 HTTP、9 步人工数据飞轮、Badcase 与 20 例初始基线",
        dest: "架构 · 06 ›",
        run: () => navigate("architecture", { mech: "quality", caseId: null }, false)
      });
    }
    return list;
  })();

  function openCmdk() {
    lastFocusBeforeModal = document.activeElement;
    const bd = document.getElementById("cmdk-backdrop");
    bd.classList.add("open");
    bd.setAttribute("aria-hidden", "false");
    const inp = document.getElementById("cmdk-input");
    inp.value = "";
    state.cmdkIdx = 0;
    renderCmdk();
    setTimeout(() => inp.focus(), 16);
  }

  function closeCmdk(restoreFocus = true) {
    const bd = document.getElementById("cmdk-backdrop");
    bd.classList.remove("open");
    bd.setAttribute("aria-hidden", "true");
    if (restoreFocus && lastFocusBeforeModal && typeof lastFocusBeforeModal.focus === "function") {
      lastFocusBeforeModal.focus();
    }
    lastFocusBeforeModal = null;
  }

  function renderCmdk() {
    const q = document.getElementById("cmdk-input").value.trim().toLowerCase();
    const scoreHit = (i) => {
      const code = i.code.toLowerCase();
      const title = i.title.toLowerCase();
      if (code === q) return 0;
      if (title.includes(q)) return 1;
      if (code.includes(q)) return 2;
      return 3;
    };
    currentCmdkHits = q
      ? SEARCH_INDEX
          .filter((i) => (i.title + " " + i.snippet + " " + i.code + " " + i.group).toLowerCase().includes(q))
          .sort((a, b) => scoreHit(a) - scoreHit(b))
          .slice(0, 14)
      : [SEARCH_INDEX[7], SEARCH_INDEX[11], SEARCH_INDEX[19], SEARCH_INDEX[29], SEARCH_INDEX[35], SEARCH_INDEX[39]].filter(Boolean);
    if (state.cmdkIdx >= currentCmdkHits.length) state.cmdkIdx = 0;

    const listEl = document.getElementById("cmdk-list");
    if (!currentCmdkHits.length) {
      listEl.innerHTML = `<div style="padding:28px;text-align:center;color:var(--ink-muted);">未找到匹配条目，试试输入 Skill、证据、D15、药材 或 RQ2</div>`;
      return;
    }

    const grouped = {};
    currentCmdkHits.forEach((h, idx) => { (grouped[h.group] ||= []).push({ ...h, flatIdx: idx }); });

    listEl.innerHTML = Object.entries(grouped).map(([grp, arr]) => `
      <div style="margin-bottom:10px;">
        <div class="mono" style="font-size:10px;color:var(--ink-muted);letter-spacing:0.08em;padding:4px 11px;">${esc(grp)}</div>
        ${arr.map((item) => `
          <button type="button" role="option" aria-selected="${item.flatIdx === state.cmdkIdx}" class="cmdk-item ${item.flatIdx === state.cmdkIdx ? "kb-active" : ""}" data-action="cmdk-exec" data-idx="${item.flatIdx}">
            <div style="min-width:0;">
              <div style="font-weight:600;font-size:13.5px;"><span class="mono" style="font-size:11px;color:var(--accent-pine);margin-right:7px;">${esc(item.code)}</span>${esc(item.title)}</div>
              <div style="font-size:12px;color:var(--ink-secondary);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:420px;">${esc(item.snippet)}</div>
            </div>
            <span class="mono" style="font-size:11px;color:var(--ink-muted);white-space:nowrap;margin-top:2px;">${esc(item.dest)}</span>
          </button>
        `).join("")}
      </div>
    `).join("");
  }

  function execCmdk(idx) {
    const hit = currentCmdkHits[idx];
    if (!hit) return;
    closeCmdk(false);
    hit.run();
  }

  /* =========================================================================
     BUILT-IN HONEST INTEGRITY SELF-CHECK (?check=1 / window.runAtlasCheck)
     ========================================================================= */
  async function runAtlasCheck() {
    const errors = [];
    const skipped = [];
    const referencedAnchors = new Set();

    // 1. Validate entity registries & labels (catches undefined labels!)
    const allEntityIds = [
      ...Object.keys(DATA.concepts).map((k) => `concept:${k}`),
      ...Object.keys(DATA.tasks).map((k) => `task:${k}`),
      ...Object.keys(DATA.research).map((k) => `rq:${k}`),
      ...Object.keys(DATA.contrasts).map((k) => `contrast:${k}`),
      ...DATA.allDecisions.map((d) => `dec:${d.code}`)
    ];
    allEntityIds.forEach((id) => {
      const ent = resolveEntity(id);
      if (!ent) { errors.push(`无法解析实体: ${id}`); return; }
      const lbl = entityLabel(ent);
      if (!lbl || lbl.includes("undefined")) errors.push(`实体标题异常: ${id} -> "${lbl}"`);
      if (ent.source) {
        if (!DATA.chapters[ent.source]) errors.push(`未登记章节 key: ${id} -> ${ent.source}`);
        referencedAnchors.add(ent.source);
      }
      (ent.rels || []).forEach((r) => {
        const t = resolveEntity(r.id);
        if (!t) errors.push(`悬空关系引用: ${id} -> ${r.id}`);
        else if (entityLabel(t).includes("undefined")) errors.push(`关联显示含 undefined: ${id} -> ${r.id}`);
      });
      (ent.decisions || []).forEach((did) => {
        if (!resolveEntity(did)) errors.push(`悬空决策引用: ${id} -> ${did}`);
      });
      (ent.systemAnchors || []).forEach((aid) => {
        if (!resolveEntity(aid)) errors.push(`研究系统落点悬空: ${id} -> ${aid}`);
      });
    });

    Object.values(DATA.decisionClusters).forEach((cl) => {
      if (!DATA.chapters[cl.source]) errors.push(`决策群章节未登记: ${cl.id} -> ${cl.source}`);
      referencedAnchors.add(cl.source);
      cl.options.forEach((o) => {
        if (o.rqRef && !resolveEntity(o.rqRef)) errors.push(`决策验证悬空 RQ 引用: ${cl.id}/${o.id} -> ${o.rqRef}`);
      });
    });

    Object.values(DATA.mechanisms).forEach((m) => {
      if (!DATA.chapters[m.source]) errors.push(`机制章节未登记: ${m.id} -> ${m.source}`);
      referencedAnchors.add(m.source);
    });

    Object.entries(DATA.tasks).forEach(([tk, tv]) => {
      if (tv.archTarget) {
        const mech = DATA.mechanisms[tv.archTarget.mech];
        if (!mech) errors.push(`任务架构跳转悬空: ${tk} -> ${tv.archTarget.mech}`);
        else if (tv.archTarget.caseId && (!mech.cases || !mech.cases[tv.archTarget.caseId])) {
          errors.push(`任务推演场景悬空: ${tk} -> ${tv.archTarget.mech}/${tv.archTarget.caseId}`);
        }
      }
    });

    // 2. Real Markdown anchor verification (NEVER claims passed if offline/unavailable!)
    const reader = await getBaselineReader();
    let anchorsVerified = 0;
    if (reader.mode === "markdown" && reader.rawMarkdown) {
      referencedAnchors.forEach((anchor) => {
        if (!reader.rawMarkdown.includes(`<a id="${anchor}"></a>`)) {
          errors.push(`concept-baseline.md 缺失锚点: <a id="${anchor}"></a>`);
        } else {
          anchorsVerified++;
        }
      });
    } else {
      skipped.push(`Markdown 原文锚点校验已跳过（当前模式：${reader.mode}，无法读取原始 Markdown）`);
    }

    const report = {
      ok: errors.length === 0,
      entitiesChecked: allEntityIds.length,
      anchorsTotal: referencedAnchors.size,
      anchorsVerified,
      markdownMode: reader.mode,
      errors,
      skipped
    };
    return report;
  }
  window.runAtlasCheck = runAtlasCheck;

  async function maybeShowAuditBanner() {
    if (!new URLSearchParams(location.search).has("check")) return;
    const banner = document.getElementById("audit-banner");
    const r = await runAtlasCheck();
    banner.hidden = false;
    const statusText = r.errors.length
      ? `发现 ${r.errors.length} 项错误`
      : r.skipped.length
        ? `实体引用通过（${r.entitiesChecked} 项），部分项未核验（见右侧）`
        : `全部通过（${r.entitiesChecked} 实体 · ${r.anchorsVerified}/${r.anchorsTotal} 真实基线锚点）`;
    banner.innerHTML = `
      <div>
        <strong class="mono" style="color:${r.errors.length ? "var(--semantic-safety)" : (r.skipped.length ? "var(--semantic-amber)" : "var(--accent-pine)")};">[?check=1 自检]</strong>
        <span style="margin-left:8px;">${esc(statusText)}</span>
        ${r.errors.length ? `<div style="color:var(--semantic-safety);margin-top:4px;">${r.errors.map(esc).join("；")}</div>` : ""}
        ${r.skipped.length ? `<div style="color:var(--semantic-amber);margin-top:4px;">${r.skipped.map(esc).join("；")}</div>` : ""}
      </div>
      <button type="button" class="seg-btn" onclick="document.getElementById('audit-banner').hidden=true">收起</button>
    `;
  }

  /* =========================================================================
     MASTER RENDER & DELEGATED EVENT DISPATCH (Click + Keyboard)
     ========================================================================= */
  function renderAll(pushHistory = true, focusInsp = false) {
    const navHtml = DATA.views.map((v) =>
      `<button type="button" class="nav-btn ${state.view === v.id ? "active" : ""}" aria-current="${state.view === v.id ? "page" : "false"}" data-action="nav" data-view="${v.id}">${esc(v.label)}</button>`
    ).join("");
    document.getElementById("desktop-nav").innerHTML = navHtml;
    document.getElementById("mobile-nav").innerHTML = navHtml;

    const curViewObj = DATA.views.find((v) => v.id === state.view) || DATA.views[0];
    document.title = `${curViewObj.label} · HerbLens Atlas`;

    const main = document.getElementById("main-stage");
    if (state.view === "blueprint") main.innerHTML = renderBlueprint();
    else if (state.view === "concepts") main.innerHTML = renderConcepts();
    else if (state.view === "architecture") main.innerHTML = renderArchitecture();
    else if (state.view === "decisions") main.innerHTML = renderDecisions();
    else if (state.view === "research") main.innerHTML = renderResearch();

    renderInspector(focusInsp);
    if (pushHistory) pushHash(true);
    else document.getElementById("hash-copy-btn").textContent = computeHash();

    requestAnimationFrame(() => {
      if (state.view === "concepts") drawConceptLines();
      if (state.view === "decisions") drawQocLines();
    });
  }

  function showToast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    setTimeout(() => t.classList.remove("show"), 2000);
  }

  function handleAction(el) {
    const act = el.dataset.action;
    if (!act) return;

    if (act === "nav") {
      navigate(el.dataset.view, null, false);
    } else if (act === "bp-scenario") {
      const k = el.dataset.key;
      state.bpScenario = k;
      state.focusEntity = k === "all" ? null : `task:${k}`;
      state.trail = state.focusEntity ? [state.focusEntity] : [];
      state.sourceMode = false;
      renderAll(true);
    } else if (act === "bp-toggle") {
      const k = el.dataset.key;
      const next = state.bpScenario === k ? "all" : k;
      state.bpScenario = next;
      state.focusEntity = next === "all" ? null : `task:${next}`;
      state.trail = state.focusEntity ? [state.focusEntity] : [];
      state.sourceMode = false;
      renderAll(true);
    } else if (act === "bp-select-node") {
      const eid = el.dataset.entity;
      state.bpScenario = "all";
      state.focusEntity = eid;
      state.trail = [eid];
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "bp-ctx-switch") {
      const eid = el.dataset.entity;
      if (state.focusEntity !== eid) {
        const cleaned = state.trail.filter((x) => x !== eid);
        cleaned.push(eid);
        state.trail = cleaned.slice(-6);
      }
      state.focusEntity = eid;
      if (eid.startsWith("task:")) state.bpScenario = eid.slice(5);
      else state.bpScenario = "all";
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "concept-ctx-switch") {
      const eid = el.dataset.entity;
      if (state.focusEntity !== eid) {
        const cleaned = state.trail.filter((x) => x !== eid);
        cleaned.push(eid);
        state.trail = cleaned.slice(-6);
      }
      state.focusEntity = eid;
      if (eid.startsWith("concept:")) {
        state.conceptFocus = eid.slice(8);
        state.contrastFocus = null;
      }
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "dec-ctx-switch") {
      const eid = el.dataset.entity;
      if (state.focusEntity !== eid) {
        const cleaned = state.trail.filter((x) => x !== eid);
        cleaned.push(eid);
        state.trail = cleaned.slice(-6);
      }
      state.focusEntity = eid;
      if (eid.startsWith("dec:")) {
        const rec = DATA.allDecisions.find((d) => d.code === eid.slice(4));
        if (rec) {
          state.decCluster = rec.cluster;
          state.decCode = rec.code;
          state.decOption = DATA.decisionClusters[rec.cluster].chosenId;
        }
      }
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "ctx-back") {
      if (state.trail.length > 1) {
        state.trail.pop();
        const prev = state.trail[state.trail.length - 1];
        state.focusEntity = prev;
        if (state.view === "blueprint") {
          state.bpScenario = prev.startsWith("task:") ? prev.slice(5) : "all";
        } else if (state.view === "concepts") {
          if (prev.startsWith("concept:")) { state.conceptFocus = prev.slice(8); state.contrastFocus = null; }
          else if (prev.startsWith("contrast:")) { state.contrastFocus = prev.slice(9); state.conceptFocus = null; }
        } else if (state.view === "decisions" && prev.startsWith("dec:")) {
          const rec = DATA.allDecisions.find((d) => d.code === prev.slice(4));
          if (rec) { state.decCluster = rec.cluster; state.decCode = rec.code; state.decOption = DATA.decisionClusters[rec.cluster].chosenId; }
        }
      }
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "clear-bp") {
      state.bpScenario = "all";
      state.focusEntity = null;
      state.trail = [];
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true);
    } else if (act === "clear-focus") {
      state.focusEntity = null;
      renderAll(false, false);
    } else if (act === "select-node") {
      const eid = el.dataset.entity;
      state.focusEntity = state.focusEntity === eid ? null : eid;
      if (state.focusEntity) state.trail = [state.focusEntity];
      state.sourceMode = false;
      renderAll(false, false);
    } else if (act === "open-detail" || act === "inspect-root") {
      lastFocusBeforeInspector = el;
      const eid = el.dataset.entity;
      state.focusEntity = eid;
      state.trail = [eid];
      state.inspectorOpen = true;
      state.sourceMode = false;
      renderAll(false, true);
    } else if (act === "drill") {
      const eid = el.dataset.entity;
      const cleaned = state.trail.filter((x) => x !== eid);
      cleaned.push(eid);
      state.trail = cleaned.slice(-6);
      state.focusEntity = eid;
      state.inspectorOpen = true;
      state.sourceMode = false;
      if (state.view === "concepts" && eid.startsWith("concept:")) {
        state.conceptFocus = eid.slice(8);
        state.contrastFocus = null;
      }
      renderAll(false, false);
    } else if (act === "pop-trail") {
      const idx = Number(el.dataset.idx);
      state.trail = state.trail.slice(0, idx + 1);
      state.sourceMode = false;
      const cur = state.trail[state.trail.length - 1];
      state.focusEntity = cur || null;
      if (state.view === "concepts" && cur?.startsWith("concept:")) {
        state.conceptFocus = cur.slice(8);
      }
      renderAll(false, false);
    } else if (act === "close-inspector") {
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(false, false);
      if (lastFocusBeforeInspector && document.contains(lastFocusBeforeInspector)) {
        lastFocusBeforeInspector.focus();
      }
      lastFocusBeforeInspector = null;
    } else if (act === "open-source") {
      lastFocusBeforeInspector = el;
      state.sourceMode = true;
      state.sourceKey = el.dataset.key;
      renderInspector(true);
    } else if (act === "close-source") {
      state.sourceMode = false;
      renderInspector(true);
    } else if (act === "select-concept") {
      const cid = el.dataset.key;
      if (state.conceptFocus === cid) {
        state.conceptFocus = null;
        state.focusEntity = null;
        state.trail = [];
      } else {
        state.conceptFocus = cid;
        state.contrastFocus = null;
        state.focusEntity = `concept:${cid}`;
        state.trail = [state.focusEntity];
      }
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "toggle-contrast") {
      const ck = el.dataset.key;
      if (state.contrastFocus === ck) {
        state.contrastFocus = null; state.conceptFocus = null; state.focusEntity = null; state.trail = [];
      } else {
        state.contrastFocus = ck; state.conceptFocus = null; state.focusEntity = `contrast:${ck}`; state.trail = [state.focusEntity];
      }
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "clear-concept") {
      state.conceptFocus = null; state.contrastFocus = null; state.focusEntity = null; state.trail = []; state.inspectorOpen = false; state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "go-concept") {
      navigate("concepts", el.dataset.key, false);
    } else if (act === "go-arch") {
      navigate("architecture", { mech: el.dataset.mech, caseId: el.dataset.case }, false);
    } else if (act === "go-dec") {
      navigate("decisions", el.dataset.key, false);
    } else if (act === "arch-mech") {
      state.archMech = el.dataset.key; state.archCase = null; state.archStep = 0; state.focusEntity = null; state.itFocus = null; state.ctxFocus = null; state.qeFocus = null;
      renderAll(true, false);
    } else if (act === "arch-case") {
      state.archCase = el.dataset.key || null; state.archStep = 0; state.focusEntity = null;
      renderAll(true, false);
    } else if (act === "qe-tab") {
      state.qeTab = el.dataset.key || "all";
      renderAll(false, false);
    } else if (act === "qe-select") {
      const kind = el.dataset.kind;
      const key = el.dataset.key;
      if (state.qeFocus && state.qeFocus.kind === kind && state.qeFocus.key === key) state.qeFocus = null;
      else state.qeFocus = { kind, key };
      renderAll(false, false);
    } else if (act === "qe-clear") {
      state.qeFocus = null;
      renderAll(false, false);
    } else if (act === "ctx-tab") {
      state.ctxTab = el.dataset.key || "all";
      renderAll(false, false);
    } else if (act === "ctx-select") {
      const kind = el.dataset.kind;
      const key = el.dataset.key;
      if (state.ctxFocus && state.ctxFocus.kind === kind && state.ctxFocus.key === key) state.ctxFocus = null;
      else state.ctxFocus = { kind, key };
      renderAll(false, false);
    } else if (act === "ctx-clear") {
      state.ctxFocus = null;
      renderAll(false, false);
    } else if (act === "it-tab") {
      state.itTab = el.dataset.key || "all";
      renderAll(false, false);
    } else if (act === "it-select") {
      const kind = el.dataset.kind;
      const key = el.dataset.key;
      if (state.itFocus && state.itFocus.kind === kind && state.itFocus.key === key) state.itFocus = null;
      else state.itFocus = { kind, key };
      renderAll(false, false);
    } else if (act === "it-clear") {
      state.itFocus = null;
      renderAll(false, false);
    } else if (act === "arch-step") {
      state.archStep = Number(el.dataset.idx);
      renderAll(false, false);
    } else if (act === "arch-delta") {
      const len = DATA.mechanisms[state.archMech].cases[state.archCase].steps.length;
      state.archStep = (state.archStep + Number(el.dataset.delta) + len) % len;
      renderAll(false, false);
    } else if (act === "dec-cluster") {
      const cid = el.dataset.key;
      const cl = DATA.decisionClusters[cid];
      state.decCluster = cid; state.decCode = cl.codes[0]; state.decOption = cl.chosenId; state.decCrit = null;
      state.focusEntity = `opt:${cid}/${cl.chosenId}`;
      state.trail = [state.focusEntity]; state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "dec-opt") {
      state.decCluster = el.dataset.cluster; state.decOption = el.dataset.opt; state.decCrit = null;
      state.focusEntity = `opt:${el.dataset.cluster}/${el.dataset.opt}`;
      state.trail = [state.focusEntity]; state.sourceMode = false;
      renderAll(false, false);
    } else if (act === "dec-code") {
      const code = el.dataset.key;
      const rec = DATA.allDecisions.find((d) => d.code === code);
      if (!rec) return;
      state.decCluster = rec.cluster; state.decCode = rec.code;
      state.decOption = DATA.decisionClusters[rec.cluster].chosenId;
      state.decCrit = null;
      state.focusEntity = `dec:${code}`;
      state.trail = [state.focusEntity]; state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "toggle-crit") {
      const k = el.dataset.key;
      state.decCrit = state.decCrit === k ? null : k;
      renderAll(false, false);
    } else if (act === "focus-rq") {
      state.view = "research";
      state.rqFocus = el.dataset.key || null;
      state.focusEntity = null;
      state.trail = [];
      state.inspectorOpen = false;
      state.sourceMode = false;
      renderAll(true, false);
    } else if (act === "cmdk-exec") {
      execCmdk(Number(el.dataset.idx));
    }
  }

  document.addEventListener("click", (e) => {
    const target = e.target.closest("[data-action]");
    if (target) {
      handleAction(target);
    }
  });

  // Double-clicking any selectable diagram node / card opens Inspector directly
  document.addEventListener("dblclick", (e) => {
    const target = e.target.closest("[data-dbl-entity]");
    if (!target) return;
    lastFocusBeforeInspector = target;
    const eid = target.dataset.dblEntity;
    state.focusEntity = eid;
    state.trail = [eid];
    state.inspectorOpen = true;
    state.sourceMode = false;
    renderAll(false, true);
  });

  // Keyboard support for SVG <g role="button" tabindex="0"> nodes & global shortcuts
  document.addEventListener("keydown", (e) => {
    const cmdkOpen = document.getElementById("cmdk-backdrop").classList.contains("open");
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (cmdkOpen) closeCmdk();
      else openCmdk();
      return;
    }

    if (cmdkOpen) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        state.cmdkIdx = (state.cmdkIdx + 1) % Math.max(1, currentCmdkHits.length);
        renderCmdk();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        state.cmdkIdx = (state.cmdkIdx - 1 + Math.max(1, currentCmdkHits.length)) % Math.max(1, currentCmdkHits.length);
        renderCmdk();
      } else if (e.key === "Enter") {
        e.preventDefault();
        execCmdk(state.cmdkIdx);
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeCmdk(true);
      }
      return;
    }

    if (e.key === "Escape") {
      if (state.sourceMode) {
        e.preventDefault();
        state.sourceMode = false;
        renderInspector(state.inspectorOpen);
        if (!state.inspectorOpen && lastFocusBeforeInspector && document.contains(lastFocusBeforeInspector)) {
          lastFocusBeforeInspector.focus();
          lastFocusBeforeInspector = null;
        }
        return;
      }
      if (state.inspectorOpen) {
        e.preventDefault();
        state.inspectorOpen = false;
        renderInspector(false);
        if (lastFocusBeforeInspector && document.contains(lastFocusBeforeInspector)) lastFocusBeforeInspector.focus();
        lastFocusBeforeInspector = null;
        return;
      }
      if (state.itFocus) {
        e.preventDefault();
        state.itFocus = null;
        renderAll(false, false);
        return;
      }
      if (state.focusEntity) {
        e.preventDefault();
        state.focusEntity = null;
        state.trail = [];
        if (state.view === "blueprint") state.bpScenario = "all";
        if (state.view === "concepts") { state.conceptFocus = null; state.contrastFocus = null; }
        renderAll(true, false);
        return;
      }
    }

    if ((e.key === "Enter" || e.key === " ") && e.target.matches('g[role="button"][data-action]')) {
      e.preventDefault();
      handleAction(e.target);
    }
  });

  document.getElementById("brand-home").addEventListener("click", () => navigate("blueprint", null, false));
  document.getElementById("search-open-btn").addEventListener("click", openCmdk);
  document.getElementById("cmdk-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "cmdk-backdrop") closeCmdk(true);
  });
  document.getElementById("cmdk-input").addEventListener("input", () => {
    state.cmdkIdx = 0;
    renderCmdk();
  });
  document.getElementById("insp-backdrop").addEventListener("click", () => {
    if (state.sourceMode) { state.sourceMode = false; renderInspector(true); }
    else { state.inspectorOpen = false; renderInspector(false); }
  });
  document.getElementById("hash-copy-btn").addEventListener("click", () => {
    const url = location.href;
    if (navigator.clipboard) navigator.clipboard.writeText(url).catch(() => {});
    showToast(`已复制深链接：${computeHash()}`);
  });

  if (/Mac|iPhone|iPad/i.test(navigator.platform || "")) {
    const kbd = document.getElementById("search-kbd");
    if (kbd) kbd.textContent = "⌘ K";
  }

  window.addEventListener("hashchange", () => { if (!suppressHashEvent) applyHashFromUrl(); });
  window.addEventListener("popstate", () => { if (!suppressHashEvent) applyHashFromUrl(); });
  window.addEventListener("resize", () => {
    renderInspector(false);
    if (state.view === "concepts") drawConceptLines();
    if (state.view === "decisions") drawQocLines();
  });

  applyHashFromUrl();
  maybeShowAuditBanner();
})();
