package com.xmlrxxx.musicsorter;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.Icon;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaMetadata;
import android.media.MediaPlayer;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;

import org.json.JSONObject;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 把网页播放器的状态同步成系统媒体会话 + 通知栏 / 锁屏媒体卡片。
 * 播放仍由 WebView 里的 <audio> 负责，原生只负责系统卡片与遥控指令回传。
 */
public class PlaybackService extends Service {
    public static final String ACTION_UPDATE_STATE = "com.xmlrxxx.musicsorter.action.MEDIA_STATE";
    public static final String ACTION_COMMAND = "com.xmlrxxx.musicsorter.action.MEDIA_COMMAND";
    public static final String ACTION_LOAD_URL = "com.xmlrxxx.musicsorter.action.AUDIO_LOAD";
    public static final String EXTRA_STATE = "media_state";
    public static final String EXTRA_COMMAND = "media_command";
    private static final String PREFS_NAME = "ms_playback";
    private static final String PREF_MIX_WITH_OTHERS = "mix_with_others";
    private static final String CHANNEL_ID = "ms_playback";
    private static final int NOTIFICATION_ID = 24900;
    private static final String CUSTOM_LIKE = "com.xmlrxxx.musicsorter.action.CUSTOM_LIKE";
    private static final String CUSTOM_LYRICS = "com.xmlrxxx.musicsorter.action.CUSTOM_LYRICS";
    private static final String TAG = "MusicSorterMedia";

    public interface CommandListener {
        void onMediaCommand(String command);
    }

    public interface AudioEventListener {
        void onAudioEvent(String json);
    }

