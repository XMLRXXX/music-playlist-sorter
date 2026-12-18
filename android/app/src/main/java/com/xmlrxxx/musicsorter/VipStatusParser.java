package com.xmlrxxx.musicsorter;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * 平台会员状态解析（纯 Java + org.json，可脱离 Android 跑回归夹具）。
 *
 * 原则：
 * 1. 优先解析平台专门的会员接口，不靠个人资料里的成长等级猜测；
 * 2. 会员档位、到期时间、字段大小写/下划线写法都兼容；
 * 3. 返回 true / false / null（未知）。未知时调用方保留上一次状态，不把网络失败或字段变化误判成非会员。
 */
public final class VipStatusParser {
    private static final TimeZone BEIJING = TimeZone.getTimeZone("Asia/Shanghai");
    private static final long MIN_VALID_MS = 946684800000L;   // 2000-01-01
    private static final long MAX_VALID_MS = 4102444800000L;  // 2100-01-01

    private VipStatusParser() {}

    // ---------------- QQ 音乐 ----------------
    // VipLogin.VipLoginInter / vip_login_base 的 identity 及历史接口常见字段。
    // 只认明确的会员标志；vipLevel / level 等成长等级不作为会员依据。
    private static final String[][] QQ_ROOT_FLAGS = {
            {"svip", "svip_end,svipEnd,svip_overdate,svipEndTime"},
            {"super_vip", "super_vip_end,superVipEnd,svip_end,svipEnd"},
            {"superVip", "superVipEnd,super_vip_end,svip_end,svipEnd"},
            {"super_vip_flag", "super_vip_end,superVipEnd,svip_end,svipEnd"},
            {"green_vip_flag", "green_vip_end,greenVipEnd,overdate"},
            {"greenVipFlag", "greenVipEnd,green_vip_end,overdate"},
            {"super_green_vip_flag", "super_green_vip_end,superGreenVipEnd,overdate"},
            {"huge_vip_flag", "huge_vip_end,hugeVipEnd,HugeVipEnd"},
            {"hugeVipFlag", "hugeVipEnd,huge_vip_end,HugeVipEnd"},
            {"eight_flag", "eight_end,eightEnd"},
            {"twelve_flag", "twelve_end,twelveEnd"},
            {"is_eight_pay_package", "eight_end,eightEnd"},
            {"is_twelve_pay_package", "twelve_end,twelveEnd"},
            {"year_green_vip_flag", "year_end,yearEnd,overdate"},
            {"year_huge_vip_flag", "huge_year_end,hugeYearEnd,huge_vip_end,HugeVipEnd"},
    };

    private static final String[][] QQ_IDENTITY_FLAGS = {
            {"vip", "overdate,vip_end,vipEnd,vip_overdate,vipEndTime"},
            {"svip", "svip_end,svipEnd,svip_overdate,overdate"},
            {"HugeVip", "HugeVipEnd,HugeVipEndTime"},
            {"huge_vip", "huge_vip_end,hugeVipEnd,overdate"},
            {"HugeVipFlag", "HugeVipEnd,huge_vip_end"},
            {"LMFlag", "LMEnd,LMFlagEnd"},
            {"super_vip", "super_vip_end,superVipEnd,svip_end,svipEnd"},
            {"superVip", "superVipEnd,super_vip_end,svip_end,svipEnd"},
            {"super_vip_flag", "super_vip_end,superVipEnd,svip_end,svipEnd"},
            {"isSuperVip", "svip_end,svipEnd"},
            {"isSvip", "svip_end,svipEnd"},
            {"ExpVip", "ExpVipEnd,exp_vip_end"},
            {"exp_vip", "exp_vip_end,ExpVipEnd"},
            {"GroupVipFlag", "GroupVipEnd,group_vip_end"},
            {"group_vip_flag", "group_vip_end,GroupVipEnd"},
            {"CPLoverFlag", "CPLoverEnd,cp_lover_end"},
            {"cp_lover_flag", "cp_lover_end,CPLoverEnd"},
            {"green_vip_flag", "green_vip_end,greenVipEnd,overdate"},
            {"greenVipFlag", "greenVipEnd,green_vip_end,overdate"},
            {"isGreenVip", "overdate,vip_end,vipEnd"},
            {"is_green_vip", "overdate,vip_end,vipEnd"},
            {"super_green_vip_flag", "super_green_vip_end,superGreenVipEnd,overdate"},
            {"is_super_green_vip", "super_green_vip_end,superGreenVipEnd,overdate"},
            {"year_green_vip_flag", "year_end,yearEnd,overdate"},
            {"year_huge_vip_flag", "huge_year_end,hugeYearEnd,huge_vip_end,HugeVipEnd"},
            {"year_flag", "year_end,yearEnd,overdate"},
            {"huge_year_flag", "huge_year_end,hugeYearEnd,huge_vip_end,HugeVipEnd"},
            {"is_eight_pay_package", "eight_end,eightEnd"},
            {"eight_flag", "eight_end,eightEnd"},
            {"twelve_flag", "twelve_end,twelveEnd"},
            {"is_twelve_pay_package", "twelve_end,twelveEnd"},
            {"vipFlag", "overdate,vip_end,vipEnd"},
            {"vip_flag", "overdate,vip_end,vipEnd"},
            {"isVip", "overdate,vip_end,vipEnd"},
            {"isVIP", "overdate,vip_end,vipEnd"},
            {"is_vip", "overdate,vip_end,vipEnd"},
            {"vipType", "overdate,vip_end,vipEnd"},
            {"vip_type", "overdate,vip_end,vipEnd"},
    };

