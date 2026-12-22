package com.xmlrxxx.musicsorter;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigInteger;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.UUID;

import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * 网易云音乐客户端：官方网页会话 + weapi 读取账号、喜欢歌曲与歌单，并追加写入已有歌单。
 * 与桌面端 src/music_sorter/providers/netease.py 保持相同的接口与风控口径。
 */
public class NeteaseClient {
    public static final String WEAPI_BASE = "https://music.163.com";
    private static final String UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36";
    private static final String IV = "0102030405060708";
    private static final String PRESET_KEY = "0CoJUm6Qyw8W8jud";
    private static final String BASE62 = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
    private static final BigInteger RSA_N = new BigInteger(
            "e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7", 16);
    private static final BigInteger RSA_E = new BigInteger("10001", 16);
    private static final String[] RISK_KEYWORDS = {"环境异常", "操作被拦截", "操作频繁", "请求过于频繁", "账号异常", "风险", "稍后再试", "拦截", "频繁", "异常环境", "安全限制"};
    private static final String[] RISK_CODES = {"-460", "403", "405", "429"};
    private static final String[] COOKIE_PRIORITY = {"MUSIC_U", "__csrf", "NMTID", "MUSIC_A", "__remember_me", "_ntes_nuid", "_ntes_nnid", "WEVNSM", "WNMCID", "JSESSIONID-WYYY"};

    public interface Progress {
        void onProgress(String message);
    }

    public interface CancelCheck {
        boolean isCancelled();
    }

    public static class NeteaseException extends Exception {
        public final boolean risk;
        public NeteaseException(String message) { this(message, false); }
        public NeteaseException(String message, boolean risk) { super(message); this.risk = risk; }
    }

    public static class CancelledException extends NeteaseException {
        public CancelledException() { super("已停止读取"); }
    }

    private final SharedPreferences prefs;
    private final LinkedHashMap<String, String> cookies = new LinkedHashMap<>();

    public NeteaseClient(Context context) {
        this.prefs = context.getApplicationContext().getSharedPreferences("musicsorter_netease", Context.MODE_PRIVATE);
        // 清理旧版（<=0.5.24）留下的 24 小时本地风控锁：旧逻辑会把一次普通风控提示写成整天不可用，
        // 导致同步/去核对在本地就被拦截，实际连一个网络请求都没发。
        try {
            if (prefs.contains("risk_until") || prefs.contains("risk_reason")) {
                prefs.edit().remove("risk_until").remove("risk_reason").apply();
            }
        } catch (Exception ignored) {}
        loadCookies();
    }

    // ---------------- Cookie ----------------
    private void loadCookies() {
        cookies.clear();
        String raw = prefs.getString("cookie", "");
        if (raw != null && !raw.isEmpty()) cookies.putAll(parseCookiePairs(raw));
    }

    private static LinkedHashMap<String, String> parseCookiePairs(String raw) {
        LinkedHashMap<String, String> out = new LinkedHashMap<>();
        if (raw == null) return out;
        String text = raw.trim();
        if (text.isEmpty()) return out;
        text = text.replaceAll("(?im)^\\s*cookie\\s*:\\s*", "");
        for (String part : text.split("[;\\r\\n]+")) {
            part = part.trim();
            int eq = part.indexOf('=');
            if (eq <= 0) continue;
            String k = part.substring(0, eq).trim();
            String v = part.substring(eq + 1).trim();
            if (k.length() >= 2 && k.startsWith("\"") && k.endsWith("\"")) k = k.substring(1, k.length() - 1);
            if (v.length() >= 2 && v.startsWith("\"") && v.endsWith("\"")) v = v.substring(1, v.length() - 1);
            if (k.equals("os") && v.equals("pc")) continue; // 旧版持久化写入的合成标识，不再当作真实 Cookie
            if (!k.isEmpty() && !v.isEmpty()) out.put(k, v);
        }
        return out;
    }

    private String normalizeCookies() {
        if (cookies.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        for (String key : COOKIE_PRIORITY) {
            String v = cookies.get(key);
            if (v != null && !v.isEmpty()) {
                if (sb.length() > 0) sb.append("; ");
                sb.append(key).append('=').append(v);
            }
        }
        for (Map.Entry<String, String> e : cookies.entrySet()) {
            if (isPriority(e.getKey())) continue;
            if (sb.length() > 0) sb.append("; ");
            sb.append(e.getKey()).append('=').append(e.getValue());
        }
        // 写给 weapi 的客户端标识：与网页/桌面端一致声明 pc 端，降低部分写接口的环境风控误判。
        if (!cookies.containsKey("os")) {
            if (sb.length() > 0) sb.append("; ");
            sb.append("os=pc");
        }
        return sb.toString();
    }

    // 明文 /api 登录接口（如扫码 unikey）不追加 os=pc：实测携带 os=pc 会被判定“网络环境存在风险”(-462)，
    // 不带该标识（或 os=android）则正常返回 unikey。同时过滤旧版已持久化的 os=pc。
    private String normalizeCookiesPlain() {
        if (cookies.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        for (String key : COOKIE_PRIORITY) {
            if (key.equals("os")) continue;
            String v = cookies.get(key);
            if (v != null && !v.isEmpty()) {
                if (sb.length() > 0) sb.append("; ");
                sb.append(key).append('=').append(v);
            }
        }
        for (Map.Entry<String, String> e : cookies.entrySet()) {
            if (isPriority(e.getKey()) || e.getKey().equals("os")) continue;
            if (sb.length() > 0) sb.append("; ");
            sb.append(e.getKey()).append('=').append(e.getValue());
        }
        return sb.toString();
    }

    private static boolean isPriority(String key) {
        for (String p : COOKIE_PRIORITY) if (p.equals(key)) return true;
        return false;
    }


    private void saveCookies() {
        prefs.edit().putString("cookie", normalizeCookies()).apply();
    }

    public void setCookieHeader(String raw) {
        LinkedHashMap<String, String> parsed = parseCookiePairs(raw);
        if (!parsed.isEmpty()) {
            cookies.clear();
            cookies.putAll(parsed);
            saveCookies();
        }
    }

    public boolean hasSession() {
        String v = cookies.get("MUSIC_U");
        return v != null && !v.trim().isEmpty();
    }

    /** 导出当前官方会话 Cookie，供隐藏 WebView 同源读取歌单时复用。 */
    public String exportCookieHeader() {
        return normalizeCookies();
    }

    public void logout() {
        cookies.clear();
        prefs.edit().remove("cookie").remove("nickname").remove("userId").remove("vip").apply();
    }

    public String getAccountJson() {
        JSONObject out = new JSONObject();
        try {
            boolean logged = hasSession();
            out.put("loggedIn", logged);
            out.put("nickname", logged ? prefs.getString("nickname", "网易云用户") : "");
            out.put("userId", logged ? prefs.getString("userId", "") : "");
            out.put("vip", isVip());
        } catch (Exception ignored) {}
        return out.toString();
    }

    public void saveAccount(String nickname, String userId) {
        saveAccount(nickname, userId, isVip());
    }

    public void saveAccount(String nickname, String userId, boolean vip) {
        prefs.edit().putString("nickname", nickname == null ? "" : nickname)
                .putString("userId", userId == null ? "" : userId)
                .putBoolean("vip", vip).apply();
    }

    public boolean isVip() {
        return hasSession() && prefs.getBoolean("vip", false);
    }

    /** 资料兜底判断：只看明确的会员标志，不用 redVipLevel / vipLevel 这类成长等级。 */
    private static boolean isVipObject(JSONObject o) {
        if (o == null) return false;
        try {
            if (o.optInt("vipType", 0) > 0 || o.optInt("vip_type", 0) > 0) return true;
            String[] keys = {"vip", "isVip", "is_vip", "isVIP"};
            for (String k : keys) {
                Object v = o.opt(k);
                if (v instanceof Boolean && ((Boolean) v).booleanValue()) return true;
                if (v instanceof Number && ((Number) v).doubleValue() > 0d) return true;
                if (v instanceof String) {
                    String sv = ((String) v).trim().toLowerCase(Locale.US);
                    if ("true".equals(sv) || "1".equals(sv)) return true;
                }
            }
        } catch (Exception ignored) {}
        return false;
    }

    /**
     * 专用会员接口：/weapi/music-vip-membership/client/vip/info（传入 userId）。
     * 返回 true/false 为已知状态，null 表示网络错误/风控/响应缺字段（保留上次状态）。
     */
    private Boolean fetchVipStatus(String uid, boolean loginPhase) {
        if (uid == null || uid.trim().isEmpty()) return null;
        try {
            JSONObject payload = new JSONObject();
            payload.put("userId", uid.trim());
            JSONObject root = loginPhase
                    ? loginPost("/api/music-vip-membership/client/vip/info", payload)
                    : post("/api/music-vip-membership/client/vip/info", payload);
            return VipStatusParser.parseNeteaseVip(root, System.currentTimeMillis());
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * 账号资料已经拿到后决定会员状态：
     * 1) 专用 VIP 接口给出明确结果 → 采用；
     * 2) 专用接口暂时失败且仍是同一账号 → 保留本地上次状态；
     * 3) 新账号且专用接口失败 → 才用资料里的明确会员标志兜底。
     */
    private boolean resolveVipAfterAccount(String uid, JSONObject prof, JSONObject acc, boolean loginPhase) {
        Boolean fromInfo = fetchVipStatus(uid, loginPhase);
        if (fromInfo != null) return fromInfo.booleanValue();
        String savedUid = prefs.getString("userId", "");
        if (uid != null && !uid.isEmpty() && uid.equals(savedUid)) {
            return prefs.getBoolean("vip", false);
        }
        return isVipObject(prof) || isVipObject(acc);
    }

    /** 后台刷新账号会员状态：返回 true/false 为已知状态，null 表示本次未拿到。 */
    public Boolean refreshVip() {
        if (!hasSession()) return Boolean.FALSE;
        try {
            JSONObject data = post("/api/nuser/account/get", new JSONObject());
            JSONObject acc = data.optJSONObject("account");
            JSONObject prof = data.optJSONObject("profile");
            String uid = str(acc, "id");
            if (uid.isEmpty()) uid = str(prof, "userId");
            if (uid.isEmpty()) return null;
            Boolean vip = fetchVipStatus(uid, false);
            if (vip != null) prefs.edit().putBoolean("vip", vip.booleanValue()).apply();
            return vip;
        } catch (Exception e) {
            return null;
        }
    }

    // ---------------- weapi 加密 ----------------
    private static String aesCbcBase64(byte[] text, String key) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/CBC/PKCS5Padding");
        SecretKeySpec keySpec = new SecretKeySpec(key.getBytes(StandardCharsets.UTF_8), "AES");
        IvParameterSpec ivSpec = new IvParameterSpec(IV.getBytes(StandardCharsets.UTF_8));
        cipher.init(Cipher.ENCRYPT_MODE, keySpec, ivSpec);
        return Base64.encodeToString(cipher.doFinal(text), Base64.NO_WRAP);
    }

    private static String[] weapiEncrypt(JSONObject payload) throws Exception {
        byte[] text = payload.toString().getBytes(StandardCharsets.UTF_8);
        StringBuilder secret = new StringBuilder();
        for (int i = 0; i < 16; i++) {
            int idx = (int) (Math.random() * BASE62.length());
            if (idx >= BASE62.length()) idx = BASE62.length() - 1;
            secret.append(BASE62.charAt(idx));
        }
        String first = aesCbcBase64(text, PRESET_KEY);
        String params = aesCbcBase64(first.getBytes(StandardCharsets.UTF_8), secret.toString());
        String rev = secret.reverse().toString();
        BigInteger m = new BigInteger(1, rev.getBytes(StandardCharsets.US_ASCII));
        String hex = m.modPow(RSA_E, RSA_N).toString(16);
        StringBuilder enc = new StringBuilder(hex);
        while (enc.length() < 256) enc.insert(0, '0');
        return new String[]{params, enc.toString()};
    }

