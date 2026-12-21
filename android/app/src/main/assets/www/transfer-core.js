/* MusicSorter 跨平台歌单搬家：纯匹配 / 链接生成 / 任务归一化（无 DOM 依赖，可在 Node 测试中直接加载） */
(function (global) {
  'use strict';
  function platformName(platform) { return platform === 'qq' ? 'QQ 音乐' : '网易云音乐'; }
  function otherPlatform(platform) { return platform === 'qq' ? 'netease' : 'qq'; }
  function dirLabel(from) { return from === 'qq' ? 'QQ 音乐 → 网易云音乐' : '网易云音乐 → QQ 音乐'; }
  function parseTransferTracks(rawTracks) {
    const out = [];
    (Array.isArray(rawTracks) ? rawTracks : []).forEach(function (t) {
      let title = '';
      let artist = '';
      if (typeof t === 'string') {
        const idx = t.indexOf('|');
        if (idx >= 0) { title = t.slice(0, idx); artist = t.slice(idx + 1); }
        else title = t;
      } else if (t && typeof t === 'object') {
        title = String(t.title || t.name || '');
        artist = String(t.artist || t.artists || '');
      }
      title = title.trim();
      artist = artist.trim() || '未知歌手';
      if (title) out.push({ title: title, artist: artist });
    });
    return out;
  }
  function transferTrackText(tracks) {
    return (Array.isArray(tracks) ? tracks : []).map(function (t) {
      return String(t.title || '未知歌曲') + (t.artist ? ' - ' + String(t.artist) : '');
    }).join('\n');
  }
  function officialLink(platform, pl, uid) {
    if (!pl) return '';
    if (platform === 'qq') {
      const sid = String(pl.songlistId || pl.id || '').trim();
      if (!/^\d+$/.test(sid)) return '';
      return 'https://y.qq.com/n/ryqq/playlist/' + encodeURIComponent(sid);
    }
    const id = String(pl.id || '').trim();
    if (!/^\d+$/.test(id)) return '';
    let link = 'https://music.163.com/playlist?id=' + encodeURIComponent(id);
    if (uid) link += '&userid=' + encodeURIComponent(uid);
    return link;
  }
  function normalizePendingTransferLink(raw) {
    if (!raw || typeof raw !== 'object') return null;
    const from = raw.from === 'qq' ? 'qq' : (raw.from === 'netease' ? 'netease' : '');
    if (!from) return null;
    const to = raw.to === 'qq' || raw.to === 'netease' ? raw.to : otherPlatform(from);
    if (to === from) return null;
    const tracks = parseTransferTracks(raw.tracks).slice(0, 5000);
    if (!tracks.length) return null;
    return {
      version: 1,
      id: String(raw.id || ('tl_' + (Number(raw.createdAt) || Date.now()))),
      from: from,
      to: to,
      sourceId: String(raw.sourceId || ''),
      sourceSonglistId: String(raw.sourceSonglistId || ''),
      sourceName: String(raw.sourceName || '未命名歌单'),
      expectedCount: Number(raw.expectedCount) || tracks.length,
      tracks: tracks,
      link: String(raw.link || ''),
      baselineIds: Array.isArray(raw.baselineIds) ? raw.baselineIds.map(String) : [],
      createdAt: Number(raw.createdAt) || Date.now()
    };
  }
  function normalizeTransferAudit(raw) {
    if (!raw || typeof raw !== 'object') return null;
    const from = raw.from === 'qq' ? 'qq' : (raw.from === 'netease' ? 'netease' : '');
    if (!from) return null;
    const to = raw.to === 'qq' || raw.to === 'netease' ? raw.to : otherPlatform(from);
    const missing = parseTransferTracks(raw.missing).slice(0, 5000);
    return {
      version: 1,
      from: from,
      to: to,
      sourceId: String(raw.sourceId || ''),
      sourceName: String(raw.sourceName || '未命名歌单'),
      targetId: String(raw.targetId || ''),
      targetName: String(raw.targetName || '目标歌单'),
      sourceTotal: Number(raw.sourceTotal) || missing.length + (Number(raw.matched) || 0),
      targetTotal: Number(raw.targetTotal) || 0,
      matched: Number(raw.matched) || 0,
      missing: missing,
      extraCount: Number(raw.extraCount) || 0,
      at: Number(raw.at) || Date.now()
    };
  }
  function transferNfkc(s) {
    const v = String(s == null ? '' : s);
    try { return typeof v.normalize === 'function' ? v.normalize('NFKC') : v; } catch (e) { return v; }
  }
  function transferStripPunct(s) {
    return String(s == null ? '' : s).toLowerCase()
      .replace(/[\s\u00a0·•・._\-—–'"“”‘’!?！？,，。、/\\&＆:：~～+＋]/g, '');
  }
  function transferTitleNorm(s) {
    const raw = transferNfkc(s);
    const coreRaw = raw
      .replace(/[（(【\[].*?[）)】\]]/g, ' ')
      .replace(/(?:\s*[-—–]\s*|\s+)(live版?|现场版?|伴奏版?|纯音乐版?|remix|dj版?|重制版|完整版|版|ver\.?|version|feat\..*)$/i, ' ');
    return { full: transferStripPunct(raw), core: transferStripPunct(coreRaw) };
  }
  function transferArtistNorm(s) {
    const raw = transferNfkc(s).toLowerCase();
    const tokens = [];
    function addTokens(x) {
      String(x || '').split(/[\/、,&，；;]|\bfeat\.?(?=\s)/).forEach(function (part) {
        const n = transferStripPunct(part);
        if (n && tokens.indexOf(n) < 0) tokens.push(n);
      });
    }
    addTokens(raw);
    addTokens(raw.replace(/[（(【\[].*?[）)】\]]/g, ' '));
    let m;
    const re = /[（(【\[]([^）)】\]]+)[）)】\]]/g;
    while ((m = re.exec(raw))) addTokens(m[1]);
    return { full: transferStripPunct(raw), tokens: tokens };
  }
  function transferLevSim(a, b) {
    if (a === b) return 1;
    if (!a || !b) return 0;
    const n = a.length;
    const m = b.length;
    if (!n || !m) return 0;
    let prev = new Array(m + 1);
    let cur = new Array(m + 1);
    for (let j = 0; j <= m; j++) prev[j] = j;
    for (let i = 1; i <= n; i++) {
      cur[0] = i;
      for (let j = 1; j <= m; j++) {
        const cost = a.charCodeAt(i - 1) === b.charCodeAt(j - 1) ? 0 : 1;
        cur[j] = Math.min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost);
      }
      const tmp = prev;
      prev = cur;
      cur = tmp;
    }
    return 1 - prev[m] / Math.max(n, m);
  }
  function transferArtistMatches(srcA, tgtA) {
    const wildcard = function (x) { return !x || x === '未知歌手' || x === '未知艺人'; };
    if (wildcard(srcA.full) || wildcard(tgtA.full)) return true;
    if (srcA.full.indexOf(tgtA.full) >= 0 || tgtA.full.indexOf(srcA.full) >= 0) return true;
    if (transferLevSim(srcA.full, tgtA.full) >= 0.62) return true;
    for (let i = 0; i < srcA.tokens.length; i++) {
      const x = srcA.tokens[i];
      if (x.length < 2) continue;
      for (let j = 0; j < tgtA.tokens.length; j++) {
        const y = tgtA.tokens[j];
        if (y.length < 2) continue;
        if (x.indexOf(y) >= 0 || y.indexOf(x) >= 0 || transferLevSim(x, y) >= 0.75) return true;
      }
    }
    return false;
  }
  function transferTitleScore(a, b) {
    if (a.full && a.full === b.full) return 1;
    if (a.core && a.core === b.core) return 0.98;
    return Math.max(transferLevSim(a.full, b.full), transferLevSim(a.core, b.core));
  }
  /** 比对源歌单与目标歌单：返回已出现数量、目标缺失歌曲（源有目标无）、目标多出数量。 */
  function diffTransferTracks(sourceTracks, targetTracks) {
    const srcRows = parseTransferTracks(sourceTracks);
    const tgtRows = parseTransferTracks(targetTracks).map(function (t) {
      return { titleRaw: t.title, artistRaw: t.artist, title: transferTitleNorm(t.title), artist: transferArtistNorm(t.artist), used: false };
    });
    const missing = [];
    let matched = 0;
    srcRows.forEach(function (src) {
      const sTitle = transferTitleNorm(src.title);
      const sArtist = transferArtistNorm(src.artist);
      let bestIdx = -1;
      let bestScore = 0;
      for (let i = 0; i < tgtRows.length; i++) {
        const tr = tgtRows[i];
        if (tr.used) continue;
        const tScore = transferTitleScore(sTitle, tr.title);
        if (tScore < 0.82) continue;
        if (!transferArtistMatches(sArtist, tr.artist)) continue;
        const score = tScore * 100 + (sTitle.full === tr.title.full ? 10 : 0) + (sArtist.full === tr.artist.full ? 5 : 0);
        if (score > bestScore) { bestScore = score; bestIdx = i; }
      }
      if (bestIdx >= 0) {
        tgtRows[bestIdx].used = true;
        matched++;
      } else {
        missing.push({ title: src.title, artist: src.artist });
      }
    });
    return {
      sourceTotal: srcRows.length,
      targetTotal: tgtRows.length,
      matched: matched,
      missing: missing,
      extraCount: tgtRows.filter(function (t) { return !t.used; }).length
    };
  }

  global.MSTransferCore = {
    platformName: platformName,
    otherPlatform: otherPlatform,
    dirLabel: dirLabel,
    parseTracks: parseTransferTracks,
    trackText: transferTrackText,
    officialLink: officialLink,
    normalizePendingLink: normalizePendingTransferLink,
    normalizeAudit: normalizeTransferAudit,
    nfkc: transferNfkc,
    stripPunct: transferStripPunct,
    titleNorm: transferTitleNorm,
    artistNorm: transferArtistNorm,
    levSim: transferLevSim,
    artistMatches: transferArtistMatches,
    titleScore: transferTitleScore,
    diffTracks: diffTransferTracks
  };
})(typeof window !== 'undefined' ? window : globalThis);