    /**
     * 解析 vip_login_base 的 data。返回 true=有效付费权益，false=明确无有效权益，null=响应里没有可识别会员字段。
     */
    public static Boolean parseQqVip(JSONObject data, long nowMs) {
        if (data == null) return null;
        final long now = nowMs > 0 ? nowMs : System.currentTimeMillis();
        boolean[] recognized = {false};
        if (checkFlags(data, QQ_ROOT_FLAGS, now, recognized)) return Boolean.TRUE;
        String[] containers = {"identity", "vipInfo", "vipinfo", "vip_info", "userInfo", "userinfo", "user_info", "account"};
        for (String key : containers) {
            JSONObject sub = data.optJSONObject(key);
            if (sub != null) {
                if (checkFlags(sub, QQ_ROOT_FLAGS, now, recognized)) return Boolean.TRUE;
                if (checkFlags(sub, QQ_IDENTITY_FLAGS, now, recognized)) return Boolean.TRUE;
            }
        }
        // 某些接口把 identity 字段平铺在根部；再扫一次根部身份字段。
        if (checkFlags(data, QQ_IDENTITY_FLAGS, now, recognized)) return Boolean.TRUE;
        return recognized[0] ? Boolean.FALSE : null;
    }

    /** 兼容历史 GetUserInfo / 登录响应里的散落会员布尔字段；不把成长等级当会员。 */
    public static Boolean parseQqLegacyVip(JSONObject o) {
        if (o == null) return null;
        boolean[] saw = {false};
        if (scanLegacyVip(o, 0, saw)) return Boolean.TRUE;
        return saw[0] ? Boolean.FALSE : null;
    }

    private static final String[] QQ_LEGACY_KEYS = {
            "vip", "isVip", "is_vip", "isVIP", "vipFlag", "vip_flag",
            "green_vip_flag", "greenVipFlag", "isGreenVip", "is_green_vip",
            "superVip", "isSuperVip", "super_vip_flag", "super_green_vip_flag", "is_super_green_vip",
            "huge_vip_flag", "hugeVipFlag", "huge_vip", "HugeVip",
            "svip", "isSvip", "super_vip", "superVip", "is_super_vip",
            "year_green_vip_flag", "year_huge_vip_flag", "eight_flag", "twelve_flag",
            "is_eight_pay_package", "is_twelve_pay_package", "ExpVip", "exp_vip",
            "GroupVipFlag", "group_vip_flag", "CPLoverFlag", "cp_lover_flag",
            "vipType", "vip_type"
    };

    private static boolean scanLegacyVip(Object node, int depth, boolean[] saw) {
        if (node == null || node == JSONObject.NULL || depth > 5) return false;
        if (node instanceof JSONArray) {
            JSONArray arr = (JSONArray) node;
            for (int i = 0; i < arr.length(); i++) {
                if (scanLegacyVip(arr.opt(i), depth + 1, saw)) return true;
            }
            return false;
        }
        if (!(node instanceof JSONObject)) return false;
        JSONObject o = (JSONObject) node;
        for (String k : QQ_LEGACY_KEYS) {
            if (!o.has(k)) continue;
            Object raw = o.opt(k);
            if (raw instanceof JSONObject || raw instanceof JSONArray) {
                if (scanLegacyVip(raw, depth + 1, saw)) return true;
                continue;
            }
            Boolean b = vipBoolValue(raw);
            if (b == null) continue;
            saw[0] = true;
            if (b.booleanValue()) return true;
        }
        java.util.Iterator<String> it = o.keys();
        while (it.hasNext()) {
            String k = it.next();
            Object raw = o.opt(k);
            if (raw instanceof JSONObject || raw instanceof JSONArray) {
                if (scanLegacyVip(raw, depth + 1, saw)) return true;
            }
        }
        return false;
    }

