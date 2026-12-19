package com.xmlrxxx.musicsorter;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * 跨平台歌单搬家：读取源平台歌单 → 在目标平台搜索匹配歌曲 → 新建同名歌单并追加写入。
 * 只新建目标歌单，不修改/删除源平台歌单，也不动目标平台已有歌单。
 */
public class PlaylistTransfer {
    public interface Progress { void onProgress(String msg); }
    public interface CancelCheck { boolean isCancelled(); }

    private static final int MATCH_LIMIT = 6;
    private static final int UNMATCHED_STORE_LIMIT = 50;

    private final QqClient qq;
    private final NeteaseClient netease;

    public PlaylistTransfer(QqClient qq, NeteaseClient netease) {
        this.qq = qq;
        this.netease = netease;
    }

    public JSONObject run(JSONObject req, Progress progress, CancelCheck cancel) {
        JSONObject out = new JSONObject();
        JSONArray results = new JSONArray();
        boolean cancelled = false;
        boolean fatal = false;
        String fatalMessage = "";
        try {
            String from = req == null ? "" : req.optString("from", "");
            if (!"qq".equals(from) && !"netease".equals(from)) {
                out.put("ok", false);
                out.put("message", "来源平台无效");
                return out;
            }
            boolean toQq = "netease".equals(from);
            JSONArray playlists = req.optJSONArray("playlists");
            if (playlists == null || playlists.length() == 0) {
                out.put("ok", false);
                out.put("message", "没有选择要导入的歌单");
                return out;
            }
            for (int pi = 0; pi < playlists.length(); pi++) {
                if (isCancelled(cancel)) { cancelled = true; break; }
                JSONObject pl = playlists.optJSONObject(pi);
                if (pl == null) continue;
                String srcId = pl.optString("id", "");
                String srcSonglist = pl.optString("songlistId", "");
                String srcName = safeName(pl.optString("name", "未命名歌单"));
                JSONObject item = new JSONObject();
                item.put("name", srcName);
                item.put("from", from);
                item.put("to", toQq ? "qq" : "netease");
                boolean itemDone = false;
                try {
                    report(progress, "正在读取歌单「" + srcName + "」…");
                    JSONArray srcTracks;
                    if (toQq) {
                        JSONObject detail = netease.fetchPlaylistRows(srcId,
                                msg -> report(progress, msg),
                                () -> isCancelled(cancel));
                        srcTracks = detail == null ? null : detail.optJSONArray("tracks");
                    } else {
                        JSONObject detail = qq.fetchPlaylistForTransfer(srcId, srcSonglist,
                                msg -> report(progress, msg),
                                () -> isCancelled(cancel));
                        srcTracks = detail == null ? null : detail.optJSONArray("tracks");
                    }
                    if (srcTracks == null) srcTracks = new JSONArray();
                    int total = srcTracks.length();
                    item.put("total", total);
                    if (total == 0) {
                        item.put("matched", 0);
                        item.put("unmatchedCount", 0);
                        item.put("message", "源歌单为空");
                        results.put(item);
                        continue;
                    }

                    JSONArray matched = new JSONArray();
                    JSONArray unmatched = new JSONArray();
                    Set<String> seenTarget = new HashSet<>();
                    int unmatchedCount = 0;
                    String targetLabel = toQq ? "QQ 音乐" : "网易云音乐";
                    for (int ti = 0; ti < total; ti++) {
                        if (isCancelled(cancel)) { cancelled = true; break; }
                        JSONObject tr = srcTracks.optJSONObject(ti);
                        if (tr == null) continue;
                        String title = tr.optString("title", "").trim();
                        String artist = tr.optString("artist", "").trim();
                        report(progress, "正在" + targetLabel + "搜索 " + (ti + 1) + "/" + total + "：" +
                                (title.isEmpty() ? "未知歌曲" : title) + (artist.isEmpty() ? "" : " - " + artist));
                        JSONObject best = null;
                        if (toQq) {
                            JSONObject cand = qq.matchSongForTransfer(tr, () -> isCancelled(cancel));
                            if (cand != null) {
                                String sid = cand.optString("songId", "").trim();
                                if (isDigits(sid) && seenTarget.add(sid)) {
                                    best = new JSONObject();
                                    best.put("songId", sid);
                                    best.put("title", cand.optString("title", title));
                                    best.put("artist", cand.optString("artist", artist));
                                    best.put("album", cand.optString("album", ""));
                                    best.put("year", cand.optString("year", ""));
                                    best.put("songType", cand.optInt("songType", 0));
                                    best.put("mid", cand.optString("mid", ""));
                                }
                            }
                        } else {
                            String cleanArtist = cleanArtistForQuery(artist);
                            String query = (title + " " + cleanArtist).trim();
                            JSONArray cands = netease.searchSongsForTransfer(query, MATCH_LIMIT, () -> isCancelled(cancel));
                            best = pickBestNetease(title, artist, cands);
                            // 首轮“歌名 + 歌手”没命中时，用纯歌名再搜索一轮（最多 10 条）提高翻唱/别名场景的召回
                            if (best == null && !cleanArtist.isEmpty()) {
                                cands = netease.searchSongsForTransfer(title, 10, () -> isCancelled(cancel));
                                best = pickBestNetease(title, artist, cands);
                            }
                            if (best != null) {
                                String sid = best.optString("songId", "").trim();
                                if (!isDigits(sid) || !seenTarget.add(sid)) best = null;
                            }
                        }
                        if (best != null) {
                            matched.put(best);
                        } else {
                            unmatchedCount++;
                            if (unmatched.length() < UNMATCHED_STORE_LIMIT) {
                                JSONObject u = new JSONObject();
                                u.put("title", title);
                                u.put("artist", artist);
                                u.put("reason", "未找到匹配歌曲");
                                unmatched.put(u);
                            }
                        }
                        if (!toQq) sleepCancellable(120L, cancel);
                    }
                    item.put("matched", matched.length());
                    item.put("unmatchedCount", unmatchedCount);
                    if (unmatched.length() > 0) item.put("unmatched", unmatched);
                    if (unmatchedCount > unmatched.length()) item.put("unmatchedTruncated", true);
                    if (cancelled) {
                        item.put("message", "已停止");
                        results.put(item);
                        break;
                    }
                    if (matched.length() == 0) {
                        item.put("message", "没有匹配到可导入的歌曲");
                        results.put(item);
                        continue;
                    }

                    String targetName = clampPlaylistName(srcName);
                    item.put("targetName", targetName);
                    JSONObject group = new JSONObject();
                    group.put("schemeId", "transfer-" + pi);
                    group.put("category", "跨平台歌单导入");
                    group.put("playlistId", "");
                    group.put("playlistName", targetName);
                    group.put("createName", targetName);
                    group.put("songs", matched);
                    JSONArray groups = new JSONArray();
                    groups.put(group);
                    JSONObject plan = new JSONObject();
                    plan.put("groups", groups);

                    report(progress, "正在" + targetLabel + "新建歌单「" + targetName + "」并写入 " +
                            matched.length() + " 首…");
                    JSONObject wres;
                    if (toQq) {
                        wres = qq.writePlan(plan, msg -> report(progress, msg), () -> isCancelled(cancel));
                    } else {
                        wres = netease.writePlan(plan, msg -> report(progress, msg), () -> isCancelled(cancel));
                    }
                    JSONArray groupsOut = wres == null ? null : wres.optJSONArray("groups");
                    JSONObject g0 = groupsOut != null && groupsOut.length() > 0 ? groupsOut.optJSONObject(0) : null;
                    String createdId = g0 != null ? g0.optString("playlistId", "") : "";
                    String createdName = g0 != null && !g0.optString("playlistName", "").isEmpty()
                            ? g0.optString("playlistName", targetName) : targetName;
                    int added = g0 != null ? g0.optInt("ok", 0) : (wres == null ? 0 : wres.optInt("totalOk", 0));
                    int writeFailed = g0 != null ? g0.optInt("failedCount", 0)
                            : (wres == null ? matched.length() : wres.optInt("totalFailed", 0));
                    item.put("createdId", createdId);
                    item.put("createdName", createdName);
                    item.put("added", added);
                    item.put("writeFailed", writeFailed);
                    boolean wCancel = wres != null && wres.optBoolean("cancelled", false);
                    boolean risk = wres != null && wres.optBoolean("riskBlocked", false);
                    if (risk) {
                        String riskMsg = wres.optString("riskError", "目标平台触发风控，已停止写入");
                        item.put("riskBlocked", true);
                        item.put("message", riskMsg);
                        item.put("ok", false);
                        results.put(item);
                        fatal = true;
                        fatalMessage = riskMsg;
                        itemDone = true;
                        break;
                    }
                    if (wCancel) {
                        item.put("ok", added > 0);
                        item.put("message", "已停止写入（已写入 " + added + " 首）");
                        results.put(item);
                        cancelled = true;
                        break;
                    }
                    if (added <= 0 && writeFailed > 0) {
                        item.put("ok", false);
                        item.put("message", createdId.isEmpty() ? "目标歌单创建失败" : "歌曲写入失败");
                    } else {
                        item.put("ok", true);
                        if (writeFailed > 0) item.put("message", "部分歌曲写入失败（" + writeFailed + " 首）");
                    }
                    results.put(item);
                    itemDone = true;
                } catch (QqClient.QqException e) {
                    if (e.cancelled) {
                        cancelled = true;
                        item.put("message", "已停止");
                        results.put(item);
                        break;
                    }
                    if (e.expired) {
                        fatal = true;
                        fatalMessage = e.getMessage() == null ? "QQ 音乐登录已失效" : e.getMessage();
                        item.put("ok", false);
                        item.put("message", fatalMessage);
                        results.put(item);
                        break;
                    }
                    item.put("ok", false);
                    item.put("message", e.getMessage() == null ? "QQ 音乐操作失败" : e.getMessage());
                    results.put(item);
                } catch (NeteaseClient.CancelledException e) {
                    cancelled = true;
                    item.put("message", "已停止");
                    results.put(item);
                    break;
                } catch (NeteaseClient.NeteaseException e) {
                    if (e.risk) {
                        fatal = true;
                        fatalMessage = e.getMessage() == null ? "网易云触发风控" : e.getMessage();
                        item.put("ok", false);
                        item.put("riskBlocked", true);
                        item.put("message", fatalMessage);
                        results.put(item);
                        break;
                    }
                    item.put("ok", false);
                    item.put("message", e.getMessage() == null ? "网易云操作失败" : e.getMessage());
                    results.put(item);
                } catch (Exception e) {
                    item.put("ok", false);
                    item.put("message", e.getMessage() == null ? "导入失败" : e.getMessage());
                    results.put(item);
                }
                if (!itemDone && cancelled) break;
            }

            int totalMatched = 0, totalAdded = 0, totalUnmatched = 0;
            for (int i = 0; i < results.length(); i++) {
                JSONObject r = results.optJSONObject(i);
                if (r == null) continue;
                totalMatched += r.optInt("matched", 0);
                totalAdded += r.optInt("added", 0);
                totalUnmatched += r.optInt("unmatchedCount", 0);
            }
            out.put("ok", !fatal);
            if (fatal) out.put("message", fatalMessage);
            out.put("fatal", fatal);
            out.put("cancelled", cancelled);
            out.put("results", results);
            out.put("totalMatched", totalMatched);
            out.put("totalAdded", totalAdded);
            out.put("totalUnmatched", totalUnmatched);
            return out;
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("message", e.getMessage() == null ? "跨平台导入失败" : e.getMessage());
                out.put("results", results);
            } catch (Exception ignored) {}
            return out;
        }
    }

    private static void report(Progress progress, String msg) {
        if (progress != null && msg != null) {
            try { progress.onProgress(msg); } catch (Exception ignored) {}
        }
    }

    private static boolean isCancelled(CancelCheck cancel) {
        return cancel != null && cancel.isCancelled();
    }

    private static String safeName(String name) {
        String n = name == null ? "" : name.replaceAll("[\\r\\n\\t]+", " ").trim();
        if (n.isEmpty()) n = "未命名歌单";
        if (n.length() > 60) n = n.substring(0, 60);
        return n;
    }

    private static String clampPlaylistName(String name) {
        String n = safeName(name);
        if (n.length() > 40) n = n.substring(0, 40).trim();
        if (n.isEmpty()) n = "导入歌单";
        return n;
    }

    private static void sleepCancellable(long ms, CancelCheck cancel) throws NeteaseClient.CancelledException {
        long end = System.currentTimeMillis() + ms;
        while (System.currentTimeMillis() < end) {
            if (isCancelled(cancel)) throw new NeteaseClient.CancelledException();
            long remain = end - System.currentTimeMillis();
            if (remain <= 0) break;
            try {
                Thread.sleep(Math.min(50L, remain));
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new NeteaseClient.CancelledException();
            }
        }
        if (isCancelled(cancel)) throw new NeteaseClient.CancelledException();
    }

    private static boolean isDigits(String s) {
        return s != null && s.matches("\\d+");
    }

    // ---------------- 网易云候选匹配 ----------------
    private static JSONObject pickBestNetease(String title, String artist, JSONArray cands) {
        if (cands == null || cands.length() == 0) return null;
        JSONObject best = null;
        double bestScore = -1.0;
        for (int i = 0; i < cands.length(); i++) {
            JSONObject c = cands.optJSONObject(i);
            if (c == null) continue;
            String sid = c.optString("songId", "").trim();
            if (!isDigits(sid)) continue;
            String ct = c.optString("title", "");
            String ca = c.optString("artist", "");
            double ts = titleSimilarity(title, ct);
            boolean am = artistMatches(artist, ca);
            boolean artistUnknown = cleanArtistForQuery(artist).isEmpty();
            double threshold = artistUnknown ? 0.85 : 0.75;
            if (ts < threshold) continue;
            // 非未知歌手时要求歌手至少部分匹配，避免把同名翻唱/伴奏版本误当成原曲
            if (!artistUnknown && !am) continue;
            double score = ts * 2.0 + (am ? 1.5 : 0.0) + (1.0 - Math.min(1.0, i * 0.05));
            if (score > bestScore) {
                bestScore = score;
                best = c;
            }
        }
        return best;
    }

    private static String normalizeForMatch(String v) {
        if (v == null) return "";
        String t;
        try {
            t = Normalizer.normalize(v, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT);
        } catch (Exception e) {
            t = v.toLowerCase(Locale.ROOT);
        }
        t = t.replaceAll("[（(\\[【].*?[）)\\]】]", " ");
        t = t.replaceAll("(?i)\\bfeat\\.?\\s*.*$", " ");
        t = t.replaceAll("[\\s·•・._\\-—–'\"“”‘’!?！？,，。、/\\\\&＆:：]", "");
        return t.trim();
    }

    private static String coreTitleForMatch(String title) {
        if (title == null) return "";
        String t = title;
        // 去掉括号里常见版本标注后再比一次，如（Live）（伴奏）（Remix）
        String noBracket = t.replaceAll("[（(\\[【].*?[）)\\]】]", " ");
        return normalizeForMatch(noBracket);
    }

    private static String cleanArtistForQuery(String artist) {
        if (artist == null) return "";
        String a = artist.trim();
        if ("未知歌手".equals(a) || "unknown".equalsIgnoreCase(a)) return "";
        return a;
    }

    /** 歌手名保留括号内别名（如「冯沁苑(买辣椒也用券)」），只去掉标点空白。 */
    private static String normalizeArtistFull(String v) {
        if (v == null) return "";
        String t;
        try {
            t = Normalizer.normalize(v, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT);
        } catch (Exception e) {
            t = v.toLowerCase(Locale.ROOT);
        }
        t = t.replaceAll("(?i)\\bfeat\\.?\\s*.*$", " ");
        return t.replaceAll("[\\s·•・._\\-—–'\"“”‘’!?！？,，。、/\\\\&＆:：()（）\\[\\]【】]", "").trim();
    }

    private static void addArtistTokens(String raw, List<String> out) {
        if (raw == null || raw.trim().isEmpty()) return;
        String[] parts = raw.split("[/、,&，；;]|\\bfeat\\.?\\b");
        for (String p : parts) {
            String n = normalizeArtistFull(p);
            if (!n.isEmpty() && !out.contains(n)) out.add(n);
        }
    }

    private static List<String> artistTokens(String artist) {
        List<String> out = new ArrayList<>();
        if (artist == null) return out;
        String raw;
        try {
            raw = Normalizer.normalize(artist, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT);
        } catch (Exception e) {
            raw = artist.toLowerCase(Locale.ROOT);
        }
        addArtistTokens(raw, out);
        addArtistTokens(stripBrackets(raw), out);
        // 括号里的别名单独作为 token，例如「冯沁苑(买辣椒也用券)」里的「买辣椒也用券」
        try {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("[（(\\[【](.*?)[）)\\]】]").matcher(raw);
            while (m.find()) addArtistTokens(m.group(1), out);
        } catch (Exception ignored) {}
        return out;
    }

    private static boolean artistMatches(String targetArtist, String candidateArtist) {
        String a = normalizeArtistFull(targetArtist);
        String b = normalizeArtistFull(candidateArtist);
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

    private static String stripBrackets(String v) {
        if (v == null) return "";
        return v.replaceAll("[（(\\[【].*?[）)\\]】]", " ").trim();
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

    private static double textSimilarity(String a, String b) {
        if (a == null) a = "";
        if (b == null) b = "";
        if (a.isEmpty() && b.isEmpty()) return 1.0;
        if (a.isEmpty() || b.isEmpty()) return 0.0;
        int max = Math.max(a.length(), b.length());
        return 1.0 - ((double) editDistance(a, b) / (double) max);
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
}