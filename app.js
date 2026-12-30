(() => {
  const state = {
    intel: null,
    watchlist: {},
    sourcesConfig: null,
    activeTab: "brief",
    search: "",
    subFilter: "ALL",
    rangeDays: 7,
    selectedDate: "",
    mode: "offline" // "local" | "cloud" | "offline"
  };

  const els = {
    summaryLine: document.getElementById("summaryLine"),
    rangeToggle: document.getElementById("rangeToggle"),
    historySelect: document.getElementById("historySelect"),
    cntProjects: document.getElementById("cntProjects"),
    cntComp: document.getElementById("cntComp"),
    cntDist: document.getElementById("cntDist"),
    cntRetail: document.getElementById("cntRetail"),
    cntWatch: document.getElementById("cntWatch"),
    mainTabs: document.getElementById("mainTabs"),
    searchInput: document.getElementById("searchInput"),
    subFilters: document.getElementById("subFilters"),
    mainContent: document.getElementById("mainContent"),
    btnRefresh: document.getElementById("btnRefresh"),
    btnExportCsv: document.getElementById("btnExportCsv"),
    btnMorningBrief: document.getElementById("btnMorningBrief"),
    briefModal: document.getElementById("briefModal"),
    briefTextArea: document.getElementById("briefTextArea"),
    btnCopyBrief: document.getElementById("btnCopyBrief"),
    btnPrintBrief: document.getElementById("btnPrintBrief"),
    closeBriefModal: document.getElementById("closeBriefModal"),
    btnCloseBrief2: document.getElementById("btnCloseBrief2"),
    toast: document.getElementById("toast")
  };

  function showToast(msg, ms = 2600) {
    els.toast.textContent = msg;
    els.toast.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => els.toast.classList.add("hidden"), ms);
  }

  function esc(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function apiFetch(url, opts) {
    const r = await fetch(url, opts);
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function loadLocalWatchlist() {
    try {
      return JSON.parse(localStorage.getItem("geberit_watchlist") || "{}");
    } catch {
      return {};
    }
  }

  async function loadInitial() {
    // 1. Try local Windows server first (localhost:8765)
    const isLocalHost = location.hostname === "localhost" || location.hostname === "127.0.0.1";
    if (isLocalHost && location.protocol.startsWith("http")) {
      try {
        const url = state.selectedDate ? `/api/intel?date=${encodeURIComponent(state.selectedDate)}` : "/api/intel";
        const [intelData, watchData, srcData] = await Promise.all([
          apiFetch(url),
          apiFetch("/api/watchlist").catch(() => ({})),
          apiFetch("/api/sources").catch(() => null)
        ]);
        state.mode = "local";
        state.intel = intelData;
        state.watchlist = watchData || {};
        state.sourcesConfig = srcData;
        populateHistory();
        render();
        return;
      } catch {
        // fall through to cloud/static
      }
    }

    // 2. Cloud / GitHub Pages static mode (iPhone & Desktop)
    if (location.protocol.startsWith("http")) {
      try {
        const bust = `?t=${Date.now()}`;
        const dataUrl = state.selectedDate
          ? `./data/history/${encodeURIComponent(state.selectedDate)}.json${bust}`
          : `./data/intel.json${bust}`;
        const [intelData, histDates] = await Promise.all([
          apiFetch(dataUrl),
          apiFetch(`./data/history/index.json${bust}`).catch(() => [])
        ]);
        state.mode = "cloud";
        intelData.historyDates = Array.isArray(histDates) ? histDates : [];
        state.intel = intelData;
        state.watchlist = loadLocalWatchlist();
        populateHistory();
        render();
        return;
      } catch {
        // fall through to offline bundle
      }
    }

    // 3. Offline file:// fallback
    state.mode = "offline";
    state.intel = window.__GEBERIT_INTEL_BUNDLE__ || { items: [], sources: [], officialPortals: [], topBriefIds: [], stats: {} };
    state.watchlist = loadLocalWatchlist();
    populateHistory();
    render();
  }

  function populateHistory() {
    const dates = (state.intel && state.intel.historyDates) || [];
    els.historySelect.innerHTML = `<option value="">今日最新</option>` +
      dates.map(d => `<option value="${esc(d)}" ${d === state.selectedDate ? "selected" : ""}>${esc(d)}</option>`).join("");
  }

  async function saveWatchlist() {
    localStorage.setItem("geberit_watchlist", JSON.stringify(state.watchlist));
    els.cntWatch.textContent = Object.keys(state.watchlist).length;
    if (state.mode === "local") {
      await apiFetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.watchlist)
      }).catch(() => {});
    }
  }

  function getRelativeDate(it) {
    const dt = it.publishedAt ? new Date(it.publishedAt) : null;
    const actualDate = (it.publishedLocal || "").slice(0, 10);
    if (!dt || isNaN(dt.getTime())) return { label: actualDate, isFresh: false, daysAgo: 99 };
    const nowHkt = new Date(Date.now() + 8 * 3600 * 1000);
    const pubHkt = new Date(dt.getTime() + 8 * 3600 * 1000);
    const pad = n => String(n).padStart(2, "0");
    const dateStr = actualDate || `${pubHkt.getUTCFullYear()}-${pad(pubHkt.getUTCMonth() + 1)}-${pad(pubHkt.getUTCDate())}`;
    const todayStart = Date.UTC(nowHkt.getUTCFullYear(), nowHkt.getUTCMonth(), nowHkt.getUTCDate());
    const pubStart = Date.UTC(pubHkt.getUTCFullYear(), pubHkt.getUTCMonth(), pubHkt.getUTCDate());
    const daysAgo = Math.max(0, Math.round((todayStart - pubStart) / 86400000));
    if (daysAgo === 0) return { label: `${dateStr}（今天）`, isFresh: true, daysAgo };
    if (daysAgo === 1) return { label: `${dateStr}（昨天）`, isFresh: true, daysAgo };
    if (daysAgo <= 6) return { label: `${dateStr}（${daysAgo} 天前）`, isFresh: false, daysAgo };
    return { label: dateStr, isFresh: false, daysAgo };
  }

  function sortByDateDesc(items) {
    return [...items].sort((a, b) => {
      const ta = a.publishedAt ? new Date(a.publishedAt).getTime() : 0;
      const tb = b.publishedAt ? new Date(b.publishedAt).getTime() : 0;
      if (tb !== ta) return tb - ta;
      return String(b.publishedLocal || "").localeCompare(String(a.publishedLocal || ""));
    });
  }

  function extractEventTokens(item) {
    const text = `${item.title || ""} ${item.summary || ""}`;
    const tokens = new Set();
    // Numeric amounts/addresses/units (e.g. 112萬, 163號, 26.88億, 105億, 5563宗, 1100伙, 34B區)
    const numMatches = text.match(/\d+(?:\.\d+)?(?:萬|億|元|號|宗|伙|平方呎|呎|層|期|區|%)?/g) || [];
    numMatches.forEach(m => { if (m.length >= 2) tokens.add(m); });
    // Key HK/Macau districts & project keywords
    const anchors = ["灣仔", "軒尼詩道", "土瓜灣", "榮光街", "石門", "小瀝源", "元朗南", "元朗", "洪水橋", "屯門", "柏架山", "鰂魚涌", "啟德", "北都", "北部都會區", "東區", "學生宿舍", "補地價", "二手居屋", "居屋", "賣地收入", "賣地收益", "建築圖則", "科技研發產業園", "輕軌東線", "B1地段", "E1-3"];
    anchors.forEach(a => { if (text.includes(a)) tokens.add(a); });
    return tokens;
  }

  function textBigrams(str) {
    const norm = String(str || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
    const set = new Set();
    for (let i = 0; i < norm.length - 1; i++) set.add(norm.slice(i, i + 2));
    return set;
  }

  function jaccardSet(a, b) {
    if (!a.size || !b.size) return 0;
    let inter = 0;
    for (const x of a) if (b.has(x)) inter++;
    return inter / (a.size + b.size - inter);
  }

  function isLikelySameEvent(a, b) {
    if (a.category !== b.category) return false;
    const ta = a.publishedAt ? new Date(a.publishedAt).getTime() : 0;
    const tb = b.publishedAt ? new Date(b.publishedAt).getTime() : 0;
    if (ta && tb && Math.abs(ta - tb) > 5 * 86400000) return false;

    const titleSim = jaccardSet(textBigrams(a.title), textBigrams(b.title));
    if (titleSim >= 0.30) return true;

    const fullSim = jaccardSet(textBigrams(`${a.title} ${a.summary}`), textBigrams(`${b.title} ${b.summary}`));
    if (fullSim >= 0.25) return true;

    // Shared distinctive numeric/money/address token + location/topic anchor
    const tokA = extractEventTokens(a);
    const tokB = extractEventTokens(b);
    let sharedNum = 0, sharedAnchor = 0;
    for (const t of tokA) {
      if (tokB.has(t)) {
        if (/^\d/.test(t)) sharedNum++;
        else sharedAnchor++;
      }
    }
    if (sharedNum >= 1 && sharedAnchor >= 2) return true;
    if (sharedNum >= 2 && sharedAnchor >= 1) return true;
    return false;
  }

  function dedupeItemsSmart(items) {
    const sorted = sortByDateDesc(items);
    const clusters = [];
    for (const it of sorted) {
      const target = clusters.find(c => isLikelySameEvent(c, it));
      if (!target) {
        clusters.push({
          ...it,
          entities: [...(it.entities || [])],
          brands: [...(it.brands || [])],
          relatedSources: [...(it.relatedSources || [{ publisher: it.publisher, url: it.url }])]
        });
      } else {
        // Merge all sources (deduplicated by publisher)
        const incomingSources = it.relatedSources || [{ publisher: it.publisher, url: it.url }];
        for (const rs of incomingSources) {
          if (!target.relatedSources.some(x => x.publisher === rs.publisher)) {
            target.relatedSources.push(rs);
          }
        }
        // Prefer richer summary and non-empty imageUrl
        if ((it.summary || "").length > (target.summary || "").length) target.summary = it.summary;
        if (!target.imageUrl && it.imageUrl) target.imageUrl = it.imageUrl;
        for (const e of (it.entities || [])) if (!target.entities.includes(e)) target.entities.push(e);
        for (const b of (it.brands || [])) if (!target.brands.includes(b)) target.brands.push(b);
        if (it.isKey) target.isKey = true;
      }
    }
    return sortByDateDesc(clusters);
  }

  function filterByRangeAndSearch(items) {
    const q = state.search.trim().toLowerCase();
    const filtered = items.filter(it => {
      if (state.rangeDays > 0) {
        const rel = getRelativeDate(it);
        if (rel.daysAgo > state.rangeDays) return false;
      }
      if (q) {
        const hay = [it.title, it.summary, it.publisher, it.geberitInsight, ...(it.entities || [])].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return dedupeItemsSmart(filtered);
  }

  function filterBySearch(items) {
    return filterByRangeAndSearch(items);
  }

  function regionText(r) {
    if (r === "HK") return "香港";
    if (r === "MO") return "澳門";
    return "亞太／全球";
  }

  function angleText(it) {
    if (it.category === "projects") return regionText(it.region) + "工程";
    if (it.category === "distributors") return it.angle === "project" ? "分銷・工程" : "分銷・零售";
    if (it.category === "retail") return "港澳零售";
    return it.angle === "project" ? "對手・工程" : "對手・零售";
  }

  function getImportantNote(it) {
    const text = `${it.title || ""} ${it.summary || ""}`;
    const has = kw => kw.some(k => text.toLowerCase().includes(k.toLowerCase()));

    if (it.category === "projects") {
      if (has(["中標", "奪", "批出予", "以", "批出"]) && has(["市建局", "地皮", "重建", "項目", "招標", "土地", "億"])) {
        if (has(["中標", "奪", "批出予"])) {
          return "備註：投標結果已公布，可優先跟進中標發展商、建築師及 MEP 顧問。";
        }
      }
      if (has(["公開開標", "截標"])) {
        return "備註：招標／開標關鍵節點，留意中標承建商及顧問名單。";
      }
      if (has(["完成補地價", "補地價"]) && has(["億", "萬呎", "商住", "住宅", "項目"])) {
        return "備註：項目完成補地價，可留意後續動工及入則時間表。";
      }
      if (has(["批出", "份建築圖則"]) || has(["批圖"])) {
        return "備註：新批出建築圖則，建議核對涉及之大型住宅／商業項目。";
      }
      if (has(["動工"]) && has(["伙", "幢", "住宅", "商住", "大樓", "項目"])) {
        return "備註：項目已動工，留意採購及潔具／管道規格確認進度。";
      }
      if (has(["學生宿舍", "改建", "改裝", "共居", "工廈改", "酒店改", "商廈改"])) {
        return "備註：涉及全幢改裝／改建項目，留意衛浴潔具及排水管道翻新需求。";
      }
      if (has(["醫院", "安老院", "院舍", "長者屋", "簡約公屋", "公營房屋", "體育館", "機場"])) {
        return "備註：大型公營／醫療／院舍項目，潔具與無障礙衛浴規格需求高，建議核對顧問名單。";
      }
      if (has(["簡樸房", "WELS", "用水效益", "排水"])) {
        return "備註：涉及法規或節水標準，留意產品合規及改造工程需求。";
      }
      return "";
    }

    if (it.category === "competitors") {
      if (has(["Washlet", "SensoWash", "launch", "new version", "新品", "推出", "發布", "release"])) {
        return "備註：對手有新品／改款動向，留意規格與定價對比。";
      }
      if (has(["showroom", "展廳", "旗艦"])) {
        return "備註：對手擴張展廳渠道，可參考其市場佈局。";
      }
      if (has(["hotel", "hospitality", "酒店", "resort"])) {
        return "備註：對手切入酒店項目動態，留意相關專案防禦。";
      }
      return "";
    }

    if (it.category === "distributors") {
      if (has(["推廣", "優惠", "促銷", "折扣", "開倉", "promo", "promotion"])) {
        return "備註：分銷商正進行促銷／推廣活動，留意品牌定價及渠道競爭。";
      }
      if (has(["代理", "分銷", "經銷", "合作", "partnership", "中標", "合約", "contract"])) {
        return "備註：涉及代理變動、合作或項目配貨動向，建議確認團隊關係。";
      }
      if (has(["展廳", "陳列室", "showroom", "旗艦"])) {
        return "備註：分銷商展廳／陳列室有新動向，可留意其主推品牌配置。";
      }
      return "";
    }

    if (it.category === "retail") {
      if (has(["WELS", "用水效益"])) {
        return "備註：涉及本地節水標準，留意合規及產品認證影響。";
      }
      return "";
    }

    return "";
  }

  function renderArticleRow(it, editable = false) {
    const saved = Boolean(state.watchlist[it.id]);
    const w = state.watchlist[it.id] || { status: "待跟進", owner: "", notes: "" };
    const entityStr = (it.entities || []).slice(0, 3).join(" / ");
    const relDate = getRelativeDate(it);
    const dateHtml = `<span class="date-badge">${esc(relDate.label)}</span>`;

    const also = (it.relatedSources || []).slice(1);
    const alsoHtml = also.length
      ? `<div class="article-also">同時報導：${also.map(r => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.publisher)} ↗</a>`).join("")}</div>`
      : "";

    const noteHtml = editable ? `
      <div class="note-row" data-wid="${esc(it.id)}">
        <select class="wl-status">
          ${["待跟進", "已指派團隊", "Spec-in 跟進中", "已完成"].map(s => `<option value="${s}" ${w.status === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
        <input type="text" class="wl-owner" placeholder="負責同事" value="${esc(w.owner)}" />
        <input type="text" class="wl-notes" placeholder="跟進備註..." value="${esc(w.notes)}" />
        <button type="button" class="text-btn wl-save">儲存</button>
      </div>
    ` : "";

    const summaryHtml = it.summary
      ? `<p class="article-summary">${esc(it.summary)}</p>`
      : "";

    const reminder = getImportantNote(it);
    const reminderHtml = reminder
      ? `<p class="article-insight">${esc(reminder)}</p>`
      : "";

    const thumbHtml = it.imageUrl
      ? `<a class="article-thumb-link" href="${esc(it.url)}" target="_blank" rel="noopener"><img class="article-thumb" src="${esc(it.imageUrl)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentElement.remove()" /></a>`
      : "";

    return `
      <article class="article-row">
        <div class="article-main">
          <div class="article-meta">
            ${it.isKey ? `<span class="key-dot">● 重點</span><span class="meta-sep">·</span>` : ""}
            <span>${esc(angleText(it))}</span>
            ${entityStr ? `<span class="meta-sep">·</span><span class="meta-entity">${esc(entityStr)}</span>` : ""}
            <span class="meta-sep">·</span>
            <span>${esc(it.publisher)}</span>
            <span class="meta-sep">·</span>
            ${dateHtml}
          </div>
          <h3 class="article-title">
            <a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.title)}</a>
          </h3>
          ${summaryHtml}
          ${reminderHtml}
          ${alsoHtml}
          ${noteHtml}
        </div>
        <div class="article-right">
          ${thumbHtml}
          <button class="bookmark-btn ${saved ? "saved" : ""}" data-star-id="${esc(it.id)}" title="${saved ? "取消收藏" : "收藏跟進"}">
            ${saved ? "★" : "☆"}
          </button>
        </div>
      </article>
    `;
  }

  function renderSubFilters(options) {
    if (!options || options.length === 0) {
      els.subFilters.classList.add("hidden");
      return;
    }
    els.subFilters.classList.remove("hidden");
    els.subFilters.innerHTML = options.map(opt =>
      `<button class="sub-link ${state.subFilter === opt.value ? "active" : ""}" data-sub="${esc(opt.value)}">${esc(opt.label)}</button>`
    ).join("");
  }

  function renderSummary() {
    const data = state.intel || {};
    const st = data.stats || {};
    const visible = filterByRangeAndSearch((data.items) || []);
    const cloudHint = state.mode === "cloud" ? " · 每日 09:00 自動更新" : "";
    els.summaryLine.textContent = data.generatedAtLocal
      ? `${data.generatedAtLocal} HKT 更新 · 顯示 ${visible.length} / ${st.totalItems ?? 0} 則（已濾除 ${st.rejectedNoise ?? 0} 則雜訊）${cloudHint}`
      : "尚未載入情報";
    els.cntProjects.textContent = visible.filter(i => i.category === "projects").length;
    els.cntComp.textContent = visible.filter(i => i.category === "competitors").length;
    if (els.cntDist) els.cntDist.textContent = visible.filter(i => i.category === "distributors").length;
    els.cntRetail.textContent = visible.filter(i => i.category === "retail" || (i.category === "competitors" && i.angle === "retail")).length;
    els.cntWatch.textContent = Object.keys(state.watchlist || {}).length;
  }

  function renderBrief() {
    renderSubFilters([]);
    const items = filterBySearch((state.intel && state.intel.items) || []);
    const proj = items.filter(it => it.category === "projects").slice(0, 8);
    const comp = items.filter(it => it.category === "competitors").slice(0, 8);
    const dist = items.filter(it => it.category === "distributors").slice(0, 6);
    const ret = items.filter(it => it.category === "retail").slice(0, 5);

    if (items.length === 0) {
      els.mainContent.innerHTML = `<p class="muted-empty">目前沒有符合條件的情報。</p>`;
      return;
    }

    let html = "";
    if (proj.length) {
      html += `<div class="section-label">工程與發展項目（香港・澳門）</div><div class="article-list">${proj.map(i => renderArticleRow(i)).join("")}</div>`;
    }
    if (comp.length) {
      html += `<div class="section-label">競爭對手動態（衛浴產品・展廳・項目）</div><div class="article-list">${comp.map(i => renderArticleRow(i)).join("")}</div>`;
    }
    if (dist.length) {
      html += `<div class="section-label">分銷商動態（VSC・Arnhold・E. Bon・BSC 恆威）</div><div class="article-list">${dist.map(i => renderArticleRow(i)).join("")}</div>`;
    }
    if (ret.length) {
      html += `<div class="section-label">港澳零售、裝修與潔具市場</div><div class="article-list">${ret.map(i => renderArticleRow(i)).join("")}</div>`;
    }
    els.mainContent.innerHTML = html;
  }

  function renderProjects() {
    const all = filterBySearch(((state.intel && state.intel.items) || []).filter(it => it.category === "projects"));
    const hkCnt = all.filter(it => it.region === "HK").length;
    const moCnt = all.filter(it => it.region === "MO").length;
    renderSubFilters([
      { value: "ALL", label: `全部 (${all.length})` },
      { value: "HK", label: `香港工程與賣地 (${hkCnt})` },
      { value: "MO", label: `澳門公建與博企 (${moCnt})` }
    ]);
    const list = state.subFilter === "ALL" ? all : all.filter(it => it.region === state.subFilter);
    els.mainContent.innerHTML = list.length
      ? `<div class="article-list">${list.map(i => renderArticleRow(i)).join("")}</div>`
      : `<p class="muted-empty">暫無符合條件的工程項目情報。</p>`;
  }

  function renderCompetitors() {
    const all = filterBySearch(((state.intel && state.intel.items) || []).filter(it => it.category === "competitors"));
    const brands = ["GROHE", "hansgrohe", "TOTO", "KOHLER", "Roca / Laufen", "Duravit", "Villeroy & Boch"];
    const opts = [{ value: "ALL", label: `全部品牌 (${all.length})` }];
    brands.forEach(b => {
      const c = all.filter(it => (it.brands || []).includes(b)).length;
      if (c > 0) opts.push({ value: b, label: `${b} (${c})` });
    });
    renderSubFilters(opts);
    const list = state.subFilter === "ALL" ? all : all.filter(it => (it.brands || []).includes(state.subFilter));
    els.mainContent.innerHTML = list.length
      ? `<div class="article-list">${list.map(i => renderArticleRow(i)).join("")}</div>`
      : `<p class="muted-empty">暫無相關競爭對手衛浴情報。</p>`;
  }

  function renderDistributors() {
    const all = filterBySearch(((state.intel && state.intel.items) || []).filter(it => it.category === "distributors"));
    const dists = ["VSC 萬順昌", "Arnhold", "E. Bon / 怡邦行 (H2O)", "BSC 恆威"];
    const opts = [{ value: "ALL", label: `全部分銷商 (${all.length})` }];
    dists.forEach(d => {
      const c = all.filter(it => (it.entities || []).includes(d)).length;
      opts.push({ value: d, label: `${d} (${c})` });
    });
    renderSubFilters(opts);
    const list = state.subFilter === "ALL" ? all : all.filter(it => (it.entities || []).includes(state.subFilter));
    const distPortals = `
      <div class="directory-section" style="margin-top:26px;">
        <h3>分銷商官方網站與展廳直達（查看最新推廣・代理・項目）</h3>
        <div class="directory-links">
          <a href="https://www.vscbphk.com/blogs/news" target="_blank" rel="noopener"><span>VSC 萬順昌官方最新推廣</span><span>↗</span></a>
          <a href="https://www.arnhold.com.hk/" target="_blank" rel="noopener"><span>Arnhold 官方網站</span><span>↗</span></a>
          <a href="https://www.ebon.com.hk/" target="_blank" rel="noopener"><span>E. Bon 怡邦行 / H2O 官方網站</span><span>↗</span></a>
          <a href="https://www.bkee.com/" target="_blank" rel="noopener"><span>BSC 恆威（BKEE.com B2B 潔具平台）</span><span>↗</span></a>
        </div>
      </div>
    `;
    els.mainContent.innerHTML = (list.length
      ? `<div class="article-list">${list.map(i => renderArticleRow(i)).join("")}</div>`
      : `<p class="muted-empty">目前時間範圍內暫無相關分銷商新聞報道（系統每日 09:00 自動監察，一有推廣／代理／中標新聞會即時出現）。</p>`) + distPortals;
  }

  function renderRetail() {
    renderSubFilters([]);
    const list = filterBySearch(((state.intel && state.intel.items) || []).filter(it => it.category === "retail" || (it.category === "competitors" && it.angle === "retail")));
    els.mainContent.innerHTML = list.length
      ? `<div class="article-list">${list.map(i => renderArticleRow(i)).join("")}</div>`
      : `<p class="muted-empty">暫無本地零售或衛浴新品情報。</p>`;
  }

  function renderWatchlist() {
    renderSubFilters([]);
    const ids = Object.keys(state.watchlist || {});
    const list = sortByDateDesc(((state.intel && state.intel.items) || []).filter(it => ids.includes(it.id)));
    els.mainContent.innerHTML = list.length
      ? `<div class="article-list">${list.map(i => renderArticleRow(i, true)).join("")}</div>`
      : `<p class="muted-empty">尚未收藏任何情報。點擊任何文章右側的「☆」即可加入跟進清單。</p>`;
  }

  function renderSources() {
    renderSubFilters([]);
    const portals = (state.intel && state.intel.officialPortals) || [];
    const groups = new Map();
    portals.forEach(p => {
      if (!groups.has(p.group)) groups.set(p.group, []);
      groups.get(p.group).push(p);
    });

    let html = Array.from(groups.entries()).map(([g, list]) => `
      <div class="directory-section">
        <h3>${esc(g)}</h3>
        <div class="directory-links">
          ${list.map(p => `<a href="${esc(p.url)}" target="_blank" rel="noopener"><span>${esc(p.name)}</span><span>↗</span></a>`).join("")}
        </div>
      </div>
    `).join("");

    const statusList = (state.intel && state.intel.sources) || [];
    const feeds = (state.sourcesConfig && state.sourcesConfig.feeds) || statusList;
    const statusMap = new Map(statusList.map(s => [s.id, s]));

    html += `<div class="section-label">自動監察來源狀態（${statusList.length} 個來源）</div><div class="source-list">`;
    html += feeds.map(f => {
      const st = statusMap.get(f.id) || f;
      const stHtml = st.status === "ok"
        ? `<span class="source-ok">正常 · 精選 ${st.count ?? 0} 則</span>`
        : `<span class="source-err">暫時異常</span>`;
      const toggle = state.mode === "local"
        ? `<input type="checkbox" class="feed-toggle" data-feed-id="${esc(f.id)}" ${f.enabled !== false ? "checked" : ""} />`
        : "";
      return `
        <div class="source-row">
          <label class="source-left">
            ${toggle}
            <span>${esc(f.name)}</span>
          </label>
          ${stHtml}
        </div>
      `;
    }).join("");
    html += `</div>`;

    if (state.mode === "local") {
      html += `
        <form id="addSourceForm" class="add-form">
          <input type="text" id="newSrcName" placeholder="名稱（如：Viega / 啟德發展）" required />
          <select id="newSrcCategory">
            <option value="projects">工程與項目</option>
            <option value="competitors">競爭對手</option>
            <option value="retail">本地零售</option>
          </select>
          <input type="text" id="newSrcQuery" class="grow" placeholder="輸入搜尋關鍵字或 RSS 網址" required />
          <button type="submit" class="primary-btn">新增來源</button>
        </form>
      `;
    }
    els.mainContent.innerHTML = html;
  }

  function render() {
    renderSummary();
    if (state.activeTab === "brief") renderBrief();
    else if (state.activeTab === "projects") renderProjects();
    else if (state.activeTab === "competitors") renderCompetitors();
    else if (state.activeTab === "distributors") renderDistributors();
    else if (state.activeTab === "retail") renderRetail();
    else if (state.activeTab === "watchlist") renderWatchlist();
    else if (state.activeTab === "sources") renderSources();
  }

  function buildBriefText() {
    const data = state.intel || {};
    const items = data.items || [];
    const proj = items.filter(i => i.category === "projects").slice(0, 5);
    const comp = items.filter(i => i.category === "competitors").slice(0, 5);
    const ret = items.filter(i => i.category === "retail").slice(0, 3);

    const lines = [
      `【GEBERIT HK & Macau 每日市場簡報】${data.dateStamp || ""}`,
      ``,
      `▍工程與發展項目（香港／澳門）`
    ];
    proj.forEach((it, i) => lines.push(`${i + 1}. ${it.title}（${it.publisher}）${it.summary ? `\n   摘要：${it.summary}` : ""}\n   ${it.url}`));
    lines.push(``, `▍競爭對手動態（產品・展廳・項目）`);
    comp.forEach((it, i) => lines.push(`${i + 1}. [${(it.brands || []).join("/") || "競品"}] ${it.title}（${it.publisher}）${it.summary ? `\n   摘要：${it.summary}` : ""}\n   ${it.url}`));
    if (ret.length) {
      lines.push(``, `▍港澳零售與潔具市場`);
      ret.forEach((it, i) => lines.push(`${i + 1}. ${it.title}（${it.publisher}）${it.summary ? `\n   摘要：${it.summary}` : ""}\n   ${it.url}`));
    }
    return lines.join("\n");
  }

  // Events
  els.mainTabs.addEventListener("click", e => {
    const btn = e.target.closest(".nav-tab");
    if (!btn) return;
    document.querySelectorAll(".nav-tab").forEach(t => t.classList.remove("active"));
    btn.classList.add("active");
    state.activeTab = btn.dataset.tab;
    state.subFilter = "ALL";
    render();
  });

  els.subFilters.addEventListener("click", e => {
    const btn = e.target.closest(".sub-link");
    if (!btn) return;
    state.subFilter = btn.dataset.sub;
    render();
  });

  els.searchInput.addEventListener("input", e => {
    state.search = e.target.value;
    render();
  });

  els.historySelect.addEventListener("change", e => {
    state.selectedDate = e.target.value;
    loadInitial();
  });

  if (els.rangeToggle) {
    els.rangeToggle.addEventListener("click", e => {
      const btn = e.target.closest(".range-btn");
      if (!btn) return;
      els.rangeToggle.querySelectorAll(".range-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      state.rangeDays = parseInt(btn.dataset.days, 10) || 30;
      render();
    });
  }

  els.mainContent.addEventListener("click", async e => {
    const star = e.target.closest(".bookmark-btn");
    if (star) {
      const id = star.dataset.starId;
      if (state.watchlist[id]) {
        delete state.watchlist[id];
        showToast("已取消收藏");
      } else {
        state.watchlist[id] = { status: "待跟進", owner: "", notes: "" };
        showToast("已加入收藏清單");
      }
      await saveWatchlist();
      render();
      return;
    }

    const saveBtn = e.target.closest(".wl-save");
    if (saveBtn) {
      const row = saveBtn.closest(".note-row");
      const id = row.dataset.wid;
      state.watchlist[id] = {
        status: row.querySelector(".wl-status").value,
        owner: row.querySelector(".wl-owner").value.trim(),
        notes: row.querySelector(".wl-notes").value.trim()
      };
      await saveWatchlist();
      showToast("已儲存備註");
    }
  });

  els.mainContent.addEventListener("change", async e => {
    const chk = e.target.closest(".feed-toggle");
    if (!chk || !state.sourcesConfig) return;
    const feed = state.sourcesConfig.feeds.find(f => f.id === chk.dataset.feedId);
    if (feed) {
      feed.enabled = chk.checked;
      await apiFetch("/api/sources", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ feeds: state.sourcesConfig.feeds })
      });
      showToast("來源設定已儲存");
    }
  });

  els.mainContent.addEventListener("submit", async e => {
    if (e.target.id !== "addSourceForm" || !state.sourcesConfig) return;
    e.preventDefault();
    const name = document.getElementById("newSrcName").value.trim();
    const category = document.getElementById("newSrcCategory").value;
    const rawQuery = document.getElementById("newSrcQuery").value.trim();
    const url = /^https?:\/\//i.test(rawQuery)
      ? rawQuery
      : `https://news.google.com/rss/search?q=${encodeURIComponent(rawQuery + " when:30d")}&hl=zh-HK&gl=HK&ceid=HK:zh-Hant`;

    state.sourcesConfig.feeds.push({
      id: "custom_" + Date.now(),
      name,
      category,
      region: category === "projects" ? "HK" : "GLOBAL",
      type: "rss",
      enabled: true,
      url
    });
    await apiFetch("/api/sources", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feeds: state.sourcesConfig.feeds })
    });
    showToast(`已新增「${name}」，按右上角「更新情報」生效`);
    render();
  });

  els.btnRefresh.addEventListener("click", async () => {
    els.btnRefresh.classList.add("loading");
    els.btnRefresh.disabled = true;
    els.btnRefresh.querySelector(".btn-label").textContent = "更新中...";
    try {
      if (state.mode === "local") {
        const fresh = await apiFetch("/api/refresh", { method: "POST" });
        state.intel = fresh;
        state.selectedDate = "";
        populateHistory();
        render();
        showToast(`更新完成：精選 ${fresh.stats.totalItems} 則情報`);
      } else if (state.mode === "cloud") {
        state.selectedDate = "";
        await loadInitial();
        showToast(`已同步雲端最新資料（${state.intel?.generatedAtLocal || ""} HKT）`);
      } else {
        showToast("離線模式請使用本機啟動檔或雲端網址查看最新資料", 3200);
      }
    } catch (err) {
      showToast("更新失敗：" + err.message);
    } finally {
      els.btnRefresh.classList.remove("loading");
      els.btnRefresh.disabled = false;
      els.btnRefresh.querySelector(".btn-label").textContent = "更新情報";
    }
  });

  els.btnExportCsv.addEventListener("click", () => {
    if (state.mode === "local") {
      window.location.href = "/api/export/csv?category=all";
    } else {
      const items = (state.intel && state.intel.items) || [];
      const escCsv = v => `"${String(v ?? "").replace(/"/g, '""').replace(/\r?\n/g, " ")}"`;
      const rows = ["Published,Category,Region,Entities,Title,Publisher,Insight,URL", ...items.map(i =>
        [i.publishedLocal, i.category, i.region, (i.entities || []).join("; "), i.title, i.publisher, i.geberitInsight, i.url].map(escCsv).join(",")
      )];
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["\uFEFF" + rows.join("\r\n")], { type: "text/csv;charset=utf-8;" }));
      a.download = `Geberit_Intel_${state.intel?.dateStamp || "today"}.csv`;
      a.click();
    }
  });

  els.btnMorningBrief.addEventListener("click", () => {
    els.briefTextArea.value = buildBriefText();
    els.briefModal.classList.remove("hidden");
  });
  const closeModal = () => els.briefModal.classList.add("hidden");
  els.closeBriefModal.addEventListener("click", closeModal);
  els.btnCloseBrief2.addEventListener("click", closeModal);
  els.briefModal.querySelector(".modal-backdrop").addEventListener("click", closeModal);
  els.btnCopyBrief.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(els.briefTextArea.value); } catch { els.briefTextArea.select(); document.execCommand("copy"); }
    showToast("已複製每日晨報摘要");
  });
  els.btnPrintBrief.addEventListener("click", () => window.print());

  loadInitial();
})();