    private static boolean checkFlags(JSONObject o, String[][] specs, long now, boolean[] recognized) {
        if (o == null) return false;
        for (String[] spec : specs) {
            String key = spec[0];
            if (!o.has(key)) continue;
            Object raw = o.opt(key);
            if (raw instanceof JSONObject || raw instanceof JSONArray) continue;
            Boolean b = vipBoolValue(raw);
            if (b == null) continue;
            recognized[0] = true;
            if (!b.booleanValue()) continue;
            int expiry = expiryState(o, spec[1], now);
            if (expiry >= 0) return true;
            // expiry == -1：明确给出但已过期或非法日期，不算有效权益。
        }
        return false;
    }

    /**
     * 0=没有可判断的到期时间（按标志位当前有效）；1=到期时间在未来；-1=已过期或日期非法。
     */
    private static int expiryState(JSONObject o, String keys, long now) {
        if (keys == null || keys.isEmpty()) return 0;
        for (String k : keys.split(",")) {
            String key = k.trim();
            if (key.isEmpty() || !o.has(key)) continue;
            Object raw = o.opt(key);
            if (raw == null || raw == JSONObject.NULL) continue;
            String text = String.valueOf(raw).trim();
            if (text.isEmpty() || "0".equals(text) || "null".equalsIgnoreCase(text)) continue;
            Long ms = parseTimeMs(raw, true);
            if (ms == null) return -1;
            return ms.longValue() > now ? 1 : -1;
        }
        return 0;
    }

    private static Boolean vipBoolValue(Object v) {
        if (v == null || v == JSONObject.NULL) return null;
        if (v instanceof Boolean) return (Boolean) v;
        if (v instanceof Number) return Boolean.valueOf(((Number) v).doubleValue() > 0d);
        if (v instanceof String) {
            String sv = ((String) v).trim().toLowerCase(Locale.US);
            if ("true".equals(sv) || "1".equals(sv) || "yes".equals(sv) || "y".equals(sv)) return Boolean.TRUE;
            if ("false".equals(sv) || "0".equals(sv) || "-1".equals(sv) || "no".equals(sv) || "n".equals(sv)) return Boolean.FALSE;
        }
        return null;
    }

    // ---------------- 网易云音乐 ----------------

    /**
     * 解析 /weapi/music-vip-membership/client/vip/info 响应。
     * 权益档位：redplus（黑胶 SVIP）、associator（黑胶 VIP）、musicPackage（音乐包）。
     * 任一有效期未过即会员；全部明确过期即非会员；字段缺失或响应异常返回 null。
     */
    public static Boolean parseNeteaseVip(JSONObject root, long nowMs) {
        if (root == null) return null;
        int code = root.optInt("code", 0);
        if (code != 0 && code != 200) return null;
        JSONObject data = root.optJSONObject("data");
        if (data == null) return null;

        long now = nowMs > 0 ? nowMs : System.currentTimeMillis();
        Long serverNow = parseTimeMs(data.opt("now"), false);
        if (serverNow != null && serverNow.longValue() >= MIN_VALID_MS && serverNow.longValue() <= MAX_VALID_MS) {
            now = serverNow.longValue();
        }

        boolean[] recognized = {false};
        String[] products = {"redplus", "associator", "musicPackage"};
        for (String key : products) {
            if (!data.has(key)) continue;
            Object raw = data.opt(key);
            if (raw == null || raw == JSONObject.NULL) continue;
            if (raw instanceof JSONObject) {
                if (checkNeteaseProduct((JSONObject) raw, now, recognized)) return Boolean.TRUE;
            } else if (raw instanceof JSONArray) {
                JSONArray arr = (JSONArray) raw;
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject item = arr.optJSONObject(i);
                    if (item != null && checkNeteaseProduct(item, now, recognized)) return Boolean.TRUE;
                }
            }
        }

        // 少数兼容响应把关联会员放在 data.vip / data.associatorInfo 这类对象里；只认明确的产品字段与标志位。
        if (!recognized[0]) {
            String[] aliases = {"vipInfo", "vipinfo", "vip_info", "membership"};
            for (String key : aliases) {
                JSONObject sub = data.optJSONObject(key);
                if (sub == null) continue;
                for (String product : products) {
                    JSONObject obj = sub.optJSONObject(product);
                    if (obj != null && checkNeteaseProduct(obj, now, recognized)) return Boolean.TRUE;
                }
            }
        }

        if (!recognized[0]) {
            // 旧资料的明确标志兜底（不看 redVipLevel / vipLevel 这类成长等级）。
            String[] explicit = {"vip", "isVip", "is_vip", "isVIP", "vipType", "vip_type"};
            for (String key : explicit) {
                if (!data.has(key)) continue;
                Boolean b = vipBoolValue(data.opt(key));
                if (b == null) continue;
                recognized[0] = true;
                if (b.booleanValue()) return Boolean.TRUE;
            }
        }

