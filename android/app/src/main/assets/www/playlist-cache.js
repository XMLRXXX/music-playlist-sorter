/* MusicSorter 歌单详情缓存：列表优先同步、详情按需读取后的纯缓存逻辑（无 DOM 依赖） */
(function (global) {
  'use strict';
  const TTL_MS = 15 * 60 * 1000;

  function normalizeTrackList(raw) {
    return (Array.isArray(raw) ? raw : []).map(function (t) {
      if (t && typeof t === 'object') return String(t.title || t.name || '') + '|' + String(t.artist || '');
      return String(t);
    }).filter(function (x) { return x && x !== '|'; });
  }

  function normalizeTrackIds(raw) {
    return Array.isArray(raw) ? raw.map(String) : [];
  }

  function normalizeDetailTracks(raw) {
    return (Array.isArray(raw) ? raw : []).filter(function (t) { return t && typeof t === 'object'; }).map(function (t) {
      return {
        songId: t.songId != null ? String(t.songId) : '',
        songType: Number(t.songType || 0),
        mid: t.mid != null ? String(t.mid) : '',
        title: String(t.title || ''),
        artist: String(t.artist || '未知歌手'),
        album: String(t.album || ''),
        year: t.year != null ? String(t.year) : ''
      };
    });
  }

  function normalizeCacheFields(p) {
    const src = p && typeof p === 'object' ? p : {};
    let tracks = normalizeTrackList(src.tracks);
    let trackIds = normalizeTrackIds(src.trackIds);
    let detailTracks = normalizeDetailTracks(src.detailTracks);
    let detailFetchedAt = Number(src.detailFetchedAt) || 0;
    let detailLoaded = src.detailLoaded != null ? !!src.detailLoaded : (tracks.length > 0 || detailTracks.length > 0);
    return { tracks: tracks, trackIds: trackIds, detailTracks: detailTracks, detailFetchedAt: detailFetchedAt, detailLoaded: detailLoaded };
  }

  /** 列表优先同步结果合并：同步只带歌单目录时保留本机已有详情缓存。 */
  function mergeListFirst(incoming, prev, count) {
    const src = incoming && typeof incoming === 'object' ? incoming : {};
    const base = normalizeCacheFields(src);
    if (!prev) return base;
    if (!base.detailTracks.length) base.detailTracks = normalizeDetailTracks(prev.detailTracks);
    if (!base.detailFetchedAt) base.detailFetchedAt = Number(prev.detailFetchedAt) || 0;
    if (!base.tracks.length) base.tracks = normalizeTrackList(prev.tracks);
    if (!base.trackIds.length) base.trackIds = normalizeTrackIds(prev.trackIds);
    if (!base.detailLoaded && (base.detailTracks.length || base.tracks.length || base.trackIds.length)) base.detailLoaded = true;
    // 歌单曲目数量变了：旧详情仍留作失败兜底，但不再视为新鲜缓存。
    if (base.detailLoaded && count && base.detailTracks.length && base.detailTracks.length !== Number(count)) base.detailFetchedAt = 0;
    return base;
  }

  function detailTracksFromLikes(likes) {
    return (Array.isArray(likes) ? likes : []).filter(function (l) { return l && l.title; }).map(function (l) {
      return {
        songId: String(l.songId || ''),
        songType: Number(l.songType || 0),
        mid: String(l.mid || ''),
        title: String(l.title || ''),
        artist: String(l.artist || '未知歌手'),
        album: String(l.album || ''),
        year: l.year != null ? String(l.year) : ''
      };
    });
  }

  function cachedDetail(pl) {
    if (!pl) return null;
    const dt = normalizeDetailTracks(pl.detailTracks);
    if (!dt.length) return null;
    return {
      id: String(pl.id),
      name: pl.name,
      count: Number.isFinite(Number(pl.count)) ? Number(pl.count) : dt.length,
      tracks: dt,
      trackIds: normalizeTrackIds(pl.trackIds)
    };
  }

  function isFresh(pl, now) {
    if (!pl) return false;
    const dt = Array.isArray(pl.detailTracks) ? pl.detailTracks : [];
    const ts = Number(pl.detailFetchedAt) || 0;
    const at = now == null ? Date.now() : Number(now);
    return !!dt.length && ts > 0 && (at - ts) < TTL_MS;
  }

  function withFetchedDetail(pl, res, now) {
    const tracks = Array.isArray(res && res.tracks) ? res.tracks : [];
    const trackIds = normalizeTrackIds(res && res.trackIds);
    pl.name = String((res && res.name) || pl.name);
    pl.count = Number((res && res.count) || tracks.length);
    pl.trackIds = trackIds;
    pl.tracks = normalizeTrackList(tracks);
    pl.detailTracks = normalizeDetailTracks(tracks);
    pl.detailFetchedAt = now == null ? Date.now() : Number(now);
    pl.detailLoaded = true;
    return {
      id: String(pl.id), name: pl.name, count: pl.count,
      tracks: pl.detailTracks, trackIds: trackIds
    };
  }

  global.MSPlaylistCache = {
    TTL_MS: TTL_MS,
    normalizeTrackList: normalizeTrackList,
    normalizeTrackIds: normalizeTrackIds,
    normalizeDetailTracks: normalizeDetailTracks,
    normalizeCacheFields: normalizeCacheFields,
    mergeListFirst: mergeListFirst,
    detailTracksFromLikes: detailTracksFromLikes,
    cachedDetail: cachedDetail,
    isFresh: isFresh,
    withFetchedDetail: withFetchedDetail
  };
})(typeof window !== 'undefined' ? window : globalThis);
