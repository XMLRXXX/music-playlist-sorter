"""Android WebView 页面 Playwright 冒烟：虚拟滚动、缓存命中、按需读取、局部更新与设置页文案。"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"

try:
    from playwright.sync_api import sync_playwright  # type: ignore
    _HAS_PLAYWRIGHT = True
except Exception:  # pragma: no cover - optional browser dependency
    sync_playwright = None
    _HAS_PLAYWRIGHT = False


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: D401
        return


def _seed_state() -> dict:
    now = int(time.time() * 1000)
    likes = [
        {"key": "晴天|周杰伦", "title": "晴天", "artist": "周杰伦", "album": "叶惠美", "year": "2003", "labels": [{"big": "流行 Pop", "small": "华语流行"}], "manual": True, "source": "manual", "songId": "1001", "songType": 0, "mid": "m1"},
        {"key": "起风了|买辣椒也用券", "title": "起风了", "artist": "买辣椒也用券", "album": "起风了", "year": "2017", "labels": [{"big": "其他 / 未分类", "small": "待定"}], "manual": False, "source": "rule", "songId": "1002", "songType": 0, "mid": "m2"},
    ]
    detail_tracks = [
        {"songId": str(2000 + i), "songType": 0, "mid": "m" + str(i), "title": "歌曲%03d" % i, "artist": "歌手%03d" % i, "album": "专辑", "year": "2020"}
        for i in range(1, 151)
    ]
    playlists = [
        {
            "id": "7001", "name": "缓存歌单", "count": 150, "tracks": [],
            "trackIds": [t["songId"] for t in detail_tracks], "specialType": 0, "subscribed": False, "songlistId": "",
            "detailTracks": detail_tracks, "detailFetchedAt": now, "detailLoaded": True,
        },
        {"id": "7002", "name": "未缓存歌单", "count": 2, "tracks": [], "trackIds": [], "specialType": 0, "subscribed": False, "songlistId": "", "detailTracks": [], "detailFetchedAt": 0, "detailLoaded": False},
    ]
    return {
        "schema": 4, "activePlatform": "netease",
        "netease": {"loggedIn": True, "nickname": "测试账号", "userId": "u1", "lastSyncAt": now, "vip": False},
        "qq": {"loggedIn": False, "nickname": "", "userId": "", "lastSyncAt": 0, "vip": False},
        "accountIds": {"netease": "u1", "qq": ""},
        "themePref": "light", "autoClassifyVersion": 8,
        "likes": likes, "playlists": playlists, "mapping": {},
    }


@unittest.skipUnless(_HAS_PLAYWRIGHT, "playwright unavailable")
class AndroidUiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(QuietHandler, directory=str(WWW))
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.pw = sync_playwright().start()
        launch_kwargs = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        candidates = [os.environ.get("MUSICSORTER_CHROMIUM", ""), shutil.which("chromium") or "", shutil.which("chromium-browser") or "", shutil.which("google-chrome") or ""]
        for path in candidates:
            if path and Path(path).exists():
                launch_kwargs["executable_path"] = path
                break
        cls.browser = cls.pw.chromium.launch(**launch_kwargs)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
        finally:
            cls.pw.stop()
            cls.httpd.shutdown()
            cls.httpd.server_close()

    def _open_page(self):
        context = self.browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2)
        state_json = json.dumps(_seed_state(), ensure_ascii=False)
        context.add_init_script(
            """
            (() => {
              try { localStorage.setItem('musicsorter_android_v1', %s); } catch (e) {}
              window.__calls = [];
              const record = (name) => (...args) => { window.__calls.push([name, ...args]); };
              const methods = ['ready','vibrate','haptic','setSystemBars','updateMediaSession','exportFile','copyText','openApp','neteaseAction','cancelNeteaseAction','cancelNeteaseTask','cancelNeteaseWrite','getCoverPalette','getPlayUrl','getTrackMeta','reportPlayback'];
              const bridge = {
                getSystemTheme: () => 'light',
                isDynamicColorSupported: () => false,
                getDynamicAccent: () => '',
                getNeteaseAccount: () => JSON.stringify({ loggedIn: true, nickname: '测试账号', userId: 'u1', vip: false }),
                getQqAccount: () => '{}',
                getInsets: () => '{}',
                getVipStatus: () => JSON.stringify({ loggedIn: false })
              };
              methods.forEach((m) => { bridge[m] = record(m); });
              window.AppBridge = bridge;
            })();
            """ % json.dumps(state_json, ensure_ascii=False)
        )
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(f"http://127.0.0.1:{self.port}/index.html", wait_until="load")
        page.wait_for_selector("#nav .nav-item")
        return context, page, errors

    def test_cache_virtual_scroll_local_selection_and_settings(self):
        context, page, errors = self._open_page()
        try:
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector('.library-seg-item[data-view="playlists"]')
            page.click('.library-seg-item[data-view="playlists"]')
            page.wait_for_selector('button.pl-list-row[data-id="7001"]')
            page.click('button.pl-list-row[data-id="7001"]')
            page.wait_for_selector('.pl-detail-vlist')
            # 命中 15 分钟缓存：直接显示详情，不触发 neteaseAction 网络读取
            calls = page.evaluate("window.__calls.map(c => c[0])")
            self.assertNotIn("neteaseAction", calls)
            rows_count = page.locator(".pl-detail-vlist .pl-track-row").count()
            self.assertLess(rows_count, 45)
            self.assertGreater(rows_count, 0)
            first_title = page.locator("#pl-detail-vlist-inner .pl-track-title").first.inner_text()
            self.assertTrue(first_title.startswith("歌曲"))

            # 勾选第一首：局部更新，不整页重绘、不丢选择条
            page.locator('.pl-detail-vlist .pl-track-row .row-more').first.click()
            page.wait_for_selector("#selection-bar .floating-bar")
            self.assertIn("已选 1 首", page.locator("#selection-bar").inner_text())
            self.assertIn("已选 1 首", page.locator(".pl-detail-page .list-meta-text").inner_text())

            # 全选当前：仍然局部更新，并且虚拟列表只保留可见窗口附近的行
            page.click('.pl-detail-page [data-action="playlist-select-all"]')
            self.assertIn("已选 150 首", page.locator("#selection-bar").inner_text())
            self.assertLess(page.locator(".pl-detail-vlist .pl-track-row").count(), 45)

            # 滚动到列表底部：虚拟窗口切换到最后一批歌曲
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(350)
            visible_titles = page.locator("#pl-detail-vlist-inner .pl-track-title").all_inner_texts()
            self.assertIn("歌曲150", visible_titles)
            self.assertLess(len(visible_titles), 45)

            # 返回后打开未缓存歌单：按需请求一次歌单详情，回调后写入缓存
            page.click('.pl-detail-page [data-action="playlist-back"]')
            page.wait_for_selector('button.pl-list-row[data-id="7002"]')
            page.evaluate("window.__calls = []")
            page.click('button.pl-list-row[data-id="7002"]')
            page.wait_for_timeout(120)
            action_calls = page.evaluate("window.__calls.filter(c => c[0] === 'neteaseAction').map(c => JSON.parse(c[1]))")
            self.assertEqual(len(action_calls), 1)
            self.assertEqual(action_calls[0]["action"], "fetchPlaylist")
            self.assertEqual(action_calls[0]["playlistId"], "7002")
            payload = {"ok": True, "playlistId": "7002", "name": "未缓存歌单", "count": 2,
                       "tracks": [{"songId": "9001", "title": "按需歌曲一", "artist": "歌手甲", "album": "", "year": ""},
                                  {"songId": "9002", "title": "按需歌曲二", "artist": "歌手乙", "album": "", "year": ""}],
                       "trackIds": ["9001", "9002"]}
            page.evaluate("(p) => window.__onNeteaseActionResult(JSON.stringify(p))", payload)
            page.wait_for_selector('.pl-track-row')
            self.assertIn("按需歌曲一", page.locator(".pl-detail-page").inner_text())
            cached = page.evaluate("""() => {
              const raw = JSON.parse(localStorage.getItem('musicsorter_android_v1') || '{}');
              const slices = Object.values(raw.profiles || {});
              for (const s of slices) {
                const pl = (s.playlists || []).find(p => String(p.id) === '7002');
                if (pl) return pl;
              }
              return null;
            }""")
            self.assertIsNotNone(cached)
            self.assertEqual(len(cached.get("detailTracks") or []), 2)
            self.assertGreater(int(cached.get("detailFetchedAt") or 0), 0)

            # 再返回并重新打开 7002：直接命中缓存，不再请求
            page.click('.pl-detail-page [data-action="playlist-back"]')
            page.wait_for_selector('button.pl-list-row[data-id="7002"]')
            page.evaluate("window.__calls = []")
            page.click('button.pl-list-row[data-id="7002"]')
            page.wait_for_selector('.pl-track-row')
            self.assertIn("按需歌曲一", page.locator(".pl-detail-page").inner_text())
            self.assertEqual(page.evaluate("window.__calls.filter(c => c[0] === 'neteaseAction').length"), 0)

            # 设置页版本与完整备份入口不再漂移
            page.click('#nav [data-tab="profile"]')
            page.wait_for_selector(".about-card")
            body = page.locator("#main").inner_text()
            js = (WWW / "app.js").read_text(encoding="utf-8")
            desktop_ver = re.search(r"const DESKTOP_VERSION = '([^']+)'", js).group(1)
            android_ver = re.search(r"const APP_VERSION = '([^']+)'", js).group(1)
            self.assertIn(f"桌面端 v{desktop_ver} · Android {android_ver}", body)
            self.assertIn("导出完整备份", body)
            self.assertIn("导入备份或桌面端数据", body)
            self.assertIn("本地存储", body)
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_likes_filter_updates_locally_without_page_enter_animation(self):
        context, page, errors = self._open_page()
        try:
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector('#likes-results')
            page.evaluate("document.querySelector('.library-page').__msMarker = 1")
            page.click('.segmented [data-action="filter"][data-filter="pending"]')
            page.wait_for_timeout(80)
            active = page.locator('.segmented [data-action="filter"].active').get_attribute("data-filter")
            self.assertEqual(active, "pending")
            # 同一页面 DOM 节点被复用（没有整页 innerHTML 重绘）
            marker = page.evaluate("document.querySelector('.library-page').__msMarker || 0")
            self.assertEqual(marker, 1)
            self.assertEqual(errors, [])
        finally:
            context.close()


    def test_hig_shell_playlist_views_and_modal_focus(self):
        context, page, errors = self._open_page()
        try:
            # 曲库歌曲行：补上渐变封面首字
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector(".song-cover")
            self.assertGreaterEqual(page.locator(".song-cover-letter").count(), 2)

            # 歌单默认双列大封面：封面接近卡片内宽，不是 40px 小图标
            page.click('.library-seg-item[data-view="playlists"]')
            page.wait_for_selector(".pl-grid")
            self.assertGreaterEqual(page.locator(".pl-grid-card").count(), 2)
            card = page.locator(".pl-grid-card").first.bounding_box()
            cover = page.locator(".pl-grid-card .pl-grid-cover").first.bounding_box()
            self.assertIsNotNone(card)
            self.assertIsNotNone(cover)
            self.assertGreater(cover["width"], card["width"] - 30)
            self.assertAlmostEqual(cover["width"], cover["height"], delta=2)

            # 切换紧凑列表并持久化；重载后仍保持列表视图
            page.click('[data-action="pl-view-toggle"]')
            page.wait_for_selector(".settings-card .pl-list-row")
            self.assertEqual(page.evaluate("localStorage.getItem('musicsorter_android_plview_v1')"), "list")
            page.reload(wait_until="load")
            page.wait_for_selector("#nav .nav-item")
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector('.library-seg-item[data-view="playlists"]')
            page.click('.library-seg-item[data-view="playlists"]')
            page.wait_for_selector('button.pl-list-row[data-id="7001"]')
            self.assertEqual(page.locator(".pl-grid").count(), 0)
            page.click('[data-action="pl-view-toggle"]')
            page.wait_for_selector(".pl-grid")
            self.assertEqual(page.evaluate("localStorage.getItem('musicsorter_android_plview_v1')"), "grid")

            # 喜欢页播放：新版迷你栏为封面、喜欢、播放、下一首，均 ≥44px
            page.click('.library-seg-item[data-view="likes"]')
            page.wait_for_selector(".song-main")
            page.locator(".song-main").first.click()
            page.wait_for_selector(".player-bar")
            page.wait_for_timeout(180)
            mini_controls = ["#player-mini-art", "#player-mini-like", ".player-btn.primary", '[data-action="player-next"]']
            for sel in mini_controls:
                box = page.locator(sel).first.bounding_box()
                self.assertIsNotNone(box, sel)
                self.assertGreaterEqual(round(box["width"]), 44, sel)
                self.assertGreaterEqual(round(box["height"]), 44, sel)
            like = page.locator("#player-mini-like")
            self.assertIn(like.get_attribute("aria-pressed"), ("true", "false"))
            self.assertEqual(page.locator("#player-mini-like + .player-btn.primary").count(), 1)

            # 全屏播放页：大专辑封面构图，旧唱片机结构移除
            page.click("#player-mini-art")
            page.wait_for_selector(".fp-full")
            page.wait_for_timeout(320)
            art = page.locator(".fp-artwork").bounding_box()
            self.assertGreater(art["width"], 200)
            self.assertAlmostEqual(art["width"], art["height"], delta=2)
            self.assertEqual(page.locator(".fp-cover-art").count(), 1)
            self.assertEqual(page.locator(".fp-deck").count(), 0)
            page.click(".fp-close")
            page.wait_for_timeout(300)

            # 弹层焦点：打开聚焦关闭按钮、背景 inert、Tab 不逃逸、Escape 后焦点回到触发按钮
            opener_sel = '[data-action="open-likes-tools"]'
            page.click(opener_sel)
            page.wait_for_selector(".sheet")
            page.wait_for_timeout(140)
            active = page.evaluate("document.activeElement.className || ''")
            self.assertIn("sheet-close", active)
            self.assertTrue(page.evaluate("document.querySelector('#main').hasAttribute('inert')"))
            page.keyboard.press("Tab")
            self.assertTrue(page.evaluate("document.querySelector('#sheet-root').contains(document.activeElement)"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(160)
            self.assertFalse(page.evaluate("document.querySelector('#main').hasAttribute('inert')"))
            self.assertTrue(page.evaluate("(sel) => document.activeElement.matches(sel)", opener_sel))

            # 360px 宽：迷你栏不挤压到 42px，页面没有横向溢出
            page.set_viewport_size({"width": 360, "height": 800})
            page.wait_for_timeout(160)
            for sel in mini_controls:
                box = page.locator(sel).first.bounding_box()
                self.assertIsNotNone(box, sel)
                self.assertGreaterEqual(round(box["width"]), 44, "360px " + sel)
                self.assertGreaterEqual(round(box["height"]), 44, "360px " + sel)
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"),
                page.evaluate("window.innerWidth"),
            )
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_wizard_exclude_artist_flow(self):
        context, page, errors = self._open_page()
        try:
            # 进入第 3 步「分类与筛选」
            page.click('#nav [data-tab="wizard"]')
            page.wait_for_selector('#main [data-action="wz-next"]')
            page.click('#main [data-action="wz-next"]')
            page.wait_for_timeout(120)
            page.click('#main [data-action="wz-next"]')
            page.wait_for_selector('.wizard-filter-card')
            self.assertIn("命中 2 首歌曲", page.locator(".wizard-result-title").inner_text())

            # 打开剔除歌手弹层，搜索并勾选周杰伦
            page.click('[data-action="open-wizard-exclude-artist"]')
            page.wait_for_selector('#wz-exclude-artist-body')
            self.assertEqual(page.locator('.sheet-title').inner_text(), "选择要剔除的歌手")
            page.fill('#wz-exclude-artist-search', '周')
            page.wait_for_timeout(80)
            self.assertEqual(page.locator('.wz-artist-list .wz-artist-name').all_inner_texts(), ["周杰伦"])
            page.click('.wz-artist-item[data-artist="周杰伦"]')
            self.assertIn("周杰伦", page.locator('.selected-tag').inner_text())
            self.assertIn("已剔除歌手（1）", page.locator('#wz-exclude-artist-body').inner_text())
            page.click('.sheet-close')
            page.wait_for_timeout(160)

            # 列表只剩买辣椒也用券，摘要与剔除数量同步更新
            row_text = page.locator('[data-action="open-wizard-exclude-artist"]').inner_text()
            self.assertIn("已剔除：周杰伦", row_text)
            self.assertIn("命中 1 首歌曲", page.locator(".wizard-result-title").inner_text())
            result_sub = page.locator(".wizard-result-sub").inner_text()
            self.assertIn("剔除歌手：周杰伦", result_sub)
            self.assertIn("已剔除 1 首", result_sub)
            self.assertEqual(page.locator('.wz-song-title').all_inner_texts(), ["起风了"])

            # 下一步自动生成的歌单方案沿用剔除条件
            page.click('#main [data-action="wz-next"]')
            page.wait_for_selector('.scheme-card')
            self.assertIn("剔除歌手：周杰伦", page.locator('.scheme-card').first.inner_text())
            self.assertIn("命中 1 首", page.locator('.scheme-card').first.inner_text())
            stored = page.evaluate(
                "() => { const raw = JSON.parse(localStorage.getItem('musicsorter_android_v1'));"
                " const p = Object.values(raw.profiles || {})[0] || {};"
                " return (p.wizard && p.wizard.schemes && p.wizard.schemes[0] && p.wizard.schemes[0].filter) || null; }"
            )
            self.assertEqual((stored or {}).get("excludeArtists"), ["周杰伦"])
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_divider_rules_do_not_tint_whole_rows(self):
        context, page, errors = self._open_page()
        try:
            # 分类与筛选第 3 步：流派与歌手两行都应是透明底，不能整行染灰
            page.click('#nav [data-tab="wizard"]')
            page.wait_for_selector('#main [data-action="wz-next"]')
            page.click('#main [data-action="wz-next"]')
            page.wait_for_timeout(120)
            page.click('#main [data-action="wz-next"]')
            page.wait_for_selector('.wizard-filter-card')
            def wizard_row_bgs():
                return page.evaluate(
                    "Array.from(document.querySelectorAll('.wizard-filter-card .setting-row')).map(b => getComputedStyle(b).backgroundColor)"
                )
            self.assertEqual(wizard_row_bgs(), ["rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"])

            # 打开并关闭歌手弹层后，行背景仍保持干净
            page.click('[data-action="open-wizard-artist"]')
            page.wait_for_selector('#sheet-root .sheet-close')
            page.click('#sheet-root .sheet-close')
            page.wait_for_timeout(180)
            self.assertEqual(wizard_row_bgs(), ["rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"])

            # 深色模式同样不整行渲染成分隔线底色
            page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
            page.wait_for_timeout(80)
            self.assertEqual(wizard_row_bgs(), ["rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"])
            page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")

            # 歌单详情：除选中/播放行外，其余曲目行保持透明底，仅保留 1px 分隔线
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector('.library-seg-item[data-view="playlists"]')
            page.click('.library-seg-item[data-view="playlists"]')
            page.wait_for_selector('button.pl-list-row[data-id="7001"]')
            page.click('button.pl-list-row[data-id="7001"]')
            page.wait_for_selector('.pl-track-row')
            track_bgs = page.evaluate(
                "Array.from(document.querySelectorAll('.pl-track-row')).slice(1).map(r => getComputedStyle(r).backgroundColor)"
            )
            self.assertGreater(len(track_bgs), 0)
            self.assertEqual(set(track_bgs), {"rgba(0, 0, 0, 0)"})

            # 设置页全部 setting-row 同样应透明，只由 ::before 负责分隔线
            page.click('#nav [data-tab="profile"]')
            page.wait_for_selector('.settings-card .setting-row')
            setting_bgs = page.evaluate(
                "Array.from(document.querySelectorAll('.settings-card .setting-row')).map(r => getComputedStyle(r).backgroundColor)"
            )
            self.assertGreater(len(setting_bgs), 2)
            self.assertEqual(set(setting_bgs), {"rgba(0, 0, 0, 0)"})
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_artist_page_from_player_and_compact_letter_covers(self):
        context, page, errors = self._open_page()
        try:
            page.click('#nav [data-tab="library"]')
            page.wait_for_selector('.song-cover-list')
            box = page.locator('.song-cover-list').first.bounding_box()
            self.assertIsNotNone(box)
            self.assertAlmostEqual(box["width"], 30, delta=0.5)
            self.assertAlmostEqual(box["height"], 30, delta=0.5)

            page.locator('.song-main').first.click()
            page.wait_for_selector('.player-info.player-open-btn')
            page.locator('.player-info.player-open-btn').click()
            page.wait_for_selector('.fp-full')
            self.assertIn("周杰伦", page.locator('.fp-player-page .fp-artist').inner_text())

            page.locator('.fp-player-page .fp-artist').click()
            page.wait_for_selector('#artist-page')
            self.assertIn("周杰伦", page.locator('#artist-page').inner_text())
            self.assertIn("1 首歌曲", page.locator('#artist-page .artist-stats').inner_text())

            page.click('.artist-tab[data-tab="albums"]')
            page.wait_for_selector('.artist-album-card')
            self.assertEqual(page.locator('.artist-album-card').count(), 1)
            page.locator('.artist-album-card').first.click()
            page.wait_for_selector('.artist-album-filter')
            self.assertIn("叶惠美", page.locator('.artist-album-filter').inner_text())
            self.assertEqual(page.locator('.artist-track').count(), 1)
            page.click('[data-action="artist-clear-album"]')
            page.wait_for_timeout(120)

            page.fill('#artist-search-input', '不存在的歌')
            page.wait_for_selector('#artist-tab-results .artist-empty')
            page.click('[data-action="artist-reset-filters"]')
            page.wait_for_selector('.artist-track')

            # 返回键先关歌手页，播放页保留；再按一次才退出播放页
            page.evaluate("window.__handleBack()")
            page.wait_for_timeout(120)
            self.assertEqual(page.locator('#artist-page').count(), 0)
            self.assertEqual(page.locator('.fp-full').count(), 1)
            page.evaluate("window.__handleBack()")
            page.wait_for_timeout(450)
            self.assertEqual(page.locator('.fp-full').count(), 0)
            self.assertEqual(errors, [])
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