        return recognized[0] ? Boolean.FALSE : null;
    }

    private static boolean checkNeteaseProduct(JSONObject product, long now, boolean[] recognized) {
        if (product == null) return false;
        Object expRaw = null;
        for (String k : new String[]{"expireTime", "expire_time", "expireAt", "expire_at"}) {
            if (!product.has(k)) continue;
            Object raw = product.opt(k);
            if (raw == null || raw == JSONObject.NULL) continue;
            String text = String.valueOf(raw).trim();
            if (text.isEmpty() || "0".equals(text)) {
                if (expRaw == null) expRaw = raw;
                continue;
            }
            expRaw = raw;
            break;
        }
        int vipCode = 0;
        for (String k : new String[]{"vipCode", "vip_code", "vipType", "vip_type"}) {
            if (product.has(k)) {
                int v = product.optInt(k, 0);
                if (v > 0) vipCode = v;
            }
        }
        boolean hasExpireField = expRaw != null;
        boolean hasCodeField = vipCode > 0;
        if (hasExpireField || hasCodeField) recognized[0] = true;

        if (expRaw != null) {
            String rawText = String.valueOf(expRaw).trim();
            if (!rawText.isEmpty() && !"0".equals(rawText)) {
                Long exp = parseTimeMs(expRaw, true);
                if (exp == null) return false;
                return exp.longValue() > now;
            }
        }
        // expireTime 缺省/为 0 时，有正数 vipCode 视为有效产品（常见于长期/待补到期时间）。
        return hasCodeField;
    }

    // ---------------- 时间解析 ----------------
    // QQ 返回的到期时间是北京时间墙钟（无时区）；网易云 expireTime 一般是毫秒或秒时间戳。
    static Long parseTimeMs(Object raw, boolean endOfDay) {
        if (raw == null || raw == JSONObject.NULL) return null;
        if (raw instanceof Boolean) return null;
        if (raw instanceof Number) {
            double d = ((Number) raw).doubleValue();
            if (!(d > 0d) || Double.isNaN(d) || Double.isInfinite(d)) return null;
            long v = (long) d;
            if (v >= 19000101L && v <= 21001231L) return parseDateText(String.valueOf(v), endOfDay);
            if (v < 100000000000L) v *= 1000L;
            return (v >= MIN_VALID_MS && v <= MAX_VALID_MS) ? Long.valueOf(v) : null;
        }
        String s = String.valueOf(raw).trim();
        if (s.isEmpty() || "0".equals(s) || "null".equalsIgnoreCase(s)) return null;
        if (s.matches("^\\d+(\\.0+)?$")) {
            try {
                double d = Double.parseDouble(s);
                return parseTimeMs(Long.valueOf((long) d), endOfDay);
            } catch (Exception ignored) { return null; }
        }
        return parseDateText(s, endOfDay);
    }

    private static Long parseDateText(String raw, boolean endOfDay) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) return null;
        if (s.matches("^\\d{8}$")) {
            return parseWithPattern(s, "yyyyMMdd", endOfDay && true);
        }
        s = s.replace('T', ' ').replace('/', '-').replace('.', '-');
        if (s.endsWith("Z")) s = s.substring(0, s.length() - 1).trim();
        s = s.replaceAll("([+-]\\d{2}:?\\d{2})$", "").trim();
        if (s.matches("^\\d{4}-\\d{2}-\\d{2}$")) {
            return parseWithPattern(s, "yyyy-MM-dd", endOfDay);
        }
        if (s.matches("^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}$")) {
            return parseWithPattern(s, "yyyy-MM-dd HH:mm:ss", false);
        }
        if (s.matches("^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}$")) {
            return parseWithPattern(s, "yyyy-MM-dd HH:mm", false);
        }
        String t = s.replaceAll("\\.\\d+$", "").trim();
        if (t.matches("^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}$")) {
            return parseWithPattern(t, "yyyy-MM-dd HH:mm:ss", false);
        }
        return null;
    }

    private static Long parseWithPattern(String text, String pattern, boolean endOfDay) {
        try {
            SimpleDateFormat fmt = new SimpleDateFormat(pattern, Locale.US);
            fmt.setLenient(false);
            fmt.setTimeZone(BEIJING);
            Date d = fmt.parse(text);
            if (d == null) return null;
            long ms = d.getTime();
            if (endOfDay && pattern.equals("yyyy-MM-dd")) ms += 86399999L;
            if (pattern.equals("yyyyMMdd") && endOfDay) ms += 86399999L;
            if (ms < MIN_VALID_MS || ms > MAX_VALID_MS) return null;
            return Long.valueOf(ms);
        } catch (Exception e) {
            return null;
        }
    }
}