    private static CommandListener commandListener;
    private static AudioEventListener audioEventListener;
    private static PlaybackService instance;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final Map<String, Bitmap> coverCache = new LinkedHashMap<String, Bitmap>(8, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, Bitmap> eldest) {
            return size() > 8;
        }
    };

    private MediaSession mediaSession;
    private NotificationManager notificationManager;
    private PowerManager.WakeLock wakeLock;
    private ExecutorService coverExecutor;
    private Bitmap coverBitmap;
    private Bitmap appIconBitmap;
    private String coverUrl = "";
    private int coverGen = 0;
    private boolean foregroundStarted = false;

    private boolean active = false;
    private boolean playing = false;
    private boolean loading = false;
    private boolean hasUrl = false;
    private boolean liked = false;
    private boolean trial = false;
    private boolean hasError = false;
    private String title = "";
    private String artist = "";
    private String album = "";
    private String platform = "";
    private long durationMs = 0;
    private long positionMs = 0;
    private String lastMetaKey = "";
    private String lastNotifyKey = "";

    private AudioManager audioManager;
    private AudioFocusRequest audioFocusRequest;
    private boolean hasAudioFocus = false;
    private boolean mixWithOthers = false;
    private MediaPlayer mediaPlayer;
    private boolean prepared = false;
    private boolean nativePlaying = false;
    private boolean playWhenReady = false;
    private boolean resumeOnFocusGain = false;
    private boolean duckedForFocus = false;
    private float currentVolume = 1f;
    private float duckFactor = 1f;
    private int loadGen = 0;
    private int fadeToken = 0;
    private long pendingStartMs = 0L;
    private int pendingFadeMs = 220;
    private String pendingUrl = "";
    private String currentRequestId = "";
    private boolean progressScheduled = false;

    private final Runnable progressRunnable = new Runnable() {
        @Override
        public void run() {
            progressScheduled = false;
            if (!nativePlaying || mediaPlayer == null || !prepared) return;
            long pos = 0L;
            try { pos = mediaPlayer.getCurrentPosition(); } catch (Exception ignored) {}
            emitAudioEvent("progress", null, pos);
            progressScheduled = true;
            mainHandler.postDelayed(this, 250L);
        }
    };

    private final AudioManager.OnAudioFocusChangeListener focusChangeListener = focusChange -> {
        if (mixWithOthers) return;
        switch (focusChange) {
            case AudioManager.AUDIOFOCUS_LOSS:
                resumeOnFocusGain = false;
                playWhenReady = false;
                pauseInternal(0, "focus", false, false);
                abandonAudioFocus();
                break;
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT:
                if (nativePlaying) {
                    resumeOnFocusGain = true;
                    pauseInternal(0, "focus", true, true);
                } else if (prepared && playWhenReady) {
                    resumeOnFocusGain = true;
                }
                break;
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK:
                if (nativePlaying) {
                    duckedForFocus = true;
                    duckFactor = 0.25f;
                    applyCurrentVolume();
                }
                break;
            case AudioManager.AUDIOFOCUS_GAIN:
                if (duckedForFocus) {
                    duckedForFocus = false;
                    duckFactor = 1f;
                    applyCurrentVolume();
                }
                if (resumeOnFocusGain && playWhenReady && prepared) {
                    resumeOnFocusGain = false;
                    startNativePlayback(true, 180, false);
                }
                break;
        }
    };

    private final BroadcastReceiver noisyReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent != null && AudioManager.ACTION_AUDIO_BECOMING_NOISY.equals(intent.getAction())) {
                if (nativePlaying) pauseInternal(0, "noisy", false, false);
            }
        }
    };

    public static void setCommandListener(CommandListener listener) {
        commandListener = listener;
    }

    public static void setAudioEventListener(AudioEventListener listener) {
        audioEventListener = listener;
    }

    /** 主界面（网页播放器）推送最新播放状态；无活动歌曲时不需要启动服务。 */
    public static void pushState(Context context, String json) {
        if (json == null) return;
        PlaybackService running = instance;
        if (running != null) {
            running.handleStateJson(json);
            return;
        }
        boolean isActive = false;
        try {
            isActive = new JSONObject(json).optBoolean("active", false);
        } catch (Exception ignored) {}
        if (!isActive) return;
        try {
            Intent intent = new Intent(context, PlaybackService.class)
                    .setAction(ACTION_UPDATE_STATE)
                    .putExtra(EXTRA_STATE, json);
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent);
            else context.startService(intent);
        } catch (Exception ignored) {}
    }

    public static void loadUrl(Context context, String payloadJson) {
        if (context == null || payloadJson == null) return;
        PlaybackService running = instance;
        if (running != null) {
            running.mainHandler.post(() -> running.handleLoadUrlJson(payloadJson));
            return;
        }
        try {
            Intent intent = new Intent(context, PlaybackService.class)
                    .setAction(ACTION_LOAD_URL)
                    .putExtra(EXTRA_STATE, payloadJson);
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent);
            else context.startService(intent);
        } catch (Exception ignored) {}
    }

    public static void play(Context context, int fadeInMs) {
        PlaybackService running = instance;
        if (running != null) running.mainHandler.post(() -> running.startNativePlayback(true, Math.max(0, fadeInMs), true));
    }

    public static void pause(Context context, int fadeOutMs) {
        PlaybackService running = instance;
        if (running != null) running.mainHandler.post(() -> running.pauseInternal(Math.max(0, fadeOutMs), "user", false, false));
    }

    public static void stopAudio(Context context) {
        PlaybackService running = instance;
        if (running != null) running.mainHandler.post(running::stopNativePlayback);
    }

    public static void seekTo(Context context, long positionMs) {
        PlaybackService running = instance;
        if (running != null) running.mainHandler.post(() -> running.seekNative(positionMs));
    }

    public static void setMixWithOthers(Context context, boolean mix) {
        if (context != null) {
            try {
                context.getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                        .edit().putBoolean(PREF_MIX_WITH_OTHERS, mix).apply();
            } catch (Exception ignored) {}
        }
        PlaybackService running = instance;
        if (running != null) running.mainHandler.post(() -> running.applyMixMode(mix));
    }

    public static boolean isMixWithOthers(Context context) {
        if (context == null) return false;
        try {
            return context.getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                    .getBoolean(PREF_MIX_WITH_OTHERS, false);
        } catch (Exception e) {
            return false;
        }
    }

    /** App 退出 / 关闭页面时撤掉媒体卡片并停掉服务。 */
    public static void stop(Context context) {
        PlaybackService running = instance;
        if (running != null) {
            running.stopPlayback();
            return;
        }
        try {
            context.stopService(new Intent(context, PlaybackService.class));
        } catch (Exception ignored) {}
    }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        audioManager = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        mixWithOthers = isMixWithOthers(this);
        registerNoisyReceiver();
        notificationManager = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        coverExecutor = Executors.newSingleThreadExecutor();
        ensureChannel();
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm != null) {
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "MusicSorter:Playback");
            wakeLock.setReferenceCounted(false);
        }
        mediaSession = new MediaSession(this, "MusicSorter");
        mediaSession.setFlags(MediaSession.FLAG_HANDLES_MEDIA_BUTTONS | MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS);
        mediaSession.setSessionActivity(openPlayerPendingIntent("open", 100, pendingFlags()));
        mediaSession.setCallback(new MediaSession.Callback() {
            @Override
            public void onPlay() {
                dispatchCommand("play");
            }

            @Override
            public void onPause() {
                dispatchCommand("pause");
            }

            @Override
            public void onSkipToNext() {
                dispatchCommand("next");
            }

            @Override
            public void onSkipToPrevious() {
                dispatchCommand("prev");
            }

            @Override
            public void onSeekTo(long pos) {
                dispatchCommand("seek:" + Math.max(0L, pos));
            }

            @Override
            public void onStop() {
                dispatchCommand("pause");
            }

            @Override
            public void onCustomAction(String action, android.os.Bundle extras) {
                if (CUSTOM_LIKE.equals(action)) dispatchCommand("like");
                else if (CUSTOM_LYRICS.equals(action)) launchActivityAction("lyrics");
            }
        });
        mediaSession.setActive(true);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null) {
            String action = intent.getAction();
            if (ACTION_UPDATE_STATE.equals(action)) {
                String json = intent.getStringExtra(EXTRA_STATE);
                if (json != null) handleStateJson(json);
            } else if (ACTION_LOAD_URL.equals(action)) {
                ensureForeground();
                String json = intent.getStringExtra(EXTRA_STATE);
                if (json != null) handleLoadUrlJson(json);
            } else if (ACTION_COMMAND.equals(action)) {
                String cmd = intent.getStringExtra(EXTRA_COMMAND);
                if (cmd != null) dispatchCommand(cmd);
            }
        }
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onTaskRemoved(Intent rootIntent) {
        stopPlayback();
        super.onTaskRemoved(rootIntent);
    }

    @Override
    public void onDestroy() {
        coverGen++;
        stopProgressUpdates();
        fadeToken++;
        releaseNativePlayer();
        abandonAudioFocus();
        unregisterNoisyReceiver();
        if (wakeLock != null && wakeLock.isHeld()) {
            try { wakeLock.release(); } catch (Exception ignored) {}
        }
        if (coverExecutor != null) coverExecutor.shutdownNow();
        if (mediaSession != null) {
            try {
                mediaSession.setActive(false);
                mediaSession.release();
            } catch (Exception ignored) {}
            mediaSession = null;
        }
        if (notificationManager != null) {
            try { notificationManager.cancel(NOTIFICATION_ID); } catch (Exception ignored) {}
        }
        foregroundStarted = false;
        active = false;
        if (instance == this) instance = null;
        super.onDestroy();
    }

    private void dispatchCommand(String command) {
        if (command == null) return;
        if ("lyrics".equals(command)) {
            launchActivityAction("lyrics");
            return;
        }
        if ("open".equals(command)) {
            launchActivityAction("open");
            return;
        }
        CommandListener listener = commandListener;
        if (listener != null) listener.onMediaCommand(command);
    }

    private void launchActivityAction(String action) {
        try {
            Intent intent = new Intent(this, MainActivity.class);
            intent.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK);
            intent.putExtra("ms_action", action);
            startActivity(intent);
        } catch (Exception ignored) {}
    }

    private void handleStateJson(String json) {
        if (json == null) return;
        JSONObject o;
        try {
            o = new JSONObject(json);
        } catch (Exception e) {
            return;
        }
        if (!o.optBoolean("active", false)) {
            stopPlayback();
            return;
        }
        active = true;
        String newTitle = o.optString("title", "未知歌曲");
        String newArtist = o.optString("artist", "未知歌手");
        String newAlbum = o.optString("album", "");
        String newCover = o.optString("cover", "");
        String newPlatform = o.optString("platform", "");
        boolean newLiked = o.optBoolean("liked", false);
        boolean newPlaying = o.optBoolean("playing", false);
        boolean newLoading = o.optBoolean("loading", false);
        boolean newHasUrl = o.optBoolean("hasUrl", false);
        boolean newTrial = o.optBoolean("trial", false);
        String errorText = o.optString("error", "");
        long newDuration = Math.max(0L, o.optLong("duration", 0L));
        long newPosition = Math.max(0L, o.optLong("position", 0L));

        boolean trackSwitched = !newTitle.equals(title) || !newArtist.equals(artist);
        title = newTitle.isEmpty() ? "未知歌曲" : newTitle;
        artist = newArtist.isEmpty() ? "未知歌手" : newArtist;
        album = newAlbum;
        platform = newPlatform;
        liked = newLiked;
        playing = newPlaying;
        loading = newLoading;
        hasUrl = newHasUrl;
        trial = newTrial;
        hasError = errorText != null && !errorText.isEmpty();
        if (trackSwitched) {
            durationMs = 0;
            coverBitmap = null;
        }
        if (newDuration > 0) durationMs = newDuration;
        positionMs = durationMs > 0 ? Math.min(newPosition, durationMs) : newPosition;

        ensureForeground();
        updateWakeLock();
        if (!newCover.equals(coverUrl)) setCoverUrl(newCover);

        String metaKey = title + "\u0001" + artist + "\u0001" + album + "\u0001" + durationMs + "\u0001" + trial;
        if (!metaKey.equals(lastMetaKey)) {
            lastMetaKey = metaKey;
            applyMetadata();
        }
        updatePlaybackState();
        updateNotification(false);
    }

    private void ensureForeground() {
        if (foregroundStarted) return;
        Notification n = buildNotification();
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            } else {
                startForeground(NOTIFICATION_ID, n);
            }
            foregroundStarted = true;
            lastNotifyKey = notifyKey();
        } catch (Exception ignored) {
            // 权限或系统限制导致无法进前台时仍然尝试发普通通知
            foregroundStarted = true;
            try { notificationManager.notify(NOTIFICATION_ID, n); } catch (Exception ignored2) {}
            lastNotifyKey = notifyKey();
        }
    }

    private void updateWakeLock() {
        if (wakeLock == null) return;
        try {
            if (playing && !wakeLock.isHeld()) wakeLock.acquire();
            else if (!playing && wakeLock.isHeld()) wakeLock.release();
        } catch (Exception ignored) {}
    }

    private void stopPlayback() {
        active = false;
        playing = false;
        loading = false;
        stopNativePlayback();
        abandonAudioFocus();
        if (coverExecutor != null) coverExecutor.shutdownNow();
        if (wakeLock != null && wakeLock.isHeld()) {
            try { wakeLock.release(); } catch (Exception ignored) {}
        }
        if (mediaSession != null) {
            try {
                mediaSession.setPlaybackState(new PlaybackState.Builder()
                        .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE)
                        .setState(PlaybackState.STATE_STOPPED, PlaybackState.PLAYBACK_POSITION_UNKNOWN, 0f)
                        .build());
                mediaSession.setActive(false);
            } catch (Exception ignored) {}
        }
        try {
            stopForeground(STOP_FOREGROUND_REMOVE);
        } catch (Exception ignored) {}
        foregroundStarted = false;
        stopSelf();
    }

    private void updatePlaybackState() {
        if (mediaSession == null) return;
        int state;
        float speed;
        if (playing) {
            state = PlaybackState.STATE_PLAYING;
            speed = 1f;
        } else if (loading) {
            state = PlaybackState.STATE_BUFFERING;
            speed = 0f;
        } else if (hasError) {
            state = PlaybackState.STATE_PAUSED;
            speed = 0f;
        } else {
            state = PlaybackState.STATE_PAUSED;
            speed = 0f;
        }
        long actions = PlaybackState.ACTION_PLAY
                | PlaybackState.ACTION_PAUSE
                | PlaybackState.ACTION_PLAY_PAUSE
                | PlaybackState.ACTION_SKIP_TO_NEXT
                | PlaybackState.ACTION_SKIP_TO_PREVIOUS
                | PlaybackState.ACTION_SEEK_TO;
        PlaybackState.Builder b = new PlaybackState.Builder()
                .setActions(actions)
                .addCustomAction(new PlaybackState.CustomAction.Builder(
                        CUSTOM_LIKE, liked ? "取消喜欢" : "喜欢",
                        liked ? R.drawable.ic_stat_like : R.drawable.ic_stat_like_outline).build())
                .addCustomAction(new PlaybackState.CustomAction.Builder(
                        CUSTOM_LYRICS, "歌词", R.drawable.ic_stat_lyrics).build())
                .setState(state, positionMs, speed, SystemClock.elapsedRealtime());
        mediaSession.setPlaybackState(b.build());
    }

    private void applyMetadata() {
        if (mediaSession == null) return;
        String subtitle = subtitleText();
        MediaMetadata.Builder b = new MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE, title)
                .putString(MediaMetadata.METADATA_KEY_ARTIST, subtitle)
                .putString(MediaMetadata.METADATA_KEY_ALBUM, "")
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE, title)
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE, subtitle)
                .putLong(MediaMetadata.METADATA_KEY_DURATION, Math.max(0L, durationMs));
        Bitmap art = coverBitmap != null ? coverBitmap : appIcon();
        if (art != null) {
            b.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, art);
            b.putBitmap(MediaMetadata.METADATA_KEY_ART, art);
        }
        mediaSession.setMetadata(b.build());
    }

    private String subtitleText() {
        String s = artist == null || artist.isEmpty() ? "未知歌手" : artist;
        if (album != null && !album.isEmpty() && !album.equals(title)) s += " - " + album;
        if (trial) s += " · 试听片段";
        return s;
    }

    private Bitmap appIcon() {
        if (appIconBitmap != null) return appIconBitmap;
        try {
            Bitmap raw = BitmapFactory.decodeResource(getResources(), R.drawable.ic_brand);
            if (raw == null) return null;
            int max = Math.max(raw.getWidth(), raw.getHeight());
            if (max > 256) {
                float scale = 256f / max;
                Bitmap small = Bitmap.createScaledBitmap(raw,
                        Math.max(1, Math.round(raw.getWidth() * scale)),
                        Math.max(1, Math.round(raw.getHeight() * scale)), true);
                if (small != raw) raw.recycle();
                raw = small;
            }
            appIconBitmap = raw;
        } catch (Exception ignored) {}
        return appIconBitmap;
    }

    private void setCoverUrl(String url) {
        final String target = url == null ? "" : url.trim();
        coverUrl = target;
        final int gen = ++coverGen;
        if (target.isEmpty()) {
            coverBitmap = null;
            return;
        }
        Bitmap cached = coverCache.get(target);
        if (cached != null && !cached.isRecycled()) {
            coverBitmap = cached;
            return;
        }
        coverBitmap = null;
        if (coverExecutor == null || coverExecutor.isShutdown()) {
            coverExecutor = Executors.newSingleThreadExecutor();
        }
        coverExecutor.execute(() -> {
            Bitmap downloaded = downloadCover(target);
            mainHandler.post(() -> {
                if (gen != coverGen || !target.equals(coverUrl)) return;
                if (downloaded != null) {
                    coverCache.put(target, downloaded);
                    coverBitmap = downloaded;
                    applyMetadata();
                    updateNotification(true);
                }
            });
        });
    }

    private Bitmap downloadCover(String urlStr) {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(urlStr);
            String proto = url.getProtocol();
            if (!"http".equals(proto) && !"https".equals(proto)) return null;
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(6000);
            conn.setInstanceFollowRedirects(true);
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 13) MusicSorter");
            conn.setRequestProperty("Accept", "image/*,*/*;q=0.8");
            if (url.getHost() != null && url.getHost().contains("gtimg.cn")) {
                conn.setRequestProperty("Referer", "https://y.qq.com/");
            }
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) return null;
            Bitmap src;
            try (InputStream in = conn.getInputStream()) {
                src = BitmapFactory.decodeStream(in);
            }
            if (src == null) return null;
            int max = Math.max(src.getWidth(), src.getHeight());
            if (max > 512) {
                float scale = 512f / max;
                Bitmap small = Bitmap.createScaledBitmap(src,
                        Math.max(1, Math.round(src.getWidth() * scale)),
                        Math.max(1, Math.round(src.getHeight() * scale)), true);
                if (small != src) src.recycle();
                return small;
            }
            return src;
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private int pendingFlags() {
        return PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
    }

    private PendingIntent openPlayerPendingIntent(String action, int requestCode, int flags) {
        Intent intent = new Intent(this, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        intent.putExtra("ms_action", action);
        return PendingIntent.getActivity(this, requestCode, intent, flags);
    }

    private PendingIntent commandPendingIntent(String command, int requestCode) {
        Intent intent = new Intent(this, PlaybackService.class)
                .setAction(ACTION_COMMAND)
                .putExtra(EXTRA_COMMAND, command);
        return PendingIntent.getService(this, requestCode, intent, pendingFlags());
    }

    private String notifyKey() {
        return title + "|" + subtitleText() + "|" + liked + "|" + playing + "|" + loading
                + "|" + hasError + "|" + trial + "|" + (coverBitmap == null ? 0 : System.identityHashCode(coverBitmap));
    }

    private void updateNotification(boolean force) {
        String key = notifyKey();
        if (!force && key.equals(lastNotifyKey)) return;
        lastNotifyKey = key;
        Notification n = buildNotification();
        if (foregroundStarted) {
            try { notificationManager.notify(NOTIFICATION_ID, n); } catch (Exception ignored) {}
        }
    }

    private Notification buildNotification() {
        int flags = pendingFlags();
        Notification.Action likeAction = new Notification.Action.Builder(
                Icon.createWithResource(this, liked ? R.drawable.ic_stat_like : R.drawable.ic_stat_like_outline),
                liked ? "取消喜欢" : "喜欢",
                commandPendingIntent("like", 104)).build();
        Notification.Action prevAction = new Notification.Action.Builder(
                Icon.createWithResource(this, R.drawable.ic_media_prev),
                "上一首",
                commandPendingIntent("prev", 101)).build();
        Notification.Action toggleAction = new Notification.Action.Builder(
                Icon.createWithResource(this, playing ? R.drawable.ic_media_pause : R.drawable.ic_media_play),
                playing ? "暂停" : "播放",
                commandPendingIntent("toggle", 102)).build();
        Notification.Action nextAction = new Notification.Action.Builder(
                Icon.createWithResource(this, R.drawable.ic_media_next),
                "下一首",
                commandPendingIntent("next", 103)).build();
        Notification.Action lyricAction = new Notification.Action.Builder(
                Icon.createWithResource(this, R.drawable.ic_stat_lyrics),
                "词",
                openPlayerPendingIntent("lyrics", 105, flags)).build();

        Notification.MediaStyle style = new Notification.MediaStyle()
                .setMediaSession(mediaSession.getSessionToken())
                .setShowActionsInCompactView(1, 2, 3);

        Notification.Builder b = new Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_music)
                .setContentTitle(title == null || title.isEmpty() ? "未知歌曲" : title)
                .setContentText(subtitleText())
                .setContentIntent(openPlayerPendingIntent("open", 100, flags))
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setCategory(Notification.CATEGORY_TRANSPORT)
                .setShowWhen(false)
                .setOnlyAlertOnce(true)
                .setOngoing(playing)
                .setStyle(style)
                .addAction(likeAction)
                .addAction(prevAction)
                .addAction(toggleAction)
                .addAction(nextAction)
                .addAction(lyricAction);
        Bitmap large = coverBitmap != null ? coverBitmap : appIcon();
        if (large != null) b.setLargeIcon(large);
        if (Build.VERSION.SDK_INT < 31) {
            b.setColor(0xFF2F7BFF);
        }
        return b.build();
    }

    // ---------------- 原生 MediaPlayer 播放与音频焦点 ----------------

    private AudioAttributes buildAudioAttributes() {
        return new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                .build();
    }

    private void registerNoisyReceiver() {
        try {
            IntentFilter filter = new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY);
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(noisyReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
            else registerReceiver(noisyReceiver, filter);
        } catch (Exception ignored) {}
    }

    private void unregisterNoisyReceiver() {
        try { unregisterReceiver(noisyReceiver); } catch (Exception ignored) {}
    }

    private boolean acquireAudioFocus() {
        if (mixWithOthers) return true;
        if (hasAudioFocus) return true;
        if (audioManager == null) return false;
        AudioFocusRequest request = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(buildAudioAttributes())
                .setAcceptsDelayedFocusGain(false)
                .setWillPauseWhenDucked(false)
                .setOnAudioFocusChangeListener(focusChangeListener, mainHandler)
                .build();
        audioFocusRequest = request;
        int result;
        try {
            result = audioManager.requestAudioFocus(request);
        } catch (Exception e) {
            result = AudioManager.AUDIOFOCUS_REQUEST_FAILED;
        }
        hasAudioFocus = result == AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
        return hasAudioFocus;
    }

    private void abandonAudioFocus() {
        if (audioManager != null && audioFocusRequest != null) {
            try {
                if (hasAudioFocus) audioManager.abandonAudioFocusRequest(audioFocusRequest);
            } catch (Exception ignored) {}
        }
        hasAudioFocus = false;
    }

    private void setBaseVolume(float volume) {
        currentVolume = Math.max(0f, Math.min(1f, volume));
        applyCurrentVolume();
    }

    private void applyCurrentVolume() {
        MediaPlayer player = mediaPlayer;
        if (player == null) return;
        float volume = Math.max(0f, Math.min(1f, currentVolume * duckFactor));
        try { player.setVolume(volume, volume); } catch (Exception ignored) {}
    }

    private void fadeVolumeTo(final float target, final int durationMs, final Runnable done) {
        final int token = ++fadeToken;
        final float to = Math.max(0f, Math.min(1f, target));
        if (durationMs <= 0) {
            setBaseVolume(to);
            if (done != null) done.run();
            return;
        }
        final float from = currentVolume;
        final long started = SystemClock.uptimeMillis();
        final Runnable[] step = new Runnable[1];
        step[0] = () -> {
            if (token != fadeToken) return;
            float progress = Math.min(1f, Math.max(0f, (SystemClock.uptimeMillis() - started) / (float) durationMs));
            float eased = progress * progress * (3f - 2f * progress);
            setBaseVolume(from + (to - from) * eased);
            if (progress < 1f) mainHandler.postDelayed(step[0], 24L);
            else if (done != null) done.run();
        };
        mainHandler.post(step[0]);
    }

    private long currentPositionMs(MediaPlayer player) {
        if (player == null) return 0L;
        try { return Math.max(0L, player.getCurrentPosition()); } catch (Exception e) { return 0L; }
    }

    private void startProgressUpdates() {
        mainHandler.removeCallbacks(progressRunnable);
        progressScheduled = true;
        mainHandler.postDelayed(progressRunnable, 250L);
    }

    private void stopProgressUpdates() {
        mainHandler.removeCallbacks(progressRunnable);
        progressScheduled = false;
    }

    private void emitPrepared(long position) {
        emitAudioEvent("prepared", null, position);
    }

    private void emitPlaying() {
        emitAudioEvent("playing", null, currentPositionMs(mediaPlayer));
    }

    private void emitEnded() {
        long duration = 0L;
        if (mediaPlayer != null) {
            try { duration = Math.max(0L, mediaPlayer.getDuration()); } catch (Exception ignored) {}
        }
        if (duration <= 0L) duration = durationMs;
        emitAudioEvent("ended", null, duration);
    }

    private void emitAudioEvent(String event, String reason, long position) {
        JSONObject out = new JSONObject();
        try {
            out.put("event", event);
            if (currentRequestId != null && !currentRequestId.isEmpty()) out.put("requestId", currentRequestId);
            if (reason != null && !reason.isEmpty()) out.put("reason", reason);
            out.put("position", Math.max(0L, position));
            long duration = 0L;
            if (mediaPlayer != null && prepared) {
                try { duration = Math.max(0L, mediaPlayer.getDuration()); } catch (Exception ignored) {}
            }
            if (duration <= 0L) duration = durationMs;
            if (duration > 0L) out.put("duration", duration);
        } catch (Exception ignored) {}
        final String json = out.toString();
        mainHandler.post(() -> {
            AudioEventListener listener = audioEventListener;
            if (listener != null) listener.onAudioEvent(json);
        });
    }

    private void releaseNativePlayer() {
        loadGen++;
        pendingUrl = "";
        pendingStartMs = 0L;
        prepared = false;
        nativePlaying = false;
        playWhenReady = false;
        resumeOnFocusGain = false;
        duckedForFocus = false;
        duckFactor = 1f;
        stopProgressUpdates();
        fadeToken++;
        MediaPlayer player = mediaPlayer;
        mediaPlayer = null;
        if (player != null) {
            try { if (player.isPlaying()) player.pause(); } catch (Exception ignored) {}
            try { player.reset(); } catch (Exception ignored) {}
            try { player.release(); } catch (Exception ignored) {}
        }
        currentVolume = 1f;
    }

    private void stopNativePlayback() {
        releaseNativePlayer();
        currentRequestId = "";
    }

    private void handleLoadUrlJson(String json) {
        if (json == null) return;
        String url = "";
        String requestId = "";
        long startMs = 0L;
        boolean autoPlay = true;
        int fadeInMs = 220;
        String platform = "netease";
        try {
            JSONObject o = new JSONObject(json);
            url = o.optString("url", "").trim();
            requestId = o.optString("requestId", "");
            platform = o.optString("platform", "netease");
            startMs = Math.max(0L, o.optLong("startMs", 0L));
            autoPlay = o.optBoolean("autoPlay", true);
            fadeInMs = Math.max(0, o.optInt("fadeInMs", 220));
        } catch (Exception e) {
            return;
        }
        releaseNativePlayer();
        currentRequestId = requestId;
        pendingUrl = url;
        pendingStartMs = startMs;
        playWhenReady = autoPlay;
        pendingFadeMs = fadeInMs;
        if (url.isEmpty()) {
            emitAudioEvent("error", "invalid_url", 0);
            return;
        }
        active = true;
        ensureForeground();
        final int gen = loadGen;
        final String reqId = requestId;
        try {
            MediaPlayer player = new MediaPlayer();
            player.setAudioAttributes(buildAudioAttributes());
            try { player.setWakeMode(getApplicationContext(), PowerManager.PARTIAL_WAKE_LOCK); } catch (Exception ignored) {}
            Map<String, String> headers = new HashMap<>();
            headers.put("User-Agent", "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/124.0 Mobile Safari/537.36");
            headers.put("Accept", "*/*");
            headers.put("Referer", "qq".equals(platform) ? "https://y.qq.com/" : "https://music.163.com/");
            try {
                player.setDataSource(getApplicationContext(), Uri.parse(url), headers);
            } catch (Exception e) {
                player.setDataSource(url);
            }
            player.setVolume(0f, 0f);
            currentVolume = 0f;
            duckFactor = 1f;
            player.setOnPreparedListener(mp -> {
                if (gen != loadGen || mp != mediaPlayer) return;
                prepared = true;
                try { durationMs = Math.max(0L, mp.getDuration()); } catch (Exception ignored) {}
                long seekToMs = pendingStartMs;
                if (seekToMs > 0L && durationMs > 0L) {
                    seekToMs = Math.min(seekToMs, Math.max(0L, durationMs - 300L));
                    try { mp.seekTo((int) seekToMs); } catch (Exception ignored) {}
                }
                pendingStartMs = 0L;
                emitPrepared(seekToMs);
                if (playWhenReady) startNativePlayback(true, pendingFadeMs, false);
                else emitAudioEvent("paused", "ready", seekToMs);
            });
            player.setOnCompletionListener(mp -> {
                if (gen != loadGen || mp != mediaPlayer) return;
                nativePlaying = false;
                playWhenReady = false;
                resumeOnFocusGain = false;
                stopProgressUpdates();
                fadeToken++;
                emitEnded();
                abandonAudioFocus();
            });
            player.setOnErrorListener((mp, what, extra) -> {
                if (gen != loadGen || mp != mediaPlayer) return true;
                nativePlaying = false;
                playWhenReady = false;
                releaseNativePlayer();
                currentRequestId = reqId;
                emitAudioEvent("error", "decode_error", 0);
                abandonAudioFocus();
                return true;
            });
            mediaPlayer = player;
            prepared = false;
            nativePlaying = false;
            player.prepareAsync();
        } catch (Exception e) {
            pendingUrl = "";
            nativePlaying = false;
            playWhenReady = false;
            currentRequestId = reqId;
            emitAudioEvent("error", "load_failed", 0);
        }
    }

    private void startNativePlayback(boolean fadeIn, int fadeMs, boolean fromUser) {
        if (mediaPlayer == null || !prepared) {
            if (!pendingUrl.isEmpty()) {
                playWhenReady = true;
                pendingFadeMs = fadeMs;
            }
            return;
        }
        if (mixWithOthers) {
            abandonAudioFocus();
        } else if (!hasAudioFocus && !acquireAudioFocus()) {
            playWhenReady = false;
            emitAudioEvent("paused", "focus_denied", currentPositionMs(mediaPlayer));
            return;
        }
        playWhenReady = true;
        resumeOnFocusGain = false;
        duckedForFocus = false;
        duckFactor = 1f;
        try {
            boolean alreadyPlaying = mediaPlayer.isPlaying();
            if (!alreadyPlaying) {
                int duration = 0;
                int position = 0;
                try { duration = mediaPlayer.getDuration(); position = mediaPlayer.getCurrentPosition(); } catch (Exception ignored) {}
                if (duration > 0 && position >= duration - 150) {
                    try { mediaPlayer.seekTo(0); } catch (Exception ignored) {}
                }
                setBaseVolume(fadeIn ? 0f : 1f);
                mediaPlayer.start();
                nativePlaying = true;
                if (fadeIn && fadeMs > 0) fadeVolumeTo(1f, fadeMs, null);
                else { fadeToken++; setBaseVolume(1f); }
            } else {
                nativePlaying = true;
                if (fadeIn && fadeMs > 0) fadeVolumeTo(1f, fadeMs, null);
                else { fadeToken++; setBaseVolume(1f); }
            }
            emitPlaying();
            startProgressUpdates();
        } catch (Exception e) {
            nativePlaying = false;
            playWhenReady = false;
            emitAudioEvent("error", "start_failed", 0);
        }
    }

    private void pauseInternal(int fadeMs, String reason, boolean keepFocus, boolean keepPlayWhenReady) {
        final MediaPlayer player = mediaPlayer;
        final int gen = loadGen;
        if (!keepPlayWhenReady) playWhenReady = false;
        if (!keepFocus) {
            resumeOnFocusGain = false;
            duckedForFocus = false;
            duckFactor = 1f;
            abandonAudioFocus();
        }
        stopProgressUpdates();
        final boolean wasPlaying = nativePlaying;
        nativePlaying = false;
        if (player == null || !prepared) {
            fadeToken++;
            emitAudioEvent("paused", reason, 0L);
            return;
        }
        final Runnable doPause = () -> {
            if (gen != loadGen || player != mediaPlayer) return;
            try { if (player.isPlaying()) player.pause(); } catch (Exception ignored) {}
            emitAudioEvent("paused", reason, currentPositionMs(player));
        };
        if (fadeMs > 0 && wasPlaying) {
            fadeVolumeTo(0f, fadeMs, doPause);
        } else {
            fadeToken++;
            doPause.run();
        }
    }

    private void seekNative(long positionMs) {
        long target = Math.max(0L, positionMs);
        if (mediaPlayer == null || !prepared) {
            pendingStartMs = target;
            return;
        }
        try {
            int duration = mediaPlayer.getDuration();
            if (duration > 0) target = Math.min(target, Math.max(0L, duration - 100L));
            mediaPlayer.seekTo((int) target);
            emitAudioEvent("progress", null, target);
        } catch (Exception ignored) {}
    }

    private void applyMixMode(boolean mix) {
        mixWithOthers = mix;
        if (mix) {
            abandonAudioFocus();
            if (duckedForFocus) {
                duckedForFocus = false;
                duckFactor = 1f;
                applyCurrentVolume();
            }
            if (resumeOnFocusGain && playWhenReady && prepared) {
                resumeOnFocusGain = false;
                startNativePlayback(true, 180, false);
            }
        } else if (nativePlaying || (prepared && playWhenReady)) {
            if (!acquireAudioFocus()) pauseInternal(0, "focus", false, false);
        }
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT < 26 || notificationManager == null) return;
        NotificationChannel existing = notificationManager.getNotificationChannel(CHANNEL_ID);
        if (existing != null) return;
        NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "播放控制", NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("正在播放与锁屏媒体控制");
        channel.setShowBadge(false);
        channel.setSound(null, null);
        channel.enableVibration(false);
        channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        notificationManager.createNotificationChannel(channel);
    }
}