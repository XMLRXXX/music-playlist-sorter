package com.xmlrxxx.musicsorter;

import android.content.Context;
import android.icu.text.Transliterator;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/**
 * QQ 音乐客户端（Android 对齐桌面端 v2.4.3 的登录、同步、歌单与喜欢管理能力）。
 * 使用 QQ 音乐 Android 客户端的 musicu.fcg 公共参数（ct=11 / cv=20090008）与 authst 鉴权，
 * 无需额外 QIMEI / 设备会话；登录由 QQ 二维码授权流程换取 musickey。
 */
public class QqClient {
    public static class QqException extends Exception {
        public final boolean expired;
        public final boolean cancelled;
        public QqException(String message) { this(message, false, false); }
        public QqException(String message, boolean expired) { this(message, expired, false); }
        private QqException(String message, boolean expired, boolean cancelled) {
            super(message);
            this.expired = expired;
            this.cancelled = cancelled;
        }
        public static QqException cancelled() { return new QqException("已停止", false, true); }
    }

    public interface Progress { void onProgress(String msg); }
    public interface CancelCheck { boolean isCancelled(); }

    private static final String API_URL = "https://u.y.qq.com/cgi-bin/musicu.fcg";
    private static final String UA_API = "QQMusic 20090008(android 13)";
    private static final String UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36";
    private static final String UA_QR = "Mozilla/5.0 (Linux; Android 13; M2012K11AC) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36";
    private static final String CRED_FILE = "qq_credential.json";
    private static final int PAGE_SIZE = 100;
    private static final int WRITE_BATCH = 50;
    private static final long WRITE_GAP_MS = 800L;
    private final Map<String, JSONObject> placeholderResolveCache = new HashMap<>();
    private String searchQimei36 = "";

    private final Context context;
    private final File credFile;

    private static class HttpResult {
        int status;
        byte[] bytes = new byte[0];
        String location = "";
        Map<String, String> cookies = new HashMap<>();
        String text() { return new String(bytes, StandardCharsets.UTF_8); }
    }

    public static class QrSession {
        public byte[] png;
        public String qrsig;
        public String content;
    }

    public static class QrPoll {
        public String status = "waiting"; // waiting / scanned / expired / refused / done
        public String message = "";
        public JSONObject account;
    }

    private static class CgiResp {
        int code;
        JSONObject data;
    }

    private static class SongTask {
        final String songId;
        final int songType;
        final String title;
        final String artist;
        SongTask(String songId, int songType, String title, String artist) {
            this.songId = songId;
            this.songType = songType;
            this.title = title == null ? "" : title;
            this.artist = artist == null ? "" : artist;
        }
    }

    private static class GroupTask {
        String schemeId = "";
        String category = "";
        String playlistId = "";
        String playlistName = "";
        String createName = "";
        String songlistId = "";
        boolean created = false;
        int failedCount = 0;
        int submitted = 0;
        int ok = 0;
        final List<SongTask> songs = new ArrayList<>();
        final JSONArray addedIds = new JSONArray();
    }

    public QqClient(Context context) {
        this.context = context.getApplicationContext();
        this.credFile = new File(this.context.getFilesDir(), CRED_FILE);
    }

    // ---------------- 凭证 ----------------
    private JSONObject loadCredential() {
        if (!credFile.exists()) return null;
        try {
            byte[] data = readFileBytes(credFile);
            JSONObject o = new JSONObject(new String(data, StandardCharsets.UTF_8));
            if (o.optLong("musicid", 0L) > 0L && !s(o, "musickey").isEmpty()) return o;
        } catch (Exception ignored) {}
        return null;
    }

    private JSONObject requireCredential() throws QqException {
        JSONObject c = loadCredential();
        if (c == null) throw new QqException("还没有登录 QQ 音乐，请先扫码登录");
        return c;
    }

    public boolean hasSession() {
        return loadCredential() != null;
    }

    public JSONObject getAccountJsonObject() {
        JSONObject c = loadCredential();
        JSONObject out = new JSONObject();
        try {
            if (c == null) {
                out.put("loggedIn", false);
                out.put("vip", false);
            } else {
                out.put("loggedIn", true);
                String uid = s(c, "musicid");
                out.put("userId", uid);
                out.put("nickname", "QQ 音乐账号 " + uid);
                out.put("vip", isVipCredential(c));
            }
        } catch (Exception ignored) {}
        return out;
    }

    public String getAccountJson() {
        return getAccountJsonObject().toString();
    }

    public void logout() {
        // 只清除本机会话，不等待远端接口；下次使用需要重新扫码登录
        clearCredential();
    }

    public void clearCredential() {
        try { if (credFile.exists()) credFile.delete(); } catch (Exception ignored) {}
    }

    private static boolean isVipCredential(JSONObject c) {
        if (c == null) return false;
        Object direct = c.opt("vip");
        if (direct instanceof Boolean) return ((Boolean) direct).booleanValue();
        Boolean detected = VipStatusParser.parseQqLegacyVip(c);
        return detected != null && detected.booleanValue();
    }

    public boolean isVip() {
        return isVipCredential(loadCredential());
    }

    private Boolean persistVipResult(JSONObject cred, Boolean v) {
        if (cred == null || v == null) return v;
        try {
            cred.put("vip", v.booleanValue());
            cred.put("vipCheckedAt", System.currentTimeMillis());
            saveCredential(cred);
        } catch (Exception ignored) {}
        return v;
    }

    /**
     * 后台刷新 QQ 音乐会员状态。
     * 优先请求官方会员接口 VipLogin.VipLoginInter / vip_login_base，解析绿钻、豪华绿钻、超级会员、
     * 付费音乐包等权益及其到期时间；接口不可用时再退到 GetUserInfo 的明确布尔字段。
     * 返回 true/false 为已知状态，null 表示本次未拿到（调用方保留上次状态）。
     */
    public Boolean refreshVip() {
        JSONObject cred = loadCredential();
        if (cred == null) return Boolean.FALSE;
        long now = System.currentTimeMillis();
        try {
            CgiResp resp = cgi("VipLogin.VipLoginInter", "vip_login_base", new JSONObject(), null, cred, false);
            Boolean v = VipStatusParser.parseQqVip(resp.data, now);
            if (v != null) return persistVipResult(cred, v);
        } catch (Exception ignored) {}
        try {
            CgiResp resp = cgi("music.UserInfo.userInfoServer", "GetUserInfo", new JSONObject(), null, cred, false);
            Boolean v = VipStatusParser.parseQqLegacyVip(resp.data);
            if (v != null) return persistVipResult(cred, v);
        } catch (Exception ignored) {}
        return null;
    }

    private void saveCredential(JSONObject credential) throws IOException {
        File dir = credFile.getParentFile();
        if (dir != null && !dir.exists()) dir.mkdirs();
        File tmp = new File(dir, CRED_FILE + ".tmp");
        byte[] data = credential.toString().getBytes(StandardCharsets.UTF_8);
        FileOutputStream out = null;
        try {
            out = new FileOutputStream(tmp);
            out.write(data);
            out.flush();
        } finally {
            try { if (out != null) out.close(); } catch (Exception ignored) {}
        }
        if (credFile.exists() && !credFile.delete()) {
            try { credFile.delete(); } catch (Exception ignored) {}
        }
        if (!tmp.renameTo(credFile)) {
            FileOutputStream out2 = null;
            try {
                out2 = new FileOutputStream(credFile);
                out2.write(data);
                out2.flush();
            } finally {
                try { if (out2 != null) out2.close(); } catch (Exception ignored) {}
            }
            try { tmp.delete(); } catch (Exception ignored) {}
        }
    }

    // ---------------- 工具 ----------------
    private static String s(JSONObject o, String key) {
        if (o == null) return "";
        Object v = o.opt(key);
        if (v == null || v == JSONObject.NULL) return "";
        if (v instanceof Number) {
            if (v instanceof Double || v instanceof Float) {
                double d = ((Number) v).doubleValue();
                if (d == Math.rint(d) && Math.abs(d) < 9.0e18) return String.valueOf((long) d);
            }
            return String.valueOf(v);
        }
        return String.valueOf(v);
    }

    private static int toInt(Object v, int def) {
        if (v == null || v == JSONObject.NULL) return def;
        if (v instanceof Number) return ((Number) v).intValue();
        try { return Integer.parseInt(String.valueOf(v).trim()); } catch (Exception e) { return def; }
    }

    private static long toLong(Object v, long def) {
        if (v == null || v == JSONObject.NULL) return def;
        if (v instanceof Number) return ((Number) v).longValue();
        try { return Long.parseLong(String.valueOf(v).trim()); } catch (Exception e) { return def; }
    }

    private static boolean isDigits(String s) {
        if (s == null || s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static String sha1Hex(String text) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-1");
            byte[] dig = md.digest(text.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : dig) sb.append(String.format("%02x", b & 0xff));
            return sb.toString();
        } catch (Exception e) {
            return "0000000000000000000000000000000000000000";
        }
    }

    private String deviceGuid() {
        try {
            String aid = Settings.Secure.getString(context.getContentResolver(), Settings.Secure.ANDROID_ID);
            if (aid == null || aid.isEmpty()) aid = "musicsorter-android";
            return sha1Hex(aid + "|musicsorter").substring(0, 32);
        } catch (Exception e) {
            return "0123456789abcdef0123456789abcdef";
        }
    }

    /** PHP hash33（腾讯 g_tk / ptqrtoken 算法）。 */
    private static long hash33(String s, long seed) {
        long h = seed;
        if (s == null) return h;
        for (int i = 0; i < s.length(); i++) {
            h = ((h << 5) + h + (int) s.charAt(i)) & 0x7FFFFFFFL;
        }
        return h;
    }

    private static String urlEncode(String v) {
        try { return URLEncoder.encode(v == null ? "" : v, "UTF-8"); } catch (Exception e) { return ""; }
    }

    private static String buildUrl(String base, Map<String, String> params) {
        if (params == null || params.isEmpty()) return base;
        StringBuilder sb = new StringBuilder(base);
        boolean first = base.indexOf('?') < 0;
        for (Map.Entry<String, String> en : params.entrySet()) {
            sb.append(first ? '?' : '&');
            first = false;
            sb.append(urlEncode(en.getKey())).append('=').append(urlEncode(en.getValue()));
        }
        return sb.toString();
    }

