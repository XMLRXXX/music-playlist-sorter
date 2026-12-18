// Desktop v3 rule classifier, ported for the Android WebView app.
(function () {
  'use strict';

  var DATA = window.MS_RULES_V3 || { weights: {}, rules: [] };
  var UNKNOWN_BIG = '其他';
  var UNKNOWN_SMALL = '未分类 / 待定';

  function scriptOf(text) {
    var s = String(text || '');
    if (/[\u3040-\u30ff]/.test(s)) return 'kana';
    if (/[\uac00-\ud7af\u1100-\u11ff]/.test(s)) return 'hangul';
    if (/[\u0400-\u04ff]/.test(s)) return 'cyrillic';
    if (/[\u4e00-\u9fff]/.test(s)) return 'cjk';
    if (/[A-Za-z]/.test(s)) return 'latin';
    return 'other';
  }
  function artistNames(artist) {
    var text = String(artist || '').trim();
    if (!text) return [];
    var raw = [text];
    function strip(s) { return s.replace(/\s*[\(（].*?[\)）]\s*/g, '').trim(); }
    text.split(/\s*[/、&,，;；]\s*/).forEach(function (part) {
      part = part.trim();
      if (!part) return;
      raw.push(part);
      var st = strip(part);
      if (st && st !== part) raw.push(st);
    });
    var whole = strip(text);
    if (whole && whole !== text) raw.push(whole);
    var seen = {};
    var out = [];
    raw.forEach(function (n) {
      var k = String(n).toLowerCase();
      if (!k || seen[k]) return;
      seen[k] = true;
      out.push(k);
    });
    return out;
  }
  function yearOf(row) {
    var m = String(row && (row.year != null ? row.year : (row.releaseDate || row.release_date || '')) || '').match(/(19|20)\d{2}/);
    if (!m) return null;
    var y = parseInt(m[0], 10);
    return y >= 1900 && y <= 2100 ? y : null;
  }
  function num(v, d) {
    var n = parseFloat(v);
    return isFinite(n) ? n : d;
  }
  var weights = DATA.weights || {};
  var rules = DATA.rules || [];

  // Pre-compile rules for a given taxonomy; taxonomy changes are rare, so cache per signature.
  var cacheSig = '';
  var cacheIndexed = [];
  var cacheOrder = {};
  var cachePrio = {};
  function prepare(taxonomy) {
    var tax = Array.isArray(taxonomy) ? taxonomy : [];
    var sig = tax.map(function (b) { return b.name + ':' + (b.children || []).join(','); }).join('|');
    if (sig === cacheSig) return;
    cacheSig = sig;
    cacheIndexed = [];
    cacheOrder = {};
    cachePrio = {};
    var idx = 0;
    tax.forEach(function (b) {
      (b.children || []).forEach(function (s) {
        cacheOrder[b.name + '\u0001' + s] = idx++;
      });
    });
    rules.forEach(function (rule) {
      var key = String(rule.big || '') + '\u0001' + String(rule.small || '');
      if (!(key in cacheOrder)) return;
      var prio = parseInt(rule.priority || 0, 10);
      if (!isFinite(prio)) prio = 0;
      cachePrio[key] = Math.max(key in cachePrio ? cachePrio[key] : -1000000000, prio);
      var pats = [];
      (rule.patterns || []).forEach(function (p) {
        try { pats.push(new RegExp(p, 'i')); } catch (e) {}
      });
      var lc = function (arr) { return (arr || []).filter(Boolean).map(function (x) { return String(x).toLowerCase(); }); };
      cacheIndexed.push({
        rule: rule,
        key: key,
        artists: lc(rule.artists),
        titles: lc(rule.titles),
        albums: lc(rule.albums),
        patterns: pats,
        weak: lc(rule.weak),
        negatives: lc(rule.negatives)
      });
    });
  }

  function classify(row, taxonomy) {
    prepare(taxonomy);
    var title = String(row && row.title || '').trim();
    var artist = String(row && row.artist || '').trim();
    var album = String(row && row.album || '').trim();
    var year = yearOf(row);
    var tCf = title.toLowerCase(), aCf = artist.toLowerCase(), alCf = album.toLowerCase();
    var names = {};
    artistNames(artist).forEach(function (n) { names[n] = true; });
    var artistScript = scriptOf(artist);
    var titleScript = scriptOf(title);
    var scores = {};
    cacheIndexed.forEach(function (item) {
      var rule = item.rule;
      var score = 0;
      if (item.artists.length && item.artists.some(function (n) { return names[n]; })) score += num(weights.artist, 5.0);
      var titleHit = item.titles.length ? item.titles.some(function (t) { return tCf.indexOf(t) >= 0; }) : false;
      if (!titleHit && item.patterns.length) titleHit = item.patterns.some(function (p) { return p.test(title); });
      if (titleHit) score += num(weights.title, 4.0);
      var albumHit = item.albums.length ? item.albums.some(function (a) { return alCf.indexOf(a) >= 0; }) : false;
      if (!albumHit && item.patterns.length && album) albumHit = item.patterns.some(function (p) { return p.test(album); });
      if (albumHit) score += num(weights.album, 3.0);
      if (item.weak.length) {
        var hay = tCf + ' ' + alCf;
        if (item.weak.some(function (w) { return hay.indexOf(w) >= 0; })) score += num(weights.weak, 1.5);
      }
      var as = rule.artist_script || [];
      if (as.length && as.indexOf(artistScript) >= 0) score += num(weights.language_artist, 2.0);
      var ts = rule.title_script || [];
      if (ts.length && ts.indexOf(titleScript) >= 0) score += num(weights.language_title, 1.0);
      var years = rule.years;
      if (year !== null && Array.isArray(years) && years.length === 2) {
        var y0 = parseInt(years[0], 10), y1 = parseInt(years[1], 10);
        if (isFinite(y0) && isFinite(y1) && y0 <= year && year <= y1) score += num(weights.year, 1.0);
      }
      if (item.negatives.length) {
        var nh = tCf + ' ' + alCf;
        if (item.negatives.some(function (n) { return nh.indexOf(n) >= 0; })) score += num(weights.negative, -10.0);
      }
      score *= num(rule.weight, 1.0);
      if (score) scores[item.key] = (scores[item.key] || 0) + score;
    });
    var ranked = Object.keys(scores).filter(function (k) { return scores[k] > 0; }).map(function (k, i) {
      var p = k.split('\u0001');
      return { big: p[0], small: p[1], key: k, score: scores[k] };
    });
    ranked.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      var pa = cachePrio[a.key] || 0, pb = cachePrio[b.key] || 0;
      if (pb !== pa) return pb - pa;
      return (cacheOrder[a.key] || 9999) - (cacheOrder[b.key] || 9999);
    });
    ranked = ranked.filter(function (x) { return x.score >= 2.5; });
    if (ranked.length) {
      var top = ranked[0].score;
      var second = ranked.length > 1 ? ranked[1].score : 0;
      var labels = ranked.slice(0, 3).map(function (x) { return { big: x.big, small: x.small }; });
      var conf = Math.max(0, Math.min(1, top / 8.0));
      if (ranked.length > 1 && (top - second) < 1.5) conf = Math.max(0, conf - 0.15);
      return { labels: labels, confidence: conf, review: conf < 0.55, pending: false };
    }
    var ts2 = scriptOf(title), as2 = scriptOf(artist);
    if (as2 === 'kana' || as2 === 'hangul' || ts2 === 'kana' || ts2 === 'hangul') {
      var k2 = '流行 Pop\u0001日韩流行';
      if (k2 in cacheOrder) {
        return { labels: [{ big: '流行 Pop', small: '日韩流行' }], confidence: 0.30, review: true, pending: false };
      }
    }
    return { labels: [{ big: UNKNOWN_BIG, small: UNKNOWN_SMALL }], confidence: 0, review: true, pending: true };
  }

  window.MSClassifier = { classify: classify };
})();