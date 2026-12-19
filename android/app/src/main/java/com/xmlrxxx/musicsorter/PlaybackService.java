package com.xmlrxxx.musicsorter;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.Icon;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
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
    public static final String EXTRA_STATE = "media_state";
    public static final String EXTRA_COMMAND = "media_command";
    private static final String CHANNEL_ID = "ms_playback";
    private static final int NOTIFICATION_ID = 24900;
    private static final String CUSTOM_LIKE = "com.xmlrxxx.musicsorter.action.CUSTOM_LIKE";
    private static final String CUSTOM_LYRICS = "com.xmlrxxx.musicsorter.action.CUSTOM_LYRICS";
    private static final String TAG = "MusicSorterMedia";

    public interface CommandListener {
        void onMediaCommand(String command);
    }

    private static CommandListener commandListener;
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

    public static void setCommandListener(CommandListener listener) {
        commandListener = listener;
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