    // ---------------- HTTP / 风控 ----------------
    private static String str(JSONObject obj, String key) {
        if (obj == null) return "";
        Object v = obj.opt(key);
        if (v == null || v == JSONObject.NULL) return "";
        String s = String.valueOf(v);
        return "null".equals(s) ? "" : s;
    }

    private static boolean looksRisk(String text) {
        if (text == null) return false;
        for (String k : RISK_KEYWORDS) if (text.contains(k)) return true;
        return false;
    }

    private static boolean looksRiskCode(String code) {
        for (String c : RISK_CODES) if (c.equals(code)) return true;
        return false;
    }

    private NeteaseException riskError(String message) {
        String text = message == null ? "网易云风控拦截" : message;
        if (!text.startsWith("网易云风控拦截")) text = "网易云风控拦截：" + text;
        // 只中止当前这一批操作并返回提示，不再写入 24 小时本地冷却锁；
        // 是否再次请求由用户下一次主动点击决定，避免服务端已解除而本地仍被锁整天。
        try {
            if (prefs.contains("risk_until") || prefs.contains("risk_reason")) {
                prefs.edit().remove("risk_until").remove("risk_reason").apply();
            }
        } catch (Exception ignored) {}
        return new NeteaseException(text + "（本次操作已中止，稍后可直接重试）", true);
    }