    private static String formEncode(Map<String, String> params) {
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, String> en : params.entrySet()) {
            if (sb.length() > 0) sb.append('&');
            sb.append(urlEncode(en.getKey())).append('=').append(urlEncode(en.getValue()));
        }
        return sb.toString();
    }

    private static byte[] readAll(InputStream in) throws IOException {
        if (in == null) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static byte[] readFileBytes(File f) throws IOException {
        InputStream in = new java.io.FileInputStream(f);
        try { return readAll(in); } finally { try { in.close(); } catch (Exception ignored) {} }
    }

    private HttpResult request(String method, String url, Map<String, String> headers, String body, boolean followRedirects) throws IOException {
        HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(25000);
        conn.setUseCaches(false);
        conn.setInstanceFollowRedirects(followRedirects);
        if (headers != null) {
            for (Map.Entry<String, String> en : headers.entrySet()) {
                if (en.getKey() != null && en.getValue() != null) conn.setRequestProperty(en.getKey(), en.getValue());
            }
        }
        if (body != null) {
            byte[] bs = body.getBytes(StandardCharsets.UTF_8);
            conn.setDoOutput(true);
            conn.setFixedLengthStreamingMode(bs.length);
            OutputStream out = conn.getOutputStream();
            try {
                out.write(bs);
                out.flush();
            } finally {
                try { out.close(); } catch (Exception ignored) {}
            }
        }
        HttpResult r = new HttpResult();
        try {
            r.status = conn.getResponseCode();
            String loc = conn.getHeaderField("Location");
            if (loc != null) r.location = loc;
            if (r.status >= 300 && r.status < 400) {
                // 重定向响应只读 Location / Set-Cookie，避免部分 Android 版本读取 3xx 输入流抛异常
                r.bytes = new byte[0];
            } else {
                InputStream in = r.status >= 400 ? conn.getErrorStream() : conn.getInputStream();
                r.bytes = readAll(in);
                if (in != null) try { in.close(); } catch (Exception ignored) {}
            }
            Map<String, List<String>> hf = conn.getHeaderFields();
            if (hf != null) {
                for (Map.Entry<String, List<String>> en : hf.entrySet()) {
                    if (en.getKey() == null || !"Set-Cookie".equalsIgnoreCase(en.getKey()) || en.getValue() == null) continue;
                    for (String line : en.getValue()) {
                        if (line == null) continue;
                        String[] parts = line.split(";");
                        if (parts.length == 0) continue;
                        String pair = parts[0].trim();
                        int eq = pair.indexOf('=');
                        if (eq <= 0) continue;
                        String name = pair.substring(0, eq).trim();
                        String val = pair.substring(eq + 1).trim();
                        if (name.isEmpty() || val.isEmpty()) continue;
                        boolean expired = false;
                        for (int i = 1; i < parts.length; i++) {
                            String attr = parts[i].trim();
                            if (attr.regionMatches(true, 0, "Max-Age=", 0, 8)) {
                                try { if (Long.parseLong(attr.substring(8).trim()) <= 0L) expired = true; } catch (Exception ignored) {}
                            } else if (attr.regionMatches(true, 0, "Expires=", 0, 8) && attr.contains("1970")) {
                                expired = true;
                            }
                        }
                        // QQ check_sig 会先下发 graph.qq.com 的 p_skey，再下发 qq.com 的过期删除 Cookie；
                        // 这里按名称扁平存储，跳过空值/删除项，避免把有效 p_skey 覆盖掉。
                        if (!expired) r.cookies.put(name, val);
                    }
                }
            }
        } finally {
            conn.disconnect();
        }
        return r;
    }

    private static Map<String, String> headers(String... kv) {
        Map<String, String> h = new LinkedHashMap<>();
        for (int i = 0; i + 1 < kv.length; i += 2) h.put(kv[i], kv[i + 1]);
        return h;
    }

    private static String cookieHeader(Map<String, String> cookies) {
        StringBuilder sb = new StringBuilder();
        if (cookies != null) {
            for (Map.Entry<String, String> en : cookies.entrySet()) {
                if (en.getKey() == null || en.getValue() == null) continue;
                if (sb.length() > 0) sb.append("; ");
                sb.append(en.getKey()).append('=').append(en.getValue());
            }
        }
        return sb.toString();
    }

    // ---------------- QQ 二维码登录 ----------------
    public QrSession createQr() throws QqException {
        try {
            // 与官方 H5 登录页 qrcode.get(1) 保持一致：type=1 直接返回 ptui_qrcode_CB({"qrcode":"http://txz.qq.com/p?k=..."})
            Map<String, String> params = new LinkedHashMap<>();
            params.put("s", "8");
            params.put("e", "0");
            params.put("appid", "716027609");
            params.put("type", "1");
            params.put("t", String.valueOf(Math.random()));
            params.put("u1", "https://graph.qq.com/oauth2.0/login_jump");
            params.put("daid", "383");
            params.put("pt_3rd_aid", "100497308");
            String url = buildUrl("https://ssl.ptlogin2.qq.com/ptqrshow", params);
            Map<String, String> h = headers("Referer", "https://xui.ptlogin2.qq.com/", "User-Agent", UA_QR, "Accept", "*/*");
            HttpResult r = request("GET", url, h, null, true);
            String qrsig = r.cookies.get("qrsig");
            if (qrsig == null || qrsig.isEmpty()) qrsig = r.cookies.get("QRSIG");
            String text = r.text();
            String content = "";
            if (text != null) {
                java.util.regex.Matcher m = java.util.regex.Pattern.compile("\"qrcode\"\\s*:\\s*\"([^\"]+)\"").matcher(text);
                if (m.find()) content = m.group(1).replace("\\/", "/").trim();
            }
            if (r.status != 200 || qrsig == null || qrsig.isEmpty() || content.isEmpty()) {
                throw new QqException("获取 QQ 登录请求失败，请稍后重试");
            }
            QrSession session = new QrSession();
            session.png = r.bytes;
            session.qrsig = qrsig;
            session.content = content;
            return session;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("获取 QQ 登录请求失败：" + (e.getMessage() == null ? "网络异常" : e.getMessage()));
        }
    }

    public QrPoll pollQr(String qrsig) throws QqException {
        QrPoll out = new QrPoll();
        try {
            Map<String, String> params = new LinkedHashMap<>();
            params.put("u1", "https://graph.qq.com/oauth2.0/login_jump");
            // 注意：ptqrtoken 的 hash33 初始值为 0（g_tk 才是 5381）
            params.put("ptqrtoken", String.valueOf(hash33(qrsig, 0)));
            params.put("ptredirect", "0");
            params.put("h", "1");
            params.put("t", "1");
            params.put("g", "1");
            params.put("from_ui", "1");
            params.put("ptlang", "2052");
            params.put("action", "0-0-" + (System.currentTimeMillis()));
            params.put("js_ver", "20102616");
            params.put("js_type", "1");
            params.put("pt_uistyle", "40");
            params.put("aid", "716027609");
            params.put("daid", "383");
            params.put("pt_3rd_aid", "100497308");
            params.put("has_onekey", "1");
            String url = buildUrl("https://ssl.ptlogin2.qq.com/ptqrlogin", params);
            Map<String, String> h = headers(
                    "Referer", "https://xui.ptlogin2.qq.com/",
                    "User-Agent", UA_WEB,
                    "Cookie", "qrsig=" + qrsig
            );
            HttpResult r = request("GET", url, h, null, true);
            String text = r.text();
            int lp = text.indexOf('(');
            int rp = text.lastIndexOf(')');
            if (lp < 0 || rp <= lp) throw new QqException("解析 QQ 扫码状态失败，请重试");
            String inner = text.substring(lp + 1, rp);
            List<String> args = new ArrayList<>();
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("'([^']*)'").matcher(inner);
            while (m.find()) args.add(m.group(1));
            if (args.isEmpty()) throw new QqException("解析 QQ 扫码状态失败，请重试");
            String code = args.get(0);
            if ("0".equals(code) || "405".equals(code)) {
                String url2 = args.size() > 2 ? args.get(2) : "";
                Uri uri = Uri.parse(url2);
                String ptsigx = uri.getQueryParameter("ptsigx");
                String uin = uri.getQueryParameter("uin");
                if (ptsigx == null || uin == null) throw new QqException("QQ 授权参数不完整，请重试");
                JSONObject account = authorizeQr(uin, ptsigx);
                out.status = "done";
                out.message = "登录成功";
                out.account = account;
                return out;
            } else if ("66".equals(code) || "408".equals(code)) {
                out.status = "waiting";
                out.message = "请用手机 QQ 或 QQ 音乐扫码";
            } else if ("67".equals(code) || "404".equals(code)) {
                out.status = "scanned";
                out.message = "已扫码，请在手机上确认登录";
            } else if ("65".equals(code) || "402".equals(code)) {
                out.status = "expired";
                out.message = "二维码已过期，正在刷新…";
            } else if ("68".equals(code) || "403".equals(code)) {
                out.status = "refused";
                out.message = "已取消登录";
            } else {
                out.status = "waiting";
                out.message = "等待扫码确认（" + code + "）";
            }
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("QQ 扫码状态查询失败：" + (e.getMessage() == null ? "网络异常" : e.getMessage()));
        }
    }

    private JSONObject authorizeQr(String uin, String sigx) throws Exception {
        // 1) check_sig 获取 p_skey
        Map<String, String> p1 = new LinkedHashMap<>();
        p1.put("uin", uin);
        p1.put("pttype", "1");
        p1.put("service", "ptqrlogin");
        p1.put("nodirect", "0");
        p1.put("ptsigx", sigx);
        p1.put("s_url", "https://graph.qq.com/oauth2.0/login_jump");
        p1.put("ptlang", "2052");
        p1.put("ptredirect", "100");
        p1.put("aid", "716027609");
        p1.put("daid", "383");
        p1.put("j_later", "0");
        p1.put("low_login_hour", "0");
        p1.put("regmaster", "0");
        p1.put("pt_login_type", "3");
        p1.put("pt_aid", "0");
        p1.put("pt_aaid", "16");
        p1.put("pt_light", "0");
        p1.put("pt_3rd_aid", "100497308");
        Map<String, String> h1 = headers("Referer", "https://xui.ptlogin2.qq.com/", "User-Agent", UA_WEB);
        HttpResult r1 = request("GET", buildUrl("https://ssl.ptlogin2.graph.qq.com/check_sig", p1), h1, null, false);
        String pSkey = r1.cookies.get("p_skey");
        if (pSkey == null || pSkey.isEmpty()) throw new QqException("QQ 授权失败：未获取到 p_skey");
        Map<String, String> cookies = new LinkedHashMap<>(r1.cookies);

        // 2) authorize 换取 code
        Map<String, String> form = new LinkedHashMap<>();
        form.put("response_type", "code");
        form.put("client_id", "100497308");
        form.put("redirect_uri", "https://y.qq.com/portal/wx_redirect.html?login_type=1&surl=https://y.qq.com/");
        form.put("scope", "get_user_info,get_app_friends");
        form.put("state", "state");
        form.put("switch", "");
        form.put("from_ptlogin", "1");
        form.put("src", "1");
        form.put("update_auth", "1");
        form.put("openapi", "1010_1030");
        form.put("g_tk", String.valueOf(hash33(pSkey, 5381)));
        form.put("auth_time", String.valueOf((System.currentTimeMillis() / 1000L) * 1000L));
        form.put("ui", UUID.randomUUID().toString());
        Map<String, String> h2 = headers(
                "Referer", "https://xui.ptlogin2.qq.com/",
                "User-Agent", UA_WEB,
                "Cookie", cookieHeader(cookies),
                "Content-Type", "application/x-www-form-urlencoded"
        );
        HttpResult r2 = request("POST", "https://graph.qq.com/oauth2.0/authorize", h2, formEncode(form), false);
        String location = r2.location == null ? "" : r2.location;
        String code = "";
        try { code = Uri.parse(location).getQueryParameter("code"); } catch (Exception ignored) {}
        if (code == null || code.isEmpty()) {
            java.util.regex.Matcher cm = java.util.regex.Pattern.compile("[?&]code=([^&#]+)").matcher(location);
            if (cm.find()) code = Uri.decode(cm.group(1));
        }
        if (code == null || code.isEmpty()) throw new QqException("QQ 授权失败：未获取到授权码，请重试");

        return loginWithAuthCode(code);
    }

    /** 用 QQ 互联 OAuth 授权码换取 QQ 音乐凭证（扫码与 H5 一键授权共用）。 */
    public JSONObject loginWithAuthCode(String code) throws QqException {
        try {
            if (code == null || code.trim().isEmpty()) throw new QqException("QQ 授权失败：未获取到授权码，请重试");
            JSONObject param = new JSONObject();
            param.put("code", code.trim());
            JSONObject overrideComm = new JSONObject();
            overrideComm.put("tmeLoginType", 2);
            CgiResp resp = cgi("QQConnectLogin.LoginServer", "QQLogin", param, overrideComm, null, true);
            if (resp.code != 0) throw loginError(resp.code, resp.data);
            if (resp.data == null) throw new QqException("QQ 音乐登录失败：返回数据为空");
            long musicid = toLong(resp.data.opt("musicid"), 0L);
            String musickey = s(resp.data, "musickey");
            if (musicid <= 0L || musickey.isEmpty()) throw new QqException("QQ 音乐登录失败：未获取到有效凭证");
            JSONObject saved = new JSONObject();
            saved.put("musicid", musicid);
            saved.put("musickey", musickey);
            saved.put("encryptUin", s(resp.data, "encryptUin"));
            saved.put("loginType", toInt(resp.data.opt("loginType"), 2));
            saved.put("savedAt", System.currentTimeMillis());
            Boolean loginVip = VipStatusParser.parseQqLegacyVip(resp.data);
            saved.put("vip", loginVip != null && loginVip.booleanValue());
            saveCredential(saved);
            return getAccountJsonObject();
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("QQ 音乐登录失败：" + (e.getMessage() == null ? "网络异常" : e.getMessage()));
        }
    }

    private QqException loginError(int code, JSONObject data) {
        String extra = data == null ? "" : s(data, "errMsg");
        if (extra.isEmpty() && data != null) extra = s(data, "errtip");
        if (extra.isEmpty() && data != null) extra = s(data, "msg");
        switch (code) {
            case 1000:
            case 104400:
            case 104401:
                return new QqException("QQ 授权已失效，请重新获取二维码", false);
            case 20261: return new QqException("QQ 登录参数错误，请重试");
            case 20271: return new QqException("QQ 验证码错误，请重试");
            case 20272: return new QqException("QQ 账号绑定异常，请稍后重试");
            case 20274: return new QqException("QQ 账号绑定缺失，请稍后重试");
            case 20277:
            case 20278: return new QqException("QQ 音乐账号受限，暂时无法登录");
            case 20279: return new QqException("QQ 音乐登录设备数量已达上限，请在手机 QQ 音乐的设备管理中移除旧设备后重试");
            case 20450: return new QqException("QQ 音乐账号已被封禁，无法登录");
            case 104604: return new QqException("操作过于频繁，请稍后再试");
            default:
                return new QqException("QQ 音乐登录失败（code " + code + "）" + (extra.isEmpty() ? "" : "：" + extra));
        }
    }

    // ---------------- musicu.fcg ----------------
    private JSONObject buildComm(JSONObject cred) throws Exception {
        JSONObject comm = new JSONObject();
        comm.put("ct", 11);
        comm.put("cv", "20090008");
        comm.put("v", "20090008");
        comm.put("chid", "10003505");
        comm.put("tmeAppID", "qqmusic");
        comm.put("tmeLoginType", cred == null ? "2" : String.valueOf(toInt(cred.opt("loginType"), 2)));
        comm.put("traceid", "10002_" + (cred == null ? "0" : s(cred, "musicid")) + "_" + (System.currentTimeMillis() / 1000L));
        comm.put("QIMEI36", "");
        String guid = deviceGuid();
        comm.put("OpenUDID", guid);
        comm.put("udid", guid);
        comm.put("OpenUDID2", guid);
        comm.put("aid", guid);
        comm.put("os_ver", Build.VERSION.RELEASE == null ? "13" : Build.VERSION.RELEASE);
        comm.put("phonetype", Build.MODEL == null || Build.MODEL.isEmpty() ? "Android" : Build.MODEL);
        if (cred != null) {
            comm.put("qq", s(cred, "musicid"));
            comm.put("authst", s(cred, "musickey"));
        }
        return comm;
    }

    private CgiResp cgi(String module, String method, JSONObject param, JSONObject overrideComm, JSONObject cred, boolean allowLoginErrors) throws QqException {
        try {
            JSONObject comm = buildComm(cred);
            if (overrideComm != null) {
                java.util.Iterator<String> it = overrideComm.keys();
                while (it.hasNext()) {
                    String k = it.next();
                    comm.put(k, overrideComm.opt(k));
                }
            }
            JSONObject req0 = new JSONObject();
            req0.put("module", module);
            req0.put("method", method);
            req0.put("param", param == null ? new JSONObject() : param);
            JSONObject body = new JSONObject();
            body.put("comm", comm);
            body.put("req_0", req0);
            Map<String, String> h = headers("User-Agent", UA_API, "Referer", "https://y.qq.com/", "Content-Type", "application/json; charset=utf-8");
            HttpResult r = request("POST", API_URL, h, body.toString(), true);
            if (r.status < 200 || r.status >= 300) throw new QqException("QQ 音乐服务暂时不可用（HTTP " + r.status + "）");
            JSONObject root = new JSONObject(r.text());
            JSONObject r0 = root.optJSONObject("req_0");
            CgiResp out = new CgiResp();
            if (r0 == null) {
                out.code = toInt(root.opt("code"), -1);
                out.data = root.optJSONObject("data");
            } else {
                out.code = toInt(r0.opt("code"), 0);
                out.data = r0.optJSONObject("data");
            }
            if (out.code != 0) {
                if (allowLoginErrors) throw loginError(out.code, out.data);
                throw apiError(out.code, out.data, cred != null);
            }
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("QQ 音乐网络请求失败：" + (e.getMessage() == null ? "请检查网络后重试" : e.getMessage()));
        }
    }

    private QqException apiError(int code, JSONObject data, boolean withAuth) {
        String msg = data == null ? "" : s(data, "msg");
        if (msg.isEmpty() && data != null) msg = s(data, "errMsg");
        if (msg.isEmpty() && data != null) msg = s(data, "message");
        switch (code) {
            case 1000:
            case 104400:
            case 104401:
                return new QqException("QQ 音乐登录会话已失效，请重新扫码登录", true);
            case 2001:
            case 104604:
                return new QqException("操作过于频繁，请稍后再试");
            case 20277:
            case 20278:
            case 20450:
                return new QqException("QQ 音乐账号受限，暂时无法操作");
            case 80092:
                return new QqException("QQ 音乐拒绝了本次歌曲操作（歌曲可能不可用或受版权限制）");
            default:
                return new QqException("QQ 音乐接口返回失败（code " + code + "）" + (msg.isEmpty() ? "" : "：" + msg));
        }
    }

    private void checkDataCode(CgiResp resp) throws QqException {
        if (resp.data != null) {
            int dc = toInt(resp.data.opt("code"), 0);
            if (dc != 0) throw apiError(dc, resp.data, true);
        }
    }

    // ---------------- 歌曲与歌单 ----------------
    private static int writeSongType(int readType) {
        if (readType == 0 || readType == 1) return 0;
        if (readType == 5 || readType == 111 || readType == 112 || readType == 113) return readType;
        return 1;
    }

    private static JSONObject songRow(JSONObject song) throws Exception {
        JSONObject row = new JSONObject();
        String id = s(song, "id");
        row.put("songId", id);
        String title = s(song, "name");
        if (title.isEmpty()) title = s(song, "title");
        row.put("title", title);
        JSONArray singers = song.optJSONArray("singer");
        List<String> names = new ArrayList<>();
        if (singers != null) {
            for (int i = 0; i < singers.length(); i++) {
                JSONObject a = singers.optJSONObject(i);
                if (a == null) continue;
                String n = s(a, "name");
                if (!n.isEmpty()) names.add(n);
            }
        }
        StringBuilder artist = new StringBuilder();
        for (int i = 0; i < names.size(); i++) {
            if (i > 0) artist.append(" / ");
            artist.append(names.get(i));
        }
        row.put("artist", artist.length() == 0 ? "未知歌手" : artist.toString());
        JSONObject album = song.optJSONObject("album");
        row.put("album", album == null ? "" : s(album, "name"));
        row.put("albumMid", album == null ? "" : s(album, "mid"));
        JSONObject pay = song.optJSONObject("pay");
        boolean vip = pay != null && (toInt(pay.opt("pay_play"), 0) > 0 || toInt(pay.opt("pay_month"), 0) > 0);
        row.put("vip", vip);
        String pub = s(song, "time_public");
        String year = "";
        if (pub.length() >= 4) {
            String first4 = pub.substring(0, 4);
            if (first4.matches("\\d{4}")) year = first4;
        }
        row.put("year", year);
        int type = toInt(song.opt("type"), toInt(song.opt("songtype"), 0));
        row.put("songType", type);
        row.put("mid", s(song, "mid"));
        return row;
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

    private static String httpsify(String u) {
        if (u == null) return "";
        u = u.trim();
        if (u.startsWith("http://")) return "https://" + u.substring(7);
        return u;
    }

    private String fetchCdnBase(JSONObject cred, String guid) {
        try {
            JSONObject p = new JSONObject();
            p.put("guid", guid);
            p.put("uid", "0");
            p.put("use_new_domain", 1);
            p.put("use_ipv6", 1);
            CgiResp cr = cgi("music.audioCdnDispatch.cdnDispatch", "GetCdnDispatch", p, null, cred, false);
            if (cr.data != null) {
                JSONArray sip = cr.data.optJSONArray("sip");
                if (sip != null) {
                    for (int i = 0; i < sip.length(); i++) {
                        String v = sip.optString(i, "");
                        if (v.startsWith("https://")) return v.endsWith("/") ? v : v + "/";
                    }
                    for (int i = 0; i < sip.length(); i++) {
                        String v = httpsify(sip.optString(i, ""));
                        if (v.startsWith("https://")) return v.endsWith("/") ? v : v + "/";
                    }
                }
            }
        } catch (Exception ignored) {}
        return "https://isure.stream.qqmusic.qq.com/";
    }

    /** 全屏播放器：获取 QQ 音乐封面、专辑名与 LRC 歌词（Base64 解码；字段失败不影响播放）。 */
    public JSONObject getTrackMeta(String songId, String mid, int songType) throws QqException {
        JSONObject out = new JSONObject();
        try {
            out.put("ok", false);
            out.put("cover", "");
            out.put("lyric", "");
            out.put("wordLyric", "");
            out.put("album", "");
            JSONObject cred = requireCredential();
            String sid = songId == null ? "" : songId.trim();
            String rowMid = mid == null ? "" : mid.trim();
            JSONObject track = null;
            try {
                JSONObject param = new JSONObject();
                param.put("ctx", 0);
                param.put("client", 1);
                param.put("types", new JSONArray().put(songType > 0 ? songType : 0));
                param.put("modify_stamp", new JSONArray().put(0));
                if (sid.matches("\\d+")) param.put("ids", new JSONArray().put(Long.parseLong(sid)));
                else if (!rowMid.isEmpty()) param.put("mids", new JSONArray().put(rowMid));
                else return out;
                CgiResp tr = cgi("music.trackInfo.UniformRuleCtrl", "CgiGetTrackInfo", param, null, cred, false);
                if (tr.data != null) {
                    JSONArray tracks = tr.data.optJSONArray("tracks");
                    if (tracks != null && tracks.length() > 0) track = tracks.optJSONObject(0);
                }
            } catch (QqException e) {
                if (e.expired) throw e;
            }
            out.put("ok", true);
            if (track == null) return out;

            JSONObject album = track.optJSONObject("album");
            if (album != null) {
                String albumName = s(album, "name").trim();
                String albumMid = s(album, "mid").trim();
                if (albumMid.isEmpty()) albumMid = s(album, "pmid").trim();
                if (!albumName.isEmpty()) out.put("album", albumName);
                if (!albumMid.isEmpty()) {
                    out.put("cover", "https://y.gtimg.cn/music/photo_new/T002R500x500M000" + albumMid + ".jpg");
                }
            }

            String trackMid = s(track, "mid").trim();
            if (trackMid.isEmpty()) trackMid = rowMid;
            if (trackMid.isEmpty()) return out;
            long songNum = track.optLong("id", 0L);
            if (songNum <= 0 && sid.matches("\\d+")) songNum = Long.parseLong(sid);
            int stype = songType;
            int tt = toInt(track.opt("type"), stype);
            if (tt > 0) stype = tt;
            try {
                JSONObject lp = new JSONObject();
                lp.put("songMID", trackMid);
                lp.put("songID", songNum);
                lp.put("songType", stype);
                lp.put("format", 1);
                lp.put("inCharset", "utf8");
                lp.put("outCharset", "utf-8");
                CgiResp lr = cgi("music.musichallSong.PlayLyricInfo", "GetPlayLyricInfo", lp, null, cred, false);
                if (lr.data != null) {
                    String lyric = s(lr.data, "lyric").trim();
                    if (!lyric.isEmpty()) {
                        String decoded = lyric;
                        if (lyric.indexOf('[') < 0) {
                            try {
                                byte[] raw = Base64.decode(lyric, Base64.DEFAULT);
                                decoded = new String(raw, StandardCharsets.UTF_8);
                            } catch (Exception ignored) {}
                        }
                        if (decoded != null && !decoded.trim().isEmpty()) out.put("lyric", decoded);
                    }
                }
            } catch (QqException e) {
                if (e.expired) throw e;
            }
            // 逐字歌词：同一 CGI 以 crypt=1&qrc=1 请求，返回十六进制 3DES+zlib 密文。
            // 部分歌曲无逐字版权/制作，此时 wordLyric 保持为空，由前端自动回落逐行 LRC。
            try {
                JSONObject qp = new JSONObject();
                qp.put("crypt", 1);
                qp.put("lrc_t", 0);
                qp.put("qrc", 1);
                qp.put("qrc_t", 0);
                qp.put("roma", 0);
                qp.put("roma_t", 0);
                qp.put("trans", 0);
                qp.put("trans_t", 0);
                qp.put("needSingingAnnotations", false);
                qp.put("type", stype);
                qp.put("songMid", trackMid);
                if (songNum > 0) qp.put("songId", songNum);
                qp.put("songMID", trackMid);
                qp.put("songID", songNum);
                qp.put("songType", stype);
                qp.put("format", 1);
                qp.put("inCharset", "utf8");
                qp.put("outCharset", "utf-8");
                CgiResp qr = cgi("music.musichallSong.PlayLyricInfo", "GetPlayLyricInfo", qp, null, cred, false);
                if (qr.data != null) {
                    String qraw = s(qr.data, "lyric").trim();
                    if (qraw.isEmpty()) qraw = s(qr.data, "qrc").trim();
                    if (!qraw.isEmpty()) {
                        String decodedQrc = qraw;
                        if (qraw.indexOf('<') < 0 && qraw.indexOf('[') < 0) {
                            decodedQrc = QrcDecoder.decrypt(qraw);
                        }
                        if (decodedQrc != null && decodedQrc.indexOf("LyricContent") >= 0) {
                            out.put("wordLyric", decodedQrc);
                        }
                    }
                }
            } catch (QqException e) {
                if (e.expired) throw e;
            } catch (Exception ignored) {}
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("加载 QQ 音乐歌曲信息失败：" + (e.getMessage() == null ? "请检查网络后重试" : e.getMessage()));
        }
    }

    public JSONObject getPlaybackUrl(String songId, String mid, int songType) throws QqException {
        return getPlaybackUrl(songId, mid, songType, "standard");
    }

    public JSONObject getPlaybackUrl(String songId, String mid, int songType, String quality) throws QqException {
        try {
            JSONObject cred = requireCredential();
            String sid = songId == null ? "" : songId.trim();
            String rowMid = mid == null ? "" : mid.trim();
            JSONObject track = null;
            String detailErr = "";
            try {
                JSONObject param = new JSONObject();
                param.put("ctx", 0);
                param.put("client", 1);
                param.put("types", new JSONArray().put(songType > 0 ? songType : 0));
                param.put("modify_stamp", new JSONArray().put(0));
                if (sid.matches("\\d+")) param.put("ids", new JSONArray().put(Long.parseLong(sid)));
                else if (!rowMid.isEmpty()) param.put("mids", new JSONArray().put(rowMid));
                else return playFail("missing_id", "这首歌缺少 QQ 音乐歌曲 ID，无法播放", false);
                CgiResp tr = cgi("music.trackInfo.UniformRuleCtrl", "CgiGetTrackInfo", param, null, cred, false);
                if (tr.data != null) {
                    JSONArray tracks = tr.data.optJSONArray("tracks");
                    if (tracks != null && tracks.length() > 0) track = tracks.optJSONObject(0);
                }
            } catch (QqException e) {
                if (e.expired) throw e;
                detailErr = e.getMessage() == null ? "" : e.getMessage();
            }

            String trackMid = track != null ? s(track, "mid") : "";
            if (trackMid.isEmpty()) trackMid = rowMid;
            if (trackMid.isEmpty()) {
                if (track == null) return playFail("no_copyright", "QQ 音乐无版权或已下架，暂时无法播放", false);
                return playFail("missing_id", "这首歌缺少 QQ 音乐 mid，无法获取播放地址", false);
            }
            String mediaMid = trackMid;
            int stype = songType;
            if (track != null) {
                JSONObject file = track.optJSONObject("file");
                if (file != null) {
                    String mm = s(file, "media_mid");
                    if (!mm.isEmpty()) mediaMid = mm;
                }
                int tt = toInt(track.opt("type"), stype);
                if (tt > 0) stype = tt;
            }
            int status = track != null ? toInt(track.opt("status"), 0) : 0;
            JSONObject pay = track != null ? track.optJSONObject("pay") : null;
            boolean paid = pay != null && (toInt(pay.opt("pay_play"), 0) > 0
                    || toInt(pay.opt("pay_month"), 0) > 0 || toInt(pay.opt("price_track"), 0) > 0);

            String requested = normalizeQuality(quality);
            String[][] candidates;
            if ("sq".equals(requested)) {
                candidates = new String[][]{
                        {"SQ", "sq", "F000", ".flac"},
                        {"HQ", "hq", "M800", ".mp3"},
                        {"标准", "standard", "M500", ".mp3"}
                };
            } else if ("hq".equals(requested)) {
                candidates = new String[][]{
                        {"HQ", "hq", "M800", ".mp3"},
                        {"标准", "standard", "M500", ".mp3"}
                };
            } else {
                candidates = new String[][]{{"标准", "standard", "M500", ".mp3"}};
            }

            String guid = deviceGuid();
            int lastResult = 0;
            String lastErr = "";
            for (String[] cand : candidates) {
                String label = cand[0];
                String level = cand[1];
                String filename = cand[2] + mediaMid + cand[3];
                String purl = "";
                String returnedName = "";
                int result = 0;
                try {
                    JSONObject vp = new JSONObject();
                    vp.put("uin", s(cred, "musicid"));
                    vp.put("filename", new JSONArray().put(filename));
                    vp.put("guid", guid);
                    vp.put("songmid", new JSONArray().put(trackMid));
                    vp.put("songtype", new JSONArray().put(stype));
                    vp.put("ctx", 0);
                    CgiResp vr = cgi("music.vkey.GetVkey", "UrlGetVkey", vp, null, cred, false);
                    if (vr.data != null) {
                        JSONArray mi = vr.data.optJSONArray("midurlinfo");
                        if (mi != null && mi.length() > 0) {
                            JSONObject info = mi.optJSONObject(0);
                            if (info != null) {
                                purl = s(info, "purl");
                                result = toInt(info.opt("result"), 0);
                                returnedName = s(info, "filename");
                            }
                        }
                    }
                } catch (QqException e) {
                    if (e.expired) throw e;
                    lastErr = e.getMessage() == null ? "" : e.getMessage();
                    lastResult = 0;
                    continue;
                }
                if (!purl.isEmpty()) {
                    String base = fetchCdnBase(cred, guid);
                    String url = purl.startsWith("http") ? httpsify(purl)
                            : base + (purl.startsWith("/") ? purl.substring(1) : purl);
                    String checkName = returnedName.isEmpty() ? filename : returnedName;
                    boolean trial = checkName.toUpperCase().startsWith("RS02");
                    JSONObject out = new JSONObject();
                    out.put("ok", true);
                    out.put("url", httpsify(url));
                    out.put("trial", trial);
                    out.put("vipRequired", paid);
                    out.put("quality", label);
                    out.put("qualityLevel", level);
                    out.put("requestedQuality", requested);
                    out.put("message", trial ? "当前账号无会员，仅播放试听片段" : "");
                    return out;
                }
                lastResult = result;
                lastErr = "";
            }

            if (lastResult == 0 && !lastErr.isEmpty()) {
                return playFail("network", "获取 QQ 音乐播放地址失败：" + lastErr, true);
            }
            if (lastResult == 104013) return playFail("device", "QQ 音乐限制了当前设备播放这首歌，请稍后重试", true);
            if (paid) return playFail("vip", "QQ 音乐有版权，但当前账号无会员，需会员播放", false);
            if (lastResult == 104004) return playFail("network", "QQ 音乐暂时没有返回播放地址（VKey 获取失败），请稍后重试", true);
            if (track == null) {
                if (!detailErr.isEmpty() && lastResult == 104003) return playFail("ambiguous", "QQ 音乐未返回播放地址：可能是当前账号无会员，或歌曲受版权限制", true);
                if (!detailErr.isEmpty()) return playFail("network", "获取 QQ 音乐播放地址失败：" + detailErr, true);
                return playFail("no_copyright", "QQ 音乐无版权或已下架，暂时无法播放", false);
            }
            if (status == 1) return playFail("no_copyright", "QQ 音乐已下架这首歌，暂时无法播放", false);
            if (status == 3) return playFail("no_copyright", "QQ 音乐无版权或歌曲受地区限制，暂时无法播放", false);
            return playFail("no_copyright", "QQ 音乐无版权或受版权限制，暂时无法播放", false);
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("获取 QQ 音乐播放地址失败：" + (e.getMessage() == null ? "请检查网络后重试" : e.getMessage()));
        }
    }

    private static String normalizeQuality(String quality) {
        String q = quality == null ? "" : quality.trim().toLowerCase();
        if ("sq".equals(q) || "lossless".equals(q) || "flac".equals(q) || "hires".equals(q)) return "sq";
        if ("hq".equals(q) || "high".equals(q) || "exhigh".equals(q) || "higher".equals(q) || "320".equals(q) || "320k".equals(q)) return "hq";
        return "standard";
    }

    private static JSONObject playlistMetaFromSummary(JSONObject p) throws Exception {
        JSONObject o = new JSONObject();
        String dirId = s(p, "dirId");
        if (dirId.isEmpty()) dirId = s(p, "dirid");
        if (dirId.isEmpty()) dirId = s(p, "id");
        String tid = s(p, "tid");
        if (tid.isEmpty()) tid = s(p, "id");
        if (tid.isEmpty()) tid = dirId;
        String name = s(p, "dirName");
        if (name.isEmpty()) name = s(p, "title");
        if (name.isEmpty()) name = s(p, "dissname");
        if (name.isEmpty()) name = s(p, "name");
        o.put("id", dirId);
        o.put("songlistId", tid);
        o.put("name", name);
        o.put("count", toInt(p.opt("songNum"), toInt(p.opt("songnum"), toInt(p.opt("song_cnt"), 0))));
        return o;
    }

    private static class DissPage {
        JSONArray songs = new JSONArray();
        int hasMore = 0;
        long total = 0L;
        String title = "";
        int dataCode = 0;
        String dataMsg = "";
    }

    private DissPage fetchDissPage(String playId, String dirId, long begin, int num, String encHostUin, JSONObject cred) throws Exception {
        JSONObject param = new JSONObject();
        if (isDigits(playId)) param.put("disstid", Long.parseLong(playId));
        else param.put("disstid", 0L);
        if (isDigits(dirId)) param.put("dirid", Long.parseLong(dirId));
        else param.put("dirid", 0L);
        param.put("tag", true);
        param.put("song_begin", begin);
        param.put("song_num", num);
        param.put("userinfo", true);
        param.put("orderlist", true);
        if (encHostUin != null && !encHostUin.isEmpty()) param.put("enc_host_uin", encHostUin);
        CgiResp resp = cgi("music.srfDissInfo.DissInfo", "CgiGetDiss", param, null, cred, false);
        DissPage page = new DissPage();
        if (resp.data == null) return page;
        page.dataCode = toInt(resp.data.opt("code"), 0);
        page.dataMsg = s(resp.data, "msg");
        if (page.dataCode != 0) return page;
        JSONArray songs = resp.data.optJSONArray("songlist");
        if (songs != null) page.songs = songs;
        page.hasMore = toInt(resp.data.opt("hasmore"), 0);
        page.total = toLong(resp.data.opt("total_song_num"), 0L);
        JSONObject dirinfo = resp.data.optJSONObject("dirinfo");
        if (dirinfo != null) {
            page.title = s(dirinfo, "title");
            if (page.title.isEmpty()) page.title = s(dirinfo, "dirName");
            if (page.title.isEmpty()) page.title = s(dirinfo, "name");
        }
        return page;
    }

    private static void checkCancel(CancelCheck cancel) throws QqException {
        if (cancel != null && cancel.isCancelled()) throw QqException.cancelled();
    }

    private static void sleepCancellable(long ms, CancelCheck cancel) throws QqException {
        long end = System.currentTimeMillis() + ms;
        while (System.currentTimeMillis() < end) {
            checkCancel(cancel);
            long remain = end - System.currentTimeMillis();
            if (remain <= 0) break;
            try { Thread.sleep(Math.min(150L, remain)); } catch (InterruptedException e) { Thread.currentThread().interrupt(); throw QqException.cancelled(); }
        }
        checkCancel(cancel);
    }

    private static void jitterSleep(long baseMs, CancelCheck cancel) throws QqException {
        double factor = 0.85 + Math.random() * 0.3;
        sleepCancellable(Math.round(baseMs * factor), cancel);
    }

    // ---------------- QQ 旧版占位歌曲恢复（v0.5.19） ----------------
    // QQ「我喜欢」等旧数据里会保留 type=5 / mid 为空的旧版占位记录，但同名歌曲
    // 往往已用新的 songId 重新上架。这里用歌名+歌手搜索 QQ 当前曲库，严格校验
    // 歌名和歌手后替换为新版本，避免把仍有版权的歌曲误标成「QQ 已失效」。

    private String searchQimei36() {
        if (searchQimei36 == null || searchQimei36.isEmpty()) {
            searchQimei36 = sha1Hex(deviceGuid() + "|musicsorter-search").substring(0, 36);
        }
        return searchQimei36;
    }

    private JSONArray searchRemapCandidates(String query, JSONObject cred) throws QqException {
        try {
            JSONObject param = new JSONObject();
            param.put("searchid", String.valueOf(System.currentTimeMillis()) + String.valueOf(1000 + (int) (Math.random() * 9000)));
            param.put("query", query);
            param.put("search_type", 0);
            param.put("num_per_page", 6);
            param.put("page_num", 1);
            param.put("highlight", 1);
            param.put("grp", 1);
            param.put("selectors", new JSONObject());
            param.put("vec_selectors", new JSONArray());
            // QQ 搜索接口要求非空 QIMEI36；普通同步接口不强制，所以只在搜索请求中覆盖。
            JSONObject overrideComm = new JSONObject();
            overrideComm.put("QIMEI36", searchQimei36());
            CgiResp resp = cgi("music.search.SearchCgiService", "DoSearchForQQMusicMobile", param, overrideComm, cred, false);
            if (resp.data == null) return new JSONArray();
            if (toInt(resp.data.opt("code"), 0) != 0) return new JSONArray();
            JSONObject body = resp.data.optJSONObject("body");
            JSONArray list = body == null ? null : body.optJSONArray("item_song");
            return list == null ? new JSONArray() : list;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("搜索 QQ 旧版歌曲失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    private static String unifyMatchText(String v) {
        if (v == null) return "";
        String t;
        try {
            t = Normalizer.normalize(v, Normalizer.Form.NFKC);
        } catch (Exception e) {
            t = v;
        }
        try {
            t = Transliterator.getInstance("Traditional-Simplified").transliterate(t);
        } catch (Throwable ignored) {}
        return t.toLowerCase(Locale.ROOT);
    }

    private static String stripAnnotationBrackets(String v) {
        if (v == null) return "";
        return v.replaceAll("[（(【\\[「『].*?[）)】\\]」』]", " ");
    }

    private static String stripLeadingTrackNo(String v) {
        if (v == null) return "";
        return v.replaceFirst("^\\s*\\d+\\s*[.、．\\-]\\s*", "");
    }

    private static String normalizeForMatch(String v) {
        if (v == null) return "";
        String u = stripLeadingTrackNo(unifyMatchText(v));
        return u.replaceAll("[\\s\\p{Punct}·•・，。！？、；“”‘’《》〈〉「」『』【】（）]", "");
    }

    private static String coreTitleForMatch(String v) {
        if (v == null) return "";
        String u = stripLeadingTrackNo(stripAnnotationBrackets(unifyMatchText(v)));
        return u.replaceAll("[\\s\\p{Punct}·•・，。！？、；“”‘’《》〈〉「」『』【】（）]", "");
    }

    private static String cleanQueryTitle(String v) {
        if (v == null) return "";
        return stripLeadingTrackNo(stripAnnotationBrackets(unifyMatchText(v))).trim();
    }

    private static String cleanQueryArtist(String v) {
        if (v == null) return "";
        String a = stripAnnotationBrackets(unifyMatchText(v)).trim();
        if ("未知歌手".equals(a)) return "";
        return a;
    }

    private static List<String> artistTokens(String artist) {
        List<String> out = new ArrayList<>();
        String a = stripAnnotationBrackets(unifyMatchText(artist));
        String[] parts = a.split("[/、,&，；;]|\\bfeat\\.?\\b");
        for (String p : parts) {
            String n = normalizeForMatch(p);
            if (!n.isEmpty()) out.add(n);
        }
        return out;
    }

    private static int editDistance(String a, String b) {
        if (a == null) a = "";
        if (b == null) b = "";
        int n = a.length();
        int m = b.length();
        int[] prev = new int[m + 1];
        int[] cur = new int[m + 1];
        for (int j = 0; j <= m; j++) prev[j] = j;
        for (int i = 1; i <= n; i++) {
            cur[0] = i;
            for (int j = 1; j <= m; j++) {
                int cost = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
                cur[j] = Math.min(Math.min(cur[j - 1] + 1, prev[j] + 1), prev[j - 1] + cost);
            }
            int[] tmp = prev;
            prev = cur;
            cur = tmp;
        }
        return prev[m];
    }

    private static double textSimilarity(String a, String b) {
        if (a == null) a = "";
        if (b == null) b = "";
        if (a.isEmpty() && b.isEmpty()) return 1.0;
        if (a.isEmpty() || b.isEmpty()) return 0.0;
        int max = Math.max(a.length(), b.length());
        return 1.0 - ((double) editDistance(a, b) / (double) max);
    }

    private static boolean artistMatches(String targetArtist, String candidateArtist) {
        String a = normalizeForMatch(stripAnnotationBrackets(unifyMatchText(targetArtist)));
        String b = normalizeForMatch(stripAnnotationBrackets(unifyMatchText(candidateArtist)));
        if (a.isEmpty() || b.isEmpty()) return false;
        if (a.contains(b) || b.contains(a)) return true;
        if (textSimilarity(a, b) >= 0.6) return true;
        List<String> ta = artistTokens(targetArtist);
        List<String> ca = artistTokens(candidateArtist);
        for (String x : ta) {
            if (x.length() < 2) continue;
            for (String y : ca) {
                if (y.length() < 2) continue;
                if (x.contains(y) || y.contains(x) || textSimilarity(x, y) >= 0.75) return true;
            }
        }
        return false;
    }

    private static double titleSimilarity(String targetTitle, String candidateTitle) {
        String n1 = normalizeForMatch(targetTitle);
        String n2 = normalizeForMatch(candidateTitle);
        String c1 = coreTitleForMatch(targetTitle);
        String c2 = coreTitleForMatch(candidateTitle);
        double sim = Math.max(textSimilarity(n1, n2), textSimilarity(c1, c2));
        if (n1.equals(n2) || c1.equals(c2)) sim = 1.0;
        else if ((n1.length() > 0 && n2.length() > 0 && (n1.startsWith(n2) || n2.startsWith(n1)) && Math.abs(n1.length() - n2.length()) <= 4)
                || (c1.length() > 0 && c2.length() > 0 && (c1.startsWith(c2) || c2.startsWith(c1)) && Math.abs(c1.length() - c2.length()) <= 4)) {
            sim = Math.max(sim, 0.86);
        }
        if (sim < 0.75) {
            int minLen = Math.min(n1.length(), n2.length());
            int maxLen = Math.max(n1.length(), n2.length());
            if (minLen > 0 && minLen <= 2 && maxLen <= 3 && editDistance(n1, n2) <= 1) sim = 0.8;
        }
        return sim;
    }

    private JSONObject resolvePlaceholderCandidate(JSONObject row, JSONObject cred, CancelCheck cancel) throws QqException {
        String title = s(row, "title").trim();
        String artist = s(row, "artist").trim();
        if (title.isEmpty()) return null;
        String cacheKey = title + "\u0001" + artist;
        if (placeholderResolveCache.containsKey(cacheKey)) {
            JSONObject cached = placeholderResolveCache.get(cacheKey);
            if (cached == null) return null;
            try { return new JSONObject(cached.toString()); } catch (Exception e) { return cached; }
        }
        JSONObject result = null;
        Set<String> tried = new HashSet<>();
        List<String> queries = new ArrayList<>();
        queries.add((title + " " + artist).trim());
        String cleanArtist = cleanQueryArtist(artist);
        String cleanTitle = cleanQueryTitle(title);
        if (!cleanArtist.isEmpty() && !cleanArtist.equals(artist)) queries.add((title + " " + cleanArtist).trim());
        if (!cleanTitle.isEmpty() && !cleanTitle.equalsIgnoreCase(title)) {
            queries.add((cleanTitle + " " + artist).trim());
            if (!cleanArtist.isEmpty()) queries.add((cleanTitle + " " + cleanArtist).trim());
        }
        for (String q : queries) {
            checkCancel(cancel);
            if (q.isEmpty() || !tried.add(q)) continue;
            JSONArray songs;
            try {
                songs = searchRemapCandidates(q, cred);
            } catch (QqException e) {
                if (e.cancelled || e.expired) throw e;
                continue;
            }
            JSONObject best = null;
            double bestScore = -1.0;
            for (int i = 0; i < songs.length(); i++) {
                JSONObject song = songs.optJSONObject(i);
                if (song == null) continue;
                JSONObject cand;
                try {
                    cand = songRow(song);
                } catch (Exception e) {
                    continue;
                }
                String candId = s(cand, "songId");
                String candMid = s(cand, "mid");
                int candType = toInt(cand.opt("songType"), 0);
                if (!isDigits(candId) || candMid.trim().isEmpty() || candType == 5 || candType > 1) continue;
                String candArtist = s(cand, "artist");
                if (!artistMatches(artist, candArtist)) continue;
                double ts = titleSimilarity(title, s(cand, "title"));
                if (ts < 0.75) continue;
                double score = ts * 2.0 + (1.0 - Math.min(1.0, i * 0.05));
                if (score > bestScore) {
                    bestScore = score;
                    best = cand;
                }
            }
            if (best != null) {
                result = best;
                break;
            }
            sleepCancellable(120L, cancel);
        }
        JSONObject cacheCopy = null;
        if (result != null) {
            try { cacheCopy = new JSONObject(result.toString()); } catch (Exception e) { cacheCopy = result; }
        }
        placeholderResolveCache.put(cacheKey, cacheCopy);
        return result;
    }

    /** 读取完整歌单歌曲；liked 模式使用 dirid=201 + enc_host_uin。 */
    private JSONObject fetchAllDiss(String playId, String dirId, String encHostUin, String playTitle, Progress progress, CancelCheck cancel, JSONObject cred, String progressLabel) throws Exception {
        JSONArray tracks = new JSONArray();
        JSONArray trackIds = new JSONArray();
        Set<String> seen = new HashSet<>();
        long begin = 0L;
        long total = 0L;
        String title = playTitle == null ? "" : playTitle;
        for (int pageIdx = 0; pageIdx < 500; pageIdx++) {
            checkCancel(cancel);
            if (progress != null && progressLabel != null && !progressLabel.isEmpty()) {
                progress.onProgress(progressLabel + (total > 0 ? "（" + tracks.length() + "/" + total + "）" : "…"));
            }
            DissPage page = fetchDissPage(playId, dirId, begin, PAGE_SIZE, encHostUin, cred);
            if (page.dataCode != 0) {
                QqException ex = apiError(page.dataCode, null, true);
                if (page.dataMsg != null && !page.dataMsg.isEmpty()) ex = new QqException(page.dataMsg, ex.expired);
                throw ex;
            }
            if (total <= 0L && page.total > 0L) total = page.total;
            if (title.isEmpty() && !page.title.isEmpty()) title = page.title;
            int got = page.songs.length();
            for (int i = 0; i < got; i++) {
                JSONObject song = page.songs.optJSONObject(i);
                if (song == null) continue;
                JSONObject row = songRow(song);
                String sid = s(row, "songId");
                if (sid.isEmpty()) continue;
                if (seen.add(sid)) {
                    trackIds.put(sid);
                    tracks.put(row);
                }
            }
            if (got <= 0) break;
            // 服务端某页可能因不可播放歌曲过滤而返回少于请求条数，但 hasmore 仍为 1；
            // 此时偏移量仍按请求页大小前进，避免下一页与上一页重叠导致漏歌。
            begin += (page.hasMore == 1 ? PAGE_SIZE : got);
            if (page.hasMore != 1) break;
            if (total > 0L && begin >= total) break;
            sleepCancellable(120L, cancel);
        }
        // v0.5.19：把旧版占位记录恢复成 QQ 当前可播放版本（成功后才替换，匹配不到仍保留失效标记）。
        int remapped = 0;
        int pendingResolve = 0;
        for (int i = 0; i < tracks.length(); i++) {
            JSONObject row = tracks.optJSONObject(i);
            if (row != null && isUnavailablePlaceholder(toInt(row.opt("songType"), 0), s(row, "mid"))) pendingResolve++;
        }
        if (pendingResolve > 0) {
            String label = (progressLabel == null || progressLabel.isEmpty()) ? "正在处理 QQ 旧版歌曲" : progressLabel;
            int done = 0;
            for (int i = 0; i < tracks.length(); i++) {
                checkCancel(cancel);
                JSONObject row = tracks.optJSONObject(i);
                if (row == null) continue;
                int rowType = toInt(row.opt("songType"), 0);
                String rowMid = s(row, "mid");
                if (!isUnavailablePlaceholder(rowType, rowMid)) continue;
                done++;
                if (progress != null) progress.onProgress(label + "：正在恢复旧版歌曲 " + done + "/" + pendingResolve + "…");
                JSONObject cand = resolvePlaceholderCandidate(row, cred, cancel);
                if (cand != null) {
                    String oldSid = s(row, "songId");
                    String oldTitle = s(row, "title");
                    String oldArtist = s(row, "artist");
                    row.put("previousSongId", oldSid);
                    row.put("previousTitle", oldTitle);
                    row.put("previousArtist", oldArtist);
                    row.put("songId", s(cand, "songId"));
                    row.put("title", s(cand, "title"));
                    row.put("artist", s(cand, "artist"));
                    row.put("album", s(cand, "album"));
                    row.put("year", s(cand, "year"));
                    row.put("songType", toInt(cand.opt("songType"), 0));
                    row.put("mid", s(cand, "mid"));
                    remapped++;
                }
                sleepCancellable(120L, cancel);
            }
        }
        // 恢复后可能出现新旧版本指向同一 songId，按最终 ID 去重并重建 trackIds。
        JSONArray finalTracks = new JSONArray();
        JSONArray finalIds = new JSONArray();
        Set<String> finalSeen = new HashSet<>();
        for (int i = 0; i < tracks.length(); i++) {
            JSONObject row = tracks.optJSONObject(i);
            if (row == null) continue;
            String sid = s(row, "songId");
            if (sid.isEmpty() || !finalSeen.add(sid)) continue;
            finalTracks.put(row);
            finalIds.put(sid);
        }
        JSONObject out = new JSONObject();
        out.put("name", title);
        out.put("count", total > 0L ? total : finalTracks.length());
        out.put("tracks", finalTracks);
        out.put("trackIds", finalIds);
        out.put("remapped", remapped);
        return out;
    }

    private String encUin(JSONObject cred) {
        String e = s(cred, "encryptUin");
        return e.isEmpty() ? s(cred, "musicid") : e;
    }

    public JSONObject fetchLibrary(Progress progress, CancelCheck cancel) throws QqException {
        JSONObject cred = requireCredential();
        try {
            placeholderResolveCache.clear();
            if (progress != null) progress.onProgress("正在验证 QQ 音乐账号…");
            JSONObject p = new JSONObject();
            p.put("uin", s(cred, "musicid"));
            CgiResp resp = cgi("music.musicasset.PlaylistBaseRead", "GetPlaylistByUin", p, null, cred, false);
            JSONArray rawList = resp.data == null ? null : resp.data.optJSONArray("v_playlist");
            if (rawList == null) rawList = new JSONArray();

            // 读取「我喜欢的音乐」全部歌曲
            if (progress != null) progress.onProgress("正在读取「我喜欢的音乐」…");
            JSONObject liked = fetchAllDiss("0", "201", encUin(cred), "我喜欢的音乐", progress, cancel, cred, "正在读取「我喜欢的音乐」");
            JSONArray likes = liked.optJSONArray("tracks");
            JSONArray likedIds = liked.optJSONArray("trackIds");
            int remappedTotal = liked.optInt("remapped", 0);

            // 过滤出自建歌单（排除 dirId 201 / 我喜欢）
            List<JSONObject> metas = new ArrayList<>();
            Set<String> seenDirs = new HashSet<>();
            for (int i = 0; i < rawList.length(); i++) {
                JSONObject rp = rawList.optJSONObject(i);
                if (rp == null) continue;
                JSONObject meta = playlistMetaFromSummary(rp);
                String dir = s(meta, "id");
                if (dir.isEmpty() || "201".equals(dir) || dir.equals("0")) continue;
                if (!seenDirs.add(dir)) continue;
                metas.add(meta);
            }

            JSONArray playlists = new JSONArray();
            // 第一个固定为只读的「我喜欢的音乐」
            JSONObject likedPl = new JSONObject();
            likedPl.put("id", "201");
            likedPl.put("songlistId", "201");
            likedPl.put("name", "我喜欢的音乐");
            likedPl.put("count", toLong(liked.opt("count"), likes.length()));
            likedPl.put("specialType", 5);
            likedPl.put("subscribed", false);
            likedPl.put("tracks", new JSONArray());
            likedPl.put("trackIds", likedIds == null ? new JSONArray() : likedIds);
            playlists.put(likedPl);

            JSONArray savedList = new JSONArray();
            for (int i = 0; i < metas.size(); i++) {
                checkCancel(cancel);
                JSONObject meta = metas.get(i);
                String id = s(meta, "id");
                String songlistId = s(meta, "songlistId");
                String name = s(meta, "name");
                if (progress != null) progress.onProgress("正在读取歌单 " + (i + 1) + "/" + metas.size() + "：" + name);
                JSONObject detail = fetchPlaylistDetail(id, songlistId, name, null, cancel, cred, null);
                remappedTotal += detail.optInt("remapped", 0);
                JSONObject pl = new JSONObject();
                pl.put("id", id);
                pl.put("songlistId", songlistId);
                pl.put("name", name.isEmpty() ? s(detail, "name") : name);
                long cnt = toLong(meta.opt("count"), 0L);
                JSONArray ids = detail.optJSONArray("trackIds");
                if (cnt <= 0L && ids != null) cnt = ids.length();
                pl.put("count", cnt);
                pl.put("specialType", 0);
                pl.put("subscribed", false);
                // v0.5.1：同步时顺手把已拉取的歌单曲目（title/artist）带回，用于歌单列表按歌名/歌手搜索
                JSONArray detailTracks = detail.optJSONArray("tracks");
                pl.put("tracks", detailTracks == null ? new JSONArray() : detailTracks);
                pl.put("trackIds", ids == null ? new JSONArray() : ids);
                playlists.put(pl);
                savedList.put(pl);
                sleepCancellable(120L, cancel);
            }

            JSONObject account = new JSONObject();
            account.put("userId", s(cred, "musicid"));
            account.put("nickname", "QQ 音乐账号 " + s(cred, "musicid"));
            JSONObject result = new JSONObject();
            result.put("ok", true);
            result.put("account", account);
            result.put("likes", likes == null ? new JSONArray() : likes);
            result.put("playlists", playlists);
            result.put("remapped", remappedTotal);
            return result;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("同步 QQ 音乐数据出错：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    private JSONObject fetchPlaylistDetail(String playlistId, String songlistId, String title, Progress progress, CancelCheck cancel, JSONObject cred, String progressLabel) throws Exception {
        if ("201".equals(playlistId)) {
            return fetchAllDiss("0", "201", encUin(cred), title == null || title.isEmpty() ? "我喜欢的音乐" : title, progress, cancel, cred, progressLabel);
        }
        String primary = (songlistId != null && isDigits(songlistId)) ? songlistId : playlistId;
        String errMsg = "";
        if (isDigits(primary)) {
            try {
                return fetchAllDiss(primary, "0", null, title == null ? "" : title, progress, cancel, cred, progressLabel);
            } catch (QqException e) {
                if (e.cancelled) throw e;
                if (e.expired) throw e;
                errMsg = e.getMessage();
            }
        }
        if (isDigits(playlistId)) {
            try {
                return fetchAllDiss(playlistId, playlistId, null, title == null ? "" : title, progress, cancel, cred, progressLabel);
            } catch (QqException e) {
                if (e.cancelled) throw e;
                if (e.expired) throw e;
                if (errMsg.isEmpty()) errMsg = e.getMessage();
            }
        }
        throw new QqException(errMsg.isEmpty() ? "读取歌单失败" : errMsg);
    }

    /** 跨平台歌单搬家：读取源歌单完整曲目。 */
    public JSONObject fetchPlaylistForTransfer(String playlistId, String songlistId, Progress progress, CancelCheck cancel) throws QqException {
        JSONObject cred = requireCredential();
        try {
            return fetchPlaylistApi(playlistId, songlistId, progress, cancel, cred);
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("读取 QQ 音乐歌单失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    /** 跨平台歌单搬家：把 sourceRow 的 title/artist 匹配成 QQ 音乐可写入歌曲。 */
    public JSONObject matchSongForTransfer(JSONObject sourceRow, CancelCheck cancel) throws QqException {
        JSONObject cred = requireCredential();
        checkCancel(cancel);
        return resolvePlaceholderCandidate(sourceRow, cred, cancel);
    }

    private JSONObject fetchPlaylistApi(String playlistId, String songlistId, Progress progress, CancelCheck cancel, JSONObject cred) throws Exception {
        JSONObject detail = fetchPlaylistDetail(playlistId, songlistId, "", progress, cancel, cred,
                "正在读取歌单" + (playlistId == null ? "" : " " + ("201".equals(playlistId) ? "「我喜欢的音乐」" : playlistId)));
        JSONObject out = new JSONObject();
        out.put("ok", true);
        out.put("id", playlistId);
        out.put("name", s(detail, "name"));
        out.put("count", toLong(detail.opt("count"), 0L));
        out.put("tracks", detail.optJSONArray("tracks"));
        out.put("trackIds", detail.optJSONArray("trackIds"));
        return out;
    }

    // ---------------- 写操作 ----------------
    private JSONObject createPlaylistApi(String name, JSONObject cred) throws Exception {
        JSONObject p = new JSONObject();
        p.put("dirName", name);
        CgiResp resp = cgi("music.musicasset.PlaylistBaseWrite", "AddPlaylist", p, null, cred, false);
        checkDataCode(resp);
        JSONObject result = resp.data == null ? null : resp.data.optJSONObject("result");
        if (result == null) {
            JSONObject alt = resp.data == null ? null : resp.data.optJSONObject("data");
            if (alt != null) result = alt.optJSONObject("result");
        }
        if (result == null) throw new QqException("新建歌单失败：返回数据为空");
        String id = s(result, "dirId");
        if (id.isEmpty()) id = s(result, "dirid");
        String tid = s(result, "tid");
        String nm = s(result, "dirName");
        if (nm.isEmpty()) nm = name;
        if (id.isEmpty() || "0".equals(id)) throw new QqException("新建歌单失败：未返回歌单目录 ID");
        JSONObject out = new JSONObject();
        out.put("id", id);
        out.put("name", nm);
        out.put("songlistId", tid);
        return out;
    }

    private void deletePlaylistApi(String playlistId, JSONObject cred) throws Exception {
        if ("201".equals(playlistId)) throw new QqException("「我喜欢的音乐」不能删除");
        if (!isDigits(playlistId)) throw new QqException("歌单 ID 无效");
        JSONObject p = new JSONObject();
        p.put("dirId", Long.parseLong(playlistId));
        CgiResp resp = cgi("music.musicasset.PlaylistBaseWrite", "DelPlaylist", p, null, cred, false);
        checkDataCode(resp);
        JSONObject result = resp.data == null ? null : resp.data.optJSONObject("result");
        if (result != null) {
            String returned = s(result, "dirId");
            if ("0".equals(returned)) throw new QqException("删除歌单失败：歌单不存在或已被删除");
        }
    }

    private JSONObject songlistWrite(String action, String dirId, List<SongTask> songs, JSONObject cred) throws Exception {
        JSONObject p = new JSONObject();
        p.put("dirId", Long.parseLong(dirId));
        p.put("tid", 0L);
        p.put("bFmtUtf8", true);
        JSONArray arr = new JSONArray();
        for (SongTask song : songs) {
            JSONObject so = new JSONObject();
            so.put("songId", Long.parseLong(song.songId));
            so.put("songType", writeSongType(song.songType));
            arr.put(so);
        }
        p.put("v_songInfo", arr);
        String method = "add".equals(action) ? "AddSonglist" : "DelSonglist";
        CgiResp resp = cgi("music.musicasset.PlaylistDetailWrite", method, p, null, cred, false);
        if (resp.code == 80092) {
            JSONObject out = new JSONObject();
            out.put("retCode", 80092);
            return out;
        }
        if (resp.data != null && resp.data.opt("data") instanceof JSONObject) {
            JSONObject inner = resp.data.optJSONObject("data");
            if (inner != null && inner.has("retCode")) return inner;
        }
        return resp.data == null ? new JSONObject() : resp.data;
    }

    private static JSONObject failedItem(String category, String playlistId, String playlistName, SongTask s, String reason) throws Exception {
        JSONObject f = new JSONObject();
        f.put("category", category == null ? "" : category);
        f.put("playlistId", playlistId == null ? "" : playlistId);
        f.put("playlistName", playlistName == null ? "" : playlistName);
        f.put("songId", s.songId);
        f.put("title", s.title);
        f.put("artist", s.artist);
        f.put("reason", reason == null ? "失败" : reason);
        return f;
    }

    private JSONObject executeSongBatch(String action, String dirId, List<SongTask> chunk, JSONObject cred) throws QqException {
        try {
            JSONObject data = songlistWrite(action, dirId, chunk, cred);
            int ret = toInt(data.opt("retCode"), 0);
            if (ret == 0) {
                JSONObject ok = new JSONObject();
                ok.put("ok", true);
                return ok;
            }
            if (ret == 80092) {
                JSONObject fail = new JSONObject();
                fail.put("ok", false);
                fail.put("reason", "QQ 音乐拒绝操作（歌曲可能不可用或受版权限制）");
                return fail;
            }
            String reason = s(data, "msg");
            if (reason.isEmpty()) reason = s(data, "errMsg");
            if (reason.isEmpty()) reason = "retCode=" + ret;
            JSONObject fail = new JSONObject();
            fail.put("ok", false);
            fail.put("reason", reason);
            return fail;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            JSONObject fail = new JSONObject();
            try {
                fail.put("ok", false);
                fail.put("reason", e.getMessage() == null ? "操作失败" : e.getMessage());
            } catch (Exception ignored) {}
            return fail;
        }
    }

    private static boolean isUnavailablePlaceholder(int songType, String mid) {
        return songType == 5 || mid == null || mid.trim().isEmpty();
    }

    private JSONObject changeSongs(String action, String dirId, JSONArray rawSongs, String titlePrefix, Progress progress, CancelCheck cancel, JSONObject cred, boolean skipUnavailable) throws Exception {
        List<SongTask> songs = new ArrayList<>();
        JSONArray failed = new JSONArray();
        JSONArray skippedInvalid = new JSONArray();
        JSONArray doneIds = new JSONArray();
        Set<String> seen = new HashSet<>();
        for (int i = 0; i < rawSongs.length(); i++) {
            JSONObject rs = rawSongs.optJSONObject(i);
            if (rs == null) continue;
            String sid = s(rs, "songId");
            String title = s(rs, "title");
            String artist = s(rs, "artist");
            int type = toInt(rs.opt("songType"), toInt(rs.opt("song_type"), 0));
            if (!isDigits(sid)) {
                failed.put(failedItem("", "", "", new SongTask(sid, type, title, artist), "没有有效的 QQ 音乐歌曲 ID"));
                continue;
            }
            if (!seen.add(sid)) continue;
            String mid = s(rs, "mid");
            if (skipUnavailable && isUnavailablePlaceholder(type, mid)) {
                JSONObject sk = new JSONObject();
                sk.put("songId", sid);
                sk.put("title", title);
                sk.put("artist", artist);
                sk.put("reason", "QQ 音乐已失效，已跳过");
                skippedInvalid.put(sk);
                continue;
            }
            songs.add(new SongTask(sid, type, title, artist));
        }
        int totalSubmitted = 0;
        int totalOk = 0;
        boolean cancelled = false;
        for (int i = 0; i < songs.size(); i += WRITE_BATCH) {
            if (cancel != null && cancel.isCancelled()) {
                cancelled = true;
                for (int k = i; k < songs.size(); k++) {
                    failed.put(failedItem("", "", "", songs.get(k), "已停止"));
                }
                break;
            }
            if (totalSubmitted > 0) {
                if (progress != null) progress.onProgress(titlePrefix + "：已处理 " + totalSubmitted + "/" + songs.size() + " 首");
                jitterSleep(WRITE_GAP_MS, cancel);
            }
            List<SongTask> chunk = songs.subList(i, Math.min(i + WRITE_BATCH, songs.size()));
            totalSubmitted += chunk.size();
            if (progress != null) progress.onProgress(titlePrefix + "：正在处理 " + totalSubmitted + "/" + songs.size() + " 首…");
            JSONObject res = executeSongBatch(action, dirId, chunk, cred);
            if (res.optBoolean("ok", false)) {
                totalOk += chunk.size();
                for (SongTask s : chunk) doneIds.put(s.songId);
            } else {
                String reason = s(res, "reason");
                for (SongTask s : chunk) failed.put(failedItem("", "", "", s, reason));
            }
        }
        if (progress != null) progress.onProgress(titlePrefix + "完成：成功 " + totalOk + "/" + songs.size() + " 首");
        JSONObject out = new JSONObject();
        out.put("ok", true);
        out.put("action", action);
        out.put("totalSubmitted", totalSubmitted);
        out.put("totalOk", totalOk);
        out.put("totalFailed", failed.length());
        out.put("failed", failed);
        out.put("skippedInvalid", skippedInvalid.length());
        out.put("skipped", skippedInvalid);
        out.put("doneIds", doneIds);
        out.put("cancelled", cancelled);
        return out;
    }

    private JSONObject changeLikesApi(boolean like, JSONArray rawSongs, Progress progress, CancelCheck cancel, JSONObject cred) throws Exception {
        JSONObject res = changeSongs(like ? "add" : "del", "201", rawSongs,
                like ? "正在重新喜欢" : "正在取消喜欢", progress, cancel, cred, false);
        res.put("like", like);
        res.put("riskBlocked", false);
        return res;
    }

    private JSONObject addOrRemoveApi(String action, String playlistId, JSONArray rawSongs, Progress progress, CancelCheck cancel, JSONObject cred) throws Exception {
        if (!isDigits(playlistId) || "201".equals(playlistId)) throw new QqException("目标歌单无效或为只读歌单");
        return changeSongs(action, playlistId, rawSongs, "正在处理歌单", progress, cancel, cred, "add".equals(action));
    }

    // ---------------- 通用动作入口 ----------------
    public JSONObject executeAction(JSONObject req, Progress progress, CancelCheck cancel) throws QqException {
        JSONObject cred = requireCredential();
        try {
            String action = s(req, "action");
            checkCancel(cancel);
            if ("fetchPlaylist".equals(action)) {
                String pid = s(req, "playlistId");
                String sid = s(req, "songlistId");
                JSONObject detail = fetchPlaylistApi(pid, sid, progress, cancel, cred);
                detail.put("id", pid);
                return detail;
            } else if ("create".equals(action)) {
                String name = s(req, "name").trim();
                if (name.isEmpty()) throw new QqException("歌单名称不能为空");
                if (progress != null) progress.onProgress("正在新建 QQ 音乐歌单…");
                JSONObject c = createPlaylistApi(name, cred);
                c.put("ok", true);
                return c;
            } else if ("rename".equals(action)) {
                throw new QqException("QQ 音乐接口暂不支持重命名歌单，请在手机 QQ 音乐里修改");
            } else if ("delete".equals(action)) {
                String pid = s(req, "playlistId");
                if (progress != null) progress.onProgress("正在删除 QQ 音乐歌单…");
                deletePlaylistApi(pid, cred);
                JSONObject out = new JSONObject();
                out.put("ok", true);
                return out;
            } else if ("like".equals(action) || "unlike".equals(action)) {
                JSONArray songs = req.optJSONArray("songs");
                if (songs == null) songs = new JSONArray();
                if (songs.length() == 0) throw new QqException("没有要处理的歌曲");
                return changeLikesApi("like".equals(action), songs, progress, cancel, cred);
            } else if ("add".equals(action) || "remove".equals(action)) {
                JSONArray songs = req.optJSONArray("songs");
                if (songs == null) songs = new JSONArray();
                if (songs.length() == 0) throw new QqException("没有要处理的歌曲");
                return addOrRemoveApi(action, s(req, "playlistId"), songs, progress, cancel, cred);
            } else {
                throw new QqException("不支持的 QQ 音乐操作：" + action);
            }
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("QQ 音乐操作出错：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    private static void markChunkFailed(JSONArray failed, GroupTask t, List<SongTask> chunk, String reason) throws Exception {
        for (SongTask s : chunk) {
            t.failedCount++;
            failed.put(failedItem(t.category, t.playlistId, t.playlistName, s, reason));
        }
    }

    private static void markRemainingFailed(JSONArray failed, List<GroupTask> tasks, int startGroup, int startIndex, String reason) throws Exception {
        for (int gi = startGroup; gi < tasks.size(); gi++) {
            GroupTask t = tasks.get(gi);
            int from = gi == startGroup ? startIndex : 0;
            for (int i = from; i < t.songs.size(); i++) {
                t.failedCount++;
                failed.put(failedItem(t.category, t.playlistId, t.playlistName, t.songs.get(i), reason));
            }
        }
    }

    public JSONObject writePlan(JSONObject plan, Progress progress, CancelCheck cancel) throws QqException {
        JSONObject cred = requireCredential();
        try {
            JSONArray rawGroups = plan == null ? null : plan.optJSONArray("groups");
            if (rawGroups == null || rawGroups.length() == 0) throw new QqException("没有可写入的歌曲");
            JSONArray failed = new JSONArray();
            JSONArray skippedInvalid = new JSONArray();
            List<GroupTask> tasks = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            int totalValid = 0;
            for (int i = 0; i < rawGroups.length(); i++) {
                JSONObject rg = rawGroups.optJSONObject(i);
                if (rg == null) continue;
                GroupTask t = new GroupTask();
                int groupSkipped = 0;
                t.schemeId = s(rg, "schemeId");
                t.category = s(rg, "category");
                t.playlistId = s(rg, "playlistId");
                t.playlistName = s(rg, "playlistName");
                t.createName = s(rg, "createName").trim();
                boolean willCreate = !isDigits(t.playlistId) && !t.createName.isEmpty();
                if (willCreate && t.playlistName.isEmpty()) t.playlistName = t.createName;
                if (t.playlistName.isEmpty()) t.playlistName = "目标歌单";
                boolean validPlaylist = (isDigits(t.playlistId) && !"201".equals(t.playlistId)) || willCreate;
                JSONArray songs = rg.optJSONArray("songs");
                if (songs != null) {
                    for (int j = 0; j < songs.length(); j++) {
                        JSONObject rs = songs.optJSONObject(j);
                        if (rs == null) continue;
                        String sid = s(rs, "songId");
                        String title = s(rs, "title");
                        String artist = s(rs, "artist");
                        int type = toInt(rs.opt("songType"), toInt(rs.opt("song_type"), 0));
                        if (!validPlaylist) {
                            t.failedCount++;
                            failed.put(failedItem(t.category, t.playlistId, t.playlistName, new SongTask(sid, type, title, artist), "目标歌单无效或为只读歌单"));
                            continue;
                        }
                        if (!isDigits(sid)) {
                            t.failedCount++;
                            failed.put(failedItem(t.category, t.playlistId, t.playlistName, new SongTask(sid, type, title, artist), "没有有效的 QQ 音乐歌曲 ID"));
                            continue;
                        }
                        if (isUnavailablePlaceholder(type, s(rs, "mid"))) {
                            JSONObject sk = new JSONObject();
                            sk.put("songId", sid);
                            sk.put("title", title);
                            sk.put("artist", artist);
                            sk.put("reason", "QQ 音乐已失效，已跳过");
                            skippedInvalid.put(sk);
                            groupSkipped++;
                            continue;
                        }
                        String scope = isDigits(t.playlistId) ? t.playlistId : ("new#" + i);
                        String key = scope + ":" + sid;
                        if (!seen.add(key)) continue;
                        t.songs.add(new SongTask(sid, type, title, artist));
                        totalValid++;
                    }
                }
                if (t.songs.isEmpty() && groupSkipped > 0 && t.failedCount == 0) continue;
                tasks.add(t);
            }

            int totalSubmitted = 0;
            int totalOk = 0;
            boolean cancelled = false;
            boolean stop = false;
            for (int gi = 0; gi < tasks.size() && !stop; gi++) {
                checkCancel(cancel);
                GroupTask t = tasks.get(gi);
                boolean needsCreate = !isDigits(t.playlistId) && !t.createName.isEmpty();
                if (t.songs.isEmpty() && !needsCreate) continue;
                if (needsCreate) {
                    if (totalSubmitted > 0) jitterSleep(WRITE_GAP_MS, cancel);
                    if (progress != null) progress.onProgress("正在新建歌单「" + t.createName + "」…");
                    try {
                        JSONObject created = createPlaylistApi(t.createName, cred);
                        t.playlistId = s(created, "id");
                        t.songlistId = s(created, "songlistId");
                        t.playlistName = s(created, "name");
                        if (t.playlistName.isEmpty()) t.playlistName = t.createName;
                        t.created = true;
                    } catch (QqException e) {
                        if (e.expired) throw e;
                        if (e.cancelled) throw e;
                        markChunkFailed(failed, t, t.songs, "新建歌单失败：" + e.getMessage());
                        continue;
                    }
                    if (t.songs.isEmpty()) continue;
                }
                if (progress != null) progress.onProgress("正在写入「" + t.playlistName + "」…");
                boolean breakGroup = false;
                for (int i = 0; i < t.songs.size() && !breakGroup; i += WRITE_BATCH) {
                    if (cancel != null && cancel.isCancelled()) {
                        cancelled = true;
                        markRemainingFailed(failed, tasks, gi, i, "已停止");
                        stop = true;
                        breakGroup = true;
                        break;
                    }
                    if (totalSubmitted > 0) {
                        try { jitterSleep(WRITE_GAP_MS, cancel); }
                        catch (QqException ce) {
                            cancelled = true;
                            markRemainingFailed(failed, tasks, gi, i, "已停止");
                            stop = true;
                            breakGroup = true;
                            break;
                        }
                    }
                    List<SongTask> chunk = t.songs.subList(i, Math.min(i + WRITE_BATCH, t.songs.size()));
                    t.submitted += chunk.size();
                    totalSubmitted += chunk.size();
                    JSONObject res;
                    try {
                        res = executeSongBatch("add", t.playlistId, chunk, cred);
                    } catch (QqException e) {
                        if (e.expired) throw e;
                        res = new JSONObject();
                        res.put("ok", false);
                        res.put("reason", e.getMessage() == null ? "写入失败" : e.getMessage());
                    }
                    if (res.optBoolean("ok", false)) {
                        t.ok += chunk.size();
                        totalOk += chunk.size();
                        for (SongTask s : chunk) t.addedIds.put(s.songId);
                    } else {
                        markChunkFailed(failed, t, chunk, "写入失败：" + s(res, "reason"));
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
                g.put("songlistId", t.songlistId);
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
            out.put("skippedInvalid", skippedInvalid.length());
            out.put("skipped", skippedInvalid);
            out.put("cancelled", cancelled);
            out.put("riskBlocked", false);
            out.put("groups", groupsOut);
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("写入 QQ 音乐歌单出错：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    // ---------------- 原唱歌手检索（公开搜索接口，不要求登录） ----------------
    public JSONArray searchSongCandidates(String query, int limit) throws QqException {
        String keyword = query == null ? "" : query.trim();
        if (keyword.isEmpty()) return new JSONArray();
        try {
            int n = limit <= 0 ? 10 : Math.min(limit, 20);
            Map<String, String> params = new LinkedHashMap<>();
            params.put("format", "json");
            params.put("p", "1");
            params.put("n", String.valueOf(n));
            params.put("w", keyword);
            String url = buildUrl("https://c.y.qq.com/soso/fcgi-bin/client_search_cp", params);
            Map<String, String> h = headers("User-Agent", UA_WEB, "Referer", "https://y.qq.com/");
            HttpResult r = request("GET", url, h, null, true);
            if (r.status != 200) throw new QqException("搜索原唱失败（HTTP " + r.status + "）");
            JSONObject root = new JSONObject(r.text());
            JSONObject data = root.optJSONObject("data");
            JSONObject song = data == null ? null : data.optJSONObject("song");
            JSONArray list = song == null ? null : song.optJSONArray("list");
            JSONArray out = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject row = list.optJSONObject(i);
                    if (row == null) continue;
                    JSONArray singers = row.optJSONArray("singer");
                    StringBuilder names = new StringBuilder();
                    if (singers != null) {
                        for (int j = 0; j < singers.length(); j++) {
                            JSONObject sg = singers.optJSONObject(j);
                            if (sg == null) continue;
                            String nm = sg.optString("name", "").trim();
                            if (nm.isEmpty()) continue;
                            if (names.length() > 0) names.append(" / ");
                            names.append(nm);
                        }
                    }
                    if (names.length() == 0) continue;
                    JSONObject o = new JSONObject();
                    o.put("title", row.optString("songname", row.optString("title", "")));
                    o.put("artist", names.toString());
                    o.put("album", row.optString("albumname", ""));
                    o.put("pubtime", row.optLong("pubtime", 0L));
                    out.put(o);
                }
            }
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("搜索原唱失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }
    // ---------------- 在线歌手主页（v0.5.35） ----------------
    private static String firstYear(String text) {
        String t = text == null ? "" : text.trim();
        return t.length() >= 4 && t.substring(0, 4).matches("\\d{4}") ? t.substring(0, 4) : t;
    }

    public JSONArray searchArtists(String query, int limit) throws QqException {
        requireCredential();
        String keyword = query == null ? "" : query.trim();
        if (keyword.isEmpty()) return new JSONArray();
        try {
            int n = limit <= 0 ? 5 : Math.min(limit, 10);
            Map<String, String> params = new LinkedHashMap<>();
            params.put("format", "json");
            params.put("p", "1");
            params.put("n", String.valueOf(n));
            params.put("w", keyword);
            params.put("t", "9");
            String url = buildUrl("https://c.y.qq.com/soso/fcgi-bin/client_search_cp", params);
            Map<String, String> h = headers("User-Agent", UA_WEB, "Referer", "https://y.qq.com/");
            HttpResult r = request("GET", url, h, null, true);
            if (r.status != 200) throw new QqException("搜索 QQ 音乐歌手失败（HTTP " + r.status + "）");
            JSONObject root = new JSONObject(r.text());
            JSONObject data = root.optJSONObject("data");
            JSONObject singer = data == null ? null : data.optJSONObject("singer");
            JSONArray list = singer == null ? null : singer.optJSONArray("list");
            JSONArray out = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length() && i < n; i++) {
                    JSONObject row = list.optJSONObject(i);
                    if (row == null) continue;
                    String mid = row.optString("singerMID", "").trim();
                    if (mid.isEmpty()) continue;
                    JSONObject o = new JSONObject();
                    o.put("platformArtistId", mid);
                    o.put("platformArtistNumId", row.optString("singerID", ""));
                    o.put("name", row.optString("singerName", "").trim());
                    o.put("avatar", httpsify(row.optString("singerPic", "")));
                    o.put("area", "");
                    o.put("fans", JSONObject.NULL);
                    o.put("songCount", row.optInt("songNum", 0));
                    o.put("albumCount", row.optInt("albumNum", 0));
                    o.put("sourcePlatform", "qq");
                    out.put(o);
                }
            }
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("搜索 QQ 音乐歌手失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistSongs(String mid, int page, int size, String order) throws QqException {
        JSONObject cred = requireCredential();
        String singerMid = mid == null ? "" : mid.trim();
        if (singerMid.isEmpty()) throw new QqException("缺少 QQ 音乐歌手 MID");
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 30 : size, 60));
        try {
            JSONObject param = new JSONObject();
            param.put("singerMid", singerMid);
            param.put("order", "time".equals(order) ? 2 : 1);
            param.put("number", n);
            param.put("begin", (p - 1) * n);
            CgiResp cr = cgi("musichall.song_list_server", "GetSingerSongList", param, null, cred, false);
            JSONObject data = cr.data == null ? new JSONObject() : cr.data;
            JSONArray list = data.optJSONArray("song_list");
            JSONArray items = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject wrap = list.optJSONObject(i);
                    if (wrap == null) continue;
                    JSONObject sg = wrap.optJSONObject("songInfo");
                    if (sg == null) sg = wrap;
                    JSONObject row = songRow(sg);
                    row.put("sourcePlatform", "qq");
                    row.put("platformArtistId", singerMid);
                    items.put(row);
                }
            }
            int total = data.optInt("total_num", items.length());
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "qq");
            out.put("platformArtistId", singerMid);
            out.put("items", items);
            out.put("total", total);
            out.put("page", p);
            out.put("hasMore", items.length() > 0 && p * n < total);
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("加载 QQ 音乐歌手歌曲失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistDetail(String mid) throws QqException {
        JSONObject cred = requireCredential();
        String singerMid = mid == null ? "" : mid.trim();
        if (singerMid.isEmpty()) throw new QqException("缺少 QQ 音乐歌手 MID");
        try {
            JSONObject param = new JSONObject();
            param.put("singer_mids", new JSONArray().put(singerMid));
            param.put("group_singer", true);
            param.put("wiki_singer", true);
            param.put("ex_singer", true);
            param.put("pic", true);
            param.put("photos", true);
            CgiResp cr = cgi("music.musichallSinger.SingerInfoInter", "GetSingerDetail", param, null, cred, false);
            JSONArray list = cr.data == null ? null : cr.data.optJSONArray("singer_list");
            if (list == null || list.length() == 0) throw new QqException("QQ 音乐没有找到这位歌手");
            JSONObject s = list.optJSONObject(0);
            JSONObject basic = s == null ? null : s.optJSONObject("basic_info");
            JSONObject ex = s == null ? null : s.optJSONObject("ex_info");
            JSONObject pic = s == null ? null : s.optJSONObject("pic");
            String name = basic == null ? "" : s_trim(basic, "name");
            if (name.isEmpty()) name = basic == null ? "" : s_trim(basic, "title");
            String avatar = "";
            if (pic != null) {
                avatar = s_trim(pic, "pic");
                if (avatar.isEmpty()) avatar = s_trim(pic, "big_white");
            }
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "qq");
            out.put("platformArtistId", singerMid);
            out.put("platformArtistNumId", basic == null ? "" : s(basic, "id"));
            out.put("name", name.isEmpty() ? "未知歌手" : name);
            out.put("avatar", httpsify(avatar));
            out.put("area", ex == null ? "" : s_trim(ex, "area"));
            out.put("fans", JSONObject.NULL);
            out.put("description", ex == null ? "" : s_trim(ex, "desc"));
            out.put("foreignName", ex == null ? "" : s_trim(ex, "foreign_name"));
            out.put("birthday", ex == null ? "" : s_trim(ex, "birthday"));
            JSONArray tags = new JSONArray();
            if (ex != null) {
                String tag = s_trim(ex, "tag");
                if (!tag.isEmpty()) {
                    for (String part : tag.split(",")) if (!part.trim().isEmpty()) tags.put(part.trim());
                }
            }
            out.put("tags", tags);
            JSONArray hot = new JSONArray();
            int totalSongs = 0;
            try {
                JSONObject sr = getArtistSongs(singerMid, 1, 10, "hot");
                JSONArray items = sr.optJSONArray("items");
                if (items != null) hot = items;
                totalSongs = sr.optInt("total", hot.length());
            } catch (Exception ignored) {}
            out.put("hotSongs", hot);
            out.put("songCount", totalSongs);
            out.put("albumCount", JSONObject.NULL);
            JSONObject caps = new JSONObject();
            caps.put("detail", true);
            caps.put("hot_songs", true);
            caps.put("all_songs", true);
            caps.put("albums", true);
            caps.put("album_songs", true);
            out.put("capabilities", caps);
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("加载 QQ 音乐歌手资料失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getArtistAlbums(String mid, int page, int size) throws QqException {
        JSONObject cred = requireCredential();
        String singerMid = mid == null ? "" : mid.trim();
        if (singerMid.isEmpty()) throw new QqException("缺少 QQ 音乐歌手 MID");
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 30 : size, 60));
        try {
            JSONObject param = new JSONObject();
            param.put("singerMid", singerMid);
            param.put("order", 1);
            param.put("number", n);
            param.put("begin", (p - 1) * n);
            CgiResp cr = cgi("music.musichallAlbum.AlbumListServer", "GetAlbumList", param, null, cred, false);
            JSONObject data = cr.data == null ? new JSONObject() : cr.data;
            JSONArray list = data.optJSONArray("album_list");
            JSONArray items = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject a = list.optJSONObject(i);
                    if (a == null) continue;
                    String amid = s_trim(a, "mid");
                    if (amid.isEmpty()) continue;
                    JSONObject o = new JSONObject();
                    o.put("platformAlbumId", amid);
                    o.put("name", s_trim(a, "name").isEmpty() ? s_trim(a, "title") : s_trim(a, "name"));
                    o.put("cover", "https://y.gtimg.cn/music/photo_new/T002R300x300M000" + amid + ".jpg");
                    o.put("year", firstYear(s_trim(a, "time_public")));
                    o.put("trackCount", a.optInt("total_num", 0));
                    o.put("sourcePlatform", "qq");
                    items.put(o);
                }
            }
            int total = data.optInt("total", items.length());
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "qq");
            out.put("platformArtistId", singerMid);
            out.put("items", items);
            out.put("total", total);
            out.put("page", p);
            out.put("hasMore", items.length() > 0 && p * n < total);
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("加载 QQ 音乐歌手专辑失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    public JSONObject getAlbumSongs(String albumMid, int page, int size) throws QqException {
        JSONObject cred = requireCredential();
        String amid = albumMid == null ? "" : albumMid.trim();
        if (amid.isEmpty()) throw new QqException("缺少 QQ 音乐专辑 MID");
        int p = Math.max(1, page);
        int n = Math.max(1, Math.min(size <= 0 ? 50 : size, 80));
        try {
            JSONObject param = new JSONObject();
            param.put("albumMid", amid);
            param.put("begin", (p - 1) * n);
            param.put("num", n);
            CgiResp cr = cgi("music.musichallAlbum.AlbumSongList", "GetAlbumSongList", param, null, cred, false);
            JSONObject data = cr.data == null ? new JSONObject() : cr.data;
            JSONArray list = data.optJSONArray("song_list");
            JSONArray items = new JSONArray();
            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject wrap = list.optJSONObject(i);
                    if (wrap == null) continue;
                    JSONObject sg = wrap.optJSONObject("songInfo");
                    if (sg == null) sg = wrap;
                    JSONObject row = songRow(sg);
                    row.put("sourcePlatform", "qq");
                    items.put(row);
                }
            }
            int total = data.optInt("total_num", items.length());
            JSONObject out = new JSONObject();
            out.put("ok", true);
            out.put("sourcePlatform", "qq");
            out.put("platformAlbumId", amid);
            out.put("items", items);
            out.put("total", total);
            out.put("page", p);
            out.put("hasMore", items.length() > 0 && p * n < total);
            JSONObject album = new JSONObject();
            album.put("platformAlbumId", amid);
            album.put("sourcePlatform", "qq");
            out.put("album", album);
            return out;
        } catch (QqException e) {
            throw e;
        } catch (Exception e) {
            throw new QqException("加载 QQ 音乐专辑歌曲失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
        }
    }

    private static String s_trim(JSONObject o, String key) {
        return s(o, key).trim();
    }
}
