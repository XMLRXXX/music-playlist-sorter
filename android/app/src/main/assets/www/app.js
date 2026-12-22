/* MusicSorter Android 0.3.0 · 桌面端主流程对齐（开始整理向导 / v3 自动分类 / 新建歌单 / 分类筛选） */
(function () {
  'use strict';

  const APP_VERSION = '0.5.39';
  const DESKTOP_VERSION = '2.9.3';
  const STORAGE_KEY = 'musicsorter_android_v1';
  const BACKUP_VERSION = 2;
  const SNAPSHOT_LIMIT = 3;
  const PlaylistCache = window.MSPlaylistCache || null;
  // 搬迁纯算法模块也需在 loadState() 之前就绪：启动时会规范化 pendingTransferLink / lastTransferAudit
  const TransferCore = window.MSTransferCore || {};
  const AUTO_CLASSIFY_VERSION = 8;
  const UNCLS_BIG = '其他 / 未分类';
  const UNCLS_SMALL = '待定';
  const SKIP = '__skip__';
  const bridge = window.AppBridge || null;

  // 四模式播放：与桌面端一致（顺序 / 随机 / 单曲 / 列表循环）
  const PLAY_MODE_RANDOM = 'random';
  const PLAY_MODE_ORDER = 'order';
  const PLAY_MODE_SINGLE = 'single';
  const PLAY_MODE_LOOP = 'loop';
  const PLAY_MODES = [PLAY_MODE_ORDER, PLAY_MODE_RANDOM, PLAY_MODE_SINGLE, PLAY_MODE_LOOP];
  const PLAY_MODE_LABELS = {
    random: '随机播放', order: '顺序播放', single: '单曲循环', loop: '列表循环'
  };
  const PLAY_MODE_ICONS = {
    random: 'shuffle', order: 'order', single: 'single-loop', loop: 'list-loop'
  };
  const PLAY_MODE_DESCS = {
    random: '随机选歌，不连续重复同一首',
    order: '依次播放，播到队尾后停止',
    single: '当前歌曲播完重新播放',
    loop: '播到队尾后回到第一首继续'
  };
  const FADE_IN_MS = 220;
  const FADE_OUT_MS = 140;
  const FADE_TICK_MS = 16;
  function normalizePlayMode(value, fallback) {
    let v = String(value == null ? '' : value).trim().toLowerCase();
    if (v === 'shuffle') v = 'random';
    if (v === 'repeat_one' || v === 'repeat-one') v = 'single';
    if (v === 'repeat' || v === 'list_loop' || v === 'playlist_loop') v = 'loop';
    if (v === 'sequential' || v === 'normal') v = 'order';
    if (PLAY_MODES.indexOf(v) >= 0) return v;
    return fallback === undefined ? 'order' : fallback;
  }
  function playModeLabel(mode) {
    return PLAY_MODE_LABELS[normalizePlayMode(mode)] || '顺序播放';
  }
  function smoothstep(t) {
    const x = Math.max(0, Math.min(1, Number(t) || 0));
    return x * x * (3 - 2 * x);
  }

  const TAXONOMY_DEFAULT = [
    { name: '流行 Pop', children: ['华语流行', '欧美流行', '日韩流行', '网络热歌', '独立流行'] },
    { name: '摇滚 Rock', children: ['华语摇滚与独立', '欧美摇滚', '金属与朋克'] },
    { name: '民谣 Folk', children: ['华语民谣', '欧美民谣', '城市民谣'] },
    { name: '电子 Electronic', children: ['电子舞曲', 'Phonk 与 Drift', 'Remix 与 Slowed', '氛围电子'] },
    { name: '说唱与 R&B', children: ['华语说唱', '欧美说唱', 'Trap 与旋律说唱', '另类 / 地下说唱', 'R&B 与 Soul'] },
    { name: '纯音乐与古典', children: ['钢琴与器乐', '影视与游戏 OST', '古典音乐', '轻音乐'] },
    { name: '国风与民族', children: ['古风', '国风流行', '民族与传统', '戏曲'] },
    { name: '爵士与蓝调', children: ['爵士 Jazz', '蓝调 Blues', 'Bossa Nova 与融合'] },
    { name: UNCLS_BIG, children: ['其他风格', UNCLS_SMALL] }
  ];

  const ICONS = {
    heart: '<path d="M12 20.2C10.7 19 4 14 4 8.8 4 6.1 6 4 8.6 4c1.4 0 2.7.7 3.4 1.9C12.7 4.7 14 4 15.4 4 18 4 20 6.1 20 8.8c0 5.2-6.7 10.2-8 11.4Z"/>',
    playlist: '<path d="M4 6h11M4 11.5h11M4 17h6"/><path d="M18 5v8.2"/><circle cx="16" cy="15.2" r="2.2"/>',
    settings: '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    'chevron-right': '<path d="m9 6 6 6-6 6"/>',
    'chevron-left': '<path d="m15 6-6 6 6 6"/>',
    'chevron-down': '<path d="m6 9 6 6 6-6"/>',
    shuffle: '<path d="M2 18h1.4c1.3 0 2.5-.6 3.3-1.7l6.1-8.6c.8-1.1 2-1.7 3.3-1.7H22"/><path d="m18 2 4 4-4 4"/><path d="M2 6h1.9c1.5 0 2.9.9 3.6 2.2"/><path d="M22 18h-5.9c-1.3 0-2.6-.7-3.3-1.8l-.5-.8"/><path d="m18 14 4 4-4 4"/>',
    order: '<path d="M3 6h11M3 12h9M3 18h6"/><path d="M14 12.5v7l5.5-3.5L14 12.5Z" fill="currentColor" stroke="none"/>',
    'single-loop': '<path d="M5.5 12V8.6A3.6 3.6 0 0 1 9.1 5h9.4"/><path d="m15.8 2.4 2.8 2.6-2.8 2.6"/><path d="M18.5 12v3.4a3.6 3.6 0 0 1-3.6 3.6H5.5"/><path d="m8.2 21.6-2.8-2.6 2.8-2.6"/><path d="M10.4 10.1 12 9v6.4M10 15.4h4"/>',
    'list-loop': '<path d="M5.5 12V8.6A3.6 3.6 0 0 1 9.1 5h9.4"/><path d="m15.8 2.4 2.8 2.6-2.8 2.6"/><path d="M18.5 12v3.4a3.6 3.6 0 0 1-3.6 3.6H5.5"/><path d="m8.2 21.6-2.8-2.6 2.8-2.6"/>',
    queue: '<path d="M4 6h11M4 12h8M4 18h8"/><path d="m15 12 6 3.5-6 3.5v-7Z"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    'check-circle': '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>',
    pencil: '<path d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0-3-3L5 17v3Z"/><path d="m14 7 3 3"/>',
    note: '<path d="M9 18V5l10-2v13"/><circle cx="6.5" cy="18" r="2.4"/><circle cx="16.5" cy="16.2" r="2.4"/>',
    play: '<path d="M8 5.4v13.2L19 12 8 5.4Z"/>',
    pause: '<rect x="7" y="5" width="3.4" height="14" rx="1"/><rect x="13.6" y="5" width="3.4" height="14" rx="1"/>',
    'skip-prev': '<path d="M19 6v12l-9.5-6L19 6Z"/><path d="M6 6v12"/>',
    'skip-next': '<path d="M5 6v12l9.5-6L5 6Z"/><path d="M18 6v12"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5 8.5 8.5 0 1 0 20.5 14.2Z"/>',
    upload: '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    download: '<path d="M12 4v12"/><path d="m7 11 5 5 5-5"/><path d="M4 20h16"/>',
    refresh: '<path d="M20 11a8 8 0 1 0 .5 4"/><path d="M20 4v7h-7"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    alert: '<path d="M12 4 2.8 19.5h18.4L12 4Z"/><path d="M12 10v4M12 17h.01"/>',
    sparkles: '<path d="m12 3 1.7 4.6L18 9l-4.3 1.4L12 15l-1.7-4.6L6 9l4.3-1.4L12 3ZM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
    trash: '<path d="M4 7h16M10 11v5M14 11v5M6 7l1 12h10l1-12M9 7V4h6v3"/>',
    infinity: '<path d="M18.2 8.5c-1.6 0-2.8 1-3.8 2.2L12 13.5c-1 1.2-2.2 2.2-3.8 2.2a3.7 3.7 0 0 1 0-7.4c1.6 0 2.8 1 3.8 2.2l2.4 2.8c1 1.2 2.2 2.2 3.8 2.2a3.7 3.7 0 0 0 0-7.4Z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    tag: '<path d="M3.5 12.2V5a1.5 1.5 0 0 1 1.5-1.5h7.2l8.3 8.3a1.5 1.5 0 0 1 0 2.1l-6.1 6.1a1.5 1.5 0 0 1-2.1 0L3.5 12.2Z"/><circle cx="8" cy="8" r="1.3"/>',
    list: '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
    more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
    'more-vertical': '<circle cx="12" cy="5" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="12" cy="19" r="1.4"/>',
    'playlist-plus': '<path d="M4 6h9M4 11.5h7M4 17h6"/><path d="M17.5 10.5v7M14 14h7"/>',
    filter: '<path d="M4 5h16l-6.2 7.4v5.3l-3.6 1.8v-7.1L4 5Z"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/><path d="M11 18.5h2"/>',
    scan: '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><path d="M4 12h16"/>'
  };

  function icon(name, cls) {
    return '<svg class="' + (cls || '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICONS[name] || '') + '</svg>';
  }
  function spinnerHTML(extra) {
    return '<span class="sync-spinner' + (extra ? ' ' + extra : '') + '" aria-hidden="true">' +
      '<svg class="sync-ring" viewBox="0 0 32 32">' +
        '<circle class="sync-ring-track" cx="16" cy="16" r="12"/>' +
        '<path class="sync-ring-arc" d="M16 4A12 12 0 1 1 4 16"/>' +
      '</svg></span>';
  }
  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function attr(v) { return esc(v); }
  function qs(sel) { return document.querySelector(sel); }
  function clone(obj) { return JSON.parse(JSON.stringify(obj)); }
  function dateText(ts) {
    try {
      const d = new Date(ts);
      const p = function (n) { return String(n).padStart(2, '0'); };
      return d.getMonth() + 1 + '月' + d.getDate() + '日 ' + p(d.getHours()) + ':' + p(d.getMinutes());
    } catch (e) { return ''; }
  }

  // ── 平台辅助（v0.4.0：网易云 / QQ 音乐双平台）────────────
  function defaultQqMeta() {
    return { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
  }
  function normalizeQqMeta(raw) {
    const q = raw && typeof raw === 'object' ? raw : {};
    return {
      loggedIn: !!q.loggedIn,
      nickname: q.loggedIn ? String(q.nickname || 'QQ 音乐账号') : '',
      userId: q.loggedIn ? String(q.userId || '') : '',
      lastSyncAt: Number(q.lastSyncAt) || 0,
      vip: !!(q.loggedIn && q.vip)
    };
  }
  function emptyProfileSlice() {
    return { likes: [], playlists: [], mapping: {}, wizard: defaultWizard(), snapshots: [], unlikedHistory: [], lastPlan: null };
  }
  function platformName() {
    return state.activePlatform === 'qq' ? 'QQ 音乐' : '网易云音乐';
  }
  // v0.5.0：中文后面接「QQ 音乐」这类拉丁开头的平台名时补一个空格，避免「从QQ 音乐删除」粘连
  function pn() {
    const n = platformName();
    return /^[A-Za-z0-9]/.test(n) ? ' ' + n : n;
  }
  function currentAccount() {
    if (state.activePlatform === 'qq') return state.qq || defaultQqMeta();
    return state.netease || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
  }
  function isLoggedIn() {
    const a = currentAccount();
    return !!(a && a.loggedIn);
  }
  // v0.5.12：VIP 说明行按当前账号会员状态切换灰/彩色
  function accountHasVip() {
    const a = currentAccount();
    return !!(a && a.loggedIn && a.vip);
  }
  function updateVipRule() {
    const el = qs('#vip-rule');
    if (!el) return;
    const logged = isLoggedIn();
    const vip = accountHasVip();
    el.classList.toggle('is-vip', vip);
    el.dataset.vip = vip ? '1' : '0';
    el.setAttribute('aria-state', !logged ? 'guest' : (vip ? 'vip' : 'free'));
    const text = el.querySelector('.vip-text');
    if (text) {
      text.textContent = !logged
        ? '未登录：会员完整播放，非会员仅可试听。'
        : (vip ? '当前账号：会员，可完整播放会员歌曲' : '当前账号：非会员，仅可试听会员歌曲');
    }
    el.setAttribute('aria-label', !logged ? 'VIP 说明（未登录）' : (vip ? 'VIP 会员说明（当前账号已开通会员）' : 'VIP 说明（当前账号未开通会员）'));
  }
  function refreshVipRule() {
    updateVipRule();
  }
  function setAccountVip(platform, vip, persist) {
    const key = platform === 'qq' ? 'qq' : 'netease';
    const cur = state[key] || (key === 'qq' ? defaultQqMeta() : normalizeNeteaseMeta({}));
    const val = !!(cur.loggedIn && vip);
    if (!!cur.vip !== val) {
      state[key] = Object.assign({}, cur, { vip: val });
      if (persist !== false) saveState();
    }
    updateVipRule();
  }
  let lastVipRefreshAt = 0;
  function requestVipRefresh() {
    lastVipRefreshAt = Date.now();
    if (!bridge || typeof bridge.refreshVipStatus !== 'function') return;
    try { bridge.refreshVipStatus(); } catch (e) {}
  }
  window.__onVipStatus = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') return;
    if (typeof res.netease === 'boolean') setAccountVip('netease', res.netease, true);
    if (typeof res.qq === 'boolean') setAccountVip('qq', res.qq, true);
  };
  function setCurrentAccount(meta) {
    if (state.activePlatform === 'qq') state.qq = normalizeQqMeta(meta);
    else state.netease = normalizeNeteaseMeta(meta);
  }
  function applyProfileToState(slice) {
    const src = slice && typeof slice === 'object' ? slice : emptyProfileSlice();
    state.likes = Array.isArray(src.likes) ? src.likes : [];
    state.playlists = Array.isArray(src.playlists) ? src.playlists : [];
    state.mapping = src.mapping && typeof src.mapping === 'object' ? src.mapping : {};
    state.wizard = normalizeWizard(src.wizard);
    state.snapshots = normalizeSnapshots(src.snapshots);
    state.unlikedHistory = normalizeUnliked(src.unlikedHistory);
    state.lastPlan = src.lastPlan && src.lastPlan.stats ? src.lastPlan : null;
  }
  function profileSliceFromState() {
    return {
      likes: state.likes || [],
      playlists: state.playlists || [],
      mapping: state.mapping || {},
      wizard: state.wizard || defaultWizard(),
      snapshots: state.snapshots || [],
      unlikedHistory: state.unlikedHistory || [],
      lastPlan: state.lastPlan || null
    };
  }
  function accountIdOf(platform) {
    if (!state.accountIds || typeof state.accountIds !== 'object') state.accountIds = { netease: '', qq: '' };
    const v = state.accountIds[platform];
    return v ? String(v) : '';
  }
  function profileKey(platform, uid) {
    return (platform === 'qq' ? 'qq' : 'netease') + ':' + (uid ? String(uid) : 'local');
  }
  function activeProfileKey() {
    return profileKey(state.activePlatform, accountIdOf(state.activePlatform));
  }
  function resetTransientForAccountSwitch() {
    ui.selected = new Set();
    ui.joinKeys = null;
    ui.filter = 'all';
    ui.query = '';
    ui.categoryFilter = null;
    ui.playlistSel = null;
    ui.playlistDetail = null;
    ui.playlistLoading = false;
    ui.playlistLoadError = '';
    ui.playlistAddMode = false;
    ui.playlistPickSet = null;
    ui.playlistPickBig = '';
    ui.playlistPickSmall = '';
    ui.plSelMode = false;
    ui.plPick = new Set();
    ui.plMerge = null;
    ui.plMergeTargetId = '';
    ui.plMergeDelSrc = false;
    ui.plMergeName = '';
    ui.wizardTargetScheme = null;
    ui.editKeys = null;
    ui.editTags = [];
    ui.editBig = '';
    stopPlayer(true);
    if (artistView.open) closeArtistPage(true);
    artistView.cache = Object.create(null);
    artistView.nameMap = Object.create(null);
  }
  // 切换或首次绑定账号时，把本地数据按「平台 + 账号」归档，换号不串数据。
  function ensureAccountProfile(platform, uid) {
    const uidStr = String(uid || '');
    if (!uidStr) return false;
    if (!state.profiles || typeof state.profiles !== 'object') state.profiles = {};
    if (!state.accountIds || typeof state.accountIds !== 'object') state.accountIds = { netease: '', qq: '' };
    const active = platform === state.activePlatform;
    const owner = accountIdOf(platform);
    const targetKey = profileKey(platform, uidStr);
    const curKey = profileKey(platform, owner);
    if (!owner) {
      if (state.profiles[curKey] && !state.profiles[targetKey]) state.profiles[targetKey] = state.profiles[curKey];
      if (curKey !== targetKey) delete state.profiles[curKey];
      state.accountIds[platform] = uidStr;
      return false;
    }
    if (owner === uidStr) return false;
    if (active) state.profiles[curKey] = profileSliceFromState();
    state.accountIds[platform] = uidStr;
    if (!active) return false;
    const target = state.profiles[targetKey] || emptyProfileSlice();
    applyProfileToState(target);
    state.profiles[targetKey] = profileSliceFromState();
    resetTransientForAccountSwitch();
    return true;
  }

  function switchPlatform(platform) {
    if (platform !== 'qq' && platform !== 'netease') return;
    if (platform === state.activePlatform) return;
    if (ui.syncing || ui.writing || ui.actionBusy) { showToast('当前有任务进行中，请稍后再切换平台'); return; }
    const prev = state.activePlatform === 'qq' ? 'qq' : 'netease';
    if (!state.profiles || typeof state.profiles !== 'object') state.profiles = {};
    if (!state.accountIds || typeof state.accountIds !== 'object') state.accountIds = { netease: '', qq: '' };
    state.profiles[profileKey(prev, state.accountIds[prev] || '')] = profileSliceFromState();
    state.activePlatform = platform;
    const targetKey = profileKey(platform, state.accountIds[platform] || '');
    const target = state.profiles[targetKey] || emptyProfileSlice();
    applyProfileToState(target);
    if (state.wizard && state.wizard.step > 0) state.wizard.step = 0;
    state.profiles[targetKey] = profileSliceFromState();
    // 切换平台后清空只属于当前界面的临时选择与预览，避免串平台
    ui.selected = new Set();
    ui.joinKeys = null;
    ui.filter = 'all';
    ui.query = '';
    ui.categoryFilter = null;
    ui.playlistSel = null;
    ui.playlistDetail = null;
    ui.playlistLoading = false;
    ui.playlistLoadError = '';
    ui.playlistAddMode = false;
    ui.playlistPickSet = null;
    ui.playlistTrackSel = new Set();
    ui.plSelMode = false;
    ui.plPick = new Set();
    ui.plMerge = null;
    ui.plMergeTargetId = '';
    ui.plMergeDelSrc = false;
    ui.plMergeName = '';
    ui.preview = null;
    stopPlayer(true);
    if (artistView.open) closeArtistPage(true);
    artistView.cache = Object.create(null);
    artistView.nameMap = Object.create(null);
    ui.sheet = null;
    ui.editKeys = null;
    ui.editTags = [];
    ui.pickerCat = null;
    ui.unlikedPick = new Set();
    ui.wizardArtistQuery = '';
    ui.wizardExcludeArtistQuery = '';
    const root = qs('#sheet-root');
    if (root) root.innerHTML = '';
    if (typeof syncBodyLock === 'function') syncBodyLock();
    if (ui.tab === 'join') ui.tab = 'likes';
    saveState();
    render();
    window.scrollTo(0, 0);
    showToast('已切换到' + pn());
    haptic();
    requestVipRefresh();
  }

  // ── 示例数据（与桌面端词库保持一致）────────────────────
  function demoLikes() {
    const L = function (big, small) { return [{ big: big, small: small }]; };
    return [
      { key: '晴天|周杰伦', title: '晴天', artist: '周杰伦', album: '叶惠美', year: 2003, labels: L('流行 Pop', '华语流行'), pending: false, manual: true, source: 'manual' },
      { key: '光年之外|邓紫棋', title: '光年之外', artist: '邓紫棋', album: '光年之外', year: 2016, labels: L('流行 Pop', '华语流行'), pending: false },
      { key: '稻香|周杰伦', title: '稻香', artist: '周杰伦', album: '魔杰座', year: 2008, labels: L('流行 Pop', '华语流行'), pending: false },
      { key: '起风了|买辣椒也用券', title: '起风了', artist: '买辣椒也用券', album: '起风了', year: 2017, labels: L('流行 Pop', '网络热歌'), pending: true },
      { key: '典狱司|音频怪物', title: '典狱司', artist: '音频怪物', album: '典狱司', year: 2015, labels: L('国风与民族', '古风'), pending: false },
      { key: '牵丝戏|银临', title: '牵丝戏', artist: '银临 / Aki阿杰', album: '牵丝戏', year: 2014, labels: L('国风与民族', '古风'), pending: false },
      { key: 'Faded|Alan Walker', title: 'Faded', artist: 'Alan Walker', album: 'Different World', year: 2015, labels: L('电子 Electronic', '电子舞曲'), pending: false },
      { key: 'River Flows in You|Yiruma', title: 'River Flows in You', artist: 'Yiruma', album: 'First Love', year: 2001, labels: L('纯音乐与古典', '钢琴与器乐'), pending: false },
      { key: '夜曲|周杰伦', title: '夜曲', artist: '周杰伦', album: '十一月的萧邦', year: 2005, labels: L('流行 Pop', '华语流行'), pending: false },
      { key: '遇见|孙燕姿', title: '遇见', artist: '孙燕姿', album: 'The Moment', year: 2003, labels: L('流行 Pop', '华语流行'), pending: false },
      { key: '落日飞行|阿澈', title: '落日飞行', artist: '阿澈', album: '落日飞行', year: 2024, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true },
      { key: '晚风告白|林小满', title: '晚风告白', artist: '林小满', album: '晚风告白', year: 2023, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true },
      { key: '旧城记事|陈默', title: '旧城记事', artist: '陈默', album: '旧城记事', year: 2022, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true },
      { key: '星河入梦|南音', title: '星河入梦', artist: '南音', album: '星河入梦', year: 2024, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true },
      { key: '无人之境|周屿', title: '无人之境', artist: '周屿', album: '无人之境', year: 2021, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true },
      { key: '雨后车站|白榆', title: '雨后车站', artist: '白榆', album: '雨后车站', year: 2023, labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }], pending: true }
    ];
  }
  function demoPlaylists() {
    return [
      { id: 'pl_pop', name: '华语流行', count: 120, tracks: ['晴天|周杰伦', '夜曲|周杰伦'], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_guofeng', name: '古风', count: 34, tracks: ['典狱司|音频怪物'], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_edm', name: '电子舞曲', count: 18, tracks: [], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_piano', name: '钢琴与器乐', count: 26, tracks: ['River Flows in You|Yiruma'], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_hot', name: '网络热歌精选', count: 57, tracks: [], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_folk', name: '华语民谣', count: 21, tracks: [], trackIds: [], specialType: 0, subscribed: false },
      { id: 'pl_west', name: '欧美流行', count: 42, tracks: [], trackIds: [], specialType: 0, subscribed: false }
    ];
  }
  function demoMapping() {
    return {
      '华语流行': { playlistId: 'pl_pop', playlistName: '华语流行' },
      '古风': { playlistId: 'pl_guofeng', playlistName: '古风' },
      '电子舞曲': { playlistId: 'pl_edm', playlistName: '电子舞曲' },
      '钢琴与器乐': { playlistId: 'pl_piano', playlistName: '钢琴与器乐' }
    };
  }
  function makeDemo() {
    const base = {
      schema: 4,
      activePlatform: 'netease',
      accountIds: { netease: '', qq: '' },
      likes: demoLikes(),
      taxonomy: clone(TAXONOMY_DEFAULT),
      playlists: demoPlaylists(),
      mapping: demoMapping(),
      themePref: 'system',
      qualityPref: 'standard',
      playMode: PLAY_MODE_ORDER,
      dynamicColor: false,
      mixWithOthers: false,
      lastPlan: null,
      netease: { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false },
      qq: defaultQqMeta(),
      wizard: defaultWizard(),
      snapshots: [],
      unlikedHistory: [],
      autoClassifyVersion: AUTO_CLASSIFY_VERSION,
      artistLookup: {},
      pendingTransferLink: null,
      lastTransferAudit: null,
      profiles: {}
    };
    base.profiles = {
      'netease:local': {
        likes: base.likes, playlists: base.playlists, mapping: base.mapping, wizard: base.wizard,
        snapshots: [], unlikedHistory: [], lastPlan: null
      },
      'qq:local': emptyProfileSlice()
    };
    return base;
  }

  // ── 音质偏好（标准 / HQ / SQ） ─────────────────────────
  const QUALITY_LABELS = { standard: '标准', hq: 'HQ', sq: 'SQ' };
  const QUALITY_OPTIONS = [
    { key: 'sq', name: 'SQ', desc: '无损品质', sub: '优先 FLAC，细节更丰富；不支持时自动降级' },
    { key: 'hq', name: 'HQ', desc: '高品质', sub: '320k，细节与流量均衡；不支持时自动降级' },
    { key: 'standard', name: '标准', desc: '标准品质', sub: '128k，省流量更稳定' }
  ];
  function normalizeQuality(q) {
    const s = String(q || '').trim().toLowerCase();
    if (s === 'sq' || s === 'lossless' || s === 'flac' || s === 'hires') return 'sq';
    if (s === 'hq' || s === 'high' || s === 'exhigh' || s === 'higher' || s === '320' || s === '320k') return 'hq';
    return 'standard';
  }
  function qualityPref() {
    return normalizeQuality(typeof state !== 'undefined' && state ? state.qualityPref : 'standard');
  }

  // ── 状态与存储 ─────────────────────────────────────────
  const ui = {
    tab: 'wizard',
    libraryView: 'likes',
    filter: 'all',
    query: '',
    hideInvalid: false,
    categoryFilter: null,
    selected: new Set(),
    joinKeys: null,
    editKeys: null,
    editBig: null,
    editTags: [],
    pickerCat: null,
    sheet: null,
    preview: null,
    syncing: false,
    syncMessage: '',
    writing: false,
    writeMessage: '',
    writeContext: null,
    wizardTargetScheme: null,
    wizardMergeMode: false,
    wizardMergeSel: new Set(),
    wizardMergeDraft: null,
    wizardArtistQuery: '',
    wizardExcludeArtistQuery: '',
    promptCb: null,
    actionBusy: false,
    actionMessage: '',
    actionCb: null,
    actionCancelable: true,
    playlistSel: null,
    playlistDetail: null,
    playlistLoading: false,
    playlistAddMode: false,
    playlistPickQuery: '',
    playlistDetailQuery: '',
    playlistPickBig: '',
    playlistPickSmall: '',
    playlistPickSet: null,
    playlistTrackSel: new Set(),
    playlistLoadError: '',
    playlistReturnTab: null,
    plSelMode: false,
    plPick: new Set(),
    plMerge: null,
    plMergeTargetId: '',
    plMergeDelSrc: false,
    plMergeName: '',
    plQuery: '',
    plView: 'grid',
    taxDraft: null,
    taxRenames: [],
    taxSel: null,
    taxDirty: false,
    taxQuery: '',
    taxCollapsed: {},
    taxUndo: [],
    taxLog: [],
    unlikedPick: new Set(),
    unlikedQuery: '',
    transferFrom: 'netease',
    transferStage: 'pick',
    transferPick: new Set(),
    transferTask: null,
    transferCandidates: [],
    transferTargetId: '',
    transferResult: null
  };
  let confirmCallback = null;
  let confirmExtraCallback = null;
  let pendingImport = null;
  let startupPruned = 0;
  let startupAutoRan = 0;
  // 存储状态必须先于 loadState() 初始化：启动迁移可能立刻调用 saveState()
  let storageLastError = '';
  let storageToastAt = 0;
  let state = loadState();
  // v0.3.0 迁移：旧版里已不是“未分类”的标签视为手动分类，其余按桌面 v3 规则自动分类
  (function migrateV3() {
    let changed = false;
    function ensureManualFlags(rows) {
      (rows || []).forEach(function (r) {
        if (typeof r.manual !== 'boolean') {
          r.manual = !isUnclassified(r);
          r.source = r.manual ? 'manual' : 'rule';
          changed = true;
        }
      });
    }
    function resetLegacyLabels(rows) {
      if (!window.MSClassifier || !window.MSClassifier.isJapaneseArtist) return;
      // 先让分类器建好艺人规则索引，下面才能判断歌手的自有类目
      try { window.MSClassifier.classify({ title: '', artist: '' }, state.taxonomy); } catch (e) {}
      const legacyPopRnb = /林俊杰|陈奕迅|李荣浩|单依纯|张靓颖/;
      const titleOverrideSmall = /^(古风|国风流行|民族与传统|戏曲)$/;
      (rows || []).forEach(function (r) {
        if (!r || !r.manual) return;
        let jp = false;
        try { jp = window.MSClassifier.isJapaneseArtist(r.artist); } catch (e) {}
        const p = primaryLabel(r);
        const wrongRnb = legacyPopRnb.test(String(r.artist || '')) && p && p.small === 'R&B 与 Soul';
        // v0.5.16：已收录歌手被旧歌名规则带进古风/国风等非歌手类目的标签，一次性放开按歌手重算
        let titleOverrodeArtist = false;
        if (p && titleOverrideSmall.test(String(p.small || ''))) {
          let prof = null;
          try { prof = window.MSClassifier.getArtistProfile(r.artist); } catch (e) {}
          if (prof && prof.categoryKeys && prof.categoryKeys.length) {
            const own = prof.categoryKeys.indexOf(p.big + '\u0001' + p.small) >= 0;
            if (!own) titleOverrodeArtist = true;
          }
        }
        // 只放开旧版误标的标签：日本艺人进国风、华语流行歌手进 R&B、歌手自有类目被歌名规则覆盖；
        // 其他手动分类保持锁定。
        if ((jp && p && p.big === '国风与民族') || wrongRnb || titleOverrodeArtist) r.manual = false;
      });
    }
    const needVersionReset = state.autoClassifyVersion !== AUTO_CLASSIFY_VERSION;
    if (state.profiles && typeof state.profiles === 'object') {
      Object.keys(state.profiles).forEach(function (k) {
        const slice = state.profiles[k];
        const rows = slice && Array.isArray(slice.likes) ? slice.likes : [];
        ensureManualFlags(rows);
        if (needVersionReset) {
          // v0.5.15：所有平台/账号配置一起按新分类规则重算，不只当前激活的配置
          resetLegacyLabels(rows);
          startupAutoRan += runAutoClassify(rows);
        }
      });
    }
    ensureManualFlags(state.likes);
    if (needVersionReset) {
      resetLegacyLabels(state.likes);
      startupAutoRan += runAutoClassify(state.likes);
      state.autoClassifyVersion = AUTO_CLASSIFY_VERSION;
      changed = true;
    }
    if (changed) saveState();
  })();
  if (startupPruned > 0) saveState();
  // 旧版数据迁移为 schema 3 后立即落盘，避免未操作就退出导致每次启动重复迁移
  (function ensureSchemaSaved() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
      if (raw && raw.schema !== 4) saveState();
    } catch (e) {}
  })();

  const PERIODS = [
    { id: '2020s', label: '2020 年代', from: 2020, to: 2029 },
    { id: '2010s', label: '2010 年代', from: 2010, to: 2019 },
    { id: '2000s', label: '2000 年代', from: 2000, to: 2009 },
    { id: '1990s', label: '1990 年代', from: 1990, to: 1999 },
    { id: '1980s', label: '1980 年代', from: 1980, to: 1989 },
    { id: 'pre1980', label: '1980 前', from: 1900, to: 1979 },
    { id: 'unknown', label: '年份未知', from: null, to: null }
  ];
  const WIZARD_STEPS = ['登录', '同步', '分类与筛选', '方案与命名', '预览与同步', '核对与维护'];
  function emptyFilter() {
    return { bigs: [], smalls: [], artists: [], excludeArtists: [], periods: [], customFrom: '', customTo: '' };
  }
  function normalizeFilter(f) {
    const src = f && typeof f === 'object' ? f : {};
    function arr(v) { return Array.isArray(v) ? v.map(function (x) { return String(x || '').trim(); }).filter(Boolean) : []; }
    const out = emptyFilter();
    out.bigs = arr(src.bigs);
    out.smalls = arr(src.smalls);
    out.artists = arr(src.artists);
    out.excludeArtists = arr(src.excludeArtists).filter(function (x, i, a) { return a.indexOf(x) === i; });
    out.periods = arr(src.periods).filter(function (id) { return PERIODS.some(function (p) { return p.id === id; }); });
    out.customFrom = String(src.customFrom || '').replace(/[^0-9]/g, '').slice(0, 4);
    out.customTo = String(src.customTo || '').replace(/[^0-9]/g, '').slice(0, 4);
    return out;
  }
  function defaultWizard() {
    return { step: 0, filter: emptyFilter(), schemes: [], lastResult: null, lastVerify: null };
  }
  function normalizeWizard(raw) {
    const src = raw && typeof raw === 'object' ? raw : {};
    const w = defaultWizard();
    const st = parseInt(src.step, 10);
    w.step = isFinite(st) ? Math.max(0, Math.min(5, st)) : 0;
    w.filter = normalizeFilter(src.filter);
    if (Array.isArray(src.schemes)) {
      w.schemes = src.schemes.filter(function (sc) { return sc && typeof sc === 'object'; }).slice(0, 60).map(function (sc, i) {
        const t = sc.target && typeof sc.target === 'object' ? sc.target : {};
        const type = ['new', 'existing', 'skip'].indexOf(t.type) >= 0 ? t.type : 'new';
        const out = {
          id: String(sc.id || ('wz' + i)),
          name: String(sc.name || ('歌单方案 ' + (i + 1))),
          source: String(sc.source || 'filter'),
          filter: normalizeFilter(sc.filter),
          target: { type: type, playlistId: String(t.playlistId || ''), playlistName: String(t.playlistName || '') }
        };
        if (Array.isArray(sc.mergeFilters) && sc.mergeFilters.length) {
          out.mergeFilters = sc.mergeFilters.slice(0, 60).map(function (f) { return normalizeFilter(f); });
          out.mergedFrom = Array.isArray(sc.mergedFrom) ? sc.mergedFrom.slice(0, 60).map(function (x) { return String(x || ''); }) : [];
        }
        return out;
      });
    }
    w.lastResult = src.lastResult && typeof src.lastResult === 'object' ? src.lastResult : null;
    w.lastVerify = src.lastVerify && typeof src.lastVerify === 'object' ? src.lastVerify : null;
    return w;
  }
  function normalizeSnapshots(raw) {
    if (!Array.isArray(raw)) return [];
    return raw.filter(function (x) { return x && typeof x === 'object' && Array.isArray(x.likes); }).slice(-SNAPSHOT_LIMIT).map(function (x) {
      return {
        id: String(x.id || ('snap' + x.time)),
        time: Number(x.time) || 0,
        label: String(x.label || '本地快照'),
        likes: x.likes,
        taxonomy: Array.isArray(x.taxonomy) ? x.taxonomy : null,
        playlists: Array.isArray(x.playlists) ? x.playlists : [],
        mapping: x.mapping && typeof x.mapping === 'object' ? x.mapping : {}
      };
    });
  }
  function normalizeUnliked(raw) {
    if (!Array.isArray(raw)) return [];
    return raw.filter(function (x) { return x && typeof x === 'object' && x.song && x.song.songId; }).slice(-200);
  }

  function storageErrorMessage(err) {
    if (!err) return '未知错误';
    if (err.name === 'QuotaExceededError' || err.code === 22 || err.code === 1014 || /quota/i.test(String(err.message || ''))) return '空间不足';
    return String(err.message || err.name || '写入失败').slice(0, 80);
  }
  function storagePayload(profiles) {
    const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
    return {
      schema: 4,
      activePlatform: active,
      accountIds: state.accountIds,
      profiles: profiles,
      taxonomy: state.taxonomy,
      themePref: state.themePref,
      qualityPref: normalizeQuality(state.qualityPref),
      playMode: normalizePlayMode(state.playMode),
      shuffle: normalizePlayMode(state.playMode) === PLAY_MODE_RANDOM,
      dynamicColor: state.dynamicColor,
      mixWithOthers: !!state.mixWithOthers,
      netease: state.netease || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false },
      qq: state.qq || defaultQqMeta(),
      artistLookup: state.artistLookup && typeof state.artistLookup === 'object' ? state.artistLookup : {},
      autoClassifyVersion: state.autoClassifyVersion || AUTO_CLASSIFY_VERSION,
      pendingTransferLink: state.pendingTransferLink || null,
      lastTransferAudit: state.lastTransferAudit || null
    };
  }
  function saveState() {
    const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
    if (!state.profiles || typeof state.profiles !== 'object') state.profiles = {};
    if (!state.accountIds || typeof state.accountIds !== 'object') state.accountIds = { netease: '', qq: '' };
    // 只持久化 profiles，不再把当前账号切片同时写到顶层，避免数据重复占用 localStorage 配额
    state.profiles[profileKey(active, state.accountIds[active] || '')] = profileSliceFromState();
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(storagePayload(state.profiles)));
      storageLastError = '';
      return true;
    } catch (e) {
      storageLastError = storageErrorMessage(e);
    }
    // 空间不足时优先丢弃本地快照再重试，保证当前修改尽量落盘
    const slimProfiles = {};
    let droppedSnapshots = false;
    Object.keys(state.profiles || {}).forEach(function (k) {
      const p = state.profiles[k] && typeof state.profiles[k] === 'object' ? state.profiles[k] : {};
      const snaps = Array.isArray(p.snapshots) ? p.snapshots : [];
      if (snaps.length) droppedSnapshots = true;
      slimProfiles[k] = Object.assign({}, p, { snapshots: [] });
    });
    if (droppedSnapshots) {
      if (Array.isArray(state.snapshots) && state.snapshots.length) droppedSnapshots = true;
      state.snapshots = [];
      Object.keys(slimProfiles).forEach(function (k) { slimProfiles[k].snapshots = []; });
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(storagePayload(slimProfiles)));
        storageLastError = '';
        const now = Date.now();
        if (now - storageToastAt > 3000) {
          storageToastAt = now;
          showToast('本地存储空间紧张，已清理旧快照以保存当前修改');
        }
        return true;
      } catch (e2) {
        storageLastError = storageErrorMessage(e2);
      }
    }
    const now = Date.now();
    if (now - storageToastAt > 3000) {
      storageToastAt = now;
      showToast('本地存储空间不足，刚才的修改未保存。请先导出完整备份并清理数据');
    }
    return false;
  }
  function storageUsageText() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY) || '';
      const kb = Math.max(0, Math.round(raw.length * 2 / 1024));
      if (storageLastError) return '上次保存失败：' + storageLastError + ' · 已用约 ' + kb + ' KB';
      return '已用约 ' + kb + ' KB · 快照最多保留 ' + SNAPSHOT_LIMIT + ' 个';
    } catch (e) {
      return storageLastError ? '上次保存失败：' + storageLastError : '本地存储不可用';
    }
  }

  function ensureTaxonomy(tax) {
    let arr = Array.isArray(tax) ? tax.map(function (b) {
      return { name: String(b && b.name || '').trim(), children: Array.isArray(b && b.children) ? b.children.map(function (c) { return String(c || '').trim(); }).filter(Boolean) : [] };
    }).filter(function (b) { return b.name; }) : [];
    if (!arr.length) arr = clone(TAXONOMY_DEFAULT);
    let seen = {};
    arr = arr.filter(function (b) { if (seen[b.name]) return false; seen[b.name] = true; return true; });
    let other = arr.find(function (b) { return b.name === UNCLS_BIG; });
    if (!other) { other = { name: UNCLS_BIG, children: ['其他风格', UNCLS_SMALL] }; arr.push(other); }
    if (other.children.indexOf(UNCLS_SMALL) < 0) other.children.push(UNCLS_SMALL);
    return arr;
  }
  function findBigInTaxonomy(tax, small) {
    for (let i = 0; i < tax.length; i++) {
      if (tax[i].name === UNCLS_BIG) continue;
      if ((tax[i].children || []).indexOf(small) >= 0) return tax[i].name;
    }
    return null;
  }
  function normalizeImported(data) {
    if (!data || typeof data !== 'object' || !Array.isArray(data.likes)) throw new Error('不是有效的 MusicSorter 数据文件');
    const taxonomy = ensureTaxonomy(data.taxonomy);
    const likes = [];
    data.likes.forEach(function (r, i) {
      if (!r || typeof r !== 'object') return;
      const title = String(r.title != null ? r.title : (r.name != null ? r.name : (r['歌名'] != null ? r['歌名'] : ''))).trim();
      if (!title) return;
      const artist = String(r.artist != null ? r.artist : (r['歌手'] != null ? r['歌手'] : '')).trim();
      const album = String(r.album != null ? r.album : (r['专辑'] != null ? r['专辑'] : '')).trim();
      let labels = [];
      if (Array.isArray(r.labels)) {
        r.labels.forEach(function (l) {
          if (typeof l === 'string' && l.trim()) {
            const s = l.trim();
            labels.push({ big: findBigInTaxonomy(taxonomy, s) || UNCLS_BIG, small: s });
          } else if (l && l.small) {
            labels.push({ big: String(l.big || findBigInTaxonomy(taxonomy, String(l.small)) || UNCLS_BIG), small: String(l.small) });
          }
        });
      }
      if (!labels.length) labels.push({ big: UNCLS_BIG, small: UNCLS_SMALL });
      const pendingRaw = r.pending != null ? r.pending : r['待复核'];
      const allUncls = labels.every(function (l) { return l && l.big === UNCLS_BIG; });
      let manual;
      if (typeof r.manual === 'boolean') manual = r.manual;
      else if (r.source === 'manual' || r['标签来源'] === 'manual' || r['标签来源'] === '手动') manual = true;
      else if (r['标签来源'] === 'rule' || r['标签来源'] === '规则' || r.source === 'rule') manual = false;
      else manual = false; // 旧版已分类标签在启动迁移时按非“未分类”视为手动；导入文件需显式标记
      likes.push({
        key: String(r.key || (title + '|' + artist)),
        title: title,
        artist: artist || '未知歌手',
        album: album,
        year: r.year != null ? r.year : (r['发行时间'] != null ? r['发行时间'] : ''),
        labels: labels,
        pending: pendingRaw === true || pendingRaw === '是' || pendingRaw === 1 || pendingRaw === 'true',
        songId: r.songId != null ? String(r.songId).trim() : (r.song_id != null ? String(r.song_id).trim() : ''),
        mid: r.mid != null ? String(r.mid).trim() : '',
        songType: Number.isFinite(Number(r.songType != null ? r.songType : r.song_type)) ? Number(r.songType != null ? r.songType : r.song_type) : 0,
        manual: manual,
        source: manual ? 'manual' : (r.source === 'llm' || r['标签来源'] === 'LLM' ? 'llm' : 'rule'),
        confidence: Number(r.confidence) || 0,
        _allUncls: allUncls
      });
    });
    const playlists = (Array.isArray(data.playlists) ? data.playlists : []).filter(function (p) { return p && p.name; }).map(function (p, i) {
      const cache = PlaylistCache.normalizeCacheFields(p);
      const tracks = cache.tracks;
      const trackIds = cache.trackIds;
      const count = Number.isFinite(Number(p.count)) ? Number(p.count) : Math.max(tracks.length, trackIds.length);
      const songlistIdRaw = p.songlistId != null ? p.songlistId : (p.songlist_id != null ? p.songlist_id : p.tid);
      const songlistId = songlistIdRaw != null && String(songlistIdRaw).trim() ? String(songlistIdRaw).trim() : '';
      return { id: String(p.id || ('pl_' + i)), name: String(p.name), count: count, tracks: tracks, trackIds: trackIds, specialType: Number(p.specialType || 0), subscribed: !!p.subscribed, songlistId: songlistId, detailTracks: cache.detailTracks, detailFetchedAt: cache.detailFetchedAt, detailLoaded: cache.detailLoaded };
    });
    const mapping = {};
    if (data.mapping && typeof data.mapping === 'object') {
      Object.keys(data.mapping).forEach(function (k) {
        const v = data.mapping[k];
        if (v === SKIP) mapping[k] = SKIP;
        else if (v && typeof v === 'object' && v.playlistId) mapping[k] = { playlistId: String(v.playlistId), playlistName: String(v.playlistName || '原歌单'), songlistId: v.songlistId != null ? String(v.songlistId) : '' };
        else if (typeof v === 'string' && v) mapping[k] = { playlistId: v, playlistName: '已保存歌单' };
      });
    }
    const lastPlan = data.lastPlan && typeof data.lastPlan === 'object' && data.lastPlan.stats ? data.lastPlan : null;
    return { likes: likes, taxonomy: taxonomy, playlists: playlists, mapping: mapping, lastPlan: lastPlan };
  }
  function normalizeNeteaseMeta(raw) {
    const n = raw && typeof raw === 'object' ? raw : {};
    return {
      loggedIn: !!n.loggedIn,
      nickname: n.loggedIn ? String(n.nickname || '网易云用户') : '',
      userId: n.loggedIn ? String(n.userId || '') : '',
      lastSyncAt: Number(n.lastSyncAt) || 0,
      vip: !!(n.loggedIn && n.vip)
    };
  }
  function pruneInvalidMappings(playlists, mapping) {
    const list = Array.isArray(playlists) ? playlists : [];
    const src = mapping && typeof mapping === 'object' ? mapping : {};
    if (!list.length) return { mapping: src, removed: 0 };
    const ids = new Set(list.map(function (p) { return String(p && p.id); }));
    const clean = {};
    let removed = 0;
    Object.keys(src).forEach(function (cat) {
      const v = src[cat];
      if (v === SKIP) { clean[cat] = SKIP; return; }
      if (v && typeof v === 'object' && v.playlistId) {
        const id = String(v.playlistId);
        if (ids.has(id)) clean[cat] = { playlistId: id, playlistName: String(v.playlistName || '原歌单') };
        else removed++;
      }
    });
    return { mapping: clean, removed: removed };
  }
  function normalizeProfileFromRaw(rawObj, tax) {
    const src = rawObj && typeof rawObj === 'object' ? rawObj : {};
    const rawLikes = Array.isArray(src.likes) ? src.likes : [];
    const norm = normalizeImported({
      likes: rawLikes,
      taxonomy: tax,
      playlists: Array.isArray(src.playlists) ? src.playlists : [],
      mapping: src.mapping && typeof src.mapping === 'object' ? src.mapping : {},
      lastPlan: src.lastPlan && typeof src.lastPlan === 'object' ? src.lastPlan : null
    });
    const pruned = pruneInvalidMappings(norm.playlists, norm.mapping);
    startupPruned += pruned.removed;
    norm.mapping = pruned.mapping;
    // 旧版本（无 manual 字段）里已分类的歌曲视为用户手动分类，避免升级后被规则覆盖
    norm.likes.forEach(function (r) {
      const rawRow = rawLikes.find(function (x) {
        if (!x) return false;
        const k = String(x.key || (((x.title || x.name || '') + '|' + (x.artist || '')))).trim();
        return k === r.key;
      });
      if (!rawRow || typeof rawRow.manual !== 'boolean') {
        if (!r._allUncls) { r.manual = true; r.source = 'manual'; }
      }
      delete r._allUncls;
    });
    return {
      likes: norm.likes,
      playlists: norm.playlists,
      mapping: norm.mapping,
      lastPlan: norm.lastPlan,
      wizard: normalizeWizard(src.wizard),
      snapshots: normalizeSnapshots(src.snapshots),
      unlikedHistory: normalizeUnliked(src.unlikedHistory)
    };
  }
  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const data = JSON.parse(raw);
        if (data && (Array.isArray(data.likes) || (data.profiles && typeof data.profiles === 'object'))) {
          const taxonomy = ensureTaxonomy(data.taxonomy);
          const active = data.activePlatform === 'qq' ? 'qq' : 'netease';
          const neteaseMeta = normalizeNeteaseMeta(data.netease);
          const qqMeta = normalizeQqMeta(data.qq || (data.qqMeta));
          const storedIds = data.accountIds && typeof data.accountIds === 'object' ? data.accountIds : {};
          const accountIds = {
            netease: storedIds.netease != null ? String(storedIds.netease || '') : (neteaseMeta.loggedIn ? neteaseMeta.userId : ''),
            qq: storedIds.qq != null ? String(storedIds.qq || '') : (qqMeta.loggedIn ? qqMeta.userId : '')
          };
          const profiles = {};
          if (data.profiles && typeof data.profiles === 'object') {
            Object.keys(data.profiles).forEach(function (k) {
              const rawSlice = data.profiles[k];
              if (!rawSlice || typeof rawSlice !== 'object') return;
              let key = '';
              if (k === 'netease' || k === 'qq') key = profileKey(k, accountIds[k] || '');
              else if (/^(netease|qq):/.test(k)) key = k;
              else return;
              profiles[key] = normalizeProfileFromRaw(rawSlice, taxonomy);
            });
          } else {
            profiles[profileKey('netease', accountIds.netease || '')] = normalizeProfileFromRaw(data, taxonomy);
          }
          const activeKey = profileKey(active, accountIds[active] || '');
          if (!profiles[activeKey]) profiles[activeKey] = emptyProfileSlice();
          const chosen = profiles[activeKey];
          // v0.5.14：旧版默认固定浅色，升级后一次性恢复为跟随系统
          const legacyTheme = !(Number(data.schema) >= 4);
          const savedPref = ['system', 'light', 'dark'].indexOf(data.themePref) >= 0 ? data.themePref : 'system';
          return {
            schema: 4,
            activePlatform: active,
            accountIds: accountIds,
            profiles: profiles,
            likes: chosen.likes,
            taxonomy: taxonomy,
            playlists: chosen.playlists,
            mapping: chosen.mapping,
            themePref: legacyTheme ? 'system' : savedPref,
            qualityPref: normalizeQuality(data.qualityPref),
            playMode: normalizePlayMode(data.playMode != null ? data.playMode : (data.shuffle ? 'random' : 'order')),
            dynamicColor: !!data.dynamicColor,
            mixWithOthers: !!data.mixWithOthers,
            lastPlan: chosen.lastPlan,
            netease: neteaseMeta,
            qq: qqMeta,
            wizard: chosen.wizard,
            snapshots: chosen.snapshots,
            unlikedHistory: chosen.unlikedHistory,
            artistLookup: data.artistLookup && typeof data.artistLookup === 'object' ? data.artistLookup : {},
            autoClassifyVersion: Number(data.autoClassifyVersion) || 0,
            pendingTransferLink: normalizePendingTransferLink(data.pendingTransferLink),
            lastTransferAudit: normalizeTransferAudit(data.lastTransferAudit)
          };
        }
      }
    } catch (e) {}
    return makeDemo();
  }

  // ── 分类与映射逻辑 ─────────────────────────────────────
  function isUnclassified(row) {
    const labels = Array.isArray(row.labels) ? row.labels : [];
    if (!labels.length) return true;
    return labels.every(function (l) { return l && l.big === UNCLS_BIG; });
  }
  function primaryLabel(row) {
    const labels = Array.isArray(row.labels) ? row.labels : [];
    for (let i = 0; i < labels.length; i++) {
      if (labels[i] && labels[i].big !== UNCLS_BIG) return labels[i];
    }
    return { big: UNCLS_BIG, small: UNCLS_SMALL };
  }
  function tagNames(row) {
    if (isUnclassified(row)) return [UNCLS_SMALL];
    const out = [];
    (row.labels || []).forEach(function (l) {
      if (l && l.small && l.big !== UNCLS_BIG && out.indexOf(l.small) < 0) out.push(l.small);
    });
    return out.length ? out : [UNCLS_SMALL];
  }
  // v3 规则自动分类：只覆盖非手动歌曲
  function runAutoClassify(rows) {
    if (!window.MSClassifier || !Array.isArray(rows)) return 0;
    let count = 0;
    rows.forEach(function (row) {
      if (!row || row.manual === true) return;
      const cached = originalLookupForRow(row);
      if (cached && cached.a) row.originalArtist = cached.a;
      else delete row.originalArtist;
      let res;
      try { res = window.MSClassifier.classify(row, state.taxonomy); } catch (e) { return; }
      if (!res || !Array.isArray(res.labels) || !res.labels.length) return;
      row.labels = res.labels.map(function (l) {
        if (l && l.big === '其他' && l.small === '未分类 / 待定') return { big: UNCLS_BIG, small: UNCLS_SMALL };
        return { big: l.big, small: l.small };
      });
      row.confidence = Number(res.confidence) || 0;
      row.pending = !!res.pending || !!res.review;
      row.source = 'rule';
      row.manual = false;
      row.matchedArtist = res.matchedArtist || '';
      row.needOriginalLookup = !!res.needsOriginalLookup && !(cached && cached.done);
      count++;
    });
    return count;
  }

  // ── v0.5.16：未知歌手 / 二创 DJ 的原唱歌手反查 ─────────────
  const ORIGINAL_LOOKUP_TTL = 7 * 24 * 60 * 60 * 1000;
  function lookupKeyFor(row) {
    return String(row && row.title || '').trim().toLowerCase() + '\u0001' + String(row && row.artist || '').trim().toLowerCase();
  }
  function originalLookupForRow(row) {
    if (!state.artistLookup || typeof state.artistLookup !== 'object') state.artistLookup = {};
    const key = lookupKeyFor(row);
    const hit = state.artistLookup[key];
    if (!hit) return null;
    const age = Date.now() - Number(hit.t || 0);
    if (!hit.a && age > ORIGINAL_LOOKUP_TTL) return null;
    return { a: String(hit.a || ''), done: true, hit: hit };
  }
  const originalLookupQueue = [];
  const originalLookupState = { active: false, pending: {}, current: null, timer: null, saveTimer: null, seq: 0, updated: 0, processed: 0 };

  function scheduleOriginalArtistLookup() {
    if (!bridge || typeof bridge.lookupOriginalArtist !== 'function' || !window.MSClassifier) return;
    if (!state.artistLookup || typeof state.artistLookup !== 'object') state.artistLookup = {};
    const seen = {};
    function addRows(rows) {
      (rows || []).forEach(function (r) {
        if (!r || r.manual === true || !String(r.title || '').trim() || !String(r.artist || '').trim()) return;
        if (r.originalArtist) return;
        const key = lookupKeyFor(r);
        if (!key || seen[key] || originalLookupState.pending[key]) return;
        const cached = state.artistLookup[key];
        if (cached) {
          const age = Date.now() - Number(cached.t || 0);
          if (cached.a || age <= ORIGINAL_LOOKUP_TTL) return; // 已有有效缓存（含 7 天内的失败缓存）
        }
        let need = false;
        try { need = window.MSClassifier.needsOriginalLookup(r); } catch (e) {}
        if (!need) return;
        seen[key] = true;
        setLookupInFlight(r, key);
      });
    }
    function setLookupInFlight(r, key) {
      const query = window.MSClassifier.cleanTitleForLookup(r.title) || String(r.title || '').trim();
      if (!query) return;
      originalLookupState.pending[key] = true;
      originalLookupQueue.push({ key: key, title: String(r.title || ''), artist: String(r.artist || ''), query: query });
    }
    if (state.profiles && typeof state.profiles === 'object') {
      Object.keys(state.profiles).forEach(function (k) {
        const slice = state.profiles[k];
        addRows(slice && slice.likes);
      });
    }
    addRows(state.likes);
    if (!originalLookupQueue.length || originalLookupState.active) return;
    pumpOriginalLookupQueue();
  }

  function pumpOriginalLookupQueue() {
    if (originalLookupState.active) return;
    if (!originalLookupQueue.length) {
      if (originalLookupState.saveTimer) { clearTimeout(originalLookupState.saveTimer); originalLookupState.saveTimer = null; }
      if (originalLookupState.updated > 0) {
        try { saveState(); render(); } catch (e) {}
        try { showToast('已按原唱歌手补全 ' + originalLookupState.updated + ' 首分类'); } catch (e) {}
      }
      originalLookupState.updated = 0;
      return;
    }
    if (!bridge || typeof bridge.lookupOriginalArtist !== 'function') return;
    const item = originalLookupQueue.shift();
    if (!item) return;
    originalLookupState.active = true;
    originalLookupState.pending[item.key] = true;
    const rid = 'orig_' + (++originalLookupState.seq);
    originalLookupState.current = { rid: rid, item: item };
    try {
      bridge.lookupOriginalArtist(JSON.stringify({ requestId: rid, query: item.query, title: item.title, artist: item.artist }));
    } catch (e) {
      originalLookupState.active = false;
      originalLookupState.current = null;
      delete originalLookupState.pending[item.key];
      setTimeout(pumpOriginalLookupQueue, 1500);
      return;
    }
    clearTimeout(originalLookupState.timer);
    originalLookupState.timer = setTimeout(function () {
      if (originalLookupState.current && originalLookupState.current.rid === rid) finishOriginalLookup(rid, null);
    }, 15000);
  }

  function finishOriginalLookup(requestId, payload) {
    const cur = originalLookupState.current;
    if (!cur || cur.rid !== requestId) return;
    clearTimeout(originalLookupState.timer);
    originalLookupState.current = null;
    originalLookupState.active = false;
    delete originalLookupState.pending[cur.item.key];
    let hit = null;
    if (payload && payload.ok && Array.isArray(payload.candidates)) {
      try { hit = window.MSClassifier.pickOriginalArtist(payload.candidates, cur.item.title, cur.item.artist); } catch (e) {}
    }
    if (!state.artistLookup || typeof state.artistLookup !== 'object') state.artistLookup = {};
    state.artistLookup[cur.item.key] = {
      a: hit ? hit.originalArtist : '',
      title: hit ? hit.title : '',
      source: hit ? hit.source : 'none',
      t: Date.now()
    };
    let changed = 0;
    if (state.profiles && typeof state.profiles === 'object') {
      Object.keys(state.profiles).forEach(function (k) {
        const slice = state.profiles[k];
        const rows = slice && Array.isArray(slice.likes) ? slice.likes : [];
        rows.forEach(function (r) {
          if (r && r.manual !== true && lookupKeyFor(r) === cur.item.key) changed += runAutoClassify([r]);
        });
      });
    }
    originalLookupState.processed++;
    originalLookupState.updated += changed;
    if (changed) {
      // 补全过程中只更新数据并低频落盘，不整页重绘；队列跑完后统一刷新一次，避免列表一下一下闪烁
      if (!originalLookupState.saveTimer) {
        originalLookupState.saveTimer = setTimeout(function () {
          originalLookupState.saveTimer = null;
          try { saveState(); } catch (e) {}
        }, 1800);
      }
    }
    setTimeout(pumpOriginalLookupQueue, 260);
  }
  window.__onOriginalArtist = function (raw) {
    let payload;
    try { payload = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) { return; }
    if (!payload || !payload.requestId) return;
    finishOriginalLookup(payload.requestId, payload);
  };
  function isEditablePlaylist(pl) {
    if (!pl) return false;
    if (Number(pl.specialType || 0) !== 0 || pl.subscribed) return false;
    if (String(pl.name || '').indexOf('喜欢的音乐') >= 0) return false;
    return true;
  }
  function rowYear(row) {
    const m = String(row && row.year != null ? row.year : '').match(/(19|20)\d{2}/);
    if (!m) return null;
    const y = parseInt(m[0], 10);
    return y >= 1900 && y <= 2100 ? y : null;
  }
  function rowPrimaryArtist(row) {
    const raw = String(row && row.artist || '').trim();
    if (!raw) return '未知歌手';
    const parts = raw.split(/\s*[/、&,，;；]\s*/).map(function (x) { return x.trim(); }).filter(Boolean);
    return parts[0] || raw;
  }
  function pushSnapshot(label) {
    try {
      const snap = {
        id: 'snap' + Date.now(),
        time: Date.now(),
        label: label || '本地快照',
        likes: clone(state.likes),
        taxonomy: clone(state.taxonomy || TAXONOMY_DEFAULT),
        playlists: clone(state.playlists),
        mapping: clone(state.mapping || {})
      };
      state.snapshots = Array.isArray(state.snapshots) ? state.snapshots : [];
      state.snapshots.push(snap);
      if (state.snapshots.length > SNAPSHOT_LIMIT) state.snapshots = state.snapshots.slice(-SNAPSHOT_LIMIT);
      saveState();
    } catch (e) {}
  }

  function realTaxonomy() {
    return state.taxonomy.filter(function (b) { return b.name !== UNCLS_BIG; });
  }
  function findBigOfSmall(small) {
    const tax = state.taxonomy;
    for (let i = 0; i < tax.length; i++) {
      if (tax[i].name !== UNCLS_BIG && (tax[i].children || []).indexOf(small) >= 0) return tax[i].name;
    }
    return null;
  }
  // v0.4.5 分类配色：一个大类对应一组柔和色，界面不再全是蓝色
  function toneClassForBig(big) {
    const s = String(big || '');
    if (/流行|Pop/i.test(s)) return 'tone-pop';
    if (/摇滚|Rock/i.test(s)) return 'tone-rock';
    if (/民谣|Folk/i.test(s)) return 'tone-folk';
    if (/电子|Electronic/i.test(s)) return 'tone-electronic';
    if (/说唱|R&B|Hip/i.test(s)) return 'tone-rap';
    if (/纯音乐|古典|OST/i.test(s)) return 'tone-classical';
    if (/国风|民族/i.test(s)) return 'tone-guofeng';
    if (/爵士|蓝调|Jazz/i.test(s)) return 'tone-jazz';
    return 'tone-neutral';
  }
  function toneClassForSmall(small) {
    if (!small) return 'tone-neutral';
    const big = findBigOfSmall(small);
    return toneClassForBig(big || small);
  }
  function playlistCoverTone(pl) {
    if (!pl) return 'tone-pop';
    const tax = state.taxonomy || [];
    for (let i = 0; i < tax.length; i++) {
      if ((tax[i].children || []).indexOf(pl.name) >= 0) return toneClassForBig(tax[i].name);
    }
    const tones = ['tone-pop', 'tone-rock', 'tone-folk', 'tone-electronic', 'tone-rap', 'tone-classical', 'tone-guofeng', 'tone-jazz'];
    const text = String(pl.name || '') + '#' + String(pl.id || '');
    let h = 0;
    for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0;
    return tones[h % tones.length];
  }
  function resolveMapping(cat) {
    const saved = state.mapping[cat];
    if (saved === SKIP) return { status: 'skipped', target: null };
    if (saved && typeof saved === 'object') {
      const pl = state.playlists.find(function (p) { return p.id === saved.playlistId; });
      if (!pl) return { status: 'invalid', target: null, invalidName: saved.playlistName || '原歌单' };
      return { status: 'mapped', target: pl };
    }
    const same = state.playlists.find(function (p) { return p.name === cat; });
    if (same) return { status: 'auto', target: same };
    return { status: 'unmapped', target: null };
  }
  function joinSourceRows() {
    if (ui.joinKeys && ui.joinKeys.length) {
      const set = new Set(ui.joinKeys);
      return state.likes.filter(function (r) { return set.has(r.key) && !playlistAddBlockedSong(r); });
    }
    return state.likes.filter(function (r) { return !playlistAddBlockedSong(r); });
  }
  function buildGroups() {
    const source = joinSourceRows();
    const map = new Map();
    source.forEach(function (row) {
      if (isUnclassified(row)) return;
      const main = primaryLabel(row);
      const cat = main.small;
      if (!map.has(cat)) map.set(cat, { category: cat, big: main.big, rows: [] });
      map.get(cat).rows.push(row);
    });
    const tax = realTaxonomy();
    function orderOf(g) {
      let bi = tax.findIndex(function (b) { return b.name === g.big; });
      if (bi < 0) bi = 99;
      let si = (tax[bi] && tax[bi].children || []).indexOf(g.category);
      if (si < 0) si = 99;
      return bi * 100 + si;
    }
    const groups = Array.from(map.values()).sort(function (a, b) { return orderOf(a) - orderOf(b) || a.category.localeCompare(b.category); });
    groups.forEach(function (g) {
      const res = resolveMapping(g.category);
      g.resolve = res;
      if (res.target) {
        const inPl = new Set(res.target.tracks || []);
        const plSongIds = new Set((res.target.trackIds || []).map(String));
        const isAlready = function (r) { return inPl.has(r.key) || !!(r.songId && plSongIds.has(String(r.songId))); };
        g.alreadyRows = g.rows.filter(isAlready);
        g.willAddRows = g.rows.filter(function (r) { return !isAlready(r); });
        g.status = g.willAddRows.length ? 'ready' : 'already';
      } else {
        g.alreadyRows = [];
        g.willAddRows = [];
        g.status = res.status; // invalid / unmapped / skipped
      }
    });
    return groups;
  }
  function computePreview(groups) {
    const source = joinSourceRows();
    const skippedUnclassified = source.filter(isUnclassified).length;
    let willAdd = 0, already = 0, skippedUnmapped = 0, skippedInvalid = 0, skippedByChoice = 0, mappedGroups = 0;
    const snapGroups = groups.map(function (g) {
      const snap = {
        category: g.category,
        big: g.big,
        status: g.status,
        resolve: {
          status: g.resolve.status,
          target: g.resolve.target ? { id: g.resolve.target.id, name: g.resolve.target.name, count: g.resolve.target.count } : null,
          invalidName: g.resolve.invalidName || ''
        },
        rows: g.rows.map(function (r) { return { key: r.key, title: r.title, artist: r.artist, songId: r.songId || '' }; }),
        willAddRows: g.willAddRows.map(function (r) { return { key: r.key, title: r.title, artist: r.artist, songId: r.songId || '' }; }),
        alreadyRows: g.alreadyRows.map(function (r) { return { key: r.key, title: r.title, artist: r.artist, songId: r.songId || '' }; })
      };
      if (g.status === 'ready') { willAdd += g.willAddRows.length; already += g.alreadyRows.length; mappedGroups++; }
      else if (g.status === 'already') { already += g.alreadyRows.length; mappedGroups++; }
      else if (g.status === 'unmapped') skippedUnmapped += g.rows.length;
      else if (g.status === 'invalid') skippedInvalid += g.rows.length;
      else if (g.status === 'skipped') skippedByChoice += g.rows.length;
      return snap;
    });
    const skipped = skippedUnclassified + skippedUnmapped + skippedInvalid + skippedByChoice;
    return {
      createdAt: Date.now(),
      groups: snapGroups,
      stats: {
        willAdd: willAdd,
        already: already,
        skipped: skipped,
        skippedUnclassified: skippedUnclassified,
        skippedUnmapped: skippedUnmapped,
        skippedInvalid: skippedInvalid,
        skippedByChoice: skippedByChoice,
        mappedGroups: mappedGroups,
        totalGroups: groups.length
      }
    };
  }

  // ── 主题、色彩与原生桥 ─────────────────────────────────
  let systemTheme = 'light';
  const insets = { top: 0, bottom: 0, ime: 0 };

  function currentSystemTheme() {
    if (bridge) {
      try { return bridge.getSystemTheme() === 'dark' ? 'dark' : 'light'; } catch (e) {}
    }
    try { return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; } catch (e) { return 'light'; }
  }
  function resolveTheme() {
    if (state.themePref === 'light' || state.themePref === 'dark') return state.themePref;
    systemTheme = currentSystemTheme();
    return systemTheme;
  }
  function isDynamicSupported() {
    if (!bridge) return false;
    try { return !!bridge.isDynamicColorSupported(); } catch (e) { return false; }
  }
  function hexToRgb(hex) {
    const m = /^#([0-9a-fA-F]{6})$/.exec(hex || '');
    if (!m) return null;
    const n = parseInt(m[1], 16);
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
  }
  function mixColor(a, b, t) {
    return { r: Math.round(a.r + (b.r - a.r) * t), g: Math.round(a.g + (b.g - a.g) * t), b: Math.round(a.b + (b.b - a.b) * t) };
  }
  function rgbHex(c) {
    function h(v) { return ('0' + Math.max(0, Math.min(255, v)).toString(16)).slice(-2); }
    return '#' + h(c.r) + h(c.g) + h(c.b);
  }
  function rgba(c, a) { return 'rgba(' + c.r + ', ' + c.g + ', ' + c.b + ', ' + a + ')'; }
  function applyAccent(resolved) {
    const root = document.documentElement;
    const clear = function () {
      ['--brand', '--brand-strong', '--brand-soft', '--brand-softer'].forEach(function (p) { root.style.removeProperty(p); });
    };
    if (!state.dynamicColor || !isDynamicSupported()) { clear(); return; }
    let hex = '';
    try { hex = bridge.getDynamicAccent() || ''; } catch (e) {}
    const base = hexToRgb(hex);
    if (!base) { clear(); return; }
    let main, strong, soft, softer;
    if (resolved === 'dark') {
      main = mixColor(base, { r: 255, g: 255, b: 255 }, 0.24);
      strong = mixColor(base, { r: 255, g: 255, b: 255 }, 0.40);
      soft = rgba(main, 0.19);
      softer = rgba(main, 0.11);
    } else {
      main = base;
      const lum = 0.2126 * base.r + 0.7152 * base.g + 0.0722 * base.b;
      if (lum > 188) main = mixColor(base, { r: 0, g: 0, b: 0 }, 0.18);
      strong = mixColor(main, { r: 0, g: 0, b: 0 }, 0.16);
      soft = rgba(main, 0.12);
      softer = rgba(main, 0.07);
    }
    root.style.setProperty('--brand', rgbHex(main));
    root.style.setProperty('--brand-strong', rgbHex(strong));
    root.style.setProperty('--brand-soft', soft);
    root.style.setProperty('--brand-softer', softer);
  }
  function applyTheme() {
    const resolved = resolveTheme();
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', resolved === 'dark' ? '#05070F' : '#EBF1FB');
    if (bridge) { try { bridge.setSystemBars(resolved); } catch (e) {} }
    applyAccent(resolved);
    const btn = qs('#theme-quick-btn');
    if (btn) {
      btn.innerHTML = icon(resolved === 'dark' ? 'sun' : 'moon');
      btn.setAttribute('aria-label', resolved === 'dark' ? '切换到浅色模式' : '切换到深色模式');
    }
  }
  function setThemePref(pref) {
    if (['system', 'light', 'dark'].indexOf(pref) < 0) return;
    state.themePref = pref;
    saveState();
    applyTheme();
    render();
    haptic();
  }
  function toggleTheme() {
    const resolved = resolveTheme();
    setThemePref(resolved === 'dark' ? 'light' : 'dark');
  }
  function toggleDynamicColor() {
    if (!isDynamicSupported()) {
      showToast('当前系统不支持跟随壁纸取色（需 Android 12+）');
      return;
    }
    state.dynamicColor = !state.dynamicColor;
    saveState();
    applyTheme();
    render();
    showToast(state.dynamicColor ? '已开启跟随壁纸取色' : '已恢复品牌蓝');
    haptic();
  }
  function syncNativeMixSetting() {
    if (!bridge || typeof bridge.setMixWithOthers !== 'function') return;
    try { bridge.setMixWithOthers(!!state.mixWithOthers); } catch (e) {}
  }
  function hasNativeAudio() {
    return !!(bridge
      && typeof bridge.nativeAudioLoad === 'function'
      && typeof bridge.nativeAudioPlay === 'function'
      && typeof bridge.nativeAudioPause === 'function'
      && typeof bridge.nativeAudioStop === 'function'
      && typeof bridge.nativeAudioSeekTo === 'function');
  }
  function toggleMixWithOthers() {
    state.mixWithOthers = !state.mixWithOthers;
    saveState();
    syncNativeMixSetting();
    render();
    showToast(state.mixWithOthers ? '已开启：可与其他应用同时播放' : '已关闭：播放时独占音频焦点');
    haptic();
  }
  function applyInsets(top, bottom, ime) {
    insets.top = Math.max(0, Number(top) || 0);
    insets.bottom = Math.max(0, Number(bottom) || 0);
    insets.ime = Math.max(0, Number(ime) || 0);
    const root = document.documentElement;
    root.style.setProperty('--safe-top', insets.top + 'px');
    root.style.setProperty('--safe-bottom', insets.bottom + 'px');
    root.style.setProperty('--ime-height', insets.ime + 'px');
    document.body.classList.toggle('ime-open', insets.ime > 0);
    if (insets.ime > 0) {
      setTimeout(function () {
        const el = document.activeElement;
        if (el && el.tagName === 'INPUT') {
          try { el.scrollIntoView({ block: 'nearest' }); } catch (e) {}
        }
      }, 60);
    }
  }
  function haptic() {
    if (bridge) { try { bridge.haptic(); } catch (e) {} }
  }
  window.__setInsets = applyInsets;
  window.__systemThemeChanged = function () {
    systemTheme = currentSystemTheme();
    if (state.themePref === 'system') applyTheme();
  };

  // ── 通用反馈 ───────────────────────────────────────────
  let toastTimer = null;
  function showToast(msg) {
    const el = qs('#toast');
    if (!el) return;
    el.textContent = msg;
    const hasBar = document.body.classList.contains('has-player') || !!document.querySelector('#selection-bar .floating-bar, #join-cta .floating-bar');
    el.classList.toggle('above-bar', hasBar);
    el.classList.add('show');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove('show'); }, 2200);
  }
  function syncBodyLock() {
    document.body.classList.toggle('modal-open', !!ui.sheet || !!ui.preview || !!ui.syncing || !!ui.writing);
  }

  // v0.5.28：弹层与全屏播放页焦点管理（HIG：焦点进入、循环、背景 inert、关闭后归还）
  const modalA11y = { root: null, dialog: null, opener: null, busy: false };
  function activeModalRoot() {
    const sheet = qs('#sheet-root .sheet');
    if (sheet) return qs('#sheet-root');
    const preview = qs('#preview-root .preview-screen');
    if (preview) return qs('#preview-root');
    const artistPage = qs('#artist-root .artist-page');
    if (artistPage) return qs('#artist-root');
    if (player.fullOpen) {
      const fp = qs('#full-player-root .fp-full:not(.closing)');
      if (fp) return qs('#full-player-root');
    }
    return null;
  }
  function modalFocusables(root) {
    if (!root) return [];
    return Array.from(root.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')).filter(function (el) {
      if (el.closest('[hidden]') || el.getAttribute('aria-hidden') === 'true') return false;
      const r = el.getBoundingClientRect();
      return r.width > 1 && r.height > 1 && getComputedStyle(el).visibility !== 'hidden';
    });
  }
  function syncModalA11y() {
    if (modalA11y.busy) return;
    modalA11y.busy = true;
    try {
      const root = activeModalRoot();
      const dialog = root ? (root.querySelector('[role="dialog"]') || root.firstElementChild) : null;
      const prevRoot = modalA11y.root;
      const prevDialog = modalA11y.dialog;
      const app = qs('#app');
      if (root && root !== prevRoot) {
        const ae = document.activeElement;
        if (ae && ae !== document.body && !root.contains(ae)) modalA11y.opener = ae;
      }
      if (app) {
        Array.from(app.children).forEach(function (el) {
          const keep = !root || el === root || el.id === 'toast';
          if (!keep && root) {
            el.setAttribute('inert', '');
            el.setAttribute('data-modal-inert', '1');
            el.setAttribute('aria-hidden', 'true');
          } else if (el.getAttribute('data-modal-inert') === '1') {
            el.removeAttribute('inert');
            el.removeAttribute('data-modal-inert');
            el.removeAttribute('aria-hidden');
          }
        });
      }
      if (root && dialog) {
        dialog.setAttribute('tabindex', '-1');
        const ae = document.activeElement;
        if (!dialog.contains(ae) && (dialog !== prevDialog || !prevRoot)) {
          const preferred = dialog.querySelector('.sheet-close, .fp-close') || modalFocusables(root)[0] || dialog;
          try { preferred.focus({ preventScroll: true }); } catch (e) { try { preferred.focus(); } catch (e2) {} }
        }
      } else if (!root && prevRoot) {
        const op = modalA11y.opener;
        modalA11y.opener = null;
        if (op && op.isConnected) {
          try { op.focus({ preventScroll: true }); } catch (e) { try { op.focus(); } catch (e2) {} }
        }
      }
      modalA11y.root = root || null;
      modalA11y.dialog = root ? dialog : null;
    } finally {
      modalA11y.busy = false;
    }
  }
  // Tab / Shift+Tab 在当前弹层内循环
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Tab' || modalA11y.busy) return;
    const root = modalA11y.root || activeModalRoot();
    if (!root) return;
    const list = modalFocusables(root);
    if (!list.length) { e.preventDefault(); return; }
    const first = list[0];
    const last = list[list.length - 1];
    const active = document.activeElement;
    if (e.shiftKey) {
      if (active === first || !root.contains(active)) {
        e.preventDefault();
        last.focus({ preventScroll: true });
      }
    } else if (active === last || !root.contains(active)) {
      e.preventDefault();
      first.focus({ preventScroll: true });
    }
  }, true);

  // ── 渲染：喜欢管理 ─────────────────────────────────────
  function counts() {
    return {
      all: state.likes.length,
      valid: state.likes.filter(function (r) { return !playlistAddBlockedSong(r); }).length,
      invalid: state.likes.filter(playlistAddBlockedSong).length,
      unclassified: state.likes.filter(isUnclassified).length,
      pending: state.likes.filter(function (r) { return !!r.pending; }).length
    };
  }
  function rowMatchesCategoryFilter(row, cf) {
    if (!cf) return true;
    if (cf.small) return (row.labels || []).some(function (l) { return l && l.small === cf.small; });
    if (cf.big) return (row.labels || []).some(function (l) { return l && l.big === cf.big; });
    return true;
  }
  function categoryFilterText() {
    const cf = ui.categoryFilter;
    if (!cf) return '分类筛选：全部';
    if (cf.small) return '分类：' + (cf.big && cf.big !== UNCLS_BIG ? cf.big + ' / ' : '') + cf.small;
    if (cf.big === UNCLS_BIG) return '分类：未分类';
    return '分类：' + cf.big;
  }
  function filteredLikes() {
    const q = ui.query.trim().toLowerCase();
    return state.likes.filter(function (row) {
      if (ui.hideInvalid && playlistAddBlockedSong(row)) return false;
      if (ui.filter === 'unclassified' && !isUnclassified(row)) return false;
      if (ui.filter === 'pending' && !row.pending) return false;
      if (!rowMatchesCategoryFilter(row, ui.categoryFilter)) return false;
      if (q) {
        const hay = [row.title, row.artist, row.album, tagNames(row).join(' '), (row.labels || []).map(function (l) { return l.big || ''; }).join(' ')].join(' ').toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });
  }
  function emptyStateHtml() {
    let title = '这里还没有歌曲', sub = '可以从电脑端导入喜欢歌单数据，或恢复示例数据。';
    if (ui.query.trim()) { title = '没有找到匹配的歌曲'; sub = '换个关键词试试，或清空搜索。'; }
    else if (ui.filter === 'unclassified') { title = '未分类歌曲已全部处理'; sub = '切到「全部歌曲」可以继续浏览或加入已有歌单。'; }
    else if (ui.filter === 'pending') { title = '没有待复核的歌曲'; sub = '补完分类后「待复核」标记会自动移除。'; }
    return '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon(ui.query.trim() ? 'search' : 'check-circle') + '</div><div class="empty-title">' + esc(title) + '</div><div class="empty-sub">' + esc(sub) + '</div></div></div>';
  }
  // 列表左侧字母图标：浅色低饱和调色板，按列表位置轮换，避免相邻行撞色
  const SONG_COVER_PALETTE = [
    [4, 22], [28, 44], [52, 70], [82, 112], [126, 152], [162, 178],
    [190, 208], [218, 238], [246, 268], [278, 300], [310, 330], [334, 354]
  ];
  function songCoverPalette(track, index) {
    let i;
    if (typeof index === 'number' && isFinite(index)) {
      i = Math.abs(Math.floor(index)) % SONG_COVER_PALETTE.length;
    } else {
      i = songHash(track || {}) % SONG_COVER_PALETTE.length;
    }
    return SONG_COVER_PALETTE[i];
  }
  function songCoverHtml(track, cls) {
    const index = arguments.length > 2 ? arguments[2] : undefined;
    const pair = songCoverPalette(track, index);
    const h1 = pair[0];
    const h2 = pair[1];
    const title = String(track && track.title || '').trim();
    const letter = (title ? (Array.from(title)[0] || '♪') : '♪').toUpperCase();
    return '<span class="song-cover ' + (cls || '') + '" style="--sc-h:' + h1 + ';--sc-h2:' + h2 + '" aria-hidden="true"><span class="song-cover-letter">' + esc(letter) + '</span></span>';
  }
  function songRowHtml(row, index) {
    const checked = ui.selected.has(row.key);
    const unclass = isUnclassified(row);
    const invalid = playlistAddBlockedSong(row);
    const tags = tagNames(row);
    const more = tags.length - 1;
    const tagTone = unclass ? 'warn' : 'primary ' + toneClassForBig(primaryLabel(row).big);
    const sid = String(row.songId || '');
    const active = !!player.current && player.playlistId === 'likes' && !!sid && String(player.current.songId || '') === sid;
    return '<div class="song-row ' + (checked ? 'selected ' : '') + (active ? 'current ' : '') + (active && player.playing && !player.loading ? 'playing ' : '') + (invalid ? 'is-invalid ' : '') + '" data-row-key="' + attr(row.key) + '" data-song-id="' + attr(sid) + '">' +
      '<button class="song-main" type="button" data-action="likes-track-play" data-key="' + attr(row.key) + '" aria-label="播放 ' + attr(row.title) + '">' +
        songCoverHtml(row, 'song-cover-list' + (active && player.playing && !player.loading ? ' is-live' : ''), index) +
        '<span class="song-info"><span class="song-title">' + esc(row.title) + '</span><span class="song-sub">' + esc(row.artist) + (row.album ? ' · ' + esc(row.album) : '') + '</span></span>' +
        '<span class="song-tags"><span class="tag-line"><span class="tag ' + tagTone + '">' + esc(tags[0]) + '</span>' + (more > 0 ? '<span class="tag more">+' + more + '</span>' : '') + '</span>' + (invalid ? '<span class="pending-label invalid-label">QQ已失效</span>' : (row.pending ? '<span class="pending-label">待复核</span>' : '')) + '</span>' +
      '</button>' +
      '<div class="row-actions">' +
        '<button class="row-act row-queue-add" type="button" data-action="likes-queue-add" data-key="' + attr(row.key) + '" aria-label="加入播放列表：' + attr(row.title) + '"' + (/^\d+$/.test(sid) ? '' : ' disabled') + '>' + icon('playlist-plus') + '</button>' +
        '<button class="row-act row-more ' + (checked ? 'active' : '') + '" type="button" data-action="toggle-select" data-key="' + attr(row.key) + '" aria-label="' + (checked ? '取消选择' : '更多与多选') + '：' + attr(row.title) + '" aria-pressed="' + (checked ? 'true' : 'false') + '">' + icon('more-vertical') + '</button>' +
      '</div>' +
    '</div>';
  }
  // v0.5.1：喜欢页虚拟滚动（≥120 首时只挂载可见窗口，避免一次渲染几百行导致滑动卡顿）
  const LIKES_VIRTUAL_MIN = 120;
  const LIKES_VIRTUAL_ROW_H = 76;
  const LIKES_VIRTUAL_BUFFER = 6;
  let likesV = { rows: [], start: -1, end: -1, raf: 0 };
  function likesListCardHtml(rows) {
    if (rows.length < LIKES_VIRTUAL_MIN) return '<div class="list-card likes-list-card">' + rows.map(songRowHtml).join('') + '</div>';
    return '<div class="list-card likes-list-card likes-vlist" id="likes-vlist" style="height:' + (rows.length * LIKES_VIRTUAL_ROW_H + 2) + 'px">' +
      '<div class="likes-vlist-inner" id="likes-vlist-inner" style="transform:translateY(0px)"></div>' +
    '</div>';
  }
  function refreshLikesVirtual() {
    if (ui.tab !== 'likes') return;
    const card = qs('#likes-vlist');
    const inner = qs('#likes-vlist-inner');
    if (!card || !inner) return;
    const rows = likesV.rows || [];
    const total = rows.length;
    if (!total) return;
    const H = LIKES_VIRTUAL_ROW_H;
    const totalH = total * H;
    const rect = card.getBoundingClientRect();
    const vh = window.innerHeight || 800;
    let visTop = Math.max(0, -rect.top);
    let visBottom = Math.min(totalH, vh - rect.top);
    if (rect.bottom < 0) { visTop = totalH - 1; visBottom = totalH; }
    else if (rect.top > vh) { visTop = 0; visBottom = Math.min(totalH, vh); }
    let start = Math.floor(visTop / H) - LIKES_VIRTUAL_BUFFER;
    let end = Math.ceil(visBottom / H) + LIKES_VIRTUAL_BUFFER;
    start = Math.max(0, Math.min(total - 1, start));
    end = Math.max(start + 1, Math.min(total, end));
    if (start === likesV.start && end === likesV.end && inner.childNodes.length) return;
    likesV.start = start;
    likesV.end = end;
    inner.style.transform = 'translateY(' + (start * H) + 'px)';
    let html = '';
    for (let i = start; i < end; i++) html += songRowHtml(rows[i], i);
    inner.innerHTML = html;
  }
  function scheduleLikesVirtual() {
    if (likesV.raf) return;
    likesV.raf = requestAnimationFrame(function () {
      likesV.raf = 0;
      refreshLikesVirtual();
    });
  }
  // 曲库 · 喜欢页列表右侧滚动条：贴合歌曲卡片右缘，支持点击轨道与拖动滑块
  const pageScrollV = { raf: 0, drag: null };
  function scrollbarBottomLimit() {
    const vh = window.innerHeight || document.documentElement.clientHeight || 800;
    let limit = vh - 10;
    const sels = ['#nav', '.player-bar', '.floating-bar', '#selection-bar', '#join-cta'];
    for (let i = 0; i < sels.length; i++) {
      const el = qs(sels[i]);
      if (!el) continue;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && r.top > 0 && r.top < limit && r.bottom > 0) limit = r.top - 8;
    }
    return limit;
  }
  function pageScrollbarMetrics() {
    const bar = qs('#page-scrollbar');
    const thumb = qs('#page-scrollbar-thumb');
    const card = qs('.likes-list-card');
    if (!bar || !thumb || !card) return null;
    const doc = document.documentElement;
    const scrollH = Math.max(doc.scrollHeight, document.body.scrollHeight);
    const vh = window.innerHeight || doc.clientHeight || 800;
    const vw = window.innerWidth || doc.clientWidth || 800;
    const maxScroll = scrollH - vh;
    const rect = card.getBoundingClientRect();
    const scrim = qs('.status-scrim');
    const scrimH = scrim ? scrim.getBoundingClientRect().height : 0;
    const top = Math.max(rect.top + 6, scrimH + 8);
    const bottom = Math.min(rect.bottom - 6, scrollbarBottomLimit());
    const trackH = bottom - top;
    if (maxScroll <= 4 || trackH < 40) return null;
    const thumbH = Math.max(34, Math.min(trackH, trackH * vh / scrollH));
    const right = Math.max(4, vw - rect.right + 1);
    return { bar: bar, thumb: thumb, top: top, trackH: trackH, thumbH: thumbH, maxScroll: maxScroll, right: right };
  }
  function setPageThumb(thumb, trackH, thumbH, maxScroll, scrollY) {
    const maxY = Math.max(0, trackH - thumbH);
    const ratio = maxScroll > 0 ? Math.max(0, Math.min(1, scrollY / maxScroll)) : 0;
    thumb.style.height = thumbH.toFixed(1) + 'px';
    thumb.style.transform = 'translateY(' + (ratio * maxY).toFixed(1) + 'px)';
  }
  function updatePageScrollbar() {
    const bar = qs('#page-scrollbar');
    const thumb = qs('#page-scrollbar-thumb');
    if (!bar || !thumb) return;
    if (pageScrollV.drag) {
      const d = pageScrollV.drag;
      setPageThumb(thumb, d.trackH, d.thumbH, d.maxScroll, window.scrollY || window.pageYOffset || document.documentElement.scrollTop || 0);
      bar.classList.add('show');
      return;
    }
    if (ui.tab !== 'likes') { bar.classList.remove('show'); return; }
    const m = pageScrollbarMetrics();
    if (!m) { bar.classList.remove('show'); return; }
    bar.style.top = m.top.toFixed(1) + 'px';
    bar.style.height = m.trackH.toFixed(1) + 'px';
    bar.style.right = m.right.toFixed(1) + 'px';
    bar.classList.add('show');
    setPageThumb(thumb, m.trackH, m.thumbH, m.maxScroll, window.scrollY || window.pageYOffset || document.documentElement.scrollTop || 0);
  }
  function schedulePageScrollbar() {
    if (pageScrollV.raf) return;
    pageScrollV.raf = requestAnimationFrame(function () {
      pageScrollV.raf = 0;
      updatePageScrollbar();
    });
  }
  function startPageScrollDrag(e) {
    if (e.button != null && e.button !== 0) return;
    if (ui.tab !== 'likes') return;
    const m = pageScrollbarMetrics();
    if (!m) return;
    e.preventDefault();
    const y0 = window.scrollY || window.pageYOffset || document.documentElement.scrollTop || 0;
    const maxY = Math.max(0, m.trackH - m.thumbH);
    const ratio = m.maxScroll > 0 ? Math.max(0, Math.min(1, y0 / m.maxScroll)) : 0;
    const thumbTop = m.top + ratio * maxY;
    const onThumb = e.clientY >= thumbTop - 6 && e.clientY <= thumbTop + m.thumbH + 6;
    const grab = onThumb ? Math.max(0, Math.min(m.thumbH, e.clientY - thumbTop)) : m.thumbH / 2;
    pageScrollV.drag = {
      pointerId: e.pointerId, bar: m.bar, thumb: m.thumb,
      top: m.top, trackH: m.trackH, thumbH: m.thumbH, maxScroll: m.maxScroll,
      grab: grab
    };
    m.bar.style.top = m.top.toFixed(1) + 'px';
    m.bar.style.height = m.trackH.toFixed(1) + 'px';
    m.bar.style.right = m.right.toFixed(1) + 'px';
    m.bar.classList.add('show');
    m.bar.classList.add('dragging');
    try { m.bar.setPointerCapture(e.pointerId); } catch (err) {}
    if (!onThumb) dragPageScrollToClientY(e.clientY);
  }
  function dragPageScrollToClientY(clientY) {
    const d = pageScrollV.drag;
    if (!d) return;
    const maxY = Math.max(1, d.trackH - d.thumbH);
    const y = Math.max(0, Math.min(maxY, clientY - d.top - d.grab));
    const target = (y / maxY) * d.maxScroll;
    window.scrollTo(0, target);
    setPageThumb(d.thumb, d.trackH, d.thumbH, d.maxScroll, target);
  }
  function movePageScrollDrag(e) {
    const d = pageScrollV.drag;
    if (!d || e.pointerId !== d.pointerId) return;
    e.preventDefault();
    dragPageScrollToClientY(e.clientY);
  }
  function endPageScrollDrag(e) {
    const d = pageScrollV.drag;
    if (!d || (e && e.pointerId !== d.pointerId)) return;
    try { d.bar.releasePointerCapture(d.pointerId); } catch (err) {}
    pageScrollV.drag = null;
    d.bar.classList.remove('dragging');
    updatePageScrollbar();
  }
  function likesResultsHtml() {
    const rows = filteredLikes();
    likesV.rows = rows.length >= LIKES_VIRTUAL_MIN ? rows : [];
    likesV.start = -1;
    likesV.end = -1;
    const allSel = rows.length > 0 && rows.every(function (r) { return ui.selected.has(r.key); });
    const c = counts();
    let meta = '';
    const cfNote = ui.categoryFilter ? categoryFilterText() + ' · ' : '';
    const selNote = ui.selected.size ? ' · 已选 ' + ui.selected.size + ' 首' : '';
    if (ui.query.trim()) meta = cfNote + '找到 ' + rows.length + ' 首歌曲' + selNote;
    else if (ui.filter === 'unclassified') meta = cfNote + '未分类 ' + rows.length + ' 首 · 点右侧三个点多选后可改分类';
    else if (ui.filter === 'pending') meta = cfNote + '待复核 ' + rows.length + ' 首' + selNote;
    else {
      const invalidShown = rows.filter(playlistAddBlockedSong).length;
      meta = cfNote + '全部 ' + rows.length + ' 首' + (invalidShown ? '（含失效 ' + invalidShown + ' 首）' : '') + selNote;
    }
    return '<div class="list-meta"><span class="list-meta-text">' + esc(meta) + '</span>' +
      (rows.length ? '<button class="text-btn" type="button" data-action="select-all-visible">' + (allSel ? '取消全选' : '全选当前') + '</button>' : '') +
      '</div>' +
      (rows.length ? likesListCardHtml(rows) : emptyStateHtml()) +
      (rows.length ? '<div class="settings-footer">点歌曲直接播放，右侧图标加入播放列表。</div>' : '');
  }
  function libraryHeaderHtml(active) {
    const c = counts();
    const seg = function (view, ic, label, count) {
      const on = active === view;
      return '<button class="library-seg-item ' + (on ? 'active' : '') + '" type="button" role="tab" aria-selected="' + (on ? 'true' : 'false') + '" data-action="library-view" data-view="' + view + '">' +
        icon(ic) + '<span>' + label + '</span><span class="library-seg-count">' + count + '</span></button>';
    };
    return '<div class="library-head">' +
      '<div class="library-head-top"><h1 class="page-title">曲库</h1><span class="library-total">' + c.all + ' 首 · ' + state.playlists.length + ' 个歌单</span></div>' +
      '<div class="library-seg" role="tablist" aria-label="曲库视图">' + seg('likes', 'heart', '喜欢', c.all) + seg('playlists', 'playlist', '歌单', state.playlists.length) + '</div>' +
    '</div>';
  }
  function renderLikesHtml() {
    const c = counts();
    const tabs = [
      ['all', '全部', c.all],
      ['unclassified', '未分类', c.unclassified],
      ['pending', '待复核', c.pending]
    ];
    return '<div class="page library-page">' +
      libraryHeaderHtml('likes') +
      '<p class="page-sub library-sub">共 ' + c.all + ' 首' + (c.invalid ? '（有效 ' + c.valid + ' · 失效 ' + c.invalid + '）' : '') + ' · 未分类 ' + c.unclassified + ' · 待复核 ' + c.pending + '</p>' +
      '<div class="search-row">' +
        '<div class="search-box">' + icon('search') +
          '<input id="search-input" type="text" inputmode="search" enterkeyhint="search" placeholder="搜索歌名、歌手、专辑或标签" value="' + attr(ui.query) + '" autocomplete="off" autocapitalize="off" spellcheck="false">' +
          '<button class="search-clear ' + (ui.query ? '' : 'hidden') + '" id="search-clear" type="button" data-action="clear-search" aria-label="清空搜索">' + icon('x') + '</button>' +
        '</div>' +
        '<button class="icon-btn likes-tools-btn ' + (ui.hideInvalid ? 'active' : '') + '" type="button" data-action="open-likes-tools" aria-label="喜欢页工具">' + icon('more') + '</button>' +
      '</div>' +
      '<div class="segmented" role="tablist">' +
        tabs.map(function (t) {
          return '<button type="button" role="tab" aria-selected="' + (ui.filter === t[0] ? 'true' : 'false') + '" class="' + (ui.filter === t[0] ? 'active' : '') + '" data-action="filter" data-filter="' + t[0] + '">' + t[1] + '<span class="seg-count">' + t[2] + '</span></button>';
        }).join('') +
      '</div>' +
      '<div class="cat-filter-row">' +
        '<button class="cat-filter-btn ' + (ui.categoryFilter ? 'active' : '') + '" type="button" data-action="open-category-filter">' + icon('tag') + '<span class="cat-filter-label">' + esc(categoryFilterText()) + '</span>' + (ui.categoryFilter ? '' : icon('chevron-right')) + '</button>' +
        (ui.categoryFilter ? '<button class="cat-filter-clear" type="button" data-action="clear-category-filter" aria-label="清除分类筛选">' + icon('x') + '</button>' : '') +
      '</div>' +
      '<div id="likes-results">' + likesResultsHtml() + '</div>' +
    '</div>';
  }
  function openLikesToolsSheet() {
    const sel = ui.selected.size;
    const c = counts();
    const unliked = unlikedCount();
    ui.sheet = 'likes-tools';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">喜欢页工具</div><div class="sheet-sub">筛选、批量整理与恢复记录</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="more-list">' +
        '<button class="more-item" type="button" data-action="likes-tool-invalid"><span class="more-ic">' + icon('filter') + '</span><span class="more-main"><span class="more-title">' + (ui.hideInvalid ? '显示失效歌曲' : '隐藏失效歌曲') + '</span><span class="more-sub">' + (c.invalid ? '当前有 ' + c.invalid + ' 首失效曲，可随时切换显示' : '当前曲库没有失效歌曲') + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="more-item" type="button" data-action="likes-tool-reset"' + (sel ? '' : ' disabled') + '><span class="more-ic">' + icon('refresh') + '</span><span class="more-main"><span class="more-title">恢复规则分类</span><span class="more-sub">' + (sel ? '对已勾选的 ' + sel + ' 首清除手动标签并重新自动分类' : '先在列表里勾选歌曲，再回来恢复规则分类') + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="more-item" type="button" data-action="likes-tool-unliked"><span class="more-ic">' + icon('heart') + '</span><span class="more-main"><span class="more-title">重新喜欢</span><span class="more-sub">' + (unliked ? '有 ' + unliked + ' 首取消喜欢的记录可恢复' : '还没有取消喜欢的历史记录') + '</span></span>' + icon('chevron-right') + '</button>' +
      '</div></div></div>';
    syncBodyLock();
    haptic();
  }

  // ── 渲染：歌单映射 ─────────────────────────────────────
  function groupCardHtml(g) {
    const res = g.resolve;
    let fieldState = '', valueHtml = '', coverClass = '', coverIcon = 'note';
    if (res.target) {
      const count = Number.isFinite(Number(res.target.count)) ? Number(res.target.count) : (res.target.tracks || []).length;
      valueHtml = esc(res.target.name) + '<span class="pl-count">· ' + count + ' 首</span>';
    } else if (res.status === 'skipped') {
      fieldState = 'state-skipped'; valueHtml = '跳过此分类（不加入）'; coverClass = 'skip'; coverIcon = 'x';
    } else if (res.status === 'invalid') {
      fieldState = 'state-invalid'; valueHtml = '原映射已失效，请重新选择'; coverClass = 'skip'; coverIcon = 'alert';
    } else {
      fieldState = 'state-unmapped'; valueHtml = '请选择已有歌单'; coverClass = 'skip'; coverIcon = 'info';
    }
    let note;
    if (g.status === 'ready' || g.status === 'already') {
      const bits = [];
      if (g.willAddRows.length) bits.push('将新增 ' + g.willAddRows.length + ' 首');
      if (g.alreadyRows.length) bits.push('已在歌单 ' + g.alreadyRows.length + ' 首');
      if (!bits.length) bits.push('目标歌单已包含全部歌曲');
      note = '<div class="group-note">' + icon('sparkles') + bits.join(' · ') + '</div>';
    } else if (g.status === 'invalid') {
      note = '<div class="group-note danger">' + icon('info') + '原映射「' + esc(res.invalidName) + '」已失效，请重新选择</div>';
    } else if (g.status === 'skipped') {
      note = '<div class="group-note">' + icon('info') + '已设为跳过，不会加入任何歌单</div>';
    } else {
      note = '<div class="group-note warn">' + icon('info') + '尚未选择歌单，预览时会跳过这 ' + g.rows.length + ' 首</div>';
    }
    return '<div class="group-card ' + toneClassForBig(g.big) + '">' +
      '<div class="group-head"><div><div class="group-name"><span class="tone-dot"></span>' + esc(g.category) + '</div><div class="group-sub">' + esc(g.big) + '</div></div><span class="count-chip">' + g.rows.length + ' 首</span></div>' +
      '<button class="select-field ' + fieldState + '" type="button" data-action="open-picker" data-cat="' + attr(g.category) + '">' +
        '<span class="playlist-cover ' + coverClass + '">' + icon(coverIcon) + '</span>' +
        '<span class="select-text"><span class="select-label">目标已有歌单</span><span class="select-value">' + valueHtml + '</span></span>' +
        icon('chevron-right') +
      '</button>' + note +
    '</div>';
  }
  function renderJoinHtml() {
    const groups = buildGroups();
    const source = joinSourceRows();
    const selectedMode = !!(ui.joinKeys && ui.joinKeys.length);
    const uncls = source.filter(isUnclassified).length;
    let banner;
    if (selectedMode) {
      banner = '<div class="source-banner"><div class="src-icon">' + icon('heart') + '</div><div class="source-main"><div class="source-title">来自喜欢页已选歌曲</div><div class="source-sub">' + source.filter(function (r) { return !isUnclassified(r); }).length + ' 首已分类 · 按主分类生成方案</div></div><button class="source-link" type="button" data-action="join-use-all">改用全部</button></div>';
    } else {
      banner = '<div class="source-banner"><div class="src-icon">' + icon('playlist') + '</div><div class="source-main"><div class="source-title">使用全部已分类歌曲</div><div class="source-sub">' + source.filter(function (r) { return !isUnclassified(r); }).length + ' 首' + (uncls ? ' · 未分类 ' + uncls + ' 首不会加入' : '') + '</div></div>' + (uncls ? '<button class="source-link" type="button" data-action="go-unclassified">去补分类</button>' : '') + '</div>';
    }
    let last = '';
    if (state.lastPlan && state.lastPlan.stats) {
      const st = state.lastPlan.stats;
      const wr = state.lastPlan.result;
      if (wr && (wr.totalSubmitted || 0) > 0) {
        const title = '上次写入歌单 · 成功 ' + (wr.totalOk || 0) + ' 首' + ((wr.totalFailed || 0) > 0 ? ' · 失败 ' + wr.totalFailed + ' 首' : '');
        last = '<div class="last-plan-card"><div class="last-plan-icon">' + icon('check-circle') + '</div><div class="last-plan-main"><div class="last-plan-title">' + esc(title) + '</div><div class="last-plan-sub">' + dateText(state.lastPlan.writtenAt || state.lastPlan.savedAt || state.lastPlan.createdAt) + ' · 只追加不删除</div></div><button class="text-btn" type="button" data-action="open-preview">重新预览</button></div>';
      } else {
        last = '<div class="last-plan-card"><div class="last-plan-icon">' + icon('check-circle') + '</div><div class="last-plan-main"><div class="last-plan-title">已保存同步方案 · 将新增 ' + (st.willAdd || 0) + ' 首</div><div class="last-plan-sub">' + dateText(state.lastPlan.savedAt || state.lastPlan.createdAt) + ' · 方案仅保存在本机</div></div><button class="text-btn" type="button" data-action="open-preview">重新预览</button></div>';
      }
    }
    let body;
    if (!groups.length) {
      body = '<div class="list-card" style="margin-top:12px"><div class="empty-state"><div class="empty-icon">' + icon('sparkles') + '</div><div class="empty-title">还没有已分类歌曲</div><div class="empty-sub">先去「喜欢」补分类。</div><button class="btn btn-primary" type="button" data-action="go-unclassified" style="margin-top:14px">去补分类</button></div></div>';
    } else {
      body = '<div class="join-list">' + groups.map(groupCardHtml).join('') + '</div>';
    }
    return '<div class="page">' +
      '<div class="page-title-row"><button class="page-back icon-btn" type="button" data-action="page-back" aria-label="返回曲库">' + icon('chevron-left') + '</button><div><h1 class="page-title">加入已有歌单</h1><p class="page-sub">按小类加入已有歌单，只追加不删除。</p></div></div>' +
      banner + last + body +
    '</div>';
  }
  function renderJoinCta() {
    const el = qs('#join-cta');
    if (!el) return;
    if (ui.tab !== 'join' || ui.preview) { el.innerHTML = ''; return; }
    const groups = buildGroups();
    if (!groups.length) { el.innerHTML = ''; return; }
    const mapped = groups.filter(function (g) { return !!g.resolve.target; }).length;
    const willAdd = groups.reduce(function (n, g) { return n + (g.status === 'ready' ? g.willAddRows.length : 0); }, 0);
    const pending = groups.filter(function (g) { return !g.resolve.target && g.status !== 'skipped'; }).length;
    const skipped = groups.filter(function (g) { return g.status === 'skipped'; }).length;
    let extra = '';
    if (pending > 0) extra = ' · ' + pending + ' 个待处理';
    else if (skipped > 0) extra = ' · ' + skipped + ' 个跳过';
    el.innerHTML = '<div class="floating-bar"><div class="bar-info"><div class="bar-title">已映射 ' + mapped + ' / ' + groups.length + ' 个分类</div><div class="bar-sub">预计新增 ' + willAdd + ' 首' + extra + '</div></div><div class="bar-actions"><button class="btn btn-primary" type="button" data-action="open-preview" ' + (mapped ? '' : 'disabled') + '>生成预览</button></div></div>';
  }

  // ── 渲染：歌单管理 / 分类词库（v0.3.1） ───────────────
  function playlistKindLabel(pl) {
    if (!pl) return '';
    if (Number(pl.specialType || 0) === 5 || String(pl.name || '').indexOf('喜欢的音乐') >= 0) return '我喜欢的音乐 · 只读';
    if (Number(pl.specialType || 0) > 0) return '官方歌单 · 只读';
    if (pl.subscribed) return '收藏歌单 · 只读';
    return '自建歌单';
  }
  function playlistCountText(pl) {
    const c = Number(pl && pl.count);
    if (Number.isFinite(c) && c >= 0) return c;
    return Math.max((pl && pl.trackIds ? pl.trackIds.length : 0), (pl && pl.tracks ? pl.tracks.length : 0));
  }
  function currentPlaylist() {
    if (!ui.playlistSel) return null;
    return state.playlists.find(function (p) { return String(p.id) === String(ui.playlistSel); }) || null;
  }
  function localPlaylistDetail(pl) {
    const tracks = (pl.tracks || []).map(function (k) {
      const parts = String(k).split('|');
      const liked = state.likes.find(function (r) { return r.key === k; });
      return {
        songId: liked && liked.songId ? String(liked.songId) : '',
        songType: liked ? Number(liked.songType || 0) : 0,
        mid: liked ? String(liked.mid || '') : '',
        title: liked ? liked.title : (parts[0] || k),
        artist: liked ? liked.artist : (parts[1] || '未知歌手'),
        year: liked ? liked.year : '',
        album: liked ? liked.album : ''
      };
    });
    return { id: String(pl.id), name: pl.name, count: playlistCountText(pl), tracks: tracks, trackIds: (pl.trackIds || []).map(String) };
  }
  function closePlaylistDetail() {
    ui.playlistSel = null;
    ui.playlistDetail = null;
    ui.playlistLoading = false;
    ui.playlistLoadError = '';
    ui.playlistDetailQuery = '';
    ui.playlistAddMode = false;
    ui.playlistPickSet = null;
    ui.playlistPickBig = '';
    ui.playlistPickSmall = '';
    ui.playlistTrackSel = new Set();
    render();
    window.scrollTo(0, 0);
  }
  const PL_VIEW_KEY = 'musicsorter_android_plview_v1';
  function readPlViewPref() {
    try {
      return localStorage.getItem(PL_VIEW_KEY) === 'list' ? 'list' : 'grid';
    } catch (e) { return 'grid'; }
  }
  function savePlViewPref() {
    try { localStorage.setItem(PL_VIEW_KEY, ui.plView === 'list' ? 'list' : 'grid'); } catch (e) {}
  }
  function playlistListMatchesQuery(p, q) {
    if (!q) return true;
    if (String(p.name || '').toLowerCase().indexOf(q) >= 0) return true;
    return (p.tracks || []).some(function (k) { return String(k).toLowerCase().indexOf(q) >= 0; });
  }
  function playlistVisibleEditable() {
    const q = String(ui.plQuery || '').trim().toLowerCase();
    const all = state.playlists.filter(isEditablePlaylist);
    return q ? all.filter(function (p) { return playlistListMatchesQuery(p, q); }) : all;
  }
  function playlistListBodyHtml() {
    if (!state.playlists.length) {
      const logged = isLoggedIn();
      const pname = pn();
      return '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('playlist') + '</div><div class="empty-title">还没有歌单</div><div class="empty-sub">' + (logged ? '点上方「新建歌单」，或先同步' + pname + '歌单。' : '登录' + pname + '账号并同步后，可在这里管理歌单。') + '</div>' + (logged ? '<button class="btn btn-secondary" type="button" data-action="netease-sync" style="margin-top:12px">从' + pname + '同步</button>' : '') + '</div></div>';
    }
    const selMode = !!ui.plSelMode;
    const q = String(ui.plQuery || '').trim().toLowerCase();
    const editableAll = state.playlists.filter(isEditablePlaylist);
    const readonlyAll = state.playlists.filter(function (p) { return !isEditablePlaylist(p); });
    const editable = q ? editableAll.filter(function (p) { return playlistListMatchesQuery(p, q); }) : editableAll;
    const readonly = q ? readonlyAll.filter(function (p) { return playlistListMatchesQuery(p, q); }) : readonlyAll;
    if (q && !editable.length && !readonly.length) {
      return '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('search') + '</div><div class="empty-title">没有匹配的歌单</div><div class="empty-sub">换个歌单名、歌名或歌手关键词再试。</div><button class="btn btn-secondary btn-sm" type="button" data-action="pl-clear-search" style="margin-top:12px">清空搜索</button></div></div>';
    }
    const gridMode = ui.plView !== 'list' && !selMode;
    const row = function (p) {
      const ro = !isEditablePlaylist(p);
      const coverTone = ro ? 'ro' : playlistCoverTone(p);
      const picked = selMode && ui.plPick.has(String(p.id));
      const meta = '<span class="setting-main"><span class="setting-title">' + esc(p.name) + '</span><span class="setting-sub">' + playlistCountText(p) + ' 首 · ' + esc(playlistKindLabel(p)) + '</span></span>';
      if (selMode) {
        return '<button class="setting-row pl-list-row ' + (ro ? 'is-readonly' : 'selectable ' + (picked ? 'selected ' : '') + coverTone) + '" type="button" ' +
          (ro ? 'data-action="pl-readonly" ' : 'data-action="pl-pick" ') + 'data-id="' + attr(p.id) + '" data-editable="' + (ro ? '0' : '1') + '">' +
          '<span class="check pl-pick-check ' + (picked ? 'checked' : '') + '" role="checkbox" aria-checked="' + (picked ? 'true' : 'false') + '">' + icon('check') + '</span>' +
          '<span class="playlist-cover ' + coverTone + '">' + icon(ro ? 'heart' : 'playlist') + '</span>' + meta +
          (ro ? '<span class="pl-ro-tag">只读</span>' : '') + '</button>';
      }
      if (gridMode) {
        return '<button class="pl-list-row pl-grid-card ' + (ro ? 'is-readonly ' : '') + coverTone + '" type="button" data-action="open-playlist" data-id="' + attr(p.id) + '" data-editable="' + (ro ? '0' : '1') + '" aria-label="打开歌单：' + attr(p.name) + '">' +
          '<span class="playlist-cover pl-grid-cover ' + coverTone + '">' + icon(ro ? 'heart' : 'playlist') + '</span>' + meta +
          '<span class="pl-grid-open" aria-hidden="true">' + icon('play' ) + '</span>' +
          (ro ? '<span class="pl-ro-tag">只读</span>' : '') + '</button>';
      }
      return '<button class="setting-row pl-list-row ' + (ro ? '' : coverTone) + '" type="button" data-action="open-playlist" data-id="' + attr(p.id) + '" data-editable="' + (ro ? '0' : '1') + '">' +
        '<span class="playlist-cover ' + coverTone + '">' + icon(ro ? 'heart' : 'playlist') + '</span>' + meta +
        icon('chevron-right') + '</button>';
    };
    const listWrap = function (items, emptyText) {
      if (!items.length) return '<div class="settings-card"><div class="pl-empty-line">' + emptyText + '</div></div>';
      if (gridMode) return '<div class="pl-grid">' + items.map(row).join('') + '</div>';
      return '<div class="settings-card">' + items.map(row).join('') + '</div>';
    };
    const allSel = editable.length > 0 && editable.every(function (p) { return ui.plPick.has(String(p.id)); });
    const viewToggle = (!selMode && editableAll.length + readonlyAll.length > 0)
      ? '<button class="text-btn pl-view-toggle" type="button" data-action="pl-view-toggle" aria-label="切换歌单显示方式">' + icon(ui.plView === 'list' ? 'grid' : 'list') + '<span>' + (ui.plView === 'list' ? '大封面' : '列表') + '</span></button>'
      : '';
    const editLabel = '<div class="section-label pl-section-label"><span>' + (q ? '自建歌单 · 匹配 ' + editable.length + ' / ' + editableAll.length + ' 个' : '自建歌单 · ' + editableAll.length + ' 个（可编辑）') + '</span>' +
      '<span class="pl-section-actions">' + viewToggle +
      (selMode
        ? '<button class="text-btn" type="button" data-action="pl-select-all">' + (allSel ? '取消全选' : '全选') + '</button>'
        : (editable.length ? '<button class="text-btn" type="button" data-action="pl-select-start">选择</button>' : '')) + '</span></div>';
    const selHint = selMode ? '<div class="pl-sel-hint">' + icon('check-circle') + '<span>已选 ' + ui.plPick.size + ' 个歌单 · 选 2 个以上可以合并</span></div>' : '';
    const roLabel = '<div class="section-label">喜欢与收藏 · ' + (q ? '匹配 ' + readonly.length + ' / ' + readonlyAll.length + ' 个' : readonlyAll.length + ' 个（只读）') + '</div>';
    let html = '';
    if (!q || editable.length) {
      html += editLabel + selHint + listWrap(editable, '还没有自建歌单，点「新建歌单」创建一个。');
    }
    if (!q || readonly.length) {
      html += roLabel + listWrap(readonly, '暂无只读歌单。');
    }
    return html;
  }
  function renderPlaylistsHtml() {
    if (ui.playlistSel) return renderPlaylistDetailHtml();
    if (ui.plSelMode) {
      const validIds = new Set(state.playlists.filter(isEditablePlaylist).map(function (p) { return String(p.id); }));
      let removed = 0;
      Array.from(ui.plPick || []).forEach(function (id) { if (!validIds.has(String(id))) { ui.plPick.delete(id); removed++; } });
      // 只有原有选中项被删除/不存在且已选清空时才退出；用「选择」按钮空白进入时保持选择模式
      if (removed && !ui.plPick.size) ui.plSelMode = false;
    }
    const selMode = !!ui.plSelMode;
    const logged = isLoggedIn();
    const pname = pn();
    return '<div class="page library-page">' +
      libraryHeaderHtml('playlists') +
      '<p class="page-sub library-sub">' + (selMode ? '勾选要处理的歌单。' : '新建、重命名或删除自建歌单。') + '</p>' +
      '<div class="search-box pl-search">' + icon('search') +
        '<input id="pl-search-input" type="text" inputmode="search" enterkeyhint="search" placeholder="搜索歌单名、歌名或歌手" value="' + attr(ui.plQuery) + '" autocomplete="off" autocapitalize="off" spellcheck="false">' +
        '<button class="search-clear ' + (ui.plQuery ? '' : 'hidden') + '" id="pl-search-clear" type="button" data-action="pl-clear-search" aria-label="清空搜索">' + icon('x') + '</button>' +
      '</div>' +
      '<div class="pl-top-actions">' +
        (selMode
          ? '<button class="btn btn-primary" type="button" data-action="pl-select-cancel">' + icon('check') + '完成</button>'
          : '<button class="btn btn-primary" type="button" data-action="playlist-create">' + icon('plus') + '新建歌单</button>' +
            '<button class="btn btn-secondary" type="button" data-action="playlists-sync">' + icon('refresh') + '刷新同步</button>') +
      '</div>' +
      (logged ? '' : '<div class="account-note">当前未登录' + pname + '。登录账号并同步后可读取云端歌单歌曲、编辑和写入。</div>') +
      '<div id="pl-list-results">' + playlistListBodyHtml() + '</div>' +
    '</div>';
  }
  function trackLiveInnerHtml() {
    if (player.loading) return spinnerHTML('tiny');
    if (player.playing) return '<span class="eq-bars" aria-hidden="true"><i></i><i></i><i></i></span>';
    return icon('play');
  }
  function playlistTrackRowHtml(t, editable, index) {
    const sid = String(t.songId || '');
    const selected = !!sid && !!ui.playlistTrackSel && ui.playlistTrackSel.has(sid);
    const sub = [t.artist || '未知歌手', t.year ? String(t.year) : '', t.album || ''].filter(Boolean).join(' · ');
    const active = !!player.current && !!sid && String(player.current.songId) === sid && String(player.playlistId) === String(ui.playlistSel || '');
    const canPlay = /^\d+$/.test(sid);
    return '<div class="pl-track-row ' + (selected ? 'selected ' : '') + (active ? 'current ' : '') + (active && player.playing && !player.loading ? 'playing ' : '') + (active && player.loading ? 'loading ' : '') + '" role="button" tabindex="0" data-action="playlist-track-play" data-song-id="' + attr(sid) + '" data-pl-track-id="' + attr(sid) + '" aria-label="' + (active && player.playing ? '暂停 ' : '播放 ') + attr(t.title || '未知歌曲') + '">' +
      songCoverHtml(t, 'song-cover-track' + (active && player.playing && !player.loading ? ' is-live' : ''), index) +
      '<div class="pl-track-main">' +
        '<div class="pl-track-title-line">' + (active ? '<span class="pl-track-live">' + trackLiveInnerHtml() + '</span>' : '') + '<span class="pl-track-title">' + esc(t.title || '未知歌曲') + '</span></div>' +
        '<div class="pl-track-sub">' + esc(sub) + '</div>' +
      '</div>' +
      '<div class="row-actions">' +
        '<button class="row-act row-queue-add" type="button" data-action="playlist-queue-add" data-song-id="' + attr(sid) + '" aria-label="加入播放列表：' + attr(t.title || '未知歌曲') + '"' + (canPlay ? '' : ' disabled') + '>' + icon('playlist-plus') + '</button>' +
        (editable ? '<button class="row-act row-more ' + (selected ? 'active' : '') + '" type="button" data-action="toggle-pl-track" data-id="' + attr(sid) + '" aria-label="' + (selected ? '取消选择' : '更多与多选') + '：' + attr(t.title || '未知歌曲') + '" aria-pressed="' + (selected ? 'true' : 'false') + '">' + icon('more-vertical') + '</button>' : '') +
      '</div>' +
    '</div>';
  }
  const PL_DETAIL_VIRTUAL_MIN = 120;
  const PL_DETAIL_VIRTUAL_ROW_H = 60;
  const PL_DETAIL_VIRTUAL_BUFFER = 6;
  let plDetailV = { rows: [], start: -1, end: -1, raf: 0 };
  function playlistDetailFilteredTracks() {
    const tracks = (ui.playlistDetail && ui.playlistDetail.tracks) || [];
    const q = String(ui.playlistDetailQuery || '').trim().toLowerCase();
    if (!q) return tracks;
    return tracks.filter(function (t) {
      return (String(t.title || '') + ' ' + String(t.artist || '')).toLowerCase().indexOf(q) >= 0;
    });
  }
  function playlistDetailFilteredIds() {
    return playlistDetailFilteredTracks().filter(function (t) { return t.songId; }).map(function (t) { return String(t.songId); });
  }
  function playlistDetailMetaText() {
    const pl = currentPlaylist();
    const editable = pl ? isEditablePlaylist(pl) : false;
    const tracks = (ui.playlistDetail && ui.playlistDetail.tracks) || [];
    const count = ui.playlistDetail ? Number(ui.playlistDetail.count || tracks.length) : playlistCountText(pl);
    const q = String(ui.playlistDetailQuery || '').trim();
    const selCount = (ui.playlistTrackSel || new Set()).size;
    const shown = playlistDetailFilteredTracks().length;
    const hint = editable && tracks.length ? ' · 右侧三个点多选' : '';
    return (q ? '找到 ' + shown + ' 首（共 ' + count + ' 首）' : '共 ' + count + ' 首') + hint + (editable && selCount ? ' · 已选 ' + selCount + ' 首' : '');
  }
  function playlistDetailTracksHtml() {
    const pl = currentPlaylist();
    const editable = pl ? isEditablePlaylist(pl) : false;
    const q = String(ui.playlistDetailQuery || '').trim();
    const shown = playlistDetailFilteredTracks();
    plDetailV.rows = shown;
    plDetailV.start = -1;
    plDetailV.end = -1;
    if (q && !shown.length) {
      return '<div class="list-card"><div class="empty-state pl-add-empty"><div class="empty-icon">' + icon('search') + '</div><div class="empty-title">没有匹配的歌曲</div><div class="empty-sub">换个歌名或歌手关键词再试。</div><button class="btn btn-secondary btn-sm" type="button" data-action="pl-detail-clear-search" style="margin-top:12px">清空搜索</button></div></div>';
    }
    if (shown.length >= PL_DETAIL_VIRTUAL_MIN) {
      return '<div class="list-card pl-track-list pl-detail-vlist" id="pl-detail-vlist" style="height:' + (shown.length * PL_DETAIL_VIRTUAL_ROW_H + 2) + 'px">' +
        '<div class="pl-detail-vlist-inner" id="pl-detail-vlist-inner" style="transform:translateY(0px)"></div>' +
      '</div>';
    }
    return '<div class="list-card pl-track-list">' + shown.map(function (t, i) { return playlistTrackRowHtml(t, editable, i); }).join('') + '</div>';
  }
  function refreshPlaylistDetailVirtual() {
    if (ui.tab !== 'playlists' || !ui.playlistSel) return;
    const card = qs('#pl-detail-vlist');
    const inner = qs('#pl-detail-vlist-inner');
    if (!card || !inner) return;
    const rows = plDetailV.rows || [];
    const total = rows.length;
    if (!total) return;
    const pl = currentPlaylist();
    const editable = pl ? isEditablePlaylist(pl) : false;
    const H = PL_DETAIL_VIRTUAL_ROW_H;
    const totalH = total * H;
    const rect = card.getBoundingClientRect();
    const vh = window.innerHeight || 800;
    let visTop = Math.max(0, -rect.top);
    let visBottom = Math.min(totalH, vh - rect.top);
    if (rect.bottom < 0) { visTop = totalH - 1; visBottom = totalH; }
    else if (rect.top > vh) { visTop = 0; visBottom = Math.min(totalH, vh); }
    let start = Math.floor(visTop / H) - PL_DETAIL_VIRTUAL_BUFFER;
    let end = Math.ceil(visBottom / H) + PL_DETAIL_VIRTUAL_BUFFER;
    start = Math.max(0, Math.min(total - 1, start));
    end = Math.max(start + 1, Math.min(total, end));
    if (start === plDetailV.start && end === plDetailV.end && inner.childNodes.length) return;
    plDetailV.start = start;
    plDetailV.end = end;
    inner.style.transform = 'translateY(' + (start * H) + 'px)';
    let html = '';
    for (let i = start; i < end; i++) html += playlistTrackRowHtml(rows[i], editable, i);
    inner.innerHTML = html;
  }
  function schedulePlaylistDetailVirtual() {
    if (plDetailV.raf) return;
    plDetailV.raf = requestAnimationFrame(function () {
      plDetailV.raf = 0;
      refreshPlaylistDetailVirtual();
    });
  }
  function renderPlaylistDetailHtml() {
    const pl = currentPlaylist();
    if (!pl) { ui.playlistSel = null; return renderPlaylistsHtml(); }
    const editable = isEditablePlaylist(pl);
    const detail = ui.playlistDetail && String(ui.playlistDetail.id) === String(pl.id) ? ui.playlistDetail : null;
    const tracks = detail ? (detail.tracks || []) : [];
    const count = detail ? Number(detail.count || tracks.length) : playlistCountText(pl);
    const logged = isLoggedIn();
    const pname = pn();
    const canRename = state.activePlatform !== 'qq';
    let actions = '';
    if (editable) {
      actions = '<div class="pl-actions">' +
        '<button class="btn btn-primary btn-sm" type="button" data-action="playlist-play-all">' + icon('play') + '播放全部</button>' +
        '<button class="btn btn-secondary btn-sm" type="button" data-action="open-playlist-manage">' + icon('more') + '歌单管理</button>' +
      '</div>' + (canRename ? '' : '<div class="account-note">QQ 音乐暂不支持通过第三方接口重命名歌单；可在手机 QQ 音乐里改名。</div>');
    } else {
      actions = '<div class="pl-actions"><button class="btn btn-primary btn-sm" type="button" data-action="playlist-play-all">' + icon('play') + '播放全部</button></div>' +
        '<div class="account-note">' + esc(playlistKindLabel(pl)) + '，只能查看，不能在这里修改。</div>';
    }
    let body = '';
    if (ui.playlistLoading) {
      body = '<div class="settings-card"><div class="pl-loading">' + spinnerHTML('small') + '<div><div class="pl-loading-title">正在读取歌单歌曲…</div><div class="pl-loading-sub">' + (logged ? '从' + esc(pname) + '读取「' + esc(pl.name) + '」的完整曲目' : '') + '</div></div></div></div>';
    } else if (ui.playlistLoadError) {
      body = '<div class="settings-card"><div class="empty-state"><div class="empty-icon">' + icon('alert') + '</div><div class="empty-title">读取歌单失败</div><div class="empty-sub">' + esc(ui.playlistLoadError) + '</div><button class="btn btn-primary" type="button" data-action="playlist-refresh" style="margin-top:14px">重试</button></div></div>';
    } else if (!tracks.length) {
      body = '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('playlist') + '</div><div class="empty-title">歌单里还没有歌曲</div><div class="empty-sub">' + (editable ? '点「添加歌曲」从本机喜欢歌曲里挑选加入。' : '这个歌单暂时是空的。') + '</div>' + (editable ? '<button class="btn btn-primary" type="button" data-action="playlist-add" style="margin-top:14px">添加歌曲</button>' : '') + '</div></div>';
    } else {
      const visIds = playlistDetailFilteredIds();
      const allVisSel = visIds.length > 0 && visIds.every(function (x) { return (ui.playlistTrackSel || new Set()).has(x); });
      body = '<div class="search-box pl-detail-search">' + icon('search') +
          '<input id="pl-detail-search" type="text" inputmode="search" enterkeyhint="search" placeholder="搜索歌名或歌手" value="' + attr(ui.playlistDetailQuery) + '" autocomplete="off" autocapitalize="off" spellcheck="false">' +
          '<button class="search-clear ' + (ui.playlistDetailQuery ? '' : 'hidden') + '" id="pl-detail-search-clear" type="button" data-action="pl-detail-clear-search" aria-label="清空搜索">' + icon('x') + '</button>' +
        '</div>' +
        '<div class="list-meta"><span class="list-meta-text">' + esc(playlistDetailMetaText()) + '</span>' +
        (editable ? '<button class="text-btn" type="button" data-action="playlist-select-all">' + (allVisSel ? '取消全选' : '全选当前') + '</button>' : '') +
        '</div>' +
        '<div id="pl-detail-tracks">' + playlistDetailTracksHtml() + '</div>';
    }
    return '<div class="page pl-detail-page">' +
      '<div class="pl-detail-top"><button class="icon-btn" type="button" data-action="playlist-back" aria-label="返回歌单列表">' + icon('chevron-left') + '</button><div class="pl-detail-crumb">曲库 · 歌单</div><button class="icon-btn pl-detail-refresh" type="button" data-action="playlist-refresh" aria-label="刷新歌曲">' + icon('refresh') + '</button></div>' +
      '<div class="pl-detail-head ' + (editable ? playlistCoverTone(pl) : '') + '"><div class="playlist-cover big ' + (editable ? playlistCoverTone(pl) : 'ro') + '">' + icon(editable ? 'playlist' : 'heart') + '</div><div><h1 class="page-title">' + esc(pl.name) + '</h1><p class="page-sub">' + count + ' 首 · ' + esc(playlistKindLabel(pl)) + '</p></div></div>' +
      actions + body +
    '</div>';
  }
  function openPlaylistManageSheet() {
    const pl = currentPlaylist();
    if (!pl) return;
    const editable = isEditablePlaylist(pl);
    const canRename = editable && state.activePlatform !== 'qq';
    const item = function (action, ic, title, sub, danger) {
      return '<button class="more-item' + (danger ? ' danger' : '') + '" type="button" data-action="' + action + '"><span class="more-ic' + (danger ? ' red' : '') + '">' + icon(ic) + '</span><span class="more-main"><span class="more-title">' + title + '</span><span class="more-sub">' + sub + '</span></span>' + icon('chevron-right') + '</button>';
    };
    let rows = '';
    if (editable) {
      rows += item('pl-manage-add', 'plus', '添加歌曲', '从本机喜欢歌曲中挑选加入「' + esc(pl.name) + '」', false);
      if (canRename) rows += item('pl-manage-rename', 'pencil', '重命名歌单', '修改歌单名称', false);
    }
    rows += item('pl-manage-refresh', 'refresh', '刷新歌曲', '重新读取歌单里的完整曲目', false);
    if (editable) rows += item('pl-manage-delete', 'trash', '删除歌单', state.activePlatform === 'qq' ? '删除前会先导出 CSV 留档' : '删除云端歌单，操作前会先导出 CSV 留档', true);
    ui.sheet = 'playlist-manage';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + esc(pl.name) + '</div><div class="sheet-sub">歌单管理</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="more-list">' + rows + '</div></div></div>';
    syncBodyLock();
    haptic();
  }
  function playlistCachedDetail(pl) { return PlaylistCache.cachedDetail(pl); }
  function playlistCacheFresh(pl) { return PlaylistCache.isFresh(pl); }
  function applyFetchedPlaylistDetail(pl, res) {
    const detail = PlaylistCache.withFetchedDetail(pl, res);
    saveState();
    return detail;
  }
  function openPlaylistDetail(id) {
    const pl = state.playlists.find(function (p) { return String(p.id) === String(id); });
    if (!pl) { showToast('找不到这个歌单'); return; }
    ui.playlistSel = String(id);
    ui.playlistDetail = null;
    ui.playlistLoading = false;
    ui.playlistLoadError = '';
    ui.playlistDetailQuery = '';
    ui.playlistTrackSel = new Set();
    haptic();
    const logged = isLoggedIn();
    const remote = logged && /^\d+$/.test(String(id));
    if (!remote) {
      ui.playlistDetail = localPlaylistDetail(pl);
      render();
      window.scrollTo(0, 0);
      return;
    }
    const canUseCache = state.activePlatform !== 'qq';
    const cached = canUseCache ? playlistCachedDetail(pl) : null;
    if (cached && playlistCacheFresh(pl)) {
      // 命中缓存：直接显示完整详情，不发起任何网络请求。
      ui.playlistDetail = cached;
      render();
      window.scrollTo(0, 0);
      return;
    }
    ui.playlistLoading = true;
    render();
    window.scrollTo(0, 0);
    runNeteaseAction('读取歌单', { action: 'fetchPlaylist', playlistId: String(id), songlistId: String(pl.songlistId || '') }, function (res) {
      if (!res || !res.ok) {
        if (cached) {
          ui.playlistDetail = cached;
          ui.playlistLoading = false;
          ui.playlistLoadError = '';
          render();
          showToast('读取歌单失败，已显示上次缓存');
        } else {
          ui.playlistLoading = false;
          ui.playlistLoadError = actionErrorMessage(res);
          render();
        }
        return;
      }
      ui.playlistDetail = applyFetchedPlaylistDetail(pl, res);
      ui.playlistLoading = false;
      ui.playlistLoadError = '';
      render();
    }, { initial: '正在读取歌单详情…' });
  }
  function playlistFetchAgain() {
    if (!ui.playlistSel) return;
    const pl = currentPlaylist();
    if (!pl) return;
    const id = pl.id;
    const cached = state.activePlatform !== 'qq' ? playlistCachedDetail(pl) : null;
    ui.playlistDetail = null;
    ui.playlistLoading = true;
    ui.playlistLoadError = '';
    ui.playlistTrackSel = new Set();
    render();
    const logged = isLoggedIn();
    if (!logged || !/^\d+$/.test(String(id))) {
      ui.playlistDetail = localPlaylistDetail(pl);
      ui.playlistLoading = false;
      render();
      return;
    }
    runNeteaseAction('读取歌单', { action: 'fetchPlaylist', playlistId: String(id), songlistId: String(pl.songlistId || '') }, function (res) {
      if (!res || !res.ok) {
        if (cached) {
          ui.playlistDetail = cached;
          ui.playlistLoading = false;
          ui.playlistLoadError = '';
          render();
          showToast('刷新歌单失败，已显示上次缓存');
        } else {
          ui.playlistLoading = false;
          ui.playlistLoadError = actionErrorMessage(res);
          render();
        }
        return;
      }
      ui.playlistDetail = applyFetchedPlaylistDetail(pl, res);
      ui.playlistLoading = false;
      ui.playlistLoadError = '';
      render();
    }, { initial: '正在读取歌单详情…' });
  }
  function syncPlaylistTrackSelectionDom() {
    const pl = currentPlaylist();
    const editable = pl ? isEditablePlaylist(pl) : false;
    document.querySelectorAll('.pl-track-row').forEach(function (rowEl) {
      const sid = String(rowEl.dataset.plTrackId || rowEl.dataset.songId || '');
      const checked = editable && !!sid && !!(ui.playlistTrackSel && ui.playlistTrackSel.has(sid));
      rowEl.classList.toggle('selected', checked);
      const btn = rowEl.querySelector('.row-more');
      if (btn) {
        btn.classList.toggle('active', checked);
        btn.setAttribute('aria-pressed', checked ? 'true' : 'false');
        btn.setAttribute('aria-label', (checked ? '取消选择' : '更多与多选') + '：' + ((rowEl.querySelector('.pl-track-title') || {}).textContent || '歌曲'));
      }
    });
    const meta = document.querySelector('.pl-detail-page .list-meta-text');
    if (meta) meta.textContent = playlistDetailMetaText();
    const btn = document.querySelector('.pl-detail-page [data-action="playlist-select-all"]');
    if (btn) {
      const allIds = playlistDetailFilteredIds();
      btn.textContent = allIds.length && allIds.every(function (x) { return (ui.playlistTrackSel || new Set()).has(x); }) ? '取消全选' : '全选当前';
    }
    renderSelectionBar();
  }
  function togglePlaylistTrack(songId) {
    if (!songId) return;
    if (!ui.playlistTrackSel) ui.playlistTrackSel = new Set();
    if (ui.playlistTrackSel.has(songId)) ui.playlistTrackSel.delete(songId); else ui.playlistTrackSel.add(songId);
    syncPlaylistTrackSelectionDom();
    haptic();
  }
  function playlistSelectAll() {
    const ids = playlistDetailFilteredIds();
    if (!ids.length) return;
    if (!ui.playlistTrackSel) ui.playlistTrackSel = new Set();
    const allSel = ids.every(function (x) { return ui.playlistTrackSel.has(x); });
    ids.forEach(function (id) { if (allSel) ui.playlistTrackSel.delete(id); else ui.playlistTrackSel.add(id); });
    syncPlaylistTrackSelectionDom();
    haptic();
  }

  // ── 应用内播放（v0.4.3）────────────────────────────────
  const player = {
    queue: [], index: -1, playlistId: '', playlistName: '', current: null,
    loading: false, playing: false, hasUrl: false, error: '', trial: false,
    duration: 0, currentTime: 0, seeking: false, requestSeq: 0, refreshRetried: false,
    fullOpen: false, closeTimer: 0, meta: null, metaRequestId: '', lyrics: [], lyricIndex: -2,
    playMode: normalizePlayMode(state.playMode),
    shufflePool: [], history: [], coverFailedKey: '',
    fpPage: 2, lyricRenderedIndex: -99, lyricUserScrollUntil: 0, lyricManual: false, lyricProgScrollUntil: 0, lyricFollowTimer: 0, lyricRaf: 0, lyricLastProgressAt: 0, lyricActiveRow: null, paletteKey: '', paletteReq: '',
    actualQuality: '', qualityLabel: '', requestedQuality: 'standard',
    pendingQualitySwitch: false, pendingResumeTime: 0, pendingResumePlay: false,
    fadeGain: 1, fadeFrom: 1, fadeTo: 1, fadeStartAt: 0, fadeDuration: 0,
    fadeTimer: 0, fadeToken: 0, fadeDone: null,
    pendingFadeIn: false, pendingPause: false,
    currentUrl: '', nativePauseTimer: 0
  };
  const artistView = {
    open: false, name: '', platform: '', platformName: '', account: '', artistId: '',
    tab: 'songs', query: '', album: '', localAlbumName: '', albumId: '', albumTitle: '',
    mode: 'local', loading: false, loadingMore: false, error: '', notice: '',
    profile: null, profileLoaded: false, hotSongs: [], songs: [], albums: [],
    albumTracks: [], albumLoading: false, albumError: '', localTracks: [],
    songsLoaded: false, albumsLoaded: false, songsError: '', albumsError: '',
    songTotal: 0, albumTotal: 0, hasMoreSongs: false, hasMoreAlbums: false,
    songPage: 1, albumPage: 1, descOpen: false, loadSeq: 0, albumSeq: 0,
    cache: Object.create(null), nameMap: Object.create(null)
  };
  function currentPlayMode() {
    return normalizePlayMode(player.playMode || (state && state.playMode));
  }
  const trackMetaCache = {};
  let metaRequestSeq = 0;
  let paletteRequestSeq = 0;
  function trackPlatform(track) {
    const p = String(track && (track.sourcePlatform || track.platform) || '');
    if (p === 'qq' || p === 'netease') return p;
    return state.activePlatform === 'qq' ? 'qq' : 'netease';
  }
  function platformLabelOf(platform) {
    return platform === 'qq' ? 'QQ 音乐' : '网易云音乐';
  }
  function trackMetaKey(track) {
    return trackPlatform(track) + ':' + String(track && (track.songId || track.mid || track.title) || '');
  }
  function songHash(track) {
    const s = String(track && track.title || '') + '|' + String(track && track.artist || '');
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return Math.abs(h);
  }
  function paletteVarsFrom(h1, h2) {
    return '--fp-h1:' + h1 + ';--fp-h2:' + h2 + ';';
  }
  const livePalette = { key: '', h1: null, h2: null };
  const paletteDrift = { timer: 0, raf: 0, seq: 0 };
  function prefersReducedMotion() {
    try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { return false; }
  }
  function songPaletteVars(track) {
    const cached = trackMetaCache[trackMetaKey(track)];
    if (cached && cached.palette) return paletteVarsFrom(cached.palette.h1, cached.palette.h2);
    const h = songHash(track);
    const h1 = h % 360;
    const h2 = (h1 + 72 + (h % 53)) % 360;
    return paletteVarsFrom(h1, h2);
  }
  function fullPlayerPaletteStyle(track) {
    const key = trackMetaKey(track);
    if (livePalette.key === key && livePalette.h1 != null && livePalette.h2 != null) {
      return paletteVarsFrom(livePalette.h1.toFixed(1), livePalette.h2.toFixed(1));
    }
    return songPaletteVars(track);
  }
  function syncLivePaletteFromEl() {
    const el = qs('#fp-full');
    if (!el || !player.current) return;
    const h1 = Number(el.style.getPropertyValue('--fp-h1'));
    const h2 = Number(el.style.getPropertyValue('--fp-h2'));
    if (isFinite(h1) && isFinite(h2)) {
      livePalette.key = trackMetaKey(player.current);
      livePalette.h1 = h1;
      livePalette.h2 = h2;
    }
  }
  function stopPaletteDrift() {
    if (paletteDrift.timer) { clearTimeout(paletteDrift.timer); paletteDrift.timer = 0; }
    if (paletteDrift.raf) { cancelAnimationFrame(paletteDrift.raf); paletteDrift.raf = 0; }
    paletteDrift.seq++;
  }
  function schedulePaletteDrift(delay) {
    if (paletteDrift.timer) { clearTimeout(paletteDrift.timer); paletteDrift.timer = 0; }
    if (!player.fullOpen || document.hidden || prefersReducedMotion()) return;
    const wait = delay == null ? (8000 + Math.random() * 4000) : delay;
    paletteDrift.timer = setTimeout(function () {
      paletteDrift.timer = 0;
      stepPaletteDrift();
    }, wait);
  }
  function ensurePaletteDrift() {
    if (!player.fullOpen || document.hidden || prefersReducedMotion()) return;
    if (paletteDrift.timer || paletteDrift.raf) return;
    schedulePaletteDrift();
  }
  function stepPaletteDrift() {
    if (!player.fullOpen || document.hidden || prefersReducedMotion()) return;
    const el = qs('#fp-full');
    if (!el || !player.current) return;
    syncLivePaletteFromEl();
    if (livePalette.h1 == null) return;
    let d1 = Math.random() * 64 - 32;
    let d2 = Math.random() * 56 - 28;
    if (Math.abs(d1) < 10) d1 = d1 >= 0 ? 10 : -10;
    if (Math.abs(d2) < 8) d2 = d2 >= 0 ? 8 : -8;
    const from1 = livePalette.h1, from2 = livePalette.h2;
    const to1 = from1 + d1, to2 = from2 + d2;
    const dur = 1500 + Math.random() * 1000;
    const started = performance.now();
    const seq = ++paletteDrift.seq;
    const frame = function (now) {
      if (seq !== paletteDrift.seq || !player.fullOpen || document.hidden || prefersReducedMotion()) return;
      const p = Math.min(1, Math.max(0, (now - started) / dur));
      const e = p * p * (3 - 2 * p);
      const h1 = from1 + (to1 - from1) * e;
      const h2 = from2 + (to2 - from2) * e;
      livePalette.h1 = h1;
      livePalette.h2 = h2;
      const curEl = qs('#fp-full');
      if (curEl) {
        curEl.style.setProperty('--fp-h1', h1.toFixed(1));
        curEl.style.setProperty('--fp-h2', h2.toFixed(1));
      }
      if (p < 1) {
        paletteDrift.raf = requestAnimationFrame(frame);
      } else {
        paletteDrift.raf = 0;
        schedulePaletteDrift();
      }
    };
    paletteDrift.raf = requestAnimationFrame(frame);
  }
  function applyFullPlayerPalette(palette) {
    const el = qs('#fp-full');
    if (!el || !palette) return;
    const h1 = Number(palette.h1), h2 = Number(palette.h2);
    if (!isFinite(h1) || !isFinite(h2)) return;
    livePalette.key = player.current ? trackMetaKey(player.current) : '';
    livePalette.h1 = h1;
    livePalette.h2 = h2;
    el.style.setProperty('--fp-h1', String(h1));
    el.style.setProperty('--fp-h2', String(h2));
    schedulePaletteDrift();
  }
  function extractCoverPaletteJs(url, key, req) {
    if (!url) return;
    try {
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = function () {
        if (!player.current || trackMetaKey(player.current) !== key || String(player.paletteReq) !== String(req)) return;
        try {
          const size = 32;
          const cv = document.createElement('canvas');
          cv.width = size; cv.height = size;
          const cx = cv.getContext('2d', { willReadFrequently: true });
          cx.drawImage(img, 0, 0, size, size);
          const data = cx.getImageData(0, 0, size, size).data;
          const bins = [];
          for (let i = 0; i < 24; i++) bins.push({ n: 0, w: 0 });
          for (let i = 0; i < data.length; i += 4) {
            const r = data[i], g = data[i + 1], b = data[i + 2], a = data[i + 3];
            if (a < 160) continue;
            const max = Math.max(r, g, b), min = Math.min(r, g, b);
            const l = (max + min) / 510;
            if (l < 0.10 || l > 0.93) continue;
            const d = max - min;
            const sat = max === 0 ? 0 : d / max;
            if (sat < 0.14) continue;
            let h;
            if (max === r) h = ((g - b) / d) % 6;
            else if (max === g) h = (b - r) / d + 2;
            else h = (r - g) / d + 4;
            h = (h * 60 + 360) % 360;
            const bin = bins[Math.floor(h / 15) % 24];
            bin.n++;
            bin.w += sat * (0.45 + (1 - Math.abs(l - 0.55) * 1.4));
          }
          const list = bins.map(function (b, idx) {
            return { hue: idx * 15 + 7.5, w: b.w, n: b.n };
          }).filter(function (b) { return b.n > 2 && b.w > 0; }).sort(function (a, b) { return b.w - a.w; });
          if (!list.length) return;
          const first = list[0];
          let second = null;
          for (let i = 1; i < list.length; i++) {
            const dist = Math.abs(list[i].hue - first.hue);
            if (Math.min(dist, 360 - dist) >= 42 && list[i].w >= first.w * 0.18) { second = list[i]; break; }
          }
          if (!second) {
            for (let i = 1; i < list.length; i++) {
              const dist = Math.abs(list[i].hue - first.hue);
              if (Math.min(dist, 360 - dist) >= 30) { second = list[i]; break; }
            }
          }
          window.__onCoverPalette(JSON.stringify({
            ok: true, requestId: req,
            h1: Math.round(first.hue),
            h2: Math.round(second ? second.hue : (first.hue + 46) % 360)
          }));
        } catch (e) {}
      };
      img.onerror = function () {};
      img.src = url;
    } catch (e) {}
  }
  function requestCoverPalette(track, cover) {
    if (!track || !cover) return;
    const key = trackMetaKey(track);
    const cached = trackMetaCache[key];
    if (cached && cached.palette) {
      if (player.current && trackMetaKey(player.current) === key) applyFullPlayerPalette(cached.palette);
      return;
    }
    const req = String(++paletteRequestSeq);
    player.paletteKey = key;
    player.paletteReq = req;
    let nativePalette = false;
    if (bridge && typeof bridge.getCoverPalette === 'function') {
      nativePalette = true;
      try { bridge.getCoverPalette(JSON.stringify({ requestId: req, url: String(cover) })); }
      catch (e) { nativePalette = false; }
    }
    if (!nativePalette || /^data:/i.test(String(cover))) extractCoverPaletteJs(String(cover), key, req);
  }
  window.__onCoverPalette = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') return;
    if (!player.current || String(res.requestId || '') !== String(player.paletteReq)) return;
    const key = trackMetaKey(player.current);
    if (res.ok === false) {
      const meta = trackMetaFor(player.current);
      if (meta && meta.cover) extractCoverPaletteJs(meta.cover, key, player.paletteReq);
      return;
    }
    const h1 = Number(res.h1), h2 = Number(res.h2);
    if (!isFinite(h1) || !isFinite(h2)) return;
    const palette = {
      h1: Math.round(((h1 % 360) + 360) % 360),
      h2: Math.round(((h2 % 360) + 360) % 360)
    };
    if (trackMetaCache[key]) trackMetaCache[key].palette = palette;
    if (player.meta && player.meta.key === key) player.meta.palette = palette;
    applyFullPlayerPalette(palette);
    updateMiniCover();
  };
  let msAudio = null;
  function getAudio() {
    if (!msAudio) msAudio = qs('#ms-audio');
    return msAudio;
  }
  function applyAudioFadeVolume() {
    const a = getAudio();
    if (!a) return;
    try { a.volume = Math.max(0, Math.min(1, Number(player.fadeGain) || 0)); } catch (e) {}
  }
  function cancelAudioFade() {
    player.fadeToken++;
    if (player.fadeTimer) { clearInterval(player.fadeTimer); player.fadeTimer = 0; }
    player.fadeDone = null;
  }
  function startAudioFade(target, duration, done) {
    cancelAudioFade();
    const to = Math.max(0, Math.min(1, Number(target) || 0));
    const dur = Math.max(0, Number(duration) || 0);
    const token = player.fadeToken;
    const from = Math.max(0, Math.min(1, Number(player.fadeGain) || 0));
    if (dur <= 0) {
      player.fadeGain = to;
      applyAudioFadeVolume();
      if (typeof done === 'function') done();
      return;
    }
    player.fadeFrom = from;
    player.fadeTo = to;
    player.fadeStartAt = Date.now();
    player.fadeDuration = dur;
    player.fadeDone = typeof done === 'function' ? done : null;
    player.fadeTimer = setInterval(function () {
      if (token !== player.fadeToken) {
        if (player.fadeTimer) { clearInterval(player.fadeTimer); player.fadeTimer = 0; }
        return;
      }
      const t = Math.min(1, Math.max(0, (Date.now() - player.fadeStartAt) / player.fadeDuration));
      player.fadeGain = player.fadeFrom + (player.fadeTo - player.fadeFrom) * smoothstep(t);
      applyAudioFadeVolume();
      if (t >= 1) {
        clearInterval(player.fadeTimer);
        player.fadeTimer = 0;
        player.fadeGain = player.fadeTo;
        applyAudioFadeVolume();
        const cb = player.fadeDone;
        player.fadeDone = null;
        if (typeof cb === 'function') cb();
      }
    }, FADE_TICK_MS);
  }
  function prepareAudioFadeIn() {
    cancelAudioFade();
    player.pendingFadeIn = true;
    player.fadeFrom = 0;
    player.fadeTo = 0;
    player.fadeGain = 0;
    applyAudioFadeVolume();
  }
  function beginAudioFadeIn() {
    player.pendingFadeIn = false;
    startAudioFade(1, FADE_IN_MS);
  }
  function playAudioWithFadeIn(a, seq) {
    if (!a) return null;
    if (!player.pendingFadeIn) prepareAudioFadeIn();
    const p = a.play();
    const ensureFadeIn = function () {
      if (seq !== undefined && String(seq) !== String(player.requestSeq)) return;
      if (player.pendingFadeIn && !a.paused) beginAudioFadeIn();
    };
    // play 事件触发淡入；已缓存音频或系统打断恢复时事件可能稍晚，再兜底两次
    setTimeout(ensureFadeIn, 0);
    setTimeout(ensureFadeIn, 360);
    if (p && typeof p.then === 'function') {
      p.then(function () {
        if (seq !== undefined && String(seq) !== String(player.requestSeq)) return;
        if (player.pendingFadeIn && !a.paused) beginAudioFadeIn();
      }, function () {});
    }
    return p;
  }
  function fadeOutAudioThen(done) {
    const a = getAudio();
    if (!a || a.paused || player.fadeGain <= 0.001) {
      cancelAudioFade();
      player.fadeGain = 0;
      applyAudioFadeVolume();
      if (typeof done === 'function') done();
      return;
    }
    player.pendingFadeIn = false;
    startAudioFade(0, FADE_OUT_MS, function () {
      if (typeof done === 'function') done();
    });
  }
  function resetAudioFadeSilently() {
    cancelAudioFade();
    player.pendingFadeIn = false;
    player.pendingPause = false;
    player.fadeGain = 1;
    player.fadeFrom = 1;
    player.fadeTo = 1;
  }
  function clearNativePauseTimer() {
    if (player.nativePauseTimer) { clearTimeout(player.nativePauseTimer); player.nativePauseTimer = 0; }
  }
  function stopNativeAudioEngine() {
    clearNativePauseTimer();
    if (!hasNativeAudio()) return;
    try { bridge.nativeAudioStop(); } catch (e) {}
  }
  function seekPlayerTo(sec) {
    const pos = Math.max(0, Number(sec) || 0);
    player.currentTime = pos;
    if (hasNativeAudio()) {
      if (player.hasUrl) {
        try { bridge.nativeAudioSeekTo(Math.round(pos * 1000)); } catch (e) {}
      }
      return;
    }
    const a = getAudio();
    if (a) { try { a.currentTime = pos; } catch (e) {} }
  }
  // ── 系统媒体卡片（安卓通知中心 / 锁屏）状态同步 ──
  let lastMediaPushAt = 0;
  let lastMediaKey = '';
  function pushMediaState(force) {
    if (!bridge || typeof bridge.updateMediaSession !== 'function') return;
    if (!player.current) {
      if (lastMediaKey === '__inactive__' && !force) return;
      lastMediaKey = '__inactive__';
      lastMediaPushAt = 0;
      try { bridge.updateMediaSession(JSON.stringify({ active: false })); } catch (e) {}
      return;
    }
    const cur = player.current;
    const meta = trackMetaFor(cur);
    const cover = meta && meta.cover && player.coverFailedKey !== trackMetaKey(cur) ? String(meta.cover) : '';
    const album = (meta && meta.album) || String(cur.album || '');
    const dur = Math.max(0, Number(player.duration) || 0);
    const pos = Math.max(0, Math.min(dur > 0 ? dur : Number(player.currentTime) || 0, Number(player.currentTime) || 0));
    const p = {
      active: true,
      title: String(cur.title || '未知歌曲'),
      artist: String(cur.artist || '未知歌手'),
      album: album,
      cover: cover,
      liked: isCurrentSongLiked(),
      playing: !!player.playing && !player.loading,
      loading: !!player.loading,
      hasUrl: !!player.hasUrl,
      error: String(player.error || ''),
      trial: !!player.trial,
      duration: Math.round(dur * 1000),
      position: Math.round(pos * 1000),
      platform: state.activePlatform === 'qq' ? 'qq' : 'netease'
    };
    const key = [p.title, p.artist, p.album, p.cover, p.liked, p.playing, p.loading, p.hasUrl, p.error, p.trial, p.duration, p.platform].join('|');
    const now = Date.now();
    if (!force && key === lastMediaKey && now - lastMediaPushAt < 900) return;
    lastMediaKey = key;
    lastMediaPushAt = now;
    try { bridge.updateMediaSession(JSON.stringify(p)); } catch (e) {}
  }
  window.__msMediaCommand = function (raw) {
    const cmd = String(raw || '').trim();
    if (!cmd) return;
    if (cmd === 'lyrics') {
      if (!player.current) return;
      if (!player.fullOpen) openFullPlayer();
      setFpPage(1, true);
      pushMediaState(true);
      return;
    }
    if (cmd === 'open') {
      if (player.current) openFullPlayer();
      return;
    }
    if (cmd === 'toggle') { togglePlayer(); return; }
    if (cmd === 'play') {
      if (player.current && !player.loading) resumePlayer();
      return;
    }
    if (cmd === 'pause') {
      if (player.current && player.playing) pausePlayer();
      return;
    }
    if (cmd === 'next') { playerNext(true); return; }
    if (cmd === 'prev') { playerPrev(false); return; }
    if (cmd === 'like') { toggleCurrentLike(); return; }
    if (cmd.indexOf('seek:') === 0) {
      const ms = Number(cmd.slice(5));
      if (!player.hasUrl || !isFinite(ms)) return;
      const sec = Math.max(0, ms / 1000);
      seekPlayerTo(sec);
      updatePlayerProgressDom();
      if (player.fullOpen) { updateFullPlayerLyric(false); syncFullPlayerState(); }
      pushMediaState(true);
    }
  };
  function formatClock(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }
  function stopPlayer(silent) {
    resetAudioFadeSilently();
    clearNativePauseTimer();
    player.currentUrl = '';
    if (hasNativeAudio()) {
      try { bridge.nativeAudioStop(); } catch (e) {}
    }
    const a = getAudio();
    if (a) {
      try { a.volume = 1; a.pause(); } catch (e) {}
      try { a.removeAttribute('src'); a.load(); } catch (e) {}
    }
    player.queue = []; player.index = -1; player.playlistId = ''; player.playlistName = '';
    player.current = null; player.loading = false; player.playing = false; player.hasUrl = false;
    player.error = ''; player.trial = false; player.duration = 0; player.currentTime = 0;
    player.seeking = false; player.refreshRetried = false; player.requestSeq++;
    player.meta = null; player.metaRequestId = ''; player.lyrics = []; player.lyricIndex = -2;
    player.shufflePool = []; player.history = []; player.coverFailedKey = '';
    // 播放模式属于用户偏好，停止播放后保留，由 state.playMode 持久化
    player.dirtyAfterClose = false;
    player.fpPage = 2; player.lyricRenderedIndex = -99; player.lyricUserScrollUntil = 0; player.lyricManual = false; player.lyricProgScrollUntil = 0; player.lyricLastProgressAt = 0; player.lyricActiveRow = null;
    stopLyricFollowTimer(); stopLyricProgressLoop();
    player.paletteKey = ''; player.paletteReq = '';
    player.actualQuality = ''; player.qualityLabel = ''; player.requestedQuality = 'standard';
    player.pendingQualitySwitch = false; player.pendingResumeTime = 0; player.pendingResumePlay = false;
    if (player.closeTimer) { clearTimeout(player.closeTimer); player.closeTimer = 0; }
    if (artistView.open) closeArtistPage(true);
    player.fullOpen = false;
    document.body.classList.remove('fp-open');
    const fp = qs('#full-player-root'); if (fp) fp.innerHTML = '';
    renderPlayer();
    updateTrackPlayButtons();
    if (!silent) haptic();
  }
  function currentPlaylistQueue() {
    const detail = ui.playlistDetail;
    const out = [];
    if (!detail) return out;
    (detail.tracks || []).forEach(function (t) {
      const sid = String(t && t.songId || '');
      if (!/^\d+$/.test(sid)) return;
      out.push({
        songId: sid,
        mid: String(t.mid || ''),
        songType: Number(t.songType || 0),
        title: String(t.title || '未知歌曲'),
        artist: String(t.artist || '未知歌手'),
        album: String(t.album || ''),
        year: String(t.year || '')
      });
    });
    return out;
  }
  function trackMetaFor(track) {
    const key = trackMetaKey(track);
    return player.meta && player.meta.key === key ? player.meta : null;
  }
  function coverArtHtml(track, cls) {
    const meta = trackMetaFor(track);
    const key = trackMetaKey(track);
    const cover = meta && meta.cover && player.coverFailedKey !== key ? String(meta.cover) : '';
    const title = String(track && track.title || '').trim();
    const letter = (title ? (Array.from(title)[0] || '♪') : '♪').toUpperCase();
    const styleAttr = cls === 'fp-cover-art' ? '' : ' style="' + songPaletteVars(track) + '"';
    return '<span class="' + (cls || 'fp-cover-art') + '"' + styleAttr + '>' +
      '<span class="cover-letter">' + esc(letter) + '</span>' +
      (cover ? '<img class="cover-img" src="' + attr(cover) + '" alt="" draggable="false">' : '') +
    '</span>';
  }
  function bindCoverImages(scope) {
    (scope || document).querySelectorAll('img.cover-img').forEach(function (img) {
      if (img.dataset.msBound === '1') return;
      img.dataset.msBound = '1';
      img.addEventListener('error', function () {
        if (player.current) player.coverFailedKey = trackMetaKey(player.current);
        img.style.display = 'none';
        pushMediaState(false);
      });
    });
  }
  function updateMiniCover() {
    const slot = qs('#player-mini-art');
    if (!slot || !player.current) return;
    slot.innerHTML = coverArtHtml(player.current, 'player-mini-cover');
    bindCoverImages(slot);
  }
  function parseLrc(raw) {
    const out = [];
    String(raw || '').split(/\r?\n/).forEach(function (line) {
      const tags = line.match(/\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]/g);
      if (!tags) return;
      const text = line.replace(/\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]/g, '').trim();
      if (!text) return;
      tags.forEach(function (tag) {
        const m = /\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/.exec(tag);
        if (!m) return;
        const frac = m[3] ? Number('0.' + m[3]) : 0;
        out.push({ t: Number(m[1]) * 60 + Number(m[2]) + frac, text: text, words: null });
      });
    });
    out.sort(function (a, b) { return a.t - b.t; });
    for (let i = 0; i < out.length; i++) {
      out[i].end = i + 1 < out.length ? out[i + 1].t : out[i].t + 8;
    }
    return out;
  }
  function decodeLyricXml(s) {
    return String(s || '')
      .replace(/&#x([0-9a-fA-F]+);/g, function (_, h) { try { return String.fromCharCode(parseInt(h, 16)); } catch (e) { return ''; } })
      .replace(/&#(\d+);/g, function (_, d) { try { return String.fromCharCode(parseInt(d, 10)); } catch (e) { return ''; } })
      .replace(/&quot;/g, '"').replace(/&apos;/g, "'")
      .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  }
  // 解析逐字歌词：网易云 YRC `[lineStart,lineDur](wordStart,wordDur,flag)字...`
  // 与 QQ 音乐 QRC（XML LyricContent 属性内同为 `[start,dur](start,dur)字` 格式）。
  function parseWordLyrics(raw) {
    let src = String(raw || '').trim();
    if (!src) return [];
    if (src.indexOf('LyricContent') >= 0) {
      const m = /LyricContent\s*=\s*"([^"]*)"/.exec(src);
      if (!m) return [];
      src = decodeLyricXml(m[1]);
    }
    const out = [];
    src.split(/\r?\n/).forEach(function (line) {
      const head = /^\s*\[(\d+),(\d+)\](.*)$/.exec(line);
      if (!head) return;
      const lineStart = Number(head[1]) / 1000;
      const lineDur = Number(head[2]) / 1000;
      const body = head[3] || '';
      if (lineStart <= 0 && lineDur <= 0) return;
      if (body.indexOf('(') < 0) return;
      const rawWords = [];
      const re = /\((\d+),(\d+)(?:,[^)]*)?\)([^(\r\n]*)/g;
      let m;
      while ((m = re.exec(body))) {
        const text = m[3] || '';
        if (!text) continue;
        rawWords.push({ s: Number(m[1]) / 1000, e: (Number(m[1]) + Number(m[2])) / 1000, text: text });
      }
      if (!rawWords.length) return;
      const relative = rawWords[0].s < lineStart - 0.05;
      const words = rawWords.map(function (w) {
        return relative ? { s: lineStart + w.s, e: lineStart + w.e, text: w.text } : w;
      });
      const text = words.map(function (w) { return w.text; }).join('');
      if (!text.trim()) return;
      const end = lineDur > 0 ? lineStart + lineDur : words[words.length - 1].e;
      out.push({ t: lineStart, end: Math.max(end, lineStart + 0.01), text: text, words: words });
    });
    out.sort(function (a, b) { return a.t - b.t; });
    // 没有下一行时，给最后一行留出自然收尾时间（避免尾部文字一直只填一半）
    for (let i = 0; i < out.length; i++) {
      if (i + 1 < out.length && out[i].end > out[i + 1].t - 0.05) out[i].end = out[i + 1].t;
      if (!(out[i].end > out[i].t)) out[i].end = out[i].t + 4;
    }
    return out;
  }
  function parseLyrics(raw, wordRaw) {
    const wordLines = parseWordLyrics(wordRaw);
    if (wordLines.length) return wordLines;
    return parseLrc(raw);
  }
  function startTrackMeta(track) {
    const key = trackMetaKey(track);
    player.coverFailedKey = '';
    const cached = trackMetaCache[key];
    if (cached) {
      player.metaRequestId = '';
      player.meta = { key: key, loading: false, cover: cached.cover || '', lyricRaw: cached.lyric || '', wordLyricRaw: cached.wordLyric || '', album: cached.album || track.album || '', error: '', palette: cached.palette || null };
      player.lyrics = parseLyrics(cached.lyric || '', cached.wordLyric || '');
      player.lyricIndex = -2;
      player.lyricRenderedIndex = -99;
      return;
    }
    const req = String(++metaRequestSeq);
    player.metaRequestId = req;
    player.meta = { key: key, loading: true, cover: '', lyricRaw: '', wordLyricRaw: '', album: track.album || '', error: '', palette: null };
    player.lyrics = [];
    player.lyricIndex = -2;
    player.lyricRenderedIndex = -99;
    if (!bridge || typeof bridge.getTrackMeta !== 'function') { player.meta.loading = false; return; }
    const payload = {
      requestId: req,
      platform: trackPlatform(track),
      songId: String(track.songId || ''),
      mid: String(track.mid || ''),
      songType: Number(track.songType || 0)
    };
    try { bridge.getTrackMeta(JSON.stringify(payload)); }
    catch (e) { if (String(req) === String(player.metaRequestId)) player.meta.loading = false; }
  }
  window.__onTrackMeta = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') return;
    if (!player.current || String(res.requestId || '') !== String(player.metaRequestId)) return;
    if (res.sourcePlatform && String(res.sourcePlatform) !== trackPlatform(player.current)) return;
    if (res.platform && String(res.platform) !== trackPlatform(player.current)) return;
    const key = trackMetaKey(player.current);
    const cover = res.cover ? String(res.cover) : '';
    const lyric = res.lyric ? String(res.lyric) : '';
    const wordLyric = res.wordLyric ? String(res.wordLyric) : '';
    const album = res.album ? String(res.album) : String(player.current.album || '');
    const metaError = res.ok === false && !cover && !lyric && !wordLyric ? String(res.message || '歌词加载失败') : '';
    player.metaRequestId = '';
    const cachedPalette = trackMetaCache[key] && trackMetaCache[key].palette ? trackMetaCache[key].palette : null;
    player.meta = { key: key, loading: false, cover: cover, lyricRaw: lyric, wordLyricRaw: wordLyric, album: album, error: metaError, palette: cachedPalette };
    player.lyrics = parseLyrics(lyric, wordLyric);
    player.lyricIndex = -2;
    player.lyricRenderedIndex = -99;
    if (res.ok !== false || cover || lyric || wordLyric) {
      trackMetaCache[key] = { cover: cover, lyric: lyric, wordLyric: wordLyric, album: album, palette: cachedPalette };
      const keys = Object.keys(trackMetaCache);
      if (keys.length > 60) delete trackMetaCache[keys[0]];
    }
    if (player.fullOpen) {
      refreshFullPlayerMetaDom();
      updateFullPlayerLyric(true);
    }
    if (artistView.open) refreshArtistHeroCover();
    pushMediaState(false);
  };
  function refreshFullPlayerMetaDom() {
    const cur = player.current;
    if (!cur) return;
    const slot = qs('#fp-cover-slot');
    if (slot) { slot.innerHTML = coverArtHtml(cur, 'fp-cover-art'); bindCoverImages(slot); }
    const albumChip = qs('#fp-album-chip');
    const metaNow = trackMetaFor(cur);
    if (albumChip) {
      const album = (metaNow && metaNow.album) || cur.album || '';
      albumChip.textContent = album;
      albumChip.classList.toggle('hidden', !album);
    }
    updateMiniCover();
    if (metaNow && metaNow.palette) applyFullPlayerPalette(metaNow.palette);
    const coverNow = metaNow && metaNow.cover && player.coverFailedKey !== trackMetaKey(cur) ? metaNow.cover : '';
    if (coverNow) requestCoverPalette(cur, coverNow);
  }
  function findLyricIndex(t) {
    const lines = player.lyrics || [];
    let lo = 0, hi = lines.length - 1, ans = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (lines[mid].t <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return ans;
  }
  function lyricNowSeconds() {
    const a = getAudio();
    if (hasNativeAudio()) return Math.max(0, Number(player.currentTime) || 0);
    if (a) {
      const ct = Number(a.currentTime);
      if (isFinite(ct) && ct >= 0) return ct;
    }
    return Math.max(0, Number(player.currentTime) || 0);
  }
  function scrollFullPlayerLyrics(idx, instant) {
    if (player.fpPage !== 1) return;
    const sc = qs('#fp-lyrics-scroll');
    if (!sc) return;
    // 程序滚动期间忽略由它触发的 scroll 事件，避免误判成用户手动滚动。
    player.lyricProgScrollUntil = Date.now() + (instant ? 300 : 950);
    const row = idx >= 0 ? sc.querySelector('.fp-lyric-row[data-i="' + idx + '"]') : null;
    if (!row) {
      if (idx < 0) { try { sc.scrollTo({ top: 0, behavior: instant ? 'auto' : 'smooth' }); } catch (e) { sc.scrollTop = 0; } }
      return;
    }
    const r = row.getBoundingClientRect();
    const c = sc.getBoundingClientRect();
    const delta = (r.top + r.height / 2) - (c.top + c.height * 0.44);
    const top = Math.max(0, sc.scrollTop + delta);
    try { sc.scrollTo({ top: top, behavior: instant ? 'auto' : 'smooth' }); }
    catch (e) { sc.scrollTop = top; }
  }
  function syncLyricReturnBtn() {
    const btn = qs('#fp-lyric-return');
    if (!btn) return;
    btn.classList.toggle('hidden', !(player.lyricManual && player.fullOpen && player.fpPage === 1));
  }
  function stopLyricFollowTimer() {
    if (player.lyricFollowTimer) { clearTimeout(player.lyricFollowTimer); player.lyricFollowTimer = 0; }
  }
  function stopLyricProgressLoop() {
    if (player.lyricRaf) { try { cancelAnimationFrame(player.lyricRaf); } catch (e) {} player.lyricRaf = 0; }
  }
  function resumeLyricFollow(smooth) {
    player.lyricManual = false;
    player.lyricUserScrollUntil = 0;
    stopLyricFollowTimer();
    syncLyricReturnBtn();
    if (!player.fullOpen || player.fpPage !== 1) return;
    const idx = findLyricIndex(lyricNowSeconds());
    scrollFullPlayerLyrics(idx, !smooth);
  }
  function markLyricUserScroll() {
    player.lyricManual = true;
    player.lyricUserScrollUntil = Date.now() + 4200;
    syncLyricReturnBtn();
    stopLyricFollowTimer();
    // 真实滚动后暂停自动跟随 4 秒；仅播放中才自动回到当前行，暂停阅读时保留手动位置。
    if (player.playing) {
      player.lyricFollowTimer = setTimeout(function () {
        player.lyricFollowTimer = 0;
        if (player.lyricManual && player.playing) resumeLyricFollow(true);
      }, 4200);
    }
  }
  function pulseLyricGlow() {
    if (prefersReducedMotion()) return;
    const amb = qs('.fp-lyrics-ambient');
    if (!amb) return;
    amb.classList.remove('is-beat');
    void amb.offsetWidth;
    amb.classList.add('is-beat');
  }
  function lyricLineProgress(line, t) {
    if (!line) return 0;
    const start = Number(line.t) || 0;
    const end = Math.max(start + 0.05, Number(line.end) || start + 4);
    if (t <= start) return 0;
    if (line.words && line.words.length) {
      const total = Math.max(1, line.text.length);
      let filled = 0;
      for (let i = 0; i < line.words.length; i++) {
        const w = line.words[i];
        const len = w.text.length;
        if (t >= w.e) { filled += len; continue; }
        if (t > w.s) filled += len * Math.min(1, Math.max(0, (t - w.s) / Math.max(0.02, w.e - w.s)));
        break;
      }
      // 最后一个字唱完后保留少量余韵，避免拖音时进度突然回退。
      return Math.max(0, Math.min(1, filled / total));
    }
    return Math.max(0, Math.min(1, (t - start) / (end - start)));
  }
  function lyricIsGap(line, t, next) {
    if (!line) return false;
    if (t < line.t) return false;
    const gapStart = Math.max(line.t + 0.4, Number(line.end) || line.t + 4);
    if (t <= gapStart + 0.15) return false;
    if (next && next.t - t <= 0.8) return false;
    return true;
  }
  function lyricProgressFrame() {
    player.lyricRaf = 0;
    if (!player.fullOpen || player.fpPage !== 1 || !player.current) return;
    const now = (window.performance && typeof performance.now === 'function') ? performance.now() : Date.now();
    // 逐字进度节流到约 30fps，避免 60fps 持续重绘渐变文字在 WebView 上发虚/闪烁
    if (!player.lyricLastProgressAt || now - player.lyricLastProgressAt >= 32) {
      player.lyricLastProgressAt = now;
      updateFullPlayerLyric(false);
    }
    if (player.playing && !prefersReducedMotion()) ensureLyricProgressLoop();
  }
  function ensureLyricProgressLoop() {
    if (player.lyricRaf) return;
    if (!player.fullOpen || player.fpPage !== 1 || !player.current) return;
    try { player.lyricRaf = requestAnimationFrame(lyricProgressFrame); } catch (e) { player.lyricRaf = 0; }
  }
  function lyricStateHtml(kind, message) {
    if (kind === 'loading') {
      let sk = '';
      for (let i = 0; i < 7; i++) {
        const w = [78, 58, 90, 66, 84, 54, 72][i];
        sk += '<div class="fp-lyric-skeleton-row' + (i === 2 ? ' is-active' : '') + '" style="width:' + w + '%"></div>';
      }
      return '<div class="fp-lyrics-skeleton" role="status" aria-label="歌词加载中">' + sk + '</div>';
    }
    if (kind === 'error') {
      return '<div class="fp-lyrics-state is-error" role="status">' +
        '<span class="fp-lyrics-state-ic">' + icon('alert') + '</span>' +
        '<strong class="fp-lyrics-state-title">歌词加载失败</strong>' +
        '<span class="fp-lyrics-state-sub">' + esc(message || '请检查网络后重试') + '</span>' +
        '<button class="fp-lyric-retry" type="button" data-action="lyric-retry">' + icon('refresh') + '<span>重试</span></button>' +
      '</div>';
    }
    return '<div class="fp-lyrics-state" role="status">' +
      '<span class="fp-lyrics-state-ic">' + icon('note') + '</span>' +
      '<strong class="fp-lyrics-state-title">暂无歌词</strong>' +
      '<span class="fp-lyrics-state-sub">这首歌暂未提供歌词，换个版本或稍后再试</span>' +
    '</div>';
  }
  function updateFullPlayerLyric(force) {
    if (!player.fullOpen || !player.current) return;
    const box = qs('#fp-lyric');
    const list = qs('#fp-lyrics-list');
    if (!box && !list) return;
    const lines = player.lyrics || [];
    const meta = player.meta || null;
    const loading = !!(meta && meta.loading);
    const metaError = meta && meta.error ? String(meta.error) : '';
    const previewWrap = qs('#fp-lyric-preview');
    if (!lines.length) {
      const kind = loading ? 'loading' : (metaError ? 'error' : 'empty');
      const msg = loading ? '歌词加载中…' : (metaError ? '歌词加载失败' : '暂无歌词');
      if (box && (force || box.dataset.kind !== kind || box.textContent !== msg)) {
        box.dataset.kind = kind;
        box.dataset.idx = '';
        box.textContent = msg;
      }
      if (previewWrap) previewWrap.classList.remove('is-interlude');
      if (list) {
        const sig = 'state:' + kind + ':' + msg;
        if (force || list.dataset.sig !== sig) {
          list.dataset.sig = sig;
          list.innerHTML = lyricStateHtml(kind, metaError);
          player.lyricRenderedIndex = -99;
          player.lyricActiveRow = null;
        }
        list.classList.toggle('is-state', true);
      }
      player.lyricIndex = -2;
      syncLyricReturnBtn();
      return;
    }
    const t = lyricNowSeconds();
    const idx = findLyricIndex(t);
    if (box && (force || box.dataset.kind !== 'lrc' || box.dataset.idx !== String(idx))) {
      box.dataset.kind = 'lrc';
      box.dataset.idx = String(idx);
      box.textContent = idx < 0 ? '♪ 前奏' : lines[idx].text;
      if (previewWrap) {
        previewWrap.classList.remove('is-swap');
        if (!force) { void previewWrap.offsetWidth; previewWrap.classList.add('is-swap'); }
      }
    }
    if (previewWrap) previewWrap.classList.toggle('is-interlude', idx < 0 || lyricIsGap(lines[idx], t, idx + 1 < lines.length ? lines[idx + 1] : null));
    if (list) {
      list.classList.toggle('is-state', false);
      const sig = lines.length + '|' + (lines[0].words ? 'w' : 'l') + '|' + lines[0].text + '|' + lines[lines.length - 1].text;
      if (force || list.dataset.sig !== sig) {
        list.dataset.sig = sig;
        let html = '';
        for (let i = 0; i < lines.length; i++) {
          html += '<button class="fp-lyric-row" type="button" data-action="lyric-seek" data-i="' + i + '" data-t="' + attr(String(lines[i].t)) + '" aria-label="跳到 ' + attr(lines[i].text.trim()) + '">' +
            '<span class="fp-lyric-text">' + esc(lines[i].text) + '</span></button>';
        }
        list.innerHTML = html;
        player.lyricRenderedIndex = -99;
        player.lyricActiveRow = null;
      }
      const activeChanged = idx !== player.lyricRenderedIndex;
      if (force || activeChanged) {
        const rows = list.querySelectorAll('.fp-lyric-row');
        for (let i = 0; i < rows.length; i++) {
          const on = i === idx;
          rows[i].classList.toggle('active', on);
          rows[i].classList.toggle('past', idx >= 0 && i < idx);
          if (on) rows[i].setAttribute('aria-current', 'true'); else rows[i].removeAttribute('aria-current');
        }
        player.lyricRenderedIndex = idx;
        player.lyricActiveRow = idx >= 0 ? list.querySelector('.fp-lyric-row[data-i="' + idx + '"]') : null;
        if (activeChanged && idx >= 0 && !force) pulseLyricGlow();
        if (player.fpPage === 1 && !player.lyricManual) scrollFullPlayerLyrics(idx, !!force);
        else syncLyricReturnBtn();
      }
      const row = player.lyricActiveRow;
      if (row && idx >= 0) {
        const next = idx + 1 < lines.length ? lines[idx + 1] : null;
        row.style.setProperty('--line-p', (lyricLineProgress(lines[idx], t) * 100).toFixed(2) + '%');
        row.classList.toggle('is-gap', lyricIsGap(lines[idx], t, next));
      }
    }
    player.lyricIndex = idx;
    if (player.playing && player.fpPage === 1) ensureLyricProgressLoop();
  }
  function isCurrentSongLiked() {
    const cur = player.current;
    if (!cur) return false;
    const sid = String(cur.songId || '');
    if (!sid) return false;
    return state.likes.some(function (r) { return String(r.songId || '') === sid; });
  }
  function updateFullPlayerHeart() {
    const liked = isCurrentSongLiked();
    ['#fp-heart-btn', '#fp-heart-lyrics'].forEach(function (sel) {
      const fp = qs(sel);
      if (!fp) return;
      fp.classList.toggle('liked', liked);
      fp.setAttribute('aria-pressed', liked ? 'true' : 'false');
      fp.setAttribute('aria-label', liked ? '取消喜欢' : '喜欢');
    });
    const mini = qs('#player-mini-like');
    if (mini) {
      mini.classList.toggle('liked', liked);
      mini.setAttribute('aria-pressed', liked ? 'true' : 'false');
      mini.setAttribute('aria-label', liked ? '取消喜欢' : '喜欢');
    }
    pushMediaState(false);
  }
  function syncFullPlayerState() {
    const el = qs('#fp-full');
    if (!el || !player.current) return;
    const playingNow = !!player.playing && !player.loading;
    el.classList.toggle('is-playing', playingNow);
    el.classList.toggle('is-loading', !!player.loading);
    el.classList.toggle('is-error', !!player.error);
    const btn = qs('#fp-play-btn');
    if (btn) {
      btn.disabled = !!player.loading;
      btn.innerHTML = player.loading ? spinnerHTML('fp-spin') : icon(player.playing ? 'pause' : 'play');
      btn.setAttribute('aria-label', player.playing ? '暂停' : '播放');
    }
    const mode = currentPlayMode();
    const qCount = qs('#fp-queue-count');
    if (qCount) qCount.textContent = '共 ' + player.queue.length + ' 首 · ' + playModeLabel(mode);
    const modeBtn = qs('#fp-mode-btn');
    if (modeBtn) {
      modeBtn.classList.toggle('active', mode !== PLAY_MODE_ORDER);
      modeBtn.innerHTML = icon(PLAY_MODE_ICONS[mode]);
      modeBtn.setAttribute('data-mode', mode);
      modeBtn.setAttribute('aria-label', '播放模式：' + playModeLabel(mode));
      modeBtn.setAttribute('aria-pressed', mode !== PLAY_MODE_ORDER ? 'true' : 'false');
    }
    const trial = qs('#fp-trial-chip');
    if (trial) trial.classList.toggle('hidden', !player.trial);
    const qChip = qs('#fp-quality-chip');
    if (qChip) {
      qChip.innerHTML = '<span>音质 ' + esc(currentQualityLabel()) + '</span>' + icon('chevron-down');
      qChip.setAttribute('aria-label', '音质选择，当前' + currentQualityLabel());
    }
    const qIdx = qs('.fp-q-row.current .fp-q-idx');
    if (qIdx) {
      qIdx.innerHTML = player.loading ? spinnerHTML('tiny on-brand') : icon(player.playing ? 'pause' : 'play');
    }
    updateFullPlayerHeart();
  }
  function setFpPage(idx, instant) {
    if (!player.fullOpen) return;
    const page = Math.max(0, Math.min(2, Number(idx) || 0));
    player.fpPage = page;
    const pager = qs('#fp-pager');
    const track = qs('#fp-track');
    if (pager && track) {
      const w = pager.clientWidth || window.innerWidth || 390;
      pager.classList.toggle('is-dragging', !!instant);
      track.style.transform = 'translate3d(' + (-page * w) + 'px,0,0)';
      if (instant) {
        requestAnimationFrame(function () {
          const p2 = qs('#fp-pager');
          if (p2) p2.classList.remove('is-dragging');
        });
      }
    }
    document.querySelectorAll('.fp-pager-dot').forEach(function (b) {
      const on = Number(b.dataset.page) === page;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.setAttribute('tabindex', on ? '0' : '-1');
    });
    const fp = qs('#fp-full');
    if (fp) fp.dataset.page = String(page);
    if (page === 1) {
      player.lyricRenderedIndex = -99;
      player.lyricActiveRow = null;
      updateFullPlayerLyric(true);
      syncLyricReturnBtn();
      if (player.playing) ensureLyricProgressLoop();
    } else {
      stopLyricProgressLoop();
      syncLyricReturnBtn();
    }
  }
  function currentQualityLabel() {
    if (player.actualQuality) return QUALITY_LABELS[normalizeQuality(player.actualQuality)] || player.qualityLabel || '标准';
    return QUALITY_LABELS[qualityPref()];
  }

  // ── 歌手信息页（v0.5.35：在线资料 + 平台/账号隔离 + 本地降级）────────────
  const ARTIST_SONG_PAGE_SIZE = 30;
  const ARTIST_ALBUM_PAGE_SIZE = 30;
  const ARTIST_CACHE_TTL = 10 * 60 * 1000;
  let artistRequestSeq = 0;
  const artistPending = Object.create(null);

  function artistNameParts(raw) {
    const s = String(raw || '').trim();
    if (!s || s === '未知歌手') return [];
    return s.split(/\s*(?:\/|、|&|＆|,|，|;|；|\+|\bfeat\.?\b|\bft\.?\b|\s+x\s+)\s*/i)
      .map(function (p) { return p.trim(); })
      .filter(Boolean);
  }
  function primaryArtistName(raw) {
    const parts = artistNameParts(raw);
    if (parts.length) return parts[0];
    const s = String(raw || '').trim();
    return s || '未知歌手';
  }
  function normalizeArtistKey(v) {
    return String(v || '').trim().replace(/\s+/g, ' ').toLowerCase();
  }
  function trackMatchesArtist(track, name) {
    const target = normalizeArtistKey(primaryArtistName(name));
    if (!target) return false;
    const raw = String(track && track.artist || '');
    if (normalizeArtistKey(raw) === target) return true;
    return artistNameParts(raw).some(function (p) { return normalizeArtistKey(p) === target; });
  }
  function artistTrackObject(src, platform) {
    if (!src) return null;
    const pick = function () {
      for (let i = 0; i < arguments.length; i++) {
        const v = arguments[i];
        if (v != null && String(v).trim() !== '') return String(v).trim();
      }
      return '';
    };
    const title = pick(src.title, src['歌名']);
    const songId = pick(src.songId, src.song_id);
    const mid = pick(src.mid);
    if (!title && !songId && !mid) return null;
    return {
      songId: songId,
      mid: mid,
      songType: Number(src.songType || src.song_type || 0),
      title: title || '未知歌曲',
      artist: pick(src.artist, src['歌手']) || '未知歌手',
      album: pick(src.album, src['专辑']),
      albumId: pick(src.albumId, src['专辑id'], src.albumMid, src['专辑mid']),
      year: pick(src.year, src['发行时间']),
      vip: !!src.vip,
      sourcePlatform: (platform === 'qq' || platform === 'netease') ? platform : trackPlatform(src)
    };
  }
  function artistLocalTracksFor(name, platform) {
    const key = normalizeArtistKey(primaryArtistName(name));
    const out = [];
    const seen = Object.create(null);
    function add(src, forcedPlatform) {
      const p = forcedPlatform || trackPlatform(src);
      if (p !== platform) return;
      const t = artistTrackObject(src, platform);
      if (!t || !trackMatchesArtist(t, key)) return;
      const dedupe = (t.songId ? 'id:' + t.songId : (t.mid ? 'mid:' + t.mid : 'k:' + t.title + '|' + t.artist));
      if (seen[dedupe]) return;
      seen[dedupe] = true;
      out.push(t);
    }
    if (player.current) add(player.current);
    (player.queue || []).forEach(function (t) { add(t, t && t.sourcePlatform ? String(t.sourcePlatform) : undefined); });
    if (state.activePlatform === platform) {
      if (ui.playlistDetail && ui.playlistDetail.tracks) ui.playlistDetail.tracks.forEach(function (t) { add(t, platform); });
      (state.likes || []).forEach(function (row) { add(likesRowTrack(row), platform); });
      (state.playlists || []).forEach(function (pl) {
        (pl && pl.detailTracks || []).forEach(function (t) { add(t, platform); });
      });
    }
    return out;
  }
  function artistGenreTags(name, platform) {
    if (platform !== state.activePlatform) return [];
    const freq = Object.create(null);
    (state.likes || []).forEach(function (row) {
      if (!trackMatchesArtist(row, name)) return;
      (row.labels || []).forEach(function (l) {
        const s = String(l && l.small || '').trim();
        if (!s || s === UNCLS_SMALL || s === '其他风格') return;
        freq[s] = (freq[s] || 0) + 1;
      });
    });
    return Object.keys(freq).sort(function (a, b) { return freq[b] - freq[a] || a.localeCompare(b); }).slice(0, 3);
  }
  function artistLocalAlbumsFor(tracks) {
    const map = Object.create(null);
    const out = [];
    (tracks || []).forEach(function (t) {
      const name = String(t && t.album || '').trim() || '未知专辑';
      if (!map[name]) {
        map[name] = { name: name, count: 0, year: String(t.year || ''), track: t };
        out.push(map[name]);
      }
      map[name].count++;
      if (!map[name].year && t.year) map[name].year = String(t.year);
    });
    return out;
  }
  function artistCoverUrl() {
    if (artistView.mode === 'online' && artistView.profile && artistView.profile.avatar) {
      return String(artistView.profile.avatar);
    }
    const cur = player.current;
    if (!cur || trackPlatform(cur) !== artistView.platform || !trackMatchesArtist(cur, artistView.name)) return '';
    const meta = trackMetaFor(cur);
    if (meta && meta.cover && player.coverFailedKey !== trackMetaKey(cur)) return String(meta.cover);
    return '';
  }
  function artistIsOnline() {
    return artistView.mode === 'online';
  }
  function artistTrackPlayable(t, platform) {
    const p = platform || artistView.platform;
    const sid = String(t && t.songId || '').trim();
    if (/^\d+$/.test(sid)) return true;
    if (p === 'qq' && String(t && t.mid || '').trim()) return true;
    return false;
  }
  function artistVisibleRows() {
    if (artistView.albumId || artistView.localAlbumName) {
      return artistView.albumTracks || [];
    }
    if (artistIsOnline()) {
      if (artistView.tab === 'all') return artistView.songs || [];
      if (artistView.tab === 'albums') return [];
      return artistView.hotSongs || [];
    }
    if (artistView.tab === 'albums') return [];
    return artistView.localTracks || [];
  }
  function artistFilteredTracks() {
    const q = String(artistView.query || '').trim().toLowerCase();
    if (artistView.localAlbumName) {
      return (artistView.albumTracks || []).filter(function (t) {
        return !q || [t.title, t.album, t.year].join(' ').toLowerCase().indexOf(q) >= 0;
      });
    }
    if (artistView.albumId) {
      return (artistView.albumTracks || []).filter(function (t) {
        return !q || [t.title, t.album, t.year].join(' ').toLowerCase().indexOf(q) >= 0;
      });
    }
    return artistVisibleRows().filter(function (t) {
      if (!q) return true;
      return [t.title, t.album, t.year].join(' ').toLowerCase().indexOf(q) >= 0;
    });
  }
  function artistPlayableRows(rows) {
    const out = [];
    const seen = Object.create(null);
    (rows || artistFilteredTracks()).forEach(function (t) {
      if (!artistTrackPlayable(t, artistView.platform)) return;
      const k = String(t.songId || '') + '|' + String(t.mid || '');
      if (seen[k]) return;
      seen[k] = true;
      out.push(artistTrackObject(t, artistView.platform));
    });
    return out;
  }
  function artistPlaylistId() {
    return 'artist:' + (artistView.platform || 'netease') + ':' + (artistView.artistId || normalizeArtistKey(artistView.name));
  }
  function isArtistTrackActive(t) {
    if (!t || !player.current) return false;
    if (trackPlatform(t) !== trackPlatform(player.current)) return false;
    const sid = String(t.songId || ''), curSid = String(player.current.songId || '');
    if (sid && curSid && sid === curSid) return true;
    const mid = String(t.mid || '');
    return !!(mid && String(player.current.mid || '') === mid);
  }
  function artistTrackSub(t) {
    const parts = [];
    if (String(t.album || '').trim()) parts.push(String(t.album).trim());
    if (t.year) parts.push(String(t.year));
    if (artistIsOnline() && t.vip) parts.push('VIP');
    return parts.join(' · ');
  }
  function artistTrackListHtml(rows) {
    if (!rows.length) return '';
    const html = rows.map(function (t, idx) {
      const active = isArtistTrackActive(t);
      const canPlay = artistTrackPlayable(t, artistView.platform);
      const badges = [];
      if (active) badges.push('<span class="artist-track-badge">当前歌曲</span>');
      else if (t.vip && artistIsOnline()) badges.push('<span class="artist-track-badge vip">VIP</span>');
      if (!canPlay) badges.push('<span class="artist-track-badge muted">不可播放</span>');
      if (!active && canPlay) badges.push('<span class="artist-track-go">' + icon('play') + '</span>');
      return '<button class="artist-track' + (active ? ' current' : '') + (!canPlay ? ' unplayable' : '') + '" type="button" data-action="artist-track-play" data-index="' + idx + '" aria-label="' + (active ? '暂停或继续 ' : '播放 ') + attr(t.title || '未知歌曲') + '">' +
        songCoverHtml(t, 'artist-track-cover', idx) +
        '<span class="artist-track-main"><span class="artist-track-title">' + esc(t.title || '未知歌曲') + '</span><span class="artist-track-sub">' + esc(artistTrackSub(t) || t.artist || '') + '</span></span>' +
        badges.join('') +
      '</button>';
    }).join('');
    return '<div class="artist-track-list">' + html + '</div>';
  }
  function artistEmptyHtml(iconName, title, sub, actionHtml) {
    return '<div class="artist-empty"><div class="artist-empty-icon">' + icon(iconName) + '</div>' +
      '<div class="artist-empty-title">' + esc(title) + '</div>' +
      (sub ? '<div class="artist-empty-sub">' + esc(sub) + '</div>' : '') +
      (actionHtml || '') + '</div>';
  }
  function artistSongsResultsHtml() {
    if (artistView.albumId || artistView.localAlbumName) {
      if (artistView.albumLoading) return artistEmptyHtml('note', '正在加载专辑曲目…', '正在读取' + artistView.platformName + '的专辑歌曲');
      if (artistView.albumError) {
        return artistEmptyHtml('note', '专辑曲目加载失败', artistView.albumError,
          '<button class="btn btn-secondary btn-sm" type="button" data-action="artist-album-back">返回专辑列表</button>');
      }
    } else if (artistView.tab === 'all' && artistView.songsError) {
      return artistEmptyHtml('note', '全部歌曲加载失败', artistView.songsError,
        '<button class="btn btn-secondary btn-sm" type="button" data-action="artist-retry">重试</button>');
    }
    const rows = artistFilteredTracks();
    if (!rows.length) {
      const filtered = !!String(artistView.query || '').trim();
      if (filtered) {
        return artistEmptyHtml('search', '没有匹配的歌曲', '换个关键词，或清除当前搜索。',
          '<button class="btn btn-secondary btn-sm" type="button" data-action="artist-clear-search">清除搜索</button>');
      }
      if (artistIsOnline() && artistView.tab === 'hot' && !artistView.profileLoaded) {
        return artistEmptyHtml('note', '正在加载热门歌曲…', '稍候会显示' + artistView.platformName + '的歌手热门歌曲');
      }
      if (artistIsOnline() && artistView.tab === 'all' && !artistView.songsLoaded) {
        return artistEmptyHtml('note', '正在加载全部歌曲…', '正在读取' + artistView.platformName + '的歌手歌曲');
      }
      return artistEmptyHtml('note', artistIsOnline() ? '这个平台暂时没有返回歌曲' : '还没有这位歌手的本地歌曲',
        artistIsOnline() ? '不会用其他平台的资料补齐。' : '在喜欢或歌单里收录这位歌手的歌曲后，会显示在这里。');
    }
    const list = artistTrackListHtml(rows);
    const showMore = artistIsOnline() && artistView.tab === 'all' && !artistView.albumId && artistView.hasMoreSongs;
    return list + (showMore ? '<button class="artist-more-btn" type="button" data-action="artist-load-more"' + (artistView.loadingMore ? ' disabled' : '') + '>' + (artistView.loadingMore ? '正在加载…' : '加载更多歌曲') + '</button>' : '');
  }
  function artistAlbumCoverHtml(a, idx) {
    const cover = String(a && (a.cover || a.avatar) || '');
    const base = songCoverHtml({ title: String(a && a.name || '专辑') }, 'artist-album-cover', idx);
    if (!cover) return base;
    return base.replace('</span>', '<img class="cover-img" src="' + attr(cover) + '" alt="" draggable="false" onerror="this.remove()"></span>');
  }
  function artistAlbumsHtml() {
    if (!artistIsOnline()) {
      const albums = artistLocalAlbumsFor(artistView.localTracks || []);
      if (!albums.length) return artistSongsResultsHtml();
      return '<div class="artist-album-grid">' + albums.map(function (a, idx) {
        return '<button class="artist-album-card" type="button" data-action="artist-album-open" data-album="' + attr(a.name) + '" aria-label="查看专辑：' + attr(a.name) + '">' +
          songCoverHtml(a.track, 'artist-album-cover', idx) +
          '<span class="artist-album-name">' + esc(a.name) + '</span>' +
          '<span class="artist-album-sub">' + a.count + ' 首' + (a.year ? ' · ' + esc(a.year) : '') + '</span>' +
        '</button>';
      }).join('') + '</div>';
    }
    if (artistView.albumsError) {
      return artistEmptyHtml('note', '专辑列表加载失败', artistView.albumsError,
        '<button class="btn btn-secondary btn-sm" type="button" data-action="artist-retry">重试</button>');
    }
    const albums = artistView.albums || [];
    if (!albums.length) {
      if (!artistView.albumsLoaded) return artistEmptyHtml('note', '正在加载专辑…', '正在读取' + artistView.platformName + '的歌手专辑');
      return artistEmptyHtml('note', '暂无专辑', '当前平台没有返回这位歌手的专辑。');
    }
    const html = '<div class="artist-album-grid">' + albums.map(function (a, idx) {
      const sub = [a.year || '', a.trackCount ? a.trackCount + ' 首' : ''].filter(Boolean).join(' · ');
      return '<button class="artist-album-card" type="button" data-action="artist-album-open" data-album-id="' + attr(a.platformAlbumId || '') + '" data-album-name="' + attr(a.name || '专辑') + '" aria-label="查看专辑：' + attr(a.name || '未知专辑') + '">' +
        artistAlbumCoverHtml(a, idx) +
        '<span class="artist-album-name">' + esc(a.name || '未知专辑') + '</span>' +
        '<span class="artist-album-sub">' + esc(sub || '专辑') + '</span>' +
      '</button>';
    }).join('') + '</div>';
    return html + (artistView.hasMoreAlbums ? '<button class="artist-more-btn" type="button" data-action="artist-load-more"' + (artistView.loadingMore ? ' disabled' : '') + '>' + (artistView.loadingMore ? '正在加载…' : '加载更多专辑') + '</button>' : '');
  }
  function artistAlbumViewHtml() {
    const title = artistView.albumTitle || artistView.localAlbumName || '专辑';
    const head = '<div class="artist-album-head"><button class="artist-album-back" type="button" data-action="artist-album-back">' + icon('chevron-left') + '<span>返回</span></button>' +
      '<div class="artist-album-head-main"><div class="artist-album-head-title">' + esc(title) + '</div>' +
      '<div class="artist-album-head-sub">' + esc(artistView.platformName) + ' · 专辑曲目</div></div></div>';
    return head + '<div id="artist-tab-results">' + artistSongsResultsHtml() + '</div>';
  }
  function artistTabBodyHtml() {
    if (artistView.albumId || artistView.localAlbumName) return artistAlbumViewHtml();
    if (artistView.tab === 'albums') return artistAlbumsHtml();
    const rows = artistFilteredTracks();
    const hasQuery = !!String(artistView.query || '').trim();
    const searchBar = (rows.length || hasQuery || artistView.tab === 'all') ? '<div class="artist-search"><div class="search-box">' + icon('search') +
        '<input id="artist-search-input" type="text" inputmode="search" enterkeyhint="search" placeholder="在' + attr(artistView.platformName) + '的歌曲中筛选" value="' + attr(artistView.query) + '" autocomplete="off" autocapitalize="off" spellcheck="false">' +
        '<button class="search-clear ' + (artistView.query ? '' : 'hidden') + '" id="artist-search-clear" type="button" data-action="artist-clear-search" aria-label="清空搜索">' + icon('x') + '</button>' +
      '</div></div>' : '';
    return searchBar + '<div id="artist-tab-results">' + artistSongsResultsHtml() + '</div>';
  }
  function artistStatsHtml() {
    if (artistIsOnline()) {
      const p = artistView.profile || {};
      const parts = [];
      if (p.songCount) parts.push('<span><b>' + esc(String(p.songCount)) + '</b> 首歌曲</span>');
      if (p.albumCount) parts.push('<span><b>' + esc(String(p.albumCount)) + '</b> 张专辑</span>');
      if (p.fans != null && p.fans !== '') {
        const n = Number(p.fans);
        const label = isFinite(n) && n >= 10000 ? (n / 10000).toFixed(1).replace(/\.0$/, '') + ' 万粉丝' : (isFinite(n) ? n + ' 粉丝' : String(p.fans));
        parts.push('<span><b>' + esc(label) + '</b></span>');
      }
      if (p.area) parts.push('<span>' + esc(String(p.area)) + '</span>');
      return parts.length ? parts.join('<span class="artist-stat-dot">·</span>') : '<span>当前平台未提供更多资料</span>';
    }
    const tracks = artistView.localTracks || [];
    const albums = artistLocalAlbumsFor(tracks);
    return '<span><b>' + tracks.length + '</b> 首歌曲</span><span class="artist-stat-dot">·</span><span><b>' + albums.length + '</b> 张专辑</span><span class="artist-stat-dot">·</span><span>本地曲库</span>';
  }
  function artistHeroTagsHtml() {
    if (artistIsOnline()) {
      const p = artistView.profile || {};
      const tags = [];
      if (p.foreignName) tags.push(p.foreignName);
      (p.aliases || []).forEach(function (x) { if (x && tags.length < 4 && tags.indexOf(String(x)) < 0) tags.push(String(x)); });
      (p.tags || []).forEach(function (x) { if (x && tags.length < 5 && tags.indexOf(String(x)) < 0) tags.push(String(x)); });
      return tags.length ? '<div class="artist-tags">' + tags.map(function (t) { return '<span class="artist-tag">' + esc(t) + '</span>'; }).join('') + '</div>' : '';
    }
    const tags = artistGenreTags(artistView.name, artistView.platform);
    return tags.length ? '<div class="artist-tags">' + tags.map(function (t) { return '<span class="artist-tag">' + esc(t) + '</span>'; }).join('') + '</div>' : '';
  }
  function artistDescHtml() {
    if (!artistIsOnline()) return '';
    const p = artistView.profile || {};
    const desc = String(p.description || p.briefDesc || '').trim();
    if (!desc) return '';
    const long = desc.length > 110;
    const shown = (artistView.descOpen || !long) ? desc : desc.slice(0, 110).replace(/\s+$/, '') + '…';
    return '<div class="artist-bio"><div class="artist-bio-text">' + esc(shown) + '</div>' +
      (long ? '<button class="artist-bio-toggle" type="button" data-action="artist-desc-toggle">' + (artistView.descOpen ? '收起简介' : '展开简介') + '</button>' : '') + '</div>';
  }
  function artistPageHtml() {
    const name = artistView.name || '未知歌手';
    const platformName = artistView.platformName || platformLabelOf(artistView.platform);
    const online = artistIsOnline();
    const profile = artistView.profile || {};
    const cover = artistCoverUrl();
    const initial = Array.from(name)[0] || '♪';
    const h = songHash({ title: name, artist: platformName });
    const h1 = h % 360;
    const h2 = (h1 + 44 + (h % 37)) % 360;
    const tab = artistView.tab || 'songs';
    const onlineTabs = [
      ['hot', '热门', (artistView.hotSongs || []).length],
      ['all', '全部', artistView.songTotal || (artistView.songs || []).length],
      ['albums', '专辑', artistView.albumTotal || (artistView.albums || []).length]
    ];
    const localAlbums = artistLocalAlbumsFor(artistView.localTracks || []);
    const tabs = online ? onlineTabs : [['songs', '本地歌曲', (artistView.localTracks || []).length], ['albums', '本地专辑', localAlbums.length]];
    const tabBtn = function (t) {
      const on = tab === t[0];
      return '<button class="artist-tab' + (on ? ' active' : '') + '" type="button" role="tab" aria-selected="' + (on ? 'true' : 'false') + '" data-action="artist-tab" data-tab="' + t[0] + '"><span>' + esc(t[1]) + '</span><span class="artist-tab-count">' + esc(String(t[2])) + '</span></button>';
    };
    const subtitle = online ? (platformName + ' · 在线歌手资料') : '本地曲库 · 未加载在线资料';
    const playable = artistPlayableRows().length;
    const heroImg = cover ? '<img class="artist-hero-img" src="' + attr(cover) + '" alt="" draggable="false" onerror="this.remove()">' : '<span class="artist-hero-letter" aria-hidden="true">' + esc(initial) + '</span>';
    let bodyHtml = '';
    if (artistView.loading && !artistView.profileLoaded) {
      bodyHtml = artistEmptyHtml('note', '正在加载' + platformName + '歌手资料…', '只读取当前登录平台与当前账号的资料，不跨平台补齐。');
    } else if (artistView.error && !artistView.profileLoaded) {
      bodyHtml = artistEmptyHtml('note', '无法加载在线歌手主页', artistView.error,
        '<button class="btn btn-secondary btn-sm" type="button" data-action="artist-retry">重试</button>' +
        '<button class="btn btn-ghost btn-sm" type="button" data-action="artist-open-local">查看本地歌曲</button>');
    } else if (artistView.notice && !artistView.profileLoaded && !online) {
      bodyHtml = (artistView.localTracks || []).length ? artistTabBodyHtml() : artistEmptyHtml('note', '没有本地歌曲', '当前账号的本地曲库里暂时没有匹配这位歌手的歌曲。');
    } else if (artistView.tab === 'albums' && !artistView.albumId) {
      bodyHtml = artistAlbumsHtml();
    } else {
      bodyHtml = artistTabBodyHtml();
    }
    return '<div class="artist-page" id="artist-page" role="dialog" aria-modal="true" aria-label="歌手：' + attr(name) + '" style="--ap-h1:' + h1 + ';--ap-h2:' + h2 + '">' +
      '<div class="artist-hero">' +
        heroImg +
        '<div class="artist-hero-scrim" aria-hidden="true"></div>' +
        '<div class="artist-topbar">' +
          '<button class="artist-icon-btn" type="button" data-action="artist-close" aria-label="返回播放页">' + icon('chevron-left') + '</button>' +
          '<span class="artist-topbar-label">' + esc(platformName) + ' · 歌手</span>' +
          '<span class="artist-topbar-spacer" aria-hidden="true"></span>' +
        '</div>' +
        '<div class="artist-hero-main">' +
          '<div class="artist-role"><span class="artist-platform-dot ' + attr(artistView.platform) + '"></span>' + esc(subtitle) + '</div>' +
          '<h1 class="artist-name">' + esc(name) + '</h1>' +
          '<div class="artist-stats">' + artistStatsHtml() + '</div>' +
          artistHeroTagsHtml() +
        '</div>' +
      '</div>' +
      '<div class="artist-body">' +
        (artistView.notice ? '<div class="artist-notice">' + esc(artistView.notice) + '</div>' : '') +
        artistDescHtml() +
        '<div class="artist-actions">' +
          '<button class="artist-play-btn" type="button" data-action="artist-play-all"' + (playable && !artistView.loading ? '' : ' disabled') + '>' + icon('play') + '<span>播放全部</span></button>' +
          '<button class="artist-shuffle-btn" type="button" data-action="artist-shuffle"' + (playable && !artistView.loading ? '' : ' disabled') + '>' + icon('shuffle') + '<span>随机播放</span></button>' +
        '</div>' +
        '<div class="artist-tabs" role="tablist" aria-label="歌手内容">' +
          tabs.map(tabBtn).join('') +
        '</div>' +
        '<div class="artist-content" id="artist-content">' + bodyHtml + '</div>' +
      '</div>' +
    '</div>';
  }
  function renderArtistPage(keepScroll) {
    const root = qs('#artist-root');
    if (!root) return;
    if (!artistView.open) { root.innerHTML = ''; syncModalA11y(); return; }
    const oldContent = qs('#artist-content');
    const scrollTop = keepScroll && oldContent ? oldContent.scrollTop : 0;
    root.innerHTML = artistPageHtml();
    if (keepScroll) {
      const content = qs('#artist-content');
      if (content) content.scrollTop = scrollTop;
    }
    syncModalA11y();
  }
  function refreshArtistHeroCover() {
    if (!artistView.open) return;
    const hero = qs('#artist-root .artist-hero');
    if (!hero) return;
    const cover = artistCoverUrl();
    if (!cover) return;
    const img = hero.querySelector('.artist-hero-img');
    if (img) {
      if (img.getAttribute('src') !== cover) img.setAttribute('src', cover);
      return;
    }
    const letter = hero.querySelector('.artist-hero-letter');
    if (letter) letter.remove();
    const next = document.createElement('img');
    next.className = 'artist-hero-img';
    next.src = cover;
    next.alt = '';
    next.draggable = false;
    next.addEventListener('error', function () { next.remove(); });
    hero.insertBefore(next, hero.firstChild);
  }
  function refreshArtistTrackResults() {
    if (!artistView.open) return;
    const box = qs('#artist-tab-results') || qs('#artist-content');
    if (!box) return;
    box.innerHTML = artistSongsResultsHtml();
  }
  function artistContextValid(platform, account) {
    if (!artistView.open) return false;
    if (artistView.platform !== platform) return false;
    if (artistView.account !== account) return false;
    if (!platformMetaFor(platform).loggedIn) return false;
    return accountIdOf(platform) === account;
  }
  function artistPlatformName(p) {
    return platformLabelOf(p);
  }
  function artistCacheKey(platform, account, artistId) {
    return platform + '|' + account + '|' + artistId;
  }
  function artistNameKey(platform, account, name) {
    return platform + '|' + account + '|' + normalizeArtistKey(name);
  }
  function artistSaveCache(platform, account, artistId) {
    if (!artistView.online || !artistView.profileLoaded) return;
    const key = artistCacheKey(platform, account, artistId);
    artistView.cache[key] = {
      at: Date.now(),
      data: {
        profile: artistView.profile ? Object.assign({}, artistView.profile) : null,
        hotSongs: (artistView.hotSongs || []).slice(0, 60),
        songs: (artistView.songs || []).slice(0, 120),
        albums: (artistView.albums || []).slice(0, 90),
        songTotal: artistView.songTotal || 0,
        albumTotal: artistView.albumTotal || 0,
        hasMoreSongs: !!artistView.hasMoreSongs,
        hasMoreAlbums: !!artistView.hasMoreAlbums,
        songsLoaded: !!artistView.songsLoaded,
        albumsLoaded: !!artistView.albumsLoaded,
        songPage: artistView.songPage || 1,
        albumPage: artistView.albumPage || 1
      }
    };
    const keys = Object.keys(artistView.cache);
    if (keys.length > 24) {
      keys.sort(function (a, b) { return (artistView.cache[a].at || 0) - (artistView.cache[b].at || 0); });
      for (let i = 0; i < keys.length - 20; i++) delete artistView.cache[keys[i]];
    }
  }
  function artistApplyData(data, platform, account, artistId) {
    artistView.mode = 'online';
    artistView.artistId = String(artistId || '');
    artistView.profile = data.profile || null;
    artistView.profileLoaded = !!data.profile;
    const p = artistView.profile || {};
    artistView.hotSongs = (data.hotSongs || []).map(function (t) { return artistTrackObject(t, platform); }).filter(Boolean);
    artistView.songs = (data.songs || []).map(function (t) { return artistTrackObject(t, platform); }).filter(Boolean);
    artistView.albums = (data.albums || []).filter(function (a) { return a && a.sourcePlatform === platform; }).map(function (a) { return Object.assign({}, a, { sourcePlatform: platform }); });
    artistView.songTotal = Number(data.songTotal || p.songCount || artistView.hotSongs.length || 0);
    artistView.albumTotal = Number(data.albumTotal || p.albumCount || artistView.albums.length || 0);
    artistView.hasMoreSongs = !!data.hasMoreSongs;
    artistView.hasMoreAlbums = !!data.hasMoreAlbums;
    artistView.songsLoaded = !!data.songsLoaded;
    artistView.albumsLoaded = !!data.albumsLoaded;
    artistView.songPage = Number(data.songPage || 1);
    artistView.albumPage = Number(data.albumPage || 1);
    artistView.loading = false;
    artistView.error = '';
    artistView.songsError = '';
    artistView.albumsError = '';
    artistView.notice = '';
    artistView.localAlbumName = '';
    artistView.albumId = '';
    artistView.albumTracks = [];
    artistView.albumError = '';
    artistView.albumLoading = false;
    artistView.platform = platform;
    artistView.account = account;
    artistView.platformName = artistPlatformName(platform);
    artistView.name = String((artistView.profile && artistView.profile.name) || artistView.name);
  }
  function artistCall(platform, action, params, cb) {
    if (!bridge || typeof bridge.getArtistData !== 'function') {
      cb({ ok: false, message: '当前版本不支持在线歌手资料' });
      return;
    }
    const reqId = 'artist-' + (++artistRequestSeq);
    artistPending[reqId] = cb;
    const payload = Object.assign({ requestId: reqId, platform: platform, action: action }, params || {});
    try {
      bridge.getArtistData(JSON.stringify(payload));
    } catch (e) {
      delete artistPending[reqId];
      cb({ ok: false, message: '调用在线歌手服务失败：' + (e && e.message ? e.message : '未知错误') });
    }
  }
  window.__onArtistData = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') return;
    const reqId = String(res.requestId || '');
    const cb = artistPending[reqId];
    if (!cb) return;
    delete artistPending[reqId];
    cb(res);
  };
  function artistLoadSongs(platform, account, artistId, page, replace) {
    return new Promise(function (resolve) {
      artistCall(platform, 'songs', { artistId: artistId, page: page, limit: ARTIST_SONG_PAGE_SIZE, order: 'hot' }, function (res) {
        if (!artistContextValid(platform, account) || artistView.artistId !== artistId) { resolve(null); return; }
        if (!res || !res.ok) {
          if (replace) { artistView.songsError = String((res && res.message) || '加载歌曲失败'); artistView.songsLoaded = true; }
          resolve(null);
          return;
        }
        if (res.sourcePlatform && res.sourcePlatform !== platform) { resolve(null); return; }
        const items = (res.items || []).map(function (t) { return artistTrackObject(t, platform); }).filter(Boolean);
        if (replace) artistView.songs = items;
        else {
          const seen = Object.create(null);
          (artistView.songs || []).forEach(function (t) { seen[String(t.songId || '') + '|' + String(t.mid || '')] = true; });
          items.forEach(function (t) {
            const k = String(t.songId || '') + '|' + String(t.mid || '');
            if (!seen[k]) { seen[k] = true; artistView.songs.push(t); }
          });
        }
        artistView.songsLoaded = true;
        artistView.songsError = '';
        artistView.songPage = page;
        artistView.songTotal = Number(res.total || artistView.songTotal || items.length);
        artistView.hasMoreSongs = !!res.hasMore;
        artistSaveCache(platform, account, artistId);
        resolve(res);
      });
    });
  }
  function artistLoadAlbums(platform, account, artistId, page, replace) {
    return new Promise(function (resolve) {
      artistCall(platform, 'albums', { artistId: artistId, page: page, limit: ARTIST_ALBUM_PAGE_SIZE }, function (res) {
        if (!artistContextValid(platform, account) || artistView.artistId !== artistId) { resolve(null); return; }
        if (!res || !res.ok) {
          if (replace) { artistView.albumsError = String((res && res.message) || '加载专辑失败'); artistView.albumsLoaded = true; }
          resolve(null);
          return;
        }
        if (res.sourcePlatform && res.sourcePlatform !== platform) { resolve(null); return; }
        const items = (res.items || []).filter(function (a) { return a && (!a.sourcePlatform || a.sourcePlatform === platform); }).map(function (a) { return Object.assign({}, a, { sourcePlatform: platform }); });
        if (replace) artistView.albums = items;
        else {
          const seen = Object.create(null);
          (artistView.albums || []).forEach(function (a) { seen[String(a.platformAlbumId || a.name || '')] = true; });
          items.forEach(function (a) {
            const k = String(a.platformAlbumId || a.name || '');
            if (!seen[k]) { seen[k] = true; artistView.albums.push(a); }
          });
        }
        artistView.albumsLoaded = true;
        artistView.albumsError = '';
        artistView.albumPage = page;
        artistView.albumTotal = Number(res.total || artistView.albumTotal || items.length);
        artistView.hasMoreAlbums = !!res.hasMore;
        artistSaveCache(platform, account, artistId);
        resolve(res);
      });
    });
  }
  function artistLoadDetail(platform, account, artistId) {
    const seq = artistView.loadSeq;
    artistView.loading = true;
    artistView.error = '';
    artistView.profileLoaded = false;
    renderArtistPage();
    artistCall(platform, 'detail', { artistId: artistId }, function (res) {
      if (seq !== artistView.loadSeq || !artistContextValid(platform, account)) return;
      if (!res || !res.ok) {
        artistView.loading = false;
        artistView.error = String((res && res.message) || '加载歌手资料失败');
        artistView.profileLoaded = false;
        renderArtistPage();
        return;
      }
      if (res.sourcePlatform && res.sourcePlatform !== platform) {
        artistView.loading = false;
        artistView.error = '平台数据不一致，已停止加载（不会混用其他平台资料）';
        renderArtistPage();
        return;
      }
      const caps = res.capabilities || {};
      artistView.mode = 'online';
      artistView.artistId = String(res.platformArtistId || artistId);
      artistView.profile = res;
      artistView.profileLoaded = true;
      artistView.hotSongs = (res.hotSongs || []).map(function (t) { return artistTrackObject(t, platform); }).filter(Boolean);
      artistView.songTotal = Number(res.songCount || artistView.hotSongs.length || 0);
      artistView.songsLoaded = false;
      artistView.albumsLoaded = false;
      artistView.albums = [];
      artistView.songs = [];
      artistView.notice = '';
      artistView.loading = false;
      artistView.tab = artistView.tab === 'albums' ? 'albums' : (artistView.tab === 'all' ? 'all' : 'hot');
      artistView.name = String(res.name || artistView.name);
      artistView.profile.capabilities = caps;
      artistSaveCache(platform, account, artistId);
      renderArtistPage();
      const jobs = [];
      if (caps.all_songs !== false) jobs.push(artistLoadSongs(platform, account, artistId, 1, true));
      if (caps.albums !== false) jobs.push(artistLoadAlbums(platform, account, artistId, 1, true));
      Promise.all(jobs).then(function () {
        if (seq !== artistView.loadSeq || !artistContextValid(platform, account)) return;
        artistSaveCache(platform, account, artistId);
        renderArtistPage(true);
      });
    });
  }
  function artistLoadOnline(platform, account, name) {
    const seq = ++artistView.loadSeq;
    artistView.mode = 'online';
    artistView.loading = true;
    artistView.error = '';
    artistView.profile = null;
    artistView.profileLoaded = false;
    artistView.hotSongs = [];
    artistView.songs = [];
    artistView.albums = [];
    artistView.songTotal = 0;
    artistView.albumTotal = 0;
    artistView.songsLoaded = false;
    artistView.albumsLoaded = false;
    artistView.songsError = '';
    artistView.albumsError = '';
    artistView.hasMoreSongs = false;
    artistView.hasMoreAlbums = false;
    artistView.notice = '';
    renderArtistPage();
    const cachedId = artistView.nameMap[artistNameKey(platform, account, name)];
    if (cachedId) {
      const cached = artistView.cache[artistCacheKey(platform, account, cachedId)];
      if (cached && Date.now() - cached.at < ARTIST_CACHE_TTL) {
        artistApplyData(cached.data, platform, account, cachedId);
        artistView.loadSeq = seq;
        renderArtistPage();
        return;
      }
    }
    artistCall(platform, 'search', { name: name, limit: 8 }, function (res) {
      if (seq !== artistView.loadSeq || !artistContextValid(platform, account)) return;
      if (!res || !res.ok) {
        artistView.loading = false;
        artistView.error = String((res && res.message) || ('在' + artistPlatformName(platform) + '搜索歌手失败'));
        renderArtistPage();
        return;
      }
      const target = normalizeArtistKey(primaryArtistName(name));
      const list = (res.items || []).filter(function (it) {
        return it && it.sourcePlatform === platform && String(it.platformArtistId || '').trim();
      });
      let hit = null;
      for (let i = 0; i < list.length; i++) { if (normalizeArtistKey(list[i].name) === target) { hit = list[i]; break; } }
      if (!hit) {
        for (let i = 0; i < list.length; i++) {
          const n = normalizeArtistKey(list[i].name);
          if (n && (n.indexOf(target) >= 0 || target.indexOf(n) >= 0)) { hit = list[i]; break; }
        }
      }
      if (!hit) hit = list[0] || null;
      if (!hit) {
        artistView.loading = false;
        artistView.error = '在' + artistPlatformName(platform) + '没有找到「' + name + '」，不会用其他平台资料代替';
        renderArtistPage();
        return;
      }
      const artistId = String(hit.platformArtistId);
      artistView.nameMap[artistNameKey(platform, account, name)] = artistId;
      const cached = artistView.cache[artistCacheKey(platform, account, artistId)];
      if (cached && Date.now() - cached.at < ARTIST_CACHE_TTL) {
        artistApplyData(cached.data, platform, account, artistId);
        renderArtistPage();
        return;
      }
      artistView.name = String(hit.name || name);
      artistView.artistId = artistId;
      artistLoadDetail(platform, account, artistId);
    });
  }
  function artistUseLocal(notice) {
    artistView.loadSeq++;
    artistView.mode = 'local';
    artistView.loading = false;
    artistView.error = '';
    artistView.profile = null;
    artistView.profileLoaded = false;
    artistView.tab = 'songs';
    artistView.albumId = '';
    artistView.localAlbumName = '';
    artistView.albumTracks = [];
    artistView.albumError = '';
    artistView.albumLoading = false;
    artistView.localTracks = artistLocalTracksFor(artistView.name, artistView.platform);
    artistView.notice = String(notice || '当前仅显示本地曲库，不借用其他平台资料');
    renderArtistPage();
  }
  function openArtistPage(rawName, opts) {
    const options = opts && typeof opts === 'object' ? opts : {};
    const cur = player.current;
    const fallback = cur && cur.artist;
    const name = primaryArtistName(rawName || fallback || '');
    if (!name || name === '未知歌手') { showToast('没有可查看的歌手名'); return; }
    const platform = (options.platform === 'qq' || options.platform === 'netease')
      ? options.platform
      : (cur ? trackPlatform(cur) : (state.activePlatform === 'qq' ? 'qq' : 'netease'));
    const pmeta = platformMetaFor(platform);
    const account = accountIdOf(platform);
    artistView.open = true;
    artistView.name = name;
    artistView.platform = platform;
    artistView.platformName = artistPlatformName(platform);
    artistView.account = account;
    artistView.artistId = '';
    artistView.tab = 'songs';
    artistView.query = '';
    artistView.album = '';
    artistView.albumId = '';
    artistView.albumTitle = '';
    artistView.localAlbumName = '';
    artistView.albumTracks = [];
    artistView.albumLoading = false;
    artistView.albumError = '';
    artistView.descOpen = false;
    artistView.loading = false;
    artistView.loadingMore = false;
    artistView.error = '';
    artistView.notice = '';
    artistView.profile = null;
    artistView.profileLoaded = false;
    artistView.hotSongs = [];
    artistView.songs = [];
    artistView.albums = [];
    artistView.songTotal = 0;
    artistView.albumTotal = 0;
    artistView.hasMoreSongs = false;
    artistView.hasMoreAlbums = false;
    artistView.songsLoaded = false;
    artistView.albumsLoaded = false;
    artistView.songsError = '';
    artistView.albumsError = '';
    artistView.songPage = 1;
    artistView.albumPage = 1;
    artistView.localTracks = artistLocalTracksFor(name, platform);
    if (!pmeta.loggedIn) {
      artistUseLocal('未登录' + artistPlatformName(platform) + '，仅显示本地曲库中的歌曲；不会借用其他平台的歌手资料');
      haptic();
      return;
    }
    if (!bridge || typeof bridge.getArtistData !== 'function') {
      artistUseLocal('当前版本不支持在线歌手资料，仅显示本地曲库');
      haptic();
      return;
    }
    artistView.mode = 'online';
    artistView.tab = 'hot';
    renderArtistPage();
    artistLoadOnline(platform, account, name);
    haptic();
  }
  function closeArtistPage(silent) {
    if (!artistView.open) return;
    artistView.loadSeq++;
    artistView.open = false;
    artistView.name = '';
    artistView.query = '';
    artistView.album = '';
    artistView.albumId = '';
    artistView.localAlbumName = '';
    artistView.albumTracks = [];
    artistView.profile = null;
    artistView.profileLoaded = false;
    artistView.hotSongs = [];
    artistView.songs = [];
    artistView.albums = [];
    artistView.localTracks = [];
    artistView.notice = '';
    artistView.error = '';
    artistView.loading = false;
    const root = qs('#artist-root');
    if (root) root.innerHTML = '';
    if (!silent) syncModalA11y();
    if (!silent) haptic();
  }
  function playArtistAll(random) {
    const queue = artistPlayableRows();
    if (!queue.length) {
      showToast('当前列表没有可播放的歌曲（可能需要 VIP、缺少歌曲 ID 或该平台暂不支持）');
      return;
    }
    let idx = 0;
    if (random && queue.length > 1) idx = Math.floor(Math.random() * queue.length);
    player.queue = queue;
    player.playlistId = artistPlaylistId();
    player.playlistName = artistView.name;
    if (random) setPlayerPlayMode(PLAY_MODE_RANDOM, { silent: true, noHaptic: true });
    startPlayerTrack(idx);
    haptic();
  }
  function playArtistTrack(index) {
    const rows = artistFilteredTracks();
    const track = rows[index];
    if (!track) return;
    if (isArtistTrackActive(track)) {
      togglePlayer();
      haptic();
      return;
    }
    if (!artistTrackPlayable(track, artistView.platform)) {
      showToast('这首歌暂时无法播放（缺少有效的歌曲 ID 或当前平台不支持）');
      return;
    }
    const queue = artistPlayableRows(rows);
    const target = artistTrackObject(track, artistView.platform);
    let idx = -1;
    for (let i = 0; i < queue.length; i++) {
      if (String(queue[i].songId || '') === String(target.songId || '') && String(queue[i].mid || '') === String(target.mid || '')) { idx = i; break; }
    }
    if (idx < 0) { showToast('这首歌暂时无法播放'); return; }
    player.queue = queue;
    player.playlistId = artistPlaylistId();
    player.playlistName = artistView.name;
    startPlayerTrack(idx);
    haptic();
  }
  function artistOpenAlbum(el) {
    if (!el) return;
    if (artistIsOnline()) {
      const albumId = String(el.dataset.albumId || '').trim();
      if (!albumId) return;
      const seq = ++artistView.albumSeq;
      artistView.albumId = albumId;
      artistView.albumTitle = String(el.dataset.albumName || '专辑');
      artistView.localAlbumName = '';
      artistView.albumTracks = [];
      artistView.albumError = '';
      artistView.albumLoading = true;
      renderArtistPage();
      const platform = artistView.platform;
      const account = artistView.account;
      artistCall(platform, 'albumSongs', { albumId: albumId, page: 1, limit: 60 }, function (res) {
        if (seq !== artistView.albumSeq || !artistContextValid(platform, account) || artistView.albumId !== albumId) return;
        artistView.albumLoading = false;
        if (!res || !res.ok) {
          artistView.albumError = String((res && res.message) || '加载专辑歌曲失败');
          renderArtistPage();
          return;
        }
        if (res.sourcePlatform && res.sourcePlatform !== platform) {
          artistView.albumError = '平台数据不一致，已停止加载';
          renderArtistPage();
          return;
        }
        artistView.albumTracks = (res.items || []).map(function (t) { return artistTrackObject(t, platform); }).filter(Boolean);
        artistView.albumError = '';
        const content = qs('#artist-content');
        if (content) content.scrollTop = 0;
        renderArtistPage();
      });
      return;
    }
    const albumName = String(el.dataset.album || '').trim();
    if (!albumName) return;
    artistView.tab = 'songs';
    artistView.localAlbumName = albumName;
    artistView.albumTitle = albumName;
    artistView.albumTracks = (artistView.localTracks || []).filter(function (t) {
      return (String(t.album || '').trim() || '未知专辑') === albumName;
    });
    artistView.query = '';
    renderArtistPage();
  }
  function artistLoadMore() {
    if (!artistIsOnline() || artistView.loadingMore) return;
    const platform = artistView.platform;
    const account = artistView.account;
    const artistId = artistView.artistId;
    if (artistView.tab === 'all' && artistView.hasMoreSongs) {
      artistView.loadingMore = true;
      renderArtistPage(true);
      const nextPage = (artistView.songPage || 1) + 1;
      artistLoadSongs(platform, account, artistId, nextPage, false).then(function (res) {
        if (!artistContextValid(platform, account) || artistView.artistId !== artistId) return;
        artistView.loadingMore = false;
        if (!res) artistView.songsError = '加载更多歌曲失败';
        renderArtistPage(true);
      });
    } else if (artistView.tab === 'albums' && artistView.hasMoreAlbums) {
      artistView.loadingMore = true;
      renderArtistPage(true);
      const nextPage = (artistView.albumPage || 1) + 1;
      artistLoadAlbums(platform, account, artistId, nextPage, false).then(function (res) {
        if (!artistContextValid(platform, account) || artistView.artistId !== artistId) return;
        artistView.loadingMore = false;
        if (!res) artistView.albumsError = '加载更多专辑失败';
        renderArtistPage(true);
      });
    }
  }
  function artistRetry() {
    if (!artistView.open) return;
    if (artistIsOnline()) {
      artistLoadOnline(artistView.platform, artistView.account, artistView.name);
    } else {
      artistUseLocal(artistView.notice);
    }
  }
  function fullPlayerHtml() {
    const cur = player.current;
    const meta = trackMetaFor(cur);
    const album = (meta && meta.album) || cur.album || '';
    const platformLabel = platformLabelOf(trackPlatform(cur));
    const liked = isCurrentSongLiked();
    const seekVal = player.duration > 0 ? Math.min(1000, Math.round(player.currentTime / player.duration * 1000)) : 0;
    const pct = (seekVal / 10).toFixed(1) + '%';
    const curIdx = player.index;
    const queueRows = player.queue.map(function (t, i) {
      const active = i === curIdx;
      let lead = String(i + 1);
      if (active) {
        if (player.loading) lead = spinnerHTML('tiny on-brand');
        else lead = icon(player.playing ? 'pause' : 'play');
      }
      const sub = String(t.artist || '未知歌手') + (t.album ? ' · ' + String(t.album) : '') + ' · ' + platformLabelOf(trackPlatform(t));
      return '<button class="fp-q-row' + (active ? ' current' : '') + '" type="button" data-action="player-queue-pick" data-index="' + i + '">' +
        '<span class="fp-q-idx">' + lead + '</span>' +
        '<span class="fp-q-main"><span class="fp-q-title">' + esc(t.title || '未知歌曲') + '</span><span class="fp-q-sub">' + esc(sub) + '</span></span>' +
        (active ? '<span class="fp-q-now">正在播放</span>' : '') +
      '</button>';
    }).join('');
    const queueHtml = '<div class="fp-queue-head"><h2 class="fp-queue-title">播放队列</h2><span class="fp-queue-count" id="fp-queue-count">共 ' + player.queue.length + ' 首 · ' + playModeLabel(currentPlayMode()) + '</span></div>' +
      '<div class="fp-queue-scroll" id="fp-queue-scroll"><div class="fp-queue-list" id="fp-queue-list">' +
      (queueRows || '<div class="fp-queue-empty">播放队列还是空的</div>') +
      '</div></div>';
    return '<div class="fp-full' + (player.playing && !player.loading ? ' is-playing' : '') + (player.loading ? ' is-loading' : '') + (player.error ? ' is-error' : '') + '" id="fp-full" role="dialog" aria-modal="true" aria-label="正在播放：' + attr(cur.title || '未知歌曲') + '" data-page="' + player.fpPage + '" style="' + fullPlayerPaletteStyle(cur) + '">' +
      '<div class="fp-ambient" aria-hidden="true"><span class="fp-orb fp-orb-a"></span><span class="fp-orb fp-orb-b"></span><span class="fp-orb fp-orb-c"></span><span class="fp-grain"></span></div>' +
      '<div class="fp-shell">' +
        '<div class="fp-head fp-drag-zone">' +
          '<button class="fp-icon-btn fp-close" type="button" data-action="player-collapse" aria-label="收起播放器">' + icon('chevron-down') + '</button>' +
          '<div class="fp-pager-dots" role="tablist" aria-label="播放器页面">' +
            '<button class="fp-pager-dot" type="button" role="tab" data-action="fp-page" data-page="0" aria-label="播放队列" aria-selected="false"></button>' +
            '<button class="fp-pager-dot" type="button" role="tab" data-action="fp-page" data-page="1" aria-label="歌词" aria-selected="false"></button>' +
            '<button class="fp-pager-dot" type="button" role="tab" data-action="fp-page" data-page="2" aria-label="播放页" aria-selected="false"></button>' +
          '</div>' +
          '<span class="fp-platform">' + esc(platformLabel) + '</span>' +
        '</div>' +
        '<div class="fp-pager" id="fp-pager">' +
          '<div class="fp-track" id="fp-track">' +
            '<section class="fp-page fp-queue-page" data-page="0" aria-label="播放队列">' + queueHtml + '</section>' +
            '<section class="fp-page fp-lyrics-page" data-page="1" aria-label="歌词">' +
              '<div class="fp-lyrics-ambient" aria-hidden="true"><span class="fp-lyrics-blob fp-lyrics-blob-a"></span><span class="fp-lyrics-blob fp-lyrics-blob-b"></span><span class="fp-lyrics-blob fp-lyrics-blob-c"></span><span class="fp-lyrics-pulse"></span></div>' +
              '<div class="fp-lyrics-inner">' +
                '<div class="fp-lyrics-head">' +
                  '<div class="fp-lyrics-titles"><h2 class="fp-lyrics-title">' + esc(cur.title || '未知歌曲') + '</h2><button class="fp-lyrics-artist" type="button" data-action="player-artist-open" data-platform="' + attr(trackPlatform(cur)) + '" data-artist="' + attr(cur.artist || '未知歌手') + '" aria-label="查看歌手：' + attr(cur.artist || '未知歌手') + '"><span>' + esc(cur.artist || '未知歌手') + '</span>' + icon('chevron-right') + '</button></div>' +
                  '<button class="fp-heart' + (liked ? ' liked' : '') + '" id="fp-heart-lyrics" type="button" data-action="player-like" aria-label="' + (liked ? '取消喜欢' : '喜欢') + '" aria-pressed="' + (liked ? 'true' : 'false') + '">' + icon('heart') + '</button>' +
                '</div>' +
                '<div class="fp-lyrics-scroll" id="fp-lyrics-scroll"><div class="fp-lyrics-list" id="fp-lyrics-list"></div></div>' +
                '<button class="fp-lyric-return hidden" id="fp-lyric-return" type="button" data-action="lyric-return" aria-label="回到当前歌词">' + icon('chevron-down') + '<span>回到当前歌词</span></button>' +
              '</div>' +
            '</section>' +
            '<section class="fp-page fp-player-page" data-page="2" aria-label="播放页">' +
              '<div class="fp-stage fp-drag-zone">' +
                '<div class="fp-artwork">' +
                  '<div class="fp-deck-glow" aria-hidden="true"></div>' +
                  '<div class="fp-art-card" id="fp-cover-slot">' + coverArtHtml(cur, 'fp-cover-art') + '</div>' +
                  '<span class="fp-art-sheen" aria-hidden="true"></span>' +
                '</div>' +
              '</div>' +
              '<div class="fp-info">' +
                '<div class="fp-info-top">' +
                  '<div class="fp-titles"><h1 class="fp-title">' + esc(cur.title || '未知歌曲') + '</h1><button class="fp-artist" type="button" data-action="player-artist-open" data-platform="' + attr(trackPlatform(cur)) + '" data-artist="' + attr(cur.artist || '未知歌手') + '" aria-label="查看歌手：' + attr(cur.artist || '未知歌手') + '"><span>' + esc(cur.artist || '未知歌手') + '</span>' + icon('chevron-right') + '</button></div>' +
                  '<button class="fp-heart' + (liked ? ' liked' : '') + '" id="fp-heart-btn" type="button" data-action="player-like" aria-label="' + (liked ? '取消喜欢' : '喜欢') + '" aria-pressed="' + (liked ? 'true' : 'false') + '">' + icon('heart') + '</button>' +
                '</div>' +
                '<div class="fp-chips">' +
                  '<span class="fp-chip fp-chip-brand">' + esc(platformLabel) + '</span>' +
                  '<button class="fp-chip-quality" id="fp-quality-chip" type="button" data-action="open-quality-sheet" aria-label="音质选择，当前' + attr(currentQualityLabel()) + '"><span>音质 ' + esc(currentQualityLabel()) + '</span>' + icon('chevron-down') + '</button>' +
                  '<span class="fp-chip fp-chip-album' + (album ? '' : ' hidden') + '" id="fp-album-chip">' + esc(album) + '</span>' +
                  '<span class="fp-chip fp-chip-trial' + (player.trial ? '' : ' hidden') + '" id="fp-trial-chip">试听片段</span>' +
                  (player.error ? '<span class="fp-chip fp-chip-error">' + esc(player.error) + '</span>' : '') +
                '</div>' +
                '<button class="fp-lyric-preview" id="fp-lyric-preview" type="button" data-action="fp-page" data-page="1" aria-label="查看歌词">' +
                  '<span class="fp-lyric-preview-text" id="fp-lyric" aria-live="off"></span>' + icon('chevron-right') +
                '</button>' +
              '</div>' +
            '</section>' +
          '</div>' +
        '</div>' +
        '<div class="fp-controls">' +
          '<div class="fp-progress-row">' +
            '<span class="fp-time" id="fp-cur-time">' + formatClock(player.currentTime) + '</span>' +
            '<input class="fp-seek" id="fp-seek" type="range" min="0" max="1000" step="1" value="' + seekVal + '" style="--p:' + pct + '" aria-label="播放进度" ' + (player.hasUrl ? '' : 'disabled') + '>' +
            '<span class="fp-time" id="fp-dur-time">' + formatClock(player.duration) + '</span>' +
          '</div>' +
          '<div class="fp-btns">' +
            '<button class="fp-ctl fp-ctl-side' + (currentPlayMode() !== PLAY_MODE_ORDER ? ' active' : '') + '" id="fp-mode-btn" type="button" data-action="open-play-mode-sheet" data-mode="' + currentPlayMode() + '" aria-label="播放模式：' + playModeLabel(currentPlayMode()) + '" aria-pressed="' + (currentPlayMode() !== PLAY_MODE_ORDER ? 'true' : 'false') + '">' + icon(PLAY_MODE_ICONS[currentPlayMode()]) + '</button>' +
            '<button class="fp-ctl" type="button" data-action="player-prev" aria-label="上一首">' + icon('skip-prev') + '</button>' +
            '<button class="fp-play" id="fp-play-btn" type="button" data-action="player-toggle" aria-label="播放"></button>' +
            '<button class="fp-ctl" type="button" data-action="player-next" aria-label="下一首">' + icon('skip-next') + '</button>' +
            '<button class="fp-ctl fp-ctl-side" type="button" data-action="fp-page" data-page="0" aria-label="播放队列">' + icon('queue') + '</button>' +
          '</div>' +
        '</div>' +
      '</div>' +
    '</div>';
  }
  function renderFullPlayer() {
    const root = qs('#full-player-root');
    if (!root) return;
    if (!player.fullOpen || !player.current) { root.innerHTML = ''; return; }
    root.innerHTML = fullPlayerHtml();
    bindCoverImages(root);
    syncFullPlayerState();
    setFpPage(player.fpPage, true);
    updateFullPlayerLyric(true);
    updatePlayerProgressDom();
    const cur = player.current;
    const meta = trackMetaFor(cur);
    syncLivePaletteFromEl();
    if (meta && meta.palette) applyFullPlayerPalette(meta.palette);
    const cover = meta && meta.cover && player.coverFailedKey !== trackMetaKey(cur) ? meta.cover : '';
    if (cover) requestCoverPalette(cur, cover);
    ensurePaletteDrift();
  }
  function openFullPlayer() {
    if (!player.current) return;
    if (player.closeTimer) { clearTimeout(player.closeTimer); player.closeTimer = 0; }
    player.fullOpen = true;
    player.fpPage = 2;
    player.lyricManual = false;
    stopLyricFollowTimer();
    document.body.classList.add('fp-open');
    renderFullPlayer();
    const el = qs('#fp-full');
    if (el) {
      el.classList.add('entering');
      setTimeout(function () {
        const cur = qs('#fp-full');
        if (cur) cur.classList.remove('entering');
      }, 440);
    }
    haptic();
  }
  function closeFullPlayer(immediate) {
    if (!player.fullOpen) return;
    stopPaletteDrift();
    stopLyricProgressLoop();
    stopLyricFollowTimer();
    player.lyricManual = false;
    if (artistView.open) closeArtistPage(true);
    player.fullOpen = false;
    document.body.classList.remove('fp-open');
    if (player.closeTimer) { clearTimeout(player.closeTimer); player.closeTimer = 0; }
    const root = qs('#full-player-root');
    const el = qs('#fp-full');
    if (immediate || !root || !el) {
      if (root) root.innerHTML = '';
    } else {
      el.classList.remove('is-playing');
      el.classList.add('closing');
      player.closeTimer = setTimeout(function () {
        player.closeTimer = 0;
        if (!player.fullOpen) { const r = qs('#full-player-root'); if (r) r.innerHTML = ''; }
      }, 230);
    }
    if (player.dirtyAfterClose) { player.dirtyAfterClose = false; render(); }
    haptic();
  }
  let miniSwipeGuardUntil = 0;
  function bindMiniPlayerSwipe(root) {
    const info = root.querySelector('.player-info.player-open-btn');
    if (!info) return;
    let sx = 0, sy = 0, startT = 0, tracking = false;
    info.addEventListener('touchstart', function (e) {
      if (!e.touches || e.touches.length !== 1) { tracking = false; return; }
      const t = e.touches[0];
      sx = t.clientX; sy = t.clientY; startT = Date.now(); tracking = true;
      info.style.transition = 'none';
    }, { passive: true });
    info.addEventListener('touchmove', function (e) {
      if (!tracking || !e.touches || !e.touches.length) return;
      const t = e.touches[0];
      const dx = t.clientX - sx;
      const dy = t.clientY - sy;
      if (Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 8) {
        if (e.cancelable) e.preventDefault();
        const x = Math.max(-46, Math.min(46, dx * 0.42));
        info.style.transform = 'translateX(' + x.toFixed(1) + 'px)';
        info.style.opacity = '0.55';
      }
    }, { passive: false });
    function finishSwipe(e) {
      if (!tracking) return;
      tracking = false;
      const t = (e.changedTouches && e.changedTouches[0]) || (e.touches && e.touches[0]) || null;
      const dx = t ? t.clientX - sx : 0;
      const dy = t ? t.clientY - sy : 0;
      const dt = Date.now() - startT;
      info.style.transition = '';
      info.style.transform = '';
      info.style.opacity = '';
      if (Math.abs(dx) >= 36 && Math.abs(dx) > Math.abs(dy) * 1.2 && dt < 1200) {
        miniSwipeGuardUntil = Date.now() + 520;
        if (e.cancelable) e.preventDefault();
        if (dx < 0) playerNext(true); else playerPrev(true);
      }
    }
    info.addEventListener('touchend', finishSwipe, { passive: false });
    info.addEventListener('touchcancel', function () {
      tracking = false;
      info.style.transition = ''; info.style.transform = ''; info.style.opacity = '';
    }, { passive: true });
  }
  function renderPlayer() {
    const root = qs('#player-root');
    if (!root) return;
    const has = !!player.current;
    document.body.classList.toggle('has-player', has);
    if (!has) { root.innerHTML = ''; pushMediaState(false); return; }
    const cur = player.current;
    let subText;
    if (player.error) subText = player.error;
    else if (player.loading) subText = '正在获取播放地址…';
    else if (player.trial) subText = player.playing ? '试听片段 · 当前账号无会员' : '试听片段（当前账号无会员）';
    else subText = cur.artist || '未知歌手';
    const subCls = player.error ? 'player-sub error' : 'player-sub';
    const playIcon = player.loading ? spinnerHTML('small on-brand') : icon(player.playing ? 'pause' : 'play');
    const liked = isCurrentSongLiked();
    const pct = player.duration > 0 ? Math.max(0, Math.min(100, player.currentTime / player.duration * 100)) : 0;
    root.innerHTML = '<div class="player-bar" role="region" aria-label="播放控制">' +
      '<div class="player-top">' +
        '<button class="player-mini-art" id="player-mini-art" type="button" data-action="player-expand" aria-label="展开播放器">' + coverArtHtml(cur, 'player-mini-cover') + '</button>' +
        '<button class="player-info player-open-btn" type="button" data-action="player-expand" aria-label="展开播放器：' + attr(cur.title || '未知歌曲') + '，左右滑动切歌"><span class="player-title">' + esc(cur.title || '未知歌曲') + '</span><span class="' + subCls + '" title="' + attr(subText) + '">' + esc(subText) + '</span></button>' +
        '<div class="player-controls">' +
          '<button class="player-btn player-like-btn' + (liked ? ' liked' : '') + '" id="player-mini-like" type="button" data-action="player-like" aria-label="' + (liked ? '取消喜欢' : '喜欢') + '" aria-pressed="' + (liked ? 'true' : 'false') + '">' + icon('heart') + '</button>' +
          '<button class="player-btn primary" type="button" data-action="player-toggle" aria-label="' + (player.playing ? '暂停' : '播放') + '" ' + (player.loading ? 'disabled' : '') + '>' + playIcon + '</button>' +
          '<button class="player-btn player-next-btn" type="button" data-action="player-next" aria-label="下一首">' + icon('skip-next') + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="player-mini-progress" aria-hidden="true"><span id="player-mini-fill" style="width:' + pct.toFixed(1) + '%"></span></div>' +
    '</div>';
    bindCoverImages(root);
    bindMiniPlayerSwipe(root);
    pushMediaState(false);
  }
  function updatePlayerProgressDom() {
    const a = getAudio();
    const native = hasNativeAudio();
    let cur = native ? player.currentTime : (a ? (Number(a.currentTime) || 0) : player.currentTime);
    let dur = player.duration;
    if (!native && a && isFinite(a.duration) && a.duration > 0) dur = a.duration;
    player.currentTime = cur;
    if (dur > 0) player.duration = dur;
    const curEl = qs('#player-cur-time');
    const durEl = qs('#player-dur-time');
    const seek = qs('#player-seek');
    if (curEl) curEl.textContent = formatClock(cur);
    if (durEl) durEl.textContent = formatClock(dur);
    if (seek && !player.seeking) {
      seek.value = dur > 0 ? String(Math.min(1000, Math.round(cur / dur * 1000))) : '0';
    }
    const miniFill = qs('#player-mini-fill');
    if (miniFill) miniFill.style.width = (dur > 0 ? Math.max(0, Math.min(100, cur / dur * 100)) : 0).toFixed(1) + '%';
    if (player.fullOpen) {
      const fpCur = qs('#fp-cur-time');
      const fpDur = qs('#fp-dur-time');
      const fpSeek = qs('#fp-seek');
      if (fpCur) fpCur.textContent = formatClock(cur);
      if (fpDur) fpDur.textContent = formatClock(dur);
      if (fpSeek) {
        const val = dur > 0 ? Math.min(1000, Math.round(cur / dur * 1000)) : 0;
        if (!player.seeking) fpSeek.value = String(val);
        fpSeek.style.setProperty('--p', (val / 10).toFixed(1) + '%');
        fpSeek.disabled = !player.hasUrl;
      }
      updateFullPlayerLyric(false);
    }
    pushMediaState(false);
  }
  function updateTrackPlayButtons() {
    const sel = String(ui.playlistSel || '');
    const curSid = player.current ? String(player.current.songId || '') : '';
    document.querySelectorAll('.pl-track-row').forEach(function (row) {
      const sid = String(row.dataset.songId || '');
      const active = !!player.current && !!sid && sid === curSid && String(player.playlistId) === sel && sel !== 'likes';
      row.classList.toggle('current', active);
      row.classList.toggle('playing', active && !!player.playing && !player.loading);
      row.classList.toggle('loading', active && !!player.loading);
      row.setAttribute('aria-label', (active && player.playing ? '暂停 ' : '播放 ') + ((row.querySelector('.pl-track-title') || {}).textContent || '未知歌曲'));
      let live = row.querySelector('.pl-track-live');
      if (active) {
        if (!live) {
          live = document.createElement('span');
          live.className = 'pl-track-live';
          const line = row.querySelector('.pl-track-title-line');
          if (line) line.insertBefore(live, line.firstChild);
        }
        live.innerHTML = trackLiveInnerHtml();
      } else if (live) {
        live.remove();
      }
    });
    document.querySelectorAll('.song-row[data-song-id]').forEach(function (row) {
      const sid = String(row.dataset.songId || '');
      const active = !!player.current && !!sid && sid === curSid && player.playlistId === 'likes';
      row.classList.toggle('current', active);
      row.classList.toggle('playing', active && !!player.playing && !player.loading);
    });
  }
  function requestPlayerUrl(index) {
    const track = player.queue[index];
    if (!track) return;
    player.requestSeq++;
    const seq = player.requestSeq;
    player.loading = true;
    player.playing = false;
    player.hasUrl = false;
    player.error = '';
    renderPlayer();
    updateTrackPlayButtons();
    if (player.fullOpen) renderFullPlayer();
    if (!bridge || typeof bridge.getPlayUrl !== 'function') {
      window.__onPlayUrl({ requestId: String(seq), ok: false, reason: 'unsupported', message: '当前环境不支持应用内播放，请在最新版安卓 App 中使用', retryable: false });
      return;
    }
    player.requestedQuality = qualityPref();
    const payload = {
      requestId: String(seq),
      platform: trackPlatform(track),
      songId: track.songId,
      mid: track.mid || '',
      songType: Number(track.songType || 0),
      quality: qualityPref()
    };
    try {
      bridge.getPlayUrl(JSON.stringify(payload));
    } catch (e) {
      window.__onPlayUrl({ requestId: String(seq), ok: false, reason: 'error', message: '调用播放服务失败：' + (e && e.message ? e.message : '未知错误'), retryable: true });
    }
  }
  function handlePlayRejection(seq, err) {
    if (String(seq) !== String(player.requestSeq)) return;
    if (err && err.name === 'AbortError') return;
    resetAudioFadeSilently();
    player.loading = false; player.playing = false; player.hasUrl = false;
    player.error = '播放失败：' + (err && err.message ? err.message : '无法开始播放');
    renderPlayer(); updateTrackPlayButtons(); if (player.fullOpen) renderFullPlayer(); showToast(player.error);
  }
  function startPlayerTrack(index, keepNav) {
    if (index < 0 || index >= player.queue.length) return;
    const run = function () {
      if (index < 0 || index >= player.queue.length) return;
      player.hasUrl = false;
      player.playing = false;
      player.loading = true;
      clearNativePauseTimer();
      player.currentUrl = '';
      if (!keepNav) { player.history = []; player.shufflePool = []; }
      if (hasNativeAudio()) {
        try { bridge.nativeAudioStop(); } catch (e) {}
      }
      const a = getAudio();
      if (a) {
        try { a.pause(); } catch (e) {}
        try { a.removeAttribute('src'); a.load(); } catch (e) {}
      }
      player.index = index;
      player.current = player.queue[index];
      if (player.current && !player.current.sourcePlatform) player.current.sourcePlatform = state.activePlatform === 'qq' ? 'qq' : 'netease';
      player.error = '';
      player.trial = false;
      player.duration = 0;
      player.currentTime = 0;
      player.seeking = false;
      player.refreshRetried = false;
      player.lyricIndex = -2;
      player.actualQuality = ''; player.qualityLabel = '';
      player.pendingQualitySwitch = false; player.pendingResumeTime = 0; player.pendingResumePlay = false;
      startTrackMeta(player.current);
      requestPlayerUrl(index);
      if (player.fullOpen) renderFullPlayer();
      if (artistView.open) refreshArtistTrackResults();
    };
    const a = getAudio();
    const native = hasNativeAudio();
    const active = native ? (player.playing && player.hasUrl && !player.loading) : (a && !a.paused && player.hasUrl && !player.loading);
    if (active) {
      // 切歌 / 同源重载先淡出当前音频，再换源淡入（140ms + 220ms）
      player.pendingPause = false;
      player.pendingFadeIn = false;
      if (native) { run(); return; }
      fadeOutAudioThen(run);
      return;
    }
    run();
  }
  function playPlaylistAll() {
    const queue = currentPlaylistQueue();
    if (!queue.length) { showToast('这个歌单里没有可播放的歌曲'); return; }
    const pl = currentPlaylist();
    player.queue = queue;
    player.playlistId = String(ui.playlistSel || '');
    player.playlistName = pl ? pl.name : '';
    startPlayerTrack(0);
    haptic();
  }
  function playPlaylistTrack(songId) {
    const sid = String(songId || '');
    if (!sid) return;
    if (player.current && String(player.current.songId) === sid && String(player.playlistId) === String(ui.playlistSel || '')) {
      togglePlayer();
      return;
    }
    const queue = currentPlaylistQueue();
    let idx = -1;
    for (let i = 0; i < queue.length; i++) { if (String(queue[i].songId) === sid) { idx = i; break; } }
    if (idx < 0) { showToast('这首歌缺少有效的歌曲 ID，暂时无法播放'); return; }
    const pl = currentPlaylist();
    player.queue = queue;
    player.playlistId = String(ui.playlistSel || '');
    player.playlistName = pl ? pl.name : '';
    startPlayerTrack(idx);
    haptic();
  }
  // v0.5.11：喜欢页直接点歌播放，队列按当前筛选结果的顺序
  function likesRowTrack(row) {
    if (!row) return null;
    return {
      songId: String(row.songId || ''),
      mid: String(row.mid || ''),
      songType: Number(row.songType || 0),
      title: String(row.title || '未知歌曲'),
      artist: String(row.artist || '未知歌手'),
      album: String(row.album || ''),
      year: String(row.year || ''),
      sourcePlatform: state.activePlatform === 'qq' ? 'qq' : 'netease'
    };
  }
  function currentLikesQueue() {
    const out = [];
    filteredLikes().forEach(function (row) {
      const t = likesRowTrack(row);
      const sid = String(t && t.songId || '');
      if (!/^\d+$/.test(sid)) return;
      out.push(t);
    });
    return out;
  }
  function playLikesTrack(key) {
    const row = state.likes.find(function (r) { return r.key === key; });
    if (!row) return;
    const sid = String(row.songId || '');
    if (!/^\d+$/.test(sid)) { showToast('这首歌缺少有效的歌曲 ID，暂时无法播放'); return; }
    if (player.current && player.playlistId === 'likes' && String(player.current.songId) === sid) {
      togglePlayer();
      return;
    }
    const queue = currentLikesQueue();
    let idx = -1;
    for (let i = 0; i < queue.length; i++) { if (String(queue[i].songId) === sid) { idx = i; break; } }
    if (idx < 0) { showToast('这首歌缺少有效的歌曲 ID，暂时无法播放'); return; }
    player.queue = queue;
    player.playlistId = 'likes';
    player.playlistName = '我喜欢的音乐';
    startPlayerTrack(idx);
    haptic();
  }
  function primePausedPlayerQueue(queue, idx, playlistId, playlistName) {
    resetAudioFadeSilently();
    clearNativePauseTimer();
    player.currentUrl = '';
    if (hasNativeAudio()) { try { bridge.nativeAudioStop(); } catch (e) {} }
    const a = getAudio();
    if (a) {
      try { a.volume = 1; a.pause(); } catch (e) {}
      try { a.removeAttribute('src'); a.load(); } catch (e) {}
    }
    player.requestSeq++;
    player.queue = queue;
    player.index = idx;
    player.playlistId = String(playlistId || '');
    player.playlistName = String(playlistName || '');
    player.current = queue[idx];
    player.loading = false; player.playing = false; player.hasUrl = false;
    player.error = ''; player.trial = false; player.duration = 0; player.currentTime = 0; player.seeking = false;
    player.refreshRetried = false; player.lyricIndex = -2;
    player.history = []; player.shufflePool = [];
    startTrackMeta(player.current);
    renderPlayer();
    updateTrackPlayButtons();
    if (player.fullOpen) renderFullPlayer();
  }
  function addTrackToPlayerQueue(track, playlistId, playlistName) {
    if (!track) return;
    const sid = String(track.songId || '');
    if (!/^\d+$/.test(sid)) { showToast('这首歌缺少有效的歌曲 ID，无法加入播放列表'); return; }
    if (player.current) {
      const exists = player.queue.some(function (t) { return String(t && t.songId || '') === sid; });
      if (exists) { showToast('已在播放列表中'); haptic(); return; }
      player.queue.push(clone(track));
      showToast('已加入播放列表');
      haptic();
      if (player.fullOpen) syncFullPlayerState();
      return;
    }
    let queue = [];
    if (playlistId === 'likes') queue = currentLikesQueue();
    else queue = currentPlaylistQueue();
    let idx = -1;
    for (let i = 0; i < queue.length; i++) { if (String(queue[i].songId || '') === sid) { idx = i; break; } }
    if (idx < 0) { queue = [clone(track)]; idx = 0; }
    primePausedPlayerQueue(queue, idx, playlistId, playlistName);
    showToast('已加入播放列表');
    haptic();
  }
  function playlistQueueAdd(songId) {
    const sid = String(songId || '');
    const queue = currentPlaylistQueue();
    const track = queue.find(function (t) { return String(t.songId) === sid; });
    if (!track) { showToast('这首歌缺少有效的歌曲 ID，无法加入播放列表'); return; }
    const pl = currentPlaylist();
    addTrackToPlayerQueue(track, String(ui.playlistSel || ''), pl ? pl.name : '');
  }
  function likesQueueAdd(key) {
    const row = state.likes.find(function (r) { return r.key === key; });
    if (!row) return;
    addTrackToPlayerQueue(likesRowTrack(row), 'likes', '我喜欢的音乐');
  }
  function pausePlayer() {
    if (!player.current || player.loading || player.pendingPause) return;
    if (hasNativeAudio()) {
      if (!player.hasUrl || !player.playing) return;
      player.pendingPause = true;
      player.pendingFadeIn = false;
      clearNativePauseTimer();
      player.nativePauseTimer = setTimeout(function () {
        player.nativePauseTimer = 0;
        if (!player.pendingPause) return;
        player.pendingPause = false;
        if (player.playing) {
          player.playing = false;
          renderPlayer(); updateTrackPlayButtons(); syncFullPlayerState();
        }
      }, 700);
      try { bridge.nativeAudioPause(FADE_OUT_MS); }
      catch (e) {
        clearNativePauseTimer();
        player.pendingPause = false; player.playing = false;
        renderPlayer(); updateTrackPlayButtons(); syncFullPlayerState();
      }
      return;
    }
    const a = getAudio();
    if (!a || a.paused || !player.hasUrl) return;
    player.pendingPause = true;
    player.pendingFadeIn = false;
    fadeOutAudioThen(function () {
      if (!player.pendingPause) return;
      player.pendingPause = false;
      player.fadeGain = 0;
      applyAudioFadeVolume();
      try { a.pause(); } catch (e) {}
    });
  }
  function resumePlayer() {
    if (!player.current || player.loading) return;
    if (!player.hasUrl) {
      player.refreshRetried = false;
      requestPlayerUrl(player.index);
      return;
    }
    if (hasNativeAudio()) {
      if (player.playing) return;
      clearNativePauseTimer();
      player.pendingPause = false;
      player.pendingFadeIn = true;
      player.fadeGain = 0;
      try { bridge.nativeAudioPlay(FADE_IN_MS); }
      catch (e) { handlePlayRejection(player.requestSeq, e); }
      return;
    }
    const a = getAudio();
    if (!a) return;
    if (player.pendingPause) {
      player.pendingPause = false;
      player.pendingFadeIn = false;
      startAudioFade(1, FADE_IN_MS);
      return;
    }
    if (a.paused) {
      const seq = player.requestSeq;
      prepareAudioFadeIn();
      const p = playAudioWithFadeIn(a, seq);
      if (p && p.catch) p.catch(function (err) { handlePlayRejection(seq, err); });
    }
  }
  function togglePlayer() {
    if (!player.current || player.loading) return;
    if (!player.hasUrl) {
      player.refreshRetried = false;
      requestPlayerUrl(player.index);
      haptic();
      return;
    }
    if (hasNativeAudio()) {
      if (player.pendingPause) resumePlayer();
      else if (player.playing) pausePlayer();
      else resumePlayer();
      haptic();
      return;
    }
    const a = getAudio();
    if (!a) return;
    if (player.pendingPause) resumePlayer();
    else if (a.paused) resumePlayer();
    else pausePlayer();
    haptic();
  }
  function nextShuffleIndex() {
    const n = player.queue.length;
    if (n <= 1) return player.index;
    if (!player.shufflePool.length) {
      const pool = [];
      for (let i = 0; i < n; i++) { if (i !== player.index) pool.push(i); }
      for (let i = pool.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        const tmp = pool[i]; pool[i] = pool[j]; pool[j] = tmp;
      }
      player.shufflePool = pool;
    }
    let idx = player.shufflePool.pop();
    if (idx === player.index && player.shufflePool.length) {
      const alt = player.shufflePool.pop();
      player.shufflePool.push(idx);
      idx = alt;
    }
    if (idx === undefined || idx === player.index) idx = (player.index + 1) % n;
    return idx;
  }
  function setPlayerPlayMode(mode, opts) {
    const next = normalizePlayMode(mode, currentPlayMode());
    const changed = next !== currentPlayMode();
    player.playMode = next;
    state.playMode = next;
    saveState();
    player.shufflePool = [];
    player.history = [];
    syncFullPlayerState();
    if (!opts || !opts.silent) showToast(playModeLabel(next) + (changed ? '已切换' : ''));
    if (!opts || !opts.noHaptic) haptic();
  }
  function finishQueueAtEnd() {
    clearNativePauseTimer();
    cancelAudioFade();
    player.pendingFadeIn = false;
    player.pendingPause = false;
    player.fadeGain = 0;
    if (hasNativeAudio()) {
      player.playing = false;
      player.currentTime = 0;
      if (player.hasUrl) { try { bridge.nativeAudioSeekTo(0); } catch (e) {} }
      renderPlayer();
      updateTrackPlayButtons();
      updatePlayerProgressDom();
      syncFullPlayerState();
      pushMediaState(true);
      return;
    }
    applyAudioFadeVolume();
    const a = getAudio();
    if (a) {
      try { a.pause(); } catch (e) {}
      try { a.currentTime = 0; } catch (e) {}
    }
    player.playing = false;
    player.currentTime = 0;
    renderPlayer();
    updateTrackPlayButtons();
    updatePlayerProgressDom();
    syncFullPlayerState();
    pushMediaState(true);
  }
  function replayCurrentWithFade() {
    if (!player.current) return;
    if (!player.hasUrl) { startPlayerTrack(player.index, true); return; }
    if (hasNativeAudio()) {
      clearNativePauseTimer();
      try { bridge.nativeAudioSeekTo(0); } catch (e) {}
      player.currentTime = 0;
      player.pendingPause = false;
      player.pendingFadeIn = true;
      player.fadeGain = 0;
      try { bridge.nativeAudioPlay(FADE_IN_MS); }
      catch (err) { handlePlayRejection(player.requestSeq, err); }
      renderPlayer();
      updateTrackPlayButtons();
      updatePlayerProgressDom();
      if (player.fullOpen) syncFullPlayerState();
      return;
    }
    const a = getAudio();
    if (!a) return;
    try { a.currentTime = 0; } catch (e) {}
    player.currentTime = 0;
    player.pendingPause = false;
    const seq = player.requestSeq;
    prepareAudioFadeIn();
    const p = playAudioWithFadeIn(a, seq);
    if (p && p.catch) p.catch(function (err) { handlePlayRejection(seq, err); });
    renderPlayer();
    updateTrackPlayButtons();
    updatePlayerProgressDom();
    if (player.fullOpen) syncFullPlayerState();
  }
  function playerNext(manual) {
    if (!player.queue.length) return;
    const mode = currentPlayMode();
    if (mode === PLAY_MODE_SINGLE && !manual) {
      replayCurrentWithFade();
      return;
    }
    const curIdx = player.index;
    if (mode === PLAY_MODE_RANDOM) {
      const next = nextShuffleIndex();
      if (next !== curIdx) {
        player.history.push(curIdx);
        if (player.history.length > 200) player.history.shift();
      }
      startPlayerTrack(next, true);
      if (manual) haptic();
      return;
    }
    let next = curIdx + 1;
    if (next >= player.queue.length) {
      if (mode === PLAY_MODE_ORDER && !manual) {
        finishQueueAtEnd();
        return;
      }
      next = 0;
    }
    startPlayerTrack(next, false);
    if (manual) haptic();
  }
  function playerPrev(skipRestart) {
    if (!player.queue.length) return;
    const a = getAudio();
    const curSec = hasNativeAudio() ? player.currentTime : (a ? (Number(a.currentTime) || 0) : 0);
    if (!skipRestart && player.hasUrl && curSec > 3) {
      seekPlayerTo(0);
      updatePlayerProgressDom();
      haptic();
      return;
    }
    const mode = currentPlayMode();
    let prev;
    if (mode === PLAY_MODE_RANDOM) {
      while (player.history.length && player.history[player.history.length - 1] === player.index) player.history.pop();
      if (player.history.length) {
        prev = player.history.pop();
      } else {
        const n = player.queue.length;
        prev = player.index;
        if (n > 1) { while (prev === player.index) prev = Math.floor(Math.random() * n); }
      }
    } else {
      prev = player.index - 1;
      if (prev < 0) prev = player.queue.length - 1;
    }
    startPlayerTrack(prev, mode === PLAY_MODE_RANDOM);
    haptic();
  }
  function toggleCurrentLike() {
    const cur = player.current;
    if (!cur) return;
    if (ui.actionBusy) { showToast('正在处理其他操作，请稍候'); return; }
    const curPlatform = trackPlatform(cur);
    if (curPlatform !== state.activePlatform) {
      showToast('这首歌来自' + platformLabelOf(curPlatform) + '，喜欢操作请在对应平台账号下进行');
      return;
    }
    if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    const sid = String(cur.songId || '');
    if (!/^\d+$/.test(sid)) { showToast('这首歌缺少歌曲 ID，无法操作喜欢'); return; }
    const liked = isCurrentSongLiked();
    const songs = [{ songId: sid, songType: Number(cur.songType || 0), mid: String(cur.mid || ''), title: String(cur.title || ''), artist: String(cur.artist || '') }];
    haptic();
    runNeteaseAction(liked ? '正在取消喜欢' : '正在添加喜欢', { platform: curPlatform, action: liked ? 'unlike' : 'like', songs: songs }, function (res) {
      if (!res || !res.ok) { showToast(actionErrorMessage(res)); updateFullPlayerHeart(); return; }
      const done = new Set((res.doneIds || []).map(String));
      if (!done.has(sid)) {
        const fail = res.failed && res.failed.length ? res.failed[0] : null;
        showToast((liked ? '取消喜欢失败' : '喜欢失败') + (fail && fail.reason ? '：' + fail.reason : ''));
        updateFullPlayerHeart();
        return;
      }
      const meta = trackMetaFor(cur);
      if (liked) {
        const row = state.likes.find(function (r) { return String(r.songId || '') === sid; });
        if (row) {
          state.likes = state.likes.filter(function (r) { return r !== row; });
          state.unlikedHistory = Array.isArray(state.unlikedHistory) ? state.unlikedHistory : [];
          if (!state.unlikedHistory.some(function (e) { return String(e.song && e.song.songId || '') === sid; })) {
            state.unlikedHistory.push({ time: Date.now(), song: clone(row) });
          }
          ui.selected.delete(row.key);
        }
        showToast('已取消喜欢');
      } else {
        let row = null;
        const hist = Array.isArray(state.unlikedHistory) ? state.unlikedHistory : [];
        const histIdx = hist.findIndex(function (e) { return String(e.song && e.song.songId || '') === sid; });
        if (histIdx >= 0) {
          row = clone(hist[histIdx].song);
          state.unlikedHistory.splice(histIdx, 1);
        }
        if (!row) {
          const title = String(cur.title || '未知歌曲');
          const artist = String(cur.artist || '未知歌手');
          row = {
            key: title + '|' + artist,
            title: title,
            artist: artist,
            album: (meta && meta.album) || String(cur.album || ''),
            year: cur.year || '',
            labels: [{ big: UNCLS_BIG, small: UNCLS_SMALL }],
            pending: true,
            songId: sid,
            mid: String(cur.mid || ''),
            songType: Number(cur.songType || 0),
            manual: false,
            source: 'manual',
            confidence: 0
          };
          runAutoClassify([row]);
        }
        if (!state.likes.some(function (r) { return String(r.songId || '') === sid || r.key === row.key; })) state.likes.push(row);
        showToast('已喜欢');
      }
      saveState();
      player.dirtyAfterClose = true;
      updateFullPlayerHeart();
      if (ui.tab === 'likes' && !player.fullOpen) render();
    }, { initial: liked ? '正在取消喜欢…' : '正在添加喜欢…' });
  }
  function playerQueueSheetHtml() {
    const curIdx = player.index;
    const rows = player.queue.map(function (t, i) {
      const active = i === curIdx;
      let lead = String(i + 1);
      if (active) {
        if (player.loading) lead = spinnerHTML('tiny on-brand');
        else lead = icon(player.playing ? 'pause' : 'play');
      }
      const sub = String(t.artist || '未知歌手') + (t.album ? ' · ' + String(t.album) : '');
      return '<button class="pq-row' + (active ? ' current' : '') + '" type="button" data-action="player-queue-pick" data-index="' + i + '">' +
        '<span class="pq-index">' + lead + '</span>' +
        '<span class="pq-main"><span class="pq-title">' + esc(t.title || '未知歌曲') + '</span><span class="pq-sub">' + esc(sub) + '</span></span>' +
        (active ? '<span class="pq-now">正在播放</span>' : '') +
      '</button>';
    }).join('');
    const title = player.playlistName ? '播放队列 · ' + player.playlistName : '播放队列';
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall pq-sheet" role="dialog" aria-modal="true" aria-label="播放队列">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sheet-head"><div><div class="sheet-title">' + esc(title) + '</div><div class="sheet-sub">共 ' + player.queue.length + ' 首 · ' + playModeLabel(currentPlayMode()) + '</div></div>' +
      '<button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="pq-list" id="player-queue-list">' + (rows || '<div class="empty-state">播放队列还是空的</div>') + '</div></div>' +
    '</div>';
  }
  function openPlayerQueueSheet() {
    if (!player.current) return;
    ui.sheet = 'player-queue';
    qs('#sheet-root').innerHTML = playerQueueSheetHtml();
    syncBodyLock();
    haptic();
    setTimeout(function () {
      const curRow = qs('#player-queue-list .pq-row.current');
      if (curRow && curRow.scrollIntoView) { try { curRow.scrollIntoView({ block: 'center' }); } catch (e) {} }
    }, 30);
  }
  function playModeSheetHtml() {
    const mode = currentPlayMode();
    const rows = PLAY_MODES.map(function (m) {
      const on = m === mode;
      return '<button class="quality-option play-mode-option' + (on ? ' selected' : '') + '" type="button" data-action="select-play-mode" data-mode="' + m + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="quality-radio">' + (on ? icon('check') : '') + '</span>' +
        '<span class="play-mode-glyph">' + icon(PLAY_MODE_ICONS[m]) + '</span>' +
        '<span class="quality-main"><span class="quality-head"><span class="quality-name">' + esc(PLAY_MODE_LABELS[m]) + '</span></span>' +
        '<span class="quality-sub">' + esc(PLAY_MODE_DESCS[m]) + '</span></span>' +
      '</button>';
    }).join('');
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet quality-sheet play-mode-sheet" role="dialog" aria-modal="true" aria-label="播放模式">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sheet-head"><div><div class="sheet-title">播放模式</div><div class="sheet-sub">当前：' + playModeLabel(mode) + '</div></div>' +
      '<button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="quality-list">' + rows + '</div>' +
      '<div class="quality-note">手动上一首 / 下一首始终切歌，播完后的行为由这里决定。</div></div>' +
    '</div>';
  }
  function openPlayModeSheet() {
    if (!player.current) { showToast('先播放一首歌再选择播放模式'); return; }
    ui.sheet = 'play-mode';
    qs('#sheet-root').innerHTML = playModeSheetHtml();
    syncBodyLock();
    haptic();
  }
  function selectPlayerPlayMode(mode) {
    closeSheet();
    setPlayerPlayMode(mode);
  }
  function qualitySheetHtml() {
    const pref = qualityPref();
    const cur = player.current;
    let sub = '选择后优先使用，音质偏好会记住';
    if (cur) {
      sub = '当前歌曲：' + String(cur.title || '未知歌曲');
      if (player.actualQuality) sub += ' · 实际 ' + currentQualityLabel();
    }
    const rows = QUALITY_OPTIONS.map(function (o) {
      const on = o.key === pref;
      return '<button class="quality-option' + (on ? ' selected' : '') + '" type="button" data-action="select-quality" data-quality="' + o.key + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="quality-radio">' + (on ? icon('check') : '') + '</span>' +
        '<span class="quality-main"><span class="quality-head"><span class="quality-name">' + esc(o.name) + '</span><span class="quality-desc">' + esc(o.desc) + '</span></span>' +
        '<span class="quality-sub">' + esc(o.sub) + '</span></span>' +
      '</button>';
    }).join('');
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet quality-sheet" role="dialog" aria-modal="true" aria-label="音质选择">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sheet-head"><div><div class="sheet-title">音质选择</div><div class="sheet-sub">' + esc(sub) + '</div></div>' +
      '<button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="quality-list">' + rows + '</div>' +
      '<div class="quality-note">实际档位取决于歌曲与会员，不支持时会自动降级。</div></div>' +
    '</div>';
  }
  function openQualitySheet() {
    if (!player.current) { showToast('先播放一首歌再选择音质'); return; }
    ui.sheet = 'quality';
    qs('#sheet-root').innerHTML = qualitySheetHtml();
    syncBodyLock();
    haptic();
  }
  function selectPlayerQuality(q) {
    q = normalizeQuality(q);
    const prev = qualityPref();
    closeSheet();
    if (q === prev) return;
    state.qualityPref = q;
    saveState();
    haptic();
    if (!player.current) {
      if (player.fullOpen) renderFullPlayer();
      showToast('音质已设为 ' + QUALITY_LABELS[q]);
      return;
    }
    const a = getAudio();
    const native = hasNativeAudio();
    const hadUrl = !!player.hasUrl;
    const switchIndex = player.index;
    const resumeAt = hadUrl ? (native ? (Number(player.currentTime) || 0) : (a ? (Number(a.currentTime) || player.currentTime || 0) : 0)) : 0;
    const resumePlay = hadUrl ? !!player.playing : true;
    const applySwitch = function () {
      if (!player.current || player.index !== switchIndex) return;
      player.pendingResumeTime = resumeAt;
      player.pendingResumePlay = resumePlay;
      player.pendingQualitySwitch = true;
      player.pendingPause = false;
      player.actualQuality = ''; player.qualityLabel = '';
      clearNativePauseTimer();
      if (native) { try { bridge.nativeAudioStop(); } catch (e) {} }
      else if (a && !a.paused) { try { a.pause(); } catch (e) {} }
      requestPlayerUrl(player.index);
    };
    if (!native && hadUrl && a && !a.paused && player.fadeGain > 0.001) {
      player.pendingFadeIn = false;
      player.pendingPause = false;
      fadeOutAudioThen(applySwitch);
    } else {
      applySwitch();
    }
  }
  window.__onPlayUrl = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') return;
    if (String(res.requestId || '') !== String(player.requestSeq)) return;
    const vipPlat = res.platform === 'qq' ? 'qq' : 'netease';
    if (!res.ok) {
      if (res.reason === 'vip') setAccountVip(vipPlat, false, true);
      player.loading = false;
      player.playing = false;
      player.hasUrl = false;
      var playErr = String(res.message || '无法播放这首歌');
      if (/VIP|会员|版权|付费|受限|下架|地区|试听|无法播放|登录/.test(playErr)) {
        var otherName = vipPlat === 'qq' ? '网易云音乐' : 'QQ 音乐';
        if (playErr.indexOf('不会自动跨平台') < 0) playErr += '。可切换到' + otherName + '搜索同一歌曲（不会自动跨平台播放）';
      }
      player.error = playErr;
      player.pendingQualitySwitch = false; player.pendingResumeTime = 0; player.pendingResumePlay = false;
      renderPlayer();
      updateTrackPlayButtons();
      if (player.fullOpen) renderFullPlayer();
      showToast(player.error);
      return;
    }
    player.loading = false;
    player.error = '';
    player.trial = !!res.trial;
    if (player.trial) setAccountVip(vipPlat, false, true);
    else if (res.vipRequired === true) setAccountVip(vipPlat, true, true);
    const requestedQ = normalizeQuality(res.requestedQuality || player.requestedQuality || qualityPref());
    const actualQ = normalizeQuality(res.qualityLevel || res.quality || requestedQ);
    const actualLabel = String(res.quality || QUALITY_LABELS[actualQ] || '标准');
    player.actualQuality = actualQ;
    player.qualityLabel = actualLabel;
    const wasQualitySwitch = !!player.pendingQualitySwitch;
    const resumeAt = Number(player.pendingResumeTime || 0);
    const shouldPlay = wasQualitySwitch ? !!player.pendingResumePlay : true;
    player.pendingQualitySwitch = false; player.pendingResumeTime = 0; player.pendingResumePlay = false;
    if (res.message) showToast(String(res.message));
    else if (wasQualitySwitch && requestedQ !== actualQ) showToast('当前歌曲没有可用的 ' + QUALITY_LABELS[requestedQ] + ' 音质，已按 ' + actualLabel + ' 播放');
    else if (wasQualitySwitch) showToast('已切换为 ' + actualLabel + ' 音质');
    const seq = player.requestSeq;
    const url = String(res.url || '');
    player.currentUrl = url;
    if (hasNativeAudio()) {
      if (!url) {
        player.hasUrl = false; player.error = '音频地址无效，无法播放';
        renderPlayer(); updateTrackPlayButtons(); if (player.fullOpen) renderFullPlayer(); showToast(player.error);
        return;
      }
      clearNativePauseTimer();
      player.hasUrl = true;
      player.pendingPause = false;
      player.currentTime = resumeAt > 0.3 ? resumeAt : 0;
      player.duration = 0;
      player.playing = false;
      player.loading = !!shouldPlay;
      player.fadeGain = 0;
      player.pendingFadeIn = !!shouldPlay;
      try {
        bridge.nativeAudioLoad(JSON.stringify({
          requestId: String(seq),
          url: url,
          platform: vipPlat,
          startMs: Math.round(player.currentTime * 1000),
          autoPlay: !!shouldPlay,
          fadeInMs: FADE_IN_MS
        }));
      } catch (e) {
        handlePlayRejection(seq, e);
        return;
      }
      renderPlayer();
      updateTrackPlayButtons();
      if (player.fullOpen) syncFullPlayerState();
      return;
    }
    const a = getAudio();
    if (!a) return;
    player.hasUrl = true;
    player.pendingPause = false;
    if (shouldPlay) prepareAudioFadeIn();
    else { cancelAudioFade(); player.pendingFadeIn = false; player.fadeGain = 0; applyAudioFadeVolume(); }
    player.currentTime = resumeAt > 0.3 ? resumeAt : 0;
    player.duration = 0;
    if (resumeAt > 0.3) {
      const onMeta = function () {
        a.removeEventListener('loadedmetadata', onMeta);
        try {
          const dur = isFinite(a.duration) && a.duration > 0 ? a.duration : resumeAt;
          a.currentTime = Math.min(resumeAt, Math.max(0, dur - 0.5));
        } catch (e) {}
        player.currentTime = resumeAt;
        updatePlayerProgressDom();
      };
      a.addEventListener('loadedmetadata', onMeta);
    }
    try {
      a.src = url;
      a.load();
    } catch (e) {
      player.hasUrl = false; player.error = '音频地址无效，无法播放';
      renderPlayer(); updateTrackPlayButtons(); if (player.fullOpen) renderFullPlayer(); showToast(player.error);
      return;
    }
    if (!shouldPlay) {
      player.loading = false;
      player.playing = false;
      renderPlayer();
      updateTrackPlayButtons();
      if (player.fullOpen) syncFullPlayerState();
      return;
    }
    const p = playAudioWithFadeIn(a, seq);
    if (p && p.catch) p.catch(function (err) { handlePlayRejection(seq, err); });
    renderPlayer();
    updateTrackPlayButtons();
    if (player.fullOpen) syncFullPlayerState();
  };
  function handleNativeAudioEvent(res) {
    if (!res || typeof res !== 'object' || !hasNativeAudio() || !player.current) return;
    const reqId = res.requestId ? String(res.requestId) : '';
    if (reqId && reqId !== String(player.requestSeq)) return;
    const ev = String(res.event || '');
    const pos = Number(res.position);
    const dur = Number(res.duration);
    if (ev === 'prepared') {
      if (dur > 0) player.duration = dur / 1000;
      if (pos > 0) player.currentTime = pos / 1000;
      updatePlayerProgressDom();
      return;
    }
    if (ev === 'playing') {
      clearNativePauseTimer();
      player.loading = false;
      player.playing = true;
      player.hasUrl = true;
      player.error = '';
      player.pendingPause = false;
      player.pendingFadeIn = false;
      player.fadeGain = 1;
      if (dur > 0) player.duration = dur / 1000;
      if (pos > 0) player.currentTime = pos / 1000;
      renderPlayer();
      updateTrackPlayButtons();
      syncFullPlayerState();
      updatePlayerProgressDom();
      return;
    }
    if (ev === 'progress') {
      if (player.seeking) return;
      player.currentTime = Math.max(0, pos) / 1000;
      if (dur > 0) player.duration = dur / 1000;
      updatePlayerProgressDom();
      return;
    }
    if (ev === 'paused') {
      clearNativePauseTimer();
      player.pendingPause = false;
      player.pendingFadeIn = false;
      player.loading = false;
      player.playing = false;
      player.fadeGain = 0;
      if (dur > 0) player.duration = dur / 1000;
      if (pos > 0) player.currentTime = pos / 1000;
      renderPlayer();
      updateTrackPlayButtons();
      syncFullPlayerState();
      updatePlayerProgressDom();
      return;
    }
    if (ev === 'ended') {
      clearNativePauseTimer();
      player.playing = false;
      player.loading = false;
      if (dur > 0) player.duration = dur / 1000;
      player.currentTime = player.duration || 0;
      playerNext(false);
      return;
    }
    if (ev === 'error') {
      clearNativePauseTimer();
      if (!player.current) return;
      if (!player.refreshRetried) {
        player.refreshRetried = true;
        requestPlayerUrl(player.index);
        return;
      }
      player.loading = false;
      player.playing = false;
      player.hasUrl = false;
      player.error = '播放链接已失效或网络异常，请重试';
      renderPlayer();
      updateTrackPlayButtons();
      if (player.fullOpen) renderFullPlayer();
      showToast(player.error);
    }
  }
  window.__onNativeAudio = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    handleNativeAudioEvent(res);
  };
  function setupAudioEvents() {
    if (hasNativeAudio()) return;
    const a = getAudio();
    if (!a || a.dataset.msBound === '1') return;
    a.dataset.msBound = '1';
    a.addEventListener('play', function () {
      player.playing = true;
      if (!player.error) player.loading = false;
      if (player.pendingFadeIn) beginAudioFadeIn();
      renderPlayer();
      updateTrackPlayButtons();
      syncFullPlayerState();
    });
    a.addEventListener('pause', function () {
      if (player.loading) return;
      player.playing = false;
      if (!player.pendingPause) {
        cancelAudioFade();
        player.pendingFadeIn = false;
        // 系统打断触发的 pause 不再把音量写成 0，避免恢复播放时停在静音
        player.fadeGain = 1;
        applyAudioFadeVolume();
      }
      renderPlayer();
      updateTrackPlayButtons();
      syncFullPlayerState();
    });
    a.addEventListener('loadedmetadata', function () {
      if (isFinite(a.duration) && a.duration > 0) player.duration = a.duration;
      updatePlayerProgressDom();
    });
    a.addEventListener('durationchange', function () {
      if (isFinite(a.duration) && a.duration > 0) player.duration = a.duration;
      updatePlayerProgressDom();
    });
    a.addEventListener('timeupdate', function () {
      if (player.seeking) return;
      player.currentTime = Number(a.currentTime) || 0;
      updatePlayerProgressDom();
    });
    a.addEventListener('ended', function () {
      if (!player.current) return;
      player.playing = false;
      playerNext(false);
    });
    a.addEventListener('error', function () {
      if (!player.current || !player.hasUrl) return;
      if (!player.refreshRetried) {
        player.refreshRetried = true;
        requestPlayerUrl(player.index);
        return;
      }
      player.loading = false;
      player.playing = false;
      player.hasUrl = false;
      player.error = '播放链接已失效或网络异常，请重试';
      renderPlayer();
      updateTrackPlayButtons();
      if (player.fullOpen) renderFullPlayer();
      showToast(player.error);
    });
  }
  function selectedPlaylistSongs() {
    const ids = Array.from(ui.playlistTrackSel || []);
    const tracks = (ui.playlistDetail && ui.playlistDetail.tracks) || [];
    const out = [];
    ids.forEach(function (id) {
      const t = tracks.find(function (x) { return String(x.songId) === id; });
      if (t && t.songId) out.push({ songId: String(t.songId), songType: Number(t.songType || 0), mid: String(t.mid || ''), title: String(t.title || ''), artist: String(t.artist || '') });
    });
    return out;
  }
  function syncPlaylistAfterChange(pl, detail) {
    if (!pl) return;
    if (detail) {
      pl.count = Number(detail.count || (detail.tracks || []).length);
      pl.trackIds = (detail.trackIds || []).map(String);
      pl.tracks = (detail.tracks || []).map(function (t) { return String(t.title || '') + '|' + String(t.artist || ''); }).filter(function (x) { return x && x !== '|'; });
      if (Array.isArray(detail.tracks)) {
        pl.detailTracks = detail.tracks;
        pl.detailFetchedAt = Date.now();
        pl.detailLoaded = true;
      } else {
        pl.detailFetchedAt = 0;
      }
    } else {
      pl.detailFetchedAt = 0;
    }
    saveState();
  }
  function requestPlaylistCreate() {
    openPrompt({ title: '新建歌单', placeholder: '歌单名称', maxLength: 40, confirmText: '创建' }, function (name) {
      if (!name) return;
      if (state.playlists.some(function (p) { return String(p.name) === String(name); })) { showToast('已有同名歌单'); return; }
      pushSnapshot('新建歌单前');
      runNeteaseAction('正在新建歌单', { action: 'create', name: name }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        const created = addCreatedPlaylistToState({ id: res.id, name: res.name || name, songlistId: res.songlistId || '', specialType: 0, subscribed: false });
        saveState();
        showToast('已新建歌单「' + (created ? created.name : name) + '」');
        if (created) openPlaylistDetail(created.id); else render();
      }, { initial: '正在' + pn() + '创建歌单…' });
    });
  }
  function requestPlaylistRename() {
    const pl = currentPlaylist();
    if (!pl) return;
    if (!isEditablePlaylist(pl)) { showToast('只读歌单不能重命名'); return; }
    if (state.activePlatform === 'qq') { showToast('QQ 音乐暂不支持第三方重命名歌单，请在手机 QQ 音乐里修改'); return; }
    openPrompt({ title: '重命名歌单', value: pl.name, maxLength: 40, confirmText: '重命名' }, function (name) {
      if (!name || name === pl.name) return;
      if (state.playlists.some(function (p) { return String(p.id) !== String(pl.id) && String(p.name) === String(name); })) { showToast('已有同名歌单'); return; }
      runNeteaseAction('正在重命名歌单', { action: 'rename', playlistId: String(pl.id), name: name }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        pl.name = String(res.name || name);
        if (ui.playlistDetail) ui.playlistDetail.name = pl.name;
        Object.keys(state.mapping || {}).forEach(function (k) {
          const v = state.mapping[k];
          if (v && v.playlistId && String(v.playlistId) === String(pl.id)) v.playlistName = pl.name;
        });
        (state.wizard && state.wizard.schemes || []).forEach(function (s) {
          if (s.target && s.target.playlistId && String(s.target.playlistId) === String(pl.id)) s.target.playlistName = pl.name;
        });
        saveState();
        render();
        showToast('已重命名为「' + pl.name + '」');
      }, { initial: '正在重命名歌单…' });
    });
  }
  // v0.5.1：删歌单前导出 CSV 留档
  function playlistTrackRowsForBackup(pl) {
    const out = [];
    const seen = new Set();
    const detail = (ui.playlistDetail && String(ui.playlistDetail.id) === String(pl.id) && Array.isArray(ui.playlistDetail.tracks)) ? ui.playlistDetail.tracks : null;
    if (detail && detail.length) {
      detail.forEach(function (t) {
        const sid = String(t.songId || '');
        const key = sid || (String(t.title || '') + '|' + String(t.artist || ''));
        if (seen.has(key)) return;
        seen.add(key);
        out.push({ title: t.title || '', artist: t.artist || '', songId: sid });
      });
      return out;
    }
    const tracks = Array.isArray(pl.tracks) ? pl.tracks : [];
    const ids = Array.isArray(pl.trackIds) ? pl.trackIds : [];
    tracks.forEach(function (raw, i) {
      const str = String(raw || '');
      const cut = str.indexOf('|');
      const title = cut >= 0 ? str.slice(0, cut) : str;
      const artist = cut >= 0 ? str.slice(cut + 1) : '';
      const sid = String(ids[i] || '');
      const key = sid || (title + '|' + artist);
      if (seen.has(key)) return;
      seen.add(key);
      out.push({ title: title, artist: artist, songId: sid });
    });
    if (!out.length && ids.length) ids.forEach(function (id) { out.push({ title: '', artist: '', songId: String(id) }); });
    return out;
  }
  function playlistBackupCsvText(playlists) {
    const head = ['歌单', '序号', '歌名', '歌手', 'song_id'];
    const lines = [head.join(',')];
    let total = 0, nameless = 0;
    (playlists || []).forEach(function (pl) {
      const rows = playlistTrackRowsForBackup(pl);
      if (!rows.length && (Number(pl.count) || 0) > 0) nameless++;
      rows.forEach(function (r, i) {
        if (!r.title) nameless++;
        total++;
        const cells = [pl.name || '', i + 1, r.title, r.artist, r.songId];
        lines.push(cells.map(function (c, idx) { return csvCell(c, idx === 0 || idx === 2 || idx === 3); }).join(','));
      });
    });
    return { text: '\ufeff' + lines.join('\r\n') + '\r\n', total: total, nameless: nameless };
  }
  function exportPlaylistBackupCsv(playlists) {
    const list = (playlists || []).filter(Boolean);
    if (!list.length) return;
    const res = playlistBackupCsvText(list);
    const d = new Date();
    const p2 = function (x) { return String(x).padStart(2, '0'); };
    const stamp = d.getFullYear() + p2(d.getMonth() + 1) + p2(d.getDate()) + '-' + p2(d.getHours()) + p2(d.getMinutes());
    const base = list.length === 1
      ? ('歌单-' + String(list[0].name || '未命名').replace(/[\\/:*?"<>|]/g, '_').slice(0, 24))
      : ('歌单留档-' + list.length + '个');
    const filename = 'MusicSorter-' + base + '-' + stamp + '.csv';
    if (bridge && typeof bridge.exportFile === 'function') {
      try { bridge.exportFile(filename, res.text, 'text/csv'); }
      catch (e) { showToast('无法调起系统保存器'); return; }
      if (res.nameless > 0) showToast('已导出 ' + res.total + ' 首，其中 ' + res.nameless + ' 首缺歌名（重新同步后再导出可补全）');
      return;
    }
    try {
      const blob = new Blob([res.text], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      showToast('已导出 ' + list.length + ' 个歌单 · ' + res.total + ' 首');
    } catch (e) { showToast('导出失败'); }
  }

  function requestPlaylistDelete() {
    const pl = currentPlaylist();
    if (!pl) return;
    if (!isEditablePlaylist(pl)) { showToast('只读歌单不能删除'); return; }
    if (state.activePlatform === 'qq' && String(pl.id) === '201') { showToast('「我喜欢的音乐」不能删除'); return; }
    openConfirm({ title: '删除歌单？', message: '将从' + pn() + '删除歌单「' + pl.name + '」及其中的 ' + playlistCountText(pl) + ' 首歌曲（歌曲本身不会从喜欢列表删除）。此操作不能撤销。', confirmText: '删除歌单', cancelText: '取消', danger: true, extraText: '导出 CSV 留档', onExtra: function () { exportPlaylistBackupCsv([pl]); } }, function () {
      pushSnapshot('删除歌单前');
      runNeteaseAction('正在删除歌单', { action: 'delete', playlistId: String(pl.id) }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        removePlaylistLocal(pl);
        ui.playlistSel = null;
        ui.playlistDetail = null;
        ui.playlistTrackSel = new Set();
        render();
        showToast('已删除歌单「' + pl.name + '」');
      }, { initial: '正在从' + pn() + '删除歌单…' });
    });
  }

  // ── v0.4.9：歌单多选 / 批量删除 / 合并 ─────────────────
  function removePlaylistLocal(pl) {
    if (!pl) return;
    const pid = String(pl.id);
    state.playlists = state.playlists.filter(function (p) { return String(p.id) !== pid; });
    Object.keys(state.mapping || {}).forEach(function (k) {
      const v = state.mapping[k];
      if (v && v.playlistId && String(v.playlistId) === pid) delete state.mapping[k];
    });
    (state.wizard && state.wizard.schemes || []).forEach(function (s) {
      if (s.target && s.target.playlistId && String(s.target.playlistId) === pid) s.target = { type: 'skip', playlistId: '', playlistName: '跳过' };
    });
    wizardForgetResultForPlaylist(pid);
    if (String(player.playlistId) === pid) stopPlayer(true);
    if (ui.playlistDetail && String(ui.playlistDetail.id) === pid) { ui.playlistDetail = null; ui.playlistTrackSel = new Set(); }
    if (ui.playlistSel && String(ui.playlistSel) === pid) ui.playlistSel = null;
    saveState();
  }
  window.__plSelState = function () {
    return { mode: !!ui.plSelMode, picks: Array.from(ui.plPick || []), busy: !!ui.actionBusy, syncing: !!ui.syncing, writing: !!ui.writing };
  };
  function plSelectedPlaylists() {
    const ids = ui.plPick || new Set();
    return state.playlists.filter(function (p) { return isEditablePlaylist(p) && ids.has(String(p.id)); });
  }
  function renderKeepScroll() {
    const y = window.scrollY || 0;
    render();
    window.scrollTo(0, y);
  }
  function enterPlaylistSel(id) {
    if (ui.plSelMode) return;
    if (ui.actionBusy || ui.syncing || ui.writing) { showToast('当前有任务进行中，请稍后再试'); return; }
    ui.plSelMode = true;
    ui.plPick = new Set(id ? [String(id)] : []);
    haptic();
    renderKeepScroll();
  }
  function exitPlaylistSel(silent) {
    if (!ui.plSelMode) return;
    ui.plSelMode = false;
    ui.plPick = new Set();
    ui.plMerge = null;
    ui.plMergeTargetId = '';
    ui.plMergeDelSrc = false;
    ui.plMergeName = '';
    renderKeepScroll();
    if (!silent) haptic();
  }
  function togglePlPick(id) {
    id = String(id);
    if (!ui.plPick) ui.plPick = new Set();
    if (ui.plPick.has(id)) ui.plPick.delete(id); else ui.plPick.add(id);
    haptic();
    renderKeepScroll();
  }
  function plSelectAllToggle() {
    const ids = playlistVisibleEditable().map(function (p) { return String(p.id); });
    const all = ids.length > 0 && ids.every(function (id) { return ui.plPick.has(id); });
    ui.plPick = new Set(all ? [] : ids);
    haptic();
    renderKeepScroll();
  }
  function uniquePlaylistName(base) {
    const raw = String(base || '合并歌单').trim().slice(0, 40) || '合并歌单';
    if (!state.playlists.some(function (p) { return String(p.name) === raw; })) return raw;
    for (let i = 2; i < 100; i++) {
      const suffix = ' ' + i;
      const cut = raw.slice(0, Math.max(1, 40 - suffix.length)) + suffix;
      if (!state.playlists.some(function (p) { return String(p.name) === cut; })) return cut;
    }
    return raw.slice(0, 34) + ' ' + Date.now().toString().slice(-4);
  }
  function deletePlaylistsSequential(ids, idx, okNames, failed, done) {
    if (idx >= ids.length) { done(okNames, failed); return; }
    const id = String(ids[idx]);
    const pl = state.playlists.find(function (p) { return String(p.id) === id; });
    if (!pl) { deletePlaylistsSequential(ids, idx + 1, okNames, failed, done); return; }
    runNeteaseAction('正在删除歌单', { action: 'delete', playlistId: id }, function (res) {
      if (res && res.ok) { okNames.push(pl.name); removePlaylistLocal(pl); }
      else failed.push(pl.name + '：' + actionErrorMessage(res));
      setTimeout(function () { deletePlaylistsSequential(ids, idx + 1, okNames, failed, done); }, 260);
    }, { initial: '正在删除「' + pl.name + '」（' + (idx + 1) + '/' + ids.length + '）…' });
  }
  function requestBulkDeletePlaylists() {
    const list = plSelectedPlaylists();
    if (!list.length) return;
    const names = list.map(function (p) { return '「' + p.name + '」'; }).join('、');
    openConfirm({
      title: '删除 ' + list.length + ' 个歌单？',
      message: '将从' + pn() + '删除 ' + names + '。歌单里的歌曲不会从喜欢列表删除，但歌单本身及其中的排序无法恢复，此操作不能撤销。',
      confirmText: '删除 ' + list.length + ' 个',
      cancelText: '取消',
      danger: true,
      extraText: '导出 CSV 留档（' + list.length + ' 个歌单）',
      onExtra: function () { exportPlaylistBackupCsv(list); }
    }, function () {
      pushSnapshot('批量删除歌单前');
      deletePlaylistsSequential(list.map(function (p) { return p.id; }), 0, [], [], function (ok, fail) {
        ui.plSelMode = false;
        ui.plPick = new Set();
        render();
        if (fail.length) showToast('已删除 ' + ok.length + ' 个，失败 ' + fail.length + ' 个：' + fail[0]);
        else showToast('已删除 ' + ok.length + ' 个歌单');
      });
    });
  }
  function startPlaylistMerge() {
    const list = plSelectedPlaylists();
    if (list.length < 2) { showToast('请至少选择 2 个歌单'); return; }
    if (ui.actionBusy || ui.syncing || ui.writing) { showToast('当前有任务进行中，请稍后'); return; }
    if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    const out = [];
    let i = 0;
    const step = function () {
      if (i >= list.length) {
        const seen = new Set();
        const songs = [];
        out.forEach(function (src) {
          (src.tracks || []).forEach(function (t) {
            const sid = String(t.songId || '');
            if (!sid || seen.has(sid)) return;
            seen.add(sid);
            songs.push({ songId: sid, songType: Number(t.songType || 0), mid: String(t.mid || ''), title: String(t.title || ''), artist: String(t.artist || '') });
          });
        });
        if (!songs.length) { showToast('所选歌单里没有歌曲，已取消合并'); return; }
        ui.plMerge = { sources: out, songs: songs };
        ui.plMergeTargetId = '';
        ui.plMergeDelSrc = false;
        ui.plMergeName = uniquePlaylistName(out.map(function (s) { return s.name; }).join(' + '));
        openPlaylistMergeSheet();
        return;
      }
      const pl = list[i];
      i++;
      runNeteaseAction('正在读取歌单', { action: 'fetchPlaylist', playlistId: String(pl.id), songlistId: String(pl.songlistId || '') }, function (res) {
        if (!res || !res.ok) {
          ui.plMerge = null;
          showToast('读取「' + pl.name + '」失败：' + actionErrorMessage(res) + '，已取消合并');
          return;
        }
        out.push({
          id: String(pl.id),
          name: String(res.name || pl.name),
          tracks: Array.isArray(res.tracks) ? res.tracks : [],
          trackIds: Array.isArray(res.trackIds) ? res.trackIds.map(String) : []
        });
        setTimeout(step, 120);
      }, { initial: '正在读取「' + pl.name + '」（' + i + '/' + list.length + '）…' });
    };
    step();
  }
  function playlistMergeStats() {
    const d = ui.plMerge;
    if (!d) return null;
    const isNew = !ui.plMergeTargetId;
    const target = isNew ? null : state.playlists.find(function (p) { return String(p.id) === String(ui.plMergeTargetId); });
    const valid = d.songs.filter(function (s) { return !playlistAddBlockedSong(s); });
    const targetIds = new Set(((target && target.trackIds) || []).map(String));
    const pending = valid.filter(function (s) { return isNew || !targetIds.has(String(s.songId)); });
    return { isNew: isNew, target: target, valid: valid, pending: pending, blocked: d.songs.length - valid.length, already: valid.length - pending.length };
  }
  function mountPlaylistMergeSheet() {
    const d = ui.plMerge;
    if (!d) return;
    const st = playlistMergeStats();
    if (!st) return;
    const srcIds = d.sources.map(function (s) { return String(s.id); });
    const editable = state.playlists.filter(function (p) { return isEditablePlaylist(p) && srcIds.indexOf(String(p.id)) < 0; });
    let opts = '<button class="picker-item ' + (st.isNew ? 'current' : '') + '" type="button" data-action="pl-merge-target" data-id=""><span class="playlist-cover c1">' + icon('plus') + '</span><span class="picker-text"><span class="picker-name">新建歌单</span><span class="picker-sub">用上面的名称新建，再加入合并后的歌曲</span></span><span class="radio">' + icon('check') + '</span></button>';
    editable.forEach(function (pl) {
      const cur = !st.isNew && String(pl.id) === String(ui.plMergeTargetId);
      opts += '<button class="picker-item ' + (cur ? 'current ' : '') + playlistCoverTone(pl) + '" type="button" data-action="pl-merge-target" data-id="' + attr(pl.id) + '"><span class="playlist-cover ' + playlistCoverTone(pl) + '">' + icon('note') + '</span><span class="picker-text"><span class="picker-name">' + esc(pl.name) + '</span><span class="picker-sub">已有歌单 · ' + playlistCountText(pl) + ' 首 · 只追加不覆盖</span></span><span class="radio">' + icon('check') + '</span></button>';
    });
    const sourceHtml = d.sources.map(function (s) {
      return '<div class="merge-source-item"><b>' + esc(s.name) + '</b><span>' + (s.tracks || []).length + ' 首</span></div>';
    }).join('');
    const prevLine = '去重后 ' + d.songs.length + ' 首 · 有效 ' + st.valid.length + (st.blocked ? ' · 失效 ' + st.blocked : '');
    const addLine = st.isNew
      ? ('将新建并加入 ' + st.pending.length + ' 首')
      : ('将新增 ' + st.pending.length + ' 首' + (st.already ? ' · 已在目标 ' + st.already + ' 首' : ''));
    const canMerge = st.isNew ? st.pending.length > 0 : (st.pending.length > 0 || st.target);
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">合并 ' + d.sources.length + ' 个歌单</div><div class="sheet-sub">合并后的歌曲会写进' + esc(pn()) + '云端歌单</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="merge-form">' +
        '<div class="merge-field-label">' + (st.isNew ? '新歌单名称' : '目标歌单名称') + '</div>' +
        '<input class="prompt-input merge-name-input" id="pl-merge-name" type="text" maxlength="40" autocomplete="off" placeholder="输入歌单名称" value="' + attr(st.isNew ? ui.plMergeName : (st.target && st.target.name) || ui.plMergeName) + '"' + (st.isNew ? '' : ' disabled') + '>' +
        (st.isNew ? '<div class="merge-name-chips">' + d.sources.map(function (s, idx) {
          const activeName = String(ui.plMergeName || '').trim() === String(s.name || '').trim();
          return '<button class="merge-name-chip' + (activeName ? ' active' : '') + '" type="button" data-action="pl-merge-usename" data-idx="' + idx + '">用「' + esc(s.name) + '」的名字</button>';
        }).join('') + '</div>' : '') +
        '<div class="merge-section-label">目标歌单</div><div class="picker-list pl-merge-targets">' + opts + '</div>' +
        '<button class="merge-delrow" type="button" data-action="pl-merge-toggle-del"><span class="check ' + (ui.plMergeDelSrc ? 'checked' : '') + '" role="checkbox" aria-checked="' + (ui.plMergeDelSrc ? 'true' : 'false') + '">' + icon('check') + '</span><span>合并完成后删除原歌单</span></button>' +
        (ui.plMergeDelSrc ? '<div class="merge-warn">勾选后 ' + d.sources.length + ' 个原歌单会被删除，其中的失效歌曲将失去归属；云端操作不可撤销。</div>' : '') +
        '<div class="merge-preview-card"><div class="merge-preview-main"><b>' + (st.isNew ? st.pending.length : st.pending.length) + ' 首</b><span>' + esc(addLine) + '</span></div><div class="merge-preview-dup">' + esc(prevLine) + '</div></div>' +
        '<div class="merge-section-label">来源歌单</div><div class="merge-source-list">' + sourceHtml + '</div>' +
        '<div class="merge-warn">云端歌单不可回滚；本地快照只能恢复本机记录，不能恢复云端歌单。</div>' +
      '</div></div>' +
      '<div class="sheet-footer merge-footer"><div class="merge-actions"><button class="btn btn-secondary" type="button" data-action="close-sheet"><span class="wiz-btn-label">取消</span></button><button class="btn btn-primary" type="button" data-action="pl-merge-confirm"' + (canMerge ? '' : ' disabled') + '>' + (st.isNew ? '开始合并' : '追加合并') + '</button></div></div>' +
      '</div>';
    syncBodyLock();
  }
  function playlistMergeUseSourceName(idx) {
    const d = ui.plMerge;
    const src = d && d.sources && d.sources[idx];
    if (!src) return;
    ui.plMergeName = String(src.name || '');
    const input = qs('#pl-merge-name');
    if (input) input.value = ui.plMergeName;
    document.querySelectorAll('.merge-name-chip').forEach(function (c) { c.classList.toggle('active', Number(c.dataset.idx) === Number(idx)); });
    haptic();
  }
  function openPlaylistMergeSheet() {
    if (!ui.plMerge) return;
    ui.sheet = 'pl-merge';
    mountPlaylistMergeSheet();
    haptic();
  }
  function confirmPlaylistMerge() {
    const d = ui.plMerge;
    if (!d) { closeSheet(); return; }
    const st = playlistMergeStats();
    if (!st) { closeSheet(); return; }
    const input = qs('#pl-merge-name');
    let name = st.isNew ? String(input ? input.value : ui.plMergeName).trim() : String(st.target ? st.target.name : '');
    if (st.isNew && !name) { showToast('请填写新歌单名称'); if (input) input.focus(); return; }
    if (st.isNew && name.length > 40) { showToast('名称最多 40 个字'); return; }
    if (!st.isNew && !st.target) { showToast('目标歌单不存在，请重新选择'); return; }
    const delSrc = !!ui.plMergeDelSrc;
    const sources = d.sources.slice();
    const songs = st.pending.slice();
    if (!songs.length && st.isNew) { showToast('没有可加入的歌曲'); return; }
    if (st.isNew) {
      const uniq = uniquePlaylistName(name);
      if (uniq !== name) { showToast('已有同名歌单，将创建为「' + uniq + '」'); name = uniq; }
    }
    const beforeIds = new Set((st.target && st.target.trackIds || []).map(String));
    closeSheet();
    pushSnapshot('合并歌单前');
    const finish = function (pl, actualAdded, isNew, delOk, delFail) {
      ui.plSelMode = false;
      ui.plPick = new Set();
      ui.plMerge = null;
      ui.plMergeTargetId = '';
      ui.plMergeDelSrc = false;
      ui.plMergeName = '';
      saveState();
      render();
      let msg = (isNew ? '已新建「' + pl.name + '」' : '已合并到「' + pl.name + '」') + '，加入 ' + actualAdded + ' 首';
      if (delOk.length) msg += '，删除原歌单 ' + delOk.length + ' 个';
      if (delFail.length) msg += '，' + delFail.length + ' 个原歌单删除失败';
      showToast(msg);
    };
    const afterVerify = function (pl, isNew) {
      runNeteaseAction('核对合并结果', { action: 'fetchPlaylist', playlistId: String(pl.id), songlistId: String(pl.songlistId || '') }, function (res) {
        let actual = songs.length;
        if (res && res.ok) {
          syncPlaylistAfterChange(pl, { count: res.count, tracks: res.tracks, trackIds: res.trackIds });
          const after = new Set((res.trackIds || []).map(String));
          let n = 0;
          after.forEach(function (id) { if (!beforeIds.has(String(id))) n++; });
          actual = Math.min(songs.length, n);
        } else {
          pl.count = Number(pl.count || 0) + songs.length;
          saveState();
        }
        render();
        if (!delSrc) { finish(pl, actual, isNew, [], []); return; }
        deletePlaylistsSequential(sources.map(function (s) { return s.id; }), 0, [], [], function (ok, fail) {
          finish(pl, actual, isNew, ok, fail);
        });
      }, { initial: '正在核对「' + pl.name + '」…', cancelable: false });
    };
    const addTo = function (pl, isNew) {
      if (!songs.length) { afterVerify(pl, isNew); return; }
      runNeteaseAction('正在合并歌曲', { action: 'add', playlistId: String(pl.id), songs: songs }, function (res) {
        if (!res || !res.ok) {
          showToast('合并失败：' + actionErrorMessage(res) + (isNew ? '（新歌单「' + pl.name + '」已创建，可稍后重试写入）' : '（目标歌单未变动）'));
          render();
          return;
        }
        afterVerify(pl, isNew);
      }, { initial: '准备写入 ' + songs.length + ' 首…' });
    };
    if (st.isNew) {
      runNeteaseAction('正在新建歌单', { action: 'create', name: name }, function (res) {
        if (!res || !res.ok) { showToast('新建歌单失败：' + actionErrorMessage(res)); return; }
        const created = addCreatedPlaylistToState({ id: res.id, name: res.name || name, songlistId: res.songlistId || '', specialType: 0, subscribed: false });
        saveState();
        if (!created) { showToast('新歌单信息异常，已停止合并'); return; }
        addTo(created, true);
      }, { initial: '正在创建「' + name + '」…' });
    } else {
      addTo(st.target, false);
    }
  }

  function openPlaylistAddSheet() {
    const pl = currentPlaylist();
    if (!pl) return;
    if (!isEditablePlaylist(pl)) { showToast('只读歌单不能添加歌曲'); return; }
    if (!ui.playlistDetail) { showToast('请先等待歌单歌曲读取完成'); return; }
    ui.playlistAddMode = true;
    ui.playlistPickSet = new Set();
    ui.playlistPickQuery = '';
    ui.playlistPickBig = '';
    ui.playlistPickSmall = '';
    ui.sheet = 'playlist-add';
    renderPlaylistAddSheet();
    syncBodyLock();
    haptic();
  }
  function playlistAddCategoryOf(r) {
    const p = primaryLabel(r);
    return { big: p.big || UNCLS_BIG, small: p.small || UNCLS_SMALL };
  }
  function playlistAddBlockedSong(r) {
    if (!r || state.activePlatform !== 'qq') return false;
    const type = Number(r.songType || 0);
    const mid = String(r.mid || '').trim();
    return type === 5 || !mid;
  }
  function playlistAddBaseCandidates() {
    const inIds = new Set(((ui.playlistDetail && ui.playlistDetail.trackIds) || []).map(String));
    const q = String(ui.playlistPickQuery || '').trim().toLowerCase();
    return state.likes.filter(function (r) {
      if (!r.songId || !/^\d+$/.test(String(r.songId))) return false;
      if (inIds.has(String(r.songId))) return false;
      if (!q) return true;
      return (String(r.title || '') + ' ' + String(r.artist || '') + ' ' + String(r.album || '')).toLowerCase().indexOf(q) >= 0;
    }).sort(function (a, b) { return String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN'); });
  }
  function playlistAddVisibleCandidates() {
    const big = ui.playlistPickBig || '';
    const small = ui.playlistPickSmall || '';
    return playlistAddBaseCandidates().filter(function (r) {
      const c = playlistAddCategoryOf(r);
      if (big && c.big !== big) return false;
      if (small && c.small !== small) return false;
      return true;
    });
  }
  function playlistAddCandidates() {
    return playlistAddVisibleCandidates().filter(function (r) { return !playlistAddBlockedSong(r); });
  }
  function playlistAddCategoryStats() {
    const base = playlistAddBaseCandidates().filter(function (r) { return !playlistAddBlockedSong(r); });
    const byBig = {};
    const order = [];
    base.forEach(function (r) {
      const c = playlistAddCategoryOf(r);
      if (!byBig[c.big]) { byBig[c.big] = { count: 0, smalls: {}, smallOrder: [] }; order.push(c.big); }
      byBig[c.big].count++;
      if (!byBig[c.big].smalls[c.small]) { byBig[c.big].smalls[c.small] = 0; byBig[c.big].smallOrder.push(c.small); }
      byBig[c.big].smalls[c.small]++;
    });
    const taxOrder = ((state.taxonomy || []).map(function (b) { return b && b.name; }).filter(Boolean));
    order.sort(function (a, b) {
      const ia = taxOrder.indexOf(a), ib = taxOrder.indexOf(b);
      if (ia >= 0 && ib >= 0) return ia - ib;
      if (ia >= 0) return -1;
      if (ib >= 0) return 1;
      return a.localeCompare(b, 'zh-CN');
    });
    return { total: base.length, byBig: byBig, order: order };
  }
  function playlistAddFiltersHtml() {
    const st = playlistAddCategoryStats();
    if (!st.total) return '';
    if (ui.playlistPickBig && !st.byBig[ui.playlistPickBig]) {
      ui.playlistPickBig = '';
      ui.playlistPickSmall = '';
    }
    if (ui.playlistPickBig && ui.playlistPickSmall && st.byBig[ui.playlistPickBig] && st.byBig[ui.playlistPickBig].smallOrder.indexOf(ui.playlistPickSmall) < 0) {
      ui.playlistPickSmall = '';
    }
    const big = ui.playlistPickBig || '';
    const small = ui.playlistPickSmall || '';
    let html = '<div class="pl-add-chip-row"><button class="pl-add-chip ' + (!big ? 'active' : '') + '" type="button" data-action="playlist-add-cat" data-big="" data-small="">全部<span>' + st.total + '</span></button>';
    st.order.forEach(function (name) {
      const info = st.byBig[name];
      html += '<button class="pl-add-chip ' + (big === name ? 'active' : '') + '" type="button" data-action="playlist-add-cat" data-big="' + attr(name) + '" data-small="">' + esc(name) + '<span>' + info.count + '</span></button>';
    });
    html += '</div>';
    if (big && st.byBig[big] && st.byBig[big].smallOrder.length > 1) {
      html += '<div class="pl-add-chip-row small"><button class="pl-add-chip ' + (!small ? 'active' : '') + '" type="button" data-action="playlist-add-cat" data-big="' + attr(big) + '" data-small="">全部小类<span>' + st.byBig[big].count + '</span></button>';
      st.byBig[big].smallOrder.forEach(function (sname) {
        html += '<button class="pl-add-chip ' + (small === sname ? 'active' : '') + '" type="button" data-action="playlist-add-cat" data-big="' + attr(big) + '" data-small="' + attr(sname) + '">' + esc(sname) + '<span>' + st.byBig[big].smalls[sname] + '</span></button>';
      });
      html += '</div>';
    }
    return html;
  }
  function playlistAddQuickbarHtml() {
    const all = playlistAddVisibleCandidates();
    const list = all.filter(function (r) { return !playlistAddBlockedSong(r); });
    const n = list.length;
    const blocked = all.length - n;
    const allSel = n > 0 && list.every(function (r) { return ui.playlistPickSet && ui.playlistPickSet.has(String(r.songId)); });
    const scoped = !!(ui.playlistPickBig || ui.playlistPickSmall);
    const label = allSel ? ('取消' + (scoped ? '当前分类' : '当前列表')) : ('全选' + (scoped ? '当前分类' : '当前列表'));
    return '<div class="pl-add-quickrow"><span class="pl-add-shown">显示 ' + n + ' 首可添加' + (blocked ? ' · 跳过 ' + blocked + ' 首失效' : '') + '</span>' +
      (n ? '<button class="text-btn pl-add-select-all" type="button" data-action="playlist-add-select-all">' + label + '（' + n + ' 首）</button>' : '') +
    '</div>';
  }
  function playlistAddListHtml() {
    const list = playlistAddVisibleCandidates();
    const filtered = !!(String(ui.playlistPickQuery || '').trim() || ui.playlistPickBig || ui.playlistPickSmall);
    if (!list.length) {
      if (filtered) return '<div class="empty-state pl-add-empty"><div class="empty-icon">' + icon('search') + '</div><div class="empty-title">没有匹配的歌曲</div><div class="empty-sub">换个关键词或分类试试。</div><button class="btn btn-secondary btn-sm" type="button" data-action="playlist-add-clear-filters" style="margin-top:12px">清空筛选条件</button></div>';
      return '<div class="empty-state"><div class="empty-icon">' + icon('sparkles') + '</div><div class="empty-title">喜欢歌曲都在这个歌单里了</div><div class="empty-sub">可以先同步' + esc(pn()) + '喜欢歌曲，或去其他歌单看看。</div></div>';
    }
    return list.map(function (r) {
      const sid = String(r.songId);
      const lab = (primaryLabel(r).small || '');
      if (playlistAddBlockedSong(r)) {
        return '<div class="pl-add-row disabled" aria-disabled="true" data-id="' + attr(sid) + '">' +
          '<span class="check disabled-check"></span>' +
          '<span class="pl-add-main"><span class="pl-add-title">' + esc(r.title) + '</span><span class="pl-add-sub">' + esc(r.artist || '未知歌手') + (lab && lab !== UNCLS_SMALL ? ' · ' + esc(lab) : '') + ' · QQ 音乐已失效，无法添加</span></span>' +
          '<span class="pl-add-badge">已失效</span>' +
        '</div>';
      }
      const checked = ui.playlistPickSet && ui.playlistPickSet.has(sid);
      return '<button class="pl-add-row ' + (checked ? 'selected' : '') + '" type="button" data-action="playlist-add-toggle" data-id="' + attr(sid) + '">' +
        '<span class="check ' + (checked ? 'checked' : '') + '">' + icon('check') + '</span>' +
        '<span class="pl-add-main"><span class="pl-add-title">' + esc(r.title) + '</span><span class="pl-add-sub">' + esc(r.artist || '未知歌手') + (lab && lab !== UNCLS_SMALL ? ' · ' + esc(lab) : '') + '</span></span>' +
      '</button>';
    }).join('');
  }
  function syncPlaylistAddParts() {
    const filters = qs('#pl-add-filters');
    if (filters) filters.innerHTML = playlistAddFiltersHtml();
    const quick = qs('#pl-add-quickbar');
    if (quick) quick.innerHTML = playlistAddQuickbarHtml();
    const list = qs('#pl-add-list');
    if (list) list.innerHTML = playlistAddListHtml();
    const n = ui.playlistPickSet ? ui.playlistPickSet.size : 0;
    const btn = qs('#pl-add-confirm');
    if (btn) { btn.disabled = n === 0; btn.textContent = '加入歌单（' + n + ' 首）'; }
  }
  function syncPlaylistAddQuickAndFooter() {
    const quick = qs('#pl-add-quickbar');
    if (quick) quick.innerHTML = playlistAddQuickbarHtml();
    const n = ui.playlistPickSet ? ui.playlistPickSet.size : 0;
    const btn = qs('#pl-add-confirm');
    if (btn) { btn.disabled = n === 0; btn.textContent = '加入歌单（' + n + ' 首）'; }
  }
  function renderPlaylistAddSheet() {
    const pl = currentPlaylist();
    if (!pl) return;
    const n = ui.playlistPickSet ? ui.playlistPickSet.size : 0;
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">添加歌曲到「' + esc(pl.name) + '」</div><div class="sheet-sub">可按分类快捷筛选并全选，已在歌单里的不会重复显示' + (state.activePlatform === 'qq' ? '；QQ 失效歌曲已标灰并跳过' : '') + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="pl-add-search"><span class="search-box">' + icon('search') + '<input id="pl-add-search" type="text" placeholder="搜索歌名或歌手" value="' + attr(ui.playlistPickQuery) + '" autocomplete="off"></span></div>' +
        '<div class="pl-add-filters" id="pl-add-filters">' + playlistAddFiltersHtml() + '</div>' +
        '<div class="pl-add-quickbar" id="pl-add-quickbar">' + playlistAddQuickbarHtml() + '</div>' +
        '<div class="pl-add-list" id="pl-add-list">' + playlistAddListHtml() + '</div></div>' +
      '<div class="sheet-footer pl-add-footer"><button class="btn btn-primary btn-block" type="button" data-action="playlist-add-confirm" id="pl-add-confirm" ' + (n ? '' : 'disabled') + '>加入歌单（' + n + ' 首）</button></div>' +
    '</div>';
  }
  function playlistAddToggle(songId) {
    const target = state.likes.find(function (x) { return String(x.songId) === String(songId); });
    if (playlistAddBlockedSong(target)) { showToast('这首歌在 QQ 音乐已失效，无法加入歌单'); return; }
    if (!ui.playlistPickSet) ui.playlistPickSet = new Set();
    if (ui.playlistPickSet.has(songId)) ui.playlistPickSet.delete(songId); else ui.playlistPickSet.add(songId);
    const checked = ui.playlistPickSet.has(songId);
    const row = document.querySelector('#pl-add-list .pl-add-row[data-id="' + songId + '"]');
    if (row) {
      row.classList.toggle('selected', checked);
      const cb = row.querySelector('.check');
      if (cb) cb.classList.toggle('checked', checked);
    }
    syncPlaylistAddQuickAndFooter();
    haptic();
  }
  function playlistAddSetCategory(big, small) {
    ui.playlistPickBig = big || '';
    ui.playlistPickSmall = ui.playlistPickBig ? (small || '') : '';
    syncPlaylistAddParts();
    const scroll = qs('#sheet-root .sheet-scroll');
    if (scroll) scroll.scrollTop = 0;
    haptic();
  }
  function playlistAddSelectAll() {
    const list = playlistAddCandidates();
    if (!list.length) return;
    if (!ui.playlistPickSet) ui.playlistPickSet = new Set();
    const ids = list.map(function (r) { return String(r.songId); });
    const allSel = ids.every(function (id) { return ui.playlistPickSet.has(id); });
    ids.forEach(function (id) { if (allSel) ui.playlistPickSet.delete(id); else ui.playlistPickSet.add(id); });
    syncPlaylistAddParts();
    haptic();
  }
  function playlistAddClearFilters() {
    ui.playlistPickQuery = '';
    ui.playlistPickBig = '';
    ui.playlistPickSmall = '';
    const input = qs('#pl-add-search');
    if (input) input.value = '';
    syncPlaylistAddParts();
    haptic();
  }
  function confirmPlaylistAdd() {
    const pl = currentPlaylist();
    if (!pl || !ui.playlistPickSet || !ui.playlistPickSet.size) return;
    const ids = Array.from(ui.playlistPickSet);
    const songs = [];
    let skippedLocal = 0;
    ids.forEach(function (id) {
      const r = state.likes.find(function (x) { return String(x.songId) === String(id); });
      if (!r) return;
      if (playlistAddBlockedSong(r)) { skippedLocal++; return; }
      songs.push({ songId: String(r.songId), songType: Number(r.songType || 0), mid: String(r.mid || ''), title: String(r.title || ''), artist: String(r.artist || '') });
    });
    if (!songs.length) { showToast(skippedLocal ? '所选歌曲在 QQ 音乐已失效，无法加入' : '请选择要加入的歌曲'); return; }
    const beforeIds = new Set(((ui.playlistDetail && ui.playlistDetail.trackIds) || []).map(String));
    const plId = String(pl.id);
    const plSonglistId = String(pl.songlistId || '');
    closeSheet();
    pushSnapshot('添加歌曲到歌单前');
    runNeteaseAction('正在加入歌单', { action: 'add', playlistId: plId, songs: songs }, function (res) {
      if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
      const failed = Number(res.totalFailed || 0);
      const nativeSkipped = Number(res.skippedInvalid || 0);
      runNeteaseAction('核对歌单', { action: 'fetchPlaylist', playlistId: plId, songlistId: plSonglistId }, function (res2) {
        if (!res2 || !res2.ok) {
          showToast('歌单加入请求已提交，但刷新核对失败：' + actionErrorMessage(res2) + '，请手动点刷新重试');
          return;
        }
        const tracks = Array.isArray(res2.tracks) ? res2.tracks : [];
        const trackIds = Array.isArray(res2.trackIds) ? res2.trackIds.map(String) : [];
        if (ui.playlistDetail && String(ui.playlistDetail.id) === plId) {
          ui.playlistDetail = { id: plId, name: String(res2.name || pl.name), count: Number(res2.count || tracks.length), tracks: tracks, trackIds: trackIds };
          pl.name = String(res2.name || pl.name);
          syncPlaylistAfterChange(pl, ui.playlistDetail);
          ui.playlistTrackSel = new Set();
        } else {
          pl.count = Number(res2.count || tracks.length);
          pl.trackIds = trackIds;
          pl.tracks = tracks.map(function (t) { return String(t.title || '') + '|' + String(t.artist || ''); });
          pl.detailTracks = tracks;
          pl.detailFetchedAt = Date.now();
          pl.detailLoaded = true;
          saveState();
        }
        render();
        const afterIds = new Set(trackIds.length ? trackIds : tracks.map(function (t) { return String(t.songId || ''); }));
        let newCount = 0;
        afterIds.forEach(function (id) { if (!beforeIds.has(id)) newCount++; });
        const actualAdded = Math.max(0, Math.min(songs.length, newCount));
        const missing = Math.max(0, songs.length - actualAdded);
        const skipped = skippedLocal + nativeSkipped + missing;
        if (failed > 0) {
          const f = res.failed && res.failed.length ? res.failed[0] : null;
          showToast('已加入 ' + actualAdded + ' 首，' + failed + ' 首失败' + (f && f.reason ? '：' + f.reason : ''));
        } else if (skipped > 0) {
          showToast('已加入 ' + actualAdded + ' 首，已跳过 ' + skipped + ' 首失效歌曲');
        } else {
          showToast('已加入 ' + actualAdded + ' 首歌曲');
        }
      }, { initial: '正在核对 QQ 音乐实际入库数量…', cancelable: false });
    }, { initial: '准备加入 ' + songs.length + ' 首…' });
  }
  function requestPlaylistRemoveSelected() {
    const pl = currentPlaylist();
    if (!pl || !isEditablePlaylist(pl)) return;
    const songs = selectedPlaylistSongs();
    if (!songs.length) { showToast('请先选择要移除的歌曲'); return; }
    openConfirm({ title: '从歌单移除歌曲？', message: '将从「' + pl.name + '」移除选中的 ' + songs.length + ' 首歌曲；歌曲本身不会从喜欢列表删除。', confirmText: '移除 ' + songs.length + ' 首', cancelText: '取消', danger: true }, function () {
      pushSnapshot('移除歌单歌曲前');
      runNeteaseAction('正在移除歌曲', { action: 'remove', playlistId: String(pl.id), songs: songs }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        const done = new Set((res.doneIds || []).map(String));
        const ok = Number(res.totalOk || 0);
        if (done.size && ui.playlistDetail) {
          ui.playlistDetail.tracks = (ui.playlistDetail.tracks || []).filter(function (t) { return !done.has(String(t.songId)); });
          ui.playlistDetail.trackIds = (ui.playlistDetail.trackIds || []).filter(function (id) { return !done.has(String(id)); });
          ui.playlistDetail.count = (ui.playlistDetail.tracks || []).length;
          ui.playlistTrackSel = new Set();
          syncPlaylistAfterChange(pl, ui.playlistDetail);
        }
        render();
        if ((res.totalFailed || 0) > 0) {
          const f = res.failed && res.failed.length ? res.failed[0] : null;
          showToast('已移除 ' + ok + ' 首，' + res.totalFailed + ' 首失败' + (f && f.reason ? '：' + f.reason : ''));
        } else showToast('已从歌单移除 ' + ok + ' 首');
      }, { initial: '准备移除 ' + songs.length + ' 首…' });
    });
  }
  function openPlaylistMoveSheet() {
    const pl = currentPlaylist();
    if (!pl || !isEditablePlaylist(pl)) return;
    const targets = state.playlists.filter(function (p) { return isEditablePlaylist(p) && String(p.id) !== String(pl.id); });
    let rows = targets.length ? targets.map(function (p) {
      return '<button class="pick-item" type="button" data-action="playlist-move-to" data-id="' + attr(p.id) + '"><span class="playlist-cover small">' + icon('playlist') + '</span><span class="pick-main"><span class="pick-name">' + esc(p.name) + '</span><span class="pick-sub">' + playlistCountText(p) + ' 首</span></span>' + icon('chevron-right') + '</button>';
    }).join('') : '<div class="empty-state"><div class="empty-title">没有其他可编辑歌单</div><div class="empty-sub">先在歌单管理里新建一个自建歌单，再回来移动。</div></div>';
    ui.sheet = 'playlist-move';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true"><div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">移动到另一个歌单</div><div class="sheet-sub">从「' + esc(pl.name) + '」移动已选 ' + (ui.playlistTrackSel ? ui.playlistTrackSel.size : 0) + ' 首</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div><div class="sheet-scroll"><div class="pick-list">' + rows + '</div></div></div>';
    syncBodyLock();
    haptic();
  }
  function choosePlaylistMoveTarget(targetId) {
    const source = currentPlaylist();
    const target = state.playlists.find(function (p) { return String(p.id) === String(targetId); });
    const songs = selectedPlaylistSongs();
    if (!source || !target || !songs.length) { showToast('没有可移动的歌曲'); return; }
    ui.sheet = 'confirm';
    openConfirm({ title: '移动歌曲？', message: '把 ' + songs.length + ' 首从「' + source.name + '」移动到「' + target.name + '」。会先加入目标歌单，成功后再从原歌单移除。', confirmText: '移动', cancelText: '取消' }, function () {
      pushSnapshot('移动歌单歌曲前');
      runNeteaseAction('正在加入目标歌单', { action: 'add', playlistId: String(target.id), songs: songs }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        const done = new Set((res.doneIds || []).map(String));
        const added = songs.filter(function (s) { return done.size ? done.has(String(s.songId)) : true; });
        if (!added.length) { showToast('没有歌曲成功加入目标歌单'); return; }
        target.count = Number(target.count || 0) + added.length;
        saveState();
        runNeteaseAction('正在从原歌单移除', { action: 'remove', playlistId: String(source.id), songs: added }, function (res2) {
          if (!res2 || !res2.ok) {
            showToast('已加入「' + target.name + '」，但原歌单移除失败：' + actionErrorMessage(res2));
            playlistFetchAgain();
            return;
          }
          const removed = new Set((res2.doneIds || []).map(String));
          if (ui.playlistDetail && String(ui.playlistDetail.id) === String(source.id)) {
            ui.playlistDetail.tracks = (ui.playlistDetail.tracks || []).filter(function (t) { return !removed.has(String(t.songId)); });
            ui.playlistDetail.trackIds = (ui.playlistDetail.trackIds || []).filter(function (id) { return !removed.has(String(id)); });
            ui.playlistDetail.count = (ui.playlistDetail.tracks || []).length;
            ui.playlistTrackSel = new Set();
            syncPlaylistAfterChange(source, ui.playlistDetail);
          }
          render();
          if ((res2.totalFailed || 0) > 0) showToast('已移动 ' + removed.size + ' 首到「' + target.name + '」，' + res2.totalFailed + ' 首未能从原歌单移除');
          else showToast('已移动 ' + removed.size + ' 首到「' + target.name + '」');
        }, { initial: '准备从原歌单移除 ' + added.length + ' 首…' });
      }, { initial: '准备加入 ' + songs.length + ' 首…' });
    });
  }
  function renderSelectionBar() {
    const el = qs('#selection-bar');
    const main = qs('#main');
    if (ui.tab === 'playlists') {
      if (ui.plSelMode) {
        const n = ui.plPick ? ui.plPick.size : 0;
        el.innerHTML = '<div class="floating-bar pl-sel-bar"><div class="bar-info"><div class="bar-title">已选 ' + n + ' 个歌单</div><div class="bar-sub">' + (n >= 2 ? '可合并成一个歌单，或批量删除' : (n === 1 ? '再选 1 个即可合并' : '再选 2 个即可合并')) + '</div></div><div class="bar-actions">' +
          '<button class="btn btn-ghost btn-sm" type="button" data-action="pl-select-cancel"><span class="wiz-btn-label">取消</span></button>' +
          '<button class="btn btn-secondary btn-sm" type="button" data-action="pl-merge-start"' + (n >= 2 ? '' : ' disabled') + '>合并</button>' +
          '<button class="btn btn-danger-soft btn-sm" type="button" data-action="pl-bulk-delete"' + (n >= 1 ? '' : ' disabled') + '>删除</button>' +
          '</div></div>';
        if (main) main.classList.toggle('has-floating', true);
        return;
      }
      const pl = currentPlaylist();
      const selCount = ui.playlistTrackSel ? ui.playlistTrackSel.size : 0;
      if (ui.playlistSel && pl && isEditablePlaylist(pl) && selCount > 0 && !ui.actionBusy) {
        el.innerHTML = '<div class="floating-bar"><div class="bar-info"><div class="bar-title">已选 ' + selCount + ' 首</div><div class="bar-sub">' + esc(pl.name) + '</div></div><div class="bar-actions"><button class="btn btn-ghost btn-sm" type="button" data-action="playlist-clear-selection"><span class="wiz-btn-label">取消</span></button><button class="btn btn-secondary btn-sm" type="button" data-action="playlist-move-selected">移动到…</button><button class="btn btn-danger-soft btn-sm" type="button" data-action="playlist-remove-selected">移除</button></div></div>';
        if (main) main.classList.toggle('has-floating', true);
        return;
      }
      el.innerHTML = '';
      if (ui.tab !== 'likes' && main) main.classList.toggle('has-floating', false);
      return;
    }
    if (ui.tab !== 'likes' || ui.selected.size === 0 || ui.preview) {
      el.innerHTML = '';
      if (main) main.classList.toggle('has-floating', ui.tab === 'join');
      return;
    }
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key); });
    const anyUnclass = rows.some(isUnclassified);
    let actions = '';
    if (anyUnclass) {
      actions = '<button class="btn btn-primary btn-sm" type="button" data-action="batch-edit">批量改分类</button>';
    } else {
      actions = '<button class="btn btn-secondary btn-sm" type="button" data-action="batch-edit">改分类</button><button class="btn btn-primary btn-sm" type="button" data-action="join-selected">加入歌单</button>';
    }
    el.innerHTML = '<div class="floating-bar likes-bar"><div class="bar-info"><div class="bar-title">已选 ' + ui.selected.size + ' 首</div><div class="bar-sub">' + (anyUnclass ? '含未分类歌曲，先补分类' : '可改分类、加入歌单或更多') + '</div></div><div class="bar-actions"><button class="btn btn-ghost btn-sm" type="button" data-action="clear-selection"><span class="wiz-btn-label">取消</span></button>' + actions + '<button class="btn btn-ghost btn-sm btn-icon" type="button" data-action="open-likes-more" aria-label="更多操作">' + icon('more') + '</button></div></div>';
    if (main) main.classList.toggle('has-floating', true);
  }

  // ── 分类词库编辑（v0.3.1） ─────────────────────────────
  function normalizeTaxDraft(arr) {
    const out = [];
    const seenBig = {};
    (Array.isArray(arr) ? arr : []).forEach(function (raw) {
      if (!raw) return;
      const name = String(raw.name || '').trim();
      if (!name || seenBig[name]) return;
      seenBig[name] = true;
      const children = [];
      (raw.children || []).forEach(function (c) {
        const s = String(c || '').trim();
        if (s && children.indexOf(s) < 0) children.push(s);
      });
      out.push({ name: name, children: children });
    });
    let other = out.find(function (b) { return b.name === UNCLS_BIG; });
    if (!other) { other = { name: UNCLS_BIG, children: ['其他风格', UNCLS_SMALL] }; out.push(other); }
    if (other.children.indexOf(UNCLS_SMALL) < 0) other.children.push(UNCLS_SMALL);
    if (!out.length) return clone(TAXONOMY_DEFAULT);
    return out;
  }
  function taxEnsureDraft() {
    if (!Array.isArray(ui.taxDraft)) ui.taxDraft = clone(state.taxonomy || TAXONOMY_DEFAULT);
    if (!Array.isArray(ui.taxRenames)) ui.taxRenames = [];
    if (typeof ui.taxQuery !== 'string') ui.taxQuery = '';
    if (!ui.taxCollapsed || typeof ui.taxCollapsed !== 'object' || Array.isArray(ui.taxCollapsed)) ui.taxCollapsed = {};
    if (!Array.isArray(ui.taxUndo)) ui.taxUndo = [];
    if (!Array.isArray(ui.taxLog)) ui.taxLog = [];
  }
  function taxonomyDraftValid(draft, big, small) {
    const b = (draft || []).find(function (x) { return x.name === big; });
    return !!b && (b.children || []).indexOf(small) >= 0;
  }
  function taxonomyLabelCounts() {
    const out = {};
    (state.likes || []).forEach(function (r) {
      const labels = Array.isArray(r.labels) && r.labels.length ? r.labels : [{ big: UNCLS_BIG, small: UNCLS_SMALL }];
      const seen = {};
      labels.forEach(function (l, i) {
        if (!l) return;
        const k = String(l.big) + '\u0001' + String(l.small);
        if (seen[k]) return;
        seen[k] = true;
        out[k] = (out[k] || 0) + 1;
      });
    });
    return out;
  }
function taxFilteredDraft() {
    taxEnsureDraft();
    const draft = ui.taxDraft || [];
    const q = String(ui.taxQuery || '').trim().toLowerCase();
    if (!q) return draft.map(function (b) { return { b: b, children: b.children || [], bigMatch: true }; });
    const out = [];
    draft.forEach(function (b) {
      const bigMatch = String(b.name).toLowerCase().indexOf(q) >= 0;
      const kids = (b.children || []).filter(function (s) {
        return bigMatch || String(s).toLowerCase().indexOf(q) >= 0;
      });
      if (bigMatch || kids.length) out.push({ b: b, children: kids, bigMatch: bigMatch });
    });
    return out;
  }
  function taxAllCollapsed() {
    const draft = ui.taxDraft || [];
    if (!draft.length) return false;
    const col = ui.taxCollapsed || {};
    return draft.every(function (b) { return !!col[b.name]; });
  }
  function taxRefreshCards() {
    const host = qs('#tax-cards');
    if (host) host.innerHTML = taxCardsHtml();
  }
  function taxToggleBig(big) {
    if (!ui.taxCollapsed) ui.taxCollapsed = {};
    if (ui.taxCollapsed[big]) delete ui.taxCollapsed[big]; else ui.taxCollapsed[big] = true;
    taxRefreshCards();
    haptic();
  }
  function taxToggleAll() {
    taxEnsureDraft();
    if (taxAllCollapsed()) ui.taxCollapsed = {};
    else {
      const col = {};
      (ui.taxDraft || []).forEach(function (b) { col[b.name] = true; });
      ui.taxCollapsed = col;
    }
    render();
    haptic();
  }
  function taxClearSearch() {
    ui.taxQuery = '';
    const inp = qs('#tax-search-input');
    if (inp) inp.value = '';
    const clear = qs('#tax-search-clear');
    if (clear) clear.classList.add('hidden');
    taxRefreshCards();
    if (inp) { try { inp.focus(); } catch (e) {} }
  }
  function taxCardsHtml() {
    taxEnsureDraft();
    const cnt = taxonomyLabelCounts();
    const q = String(ui.taxQuery || '').trim().toLowerCase();
    const entries = taxFilteredDraft();
    if (!entries.length) {
      return '<div class="settings-card tax-empty"><div class="empty-state"><div class="empty-icon">' + icon('search') + '</div><div class="empty-title">没有匹配的分类</div><div class="empty-sub">换个关键词，或清空搜索查看全部大类与小类。</div><button class="btn btn-secondary btn-sm" type="button" data-action="tax-clear-search" style="margin-top:12px">清空搜索</button></div></div>';
    }
    return entries.map(function (entry) {
      const b = entry.b;
      const fixedBig = b.name === UNCLS_BIG;
      const children = entry.children || [];
      const collapsed = !q && !!(ui.taxCollapsed && ui.taxCollapsed[b.name]);
      const bigCount = Object.keys(cnt).reduce(function (n, k) {
        const p = k.split('\u0001');
        return p[0] === b.name ? n + cnt[k] : n;
      }, 0);
      const childRows = children.map(function (s) {
        const fixedSmall = s === UNCLS_SMALL;
        const c = cnt[b.name + '\u0001' + s] || 0;
        return '<div class="tax-child"><div class="tax-child-main"><span class="tax-small-name">' + esc(s) + '</span><span class="tax-small-count">' + c + ' 首</span>' + (fixedSmall ? '<span class="tax-fixed">固定兜底</span>' : '') + '</div>' +
          (fixedSmall ? '' : '<button class="tax-more-btn" type="button" data-action="tax-small-menu" data-big="' + attr(b.name) + '" data-small="' + attr(s) + '" aria-label="小类操作：' + attr(s) + '">' + icon('more-vertical') + '</button>') +
        '</div>';
      }).join('');
      return '<div class="settings-card tax-card ' + toneClassForBig(b.name) + (collapsed ? ' collapsed' : '') + '">' +
        '<div class="tax-head"><button class="tax-head-toggle" type="button" data-action="tax-toggle-big" data-big="' + attr(b.name) + '" aria-expanded="' + (collapsed ? 'false' : 'true') + '"><span class="tax-collapse-ic' + (collapsed ? ' collapsed' : '') + '">' + icon('chevron-down') + '</span><span class="tax-head-main"><span class="tax-big-name">' + esc(b.name) + '</span><span class="tax-big-sub">' + (b.children || []).length + ' 个小类 · ' + bigCount + ' 首' + (q && !entry.bigMatch ? ' · 匹配 ' + children.length + ' 项' : '') + '</span></span></button>' +
          (fixedBig ? '<span class="tax-fixed tax-fixed-inline">固定兜底</span>' : '<button class="tax-more-btn" type="button" data-action="tax-big-menu" data-big="' + attr(b.name) + '" aria-label="大类操作：' + attr(b.name) + '">' + icon('more-vertical') + '</button>') +
        '</div>' +
        '<div class="tax-children' + (collapsed ? ' hidden' : '') + '">' + (childRows || '<div class="tax-child-empty">还没有小类，点下方新增。</div>') + '</div>' +
        '<button class="tax-add-small' + (collapsed ? ' hidden' : '') + '" type="button" data-action="tax-add-small" data-big="' + attr(b.name) + '">' + icon('plus') + '新增小类</button>' +
      '</div>';
    }).join('');
  }
  function renderTaxonomyHtml() {
    taxEnsureDraft();
    const draft = ui.taxDraft;
    const totalSmall = draft.reduce(function (n, b) { return n + (b.children || []).length; }, 0);
    const logCount = (ui.taxLog || []).length;
    const undoCount = (ui.taxUndo || []).length;
    const dirtyText = '有未保存的词库修改' + (logCount ? '（' + logCount + ' 项）' : '') + '，点底部「保存并应用」后生效。';
    const allCollapsed = taxAllCollapsed();
    return '<div class="page tax-page">' +
      '<div class="page-title-row"><button class="page-back icon-btn" type="button" data-action="page-back" aria-label="返回我的">' + icon('chevron-left') + '</button><div><h1 class="page-title">分类与命名</h1><p class="page-sub">' + draft.length + ' 个大类 · ' + totalSmall + ' 个小类</p></div></div>' +
      '<div class="pl-top-actions tax-top-actions"><button class="btn btn-primary" type="button" data-action="tax-add-big">' + icon('plus') + '新增大类</button><button class="btn btn-secondary" type="button" data-action="tax-toggle-all">' + (allCollapsed ? '全部展开' : '全部收起') + '</button></div>' +
      (ui.taxDirty ? '<div class="tax-unsaved"><span class="tax-unsaved-main">' + icon('info') + dirtyText + '</span>' + (undoCount ? '<button class="tax-undo-btn" type="button" data-action="tax-undo">' + icon('refresh') + '撤销</button>' : '') + '</div>' : '') +
      '<div class="tax-search-wrap"><div class="search-box tax-search-box">' + icon('search') +
        '<input id="tax-search-input" type="text" inputmode="search" enterkeyhint="search" placeholder="搜索大类或小类…" value="' + attr(ui.taxQuery || '') + '" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="搜索大类或小类">' +
        '<button class="search-clear ' + (ui.taxQuery ? '' : 'hidden') + '" id="tax-search-clear" type="button" data-action="tax-clear-search" aria-label="清空搜索">' + icon('x') + '</button>' +
      '</div></div>' +
      '<div id="tax-cards">' + taxCardsHtml() + '</div>' +
      '<div class="tax-footer">' +
        '<div class="tax-footer-top"><span class="tax-footer-status">' + (ui.taxDirty ? '已修改，尚未保存' : '词库与已保存一致') + '</span><button class="tax-link danger" type="button" data-action="tax-reset-default">' + icon('refresh') + '恢复默认词库</button></div>' +
        '<div class="tax-footer-actions"><button class="btn btn-secondary" type="button" data-action="tax-discard" ' + (ui.taxDirty ? '' : 'disabled') + '>放弃修改</button><button class="btn btn-primary" type="button" data-action="tax-save" ' + (ui.taxDirty ? '' : 'disabled') + '>保存并应用</button></div>' +
      '</div>' +
    '</div>';
  }
  function taxPushUndo(label) {
    taxEnsureDraft();
    if (!Array.isArray(ui.taxUndo)) ui.taxUndo = [];
    ui.taxUndo.push({
      draft: clone(ui.taxDraft),
      renames: clone(ui.taxRenames || []),
      log: (ui.taxLog || []).slice(),
      label: label || ''
    });
    if (ui.taxUndo.length > 20) ui.taxUndo.shift();
  }
  function taxLogChange(label) {
    if (!Array.isArray(ui.taxLog)) ui.taxLog = [];
    ui.taxLog.push(label);
    ui.taxDirty = true;
  }
  function taxUndoLast() {
    taxEnsureDraft();
    if (!Array.isArray(ui.taxUndo) || !ui.taxUndo.length) { showToast('没有可撤销的修改'); return; }
    const snap = ui.taxUndo.pop();
    ui.taxDraft = clone(snap.draft);
    ui.taxRenames = clone(snap.renames || []);
    ui.taxLog = (snap.log || []).slice();
    ui.taxDirty = JSON.stringify(ui.taxDraft) !== JSON.stringify(state.taxonomy || TAXONOMY_DEFAULT);
    render();
    showToast(snap.label ? ('已撤销：' + snap.label) : '已撤销上一步');
    haptic();
  }
  function taxSheetHtml(title, sub, items) {
    const rows = items.map(function (it) {
      const icClass = 'more-ic' + (it.danger ? ' red' : '') + (it.dir === -1 ? ' tax-move-up' : '');
      return '<button class="more-item' + (it.danger ? ' danger' : '') + '" type="button" data-action="' + attr(it.action) + '"' +
        (it.big != null ? ' data-big="' + attr(it.big) + '"' : '') +
        (it.small != null ? ' data-small="' + attr(it.small) + '"' : '') +
        (it.dir != null ? ' data-dir="' + attr(it.dir) + '"' : '') +
        (it.disabled ? ' disabled' : '') + '>' +
        '<span class="' + icClass + '">' + icon(it.icon || 'edit') + '</span>' +
        '<span class="more-main"><span class="more-title">' + esc(it.label) + '</span>' + (it.sub ? '<span class="more-sub">' + esc(it.sub) + '</span>' : '') + '</span>' + icon('chevron-right') + '</button>';
    }).join('');
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + esc(title) + '</div>' + (sub ? '<div class="sheet-sub">' + esc(sub) + '</div>' : '') + '</div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="more-list">' + rows + '</div></div></div>';
  }
  function taxOpenBigMenu(big) {
    taxEnsureDraft();
    const draft = ui.taxDraft;
    const b = draft.find(function (x) { return x.name === big; });
    if (!b) return;
    const fixed = big === UNCLS_BIG;
    const idx = draft.findIndex(function (x) { return x.name === big; });
    const prevOk = idx > 0 && draft[idx - 1].name !== UNCLS_BIG;
    const nextOk = idx >= 0 && idx < draft.length - 1 && draft[idx + 1].name !== UNCLS_BIG;
    const items = [{ label: '新增小类', sub: '在「' + big + '」下添加小类', action: 'tax-menu-add-small', big: big, icon: 'plus' }];
    if (!fixed) {
      items.unshift({ label: '重命名大类', sub: '当前：' + big, action: 'tax-menu-rename-big', big: big, icon: 'pencil' });
      items.push({ label: '上移', sub: prevOk ? '' : '已在可移动范围顶部', action: 'tax-menu-move-big', big: big, dir: -1, icon: 'chevron-down', disabled: !prevOk });
      items.push({ label: '下移', sub: nextOk ? '' : '已在可移动范围底部', action: 'tax-menu-move-big', big: big, dir: 1, icon: 'chevron-down', disabled: !nextOk });
      items.push({ label: '删除大类', sub: '同时移除 ' + (b.children || []).length + ' 个小类，可撤销', action: 'tax-menu-delete-big', big: big, icon: 'trash', danger: true });
    }
    ui.sheet = 'tax-menu';
    qs('#sheet-root').innerHTML = taxSheetHtml(fixed ? '兜底大类操作' : '大类操作', big, items);
    syncBodyLock();
    haptic();
  }
  function taxOpenSmallMenu(big, small) {
    taxEnsureDraft();
    if (small === UNCLS_SMALL) return;
    const b = ui.taxDraft.find(function (x) { return x.name === big; });
    if (!b) return;
    const kids = b.children || [];
    const idx = kids.indexOf(small);
    const prevOk = idx > 0 && kids[idx - 1] !== UNCLS_SMALL;
    const nextOk = idx >= 0 && idx < kids.length - 1 && kids[idx + 1] !== UNCLS_SMALL;
    const items = [
      { label: '重命名小类', sub: '当前：' + small, action: 'tax-menu-rename-small', big: big, small: small, icon: 'pencil' },
      { label: '上移', sub: prevOk ? '' : '已在可移动范围顶部', action: 'tax-menu-move-small', big: big, small: small, dir: -1, icon: 'chevron-down', disabled: !prevOk },
      { label: '下移', sub: nextOk ? '' : '已在可移动范围底部', action: 'tax-menu-move-small', big: big, small: small, dir: 1, icon: 'chevron-down', disabled: !nextOk },
      { label: '删除小类', sub: '保存后歌曲会重新映射，可撤销', action: 'tax-menu-delete-small', big: big, small: small, icon: 'trash', danger: true }
    ];
    ui.sheet = 'tax-menu';
    qs('#sheet-root').innerHTML = taxSheetHtml('小类操作', big + ' / ' + small, items);
    syncBodyLock();
    haptic();
  }
  function taxMoveBig(big, dir) {
    taxEnsureDraft();
    if (big === UNCLS_BIG) { showToast('兜底大类固定在末尾，不能移动'); return; }
    const draft = ui.taxDraft;
    const idx = draft.findIndex(function (b) { return b.name === big; });
    const target = idx + Number(dir || 0);
    if (idx < 0 || target < 0 || target >= draft.length || draft[target].name === UNCLS_BIG) return;
    taxPushUndo((dir < 0 ? '上移' : '下移') + '大类');
    const tmp = draft[idx]; draft[idx] = draft[target]; draft[target] = tmp;
    taxLogChange((dir < 0 ? '上移' : '下移') + '大类「' + big + '」');
    taxRefreshCards();
    showToast('已' + (dir < 0 ? '上移' : '下移') + '大类「' + big + '」');
    haptic();
  }
  function taxMoveSmall(big, small, dir) {
    taxEnsureDraft();
    if (small === UNCLS_SMALL) { showToast('兜底小类「待定」固定在末尾，不能移动'); return; }
    const b = ui.taxDraft.find(function (x) { return x.name === big; });
    if (!b) return;
    const kids = b.children || [];
    const idx = kids.indexOf(small);
    const target = idx + Number(dir || 0);
    if (idx < 0 || target < 0 || target >= kids.length || kids[target] === UNCLS_SMALL) return;
    taxPushUndo((dir < 0 ? '上移' : '下移') + '小类');
    const tmp = kids[idx]; kids[idx] = kids[target]; kids[target] = tmp;
    taxLogChange((dir < 0 ? '上移' : '下移') + '小类「' + big + ' / ' + small + '」');
    taxRefreshCards();
    showToast('已' + (dir < 0 ? '上移' : '下移') + '小类「' + small + '」');
    haptic();
  }
  function taxAddBig() {
    taxEnsureDraft();
    openPrompt({ title: '新增大类', placeholder: '大类名称，例如：嘻哈文化', maxLength: 30, confirmText: '添加' }, function (name) {
      if (ui.taxDraft.some(function (b) { return b.name === name; })) { showToast('已存在同名大类'); return; }
      const otherIdx = ui.taxDraft.findIndex(function (b) { return b.name === UNCLS_BIG; });
      taxPushUndo('新增大类');
      const item = { name: name, children: [] };
      if (otherIdx >= 0) ui.taxDraft.splice(otherIdx, 0, item); else ui.taxDraft.push(item);
      taxLogChange('新增大类「' + name + '」');
      render();
      showToast('已添加大类「' + name + '」，记得保存');
      haptic();
    });
  }
  function taxAddSmall(big) {
    taxEnsureDraft();
    const b = ui.taxDraft.find(function (x) { return x.name === big; });
    if (!b) { showToast('找不到所属大类'); return; }
    openPrompt({ title: '新增小类', sub: '所属大类：' + big, placeholder: '小类名称', maxLength: 30, confirmText: '添加' }, function (name) {
      if (ui.taxDraft.some(function (x) { return (x.children || []).indexOf(name) >= 0; })) { showToast('已存在同名小类'); return; }
      taxPushUndo('新增小类');
      const kids = b.children || (b.children = []);
      const idx = kids.indexOf(UNCLS_SMALL);
      if (idx >= 0) kids.splice(idx, 0, name); else kids.push(name);
      taxLogChange('新增小类「' + big + ' / ' + name + '」');
      render();
      showToast('已添加小类「' + name + '」');
      haptic();
    });
  }
  function taxRenameBig(oldName) {
    taxEnsureDraft();
    if (oldName === UNCLS_BIG) { showToast('「其他 / 未分类」是兜底分组，不能改名'); return; }
    openPrompt({ title: '重命名大类', value: oldName, maxLength: 30, confirmText: '重命名' }, function (name) {
      if (name === oldName) return;
      if (ui.taxDraft.some(function (b) { return b.name === name; })) { showToast('已存在同名大类'); return; }
      const b = ui.taxDraft.find(function (x) { return x.name === oldName; });
      if (!b) return;
      taxPushUndo('重命名大类');
      b.name = name;
      // 同步更新后续小类重命名的 big 记录
      (ui.taxRenames || []).forEach(function (op) { if (op.type === 'small' && op.big === oldName) op.big = name; });
      ui.taxRenames.push({ type: 'big', old: oldName, new: name });
      taxLogChange('重命名大类「' + oldName + '」→「' + name + '」');
      render();
      showToast('已重命名为「' + name + '」');
      haptic();
    });
  }
  function taxRenameSmall(big, oldName) {
    taxEnsureDraft();
    if (oldName === UNCLS_SMALL) { showToast('「待定」是兜底小类，不能改名'); return; }
    openPrompt({ title: '重命名小类', sub: '所属大类：' + big, value: oldName, maxLength: 30, confirmText: '重命名' }, function (name) {
      if (name === oldName) return;
      if (ui.taxDraft.some(function (b) { return (b.children || []).indexOf(name) >= 0; })) { showToast('已存在同名小类'); return; }
      const b = ui.taxDraft.find(function (x) { return x.name === big; });
      const idx = b && b.children ? b.children.indexOf(oldName) : -1;
      if (idx < 0) return;
      taxPushUndo('重命名小类');
      b.children[idx] = name;
      ui.taxRenames.push({ type: 'small', big: big, old: oldName, new: name });
      taxLogChange('重命名小类「' + big + ' / ' + oldName + '」→「' + name + '」');
      render();
      showToast('已重命名为「' + name + '」');
      haptic();
    });
  }
  function taxDeleteBig(big) {
    taxEnsureDraft();
    if (big === UNCLS_BIG) { showToast('「其他 / 未分类」是兜底分组，不能删除'); return; }
    const b = ui.taxDraft.find(function (x) { return x.name === big; });
    if (!b) return;
    openConfirm({ title: '删除大类？', message: '删除大类「' + big + '」会同时移除它下面的 ' + (b.children || []).length + ' 个小类。保存后，归入这些分类的歌曲会重新映射到其他分类或「待定」。删除后可用「撤销」找回。', confirmText: '删除', cancelText: '取消', danger: true }, function () {
      taxPushUndo('删除大类');
      ui.taxDraft = ui.taxDraft.filter(function (x) { return x.name !== big; });
      taxLogChange('删除大类「' + big + '」');
      render();
      showToast('已删除大类「' + big + '」，点「保存并应用」生效');
      haptic();
    });
  }
  function taxDeleteSmall(big, small) {
    taxEnsureDraft();
    if (small === UNCLS_SMALL) { showToast('「待定」是兜底小类，不能删除'); return; }
    const b = ui.taxDraft.find(function (x) { return x.name === big; });
    if (!b) return;
    openConfirm({ title: '删除小类？', message: '删除小类「' + small + '」（属于「' + big + '」）？保存后，原来归入它的歌曲会重新映射到其他分类或「待定」。删除后可用「撤销」找回。', confirmText: '删除', cancelText: '取消', danger: true }, function () {
      taxPushUndo('删除小类');
      b.children = (b.children || []).filter(function (x) { return x !== small; });
      if (!b.children.length && b.name === UNCLS_BIG) b.children.push(UNCLS_SMALL);
      taxLogChange('删除小类「' + big + ' / ' + small + '」');
      render();
      showToast('已删除小类「' + small + '」，点「保存并应用」生效');
      haptic();
    });
  }
  function taxResetDefault() {
    taxEnsureDraft();
    openConfirm({ title: '恢复默认词库？', message: '会覆盖你自定义的大类和小类名称，恢复为默认词库（' + TAXONOMY_DEFAULT.length + ' 个大类）。点「保存并应用」后才会生效；保存前可用「撤销」或「放弃修改」找回。', confirmText: '恢复默认', cancelText: '取消', danger: true }, function () {
      taxPushUndo('恢复默认词库');
      ui.taxDraft = clone(TAXONOMY_DEFAULT);
      ui.taxRenames = [];
      ui.taxCollapsed = {};
      taxLogChange('恢复默认词库');
      render();
      showToast('已恢复默认词库，记得保存');
    });
  }
  function taxDiscard() {
    if (!ui.taxDirty) return;
    openConfirm({ title: '放弃修改？', message: '会丢弃尚未保存的分类词库修改，恢复为当前已保存的词库。', confirmText: '放弃修改', cancelText: '继续编辑', danger: true }, function () {
      ui.taxDraft = clone(state.taxonomy || TAXONOMY_DEFAULT);
      ui.taxRenames = [];
      ui.taxUndo = [];
      ui.taxLog = [];
      ui.taxQuery = '';
      ui.taxCollapsed = {};
      ui.taxDirty = false;
      render();
      showToast('已放弃未保存修改');
    });
  }
  function taxPreviewImpact() {
    const draft = normalizeTaxDraft(ui.taxDraft);
    const renames = (ui.taxRenames || []).slice();
    let remapped = 0, toPending = 0;
    (state.likes || []).forEach(function (r) {
      const before = JSON.stringify(r.labels || []);
      const labels = (r.labels || []).map(function (l) { return { big: l.big, small: l.small }; });
      renames.forEach(function (op) {
        labels.forEach(function (l) {
          if (op.type === 'big' && l.big === op.old && l.big !== UNCLS_BIG) l.big = op.new;
          else if (op.type === 'small' && l.small === op.old && l.small !== UNCLS_SMALL && l.big === op.big) l.small = op.new;
        });
      });
      const fixed = [];
      const seen = {};
      labels.forEach(function (l) {
        let pair = null;
        if (taxonomyDraftValid(draft, l.big, l.small)) pair = { big: l.big, small: l.small };
        else {
          const owner = draft.find(function (b) { return (b.children || []).indexOf(l.small) >= 0; });
          if (owner) pair = { big: owner.name, small: l.small };
        }
        if (!pair) return;
        const k = pair.big + '\u0001' + pair.small;
        if (seen[k]) return;
        seen[k] = true;
        if (fixed.length < 3) fixed.push(pair);
      });
      if (!fixed.length) fixed.push({ big: UNCLS_BIG, small: UNCLS_SMALL });
      if (JSON.stringify(fixed) !== before) {
        remapped++;
        if (fixed.length === 1 && fixed[0].big === UNCLS_BIG && fixed[0].small === UNCLS_SMALL) toPending++;
      }
    });
    return { remapped: remapped, toPending: toPending };
  }
  function taxSaveDraft() {
    taxEnsureDraft();
    if (!ui.taxDirty) { showToast('没有需要保存的修改'); return; }
    const impact = taxPreviewImpact();
    const log = (ui.taxLog || []).slice();
    let msg = '';
    if (log.length) {
      msg += '本次词库修改：\n' + log.slice(0, 8).map(function (x) { return '· ' + x; }).join('\n');
      if (log.length > 8) msg += '\n…另有 ' + (log.length - 8) + ' 项';
      msg += '\n\n';
    }
    msg += '保存后会重新映射当前平台 ' + (state.likes || []).length + ' 首歌曲，预计 ' + impact.remapped + ' 首分类会变化。';
    if (impact.toPending) msg += '其中 ' + impact.toPending + ' 首会落入「待定」，需要之后重新分类。';
    msg += '\n确认保存并应用？';
    openConfirm({ title: '保存前确认', sub: '分类词库', message: msg, confirmText: '保存并应用', cancelText: '继续编辑' }, function () {
      taxApplySave();
    });
  }
  function taxApplySave() {
    taxEnsureDraft();
    const draft = normalizeTaxDraft(ui.taxDraft);
    const renames = (ui.taxRenames || []).slice();
    pushSnapshot('修改分类词库前');
    let remapped = 0;
    (state.likes || []).forEach(function (r) {
      const before = JSON.stringify(r.labels || []);
      const labels = (r.labels || []).map(function (l) { return { big: l.big, small: l.small }; });
      renames.forEach(function (op) {
        labels.forEach(function (l) {
          if (op.type === 'big' && l.big === op.old && l.big !== UNCLS_BIG) {
            l.big = op.new;
          } else if (op.type === 'small' && l.small === op.old && l.small !== UNCLS_SMALL && l.big === op.big) {
            l.small = op.new;
          }
        });
      });
      const fixed = [];
      const seen = {};
      labels.forEach(function (l) {
        let pair = null;
        if (taxonomyDraftValid(draft, l.big, l.small)) pair = { big: l.big, small: l.small };
        else {
          const owner = draft.find(function (b) { return (b.children || []).indexOf(l.small) >= 0; });
          if (owner) pair = { big: owner.name, small: l.small };
        }
        if (!pair) return;
        const k = pair.big + '\u0001' + pair.small;
        if (seen[k]) return;
        seen[k] = true;
        if (fixed.length < 3) fixed.push(pair);
      });
      if (!fixed.length) fixed.push({ big: UNCLS_BIG, small: UNCLS_SMALL });
      if (JSON.stringify(fixed) !== before) {
        r.labels = fixed;
        if (fixed.length === 1 && fixed[0].big === UNCLS_BIG) {
          // 原分类被删除：交回规则重新分类
          r.manual = false;
          r.source = 'rule';
          r.pending = true;
        }
        remapped++;
      }
    });
    // 映射按小类名保存；跟随小类重命名并清理已不存在的分类
    const allSmalls = {};
    draft.forEach(function (b) { (b.children || []).forEach(function (s) { allSmalls[s] = true; }); });
    const newMapping = {};
    Object.keys(state.mapping || {}).forEach(function (k) {
      let nk = k;
      renames.forEach(function (op) {
        if (op.type === 'small' && nk === op.old) nk = op.new;
      });
      if (state.mapping[k] === SKIP || allSmalls[nk]) newMapping[nk] = state.mapping[k];
    });
    state.mapping = newMapping;
    state.taxonomy = draft;
    runAutoClassify(state.likes);
    ui.taxDraft = clone(draft);
    ui.taxRenames = [];
    ui.taxUndo = [];
    ui.taxLog = [];
    ui.taxCollapsed = {};
    ui.taxDirty = false;
    saveState();
    render();
    showToast('已保存分类词库' + (remapped ? '，重新映射了 ' + remapped + ' 首歌曲' : ''));
    haptic();
  }

  // ── 渲染：设置 ─────────────────────────────────────────
  function platformMetaFor(p) {
    return p === 'qq' ? normalizeQqMeta(state.qq) : normalizeNeteaseMeta(state.netease);
  }
  function platformSwitchHtml() {
    const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
    const card = function (id, title, sub, iconName) {
      const meta = platformMetaFor(id);
      const on = active === id;
      const status = on ? '当前使用中' : (meta.loggedIn ? '已登录 · ' + meta.nickname : '未登录 · 点击切换');
      return '<button class="platform-card ' + (on ? 'active' : '') + '" type="button" data-action="switch-platform" data-platform="' + id + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="platform-mark">' + icon(iconName) + '</span>' +
        '<span class="platform-main"><span class="platform-name">' + title + '</span><span class="platform-sub">' + esc(status) + '</span></span>' +
      '</button>';
    };
    return '<div class="platform-switch" role="tablist" aria-label="音乐平台">' +
      card('netease', '网易云音乐', '网页扫码登录', 'heart') +
      card('qq', 'QQ 音乐', '手机 QQ 免扫码确认', 'note') +
    '</div>' +
    '<div class="account-note" style="padding:0 2px 4px">各平台数据独立保存。</div>';
  }
  function neteaseAccountHtml() {
    const isQq = state.activePlatform === 'qq';
    const pname = pn();
    const n = currentAccount();
    if (n.loggedIn) {
      const nick = n.nickname || (isQq ? 'QQ 音乐账号' : '网易云用户');
      const initial = nick.trim().slice(0, 1) || (isQq ? 'Q' : '网');
      const uidText = n.userId ? (isQq ? '账号 ' + n.userId : 'UID ' + n.userId) : '资料待刷新';
      const syncText = n.lastSyncAt ? '上次同步 ' + dateText(n.lastSyncAt) : '尚未同步数据';
      const syncSub = '刷新喜欢和歌单';
      const logoutSub = '保留本机数据';
      const featureNote = isQq
        ? '暂不支持重命名和清空歌单。'
        : '取消喜欢触发风控时，请稍后再试。';
      return '<div class="account-card">' +
          '<div class="account-avatar">' + esc(initial) + '</div>' +
          '<div class="account-main"><div class="account-name">' + esc(nick) + '</div><div class="account-sub">' + esc(uidText) + ' · ' + esc(syncText) + '</div></div>' +
          '<span class="account-badge">已登录</span>' +
        '</div>' +
        '<button class="setting-row" type="button" data-action="netease-sync"><span class="setting-icon">' + icon('refresh') + '</span><span class="setting-main"><span class="setting-title">从' + esc(pname) + '同步</span><span class="setting-sub">' + syncSub + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="netease-logout"><span class="setting-icon red">' + icon('x') + '</span><span class="setting-main"><span class="setting-title">退出' + esc(pname) + '登录</span><span class="setting-sub">' + logoutSub + '</span></span>' + icon('chevron-right') + '</button>' +
        '<div class="account-note">' + featureNote + '</div>';
    }
    const loginIcon = isQq ? 'note' : 'heart';
    const loginTitle = isQq ? '登录 QQ 音乐' : '登录网易云音乐';
    const loginSub = isQq ? '用手机 QQ 确认，无需扫码' : '手机号或扫码登录';
    return '<button class="setting-row" type="button" data-action="netease-login"><span class="setting-icon">' + icon(loginIcon) + '</span><span class="setting-main"><span class="setting-title">' + loginTitle + '</span><span class="setting-sub">' + loginSub + '</span></span>' + icon('chevron-right') + '</button>';
  }
  function renderSettingsHtml() {
    const dynSupported = isDynamicSupported();
    const prefs = [['system', '跟随系统'], ['light', '浅色'], ['dark', '深色']];
    const badge = (isLoggedIn() ? (state.activePlatform === 'qq' ? 'QQ 音乐已登录' : '网易云已登录') : '本地数据');
    const taxBigCount = (state.taxonomy || TAXONOMY_DEFAULT).length || 0;
    return '<div class="page">' +
      '<h1 class="page-title">我的</h1>' +
      '<p class="page-sub">账号、分类、外观与数据</p>' +

      '<div class="section-label">音乐平台账号</div>' +
      platformSwitchHtml() +
      '<div class="settings-card">' + neteaseAccountHtml() + '</div>' +

      '<div class="section-label">曲库与分类</div>' +
      '<div class="settings-card">' +
        '<button class="setting-row" type="button" data-action="open-taxonomy"><span class="setting-icon purple">' + icon('tag') + '</span><span class="setting-main"><span class="setting-title">分类词库</span><span class="setting-sub">' + taxBigCount + ' 个大类 · 调整分类与命名规则</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="open-help"><span class="setting-icon">' + icon('info') + '</span><span class="setting-main"><span class="setting-title">使用说明</span><span class="setting-sub">登录、同步、播放与常见问题</span></span>' + icon('chevron-right') + '</button>' +
      '</div>' +

      '<div class="section-label">外观</div>' +
      '<div class="settings-card">' +
        '<div class="setting-block">' +
          '<div class="setting-block-head"><div><div class="setting-title">主题模式</div></div></div>' +
          '<div class="segmented compact" role="tablist">' + prefs.map(function (p) {
            return '<button type="button" role="tab" aria-selected="' + (state.themePref === p[0] ? 'true' : 'false') + '" class="' + (state.themePref === p[0] ? 'active' : '') + '" data-action="set-theme" data-pref="' + p[0] + '">' + p[1] + '</button>';
          }).join('') + '</div>' +
        '</div>' +
        '<div class="switch-row"><div class="setting-main"><div class="setting-title">跟随壁纸取色</div>' + (dynSupported ? '' : '<div class="setting-sub">需 Android 12</div>') + '</div><button type="button" class="switch" role="switch" aria-checked="' + (state.dynamicColor && dynSupported ? 'true' : 'false') + '" aria-disabled="' + (dynSupported ? 'false' : 'true') + '" aria-label="跟随壁纸取色" data-action="toggle-dynamic"></button></div>' +
      '</div>' +

      '<div class="section-label">播放</div>' +
      '<div class="settings-card">' +
        '<div class="switch-row"><div class="setting-main"><div class="setting-title">与其他应用同时播放</div><div class="setting-sub">开启后可与其他软件同时出声；关闭时被其他音频打断会自动暂停，焦点恢复后续播</div></div><button type="button" class="switch" role="switch" aria-checked="' + (state.mixWithOthers ? 'true' : 'false') + '" aria-label="与其他应用同时播放" data-action="toggle-mix"></button></div>' +
      '</div>' +

      '<div class="section-label">数据</div>' +
      '<div class="settings-card">' +
        '<button class="setting-row" type="button" data-action="open-transfer"><span class="setting-icon purple">' + icon('shuffle') + '</span><span class="setting-main"><span class="setting-title">跨平台歌单搬家</span><span class="setting-sub">QQ 音乐 ↔ 网易云音乐</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="import-data"><span class="setting-icon">' + icon('upload') + '</span><span class="setting-main"><span class="setting-title">导入备份或桌面端数据</span><span class="setting-sub">完整备份或分类 CSV</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="export-data"><span class="setting-icon green">' + icon('download') + '</span><span class="setting-main"><span class="setting-title">导出完整备份</span><span class="setting-sub">.msync.json（多账号与设置）</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="export-desktop-csv"><span class="setting-icon green">' + icon('download') + '</span><span class="setting-main"><span class="setting-title">导出桌面端 CSV</span><span class="setting-sub">桌面端可直接导入</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="open-snapshots"><span class="setting-icon">' + icon('clock') + '</span><span class="setting-main"><span class="setting-title">本地快照</span><span class="setting-sub">共 ' + ((state.snapshots || []).length) + ' / ' + SNAPSHOT_LIMIT + ' 个</span></span>' + icon('chevron-right') + '</button>' +
        '<div class="setting-row"><span class="setting-icon' + (storageLastError ? ' red' : '') + '">' + icon('folder') + '</span><span class="setting-main"><span class="setting-title">本地存储</span><span class="setting-sub">' + esc(storageUsageText()) + '</span></span></div>' +
        (state.activePlatform === 'qq'
          ? '<button class="setting-row" type="button" data-action="reset-demo"><span class="setting-icon red">' + icon('refresh') + '</span><span class="setting-main"><span class="setting-title">清空当前账号数据</span><span class="setting-sub">保留登录状态</span></span>' + icon('chevron-right') + '</button>'
          : '<button class="setting-row" type="button" data-action="reset-demo"><span class="setting-icon red">' + icon('refresh') + '</span><span class="setting-main"><span class="setting-title">恢复示例数据</span><span class="setting-sub">重置为 ' + demoLikes().length + ' 首演示歌曲</span></span>' + icon('chevron-right') + '</button>') +
      '</div>' +

      '<div class="section-label">关于</div>' +
      '<div class="settings-card about-card">' +
        '<div class="about-head"><img class="about-icon" src="icon.png" alt=""><div><div class="about-name">MusicSorter</div><div class="about-ver">安卓版 v' + APP_VERSION + ' · 双平台</div></div><span class="about-badge">' + badge + '</span></div>' +
        '<div class="about-desc">网易云与 QQ 音乐双平台整理工具，数据保存在本机。</div>' +
        '<div class="about-stats"><div class="about-stat"><b>' + state.likes.length + '</b><span>喜欢歌曲</span></div><div class="about-stat"><b>' + state.playlists.length + '</b><span>已有歌单</span></div><div class="about-stat"><b>' + state.likes.filter(isUnclassified).length + '</b><span>未分类</span></div></div>' +
      '</div>' +
      '<div class="settings-footer">桌面端 v' + DESKTOP_VERSION + ' · Android ' + APP_VERSION + '</div>' +
    '</div>';
  }

  // ── 渲染：导航 / 选择条 ────────────────────────────────
  function navGroupForTab(tab) {
    if (tab === 'likes' || tab === 'playlists' || tab === 'join') return 'library';
    if (tab === 'settings' || tab === 'taxonomy') return 'profile';
    return 'wizard';
  }
  function renderNav() {
    const items = [['wizard', 'sparkles', '整理'], ['library', 'playlist', '曲库'], ['profile', 'settings', '我的']];
    const group = navGroupForTab(ui.tab);
    const nav = qs('#nav');
    if (!nav) return;
    if (nav.dataset.tab === group) return;
    nav.dataset.tab = group;
    nav.innerHTML = items.map(function (it) {
      const active = group === it[0];
      return '<button class="nav-item ' + (active ? 'active' : '') + '" type="button" data-action="tab" data-tab="' + it[0] + '" aria-current="' + (active ? 'page' : 'false') + '"><span class="nav-pill">' + icon(it[1]) + '</span><span>' + it[2] + '</span></button>';
    }).join('');
  }
  let lastRenderedTab = null;
  function render(opts) {
    const enter = !!(opts && opts.enter);
    const prevTab = lastRenderedTab;
    const prevScroll = window.scrollY || window.pageYOffset || 0;
    applyTheme();
    updateVipRule();
    document.body.classList.toggle('is-tax-page', ui.tab === 'taxonomy');
    const main = qs('#main');
    if (ui.tab === 'wizard') main.innerHTML = renderWizardHtml();
    else if (ui.tab === 'likes') main.innerHTML = renderLikesHtml();
    else if (ui.tab === 'join') main.innerHTML = renderJoinHtml();
    else if (ui.tab === 'playlists') main.innerHTML = renderPlaylistsHtml();
    else if (ui.tab === 'taxonomy') main.innerHTML = renderTaxonomyHtml();
    else main.innerHTML = renderSettingsHtml();
    // 仅在真正切换页面时播放入场动画；普通按钮触发的状态重绘不重播，避免整页闪一下
    const pageEl = main.firstElementChild;
    if (pageEl && pageEl.classList && pageEl.classList.contains('page')) {
      pageEl.classList.toggle('page-enter', enter);
    }
    lastRenderedTab = ui.tab;
    // 同页局部刷新保持滚动位置；切页由调用方显式滚动到顶部
    if (!enter && prevTab === ui.tab && prevScroll > 0) window.scrollTo(0, prevScroll);
    if (ui.tab === 'likes') refreshLikesVirtual();
    if (ui.tab === 'playlists' && ui.playlistSel) refreshPlaylistDetailVirtual();
    renderNav();
    renderSelectionBar();
    renderJoinCta();
    renderPlayer();
    updateTrackPlayButtons();
    if (player.fullOpen) syncFullPlayerState();
    schedulePageScrollbar();
    if (ui.tab === 'wizard') {
      updateWizardScrollbar();
      requestAnimationFrame(updateWizardScrollbar);
    }
  }

  // ── 喜欢页交互 ─────────────────────────────────────────
  function updateLikesMetaCounts() {
    const metaText = document.querySelector('.list-meta-text');
    const btn = document.querySelector('[data-action="select-all-visible"]');
    if (!metaText) return;
    const rows = filteredLikes();
    const allSel = rows.length > 0 && rows.every(function (r) { return ui.selected.has(r.key); });
    if (btn) btn.textContent = allSel ? '取消全选' : '全选当前';
    const selNote = ui.selected.size ? ' · 已选 ' + ui.selected.size + ' 首' : '';
    if (ui.query.trim()) metaText.textContent = '找到 ' + rows.length + ' 首歌曲' + selNote;
    else if (ui.filter === 'unclassified') metaText.textContent = '未分类 ' + rows.length + ' 首 · 点右侧三个点多选后可改分类';
    else if (ui.filter === 'pending') metaText.textContent = '待复核 ' + rows.length + ' 首' + selNote;
    else {
      const invalidShown = rows.filter(playlistAddBlockedSong).length;
      metaText.textContent = '全部 ' + rows.length + ' 首' + (invalidShown ? '（含失效 ' + invalidShown + ' 首）' : '') + selNote;
    }
  }
  function syncLikesSelectionDom() {
    document.querySelectorAll('#likes-results .song-row').forEach(function (rowEl) {
      const key = rowEl.dataset.rowKey || '';
      const checked = ui.selected.has(key);
      rowEl.classList.toggle('selected', checked);
      const btn = rowEl.querySelector('.row-more');
      if (btn) {
        btn.classList.toggle('active', checked);
        btn.setAttribute('aria-pressed', checked ? 'true' : 'false');
        btn.setAttribute('aria-label', (checked ? '取消选择' : '更多与多选') + '：' + ((rowEl.querySelector('.song-title') || {}).textContent || '歌曲'));
      }
    });
    updateLikesMetaCounts();
    renderSelectionBar();
  }
  function refreshLikesResultsLocal() {
    if (ui.tab !== 'likes') return;
    const box = qs('#likes-results');
    if (box) {
      box.innerHTML = likesResultsHtml();
      refreshLikesVirtual();
    }
    document.querySelectorAll('.library-page .segmented [data-action="filter"]').forEach(function (btn) {
      const on = btn.dataset.filter === ui.filter;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const input = qs('#search-input');
    if (input && input.value !== (ui.query || '')) input.value = ui.query || '';
    const clearBtn = qs('#search-clear');
    if (clearBtn) clearBtn.classList.toggle('hidden', !ui.query);
    updateLikesMetaCounts();
    renderSelectionBar();
    schedulePageScrollbar();
  }
  function toggleSelect(key) {
    if (ui.selected.has(key)) ui.selected.delete(key); else ui.selected.add(key);
    syncLikesSelectionDom();
    haptic();
  }
  function toggleSelectAllVisible() {
    const rows = filteredLikes();
    if (!rows.length) return;
    const allSel = rows.every(function (r) { return ui.selected.has(r.key); });
    rows.forEach(function (r) { if (allSel) ui.selected.delete(r.key); else ui.selected.add(r.key); });
    syncLikesSelectionDom();
    haptic();
  }
  function clearSelection() {
    ui.selected.clear();
    syncLikesSelectionDom();
    haptic();
  }
  function startJoinFromSelection() {
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key); });
    if (!rows.length) return;
    if (rows.some(isUnclassified)) {
      showToast('选中的歌曲里还有未分类，请先补分类');
      return;
    }
    ui.joinKeys = rows.map(function (r) { return r.key; });
    ui.selected.clear();
    ui.tab = 'join';
    render();
    window.scrollTo(0, 0);
    haptic();
  }

  // ── 改分类弹层 ─────────────────────────────────────────
  function editSheetBodyHtml() {
    const bigs = realTaxonomy();
    const firstRow = state.likes.find(function (r) { return ui.editKeys && r.key === ui.editKeys[0]; });
    const sourceHint = firstRow ? (firstRow.manual === true ? '当前为手动分类；' : '当前为规则自动分类；') : '';
    const current = bigs.find(function (b) { return b.name === ui.editBig; }) || bigs[0];
    const children = current ? current.children : [];
    const tagsHtml = ui.editTags.length ? ui.editTags.map(function (s, i) {
      return '<span class="selected-tag">' + (i === 0 ? '<span class="tag-role">主</span>' : '') + esc(s) + '<button class="tag-x" type="button" data-action="remove-edit-tag" data-tag="' + attr(s) + '" aria-label="移除 ' + attr(s) + '">' + icon('x') + '</button></span>';
    }).join('') : '<span class="selected-empty">还没有选标签，先选一个大类，再点小类</span>';
    return '<div class="selected-tags-box"><div class="selected-tags-label">已选标签（' + ui.editTags.length + ' / 3）· 第一个为主分类</div><div class="selected-tags">' + tagsHtml + '</div></div>' +
      '<div class="big-scroller">' + bigs.map(function (b) {
        return '<button class="big-chip ' + (b.name === (current && current.name) ? 'active' : '') + '" type="button" data-action="edit-big" data-big="' + attr(b.name) + '">' + esc(b.name) + '</button>';
      }).join('') + '</div>' +
      '<div class="small-chips">' + children.map(function (s) {
        const sel = ui.editTags.indexOf(s) >= 0;
        const full = !sel && ui.editTags.length >= 3;
        return '<button class="small-chip ' + (sel ? 'selected' : '') + '" type="button" ' + (full ? 'disabled' : '') + ' data-action="toggle-edit-tag" data-tag="' + attr(s) + '">' + (sel ? icon('check') : '') + esc(s) + '</button>';
      }).join('') + '</div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="save-edit" ' + (ui.editTags.length ? '' : 'disabled') + '>保存分类' + (ui.editKeys && ui.editKeys.length > 1 ? '（' + ui.editKeys.length + ' 首）' : '') + '</button><div class="sheet-hint" style="margin:9px 0 0">' + sourceHint + '保存后会自动移除「待复核」标记</div></div>';
  }
  function openEditSheet(keys) {
    if (!keys || !keys.length) return;
    ui.editKeys = keys.slice();
    const first = state.likes.find(function (r) { return r.key === keys[0]; });
    if (!first) return;
    const multi = keys.length > 1;
    if (multi || isUnclassified(first)) {
      ui.editTags = [];
      ui.editBig = realTaxonomy()[0].name;
    } else {
      ui.editTags = tagNames(first).filter(function (s) { return s !== UNCLS_SMALL; }).slice(0, 3);
      ui.editBig = findBigOfSmall(ui.editTags[0]) || realTaxonomy()[0].name;
    }
    ui.sheet = 'edit';
    const title = multi ? '批量改分类' : '改分类';
    const sub = multi ? '已选 ' + keys.length + ' 首歌曲 · 为新分类最多选 3 个标签' : first.title + ' · ' + first.artist;
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + title + '</div><div class="sheet-sub">' + esc(sub) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll" id="edit-sheet-body">' + editSheetBodyHtml() + '</div></div>';
    syncBodyLock();
  }
  function updateEditSheet() {
    const scroller = document.getElementById('edit-sheet-body');
    if (!scroller) return;
    const top = scroller.scrollTop;
    scroller.innerHTML = editSheetBodyHtml();
    scroller.scrollTop = top;
  }
  function toggleEditTag(tag) {
    const idx = ui.editTags.indexOf(tag);
    if (idx >= 0) ui.editTags.splice(idx, 1);
    else {
      if (ui.editTags.length >= 3) { showToast('最多选 3 个标签'); return; }
      ui.editTags.push(tag);
    }
    updateEditSheet();
    haptic();
  }
  function removeEditTag(tag) {
    const idx = ui.editTags.indexOf(tag);
    if (idx >= 0) ui.editTags.splice(idx, 1);
    updateEditSheet();
    haptic();
  }
  function saveEdit() {
    if (!ui.editTags.length || !ui.editKeys || !ui.editKeys.length) return;
    const labels = ui.editTags.map(function (s) { return { big: findBigOfSmall(s) || UNCLS_BIG, small: s }; });
    const keys = ui.editKeys.slice();
    const multi = keys.length > 1;
    let changed = 0;
    keys.forEach(function (k) {
      const row = state.likes.find(function (r) { return r.key === k; });
      if (!row) return;
      row.labels = clone(labels);
      row.pending = false;
      row.manual = true;
      row.source = 'manual';
      row.confidence = 1;
      changed++;
    });
    if (!changed) return;
    if (multi) {
      if (ui.filter !== 'all') ui.filter = 'all';
      // 批量补完分类保留勾选，便于直接加入已有歌单
      ui.selected = new Set(keys);
    } else {
      // 单曲改完立即清空选择并收起底部悬浮栏，避免下一首改分类时复用上一首
      ui.selected.clear();
    }
    saveState();
    closeSheet();
    render();
    showToast('已更新 ' + changed + ' 首分类');
    haptic();
  }

  // ── 选择已有歌单弹层 ───────────────────────────────────
  function openPicker(cat) {
    const groups = buildGroups();
    const g = groups.find(function (x) { return x.category === cat; });
    if (!g) return;
    ui.sheet = 'picker';
    ui.pickerCat = cat;
    const res = g.resolve;
    const currentId = res.target ? res.target.id : null;
    const warning = res.status === 'invalid' ? '<div class="picker-warning">' + icon('alert') + '<span>原映射「' + esc(res.invalidName) + '」已失效，请重新选择。系统不会自动改投到其他歌单。</span></div>' : '';
    const items = state.playlists.filter(isEditablePlaylist).map(function (pl, i) {
      const count = Number.isFinite(Number(pl.count)) ? Number(pl.count) : (pl.tracks || []).length;
      return '<button class="picker-item ' + (pl.id === currentId ? 'current' : '') + ' ' + playlistCoverTone(pl) + '" type="button" data-action="pick-playlist" data-id="' + attr(pl.id) + '">' +
        '<span class="playlist-cover ' + playlistCoverTone(pl) + '">' + icon('note') + '</span>' +
        '<span class="picker-text"><span class="picker-name">' + esc(pl.name) + '</span><span class="picker-sub">' + count + ' 首</span></span>' +
        '<span class="radio">' + icon('check') + '</span></button>';
    }).join('');
    const newItem = '<button class="picker-item picker-new" type="button" data-action="pick-new"><span class="playlist-cover c1">' + icon('plus') + '</span><span class="picker-text"><span class="picker-name">新建歌单</span><span class="picker-sub">在' + esc(pn()) + '新建一个歌单并设为该分类目标</span></span>' + icon('chevron-right') + '</button>';
    const hasSavedMapping = Object.prototype.hasOwnProperty.call(state.mapping || {}, cat);
    const clearItem = hasSavedMapping ? '<button class="picker-item picker-clear" type="button" data-action="pick-clear"><span class="playlist-cover skip">' + icon('trash') + '</span><span class="picker-text"><span class="picker-name">清除此映射</span><span class="picker-sub">移除后「' + esc(cat) + '」回到未选歌单</span></span></button>' : '';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择已有歌单</div><div class="sheet-sub">为「' + esc(cat) + '」选择目标歌单 · ' + g.rows.length + ' 首</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll">' + warning + '<div class="picker-list">' + newItem + items +
      '<button class="picker-item picker-skip ' + (res.status === 'skipped' ? 'current' : '') + '" type="button" data-action="pick-skip"><span class="playlist-cover skip">' + icon('x') + '</span><span class="picker-text"><span class="picker-name">跳过此分类（不加入）</span><span class="picker-sub">预览时将该分类记为跳过</span></span><span class="radio">' + icon('check') + '</span></button>' +
      clearItem +
      '</div></div></div>';
    syncBodyLock();
  }
  function pickPlaylist(id) {
    const cat = ui.pickerCat;
    const pl = state.playlists.find(function (p) { return p.id === id; });
    if (!cat || !pl) return;
    state.mapping[cat] = { playlistId: pl.id, playlistName: pl.name };
    saveState();
    closeSheet();
    render();
    showToast('已映射到「' + pl.name + '」');
    haptic();
  }
  function pickSkip() {
    const cat = ui.pickerCat;
    if (!cat) return;
    state.mapping[cat] = SKIP;
    saveState();
    closeSheet();
    render();
    showToast('已设为跳过该分类');
    haptic();
  }
  function clearMapping() {
    const cat = ui.pickerCat;
    if (!cat) return;
    delete state.mapping[cat];
    saveState();
    closeSheet();
    render();
    showToast('已清除「' + cat + '」的映射');
    haptic();
  }

  // ── 分类筛选弹层 ───────────────────────────────────────
  function openCategorySheet() {
    ui.sheet = 'category';
    const cf = ui.categoryFilter;
    const real = realTaxonomy();
    function isBigActive(name) { return !!(cf && cf.big === name && !cf.small); }
    function isSmallActive(big, small) { return !!(cf && cf.small === small); }
    let body = '<div class="cat-sheet-list">' +
      '<button class="cat-all-item ' + (!cf ? 'current' : '') + '" type="button" data-action="set-category-filter" data-big="" data-small=""><span>' + icon('list') + '</span>全部分类</button>';
    real.forEach(function (b) {
      const total = state.likes.filter(function (r) { return rowMatchesCategoryFilter(r, { big: b.name }); }).length;
      body += '<div class="cat-group ' + toneClassForBig(b.name) + '"><button class="cat-group-head ' + (isBigActive(b.name) ? 'current' : '') + '" type="button" data-action="set-category-filter" data-big="' + attr(b.name) + '" data-small="">' +
        '<span class="cat-group-name">' + esc(b.name) + '</span><span class="cat-group-count">' + total + ' 首</span></button><div class="cat-group-chips">';
      (b.children || []).forEach(function (s) {
        const cnt = state.likes.filter(function (r) { return (r.labels || []).some(function (l) { return l && l.small === s; }); }).length;
        body += '<button class="cat-chip ' + (isSmallActive(b.name, s) ? 'active' : '') + '" type="button" data-action="set-category-filter" data-big="' + attr(b.name) + '" data-small="' + attr(s) + '">' + esc(s) + '<span>' + cnt + '</span></button>';
      });
      body += '</div></div>';
    });
    // 未分类大类
    const unclsCount = state.likes.filter(isUnclassified).length;
    body += '<div class="cat-group"><button class="cat-group-head ' + (isBigActive(UNCLS_BIG) ? 'current' : '') + '" type="button" data-action="set-category-filter" data-big="' + attr(UNCLS_BIG) + '" data-small=""><span class="cat-group-name">' + esc(UNCLS_BIG) + '</span><span class="cat-group-count">' + unclsCount + ' 首</span></button></div>';
    body += '</div>';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">按分类筛选歌曲</div><div class="sheet-sub">选择大类或小类后，喜欢列表只显示该类歌曲</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll">' + body + '</div></div>';
    syncBodyLock();
  }
  function setCategoryFilter(big, small) {
    if (!big && !small) ui.categoryFilter = null;
    else ui.categoryFilter = { big: big || '', small: small || '' };
    ui.selected.clear();
    closeSheet();
    render();
    window.scrollTo(0, 0);
    showToast(ui.categoryFilter ? '已筛选：' + categoryFilterText().replace(/^分类：/, '') : '已显示全部分类');
    haptic();
  }
  function clearCategoryFilter() {
    ui.categoryFilter = null;
    ui.selected.clear();
    render();
    haptic();
  }

  // ── 文本输入弹层 ───────────────────────────────────────
  function openPrompt(opt, cb) {
    ui.sheet = 'prompt';
    ui.promptCb = cb;
    const value = opt.value == null ? '' : String(opt.value);
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + esc(opt.title || '输入名称') + '</div>' + (opt.sub ? '<div class="sheet-sub">' + esc(opt.sub) + '</div>' : '') + '</div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="prompt-body"><input class="prompt-input" id="prompt-input" type="text" maxlength="' + (opt.maxLength || 40) + '" placeholder="' + attr(opt.placeholder || '') + '" value="' + attr(value) + '" autocomplete="off">' +
      (opt.hint ? '<div class="prompt-hint">' + esc(opt.hint) + '</div>' : '') +
      '<button class="btn btn-primary btn-block" type="button" data-action="prompt-ok">' + esc(opt.confirmText || '确定') + '</button></div></div></div>';
    syncBodyLock();
    setTimeout(function () {
      const input = qs('#prompt-input');
      if (input) { try { input.focus(); input.setSelectionRange(input.value.length, input.value.length); } catch (e) {} }
    }, 180);
  }
  function submitPrompt() {
    const input = qs('#prompt-input');
    const val = input ? String(input.value || '').trim() : '';
    const cb = ui.promptCb;
    if (!cb) { closeSheet(); return; }
    if (!val) { showToast('名称不能为空'); if (input) input.focus(); return; }
    if (val.length > 40) { showToast('名称最多 40 个字'); return; }
    ui.promptCb = null;
    closeSheet();
    cb(val);
  }

  // ── 喜欢完整化（v0.3.2）：取消/重新喜欢、恢复规则分类、本地快照 ──
  function unlikedCount() {
    return Array.isArray(state.unlikedHistory) ? state.unlikedHistory.length : 0;
  }
  function openLikesMoreSheet() {
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key); });
    if (!rows.length) { showToast('请先勾选歌曲'); return; }
    ui.sheet = 'likes-more';
    const noId = rows.filter(function (r) { return !/^\d+$/.test(String(r.songId || '')); }).length;
    const pname = pn();
    const pendingRows = rows.filter(function (r) { return r.pending && !isUnclassified(r); });
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">更多操作</div><div class="sheet-sub">已选 ' + rows.length + ' 首歌曲</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="more-list">' +
        '<button class="more-item" type="button" data-action="confirm-pending-labels"' + (pendingRows.length ? '' : ' disabled') + '><span class="more-ic">' + icon('check-circle') + '</span><span class="more-main"><span class="more-title">确认主分类</span><span class="more-sub">' + (pendingRows.length ? '确认已选 ' + pendingRows.length + ' 首的待复核分类，去掉待复核标记' : '已选歌曲没有可确认的待复核分类') + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="more-item" type="button" data-action="reset-rule-labels"><span class="more-ic">' + icon('refresh') + '</span><span class="more-main"><span class="more-title">恢复规则分类</span><span class="more-sub">清除手动标签，按当前分类词库自动重算</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="more-item danger" type="button" data-action="request-unlike"' + (noId ? ' disabled' : '') + '><span class="more-ic red">' + icon('heart') + '</span><span class="more-main"><span class="more-title">取消喜欢</span><span class="more-sub">' + (noId ? '有 ' + noId + ' 首缺少' + pname + '歌曲 ID，无法操作' : '从' + pname + '「我喜欢的音乐」移除，可稍后重新喜欢恢复') + '</span></span>' + icon('chevron-right') + '</button>' +
      '</div></div></div>';
    syncBodyLock();
    haptic();
  }
  function requestUnlikeSelected() {
    if (ui.actionBusy) return;
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key); });
    if (!rows.length) return;
    const missing = rows.filter(function (r) { return !/^\d+$/.test(String(r.songId || '')); });
    if (missing.length) { showToast('有 ' + missing.length + ' 首缺少' + pn() + '歌曲 ID，无法取消喜欢'); return; }
    const pname = pn();
    const isQq = state.activePlatform === 'qq';
    openConfirm({
      title: '取消喜欢？', sub: rows.length + ' 首',
      message: '将从' + pname + '「我喜欢的音乐」移除选中的 ' + rows.length + ' 首歌；不会删除平台曲库或其他歌单。操作前会自动保存本地快照，之后可以在「重新喜欢」里恢复。\n\n' + (isQq ? '每批最多 50 首、间隔约 1 秒，可随时停止。' : '逐首提交，每首间隔约 2 秒，触发风控会立即停止。'),
      confirmText: '取消喜欢 ' + rows.length + ' 首', cancelText: '取消', danger: true
    }, function () {
      pushSnapshot('取消喜欢前');
      const songs = rows.map(function (r) { return { songId: String(r.songId), songType: Number(r.songType || 0), mid: String(r.mid || ''), title: r.title || '', artist: r.artist || '' }; });
      runNeteaseAction('正在取消喜欢', { action: 'unlike', songs: songs }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        const done = new Set((res.doneIds || []).map(String));
        const okRows = rows.filter(function (r) { return done.has(String(r.songId)); });
        if (okRows.length) {
          const okKeys = new Set(okRows.map(function (r) { return r.key; }));
          state.likes = state.likes.filter(function (r) { return !okKeys.has(r.key); });
          state.unlikedHistory = Array.isArray(state.unlikedHistory) ? state.unlikedHistory : [];
          const seenIds = new Set(state.unlikedHistory.map(function (e) { return String(e.song && e.song.songId || ''); }));
          okRows.forEach(function (r) {
            if (!seenIds.has(String(r.songId))) { state.unlikedHistory.push({ time: Date.now(), song: clone(r) }); seenIds.add(String(r.songId)); }
            ui.selected.delete(r.key);
          });
          saveState();
        }
        render();
        if ((res.totalFailed || 0) > 0) {
          const f = res.failed && res.failed.length ? res.failed[0] : null;
          showToast('已取消喜欢 ' + okRows.length + ' 首，' + res.totalFailed + ' 首失败' + (f && f.reason ? '：' + f.reason : ''));
        } else showToast('已取消喜欢 ' + okRows.length + ' 首');
        haptic();
      }, { initial: '准备取消喜欢 ' + rows.length + ' 首…' });
    });
  }
  function resetSelectedRuleLabels() {
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key); });
    if (!rows.length) { showToast('先在喜欢页勾选要恢复规则的歌曲'); return; }
    openConfirm({
      title: '恢复规则分类？', sub: rows.length + ' 首',
      message: '会清除选中歌曲的手动标签，按当前分类词库的自动规则重新分类；未能识别的歌曲会回到「其他 / 未分类」。',
      confirmText: '恢复规则', cancelText: '取消'
    }, function () {
      pushSnapshot('恢复规则分类前');
      rows.forEach(function (r) { r.manual = false; r.source = 'rule'; r.pending = false; });
      runAutoClassify(rows);
      saveState();
      ui.selected.clear();
      render();
      showToast('已按规则重新分类 ' + rows.length + ' 首');
      haptic();
      setTimeout(scheduleOriginalArtistLookup, 600);
    });
  }
  function confirmSelectedPending() {
    const rows = state.likes.filter(function (r) { return ui.selected.has(r.key) && r.pending && !isUnclassified(r); });
    if (!rows.length) { showToast('没有可确认的待复核歌曲'); return; }
    rows.forEach(function (r) { r.pending = false; });
    saveState();
    closeSheet();
    render();
    showToast('已确认 ' + rows.length + ' 首歌曲的分类');
    haptic();
  }
  function unlikedSheetBodyHtml() {
    const list = state.unlikedHistory || [];
    if (!list.length) return '<div class="empty-state"><div class="empty-icon">' + icon('heart') + '</div><div class="empty-title">还没有未喜欢记录</div><div class="empty-sub">在喜欢页多选歌曲后点「更多 → 取消喜欢」，成功取消的歌曲会出现在这里，可随时重新喜欢。</div></div>';
    const picked = ui.unlikedPick || new Set();
    const html = list.slice().reverse().map(function (en) {
      const row = en.song || {};
      const id = String(row.songId || '');
      const on = picked.has(id);
      return '<button class="pick-item unliked-item ' + (on ? 'selected' : '') + '" type="button" data-action="toggle-unliked" data-id="' + attr(id) + '">' +
        '<span class="check ' + (on ? 'checked' : '') + '" aria-checked="' + (on ? 'true' : 'false') + '">' + icon('check') + '</span>' +
        '<span class="pick-main"><span class="pick-name">' + esc(row.title || '未知歌曲') + '</span><span class="pick-sub">' + esc(row.artist || '未知歌手') + (en.time ? ' · ' + dateText(en.time) : '') + '</span></span>' +
      '</button>';
    }).join('');
    return '<div class="pick-list">' + html + '</div>';
  }
  function unlikedSheetFooterHtml() {
    const list = state.unlikedHistory || [];
    if (!list.length) return '';
    const picked = ui.unlikedPick || new Set();
    const allSel = list.length > 0 && list.every(function (en) { return picked.has(String(en.song && en.song.songId || '')); });
    return '<button class="btn btn-secondary" type="button" data-action="unliked-toggle-all">' + (allSel ? '取消全选' : '全选') + '</button>' +
      '<button class="btn btn-primary btn-grow" type="button" data-action="relike-confirm" ' + (picked.size ? '' : 'disabled') + '>重新喜欢' + (picked.size ? '（' + picked.size + ' 首）' : '') + '</button>';
  }
  function updateUnlikedSheet() {
    const body = document.getElementById('unliked-sheet-body');
    const foot = document.getElementById('unliked-sheet-footer');
    if (body) { const top = body.scrollTop; body.innerHTML = unlikedSheetBodyHtml(); body.scrollTop = top; }
    if (foot) foot.innerHTML = unlikedSheetFooterHtml();
  }
  function openUnlikedSheet() {
    ui.sheet = 'unliked';
    ui.unlikedPick = new Set();
    const list = state.unlikedHistory || [];
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">重新喜欢</div><div class="sheet-sub">通过本软件取消过喜欢的歌曲 · 共 ' + list.length + ' 首</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll" id="unliked-sheet-body">' + unlikedSheetBodyHtml() + '</div>' +
      (list.length ? '<div class="sheet-footer sheet-footer-row" id="unliked-sheet-footer">' + unlikedSheetFooterHtml() + '</div>' : '') +
    '</div>';
    syncBodyLock();
    haptic();
  }
  function toggleUnlikedPick(id) {
    ui.unlikedPick = ui.unlikedPick || new Set();
    if (ui.unlikedPick.has(id)) ui.unlikedPick.delete(id); else ui.unlikedPick.add(id);
    updateUnlikedSheet();
    haptic();
  }
  function toggleAllUnliked() {
    const list = state.unlikedHistory || [];
    const picked = ui.unlikedPick || new Set();
    const allSel = list.length > 0 && list.every(function (en) { return picked.has(String(en.song && en.song.songId || '')); });
    ui.unlikedPick = allSel ? new Set() : new Set(list.map(function (en) { return String(en.song && en.song.songId || ''); }));
    updateUnlikedSheet();
    haptic();
  }
  function requestRelike() {
    if (ui.actionBusy) return;
    const picked = ui.unlikedPick || new Set();
    const entries = (state.unlikedHistory || []).filter(function (en) { return picked.has(String(en.song && en.song.songId || '')); });
    if (!entries.length) { showToast('请先选择要重新喜欢的歌曲'); return; }
    const pname = pn();
    const isQq = state.activePlatform === 'qq';
    openConfirm({
      title: '重新喜欢？', sub: entries.length + ' 首',
      message: '将把选中的 ' + entries.length + ' 首重新加入' + pname + '「我喜欢的音乐」，并恢复到本机喜欢列表（保留原来的分类）。\n\n' + (isQq ? '每批最多 50 首、间隔约 1 秒，可随时停止。' : '逐首提交，每首间隔约 2 秒，可随时停止。'),
      confirmText: '重新喜欢 ' + entries.length + ' 首', cancelText: '取消'
    }, function () {
      pushSnapshot('重新喜欢前');
      const songs = entries.map(function (en) { return { songId: String(en.song.songId), songType: Number(en.song.songType || 0), mid: String(en.song.mid || ''), title: en.song.title || '', artist: en.song.artist || '' }; });
      runNeteaseAction('正在重新喜欢', { action: 'like', songs: songs }, function (res) {
        if (!res || !res.ok) { showToast(actionErrorMessage(res)); return; }
        const done = new Set((res.doneIds || []).map(String));
        const okEntries = entries.filter(function (en) { return done.has(String(en.song.songId)); });
        if (okEntries.length) {
          const existing = new Set(state.likes.map(function (r) { return r.key; }));
          okEntries.forEach(function (en) {
            const row = clone(en.song);
            delete row._unliked_at;
            if (!existing.has(row.key)) { state.likes.push(row); existing.add(row.key); }
          });
          state.unlikedHistory = (state.unlikedHistory || []).filter(function (en) { return !done.has(String(en.song && en.song.songId || '')); });
          saveState();
        }
        ui.unlikedPick = new Set();
        render();
        if ((res.totalFailed || 0) > 0) {
          const f = res.failed && res.failed.length ? res.failed[0] : null;
          showToast('已重新喜欢 ' + okEntries.length + ' 首，' + res.totalFailed + ' 首失败' + (f && f.reason ? '：' + f.reason : ''));
        } else showToast('已重新喜欢 ' + okEntries.length + ' 首');
        haptic();
      }, { initial: '准备重新喜欢 ' + entries.length + ' 首…' });
    });
  }

  // 本地快照
  function snapshotsSheetHtml() {
    const snaps = (state.snapshots || []).slice().reverse();
    const list = snaps.length ? snaps.map(function (sn) {
      return '<div class="snap-item"><div class="snap-main"><div class="snap-label">' + esc(sn.label || '本地快照') + '</div><div class="snap-sub">' + dateText(sn.time) + ' · ' + (sn.likes || []).length + ' 首 · ' + (sn.playlists || []).length + ' 个歌单 · ' + Object.keys(sn.mapping || {}).length + ' 条映射</div></div><button class="btn btn-secondary btn-sm" type="button" data-action="restore-snapshot" data-id="' + attr(sn.id) + '">恢复</button></div>';
    }).join('') : '<div class="empty-state"><div class="empty-icon">' + icon('clock') + '</div><div class="empty-title">还没有本地快照</div><div class="empty-sub">修改分类词库、增删歌单歌曲、取消喜欢前会自动保存；也可以点下方按钮手动创建。</div></div>';
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">本地快照</div><div class="sheet-sub">只备份本机数据（最多保留 ' + SNAPSHOT_LIMIT + ' 个），不会修改音乐平台账号</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="snap-list">' + list + '</div></div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="create-snapshot">' + icon('plus') + '创建当前快照</button></div>' +
    '</div>';
  }
  function openSnapshotsSheet() {
    ui.sheet = 'snapshots';
    qs('#sheet-root').innerHTML = snapshotsSheetHtml();
    syncBodyLock();
    haptic();
  }
  function createSnapshotNow() {
    pushSnapshot('手动快照');
    render();
    openSnapshotsSheet();
    showToast('已创建当前快照');
  }
  function requestRestoreSnapshot(id) {
    const snap = (state.snapshots || []).find(function (x) { return String(x.id) === String(id); });
    if (!snap) { showToast('快照不存在'); return; }
    openConfirm({
      title: '恢复本地快照？', sub: (snap.label || '本地快照') + ' · ' + dateText(snap.time),
      message: '将把本机的喜欢歌曲、分类、歌单缓存和映射恢复到这个快照（' + (snap.likes || []).length + ' 首）。不会修改' + pn() + '账号上的歌单或喜欢；当前状态会先自动保存为一个新快照。',
      confirmText: '恢复快照', cancelText: '取消'
    }, function () {
      pushSnapshot('恢复快照前');
      state.likes = clone(snap.likes || []);
      if (Array.isArray(snap.taxonomy) && snap.taxonomy.length) state.taxonomy = clone(snap.taxonomy);
      state.playlists = clone(snap.playlists || []);
      state.mapping = clone(snap.mapping || {});
      state.autoClassifyVersion = AUTO_CLASSIFY_VERSION;
      saveState();
      ui.selected.clear();
      ui.categoryFilter = null;
      ui.joinKeys = null;
      ui.filter = 'all';
      ui.query = '';
      render();
      window.scrollTo(0, 0);
      showToast('已恢复快照：' + (snap.label || '本地快照'));
      haptic();
    });
  }

  // 数据互通：桌面端 CSV
  function parseCsvText(text) {
    text = String(text || '').replace(/^\ufeff/, '');
    const rows = [];
    let row = [], cur = '', inQ = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (inQ) {
        if (c === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else inQ = false; }
        else cur += c;
      } else if (c === '"') inQ = true;
      else if (c === ',') { row.push(cur); cur = ''; }
      else if (c === '\r') { /* ignore */ }
      else if (c === '\n') { row.push(cur); cur = ''; if (row.some(function (x) { return String(x).trim() !== ''; })) rows.push(row); row = []; }
      else cur += c;
    }
    row.push(cur);
    if (row.some(function (x) { return String(x).trim() !== ''; })) rows.push(row);
    if (rows.length < 1) return [];
    const head = rows[0].map(function (x) { return String(x || '').trim(); });
    return rows.slice(1).map(function (r) {
      const o = {};
      head.forEach(function (h, i) { if (h) o[h] = String(r[i] == null ? '' : r[i]).trim(); });
      return o;
    });
  }
  function csvRowsToImportData(rows) {
    if (!rows.length) throw new Error('CSV 文件为空');
    const head = Object.keys(rows[0] || {});
    if (head.indexOf('歌名') < 0 && head.indexOf('title') < 0) throw new Error('CSV 缺少「歌名」列，请选择桌面端导出的歌曲/分类 CSV');
    const tax = state.taxonomy || TAXONOMY_DEFAULT;
    function splitPath(part) {
      const raw = String(part || '').trim();
      if (!raw) return null;
      const bigs = tax.map(function (b) { return b.name; }).sort(function (a, b) { return b.length - a.length; });
      for (let i = 0; i < bigs.length; i++) {
        const b = bigs[i];
        if (raw.indexOf(b + '/') === 0) {
          const small = raw.slice(b.length + 1).trim();
          const tb = tax.find(function (x) { return x.name === b; });
          if (small && tb && (tb.children || []).indexOf(small) >= 0) return { big: b, small: small };
        }
      }
      const smallOnly = raw;
      for (let i = 0; i < tax.length; i++) {
        if (tax[i].name !== UNCLS_BIG && (tax[i].children || []).indexOf(smallOnly) >= 0) return { big: tax[i].name, small: smallOnly };
      }
      return null;
    }
    const likes = [];
    rows.forEach(function (r) {
      const title = String(r['歌名'] || r.title || r.name || '').trim();
      if (!title) return;
      const artist = String(r['歌手'] || r.artist || '').trim();
      const labels = [];
      const rawLabels = String(r['小类标签'] || r['标签'] || '').replace(/;/g, '；');
      if (rawLabels) rawLabels.split('；').forEach(function (p) { const x = splitPath(p); if (x && !labels.some(function (l) { return l.big === x.big && l.small === x.small; })) labels.push(x); });
      if (!labels.length) {
        const big = String(r['大类'] || '').trim(), small = String(r['小类'] || r['分类'] || '').trim();
        if (big && small) labels.push({ big: big, small: small });
        else if (small) { const x = splitPath(small); if (x) labels.push(x); }
      }
      if (!labels.length) labels.push({ big: UNCLS_BIG, small: UNCLS_SMALL });
      const src = String(r['标签来源'] || r.source || '').trim();
      const manual = src === '手动' || src === 'manual' || src === '人工';
      const pendingRaw = String(r['待复核'] || r.pending || '').trim();
      const rawSongType = r['song_type'] != null ? r['song_type'] : (r.songType != null ? r.songType : r.song_type);
      likes.push({
        title: title, artist: artist || '未知歌手', album: String(r['专辑'] || r.album || '').trim(),
        year: String(r['发行时间'] || r.year || '').trim(),
        labels: labels,
        manual: manual, source: manual ? 'manual' : ((src === 'LLM' || src === 'llm') ? 'llm' : 'rule'),
        confidence: Number(r['标签置信度'] || r.confidence) || 0,
        pending: pendingRaw === '是' || pendingRaw === 'true' || pendingRaw === '1',
        songId: String(r['song_id'] || r['歌曲ID'] || r.songId || r.song_id || r.id || '').trim(),
        mid: String(r['mid'] || r.mid || '').trim(),
        songType: Number.isFinite(Number(rawSongType)) ? Number(rawSongType) : 0
      });
    });
    return { likes: likes, taxonomy: tax };
  }
  function csvCell(v, isText) {
    let t = String(v == null ? '' : v);
    if (isText && /^[=+\-@]/.test(t)) t = "'" + t;
    if (/[",\r\n]/.test(t)) return '"' + t.replace(/"/g, '""') + '"';
    return t;
  }
  function desktopCsvText() {
    const head = ['歌名', '歌手', '专辑', 'song_id', 'mid', 'song_type', '发行时间', '分类', '大类', '小类', '小类标签', '标签来源', '标签置信度', '待复核'];
    const lines = [head.join(',')];
    state.likes.forEach(function (r) {
      const p = primaryLabel(r);
      const labels = (r.labels || []).filter(function (l) { return l && l.small && l.big !== UNCLS_BIG; }).map(function (l) { return String(l.big) + '/' + String(l.small); });
      const manual = r.manual === true || r.source === 'manual';
      const sourceLabel = manual ? '手动' : (r.source === 'llm' ? 'LLM' : '规则');
      const conf = Number(r.confidence);
      const cells = [r.title || '', r.artist || '', r.album || '', r.songId || '', r.mid || '', r.songType != null ? r.songType : '', r.year || '', p.small || '', p.big || '', p.small || '', labels.join('；'), sourceLabel, manual ? '' : (conf > 0 ? conf.toFixed(2) : ''), r.pending ? '是' : ''];
      lines.push(cells.map(function (c, i) { return csvCell(c, i < 3); }).join(','));
    });
    return '\ufeff' + lines.join('\r\n') + '\r\n';
  }
  function exportDesktopCsv() {
    const d = new Date();
    const stamp = d.getFullYear() + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0');
    const filename = 'MusicSorter-桌面端-' + stamp + '.csv';
    const text = desktopCsvText();
    if (bridge) {
      try { bridge.exportFile(filename, text, 'text/csv'); return; }
      catch (e) { showToast('无法调起系统保存器'); return; }
    }
    try {
      const blob = new Blob([text], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      showToast('已导出 ' + filename);
    } catch (e) { showToast('导出失败'); }
  }

  // ── 网易云通用异步操作（新建歌单 / 歌单管理 / 喜欢管理） ──
  function showActionSheet(text, cancelable) {
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop"></div><div class="sheet sync-sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sync-body">' +
        spinnerHTML() +
        '<div class="sync-title">' + esc(ui.actionTitle || '正在处理') + '</div>' +
        '<div class="sync-sub" id="action-progress-text">' + esc(text || '') + '</div>' +
        (cancelable === false ? '' : '<button class="btn btn-secondary btn-block" type="button" data-action="cancel-netease-action" id="action-cancel-btn">停止操作</button>') +
      '</div></div>';
    syncBodyLock();
  }
  function updateActionMessage(msg) {
    ui.actionMessage = msg || '';
    const el = qs('#action-progress-text');
    if (el) el.textContent = ui.actionMessage;
  }
  function runNeteaseAction(title, payload, onDone, opt) {
    opt = opt || {};
    if (ui.actionBusy) { showToast('正在处理其他操作，请稍候'); return false; }
    const actionPlatform = (payload && (payload.platform === 'qq' || payload.platform === 'netease'))
      ? payload.platform
      : (state.activePlatform === 'qq' ? 'qq' : 'netease');
    if (!platformMetaFor(actionPlatform).loggedIn) { showToast('请先登录' + platformLabelOf(actionPlatform)); return false; }
    const isQq = actionPlatform === 'qq';
    const actionMethod = isQq ? 'qqAction' : 'neteaseAction';
    if (!bridge || typeof bridge[actionMethod] !== 'function') { showToast('当前版本不支持该操作，请更新应用'); return false; }
    // QQ 音乐不支持通过第三方接口重命名歌单，提前给出友好提示
    if (isQq && payload && payload.action === 'rename') { showToast('QQ 音乐暂不支持第三方重命名歌单，请在手机 QQ 音乐里修改'); return false; }
    ui.actionBusy = true;
    ui.actionTitle = title || '正在处理';
    ui.actionMessage = opt.initial || '';
    ui.actionCb = onDone || null;
    ui.actionCancelable = opt.cancelable !== false;
    showActionSheet(ui.actionMessage, ui.actionCancelable);
    haptic();
    try {
      bridge[actionMethod](JSON.stringify(payload));
      return true;
    } catch (e) {
      ui.actionBusy = false;
      ui.actionCb = null;
      ui.actionTitle = '';
      qs('#sheet-root').innerHTML = '';
      syncBodyLock();
      showToast('无法开始操作');
      return false;
    }
  }
  function cancelNeteaseAction() {
    if (!ui.actionBusy) return;
    if (bridge && typeof bridge.cancelNeteaseAction === 'function') {
      try { bridge.cancelNeteaseAction(); } catch (e) {}
    }
    updateActionMessage('正在停止，等待当前批次结束…');
    const btn = qs('#action-cancel-btn');
    if (btn) { btn.disabled = true; btn.textContent = '正在停止…'; }
    haptic();
  }
  window.__onNeteaseActionProgress = function (msg) {
    if (!ui.actionBusy) return;
    updateActionMessage(String(msg || ''));
  };
  window.__onNeteaseActionResult = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    if (!res || typeof res !== 'object') res = { ok: false, message: '操作结果解析失败' };
    if (res.expired && !res.ok) {
      const cur = currentAccount();
      setCurrentAccount({ loggedIn: false, nickname: '', userId: '', lastSyncAt: cur.lastSyncAt || 0 });
      saveState();
    }
    ui.actionBusy = false;
    const cb = ui.actionCb;
    ui.actionCb = null;
    ui.actionTitle = '';
    ui.actionMessage = '';
    qs('#sheet-root').innerHTML = '';
    syncBodyLock();
    if (cb) { try { cb(res); } catch (e) {} }
  };
  function actionErrorMessage(res) {
    if (!res) return '操作失败';
    return res.message || res.error || '操作失败';
  }

  function addCreatedPlaylistToState(pl) {
    if (!pl || !pl.id) return null;
    let existing = state.playlists.find(function (p) { return String(p.id) === String(pl.id); });
    if (existing) return existing;
    existing = {
      id: String(pl.id), name: String(pl.name || '新歌单'), count: 0, tracks: [], trackIds: [],
      specialType: Number(pl.specialType || 0), subscribed: !!pl.subscribed,
      songlistId: pl.songlistId != null ? String(pl.songlistId) : ''
    };
    state.playlists.push(existing);
    return existing;
  }
  function pickNewPlaylist() {
    const cat = ui.pickerCat;
    if (!cat) return;
    closeSheet();
    openPrompt({
      title: '新建歌单',
      sub: '为「' + cat + '」新建一个' + pn() + '歌单',
      placeholder: '输入歌单名称',
      value: cat,
      confirmText: '创建并选择',
      hint: '歌单会创建到当前登录的' + pn() + '账号；名称最多 40 个字。'
    }, function (name) {
      runNeteaseAction('正在新建歌单', { action: 'create', name: name }, function (res) {
        if (!res.ok) { showToast('新建歌单失败：' + actionErrorMessage(res)); return; }
        const pl = addCreatedPlaylistToState({ id: res.id, name: res.name || name, songlistId: res.songlistId || '' });
        if (pl && cat) {
          state.mapping[cat] = { playlistId: pl.id, playlistName: pl.name, songlistId: pl.songlistId || '' };
          saveState();
        }
        render();
        showToast('已新建歌单「' + (pl ? pl.name : name) + '」' + (cat ? '并设为「' + cat + '」目标' : ''));
        haptic();
      }, { initial: '正在创建歌单…' });
    });
  }

  // ── 开始整理向导：筛选引擎 ─────────────────────────────
  function wz() {
    if (!state.wizard || typeof state.wizard !== 'object') state.wizard = defaultWizard();
    if (!Array.isArray(state.wizard.schemes)) state.wizard.schemes = [];
    if (!state.wizard.filter) state.wizard.filter = emptyFilter();
    return state.wizard;
  }
  function rowMatchesGenre(row, f) {
    if (!f.bigs.length && !f.smalls.length) return true;
    if (isUnclassified(row)) return false;
    const main = primaryLabel(row);
    return !!(main && ((main.big && f.bigs.indexOf(main.big) >= 0) || (main.small && f.smalls.indexOf(main.small) >= 0)));
  }
  function rowMatchesArtistFilter(row, f) {
    if (!f.artists.length) return true;
    const prim = rowPrimaryArtist(row);
    return f.artists.indexOf(prim) >= 0 || f.artists.indexOf(String(row.artist || '')) >= 0;
  }
  function rowMatchesExcludeArtistFilter(row, f) {
    if (!f.excludeArtists.length) return true;
    const prim = rowPrimaryArtist(row);
    return f.excludeArtists.indexOf(prim) < 0;
  }
  function periodRange(id) {
    return PERIODS.find(function (p) { return p.id === id; }) || null;
  }
  function rowMatchesPeriodFilter(row, f) {
    const hasPeriods = f.periods.length > 0;
    const from = parseInt(f.customFrom || '', 10);
    const to = parseInt(f.customTo || '', 10);
    const hasCustom = isFinite(from) || isFinite(to);
    if (!hasPeriods && !hasCustom) return true;
    const year = rowYear(row);
    if (year === null) return hasPeriods && f.periods.indexOf('unknown') >= 0;
    if (hasPeriods) {
      for (let i = 0; i < f.periods.length; i++) {
        const p = periodRange(f.periods[i]);
        if (p && p.from != null && p.to != null && year >= p.from && year <= p.to) return true;
      }
    }
    if (hasCustom) {
      if (isFinite(from) && year < from) return false;
      if (isFinite(to) && year > to) return false;
      return true;
    }
    return false;
  }
  function rowsForFilter(f) {
    const ff = normalizeFilter(f);
    return state.likes.filter(function (row) {
      return rowMatchesGenre(row, ff) && rowMatchesArtistFilter(row, ff) && rowMatchesExcludeArtistFilter(row, ff) && rowMatchesPeriodFilter(row, ff);
    });
  }
  function filterIsEmpty(f) {
    return !f.bigs.length && !f.smalls.length && !f.artists.length && !f.excludeArtists.length && !f.periods.length && !String(f.customFrom || '') && !String(f.customTo || '');
  }
  function wizardGenreSummary(f) {
    const parts = [];
    if (f.smalls.length) parts.push(f.smalls.length <= 2 ? f.smalls.join('、') : f.smalls.slice(0, 2).join('、') + ' 等 ' + f.smalls.length + ' 个小类');
    if (f.bigs.length) parts.push(f.bigs.length <= 2 ? f.bigs.join('、') : f.bigs.slice(0, 2).join('、') + ' 等 ' + f.bigs.length + ' 个大类');
    return parts.length ? parts.join('；') : '全部流派（未限制）';
  }
  function wizardArtistSummary(f) {
    if (!f.artists.length) return '全部歌手（未限制）';
    return f.artists.length <= 2 ? f.artists.join('、') : f.artists.slice(0, 2).join('、') + ' 等 ' + f.artists.length + ' 位';
  }
  function wizardExcludedArtistSummary(f) {
    if (!f.excludeArtists.length) return '未剔除歌手';
    return '已剔除：' + (f.excludeArtists.length <= 2 ? f.excludeArtists.join('、') : f.excludeArtists.slice(0, 2).join('、') + ' 等 ' + f.excludeArtists.length + ' 位');
  }
  function wizardExcludedCount(f, rows) {
    if (!f || !f.excludeArtists || !f.excludeArtists.length) return 0;
    const base = cloneFilter(f);
    base.excludeArtists = [];
    return Math.max(0, rowsForFilter(base).length - rows.length);
  }
  function wizardPeriodSummary(f) {
    const parts = [];
    f.periods.forEach(function (id) { const p = periodRange(id); if (p) parts.push(p.label); });
    if (String(f.customFrom || '') || String(f.customTo || '')) parts.push((f.customFrom || '不限') + '–' + (f.customTo || '不限') + ' 年');
    return parts.length ? parts.join('、') : '全部年份（未限制）';
  }
  function wizardFilterSummary(f) {
    if (filterIsEmpty(f)) return '全部喜欢歌曲';
    const parts = [];
    if (f.bigs.length || f.smalls.length) parts.push(wizardGenreSummary(f));
    if (f.artists.length) parts.push(wizardArtistSummary(f));
    if (f.excludeArtists.length) parts.push('剔除歌手：' + wizardExcludedArtistSummary(f).replace(/^已剔除：/, ''));
    if (f.periods.length || String(f.customFrom || '') || String(f.customTo || '')) parts.push(wizardPeriodSummary(f));
    return parts.join(' · ');
  }
  function allPrimaryArtists() {
    const map = new Map();
    state.likes.forEach(function (r) {
      const name = rowPrimaryArtist(r);
      map.set(name, (map.get(name) || 0) + 1);
    });
    return Array.from(map.entries()).map(function (e) { return { name: e[0], count: e[1] }; }).sort(function (a, b) {
      return b.count - a.count || a.name.localeCompare(b.name, 'zh');
    });
  }
  function cloneFilter(f) { return normalizeFilter(clone(f || emptyFilter())); }
  function schemeHasMerge(sc) {
    return !!(sc && Array.isArray(sc.mergeFilters) && sc.mergeFilters.length);
  }
  function rowsForScheme(sc) {
    if (!schemeHasMerge(sc)) return rowsForFilter(sc ? sc.filter : emptyFilter());
    const seen = new Set();
    const out = [];
    sc.mergeFilters.forEach(function (f) {
      rowsForFilter(f).forEach(function (r) {
        if (seen.has(r.key)) return;
        seen.add(r.key);
        out.push(r);
      });
    });
    return out;
  }
  function schemeCanMerge(sc) {
    if (!sc) return false;
    if (sc.target && sc.target.type === 'skip') return false;
    return rowsForScheme(sc).length > 0;
  }
  function schemeConditionSummary(sc) {
    if (schemeHasMerge(sc)) {
      const names = Array.isArray(sc.mergedFrom) && sc.mergedFrom.length
        ? sc.mergedFrom.map(function (x) { return String(x || ''); })
        : sc.mergeFilters.map(function (_, i) { return '分类 ' + (i + 1); });
      const label = names.length <= 2 ? names.join(' + ') : names.slice(0, 2).join(' + ') + ' 等 ' + names.length + ' 个分类';
      return '合并：' + label;
    }
    return wizardFilterSummary(sc ? sc.filter : emptyFilter());
  }

  // ── 开始整理向导：筛选弹层 ─────────────────────────────
  function openWizardGenreSheet() {
    ui.sheet = 'wz-genre';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择流派</div><div class="sheet-sub">大类命中其下全部小类；可同时多选</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll" id="wz-genre-body">' + wizardGenreSheetBodyHtml() + '</div></div>';
    syncBodyLock();
  }
  function wizardGenreSheetBodyHtml() {
    const f = wz().filter;
    let html = '<div class="wz-sheet-tools"><button class="text-btn" type="button" data-action="wz-clear-genre">清空流派条件</button><span class="wz-sheet-count">已选 ' + (f.bigs.length + f.smalls.length) + ' 项</span></div>';
    realTaxonomy().forEach(function (b) {
      const bigOn = f.bigs.indexOf(b.name) >= 0;
      html += '<div class="wz-genre-group ' + toneClassForBig(b.name) + '"><button class="wz-big-toggle ' + (bigOn ? 'active' : '') + '" type="button" data-action="wz-toggle-big" data-big="' + attr(b.name) + '">' +
        '<span>' + (bigOn ? icon('check') : '') + '</span>' + esc(b.name) + '</button><div class="wz-small-grid">';
      (b.children || []).forEach(function (s) {
        const on = f.smalls.indexOf(s) >= 0;
        html += '<button class="wz-small-toggle ' + (on ? 'active' : '') + '" type="button" data-action="wz-toggle-small" data-small="' + attr(s) + '">' + (on ? icon('check') : '') + esc(s) + '</button>';
      });
      html += '</div></div>';
    });
    return html;
  }
  function updateWizardSheetBody(id, html) {
    const el = document.getElementById(id);
    if (!el) return;
    const top = el.scrollTop;
    el.innerHTML = html;
    el.scrollTop = top;
  }
  function wzToggleBig(big) {
    const f = wz().filter;
    const i = f.bigs.indexOf(big);
    if (i >= 0) f.bigs.splice(i, 1); else f.bigs.push(big);
    saveState();
    updateWizardSheetBody('wz-genre-body', wizardGenreSheetBodyHtml());
    haptic();
  }
  function wzToggleSmall(small) {
    const f = wz().filter;
    const i = f.smalls.indexOf(small);
    if (i >= 0) f.smalls.splice(i, 1); else f.smalls.push(small);
    saveState();
    updateWizardSheetBody('wz-genre-body', wizardGenreSheetBodyHtml());
    haptic();
  }
  function wzClearGenre() {
    const f = wz().filter;
    f.bigs = []; f.smalls = [];
    saveState();
    updateWizardSheetBody('wz-genre-body', wizardGenreSheetBodyHtml());
    haptic();
  }
  function openWizardArtistSheet() {
    ui.sheet = 'wz-artist';
    ui.wizardArtistQuery = '';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择歌手</div><div class="sheet-sub">按主歌手筛选，可多选或搜索</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll" id="wz-artist-body">' + wizardArtistSheetBodyHtml() + '</div></div>';
    syncBodyLock();
  }
  function wizardArtistSheetBodyHtml() {
    const f = wz().filter;
    const q = ui.wizardArtistQuery.trim().toLowerCase();
    const selected = f.artists.map(function (a) {
      return '<span class="selected-tag">' + esc(a) + '<button class="tag-x" type="button" data-action="wz-toggle-artist" data-artist="' + attr(a) + '" aria-label="移除 ' + attr(a) + '">' + icon('x') + '</button></span>';
    }).join('');
    let html = '<div class="wz-artist-selected"><div class="selected-tags-label">已选歌手（' + f.artists.length + '）</div><div class="selected-tags">' + (selected || '<span class="selected-empty">还没有选择歌手</span>') + '</div></div>';
    html += '<div class="search-box wz-artist-search">' + icon('search') + '<input id="wz-artist-search" type="text" placeholder="搜索歌手" value="' + attr(ui.wizardArtistQuery) + '" autocomplete="off"></div>';
    html += '<div id="wz-artist-list">' + wizardArtistListHtml() + '</div>';
    return html;
  }
  function wizardArtistListHtml() {
    const f = wz().filter;
    const q = ui.wizardArtistQuery.trim().toLowerCase();
    const list = allPrimaryArtists().filter(function (a) { return !q || a.name.toLowerCase().indexOf(q) >= 0; });
    if (!list.length) return '<div class="wz-list-empty">没有匹配的歌手</div>';
    return '<div class="wz-artist-list">' + list.slice(0, 150).map(function (a) {
      const on = f.artists.indexOf(a.name) >= 0;
      return '<button class="wz-artist-item ' + (on ? 'selected' : '') + '" type="button" data-action="wz-toggle-artist" data-artist="' + attr(a.name) + '">' +
        '<span class="check" aria-checked="' + (on ? 'true' : 'false') + '">' + icon('check') + '</span><span class="wz-artist-name">' + esc(a.name) + '</span><span class="wz-artist-count">' + a.count + ' 首</span></button>';
    }).join('') + '</div>';
  }
  function wzToggleArtist(name) {
    const f = wz().filter;
    const i = f.artists.indexOf(name);
    if (i >= 0) f.artists.splice(i, 1); else f.artists.push(name);
    saveState();
    updateWizardSheetBody('wz-artist-body', wizardArtistSheetBodyHtml());
    const input = document.getElementById('wz-artist-search');
    if (input) { try { input.focus(); } catch (e) {} }
    haptic();
  }
  function openWizardExcludeArtistSheet() {
    ui.sheet = 'wz-exclude-artist';
    ui.wizardExcludeArtistQuery = '';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择要剔除的歌手</div><div class="sheet-sub">按主歌手匹配，可多选或搜索；命中任意一位就剔除</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll" id="wz-exclude-artist-body">' + wizardExcludeArtistSheetBodyHtml() + '</div></div>';
    syncBodyLock();
  }
  function wizardExcludeArtistSheetBodyHtml() {
    const f = wz().filter;
    const selected = f.excludeArtists.map(function (a) {
      return '<span class="selected-tag">' + esc(a) + '<button class="tag-x" type="button" data-action="wz-toggle-exclude-artist" data-artist="' + attr(a) + '" aria-label="移除 ' + attr(a) + '">' + icon('x') + '</button></span>';
    }).join('');
    let html = '<div class="wz-artist-selected"><div class="selected-tags-label">已剔除歌手（' + f.excludeArtists.length + '）</div><div class="selected-tags">' + (selected || '<span class="selected-empty">还没有剔除歌手</span>') + '</div></div>';
    html += '<div class="search-box wz-artist-search">' + icon('search') + '<input id="wz-exclude-artist-search" type="text" placeholder="搜索歌手" value="' + attr(ui.wizardExcludeArtistQuery) + '" autocomplete="off"></div>';
    html += '<div id="wz-exclude-artist-list">' + wizardExcludeArtistListHtml() + '</div>';
    return html;
  }
  function wizardExcludeArtistListHtml() {
    const f = wz().filter;
    const q = ui.wizardExcludeArtistQuery.trim().toLowerCase();
    const list = allPrimaryArtists().filter(function (a) { return !q || a.name.toLowerCase().indexOf(q) >= 0; });
    if (!list.length) return '<div class="wz-list-empty">没有匹配的歌手</div>';
    return '<div class="wz-artist-list">' + list.slice(0, 150).map(function (a) {
      const on = f.excludeArtists.indexOf(a.name) >= 0;
      return '<button class="wz-artist-item ' + (on ? 'selected' : '') + '" type="button" data-action="wz-toggle-exclude-artist" data-artist="' + attr(a.name) + '">' +
        '<span class="check" aria-checked="' + (on ? 'true' : 'false') + '">' + icon('check') + '</span><span class="wz-artist-name">' + esc(a.name) + '</span><span class="wz-artist-count">' + a.count + ' 首</span></button>';
    }).join('') + '</div>';
  }
  function wzToggleExcludeArtist(name) {
    const f = wz().filter;
    const i = f.excludeArtists.indexOf(name);
    if (i >= 0) f.excludeArtists.splice(i, 1); else f.excludeArtists.push(name);
    saveState();
    updateWizardSheetBody('wz-exclude-artist-body', wizardExcludeArtistSheetBodyHtml());
    const input = document.getElementById('wz-exclude-artist-search');
    if (input) { try { input.focus(); } catch (e) {} }
    haptic();
  }
  function wzTogglePeriod(id) {
    const f = wz().filter;
    const i = f.periods.indexOf(id);
    if (i >= 0) f.periods.splice(i, 1); else f.periods.push(id);
    saveState();
    render();
    haptic();
  }
  function wzClearAllFilter() {
    wz().filter = emptyFilter();
    saveState();
    render();
    showToast('已清空筛选条件');
    haptic();
  }

  // ── 开始整理向导：方案 ─────────────────────────────────
  function uniqueSchemeName(base, excludeIds) {
    const names = wz().schemes.filter(function (s) { return !excludeIds || !excludeIds.has(s.id); }).map(function (s) { return s.name; });
    if (names.indexOf(base) < 0) return base;
    for (let i = 2; i < 999; i++) {
      const n = base + ' ' + i;
      if (names.indexOf(n) < 0) return n;
    }
    return base + ' ' + Date.now();
  }
  function makeScheme(name, filter, source) {
    const target = { type: 'new', playlistId: '', playlistName: name };
    return { id: 'wz' + Date.now() + Math.floor(Math.random() * 9999), name: name, source: source || 'filter', filter: cloneFilter(filter), target: target };
  }
  function addSchemeFromFilter() {
    const w = wz();
    if (w.schemes.length >= 40) { showToast('最多添加 40 个方案'); return; }
    const rows = rowsForFilter(w.filter);
    if (!rows.length) { showToast('当前筛选没有命中歌曲，请先回到上一步调整条件'); return; }
    const name = uniqueSchemeName('歌单方案 ' + (w.schemes.length + 1));
    w.schemes.push(makeScheme(name, w.filter, 'filter'));
    saveState();
    render();
    showToast('已按当前筛选添加方案「' + name + '」');
    haptic();
  }
  function wizardApplyTemplate(kind) {
    const w = wz();
    const f = w.filter;
    const made = [];
    if (kind === 'big') {
      const rows = rowsForFilter(f);
      const present = [];
      rows.forEach(function (r) {
        const big = primaryLabel(r).big;
        if (big && big !== UNCLS_BIG && present.indexOf(big) < 0) present.push(big);
      });
      const ordered = state.taxonomy.map(function (b) { return b.name; }).filter(function (b) { return present.indexOf(b) >= 0; });
      if (!ordered.length) { showToast('当前筛选没有可拆分的大类歌曲'); return; }
      ordered.forEach(function (big) {
        if (w.schemes.length >= 40) return;
        const nf = cloneFilter(f);
        nf.bigs = [big];
        nf.smalls = [];
        if (!rowsForFilter(nf).length) return;
        const name = uniqueSchemeName(big);
        made.push(makeScheme(name, nf, 'big'));
        w.schemes.push(made[made.length - 1]);
      });
    } else if (kind === 'small') {
      const cats = [];
      f.smalls.forEach(function (s) { if (cats.indexOf(s) < 0) cats.push(s); });
      f.bigs.forEach(function (b) {
        const big = state.taxonomy.find(function (x) { return x.name === b; });
        (big && big.children || []).forEach(function (s) { if (cats.indexOf(s) < 0) cats.push(s); });
      });
      if (!cats.length) { showToast('请先在第 3 步选择至少一个大类或小类流派'); return; }
      cats.forEach(function (s) {
        if (w.schemes.length >= 40) return;
        const nf = cloneFilter(f);
        nf.bigs = [];
        nf.smalls = [s];
        const name = uniqueSchemeName(s);
        made.push(makeScheme(name, nf, 'small'));
        w.schemes.push(made[made.length - 1]);
      });
    } else if (kind === 'artist') {
      if (!f.artists.length) { showToast('请先在第 3 步选择至少一位歌手'); return; }
      f.artists.forEach(function (a) {
        if (w.schemes.length >= 40) return;
        const nf = cloneFilter(f);
        nf.artists = [a];
        const name = uniqueSchemeName(a);
        made.push(makeScheme(name, nf, 'artist'));
        w.schemes.push(made[made.length - 1]);
      });
    } else if (kind === 'period') {
      if (!f.periods.length) {
        const from = String(f.customFrom || ''), to = String(f.customTo || '');
        if (from || to) {
          if (w.schemes.length >= 40) return;
          const nf = cloneFilter(f);
          nf.periods = [];
          const name = uniqueSchemeName((from || '不限') + '–' + (to || '不限') + ' 年');
          w.schemes.push(makeScheme(name, nf, 'period'));
          saveState(); render(); showToast('已按自定义年份添加方案'); haptic();
        } else {
          showToast('请先在第 3 步选择至少一个时间段或填写年份范围');
        }
        return;
      }
      f.periods.forEach(function (id) {
        if (w.schemes.length >= 40) return;
        const p = periodRange(id);
        if (!p) return;
        const nf = cloneFilter(f);
        nf.periods = [id];
        nf.customFrom = ''; nf.customTo = '';
        const name = uniqueSchemeName(p.label);
        made.push(makeScheme(name, nf, 'period'));
        w.schemes.push(made[made.length - 1]);
      });
    }
    if (!made.length) return;
    saveState();
    render();
    showToast('已添加 ' + made.length + ' 个歌单方案');
    haptic();
  }
  function wizardCleanEmptySchemes() {
    const w = wz();
    const before = w.schemes.length;
    const removedIds = w.schemes.filter(function (sc) { return rowsForScheme(sc).length === 0; }).map(function (sc) { return sc.id; });
    w.schemes = w.schemes.filter(function (sc) { return rowsForScheme(sc).length > 0; });
    const removed = before - w.schemes.length;
    if (!removed) { showToast('没有空方案需要清理'); return; }
    wizardForgetResultForScheme(removedIds);
    saveState();
    render();
    showToast('已清理 ' + removed + ' 个空方案');
    haptic();
  }
  function wzRemoveScheme(id) {
    const w = wz();
    const i = w.schemes.findIndex(function (s) { return s.id === id; });
    if (i < 0) return;
    const name = w.schemes[i].name;
    w.schemes.splice(i, 1);
    wizardForgetResultForScheme([id]);
    saveState();
    render();
    showToast('已删除方案「' + name + '」');
    haptic();
  }
  // ── 第 4 步：合并分类方案（v0.4.7） ─────────────────────
  function wizardMergeReset() {
    ui.wizardMergeMode = false;
    ui.wizardMergeSel = new Set();
    ui.wizardMergeDraft = null;
  }
  function wizardMergeStart() {
    const w = wz();
    const ready = w.schemes.filter(schemeCanMerge).length;
    if (ready < 2) { showToast('至少需要 2 个有命中歌曲的方案才能合并'); return; }
    ui.wizardMergeMode = true;
    ui.wizardMergeSel = new Set();
    ui.wizardMergeDraft = null;
    render();
    window.scrollTo(0, 0);
    haptic();
  }
  function wizardMergeCancel() {
    wizardMergeReset();
    render();
    haptic();
  }
  function wizardMergeToggleScheme(id) {
    if (!ui.wizardMergeMode) return;
    const sc = wz().schemes.find(function (x) { return x.id === id; });
    if (!sc) return;
    if (!schemeCanMerge(sc)) { showToast('该方案没有可合并的歌曲或已设为跳过'); return; }
    if (ui.wizardMergeSel.has(id)) ui.wizardMergeSel.delete(id);
    else ui.wizardMergeSel.add(id);
    const scroller = qs('#wz-scheme-scroll');
    const top = scroller ? scroller.scrollTop : 0;
    render();
    const nextScroller = qs('#wz-scheme-scroll');
    if (nextScroller) nextScroller.scrollTop = top;
    updateWizardScrollbar();
    haptic();
  }
  function buildWizardMergeInfo(ids) {
    const w = wz();
    const idSet = new Set((ids || []).map(String));
    const schemes = w.schemes.filter(function (sc) { return idSet.has(sc.id) && schemeCanMerge(sc); });
    if (schemes.length < 2) return null;
    const filters = [];
    const from = [];
    schemes.forEach(function (sc) {
      if (schemeHasMerge(sc)) {
        sc.mergeFilters.forEach(function (f) { filters.push(cloneFilter(f)); });
        const sub = Array.isArray(sc.mergedFrom) && sc.mergedFrom.length ? sc.mergedFrom : [sc.name];
        sub.forEach(function (n) { from.push(String(n || '')); });
      } else {
        filters.push(cloneFilter(sc.filter));
        from.push(sc.name);
      }
    });
    const seen = new Set();
    const rows = [];
    let rawCount = 0;
    schemes.forEach(function (sc) {
      const rs = rowsForScheme(sc);
      rawCount += rs.length;
      rs.forEach(function (r) {
        if (seen.has(r.key)) return;
        seen.add(r.key);
        rows.push(r);
      });
    });
    const invalidCount = rows.filter(playlistAddBlockedSong).length;
    const validCount = rows.length - invalidCount;
    const names = schemes.map(function (sc) { return sc.name; });
    let defaultName = names.length === 2 ? (names[0] + ' + ' + names[1]) : (names[0] + ' 等 ' + names.length + ' 类');
    if (defaultName.length > 40) defaultName = defaultName.slice(0, 40);
    let sharedTarget = null;
    const firstTarget = schemes[0].target || { type: 'new' };
    if (firstTarget.type === 'existing' && schemes.every(function (sc) {
      return sc.target && sc.target.type === 'existing' && String(sc.target.playlistId) === String(firstTarget.playlistId);
    })) {
      const pl = state.playlists.find(function (p) { return String(p.id) === String(firstTarget.playlistId) && isEditablePlaylist(p); });
      if (pl) sharedTarget = { type: 'existing', playlistId: String(pl.id), playlistName: pl.name };
    }
    return {
      schemes: schemes,
      filters: filters,
      from: from,
      rows: rows,
      validCount: validCount,
      invalidCount: invalidCount,
      duplicateCount: Math.max(0, rawCount - rows.length),
      defaultName: defaultName,
      sharedTarget: sharedTarget
    };
  }
  function openWizardMergeSheet() {
    const w = wz();
    const ids = w.schemes.filter(function (sc) { return ui.wizardMergeSel.has(sc.id); }).map(function (sc) { return sc.id; });
    if (ids.length < 2) { showToast('请至少选择 2 个方案'); return; }
    const info = buildWizardMergeInfo(ids);
    if (!info) { showToast('所选方案中没有可合并的歌曲'); return; }
    ui.sheet = 'wz-merge';
    ui.wizardMergeDraft = { ids: info.schemes.map(function (sc) { return sc.id; }) };
    const dupLine = info.duplicateCount ? '已去重 ' + info.duplicateCount + ' 首重复歌曲' : '各方案歌曲无重复';
    const targetLine = info.sharedTarget
      ? '沿用已有歌单「' + esc(info.sharedTarget.playlistName) + '」'
      : '新建同名歌单（合并后可在卡片上点「目标歌单」改成已有歌单）';
    const sourceHtml = info.schemes.map(function (sc) {
      const rs = rowsForScheme(sc);
      const inv = rs.filter(playlistAddBlockedSong).length;
      const countText = inv ? ('有效 ' + (rs.length - inv) + ' · 失效 ' + inv) : (rs.length + ' 首');
      return '<div class="merge-source-item"><b>' + esc(sc.name) + '</b><span>' + countText + '</span></div>';
    }).join('');
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">合并分类方案</div><div class="sheet-sub">将 ' + info.schemes.length + ' 个方案合并为 1 个</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="merge-form">' +
        '<div class="merge-field-label">合并后方案名称</div>' +
        '<input class="prompt-input merge-name-input" id="wz-merge-name" type="text" maxlength="40" placeholder="输入合并后的方案名称" value="' + attr(info.defaultName) + '" autocomplete="off">' +
        '<div class="merge-preview-card"><div class="merge-preview-main"><b>命中 ' + info.rows.length + ' 首</b><span>有效 ' + info.validCount + ' · 失效 ' + info.invalidCount + '</span></div><div class="merge-preview-dup">' + dupLine + '</div></div>' +
        '<div class="merge-section-label">来源方案</div><div class="merge-source-list">' + sourceHtml + '</div>' +
        '<div class="merge-target-note"><b>目标歌单：</b>' + targetLine + '</div>' +
        '<div class="merge-warn">确认后会移除这 ' + info.schemes.length + ' 个原方案，只保留合并后的方案；实际歌单不会变动。</div>' +
        '<div class="merge-actions"><button class="btn btn-secondary" type="button" data-action="close-sheet"><span class="wiz-btn-label">取消</span></button><button class="btn btn-primary" type="button" data-action="wz-merge-confirm">确认合并</button></div>' +
      '</div></div></div>';
    syncBodyLock();
    haptic();
  }
  function wizardMergeConfirm() {
    const draft = ui.wizardMergeDraft;
    if (!draft) { closeSheet(); return; }
    const input = qs('#wz-merge-name');
    const rawName = input ? String(input.value || '').trim() : '';
    if (!rawName) { showToast('名称不能为空'); if (input) input.focus(); return; }
    if (rawName.length > 40) { showToast('名称最多 40 个字'); return; }
    const info = buildWizardMergeInfo(draft.ids);
    if (!info) { closeSheet(); showToast('请至少选择 2 个可合并的方案'); return; }
    const w = wz();
    const ids = new Set(info.schemes.map(function (sc) { return sc.id; }));
    const finalName = uniqueSchemeName(rawName, ids);
    const target = info.sharedTarget
      ? { type: 'existing', playlistId: String(info.sharedTarget.playlistId), playlistName: String(info.sharedTarget.playlistName) }
      : { type: 'new', playlistId: '', playlistName: finalName };
    const firstIdx = info.schemes.reduce(function (best, sc) {
      const idx = w.schemes.findIndex(function (x) { return x.id === sc.id; });
      return idx >= 0 && (best < 0 || idx < best) ? idx : best;
    }, -1);
    const merged = {
      id: 'wz' + Date.now() + Math.floor(Math.random() * 9999),
      name: finalName,
      source: 'merged',
      filter: cloneFilter(info.filters[0] || emptyFilter()),
      mergeFilters: info.filters.map(function (f) { return cloneFilter(f); }),
      mergedFrom: info.from.slice(),
      target: target
    };
    if (target.type === 'new') target.playlistName = finalName;
    const kept = w.schemes.filter(function (sc) { return !ids.has(sc.id); });
    kept.splice(Math.max(0, Math.min(firstIdx, kept.length)), 0, merged);
    w.schemes = kept;
    wizardForgetResultForScheme(info.schemes.map(function (sc) { return sc.id; }));
    const count = info.schemes.length;
    wizardMergeReset();
    closeSheet();
    saveState();
    render();
    showToast('已合并 ' + count + ' 个方案为「' + finalName + '」');
    haptic();
  }
  function openWizardRenameSheet(id) {
    const sc = wz().schemes.find(function (s) { return s.id === id; });
    if (!sc) return;
    openPrompt({
      title: '方案名称 / 新歌单名称',
      sub: '当前名称：' + sc.name,
      value: sc.name,
      placeholder: '输入方案名称',
      confirmText: '保存名称',
      hint: sc.target && sc.target.type === 'existing' ? '追加到已有歌单时不会改原歌单名，只改方案显示名称。' : '选择“新建歌单”时，会用这个名称创建新歌单。'
    }, function (name) {
      const cur = wz().schemes.find(function (s) { return s.id === id; });
      if (!cur) return;
      cur.name = name;
      if (cur.target && cur.target.type === 'new') cur.target.playlistName = name;
      saveState();
      render();
      showToast('已重命名为「' + name + '」');
      haptic();
    });
  }
  function openWizardTargetSheet(id) {
    const sc = wz().schemes.find(function (s) { return s.id === id; });
    if (!sc) return;
    ui.sheet = 'wz-target';
    ui.wizardTargetScheme = id;
    const t = sc.target || { type: 'new' };
    const editable = state.playlists.filter(isEditablePlaylist);
    const pname = pn();
    let items = '<button class="picker-item ' + (t.type === 'new' ? 'current' : '') + '" type="button" data-action="wz-set-target" data-type="new" data-id=""><span class="playlist-cover c1">' + icon('plus') + '</span><span class="picker-text"><span class="picker-name">新建歌单「' + esc(sc.name) + '」</span><span class="picker-sub">写入时在' + esc(pname) + '创建同名新歌单</span></span><span class="radio">' + icon('check') + '</span></button>';
    editable.forEach(function (pl, i) {
      const cur = t.type === 'existing' && String(t.playlistId) === String(pl.id);
      items += '<button class="picker-item ' + (cur ? 'current' : '') + ' ' + playlistCoverTone(pl) + '" type="button" data-action="wz-set-target" data-type="existing" data-id="' + attr(pl.id) + '"><span class="playlist-cover ' + playlistCoverTone(pl) + '">' + icon('note') + '</span><span class="picker-text"><span class="picker-name">' + esc(pl.name) + '</span><span class="picker-sub">已有歌单 · ' + Number(pl.count || 0) + ' 首 · 只追加不删除</span></span><span class="radio">' + icon('check') + '</span></button>';
    });
    const emptyNote = editable.length ? '' : '<div class="sheet-hint" style="margin:10px 4px 0">' + (ui.syncing ? '正在从' + esc(pname) + '同步歌单，同步完成后重新打开即可选择已有歌单。' : '当前账号没有可写入的自建歌单，写入时会新建同名歌单。') + '</div>';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择目标歌单</div><div class="sheet-sub">方案「' + esc(sc.name) + '」· ' + esc(schemeConditionSummary(sc)) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll"><div class="picker-list">' + items + '</div>' + emptyNote + '</div></div>';
    syncBodyLock();
  }
  function wzSetTarget(type, id) {
    const sc = wz().schemes.find(function (s) { return s.id === ui.wizardTargetScheme; });
    if (!sc) return;
    if (type === 'new') sc.target = { type: 'new', playlistId: '', playlistName: sc.name };
    else if (type === 'skip') sc.target = { type: 'skip', playlistId: '', playlistName: '' };
    else {
      const pl = state.playlists.find(function (p) { return String(p.id) === String(id) && isEditablePlaylist(p); });
      if (!pl) { showToast('该歌单不可写入'); return; }
      sc.target = { type: 'existing', playlistId: String(pl.id), playlistName: pl.name };
    }
    saveState();
    closeSheet();
    render();
    showToast('已设置目标：' + (sc.target.type === 'new' ? '新建歌单「' + sc.name + '」' : (sc.target.type === 'skip' ? '跳过' : '「' + sc.target.playlistName + '」')));
    haptic();
  }
  function evaluateScheme(scheme) {
    const rows = rowsForScheme(scheme);
    const invalidRows = rows.filter(playlistAddBlockedSong);
    const validRows = rows.filter(function (r) { return !playlistAddBlockedSong(r); });
    const t = scheme.target && typeof scheme.target === 'object' ? scheme.target : { type: 'new' };
    const out = { rows: rows, validRows: validRows, invalidRows: invalidRows, alreadyRows: [], willAddRows: [], status: 'empty', targetName: '', playlist: null };
    if (t.type === 'skip') { out.status = 'skipped'; out.targetName = '跳过（不写入）'; return out; }
    if (t.type === 'new') {
      const name = String(scheme.name || '').trim() || '新歌单';
      out.targetName = '新建歌单「' + name + '」';
      out.status = validRows.length ? 'ready' : (rows.length ? 'blocked' : 'empty');
      out.willAddRows = validRows.slice();
      return out;
    }
    const pl = state.playlists.find(function (p) { return String(p.id) === String(t.playlistId); });
    if (!pl || !isEditablePlaylist(pl)) { out.status = 'invalid'; out.targetName = '目标歌单已失效'; return out; }
    out.playlist = pl;
    out.targetName = '已有歌单「' + pl.name + '」';
    const inPl = new Set(pl.tracks || []);
    const plIds = new Set((pl.trackIds || []).map(String));
    const isAlready = function (r) { return inPl.has(r.key) || !!(r.songId && plIds.has(String(r.songId))); };
    out.alreadyRows = validRows.filter(isAlready);
    out.willAddRows = validRows.filter(function (r) { return !isAlready(r); });
    out.status = out.willAddRows.length ? 'ready' : (validRows.length ? 'already' : (rows.length ? 'blocked' : 'empty'));
    return out;
  }
  function wizardPreviewStats() {
    const w = wz();
    let willAdd = 0, already = 0, invalidSkipped = 0, skipped = 0, readyGroups = 0, totalGroups = w.schemes.length;
    w.schemes.forEach(function (sc) {
      const ev = evaluateScheme(sc);
      if (ev.status === 'skipped') { skipped += ev.rows.length; return; }
      invalidSkipped += (ev.invalidRows || []).length;
      if (ev.status === 'ready') { willAdd += ev.willAddRows.length; already += ev.alreadyRows.length; readyGroups++; }
      else if (ev.status === 'already') { already += ev.alreadyRows.length; }
      else if (ev.status === 'invalid') { skipped += ev.rows.length; }
      else if (ev.status === 'blocked') { /* 失效曲已在 invalidSkipped 中单列 */ }
      else if (ev.status !== 'empty') { skipped += ev.rows.length; }
    });
    return { willAdd: willAdd, already: already, invalidSkipped: invalidSkipped, skipped: skipped, readyGroups: readyGroups, totalGroups: totalGroups };
  }
  function wizardPlan() {
    const w = wz();
    const groups = [];
    w.schemes.forEach(function (sc) {
      const ev = evaluateScheme(sc);
      if (ev.status !== 'ready') return;
      const songs = ev.willAddRows.map(function (r) {
        return { songId: String(r.songId || ''), mid: String(r.mid || ''), songType: Number(r.songType || 0), title: r.title || '', artist: r.artist || '' };
      });
      if (!songs.length) return;
      const t = sc.target || { type: 'new' };
      if (t.type === 'new') {
        groups.push({ schemeId: sc.id, category: sc.name, playlistId: '', playlistName: sc.name, createName: sc.name, songs: songs });
      } else if (t.type === 'existing' && ev.playlist) {
        groups.push({ schemeId: sc.id, category: sc.name, playlistId: String(ev.playlist.id), playlistName: ev.playlist.name, createName: '', songs: songs });
      }
    });
    return { groups: groups };
  }

  // ── 开始整理向导：页面渲染 ─────────────────────────────
  function wizardSongRowHtml(row) {
    const tag = tagNames(row)[0] || UNCLS_SMALL;
    const tagTone = isUnclassified(row) ? 'warn' : 'primary ' + toneClassForBig(primaryLabel(row).big);
    const invalid = playlistAddBlockedSong(row);
    return '<div class="wz-song-row' + (invalid ? ' is-invalid' : '') + '"><div class="wz-song-info"><span class="wz-song-title">' + esc(row.title) + '</span><span class="wz-song-sub">' + esc(row.artist) + (row.year ? ' · ' + esc(String(row.year)) : '') + '</span></div><span class="wz-tags">' + (invalid ? '<span class="tag invalid-tag">失效</span>' : '') + '<span class="tag ' + tagTone + '">' + esc(tag) + '</span></span></div>';
  }
  function wizardStepsHtml() {
    const step = wz().step;
    let html = '<div class="wz-steps">';
    WIZARD_STEPS.forEach(function (label, i) {
      const cls = i < step ? 'done' : (i === step ? 'current' : '');
      html += '<button class="wz-step ' + cls + '" type="button" data-action="wz-goto" data-step="' + i + '" aria-label="第 ' + (i + 1) + ' 步 ' + label + '" title="' + label + '" ' + (i > step ? 'disabled' : '') + '><span class="wz-dot">' + (i < step ? icon('check') : (i + 1)) + '</span><span class="wz-step-label">' + label + '</span></button>';
      if (i < WIZARD_STEPS.length - 1) html += '<span class="wz-step-line ' + (i < step ? 'done' : '') + '"></span>';
    });
    html += '</div>';
    return html;
  }
  function wizardLoginStepHtml() {
    const isQq = state.activePlatform === 'qq';
    const pname = pn();
    const n = currentAccount();
    let card;
    if (n.loggedIn) {
      const nick = n.nickname || (isQq ? 'QQ 音乐账号' : '网易云用户');
      const initial = nick.trim().slice(0, 1) || (isQq ? 'Q' : '网');
      const idText = n.userId ? (isQq ? '账号 ' : 'UID ') : '';
      const subText = n.userId ? idText + n.userId : '已登录';
      card = '<div class="account-card"><div class="account-avatar">' + esc(initial) + '</div><div class="account-main"><div class="account-name">' + esc(nick) + '</div><div class="account-sub">' + esc(subText) + '</div></div><span class="account-badge">已登录</span></div>' +
        '<div class="wizard-actions-row account-actions"><button class="btn btn-secondary btn-sm" type="button" data-action="netease-login">切换账号</button><button class="btn btn-ghost btn-sm" type="button" data-action="wz-goto" data-step="1">去同步喜欢歌曲</button></div>';
    } else {
      const loginSub = '登录后同步喜欢和歌单。';
      card = '<div class="wizard-hero-card"><div class="wizard-hero-icon">' + icon(isQq ? 'note' : 'heart') + '</div><div class="wizard-hero-title">登录' + esc(pname) + '</div><div class="wizard-hero-sub">' + loginSub + '</div><button class="btn btn-primary btn-block" type="button" data-action="netease-login">登录' + esc(pname) + '</button></div>';
    }
    const platformCard = function (id, name, iconName, desc) {
      const on = (state.activePlatform === 'qq' ? 'qq' : 'netease') === id;
      const meta = platformMetaFor(id);
      const badge = on ? '当前平台' : (meta.loggedIn ? '已登录' : '未登录');
      return '<button class="wizard-platform-card ' + (on ? 'active' : '') + '" type="button" data-action="switch-platform" data-platform="' + id + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="wizard-platform-head"><span class="wizard-platform-name">' + icon(iconName) + ' ' + name + '</span><span class="wizard-platform-badge ' + (on ? '' : 'muted') + '">' + badge + '</span></span>' +
        '<span class="wizard-platform-sub">' + desc + '</span></button>';
    };
    // v0.5.1：首页账号仪表（喜欢歌曲 / 自建歌单 / 已分类 / 上次同步）
    let dashHtml = '';
    const c = counts();
    if (c.all > 0 || state.playlists.length > 0) {
      const editableCount = state.playlists.filter(isEditablePlaylist).length;
      const classified = c.all - c.unclassified;
      let syncMain = '—';
      let syncSub = '尚未同步';
      if (n.lastSyncAt) {
        try {
          const sd = new Date(n.lastSyncAt);
          const pp = function (x) { return String(x).padStart(2, '0'); };
          syncMain = (sd.getMonth() + 1) + '月' + sd.getDate() + '日';
          syncSub = pp(sd.getHours()) + ':' + pp(sd.getMinutes()) + ' 同步';
        } catch (e) {}
      }
      dashHtml = '<div class="home-dash" id="home-dash">' +
        '<div class="home-dash-head"><span>账号概览</span><span class="home-dash-tag">' + esc(pname) + '</span></div>' +
        '<div class="home-dash-grid">' +
          '<div class="hd-cell"><b>' + c.all + '</b><span>喜欢歌曲</span></div>' +
          '<div class="hd-cell"><b>' + editableCount + '</b><span>自建歌单</span></div>' +
          '<div class="hd-cell"><b>' + classified + '</b><span>已分类</span>' + (c.unclassified ? '<em class="warn">未分类 ' + c.unclassified + '</em>' : '') + '</div>' +
          '<div class="hd-cell"><b class="hd-date">' + esc(syncMain) + '</b><span>上次同步</span>' + (n.lastSyncAt ? '<em>' + esc(syncSub) + '</em>' : '') + '</div>' +
        '</div></div>';
    }
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 1 步 / 共 6 步</div><div class="wizard-step-title">登录音乐账号</div><div class="wizard-step-desc">选平台登录，同步喜欢和歌单。</div></div>' +
      dashHtml +
      '<div class="settings-card">' + card + '</div>' +
      platformCard('netease', '网易云音乐', 'heart', '扫码或手机号登录') +
      platformCard('qq', 'QQ 音乐', 'note', '手机 QQ 确认登录') +
    '</div>';
  }

  function wizardSyncStepHtml() {
    const total = state.likes.length;
    const uncls = state.likes.filter(isUnclassified).length;
    const manual = state.likes.filter(function (r) { return r.manual === true; }).length;
    const pname = platformName();
    const acc = currentAccount();
    const syncAt = acc && acc.lastSyncAt ? dateText(acc.lastSyncAt) : '尚未同步';
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 2 步 / 共 6 步</div><div class="wizard-step-title">同步我喜欢的音乐</div><div class="wizard-step-desc">同步喜欢和歌单，自动分类，不覆盖手动分类。</div></div>' +
      '<div class="wizard-stat-grid"><div class="wizard-stat"><b>' + total + '</b><span>喜欢歌曲</span></div><div class="wizard-stat"><b>' + (total - uncls) + '</b><span>已分类</span></div><div class="wizard-stat"><b>' + uncls + '</b><span>未分类</span></div></div>' +
      '<div class="settings-card"><div class="setting-block"><div class="setting-block-head"><div><div class="setting-title">' + esc(pname) + '账号数据</div><div class="setting-sub">上次同步：' + esc(syncAt) + ' · 手动分类 ' + manual + ' 首</div></div></div>' +
        '<button class="btn btn-primary btn-block" type="button" data-action="netease-sync">' + (total ? '重新同步喜欢与歌单' : '同步喜欢与歌单') + '</button></div></div>' +
    '</div>';
  }

  function wizardFilterStepHtml() {
    const f = wz().filter;
    const rows = rowsForFilter(f);
    const excludedCount = wizardExcludedCount(f, rows);
    const validCount = rows.filter(function (r) { return !playlistAddBlockedSong(r); }).length;
    const invalidCount = rows.length - validCount;
    const preview = rows.slice(0, 80).map(wizardSongRowHtml).join('');
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 3 步 / 共 6 步</div><div class="wizard-step-title">分类与筛选</div><div class="wizard-step-desc">按流派、歌手、时间筛选，可额外剔除指定歌手，不选即全部。</div></div>' +
      '<div class="settings-card wizard-filter-card">' +
        '<button class="setting-row" type="button" data-action="open-wizard-genre"><span class="setting-icon">' + icon('tag') + '</span><span class="setting-main"><span class="setting-title">流派（大类 / 小类）</span><span class="setting-sub">' + esc(wizardGenreSummary(f)) + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="open-wizard-artist"><span class="setting-icon">' + icon('note') + '</span><span class="setting-main"><span class="setting-title">歌手</span><span class="setting-sub">' + esc(wizardArtistSummary(f)) + '</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="setting-row" type="button" data-action="open-wizard-exclude-artist"><span class="setting-icon">' + icon('x') + '</span><span class="setting-main"><span class="setting-title">剔除歌手</span><span class="setting-sub">' + esc(wizardExcludedArtistSummary(f)) + '</span></span>' + icon('chevron-right') + '</button>' +
        '<div class="setting-block"><div class="setting-block-head"><div><div class="setting-title">上线时间</div><div class="setting-sub">' + esc(wizardPeriodSummary(f)) + '</div></div></div>' +
          '<div class="wz-period-chips">' + PERIODS.map(function (p) {
            const on = f.periods.indexOf(p.id) >= 0;
            return '<button class="wz-period-chip ' + (on ? 'active' : '') + '" type="button" data-action="wz-toggle-period" data-period="' + p.id + '">' + (on ? icon('check') : '') + esc(p.label) + '</button>';
          }).join('') + '</div>' +
          '<div class="wz-year-row"><input class="wz-year-input" id="wz-year-from" type="text" inputmode="numeric" maxlength="4" placeholder="起始年份" value="' + attr(f.customFrom) + '"><span>至</span><input class="wz-year-input" id="wz-year-to" type="text" inputmode="numeric" maxlength="4" placeholder="结束年份" value="' + attr(f.customTo) + '"><span>年</span></div>' +
        '</div>' +
      '</div>' +
      '<div class="wizard-result-head"><div class="wizard-result-title">命中 <b>' + rows.length + '</b> 首歌曲</div><button class="text-btn" type="button" data-action="wz-clear-filter">清空条件</button></div>' +
      '<div class="wizard-result-sub">' + esc(wizardFilterSummary(f)) + (excludedCount ? ' · 已剔除 ' + excludedCount + ' 首' : '') + (invalidCount ? ' · 有效 ' + validCount + ' 首 · 失效 ' + invalidCount + ' 首（仅本地归类，不写入歌单）' : '') + '</div>' +
      (rows.length ? '<div class="list-card wz-song-box wz-scroll-box"><div class="wz-step-scroll wz-song-scroll" id="wz-song-scroll">' + preview + '</div><div class="wz-step-scrollbar" id="wz-song-scrollbar" aria-hidden="true"><span id="wz-song-scroll-thumb"></span></div></div>' + (rows.length > 80 ? '<div class="settings-footer">仅显示前 80 首</div>' : '') : '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('search') + '</div><div class="empty-title">当前筛选没有命中歌曲</div><div class="empty-sub">放宽流派、歌手、剔除歌手或时间条件后再试。</div></div></div>') +
    '</div>';
  }
  function updateWizardScrollbar() {
    const boxes = document.querySelectorAll('.wz-scroll-box');
    boxes.forEach(function (boxEl) {
      const scroller = boxEl.querySelector('.wz-step-scroll');
      const bar = boxEl.querySelector('.wz-step-scrollbar');
      const thumb = bar ? bar.querySelector('span') : null;
      if (!scroller || !bar || !thumb) return;
      bar.style.display = 'block';
      const sh = scroller.scrollHeight;
      const ch = scroller.clientHeight;
      const maxScroll = sh - ch;
      const trackH = bar.clientHeight;
      if (maxScroll <= 1 || trackH <= 0) { bar.style.display = 'none'; return; }
      const pad = 2;
      const usable = Math.max(0, trackH - pad * 2);
      const th = Math.min(usable, Math.max(28, Math.round(usable * ch / sh)));
      const top = pad + Math.round(Math.max(0, usable - th) * Math.max(0, Math.min(1, scroller.scrollTop / maxScroll)));
      thumb.style.height = th + 'px';
      thumb.style.transform = 'translateY(' + top + 'px)';
    });
  }
  const wizardScrollDrag = { active: null };
  function startWizardScrollDrag(bar, e) {
    if (e.button != null && e.button !== 0) return;
    const boxEl = bar.closest('.wz-scroll-box');
    const scroller = boxEl ? boxEl.querySelector('.wz-step-scroll') : null;
    const thumb = bar.querySelector('span');
    if (!scroller || !thumb) return;
    const sh = scroller.scrollHeight;
    const ch = scroller.clientHeight;
    const maxScroll = sh - ch;
    const trackH = bar.clientHeight;
    const pad = 2;
    const usable = Math.max(0, trackH - pad * 2);
    if (maxScroll <= 1 || trackH <= 0 || usable <= 0) return;
    const thumbH = Math.min(usable, Math.max(28, Math.round(usable * ch / sh)));
    const maxY = Math.max(0, usable - thumbH);
    const ratio = Math.max(0, Math.min(1, scroller.scrollTop / maxScroll));
    const barTop = bar.getBoundingClientRect().top;
    const thumbTop = pad + ratio * maxY;
    const onThumb = e.clientY >= barTop + thumbTop - 6 && e.clientY <= barTop + thumbTop + thumbH + 6;
    const grab = onThumb ? Math.max(0, Math.min(thumbH, e.clientY - (barTop + thumbTop))) : thumbH / 2;
    e.preventDefault();
    wizardScrollDrag.active = {
      pointerId: e.pointerId, bar: bar, thumb: thumb, scroller: scroller,
      pad: pad, usable: usable, thumbH: thumbH, maxY: maxY, maxScroll: maxScroll, grab: grab
    };
    bar.classList.add('dragging');
    try { bar.setPointerCapture(e.pointerId); } catch (err) {}
    if (!onThumb) dragWizardScrollToClientY(e.clientY);
  }
  function dragWizardScrollToClientY(clientY) {
    const d = wizardScrollDrag.active;
    if (!d) return;
    const barTop = d.bar.getBoundingClientRect().top;
    const y = Math.max(0, Math.min(d.maxY, clientY - barTop - d.pad - d.grab));
    const target = d.maxY > 0 ? (y / d.maxY) * d.maxScroll : 0;
    d.scroller.scrollTop = target;
    d.thumb.style.height = d.thumbH + 'px';
    d.thumb.style.transform = 'translateY(' + (d.pad + y).toFixed(1) + 'px)';
  }
  function moveWizardScrollDrag(e) {
    const d = wizardScrollDrag.active;
    if (!d || e.pointerId !== d.pointerId) return;
    e.preventDefault();
    dragWizardScrollToClientY(e.clientY);
  }
  function endWizardScrollDrag(e) {
    const d = wizardScrollDrag.active;
    if (!d || (e && e.pointerId !== d.pointerId)) return;
    try { d.bar.releasePointerCapture(d.pointerId); } catch (err) {}
    wizardScrollDrag.active = null;
    d.bar.classList.remove('dragging');
    updateWizardScrollbar();
  }
  function schemeDetailText(ev) {
    if (ev.status === 'ready') {
      const bits = ['将新增 ' + ev.willAddRows.length + ' 首'];
      if (ev.alreadyRows.length) bits.push('已在歌单 ' + ev.alreadyRows.length + ' 首');
      if (ev.invalidRows.length) bits.push('失效跳过 ' + ev.invalidRows.length + ' 首');
      return bits.join(' · ');
    }
    if (ev.status === 'already') return '这 ' + ev.alreadyRows.length + ' 首已经全部在目标歌单里' + (ev.invalidRows.length ? ' · 失效跳过 ' + ev.invalidRows.length + ' 首' : '');
    if (ev.status === 'empty') return '筛选条件没有命中歌曲，写入时会忽略';
    if (ev.status === 'invalid') return '原目标歌单已不存在，请重新选择';
    if (ev.status === 'blocked') return '命中 ' + ev.rows.length + ' 首均已失效，仅本地归类，不会写入';
    return '预览时跳过这 ' + ev.rows.length + ' 首';
  }
  function wizardSchemeCardHtml(sc, idx) {
    const ev = evaluateScheme(sc);
    const statusText = { ready: '可写入', already: '已全部在歌单', empty: '无命中歌曲', invalid: '目标失效', skipped: '已跳过', blocked: '仅含失效曲' };
    const detail = schemeDetailText(ev);
    const t = sc.target || { type: 'new' };
    const schemeTone = toneClassForSmall(sc.name);
    const coverCls = t.type === 'skip' ? 'skip' : (t.type === 'existing' && ev.playlist ? playlistCoverTone(ev.playlist) : schemeTone);
    const coverIcon = t.type === 'skip' ? 'x' : (t.type === 'existing' ? 'note' : 'plus');
    return '<div class="scheme-card ' + schemeTone + '">' +
      '<div class="scheme-head"><span class="scheme-index">' + (idx + 1) + '</span><button class="scheme-name-btn" type="button" data-action="wz-rename-scheme" data-id="' + attr(sc.id) + '"><span class="scheme-name-text">' + esc(sc.name) + '</span><span class="scheme-rename-chip">' + icon('pencil', 'scheme-pencil') + '改名</span></button><span class="status-pill ' + ev.status + '">' + statusText[ev.status] + '</span><button class="scheme-del" type="button" data-action="wz-remove-scheme" data-id="' + attr(sc.id) + '" aria-label="删除方案">' + icon('trash') + '</button></div>' +
      '<div class="scheme-cond">' + icon('filter') + '<span>' + esc(schemeConditionSummary(sc)) + ' · 命中 ' + ev.rows.length + ' 首' + (ev.invalidRows.length ? '（有效 ' + ev.validRows.length + ' · 失效 ' + ev.invalidRows.length + '）' : '') + '</span></div>' +
      '<button class="select-field scheme-target" type="button" data-action="wz-target" data-id="' + attr(sc.id) + '"><span class="playlist-cover ' + coverCls + '">' + icon(coverIcon) + '</span><span class="select-text"><span class="select-label">目标歌单</span><span class="select-value">' + esc(ev.targetName) + '</span></span>' + icon('chevron-right') + '</button>' +
      '<div class="scheme-detail ' + (ev.status === 'ready' ? '' : (ev.status === 'invalid' ? 'danger' : 'muted')) + '">' + esc(detail) + '</div>' +
    '</div>';
  }
  function wizardMergeCardHtml(sc, idx) {
    const ev = evaluateScheme(sc);
    const statusText = { ready: '可写入', already: '已全部在歌单', empty: '无命中歌曲', invalid: '目标失效', skipped: '已跳过', blocked: '仅含失效曲' };
    const selectable = schemeCanMerge(sc);
    const selected = ui.wizardMergeSel.has(sc.id);
    const tone = toneClassForSmall(sc.name);
    const detail = schemeDetailText(ev);
    const detailCls = ev.status === 'ready' ? '' : (ev.status === 'invalid' ? 'danger' : 'muted');
    return '<button class="scheme-card wz-merge-card ' + tone + (selected ? ' selected' : '') + '" type="button" data-action="wz-merge-toggle-scheme" data-id="' + attr(sc.id) + '" aria-pressed="' + (selected ? 'true' : 'false') + '"' + (selectable ? '' : ' disabled') + '>' +
      '<span class="wz-merge-check">' + (selected ? icon('check') : '') + '</span>' +
      '<span class="wz-merge-main">' +
        '<span class="wz-merge-title-row"><span class="scheme-index">' + (idx + 1) + '</span><span class="wz-merge-name">' + esc(sc.name) + '</span><span class="status-pill ' + ev.status + '">' + statusText[ev.status] + '</span></span>' +
        '<span class="scheme-cond">' + icon('filter') + '<span>' + esc(schemeConditionSummary(sc)) + ' · 命中 ' + ev.rows.length + ' 首' + (ev.invalidRows.length ? '（有效 ' + ev.validRows.length + ' · 失效 ' + ev.invalidRows.length + '）' : '') + '</span></span>' +
        '<span class="scheme-detail ' + detailCls + '">' + esc(detail) + '</span>' +
        '<span class="wz-merge-target">' + icon('note') + '<span>' + esc(ev.targetName) + '</span></span>' +
      '</span>' +
    '</button>';
  }
  function wizardSchemeStepHtml() {
    const w = wz();
    const mergeMode = ui.wizardMergeMode;
    const emptyCount = w.schemes.filter(function (sc) { return rowsForScheme(sc).length === 0; }).length;
    const selectableCount = w.schemes.filter(schemeCanMerge).length;
    const rowsHtml = w.schemes.length
      ? '<div class="wz-scroll-box wz-scheme-box"><div class="wz-step-scroll wz-scheme-scroll" id="wz-scheme-scroll"><div class="scheme-list">' + w.schemes.map(function (sc, i) { return mergeMode ? wizardMergeCardHtml(sc, i) : wizardSchemeCardHtml(sc, i); }).join('') + '</div></div><div class="wz-step-scrollbar" aria-hidden="true"><span></span></div></div>'
      : '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('playlist') + '</div><div class="empty-title">还没有歌单方案</div><div class="empty-sub">添加方案或使用快捷模板。</div></div></div>';
    const headActions = (mergeMode ? '' : (emptyCount ? '<button class="text-btn" type="button" data-action="wz-clean-empty">清理空方案（' + emptyCount + '）</button>' : '')) +
      (!mergeMode && selectableCount >= 2 ? '<button class="text-btn wz-merge-entry" type="button" data-action="wz-merge-start">合并分类</button>' : '') +
      (mergeMode ? '<button class="text-btn wz-merge-entry active" type="button" data-action="wz-merge-cancel">退出合并</button>' : '');
    const templateCard = mergeMode ? '' : '<div class="settings-card wizard-template-card"><div class="setting-block"><div class="setting-block-head"><div><div class="setting-title">快捷模板</div></div></div>' +
        '<div class="wizard-template-grid">' +
          '<button class="wizard-template" type="button" data-action="wz-template" data-kind="big"><span class="wz-tpl-icon">' + icon('playlist') + '</span><span class="wz-tpl-name">按大类拆分</span></button>' +
          '<button class="wizard-template" type="button" data-action="wz-template" data-kind="small"><span class="wz-tpl-icon">' + icon('tag') + '</span><span class="wz-tpl-name">按小类拆分</span></button>' +
          '<button class="wizard-template" type="button" data-action="wz-template" data-kind="artist"><span class="wz-tpl-icon">' + icon('note') + '</span><span class="wz-tpl-name">按歌手拆分</span></button>' +
          '<button class="wizard-template" type="button" data-action="wz-template" data-kind="period"><span class="wz-tpl-icon">' + icon('clock') + '</span><span class="wz-tpl-name">按时间段拆分</span></button>' +
        '</div>' +
        '<button class="btn btn-secondary btn-block" type="button" data-action="wz-add-scheme">' + icon('plus') + ' 按当前筛选添加方案</button>' +
      '</div></div>';
    const mergeHint = mergeMode
      ? '<div class="wz-merge-hint">' + icon('check-circle') + '<span>勾选 2 个及以上方案合并。</span></div>'
      : '';
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 4 步 / 共 6 步</div><div class="wizard-step-title">歌单方案与命名</div><div class="wizard-step-desc">' + (mergeMode ? '选择要合并的方案。' : '选目标歌单或新建，点「改名」修改方案名。') + '</div></div>' +
      templateCard + mergeHint +
      '<div class="wizard-result-head"><div class="wizard-result-title">我的方案 <b>' + w.schemes.length + '</b> 个</div>' + (headActions ? '<div class="wizard-head-actions">' + headActions + '</div>' : '') + '</div>' +
      rowsHtml +
    '</div>';
  }
  function wizardPreviewCardHtml(sc, idx) {
    const ev = evaluateScheme(sc);
    const statusText = { ready: '可写入', already: '已全部在歌单', empty: '无命中歌曲', invalid: '目标失效', skipped: '已跳过', blocked: '仅含失效曲' };
    let inner = '';
    function invalidListHtml(rows) {
      if (!rows || !rows.length) return '';
      return '<div class="preview-songs invalid-songs"><b>失效跳过：</b>' + rows.slice(0, 8).map(function (r) { return esc(r.title); }).join('、') + (rows.length > 8 ? ' 等 ' + rows.length + ' 首' : '') + '</div>';
    }
    if (ev.status === 'ready') {
      const bits = ['将新增 ' + ev.willAddRows.length + ' 首'];
      if (ev.alreadyRows.length) bits.push('已在歌单 ' + ev.alreadyRows.length + ' 首');
      if (ev.invalidRows.length) bits.push('失效跳过 ' + ev.invalidRows.length + ' 首');
      inner += '<div class="preview-counts">' + bits.join(' · ') + '</div>';
      inner += '<div class="preview-songs add"><b>新增：</b>' + ev.willAddRows.slice(0, 12).map(function (r) { return esc(r.title); }).join('、') + (ev.willAddRows.length > 12 ? ' 等 ' + ev.willAddRows.length + ' 首' : '') + '</div>';
      inner += invalidListHtml(ev.invalidRows);
    } else if (ev.status === 'already') {
      const bits = ['已在歌单 ' + ev.alreadyRows.length + ' 首'];
      if (ev.invalidRows.length) bits.push('失效跳过 ' + ev.invalidRows.length + ' 首');
      inner += '<div class="preview-counts">' + bits.join(' · ') + '</div>';
      inner += invalidListHtml(ev.invalidRows);
    } else if (ev.status === 'blocked') {
      inner += '<div class="preview-empty-note">命中 ' + ev.rows.length + ' 首均已失效（QQ 音乐不可用），仅本地归类，不会写入任何歌单。</div>';
    } else if (ev.status === 'skipped') {
      inner += '<div class="preview-empty-note">已设为跳过，这 ' + ev.rows.length + ' 首不会写入任何歌单。</div>';
    } else if (ev.status === 'invalid') {
      inner += '<div class="preview-empty-note danger">原目标歌单已失效，请返回上一步重新选择。</div>';
    } else {
      inner += '<div class="preview-empty-note">当前条件没有命中歌曲，写入时会忽略。</div>';
    }
    return '<div class="preview-card ' + toneClassForSmall(sc.name) + '"><div class="preview-card-head"><div><div class="preview-cat-name">' + (idx + 1) + '. ' + esc(sc.name) + '</div><div class="preview-target">' + esc(ev.targetName) + '</div></div><span class="status-pill ' + ev.status + '">' + statusText[ev.status] + '</span></div>' + inner + '</div>';
  }
  function wizardPreviewStepHtml() {
    const w = wz();
    const st = wizardPreviewStats();
    let body;
    if (!w.schemes.length) {
      body = '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('playlist') + '</div><div class="empty-title">还没有歌单方案</div><div class="empty-sub">请先回到上一步添加方案。</div></div></div>';
    } else {
      body = '<div class="wz-scroll-box wz-preview-box"><div class="wz-step-scroll wz-preview-scroll" id="wz-preview-scroll"><div class="preview-cards">' + w.schemes.map(wizardPreviewCardHtml).join('') + '</div></div><div class="wz-step-scrollbar" aria-hidden="true"><span></span></div></div>';
    }
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 5 步 / 共 6 步</div><div class="wizard-step-title">预览与同步</div><div class="wizard-step-desc">确认后写入，只追加不删除。</div></div>' +
      '<div class="preview-hero"><div class="preview-hero-top"><span class="preview-hero-label">同步方案摘要</span><span class="offline-pill">' + esc(pn()) + '写入</span></div><div class="preview-stats four"><div class="pstat will"><b>' + st.willAdd + '</b><span>将新增</span></div><div class="pstat already"><b>' + st.already + '</b><span>已在歌单</span></div><div class="pstat skip"><b>' + st.invalidSkipped + '</b><span>失效跳过</span></div><div class="pstat skip muted"><b>' + st.skipped + '</b><span>其他跳过</span></div></div></div>' +
      body +
    '</div>';
  }
  // v0.5.0：删除方案 / 歌单后清空指向它们的写入结果与核对结果，避免第 6 步继续显示已经不在的歌单
  function wizardForgetResultForScheme(ids) {
    const w = state.wizard;
    if (!w || !w.lastResult) return;
    const set = new Set((ids || []).map(String));
    const groups = Array.isArray(w.lastResult.groups) ? w.lastResult.groups : [];
    if (!groups.some(function (g) { return set.has(String(g.schemeId || '')); })) return;
    w.lastResult = null;
    w.lastVerify = null;
  }
  function wizardForgetResultForPlaylist(pid) {
    const w = state.wizard;
    if (!w || !w.lastResult) return;
    const groups = Array.isArray(w.lastResult.groups) ? w.lastResult.groups : [];
    if (!groups.some(function (g) { return String(g.playlistId || '') === String(pid); })) return;
    w.lastResult = null;
    w.lastVerify = null;
  }
  function wizardVerifyTargetsAlive(res) {
    const groups = (res && res.groups) || [];
    return groups.some(function (g) { return state.playlists.some(function (p) { return String(p.id) === String(g.playlistId); }); });
  }
  function wizardVerifyStepHtml() {
    const w = wz();
    const res = w.lastResult;
    const ver = w.lastVerify;
    if (!res) {
      return '<div class="wizard-step-body"><div class="wizard-step-head"><div class="wizard-step-kicker">第 6 步 / 共 6 步</div><div class="wizard-step-title">核对与维护</div></div>' +
        '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('check-circle') + '</div><div class="empty-title">还没有写入记录</div><div class="empty-sub">回到上一步开始写入后，可以在这里从' + esc(pn()) + '核对写入结果。</div></div></div></div>';
    }
    const resGroups = Array.isArray(res.groups) ? res.groups : [];
    if (resGroups.length && !wizardVerifyTargetsAlive(res)) {
      return '<div class="wizard-step-body"><div class="wizard-step-head"><div class="wizard-step-kicker">第 6 步 / 共 6 步</div><div class="wizard-step-title">核对与维护</div></div>' +
        '<div class="list-card"><div class="empty-state"><div class="empty-icon">' + icon('alert') + '</div><div class="empty-title">目标歌单已删除</div><div class="empty-sub">上次写入记录对应的歌单已经不在歌单列表里了，请回到第 5 步重新写入。</div><button class="btn btn-primary" type="button" data-action="wz-goto" data-step="4" style="margin-top:14px">回到第 5 步</button></div></div></div>';
    }
    let statusIcon = 'check-circle', statusCls = '', statusTitle = '上次写入完成';
    if (res.riskBlocked) { statusIcon = 'alert'; statusCls = 'danger'; statusTitle = '上次写入因风控中止'; }
    else if (res.cancelled) { statusIcon = 'alert'; statusCls = 'warn'; statusTitle = '上次写入已停止'; }
    else if ((res.totalFailed || 0) > 0) { statusIcon = 'alert'; statusCls = 'warn'; statusTitle = '上次写入完成，但有失败'; }
    let missingTotal = 0;
    if (ver) {
      (ver.groups || []).forEach(function (vg) {
        const gpl = state.playlists.find(function (p) { return String(p.id) === String(vg.playlistId); });
        if (!vg.deleted && gpl && vg.missing && vg.missing.length) missingTotal += vg.missing.length;
      });
    }
    let groupsHtml = '';
    (res.groups || []).forEach(function (g) {
      const created = g.created ? '<span class="created-badge">新建</span>' : '';
      const gpl = state.playlists.find(function (p) { return String(p.id) === String(g.playlistId); });
      groupsHtml += '<div class="verify-group"><div class="verify-group-head"><div class="verify-group-name">' + esc(g.category || g.playlistName) + ' <span>→ ' + esc(g.playlistName) + '</span>' + created + '</div><span class="verify-group-stat">成功 ' + (g.ok || 0) + ' / 提交 ' + (g.submitted || 0) + '</span></div>';
      if (!gpl) {
        groupsHtml += '<div class="verify-check warn">' + icon('alert') + '目标歌单已删除，无法核对</div>';
      } else if (ver) {
        const vg = (ver.groups || []).find(function (x) { return String(x.schemeId || '') === String(g.schemeId || '') || (x.playlistId === g.playlistId && x.category === g.category); });
        if (vg) {
          if (vg.deleted) {
            groupsHtml += '<div class="verify-check warn">' + icon('alert') + '目标歌单已删除，无法核对</div>';
          } else {
            const miss = vg.missing && vg.missing.length ? '<div class="verify-missing">未在歌单中找到：' + vg.missing.slice(0, 20).map(esc).join('、') + (vg.missing.length > 20 ? ' 等 ' + vg.missing.length + ' 首' : '') + '</div>' : '';
            groupsHtml += '<div class="verify-check ' + (vg.present === vg.total ? 'ok' : 'warn') + '">' + icon(vg.present === vg.total ? 'check-circle' : 'alert') + esc(platformName()) + '核对：' + vg.present + ' / ' + vg.total + ' 首已在歌单' + miss + '</div>';
          }
        }
      }
      groupsHtml += '</div>';
    });
    return '<div class="wizard-step-body">' +
      '<div class="wizard-step-head"><div class="wizard-step-kicker">第 6 步 / 共 6 步</div><div class="wizard-step-title">核对与维护</div><div class="wizard-step-desc">核对是否写入成功。</div></div>' +
      '<div class="settings-card"><div class="write-result compact"><div class="write-result-icon ' + statusCls + '">' + icon(statusIcon) + '</div><div class="write-result-title">' + esc(statusTitle) + '</div><div class="write-result-sub">' + esc(dateText(res.at || Date.now())) + ' · 点击下方按钮可重新从' + esc(pn()) + '核对</div>' +
        '<div class="write-result-stats four"><div class="rstat"><b>' + (res.totalOk || 0) + '</b><span>成功新增</span></div><div class="rstat"><b>' + (res.totalSkippedInvalid || 0) + '</b><span>跳过失效</span></div><div class="rstat"><b>' + (res.totalFailed || 0) + '</b><span>失败</span></div><div class="rstat"><b>' + (res.totalSubmitted || 0) + '</b><span>已提交</span></div></div></div>' +
        (ver ? '<div class="verify-summary">最近核对：' + dateText(ver.at) + ' · ' + (ver.totalPresent || 0) + ' / ' + (ver.totalSongs || 0) + ' 首已确认在歌单中</div>' : '') +
        '<div class="verify-groups">' + (groupsHtml || '<div class="sheet-hint" style="padding:8px 2px">本次写入没有生成歌单明细。</div>') + '</div>' +
        (missingTotal ? '<div class="verify-fix-bar" id="verify-fix-bar"><div class="verify-fix-text"><b>核对发现 ' + missingTotal + ' 首缺失</b><span>可能因风控或网络中断没有写进去，可只把这些缺失歌曲补写到对应歌单。</span></div><button class="btn btn-primary btn-sm" type="button" data-action="wz-fix-missing">补写缺失（' + missingTotal + '）</button></div>' : '') +
        '<button class="btn btn-primary btn-block" type="button" data-action="wz-verify">从' + esc(pn()) + '重新核对</button>' +
      '</div>' +
    '</div>';
  }
  function renderWizardHtml() {
    const w = wz();
    const step = Math.max(0, Math.min(5, w.step));
    let body = '';
    if (step === 0) body = wizardLoginStepHtml();
    else if (step === 1) body = wizardSyncStepHtml();
    else if (step === 2) body = wizardFilterStepHtml();
    else if (step === 3) body = wizardSchemeStepHtml();
    else if (step === 4) body = wizardPreviewStepHtml();
    else body = wizardVerifyStepHtml();
    let footer = '';
    if (step < 4) {
      if (step === 3 && ui.wizardMergeMode) {
        const n = ui.wizardMergeSel.size;
        footer = '<div class="wizard-footer wz-merge-footer"><button class="btn btn-secondary" type="button" data-action="wz-merge-cancel"><span class="wiz-btn-label">取消</span></button><button class="btn btn-primary" type="button" data-action="wz-merge-open"' + (n >= 2 ? '' : ' disabled') + '><span class="wiz-btn-label">合并分类（' + n + '）</span></button></div>';
      } else {
        footer = '<div class="wizard-footer"><button class="btn btn-secondary" type="button" data-action="wz-back" ' + (step === 0 ? 'disabled' : '') + '><span class="wiz-btn-label">上一步</span></button><button class="btn btn-primary" type="button" data-action="wz-next"><span class="wiz-btn-label">下一步</span></button></div>';
      }
    } else if (step === 4) {
      const st = wizardPreviewStats();
      footer = '<div class="wizard-footer"><button class="btn btn-secondary" type="button" data-action="wz-back"><span class="wiz-btn-label">上一步</span></button><button class="btn btn-primary" type="button" data-action="wz-write" ' + (st.willAdd > 0 && st.readyGroups > 0 ? '' : 'disabled') + '><span class="wiz-btn-label">' + (st.willAdd > 0 ? '写入（' + st.willAdd + ' 首）' : '暂无可写入') + '</span></button></div>';
    } else {
      footer = '<div class="wizard-footer"><button class="btn btn-secondary" type="button" data-action="wz-back"><span class="wiz-btn-label">上一步</span></button><button class="btn btn-primary" type="button" data-action="wz-verify"><span class="wiz-btn-label">从' + esc(pn()) + '核对</span></button></div>';
    }
    return '<div class="page wizard-page">' +
      '<h1 class="page-title">开始整理</h1>' +
      wizardStepsHtml() +
      body + footer +
    '</div>';
  }
  function wizardNext() {
    const w = wz();
    const step = w.step;
    if (ui.wizardMergeMode) wizardMergeReset();
    if (step === 0) {
      if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    } else if (step === 1) {
      if (!state.likes.length) { showToast('请先同步我喜欢的音乐'); return; }
    } else if (step === 2) {
      if (!rowsForFilter(w.filter).length) { showToast('当前筛选没有命中歌曲，请调整条件'); return; }
      if (!w.schemes.length) {
        const name = uniqueSchemeName('歌单方案 1');
        w.schemes.push(makeScheme(name, w.filter, 'filter'));
      }
    } else if (step === 3) {
      if (!w.schemes.length) { showToast('请至少添加一个歌单方案'); return; }
      const active = w.schemes.filter(function (sc) { return sc.target && sc.target.type !== 'skip' && rowsForScheme(sc).length > 0; });
      if (!active.length) { showToast('没有可写入的方案，请添加方案或重新选择目标歌单'); return; }
      for (let i = 0; i < active.length; i++) {
        const sc = active[i];
        if (sc.target.type === 'new') {
          if (!String(sc.name || '').trim()) { showToast('方案名称不能为空'); return; }
          const dup = active.find(function (x, j) { return j !== i && x.target.type === 'new' && x.name === sc.name; });
          if (dup) { showToast('新建歌单名称重复：「' + sc.name + '」，请改名后再继续'); return; }
        } else if (sc.target.type === 'existing') {
          const pl = state.playlists.find(function (p) { return String(p.id) === String(sc.target.playlistId); });
          if (!pl || !isEditablePlaylist(pl)) { showToast('方案「' + sc.name + '」的目标歌单已失效，请重新选择'); return; }
        }
      }
    }
    w.step = Math.min(5, step + 1);
    saveState();
    render();
    window.scrollTo(0, 0);
    haptic();
  }
  function wizardBack() {
    const w = wz();
    if (w.step <= 0) return;
    if (ui.wizardMergeMode) wizardMergeReset();
    w.step = Math.max(0, w.step - 1);
    saveState();
    render();
    window.scrollTo(0, 0);
    haptic();
  }
  function wizardGoto(step) {
    const w = wz();
    const target = parseInt(step, 10);
    if (!isFinite(target) || target < 0 || target > 5) return;
    if (target === w.step && ui.wizardMergeMode) { wizardMergeCancel(); return; }
    if (target === w.step + 1) { wizardNext(); return; }
    if (target >= w.step) return;
    if (ui.wizardMergeMode) wizardMergeReset();
    w.step = target;
    saveState();
    render();
    window.scrollTo(0, 0);
    haptic();
  }
  function requestWizardWrite() {
    if (ui.writing) return;
    const w = wz();
    const plan = wizardPlan();
    if (!plan || !plan.groups.length) { showToast('没有可写入的新增歌曲'); return; }
    if (!isLoggedIn()) { showToast('请先在第 1 步登录' + pn()); return; }
    const isQq = state.activePlatform === 'qq';
    const writeMethod = isQq ? 'writeQqPlan' : 'writeNeteasePlan';
    if (!bridge || typeof bridge[writeMethod] !== 'function') { showToast('当前环境不支持写入歌单'); return; }
    const total = plan.groups.reduce(function (n, g) { return n + g.songs.length; }, 0);
    const lines = plan.groups.slice(0, 8).map(function (g) {
      return g.category + ' → ' + (g.createName ? '新建「' + g.createName + '」' : '已有「' + g.playlistName + '」') + '：' + g.songs.length + ' 首';
    });
    let detailText = lines.join('\n');
    if (plan.groups.length > 8) detailText += '\n…… 另有 ' + (plan.groups.length - 8) + ' 个方案';
    const batchNote = isQq
      ? '每批最多 50 首、间隔约 1 秒；可随时停止；QQ 音乐接口不支持重命名歌单或清空整个歌单。'
      : '每批最多 20 首、间隔约 2–3 秒；可随时停止，触发网易云风控会立即中止当前写入，稍后可直接重试。';
    const skippedLocal = w.schemes.reduce(function (n, sc) { return n + (evaluateScheme(sc).invalidRows || []).length; }, 0);
    openConfirm({
      title: '确认写入' + pn() + '歌单？',
      sub: total + ' 首 · ' + plan.groups.length + ' 个方案',
      message: '只追加不删除，不会移除目标歌单里已有的任何歌曲；已在歌单里的歌曲不会重复提交。\n\n' + detailText + (skippedLocal ? '\n\n另有 ' + skippedLocal + ' 首失效曲仅本地归类，不会提交给' + pn() + '。' : '') + '\n\n新建歌单会先在账号里创建同名歌单再写入。' + batchNote,
      confirmText: '开始写入',
      cancelText: '取消'
    }, function () {
      w.lastResult = null;
      w.lastVerify = null;
      saveState();
      startNeteaseWrite(plan, { kind: 'wizard', plan: plan });
    });
  }
  function verifyWizard() {
    const w = wz();
    if (!w.lastResult) { showToast('还没有可核对的写入记录'); return; }
    if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    if ((w.lastResult.groups || []).length && !wizardVerifyTargetsAlive(w.lastResult)) { showToast('目标歌单已删除，请重新写入'); return; }
    startNeteaseSync({ after: function () { verifyWizardData(); } });
  }
  function verifyWizardData() {
    const w = wz();
    if (!w.lastResult) return;
    const totalMap = {};
    let totalPresent = 0, totalSongs = 0;
    const groups = (w.lastResult.groups || []).map(function (g) {
      const pl = state.playlists.find(function (p) { return String(p.id) === String(g.playlistId); });
      const srcSongs = Array.isArray(g.songs) ? g.songs : [];
      if (!pl) {
        totalSongs += srcSongs.length;
        return { schemeId: g.schemeId || '', category: g.category || '', playlistId: g.playlistId || '', playlistName: g.playlistName || '', total: srcSongs.length, present: 0, missing: [], deleted: true };
      }
      const ids = new Set(((pl && pl.trackIds) || []).map(String));
      const keys = new Set((pl && pl.tracks) || []);
      const songs = Array.isArray(g.songs) ? g.songs : [];
      let present = 0;
      const missing = [];
      const missingSongs = [];
      songs.forEach(function (s) {
        const inByKey = keys.has(String(s.title || '') + '|' + String(s.artist || ''));
        const inById = !!(s.songId && ids.has(String(s.songId)));
        if (inByKey || inById) present++;
        else {
          missing.push(s.title || '未知歌曲');
          missingSongs.push({ songId: String(s.songId || ''), title: s.title || '未知歌曲', artist: s.artist || '' });
        }
      });
      totalPresent += present;
      totalSongs += songs.length;
      return { schemeId: g.schemeId || '', category: g.category || '', playlistId: g.playlistId || '', playlistName: g.playlistName || '', total: songs.length, present: present, missing: missing, missingIds: missingSongs.map(function (x) { return x.songId; }), missingSongs: missingSongs };
    });
    w.lastVerify = { at: Date.now(), totalPresent: totalPresent, totalSongs: totalSongs, groups: groups };
    saveState();
    render();
    showToast('核对完成：' + totalPresent + ' / ' + totalSongs + ' 首已在歌单');
    haptic();
  }
  // v0.5.1：第 6 步「补写缺失」——只把核对时不在歌单里的歌曲重新提交
  function buildWizardFixPlan() {
    const w = wz();
    const res = w.lastResult;
    const ver = w.lastVerify;
    if (!res || !ver) return null;
    const groups = [];
    let skipped = 0;
    (ver.groups || []).forEach(function (vg) {
      if (vg.deleted || !vg.missing || !vg.missing.length) return;
      const pl = state.playlists.find(function (p) { return String(p.id) === String(vg.playlistId); });
      if (!pl) return;
      const g = (res.groups || []).find(function (x) {
        return (vg.schemeId && String(x.schemeId || '') === String(vg.schemeId)) || (String(x.playlistId) === String(vg.playlistId) && String(x.category || '') === String(vg.category || ''));
      }) || {};
      const gSongs = Array.isArray(g.songs) ? g.songs : [];
      const msList = Array.isArray(vg.missingSongs) ? vg.missingSongs : (vg.missing || []).map(function (t) {
        const hit = gSongs.find(function (x) { return String(x.title || '') === String(t); });
        return hit ? { songId: String(hit.songId || ''), title: hit.title || t, artist: hit.artist || '' } : { songId: '', title: t, artist: '' };
      });
      const songs = [];
      const seen = new Set();
      msList.forEach(function (ms) {
        const sid = String(ms.songId || '');
        let like = null;
        if (sid) like = state.likes.find(function (l) { return String(l.songId || '') === sid; }) || null;
        if (!like) like = state.likes.find(function (l) { return String(l.title || '') === String(ms.title || '') && String(l.artist || '') === String(ms.artist || ''); }) || null;
        const finalId = sid || String((like && like.songId) || '');
        if (!finalId) { skipped++; return; }
        if (seen.has(finalId)) return;
        seen.add(finalId);
        songs.push({
          songId: finalId,
          mid: String((like && like.mid) || ''),
          songType: Number((like && like.songType) || 0),
          title: String(ms.title || (like && like.title) || ''),
          artist: String(ms.artist || (like && like.artist) || '')
        });
      });
      if (!songs.length) return;
      groups.push({
        schemeId: g.schemeId || vg.schemeId || '',
        category: g.category || vg.category || '',
        playlistId: String(vg.playlistId),
        playlistName: g.playlistName || vg.playlistName || pl.name || '',
        songs: songs
      });
    });
    if (!groups.length) return null;
    return { groups: groups, skipped: skipped };
  }
  function requestWizardFixMissing() {
    if (ui.writing) return;
    const w = wz();
    if (!w.lastResult || !w.lastVerify) { showToast('请先重新核对一次，再补写缺失'); return; }
    if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    if ((w.lastResult.groups || []).length && !wizardVerifyTargetsAlive(w.lastResult)) { showToast('目标歌单已删除，请重新写入'); return; }
    const isQq = state.activePlatform === 'qq';
    const writeMethod = isQq ? 'writeQqPlan' : 'writeNeteasePlan';
    if (!bridge || typeof bridge[writeMethod] !== 'function') { showToast('当前环境不支持写入歌单'); return; }
    const fix = buildWizardFixPlan();
    if (!fix) { showToast('没有可补写的缺失歌曲'); return; }
    const total = fix.groups.reduce(function (n, g) { return n + g.songs.length; }, 0);
    const lines = fix.groups.slice(0, 8).map(function (g) { return g.category + ' → ' + g.playlistName + '：' + g.songs.length + ' 首'; }).join('\n');
    const batchNote = isQq ? '每批最多 50 首、间隔约 1 秒；可随时停止。' : '每批最多 20 首、间隔约 2–3 秒；触发风控会立即中止。';
    const plan = { groups: fix.groups };
    openConfirm({
      title: '补写缺失歌曲？',
      sub: total + ' 首 · ' + fix.groups.length + ' 个歌单',
      message: '只补写上次核对时目标歌单里没有的歌曲，不会重复提交已在歌单里的歌。\n\n' + lines + (fix.skipped ? '\n\n另有 ' + fix.skipped + ' 首缺少歌曲信息，无法补写，请稍后重新同步再试。' : '') + '\n\n' + batchNote,
      confirmText: '开始补写',
      cancelText: '取消'
    }, function () { startNeteaseWrite(plan, { kind: 'wizard-fix', plan: plan }); });
  }

  // ── 跨平台歌单搬家：官方链接导入 + 缺失歌曲核对（v0.5.24，纯算法见 transfer-core.js） ──
  function transferPlatformName(platform) { return TransferCore.platformName ? TransferCore.platformName(platform) : (platform === 'qq' ? 'QQ 音乐' : '网易云音乐'); }
  function transferOtherPlatform(platform) { return TransferCore.otherPlatform ? TransferCore.otherPlatform(platform) : (platform === 'qq' ? 'netease' : 'qq'); }
  function transferDirLabel(from) { return TransferCore.dirLabel ? TransferCore.dirLabel(from) : (from === 'qq' ? 'QQ 音乐 → 网易云音乐' : '网易云音乐 → QQ 音乐'); }
  function transferRawPlaylistsFor(platform) {
    const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
    if (platform === active) return Array.isArray(state.playlists) ? state.playlists : [];
    const key = profileKey(platform, accountIdOf(platform));
    const slice = state.profiles && state.profiles[key];
    return slice && Array.isArray(slice.playlists) ? slice.playlists : [];
  }
  function transferPlaylistsFor(platform) {
    return transferRawPlaylistsFor(platform).filter(function (pl) {
      if (!pl || pl.id == null) return false;
      if (pl.specialType === 5 || String(pl.id) === '201' || pl.subscribed) return false;
      return !!(pl.name && String(pl.name).trim());
    }).map(function (pl) {
      const cnt = Number(pl.count || (Array.isArray(pl.trackIds) && pl.trackIds.length) || (Array.isArray(pl.tracks) && pl.tracks.length) || 0);
      return { id: String(pl.id), songlistId: pl.songlistId != null ? String(pl.songlistId) : '', name: String(pl.name), count: cnt };
    });
  }
  function transferFindRawPlaylist(platform, id) {
    return transferRawPlaylistsFor(platform).find(function (p) { return p && String(p.id) === String(id); }) || null;
  }
  function parseTransferTracks(rawTracks) { return TransferCore.parseTracks ? TransferCore.parseTracks(rawTracks) : []; }
  function transferTrackText(tracks) { return TransferCore.trackText ? TransferCore.trackText(tracks) : ''; }
  function transferOfficialLink(platform, pl) { return TransferCore.officialLink ? TransferCore.officialLink(platform, pl, accountIdOf('netease')) : ''; }
  function normalizePendingTransferLink(raw) { return TransferCore.normalizePendingLink ? TransferCore.normalizePendingLink(raw) : null; }
  function normalizeTransferAudit(raw) { return TransferCore.normalizeAudit ? TransferCore.normalizeAudit(raw) : null; }
  function transferNfkc(s) { return TransferCore.nfkc ? TransferCore.nfkc(s) : String(s == null ? '' : s); }
  function diffTransferTracks(sourceTracks, targetTracks) { return TransferCore.diffTracks ? TransferCore.diffTracks(sourceTracks, targetTracks) : { sourceTotal: 0, targetTotal: 0, matched: 0, missing: [], extraCount: 0 }; }
  function transferStageValue() { return ui.transferStage || 'pick'; }
  function currentTransferTask() {
    if (ui.transferTask && typeof ui.transferTask === 'object') return ui.transferTask;
    return state.pendingTransferLink || null;
  }
  function openTransferSheet() {
    ui.sheet = 'transfer';
    ui.transferPick = new Set();
    ui.transferResult = null;
    ui.transferCandidates = [];
    ui.transferTargetId = '';
    const pending = normalizePendingTransferLink(state.pendingTransferLink);
    if (pending) {
      state.pendingTransferLink = pending;
      ui.transferFrom = pending.from;
      ui.transferTask = pending;
      ui.transferStage = 'ready';
    } else {
      state.pendingTransferLink = null;
      ui.transferTask = null;
      ui.transferStage = 'pick';
      ui.transferFrom = state.activePlatform === 'qq' ? 'qq' : 'netease';
      if (!platformMetaFor(ui.transferFrom).loggedIn && platformMetaFor(transferOtherPlatform(ui.transferFrom)).loggedIn) {
        ui.transferFrom = transferOtherPlatform(ui.transferFrom);
      }
    }
    renderTransferSheet();
    syncBodyLock();
    haptic();
  }
  function transferLastAuditHtml() {
    const audit = normalizeTransferAudit(state.lastTransferAudit);
    if (!audit) return '';
    const n = (audit.missing || []).length;
    return '<button class="transfer-last-audit" type="button" data-action="transfer-view-last"><span class="transfer-last-main"><span class="transfer-last-title">上次核对：' + esc(audit.sourceName) + ' → ' + esc(audit.targetName) + '</span><span class="transfer-last-sub">缺失 ' + n + ' 首 · 已导入 ' + audit.matched + ' 首</span></span>' + icon('chevron-right') + '</button>';
  }
  function renderTransferPickHtml() {
    const from = ui.transferFrom === 'qq' ? 'qq' : 'netease';
    const to = transferOtherPlatform(from);
    const fromName = transferPlatformName(from);
    const toName = transferPlatformName(to);
    const list = transferPlaylistsFor(from);
    const pick = ui.transferPick || new Set();
    const picked = list.filter(function (p) { return pick.has(p.id); });
    const canStart = !!platformMetaFor(from).loggedIn && !!platformMetaFor(to).loggedIn && picked.length === 1;
    const missing = [];
    if (!platformMetaFor('qq').loggedIn) missing.push('QQ 音乐');
    if (!platformMetaFor('netease').loggedIn) missing.push('网易云音乐');
    let body = '<div class="transfer-note">生成源歌单的<strong>官方分享链接</strong>，到目标 App 的「导入外部歌单 / 一键导入外部音乐」里粘贴导入；由目标平台自己匹配歌曲，不占用我们的搜索接口。导入完成后回来核对，<strong>目标平台缺失的歌曲</strong>会单独列出。</div>' +
      '<div class="transfer-dir">' +
        '<button class="transfer-dir-btn ' + (from === 'qq' ? 'active' : '') + '" type="button" data-action="transfer-dir" data-from="qq">QQ 音乐 → 网易云音乐</button>' +
        '<button class="transfer-dir-btn ' + (from === 'netease' ? 'active' : '') + '" type="button" data-action="transfer-dir" data-from="netease">网易云音乐 → QQ 音乐</button>' +
      '</div>';
    if (missing.length) body += '<div class="transfer-warn">需要先同时登录 QQ 音乐和网易云音乐，当前未登录：' + esc(missing.join('、')) + '。请回到「我的 → 音乐平台账号」登录并各同步一次后再来。</div>';
    body += transferLastAuditHtml();
    if (!list.length) {
      body += '<div class="transfer-empty">' + esc(fromName) + '账号还没有可搬家的自建歌单。<br>请先切到 ' + esc(fromName) + ' 同步一次曲库，再回来生成链接。</div>';
    } else {
      body += '<div class="transfer-list-head"><span>选择要搬家的歌单（单选 · 已选 ' + picked.length + '）</span></div>' +
        '<div class="transfer-list">' + list.map(function (p) {
          const on = pick.has(p.id);
          return '<button class="transfer-item" type="button" data-action="transfer-pick" data-id="' + attr(p.id) + '"><span class="check" role="radio" aria-checked="' + (on ? 'true' : 'false') + '">' + icon('check') + '</span><span class="transfer-item-main"><span class="transfer-item-name">' + esc(p.name) + '</span><span class="transfer-item-sub">' + p.count + ' 首</span></span></button>';
        }).join('') + '</div>';
      body += '<div class="transfer-note" style="margin-top:12px">目标平台：' + esc(toName) + '。每次生成一个歌单的导入链接，导入后可单独核对缺失歌曲。</div>';
    }
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall help-sheet" role="dialog" aria-modal="true" aria-label="跨平台歌单搬家">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">跨平台歌单搬家</div><div class="sheet-sub">' + esc(fromName) + ' → ' + esc(toName) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll help-scroll">' + body + '</div>' +
      '<div class="sheet-footer"><div class="sheet-footer-row"><button class="btn btn-secondary btn-grow" type="button" data-action="close-sheet">取消</button><button class="btn btn-primary btn-grow" type="button" data-action="transfer-start"' + (canStart ? '' : ' disabled') + '>' + (picked.length ? '生成导入链接' : '先选歌单') + '</button></div></div></div>';
  }
  function renderTransferReadyHtml(task) {
    const from = task.from;
    const to = task.to;
    const fromName = transferPlatformName(from);
    const toName = transferPlatformName(to);
    const got = task.tracks.length;
    const exp = Number(task.expectedCount || 0);
    const cacheNote = exp > got ? '<div class="transfer-warn">本地只缓存了 ' + got + ' 首（歌单显示 ' + exp + ' 首），本次按已缓存曲目比对；如需完整核对，请先回「' + esc(fromName) + '」同步一次后重新生成。</div>' : '';
    const linkHtml = task.link
      ? '<div class="transfer-link-box" id="transfer-link-text">' + esc(task.link) + '</div>'
      : '<div class="transfer-warn">这个歌单暂无可用官方链接（可能是平台不公开或非数字 ID），请直接使用下方「复制歌单文本」粘贴到目标 App 的导入页。</div>';
    let guide = '<div class="help-steps transfer-guide">' +
      '<div class="help-step"><span class="help-step-no">1</span><div class="help-step-body"><div class="help-step-title">复制歌单链接</div><div class="help-step-text">点下方「复制链接」，或直接点「复制链接并打开' + esc(toName) + '」。</div></div></div>' +
      '<div class="help-step"><span class="help-step-no">2</span><div class="help-step-body"><div class="help-step-title">到目标 App 官方导入</div><div class="help-step-text">打开' + esc(toName) + '，进入「导入外部歌单 / 一键导入外部音乐」入口，粘贴刚才的链接并完成导入。链接入口找不到或提示无法识别时，改用「复制歌单文本」，在导入页粘贴「歌名 - 歌手」列表。</div></div></div>' +
      '<div class="help-step"><span class="help-step-no">3</span><div class="help-step-body"><div class="help-step-title">回来核对缺失歌曲</div><div class="help-step-text">导入完成后回到这里点「我已完成导入，去核对」；App 会切换到' + esc(toName) + '并同步一次账号，再按歌名 + 歌手比对，列出目标歌单里缺失的歌曲。</div></div></div>' +
      '</div>';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall help-sheet" role="dialog" aria-modal="true" aria-label="导入链接已生成">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">导入链接已生成</div><div class="sheet-sub">' + esc(transferDirLabel(from)) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll help-scroll">' +
        '<div class="transfer-ready-card"><div class="transfer-result-head"><div class="transfer-result-name">' + esc(task.sourceName) + '</div><span class="transfer-result-tag">' + got + ' 首</span></div><div class="transfer-result-meta">源平台：' + esc(fromName) + ' · 目标平台：' + esc(toName) + '</div>' +
          '<div class="transfer-link-label">官方歌单链接</div>' + linkHtml +
          '<div class="transfer-link-actions"><button class="btn btn-secondary btn-sm" type="button" data-action="transfer-copy-link">复制链接</button><button class="btn btn-secondary btn-sm" type="button" data-action="transfer-copy-text">复制歌单文本</button></div>' +
        '</div>' + cacheNote + guide +
        '<div class="transfer-note">核对只读取目标账号刚落盘的歌单，不会在目标平台搜索或写入歌曲，也不会修改源歌单。目标歌单通常是目标 App 官方导入时自动新建的同名歌单。</div>' +
        '<button class="transfer-abandon" type="button" data-action="transfer-abandon">放弃本次导入</button>' +
      '</div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="transfer-audit">我已完成导入，去核对</button><button class="btn btn-secondary btn-block transfer-second-btn" type="button" data-action="transfer-open-target">复制链接并打开' + esc(toName) + '</button></div></div>';
  }
  function renderTransferVerifyHtml(task) {
    const to = task.to;
    const toName = transferPlatformName(to);
    const candidates = (ui.transferCandidates || []).slice().sort(function (a, b) {
      const an = a.isNew ? 0 : 1;
      const bn = b.isNew ? 0 : 1;
      if (an !== bn) return an - bn;
      const am = a.name === task.sourceName ? 0 : 1;
      const bm = b.name === task.sourceName ? 0 : 1;
      if (am !== bm) return am - bm;
      return Number(b.count || 0) - Number(a.count || 0);
    });
    const selectedId = String(ui.transferTargetId || '');
    let body = '<div class="transfer-note">已同步' + esc(toName) + '。请选择官方导入生成的目标歌单，App 只读取并比对，不会修改任何歌单。</div>';
    if (!candidates.length) {
      body += '<div class="transfer-empty">' + esc(toName) + '账号里没有可选择的歌单。<br>请确认已在该 App 完成导入并保存到自己的歌单，然后重新同步。</div>';
    } else {
      body += '<div class="transfer-list-head"><span>选择目标歌单（已选 ' + (selectedId ? 1 : 0) + '）</span></div><div class="transfer-list">' + candidates.map(function (p) {
        const on = String(p.id) === selectedId;
        const tags = [];
        if (p.isNew) tags.push('新出现');
        if (p.name === task.sourceName) tags.push('同名');
        return '<button class="transfer-item" type="button" data-action="transfer-target-pick" data-id="' + attr(p.id) + '"><span class="check" role="radio" aria-checked="' + (on ? 'true' : 'false') + '">' + icon('check') + '</span><span class="transfer-item-main"><span class="transfer-item-name">' + esc(p.name) + '</span><span class="transfer-item-sub">' + p.count + ' 首' + (tags.length ? ' · ' + tags.join(' · ') : '') + '</span></span></button>';
      }).join('') + '</div>';
    }
    const footer = candidates.length
      ? '<div class="sheet-footer-row"><button class="btn btn-secondary btn-grow" type="button" data-action="transfer-back-ready">返回链接</button><button class="btn btn-primary btn-grow" type="button" data-action="transfer-compare"' + (selectedId ? '' : ' disabled') + '>开始比对</button></div>'
      : '<div class="sheet-footer-row"><button class="btn btn-secondary btn-grow" type="button" data-action="transfer-back-ready">返回链接</button><button class="btn btn-primary btn-grow" type="button" data-action="transfer-audit">重新同步</button></div>';
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall help-sheet" role="dialog" aria-modal="true" aria-label="选择目标歌单">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">选择目标歌单</div><div class="sheet-sub">' + esc(transferDirLabel(task.from)) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll help-scroll">' + body + '</div>' +
      '<div class="sheet-footer">' + footer + '</div></div>';
  }
  function renderTransferResultHtml(audit) {
    const missing = Array.isArray(audit.missing) ? audit.missing : [];
    const fromName = transferPlatformName(audit.from);
    const toName = transferPlatformName(audit.to);
    const title = missing.length ? '目标平台缺失 ' + missing.length + ' 首' : '核对完成';
    let summary = '<div class="transfer-result-summary"><strong>' + esc(audit.sourceName) + ' → ' + esc(audit.targetName) + '</strong><br>源歌单 ' + Number(audit.sourceTotal || 0) + ' 首 · 已出现在目标歌单 <strong>' + Number(audit.matched || 0) + '</strong> 首 · 缺失 <strong>' + missing.length + '</strong> 首';
    if (Number(audit.extraCount || 0) > 0) summary += '<br>目标歌单另有 ' + Number(audit.extraCount) + ' 首未匹配到源歌单（可能是版本或标题差异）';
    summary += '</div>';
    let missingHtml = '';
    if (missing.length) {
      missingHtml = '<div class="transfer-missing-card"><div class="transfer-missing-head"><div><div class="transfer-result-name">目标平台缺失的歌曲</div><div class="transfer-missing-sub">' + esc(toName) + '歌单里没有找到，可能无版权或未被官方匹配到</div></div><span class="transfer-result-tag warn">' + missing.length + ' 首</span></div>' +
        '<div class="transfer-missing-list">' + missing.map(function (t, i) {
          return '<div class="transfer-missing-row"><span class="transfer-missing-no">' + String(i + 1).padStart(2, '0') + '</span><div class="transfer-missing-main"><div class="transfer-missing-title">' + esc(String(t.title || '未知歌曲')) + '</div><div class="transfer-missing-artist">' + esc(String(t.artist || '未知歌手')) + '</div></div></div>';
        }).join('') + '</div>' +
        '<div class="transfer-link-actions"><button class="btn btn-secondary btn-sm" type="button" data-action="transfer-copy-missing">复制缺失歌曲</button><button class="btn btn-secondary btn-sm" type="button" data-action="transfer-export-missing">导出缺失 TXT</button></div></div>';
    } else {
      missingHtml = '<div class="transfer-success">全部 ' + Number(audit.matched || 0) + ' 首源歌单歌曲都出现在目标歌单中，没有缺失。</div>';
    }
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet sheet-tall help-sheet" role="dialog" aria-modal="true" aria-label="核对结果">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + esc(title) + '</div><div class="sheet-sub">' + esc(transferDirLabel(audit.from)) + '</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll help-scroll">' + summary + missingHtml +
        '<div class="transfer-note" style="margin-top:12px">比对按规范化歌名和歌手进行，不依赖目标平台搜索；标题版本差异可能造成少量误报。缺失歌曲列表已保存在本机，可随时从歌单搬家入口查看。</div>' +
      '</div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="transfer-done">完成</button></div></div>';
  }
  function renderTransferSheet() {
    const root = qs('#sheet-root');
    if (!root) return;
    const stage = transferStageValue();
    if (stage === 'result') {
      const audit = ui.transferResult || normalizeTransferAudit(state.lastTransferAudit);
      if (audit) { renderTransferResultHtml(audit); return; }
      ui.transferStage = 'pick';
    } else if (stage === 'verify') {
      const task = currentTransferTask();
      if (task) { renderTransferVerifyHtml(task); return; }
      ui.transferStage = 'pick';
    } else if (stage === 'ready') {
      const task = currentTransferTask();
      if (task) { renderTransferReadyHtml(task); return; }
      ui.transferStage = 'pick';
    }
    renderTransferPickHtml();
  }
  function copyPlainText(text) {
    const value = String(text == null ? '' : text);
    if (bridge && typeof bridge.copyText === 'function') {
      try { bridge.copyText(value); return true; } catch (e) {}
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(value);
        return true;
      }
    } catch (e) {}
    try {
      const ta = document.createElement('textarea');
      ta.value = value;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0';
      document.body.appendChild(ta);
      ta.select();
      try { ta.setSelectionRange(0, value.length); } catch (e2) {}
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (e) { return false; }
  }
  function createTransferLink() {
    const from = ui.transferFrom === 'qq' ? 'qq' : 'netease';
    const to = transferOtherPlatform(from);
    if (!platformMetaFor(from).loggedIn || !platformMetaFor(to).loggedIn) { showToast('请先同时登录 QQ 音乐和网易云音乐'); return; }
    const list = transferPlaylistsFor(from);
    const pick = ui.transferPick || new Set();
    const picked = list.filter(function (p) { return pick.has(p.id); });
    if (picked.length !== 1) { showToast('请选择一个要搬家的歌单'); return; }
    const chosen = picked[0];
    const raw = transferFindRawPlaylist(from, chosen.id);
    if (!raw) { showToast('找不到这个歌单，请先同步曲库'); return; }
    const tracks = parseTransferTracks(raw.tracks);
    if (!tracks.length) { showToast('本地没有缓存这个歌单的曲目，请先切到' + transferPlatformName(from) + '同步一次'); return; }
    const task = {
      version: 1,
      id: 'tl_' + Date.now(),
      from: from,
      to: to,
      sourceId: String(raw.id),
      sourceSonglistId: String(raw.songlistId != null ? raw.songlistId : ''),
      sourceName: String(raw.name || chosen.name || '未命名歌单'),
      expectedCount: Number(raw.count || chosen.count || tracks.length),
      tracks: tracks,
      link: transferOfficialLink(from, raw),
      baselineIds: transferPlaylistsFor(to).map(function (p) { return String(p.id); }),
      createdAt: Date.now()
    };
    state.pendingTransferLink = task;
    saveState();
    ui.transferTask = task;
    ui.transferStage = 'ready';
    ui.transferResult = null;
    ui.transferCandidates = [];
    ui.transferTargetId = '';
    renderTransferSheet();
    syncBodyLock();
    showToast('已生成' + transferPlatformName(from) + '歌单链接');
    haptic();
  }
  function copyTransferLink() {
    const task = currentTransferTask();
    if (!task || !task.link) { showToast('没有可复制的链接，请使用歌单文本'); return; }
    const ok = copyPlainText(task.link);
    showToast(ok ? '歌单链接已复制' : '复制失败，请长按链接手动复制');
    haptic();
  }
  function copyTransferSongText() {
    const task = currentTransferTask();
    if (!task || !task.tracks.length) { showToast('没有可复制的歌单文本'); return; }
    const ok = copyPlainText(transferTrackText(task.tracks));
    showToast(ok ? '歌单文本已复制（' + task.tracks.length + ' 首）' : '复制失败');
    haptic();
  }
  function copyAndOpenTransferTarget() {
    const task = currentTransferTask();
    if (!task) { showToast('请先生成导入链接'); return; }
    const toName = transferPlatformName(task.to);
    let copied = false;
    if (task.link) copied = copyPlainText(task.link);
    if (bridge && typeof bridge.openApp === 'function') {
      try {
        bridge.openApp(task.to);
        showToast(copied ? '链接已复制，正在打开' + toName : '正在打开' + toName + '，请手动复制上面的链接');
        haptic();
        return;
      } catch (e) {}
    }
    showToast(copied ? '链接已复制，请手动打开' + toName + '粘贴导入' : '请手动打开' + toName + '，使用歌单文本导入');
  }
  window.__onAppOpen = function (raw) {
    let res = raw;
    try { if (typeof raw === 'string') res = JSON.parse(raw); } catch (e) { res = null; }
    if (!res || res.ok !== false) return;
    const name = res.platform === 'qq' ? 'QQ 音乐' : '网易云音乐';
    showToast('未检测到' + name + '，请手动打开');
  };
  function abandonTransferLink() {
    state.pendingTransferLink = null;
    saveState();
    ui.transferTask = null;
    ui.transferStage = 'pick';
    ui.transferResult = null;
    ui.transferCandidates = [];
    ui.transferTargetId = '';
    ui.transferPick = new Set();
    renderTransferSheet();
    showToast('已放弃本次导入');
    haptic();
  }
  function beginTransferAudit() {
    const task = currentTransferTask();
    if (!task) { showToast('请先生成导入链接'); return; }
    const to = task.to;
    if (!platformMetaFor(to).loggedIn) { showToast('请先登录' + transferPlatformName(to) + '后再核对'); return; }
    if (ui.syncing || ui.writing || ui.actionBusy) { showToast('当前有其他任务进行中，请稍候'); return; }
    ui.transferTask = task;
    state.pendingTransferLink = task;
    saveState();
    ui.transferStage = 'auditing';
    ui.transferResult = null;
    if (state.activePlatform !== to) switchPlatform(to);
    startNeteaseSync({ after: function () { afterTransferTargetSync(task); } });
    haptic();
  }
  function afterTransferTargetSync(task) {
    if (!task) return;
    const all = transferPlaylistsFor(task.to);
    const baseline = new Set((task.baselineIds || []).map(String));
    const newOnes = all.filter(function (p) { return !baseline.has(String(p.id)); });
    let defaultId = '';
    const exactNew = newOnes.find(function (p) { return p.name === task.sourceName; });
    if (exactNew) defaultId = exactNew.id;
    else if (newOnes.length === 1) defaultId = newOnes[0].id;
    else {
      const exactAny = all.find(function (p) { return p.name === task.sourceName; });
      if (exactAny) defaultId = exactAny.id;
    }
    ui.transferTask = task;
    ui.transferStage = 'verify';
    ui.transferResult = null;
    ui.transferCandidates = all.map(function (p) {
      return { id: String(p.id), name: String(p.name), count: Number(p.count || 0), isNew: !baseline.has(String(p.id)) };
    });
    ui.transferTargetId = defaultId;
    ui.sheet = 'transfer';
    renderTransferSheet();
    syncBodyLock();
    haptic();
  }
  window.__onTransferSyncFailed = function () {
    if (ui.transferStage !== 'auditing') return;
    ui.transferStage = 'ready';
    ui.transferTask = state.pendingTransferLink || ui.transferTask;
    ui.sheet = null;
    setTimeout(function () {
      if (!ui.syncing && !ui.sheet && state.pendingTransferLink) {
        ui.sheet = 'transfer';
        ui.transferStage = 'ready';
        renderTransferSheet();
        syncBodyLock();
      }
    }, 80);
  };
  function compareTransferSelected() {
    const task = currentTransferTask();
    if (!task) { showToast('待核对任务不存在，请重新生成链接'); return; }
    const tid = String(ui.transferTargetId || '');
    const candidate = (ui.transferCandidates || []).find(function (p) { return String(p.id) === tid; });
    if (!candidate) { showToast('请选择目标歌单'); return; }
    const raw = transferFindRawPlaylist(task.to, tid);
    if (!raw) { showToast('目标歌单已不存在，请重新同步'); return; }
    const targetTracks = parseTransferTracks(raw.tracks);
    if (!targetTracks.length && Number(raw.count || 0) > 0) {
      ui.transferTask = task;
      ui.transferStage = 'verify';
      runNeteaseAction('读取歌单', { action: 'fetchPlaylist', playlistId: String(raw.id), songlistId: String(raw.songlistId || '') }, function (res) {
        if (!res || !res.ok) {
          ui.sheet = 'transfer';
          ui.transferStage = 'verify';
          renderTransferSheet();
          syncBodyLock();
          showToast('读取目标歌单失败：' + actionErrorMessage(res));
          return;
        }
        finishTransferAudit(task, raw, parseTransferTracks(res.tracks || []));
      }, { initial: '正在读取目标歌单曲目…' });
      return;
    }
    finishTransferAudit(task, raw, targetTracks);
  }
  function finishTransferAudit(task, targetPl, targetTracks) {
    const diff = diffTransferTracks(task.tracks, targetTracks);
    const audit = {
      version: 1,
      from: task.from,
      to: task.to,
      sourceId: String(task.sourceId || ''),
      sourceName: String(task.sourceName || '未命名歌单'),
      targetId: String(targetPl.id || ''),
      targetName: String(targetPl.name || '未命名歌单'),
      sourceTotal: diff.sourceTotal,
      targetTotal: diff.targetTotal,
      matched: diff.matched,
      missing: diff.missing,
      extraCount: diff.extraCount,
      at: Date.now()
    };
    state.pendingTransferLink = null;
    state.lastTransferAudit = audit;
    saveState();
    ui.transferTask = null;
    ui.transferResult = audit;
    ui.transferStage = 'result';
    ui.sheet = 'transfer';
    renderTransferSheet();
    syncBodyLock();
    haptic();
  }
  function activeTransferAudit() {
    return ui.transferResult || normalizeTransferAudit(state.lastTransferAudit);
  }
  function copyTransferMissing() {
    const audit = activeTransferAudit();
    if (!audit) { showToast('没有核对结果'); return; }
    const missing = audit.missing || [];
    if (!missing.length) { showToast('没有缺失歌曲'); return; }
    const ok = copyPlainText(transferTrackText(missing));
    showToast(ok ? '已复制 ' + missing.length + ' 首缺失歌曲' : '复制失败');
    haptic();
  }
  function exportTransferMissing() {
    const audit = activeTransferAudit();
    if (!audit) { showToast('没有核对结果'); return; }
    const missing = audit.missing || [];
    if (!missing.length) { showToast('没有缺失歌曲'); return; }
    const d = new Date();
    const stamp = d.getFullYear() + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0');
    const safeName = String(audit.sourceName || '歌单').replace(/[\\/:*?"<>|]+/g, '_').slice(0, 30);
    const filename = 'MusicSorter-缺失-' + safeName + '-' + stamp + '.txt';
    const text = transferTrackText(missing) + '\n';
    if (bridge && typeof bridge.exportFile === 'function') {
      try { bridge.exportFile(filename, text, 'text/plain'); return; } catch (e) {}
    }
    try {
      const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      showToast('已导出 ' + filename);
    } catch (e) { showToast('导出失败'); }
    haptic();
  }
  function viewLastTransferAudit() {
    const audit = normalizeTransferAudit(state.lastTransferAudit);
    if (!audit) { showToast('没有上次核对记录'); return; }
    ui.sheet = 'transfer';
    ui.transferResult = audit;
    ui.transferStage = 'result';
    renderTransferSheet();
    syncBodyLock();
    haptic();
  }

  // ── 使用说明 ───────────────────────────────────────────
  function openHelpSheet() {
    ui.sheet = 'help';
    const steps = [
      ['登录账号', '先选 QQ 音乐或网易云音乐。网易云支持手机号验证码（4 位或 6 位）或 App 内官方网页扫码；QQ 音乐支持免扫码登录，失败时可用二维码。'],
      ['同步曲库', '点「去同步喜欢歌曲」，同步「我喜欢的音乐」与自建歌单。'],
      ['分类与筛选', '按流派 / 歌手 / 年份筛选歌曲；可切换全部 / 未分类 / 待复核，并随时修改分类。'],
      ['方案与命名', '添加歌单方案并命名，选择新建歌单、追加到已有歌单或跳过。'],
      ['预览与同步', '确认命中与待新增数量后开始写入；写入中可查看进度并随时停止。'],
      ['核对与维护', '写完核对实际数量与差异；在「歌单」「喜欢」「分类」页继续管理。点歌曲直接播放，点右侧图标加入播放列表，点三个点多选；删除歌单前会自动导出 CSV 留档。点底部播放栏展开全屏唱片机，左右滑动歌名可切上一首 / 下一首。']
    ];
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div>' +
      '<div class="sheet sheet-tall help-sheet" role="dialog" aria-modal="true" aria-label="使用说明">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sheet-head"><div><div class="sheet-title">使用说明</div><div class="sheet-sub">六步整理歌单，和桌面端同一套流程</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="sheet-scroll help-scroll">' +
      '<div class="help-steps">' + steps.map(function (s, i) {
        return '<div class="help-step"><span class="help-step-no">' + (i + 1) + '</span><div class="help-step-body"><div class="help-step-title">' + esc(s[0]) + '</div><div class="help-step-text">' + esc(s[1]) + '</div></div></div>';
      }).join('') + '</div>' +
      '<div class="help-tip">提示：登录凭证、分类结果和歌单数据只保存在本机；右上角太阳 / 月亮按钮可切换深浅色，也可跟随系统自动切换。</div>' +
      '<div class="help-gallery">' +
      '<figure class="help-figure"><img src="help/android-home.png" alt="开始整理界面"><figcaption>开始整理：账号概览与六步向导</figcaption></figure>' +
      '<figure class="help-figure"><img src="help/android-likes.png" alt="喜欢管理界面"><figcaption>喜欢管理：点歌曲播放、点三个点多选</figcaption></figure>' +
      '<figure class="help-figure wide"><img src="help/android-playlist.png" alt="歌单歌曲界面"><figcaption>歌单歌曲：整行点歌播放，右侧加入播放列表与多选</figcaption></figure>' +
      '</div>' +
      '<div class="help-note">平台接口调整或触发风控时，登录 / 同步可能失败，失败原因会显示在提示或任务日志里；VIP、付费或下架歌曲可能无法在线播放。</div>' +
      '</div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="close-sheet">知道了</button></div>' +
      '</div>';
    syncBodyLock();
    haptic();
  }

  // ── 通用确认弹层 ───────────────────────────────────────
  function openConfirm(opt, cb) {
    ui.sheet = 'confirm';
    confirmCallback = cb;
    confirmExtraCallback = opt.onExtra || null;
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">' + esc(opt.title) + '</div>' + (opt.sub ? '<div class="sheet-sub">' + esc(opt.sub) + '</div>' : '') + '</div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="confirm-body"><div class="confirm-message">' + esc(opt.message || '') + '</div>' +
      (opt.extraText ? '<button class="btn btn-secondary btn-block confirm-extra" type="button" data-action="confirm-extra">' + esc(opt.extraText) + '</button>' : '') +
      '<div class="confirm-actions"><button class="btn btn-secondary" type="button" data-action="close-sheet">' + esc(opt.cancelText || '取消') + '</button><button class="btn ' + (opt.danger ? 'btn-danger' : 'btn-primary') + '" type="button" data-action="confirm-ok">' + esc(opt.confirmText || '确定') + '</button></div></div></div>';
    syncBodyLock();
  }
  function closeSheet() {
    resetNeteaseSms();
    ui.sheet = null;
    ui.editKeys = null;
    ui.editTags = [];
    ui.pickerCat = null;
    ui.promptCb = null;
    ui.wizardTargetScheme = null;
    ui.wizardMergeDraft = null;
    ui.playlistPickSet = null;
    ui.playlistAddMode = false;
    ui.playlistPickQuery = '';
    ui.playlistPickBig = '';
    ui.playlistPickSmall = '';
    confirmCallback = null;
    confirmExtraCallback = null;
    pendingImport = null;
    const root = qs('#sheet-root');
    if (root) root.innerHTML = '';
    syncBodyLock();
  }

  // ── 加入预览 ───────────────────────────────────────────
  function previewGroupCard(g) {
    const statusText = { ready: '可加入', already: '已在歌单', unmapped: '未选歌单', invalid: '映射失效', skipped: '已跳过' };
    const target = g.resolve.target;
    let targetLine;
    if (target) targetLine = '<div class="preview-target">' + icon('chevron-right') + '追加到「' + esc(target.name) + '」· ' + Number(target.count || 0) + ' 首</div>';
    else if (g.resolve.status === 'invalid') targetLine = '<div class="preview-target">原映射「' + esc(g.resolve.invalidName) + '」已失效</div>';
    else if (g.resolve.status === 'skipped') targetLine = '<div class="preview-target">已设为跳过此分类</div>';
    else targetLine = '<div class="preview-target">尚未选择目标歌单</div>';
    let inner = '';
    if (g.status === 'ready' || g.status === 'already') {
      const parts = [];
      if (g.willAddRows.length) parts.push('<span class="will">将新增 ' + g.willAddRows.length + ' 首</span>');
      if (g.alreadyRows.length) parts.push('<span>已在歌单 ' + g.alreadyRows.length + ' 首</span>');
      if (parts.length) inner += '<div class="preview-counts">' + parts.join('<span class="dot">·</span>') + '</div>';
      if (g.willAddRows.length) {
        inner += '<div class="preview-songs add"><b>新增：</b>' + g.willAddRows.map(function (r) { return esc(r.title); }).join('、') + '</div>';
      }
      if (g.alreadyRows.length) {
        inner += '<div class="preview-songs"><b>已在：</b>' + g.alreadyRows.map(function (r) { return esc(r.title); }).join('、') + '</div>';
      }
    } else {
      const msg = g.status === 'invalid' ? '该分类 ' + g.rows.length + ' 首将被跳过，请返回重新选择歌单。' : (g.status === 'skipped' ? '该分类 ' + g.rows.length + ' 首不会加入任何歌单。' : '还没有选择目标歌单，该分类 ' + g.rows.length + ' 首将被跳过。');
      inner += '<div class="preview-empty-note">' + esc(msg) + '</div>';
    }
    return '<div class="preview-card"><div class="preview-card-head"><div><div class="preview-cat-name">' + esc(g.category) + '</div>' + targetLine + '</div><span class="status-pill ' + g.status + '">' + statusText[g.status] + '</span></div>' + inner + '</div>';
  }
  function renderPreview() {
    const root = qs('#preview-root');
    const p = ui.preview;
    if (!p) { root.innerHTML = ''; syncBodyLock(); return; }
    const s = p.stats;
    let skipNote = '';
    if (s.skippedUnclassified > 0) skipNote = '<div class="preview-skip-note">' + icon('info') + '其中 ' + s.skippedUnclassified + ' 首未分类歌曲已跳过，可回喜欢页补分类后再生成。</div>';
    root.innerHTML = '<div class="preview-screen" id="preview-screen">' +
      '<div class="preview-header"><button class="preview-back" type="button" data-action="close-preview" aria-label="返回">' + icon('chevron-left') + '</button><div class="preview-header-title">加入预览</div><div class="preview-header-spacer"></div></div>' +
      '<div class="preview-scroll"><div class="preview-inner">' +
        '<div class="preview-hero"><div class="preview-hero-top"><span class="preview-hero-label">同步方案摘要</span><span class="offline-pill">' + esc(pn()) + '写入</span></div><div class="preview-stats"><div class="pstat will"><b>' + s.willAdd + '</b><span>将新增</span></div><div class="pstat already"><b>' + s.already + '</b><span>已在歌单</span></div><div class="pstat skip"><b>' + s.skipped + '</b><span>将跳过</span></div></div>' + skipNote + '</div>' +
        '<div class="preview-list-title">分类明细 · ' + p.groups.length + ' 个小类</div>' +
        '<div class="preview-cards">' + p.groups.map(previewGroupCard).join('') + '</div>' +
      '</div></div>' +
      '<div class="preview-footer"><div class="preview-footer-inner"><div class="preview-hint">只追加不删除</div><div class="preview-actions"><button class="btn btn-secondary" type="button" data-action="save-plan">保存方案</button><button class="btn btn-primary" type="button" data-action="write-plan" ' + (s.willAdd > 0 ? '' : 'disabled') + '>' + (s.willAdd > 0 ? '写入歌单' : '无需写入') + '</button></div></div></div>' +
    '</div>';
    syncBodyLock();
    requestAnimationFrame(function () {
      const screen = document.getElementById('preview-screen');
      if (screen) screen.classList.add('show');
    });
  }
  function openPreview() {
    const groups = buildGroups();
    if (!groups.length) { showToast('没有可加入的已分类歌曲'); return; }
    let remembered = false;
    groups.forEach(function (g) {
      if (g.resolve.status === 'auto' && g.resolve.target) {
        state.mapping[g.category] = { playlistId: g.resolve.target.id, playlistName: g.resolve.target.name };
        remembered = true;
      }
    });
    if (remembered) saveState();
    const preview = computePreview(groups);
    if (!preview.stats.mappedGroups) { showToast('请先至少为一个分类选择歌单'); return; }
    ui.preview = preview;
    renderPreview();
    haptic();
  }
  function closePreview() {
    const screen = document.getElementById('preview-screen');
    ui.preview = null;
    syncBodyLock();
    renderJoinCta();
    if (screen) {
      screen.classList.remove('show');
      setTimeout(function () { if (!ui.preview) { const root = qs('#preview-root'); if (root) root.innerHTML = ''; } }, 310);
    } else {
      const root = qs('#preview-root');
      if (root) root.innerHTML = '';
    }
  }
  function savePlan() {
    if (!ui.preview) return;
    const p = ui.preview;
    state.lastPlan = { createdAt: p.createdAt, savedAt: Date.now(), stats: clone(p.stats) };
    saveState();
    const screen = document.getElementById('preview-screen');
    ui.preview = null;
    syncBodyLock();
    if (screen) screen.classList.remove('show');
    setTimeout(function () { const root = qs('#preview-root'); if (root && !ui.preview) root.innerHTML = ''; }, 310);
    ui.tab = 'join';
    render();
    window.scrollTo(0, 0);
    showToast('同步方案已保存到本机');
    haptic();
  }

  // ── 导入 / 导出 / 重置 ─────────────────────────────────
  function backupProfileSlice(slice) {
    const s = slice && typeof slice === 'object' ? slice : {};
    return {
      likes: Array.isArray(s.likes) ? s.likes : [],
      playlists: Array.isArray(s.playlists) ? s.playlists : [],
      mapping: s.mapping && typeof s.mapping === 'object' ? s.mapping : {},
      wizard: s.wizard && typeof s.wizard === 'object' ? s.wizard : defaultWizard(),
      lastPlan: s.lastPlan && s.lastPlan.stats ? s.lastPlan : null,
      unlikedHistory: Array.isArray(s.unlikedHistory) ? s.unlikedHistory : []
    };
  }
  function exportPayload() {
    const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
    const profiles = {};
    if (state.profiles && typeof state.profiles === 'object') {
      Object.keys(state.profiles).forEach(function (k) {
        if (/^(netease|qq):/.test(k)) profiles[k] = backupProfileSlice(state.profiles[k]);
      });
    }
    // 当前激活账号始终取内存最新状态，避免切换后尚未 flush 的修改没进备份
    profiles[activeProfileKey()] = backupProfileSlice(profileSliceFromState());
    return {
      app: 'MusicSorter',
      schema_version: BACKUP_VERSION,
      backup_version: BACKUP_VERSION,
      exported_at: new Date().toISOString(),
      activePlatform: active,
      accountIds: state.accountIds || { netease: '', qq: '' },
      taxonomy: state.taxonomy,
      profiles: profiles,
      // 兼容旧版 Android 的单账号导入字段
      likes: state.likes,
      playlists: state.playlists,
      mapping: state.mapping,
      lastPlan: state.lastPlan,
      preferences: {
        themePref: state.themePref,
        qualityPref: normalizeQuality(state.qualityPref),
        playMode: normalizePlayMode(state.playMode),
        dynamicColor: !!state.dynamicColor,
        mixWithOthers: !!state.mixWithOthers
      },
      platforms: {
        netease: state.netease || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false },
        qq: state.qq || defaultQqMeta()
      },
      artistLookup: state.artistLookup && typeof state.artistLookup === 'object' ? state.artistLookup : {},
      autoClassifyVersion: state.autoClassifyVersion || AUTO_CLASSIFY_VERSION,
      pendingTransferLink: state.pendingTransferLink || null,
      lastTransferAudit: state.lastTransferAudit || null
    };
  }
  function normalizeFullBackup(data) {
    if (!data || typeof data !== 'object' || !data.profiles || typeof data.profiles !== 'object') {
      throw new Error('不是有效的 MusicSorter 完整备份');
    }
    const taxonomy = ensureTaxonomy(data.taxonomy);
    const profiles = {};
    let songCount = 0;
    Object.keys(data.profiles).forEach(function (k) {
      let key = String(k || '');
      if (key === 'netease' || key === 'qq') {
        const ids = data.accountIds && typeof data.accountIds === 'object' ? data.accountIds : {};
        key = profileKey(key, ids[key] || '');
      }
      if (!/^(netease|qq):/.test(key)) return;
      const raw = data.profiles[k];
      if (!raw || typeof raw !== 'object') return;
      const slice = normalizeProfileFromRaw(raw, taxonomy);
      profiles[key] = slice;
      songCount += slice.likes.length;
    });
    if (!Object.keys(profiles).length) throw new Error('备份里没有可恢复的账号数据');
    const rawIds = data.accountIds && typeof data.accountIds === 'object' ? data.accountIds : {};
    const prefs = data.preferences && typeof data.preferences === 'object' ? data.preferences : {};
    return {
      full: true,
      profiles: profiles,
      taxonomy: taxonomy,
      accountIds: { netease: String(rawIds.netease || ''), qq: String(rawIds.qq || '') },
      activePlatform: data.activePlatform === 'qq' ? 'qq' : 'netease',
      preferences: {
        themePref: ['system', 'light', 'dark'].indexOf(prefs.themePref) >= 0 ? prefs.themePref : 'system',
        qualityPref: normalizeQuality(prefs.qualityPref),
        playMode: normalizePlayMode(prefs.playMode),
        dynamicColor: !!prefs.dynamicColor,
        mixWithOthers: !!prefs.mixWithOthers
      },
      artistLookup: data.artistLookup && typeof data.artistLookup === 'object' ? data.artistLookup : {},
      pendingTransferLink: normalizePendingTransferLink(data.pendingTransferLink),
      lastTransferAudit: normalizeTransferAudit(data.lastTransferAudit),
      songCount: songCount
    };
  }
  function exportData() {
    const payload = exportPayload();
    const d = new Date();
    const stamp = d.getFullYear() + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0');
    const filename = 'MusicSorter-backup-' + stamp + '.msync.json';
    const text = JSON.stringify(payload, null, 2);
    if (bridge) {
      try { bridge.exportFile(filename, text, 'application/json'); return; }
      catch (e) { showToast('无法调起系统保存器'); return; }
    }
    try {
      const blob = new Blob([text], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      showToast('已导出 ' + filename);
    } catch (e) { showToast('导出失败'); }
  }
  function startImport() {
    if (bridge) {
      try { bridge.pickFile(); } catch (e) { showToast('无法打开文件选择器'); }
      return;
    }
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json,application/json,.msync';
    input.style.display = 'none';
    input.addEventListener('change', function () {
      const file = input.files && input.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = function () { handleImportText(String(reader.result || ''), file.name); };
      reader.onerror = function () { showToast('读取文件失败'); };
      reader.readAsText(file, 'utf-8');
      input.remove();
    });
    document.body.appendChild(input);
    input.click();
  }
  window.__onFilePicked = function (res) {
    if (!res || res.cancelled) return;
    if (!res.ok) { showToast('读取失败：' + (res.error || '未知错误')); return; }
    handleImportText(res.content || '', res.name || '导入文件');
  };
  window.__onFileExported = function (res) {
    if (!res || res.cancelled) return;
    if (res.ok) showToast('已保存：' + (res.name || '文件'));
    else showToast('保存失败：' + (res.error || '未知错误'));
  };
  function applyFullBackup(imp) {
    pushSnapshot('导入完整备份前');
    const localNetease = normalizeNeteaseMeta(state.netease);
    const localQq = normalizeQqMeta(state.qq);
    const profiles = imp.profiles || {};
    const accountIds = { netease: imp.accountIds.netease || '', qq: imp.accountIds.qq || '' };
    // 登录凭证只存在本机原生侧，恢复备份不伪造登录状态；已登录账号沿用本机 userId
    if (localNetease.loggedIn && localNetease.userId) accountIds.netease = String(localNetease.userId);
    if (localQq.loggedIn && localQq.userId) accountIds.qq = String(localQq.userId);
    const active = imp.activePlatform === 'qq' ? 'qq' : 'netease';
    const activeKey = profileKey(active, accountIds[active] || '');
    if (!profiles[activeKey]) {
      const backupKey = profileKey(active, imp.accountIds[active] || '');
      profiles[activeKey] = profiles[backupKey] ? profiles[backupKey] : emptyProfileSlice();
    }
    state.profiles = profiles;
    state.accountIds = accountIds;
    state.activePlatform = active;
    state.taxonomy = imp.taxonomy;
    state.themePref = imp.preferences.themePref;
    state.qualityPref = imp.preferences.qualityPref;
    state.playMode = imp.preferences.playMode;
    state.shuffle = imp.preferences.playMode === PLAY_MODE_RANDOM;
    state.dynamicColor = imp.preferences.dynamicColor;
    state.mixWithOthers = !!imp.preferences.mixWithOthers;
    syncNativeMixSetting();
    state.netease = localNetease;
    state.qq = localQq;
    state.artistLookup = imp.artistLookup || {};
    state.pendingTransferLink = imp.pendingTransferLink || null;
    state.lastTransferAudit = imp.lastTransferAudit || null;
    state.autoClassifyVersion = AUTO_CLASSIFY_VERSION;
    applyProfileToState(profiles[activeKey]);
    state.profiles[activeKey] = profileSliceFromState();
    resetTransientForAccountSwitch();
    ui.filter = 'all';
    ui.query = '';
    ui.categoryFilter = null;
    ui.tab = 'likes';
    ui.sheet = null;
    const sheetRoot = qs('#sheet-root');
    if (sheetRoot) sheetRoot.innerHTML = '';
    if (typeof syncBodyLock === 'function') syncBodyLock();
    saveState();
    render();
    window.scrollTo(0, 0);
    showToast('已恢复完整备份：' + Object.keys(profiles).length + ' 个账号配置，' + imp.songCount + ' 首喜欢歌曲');
    haptic();
  }
  function handleImportText(text, name) {
    let data = null;
    let fromCsv = false;
    const raw = String(text || '').replace(/^\ufeff/, '').trim();
    let jsonErr = false;
    try { data = JSON.parse(raw); } catch (e) { jsonErr = true; }
    if (jsonErr) {
      const firstLine = raw.split(/\r?\n/)[0] || '';
      if (firstLine.indexOf('歌名') >= 0 || firstLine.indexOf('title') >= 0) {
        try {
          data = csvRowsToImportData(parseCsvText(raw));
          fromCsv = true;
        } catch (e) {
          pendingImport = null;
          const msg = e && e.message ? e.message : '';
          showToast('导入失败：' + (/[一-鿿]/.test(msg) ? msg : 'CSV 格式不正确，请确认选的是带「歌名」列的 CSV'));
          return;
        }
      } else {
        pendingImport = null;
        showToast('导入失败：文件内容不是有效的备份格式，请确认选的是 MusicSorter 导出的 .msync.json 或桌面端 CSV');
        return;
      }
    }
    try {
      if (data && data.backup_version >= 2 && data.profiles && typeof data.profiles === 'object') {
        pendingImport = normalizeFullBackup(data);
      } else {
        pendingImport = normalizeImported(data);
        if (!pendingImport.likes.length) throw new Error('文件里没有歌曲数据');
        pendingImport._fromCsv = fromCsv;
      }
    } catch (e) {
      pendingImport = null;
      const msg = e && e.message ? e.message : '';
      showToast('导入失败：' + (/[一-鿿]/.test(msg) ? msg : '文件格式不正确，请确认是 MusicSorter 备份文件'));
      return;
    }
    const imp = pendingImport;
    const isFull = !!imp.full;
    const profileCount = isFull ? Object.keys(imp.profiles || {}).length : 1;
    const count = isFull ? imp.songCount : imp.likes.length;
    openConfirm({
      title: isFull ? '恢复完整备份？' : (fromCsv ? '导入桌面端 CSV？' : '导入桌面端数据？'),
      sub: name,
      message: isFull
        ? '将恢复 ' + profileCount + ' 个账号配置（共 ' + count + ' 首喜欢歌曲）、分类词库、歌单映射、外观与播放设置、待核对搬家任务。本机登录状态会保留，不会被备份里的登录信息覆盖；当前账号修改前的状态会先自动保存为本地快照。'
        : ('将导入 ' + count + ' 首歌曲，并替换本机当前平台（' + platformName() + '）现有的喜欢歌曲、分类、歌单映射和保存的方案；另一个平台的数据不受影响。' + (fromCsv ? 'CSV 中的规则分类会在导入后按当前分类词库补全，手动标签保留。' : '') + '主题与色彩设置会保留。'),
      confirmText: isFull ? '恢复完整备份' : '导入并替换',
      cancelText: '取消'
    }, function () {
      if (!imp) return;
      if (imp.full) {
        applyFullBackup(imp);
        pendingImport = null;
        return;
      }
      pushSnapshot('导入数据前');
      const pref = state.themePref, dyn = state.dynamicColor, mix = state.mixWithOthers;
      state.likes = imp.likes;
      state.taxonomy = imp.taxonomy;
      state.playlists = imp.playlists;
      state.mapping = imp.mapping;
      state.lastPlan = imp.lastPlan || null;
      state.themePref = pref;
      state.dynamicColor = dyn;
      state.mixWithOthers = mix;
      if (imp._fromCsv) { runAutoClassify(state.likes); setTimeout(scheduleOriginalArtistLookup, 600); }
      state.autoClassifyVersion = AUTO_CLASSIFY_VERSION;
      saveState();
      ui.selected.clear();
      ui.joinKeys = null;
      ui.filter = 'all';
      ui.query = '';
      ui.categoryFilter = null;
      ui.tab = 'likes';
      pendingImport = null;
      render();
      window.scrollTo(0, 0);
      showToast('已导入 ' + count + ' 首歌曲' + (imp._fromCsv ? '并补全分类' : ''));
      haptic();
    });
  }
  function requestResetDemo() {
    const isQq = state.activePlatform === 'qq';
    const pname = pn();
    const acc = currentAccount();
    const who = acc && acc.loggedIn ? (acc.nickname || (isQq ? '当前 QQ 音乐账号' : '当前网易云账号')) : ('当前' + pname + '本地数据');
    openConfirm({
      title: isQq ? '清空当前账号数据？' : '恢复示例数据？',
      message: isQq
        ? '会清空「' + who + '」的喜欢歌曲、分类、歌单映射和保存的方案，重置为空白数据；登录状态和其他账号的数据都会保留。此操作不能撤销。'
        : '会把「' + who + '」的喜欢歌曲、分类、歌单映射和保存的方案重置为内置示例（' + demoLikes().length + ' 首歌曲）；登录状态和其他账号的数据都会保留。此操作不能撤销。',
      confirmText: isQq ? '清空数据' : '恢复示例',
      cancelText: '取消',
      danger: true
    }, function () {
      const active = state.activePlatform === 'qq' ? 'qq' : 'netease';
      const oldN = state.netease, oldQ = state.qq, pref = state.themePref, dyn = state.dynamicColor, mix = state.mixWithOthers, tax = state.taxonomy;
      const demo = makeDemo();
      const slice = active === 'qq' ? emptyProfileSlice() : {
        likes: demo.likes, playlists: demo.playlists, mapping: demo.mapping, wizard: defaultWizard(),
        snapshots: [], unlikedHistory: [], lastPlan: null
      };
      if (!state.profiles || typeof state.profiles !== 'object') state.profiles = {};
      state.profiles[activeProfileKey()] = slice;
      applyProfileToState(slice);
      state.netease = oldN || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
      state.qq = oldQ || defaultQqMeta();
      state.themePref = pref;
      state.dynamicColor = dyn;
      state.mixWithOthers = mix;
      state.taxonomy = tax;
      saveState();
      ui.selected.clear();
      ui.joinKeys = null;
      ui.filter = 'all';
      ui.query = '';
      ui.categoryFilter = null;
      ui.tab = 'likes';
      render();
      showToast(active === 'qq' ? '已清空当前账号数据' : '已恢复示例数据');
      haptic();
    });
  }

  // ── 网易云账号与同步 ──────────────────────────────────
  function mergeNativeAccount() {
    if (!bridge) return;
    let changed = false;
    try {
      if (typeof bridge.getNeteaseAccount === 'function') {
        const a = JSON.parse(bridge.getNeteaseAccount() || '{}');
        if (a && typeof a === 'object') {
          const cur = state.netease || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
          const logged = !!a.loggedIn;
          const nick = logged ? String(a.nickname || '网易云用户') : '';
          const uid = logged ? String(a.userId || '') : '';
          const vip = !!(logged && a.vip);
          if (logged && uid) ensureAccountProfile('netease', uid);
          if (!!cur.loggedIn !== logged || (logged && (cur.nickname !== nick || cur.userId !== uid || !!cur.vip !== vip))) {
            const sameAcc = logged && cur.loggedIn && String(cur.userId || '') === uid;
            state.netease = { loggedIn: logged, nickname: nick, userId: uid, lastSyncAt: sameAcc ? (cur.lastSyncAt || 0) : 0, vip: vip };
            changed = true;
          }
        }
      }
    } catch (e) {}
    try {
      if (typeof bridge.getQqAccount === 'function') {
        const a = JSON.parse(bridge.getQqAccount() || '{}');
        if (a && typeof a === 'object') {
          const cur = state.qq || defaultQqMeta();
          const logged = !!a.loggedIn;
          const nick = logged ? String(a.nickname || 'QQ 音乐账号') : '';
          const uid = logged ? String(a.userId || '') : '';
          const vip = !!(logged && a.vip);
          if (logged && uid) ensureAccountProfile('qq', uid);
          if (!!cur.loggedIn !== logged || (logged && (cur.nickname !== nick || cur.userId !== uid || !!cur.vip !== vip))) {
            const sameAcc = logged && cur.loggedIn && String(cur.userId || '') === uid;
            state.qq = { loggedIn: logged, nickname: nick, userId: uid, lastSyncAt: sameAcc ? (cur.lastSyncAt || 0) : 0, vip: vip };
            changed = true;
          }
        }
      }
    } catch (e) {}
    if (changed) saveState();
  }
  // ── v0.5.2：网易云登录选择弹层 / 手机号验证 / 扫码入口 ──────
  let neteaseSms = { cc: '86', phone: '', code: '', sending: false, logging: false, countdownUntil: 0, needVerify: false, error: '', hint: '' };
  let neteaseSmsTimer = null;
  const NETEASE_SMS_CODE_MAX = 6;
  const NETEASE_SMS_CODE_RE = /^(?:\d{4}|\d{6})$/;
  const NETEASE_SMS_CODE_HINT = '请输入 4 位或 6 位验证码';
  function neteasePhoneDigits(v) {
    return String(v == null ? '' : v).replace(/[^0-9]/g, '');
  }
  function neteasePhoneValid() {
    const digits = neteasePhoneDigits(neteaseSms.phone);
    if (neteaseSms.cc === '86') return /^1\d{10}$/.test(digits);
    return digits.length >= 6 && digits.length <= 12;
  }
  function stopNeteaseSmsTimer() {
    if (neteaseSmsTimer) { clearInterval(neteaseSmsTimer); neteaseSmsTimer = null; }
  }
  function resetNeteaseSms() {
    stopNeteaseSmsTimer();
    neteaseSms = { cc: '86', phone: '', code: '', sending: false, logging: false, countdownUntil: 0, needVerify: false, error: '', hint: '' };
  }
  function openNeteaseLoginChoice() {
    resetNeteaseSms();
    ui.sheet = 'netease-login-choice';
    const root = qs('#sheet-root');
    if (!root) return;
    root.innerHTML = '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet login-choice-sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">登录网易云音乐</div><div class="sheet-sub">选择登录方式：手机号在 App 内验证，扫码走 App 内官方登录页</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="login-choice-list">' +
        '<button class="login-opt" type="button" data-action="nt-login-phone"><span class="login-opt-icon">' + icon('phone') + '</span><span class="login-opt-main"><b>手机号验证</b><span>用手机号接收短信验证码登录</span></span>' + icon('chevron-right') + '</button>' +
        '<button class="login-opt" type="button" data-action="nt-login-qr"><span class="login-opt-icon">' + icon('scan') + '</span><span class="login-opt-main"><b>扫码登录</b><span>打开 App 内官方登录页扫码确认</span></span>' + icon('chevron-right') + '</button>' +
      '</div>' +
      '<button class="login-web-link" type="button" data-action="nt-login-web">改用网页登录</button>' +
    '</div>';
    syncBodyLock();
  }
  function neteasePhoneSheetHtml() {
    const ccList = [['86', '+86 大陆'], ['852', '+852 香港'], ['853', '+853 澳门'], ['886', '+886 台湾']];
    const remaining = Math.max(0, Math.ceil((neteaseSms.countdownUntil - Date.now()) / 1000));
    let sendLabel = '获取验证码';
    if (neteaseSms.sending) sendLabel = '发送中…';
    else if (remaining > 0) sendLabel = '重新获取 (' + remaining + 's)';
    const loginLabel = neteaseSms.logging ? '登录中…' : '登录';
    const chips = ccList.map(function (c) {
      return '<button class="login-cc-chip ' + (neteaseSms.cc === c[0] ? 'active' : '') + '" type="button" data-action="nt-cc" data-cc="' + c[0] + '">' + c[1] + '</button>';
    }).join('');
    const msg = neteaseSms.error ? '<div class="login-error" id="nt-phone-msg">' + esc(neteaseSms.error) + '</div>' : (neteaseSms.hint ? '<div class="login-hint" id="nt-phone-msg">' + esc(neteaseSms.hint) + '</div>' : '<div class="login-hint" id="nt-phone-msg"></div>');
    const verifyBox = neteaseSms.needVerify ? '<div class="login-verify-box"><b>网易云要求完成安全验证</b><span>当前网络暂时无法直接短信登录，请改用扫码登录或网页登录。</span><div class="login-verify-actions"><button class="btn btn-secondary btn-sm" type="button" data-action="nt-login-qr">改用扫码登录</button><button class="btn btn-secondary btn-sm" type="button" data-action="nt-login-web">改用网页登录</button></div></div>' : '';
    return '<div class="sheet-backdrop" data-action="close-sheet"></div><div class="sheet login-phone-sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div><div class="sheet-head"><div><div class="sheet-title">手机号验证</div><div class="sheet-sub">用网易云绑定的手机号接收验证码，全程在 App 内完成</div></div><button class="sheet-close" type="button" data-action="close-sheet" aria-label="关闭">' + icon('x') + '</button></div>' +
      '<div class="login-phone-form">' +
        '<div class="login-field-label">国家/地区</div>' +
        '<div class="login-cc-chips">' + chips + '</div>' +
        '<div class="login-field-label">手机号</div>' +
        '<input class="login-input" id="nt-phone-input" type="tel" inputmode="numeric" autocomplete="off" maxlength="15" placeholder="请输入手机号" value="' + attr(neteasePhoneDigits(neteaseSms.phone)) + '">' +
        '<div class="login-field-label">验证码</div>' +
        '<div class="login-code-row"><input class="login-input login-code-input" id="nt-code-input" type="tel" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="4 位或 6 位验证码" value="' + attr(neteasePhoneDigits(neteaseSms.code)) + '"><button class="btn btn-secondary login-send-btn" id="nt-send-btn" type="button" data-action="nt-phone-send"' + (neteaseSms.sending || remaining > 0 ? ' disabled' : '') + '>' + esc(sendLabel) + '</button></div>' +
        msg + verifyBox +
        '<button class="btn btn-primary btn-block login-submit-btn" id="nt-login-btn" type="button" data-action="nt-phone-login"' + (neteaseSms.logging ? ' disabled' : '') + '>' + esc(loginLabel) + '</button>' +
        '<button class="login-web-link" type="button" data-action="nt-choice-back">返回其他登录方式</button>' +
      '</div>' +
    '</div>';
  }
  function renderNeteasePhoneSheet() {
    const root = qs('#sheet-root');
    if (root && ui.sheet === 'netease-phone') root.innerHTML = neteasePhoneSheetHtml();
  }
  function openNeteasePhoneSheet(keepState) {
    if (!keepState) resetNeteaseSms();
    ui.sheet = 'netease-phone';
    renderNeteasePhoneSheet();
    syncBodyLock();
  }
  function updateNeteasePhoneButtons() {
    const sendBtn = qs('#nt-send-btn');
    if (sendBtn) {
      const remaining = Math.max(0, Math.ceil((neteaseSms.countdownUntil - Date.now()) / 1000));
      const text = neteaseSms.sending ? '发送中…' : (remaining > 0 ? '重新获取 (' + remaining + 's)' : '获取验证码');
      if (sendBtn.textContent !== text) sendBtn.textContent = text;
      const disabled = !!neteaseSms.sending || remaining > 0;
      if (sendBtn.disabled !== disabled) sendBtn.disabled = disabled;
    }
    const loginBtn = qs('#nt-login-btn');
    if (loginBtn) {
      const text = neteaseSms.logging ? '登录中…' : '登录';
      if (loginBtn.textContent !== text) loginBtn.textContent = text;
      const disabled = !!neteaseSms.logging;
      if (loginBtn.disabled !== disabled) loginBtn.disabled = disabled;
    }
  }
  function setNeteaseSmsMessage(text, isError) {
    neteaseSms.error = isError ? (text || '') : '';
    neteaseSms.hint = isError ? '' : (text || '');
    const el = qs('#nt-phone-msg');
    if (el) {
      el.textContent = text || '';
      el.className = isError ? 'login-error' : 'login-hint';
    }
  }
  function startNeteaseSmsCountdown(seconds) {
    stopNeteaseSmsTimer();
    neteaseSms.countdownUntil = Date.now() + Math.max(0, seconds) * 1000;
    updateNeteasePhoneButtons();
    neteaseSmsTimer = setInterval(function () {
      if (ui.sheet !== 'netease-phone') { stopNeteaseSmsTimer(); return; }
      updateNeteasePhoneButtons();
      if (Date.now() >= neteaseSms.countdownUntil) stopNeteaseSmsTimer();
    }, 250);
  }
  function neteaseSmsSendAction() {
    if (neteaseSms.sending) return;
    const digits = neteasePhoneDigits(neteaseSms.phone);
    neteaseSms.phone = digits;
    if (!neteasePhoneValid()) {
      setNeteaseSmsMessage(neteaseSms.cc === '86' ? '请输入 11 位手机号' : '请输入正确的手机号', true);
      haptic();
      return;
    }
    if (Date.now() < neteaseSms.countdownUntil) return;
    if (!bridge || typeof bridge.neteaseSmsSend !== 'function') { setNeteaseSmsMessage('当前环境不支持手机号登录', true); return; }
    neteaseSms.sending = true;
    setNeteaseSmsMessage('', false);
    updateNeteasePhoneButtons();
    haptic();
    try {
      bridge.neteaseSmsSend(JSON.stringify({ phone: digits, ctcode: neteaseSms.cc }));
    } catch (e) {
      neteaseSms.sending = false;
      setNeteaseSmsMessage('发送验证码失败', true);
      updateNeteasePhoneButtons();
    }
  }
  function neteaseSmsLoginAction() {
    if (neteaseSms.logging) return;
    const digits = neteasePhoneDigits(neteaseSms.phone);
    const code = neteasePhoneDigits(neteaseSms.code);
    neteaseSms.phone = digits;
    neteaseSms.code = code;
    if (!neteasePhoneValid()) { setNeteaseSmsMessage(neteaseSms.cc === '86' ? '请输入 11 位手机号' : '请输入正确的手机号', true); return; }
    if (!NETEASE_SMS_CODE_RE.test(code)) { setNeteaseSmsMessage(NETEASE_SMS_CODE_HINT, true); return; }
    if (!bridge || typeof bridge.neteaseSmsLogin !== 'function') { setNeteaseSmsMessage('当前环境不支持手机号登录', true); return; }
    neteaseSms.logging = true;
    neteaseSms.needVerify = false;
    setNeteaseSmsMessage('正在登录…', false);
    updateNeteasePhoneButtons();
    haptic();
    try {
      bridge.neteaseSmsLogin(JSON.stringify({ phone: digits, code: code, ctcode: neteaseSms.cc }));
    } catch (e) {
      neteaseSms.logging = false;
      setNeteaseSmsMessage('登录失败', true);
      updateNeteasePhoneButtons();
    }
  }
  window.__onNeteaseSmsSent = function (res) {
    if (typeof res === 'string') { try { res = JSON.parse(res); } catch (e) { res = null; } }
    neteaseSms.sending = false;
    if (ui.sheet !== 'netease-phone') { updateNeteasePhoneButtons(); return; }
    if (res && res.ok) {
      neteaseSms.needVerify = false;
      setNeteaseSmsMessage('验证码已发送，请注意查收短信', false);
      startNeteaseSmsCountdown(60);
      haptic();
      return;
    }
    neteaseSms.needVerify = !!(res && res.needVerify);
    if (neteaseSms.needVerify) {
      neteaseSms.error = '';
      neteaseSms.hint = '';
      renderNeteasePhoneSheet();
    } else {
      updateNeteasePhoneButtons();
      setNeteaseSmsMessage((res && res.message) || '发送验证码失败', true);
    }
  };
  function startNeteaseLogin() {
    if (state.activePlatform === 'qq') {
      if (!bridge || typeof bridge.openQqLogin !== 'function') { showToast('当前环境不支持登录 QQ 音乐'); return; }
      try { bridge.openQqLogin(); } catch (e) { showToast('无法打开 QQ 音乐登录'); }
      haptic();
      return;
    }
    if (!bridge || (typeof bridge.openNeteaseQrLogin !== 'function' && typeof bridge.neteaseSmsSend !== 'function' && typeof bridge.openNeteaseLogin !== 'function')) {
      showToast('当前环境不支持登录网易云');
      return;
    }
    openNeteaseLoginChoice();
    haptic();
  }
  function updateSyncMessage(msg) {
    ui.syncMessage = msg || '';
    const el = qs('#sync-progress-text');
    if (el) el.textContent = ui.syncMessage;
  }
  function showSyncSheet() {
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop"></div><div class="sheet sync-sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sync-body">' +
        spinnerHTML() +
        '<div class="sync-title">正在同步' + esc(pn()) + '数据</div>' +
        '<div class="sync-sub" id="sync-progress-text">' + esc(ui.syncMessage) + '</div>' +
        '<button class="btn btn-secondary btn-block" type="button" data-action="cancel-netease-sync" id="sync-cancel-btn">停止读取</button>' +
      '</div>' +
    '</div>';
    syncBodyLock();
  }
  function startNeteaseSync(opts) {
    if (!isLoggedIn()) { showToast('请先登录' + pn()); return; }
    const isQq = state.activePlatform === 'qq';
    const fetchMethod = isQq ? 'fetchQqLibrary' : 'fetchNeteaseLibrary';
    if (!bridge || typeof bridge[fetchMethod] !== 'function') { showToast('当前环境不支持同步' + pn() + '数据'); return; }
    if (ui.syncing) return;
    ui.syncAfter = opts && typeof opts.after === 'function' ? opts.after : null;
    ui.syncing = true;
    ui.syncMessage = '正在连接' + pn() + '…';
    showSyncSheet();
    haptic();
    try {
      bridge[fetchMethod]();
    } catch (e) {
      ui.syncing = false;
      qs('#sheet-root').innerHTML = '';
      syncBodyLock();
      showToast('无法开始同步');
    }
  }
  function cancelNeteaseSync() {
    if (!ui.syncing) return;
    if (bridge && typeof bridge.cancelNeteaseTask === 'function') {
      try { bridge.cancelNeteaseTask(); } catch (e) {}
    }
    updateSyncMessage('正在停止…');
    const btn = qs('#sync-cancel-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = '正在停止…';
    }
    haptic();
  }
  function applyNeteaseLibrary(res) {
    const syncPlatform = state.activePlatform === 'qq' ? 'qq' : 'netease';
    const pname = syncPlatform === 'qq' ? 'QQ 音乐' : '网易云音乐';
    const returnTab = ui.tab;
    const returnStep = state.wizard ? state.wizard.step : 0;
    const afterSync = ui.syncAfter || null;
    ui.syncAfter = null;
    const fetched = Array.isArray(res.likes) ? res.likes : [];
    const oldByKey = new Map();
    const oldBySongId = new Map();
    (state.likes || []).forEach(function (r) {
      if (r && r.key) oldByKey.set(r.key, r);
      if (r && r.songId) oldBySongId.set(String(r.songId), r);
    });
    const likes = [];
    const seenKeys = new Set();
    fetched.forEach(function (s) {
      if (!s || typeof s !== 'object') return;
      const title = String(s.title || s.name || '').trim();
      if (!title) return;
      const artist = String(s.artist || '').trim() || '未知歌手';
      const songId = s.songId != null ? String(s.songId) : '';
      // QQ 音乐里存在同名同歌手但不同歌曲 ID 的版本（如专辑版/现场版），
      // QQ 平台用 songId 作为唯一标识，避免按「歌名|歌手」折叠丢歌。
      const key = String(s.key || ((syncPlatform === 'qq' && songId) ? (title + '|' + artist + '|' + songId) : (title + '|' + artist)));
      if (seenKeys.has(key)) return;
      seenKeys.add(key);
      // v0.5.19：QQ 旧版占位歌曲被替换成新版 songId 后，按旧 songId 找回原分类。
      const prevKey = s.previousSongId ? (String(s.previousTitle || title) + '|' + String(s.previousArtist || artist) + '|' + String(s.previousSongId)) : '';
      const prev = oldByKey.get(key) || (prevKey ? oldByKey.get(prevKey) : null) || (songId ? oldBySongId.get(songId) : null) || (s.previousSongId ? oldBySongId.get(String(s.previousSongId)) : null);
      const labels = prev && Array.isArray(prev.labels) && prev.labels.length ? clone(prev.labels) : [{ big: UNCLS_BIG, small: UNCLS_SMALL }];
      likes.push({
        key: key,
        title: title,
        artist: artist,
        album: String(s.album || ''),
        year: s.year != null ? s.year : '',
        labels: labels,
        pending: prev ? !!prev.pending : false,
        songId: songId || (prev && prev.songId ? String(prev.songId) : ''),
        mid: s.mid != null ? String(s.mid) : (prev && prev.mid ? String(prev.mid) : ''),
        songType: Number.isFinite(Number(s.songType)) ? Number(s.songType) : (prev ? Number(prev.songType || 0) : 0),
        manual: prev ? prev.manual === true : false,
        source: prev ? (prev.source || (prev.manual === true ? 'manual' : 'rule')) : 'rule',
        confidence: prev ? Number(prev.confidence) || 0 : 0
      });
    });
    runAutoClassify(likes);
    setTimeout(scheduleOriginalArtistLookup, 800);
    const prevPlaylistsById = new Map();
    (state.playlists || []).forEach(function (p) { if (p && p.id != null) prevPlaylistsById.set(String(p.id), p); });
    const playlists = (Array.isArray(res.playlists) ? res.playlists : []).map(function (p, i) {
      const id = String(p.id || ('pl_' + i));
      const cache = PlaylistCache.mergeListFirst(p, syncPlatform === 'netease' ? prevPlaylistsById.get(id) : null, Number(p.count) || 0);
      const count = Number.isFinite(Number(p.count)) ? Number(p.count) : Math.max(cache.tracks.length, cache.trackIds.length);
      const songlistId = p.songlistId != null && String(p.songlistId).trim() ? String(p.songlistId).trim() : '';
      return { id: id, name: String(p.name || ('歌单 ' + (i + 1))), count: count, tracks: cache.tracks, trackIds: cache.trackIds, specialType: Number(p.specialType || 0), subscribed: !!p.subscribed, songlistId: songlistId, detailTracks: cache.detailTracks, detailFetchedAt: cache.detailFetchedAt, detailLoaded: cache.detailLoaded };
    });
    const oldMapping = state.mapping && typeof state.mapping === 'object' ? state.mapping : {};
    const mapping = {};
    let removedMappings = 0;
    Object.keys(oldMapping).forEach(function (cat) {
      const v = oldMapping[cat];
      if (v === SKIP) { mapping[cat] = SKIP; return; }
      if (v && typeof v === 'object' && v.playlistId) {
        const sameId = playlists.find(function (p) { return p.id === String(v.playlistId); });
        if (sameId) { mapping[cat] = { playlistId: sameId.id, playlistName: sameId.name, songlistId: sameId.songlistId || '' }; return; }
        const sameName = v.playlistName ? playlists.find(function (p) { return p.name === v.playlistName; }) : null;
        if (sameName) { mapping[cat] = { playlistId: sameName.id, playlistName: sameName.name, songlistId: sameName.songlistId || '' }; return; }
        // 目标歌单已不存在：不再保留失效映射，回到“未选歌单”
        removedMappings++;
      }
    });
    state.likes = likes;
    state.playlists = playlists;
    // 「我喜欢的音乐」(201) 的曲目缓存直接由同步到的喜欢列表生成，不额外请求
    const likedPl = playlists.find(function (p) { return String(p.id) === '201'; });
    if (likedPl) {
      if (!(likedPl.tracks || []).length) {
        likedPl.tracks = likes.map(function (l) { return String(l.title || '') + '|' + String(l.artist || ''); }).filter(function (x) { return x && x !== '|'; });
      }
      if (!(likedPl.trackIds || []).length) likedPl.trackIds = likes.map(function (l) { return String(l.songId || ''); }).filter(Boolean);
      likedPl.count = likes.length;
      likedPl.detailTracks = PlaylistCache.detailTracksFromLikes(likes);
      likedPl.detailFetchedAt = Date.now();
      likedPl.detailLoaded = true;
    }
    state.mapping = mapping;
    state.lastPlan = null;
    const acc = res.account && typeof res.account === 'object' ? res.account : {};
    const prevMeta = syncPlatform === 'qq' ? (state.qq || defaultQqMeta()) : (state.netease || { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false });
    const nextMeta = {
      loggedIn: true,
      nickname: String(acc.nickname || prevMeta.nickname || (syncPlatform === 'qq' ? 'QQ 音乐账号' : '网易云用户')),
      userId: String(acc.userId || prevMeta.userId || ''),
      lastSyncAt: Date.now(),
      vip: acc.vip != null ? !!acc.vip : !!prevMeta.vip
    };
    if (syncPlatform === 'qq') state.qq = normalizeQqMeta(nextMeta);
    else state.netease = normalizeNeteaseMeta(nextMeta);
    if (!state.wizard) state.wizard = defaultWizard();
    if (state.wizard.schemes) {
      // 目标歌单被删或改名时，同步改名的；找不到的留待向导里提示重选
      state.wizard.schemes.forEach(function (sc) {
        if (sc.target && sc.target.type === 'existing') {
          const pl = playlists.find(function (p) { return String(p.id) === String(sc.target.playlistId); });
          if (pl) sc.target.playlistName = pl.name;
        }
      });
    }
    saveState();
    ui.selected.clear();
    ui.joinKeys = null;
    ui.filter = 'all';
    ui.query = '';
    ui.categoryFilter = null;
    if (returnTab === 'wizard') {
      ui.tab = 'wizard';
      state.wizard.step = returnStep;
    } else if (returnTab === 'playlists') {
      ui.tab = 'playlists';
      ui.playlistDetail = null;
    } else if (returnTab === 'settings') {
      ui.tab = 'settings';
    } else {
      ui.tab = 'likes';
    }
    render();
    window.scrollTo(0, 0);
    const restored = Number(res.remapped) || 0;
    showToast('已从' + pname + '同步 ' + likes.length + ' 首喜欢 · ' + playlists.length + ' 个歌单' + (restored ? ' · 已恢复 ' + restored + ' 首旧版歌曲' : '') + (removedMappings ? ' · 已清理 ' + removedMappings + ' 条失效映射' : ''));
    haptic();
    if (afterSync) setTimeout(function () { try { afterSync(); } catch (e) {} }, 30);
  }
  function requestNeteaseLogout() {
    const isQq = state.activePlatform === 'qq';
    const pname = pn();
    openConfirm({
      title: '退出' + pname + '登录？',
      message: '只清除本机的' + pname + '登录会话。已经同步的喜欢歌曲、分类、歌单列表、映射和同步方案都会保留。',
      confirmText: '退出登录',
      cancelText: '取消'
    }, function () {
      if (isQq) {
        if (bridge && typeof bridge.logoutQq === 'function') {
          try { bridge.logoutQq(); return; } catch (e) {}
        }
        state.qq = defaultQqMeta();
      } else {
        if (bridge && typeof bridge.logoutNetease === 'function') {
          try { bridge.logoutNetease(); return; } catch (e) {}
        }
        state.netease = { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
      }
      saveState();
      render();
      showToast('已退出' + pname + '登录');
    });
  }
  window.__onNeteaseLogin = function (res) {
    if (!res || res.cancelled) {
      if (res && res.cancelled && res.from === 'qr' && !ui.sheet && state.activePlatform !== 'qq') {
        openNeteaseLoginChoice();
      }
      return;
    }
    if (!res.ok) {
      if (res.from === 'phone' && ui.sheet === 'netease-phone') {
        neteaseSms.logging = false;
        neteaseSms.needVerify = !!res.needVerify;
        if (neteaseSms.needVerify) {
          neteaseSms.error = '';
          neteaseSms.hint = '';
          renderNeteasePhoneSheet();
        } else {
          updateNeteasePhoneButtons();
          setNeteaseSmsMessage(res.error || res.message || '登录失败', true);
        }
        haptic();
        return;
      }
      showToast(res.error || res.message || '登录失败');
      return;
    }
    stopNeteaseSmsTimer();
    if (ui.sheet) closeSheet();
    const uid = String(res.userId || '');
    if (uid) ensureAccountProfile('netease', uid);
    const sameAcc = state.netease && state.netease.loggedIn && String(state.netease.userId || '') === uid;
    state.netease = {
      loggedIn: true,
      nickname: String(res.nickname || '网易云用户'),
      userId: uid,
      lastSyncAt: sameAcc ? ((state.netease && state.netease.lastSyncAt) || 0) : 0,
      vip: !!res.vip
    };
    saveState();
    if (ui.tab !== 'wizard') ui.tab = 'settings';
    render();
    window.scrollTo(0, 0);
    showToast('已登录：' + state.netease.nickname);
    haptic();
    requestVipRefresh();
    setTimeout(function () {
      if (state.activePlatform === 'netease' && state.netease && state.netease.loggedIn && !ui.syncing) startNeteaseSync();
    }, 420);
  };
  window.__onNeteaseLogout = function () {
    state.netease = { loggedIn: false, nickname: '', userId: '', lastSyncAt: 0, vip: false };
    stopPlayer(true);
    saveState();
    render();
    showToast('已退出网易云登录');
    haptic();
  };
  window.__onQqLogin = function (res) {
    if (!res || res.cancelled) return;
    if (!res.ok) { showToast(res.error || res.message || 'QQ 音乐登录失败'); haptic(); return; }
    const uid = String(res.userId || '');
    if (uid) ensureAccountProfile('qq', uid);
    const sameAcc = state.qq && state.qq.loggedIn && String(state.qq.userId || '') === uid;
    state.qq = normalizeQqMeta({
      loggedIn: true,
      nickname: String(res.nickname || 'QQ 音乐账号'),
      userId: uid,
      lastSyncAt: sameAcc ? ((state.qq && state.qq.lastSyncAt) || 0) : 0,
      vip: !!res.vip
    });
    saveState();
    render();
    window.scrollTo(0, 0);
    showToast('已登录：' + state.qq.nickname);
    haptic();
    requestVipRefresh();
    setTimeout(function () {
      if (state.activePlatform === 'qq' && state.qq && state.qq.loggedIn && !ui.syncing) startNeteaseSync();
    }, 420);
  };
  window.__onQqLogout = function (res) {
    state.qq = defaultQqMeta();
    stopPlayer(true);
    saveState();
    render();
    showToast('已退出 QQ 音乐登录');
    haptic();
  };

  window.__onNeteaseProgress = function (msg) {
    if (!ui.syncing) return;
    updateSyncMessage(String(msg || ''));
  };
  window.__onNeteaseLibrary = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    ui.syncing = false;
    ui.syncMessage = '';
    qs('#sheet-root').innerHTML = '';
    syncBodyLock();
    if (!res || !res.ok) {
      if (res && res.cancelled) showToast('已停止读取');
      else if (res && res.expired) {
        const cur = currentAccount();
        setCurrentAccount({ loggedIn: false, nickname: '', userId: '', lastSyncAt: cur.lastSyncAt || 0 });
        saveState();
        render();
        showToast('登录已失效，请重新扫码登录');
      } else showToast('同步失败：' + ((res && res.message) || '未知错误'));
      if (typeof window.__onTransferSyncFailed === 'function') window.__onTransferSyncFailed();
      return;
    }
    applyNeteaseLibrary(res);
  };

  // ── 网易云歌单写入（v0.2.1） ──────────────────────────
  function buildWritePlan() {
    if (!ui.preview) return null;
    const groups = [];
    ui.preview.groups.forEach(function (g) {
      if (g.status !== 'ready' || !g.resolve.target) return;
      const songs = (g.willAddRows || []).map(function (r) {
        return { songId: String(r.songId || ''), mid: String(r.mid || ''), songType: Number(r.songType || 0), title: r.title || '', artist: r.artist || '' };
      });
      if (!songs.length) return;
      groups.push({
        category: g.category,
        playlistId: String(g.resolve.target.id),
        playlistName: g.resolve.target.name,
        songs: songs
      });
    });
    if (!groups.length) return null;
    return { groups: groups };
  }
  function requestWritePlan() {
    if (ui.writing) return;
    if (!ui.preview) return;
    if (!isLoggedIn()) { showToast('请先在设置里登录' + pn()); return; }
    const isQq = state.activePlatform === 'qq';
    const writeMethod = isQq ? 'writeQqPlan' : 'writeNeteasePlan';
    if (!bridge || typeof bridge[writeMethod] !== 'function') { showToast('当前环境不支持写入歌单'); return; }
    const plan = buildWritePlan();
    if (!plan) { showToast('没有可写入的新增歌曲'); return; }
    const total = plan.groups.reduce(function (n, g) { return n + g.songs.length; }, 0);
    const detailLines = plan.groups.slice(0, 8).map(function (g) {
      return g.category + ' → ' + g.playlistName + '：' + g.songs.length + ' 首';
    });
    let detailText = detailLines.join('\n');
    if (plan.groups.length > 8) detailText += '\n…… 另有 ' + (plan.groups.length - 8) + ' 个分类';
    const batchNote = isQq
      ? '每批最多 50 首、间隔约 1 秒；可随时停止；QQ 音乐接口不支持重命名歌单或清空整个歌单。'
      : '每批最多 20 首、间隔约 2–3 秒；可随时停止，触发网易云风控会立即中止当前写入，稍后可直接重试。';
    openConfirm({
      title: '确认写入' + pn() + '歌单？',
      sub: total + ' 首 · ' + plan.groups.length + ' 个歌单',
      message: '只追加不删除，不会移除目标歌单里已有的任何歌曲；已在歌单里的歌曲不会重复提交。\n\n' + detailText + '\n\n' + batchNote,
      confirmText: '开始写入',
      cancelText: '取消'
    }, function () { startNeteaseWrite(plan); });
  }
  function updateWriteMessage(msg) {
    ui.writeMessage = msg || '';
    const el = qs('#write-progress-text');
    if (el) el.textContent = ui.writeMessage;
  }
  function showWriteSheet() {
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop"></div><div class="sheet sync-sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sync-body">' +
        spinnerHTML() +
        '<div class="sync-title">正在写入' + esc(pn()) + '歌单</div>' +
        '<div class="sync-sub" id="write-progress-text">' + esc(ui.writeMessage) + '</div>' +
        '<button class="btn btn-secondary btn-block" type="button" data-action="cancel-netease-write" id="write-cancel-btn">停止写入</button>' +
      '</div>' +
    '</div>';
    syncBodyLock();
  }
  function startNeteaseWrite(plan, context) {
    if (ui.writing) return;
    const isQq = state.activePlatform === 'qq';
    const writeMethod = isQq ? 'writeQqPlan' : 'writeNeteasePlan';
    if (!bridge || typeof bridge[writeMethod] !== 'function') { showToast('当前环境不支持写入歌单'); return; }
    ui.writing = true;
    ui.writeContext = context || { kind: 'join' };
    ui.lastWriteOk = null;
    ui.writeMessage = '正在验证' + pn() + '账号…';
    showWriteSheet();
    haptic();
    try {
      bridge[writeMethod](JSON.stringify(plan));
    } catch (e) {
      ui.writing = false;
      ui.writeMessage = '';
      qs('#sheet-root').innerHTML = '';
      syncBodyLock();
      showToast('无法开始写入歌单');
    }
  }
  function cancelNeteaseWrite() {
    if (!ui.writing) return;
    if (bridge && typeof bridge.cancelNeteaseWrite === 'function') {
      try { bridge.cancelNeteaseWrite(); } catch (e) {}
    }
    updateWriteMessage('正在停止，等待当前批次结束…');
    const btn = qs('#write-cancel-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = '正在停止…';
    }
    haptic();
  }
  function applyWriteResult(res) {
    const ctx = ui.writeContext || { kind: 'join' };
    const skippedInvalidTotal = Number(res.skippedInvalid) || (Array.isArray(res.skipped) ? res.skipped.length : 0);
    (res.groups || []).forEach(function (g) {
      const pid = String(g.playlistId || '');
      const ids = Array.isArray(g.addedIds) ? g.addedIds.map(String) : [];
      let pl = state.playlists.find(function (p) { return String(p.id) === pid; });
      if (!pl && pid && (g.created || ids.length || (Number(g.ok) || 0) > 0)) {
        pl = { id: pid, name: String(g.playlistName || g.createName || '新歌单'), count: 0, tracks: [], trackIds: [], specialType: 0, subscribed: false, songlistId: String(g.songlistId || '') };
        state.playlists.push(pl);
      }
      if (!pl) return;
      if (g.songlistId && String(g.songlistId)) pl.songlistId = String(g.songlistId);
      if (ids.length) {
        const set = new Set((pl.trackIds || []).map(String));
        ids.forEach(function (id) { set.add(String(id)); });
        pl.trackIds = Array.from(set);
      }
      pl.count = Math.max(Number(pl.count) || 0, (pl.trackIds || []).length);
    });
    if (ctx.kind === 'wizard') {
      const w = wz();
      const plan = ctx.plan || { groups: [] };
      const outGroups = (res.groups || []).map(function (g) {
        const pg = (plan.groups || []).find(function (p) {
          return (g.schemeId && p.schemeId === g.schemeId) || (p.playlistName === g.playlistName && p.category === g.category);
        }) || {};
        const sc = w.schemes.find(function (x) { return x.id === g.schemeId; });
        if (g.created && g.playlistId && sc) sc.target = { type: 'existing', playlistId: String(g.playlistId), playlistName: String(g.playlistName || sc.name) };
        return {
          schemeId: g.schemeId || '',
          category: g.category || pg.category || '',
          playlistId: String(g.playlistId || ''),
          playlistName: String(g.playlistName || pg.playlistName || ''),
          created: !!g.created,
          submitted: Number(g.submitted) || 0,
          ok: Number(g.ok) || 0,
          failedCount: Number(g.failedCount) || 0,
          addedIds: (g.addedIds || []).map(String),
          songs: (pg.songs || []).map(function (x) { return { songId: String(x.songId || ''), title: x.title || '', artist: x.artist || '' }; })
        };
      });
      w.lastResult = {
        at: Date.now(), ok: !!res.ok,
        totalSubmitted: Number(res.totalSubmitted) || 0,
        totalOk: Number(res.totalOk) || 0,
        totalSkippedInvalid: skippedInvalidTotal,
        totalFailed: Number(res.totalFailed) || 0,
        cancelled: !!res.cancelled,
        riskBlocked: !!res.riskBlocked,
        groups: outGroups
      };
      w.lastVerify = null;
    } else if (ctx.kind === 'wizard-fix') {
      const w = wz();
      const plan = ctx.plan || { groups: [] };
      if (w.lastResult) {
        (res.groups || []).forEach(function (rg) {
          const pg = (plan.groups || []).find(function (p) {
            return (rg.schemeId && p.schemeId === rg.schemeId) || (p.playlistId === String(rg.playlistId) && p.category === rg.category);
          }) || {};
          const g = (w.lastResult.groups || []).find(function (x) {
            return (pg.schemeId && String(x.schemeId || '') === String(pg.schemeId)) || (String(x.playlistId || '') === String(rg.playlistId || pg.playlistId || '') && String(x.category || '') === String(rg.category || pg.category || ''));
          });
          if (!g) return;
          const okN = Number(rg.ok) || 0;
          let added = (rg.addedIds || []).map(String);
          if (!added.length && okN > 0) {
            added = (pg.songs || []).slice(0, okN).map(function (x) { return String(x.songId || ''); }).filter(Boolean);
          }
          g.submitted = (Number(g.submitted) || 0) + (Number(rg.submitted) || 0);
          g.ok = (Number(g.ok) || 0) + okN;
          g.failedCount = Math.max(0, (Number(g.failedCount) || 0) - okN);
          const oldAdded = new Set((g.addedIds || []).map(String));
          added.forEach(function (id) { oldAdded.add(String(id)); });
          g.addedIds = Array.from(oldAdded);
          // 把本次补写的歌曲并入该组 songs（去重），并补进本地歌单缓存
          const have = new Set((g.songs || []).map(function (x) { return String(x.songId || '') + '|' + String(x.title || '') + '|' + String(x.artist || ''); }));
          (pg.songs || []).forEach(function (x) {
            const k = String(x.songId || '') + '|' + String(x.title || '') + '|' + String(x.artist || '');
            if (!have.has(k)) { g.songs = g.songs || []; g.songs.push(x); have.add(k); }
          });
          const pl = state.playlists.find(function (p) { return String(p.id) === String(rg.playlistId || pg.playlistId || ''); });
          if (pl) {
            const keys = new Set(pl.tracks || []);
            (pg.songs || []).forEach(function (x) {
              const sid = String(x.songId || '');
              if (added.indexOf(sid) >= 0) keys.add(String(x.title || '') + '|' + String(x.artist || ''));
            });
            pl.tracks = Array.from(keys);
            pl.detailFetchedAt = 0;
          }
          // 更新核对结果：已补写成功的从缺失移到已在歌单
          if (w.lastVerify) {
            const vg = (w.lastVerify.groups || []).find(function (x) {
              return (pg.schemeId && String(x.schemeId || '') === String(pg.schemeId)) || (String(x.playlistId || '') === String(rg.playlistId || pg.playlistId || '') && String(x.category || '') === String(rg.category || pg.category || ''));
            });
            if (vg && !vg.deleted && added.length) {
              const aSet = new Set(added.map(String));
              const remain = [];
              let moved = 0;
              (vg.missingSongs || (vg.missing || []).map(function (t) { return { songId: '', title: t, artist: '' }; })).forEach(function (ms) {
                const msid = String(ms.songId || '');
                let hit = msid && aSet.has(msid);
                if (!hit) {
                  const like = state.likes.find(function (l) { return String(l.title || '') === String(ms.title || '') && String(l.artist || '') === String(ms.artist || ''); });
                  if (like && like.songId && aSet.has(String(like.songId))) hit = true;
                }
                if (hit) moved++; else remain.push(ms);
              });
              vg.present = Math.min(Number(vg.total) || 0, (Number(vg.present) || 0) + moved);
              vg.missingSongs = remain;
              vg.missingIds = remain.map(function (x) { return String(x.songId || ''); });
              vg.missing = remain.map(function (x) { return x.title || '未知歌曲'; });
            }
          }
        });
        const groupsNow = w.lastResult.groups || [];
        w.lastResult.totalSubmitted = (Number(w.lastResult.totalSubmitted) || 0) + (Number(res.totalSubmitted) || 0);
        w.lastResult.totalOk = (Number(w.lastResult.totalOk) || 0) + (Number(res.totalOk) || 0);
        w.lastResult.totalFailed = groupsNow.reduce(function (n, g) { return n + (Number(g.failedCount) || 0); }, 0);
        w.lastResult.totalSkippedInvalid = (Number(w.lastResult.totalSkippedInvalid) || 0) + skippedInvalidTotal;
        w.lastResult.cancelled = !!res.cancelled;
        w.lastResult.riskBlocked = !!res.riskBlocked;
        w.lastResult.at = Date.now();
        w.lastResult.fixedAt = Date.now();
        if (w.lastVerify) {
          w.lastVerify.totalPresent = (w.lastVerify.groups || []).reduce(function (n, vg) { return n + (Number(vg.present) || 0); }, 0);
          w.lastVerify.totalSongs = (w.lastVerify.groups || []).reduce(function (n, vg) { return n + (Number(vg.total) || 0); }, 0);
          w.lastVerify.at = Date.now();
        }
      }
    } else if (ui.preview) {
      const p = ui.preview;
      state.lastPlan = {
        createdAt: p.createdAt,
        savedAt: Date.now(),
        stats: clone(p.stats),
        writtenAt: Date.now(),
        result: {
          totalSubmitted: Number(res.totalSubmitted) || 0,
          totalOk: Number(res.totalOk) || 0,
          totalSkippedInvalid: skippedInvalidTotal,
          totalFailed: Number(res.totalFailed) || 0,
          cancelled: !!res.cancelled,
          riskBlocked: !!res.riskBlocked
        }
      };
    }
    saveState();
  }
  function showWriteResultSheet(res) {
    ui.sheet = 'write-result';
    syncBodyLock();
    const ok = !!(res && res.ok);
    if (!ok) {
      const msg = (res && res.message) ? res.message : '写入歌单失败';
      qs('#sheet-root').innerHTML = '<div class="sheet-backdrop"></div><div class="sheet" role="dialog" aria-modal="true">' +
        '<div class="sheet-handle"></div><div class="sheet-scroll"><div class="write-result">' +
          '<div class="write-result-icon danger">' + icon('alert') + '</div>' +
          '<div class="write-result-title">无法写入歌单</div>' +
          '<div class="write-result-sub">' + esc(msg) + '</div>' +
        '</div></div>' +
        '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="close-write-result">知道了</button></div>' +
      '</div>';
      return;
    }
    const failed = Array.isArray(res.failed) ? res.failed : [];
    const skippedInvalid = Number(res.totalSkippedInvalid != null ? res.totalSkippedInvalid : (res.skippedInvalid || (Array.isArray(res.skipped) ? res.skipped.length : 0))) || 0;
    let iconName = 'check-circle', iconCls = '', title = '写入完成';
    let sub = '已将 ' + (res.totalOk || 0) + ' 首新增到目标歌单。' + (skippedInvalid ? '已跳过 ' + skippedInvalid + ' 首失效曲。' : '');
    if (res.riskBlocked) {
      iconName = 'alert'; iconCls = 'danger'; title = '已因风控停止写入';
      sub = '已成功写入 ' + (res.totalOk || 0) + ' 首，其余未提交。本次写入已停止，稍后可直接重试。';
    } else if (res.cancelled) {
      iconName = 'alert'; iconCls = 'warn'; title = '已停止写入';
      sub = '已成功写入 ' + (res.totalOk || 0) + ' 首，未提交的歌曲没有改动。';
    } else if ((res.totalFailed || 0) > 0) {
      iconName = 'alert'; iconCls = 'warn'; title = '写入完成，但有失败';
      sub = '成功新增 ' + (res.totalOk || 0) + ' 首，失败 ' + (res.totalFailed || 0) + ' 首。' + (skippedInvalid ? '另跳过失效 ' + skippedInvalid + ' 首。' : '');
    }
    let failHtml = '';
    if (failed.length) {
      const items = failed.slice(0, 60).map(function (f) {
        return '<div class="write-fail-item"><div class="write-fail-title">' + esc(f.title || '未知歌曲') + (f.artist ? ' · ' + esc(f.artist) : '') + '</div>' +
          '<div>' + esc(f.playlistName || '') + ' · ' + esc(f.reason || '失败') + '</div></div>';
      }).join('');
      failHtml = '<div class="write-fail-list">' + items + (failed.length > 60 ? '<div class="write-fail-item">…… 另有 ' + (failed.length - 60) + ' 首失败未展开</div>' : '') + '</div>';
    }
    qs('#sheet-root').innerHTML = '<div class="sheet-backdrop"></div><div class="sheet" role="dialog" aria-modal="true">' +
      '<div class="sheet-handle"></div>' +
      '<div class="sheet-scroll"><div class="write-result">' +
        '<div class="write-result-icon ' + iconCls + '">' + icon(iconName) + '</div>' +
        '<div class="write-result-title">' + esc(title) + '</div>' +
        '<div class="write-result-sub">' + esc(sub) + '</div>' +
        '<div class="write-result-stats four">' +
          '<div class="rstat"><b>' + (res.totalOk || 0) + '</b><span>成功新增</span></div>' +
          '<div class="rstat"><b>' + skippedInvalid + '</b><span>跳过失效</span></div>' +
          '<div class="rstat"><b>' + (res.totalFailed || 0) + '</b><span>失败</span></div>' +
          '<div class="rstat"><b>' + (res.totalSubmitted || 0) + '</b><span>已提交</span></div>' +
        '</div>' + failHtml +
      '</div></div>' +
      '<div class="sheet-footer"><button class="btn btn-primary btn-block" type="button" data-action="close-write-result">完成</button></div>' +
    '</div>';
  }
  function closeWriteResult() {
    ui.sheet = null;
    qs('#sheet-root').innerHTML = '';
    syncBodyLock();
    const ctx = ui.writeContext || { kind: 'join' };
    ui.writeContext = null;
    const ok = ui.lastWriteOk;
    ui.lastWriteOk = null;
    closePreview();
    if (ctx.kind === 'wizard') {
      const w = wz();
      if (ok && Array.isArray(w.schemes)) w.schemes = w.schemes.filter(function (sc) { return rowsForScheme(sc).length > 0; });
      w.step = ok ? 5 : 4;
      saveState();
      ui.tab = 'wizard';
      render();
      window.scrollTo(0, 0);
      haptic();
      return;
    }
    if (ctx.kind === 'wizard-fix') {
      const w = wz();
      w.step = 5;
      saveState();
      ui.tab = 'wizard';
      render();
      window.scrollTo(0, 0);
      showToast(ok ? '缺失歌曲已补写，已更新核对结果' : '补写未完成，请重新核对后再试');
      haptic();
      return;
    }
    ui.tab = 'join';
    render();
    window.scrollTo(0, 0);
    haptic();
  }
  window.__onNeteaseWriteProgress = function (msg) {
    if (!ui.writing) return;
    updateWriteMessage(String(msg || ''));
  };
  window.__onNeteaseWriteResult = function (raw) {
    let res = null;
    try { res = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) {}
    ui.writing = false;
    ui.writeMessage = '';
    qs('#sheet-root').innerHTML = '';
    ui.lastWriteOk = !!(res && res.ok);
    if (!res || !res.ok) {
      showWriteResultSheet(res && typeof res === 'object' ? res : { ok: false, message: '写入结果解析失败' });
      return;
    }
    applyWriteResult(res);
    showWriteResultSheet(res);
    haptic();
  };

  // ── 导航与返回 ─────────────────────────────────────────
  function setTab(tab) {
    if (tab === 'library') {
      tab = ui.libraryView === 'playlists' ? 'playlists' : 'likes';
      if (ui.tab === 'join') ui.joinKeys = null;
    } else if (tab === 'profile') {
      tab = 'settings';
    }
    if (['wizard', 'playlists', 'likes', 'taxonomy', 'settings', 'join'].indexOf(tab) < 0) return;
    if (tab === 'likes') ui.libraryView = 'likes';
    if (tab === 'playlists') ui.libraryView = 'playlists';
    if (ui.tab === 'join' && tab !== 'join') ui.joinKeys = null;
    if (ui.wizardMergeMode) wizardMergeReset();
    if (tab === 'taxonomy' && !ui.taxDraft) { ui.taxDraft = clone(state.taxonomy); ui.taxRenames = []; ui.taxSel = null; ui.taxDirty = false; ui.taxQuery = ''; ui.taxCollapsed = {}; ui.taxUndo = []; ui.taxLog = []; }
    if (tab === 'playlists') { ui.playlistSel = null; ui.playlistDetail = null; ui.playlistLoading = false; ui.playlistLoadError = ''; ui.playlistAddMode = false; ui.playlistPickSet = null; ui.playlistTrackSel = new Set(); }
    if (tab !== 'playlists' && ui.plSelMode) { ui.plSelMode = false; ui.plPick = new Set(); ui.plMerge = null; ui.plMergeTargetId = ''; ui.plMergeDelSrc = false; ui.plMergeName = ''; }
    const prevTab = ui.tab;
    ui.tab = tab;
    render({ enter: tab !== prevTab });
    window.scrollTo(0, 0);
    haptic();
  }
  window.__handleBack = function () {
    if (ui.writing) { cancelNeteaseWrite(); return true; }
    if (ui.actionBusy) { if (ui.actionCancelable) cancelNeteaseAction(); return true; }
    if (ui.sheet === 'write-result') { closeWriteResult(); return true; }
    if (ui.sheet) { closeSheet(); return true; }
    if (artistView.open) { closeArtistPage(); return true; }
    if (player.fullOpen) { closeFullPlayer(); return true; }
    if (ui.syncing) { cancelNeteaseSync(); return true; }
    if (ui.preview) { closePreview(); return true; }
    if (ui.tab === 'wizard' && ui.wizardMergeMode) { wizardMergeCancel(); return true; }
    if (ui.tab === 'wizard' && wz().step > 0 && wz().step < 5) { wizardBack(); return true; }
    if (ui.tab === 'playlists' && ui.plSelMode) { exitPlaylistSel(); return true; }
    if (ui.tab === 'playlists' && ui.playlistSel) { closePlaylistDetail(); return true; }
    if (ui.tab === 'join') { ui.tab = 'likes'; ui.joinKeys = null; render({ enter: true }); window.scrollTo(0, 0); return true; }
    if (ui.tab === 'taxonomy') { ui.tab = 'settings'; render({ enter: true }); window.scrollTo(0, 0); return true; }
    if (ui.tab === 'playlists') { ui.tab = 'likes'; ui.libraryView = 'likes'; render({ enter: true }); window.scrollTo(0, 0); return true; }
    if (ui.tab !== 'wizard' && ui.tab !== 'likes') { ui.tab = 'wizard'; render({ enter: true }); window.scrollTo(0, 0); return true; }
    return false;
  };
  window.__pageLoaded = function () {};

  // ── 事件委托 ───────────────────────────────────────────
  let fpSuppressClickUntil = 0;
  document.addEventListener('click', function (e) {
    if (fpSuppressClickUntil && Date.now() < fpSuppressClickUntil && e.target && e.target.closest && e.target.closest('#fp-full')) {
      fpSuppressClickUntil = 0;
      return;
    }
    const el = e.target.closest && e.target.closest('[data-action]');
    if (!el) return;
    const action = el.dataset.action;
    switch (action) {
      case 'toggle-theme': toggleTheme(); break;
      case 'open-help': openHelpSheet(); break;
      case 'open-transfer': openTransferSheet(); break;
      case 'transfer-dir':
        if (transferStageValue() !== 'pick') break;
        ui.transferFrom = el.dataset.from === 'qq' ? 'qq' : 'netease';
        ui.transferPick = new Set();
        renderTransferSheet();
        haptic();
        break;
      case 'transfer-pick': {
        if (transferStageValue() !== 'pick') break;
        const pickId = String(el.dataset.id || '');
        if (!ui.transferPick) ui.transferPick = new Set();
        if (ui.transferPick.has(pickId)) ui.transferPick = new Set(); else ui.transferPick = new Set([pickId]);
        renderTransferSheet();
        haptic();
        break;
      }
      case 'transfer-start': createTransferLink(); break;
      case 'transfer-copy-link': copyTransferLink(); break;
      case 'transfer-copy-text': copyTransferSongText(); break;
      case 'transfer-open-target': copyAndOpenTransferTarget(); break;
      case 'transfer-audit': beginTransferAudit(); break;
      case 'transfer-abandon': abandonTransferLink(); break;
      case 'transfer-target-pick':
        ui.transferTargetId = String(el.dataset.id || '');
        renderTransferSheet();
        haptic();
        break;
      case 'transfer-compare': compareTransferSelected(); break;
      case 'transfer-back-ready':
        if (!currentTransferTask()) break;
        ui.transferStage = 'ready';
        renderTransferSheet();
        haptic();
        break;
      case 'transfer-copy-missing': copyTransferMissing(); break;
      case 'transfer-export-missing': exportTransferMissing(); break;
      case 'transfer-view-last': viewLastTransferAudit(); break;
      case 'transfer-done': closeSheet(); render(); haptic(); break;
      case 'tab': setTab(el.dataset.tab); break;
      case 'filter':
        if (['all', 'unclassified', 'pending'].indexOf(el.dataset.filter) < 0) return;
        ui.filter = el.dataset.filter;
        refreshLikesResultsLocal();
        haptic();
        break;
      case 'clear-search':
        ui.query = '';
        refreshLikesResultsLocal();
        break;
      case 'select-all-visible': toggleSelectAllVisible(); break;
      case 'toggle-select': toggleSelect(el.dataset.key); break;
      case 'clear-selection': clearSelection(); break;
      case 'edit-row': openEditSheet([el.dataset.key]); break;
      case 'batch-edit': openEditSheet(Array.from(ui.selected)); break;
      case 'join-selected': startJoinFromSelection(); break;
      case 'close-sheet': closeSheet(); render(); break;
      case 'edit-big':
        if (!el.dataset.big) return;
        ui.editBig = el.dataset.big;
        updateEditSheet();
        haptic();
        break;
      case 'toggle-edit-tag': toggleEditTag(el.dataset.tag); break;
      case 'remove-edit-tag': removeEditTag(el.dataset.tag); break;
      case 'save-edit': saveEdit(); break;
      case 'open-picker': openPicker(el.dataset.cat); break;
      case 'pick-playlist': pickPlaylist(el.dataset.id); break;
      case 'pick-skip': pickSkip(); break;
      case 'pick-clear': clearMapping(); break;
      case 'open-preview': openPreview(); break;
      case 'close-preview': closePreview(); break;
      case 'save-plan': savePlan(); break;
      case 'join-use-all': ui.joinKeys = null; render(); haptic(); break;
      case 'go-unclassified': ui.tab = 'likes'; ui.filter = 'unclassified'; ui.query = ''; render(); window.scrollTo(0, 0); haptic(); break;
      case 'set-theme': setThemePref(el.dataset.pref); break;
      case 'toggle-dynamic': toggleDynamicColor(); break;
      case 'toggle-mix': toggleMixWithOthers(); break;
      case 'import-data': startImport(); break;
      case 'export-data': exportData(); break;
      case 'export-desktop-csv': exportDesktopCsv(); break;
      case 'open-snapshots': openSnapshotsSheet(); break;
      case 'create-snapshot': createSnapshotNow(); break;
      case 'restore-snapshot': requestRestoreSnapshot(el.dataset.id); break;
      case 'open-likes-more': openLikesMoreSheet(); break;
      case 'open-likes-tools': openLikesToolsSheet(); break;
      case 'likes-tool-invalid': closeSheet(); ui.hideInvalid = !ui.hideInvalid; render(); haptic(); break;
      case 'likes-tool-reset': closeSheet(); resetSelectedRuleLabels(); break;
      case 'likes-tool-unliked': closeSheet(); openUnlikedSheet(); break;
      case 'library-view': if (!ui.playlistSel && !ui.plSelMode) setTab(el.dataset.view); break;
      case 'open-playlist-manage': openPlaylistManageSheet(); break;
      case 'pl-manage-add': closeSheet(); openPlaylistAddSheet(); break;
      case 'pl-manage-rename': closeSheet(); requestPlaylistRename(); break;
      case 'pl-manage-refresh': closeSheet(); playlistFetchAgain(); break;
      case 'pl-manage-delete': closeSheet(); requestPlaylistDelete(); break;
      case 'open-taxonomy': setTab('taxonomy'); break;
      case 'page-back': window.__handleBack(); break;
      case 'request-unlike': requestUnlikeSelected(); break;
      case 'reset-rule-labels': resetSelectedRuleLabels(); break;
      case 'confirm-pending-labels': confirmSelectedPending(); break;
      case 'toggle-hide-invalid': ui.hideInvalid = !ui.hideInvalid; render(); haptic(); break;
      case 'open-unliked': openUnlikedSheet(); break;
      case 'toggle-unliked': toggleUnlikedPick(el.dataset.id); break;
      case 'unliked-toggle-all': toggleAllUnliked(); break;
      case 'relike-confirm': requestRelike(); break;
      case 'reset-demo': requestResetDemo(); break;
      case 'switch-platform': switchPlatform(el.dataset.platform); break;
      case 'netease-login': startNeteaseLogin(); break;
      case 'nt-login-phone':
        openNeteasePhoneSheet();
        haptic();
        break;
      case 'nt-login-qr':
        if (!bridge || typeof bridge.openNeteaseQrLogin !== 'function') { showToast('当前环境不支持扫码登录'); break; }
        closeSheet();
        try { bridge.openNeteaseQrLogin(); } catch (e) { showToast('无法打开扫码登录'); }
        haptic();
        break;
      case 'nt-login-web':
        if (!bridge || typeof bridge.openNeteaseLogin !== 'function') { showToast('当前环境不支持网页登录'); break; }
        closeSheet();
        try { bridge.openNeteaseLogin(); } catch (e) { showToast('无法打开网易云登录页'); }
        haptic();
        break;
      case 'nt-choice-back':
        openNeteaseLoginChoice();
        haptic();
        break;
      case 'nt-cc':
        if (!el.dataset.cc) return;
        neteaseSms.cc = String(el.dataset.cc);
        neteaseSms.error = '';
        neteaseSms.hint = '';
        renderNeteasePhoneSheet();
        haptic();
        break;
      case 'nt-phone-send': neteaseSmsSendAction(); break;
      case 'nt-phone-login': neteaseSmsLoginAction(); break;
      case 'netease-sync': startNeteaseSync(); break;
      case 'netease-logout': requestNeteaseLogout(); break;
      case 'cancel-netease-sync': cancelNeteaseSync(); break;
      case 'write-plan': requestWritePlan(); break;
      case 'cancel-netease-write': cancelNeteaseWrite(); break;
      case 'close-write-result': closeWriteResult(); break;
      case 'open-category-filter': openCategorySheet(); break;
      case 'clear-category-filter': clearCategoryFilter(); break;
      case 'set-category-filter': setCategoryFilter(el.dataset.big || '', el.dataset.small || ''); break;
      case 'pick-new': pickNewPlaylist(); break;
      case 'prompt-ok': submitPrompt(); break;
      case 'cancel-netease-action': cancelNeteaseAction(); break;
      case 'wz-goto': wizardGoto(el.dataset.step); break;
      case 'wz-next': wizardNext(); break;
      case 'wz-back': wizardBack(); break;
      case 'wz-write': requestWizardWrite(); break;
      case 'wz-fix-missing': requestWizardFixMissing(); break;
      case 'wz-verify': verifyWizard(); break;
      case 'wz-add-scheme': addSchemeFromFilter(); break;
      case 'wz-template': wizardApplyTemplate(el.dataset.kind); break;
      case 'wz-clean-empty': wizardCleanEmptySchemes(); break;
      case 'wz-merge-start': wizardMergeStart(); break;
      case 'wz-merge-cancel': wizardMergeCancel(); break;
      case 'wz-merge-toggle-scheme': wizardMergeToggleScheme(el.dataset.id); break;
      case 'wz-merge-open': openWizardMergeSheet(); break;
      case 'wz-merge-confirm': wizardMergeConfirm(); break;
      case 'wz-remove-scheme': wzRemoveScheme(el.dataset.id); break;
      case 'wz-rename-scheme': openWizardRenameSheet(el.dataset.id); break;
      case 'wz-target': openWizardTargetSheet(el.dataset.id); break;
      case 'wz-set-target': wzSetTarget(el.dataset.type, el.dataset.id); break;
      case 'open-wizard-genre': openWizardGenreSheet(); break;
      case 'open-wizard-artist': openWizardArtistSheet(); break;
      case 'open-wizard-exclude-artist': openWizardExcludeArtistSheet(); break;
      case 'wz-toggle-big': wzToggleBig(el.dataset.big); break;
      case 'wz-toggle-small': wzToggleSmall(el.dataset.small); break;
      case 'wz-clear-genre': wzClearGenre(); break;
      case 'wz-toggle-artist': wzToggleArtist(el.dataset.artist); break;
      case 'wz-toggle-exclude-artist': wzToggleExcludeArtist(el.dataset.artist); break;
      case 'wz-toggle-period': wzTogglePeriod(el.dataset.period); break;
      case 'wz-clear-filter': wzClearAllFilter(); break;
      case 'open-playlist':
        if (Date.now() < plSuppressClickUntil) return;
        openPlaylistDetail(el.dataset.id);
        break;
      case 'pl-select-start': enterPlaylistSel(''); break;
      case 'pl-select-cancel': exitPlaylistSel(); break;
      case 'pl-select-all': plSelectAllToggle(); break;
      case 'pl-pick': togglePlPick(el.dataset.id); break;
      case 'pl-view-toggle':
        if (ui.plSelMode) break;
        ui.plView = ui.plView === 'list' ? 'grid' : 'list';
        savePlViewPref();
        render();
        haptic();
        break;
      case 'pl-readonly': showToast('只读歌单不能管理'); break;
      case 'pl-bulk-delete': requestBulkDeletePlaylists(); break;
      case 'pl-merge-start': startPlaylistMerge(); break;
      case 'pl-merge-target': ui.plMergeTargetId = el.dataset.id || ''; mountPlaylistMergeSheet(); break;
      case 'pl-merge-toggle-del': ui.plMergeDelSrc = !ui.plMergeDelSrc; mountPlaylistMergeSheet(); break;
      case 'pl-merge-confirm': confirmPlaylistMerge(); break;
      case 'pl-merge-usename': playlistMergeUseSourceName(parseInt(el.dataset.idx, 10)); break;
      case 'pl-clear-search': ui.plQuery = ''; render(); break;
      case 'pl-detail-clear-search':
        ui.playlistDetailQuery = '';
        { const input = qs('#pl-detail-search'); if (input) input.value = ''; }
        { const clearBtn = qs('#pl-detail-search-clear'); if (clearBtn) clearBtn.classList.add('hidden'); }
        {
          const box = qs('#pl-detail-tracks');
          if (box) { box.innerHTML = playlistDetailTracksHtml(); refreshPlaylistDetailVirtual(); }
          const meta = qs('.pl-detail-page .list-meta-text');
          if (meta) meta.textContent = playlistDetailMetaText();
          const selAll = qs('.pl-detail-page [data-action="playlist-select-all"]');
          if (selAll) {
            const ids = playlistDetailFilteredIds();
            selAll.textContent = ids.length && ids.every(function (x) { return (ui.playlistTrackSel || new Set()).has(x); }) ? '取消全选' : '全选当前';
          }
          schedulePageScrollbar();
        }
        break;
      case 'playlist-back': closePlaylistDetail(); break;
      case 'playlist-create': requestPlaylistCreate(); break;
      case 'playlists-sync': ui.playlistSel = null; ui.playlistDetail = null; startNeteaseSync(); break;
      case 'playlist-add': openPlaylistAddSheet(); break;
      case 'playlist-rename': requestPlaylistRename(); break;
      case 'playlist-delete': requestPlaylistDelete(); break;
      case 'playlist-refresh': playlistFetchAgain(); break;
      case 'playlist-select-all': playlistSelectAll(); break;
      case 'toggle-pl-track': togglePlaylistTrack(el.dataset.id); break;
      case 'playlist-clear-selection':
        ui.playlistTrackSel = new Set();
        syncPlaylistTrackSelectionDom();
        haptic();
        break;
      case 'playlist-remove-selected': requestPlaylistRemoveSelected(); break;
      case 'playlist-move-selected': openPlaylistMoveSheet(); break;
      case 'playlist-add-toggle': playlistAddToggle(el.dataset.id); break;
      case 'playlist-add-confirm': confirmPlaylistAdd(); break;
      case 'playlist-add-cat': playlistAddSetCategory(el.dataset.big || '', el.dataset.small || ''); break;
      case 'playlist-add-select-all': playlistAddSelectAll(); break;
      case 'playlist-add-clear-filters': playlistAddClearFilters(); break;
      case 'playlist-play-all': playPlaylistAll(); break;
      case 'playlist-track-play': playPlaylistTrack(el.dataset.songId); break;
      case 'playlist-queue-add': playlistQueueAdd(el.dataset.songId); break;
      case 'likes-track-play': playLikesTrack(el.dataset.key); break;
      case 'likes-queue-add': likesQueueAdd(el.dataset.key); break;
      case 'player-toggle': togglePlayer(); break;
      case 'player-prev': playerPrev(); break;
      case 'player-next': playerNext(true); break;
      case 'player-expand':
        if (Date.now() < miniSwipeGuardUntil) return;
        openFullPlayer();
        break;
      case 'player-collapse': closeFullPlayer(); break;
      case 'player-like': toggleCurrentLike(); break;
      case 'player-artist-open':
        openArtistPage(el.dataset.artist || (player.current && player.current.artist) || '', {
          platform: el.dataset.platform || (player.current ? trackPlatform(player.current) : undefined)
        });
        break;
      case 'artist-close': closeArtistPage(); break;
      case 'artist-retry': artistRetry(); break;
      case 'artist-open-local':
        artistUseLocal('仅显示本地曲库中的歌曲；未加载在线资料，不会借用其他平台资料');
        haptic();
        break;
      case 'artist-desc-toggle':
        artistView.descOpen = !artistView.descOpen;
        renderArtistPage(true);
        break;
      case 'artist-tab': {
        const want = String(el.dataset.tab || 'songs');
        const online = artistIsOnline();
        const tab = online
          ? ((want === 'all' || want === 'albums') ? want : 'hot')
          : (want === 'albums' ? 'albums' : 'songs');
        if (artistView.tab === tab && !artistView.albumId && !artistView.localAlbumName) break;
        artistView.tab = tab;
        artistView.query = '';
        artistView.album = '';
        artistView.albumId = '';
        artistView.localAlbumName = '';
        artistView.albumTracks = [];
        artistView.albumError = '';
        artistView.albumLoading = false;
        renderArtistPage();
        const content = qs('#artist-content');
        if (content) content.scrollTop = 0;
        if (online && artistView.artistId && !artistView.loading) {
          const platform = artistView.platform, account = artistView.account, artistId = artistView.artistId;
          if (tab === 'all' && !artistView.songsLoaded) {
            artistView.songsError = '';
            renderArtistPage();
            artistLoadSongs(platform, account, artistId, 1, true).then(function () {
              if (artistContextValid(platform, account) && artistView.artistId === artistId) renderArtistPage(true);
            });
          } else if (tab === 'albums' && !artistView.albumsLoaded) {
            artistView.albumsError = '';
            renderArtistPage();
            artistLoadAlbums(platform, account, artistId, 1, true).then(function () {
              if (artistContextValid(platform, account) && artistView.artistId === artistId) renderArtistPage(true);
            });
          }
        }
        haptic();
        break;
      }
      case 'artist-play-all': playArtistAll(false); break;
      case 'artist-shuffle': playArtistAll(true); break;
      case 'artist-track-play': {
        const idx = parseInt(el.dataset.index, 10);
        if (!isNaN(idx)) playArtistTrack(idx);
        break;
      }
      case 'artist-album-open': artistOpenAlbum(el); haptic(); break;
      case 'artist-album-back':
        artistView.albumId = '';
        artistView.localAlbumName = '';
        artistView.albumTitle = '';
        artistView.albumTracks = [];
        artistView.albumError = '';
        artistView.albumLoading = false;
        artistView.query = '';
        artistView.albumSeq = (artistView.albumSeq || 0) + 1;
        renderArtistPage();
        { const c = qs('#artist-content'); if (c) c.scrollTop = 0; }
        haptic();
        break;
      case 'artist-load-more': artistLoadMore(); break;
      case 'artist-clear-search':
        artistView.query = '';
        { const input = qs('#artist-search-input'); if (input) input.value = ''; }
        { const clear = qs('#artist-search-clear'); if (clear) clear.classList.add('hidden'); }
        refreshArtistTrackResults();
        break;
      case 'artist-reset-filters':
        artistView.query = '';
        artistView.albumId = '';
        artistView.localAlbumName = '';
        artistView.albumTracks = [];
        renderArtistPage();
        haptic();
        break;
      case 'open-play-mode-sheet': openPlayModeSheet(); break;
      case 'select-play-mode': selectPlayerPlayMode(el.dataset.mode); break;
      case 'fp-page': {
        const page = parseInt(el.dataset.page, 10);
        if (!isNaN(page)) { setFpPage(page); haptic(); }
        break;
      }
      case 'lyric-seek': {
        const sec = Number(el.dataset.t);
        if (!player.hasUrl || !isFinite(sec)) break;
        player.lyricManual = false;
        player.lyricUserScrollUntil = 0;
        stopLyricFollowTimer();
        syncLyricReturnBtn();
        seekPlayerTo(Math.max(0, sec));
        updatePlayerProgressDom();
        updateFullPlayerLyric(false);
        if (player.fpPage === 1) scrollFullPlayerLyrics(findLyricIndex(lyricNowSeconds()), false);
        pushMediaState(true);
        haptic();
        break;
      }
      case 'lyric-return':
        resumeLyricFollow(true);
        haptic();
        break;
      case 'lyric-retry': {
        const cur = player.current;
        if (!cur) break;
        const key = trackMetaKey(cur);
        const oldMeta = player.meta && player.meta.key === key ? player.meta : null;
        player.meta = { key: key, loading: true, cover: (oldMeta && oldMeta.cover) || '', lyricRaw: '', wordLyricRaw: '', album: (oldMeta && oldMeta.album) || cur.album || '', error: '', palette: (oldMeta && oldMeta.palette) || null };
        player.lyrics = [];
        player.lyricIndex = -2;
        player.lyricRenderedIndex = -99;
        player.lyricActiveRow = null;
        startTrackMeta(cur);
        updateFullPlayerLyric(true);
        haptic();
        break;
      }
      case 'player-queue': openPlayerQueueSheet(); break;
      case 'open-quality-sheet': openQualitySheet(); break;
      case 'select-quality': selectPlayerQuality(el.dataset.quality); break;
      case 'player-queue-pick': {
        const idx = parseInt(el.dataset.index, 10);
        const same = idx === player.index;
        closeSheet();
        haptic();
        if (same) togglePlayer();
        else if (!isNaN(idx)) {
          player.history = []; player.shufflePool = []; startPlayerTrack(idx, true);
          if (player.fullOpen) setFpPage(2);
        }
        break;
      }
      case 'playlist-move-to': choosePlaylistMoveTarget(el.dataset.id); break;
      case 'tax-add-big': taxAddBig(); break;
      case 'tax-add-small': taxAddSmall(el.dataset.big); break;
      case 'tax-rename-big': taxRenameBig(el.dataset.big); break;
      case 'tax-rename-small': taxRenameSmall(el.dataset.big, el.dataset.small); break;
      case 'tax-delete-big': taxDeleteBig(el.dataset.big); break;
      case 'tax-delete-small': taxDeleteSmall(el.dataset.big, el.dataset.small); break;
      case 'tax-reset-default': taxResetDefault(); break;
      case 'tax-discard': taxDiscard(); break;
      case 'tax-save': taxSaveDraft(); break;
      case 'tax-toggle-big': taxToggleBig(el.dataset.big); break;
      case 'tax-toggle-all': taxToggleAll(); break;
      case 'tax-clear-search': taxClearSearch(); break;
      case 'tax-undo': taxUndoLast(); break;
      case 'tax-big-menu': taxOpenBigMenu(el.dataset.big); break;
      case 'tax-small-menu': taxOpenSmallMenu(el.dataset.big, el.dataset.small); break;
      case 'tax-menu-rename-big': closeSheet(); taxRenameBig(el.dataset.big); break;
      case 'tax-menu-add-small': closeSheet(); taxAddSmall(el.dataset.big); break;
      case 'tax-menu-move-big': closeSheet(); taxMoveBig(el.dataset.big, Number(el.dataset.dir)); break;
      case 'tax-menu-delete-big': closeSheet(); taxDeleteBig(el.dataset.big); break;
      case 'tax-menu-rename-small': closeSheet(); taxRenameSmall(el.dataset.big, el.dataset.small); break;
      case 'tax-menu-move-small': closeSheet(); taxMoveSmall(el.dataset.big, el.dataset.small, Number(el.dataset.dir)); break;
      case 'tax-menu-delete-small': closeSheet(); taxDeleteSmall(el.dataset.big, el.dataset.small); break;
      case 'confirm-extra':
        if (confirmExtraCallback) confirmExtraCallback();
        break;
      case 'confirm-ok':
        if (el.disabled) return;
        if (confirmCallback) {
          const cb = confirmCallback;
          confirmCallback = null;
          closeSheet();
          cb();
        }
        break;
    }
  });

  document.addEventListener('input', function (e) {
    if (e.target && e.target.id === 'tax-search-input') {
      ui.taxQuery = e.target.value || '';
      const clear = qs('#tax-search-clear');
      if (clear) clear.classList.toggle('hidden', !ui.taxQuery);
      taxRefreshCards();
      return;
    }
    if (e.target && e.target.id === 'artist-search-input') {
      artistView.query = e.target.value || '';
      const clear = qs('#artist-search-clear');
      if (clear) clear.classList.toggle('hidden', !artistView.query);
      refreshArtistTrackResults();
      return;
    }
    if (e.target && (e.target.id === 'player-seek' || e.target.id === 'fp-seek') && !e.target.disabled) {
      const a = getAudio();
      const native = hasNativeAudio();
      const dur = player.duration || (!native && a && isFinite(a.duration) ? a.duration : 0);
      if (dur > 0) {
        player.seeking = true;
        const ratio = Math.max(0, Math.min(1, Number(e.target.value) / 1000));
        const target = ratio * dur;
        player.currentTime = target;
        if (native) {
          if (player.hasUrl) { try { bridge.nativeAudioSeekTo(Math.round(target * 1000)); } catch (err) {} }
        } else if (a) {
          try { a.currentTime = target; } catch (err) {}
        }
        const pct = (ratio * 100).toFixed(1) + '%';
        if (e.target.id === 'fp-seek') e.target.style.setProperty('--p', pct);
        const curEl = qs('#player-cur-time');
        if (curEl) curEl.textContent = formatClock(player.currentTime);
        const fpCurEl = qs('#fp-cur-time');
        if (fpCurEl) fpCurEl.textContent = formatClock(player.currentTime);
        updateFullPlayerLyric(false);
      }
      return;
    }
    if (e.target && e.target.id === 'wz-artist-search') {
      ui.wizardArtistQuery = e.target.value || '';
      const list = qs('#wz-artist-list');
      if (list) list.innerHTML = wizardArtistListHtml();
      return;
    }
    if (e.target && e.target.id === 'wz-exclude-artist-search') {
      ui.wizardExcludeArtistQuery = e.target.value || '';
      const list = qs('#wz-exclude-artist-list');
      if (list) list.innerHTML = wizardExcludeArtistListHtml();
      return;
    }
    if (e.target && e.target.id === 'nt-phone-input') {
      const v = neteasePhoneDigits(e.target.value).slice(0, 15);
      if (e.target.value !== v) e.target.value = v;
      neteaseSms.phone = v;
      if (neteaseSms.error) setNeteaseSmsMessage('', false);
      return;
    }
    if (e.target && e.target.id === 'nt-code-input') {
      const v = neteasePhoneDigits(e.target.value).slice(0, NETEASE_SMS_CODE_MAX);
      if (e.target.value !== v) e.target.value = v;
      neteaseSms.code = v;
      if (neteaseSms.error) setNeteaseSmsMessage('', false);
      return;
    }
    if (e.target && e.target.id === 'pl-merge-name') {
      ui.plMergeName = e.target.value || '';
      const d = ui.plMerge;
      document.querySelectorAll('.merge-name-chip').forEach(function (c) {
        const s = d && d.sources && d.sources[Number(c.dataset.idx)];
        c.classList.toggle('active', !!s && String(s.name || '').trim() === String(ui.plMergeName).trim());
      });
      return;
    }
    if (e.target && e.target.id === 'pl-search-input') {
      ui.plQuery = e.target.value || '';
      const clearBtn = qs('#pl-search-clear');
      if (clearBtn) clearBtn.classList.toggle('hidden', !ui.plQuery);
      const box = qs('#pl-list-results');
      if (box) box.innerHTML = playlistListBodyHtml();
      return;
    }
    if (e.target && e.target.id === 'pl-detail-search') {
      ui.playlistDetailQuery = e.target.value || '';
      const clearBtn = qs('#pl-detail-search-clear');
      if (clearBtn) clearBtn.classList.toggle('hidden', !ui.playlistDetailQuery);
      const box = qs('#pl-detail-tracks');
      if (box) { box.innerHTML = playlistDetailTracksHtml(); refreshPlaylistDetailVirtual(); }
      const meta = qs('.pl-detail-page .list-meta-text');
      if (meta) meta.textContent = playlistDetailMetaText();
      const selAll = qs('.pl-detail-page [data-action="playlist-select-all"]');
      if (selAll) {
        const ids = playlistDetailFilteredIds();
        selAll.textContent = ids.length && ids.every(function (x) { return (ui.playlistTrackSel || new Set()).has(x); }) ? '取消全选' : '全选当前';
      }
      return;
    }
    if (e.target && e.target.id === 'pl-add-search') {
      ui.playlistPickQuery = e.target.value || '';
      syncPlaylistAddParts();
      return;
    }
    if (e.target && e.target.id === 'search-input') {
      ui.query = e.target.value;
      const clearBtn = qs('#search-clear');
      if (clearBtn) clearBtn.classList.toggle('hidden', !ui.query);
      const box = qs('#likes-results');
      if (box) { box.innerHTML = likesResultsHtml(); refreshLikesVirtual(); }
      updateLikesMetaCounts();
    }
  });

  document.addEventListener('change', function (e) {
    if (!e.target) return;
    if (e.target.id === 'player-seek' || e.target.id === 'fp-seek') {
      const a = getAudio();
      const native = hasNativeAudio();
      const dur = player.duration || (!native && a && isFinite(a.duration) ? a.duration : 0);
      if (dur > 0) {
        const ratio = Math.max(0, Math.min(1, Number(e.target.value) / 1000));
        seekPlayerTo(ratio * dur);
      }
      player.seeking = false;
      updatePlayerProgressDom();
      return;
    }
    if (e.target.id === 'wz-year-from' || e.target.id === 'wz-year-to') {
      const f = wz().filter;
      const raw = String(e.target.value || '').replace(/[^0-9]/g, '').slice(0, 4);
      if (e.target.id === 'wz-year-from') f.customFrom = raw; else f.customTo = raw;
      saveState();
      render();
      haptic();
    }
  });

  // v0.4.9：长按歌单行进入多选（450ms，移动超过 8px 取消）
  let plPressTimer = null;
  let plPressId = '';
  let plPressReadonly = false;
  let plPressStart = null;
  let plSuppressClickUntil = 0;
  function plPressCancel() {
    if (plPressTimer) { clearTimeout(plPressTimer); plPressTimer = null; }
    plPressId = '';
    plPressReadonly = false;
    plPressStart = null;
  }
  document.addEventListener('pointerdown', function (e) {
    if (ui.tab !== 'playlists' || ui.playlistSel || ui.plSelMode) return;
    if (e.button != null && e.button !== 0) return;
    const row = e.target && e.target.closest ? e.target.closest('.pl-list-row[data-action="open-playlist"]') : null;
    if (!row) return;
    plPressCancel();
    plPressId = row.dataset.id;
    plPressReadonly = row.dataset.editable !== '1';
    plPressStart = { x: e.clientX, y: e.clientY };
    plPressTimer = setTimeout(function () {
      plPressTimer = null;
      const id = plPressId;
      if (!id) return;
      plSuppressClickUntil = Date.now() + 1000;
      if (plPressReadonly) {
        haptic();
        showToast('只读歌单不能管理');
        return;
      }
      enterPlaylistSel(id);
    }, 450);
  }, { passive: true });
  document.addEventListener('pointermove', function (e) {
    if (!plPressStart) return;
    if (Math.abs(e.clientX - plPressStart.x) > 8 || Math.abs(e.clientY - plPressStart.y) > 8) plPressCancel();
  }, { passive: true });
  document.addEventListener('pointerup', plPressCancel, { passive: true });
  document.addEventListener('pointercancel', plPressCancel, { passive: true });
  window.addEventListener('scroll', plPressCancel, { passive: true });
  document.addEventListener('contextmenu', function (e) {
    const row = e.target && e.target.closest ? e.target.closest('.pl-list-row') : null;
    if (row) e.preventDefault();
  });
  // 全屏播放器手势：横向切页（队列 / 歌词 / 播放）+ 播放页下滑收起
  let fpDrag = null;
  let fpLyricTouch = null;
  document.addEventListener('pointerdown', function (e) {
    if (!player.fullOpen) return;
    if (e.button != null && e.button !== 0) return;
    if (!e.target || !e.target.closest) return;
    if (e.target.closest('.fp-controls, .fp-pager-dots, .fp-close, .fp-heart, #fp-lyric-preview, .fp-seek, #fp-lyric-return, .fp-lyrics-state, .fp-lyric-retry')) return;
    if (e.target.closest('#fp-lyrics-scroll')) fpLyricTouch = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: false };
    const inPager = !!e.target.closest('.fp-pager');
    const inHead = !!e.target.closest('.fp-head');
    if (!inPager && !inHead) return;
    const canSwipe = inPager || inHead;
    const canClose = player.fpPage === 2 && !!e.target.closest('.fp-player-page, .fp-head');
    if (!canSwipe && !canClose) return;
    const pager = qs('#fp-pager');
    fpDrag = {
      id: e.pointerId, startX: e.clientX, startY: e.clientY, dx: 0, dy: 0,
      axis: '', pageStart: player.fpPage, canSwipe: canSwipe, canClose: canClose,
      w: (pager && pager.clientWidth) || window.innerWidth || 390, moved: false
    };
  }, { passive: true });
  document.addEventListener('pointermove', function (e) {
    if (fpLyricTouch && e.pointerId === fpLyricTouch.id) {
      const ldx = e.clientX - fpLyricTouch.x;
      const ldy = e.clientY - fpLyricTouch.y;
      if (Math.abs(ldy) > 8 && Math.abs(ldy) >= Math.abs(ldx)) {
        fpLyricTouch.moved = true;
        markLyricUserScroll();
      }
    }
    if (!fpDrag || e.pointerId !== fpDrag.id) return;
    const dx = e.clientX - fpDrag.startX;
    const dy = e.clientY - fpDrag.startY;
    if (!fpDrag.axis) {
      if (Math.abs(dx) > 10 && Math.abs(dx) >= Math.abs(dy) * 1.15 && fpDrag.canSwipe) {
        fpDrag.axis = 'x';
        const pager = qs('#fp-pager');
        if (pager) pager.classList.add('is-dragging');
      } else if (dy > 10 && dy > Math.abs(dx) * 1.15 && fpDrag.canClose) {
        fpDrag.axis = 'y';
        const el = qs('#fp-full');
        if (el) el.style.transition = 'none';
      } else if (Math.abs(dx) > 12 || Math.abs(dy) > 12) {
        fpDrag.axis = 'none';
        fpDrag.moved = true;
      } else {
        return;
      }
    }
    if (fpDrag.axis === 'x') {
      fpDrag.dx = dx; fpDrag.moved = true;
      if (e.cancelable) e.preventDefault();
      const track = qs('#fp-track');
      if (!track) return;
      let off = -fpDrag.pageStart * fpDrag.w + dx * 0.88;
      const min = -2 * fpDrag.w, max = 0;
      if (off > max) off = max + (off - max) * 0.28;
      if (off < min) off = min + (off - min) * 0.28;
      track.style.transform = 'translate3d(' + off.toFixed(1) + 'px,0,0)';
    } else if (fpDrag.axis === 'y') {
      if (dy > 0) {
        fpDrag.dy = dy; fpDrag.moved = true;
        if (e.cancelable) e.preventDefault();
        const el = qs('#fp-full');
        if (el) el.style.transform = 'translateY(' + Math.min(dy * 0.72, window.innerHeight * 0.45).toFixed(1) + 'px)';
      }
    }
  }, { passive: false });
  function endFpDrag(e) {
    if (!fpDrag || (e && e.pointerId !== fpDrag.id)) return;
    const d = fpDrag;
    fpDrag = null;
    const pager = qs('#fp-pager');
    const track = qs('#fp-track');
    const el = qs('#fp-full');
    if (pager) pager.classList.remove('is-dragging');
    if (el) { el.style.transition = ''; el.style.transform = ''; }
    if (d.moved) fpSuppressClickUntil = Date.now() + 650;
    if (e && e.type === 'pointercancel') {
      if (d.axis === 'x' && track) track.style.transform = 'translate3d(' + (-d.pageStart * d.w) + 'px,0,0)';
      return;
    }
    if (d.axis === 'x') {
      const threshold = Math.min(72, Math.max(42, d.w * 0.16));
      let target = d.pageStart;
      if (d.dx > threshold) target = d.pageStart - 1;
      else if (d.dx < -threshold) target = d.pageStart + 1;
      target = Math.max(0, Math.min(2, target));
      if (target !== d.pageStart) { setFpPage(target); haptic(); }
      else if (track) track.style.transform = 'translate3d(' + (-d.pageStart * d.w) + 'px,0,0)';
    } else if (d.axis === 'y') {
      if (d.dy > 70) closeFullPlayer();
      else haptic();
    }
  }
  document.addEventListener('pointerup', endFpDrag, { passive: true });
  document.addEventListener('pointercancel', endFpDrag, { passive: true });
  document.addEventListener('pointerup', function (e) { if (fpLyricTouch && e.pointerId === fpLyricTouch.id) fpLyricTouch = null; }, { passive: true });
  document.addEventListener('pointercancel', function (e) { if (fpLyricTouch && e.pointerId === fpLyricTouch.id) fpLyricTouch = null; }, { passive: true });
  document.addEventListener('pointerdown', function (e) {
    if (!e.target || !e.target.closest) return;
    if (e.target.closest('#page-scrollbar')) { startPageScrollDrag(e); return; }
    const wzBar = e.target.closest('.wz-step-scrollbar');
    if (wzBar) startWizardScrollDrag(wzBar, e);
  }, { passive: false });
  document.addEventListener('pointermove', function (e) {
    if (pageScrollV.drag) movePageScrollDrag(e);
    else if (wizardScrollDrag.active) moveWizardScrollDrag(e);
  }, { passive: false });
  document.addEventListener('pointerup', function (e) {
    if (pageScrollV.drag) endPageScrollDrag(e);
    if (wizardScrollDrag.active) endWizardScrollDrag(e);
  }, { passive: true });
  document.addEventListener('pointercancel', function (e) {
    if (pageScrollV.drag) endPageScrollDrag(e);
    if (wizardScrollDrag.active) endWizardScrollDrag(e);
  }, { passive: true });
  document.addEventListener('wheel', function (e) {
    if (player.fullOpen && player.fpPage === 1 && e.target && e.target.closest && e.target.closest('.fp-lyrics-scroll')) {
      markLyricUserScroll();
    }
  }, { passive: true });
  // 真实滚动（含拖动/惯性/滚动条）暂停自动跟随；程序滚动窗口内的事件不算用户操作。
  document.addEventListener('scroll', function (e) {
    const sc = e.target;
    if (!sc || sc.id !== 'fp-lyrics-scroll' || !player.fullOpen) return;
    if (Date.now() < (player.lyricProgScrollUntil || 0)) return;
    markLyricUserScroll();
  }, true);

  document.addEventListener('scroll', function (e) {
    if (e.target && e.target.classList && e.target.classList.contains('wz-step-scroll')) updateWizardScrollbar();
  }, true);
  window.addEventListener('scroll', function () {
    if (ui.tab === 'likes' && likesV.rows && likesV.rows.length) scheduleLikesVirtual();
    if (ui.tab === 'playlists' && plDetailV.rows && plDetailV.rows.length) schedulePlaylistDetailVirtual();
    schedulePageScrollbar();
  }, { passive: true });
  window.addEventListener('resize', function () {
    if (ui.tab === 'wizard') updateWizardScrollbar();
    if (ui.tab === 'likes') scheduleLikesVirtual();
    if (ui.tab === 'playlists') schedulePlaylistDetailVirtual();
    schedulePageScrollbar();
    if (player.fullOpen) {
      setFpPage(player.fpPage, true);
      if (player.fpPage === 1 && !player.lyricManual) {
        scrollFullPlayerLyrics(player.lyricIndex, true);
      }
    }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target && e.target.id === 'prompt-input') {
      e.preventDefault();
      submitPrompt();
      return;
    }
    if (e.key !== 'Escape') return;
    if (ui.writing || ui.syncing) return;
    if (ui.sheet === 'write-result') { closeWriteResult(); return; }
    if (ui.sheet) { closeSheet(); return; }
    if (player.fullOpen) { closeFullPlayer(); return; }
    if (ui.preview) closePreview();
  });

  function migrateV46UiState() {
    let changed = false;
    const w = state.wizard;
    if (w && Array.isArray(w.schemes)) {
      const before = w.schemes.length;
      w.schemes = w.schemes.filter(function (sc) { return rowsForScheme(sc).length > 0; });
      if (w.schemes.length !== before) changed = true;
    }
    const res = w && w.lastResult;
    if (res && typeof res === 'object' && state.activePlatform === 'qq' && (res.totalFailed || 0) > 0 && res.totalSkippedInvalid == null) {
      // v0.4.5 的 writePlan 把 QQ 失效占位曲计入 totalFailed；旧结果里所有已提交项都成功（totalOk === totalSubmitted）时，
      // 这些失败只可能是被跳过的失效占位曲，迁移为“跳过失效”，避免升级后仍显示红字失败。
      const legacyInvalid = !!(res.ok && Number(res.totalOk || 0) === Number(res.totalSubmitted || 0));
      if (legacyInvalid) {
        res.totalSkippedInvalid = Number(res.totalFailed);
        res.totalFailed = 0;
        res.legacyFixed = true;
        changed = true;
      }
    }
    if (changed) saveState();
  }

  // ── 启动 ───────────────────────────────────────────────
  function init() {
    systemTheme = currentSystemTheme();
    ui.plView = readPlViewPref();
    mergeNativeAccount();
    migrateV46UiState();
    setupAudioEvents();
    syncNativeMixSetting();
    document.documentElement.classList.toggle('fp-motion-paused', document.hidden);
    if (bridge) {
      try {
        const ins = JSON.parse(bridge.getInsets() || '{}');
        applyInsets(ins.top || 0, ins.bottom || 0, ins.ime || 0);
      } catch (e) {}
    }
    if (window.matchMedia) {
      try {
        const mq = window.matchMedia('(prefers-color-scheme: dark)');
        const onChange = function () { window.__systemThemeChanged(); };
        if (mq.addEventListener) mq.addEventListener('change', onChange);
        else if (mq.addListener) mq.addListener(onChange);
      } catch (e) {}
    }
    document.addEventListener('visibilitychange', function () {
      document.documentElement.classList.toggle('fp-motion-paused', document.hidden);
      if (document.hidden) {
        stopPaletteDrift();
      } else {
        window.__systemThemeChanged();
        // 用户可能在别的 App 刚开/续了会员，回到前台 30 秒以上的首次可见时重新核对。
        if (Date.now() - lastVipRefreshAt > 30000) requestVipRefresh();
        pushMediaState(true);
        if (player.fullOpen) schedulePaletteDrift();
      }
    });
    render();
    if (window.MutationObserver) {
      const mo = new MutationObserver(function () { syncModalA11y(); });
      ['#sheet-root', '#preview-root'].forEach(function (sel) {
        const el = qs(sel);
        if (el) mo.observe(el, { childList: true, subtree: true });
      });
      const artistRootEl = qs('#artist-root');
      if (artistRootEl) mo.observe(artistRootEl, { childList: true, subtree: true });
      const fpRoot = qs('#full-player-root');
      if (fpRoot) mo.observe(fpRoot, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
    }
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        if (bridge) { try { bridge.ready(); } catch (e) {} }
        requestVipRefresh();
        setTimeout(scheduleOriginalArtistLookup, 1600);
      });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();