    private static boolean isDigits(String s) {
        if (s == null || s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private void captureSetCookies(HttpURLConnection conn) {
        boolean changed = false;
        try {
            Map<String, List<String>> headers = conn.getHeaderFields();
            for (Map.Entry<String, List<String>> e : headers.entrySet()) {
                if (e.getKey() == null || !"Set-Cookie".equalsIgnoreCase(e.getKey())) continue;
                if (e.getValue() == null) continue;
                for (String line : e.getValue()) {
                    if (line == null) continue;
                    String first = line.split(";", 2)[0].trim();
                    int eq = first.indexOf('=');
                    if (eq <= 0) continue;
                    String name = first.substring(0, eq).trim();
                    String value = first.substring(eq + 1).trim();
                    if (name.isEmpty()) continue;
                    if (value.isEmpty()) cookies.remove(name);
                    else cookies.put(name, value);
                    changed = true;
                }
            }
        } catch (Exception ignored) {}
        if (changed) saveCookies();
    }

    private JSONObject post(String apiPath, JSONObject data) throws NeteaseException {
        try {
            JSONObject payload = new JSONObject();
            // Copy input fields without mutating caller's object.
            java.util.Iterator<String> it = data.keys();
            while (it.hasNext()) {
                String k = it.next();
                payload.put(k, data.opt(k));
            }
            payload.put("e_r", false);
            payload.put("csrf_token", cookies.containsKey("__csrf") ? cookies.get("__csrf") : "");

            String[] encrypted = weapiEncrypt(payload);
            String body = "params=" + URLEncoder.encode(encrypted[0], "UTF-8") + "&encSecKey=" + URLEncoder.encode(encrypted[1], "UTF-8");
            String endpoint = WEAPI_BASE + "/weapi/" + apiPath.substring(apiPath.startsWith("/api/") ? 5 : Math.min(apiPath.length(), 1));

            IOException lastNet = null;
            for (int attempt = 0; attempt < 3; attempt++) {
                HttpURLConnection conn = null;
                try {
                    URL url = new URL(endpoint);
                    conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setConnectTimeout(15000);
                    conn.setReadTimeout(25000);
                    conn.setDoOutput(true);
                    conn.setInstanceFollowRedirects(false);
                    conn.setRequestProperty("User-Agent", UA_WEB);
                    conn.setRequestProperty("Referer", "https://music.163.com/");
                    conn.setRequestProperty("Origin", "https://music.163.com");
                    conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
                    conn.setRequestProperty("Accept", "*/*");
                    conn.setRequestProperty("Accept-Language", "zh-CN,zh;q=0.9");
                    String cookieHeader = normalizeCookies();
                    if (!cookieHeader.isEmpty()) conn.setRequestProperty("Cookie", cookieHeader);
                    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                    conn.setFixedLengthStreamingMode(bytes.length);
                    OutputStream os = conn.getOutputStream();
                    os.write(bytes);
                    os.flush();
                    os.close();

                    int status = conn.getResponseCode();
                    captureSetCookies(conn);
                    InputStream in = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
                    String text = readStream(in);
                    if (status == 403 || status == 429) {
                        throw riskError("HTTP " + status);
                    }
                    if (status >= 400) {
                        if (looksRisk(text)) throw riskError(clip(text));
                        throw new NeteaseException("网易云接口 HTTP " + status);
                    }
                    JSONObject obj;
                    try {
                        obj = new JSONObject(text);
                    } catch (Exception e) {
                        if (looksRisk(text)) throw riskError(clip(text));
                        throw new NeteaseException("网易云接口返回不是 JSON");
                    }
                    String code = str(obj, "code");
                    if (looksRiskCode(code)) throw riskError(clip(obj.optString("message", code)));
                    String msg = (str(obj, "message") + " " + str(obj, "msg") + " " + str(obj, "error")).trim();
                    if (looksRisk(msg)) throw riskError(clip(msg));
                    return obj;
                } catch (NeteaseException e) {
                    throw e;
                } catch (IOException e) {
                    lastNet = e;
                    if (attempt < 2) {
                        try { Thread.sleep(attempt == 0 ? 2000L : 5000L); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); throw new NeteaseException("已停止读取"); }
                    }
                } finally {
                    if (conn != null) conn.disconnect();
                }
            }
            throw new NeteaseException("网易云网络请求失败：" + (lastNet == null ? "网络错误" : lastNet.getMessage()));
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("网易云请求出错：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    private static String clip(String s) {
        if (s == null) return "";
        s = s.replaceAll("\\s+", " ").trim();
        return s.length() > 120 ? s.substring(0, 120) : s;
    }

    private static String readStream(InputStream in) throws IOException {
        if (in == null) return "";
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toString("UTF-8");
        } finally {
            try { in.close(); } catch (Exception ignored) {}
        }
    }

    private JSONObject checkCode(JSONObject data, String defaultMsg) throws NeteaseException {
        int code = data.optInt("code", 0);
        if (code != 200 && code != 0) {
            String msg = str(data, "message");
            if (msg.isEmpty()) msg = str(data, "msg");
            if (msg.isEmpty()) msg = defaultMsg;
            if (looksRiskCode(String.valueOf(code)) || looksRisk(msg)) throw riskError(clip(msg));
            throw new NeteaseException(msg + "（code=" + code + "）");
        }
        return data;
    }

    // ---------------- 账号与数据读取 ----------------
    public JSONObject account() throws NeteaseException {
        JSONObject out = new JSONObject();
        try {
            JSONObject data = post("/api/nuser/account/get", new JSONObject());
            int code = data.optInt("code", 0);
            JSONObject acc = data.optJSONObject("account");
            JSONObject prof = data.optJSONObject("profile");
            String uid = str(acc, "id");
            if (uid.isEmpty()) uid = str(prof, "userId");
            if (code == 200 && !uid.isEmpty()) {
                String nick = str(prof, "nickname");
                if (nick.isEmpty()) nick = str(acc, "userName");
                if (nick.isEmpty()) nick = "网易云用户";
                boolean vip = resolveVipAfterAccount(uid, prof, acc, false);
                saveAccount(nick, uid, vip);
                out.put("loggedIn", true);
                out.put("userId", uid);
                out.put("nickname", nick);
                out.put("vip", vip);
            } else {
                out.put("loggedIn", false);
                out.put("userId", "");
                out.put("nickname", "");
                out.put("vip", false);
            }
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("读取网易云账号失败：" + e.getMessage());
        }
        return out;
    }

    // ---------------- v0.5.2：App 内登录（扫码 / 手机号验证码） ----------------
    // 登录阶段专用请求（weapi 正式登录链路）：Cookie 不追加 os=pc（携带会被判 -462 风险），不触发风控中止，也不因接口提示“风险/验证”而中断，
    // 统一把网易云返回的 code / message 交给上层决定提示或引导到网页兜底。
    private JSONObject loginPost(String apiPath, JSONObject data) throws NeteaseException {
        try {
            JSONObject payload = new JSONObject();
            java.util.Iterator<String> it = data.keys();
            while (it.hasNext()) {
                String k = it.next();
                payload.put(k, data.opt(k));
            }
            payload.put("e_r", false);
            payload.put("csrf_token", cookies.containsKey("__csrf") ? cookies.get("__csrf") : "");

            String[] encrypted = weapiEncrypt(payload);
            String body = "params=" + URLEncoder.encode(encrypted[0], "UTF-8") + "&encSecKey=" + URLEncoder.encode(encrypted[1], "UTF-8");
            String endpoint = WEAPI_BASE + "/weapi/" + apiPath.substring(apiPath.startsWith("/api/") ? 5 : Math.min(apiPath.length(), 1));

            IOException lastNet = null;
            for (int attempt = 0; attempt < 2; attempt++) {
                HttpURLConnection conn = null;
                try {
                    URL url = new URL(endpoint);
                    conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setConnectTimeout(15000);
                    conn.setReadTimeout(25000);
                    conn.setDoOutput(true);
                    conn.setInstanceFollowRedirects(false);
                    conn.setRequestProperty("User-Agent", UA_WEB);
                    conn.setRequestProperty("Referer", "https://music.163.com/");
                    conn.setRequestProperty("Origin", "https://music.163.com");
                    conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
                    conn.setRequestProperty("Accept", "*/*");
                    conn.setRequestProperty("Accept-Language", "zh-CN,zh;q=0.9");
                    String cookieHeader = normalizeCookiesPlain();
                    if (!cookieHeader.isEmpty()) conn.setRequestProperty("Cookie", cookieHeader);
                    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                    conn.setFixedLengthStreamingMode(bytes.length);
                    OutputStream os = conn.getOutputStream();
                    os.write(bytes);
                    os.flush();
                    os.close();

                    int status = conn.getResponseCode();
                    captureSetCookies(conn);
                    InputStream in = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
                    String text = readStream(in);
                    JSONObject obj = null;
                    try { obj = new JSONObject(text); } catch (Exception ignored) {}
                    if (obj != null) return obj;
                    if (status >= 400) throw new NeteaseException("网易云接口 HTTP " + status);
                    throw new NeteaseException("网易云接口返回不是 JSON");
                } catch (NeteaseException e) {
                    throw e;
                } catch (IOException e) {
                    lastNet = e;
                    if (attempt == 0) {
                        try { Thread.sleep(1200L); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); throw new NeteaseException("已停止登录"); }
                    }
                } finally {
                    if (conn != null) conn.disconnect();
                }
            }
            throw new NeteaseException("网易云网络请求失败：" + (lastNet == null ? "网络错误" : lastNet.getMessage()));
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("网易云请求出错：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    // 明文 /api 表单请求：部分登录接口（如二维码 unikey）走 /api 不经过 weapi 风控网关；
    // 同样不触发风控中止。
    private JSONObject loginPostPlain(String apiPath, JSONObject data) throws NeteaseException {
        try {
            StringBuilder form = new StringBuilder();
            java.util.Iterator<String> it = data.keys();
            while (it.hasNext()) {
                String k = it.next();
                String v = str(data, k);
                if (form.length() > 0) form.append('&');
                form.append(URLEncoder.encode(k, "UTF-8")).append('=').append(URLEncoder.encode(v, "UTF-8"));
            }
            String body = form.toString();
            String endpoint = WEAPI_BASE + "/api/" + apiPath.substring(apiPath.startsWith("/api/") ? 5 : Math.min(apiPath.length(), 1));

            IOException lastNet = null;
            for (int attempt = 0; attempt < 2; attempt++) {
                HttpURLConnection conn = null;
                try {
                    URL url = new URL(endpoint);
                    conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setConnectTimeout(15000);
                    conn.setReadTimeout(25000);
                    conn.setDoOutput(true);
                    conn.setInstanceFollowRedirects(false);
                    conn.setRequestProperty("User-Agent", UA_WEB);
                    conn.setRequestProperty("Referer", "https://music.163.com/");
                    conn.setRequestProperty("Origin", "https://music.163.com");
                    conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
                    conn.setRequestProperty("Accept", "*/*");
                    conn.setRequestProperty("Accept-Language", "zh-CN,zh;q=0.9");
                    String cookieHeader = normalizeCookiesPlain();
                    if (!cookieHeader.isEmpty()) conn.setRequestProperty("Cookie", cookieHeader);
                    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                    conn.setFixedLengthStreamingMode(bytes.length);
                    OutputStream os = conn.getOutputStream();
                    os.write(bytes);
                    os.flush();
                    os.close();

                    int status = conn.getResponseCode();
                    captureSetCookies(conn);
                    InputStream in = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
                    String text = readStream(in);
                    JSONObject obj = null;
                    try { obj = new JSONObject(text); } catch (Exception ignored) {}
                    if (obj != null) return obj;
                    if (status >= 400) throw new NeteaseException("网易云接口 HTTP " + status);
                    throw new NeteaseException("网易云接口返回不是 JSON");
                } catch (NeteaseException e) {
                    throw e;
                } catch (IOException e) {
                    lastNet = e;
                    if (attempt == 0) {
                        try { Thread.sleep(1200L); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); throw new NeteaseException("已停止登录"); }
                    }
                } finally {
                    if (conn != null) conn.disconnect();
                }
            }
            throw new NeteaseException("网易云网络请求失败：" + (lastNet == null ? "网络错误" : lastNet.getMessage()));
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("网易云请求出错：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    private static boolean isVerifyResponse(JSONObject obj) {
        if (obj == null) return false;
        int code = obj.optInt("code", 0);
        if (code == -462) return true;
        JSONObject data = obj.optJSONObject("data");
        if (data != null && data.optInt("verifyType", 0) > 0) return true;
        String msg = str(obj, "message") + " " + str(obj, "msg");
        return msg.contains("风险") || msg.contains("安全验证") || msg.contains("环境异常") || msg.contains("行为验证");
    }

    private static String loginMessage(JSONObject data, String fallback) {
        String msg = str(data, "message");
        if (msg.isEmpty()) msg = str(data, "msg");
        if (msg.isEmpty()) msg = fallback;
        return clip(msg);
    }

    /** 请求扫码登录 unikey；返回 {ok, unikey} 或 {ok:false, code, needVerify, message} */
    public JSONObject loginQrKey() {
        JSONObject out = new JSONObject();
        try {
            JSONObject data = loginPost("/api/login/qrcode/unikey", new JSONObject().put("type", 1));
            int code = data.optInt("code", 0);
            String unikey = str(data, "unikey");
            boolean verify = isVerifyResponse(data);
            if (code == 200 && !unikey.isEmpty()) {
                out.put("ok", true);
                out.put("unikey", unikey);
            } else {
                out.put("ok", false);
                out.put("code", code);
                out.put("needVerify", verify);
                out.put("message", verify ? "网易云要求安全验证，当前网络暂时无法获取二维码" : loginMessage(data, "获取登录二维码失败"));
            }
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("code", 0);
                out.put("needVerify", false);
                out.put("message", e.getMessage() == null ? "获取登录二维码失败" : e.getMessage());
            } catch (Exception ignored) {}
        }
        return out;
    }

    /** 轮询扫码状态；status: waiting(801) / scanned(802) / confirmed(803) / expired(800) / error */
    public JSONObject loginQrCheck(String key) {
        JSONObject out = new JSONObject();
        try {
            JSONObject params = new JSONObject();
            params.put("key", key == null ? "" : key);
            params.put("type", 1);
            JSONObject data = loginPost("/api/login/qrcode/client/login", params);
            int code = data.optInt("code", 0);
            String status;
            String message;
            if (code == 803) {
                status = hasSession() ? "confirmed" : "error";
                message = hasSession() ? "登录成功" : "已确认登录但未获取到会话，请改用网页登录";
            } else if (code == 802) {
                status = "scanned";
                message = "已扫码，请在网易云音乐 App 上点「确认登录」";
            } else if (code == 801) {
                status = "waiting";
                message = "等待扫码";
            } else if (code == 800) {
                status = "expired";
                message = "二维码已过期";
            } else if (code == 8821) {
                status = "blocked";
                message = "网易云已限制第三方扫码登录，请使用官方登录页扫码";
            } else {
                boolean verify = isVerifyResponse(data);
                status = "error";
                message = verify ? "网易云要求安全验证，请改用网页登录" : loginMessage(data, "二维码状态查询失败");
            }
            out.put("status", status);
            out.put("code", code);
            out.put("message", message);
            out.put("needVerify", isVerifyResponse(data));
            String nick = str(data, "nickname");
            if (nick.isEmpty() && data.optJSONObject("data") != null) nick = str(data.optJSONObject("data"), "nickname");
            if (!nick.isEmpty()) out.put("nickname", nick);
        } catch (Exception e) {
            try {
                out.put("status", "error");
                out.put("code", 0);
                out.put("needVerify", false);
                out.put("message", e.getMessage() == null ? "二维码状态查询失败" : e.getMessage());
            } catch (Exception ignored) {}
        }
        return out;
    }

    /** 发送手机验证码；返回 {ok, message, code, needVerify} */
    public JSONObject loginSmsSend(String phone, String ctcode) {
        JSONObject out = new JSONObject();
        try {
            JSONObject params = new JSONObject();
            params.put("cellphone", phone == null ? "" : phone.trim());
            params.put("ctcode", (ctcode == null || ctcode.isEmpty()) ? "86" : ctcode.trim());
            JSONObject data = loginPost("/api/sms/captcha/sent", params);
            int code = data.optInt("code", 0);
            boolean verify = isVerifyResponse(data);
            if (code == 200) {
                out.put("ok", true);
                out.put("code", 200);
                out.put("message", "验证码已发送");
            } else {
                out.put("ok", false);
                out.put("code", code);
                out.put("needVerify", verify);
                out.put("message", verify ? "网易云要求安全验证，当前网络暂时无法发送短信验证码" : loginMessage(data, "发送验证码失败"));
            }
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("code", 0);
                out.put("needVerify", false);
                out.put("message", e.getMessage() == null ? "发送验证码失败" : e.getMessage());
            } catch (Exception ignored) {}
        }
        return out;
    }

    /** 手机号 + 验证码登录；成功时会通过 Set-Cookie 收下 MUSIC_U 会话 */
    public JSONObject loginSmsLogin(String phone, String captcha, String ctcode) {
        JSONObject out = new JSONObject();
        try {
            JSONObject params = new JSONObject();
            params.put("phone", phone == null ? "" : phone.trim());
            params.put("countrycode", (ctcode == null || ctcode.isEmpty()) ? "86" : ctcode.trim());
            params.put("captcha", captcha == null ? "" : captcha.trim());
            params.put("rememberLogin", true);
            JSONObject data = loginPost("/api/login/cellphone", params);
            int code = data.optInt("code", 0);
            boolean verify = isVerifyResponse(data);
            if (code == 200 && hasSession()) {
                out.put("ok", true);
                out.put("code", 200);
                out.put("message", "登录成功");
            } else if (code == 200) {
                out.put("ok", false);
                out.put("code", 200);
                out.put("message", "登录成功但未拿到会话，请改用扫码或网页登录");
            } else {
                out.put("ok", false);
                out.put("code", code);
                out.put("needVerify", verify);
                out.put("message", verify ? "网易云要求安全验证，当前网络暂时无法用短信登录" : loginMessage(data, "手机号登录失败"));
            }
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("code", 0);
                out.put("needVerify", false);
                out.put("message", e.getMessage() == null ? "手机号登录失败" : e.getMessage());
            } catch (Exception ignored) {}
        }
        return out;
    }

    /** 登录成功后读取账号资料（不触发风控中止；拿不到资料时按已登录兜底） */
    public JSONObject accountAfterLogin() {
        JSONObject out = new JSONObject();
        try {
            JSONObject data = loginPost("/api/nuser/account/get", new JSONObject());
            int code = data.optInt("code", 0);
            JSONObject acc = data.optJSONObject("account");
            JSONObject prof = data.optJSONObject("profile");
            String uid = str(acc, "id");
            if (uid.isEmpty()) uid = str(prof, "userId");
            if (code == 200 && !uid.isEmpty()) {
                String nick = str(prof, "nickname");
                if (nick.isEmpty()) nick = str(acc, "userName");
                if (nick.isEmpty()) nick = "网易云用户";
                boolean vip = resolveVipAfterAccount(uid, prof, acc, true);
                saveAccount(nick, uid, vip);
                out.put("loggedIn", true);
                out.put("userId", uid);
                out.put("nickname", nick);
                out.put("vip", vip);
            } else {
                out.put("loggedIn", hasSession());
                out.put("userId", "");
                out.put("nickname", hasSession() ? "网易云用户" : "");
                out.put("vip", isVip());
            }
        } catch (Exception e) {
            try {
                out.put("loggedIn", hasSession());
                out.put("userId", "");
                out.put("nickname", hasSession() ? "网易云用户" : "");
                out.put("vip", isVip());
            } catch (Exception ignored) {}
        }
        return out;
    }

    private JSONObject playlistDetail(String playlistId) throws NeteaseException {
        try {
            JSONObject params = new JSONObject();
            params.put("id", playlistId);
            params.put("n", 100000);
            params.put("s", 8);
            JSONObject data = checkCode(post("/api/v6/playlist/detail", params), "读取网易云歌单详情失败");
            JSONObject pl = data.optJSONObject("playlist");
            if (pl == null) throw new NeteaseException("读取网易云歌单详情失败：返回为空");
            return pl;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("读取网易云歌单详情失败：" + e.getMessage());
        }
    }

    private static List<String> trackIdsOf(JSONObject playlist) {
        List<String> out = new ArrayList<>();
        JSONArray ids = playlist.optJSONArray("trackIds");
        if (ids != null) {
            for (int i = 0; i < ids.length(); i++) {
                Object item = ids.opt(i);
                String id = "";
                if (item instanceof JSONObject) id = str((JSONObject) item, "id");
                else if (item != null && item != JSONObject.NULL) id = String.valueOf(item);
                if (!id.isEmpty()) out.add(id);
            }
        }
        if (out.isEmpty()) {
            JSONArray tracks = playlist.optJSONArray("tracks");
            if (tracks != null) {
                for (int i = 0; i < tracks.length(); i++) {
                    JSONObject t = tracks.optJSONObject(i);
                    String id = str(t, "id");
                    if (!id.isEmpty()) out.add(id);
                }
            }
        }
        return out;
    }

    private static void putPlaylistTrackIds(JSONObject pl, List<String> ids) throws JSONException {
        JSONArray arr = new JSONArray();
        for (String id : ids) arr.put(id);
        pl.put("trackIds", arr);
    }

    private static JSONObject songRow(JSONObject s) throws JSONException {
        JSONObject row = new JSONObject();
        String id = str(s, "id");
        row.put("songId", id);
        row.put("title", str(s, "name"));
        JSONArray artists = s.optJSONArray("ar");
        if (artists == null) artists = s.optJSONArray("artists");
        List<String> names = new ArrayList<>();
        if (artists != null) {
            for (int i = 0; i < artists.length(); i++) {
                JSONObject a = artists.optJSONObject(i);
                String n = str(a, "name");
                if (!n.isEmpty()) names.add(n);
            }
        }
        StringBuilder artist = new StringBuilder();
        for (int i = 0; i < names.size(); i++) {
            if (i > 0) artist.append(" / ");
            artist.append(names.get(i));
        }
        row.put("artist", artist.length() == 0 ? "未知歌手" : artist.toString());
        JSONObject album = s.optJSONObject("al");
        if (album == null) album = s.optJSONObject("album");
        row.put("album", str(album, "name"));
        long publish = s.optLong("publishTime", 0L);
        if (publish <= 0 && album != null) publish = album.optLong("publishTime", 0L);
        String year = "";
        if (publish > 0) {
            try {
                SimpleDateFormat fmt = new SimpleDateFormat("yyyy", Locale.US);
                fmt.setTimeZone(TimeZone.getTimeZone("UTC"));
                year = fmt.format(new Date(publish));
            } catch (Exception ignored) {}
        }
        row.put("year", year);
        JSONObject al2 = album;
        if (al2 != null) row.put("albumId", str(al2, "id"));
        int fee = toIntSafe(s.opt("fee"), 0);
        row.put("vip", fee == 1 || fee == 4);
        return row;
    }

    private static int toIntSafe(Object v, int def) {
        if (v == null || v == JSONObject.NULL) return def;
        if (v instanceof Number) return ((Number) v).intValue();
        try { return Integer.parseInt(String.valueOf(v).trim()); } catch (Exception e) { return def; }
    }

    private static String yearOfMs(long ms) {
        if (ms <= 0) return "";
        try {
            SimpleDateFormat fmt = new SimpleDateFormat("yyyy", Locale.US);
            fmt.setTimeZone(TimeZone.getTimeZone("UTC"));
            return fmt.format(new Date(ms));
        } catch (Exception e) { return ""; }
    }

    private static JSONArray chunkIds(List<String> ids) throws JSONException {
        JSONArray arr = new JSONArray();
        for (String id : ids) {
            JSONObject o = new JSONObject();
            try { o.put("id", Long.parseLong(id)); } catch (Exception e) { o.put("id", id); }
            arr.put(o);
        }
        return arr;
    }

    public JSONObject fetchLibrary(Progress progress, CancelCheck cancel) throws NeteaseException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        if (progress != null) progress.onProgress("正在验证网易云账号…");
        JSONObject acct = account();
        if (!acct.optBoolean("loggedIn", false)) {
            throw new NeteaseException("网易云登录会话已失效，请重新登录");
        }
        final String uid = acct.optString("userId", "");
        final String nickname = acct.optString("nickname", "网易云用户");
        try {
            // 1) 歌单列表
            if (progress != null) progress.onProgress("正在读取歌单列表…");
            List<JSONObject> metas = new ArrayList<>();
            Map<String, Boolean> seen = new HashMap<>();
            int offset = 0;
            int limit = 200;
            for (int page = 0; page < 60; page++) {
                if (cancel != null && cancel.isCancelled()) throw new CancelledException();
                JSONObject params = new JSONObject();
                params.put("uid", uid);
                params.put("limit", limit);
                params.put("offset", offset);
                params.put("includeVideo", true);
                JSONObject data = checkCode(post("/api/user/playlist", params), "读取网易云歌单失败");
                JSONArray rows = data.optJSONArray("playlist");
                if (rows == null) break;
                for (int i = 0; i < rows.length(); i++) {
                    JSONObject pl = rows.optJSONObject(i);
                    if (pl == null) continue;
                    String id = str(pl, "id");
                    if (id.isEmpty() || seen.containsKey(id)) continue;
                    seen.put(id, true);
                    JSONObject meta = new JSONObject();
                    meta.put("id", id);
                    meta.put("name", str(pl, "name"));
                    meta.put("count", pl.optInt("trackCount", 0));
                    meta.put("specialType", pl.optInt("specialType", 0));
                    meta.put("subscribed", pl.optBoolean("subscribed", false));
                    metas.add(meta);
                }
                boolean hasMore = data.optBoolean("more", false) || data.optInt("more", 0) == 1;
                if (rows.length() < limit || !hasMore) break;
                offset += rows.length();
            }

            // 2) 找到「我喜欢的音乐」
            JSONObject likedMeta = null;
            for (JSONObject m : metas) {
                if (m.optInt("specialType", 0) == 5) { likedMeta = m; break; }
            }
            if (likedMeta == null) {
                for (JSONObject m : metas) {
                    if (m.optString("name", "").contains("喜欢的音乐")) { likedMeta = m; break; }
                }
            }
            if (likedMeta == null) throw new NeteaseException("找不到网易云「我喜欢的音乐」歌单");
            String likedId = likedMeta.optString("id");

            if (progress != null) progress.onProgress("正在读取「" + likedMeta.optString("name", "我喜欢的音乐") + "」…");
            Map<String, JSONObject> details = new HashMap<>();
            JSONObject likedDetail = playlistDetail(likedId);
            details.put(likedId, likedDetail);
            List<String> likedIds = trackIdsOf(likedDetail);
            if (progress != null) progress.onProgress("喜欢的音乐共 " + likedIds.size() + " 首，正在读取歌曲信息…");

            // 3) 喜欢歌曲详情（先吃 detail 自带 tracks，再按 200 首分块补全）
            Map<String, JSONObject> songs = new LinkedHashMap<>();
            JSONArray embedded = likedDetail.optJSONArray("tracks");
            if (embedded != null) {
                for (int i = 0; i < embedded.length(); i++) {
                    JSONObject s = embedded.optJSONObject(i);
                    String id = str(s, "id");
                    if (!id.isEmpty()) songs.put(id, s);
                }
            }
            int total = likedIds.size();
            for (int i = 0; i < total; i += 200) {
                if (cancel != null && cancel.isCancelled()) throw new CancelledException();
                List<String> chunk = new ArrayList<>();
                for (int j = i; j < Math.min(i + 200, total); j++) {
                    String id = likedIds.get(j);
                    if (!songs.containsKey(id)) chunk.add(id);
                }
                if (!chunk.isEmpty()) {
                    JSONObject params = new JSONObject();
                    params.put("c", chunkIds(chunk).toString());
                    JSONObject data = checkCode(post("/api/v3/song/detail", params), "读取网易云歌曲详情失败");
                    JSONArray arr = data.optJSONArray("songs");
                    if (arr != null) {
                        for (int j = 0; j < arr.length(); j++) {
                            JSONObject s = arr.optJSONObject(j);
                            String id = str(s, "id");
                            if (!id.isEmpty()) songs.put(id, s);
                        }
                    }
                }
                if (progress != null) progress.onProgress("正在读取喜欢歌曲 " + Math.min(i + 200, total) + "/" + total);
                if (i + 200 < total) safeSleep(50);
            }
            JSONArray likes = new JSONArray();
            for (String id : likedIds) {
                JSONObject s = songs.get(id);
                if (s != null) likes.put(songRow(s));
            }

            // 4) 逐个读取其余歌单的 trackIds（只需 ID 即可判断是否已在歌单）
            JSONArray playlists = new JSONArray();
            for (int i = 0; i < metas.size(); i++) {
                if (cancel != null && cancel.isCancelled()) throw new CancelledException();
                JSONObject m = metas.get(i);
                String id = m.optString("id");
                JSONObject detail = details.get(id);
                if (detail == null) {
                    if (progress != null) progress.onProgress("正在读取歌单 " + (i + 1) + "/" + metas.size() + "：" + m.optString("name"));
                    detail = playlistDetail(id);
                    details.put(id, detail);
                    if (i + 1 < metas.size()) safeSleep(120);
                }
                List<String> ids = trackIdsOf(detail);
                JSONObject out = new JSONObject();
                out.put("id", id);
                out.put("name", m.optString("name"));
                out.put("count", ids.isEmpty() ? m.optInt("count", 0) : ids.size());
                out.put("specialType", m.optInt("specialType", 0));
                out.put("subscribed", m.optBoolean("subscribed", false));
                putPlaylistTrackIds(out, ids);
                // v0.5.1：同步时顺手缓存歌单详情里自带的曲目（title/artist），用于歌单列表按歌名/歌手搜索
                JSONArray cachedTracks = new JSONArray();
                JSONArray embeddedTracks = detail.optJSONArray("tracks");
                if (embeddedTracks != null) {
                    for (int j = 0; j < embeddedTracks.length(); j++) {
                        JSONObject ts = embeddedTracks.optJSONObject(j);
                        if (ts == null) continue;
                        String tt = str(ts, "name");
                        if (tt.isEmpty()) continue;
                        JSONArray ar = ts.optJSONArray("ar");
                        if (ar == null) ar = ts.optJSONArray("artists");
                        String an = "";
                        if (ar != null && ar.length() > 0) {
                            JSONObject a0 = ar.optJSONObject(0);
                            if (a0 != null) an = str(a0, "name");
                        }
                        JSONObject row = new JSONObject();
                        row.put("title", tt);
                        row.put("artist", an);
                        cachedTracks.put(row);
                    }
                }
                out.put("tracks", cachedTracks);
                playlists.put(out);
            }

            JSONObject accountObj = new JSONObject();
            accountObj.put("userId", uid);
            accountObj.put("nickname", nickname);
            accountObj.put("vip", isVip());
            JSONObject result = new JSONObject();
            result.put("ok", true);
            result.put("account", accountObj);
            result.put("likes", likes);
            result.put("playlists", playlists);
            saveAccount(nickname, uid);
            return result;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("同步网易云数据出错：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    // ---------------- 写入歌单（v0.2.1） ----------------
    private static class SongTask {
        final String songId;
        final String title;
        final String artist;
        SongTask(String songId, String title, String artist) {
            this.songId = songId;
            this.title = title;
            this.artist = artist;
        }
    }

    private static class GroupTask {
        String schemeId = "";
        String category = "";
        String playlistId = "";
        String playlistName = "";
        String createName = "";
        boolean created = false;
        int failedCount = 0;
        final List<SongTask> songs = new ArrayList<>();
        final JSONArray addedIds = new JSONArray();
        int submitted = 0;
        int ok = 0;
    }

    private static void addFailure(JSONArray failed, GroupTask task, String songId, String title, String artist, String reason) throws JSONException {
        JSONObject f = new JSONObject();
        f.put("category", task.category);
        f.put("playlistId", task.playlistId);
        f.put("playlistName", task.playlistName);
        f.put("songId", songId);
        f.put("title", title == null ? "" : title);
        f.put("artist", artist == null ? "" : artist);
        f.put("reason", reason == null ? "失败" : reason);
        failed.put(f);
        task.failedCount++;
    }

    private static void markChunkFailed(JSONArray failed, GroupTask task, List<SongTask> chunk, String reason) throws JSONException {
        for (SongTask s : chunk) addFailure(failed, task, s.songId, s.title, s.artist, reason);
    }

    private static void markRemainingFailed(JSONArray failed, List<GroupTask> tasks, int startGroup, int startIndex, String reason) throws JSONException {
        for (int gi = startGroup; gi < tasks.size(); gi++) {
            GroupTask t = tasks.get(gi);
            int from = gi == startGroup ? startIndex : 0;
            for (int i = from; i < t.songs.size(); i++) {
                SongTask s = t.songs.get(i);
                addFailure(failed, t, s.songId, s.title, s.artist, reason);
            }
        }
    }

    private static void jitterSleep(long baseMs, CancelCheck cancel) throws CancelledException {
        double factor = 0.8 + Math.random() * 0.4;
        long end = System.currentTimeMillis() + Math.round(baseMs * factor);
        while (System.currentTimeMillis() < end) {
            if (cancel != null && cancel.isCancelled()) throw new CancelledException();
            long remain = end - System.currentTimeMillis();
            if (remain <= 0) break;
            try {
                Thread.sleep(Math.min(200L, remain));
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new CancelledException();
            }
        }
        if (cancel != null && cancel.isCancelled()) throw new CancelledException();
    }

    /**
     * 把分类映射方案写入真实歌单：只追加、不删除；每批 20 首，批次间约 2.0–3.0 秒；
     * 遇到风控立即停止当前批次并返回提示；其它批次失败标记后继续。
     */
    public JSONObject writePlan(JSONObject plan, Progress progress, CancelCheck cancel) throws NeteaseException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        try {
            JSONObject user = account();
            if (!user.optBoolean("loggedIn", false)) throw new NeteaseException("网易云登录会话已失效，请重新登录");
            JSONArray rawGroups = plan == null ? null : plan.optJSONArray("groups");
            if (rawGroups == null || rawGroups.length() == 0) throw new NeteaseException("没有可写入的歌曲");

            JSONArray failed = new JSONArray();
            List<GroupTask> tasks = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            int totalValid = 0;

            // 预处理：校验歌单与歌曲 ID、组内及跨组去重；createName 非空表示需要先新建歌单
            for (int i = 0; i < rawGroups.length(); i++) {
                JSONObject rg = rawGroups.optJSONObject(i);
                if (rg == null) continue;
                GroupTask t = new GroupTask();
                t.schemeId = str(rg, "schemeId");
                t.category = str(rg, "category");
                t.playlistId = str(rg, "playlistId");
                t.playlistName = str(rg, "playlistName");
                t.createName = str(rg, "createName").trim();
                boolean willCreate = !isDigits(t.playlistId) && !t.createName.isEmpty();
                if (willCreate && t.playlistName.isEmpty()) t.playlistName = t.createName;
                if (t.playlistName.isEmpty()) t.playlistName = "目标歌单";
                boolean validPlaylist = isDigits(t.playlistId) || willCreate;
                JSONArray songs = rg.optJSONArray("songs");
                if (songs != null) {
                    for (int j = 0; j < songs.length(); j++) {
                        JSONObject rs = songs.optJSONObject(j);
                        if (rs == null) continue;
                        String sid = str(rs, "songId");
                        String title = str(rs, "title");
                        String artist = str(rs, "artist");
                        if (!validPlaylist) {
                            addFailure(failed, t, sid, title, artist, "目标歌单 ID 无效");
                            continue;
                        }
                        if (!isDigits(sid)) {
                            addFailure(failed, t, sid, title, artist, "没有有效的网易云歌曲 ID");
                            continue;
                        }
                        String scope = isDigits(t.playlistId) ? t.playlistId : ("new#" + i);
                        String key = scope + ":" + sid;
                        if (!seen.add(key)) continue;
                        t.songs.add(new SongTask(sid, title, artist));
                        totalValid++;
                    }
                }
                tasks.add(t);
            }

            final int BATCH = 20;
            int totalSubmitted = 0;
            int totalOk = 0;
            boolean cancelled = false;
            boolean riskBlocked = false;
            String riskError = "";
            boolean stop = false;

            for (int gi = 0; gi < tasks.size() && !stop; gi++) {
                GroupTask t = tasks.get(gi);
                boolean needsCreate = !isDigits(t.playlistId) && !t.createName.isEmpty();
                if (t.songs.isEmpty() && !needsCreate) continue;
                if (cancel != null && cancel.isCancelled()) {
                    cancelled = true;
                    markRemainingFailed(failed, tasks, gi, 0, "已停止");
                    stop = true;
                    break;
                }
                if (needsCreate) {
                    if (totalSubmitted > 0) {
                        try {
                            jitterSleep(2500L, cancel);
                        } catch (CancelledException ce) {
                            cancelled = true;
                            markRemainingFailed(failed, tasks, gi, 0, "已停止");
                            stop = true;
                            break;
                        }
                    }
                    if (progress != null) progress.onProgress("正在新建歌单「" + t.createName + "」…");
                    try {
                        JSONObject createdPl = createPlaylistApi(t.createName);
                        t.playlistId = str(createdPl, "id");
                        t.playlistName = str(createdPl, "name");
                        if (t.playlistName.isEmpty()) t.playlistName = t.createName;
                        t.created = true;
                    } catch (NeteaseException e) {
                        if (e.risk) {
                            riskBlocked = true;
                            riskError = e.getMessage();
                            markChunkFailed(failed, t, t.songs, "新建歌单失败：" + e.getMessage());
                            markRemainingFailed(failed, tasks, gi + 1, 0, "因触发风控未执行");
                            stop = true;
                            if (progress != null) progress.onProgress("触发网易云风控，已停止写入");
                            break;
                        }
                        markChunkFailed(failed, t, t.songs, "新建歌单失败：" + e.getMessage());
                        continue;
                    }
                    if (t.songs.isEmpty()) continue;
                }
                if (progress != null) progress.onProgress("正在写入「" + t.playlistName + "」…");

                for (int i = 0; i < t.songs.size(); i += BATCH) {
                    if (cancel != null && cancel.isCancelled()) {
                        cancelled = true;
                        markRemainingFailed(failed, tasks, gi, i, "已停止");
                        stop = true;
                        break;
                    }
                    // 每两批之间都间隔约 2.0–3.0 秒（跨歌单同样生效）
                    if (totalSubmitted > 0) {
                        try {
                            jitterSleep(2500L, cancel);
                        } catch (CancelledException ce) {
                            cancelled = true;
                            markRemainingFailed(failed, tasks, gi, i, "已停止");
                            stop = true;
                            break;
                        }
                    }
                    List<SongTask> chunk = t.songs.subList(i, Math.min(i + BATCH, t.songs.size()));
                    t.submitted += chunk.size();
                    totalSubmitted += chunk.size();
                    boolean batchOk = false;
                    String lastErr = "";
                    try {
                        JSONArray trackIds = new JSONArray();
                        for (SongTask s : chunk) trackIds.put(s.songId);
                        JSONObject params = new JSONObject();
                        params.put("op", "add");
                        try { params.put("pid", Long.parseLong(t.playlistId)); } catch (Exception e) { params.put("pid", t.playlistId); }
                        params.put("trackIds", trackIds.toString());
                        JSONObject data = post("/api/playlist/manipulate/tracks", params);
                        int code = data.optInt("code", 0);
                        if (code == 200) {
                            batchOk = true;
                        } else {
                            lastErr = str(data, "message");
                            if (lastErr.isEmpty()) lastErr = str(data, "msg");
                            if (lastErr.isEmpty()) lastErr = str(data, "error");
                            if (lastErr.isEmpty()) lastErr = "code=" + code;
                        }
                    } catch (NeteaseException e) {
                        if (e.risk) {
                            riskBlocked = true;
                            riskError = e.getMessage();
                            markChunkFailed(failed, t, chunk, e.getMessage());
                            markRemainingFailed(failed, tasks, gi, i + chunk.size(), "因触发风控未执行");
                            stop = true;
                            if (progress != null) progress.onProgress("触发网易云风控，已停止写入：已提交 " + totalSubmitted + "/" + totalValid + " 首，成功 " + totalOk + " 首");
                            break;
                        }
                        lastErr = e.getMessage();
                    } catch (Exception e) {
                        lastErr = e.getMessage() == null ? "写入异常" : e.getMessage();
                    }

                    if (batchOk) {
                        t.ok += chunk.size();
                        totalOk += chunk.size();
                        for (SongTask s : chunk) t.addedIds.put(s.songId);
                    } else {
                        markChunkFailed(failed, t, chunk, "接口返回失败：" + lastErr);
                    }
                    if (progress != null) progress.onProgress("正在写入「" + t.playlistName + "」：已提交 " + totalSubmitted + "/" + totalValid + " 首，成功 " + totalOk + " 首");

                }
            }

            JSONArray groupsOut = new JSONArray();
            int totalFailed = 0;
            for (GroupTask t : tasks) {
                JSONObject g = new JSONObject();
                g.put("schemeId", t.schemeId);
                g.put("category", t.category);
                g.put("playlistId", t.playlistId);
                g.put("playlistName", t.playlistName);
                g.put("createName", t.createName);
                g.put("created", t.created);
                g.put("submitted", t.submitted);
                g.put("ok", t.ok);
                g.put("failedCount", t.failedCount);
                g.put("addedIds", t.addedIds);
                groupsOut.put(g);
                totalFailed += t.failedCount;
            }
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("totalSubmitted", totalSubmitted);
            out.put("totalOk", totalOk);
            out.put("totalFailed", totalFailed);
            out.put("failed", failed);
            out.put("groups", groupsOut);
            out.put("cancelled", cancelled);
            out.put("riskBlocked", riskBlocked);
            if (riskBlocked) out.put("riskError", riskError);
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("写入歌单出错：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }


    // ---------------- 歌单管理 / 喜欢管理通用操作（v0.3.0+） ----------------
    public JSONObject createPlaylistApi(String name) throws NeteaseException, JSONException {
        String clean = name == null ? "" : name.trim();
        if (clean.isEmpty()) throw new NeteaseException("歌单名称不能为空");
        if (clean.length() > 40) throw new NeteaseException("歌单名称最多 40 个字");
        try {
            JSONObject params = new JSONObject();
            params.put("name", clean);
            params.put("privacy", "0");
            params.put("type", "NORMAL");
            JSONObject data = post("/api/playlist/create", params);
            int code = data.optInt("code", 0);
            if (code != 200) {
                String msg = str(data, "message");
                if (msg.isEmpty()) msg = str(data, "msg");
                if (looksRiskCode(String.valueOf(code)) || looksRisk(msg)) throw riskError(clip(msg));
                throw new NeteaseException((msg.isEmpty() ? "创建歌单失败" : msg) + "（code=" + code + "）");
            }
            JSONObject pl = data.optJSONObject("playlist");
            String id = pl != null ? str(pl, "id") : str(data, "id");
            if (!isDigits(id)) throw new NeteaseException("创建歌单失败：返回中没有歌单 ID");
            String actualName = pl != null ? str(pl, "name") : "";
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("id", id);
            out.put("name", actualName.isEmpty() ? clean : actualName);
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("创建歌单失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    public JSONObject renamePlaylistApi(String playlistId, String newName) throws NeteaseException, JSONException {
        if (!isDigits(playlistId)) throw new NeteaseException("歌单 ID 无效");
        String clean = newName == null ? "" : newName.trim();
        if (clean.isEmpty()) throw new NeteaseException("歌单名称不能为空");
        if (clean.length() > 40) throw new NeteaseException("歌单名称最多 40 个字");
        String lastErr = "";
        // 1) /api/batch 方式
        try {
            JSONObject field = new JSONObject();
            try { field.put("id", Long.parseLong(playlistId)); } catch (Exception e) { field.put("id", playlistId); }
            field.put("name", clean);
            JSONObject batch = new JSONObject();
            batch.put("/api/playlist/update/name", field.toString());
            JSONObject data = post("/api/batch", batch);
            JSONObject sub = data.optJSONObject("/api/playlist/update/name");
            int code = sub != null ? sub.optInt("code", 0) : data.optInt("code", 0);
            if (code == 200) {
                JSONObject out = new JSONObject();
                out.put("ok", true); out.put("id", playlistId); out.put("name", clean);
                return out;
            }
            lastErr = sub != null ? str(sub, "message") : str(data, "message");
            if (lastErr.isEmpty()) lastErr = "code=" + code;
            if (looksRisk(lastErr)) throw riskError(clip(lastErr));
        } catch (NeteaseException e) {
            if (e.risk) throw e;
            lastErr = e.getMessage();
        }
        // 2) 直接接口兜底
        try {
            JSONObject params = new JSONObject();
            try { params.put("id", Long.parseLong(playlistId)); } catch (Exception e) { params.put("id", playlistId); }
            params.put("name", clean);
            JSONObject data = post("/api/playlist/update/name", params);
            int code = data.optInt("code", 0);
            if (code == 200) {
                JSONObject out = new JSONObject();
                out.put("ok", true); out.put("id", playlistId); out.put("name", clean);
                return out;
            }
            String msg = str(data, "message");
            if (msg.isEmpty()) msg = str(data, "msg");
            if (msg.isEmpty()) msg = "code=" + code;
            if (looksRiskCode(String.valueOf(code)) || looksRisk(msg)) throw riskError(clip(msg));
            throw new NeteaseException("重命名歌单失败：" + msg);
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("重命名歌单失败：" + (e.getMessage() == null ? lastErr : e.getMessage()));
        }
    }

    public JSONObject deletePlaylistApi(String playlistId) throws NeteaseException, JSONException {
        if (!isDigits(playlistId)) throw new NeteaseException("歌单 ID 无效");
        try {
            JSONObject params = new JSONObject();
            try { params.put("pid", Long.parseLong(playlistId)); } catch (Exception e) { params.put("pid", playlistId); }
            JSONObject data = post("/api/playlist/delete", params);
            int code = data.optInt("code", 0);
            if (code == 200) {
                JSONObject out = new JSONObject();
                out.put("ok", true); out.put("id", playlistId);
                return out;
            }
            String msg = str(data, "message");
            if (msg.isEmpty()) msg = str(data, "msg");
            if (looksRiskCode(String.valueOf(code)) || looksRisk(msg)) throw riskError(clip(msg));
            // 兜底：旧接口 /api/playlist/remove
            JSONObject p2 = new JSONObject();
            p2.put("id", playlistId);
            JSONObject d2 = post("/api/playlist/remove", p2);
            int c2 = d2.optInt("code", 0);
            if (c2 == 200) {
                JSONObject out = new JSONObject();
                out.put("ok", true); out.put("id", playlistId);
                return out;
            }
            String m2 = str(d2, "message");
            if (m2.isEmpty()) m2 = str(d2, "msg");
            if (m2.isEmpty()) m2 = "code=" + c2;
            if (looksRiskCode(String.valueOf(c2)) || looksRisk(m2)) throw riskError(clip(m2));
            throw new NeteaseException("删除歌单失败：" + m2);
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("删除歌单失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    /** 读取指定歌单的完整曲目信息（用于歌单管理页）。 */
    public JSONObject fetchPlaylistRows(String playlistId, Progress progress, CancelCheck cancel) throws NeteaseException, JSONException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        if (!isDigits(playlistId)) throw new NeteaseException("歌单 ID 无效");
        try {
            if (progress != null) progress.onProgress("正在读取歌单详情…");
            JSONObject detail = playlistDetail(playlistId);
            String name = str(detail, "name");
            List<String> ids = trackIdsOf(detail);
            Map<String, JSONObject> songs = new LinkedHashMap<>();
            JSONArray embedded = detail.optJSONArray("tracks");
            if (embedded != null) {
                for (int i = 0; i < embedded.length(); i++) {
                    JSONObject s = embedded.optJSONObject(i);
                    String id = str(s, "id");
                    if (!id.isEmpty()) songs.put(id, s);
                }
            }
            int total = ids.size();
            for (int i = 0; i < total; i += 200) {
                if (cancel != null && cancel.isCancelled()) throw new CancelledException();
                List<String> chunk = new ArrayList<>();
                for (int j = i; j < Math.min(i + 200, total); j++) {
                    String id = ids.get(j);
                    if (!songs.containsKey(id)) chunk.add(id);
                }
                if (!chunk.isEmpty()) {
                    JSONObject params = new JSONObject();
                    params.put("c", chunkIds(chunk).toString());
                    JSONObject data = checkCode(post("/api/v3/song/detail", params), "读取网易云歌曲详情失败");
                    JSONArray arr = data.optJSONArray("songs");
                    if (arr != null) {
                        for (int j = 0; j < arr.length(); j++) {
                            JSONObject s = arr.optJSONObject(j);
                            String id = str(s, "id");
                            if (!id.isEmpty()) songs.put(id, s);
                        }
                    }
                }
                if (progress != null) progress.onProgress("正在读取歌单歌曲 " + Math.min(i + 200, total) + "/" + total);
                if (i + 200 < total) safeSleep(50);
            }
            JSONArray tracks = new JSONArray();
            JSONArray trackIds = new JSONArray();
            for (String id : ids) {
                JSONObject s = songs.get(id);
                if (s == null) continue;
                JSONObject row = songRow(s);
                row.put("key", str(row, "title") + "|" + str(row, "artist"));
                tracks.put(row);
                trackIds.put(id);
            }
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("playlistId", playlistId);
            out.put("name", name);
            out.put("count", Math.max(total, tracks.length()));
            out.put("tracks", tracks);
            out.put("trackIds", trackIds);
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("读取歌单歌曲失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    private static void addActionFailure(JSONArray failed, String songId, String title, String artist, String reason) throws JSONException {
        JSONObject f = new JSONObject();
        f.put("songId", songId == null ? "" : songId);
        f.put("title", title == null ? "" : title);
        f.put("artist", artist == null ? "" : artist);
        f.put("reason", reason == null ? "失败" : reason);
        failed.put(f);
    }

    /** 批量加入/移除歌单曲目（每批 20 首，批间约 2–3 秒，可停止、遇风控中止）。 */
    public JSONObject changePlaylistTracks(String op, String playlistId, JSONArray songs, Progress progress, CancelCheck cancel) throws NeteaseException, JSONException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        if (!isDigits(playlistId)) throw new NeteaseException("歌单 ID 无效");
        boolean adding = "add".equals(op);
        List<SongTask> items = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        JSONArray failed = new JSONArray();
        if (songs != null) {
            for (int i = 0; i < songs.length(); i++) {
                JSONObject rs = songs.optJSONObject(i);
                if (rs == null) continue;
                String sid = str(rs, "songId");
                String title = str(rs, "title");
                String artist = str(rs, "artist");
                if (!isDigits(sid)) {
                    addActionFailure(failed, sid, title, artist, "没有有效的网易云歌曲 ID");
                    continue;
                }
                if (!seen.add(sid)) continue;
                items.add(new SongTask(sid, title, artist));
            }
        }
        if (items.isEmpty()) {
            JSONObject emptyOut = new JSONObject();
            emptyOut.put("ok", failed.length() == 0);
            if (failed.length() > 0) emptyOut.put("message", "没有有效的网易云歌曲 ID");
            emptyOut.put("totalSubmitted", 0); emptyOut.put("totalOk", 0); emptyOut.put("totalFailed", failed.length());
            emptyOut.put("failed", failed); emptyOut.put("doneIds", new JSONArray());
            return emptyOut;
        }
        final int BATCH = 20;
        int totalSubmitted = 0, totalOk = 0;
        boolean cancelled = false, riskBlocked = false;
        String riskError = "";
        JSONArray doneIds = new JSONArray();
        for (int i = 0; i < items.size(); i += BATCH) {
            if (cancel != null && cancel.isCancelled()) {
                cancelled = true;
                for (int k = i; k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "已停止");
                break;
            }
            if (totalSubmitted > 0) {
                try { jitterSleep(2500L, cancel); }
                catch (CancelledException ce) {
                    cancelled = true;
                    for (int k = i; k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "已停止");
                    break;
                }
            }
            List<SongTask> chunk = items.subList(i, Math.min(i + BATCH, items.size()));
            totalSubmitted += chunk.size();
            if (progress != null) progress.onProgress((adding ? "正在加入歌单 " : "正在从歌单移除 ") + Math.min(i + chunk.size(), items.size()) + "/" + items.size() + " 首");
            boolean batchOk = false;
            String lastErr = "";
            try {
                if (adding) {
                    JSONArray ids = new JSONArray();
                    for (SongTask s : chunk) ids.put(s.songId);
                    JSONObject params = new JSONObject();
                    params.put("op", "add");
                    try { params.put("pid", Long.parseLong(playlistId)); } catch (Exception e) { params.put("pid", playlistId); }
                    params.put("trackIds", ids.toString());
                    JSONObject data = post("/api/playlist/manipulate/tracks", params);
                    int code = data.optInt("code", 0);
                    if (code == 200) batchOk = true;
                    else {
                        lastErr = str(data, "message"); if (lastErr.isEmpty()) lastErr = str(data, "msg"); if (lastErr.isEmpty()) lastErr = "code=" + code;
                    }
                } else {
                    JSONArray tracks = new JSONArray();
                    for (SongTask s : chunk) {
                        JSONObject o = new JSONObject();
                        o.put("type", 3);
                        o.put("id", s.songId);
                        tracks.put(o);
                    }
                    JSONObject params = new JSONObject();
                    try { params.put("id", Long.parseLong(playlistId)); } catch (Exception e) { params.put("id", playlistId); }
                    params.put("tracks", tracks.toString());
                    JSONObject data = post("/api/playlist/track/delete", params);
                    int code = data.optInt("code", 0);
                    if (code == 200) batchOk = true;
                    else {
                        lastErr = str(data, "message"); if (lastErr.isEmpty()) lastErr = str(data, "msg"); if (lastErr.isEmpty()) lastErr = "code=" + code;
                        if (looksRiskCode(String.valueOf(code)) || looksRisk(lastErr)) throw riskError(clip(lastErr));
                        // 兼容旧/新接口差异：退回 playlist/manipulate/tracks op=del
                        JSONArray ids2 = new JSONArray();
                        for (SongTask s2 : chunk) ids2.put(s2.songId);
                        JSONObject params2 = new JSONObject();
                        params2.put("op", "del");
                        try { params2.put("pid", Long.parseLong(playlistId)); } catch (Exception e) { params2.put("pid", playlistId); }
                        params2.put("trackIds", ids2.toString());
                        JSONObject data2 = post("/api/playlist/manipulate/tracks", params2);
                        int code2 = data2.optInt("code", 0);
                        if (code2 == 200) batchOk = true;
                        else {
                            String m2 = str(data2, "message"); if (m2.isEmpty()) m2 = str(data2, "msg"); if (m2.isEmpty()) m2 = "code=" + code2;
                            if (looksRiskCode(String.valueOf(code2)) || looksRisk(m2)) throw riskError(clip(m2));
                            lastErr = lastErr + "；兼容接口：" + m2;
                        }
                    }
                }
            } catch (NeteaseException e) {
                if (e.risk) {
                    riskBlocked = true; riskError = e.getMessage();
                    for (SongTask s : chunk) addActionFailure(failed, s.songId, s.title, s.artist, e.getMessage());
                    for (int k = i + chunk.size(); k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "因触发风控未执行");
                    if (progress != null) progress.onProgress("触发网易云风控，已停止操作：成功 " + totalOk + " 首");
                    break;
                }
                lastErr = e.getMessage();
            } catch (Exception e) {
                lastErr = e.getMessage() == null ? "操作异常" : e.getMessage();
            }
            if (batchOk) {
                totalOk += chunk.size();
                for (SongTask s : chunk) doneIds.put(s.songId);
            } else {
                for (SongTask s : chunk) addActionFailure(failed, s.songId, s.title, s.artist, "接口返回失败：" + lastErr);
            }
            if (progress != null) progress.onProgress((adding ? "已加入 " : "已移除 ") + totalOk + "/" + items.size() + " 首");
        }
        JSONObject out = new JSONObject();
        out.put("ok", true);
        out.put("playlistId", playlistId);
        out.put("op", op);
        out.put("totalSubmitted", totalSubmitted);
        out.put("totalOk", totalOk);
        out.put("totalFailed", failed.length());
        out.put("failed", failed);
        out.put("doneIds", doneIds);
        out.put("cancelled", cancelled);
        out.put("riskBlocked", riskBlocked);
        if (riskBlocked) out.put("riskError", riskError);
        return out;
    }

    /** 批量喜欢 / 取消喜欢（逐首约 1.5–2.5 秒，每 20 首额外间隔）。 */
    public JSONObject changeLikes(boolean like, JSONArray songs, Progress progress, CancelCheck cancel) throws NeteaseException, JSONException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        List<SongTask> items = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        JSONArray failed = new JSONArray();
        if (songs != null) {
            for (int i = 0; i < songs.length(); i++) {
                JSONObject rs = songs.optJSONObject(i);
                if (rs == null) continue;
                String sid = str(rs, "songId");
                String title = str(rs, "title");
                String artist = str(rs, "artist");
                if (!isDigits(sid)) { addActionFailure(failed, sid, title, artist, "没有有效的网易云歌曲 ID"); continue; }
                if (!seen.add(sid)) continue;
                items.add(new SongTask(sid, title, artist));
            }
        }
        int totalOk = 0, totalSubmitted = 0;
        boolean cancelled = false, riskBlocked = false;
        String riskError = "";
        JSONArray doneIds = new JSONArray();
        for (int i = 0; i < items.size(); i++) {
            if (cancel != null && cancel.isCancelled()) {
                cancelled = true;
                for (int k = i; k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "已停止");
                break;
            }
            if (i > 0) {
                try {
                    if (i % 20 == 0) jitterSleep(5000L, cancel); else jitterSleep(1800L, cancel);
                } catch (CancelledException ce) {
                    cancelled = true;
                    for (int k = i; k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "已停止");
                    break;
                }
            }
            SongTask s = items.get(i);
            totalSubmitted++;
            if (progress != null) progress.onProgress((like ? "正在重新喜欢 " : "正在取消喜欢 ") + (i + 1) + "/" + items.size() + " 首");
            boolean ok = false;
            String lastErr = "";
            try {
                JSONObject params = new JSONObject();
                params.put("alg", "itembased");
                params.put("trackId", s.songId);
                params.put("like", like);
                params.put("time", "3");
                JSONObject data = post("/api/radio/like", params);
                int code = data.optInt("code", 0);
                if (code == 200) ok = true;
                else {
                    lastErr = str(data, "message"); if (lastErr.isEmpty()) lastErr = str(data, "msg"); if (lastErr.isEmpty()) lastErr = "code=" + code;
                    if (looksRiskCode(String.valueOf(code)) || looksRisk(lastErr)) throw riskError(clip(lastErr));
                }
            } catch (NeteaseException e) {
                if (e.risk) {
                    riskBlocked = true; riskError = e.getMessage();
                    addActionFailure(failed, s.songId, s.title, s.artist, e.getMessage());
                    for (int k = i + 1; k < items.size(); k++) addActionFailure(failed, items.get(k).songId, items.get(k).title, items.get(k).artist, "因触发风控未执行");
                    break;
                }
                lastErr = e.getMessage();
            } catch (Exception e) {
                lastErr = e.getMessage() == null ? "操作异常" : e.getMessage();
            }
            if (ok) { totalOk++; doneIds.put(s.songId); }
            else addActionFailure(failed, s.songId, s.title, s.artist, "接口返回失败：" + lastErr);
        }
        JSONObject out = new JSONObject();
        out.put("ok", true);
        out.put("like", like);
        out.put("totalSubmitted", totalSubmitted);
        out.put("totalOk", totalOk);
        out.put("totalFailed", failed.length());
        out.put("failed", failed);
        out.put("doneIds", doneIds);
        out.put("cancelled", cancelled);
        out.put("riskBlocked", riskBlocked);
        if (riskBlocked) out.put("riskError", riskError);
        return out;
    }

    // ---------------- 播放地址（v0.4.3） ----------------
    private static JSONObject playFail(String reason, String message, boolean retryable) throws Exception {
        JSONObject out = new JSONObject();
        out.put("ok", false);
        out.put("reason", reason);
        out.put("message", message == null ? "" : message);
        out.put("retryable", retryable);
        return out;
    }

    /** 全屏播放器：按歌曲 ID 获取封面、专辑与 LRC 歌词（任一字段失败不影响播放）。 */
    public JSONObject getTrackMeta(String songId) throws NeteaseException {
        JSONObject out = new JSONObject();
        try {
            out.put("ok", false);
            out.put("cover", "");
            out.put("lyric", "");
            out.put("wordLyric", "");
            out.put("album", "");
            String sid = songId == null ? "" : songId.trim();
            if (!isDigits(sid)) return out;
            out.put("ok", true);
            long id = Long.parseLong(sid);

            try {
                JSONObject entry = new JSONObject();
                entry.put("id", id);
                JSONArray cArr = new JSONArray();
                cArr.put(entry);
                JSONObject dp = new JSONObject();
                dp.put("c", cArr.toString());
                JSONObject detail = post("/api/v3/song/detail", dp);
                JSONArray songs = detail.optJSONArray("songs");
                if (songs != null && songs.length() > 0) {
                    JSONObject song = songs.optJSONObject(0);
                    JSONObject al = song == null ? null : song.optJSONObject("al");
                    if (al != null) {
                        String album = str(al, "name").trim();
                        String pic = str(al, "picUrl").trim();
                        if (pic.startsWith("http://")) pic = "https://" + pic.substring(7);
                        if (!pic.isEmpty() && pic.indexOf('?') < 0) pic = pic + "?param=500y500";
                        if (!album.isEmpty()) out.put("album", album);
                        if (!pic.isEmpty()) out.put("cover", pic);
                    }
                }
            } catch (Exception ignored) {}

            try {
                JSONObject lp = new JSONObject();
                lp.put("id", id);
                lp.put("lv", 1);
                lp.put("kv", 1);
                lp.put("tv", -1);
                lp.put("yv", 1);
                lp.put("rv", 1);
                JSONObject ld = post("/api/song/lyric", lp);
                JSONObject lrc = ld == null ? null : ld.optJSONObject("lrc");
                String lyric = lrc == null ? "" : str(lrc, "lyric");
                if (!lyric.trim().isEmpty()) out.put("lyric", lyric);
                JSONObject yrc = ld == null ? null : ld.optJSONObject("yrc");
                String wordLyric = yrc == null ? "" : str(yrc, "lyric");
                if (!wordLyric.trim().isEmpty()) out.put("wordLyric", wordLyric);
            } catch (Exception ignored) {}
            return out;
        } catch (Exception e) {
            throw new NeteaseException("加载网易云歌曲信息失败：" + (e.getMessage() == null ? "请检查网络后重试" : e.getMessage()));
        }
    }

    public JSONObject getPlaybackUrl(String songId) throws NeteaseException {
        return getPlaybackUrl(songId, "standard");
    }

    public JSONObject getPlaybackUrl(String songId, String quality) throws NeteaseException {
        try {
            if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先扫码登录", true);
            String sid = songId == null ? "" : songId.trim();
            if (!isDigits(sid)) return playFail("missing_id", "这首歌缺少有效的网易云歌曲 ID，无法播放", false);
            long id = Long.parseLong(sid);

            String requested = normalizeQuality(quality);
            String[][] candidates;
            if ("sq".equals(requested)) {
                candidates = new String[][]{{"SQ", "lossless", "flac"}, {"HQ", "exhigh", "mp3"}, {"标准", "standard", "mp3"}};
            } else if ("hq".equals(requested)) {
                candidates = new String[][]{{"HQ", "exhigh", "mp3"}, {"HQ", "higher", "mp3"}, {"标准", "standard", "mp3"}};
            } else {
                candidates = new String[][]{{"标准", "standard", "mp3"}};
            }
            NeteaseException lastError = null;
            for (String[] cand : candidates) {
                String label = cand[0];
                String level = cand[1];
                String enc = cand[2];
                JSONObject params = new JSONObject();
                params.put("ids", new JSONArray().put(id));
                params.put("level", level);
                params.put("encodeType", enc);
                JSONObject data;
                try {
                    data = post("/api/song/enhance/player/url/v1", params);
                } catch (NeteaseException e) {
                    if (e.risk) throw e;
                    lastError = e;
                    continue;
                }
                if (data == null || data.optInt("code", 0) != 200) continue;
                JSONArray arr = data.optJSONArray("data");
                JSONObject item = arr != null && arr.length() > 0 ? arr.optJSONObject(0) : null;
                String url = item == null ? "" : str(item, "url");
                if (url.isEmpty()) continue;
                if (url.startsWith("http://")) url = "https://" + url.substring(7);
                Object ft = item.opt("freeTrialInfo");
                boolean trial = ft != null && ft != JSONObject.NULL && !(ft instanceof String && ((String) ft).isEmpty());
                String actualLevel = str(item, "level").trim().toLowerCase();
                String actualLabel = label;
                String actualKey = "SQ".equals(label) ? "sq" : ("HQ".equals(label) ? "hq" : "standard");
                if ("lossless".equals(actualLevel) || "hires".equals(actualLevel) || "jymaster".equals(actualLevel)) {
                    actualLabel = "SQ";
                    actualKey = "sq";
                } else if ("exhigh".equals(actualLevel) || "higher".equals(actualLevel) || "jyeffect".equals(actualLevel) || "sky".equals(actualLevel)) {
                    actualLabel = "HQ";
                    actualKey = "hq";
                } else if ("standard".equals(actualLevel)) {
                    actualLabel = "标准";
                    actualKey = "standard";
                }
                JSONObject out = new JSONObject();
                out.put("ok", true);
                out.put("url", url);
                out.put("trial", trial);
                out.put("quality", actualLabel);
                out.put("qualityLevel", actualKey);
                out.put("requestedQuality", requested);
                out.put("encodeType", str(item, "type"));
                out.put("message", trial ? "当前账号无会员，仅播放试听片段" : "");
                return out;
            }

            // 拿不到地址时核对歌曲详情与权益，区分「无版权/下架」和「有版权但无会员」
            boolean found = false;
            int fee = -1;
            int st = 0;
            try {
                JSONObject entry = new JSONObject();
                entry.put("id", id);
                JSONArray cArr = new JSONArray();
                cArr.put(entry);
                JSONObject dp = new JSONObject();
                dp.put("c", cArr.toString());
                JSONObject detail = post("/api/v3/song/detail", dp);
                JSONArray songs = detail.optJSONArray("songs");
                if (songs != null && songs.length() > 0) {
                    JSONObject song = songs.optJSONObject(0);
                    if (song != null) {
                        found = true;
                        fee = song.optInt("fee", 0);
                    }
                }
                JSONArray privs = detail.optJSONArray("privileges");
                if (privs != null && privs.length() > 0) {
                    JSONObject p = privs.optJSONObject(0);
                    if (p != null) {
                        found = true;
                        int pf = p.optInt("fee", fee);
                        if (fee < 0) fee = pf;
                        st = p.optInt("st", 0);
                    }
                }
            } catch (NeteaseException ignored) {}

            if (fee == 1 || fee == 4) return playFail("vip", "网易云音乐有版权，但当前账号无会员，需会员播放", false);
            if (st < 0) return playFail("no_copyright", "网易云音乐无版权或已下架，暂时无法播放", false);
            if (!found) {
                if (lastError != null) {
                    throw new NeteaseException("获取网易云播放地址失败：" + (lastError.getMessage() == null ? "请检查网络后重试" : lastError.getMessage()));
                }
                return playFail("no_copyright", "网易云音乐无版权或已下架，暂时无法播放", false);
            }
            return playFail("no_copyright", "网易云音乐无版权或受地区限制，暂时无法播放", false);
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("获取网易云播放地址失败：" + (e.getMessage() == null ? "请检查网络后重试" : e.getMessage()));
        }
    }

    private static String normalizeQuality(String quality) {
        String q = quality == null ? "" : quality.trim().toLowerCase();
        if ("sq".equals(q) || "lossless".equals(q) || "flac".equals(q) || "hires".equals(q)) return "sq";
        if ("hq".equals(q) || "high".equals(q) || "exhigh".equals(q) || "higher".equals(q) || "320".equals(q) || "320k".equals(q)) return "hq";
        return "standard";
    }

    /** 跨平台歌单搬家：在网易云搜索歌曲，返回候选（songId/title/artist/album/year）。 */
    public JSONArray searchSongsForTransfer(String query, int limit, CancelCheck cancel) throws NeteaseException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先登录");
        if (cancel != null && cancel.isCancelled()) throw new CancelledException();
        String q = query == null ? "" : query.trim();
        JSONArray out = new JSONArray();
        if (q.isEmpty()) return out;
        try {
            int n = Math.max(1, Math.min(limit <= 0 ? 5 : limit, 10));
            JSONObject params = new JSONObject();
            params.put("s", q);
            params.put("type", 1);
            params.put("limit", n);
            params.put("offset", 0);
            params.put("total", true);
            JSONObject data = post("/api/cloudsearch/pc", params);
            int code = data.optInt("code", 0);
            if (code != 200) {
                JSONObject p2 = new JSONObject();
                p2.put("s", q);
                p2.put("type", 1);
                p2.put("limit", n);
                p2.put("offset", 0);
                data = post("/api/search/get", p2);
                code = data.optInt("code", 0);
            }
            if (code != 200) {
                String msg = str(data, "message");
                if (msg.isEmpty()) msg = str(data, "msg");
                throw new NeteaseException((msg.isEmpty() ? "网易云搜索失败" : msg) + "（code=" + code + "）");
            }
            JSONObject result = data.optJSONObject("result");
            JSONArray songs = result == null ? null : result.optJSONArray("songs");
            if (songs != null) {
                for (int i = 0; i < songs.length(); i++) {
                    JSONObject sg = songs.optJSONObject(i);
                    if (sg == null) continue;
                    JSONObject row = songRow(sg);
                    if (!str(row, "songId").isEmpty()) out.put(row);
                }
            }
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("网易云搜索失败：" + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage()));
        }
    }

    /** 通用操作入口：由 MainActivity.neteaseAction 调用。 */
    public JSONObject executeAction(JSONObject req, Progress progress, CancelCheck cancel) throws NeteaseException, JSONException {
        String action = str(req, "action");
        if ("create".equals(action)) return createPlaylistApi(str(req, "name"));
        if ("rename".equals(action)) return renamePlaylistApi(str(req, "playlistId"), str(req, "name"));
        if ("delete".equals(action)) return deletePlaylistApi(str(req, "playlistId"));
        if ("fetchPlaylist".equals(action)) return fetchPlaylistRows(str(req, "playlistId"), progress, cancel);
        if ("add".equals(action) || "remove".equals(action)) {
            return changePlaylistTracks(action, str(req, "playlistId"), req.optJSONArray("songs"), progress, cancel);
        }
        if ("like".equals(action) || "unlike".equals(action)) {
            return changeLikes("like".equals(action), req.optJSONArray("songs"), progress, cancel);
        }
        throw new NeteaseException("不支持的网易云操作：" + action);
    }

    private static void safeSleep(long ms) throws CancelledException {
        try { Thread.sleep(ms); } catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new CancelledException(); }
    }
    // ---------------- 在线歌手主页（v0.5.35） ----------------
    private void requireArtistLogin() throws NeteaseException {
        if (!hasSession()) throw new NeteaseException("还没有登录网易云音乐，请先扫码登录", true);
    }

    public JSONArray searchArtists(String keyword, int limit) throws NeteaseException {
        String q = keyword == null ? "" : keyword.trim();
        if (q.isEmpty()) return new JSONArray();
        requireArtistLogin();
        try {
            int n = limit <= 0 ? 5 : Math.min(limit, 10);
            JSONObject params = new JSONObject();
            params.put("s", q);
            params.put("type", 100);
            params.put("limit", n);
            params.put("offset", 0);
            params.put("total", true);
            JSONObject data = post("/api/cloudsearch/pc", params);
            if (data.optInt("code", 0) != 200) {
                JSONObject p2 = new JSONObject();
                p2.put("s", q); p2.put("type", 100); p2.put("limit", n); p2.put("offset", 0);
                data = post("/api/search/get", p2);
            }
            checkCode(data, "搜索网易云歌手失败");
            JSONObject result = data.optJSONObject("result");
            JSONArray list = result == null ? null : result.optJSONArray("artists");
            JSONArray out = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length() && i < n; i++) {
                    JSONObject a = list.optJSONObject(i);
                    if (a == null) continue;
                    String aid = str(a, "id").trim();
                    if (aid.isEmpty()) continue;
                    JSONObject o = new JSONObject();
                    o.put("platformArtistId", aid);
                    o.put("platformArtistNumId", aid);
                    o.put("name", str(a, "name").trim());
                    String pic = str(a, "picUrl");
                    if (pic.isEmpty()) pic = str(a, "img1v1Url");
                    if (pic.startsWith("http://")) pic = "https://" + pic.substring(7);
                    o.put("avatar", pic);
                    o.put("area", "");
                    o.put("fans", a.has("fansSize") && !a.isNull("fansSize") ? a.opt("fansSize") : JSONObject.NULL);
                    o.put("songCount", a.optInt("musicSize", 0));
                    o.put("albumCount", a.optInt("albumSize", 0));
                    o.put("sourcePlatform", "netease");
                    out.put(o);
                }
            }
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("搜索网易云歌手失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistDetail(String artistId) throws NeteaseException {
        String aid = artistId == null ? "" : artistId.trim();
        if (!isDigits(aid)) throw new NeteaseException("缺少有效的网易云歌手 ID");
        requireArtistLogin();
        try {
            JSONObject data = post("/api/v1/artist/" + aid, new JSONObject());
            checkCode(data, "加载网易云歌手资料失败");
            JSONObject a = data.optJSONObject("artist");
            if (a == null || str(a, "id").trim().isEmpty()) throw new NeteaseException("网易云没有找到这位歌手");
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "netease");
            out.put("platformArtistId", aid);
            out.put("platformArtistNumId", aid);
            out.put("name", str(a, "name").trim().isEmpty() ? "未知歌手" : str(a, "name").trim());
            String pic = str(a, "picUrl");
            if (pic.isEmpty()) pic = str(a, "img1v1Url");
            if (pic.startsWith("http://")) pic = "https://" + pic.substring(7);
            out.put("avatar", pic);
            out.put("area", str(a, "area").trim());
            if (a.has("fansCount") && !a.isNull("fansCount")) out.put("fans", a.opt("fansCount"));
            else if (a.has("fansSize") && !a.isNull("fansSize")) out.put("fans", a.opt("fansSize"));
            else out.put("fans", JSONObject.NULL);
            String desc = str(a, "briefDesc").trim();
            if (desc.isEmpty()) desc = str(a, "description").trim();
            out.put("description", desc);
            out.put("briefDesc", desc);
            out.put("foreignName", str(a, "trans").trim());
            JSONArray aliases = a.optJSONArray("alias");
            out.put("aliases", aliases == null ? new JSONArray() : aliases);
            JSONArray tags = a.optJSONArray("tags");
            out.put("tags", tags == null ? new JSONArray() : tags);
            out.put("songCount", a.optInt("musicSize", 0));
            out.put("albumCount", a.optInt("albumSize", 0));
            JSONArray hot = new JSONArray();
            JSONArray hs = data.optJSONArray("hotSongs");
            if (hs != null) {
                for (int i = 0; i < hs.length(); i++) {
                    JSONObject sg = hs.optJSONObject(i);
                    if (sg == null) continue;
                    JSONObject row = songRow(sg);
                    row.put("sourcePlatform", "netease");
                    row.put("platformArtistId", aid);
                    hot.put(row);
                }
            }
            out.put("hotSongs", hot);
            JSONObject caps = new JSONObject();
            caps.put("detail", true);
            caps.put("hot_songs", true);
            caps.put("all_songs", true);
            caps.put("albums", true);
            caps.put("album_songs", true);
            out.put("capabilities", caps);
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("加载网易云歌手资料失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistSongs(String artistId, int page, int size, String order) throws NeteaseException {
        String aid = artistId == null ? "" : artistId.trim();
        if (!isDigits(aid)) throw new NeteaseException("缺少有效的网易云歌手 ID");
        requireArtistLogin();
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 30 : size, 60));
        try {
            JSONObject params = new JSONObject();
            params.put("id", Long.parseLong(aid));
            params.put("offset", (p - 1) * n);
            params.put("limit", n);
            params.put("order", "time".equals(order) ? "time" : "hot");
            JSONObject data = post("/api/v1/artist/songs", params);
            checkCode(data, "加载网易云歌手歌曲失败");
            JSONArray list = data.optJSONArray("songs");
            JSONArray items = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject sg = list.optJSONObject(i);
                    if (sg == null) continue;
                    JSONObject row = songRow(sg);
                    row.put("sourcePlatform", "netease");
                    row.put("platformArtistId", aid);
                    items.put(row);
                }
            }
            int total = data.optInt("total", items.length());
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "netease");
            out.put("platformArtistId", aid);
            out.put("items", items);
            out.put("total", total);
            out.put("page", p);
            out.put("hasMore", items.length() > 0 && p * n < total);
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("加载网易云歌手歌曲失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistAlbums(String artistId, int page, int size) throws NeteaseException {
        String aid = artistId == null ? "" : artistId.trim();
        if (!isDigits(aid)) throw new NeteaseException("缺少有效的网易云歌手 ID");
        requireArtistLogin();
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 30 : size, 60));
        try {
            JSONObject params = new JSONObject();
            params.put("id", Long.parseLong(aid));
            params.put("offset", (p - 1) * n);
            params.put("limit", n);
            JSONObject data = post("/api/artist/albums/" + aid, params);
            checkCode(data, "加载网易云歌手专辑失败");
            JSONArray list = data.optJSONArray("hotAlbums");
            JSONArray items = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject a = list.optJSONObject(i);
                    if (a == null) continue;
                    String alid = str(a, "id").trim();
                    if (alid.isEmpty()) continue;
                    JSONObject o = new JSONObject();
                    o.put("platformAlbumId", alid);
                    String nm = str(a, "name").trim();
                    o.put("name", nm.isEmpty() ? "未知专辑" : nm);
                    String pic = str(a, "picUrl");
                    if (pic.startsWith("http://")) pic = "https://" + pic.substring(7);
                    o.put("cover", pic);
                    o.put("year", yearOfMs(a.optLong("publishTime", 0L)));
                    o.put("trackCount", a.optInt("size", 0));
                    o.put("sourcePlatform", "netease");
                    items.put(o);
                }
            }
            JSONObject artist = data.optJSONObject("artist");
            int total = artist == null ? items.length() : artist.optInt("albumSize", items.length());
            boolean more = data.optBoolean("more", false);
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "netease");
            out.put("platformArtistId", aid);
            out.put("items", items);
            out.put("total", total);
            out.put("page", p);
            out.put("hasMore", more || (items.length() > 0 && p * n < total));
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("加载网易云歌手专辑失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getAlbumSongs(String albumId, int page, int size) throws NeteaseException {
        String alid = albumId == null ? "" : albumId.trim();
        if (!isDigits(alid)) throw new NeteaseException("缺少有效的网易云专辑 ID");
        requireArtistLogin();
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 50 : size, 80));
        try {
            JSONObject data = post("/api/v1/album/" + alid, new JSONObject());
            checkCode(data, "加载网易云专辑歌曲失败");
            JSONArray list = data.optJSONArray("songs");
            JSONArray all = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject sg = list.optJSONObject(i);
                    if (sg == null) continue;
                    JSONObject row = songRow(sg);
                    row.put("sourcePlatform", "netease");
                    all.put(row);
                }
            }
            JSONArray items = new JSONArray();
            int start = (p - 1) * n;
            for (int i = start; i < all.length() && i < start + n; i++) items.put(all.opt(i));
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "netease");
            out.put("platformAlbumId", alid);
            out.put("items", items);
            out.put("total", all.length());
            out.put("page", p);
            out.put("hasMore", items.length() > 0 && start + items.length() < all.length());
            JSONObject a = data.optJSONObject("album");
            if (a != null) {
                JSONObject album = new JSONObject();
                album.put("platformAlbumId", alid);
                album.put("name", str(a, "name"));
                String pic = str(a, "picUrl");
                if (pic.startsWith("http://")) pic = "https://" + pic.substring(7);
                album.put("cover", pic);
                album.put("year", yearOfMs(a.optLong("publishTime", 0L)));
                album.put("sourcePlatform", "netease");
                out.put("album", album);
            }
            return out;
        } catch (NeteaseException e) {
            throw e;
        } catch (Exception e) {
            throw new NeteaseException("加载网易云专辑歌曲失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }
}
