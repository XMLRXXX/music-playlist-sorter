// v0.5.16 artist-first classifier for MusicSorter Android.
// 规则：歌手能确定类目时只按歌手类目归类，歌名只在歌手自己的候选类目内细分；
// 歌手无法判断类目时，先按歌名/地区给候选，再由原唱歌手档案反查后按原唱歌手类目归类。
(function () {
  'use strict';

  var DATA = window.MS_RULES_V3 || { weights: {}, rules: [] };
  var UNKNOWN_BIG = '其他';
  var UNKNOWN_SMALL = '未分类 / 待定';

  var KANA_RE = /[\u3041-\u3096\u30a1-\u30fa\u30fc-\u30ff\uff66-\uff9d]/;
  function scriptOf(text) {
    var s = String(text || '');
    if (KANA_RE.test(s)) return 'kana';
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
    function strip(s) {
      return s.replace(/\s*[\(（].*?[\)）]\s*/g, '').trim();
    }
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
  function normKey(s) {
    return String(s || '').replace(/[\s·・.\-—_()（）\[\]【】\/'"’～~]/g, '').toLowerCase();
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

  // ── 歌手地区与别名 ───────────────────────────────────────
  var JP_SURNAMES = ['佐藤','鈴木','铃木','高橋','高桥','田中','渡辺','渡边','伊藤','山本','中村','小林','加藤','吉田','山田','佐々木','山口','松本','井上','木村','斎藤','齐藤','斋藤','山崎','池田','橋本','桥本','阿部','石川','山下','中島','中岛','石井','小川','前田','岡田','冈田','長谷川','长谷川','藤田','後藤','后藤','近藤','村上','遠藤','远藤','青木','坂本','福田','太田','西村','藤井','金子','岡本','冈本','藤原','中野','三浦','原田','中川','松田','竹内','小野','田村','中山','和田','石田','森田','上田','内田','柴田','酒井','宮崎','宫崎','横山','安藤','島田','岛田','工藤','大野','宮本','宫本','杉山','今井','丸山','増田','增田','高田','村田','平野','大塚','大冢','千葉','千叶','久保','松井','岩崎','桜井','樱井','木下','野口','松尾','野村','新井','菊地','大島','大岛','山内','古川','渡部','小山','菅原','小泉','武田','上野','松浦','佐久間','佐久间','平田','川口','星野','大谷','内藤','松岡','松冈','服部','岸本','水野','河野','小島','小岛','北村','秋山','五十嵐','五十岚','大西','熊谷','岡崎','冈崎','小沢','小泽','小野寺','栗原','小松','平井','伊東','伊东','岩田','大久保','早川','安田','藤本','前川','西川','小池','石橋','石桥'];
  var JP_NAMES = ['高梨康治','朝倉紀行','朝仓纪行','佐藤直紀','佐藤直纪','久石譲','久石让','坂本龍一','坂本龙一','澤野弘之','泽野弘之','梶浦由記','梶浦由记','菅野よう子','川井憲次','川井宪次','岩崎琢','光田康典','下村陽子','下村阳子','植松伸夫','祖堅正慶','祖坚正庆','横山菁児','林友樹','林友树','牛尾憲輔','牛尾宪辅','橋本由香利','桥本由香利','神思者','s.e.n.s.','小林未郁','米津玄師','米津玄师','宇多田光','中島美嘉','中岛美嘉','中島みゆき','中岛美雪','高橋洋子','高桥洋子','石川さゆり','坂本冬美','安室奈美恵','安室奈美惠','浜崎あゆみ','滨崎步','福山雅治','桑田佳祐','桑田佳佑','山口百恵','山口百惠','中森明菜','松田聖子','松田圣子','小田和正','玉置浩二','尾崎豊','尾崎丰','坂井泉水','zard','倉木麻衣','仓木麻衣','鬼束ちひろ','平原綾香','松任谷由実','松任谷由实','竹内まりや','安全地帯','安全地带','glay',"b'z",'mr.children','スピッツ','藤井風','藤井风','優里','优里','椎名林檎','中孝介','元ちとせ','夏川りみ','森山直太朗','河口恭吾','可苦可乐','コブクロ','いきものがかり','生物股长','ゆず','柚子'];
  ['larcenciel','globe','lunasea','xjapan','direngrey','thegazette','oneokrock','kinggnu','official髭男dism','radwimps','sekainoowari','backnumber','asiankungfugeneration','ellegarden','paymoneytomypain','coldrain','uverworld','aquatimez','t.m.revolution','jamproject','fripside','egoist','supercell','linkedhorizon','soundhorizon','kalafina','fictionjunction','mikanakashima','utadahikaru','namieamuro','kodakumi','ayumihamasaki','hikarutada','kobukuro','yorushika','yoasobi','majiko','daoko'].forEach(function (n) { JP_NAMES.push(n); });
  var COMPOSERS = ['高梨康治','朝倉紀行','朝仓纪行','佐藤直紀','佐藤直纪','久石譲','久石让','坂本龍一','坂本龙一','澤野弘之','泽野弘之','梶浦由記','梶浦由记','菅野よう子','川井憲次','川井宪次','岩崎琢','光田康典','下村陽子','下村阳子','植松伸夫','祖堅正慶','祖坚正庆','横山菁児','林友樹','林友树','牛尾憲輔','牛尾宪辅','橋本由香利','桥本由香利','神思者','s.e.n.s.'];
  var KOREAN_NAMES = ['安七炫','脸红的思春期','泰妍','taeyeon','金泰妍','iu','李知恩','bigbang','blackpink','bts','exo','twice','newjeans','aespa','seventeen','straykids','stray kids','itzy','ive','lesserafim','le sserafim','g-dragon','psy','zico','tablo','enhypen','txt','tomorrow x together','vixx','gfriend','ailee','jyp','sm town','nct','tae yeon','김도연','나몰라패밀리 jw','진실','케이팝 스토리','yiruma','이루마'];

  var JP_NAME_SET = {};
  JP_NAMES.forEach(function (n) { JP_NAME_SET[normKey(n)] = true; });
  var KOREAN_NAME_SET = {};
  KOREAN_NAMES.forEach(function (n) { KOREAN_NAME_SET[normKey(n)] = true; });

  function isJapaneseArtist(artist) {
    var text = String(artist || '').trim();
    if (!text) return false;
    if (KANA_RE.test(text)) return true;
    var names = artistNames(text);
    for (var i = 0; i < names.length; i++) {
      var n = normKey(names[i]);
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
  function isKoreanArtist(artist) {
    var text = String(artist || '').trim();
    if (!text) return false;
    if (/[\uac00-\ud7af\u1100-\u11ff]/.test(text)) return true;
    var names = artistNames(text);
    for (var i = 0; i < names.length; i++) {
      if (KOREAN_NAME_SET[normKey(names[i])]) return true;
    }
    return false;
  }

  var RAW_ALIASES = {
    '宇多田ヒカル': '宇多田光',
    'utadahikaru': '宇多田光',
    'hikarutada': '宇多田光',
    '米津玄师': '米津玄師',
    'kenshiyonezu': '米津玄師',
    '坂本龍一': '坂本龙一',
    '久石譲': '久石让',
    '澤野弘之': '泽野弘之',
    '朝倉紀行': '朝仓纪行',
    '佐藤直紀': '佐藤直纪',
    '高橋洋子': '高桥洋子',
    '中島美嘉': '中岛美嘉',
    '安室奈美恵': '安室奈美惠',
    '浜崎あゆみ': '滨崎步',
    'g.e.m. 邓紫棋': 'G.E.M. 邓紫棋',
    'g.e.m.邓紫棋': 'G.E.M. 邓紫棋',
    '邓紫棋': 'G.E.M. 邓紫棋'
  };
  var ARTIST_ALIASES = {};
  Object.keys(RAW_ALIASES).forEach(function (k) { ARTIST_ALIASES[normKey(k)] = RAW_ALIASES[k].toLowerCase(); });

  var RAW_OVERRIDES = {
    '林俊杰': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '陈奕迅': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '李荣浩': { region: 'cn', genres: ['华语流行'], role: '歌手' },
    '单依纯': { region: 'cn', genres: ['华语流行'], role: '歌手' },
    '张靓颖': { region: 'cn', genres: ['华语流行'], role: '歌手' },
    '周杰伦': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '许嵩': { region: 'cn', genres: ['华语流行', '国风流行'], role: '歌手' },
    '周深': { region: 'cn', genres: ['华语流行', '国风流行'], role: '歌手' },
    'G.E.M. 邓紫棋': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '林宥嘉': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '田馥甄': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '蔡依林': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '张惠妹': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '张韶涵': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '王心凌': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '孙燕姿': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '梁静茹': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '光良': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '周传雄': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '方大同': { region: 'hktw', genres: ['R&B 与 Soul'], role: '歌手' },
    '陶喆': { region: 'hktw', genres: ['R&B 与 Soul', '华语流行'], role: '歌手' },
    '王力宏': { region: 'hktw', genres: ['R&B 与 Soul', '华语流行'], role: '歌手' },
    'A-Lin': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    'J.Sheon': { region: 'hktw', genres: ['R&B 与 Soul'], role: '歌手' },
    'Karencici': { region: 'hktw', genres: ['R&B 与 Soul'], role: '歌手' },
    'BY2': { region: 'hktw', genres: ['华语流行'], role: '组合' },
    'F.I.R.': { region: 'hktw', genres: ['华语流行'], role: '组合' },
    'S.H.E': { region: 'hktw', genres: ['华语流行'], role: '组合' },
    'Energy': { region: 'hktw', genres: ['华语流行'], role: '组合' },
    'HENRY刘宪华': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    'Eric周兴哲': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    'Lara梁心颐': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    'Dizzy Dizzo': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '曹格': { region: 'hktw', genres: ['R&B 与 Soul'], role: '歌手' },
    '温岚': { region: 'hktw', genres: ['R&B 与 Soul'], role: '歌手' },
    '萧亚轩': { region: 'hktw', genres: ['华语流行'], role: '歌手' },
    '袁娅维': { region: 'cn', genres: ['R&B 与 Soul'], role: '歌手' },
    '余佳运': { region: 'cn', genres: ['R&B 与 Soul'], role: '歌手' },
    '胡彦斌': { region: 'cn', genres: ['R&B 与 Soul', '华语流行'], role: '歌手' }
  };
  var ARTIST_OVERRIDES = {};
  Object.keys(RAW_OVERRIDES).forEach(function (k) { ARTIST_OVERRIDES[normKey(k)] = RAW_OVERRIDES[k]; });
  COMPOSERS.forEach(function (n) {
    ARTIST_OVERRIDES[normKey(n)] = { region: 'jp', genres: ['影视与游戏 OST'], role: '作曲人' };
  });
  JP_NAMES.forEach(function (n) {
    var k = normKey(n);
    if (!ARTIST_OVERRIDES[k]) ARTIST_OVERRIDES[k] = { region: 'jp', genres: [], role: '歌手' };
  });
  KOREAN_NAMES.forEach(function (n) {
    var k = normKey(n);
    if (!ARTIST_OVERRIDES[k]) ARTIST_OVERRIDES[k] = { region: 'kr', genres: [], role: '歌手' };
  });

  var REGION_LABELS = {
    cn: '内地', hktw: '港台', jp: '日本', kr: '韩国', ea: '日韩', west: '欧美', unknown: '未知'
  };
  function scopeOfRegion(region) {
    if (region === 'cn' || region === 'hktw') return 'chinese';
    if (region === 'jp' || region === 'kr' || region === 'ea') return 'east_asia';
    if (region === 'west') return 'western';
    return 'unknown';
  }
  function ruleScopeOf(rule) {
    var small = String(rule.small || '');
    if (small === '日韩流行') return 'east_asia';
    if (/^欧美/.test(small)) return 'western';
    if (rule.big === '国风与民族' || /^华语/.test(small) || small === '城市民谣' ||
        small === '网络热歌' || small === '独立流行') return 'chinese';
    return 'neutral';
  }
  function scopeAllowed(profileScope, ruleScope) {
    if (ruleScope === 'neutral' || !profileScope || profileScope === 'unknown') return true;
    return profileScope === ruleScope;
  }

  function keywordHit(hay, kw) {
    kw = String(kw || '');
    if (!kw) return false;
    if (/^[a-z0-9][a-z0-9\s'&.-]*$/i.test(kw)) {
      var esc = kw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      return new RegExp('(^|[^a-z0-9])' + esc + '([^a-z0-9]|$)', 'i').test(hay);
    }
    return hay.indexOf(kw) >= 0;
  }

  // ── 规则索引（同一大类/小类合并为一条，避免重复计分） ─────
  var cacheSig = '';
  var cacheIndexed = [];
  var cacheOrder = {};
  var cachePrio = {};
  var artistRuleIndex = {};
  var TAXONOMY_REF = [];

  function mergeUnique(base, add) {
    var seen = {};
    base.forEach(function (x) { seen[x] = true; });
    (add || []).forEach(function (x) {
      var k = String(x).toLowerCase();
      if (!k || seen[k]) return;
      seen[k] = true;
      base.push(k);
    });
  }
  function indexRuleArtists(item) {
    var seen = {};
    item.artists.forEach(function (raw) {
      artistNames(raw).forEach(function (n) {
        if (!artistRuleIndex[n]) artistRuleIndex[n] = [];
        if (seen[n]) return;
        seen[n] = true;
        artistRuleIndex[n].push({ key: item.key, scope: item.scope, big: item.big, small: item.small });
      });
    });
  }
  function prepare(taxonomy) {
    var tax = Array.isArray(taxonomy) ? taxonomy : [];
    var sig = tax.map(function (b) { return b.name + ':' + (b.children || []).join(','); }).join('|');
    if (sig === cacheSig) return;
    cacheSig = sig;
    TAXONOMY_REF = tax;
    cacheIndexed = [];
    cacheOrder = {};
    cachePrio = {};
    artistRuleIndex = {};
    var idx = 0;
    tax.forEach(function (b) {
      (b.children || []).forEach(function (s) {
        cacheOrder[b.name + '\u0001' + s] = idx++;
      });
    });
    var byKey = {};
    rules.forEach(function (rule) {
      var key = String(rule.big || '') + '\u0001' + String(rule.small || '');
      if (!(key in cacheOrder)) return;
      var prio = parseInt(rule.priority || 0, 10);
      if (!isFinite(prio)) prio = 0;
      cachePrio[key] = Math.max(key in cachePrio ? cachePrio[key] : -1000000000, prio);
      var item = byKey[key];
      if (!item) {
        item = byKey[key] = {
          rule: rule, key: key, big: rule.big, small: rule.small,
          artists: [], titles: [], albums: [], pats: [], weak: [], negatives: [],
          weight: num(rule.weight, 1)
        };
        cacheIndexed.push(item);
      } else {
        item.weight = Math.max(item.weight, num(rule.weight, 1));
      }
      mergeUnique(item.artists, (rule.artists || []).map(function (x) { return String(x).toLowerCase(); }));
      mergeUnique(item.titles, (rule.titles || []).map(function (x) { return String(x).toLowerCase(); }));
      mergeUnique(item.albums, (rule.albums || []).map(function (x) { return String(x).toLowerCase(); }));
      mergeUnique(item.weak, (rule.weak || []).map(function (x) { return String(x).toLowerCase(); }));
      mergeUnique(item.negatives, (rule.negatives || []).map(function (x) { return String(x).toLowerCase(); }));
      (rule.patterns || []).forEach(function (p) {
        try { item.pats.push(new RegExp(p, 'i')); } catch (e) {}
      });
      if (rule.artist_script) item.artist_script = rule.artist_script;
      if (rule.title_script) item.title_script = rule.title_script;
      if (rule.years) item.years = rule.years;
    });
    cacheIndexed.forEach(function (item) {
      item.scope = ruleScopeOf(item.rule);
      item.artistSet = {};
      item.artists.forEach(function (raw) {
        artistNames(raw).forEach(function (n) { item.artistSet[n] = true; });
      });
      indexRuleArtists(item);
    });
  }

  function expandedNames(artist) {
    var out = [];
    var seen = {};
    function add(n) {
      var k = String(n || '').toLowerCase();
      if (!k || seen[k]) return;
      seen[k] = true;
      out.push(k);
    }
    artistNames(artist).forEach(function (n) {
      add(n);
      var canonical = ARTIST_ALIASES[normKey(n)];
      if (canonical) add(canonical);
    });
    return out;
  }

  function getArtistProfile(artist) {
    var raw = String(artist || '').trim();
    var names = expandedNames(raw);
    var override = null;
    for (var i = 0; i < names.length; i++) {
      var ov = ARTIST_OVERRIDES[normKey(names[i])];
      if (ov) { override = ov; break; }
    }
    var entries = [];
    var seenKey = {};
    names.forEach(function (n) {
      (artistRuleIndex[n] || []).forEach(function (e) {
        if (seenKey[e.key]) return;
        seenKey[e.key] = true;
        entries.push(e);
      });
    });
    var region = '';
    if (override && override.region) region = override.region;
    else if (isJapaneseArtist(raw)) region = 'jp';
    else if (isKoreanArtist(raw)) region = 'kr';
    else {
      var found = {};
      entries.forEach(function (e) { found[e.scope] = true; });
      if (found.east_asia) region = 'ea';
      else if (found.western) region = 'west';
      else if (found.chinese) region = 'cn';
      else {
        var sc = scriptOf(raw);
        if (sc === 'latin') region = 'west';
        else if (sc === 'kana') region = 'jp';
        else if (sc === 'hangul') region = 'kr';
        else if (sc === 'cjk') region = 'cn';
        else region = 'unknown';
      }
    }
    var genres = [];
    if (override && override.genres) {
      override.genres.forEach(function (g) { if (genres.indexOf(g) < 0) genres.push(g); });
    }
    entries.forEach(function (e) {
      if (genres.indexOf(e.small) < 0) genres.push(e.small);
    });
    var role = (override && override.role) || '歌手';
    if (!override && genres.indexOf('影视与游戏 OST') >= 0) role = '作曲人';
    var scope = scopeOfRegion(region);
    var categoryKeys = entries.map(function (e) { return e.key; });
    // 已收录歌手但规则里没有艺人条目时，用档案里的风格映射候选类目（如只写在 RAW_OVERRIDES 的歌手）
    if (!categoryKeys.length && override && override.genres && override.genres.length) {
      var seenCat = {};
      TAXONOMY_REF.forEach(function (b) {
        (b.children || []).forEach(function (sm) {
          var key = b.name + '\u0001' + sm;
          if (seenCat[key]) return;
          if (override.genres.indexOf(sm) < 0 && override.genres.indexOf(b.name) < 0) return;
          if (!scopeAllowed(scope, ruleScopeOf({ big: b.name, small: sm }))) return;
          seenCat[key] = true;
          categoryKeys.push(key);
        });
      });
    }
    return {
      name: raw,
      region: region,
      regionLabel: REGION_LABELS[region] || '未知',
      scope: scope,
      genres: genres,
      role: role,
      known: !!override || entries.length > 0,
      categoryKeys: categoryKeys,
      rules: entries.map(function (e) { return e.big + '/' + e.small; })
    };
  }

  function classify(row, taxonomy) {
    prepare(taxonomy);
    var title = String(row && row.title || '').trim();
    var artist = String(row && row.artist || '').trim();
    var originalArtist = String(row && (row.originalArtist || row._originalArtist) || '').trim();
    var album = String(row && row.album || '').trim();
    var year = yearOf(row);
    var tCf = title.toLowerCase(), alCf = album.toLowerCase();
    var ownProfile = getArtistProfile(artist);
    var origProfile = originalArtist ? getArtistProfile(originalArtist) : null;
    var profile = ownProfile;
    var viaOriginal = false;
    // 歌手优先：自己的歌手档案有类目时，歌名只能在这位歌手自己的候选类目里细分；
    // 只有歌手本身判断不出类目时，才使用原唱歌手档案（原唱反查缓存或联网结果）。
    if (ownProfile.categoryKeys.length === 0 && origProfile) {
      if (origProfile.categoryKeys.length > 0 || !ownProfile.known) {
        profile = origProfile;
        viaOriginal = true;
      }
    }
    var matchArtist = viaOriginal ? originalArtist : artist;
    var names = {};
    expandedNames(matchArtist).forEach(function (n) { names[n] = true; });
    var artistScript = scriptOf(artist);
    var titleScript = scriptOf(title);
    var allowedKeys = null;
    if (profile.categoryKeys.length) {
      allowedKeys = {};
      profile.categoryKeys.forEach(function (k) { allowedKeys[k] = true; });
    }
    var artistCategoryAuthoritative = profile.categoryKeys.length > 0;
    var scores = {};

    cacheIndexed.forEach(function (item) {
      // 已确定类目的歌手：只允许该歌手自己的候选类目，歌名/专辑/年份不能把歌改到别的类目。
      if (allowedKeys) {
        if (!allowedKeys[item.key]) return;
      } else if (!scopeAllowed(profile.scope, item.scope)) {
        return;
      }
      var score = 0;
      var artistHit = false;
      for (var n in names) {
        if (names[n] && item.artistSet[n]) { artistHit = true; break; }
      }
      if (artistHit) score += num(weights.artist, 5.0);
      // 候选池窄化后，如果歌手条目未命中（如 override 风格映射），给一个基础底分，避免已有类目反而落空。
      if (artistCategoryAuthoritative && !artistHit) score += Math.max(2.6, num(weights.artist, 5.0) * 0.55);
      var titleHit = false;
      if (item.titles.length) {
        titleHit = item.titles.some(function (t) { return keywordHit(tCf, t); });
      }
      if (!titleHit && item.pats.length) titleHit = item.pats.some(function (p) { return p.test(title); });
      if (titleHit) score += num(weights.title, 4.0);
      var albumHit = false;
      if (item.albums.length) {
        albumHit = item.albums.some(function (a) { return keywordHit(alCf, a); });
      }
      if (!albumHit && item.pats.length && album) albumHit = item.pats.some(function (p) { return p.test(album); });
      if (albumHit) score += num(weights.album, 3.0);
      if (item.weak.length) {
        var hay = tCf + ' ' + alCf;
        if (item.weak.some(function (w) { return keywordHit(hay, w); })) score += num(weights.weak, 1.5);
      }
      var as = item.artist_script || [];
      if (as.length && as.indexOf(artistScript) >= 0) score += num(weights.language_artist, 2.0);
      var ts = item.title_script || [];
      if (ts.length && ts.indexOf(titleScript) >= 0) score += num(weights.language_title, 1.0);
      var years = item.years;
      if (year !== null && Array.isArray(years) && years.length === 2) {
        var y0 = parseInt(years[0], 10), y1 = parseInt(years[1], 10);
        if (isFinite(y0) && isFinite(y1) && y0 <= year && year <= y1) score += num(weights.year, 1.0);
      }
      // 歌手自有类目已锁定时，版本后缀（DJ版/remix 等）负分不能把歌手自己的类目清零；
      // 这些负分只在未知歌手靠歌名/地区兜底时参与筛选。
      if (item.negatives.length && !artistCategoryAuthoritative) {
        var nh = tCf + ' ' + alCf;
        if (item.negatives.some(function (n2) { return keywordHit(nh, n2); })) score += num(weights.negative, -10.0);
      }
      score *= num(item.weight, 1.0);
      if (score) scores[item.key] = score;
    });

    var ranked = Object.keys(scores).filter(function (k) { return scores[k] > 0; }).map(function (k) {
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
      // 同一大类只保留最高分的小类；跨大类最多保留 3 个
      var picked = [];
      var usedBig = {};
      ranked.forEach(function (x) {
        if (picked.length >= 3) return;
        if (usedBig[x.big]) return;
        usedBig[x.big] = true;
        picked.push(x);
      });
      var top = ranked[0].score;
      var second = ranked.length > 1 ? ranked[1].score : 0;
      var labels = picked.map(function (x) { return { big: x.big, small: x.small }; });
      var conf = Math.max(0, Math.min(1, top / 8.0));
      if (ranked.length > 1 && (top - second) < 1.5) conf = Math.max(0, conf - 0.15);
      return {
        labels: labels,
        confidence: conf,
        review: conf < 0.55,
        pending: false,
        needsOriginalLookup: !viaOriginal && !originalArtist && ownProfile.categoryKeys.length === 0 && !ownProfile.known,
        viaOriginalArtist: viaOriginal,
        matchedArtist: viaOriginal ? originalArtist : '',
        artistProfile: { region: profile.regionLabel, role: profile.role, genres: profile.genres }
      };
    }

    var ts2 = scriptOf(title), as2 = scriptOf(artist);
    var needsOriginalLookup = !viaOriginal && !originalArtist && ownProfile.categoryKeys.length === 0 && !ownProfile.known;
    if (profile.scope === 'east_asia' || as2 === 'kana' || as2 === 'hangul' || ts2 === 'kana' || ts2 === 'hangul') {
      var k2 = '流行 Pop\u0001日韩流行';
      if (k2 in cacheOrder) {
        return {
          labels: [{ big: '流行 Pop', small: '日韩流行' }],
          confidence: 0.30,
          review: true,
          pending: false,
          needsOriginalLookup: !viaOriginal && !originalArtist && !ownProfile.known,
          viaOriginalArtist: viaOriginal,
          matchedArtist: viaOriginal ? originalArtist : '',
          artistProfile: { region: profile.regionLabel, role: profile.role, genres: profile.genres }
        };
      }
    }
    return {
      labels: [{ big: UNKNOWN_BIG, small: UNKNOWN_SMALL }],
      confidence: 0,
      review: true,
      pending: true,
      needsOriginalLookup: needsOriginalLookup,
      viaOriginalArtist: viaOriginal,
      matchedArtist: viaOriginal ? originalArtist : '',
      artistProfile: { region: profile.regionLabel, role: profile.role, genres: profile.genres }
    };
  }

  // ── 二创 / 未知歌手：歌名反查原唱歌手 ────────────────────
  // 只用于歌手无法确定类目的歌曲；清理歌名里的 DJ / Remix / 翻唱 / 伴奏等版本后缀。
  function cleanTitleForLookup(title) {
    var s = String(title || '').trim();
    if (!s) return '';
    s = s.replace(/[（(\[【][^（()）\[\]【】]*[）)\]】]/g, ' ');
    s = s.replace(/\s*[-–—~～]\s*(?:dj|remix|live|cover|伴奏|纯音乐|片段|翻唱|弹鼓|加速|降调|升调|女声|男声|完整版|高潮|电音|戏腔|高燃|氛围|混音|钢琴版|钢琴曲|器乐版|演奏版|instrumental|inst\.?|piano\s*ver(?:sion)?|mashup|串烧)[^\s]*.*$/i, ' ');
    s = s.replace(/\s+(?:dj|remix|live|cover|伴奏|纯音乐|片段|翻唱|弹鼓版|弹鼓|加速版|降调版|升调版|女声版|男声版|完整版|高潮版|戏腔版|高燃版|氛围版|混音版|电音版|钢琴版|钢琴曲|器乐版|演奏版|instrumental|inst\.?|piano\s*ver(?:sion)?)[^\s]*.*$/i, ' ');
    return s.replace(/\s+/g, ' ').trim();
  }
  function pickOriginalArtist(candidates, title, artist) {
    var list = Array.isArray(candidates) ? candidates : [];
    var clean = cleanTitleForLookup(title).toLowerCase();
    if (!clean) return null;
    var versionRe = /(?:^|[\s(（\[【-])(dj|remix|live|cover|伴奏|纯音乐|片段|翻唱|弹鼓|加速|降调|升调|女声版|男声版|完整版|戏腔|高燃|氛围|混音|mashup|串烧|电音|piano\s*ver|instrumental|inst\.?)|dj版|dj弹鼓|dj戏腔|dj氛围|dj高燃|钢琴版|钢琴曲|器乐版|演奏版/i;
    var artistNorm = String(artist || '').trim().toLowerCase();
    var rows = [];
    list.forEach(function (c) {
      if (!c) return;
      var ct = String(c.title || '').trim();
      var ca = String(c.artist || '').trim();
      if (!ct || !ca) return;
      var ctLower = ct.toLowerCase();
      var cbase = cleanTitleForLookup(ct).toLowerCase();
      var score = 0;
      if (cbase === clean) score += 6;
      else if (ctLower.indexOf(clean) >= 0) score += 3;
      else return;
      var isVersion = versionRe.test(ct) || versionRe.test(ca);
      var looksCover = /(翻唱|cover|伴奏|纯音乐|片段|demo|铃声|串烧|mashup|dj|remix|弹鼓|戏腔|混音|电音|钢琴版|钢琴曲|器乐版|演奏版|piano\s*ver|instrumental|inst\.?)/i.test(ct + ' ' + ca);
      if (!isVersion && !looksCover) score += 3;
      else score -= 2;
      if (/原唱|原版/.test(ct)) score += 1;
      if (artistNorm && ca.toLowerCase() === artistNorm) score += 4;
      var pub = parseInt(c.pubtime, 10);
      if (!isFinite(pub) || pub <= 0) pub = 0;
      rows.push({ artist: ca, title: ct, album: String(c.album || ''), pubtime: pub, score: score });
    });
    if (!rows.length) return null;
    rows.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      if (a.pubtime && b.pubtime && a.pubtime !== b.pubtime) return a.pubtime - b.pubtime;
      if (a.pubtime && !b.pubtime) return -1;
      if (!a.pubtime && b.pubtime) return 1;
      return 0;
    });
    var best = rows[0];
    for (var i = 1; i < rows.length; i++) {
      if (rows[i].artist.toLowerCase() === best.artist.toLowerCase()) continue;
      if (best.score - rows[i].score < 2) return null;
      break;
    }
    if (best.score < 6) return null;
    return {
      originalArtist: best.artist,
      title: best.title,
      album: best.album,
      score: best.score,
      source: 'qq-search'
    };
  }
  function needsOriginalLookup(row) {
    if (!row) return false;
    var artist = String(row.artist || '').trim();
    var p = getArtistProfile(artist);
    return p.categoryKeys.length === 0 && !p.known && !String(row.originalArtist || row._originalArtist || '').trim();
  }

  window.MSClassifier = {
    classify: classify,
    cleanTitleForLookup: cleanTitleForLookup,
    pickOriginalArtist: pickOriginalArtist,
    needsOriginalLookup: needsOriginalLookup,
    isJapaneseArtist: isJapaneseArtist,
    isKoreanArtist: isKoreanArtist,
    getArtistProfile: getArtistProfile
  };
})();