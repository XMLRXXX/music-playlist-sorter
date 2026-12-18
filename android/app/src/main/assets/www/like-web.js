/* MusicSorter：在 music.163.com 官方网页环境内执行喜欢/取消喜欢，
 * 复用 WebView 的官方会话与同源请求，避免原生 HTTP 客户端触发「网络环境风险」。 */
(function () {
  var PRESET_KEY = '0CoJUm6Qyw8W8jud';
  var IV = '0102030405060708';
  var BASE62 = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
  var RSA_N_HEX = 'e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7';
  var enc = new TextEncoder();
  var LIMB_BITS = 24, LIMB_BASE = 16777216;
  function norm(a) { while (a.length > 1 && a[a.length - 1] === 0) a.pop(); return a; }
  function fromHex(hex) {
    var a = [0];
    for (var i = 0; i < hex.length; i++) {
      var v = parseInt(hex.charAt(i), 16);
      if (isNaN(v)) continue;
      var carry = v;
      for (var j = 0; j < a.length; j++) {
        var cur = a[j] * 16 + carry;
        a[j] = cur % LIMB_BASE;
        carry = Math.floor(cur / LIMB_BASE);
      }
      if (carry > 0) a.push(carry);
    }
    return norm(a);
  }
  function toHex(a) {
    if (a.length === 1 && a[0] === 0) return '0';
    var h = a[a.length - 1].toString(16);
    for (var i = a.length - 2; i >= 0; i--) {
      var part = a[i].toString(16);
      while (part.length < 6) part = '0' + part;
      h += part;
    }
    return h;
  }
  function mul(a, b) {
    var r = [];
    for (var z = 0; z < a.length + b.length; z++) r.push(0);
    for (var i = 0; i < a.length; i++) {
      var ai = a[i], carry = 0;
      for (var j = 0; j < b.length; j++) {
        var cur = r[i + j] + ai * b[j] + carry;
        r[i + j] = cur % LIMB_BASE;
        carry = Math.floor(cur / LIMB_BASE);
      }
      var k = i + b.length;
      while (carry > 0) {
        if (k >= r.length) r.push(0);
        var c2 = r[k] + carry;
        r[k] = c2 % LIMB_BASE;
        carry = Math.floor(c2 / LIMB_BASE);
        k++;
      }
    }
    return norm(r);
  }
  function cmp(a, b) {
    if (a.length !== b.length) return a.length > b.length ? 1 : -1;
    for (var i = a.length - 1; i >= 0; i--) {
      if (a[i] !== b[i]) return a[i] > b[i] ? 1 : -1;
    }
    return 0;
  }
  function sub(a, b) {
    var r = [], borrow = 0;
    for (var i = 0; i < a.length; i++) {
      var cur = a[i] - (b[i] || 0) - borrow;
      if (cur < 0) { cur += LIMB_BASE; borrow = 1; } else borrow = 0;
      r.push(cur);
    }
    return norm(r);
  }
  function bitLen(a) {
    var top = a[a.length - 1], bits = (a.length - 1) * LIMB_BITS;
    while (top > 0) { bits++; top = Math.floor(top / 2); }
    return bits;
  }
  function getBit(a, k) {
    var idx = Math.floor(k / LIMB_BITS), off = k % LIMB_BITS;
    if (idx >= a.length) return 0;
    return Math.floor(a[idx] / Math.pow(2, off)) % 2;
  }
  function dblAdd(a, bit) {
    var r = a.slice(), carry = bit;
    for (var i = 0; i < r.length; i++) {
      var cur = r[i] * 2 + carry;
      r[i] = cur % LIMB_BASE;
      carry = Math.floor(cur / LIMB_BASE);
    }
    if (carry > 0) r.push(carry);
    return r;
  }
  function mod(a, m) {
    var bits = bitLen(a), rem = [0];
    for (var k = bits - 1; k >= 0; k--) {
      rem = dblAdd(rem, getBit(a, k));
      if (cmp(rem, m) >= 0) rem = sub(rem, m);
    }
    return rem;
  }
  function modPow(base, exp, m) {
    var result = [1];
    base = mod(base, m);
    while (exp > 0) {
      if (exp % 2 === 1) result = mod(mul(result, base), m);
      exp = Math.floor(exp / 2);
      if (exp > 0) base = mod(mul(base, base), m);
    }
    return result;
  }
  var RSA_N_BIG = fromHex(RSA_N_HEX);
  function bigIntToHex(n) {
    var h = toHex(n);
    while (h.length < 256) h = '0' + h;
    return h;
  }
  function bufToB64(buf) {
    var bytes = new Uint8Array(buf), bin = '';
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }
  async function aesEnc(text, keyText, ivText) {
    var key = await crypto.subtle.importKey('raw', enc.encode(keyText), { name: 'AES-CBC' }, false, ['encrypt']);
    var out = await crypto.subtle.encrypt({ name: 'AES-CBC', iv: enc.encode(ivText) }, key, enc.encode(text));
    return bufToB64(out);
  }
  function csrfToken() {
    var m = (document.cookie || '').match(/(?:^|;\s*)__csrf=([^;]+)/);
    if (!m) return '';
    try { return decodeURIComponent(m[1]); } catch (e) { return m[1]; }
  }
  async function weapiFetch(api, data) {
    var payload = {};
    Object.keys(data).forEach(function (k) { payload[k] = data[k]; });
    payload.e_r = false;
    payload.csrf_token = csrfToken();
    var first = await aesEnc(JSON.stringify(payload), PRESET_KEY, IV);
    var secret = '';
    for (var i = 0; i < 16; i++) secret += BASE62.charAt(Math.floor(Math.random() * BASE62.length));
    var params = await aesEnc(first, secret, IV);
    var rev = secret.split('').reverse().join('');
    var bytes = enc.encode(rev);
    var hex = '';
    for (var j = 0; j < bytes.length; j++) {
      var hv = bytes[j].toString(16);
      hex += hv.length < 2 ? '0' + hv : hv;
    }
    var m = fromHex(hex);
    var encSecKey = bigIntToHex(modPow(m, 65537, RSA_N_BIG));
    var body = 'params=' + encodeURIComponent(params) + '&encSecKey=' + encodeURIComponent(encSecKey);
    var resp = await fetch('https://music.163.com/weapi/' + api.replace(/^\/api\//, ''), {
      method: 'POST', credentials: 'include', cache: 'no-store',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: body
    });
    var text = await resp.text();
    try { return JSON.parse(text); } catch (e) { return { code: resp.status, message: '网页接口返回异常：' + text.slice(0, 80) }; }
  }
  function looksRisk(code, msg) {
    return ['-460', '403', '405', '429'].indexOf(String(code)) >= 0 || /风险|频繁|稍后再试|拦截|异常|安全限制/.test(String(msg || ''));
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  window.__msLikeVer = 'web-like-3';
  window.msRunWeapiLikes = async function (job) {
    window.__msLikeCancel = false;
    var like = !!job.like;
    var songs = Array.isArray(job.songs) ? job.songs : [];
    var totalSubmitted = 0, totalOk = 0, cancelled = false, riskBlocked = false, riskError = '';
    var failed = [], doneIds = [];
    for (var i = 0; i < songs.length; i++) {
      if (window.__msLikeCancel) {
        cancelled = true;
        for (var k = i; k < songs.length; k++) failed.push({ songId: String(songs[k].songId || ''), title: songs[k].title || '', artist: songs[k].artist || '', reason: '已停止' });
        break;
      }
      if (i > 0) {
        for (var s = 0; s < 18; s++) {
          if (window.__msLikeCancel) break;
          await sleep(100);
        }
        if (window.__msLikeCancel) {
          cancelled = true;
          for (var k2 = i; k2 < songs.length; k2++) failed.push({ songId: String(songs[k2].songId || ''), title: songs[k2].title || '', artist: songs[k2].artist || '', reason: '已停止' });
          break;
        }
      }
      var song = songs[i];
      var sid = String(song.songId || '').replace(/\D/g, '');
      if (!sid) { failed.push({ songId: String(song.songId || ''), title: song.title || '', artist: song.artist || '', reason: '没有有效的网易云歌曲 ID' }); continue; }
      totalSubmitted++;
      if (window.MSLikeBridge && MSLikeBridge.progress) MSLikeBridge.progress((like ? '正在重新喜欢 ' : '正在取消喜欢 ') + (i + 1) + '/' + songs.length + ' 首');
      var ok = false, lastErr = '';
      try {
        var data = await weapiFetch('radio/like', { alg: 'itembased', trackId: sid, like: like, time: '3' });
        var code = Number(data && data.code ? data.code : 0);
        var msg = String((data && (data.message || data.msg || data.error)) || '');
        if (code === 200) ok = true;
        else if (looksRisk(code, msg)) {
          riskBlocked = true;
          riskError = '网易云风控拦截：' + (msg || ('code=' + code));
          failed.push({ songId: sid, title: song.title || '', artist: song.artist || '', reason: '接口返回失败：' + riskError });
          for (var r = i + 1; r < songs.length; r++) failed.push({ songId: String(songs[r].songId || ''), title: songs[r].title || '', artist: songs[r].artist || '', reason: '因触发风控未执行' });
          break;
        } else lastErr = msg || ('code=' + code);
      } catch (e) {
        lastErr = (e && e.message) ? e.message : '网络异常';
        if (e && e.stack) lastErr += ' [' + String(e.stack).replace(/\n/g, ' <- ').slice(0, 220) + ']';
      }
      if (ok) { totalOk++; doneIds.push(sid); }
      else failed.push({ songId: sid, title: song.title || '', artist: song.artist || '', reason: '接口返回失败：' + lastErr });
      if (window.MSLikeBridge && MSLikeBridge.progress) MSLikeBridge.progress((like ? '已重新喜欢 ' : '已取消喜欢 ') + totalOk + '/' + songs.length + ' 首');
    }
    var out = { ok: true, action: like ? 'like' : 'unlike', totalSubmitted: totalSubmitted, totalOk: totalOk, totalFailed: failed.length, failed: failed, doneIds: doneIds, cancelled: cancelled, riskBlocked: riskBlocked };
    if (riskBlocked) out.riskError = riskError;
    try { MSLikeBridge.done(JSON.stringify(out)); } catch (e) {}
    return out;
  };
})();