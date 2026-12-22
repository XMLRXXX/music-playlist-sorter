"""Android 0.5.36：歌词光斑动画、原生播放打断恢复与混音开关。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "android/app/src/main/assets/www"
JAVA = ROOT / "android/app/src/main/java/com/xmlrxxx/musicsorter"


class AndroidV0536Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (WWW / "app.js").read_text(encoding="utf-8")
        cls.css = (WWW / "style.css").read_text(encoding="utf-8")
        cls.manifest = (ROOT / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        cls.main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        cls.service = (JAVA / "PlaybackService.java").read_text(encoding="utf-8")

    def test_version_chain_and_changelog(self):
        code = int(re.search(r'android:versionCode="(\d+)"', self.manifest).group(1))
        version = re.search(r'android:versionName="([^"]+)"', self.manifest).group(1)
        self.assertGreaterEqual(code, 61)
        self.assertGreaterEqual(tuple(int(x) for x in version.split(".")), (0, 5, 36))
        self.assertIn(f"const APP_VERSION = '{version}';", self.js)
        self.assertIn(f"MusicSorter-Android-v{version}.apk", (ROOT / "README.md").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## Android 手机版 0.5.36", changelog)
        self.assertLess(changelog.index("## Android 手机版 0.5.36"), changelog.index("## Android 手机版 0.5.35"))
        self.assertEqual(self.css.count("{"), self.css.count("}"), "style.css 花括号不平衡")

    def test_lyrics_blobs_animate_with_visible_drift_scale_and_pause(self):
        for marker in [
            ".fp-lyrics-blob {", ".fp-lyrics-blob-a {", ".fp-lyrics-blob-b {", ".fp-lyrics-blob-c {",
            "@keyframes fp-lyrics-blob-a", "@keyframes fp-lyrics-blob-b", "@keyframes fp-lyrics-blob-c",
            "animation: fp-lyrics-blob-a 13s", "animation: fp-lyrics-blob-b 19s", "animation: fp-lyrics-blob-c 23s",
            ".fp-motion-paused .fp-lyrics-blob", "animation-play-state: paused !important",
            "--fp-lyrics-glow", "prefers-reduced-motion: reduce",
        ]:
            self.assertIn(marker, self.css)
        for name in ("a", "b", "c"):
            block = self.css.split(f"@keyframes fp-lyrics-blob-{name}", 1)[1].split("}", 1)[0]
            self.assertIn("translate3d", block)
            self.assertIn("scale(", block)
            self.assertIn("opacity", block)
        # 三个独立光斑节点，尺寸不再固定
        for cls in ("fp-lyrics-blob-a", "fp-lyrics-blob-b", "fp-lyrics-blob-c"):
            self.assertIn(f'class="fp-lyrics-blob {cls}"', self.js)
        self.assertIn("document.documentElement.classList.toggle('fp-motion-paused', document.hidden);", self.js)
        self.assertIn("classList.toggle('fp-motion-paused', document.hidden);", self.js)

    def test_native_audio_bridge_and_events(self):
        for marker in [
            "function hasNativeAudio()", "function syncNativeMixSetting()", "function toggleMixWithOthers()",
            "bridge.nativeAudioLoad(JSON.stringify({", "bridge.nativeAudioPlay(", "bridge.nativeAudioPause(",
            "bridge.nativeAudioStop()", "bridge.nativeAudioSeekTo(", "bridge.setMixWithOthers(",
            "platform: vipPlat", "startMs: Math.round(player.currentTime * 1000)",
            "autoPlay: !!shouldPlay", "fadeInMs: FADE_IN_MS",
            "function handleNativeAudioEvent(res)", "window.__onNativeAudio = function",
            "if (ev === 'prepared')", "if (ev === 'playing')", "if (ev === 'progress')",
            "if (ev === 'paused')", "if (ev === 'ended')", "if (ev === 'error')",
            "function setupAudioEvents() {\n    if (hasNativeAudio()) return;",
            "mixWithOthers: false", "与其他应用同时播放", 'data-action="toggle-mix"',
            "case 'toggle-mix': toggleMixWithOthers(); break;",
        ]:
            self.assertIn(marker, self.js)
        # 原生播放时不再给 HTML audio 赋 src，避免双路播放
        self.assertIn("if (hasNativeAudio()) {\n      if (!url) {", self.js)
        self.assertIn("bridge.nativeAudioLoad(JSON.stringify({", self.js)
        # 设置项出现在“播放”分组
        self.assertIn('<div class="section-label">播放</div>', self.js)
        self.assertIn("state.mixWithOthers = !state.mixWithOthers;", self.js)

    def test_playback_service_focus_recovery_and_mix_mode(self):
        for marker in [
            "public interface AudioEventListener", "public static void setAudioEventListener",
            "public static void loadUrl(Context context, String payloadJson)",
            "public static void play(Context context, int fadeInMs)",
            "public static void pause(Context context, int fadeOutMs)",
            "public static void stopAudio(Context context)",
            "public static void seekTo(Context context, long positionMs)",
            "public static void setMixWithOthers(Context context, boolean mix)",
            "public static boolean isMixWithOthers(Context context)",
            'PREF_MIX_WITH_OTHERS = "mix_with_others"', ".setUsage(AudioAttributes.USAGE_MEDIA)",
            ".setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)",
            "setOnAudioFocusChangeListener(focusChangeListener, mainHandler)",
            "AudioManager.AUDIOFOCUS_GAIN", "AudioManager.AUDIOFOCUS_LOSS_TRANSIENT",
            "AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK", "AudioManager.AUDIOFOCUS_LOSS:",
            "resumeOnFocusGain = true", "resumeOnFocusGain = false",
            "startNativePlayback(true, 180, false)", "duckFactor = 0.25f", "duckFactor = 1f",
            "setVolume(", "player.setVolume(0f, 0f)", "prepareAsync()", "setWakeMode(",
            "ACTION_AUDIO_BECOMING_NOISY", "private void applyMixMode(boolean mix)",
            "private void pauseInternal(int fadeMs, String reason, boolean keepFocus, boolean keepPlayWhenReady)",
            "private void releaseNativePlayer()", "private void seekNative(long positionMs)",
            "emitAudioEvent(\"paused\"", "emitAudioEvent(\"playing\"", "emitAudioEvent(\"error\"",
            'out.put("requestId"', 'out.put("event", event)',
        ]:
            self.assertIn(marker, self.service)
        # 混音开关读取持久化状态并在创建时应用
        self.assertIn("mixWithOthers = isMixWithOthers(this);", self.service)
        # 被打断暂停时保留播放意图，焦点回来才续播；手动暂停清掉意图
        pause_entry = self.service[self.service.index("public static void pause(Context context"):]
        pause_entry = pause_entry[:pause_entry.index("}\n\n", pause_entry.index("public static void pause")) + 2]
        self.assertIn('pauseInternal(Math.max(0, fadeOutMs), "user", false, false)', pause_entry)
        # 释放/停止清理进度与淡入定时器
        self.assertIn("stopProgressUpdates();", self.service)
        self.assertIn("fadeToken++;", self.service)

    def test_main_activity_registers_listener_and_exposes_bridge(self):
        for marker in [
            "PlaybackService.setAudioEventListener(json -> callJs(",
            "window.__onNativeAudio && window.__onNativeAudio(",
            "PlaybackService.setAudioEventListener(null);",
            "public void nativeAudioLoad(final String payloadJson)",
            "public void nativeAudioPlay(final int fadeInMs)",
            "public void nativeAudioPause(final int fadeOutMs)",
            "public void nativeAudioStop()",
            "public void nativeAudioSeekTo(final double positionMs)",
            "public void setMixWithOthers(final boolean mix)",
            "public boolean getMixWithOthers()",
        ]:
            self.assertIn(marker, self.main)
        # 播放来源与防盗链信息不写死在仓库密钥，仅使用公开 UA/Referer
        self.assertIn('headers.put("Referer", "qq".equals(platform) ? "https://y.qq.com/" : "https://music.163.com/")', self.service)
        for secret_hint in ("MUSICSORTER_KS_PASS", "keystore"):
            self.assertNotIn(secret_hint, self.service)
            self.assertNotIn(secret_hint, self.main)


if __name__ == "__main__":
    unittest.main()
