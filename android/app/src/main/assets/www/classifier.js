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


  // v0.5.14：日文名（纯汉字写法也算）与韩流艺人不再被中文标题词拖进国风/华语
  var JP_SURNAMES = ['佐藤','鈴木','铃木','高橋','高桥','田中','渡辺','渡边','伊藤','山本','中村','小林','加藤','吉田','山田','佐々木','山口','松本','井上','木村','斎藤','齐藤','斋藤','山崎','池田','橋本','桥本','阿部','石川','山下','中島','中岛','石井','小川','前田','岡田','冈田','長谷川','长谷川','藤田','後藤','后藤','近藤','村上','遠藤','远藤','青木','坂本','福田','太田','西村','藤井','金子','岡本','冈本','藤原','中野','三浦','原田','中川','松田','竹内','小野','田村','中山','和田','石田','森田','上田','内田','柴田','酒井','宮崎','宫崎','横山','安藤','島田','岛田','工藤','大野','宮本','宫本','杉山','今井','丸山','増田','增田','高田','村田','平野','大塚','大冢','千葉','千叶','久保','松井','岩崎','桜井','樱井','木下','野口','松尾','野村','新井','菊地','大島','大岛','山内','古川','渡部','小山','菅原','小泉','武田','上野','松浦','佐久間','佐久间','平田','川口','星野','大谷','内藤','松岡','松冈','服部','岸本','水野','河野','小島','小岛','北村','秋山','五十嵐','五十岚','大西','熊谷','岡崎','冈崎','小沢','小泽','小野寺','栗原','小松','平井','伊東','伊东','岩田','大久保','早川','安田','藤本','前川','西川','小池','石橋','石桥'];
  var JP_NAMES = ['高梨康治','朝倉紀行','朝仓纪行','佐藤直紀','佐藤直纪','久石譲','久石让','坂本龍一','坂本龙一','澤野弘之','泽野弘之','梶浦由記','梶浦由记','菅野よう子','川井憲次','川井宪次','岩崎琢','光田康典','下村陽子','下村阳子','植松伸夫','祖堅正慶','祖坚正庆','横山菁児','林友樹','林友树','牛尾憲輔','牛尾宪辅','橋本由香利','桥本由香利','神思者','s.e.n.s.','小林未郁','米津玄師','米津玄师','宇多田光','中島美嘉','中岛美嘉','中島みゆき','中岛美雪','高橋洋子','高桥洋子','石川さゆり','坂本冬美','安室奈美恵','安室奈美惠','浜崎あゆみ','滨崎步','福山雅治','桑田佳祐','桑田佳佑','山口百恵','山口百惠','中森明菜','松田聖子','松田圣子','小田和正','玉置浩二','尾崎豊','尾崎丰','坂井泉水','zard','倉木麻衣','仓木麻衣','鬼束ちひろ','平原綾香','松任谷由実','松任谷由实','竹内まりや','安全地帯','安全地带','glay',"b'z",'mr.children','スピッツ','藤井風','藤井风','優里','优里','椎名林檎','中孝介','元ちとせ','夏川りみ','森山直太朗','河口恭吾','可苦可乐','コブクロ','いきものがかり','生物股长','ゆず','柚子'];
  ['larcenciel','globe','lunasea','xjapan','direngrey','thegazette','oneokrock','kinggnu','official髭男dism','radwimps','sekainoowari','backnumber','asiankungfugeneration','ellegarden','paymoneytomypain','coldrain','uverworld','aquatimez','t.m.revolution','jamproject','fripside','egoist','supercell','linkedhorizon','soundhorizon','kalafina','fictionjunction','mikanakashima','utadahikaru','namieamuro','kodakumi','ayumihamasaki','hikarutada','kobukuro','yorushika','yoasobi','majiko','daoko'].forEach(function (n) { JP_NAMES.push(n); });
  var JP_NAME_SET = {};
  JP_NAMES.forEach(function (n) { JP_NAME_SET[n] = true; });
  function normJpName(s) {
    return String(s || '').replace(/[\s·・.\-—_()（）\[\]【】\/'"’～~]/g, '').toLowerCase();
  }
  function isJapaneseArtist(artist) {
    var text = String(artist || '').trim();
    if (!text) return false;
    if (/[\u3040-\u30ff]/.test(text)) return true;
    var names = artistNames(text);
    for (var i = 0; i < names.length; i++) {
      var n = normJpName(names[i]);
      if (!n) continue;
      if (JP_NAME_SET[n]) return true;
      if (/^[\u4e00-\u9fff]{3,4}$/.test(n)) {
        for (var j = 0; j < JP_SURNAMES.length; j++) {
          if (n.indexOf(JP_SURNAMES[j]) === 0) return true;
        }
      }
    }
    return false;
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
    var isJpArtist = isJapaneseArtist(artist);
    var isEastAsianPop = isJpArtist;
    if (!isEastAsianPop) {
      cacheIndexed.forEach(function (item) {
        if (item.key === '流行 Pop\u0001日韩流行' && item.artists.some(function (n) { return names[n]; })) isEastAsianPop = true;
      });
    }
    var scores = {};
    cacheIndexed.forEach(function (item) {
      var rule = item.rule;
      var score = 0;
      var artistHit = !!(item.artists.length && item.artists.some(function (n) { return names[n]; }));
      // 日韩艺人没有明确命中该条歌手名单时，不靠标题词硬套国风/华语/欧美分类
      if (isEastAsianPop && !artistHit && (rule.big === '国风与民族' || rule.small === '欧美流行' ||
          /^华语/.test(rule.small) || rule.small === '网络热歌' || rule.small === '独立流行')) return;
      if (artistHit) score += num(weights.artist, 5.0);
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
    if (as2 === 'kana' || as2 === 'hangul' || ts2 === 'kana' || ts2 === 'hangul' || isEastAsianPop) {
      var k2 = '流行 Pop\u0001日韩流行';
      if (k2 in cacheOrder) {
        return { labels: [{ big: '流行 Pop', small: '日韩流行' }], confidence: 0.30, review: true, pending: false };
      }
    }
    return { labels: [{ big: UNKNOWN_BIG, small: UNKNOWN_SMALL }], confidence: 0, review: true, pending: true };
  }

  window.MSClassifier = { classify: classify, isJapaneseArtist: isJapaneseArtist };
})();
