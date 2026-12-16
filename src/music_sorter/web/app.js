(() => {
  "use strict";

  const S = {
    platform: "qq",
    categories: [],
    descriptions: {},
    unknown: "待定",
    status: null,
    songs: { rows: [], counts: {}, pending: [], pending_count: 0, has_liked: false, has_classified: false, total: 0, meta: {}, updates: {} },
    selected: new Set(),
    plan: null,
    job: null,
    jobTimer: null,
    loginTimer: null,
    loginModalOpen: false,
    qrVersion: 0,
    showAllSongs: false,
    search: "",
    filter: "",
  };

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? "" : value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      throw new Error((data && data.error) || `请求失败（HTTP ${res.status}）`);
    }
    return data;
  }

  let toastTimer = null;
  function toast(message, isError = false) {
    const el = $("toast");
    el.textContent = message;
    el.className = "toast" + (isError ? " error" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  function platformName() {
    return S.platform === "qq" ? "QQ 音乐" : "网易云音乐";
  }

  function isRunning() {
    return !!(S.job && S.job.status === "running");
  }

  // ---------------- 初始化 ----------------
  async function init() {
    bindEvents();
    try {
      const health = await api("/api/health");
      $("versionBadge").textContent = "v" + health.version;
    } catch (e) {
      toast("无法连接本地服务：" + e.message, true);
    }
    try {
      const rules = await api("/api/rules");
      S.categories = rules.categories || [];
      S.descriptions = rules.descriptions || {};
      S.unknown = rules.unknown || "待定";
      const filter = $("filterCategory");
      filter.innerHTML = '<option value="">全部分类</option>' +
        S.categories.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("") +
        `<option value="${esc(S.unknown)}">${esc(S.unknown)}</option>`;
    } catch (e) {
      toast("加载分类规则失败：" + e.message, true);
    }
    await refreshAll();
    pollJobOnce();
  }

  function bindEvents() {
    document.querySelectorAll(".platform-tab").forEach(btn => {
      btn.addEventListener("click", () => switchPlatform(btn.dataset.platform));
    });
    $("loginBtn").addEventListener("click", openLogin);
    $("logoutBtn").addEventListener("click", logout);
    $("loginClose").addEventListener("click", closeLoginModal);
    $("loginCancelBtn").addEventListener("click", closeLoginModal);
    $("loginRetryBtn").addEventListener("click", retryLogin);
    $("exportBtn").addEventListener("click", () => startJob("export"));
    $("classifyBtn").addEventListener("click", () => startJob("classify", { use_llm: $("llmToggle").checked }));
    $("planBtn").addEventListener("click", loadPlan);
    $("applyBtn").addEventListener("click", applyPlan);
    $("verifyBtn").addEventListener("click", () => startJob("verify"));
    $("stopJobBtn").addEventListener("click", cancelJob);
    $("shutdownBtn").addEventListener("click", shutdown);
    $("csvFile").addEventListener("change", importCsv);
    $("searchInput").addEventListener("input", (e) => { S.search = e.target.value.trim().toLowerCase(); S.showAllSongs = false; renderSongsTable(); });
    $("filterCategory").addEventListener("change", (e) => { S.filter = e.target.value; S.showAllSongs = false; renderSongsTable(); });
    $("songsFoot").addEventListener("click", (e) => {
      if (e.target && e.target.id === "toggleAllSongs") {
        S.showAllSongs = !S.showAllSongs;
        renderSongsTable();
      }
    });
    $("pendingBody").addEventListener("click", onPendingClick);
    $("onlyList").addEventListener("change", onOnlyChange);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && S.loginModalOpen) closeLoginModal();
    });
  }

  async function switchPlatform(platform) {
    if (platform === S.platform) return;
    S.platform = platform;
    S.plan = null;
    S.selected = new Set();
    S.showAllSongs = false;
    S.search = "";
    S.filter = "";
    $("searchInput").value = "";
    $("filterCategory").value = "";
    document.querySelectorAll(".platform-tab").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.platform === platform);
    });
    if (platform === "qq") {
      $("batchInput").value = 50;
      $("sleepInput").value = 0.6;
    } else {
      $("batchInput").value = 100;
      $("sleepInput").value = 1.0;
    }
    hidePlan();
    await refreshAll();
  }

  async function refreshAll() {
    await Promise.all([refreshStatus(), refreshSongs(), loadReports()]);
  }

  async function refreshStatus() {
    try {
      const st = await api("/api/status?platform=" + S.platform);
      S.status = st;
      const dot = $("accountDot");
      const text = $("accountText");
      if (st.logged_in) {
        dot.classList.add("on");
        text.textContent = st.account || (platformName() + " 已登录");
        $("loginBtn").textContent = "重新登录";
        $("logoutBtn").classList.remove("hidden");
      } else {
        dot.classList.remove("on");
        text.textContent = "未登录";
        $("loginBtn").textContent = "扫码登录";
        $("logoutBtn").classList.add("hidden");
      }
      if (st.error) {
        text.textContent = "登录状态检查失败";
        text.title = st.error;
      }
    } catch (e) {
      $("accountText").textContent = "状态获取失败";
    }
  }

  async function refreshSongs() {
    try {
      const data = await api("/api/songs?platform=" + S.platform);
      S.songs = data;
      renderSyncInfo();
      renderStats();
      renderPending();
      renderOnlyList();
      renderSongsTable();
      updateActionButtons();
      const dl = $("downloadClassified");
      if (data.has_classified) {
        dl.classList.remove("hidden");
        dl.href = "/api/download/classified?platform=" + S.platform;
      } else {
        dl.classList.add("hidden");
      }
    } catch (e) {
      toast("读取歌曲数据失败：" + e.message, true);
    }
  }

  function renderSyncInfo() {
    const s = S.songs;
    const meta = s.meta || {};
    if (!s.has_liked) {
      $("syncInfo").innerHTML = "还没有同步数据。登录后点击「拉取最新我喜欢」，或导入一份 CSV。";
      $("newSongsBanner").classList.add("hidden");
      return;
    }
    const t = meta.exported_at || meta.updated_at || "";
    let html = `已同步 <strong>${s.has_classified ? s.total : s.total} 首</strong>` +
      (t ? ` · 时间 ${esc(t)}` : "") +
      (meta.source === "import" ? " · 来源：导入 CSV" : "");
    $("syncInfo").innerHTML = html;

    const u = s.updates || {};
    if (u.added > 0 || u.removed > 0) {
      const names = (u.added_songs || []).slice(0, 6).map(r => `《${esc(r["歌名"])}》`).join("、");
      let banner = `相比上次快照：新增 ${u.added} 首、移除 ${u.removed} 首`;
      if (names) banner += `。新增示例：${names}${u.added > 6 ? " 等" : ""}`;
      const el = $("newSongsBanner");
      el.innerHTML = esc(banner);
      el.classList.remove("hidden");
    } else {
      $("newSongsBanner").classList.add("hidden");
    }
  }

  function renderStats() {
    const s = S.songs;
    const el = $("statsGrid");
    if (!s.has_classified) {
      el.innerHTML = s.has_liked
        ? `<div class="muted">已有 ${s.total} 首歌曲，点击「按规则分类」生成分类结果。</div>`
        : "";
      return;
    }
    const counts = s.counts || {};
    const chips = [`<div class="stat-chip"><b>${s.total}</b><span>总数</span></div>`];
    S.categories.forEach(cat => {
      const n = counts[cat] || 0;
      if (n > 0) chips.push(`<div class="stat-chip"><b>${n}</b><span>${esc(cat)}</span></div>`);
    });
    if (s.pending_count > 0) {
      chips.push(`<div class="stat-chip pending"><b>${s.pending_count}</b><span>${esc(S.unknown)}</span></div>`);
    }
    el.innerHTML = chips.join("");
  }

  function renderPending() {
    const s = S.songs;
    const wrap = $("pendingWrap");
    if (!s.has_classified || !s.pending_count) {
      wrap.classList.add("hidden");
      return;
    }
    wrap.classList.remove("hidden");
    $("pendingCount").textContent = `共 ${s.pending_count} 首，显示前 ${Math.min(100, s.pending_count)} 首`;
    const rows = [];
    s.rows.forEach((r, idx) => {
      if ((r["分类"] || "").trim() === S.unknown) rows.push({ r, idx });
    });
    const slice = rows.slice(0, 100);
    $("pendingBody").innerHTML = slice.map(({ r, idx }) => `
      <tr>
        <td class="wrap">${esc(r["歌名"])}</td>
        <td class="wrap">${esc(r["歌手"])}</td>
        <td class="wrap">${esc(r["专辑"])}</td>
        <td>
          <select class="select pending-select" data-index="${idx}">
            ${S.categories.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}
          </select>
          <button class="btn btn-primary btn-sm pending-assign" data-index="${idx}" data-title="${esc(r["歌名"])}" data-artist="${esc(r["歌手"])}">确定</button>
        </td>
      </tr>`).join("");
  }

  function renderOnlyList() {
    const s = S.songs;
    const el = $("onlyList");
    if (!s.has_classified) {
      el.innerHTML = '<span class="muted">还没有分类结果</span>';
      return;
    }
    const cats = S.categories.filter(c => (s.counts || {})[c] > 0);
    const prev = new Set(S.selected);
    if (prev.size === 0) cats.forEach(c => S.selected.add(c));
    // 去掉已经不存在的分类
    S.selected = new Set([...S.selected].filter(c => cats.includes(c)));
    el.innerHTML = cats.map(c => {
      const checked = S.selected.has(c) ? "checked" : "";
      return `<label><input type="checkbox" class="only-check" value="${esc(c)}" ${checked}> ${esc(c)} (${s.counts[c]})</label>`;
    }).join("");
  }

  function onOnlyChange(e) {
    if (!e.target.classList.contains("only-check")) return;
    const cat = e.target.value;
    if (e.target.checked) S.selected.add(cat); else S.selected.delete(cat);
    updateActionButtons();
  }

  function renderSongsTable() {
    const rows = S.songs.rows || [];
    const filtered = rows.filter(r => {
      if (S.filter && (r["分类"] || "") !== S.filter) return false;
      if (S.search) {
        const hay = `${r["歌名"] || ""} ${r["歌手"] || ""} ${r["专辑"] || ""}`.toLowerCase();
        if (!hay.includes(S.search)) return false;
      }
      return true;
    });
    const limit = 200;
    const shown = S.showAllSongs ? filtered : filtered.slice(0, limit);
    const body = $("songsBody");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="muted" style="text-align:center;padding:22px">暂无歌曲数据</td></tr>';
    } else if (!filtered.length) {
      body.innerHTML = '<tr><td colspan="5" class="muted" style="text-align:center;padding:22px">没有匹配的歌曲</td></tr>';
    } else {
      body.innerHTML = shown.map((r) => {
        const idx = rows.indexOf(r) + 1;
        const cat = (r["分类"] || "").trim();
        let badge = '<span class="badge gray">未分类</span>';
        if (cat === S.unknown) badge = `<span class="badge warn">${esc(cat)}</span>`;
        else if (cat) badge = `<span class="badge">${esc(cat)}</span>`;
        return `<tr>
          <td>${idx}</td>
          <td class="wrap">${esc(r["歌名"])}</td>
          <td class="wrap">${esc(r["歌手"])}</td>
          <td class="wrap">${esc(r["专辑"])}</td>
          <td>${badge}</td>
        </tr>`;
      }).join("");
    }
    $("songsSummary").textContent = rows.length
      ? `共 ${rows.length} 首，当前筛选 ${filtered.length} 首${S.has_classified ? "" : "（尚未分类）"}`
      : "";
    let foot = "";
    if (filtered.length > limit) {
      foot = `当前显示 ${shown.length} / ${filtered.length} 首 ` +
        `<button id="toggleAllSongs" class="btn btn-ghost btn-sm">${S.showAllSongs ? "收起" : "显示全部"}</button>`;
    }
    $("songsFoot").innerHTML = foot;
    S._shownRows = shown;
  }

  // 因为 S 里放对象在 renderSongsTable 中被当作数组处理会导致 has_classified 访问不严谨，这里兼容一下
  Object.defineProperty(S, "has_classified", { get() { return !!S.songs.has_classified; } });

  async function onPendingClick(e) {
    const btn = e.target.closest(".pending-assign");
    if (!btn) return;
    const index = Number(btn.dataset.index);
    const select = $("pendingBody").querySelector(`.pending-select[data-index="${index}"]`);
    if (!select) return;
    btn.disabled = true;
    try {
      await api("/api/songs/assign", {
        method: "POST",
        body: JSON.stringify({ platform: S.platform, index, category: select.value }),
      });
      toast(`已归入「${select.value}」`);
      hidePlan();
      await refreshSongs();
    } catch (err) {
      toast("指定分类失败：" + err.message, true);
      btn.disabled = false;
    }
  }

  function updateActionButtons() {
    const s = S.songs;
    const running = isRunning();
    $("exportBtn").disabled = running;
    $("classifyBtn").disabled = running || !s.has_liked;
    $("planBtn").disabled = running || !s.has_classified;
    $("verifyBtn").disabled = running || !s.has_classified;
    $("applyBtn").disabled = running || !s.plan || S.selected.size === 0;
    $("stopJobBtn").classList.toggle("hidden", !running);
  }

  // ---------------- 任务 ----------------
  async function startJob(action, options = {}) {
    try {
      const job = await api("/api/jobs", {
        method: "POST",
        body: JSON.stringify({ action, platform: S.platform, options }),
      });
      S.job = job;
      S.jobAction = action;
      renderJob(job);
      startJobPolling();
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function cancelJob() {
    try {
      await api("/api/jobs/cancel", { method: "POST", body: "{}" });
      toast("已发送停止请求，等待当前批次结束…");
    } catch (e) {
      toast("停止失败：" + e.message, true);
    }
  }

  function startJobPolling() {
    if (S.jobTimer) return;
    S.jobTimer = setInterval(pollJobOnce, 800);
  }

  async function pollJobOnce() {
    try {
      const job = await api("/api/job");
      if (!job || job.status === "idle") {
        if (S.jobTimer) { clearInterval(S.jobTimer); S.jobTimer = null; }
        return;
      }
      const wasRunning = isRunning();
      S.job = job;
      renderJob(job);
      if (job.status !== "running") {
        if (S.jobTimer) { clearInterval(S.jobTimer); S.jobTimer = null; }
        if (wasRunning) await onJobFinished(job);
      }
    } catch (e) {
      // 忽略偶发轮询错误
    }
  }

  function renderJob(job) {
    if (!job) return;
    const logBox = $("jobLog");
    const logs = job.logs || [];
    logBox.textContent = logs.join("\n") || "";
    logBox.scrollTop = logBox.scrollHeight;
    const status = $("jobStatus");
    const names = { export: "拉取歌曲", classify: "分类", apply: "执行添加", verify: "核对" };
    const name = names[job.action] || job.action || "";
    if (job.status === "running") {
      status.textContent = `${name}进行中：${job.message || ""}`;
      status.className = "job-status running";
    } else if (job.status === "done") {
      status.textContent = `${name}完成`;
      status.className = "job-status done";
    } else if (job.status === "error") {
      status.textContent = `${name}失败`;
      status.className = "job-status error";
    } else if (job.status === "cancelled") {
      status.textContent = `${name}已停止`;
      status.className = "job-status";
    } else {
      status.textContent = "";
      status.className = "job-status";
    }
    updateActionButtons();
  }

  async function onJobFinished(job) {
    const action = job.action;
    if (job.status === "error") {
      toast((job.error || "任务失败"), true);
      await refreshAll();
      return;
    }
    if (job.status === "cancelled") {
      toast("任务已停止", false);
      await refreshAll();
      return;
    }
    if (action === "export") {
      toast(`拉取完成：共 ${job.result && job.result.count || 0} 首`);
      hidePlan();
      await refreshSongs();
    } else if (action === "classify") {
      const r = job.result || {};
      toast(`分类完成：${r.total || 0} 首，待定 ${r.pending_count || 0} 首`);
      hidePlan();
      await refreshSongs();
    } else if (action === "apply") {
      const r = job.result || {};
      if (r.dry_run) {
        renderPlan(r.plan);
        toast("预览已生成，账号未改动");
      } else {
        hidePlan();
        toast(`执行完成：成功 ${r.total_ok || 0} / 提交 ${r.total_submitted || 0} 首`);
        const rep = await api("/api/reports?platform=" + S.platform);
        renderApplyReport(rep.apply_report);
      }
    } else if (action === "verify") {
      renderVerifyReport(job.result);
      toast(job.result && job.result.all_ok ? "核对通过，数量一致" : "核对完成，有差异项请查看表格");
    }
    await refreshStatus();
    updateActionButtons();
  }

  // ---------------- 预览 / 执行 ----------------
  function hidePlan() {
    S.plan = null;
    $("planWrap").classList.add("hidden");
    $("planBody").innerHTML = "";
    updateActionButtons();
  }

  async function loadPlan() {
    try {
      const plan = await api("/api/plan?platform=" + S.platform);
      renderPlan(plan);
      toast(`预览已生成：共 ${plan.categories.length} 个分类、${plan.total_target} 首`);
    } catch (e) {
      toast("生成预览失败：" + e.message, true);
    }
  }

  function renderPlan(plan) {
    S.plan = plan;
    if (!plan || !plan.categories) return;
    $("planWrap").classList.remove("hidden");
    $("planBody").innerHTML = plan.categories.map(c => {
      const exists = c.exists
        ? `<span class="badge ok">已有</span> ${esc(c.playlist_name)}`
        : `<span class="badge gray">新建</span>`;
      const action = c.will_create ? "新建歌单后添加" : "直接添加到已有歌单";
      return `<tr>
        <td><b>${esc(c.category)}</b></td>
        <td>${c.target}</td>
        <td>${exists}</td>
        <td>${c.exists ? c.current_count : "—"}</td>
        <td>${action}</td>
        <td class="wrap">${esc(c.note || "")}</td>
      </tr>`;
    }).join("");
    updateActionButtons();
  }

  async function applyPlan() {
    if (!S.plan) { toast("请先生成预览", true); return; }
    const only = [...S.selected];
    if (!only.length) { toast("请至少勾选一个分类", true); return; }
    const total = S.plan.categories.filter(c => only.includes(c.category)).reduce((a, c) => a + c.target, 0);
    const name = platformName();
    const ok = window.confirm(
      `即将在 ${name} 中执行：\n\n` +
      `分类：${only.join("、")}\n` +
      `目标歌曲：${total} 首\n\n` +
      `不存在的分类歌单会新建，已有同名歌单会直接加歌。\n` +
      `是否继续？`
    );
    if (!ok) return;
    await startJob("apply", {
      only,
      batch: Number($("batchInput").value) || 50,
      sleep: Number($("sleepInput").value) || 0.6,
      dry_run: false,
    });
  }

  // ---------------- 报告 ----------------
  async function loadReports() {
    try {
      const rep = await api("/api/reports?platform=" + S.platform);
      if (rep.verify_report) renderVerifyReport(rep.verify_report);
      else { $("verifyWrap").classList.add("hidden"); $("verifyBody").innerHTML = ""; }
      renderApplyReport(rep.apply_report);
    } catch (e) { /* ignore */ }
  }

  function renderApplyReport(report) {
    // 若没有新任务日志，把上次执行摘要放进日志区域，避免空白
    if (!S.job || S.job.status !== "running") {
      if (report && report.categories && Object.keys(report.categories).length) {
        const lines = [];
        Object.entries(report.categories).forEach(([cat, r]) => {
          if (r.error) lines.push(`[${cat}] 失败：${r.error}`);
          else lines.push(`[${cat}] 目标 ${r.target}，成功 ${r.ok}，失败/跳过 ${(r.failed || []).length}`);
        });
        if (!S.job || S.job.status === "idle" || S.job.action !== "apply") {
          $("jobLog").textContent = `上次执行报告（${report.updated_at || ""}）\n` + lines.join("\n");
        }
      }
    }
  }

  function renderVerifyReport(report) {
    if (!report || !report.rows) return;
    $("verifyWrap").classList.remove("hidden");
    const names = { ok: ["一致", "ok"], different: ["数量不同", "warn"], missing_playlist: ["没有歌单", "err"] };
    $("verifyBody").innerHTML = report.rows.map(r => {
      const [label, cls] = names[r.status] || [r.status, "gray"];
      const diff = r.status === "ok" ? "0" : (r.diff > 0 ? `少 ${r.diff}` : (r.diff < 0 ? `多 ${-r.diff}` : "0"));
      return `<tr>
        <td><b>${esc(r.category)}</b></td>
        <td>${r.target}</td>
        <td>${r.actual == null ? "—" : r.actual}</td>
        <td><span class="badge ${cls}">${label}</span></td>
        <td>${diff}</td>
      </tr>`;
    }).join("");
  }

  // ---------------- 登录 ----------------
  async function openLogin() {
    S.loginModalOpen = true;
    $("loginModal").classList.remove("hidden");
    $("loginTitle").textContent = platformName() + " · 扫码登录";
    setLoginMessage("正在生成二维码…", "");
    $("qrImage").classList.add("hidden");
    $("qrPlaceholder").classList.remove("hidden");
    $("qrPlaceholder").textContent = "正在生成二维码…";
    try {
      const st = await api("/api/login/start", { method: "POST", body: JSON.stringify({ platform: S.platform }) });
      S.qrVersion = 0;
      applyLoginState(st);
      startLoginPolling();
    } catch (e) {
      setLoginMessage(e.message, "error");
    }
  }

  function startLoginPolling() {
    if (S.loginTimer) clearInterval(S.loginTimer);
    S.loginTimer = setInterval(pollLoginOnce, 1500);
  }

  async function pollLoginOnce() {
    if (!S.loginModalOpen) return;
    try {
      const st = await api("/api/login/state?platform=" + S.platform);
      applyLoginState(st);
    } catch (e) {
      // 忽略单次轮询失败
    }
  }

  function setLoginMessage(text, cls) {
    const el = $("loginMessage");
    el.textContent = text || "";
    el.className = "login-msg" + (cls ? " " + cls : "");
  }

  function applyLoginState(st) {
    if (!st) return;
    const status = st.status || "idle";
    const msg = st.message || "";
    const img = $("qrImage");
    const ph = $("qrPlaceholder");
    if (["waiting", "scanned", "confirmed", "expired", "success"].includes(status)) {
      if (st.qr_version && st.qr_version !== S.qrVersion) {
        S.qrVersion = st.qr_version;
        img.src = `/api/login/qr?platform=${S.platform}&v=${S.qrVersion}`;
      }
      if (status !== "success" && !img.getAttribute("src")) {
        img.src = `/api/login/qr?platform=${S.platform}&v=${Date.now()}`;
      }
      img.classList.remove("hidden");
      ph.classList.add("hidden");
    } else {
      img.classList.add("hidden");
      ph.classList.remove("hidden");
      ph.textContent = status === "starting" ? "正在生成二维码…" : "暂时没有二维码";
    }
    setLoginMessage(msg || (status === "waiting" ? "请扫码" : ""), status === "error" || status === "refused" ? "error" : (status === "success" ? "success" : ""));
    if (status === "success") {
      stopLoginPolling();
      toast(platformName() + " 登录成功");
      setTimeout(async () => {
        S.loginModalOpen = false;
        $("loginModal").classList.add("hidden");
        await refreshAll();
      }, 700);
    } else if (status === "cancelled" || status === "refused") {
      stopLoginPolling();
    } else if (status === "error") {
      stopLoginPolling();
    }
  }

  function stopLoginPolling() {
    if (S.loginTimer) { clearInterval(S.loginTimer); S.loginTimer = null; }
  }

  async function closeLoginModal() {
    S.loginModalOpen = false;
    stopLoginPolling();
    $("loginModal").classList.add("hidden");
    try { await api("/api/login/cancel", { method: "POST", body: JSON.stringify({ platform: S.platform }) }); } catch (e) {}
  }

  async function retryLogin() {
    try { await api("/api/login/cancel", { method: "POST", body: JSON.stringify({ platform: S.platform }) }); } catch (e) {}
    stopLoginPolling();
    setTimeout(openLogin, 250);
  }

  async function logout() {
    if (!window.confirm(`确定要退出 ${platformName()} 登录吗？本地保存的登录凭证会被删除。`)) return;
    try {
      await api("/api/login/clear", { method: "POST", body: JSON.stringify({ platform: S.platform }) });
      toast("已退出登录");
      hidePlan();
      await refreshAll();
    } catch (e) {
      toast("退出登录失败：" + e.message, true);
    }
  }

  // ---------------- CSV 导入 / 其他 ----------------
  async function importCsv(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const res = await api("/api/import", {
        method: "POST",
        body: JSON.stringify({ platform: S.platform, csv: text }),
      });
      toast(`已导入 ${res.imported} 首（旧分类结果已清除，请重新分类）`);
      hidePlan();
      $("newSongsBanner").classList.add("hidden");
      await refreshSongs();
    } catch (err) {
      toast("导入失败：" + err.message, true);
    } finally {
      e.target.value = "";
    }
  }

  async function shutdown() {
    if (!window.confirm("确定要关闭 MusicSorter 本地服务吗？关闭后这个页面将无法继续使用。")) return;
    try { await api("/api/shutdown", { method: "POST", body: "{}" }); } catch (e) {}
    document.body.innerHTML = '<div style="padding:60px;text-align:center;font-family:sans-serif;color:#405574"><h2>MusicSorter 已关闭</h2><p>现在可以关闭这个页面了。</p></div>';
  }

  init();
})();