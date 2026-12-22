package com.xmlrxxx.musicsorter;

import android.Manifest;
import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.pm.PackageManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.OpenableColumns;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.animation.DecelerateInterpolator;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.EncodeHintType;
import com.google.zxing.common.BitMatrix;
import com.google.zxing.qrcode.QRCodeWriter;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.EnumMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String START_URL = "file:///android_asset/www/index.html";
    private static final int REQ_OPEN_FILE = 4101;
    private static final int REQ_CREATE_FILE = 4102;
    private static final int REQ_NOTIFICATIONS = 4103;
    private static final long MIN_SPLASH_MS = 760L;
    private static final long SPLASH_SAFETY_MS = 6000L;
    private static final int MAX_IMPORT_BYTES = 8 * 1024 * 1024;

    private FrameLayout rootView;
    private WebView webView;
    private View splashOverlay;
    private ProgressGlowView splashProgress;
    private long splashStartedAt;
    private boolean webReady = false;
    private boolean splashFading = false;
    private boolean splashHidden = false;
    private boolean hideScheduled = false;
    private boolean darkMode = false;
    private String lastInsetsJson = "{\"top\":0,\"bottom\":0,\"ime\":0}";
    private String pendingExportContent = null;
    private String pendingExportName = null;
    private static final String NETEASE_LOGIN_URL = "https://music.163.com/#/login";
    private static final String TAG_QQ_CONFIRM = "MsQqConfirm";
    private static final String QQ_PACKAGE = "com.tencent.mobileqq";
    private static final String NETEASE_WEB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36";
    private NeteaseClient neteaseClient;
    private QqClient qqClient;
    private View qqLoginOverlay;
    private ImageView qqQrImage;
    private TextView qqQrStatus;
    private boolean qqOneTapMode = false;
    private String qqOneTapContent = "";
    private boolean qqOneTapWentToQq = false;
    private Thread qqLoginThread;
    private volatile boolean qqLoginCancel = false;
    private volatile boolean qqLoginFinished = false;
    private int qqOneTapWaitSeq = 0;
    private volatile boolean qqTaskRunning = false;
    private volatile boolean qqCancelled = false;
    private volatile boolean qqWriteRunning = false;
    private volatile boolean qqWriteCancelled = false;
    private volatile boolean qqActionRunning = false;
    private volatile boolean qqActionCancelled = false;
    private View loginOverlay;
    private WebView loginWebView;
    private boolean loginDone = false;
    private boolean loginChecking = false;
    private Runnable loginPollRunnable;
    private View neteaseQrOverlay;
    private ImageView neteaseQrImage;
    private TextView neteaseQrStatus;
    private volatile int neteaseQrGen = 0;
    private volatile boolean neteaseQrFinished = false;
    private volatile boolean neteaseSmsBusy = false;
    private volatile boolean neteaseTaskRunning = false;
    private volatile boolean neteaseCancelled = false;
    private volatile boolean neteaseWriteRunning = false;
    private volatile boolean neteaseWriteCancelled = false;
    private volatile boolean neteaseActionRunning = false;
    private volatile boolean neteaseActionCancelled = false;
    private volatile boolean transferRunning = false;
    private volatile boolean transferCancelled = false;
    private WebView likeWebView;
    private boolean likeWebStarted = false;
    private Runnable likeWebTimeout;
    private WebView neteaseReadWebView;
    private boolean neteaseReadWebStarted = false;
    private boolean neteaseReadWebReady = false;
    private Runnable neteaseReadWebTimeout;
    private String neteaseReadKind = "";
    private String neteaseReadPayloadJson = "{}";
    private int neteaseReadGen = 0;
    private String pendingMediaAction = null;
    private boolean notificationPermissionAsked = false;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private int dp(float value) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics()));
    }

    private boolean systemIsNight() {
        int mode = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        return mode == Configuration.UI_MODE_NIGHT_YES;
    }

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        darkMode = systemIsNight();
        neteaseClient = new NeteaseClient(this);
        qqClient = new QqClient(this);

        Window window = getWindow();
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS);
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 28) {
            android.view.WindowManager.LayoutParams lp = window.getAttributes();
            lp.layoutInDisplayCutoutMode = android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            window.setAttributes(lp);
        }
        if (Build.VERSION.SDK_INT >= 29) {
            window.setStatusBarContrastEnforced(false);
            window.setNavigationBarContrastEnforced(false);
        }
        if (Build.VERSION.SDK_INT >= 30) {
            window.setDecorFitsSystemWindows(false);
        } else {
            window.getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                            | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }

        rootView = new FrameLayout(this);
        int bg = darkMode ? 0xFF000000 : 0xFFF4F5F9;
        rootView.setBackgroundColor(bg);

        webView = new WebView(this);
        webView.setBackgroundColor(bg);
        pendingMediaAction = getIntent() == null ? null : getIntent().getStringExtra("ms_action");
        PlaybackService.setCommandListener(command -> callJs(
                "window.__msMediaCommand && window.__msMediaCommand(" + JSONObject.quote(command) + ")"));
        PlaybackService.setAudioEventListener(json -> callJs(
                "window.__onNativeAudio && window.__onNativeAudio(" + json + ")"));
        FrameLayout.LayoutParams wlp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        rootView.addView(webView, wlp);

        configureWebView();

        splashOverlay = buildSplashOverlay(darkMode);
        FrameLayout.LayoutParams slp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        rootView.addView(splashOverlay, slp);
        splashOverlay.setClickable(true);
        splashOverlay.setFocusable(true);
        splashStartedAt = SystemClock.uptimeMillis();

        setContentView(rootView);
        applySystemBars(darkMode, false);

        rootView.setOnApplyWindowInsetsListener((v, insets) -> {
            applyWindowInsets(insets);
            return insets;
        });
        rootView.requestApplyInsets();

        mainHandler.postDelayed(() -> {
            if (!splashHidden) {
                webReady = true;
                maybeHideSplash();
            }
        }, SPLASH_SAFETY_MS);

        webView.loadUrl(START_URL);
    }

    private void configureWebView() {
        WebView.setWebContentsDebuggingEnabled(true);
        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setSupportZoom(true);
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        applySystemTextZoom(s);
        if (Build.VERSION.SDK_INT >= 29) {
            s.setForceDark(WebSettings.FORCE_DARK_OFF);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            s.setAlgorithmicDarkeningAllowed(false);
        }
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        webView.setVerticalScrollBarEnabled(false);
        webView.setHorizontalScrollBarEnabled(false);
        webView.addJavascriptInterface(new Bridge(), "AppBridge");
        webView.setWebViewClient(new LocalAssetClient());
    }

    private void applySystemTextZoom(WebSettings s) {
        float scale = getResources().getConfiguration().fontScale;
        if (scale <= 0f) scale = 1f;
        // 跟随系统字体大小设置，按无障碍规范允许放大到 200%
        scale = Math.max(0.85f, Math.min(2.0f, scale));
        s.setTextZoom(Math.round(scale * 100f));
    }

    private View buildSplashOverlay(boolean night) {
        FrameLayout overlay = new FrameLayout(this);
        int c1 = night ? 0xFF0B0B0F : 0xFFFFFFFF;
        int c2 = night ? 0xFF141923 : 0xFFF4F7FB;
        int c3 = night ? 0xFF0D1017 : 0xFFE9EEF6;
        GradientDrawable bg = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR, new int[]{c1, c2, c3});
        overlay.setBackground(bg);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER_HORIZONTAL | Gravity.CENTER_VERTICAL);
        col.setTranslationY(-dp(18));
        FrameLayout.LayoutParams colLp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        overlay.addView(col, colLp);

        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.ic_brand);
        icon.setScaleType(ImageView.ScaleType.FIT_CENTER);
        LinearLayout.LayoutParams ilp = new LinearLayout.LayoutParams(dp(104), dp(104));
        col.addView(icon, ilp);

        TextView title = new TextView(this);
        title.setText("MusicSorter");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 30);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setLetterSpacing(0.01f);
        title.setTextColor(night ? 0xFFF5F5F7 : 0xFF1D1D1F);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tlp.topMargin = dp(24);
        col.addView(title, tlp);

        TextView subtitle = new TextView(this);
        subtitle.setText("正在准备歌单工作台");
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        subtitle.setTextColor(night ? 0xFFA1A1A6 : 0xFF6E6E73);
        LinearLayout.LayoutParams sulp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        sulp.topMargin = dp(8);
        col.addView(subtitle, sulp);

        splashProgress = new ProgressGlowView(
                this,
                night ? 0xFF2C2C2E : 0xFFD7DDE8,
                night ? 0xFF409CFF : 0xFF0A84FF);
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(dp(212), dp(8));
        plp.topMargin = dp(78);
        col.addView(splashProgress, plp);
        splashProgress.start();
        return overlay;
    }

    private void applySystemBars(boolean dark, boolean updateBackground) {
        darkMode = dark;
        View decor = getWindow().getDecorView();
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                controller.setSystemBarsAppearance(dark ? 0 : mask, mask);
            }
        } else {
            int flags = decor.getSystemUiVisibility();
            flags |= View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
            if (dark) {
                flags &= ~(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
            } else {
                flags |= (View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
            }
            decor.setSystemUiVisibility(flags);
        }
        if (updateBackground) {
            int bg = dark ? 0xFF000000 : 0xFFF4F5F9;
            rootView.setBackgroundColor(bg);
            webView.setBackgroundColor(bg);
        }
    }

    private void applyWindowInsets(WindowInsets insets) {
        int top;
        int bottomBars;
        int ime;
        if (Build.VERSION.SDK_INT >= 30) {
            android.graphics.Insets bars = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            android.graphics.Insets im = insets.getInsets(WindowInsets.Type.ime());
            top = bars.top;
            bottomBars = bars.bottom;
            ime = im.bottom;
        } else {
            top = insets.getSystemWindowInsetTop();
            int sb = insets.getSystemWindowInsetBottom();
            int nav = getNavigationBarHeightPx();
            bottomBars = Math.min(sb, nav > 0 ? nav : sb);
            ime = Math.max(0, sb - bottomBars);
        }
        float density = getResources().getDisplayMetrics().density;
        if (density <= 0f) density = 1f;
        int topCss = Math.round(top / density);
        int bottomCss = Math.round(bottomBars / density);
        int imeCss = Math.round(ime / density);
        lastInsetsJson = "{\"top\":" + topCss + ",\"bottom\":" + bottomCss + ",\"ime\":" + imeCss + "}";
        if (webView != null) {
            final int t = topCss;
            final int b = bottomCss;
            final int i = imeCss;
            webView.evaluateJavascript(
                    "window.__setInsets && window.__setInsets(" + t + "," + b + "," + i + ")", null);
        }
    }

    private int getNavigationBarHeightPx() {
        int id = getResources().getIdentifier("navigation_bar_height", "dimen", "android");
        if (id > 0) return getResources().getDimensionPixelSize(id);
        return dp(48);
    }

    private void maybeHideSplash() {
        if (!webReady || splashHidden || splashFading || splashOverlay == null) return;
        long elapsed = SystemClock.uptimeMillis() - splashStartedAt;
        if (elapsed < MIN_SPLASH_MS) {
            if (!hideScheduled) {
                hideScheduled = true;
                mainHandler.postDelayed(() -> {
                    hideScheduled = false;
                    maybeHideSplash();
                }, MIN_SPLASH_MS - elapsed);
            }
            return;
        }
        splashFading = true;
        final View overlay = splashOverlay;
        overlay.animate()
                .alpha(0f)
                .setDuration(240L)
                .setInterpolator(new DecelerateInterpolator())
                .withEndAction(() -> {
                    if (splashProgress != null) splashProgress.stop();
                    if (overlay.getParent() != null) rootView.removeView(overlay);
                    splashOverlay = null;
                    splashFading = false;
                    splashHidden = true;
                })
                .start();
    }

    @Override
    public void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        if (webView != null) {
            applySystemTextZoom(webView.getSettings());
            webView.evaluateJavascript("window.__systemThemeChanged && window.__systemThemeChanged()", null);
        }
        if (rootView != null) rootView.requestApplyInsets();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.evaluateJavascript("window.__systemThemeChanged && window.__systemThemeChanged()", null);
        }
        if (qqLoginOverlay != null && qqOneTapMode && qqOneTapWentToQq && !qqLoginFinished) {
            qqOneTapWentToQq = false;
            final int seq = ++qqOneTapWaitSeq;
            setQqQrStatus("等待手机 QQ 确认结果…如刚才点了「继续」，请稍候");
            mainHandler.postDelayed(() -> {
                if (seq != qqOneTapWaitSeq) return;
                if (qqLoginOverlay != null && qqOneTapMode && !qqLoginFinished) {
                    setQqQrStatus("仍未收到 QQ 确认，请点击「重新打开手机 QQ」完成「同意 → 继续」，或改用扫码登录");
                }
            }, 15000L);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String action = intent == null ? null : intent.getStringExtra("ms_action");
        if (action == null || action.isEmpty()) return;
        collapseStatusBar();
        if (webView != null) {
            callJs("window.__msMediaCommand && window.__msMediaCommand(" + JSONObject.quote(action) + ")");
        } else {
            pendingMediaAction = action;
        }
    }

    private void collapseStatusBar() {
        try {
            Object sbm = getSystemService("statusbar");
            if (sbm != null) sbm.getClass().getMethod("collapsePanels").invoke(sbm);
        } catch (Throwable ignored) {}
    }

    private void dispatchPendingMediaAction() {
        if (pendingMediaAction == null || pendingMediaAction.isEmpty()) return;
        final String action = pendingMediaAction;
        pendingMediaAction = null;
        collapseStatusBar();
        callJs("window.__msMediaCommand && window.__msMediaCommand(" + JSONObject.quote(action) + ")");
    }

    @Override
    public void onBackPressed() {
        if (qqLoginOverlay != null) {
            closeQqLoginOverlay(true);
            return;
        }
        if (neteaseQrOverlay != null) {
            closeNeteaseQrOverlay(true);
            return;
        }
        if (loginOverlay != null) {
            closeLoginOverlay(true);
            return;
        }
        if (webView == null) {
            super.onBackPressed();
            return;
        }
        webView.evaluateJavascript(
                "(function(){try{return (window.__handleBack && window.__handleBack()) ? 'true' : 'false';}catch(e){return 'false';}})()",
                value -> {
                    String v = value == null ? "" : value.replace("\"", "").trim();
                    if (!"true".equals(v)) {
                        MainActivity.super.onBackPressed();
                    }
                });
    }

    @Override
    protected void onDestroy() {
        mainHandler.removeCallbacksAndMessages(null);
        PlaybackService.setCommandListener(null);
        PlaybackService.setAudioEventListener(null);
        PlaybackService.stop(this);
        if (loginPollRunnable != null) mainHandler.removeCallbacks(loginPollRunnable);
        closeQqLoginOverlay(false);
        neteaseQrFinished = true;
        neteaseQrGen++;
        cleanupNeteaseQrOverlay();
        cleanupLoginWebView();
        cleanupNeteaseReadWebView();
        if (webView != null) {
            webView.removeJavascriptInterface("AppBridge");
            webView.loadUrl("about:blank");
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }


    // ---------------- 网易云官方网页登录 ----------------
    private int getStatusBarHeightPx() {
        int id = getResources().getIdentifier("status_bar_height", "dimen", "android");
        return id > 0 ? getResources().getDimensionPixelSize(id) : dp(24);
    }

    private static boolean isAllowedNeteaseHost(Uri uri) {
        if (uri == null || uri.getHost() == null) return false;
        String host = uri.getHost().toLowerCase();
        return host.equals("163.com") || host.endsWith(".163.com") || host.equals("netease.com") || host.endsWith(".netease.com");
    }

    private void showNeteaseLogin() {
        if (loginOverlay != null) return;
        loginDone = false;
        loginChecking = false;
        final boolean night = darkMode;
        int bgColor = night ? 0xFF000000 : 0xFFFFFFFF;
        int textColor = night ? 0xFFF5F5F7 : 0xFF1D1D1F;
        int subColor = night ? 0xFFA1A1A6 : 0xFF6E6E73;
        int accent = night ? 0xFF409CFF : 0xFF0A84FF;

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setBackgroundColor(bgColor);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(18), getStatusBarHeightPx() + dp(6), dp(10), dp(6));
        bar.setBackgroundColor(bgColor);
        TextView title = new TextView(this);
        title.setText("登录网易云音乐");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setTextColor(textColor);
        bar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView close = new TextView(this);
        close.setText("关闭");
        close.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        close.setPadding(dp(14), dp(9), dp(10), dp(9));
        close.setTextColor(accent);
        close.setOnClickListener(v -> closeLoginOverlay(true));
        bar.addView(close);
        wrap.addView(bar, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        TextView hint = new TextView(this);
        hint.setText("官方网页登录页：请用另一台手机扫码并确认，可双指放大二维码；会话只保存在本机");
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        hint.setTextColor(subColor);
        hint.setPadding(dp(18), dp(2), dp(18), dp(9));
        wrap.addView(hint, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        WebView w = new WebView(this);
        WebSettings ws = w.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        ws.setAllowFileAccessFromFileURLs(false);
        ws.setAllowUniversalAccessFromFileURLs(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);
        ws.setUseWideViewPort(true);
        ws.setLoadWithOverviewMode(true);
        ws.setSupportZoom(true);
        ws.setBuiltInZoomControls(false);
        ws.setDisplayZoomControls(false);
        ws.setUserAgentString(NETEASE_WEB_UA);
        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(w, true);
        w.setBackgroundColor(bgColor);
        w.setOverScrollMode(View.OVER_SCROLL_NEVER);
        w.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri != null && isAllowedNeteaseHost(uri)) return false;
                if (uri != null) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); } catch (Exception ignored) {}
                }
                return true;
            }
            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                checkNeteaseLoginCookie();
            }
        });
        wrap.addView(w, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        loginOverlay = wrap;
        loginWebView = w;
        rootView.addView(wrap, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        w.loadUrl(NETEASE_LOGIN_URL);
        loginPollRunnable = new Runnable() {
            @Override
            public void run() {
                if (loginOverlay == null || loginDone) return;
                if (!loginChecking) checkNeteaseLoginCookie();
                mainHandler.postDelayed(this, 800L);
            }
        };
        mainHandler.postDelayed(loginPollRunnable, 800L);
    }

    private String collectWebViewCookies() {
        CookieManager cm = CookieManager.getInstance();
        StringBuilder sb = new StringBuilder();
        String[] urls = {"https://music.163.com", "https://interface.music.163.com", "https://music.163.com/"};
        for (String u : urls) {
            String c = null;
            try { c = cm.getCookie(u); } catch (Exception ignored) {}
            if (c != null && !c.isEmpty()) {
                if (sb.length() > 0) sb.append("; ");
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private void checkNeteaseLoginCookie() {
        if (loginOverlay == null || loginDone || loginChecking) return;
        final String raw = collectWebViewCookies();
        if (raw == null || !raw.contains("MUSIC_U=")) return;
        loginChecking = true;
        new Thread(() -> verifyNeteaseLogin(raw), "MusicSorter-netease-login").start();
    }

    private void verifyNeteaseLogin(final String rawCookie) {
        JSONObject result = new JSONObject();
        try {
            neteaseClient.setCookieHeader(rawCookie);
            JSONObject acct = neteaseClient.account();
            boolean logged = acct.optBoolean("loggedIn", false);
            result.put("ok", true);
            if (logged) {
                result.put("nickname", acct.optString("nickname", "网易云用户"));
                result.put("userId", acct.optString("userId", ""));
                result.put("vip", acct.optBoolean("vip", false));
                result.put("pending", false);
            } else {
                result.put("nickname", "网易云用户");
                result.put("userId", "");
                result.put("vip", false);
                result.put("pending", true);
            }
        } catch (Exception e) {
            // 已拿到 MUSIC_U 会话但账号资料暂时失败时，与桌面端一致先按已登录处理。
            result = new JSONObject();
            try {
                result.put("ok", true);
                result.put("nickname", "网易云用户");
                result.put("userId", "");
                result.put("vip", neteaseClient.isVip());
                result.put("pending", true);
            } catch (Exception ignored) {}
        }
        final JSONObject finalResult = result;
        runOnUiThread(() -> {
            if (loginOverlay == null || loginDone) return;
            loginDone = true;
            try { CookieManager.getInstance().flush(); } catch (Exception ignored) {}
            cleanupLoginWebView();
            callJs("window.__onNeteaseLogin && window.__onNeteaseLogin(" + finalResult.toString() + ")");
        });
    }

    private void cleanupLoginWebView() {
        if (loginPollRunnable != null) {
            mainHandler.removeCallbacks(loginPollRunnable);
            loginPollRunnable = null;
        }
        if (loginOverlay != null) {
            if (loginOverlay.getParent() != null) rootView.removeView(loginOverlay);
            loginOverlay = null;
        }
        if (loginWebView != null) {
            try {
                loginWebView.stopLoading();
                loginWebView.loadUrl("about:blank");
                loginWebView.destroy();
            } catch (Exception ignored) {}
            loginWebView = null;
        }
        loginChecking = false;
    }

    private void closeLoginOverlay(boolean notifyCancel) {
        if (loginOverlay == null) return;
        boolean notify = notifyCancel && !loginDone;
        loginDone = true;
        cleanupLoginWebView();
        if (notify) {
            callJs("window.__onNeteaseLogin && window.__onNeteaseLogin({ok:false,cancelled:true})");
        }
    }

    // ---------------- v0.5.2：网易云扫码登录（App 内二维码，不加载网页） ----------------
    private void setNeteaseQrStatus(final String text) {
        mainHandler.post(() -> {
            if (neteaseQrStatus != null && neteaseQrOverlay != null) neteaseQrStatus.setText(text == null ? "" : text);
        });
    }

    private void cleanupNeteaseQrOverlay() {
        View overlay = neteaseQrOverlay;
        neteaseQrOverlay = null;
        neteaseQrImage = null;
        neteaseQrStatus = null;
        if (overlay != null && overlay.getParent() != null) {
            try { rootView.removeView(overlay); } catch (Exception ignored) {}
        }
    }

    private void closeNeteaseQrOverlay(boolean notifyCancel) {
        boolean shouldNotify = notifyCancel && !neteaseQrFinished && neteaseQrOverlay != null;
        neteaseQrFinished = true;
        neteaseQrGen++;
        cleanupNeteaseQrOverlay();
        if (shouldNotify) {
            callJs("window.__onNeteaseLogin && window.__onNeteaseLogin({ok:false,cancelled:true,from:'qr'})");
        }
    }

    private void refreshNeteaseQr() {
        if (neteaseQrOverlay == null) return;
        if (neteaseQrImage != null) neteaseQrImage.setImageDrawable(null);
        setNeteaseQrStatus("正在获取二维码…");
        startNeteaseQrThread();
    }

    private void startNeteaseQrThread() {
        neteaseQrFinished = false;
        final int gen = ++neteaseQrGen;
        Thread t = new Thread(() -> {
            try {
                while (neteaseQrOverlay != null && gen == neteaseQrGen) {
                    setNeteaseQrStatus("正在获取二维码…");
                    JSONObject keyRes = neteaseClient.loginQrKey();
                    if (neteaseQrOverlay == null || gen != neteaseQrGen) return;
                    if (!keyRes.optBoolean("ok", false)) {
                        final String msg = keyRes.optString("message", "获取二维码失败");
                        final boolean verify = keyRes.optBoolean("needVerify", false);
                        mainHandler.post(() -> {
                            if (neteaseQrOverlay == null || gen != neteaseQrGen) return;
                            setNeteaseQrStatus(verify
                                    ? "网易云要求安全验证，当前网络暂时无法扫码登录。请点「改用网页登录」"
                                    : "获取二维码失败：" + msg + "，请点「刷新二维码」重试");
                        });
                        return;
                    }
                    final String key = keyRes.optString("unikey", "");
                    final String content = "https://music.163.com/login?codekey=" + key;
                    mainHandler.post(() -> {
                        if (neteaseQrOverlay == null || gen != neteaseQrGen) return;
                        try {
                            Bitmap bmp = encodeQrBitmap(content, dp(236));
                            if (bmp != null && neteaseQrImage != null) neteaseQrImage.setImageBitmap(bmp);
                        } catch (Exception ignored) {}
                    });
                    setNeteaseQrStatus("请用网易云音乐 App 扫码登录");
                    boolean scannedShown = false;
                    while (neteaseQrOverlay != null && gen == neteaseQrGen) {
                        JSONObject r = neteaseClient.loginQrCheck(key);
                        if (neteaseQrOverlay == null || gen != neteaseQrGen) return;
                        String status = r.optString("status", "waiting");
                        if ("confirmed".equals(status)) {
                            finishNeteaseNativeLogin("qr");
                            return;
                        } else if ("expired".equals(status)) {
                            setNeteaseQrStatus("二维码已过期，请点「刷新二维码」重新获取");
                            return;
                        } else if ("error".equals(status)) {
                            final String msg = r.optString("message", "二维码状态查询失败");
                            final boolean verify = r.optBoolean("needVerify", false);
                            setNeteaseQrStatus(verify
                                    ? "网易云要求安全验证，当前网络暂时无法扫码登录。请点「改用网页登录」"
                                    : "查询失败：" + msg + "，请点「刷新二维码」重试");
                            return;
                        } else if ("scanned".equals(status)) {
                            String nick = r.optString("nickname", "");
                            scannedShown = true;
                            setNeteaseQrStatus(nick.isEmpty()
                                    ? "已扫码，请在网易云音乐 App 上点「确认登录」"
                                    : "已扫码（" + nick + "），请在手机上点「确认登录」");
                        } else if (!scannedShown) {
                            setNeteaseQrStatus("请用网易云音乐 App 扫码登录");
                        }
                        long end = System.currentTimeMillis() + 1500L;
                        while (System.currentTimeMillis() < end && neteaseQrOverlay != null && gen == neteaseQrGen) {
                            Thread.sleep(Math.min(150L, Math.max(1L, end - System.currentTimeMillis())));
                        }
                    }
                }
            } catch (Exception e) {
                if (neteaseQrOverlay != null && gen == neteaseQrGen) {
                    final String m = e.getMessage() == null ? "扫码登录失败" : e.getMessage();
                    setNeteaseQrStatus("扫码登录失败：" + m + "，请点「刷新二维码」重试");
                }
            }
        }, "MusicSorter-netease-qr");
        t.start();
    }

    private void showNeteaseQrLogin() {
        if (neteaseQrOverlay != null) return;
        neteaseQrFinished = false;
        final boolean night = darkMode;
        int bgColor = night ? 0xFF000000 : 0xFFFFFFFF;
        int textColor = night ? 0xFFF5F5F7 : 0xFF1D1D1F;
        int subColor = night ? 0xFFA1A1A6 : 0xFF6E6E73;
        int accent = night ? 0xFF409CFF : 0xFF0A84FF;
        int secondaryBg = night ? 0xFF1C1C1E : 0xFFF2F3F7;

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setBackgroundColor(bgColor);
        wrap.setClickable(true);
        wrap.setFocusable(true);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(18), getStatusBarHeightPx() + dp(6), dp(10), dp(6));
        bar.setBackgroundColor(bgColor);
        TextView title = new TextView(this);
        title.setText("扫码登录网易云音乐");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setTextColor(textColor);
        bar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView close = new TextView(this);
        close.setText("关闭");
        close.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        close.setPadding(dp(10), dp(9), dp(10), dp(9));
        close.setTextColor(accent);
        close.setOnClickListener(v -> closeNeteaseQrOverlay(true));
        bar.addView(close);
        wrap.addView(bar, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        TextView hint = new TextView(this);
        hint.setText("打开网易云音乐 App 扫一扫并确认登录；二维码由本机生成，不加载网页");
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        hint.setTextColor(subColor);
        hint.setPadding(dp(18), dp(2), dp(18), dp(4));
        wrap.addView(hint, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        LinearLayout center = new LinearLayout(this);
        center.setOrientation(LinearLayout.VERTICAL);
        center.setGravity(Gravity.CENTER_HORIZONTAL);
        center.setPadding(dp(24), dp(20), dp(24), dp(24));
        wrap.addView(center, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        FrameLayout qrBox = new FrameLayout(this);
        GradientDrawable qrBg = new GradientDrawable();
        qrBg.setColor(0xFFFFFFFF);
        qrBg.setCornerRadius(dp(18));
        qrBg.setStroke(dp(1), night ? 0xFF3A3A3C : 0xFFE2E5EC);
        qrBox.setBackground(qrBg);
        int qrSize = Math.min(dp(264), Math.max(dp(190), getResources().getDisplayMetrics().widthPixels - dp(120)));
        LinearLayout.LayoutParams qrBoxLp = new LinearLayout.LayoutParams(qrSize, qrSize);
        qrBoxLp.topMargin = dp(10);
        center.addView(qrBox, qrBoxLp);
        ImageView qr = new ImageView(this);
        qr.setScaleType(ImageView.ScaleType.FIT_CENTER);
        int qrPad = dp(12);
        FrameLayout.LayoutParams qrLp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        qrLp.setMargins(qrPad, qrPad, qrPad, qrPad);
        qrBox.addView(qr, qrLp);
        neteaseQrImage = qr;

        TextView status = new TextView(this);
        status.setText("正在获取二维码…");
        status.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        status.setGravity(Gravity.CENTER);
        status.setTextColor(textColor);
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        stLp.topMargin = dp(18);
        center.addView(status, stLp);
        neteaseQrStatus = status;

        TextView tip = new TextView(this);
        tip.setText("二维码约 2 分钟有效，过期后点下方「刷新二维码」\n登录后可同步「我喜欢的音乐」和自建歌单");
        tip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tip.setGravity(Gravity.CENTER);
        tip.setLineSpacing(dp(3), 1f);
        tip.setTextColor(subColor);
        LinearLayout.LayoutParams tipLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tipLp.topMargin = dp(8);
        center.addView(tip, tipLp);

        TextView refresh = new TextView(this);
        refresh.setText("刷新二维码");
        refresh.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        refresh.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        refresh.setTextColor(0xFFFFFFFF);
        refresh.setGravity(Gravity.CENTER);
        refresh.setPadding(dp(30), dp(13), dp(30), dp(13));
        GradientDrawable refreshBg = new GradientDrawable();
        refreshBg.setColor(accent);
        refreshBg.setCornerRadius(dp(13));
        refresh.setBackground(refreshBg);
        refresh.setOnClickListener(v -> refreshNeteaseQr());
        LinearLayout.LayoutParams refreshLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        refreshLp.topMargin = dp(22);
        center.addView(refresh, refreshLp);

        TextView webBtn = new TextView(this);
        webBtn.setText("改用网页登录");
        webBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        webBtn.setGravity(Gravity.CENTER);
        webBtn.setTextColor(accent);
        webBtn.setPadding(dp(22), dp(11), dp(22), dp(11));
        GradientDrawable webBg = new GradientDrawable();
        webBg.setColor(secondaryBg);
        webBg.setCornerRadius(dp(12));
        webBtn.setBackground(webBg);
        webBtn.setOnClickListener(v -> {
            closeNeteaseQrOverlay(false);
            showNeteaseLogin();
        });
        LinearLayout.LayoutParams webLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        webLp.topMargin = dp(10);
        center.addView(webBtn, webLp);

        neteaseQrOverlay = wrap;
        rootView.addView(wrap, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        startNeteaseQrThread();
    }

    /** 扫码或手机验证码登录成功后的统一收尾：读取账号资料并回调页面 */
    private void finishNeteaseNativeLogin(final String from) {
        JSONObject result = new JSONObject();
        boolean ok = false;
        try {
            if (!neteaseClient.hasSession()) {
                result.put("ok", false);
                result.put("from", from == null ? "" : from);
                result.put("error", "登录成功但未拿到网易云会话，请改用扫码或网页登录");
            } else {
                JSONObject acct = neteaseClient.accountAfterLogin();
                boolean logged = acct.optBoolean("loggedIn", false);
                result.put("ok", true);
                result.put("nickname", acct.optString("nickname", "网易云用户"));
                result.put("userId", acct.optString("userId", ""));
                result.put("vip", acct.optBoolean("vip", false));
                result.put("pending", !logged);
                ok = true;
            }
        } catch (Exception e) {
            try {
                result = new JSONObject();
                if (neteaseClient.hasSession()) {
                    result.put("ok", true);
                    result.put("nickname", "网易云用户");
                    result.put("userId", "");
                    result.put("vip", neteaseClient.isVip());
                    result.put("pending", true);
                    ok = true;
                } else {
                    result.put("ok", false);
                    result.put("from", from == null ? "" : from);
                    result.put("error", e.getMessage() == null ? "登录失败" : e.getMessage());
                }
            } catch (Exception ignored) {}
        }
        final JSONObject finalResult = result;
        final boolean finalOk = ok;
        runOnUiThread(() -> {
            if ("qr".equals(from)) {
                neteaseQrFinished = true;
                neteaseQrGen++;
                cleanupNeteaseQrOverlay();
            }
            if (finalOk) {
                try { CookieManager.getInstance().flush(); } catch (Exception ignored) {}
            }
            callJs("window.__onNeteaseLogin && window.__onNeteaseLogin(" + finalResult.toString() + ")");
        });
    }

    private void runTransfer(final String payloadJson) {
        JSONObject result = new JSONObject();
        try {
            JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
            if (qqClient == null || neteaseClient == null) throw new Exception("客户端尚未就绪");
            PlaylistTransfer transfer = new PlaylistTransfer(qqClient, neteaseClient);
            result = transfer.run(req,
                    msg -> {
                        if (!transferCancelled && transferRunning) {
                            callJs("window.__onTransferProgress && window.__onTransferProgress(" + JSONObject.quote(msg == null ? "" : msg) + ")");
                        }
                    },
                    () -> transferCancelled);
        } catch (Exception e) {
            try {
                result = new JSONObject();
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "跨平台导入失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            transferRunning = false;
        }
        callJs("window.__onTransferResult && window.__onTransferResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private void runNeteaseWrite(final String planJson) {
        JSONObject result = new JSONObject();
        try {
            JSONObject plan = new JSONObject(planJson == null ? "{}" : planJson);
            JSONObject data = neteaseClient.writePlan(
                    plan,
                    msg -> {
                        if (!neteaseWriteCancelled && neteaseWriteRunning) {
                            callJs("window.__onNeteaseWriteProgress && window.__onNeteaseWriteProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> neteaseWriteCancelled);
            result = data;
        } catch (NeteaseClient.NeteaseException e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage());
                result.put("risk", e.risk);
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "写入歌单失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            neteaseWriteRunning = false;
        }
        callJs("window.__onNeteaseWriteResult && window.__onNeteaseWriteResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private String readAssetText(String path) throws IOException {
        InputStream in = null;
        try {
            in = getAssets().open(path);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            try { if (in != null) in.close(); } catch (Exception ignored) {}
        }
    }

    private void cleanupLikeWebView() {
        if (likeWebTimeout != null) {
            try { mainHandler.removeCallbacks(likeWebTimeout); } catch (Exception ignored) {}
            likeWebTimeout = null;
        }
        WebView w = likeWebView;
        likeWebView = null;
        likeWebStarted = false;
        if (w != null) {
            try { w.stopLoading(); } catch (Exception ignored) {}
            try { if (rootView != null) rootView.removeView(w); } catch (Exception ignored) {}
            try { w.loadUrl("about:blank"); w.destroy(); } catch (Exception ignored) {}
        }
    }

    private void finishLikeWebResult(String json) {
        JSONObject result;
        try {
            result = new JSONObject(json == null ? "{}" : json);
        } catch (Exception e) {
            result = new JSONObject();
            try { result.put("ok", false); result.put("message", "操作结果解析失败"); } catch (Exception ignored) {}
        }
        try {
            if (result.optBoolean("riskBlocked", false)) {
                String err = result.optString("riskError", "网易云风控拦截");
                result.put("message", err + "（本次操作已中止，稍后可直接重试）");
            }
            if (neteaseActionCancelled && result.optBoolean("ok", false)) result.put("cancelled", true);
        } catch (Exception ignored) {}
        cleanupLikeWebView();
        neteaseActionRunning = false;
        callJs("window.__onNeteaseActionResult && window.__onNeteaseActionResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private void finishLikeWebError(String message) {
        JSONObject result = new JSONObject();
        try {
            result.put("ok", false);
            result.put("message", message == null ? "喜欢操作失败" : message);
        } catch (Exception ignored) {}
        finishLikeWebResult(result.toString());
    }

    private class LikeBridge {
        @JavascriptInterface
        public void progress(final String msg) {
            if (!neteaseActionRunning || neteaseActionCancelled) return;
            callJs("window.__onNeteaseActionProgress && window.__onNeteaseActionProgress(" + JSONObject.quote(msg == null ? "" : msg) + ")");
        }
        @JavascriptInterface
        public void done(final String json) {
            mainHandler.post(() -> finishLikeWebResult(json));
        }
    }

    // ---------------- v0.5.25：隐藏 WebView 官方网页会话只读同步/歌单详情 ----------------
    private class NeteaseReadBridge {
        @JavascriptInterface
        public void progress(final String msg) {
            mainHandler.post(() -> {
                if (neteaseReadWebView == null) return;
                String kind = neteaseReadKind;
                if ("playlist".equals(kind)) {
                    if (neteaseActionRunning && !neteaseActionCancelled) {
                        callJs("window.__onNeteaseActionProgress && window.__onNeteaseActionProgress(" + JSONObject.quote(msg == null ? "" : msg) + ")");
                    }
                } else if ("library".equals(kind)) {
                    if (neteaseTaskRunning && !neteaseCancelled) {
                        callJs("window.__onNeteaseProgress && window.__onNeteaseProgress(" + JSONObject.quote(msg == null ? "" : msg) + ")");
                    }
                }
            });
        }
        @JavascriptInterface
        public void done(final String json) {
            mainHandler.post(() -> {
                if (neteaseReadWebView == null) return;
                String kind = neteaseReadKind;
                int gen = neteaseReadGen;
                try {
                    JSONObject obj = new JSONObject(json == null ? "{}" : json);
                    String token = obj.optString("__msToken", "");
                    if (token.isEmpty() || !token.equals(String.valueOf(gen))) return;
                } catch (Exception e) {
                    return;
                }
                finishNeteaseReadWeb(kind, json, gen);
            });
        }
    }

    private void syncNeteaseCookiesToWebView() {
        try {
            if (neteaseClient == null) return;
            String raw = neteaseClient.exportCookieHeader();
            if (raw == null || raw.isEmpty()) return;
            CookieManager cm = CookieManager.getInstance();
            cm.setAcceptCookie(true);
            for (String part : raw.split(";")) {
                String one = part == null ? "" : part.trim();
                if (one.isEmpty() || one.indexOf('=') <= 0) continue;
                try { cm.setCookie("https://music.163.com", one); } catch (Exception ignored) {}
            }
            cm.flush();
        } catch (Exception ignored) {}
    }

    private void cancelNeteaseReadWebView(final boolean library) {
        mainHandler.post(() -> {
            if (neteaseReadWebView == null) return;
            try {
                String flag = library ? "window.__msReadCancel = true;" : "window.__msPlaylistReadCancel = true;";
                neteaseReadWebView.evaluateJavascript(flag + "void 0;", null);
            } catch (Exception ignored) {}
        });
    }

    private void cleanupNeteaseReadWebView() {
        if (neteaseReadWebTimeout != null) {
            try { mainHandler.removeCallbacks(neteaseReadWebTimeout); } catch (Exception ignored) {}
            neteaseReadWebTimeout = null;
        }
        WebView w = neteaseReadWebView;
        neteaseReadWebView = null;
        neteaseReadWebStarted = false;
        neteaseReadWebReady = false;
        neteaseReadKind = "";
        neteaseReadPayloadJson = "{}";
        neteaseReadGen++;
        if (w != null) {
            try { w.stopLoading(); } catch (Exception ignored) {}
            try { if (rootView != null) rootView.removeView(w); } catch (Exception ignored) {}
            try { w.loadUrl("about:blank"); w.destroy(); } catch (Exception ignored) {}
        }
    }

    private void releaseNeteaseReadWebTask() {
        if (neteaseReadWebTimeout != null) {
            try { mainHandler.removeCallbacks(neteaseReadWebTimeout); } catch (Exception ignored) {}
            neteaseReadWebTimeout = null;
        }
        neteaseReadKind = "";
        neteaseReadPayloadJson = "{}";
        neteaseReadGen++;
        // 保留 neteaseReadWebView / neteaseReadWebStarted / neteaseReadWebReady，下一次读取直接复用。
    }

    private void runNeteaseReadJs(final WebView view, final String kind, final JSONObject safeJob, final int gen) throws Exception {
        String lib = readAssetText("www/like-web.js");
        String token = "window.__msReadToken=" + JSONObject.quote(String.valueOf(gen)) + ";";
        String call = "playlist".equals(kind)
                ? "window.msRunNeteasePlaylistRead(" + (safeJob == null ? "{}" : safeJob.toString()) + ");void 0;"
                : "window.msRunNeteaseLibraryRead({});void 0;";
        view.evaluateJavascript(token + "\n" + lib + "\n" + call, null);
        neteaseReadWebReady = true;
    }

    private void startNeteaseReadWebTask(final String kind, final JSONObject job) {
        final JSONObject safeJob = job == null ? new JSONObject() : job;
        if (rootView == null) {
            final int gen0 = ++neteaseReadGen;
            neteaseReadKind = kind;
            neteaseReadPayloadJson = safeJob.toString();
            finishNeteaseReadWeb(kind, "{\"ok\":false,\"message\":\"页面尚未准备好，请稍后重试\"}", gen0);
            return;
        }
        syncNeteaseCookiesToWebView();
        if (neteaseReadWebView != null && neteaseReadWebStarted && neteaseReadWebReady) {
            // v0.5.27：复用已加载的隐藏 WebView，只重新注入脚本并下发任务，不再重建或重新加载 music.163.com。
            final int gen = ++neteaseReadGen;
            neteaseReadKind = kind;
            neteaseReadPayloadJson = safeJob.toString();
            try {
                runNeteaseReadJs(neteaseReadWebView, kind, safeJob, gen);
                return;
            } catch (Exception e) {
                cleanupNeteaseReadWebView();
            }
        } else if (neteaseReadWebView != null) {
            cleanupNeteaseReadWebView();
        }
        final int gen = ++neteaseReadGen;
        neteaseReadKind = kind;
        neteaseReadPayloadJson = safeJob.toString();
        final WebView w = new WebView(this);
        WebSettings ws = w.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        ws.setAllowFileAccessFromFileURLs(false);
        ws.setAllowUniversalAccessFromFileURLs(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);
        ws.setUserAgentString(NETEASE_WEB_UA);
        w.setBackgroundColor(Color.TRANSPARENT);
        w.setAlpha(0f);
        w.addJavascriptInterface(new NeteaseReadBridge(), "MSReadBridge");
        w.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                if (neteaseReadWebView != view || neteaseReadWebStarted) return;
                neteaseReadWebStarted = true;
                neteaseReadWebReady = false;
                if (neteaseReadWebTimeout != null) {
                    try { mainHandler.removeCallbacks(neteaseReadWebTimeout); } catch (Exception ignored) {}
                    neteaseReadWebTimeout = null;
                }
                try {
                    runNeteaseReadJs(view, kind, safeJob, gen);
                } catch (Exception e) {
                    finishNeteaseReadWeb(kind, "{\"ok\":false,\"message\":\"网页环境启动失败\"}", gen);
                }
            }
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, android.webkit.WebResourceError error) {
                if (neteaseReadWebView == view && !neteaseReadWebStarted && request != null && request.isForMainFrame()) {
                    finishNeteaseReadWeb(kind, "{\"ok\":false,\"message\":\"网页环境加载失败\"}", gen);
                }
            }
        });
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(1, 1);
        rootView.addView(w, lp);
        neteaseReadWebView = w;
        neteaseReadWebTimeout = () -> {
            if (neteaseReadWebView != null && !neteaseReadWebStarted) {
                finishNeteaseReadWeb(kind, "{\"ok\":false,\"message\":\"网页环境加载超时\"}", gen);
            }
        };
        mainHandler.postDelayed(neteaseReadWebTimeout, 25000L);
        w.loadUrl("https://music.163.com/");
    }

    private void finishNeteaseReadWeb(final String kind, final String json, final int gen) {
        if (gen != neteaseReadGen) return;
        JSONObject res;
        try {
            res = new JSONObject(json == null ? "{}" : json);
        } catch (Exception e) {
            res = new JSONObject();
            try { res.put("ok", false); res.put("message", "读取结果解析失败"); } catch (Exception ignored) {}
        }
        final String payload = neteaseReadPayloadJson;
        releaseNeteaseReadWebTask();
        boolean ok = res.optBoolean("ok", false);
        boolean risk = res.optBoolean("risk", false);
        boolean cancelled = res.optBoolean("cancelled", false);
        if ("playlist".equals(kind)) {
            if (neteaseActionCancelled && !cancelled) {
                try {
                    res = new JSONObject();
                    res.put("ok", false);
                    res.put("cancelled", true);
                    res.put("message", "已停止");
                } catch (Exception ignored) {}
                ok = false; cancelled = true;
            }
            if (!ok && !risk && !cancelled && !neteaseActionCancelled) {
                // 网页环境不可用时退回原生读取，保持老设备/异常网络下的可用性
                new Thread(() -> runNeteaseAction(payload == null ? "{}" : payload), "MusicSorter-netease-action").start();
                return;
            }
            neteaseActionRunning = false;
            callJs("window.__onNeteaseActionResult && window.__onNeteaseActionResult(" + JSONObject.quote(res.toString()) + ")");
            return;
        }
        if (neteaseCancelled && !cancelled) {
            try {
                res = new JSONObject();
                res.put("ok", false);
                res.put("cancelled", true);
                res.put("message", "已停止");
            } catch (Exception ignored) {}
            ok = false; cancelled = true;
        }
        if (!ok && !risk && !cancelled && !neteaseCancelled) {
            // 官方网页环境未启动成功时退回原生同步（不再有本地 24 小时风控锁）
            new Thread(() -> runNeteaseSync(), "MusicSorter-netease-sync").start();
            return;
        }
        if (ok) {
            try {
                JSONObject acc = res.optJSONObject("account");
                if (acc != null) {
                    acc.put("vip", neteaseClient.isVip());
                    String nickname = acc.optString("nickname", "网易云用户");
                    String userId = acc.optString("userId", "");
                    if (neteaseClient != null) neteaseClient.saveAccount(nickname, userId);
                }
            } catch (Exception ignored) {}
        }
        neteaseTaskRunning = false;
        callJs("window.__onNeteaseLibrary && window.__onNeteaseLibrary(" + JSONObject.quote(res.toString()) + ")");
    }

    private void startLikeWebAction(final JSONObject req) {
        cleanupLikeWebView();
        final boolean like = "like".equals(req.optString("action"));
        final JSONArray songs = req.optJSONArray("songs");
        if (songs == null || songs.length() == 0) {
            finishLikeWebError("没有要处理的歌曲");
            return;
        }
        if (!neteaseClient.hasSession()) {
            finishLikeWebError("还没有登录网易云音乐，请先登录");
            return;
        }
        if (rootView == null) {
            finishLikeWebError("页面尚未准备好，请稍后重试");
            return;
        }
        final WebView w = new WebView(this);
        WebSettings ws = w.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        ws.setAllowFileAccessFromFileURLs(false);
        ws.setAllowUniversalAccessFromFileURLs(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);
        ws.setUserAgentString(NETEASE_WEB_UA);
        w.setBackgroundColor(Color.TRANSPARENT);
        w.setAlpha(0f);
        w.addJavascriptInterface(new LikeBridge(), "MSLikeBridge");
        w.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                if (likeWebView != view || likeWebStarted) return;
                likeWebStarted = true;
                if (likeWebTimeout != null) {
                    try { mainHandler.removeCallbacks(likeWebTimeout); } catch (Exception ignored) {}
                    likeWebTimeout = null;
                }
                try {
                    String js = readAssetText("www/like-web.js");
                    view.evaluateJavascript(js, null);
                    JSONObject job = new JSONObject();
                    job.put("like", like);
                    job.put("songs", songs);
                    view.evaluateJavascript("window.msRunWeapiLikes(" + job.toString() + ");void 0;", null);
                } catch (Exception e) {
                    finishLikeWebError("网页环境启动失败：" + (e.getMessage() == null ? "未知错误" : e.getMessage()));
                }
            }
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, android.webkit.WebResourceError error) {
                if (likeWebView == view && request != null && request.isForMainFrame()) {
                    finishLikeWebError("网页环境加载失败，请检查网络后重试");
                }
            }
        });
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(1, 1);
        rootView.addView(w, lp);
        likeWebView = w;
        likeWebTimeout = () -> {
            if (likeWebView != null && !likeWebStarted) finishLikeWebError("网页环境加载超时，请稍后重试");
        };
        mainHandler.postDelayed(likeWebTimeout, 20000L);
        w.loadUrl("https://music.163.com/");
    }

    private void runNeteaseAction(final String payloadJson) {
        JSONObject result = new JSONObject();
        try {
            final JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
            String act = req.optString("action");
            if ("like".equals(act) || "unlike".equals(act)) {
                mainHandler.post(() -> startLikeWebAction(req));
                return;
            }
            JSONObject data = neteaseClient.executeAction(
                    req,
                    msg -> {
                        if (!neteaseActionCancelled && neteaseActionRunning) {
                            callJs("window.__onNeteaseActionProgress && window.__onNeteaseActionProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> neteaseActionCancelled);
            if (neteaseActionCancelled && data != null && data.optBoolean("ok", false)) {
                data.put("cancelled", true);
            }
            result = data;
        } catch (NeteaseClient.CancelledException e) {
            try {
                result.put("ok", false);
                result.put("cancelled", true);
                result.put("message", "已停止");
            } catch (Exception ignored) {}
        } catch (NeteaseClient.NeteaseException e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage());
                result.put("risk", e.risk);
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "操作失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            neteaseActionRunning = false;
        }
        callJs("window.__onNeteaseActionResult && window.__onNeteaseActionResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private void runNeteaseSync() {
        JSONObject result = new JSONObject();
        try {
            JSONObject data = neteaseClient.fetchLibrary(
                    msg -> {
                        if (!neteaseCancelled) {
                            callJs("window.__onNeteaseProgress && window.__onNeteaseProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> neteaseCancelled);
            if (neteaseCancelled) {
                result.put("ok", false);
                result.put("cancelled", true);
            } else {
                result = data;
            }
        } catch (NeteaseClient.CancelledException e) {
            try {
                result.put("ok", false);
                result.put("cancelled", true);
            } catch (Exception ignored) {}
        } catch (NeteaseClient.NeteaseException e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage());
                result.put("risk", e.risk);
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "同步失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            neteaseTaskRunning = false;
        }
        callJs("window.__onNeteaseLibrary && window.__onNeteaseLibrary(" + JSONObject.quote(result.toString()) + ")");
    }

    private void ensureNotificationPermission() {
        if (Build.VERSION.SDK_INT < 33 || notificationPermissionAsked) return;
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        notificationPermissionAsked = true;
        try {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
        } catch (Exception ignored) {}
    }

    private void callJs(final String script) {
        final String safe = script.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029");
        runOnUiThread(() -> {
            if (webView != null) webView.evaluateJavascript(safe, null);
        });
    }

    private String readUriText(Uri uri) throws IOException {
        InputStream in = getContentResolver().openInputStream(uri);
        if (in == null) throw new IOException("无法打开文件");
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            int total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > MAX_IMPORT_BYTES) throw new IOException("文件过大（上限 8MB）");
                out.write(buf, 0, n);
            }
            return out.toString("UTF-8");
        } finally {
            try { in.close(); } catch (Exception ignored) {}
        }
    }

    private String queryDisplayName(Uri uri) {
        String name = "导入文件";
        Cursor cursor = null;
        try {
            cursor = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
            if (cursor != null && cursor.moveToFirst()) {
                int idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) {
                    String v = cursor.getString(idx);
                    if (v != null && !v.isEmpty()) name = v;
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (cursor != null) try { cursor.close(); } catch (Exception ignored) {}
        }
        return name;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_OPEN_FILE) {
            if (resultCode != RESULT_OK || data == null || data.getData() == null) {
                callJs("window.__onFilePicked && window.__onFilePicked({ok:false,cancelled:true})");
                return;
            }
            final Uri uri = data.getData();
            new Thread(() -> {
                try {
                    String text = readUriText(uri);
                    String name = queryDisplayName(uri);
                    JSONObject obj = new JSONObject();
                    obj.put("ok", true);
                    obj.put("cancelled", false);
                    obj.put("name", name);
                    obj.put("content", text);
                    callJs("window.__onFilePicked && window.__onFilePicked(" + obj + ")");
                } catch (Exception e) {
                    try {
                        JSONObject obj = new JSONObject();
                        obj.put("ok", false);
                        obj.put("cancelled", false);
                        obj.put("error", e.getMessage() == null ? "读取失败" : e.getMessage());
                        callJs("window.__onFilePicked && window.__onFilePicked(" + obj + ")");
                    } catch (Exception ignored) {}
                }
            }, "MusicSorter-import").start();
        } else if (requestCode == REQ_CREATE_FILE) {
            if (resultCode != RESULT_OK || data == null || data.getData() == null) {
                callJs("window.__onFileExported && window.__onFileExported({ok:false,cancelled:true})");
                pendingExportContent = null;
                pendingExportName = null;
                return;
            }
            final Uri uri = data.getData();
            final String content = pendingExportContent == null ? "" : pendingExportContent;
            final String name = pendingExportName == null ? "MusicSorter-backup.json" : pendingExportName;
            pendingExportContent = null;
            pendingExportName = null;
            new Thread(() -> {
                try {
                    OutputStream out = getContentResolver().openOutputStream(uri);
                    if (out == null) throw new IOException("无法写入文件");
                    out.write(content.getBytes(StandardCharsets.UTF_8));
                    out.flush();
                    out.close();
                    JSONObject obj = new JSONObject();
                    obj.put("ok", true);
                    obj.put("name", name);
                    callJs("window.__onFileExported && window.__onFileExported(" + obj + ")");
                } catch (Exception e) {
                    try {
                        JSONObject obj = new JSONObject();
                        obj.put("ok", false);
                        obj.put("error", e.getMessage() == null ? "保存失败" : e.getMessage());
                        callJs("window.__onFileExported && window.__onFileExported(" + obj + ")");
                    } catch (Exception ignored) {}
                }
            }, "MusicSorter-export").start();
        }
    }

    private String guessMime(String path) {
        String lower = path.toLowerCase();
        if (lower.endsWith(".html")) return "text/html";
        if (lower.endsWith(".css")) return "text/css";
        if (lower.endsWith(".js")) return "application/javascript";
        if (lower.endsWith(".svg")) return "image/svg+xml";
        if (lower.endsWith(".png")) return "image/png";
        if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
        if (lower.endsWith(".json")) return "application/json";
        if (lower.endsWith(".woff2")) return "font/woff2";
        return "application/octet-stream";
    }

    private class LocalAssetClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (uri == null || !"file".equals(uri.getScheme())) return true;
            String path = uri.getPath();
            return !(path != null && path.startsWith("/android_asset/www/") && !path.contains(".."));
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            super.onPageFinished(view, url);
            view.evaluateJavascript("window.__pageLoaded && window.__pageLoaded()", null);
            dispatchPendingMediaAction();
        }
    }

    /** 从封面图片提取两种主色相（0-359），供播放器/歌词页弥散光与强调色使用。 */
    private static int[] extractCoverHues(String urlStr) {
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
            byte[] bytes;
            try (InputStream in = conn.getInputStream();
                 ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
                byte[] buf = new byte[8192];
                int n, total = 0;
                while ((n = in.read(buf)) > 0) {
                    total += n;
                    if (total > 4 * 1024 * 1024) return null;
                    bos.write(buf, 0, n);
                }
                bytes = bos.toByteArray();
            }
            Bitmap src = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
            if (src == null) return null;
            Bitmap bmp = Bitmap.createScaledBitmap(src, 32, 32, true);
            if (bmp != src) src.recycle();
            int[] px = new int[32 * 32];
            bmp.getPixels(px, 0, 32, 0, 0, 32, 32);
            bmp.recycle();
            int[] counts = new int[24];
            float[] weights = new float[24];
            for (int color : px) {
                if (Color.alpha(color) < 160) continue;
                int r = Color.red(color), g = Color.green(color), b = Color.blue(color);
                int max = Math.max(r, Math.max(g, b));
                int min = Math.min(r, Math.min(g, b));
                float l = (max + min) / 510f;
                if (l < 0.10f || l > 0.93f) continue;
                int d = max - min;
                float sat = max == 0 ? 0f : (float) d / max;
                if (sat < 0.14f) continue;
                float h;
                if (max == r) h = ((g - b) / (float) d) % 6f;
                else if (max == g) h = (b - r) / (float) d + 2f;
                else h = (r - g) / (float) d + 4f;
                h = (h * 60f + 360f) % 360f;
                int bin = Math.min(23, Math.max(0, (int) (h / 15f)));
                counts[bin]++;
                weights[bin] += sat * (0.45f + (1f - Math.abs(l - 0.55f) * 1.4f));
            }
            int first = -1, second = -1;
            for (int i = 0; i < 24; i++) {
                if (counts[i] > 2 && weights[i] > 0f && (first < 0 || weights[i] > weights[first])) first = i;
            }
            if (first < 0) return null;
            float firstHue = first * 15f + 7.5f;
            for (int i = 0; i < 24; i++) {
                if (i == first || counts[i] <= 2) continue;
                float hue = i * 15f + 7.5f;
                float dist = Math.abs(hue - firstHue);
                dist = Math.min(dist, 360f - dist);
                if (dist < 42f || weights[i] < weights[first] * 0.18f) continue;
                if (second < 0 || weights[i] > weights[second]) second = i;
            }
            if (second < 0) {
                for (int i = 0; i < 24; i++) {
                    if (i == first || counts[i] <= 2) continue;
                    float hue = i * 15f + 7.5f;
                    float dist = Math.abs(hue - firstHue);
                    dist = Math.min(dist, 360f - dist);
                    if (dist < 30f) continue;
                    if (second < 0 || weights[i] > weights[second]) second = i;
                }
            }
            int h1 = Math.round(firstHue);
            int h2 = second >= 0 ? Math.round(second * 15f + 7.5f) : (h1 + 46) % 360;
            return new int[]{h1, h2};
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private class Bridge {
        @JavascriptInterface
        public String getSystemTheme() {
            return systemIsNight() ? "dark" : "light";
        }

        @JavascriptInterface
        public boolean isDynamicColorSupported() {
            if (Build.VERSION.SDK_INT < 31) return false;
            int id = getResources().getIdentifier("system_accent1_500", "color", "android");
            return id != 0;
        }

        @JavascriptInterface
        public String getDynamicAccent() {
            if (Build.VERSION.SDK_INT < 31) return "";
            try {
                int id = getResources().getIdentifier("system_accent1_500", "color", "android");
                if (id == 0) return "";
                int color = getColor(id);
                return String.format("#%06X", color & 0xFFFFFF);
            } catch (Exception e) {
                return "";
            }
        }

        @JavascriptInterface
        public String getInsets() {
            return lastInsetsJson;
        }

        @JavascriptInterface
        public void setSystemBars(final String theme) {
            final boolean dark = "dark".equals(theme);
            runOnUiThread(() -> applySystemBars(dark, true));
        }

        @JavascriptInterface
        public void haptic() {
            runOnUiThread(() -> {
                if (rootView != null) {
                    rootView.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
                }
            });
        }

        @JavascriptInterface
        public void ready() {
            runOnUiThread(() -> {
                webReady = true;
                maybeHideSplash();
            });
        }

        @JavascriptInterface
        public void updateMediaSession(final String json) {
            runOnUiThread(() -> {
                if (json == null) return;
                try {
                    JSONObject state = new JSONObject(json);
                    if (state.optBoolean("active", false)) ensureNotificationPermission();
                } catch (Exception ignored) {}
                PlaybackService.pushState(MainActivity.this, json);
            });
        }

        @JavascriptInterface
        public void nativeAudioLoad(final String payloadJson) {
            PlaybackService.loadUrl(MainActivity.this, payloadJson);
        }

        @JavascriptInterface
        public void nativeAudioPlay(final int fadeInMs) {
            PlaybackService.play(MainActivity.this, fadeInMs);
        }

        @JavascriptInterface
        public void nativeAudioPause(final int fadeOutMs) {
            PlaybackService.pause(MainActivity.this, fadeOutMs);
        }

        @JavascriptInterface
        public void nativeAudioStop() {
            PlaybackService.stopAudio(MainActivity.this);
        }

        @JavascriptInterface
        public void nativeAudioSeekTo(final double positionMs) {
            PlaybackService.seekTo(MainActivity.this, Math.round(positionMs));
        }

        @JavascriptInterface
        public void setMixWithOthers(final boolean mix) {
            PlaybackService.setMixWithOthers(MainActivity.this, mix);
        }

        @JavascriptInterface
        public boolean getMixWithOthers() {
            return PlaybackService.isMixWithOthers(MainActivity.this);
        }

        @JavascriptInterface
        public void pickFile() {
            runOnUiThread(() -> {
                try {
                    Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    intent.addCategory(Intent.CATEGORY_OPENABLE);
                    intent.setType("*/*");
                    intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{
                            "application/json", "text/plain", "text/csv", "application/octet-stream", "*/*"
                    });
                    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    startActivityForResult(intent, REQ_OPEN_FILE);
                } catch (ActivityNotFoundException e) {
                    callJs("window.__onFilePicked && window.__onFilePicked({ok:false,cancelled:false,error:'系统没有文件选择器'})");
                }
            });
        }

        @JavascriptInterface
        public void exportFile(final String filename, final String content, final String mime) {
            runOnUiThread(() -> {
                try {
                    pendingExportName = filename;
                    pendingExportContent = content;
                    Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                    intent.addCategory(Intent.CATEGORY_OPENABLE);
                    intent.setType(mime == null || mime.isEmpty() ? "application/json" : mime);
                    intent.putExtra(Intent.EXTRA_TITLE, filename);
                    intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                    startActivityForResult(intent, REQ_CREATE_FILE);
                } catch (ActivityNotFoundException e) {
                    callJs("window.__onFileExported && window.__onFileExported({ok:false,error:'系统没有文件保存器'})");
                }
            });
        }

        @JavascriptInterface
        public void copyText(final String text) {
            runOnUiThread(() -> {
                try {
                    ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    if (cm == null) return;
                    cm.setPrimaryClip(ClipData.newPlainText("MusicSorter", text == null ? "" : text));
                } catch (Exception ignored) {}
            });
        }

        @JavascriptInterface
        public void openApp(final String platform) {
            runOnUiThread(() -> {
                String pkg = "qq".equals(platform) ? "com.tencent.qqmusic" : "com.netease.cloudmusic";
                try {
                    Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
                    if (launch == null) {
                        callJs("window.__onAppOpen && window.__onAppOpen({ok:false,platform:" + JSONObject.quote(platform == null ? "" : platform) + "})");
                        return;
                    }
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(launch);
                } catch (Exception e) {
                    callJs("window.__onAppOpen && window.__onAppOpen({ok:false,platform:" + JSONObject.quote(platform == null ? "" : platform) + "})");
                }
            });
        }

        @JavascriptInterface
        public String getNeteaseAccount() {
            return neteaseClient == null ? "{}" : neteaseClient.getAccountJson();
        }

        @JavascriptInterface
        public String getQqAccount() {
            return qqClient == null ? "{}" : qqClient.getAccountJson();
        }

        @JavascriptInterface
        public void refreshVipStatus() {
            // 两个平台各自独立刷新：任一平台网络慢/风控不阻塞另一个平台显示会员状态。
            if (neteaseClient != null) {
                new Thread(() -> {
                    try {
                        Boolean v = neteaseClient.refreshVip();
                        if (v != null) {
                            JSONObject status = new JSONObject();
                            status.put("netease", v.booleanValue());
                            callJs("window.__onVipStatus && window.__onVipStatus(" + status.toString() + ")");
                        }
                    } catch (Exception ignored) {}
                }, "MusicSorter-vip-netease").start();
            }
            if (qqClient != null) {
                new Thread(() -> {
                    try {
                        Boolean v = qqClient.refreshVip();
                        if (v != null) {
                            JSONObject status = new JSONObject();
                            status.put("qq", v.booleanValue());
                            callJs("window.__onVipStatus && window.__onVipStatus(" + status.toString() + ")");
                        }
                    } catch (Exception ignored) {}
                }, "MusicSorter-vip-qq").start();
            }
        }

        @JavascriptInterface
        public void openQqLogin() {
            runOnUiThread(() -> showQqConfirmLogin());
        }

        @JavascriptInterface
        public void logoutQq() {
            runOnUiThread(() -> {
                closeQqLoginOverlay(false);
                qqCancelled = true;
                qqWriteCancelled = true;
                qqActionCancelled = true;
                new Thread(() -> {
                    if (qqClient != null) qqClient.logout();
                    callJs("window.__onQqLogout && window.__onQqLogout({ok:true})");
                }, "MusicSorter-qq-logout").start();
            });
        }

        @JavascriptInterface
        public void fetchQqLibrary() {
            if (qqTaskRunning || qqWriteRunning || qqActionRunning) return;
            qqTaskRunning = true;
            qqCancelled = false;
            new Thread(() -> runQqSync(), "MusicSorter-qq-sync").start();
        }

        @JavascriptInterface
        public void writeQqPlan(final String planJson) {
            if (qqWriteRunning || qqTaskRunning || qqActionRunning) return;
            qqWriteRunning = true;
            qqWriteCancelled = false;
            new Thread(() -> runQqWrite(planJson), "MusicSorter-qq-write").start();
        }

        @JavascriptInterface
        public void qqAction(final String payloadJson) {
            if (qqActionRunning || qqWriteRunning || qqTaskRunning) return;
            qqActionRunning = true;
            qqActionCancelled = false;
            new Thread(() -> runQqAction(payloadJson), "MusicSorter-qq-action").start();
        }

        @JavascriptInterface
        public void openNeteaseLogin() {
            runOnUiThread(() -> showNeteaseLogin());
        }

        @JavascriptInterface
        public void openNeteaseQrLogin() {
            // 网易云对第三方扫码确认后返回 8821（安全环境风险），原生二维码已无法完成登录；
            // 统一改为打开 App 内官方网页登录页（仍在本 App 内，不跳外部浏览器）。
            runOnUiThread(() -> showNeteaseLogin());
        }

        @JavascriptInterface
        public void neteaseSmsSend(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                try {
                    JSONObject p = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    String phone = p.optString("phone", "").trim();
                    String ctcode = p.optString("ctcode", "86").trim();
                    if (ctcode.isEmpty()) ctcode = "86";
                    out = neteaseClient.loginSmsSend(phone, ctcode);
                } catch (Exception e) {
                    try {
                        out.put("ok", false);
                        out.put("message", e.getMessage() == null ? "发送验证码失败" : e.getMessage());
                    } catch (Exception ignored) {}
                }
                callJs("window.__onNeteaseSmsSent && window.__onNeteaseSmsSent(" + out.toString() + ")");
            }, "MusicSorter-netease-sms-send").start();
        }

        @JavascriptInterface
        public void neteaseSmsLogin(final String payloadJson) {
            if (neteaseSmsBusy) return;
            neteaseSmsBusy = true;
            new Thread(() -> {
                JSONObject out = new JSONObject();
                try {
                    JSONObject p = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    String phone = p.optString("phone", "").trim();
                    String code = p.optString("code", "").trim();
                    String ctcode = p.optString("ctcode", "86").trim();
                    if (ctcode.isEmpty()) ctcode = "86";
                    out = neteaseClient.loginSmsLogin(phone, code, ctcode);
                } catch (Exception e) {
                    try {
                        out.put("ok", false);
                        out.put("message", e.getMessage() == null ? "手机号登录失败" : e.getMessage());
                    } catch (Exception ignored) {}
                } finally {
                    neteaseSmsBusy = false;
                }
                boolean ok = out.optBoolean("ok", false);
                if (ok) {
                    finishNeteaseNativeLogin("phone");
                } else {
                    try {
                        out.put("from", "phone");
                        if (!out.has("error")) out.put("error", out.optString("message", "登录失败"));
                    } catch (Exception ignored) {}
                    callJs("window.__onNeteaseLogin && window.__onNeteaseLogin(" + out.toString() + ")");
                }
            }, "MusicSorter-netease-sms-login").start();
        }

        @JavascriptInterface
        public void logoutNetease() {
            runOnUiThread(() -> {
                if (loginOverlay != null) closeLoginOverlay(false);
                if (neteaseQrOverlay != null) { neteaseQrFinished = true; neteaseQrGen++; cleanupNeteaseQrOverlay(); }
                neteaseCancelled = true;
                neteaseWriteCancelled = true;
                neteaseActionCancelled = true;
                if (neteaseClient != null) neteaseClient.logout();
                cleanupNeteaseReadWebView();
                try {
                    CookieManager.getInstance().removeAllCookies(null);
                    CookieManager.getInstance().flush();
                } catch (Exception ignored) {}
                callJs("window.__onNeteaseLogout && window.__onNeteaseLogout({ok:true})");
            });
        }

        @JavascriptInterface
        public void fetchNeteaseLibrary() {
            if (neteaseTaskRunning || neteaseWriteRunning || neteaseActionRunning) return;
            neteaseTaskRunning = true;
            neteaseCancelled = false;
            runOnUiThread(() -> {
                if (neteaseCancelled) { neteaseTaskRunning = false; return; }
                if (neteaseClient != null && neteaseClient.hasSession() && rootView != null) {
                    try {
                        startNeteaseReadWebTask("library", new JSONObject());
                        return;
                    } catch (Exception ignored) {}
                }
                new Thread(() -> runNeteaseSync(), "MusicSorter-netease-sync").start();
            });
        }

        @JavascriptInterface
        public void transferPlaylists(final String payloadJson) {
            if (transferRunning || qqActionRunning || qqWriteRunning || qqTaskRunning
                    || neteaseActionRunning || neteaseWriteRunning || neteaseTaskRunning) return;
            transferRunning = true;
            transferCancelled = false;
            new Thread(() -> runTransfer(payloadJson), "MusicSorter-transfer").start();
        }

        @JavascriptInterface
        public void cancelTransfer() {
            transferCancelled = true;
            qqActionCancelled = true;
            qqWriteCancelled = true;
            qqCancelled = true;
            neteaseActionCancelled = true;
            neteaseWriteCancelled = true;
            neteaseCancelled = true;
        }

        @JavascriptInterface
        public void cancelNeteaseTask() {
            neteaseCancelled = true;
            qqCancelled = true;
            cancelNeteaseReadWebView(true);
        }

        @JavascriptInterface
        public void writeNeteasePlan(final String planJson) {
            if (neteaseWriteRunning || neteaseTaskRunning || neteaseActionRunning) return;
            neteaseWriteRunning = true;
            neteaseWriteCancelled = false;
            new Thread(() -> runNeteaseWrite(planJson), "MusicSorter-netease-write").start();
        }

        @JavascriptInterface
        public void cancelNeteaseWrite() {
            neteaseWriteCancelled = true;
            qqWriteCancelled = true;
        }

        @JavascriptInterface
        public void neteaseAction(final String payloadJson) {
            if (neteaseActionRunning || neteaseWriteRunning || neteaseTaskRunning) return;
            neteaseActionRunning = true;
            neteaseActionCancelled = false;
            final String payload = payloadJson == null ? "{}" : payloadJson;
            runOnUiThread(() -> {
                boolean viaWeb = false;
                try {
                    JSONObject req = new JSONObject(payload);
                    if ("fetchPlaylist".equals(req.optString("action")) && neteaseClient != null && neteaseClient.hasSession() && rootView != null) {
                        JSONObject job = new JSONObject();
                        String pid = req.optString("playlistId", "");
                        if (pid.isEmpty()) pid = req.optString("songlistId", "");
                        job.put("playlistId", pid);
                        startNeteaseReadWebTask("playlist", job);
                        viaWeb = true;
                    }
                } catch (Exception ignored) {}
                if (!viaWeb) new Thread(() -> runNeteaseAction(payload), "MusicSorter-netease-action").start();
            });
        }

        @JavascriptInterface
        public void cancelNeteaseAction() {
            neteaseActionCancelled = true;
            qqActionCancelled = true;
            mainHandler.post(() -> {
                if (likeWebView != null) {
                    try { likeWebView.evaluateJavascript("window.__msLikeCancel = true; void 0;", null); } catch (Exception ignored) {}
                }
            });
            cancelNeteaseReadWebView(false);
        }

        @JavascriptInterface
        public void getTrackMeta(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                String requestId = "";
                String platform = "netease";
                try {
                    JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    requestId = req.optString("requestId", "");
                    platform = req.optString("platform", "netease");
                    if ("qq".equals(platform)) {
                        if (qqClient == null) throw new QqClient.QqException("QQ 音乐客户端尚未就绪");
                        out = qqClient.getTrackMeta(req.optString("songId", ""), req.optString("mid", ""), req.optInt("songType", 0));
                    } else {
                        if (neteaseClient == null) throw new NeteaseClient.NeteaseException("网易云客户端尚未就绪");
                        out = neteaseClient.getTrackMeta(req.optString("songId", ""));
                    }
                    if (out == null) out = new JSONObject();
                    out.put("requestId", requestId);
                } catch (Exception e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("ok", false);
                        out.put("cover", "");
                        out.put("lyric", "");
                        out.put("album", "");
                        out.put("message", e.getMessage() == null ? "加载歌曲信息失败" : e.getMessage());
                    } catch (Exception ignored) {}
                }
                try {
                    out.put("platform", platform);
                    out.put("sourcePlatform", platform);
                } catch (Exception ignored) {}
                callJs("window.__onTrackMeta && window.__onTrackMeta(" + JSONObject.quote(out.toString()) + ")");
            }, "MusicSorter-track-meta").start();
        }

        @JavascriptInterface
        public void lookupOriginalArtist(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                String requestId = "";
                try {
                    JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    requestId = req.optString("requestId", "");
                    String query = req.optString("query", "").trim();
                    if (query.isEmpty()) throw new Exception("缺少歌名");
                    if (qqClient == null) throw new QqClient.QqException("QQ 音乐客户端尚未就绪");
                    JSONArray candidates = qqClient.searchSongCandidates(query, 10);
                    out.put("requestId", requestId);
                    out.put("ok", true);
                    out.put("candidates", candidates);
                } catch (Exception e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("ok", false);
                        out.put("message", e.getMessage() == null ? "搜索原唱失败" : e.getMessage());
                        out.put("candidates", new JSONArray());
                    } catch (Exception ignored) {}
                }
                callJs("window.__onOriginalArtist && window.__onOriginalArtist(" + JSONObject.quote(out.toString()) + ")");
            }, "MusicSorter-original-artist").start();
        }

        @JavascriptInterface
        public void getCoverPalette(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                String requestId = "";
                try {
                    JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    requestId = req.optString("requestId", "");
                    String url = req.optString("url", "");
                    out.put("requestId", requestId);
                    int[] hues = (url == null || url.trim().isEmpty()) ? null : extractCoverHues(url.trim());
                    if (hues == null) {
                        out.put("ok", false);
                    } else {
                        out.put("ok", true);
                        out.put("h1", hues[0]);
                        out.put("h2", hues[1]);
                    }
                } catch (Exception e) {
                    try { out = new JSONObject(); out.put("requestId", requestId); out.put("ok", false); } catch (Exception ignored) {}
                }
                callJs("window.__onCoverPalette && window.__onCoverPalette(" + JSONObject.quote(out.toString()) + ")");
            }, "MusicSorter-cover-palette").start();
        }

        @JavascriptInterface
        public void getPlayUrl(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                String requestId = "";
                String platform = "netease";
                try {
                    JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    requestId = req.optString("requestId", "");
                    platform = req.optString("platform", "netease");
                    String quality = req.optString("quality", "standard");
                    if ("qq".equals(platform)) {
                        if (qqClient == null) throw new QqClient.QqException("QQ 音乐客户端尚未就绪");
                        out = qqClient.getPlaybackUrl(req.optString("songId", ""), req.optString("mid", ""), req.optInt("songType", 0), quality);
                    } else {
                        if (neteaseClient == null) throw new NeteaseClient.NeteaseException("网易云客户端尚未就绪");
                        out = neteaseClient.getPlaybackUrl(req.optString("songId", ""), quality);
                    }
                    if (out == null) out = new JSONObject();
                    out.put("requestId", requestId);
                } catch (QqClient.QqException e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("ok", false);
                        out.put("reason", e.expired ? "expired" : "error");
                        out.put("expired", e.expired);
                        out.put("retryable", !e.expired);
                        out.put("message", e.getMessage() == null ? "获取 QQ 音乐播放地址失败" : e.getMessage());
                    } catch (Exception ignored) {}
                } catch (NeteaseClient.NeteaseException e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("ok", false);
                        out.put("reason", e.risk ? "risk" : "error");
                        out.put("retryable", false);
                        out.put("message", e.getMessage() == null ? "获取网易云播放地址失败" : e.getMessage());
                    } catch (Exception ignored) {}
                } catch (Exception e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("ok", false);
                        out.put("reason", "error");
                        out.put("retryable", true);
                        out.put("message", e.getMessage() == null ? "获取播放地址失败" : e.getMessage());
                    } catch (Exception ignored) {}
                }
                try { out.put("platform", platform); } catch (Exception ignored) {}
                callJs("window.__onPlayUrl && window.__onPlayUrl(" + out.toString() + ")");
            }, "MusicSorter-play-url").start();
        }

        @JavascriptInterface
        public void getArtistData(final String payloadJson) {
            new Thread(() -> {
                JSONObject out = new JSONObject();
                String requestId = "";
                String platform = "";
                try {
                    JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
                    requestId = req.optString("requestId", "");
                    platform = req.optString("platform", "netease");
                    String action = req.optString("action", "detail");
                    int page = req.optInt("page", 1);
                    int limit = req.optInt("limit", 30);
                    String order = req.optString("order", "hot");
                    if ("qq".equals(platform)) {
                        if (qqClient == null) throw new QqClient.QqException("QQ 音乐客户端尚未就绪");
                        if ("search".equals(action)) {
                            JSONArray items = qqClient.searchArtists(req.optString("name", ""), limit <= 0 ? 5 : limit);
                            out.put("ok", true);
                            out.put("items", items);
                        } else if ("detail".equals(action)) {
                            out = qqClient.getArtistDetail(req.optString("artistId", ""));
                        } else if ("songs".equals(action)) {
                            out = qqClient.getArtistSongs(req.optString("artistId", ""), page, limit, order);
                        } else if ("albums".equals(action)) {
                            out = qqClient.getArtistAlbums(req.optString("artistId", ""), page, limit);
                        } else if ("albumSongs".equals(action)) {
                            out = qqClient.getAlbumSongs(req.optString("albumId", ""), page, limit);
                        } else {
                            throw new QqClient.QqException("不支持的歌手资料操作");
                        }
                    } else if ("netease".equals(platform)) {
                        if (neteaseClient == null) throw new NeteaseClient.NeteaseException("网易云客户端尚未就绪");
                        if ("search".equals(action)) {
                            JSONArray items = neteaseClient.searchArtists(req.optString("name", ""), limit <= 0 ? 5 : limit);
                            out.put("ok", true);
                            out.put("items", items);
                        } else if ("detail".equals(action)) {
                            out = neteaseClient.getArtistDetail(req.optString("artistId", ""));
                        } else if ("songs".equals(action)) {
                            out = neteaseClient.getArtistSongs(req.optString("artistId", ""), page, limit, order);
                        } else if ("albums".equals(action)) {
                            out = neteaseClient.getArtistAlbums(req.optString("artistId", ""), page, limit);
                        } else if ("albumSongs".equals(action)) {
                            out = neteaseClient.getAlbumSongs(req.optString("albumId", ""), page, limit);
                        } else {
                            throw new NeteaseClient.NeteaseException("不支持的歌手资料操作");
                        }
                    } else {
                        throw new Exception("未知的音乐平台");
                    }
                    if (out == null) out = new JSONObject();
                    out.put("requestId", requestId);
                    out.put("platform", platform);
                    out.put("sourcePlatform", platform);
                    if (!out.has("ok")) out.put("ok", true);
                } catch (Exception e) {
                    try {
                        out = new JSONObject();
                        out.put("requestId", requestId);
                        out.put("platform", platform);
                        out.put("sourcePlatform", platform);
                        out.put("ok", false);
                        out.put("message", e.getMessage() == null ? "加载歌手资料失败" : e.getMessage());
                    } catch (Exception ignored) {}
                }
                callJs("window.__onArtistData && window.__onArtistData(" + JSONObject.quote(out.toString()) + ")");
            }, "MusicSorter-artist-data").start();
        }

    }

    // ---------------- QQ 音乐手机 QQ 确认登录（免扫码，二维码兜底） ----------------
    private static Bitmap encodeQrBitmap(String content, int sizePx) {
        if (content == null || content.isEmpty() || sizePx <= 0) return null;
        try {
            Map<EncodeHintType, Object> hints = new EnumMap<>(EncodeHintType.class);
            hints.put(EncodeHintType.CHARACTER_SET, "UTF-8");
            hints.put(EncodeHintType.MARGIN, 1);
            BitMatrix matrix = new QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, sizePx, sizePx, hints);
            int w = matrix.getWidth();
            int h = matrix.getHeight();
            int[] pixels = new int[w * h];
            for (int y = 0; y < h; y++) {
                int offset = y * w;
                for (int x = 0; x < w; x++) {
                    pixels[offset + x] = matrix.get(x, y) ? 0xFF000000 : 0xFFFFFFFF;
                }
            }
            Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            bmp.setPixels(pixels, 0, w, 0, 0, w, h);
            return bmp;
        } catch (Exception e) {
            Log.w(TAG_QQ_CONFIRM, "encode QR failed: " + e.getMessage());
            return null;
        }
    }

    private static String buildQqConfirmUri(String qrContent) {
        return "wtloginmqq://ptlogin/qlogin?qrcode=" + Uri.encode(qrContent == null ? "" : qrContent)
                + "&schemacallback=" + Uri.encode("weixin://");
    }

    private boolean launchQqConfirm(String qrContent) {
        if (qrContent == null || qrContent.isEmpty()) return false;
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(buildQqConfirmUri(qrContent)));
            intent.setPackage(QQ_PACKAGE);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            qqOneTapContent = qrContent;
            qqOneTapWentToQq = true;
            startActivity(intent);
            Log.i(TAG_QQ_CONFIRM, "sent QR content to QQ, len=" + qrContent.length());
            setQqQrStatus("第 1 步：在 QQ 授权页点「同意」，等待倒计时结束后点「继续」");
            return true;
        } catch (ActivityNotFoundException e) {
            Log.w(TAG_QQ_CONFIRM, "QQ not installed: " + e.getMessage());
            setQqQrStatus("未检测到手机 QQ，请改用扫码登录");
        } catch (Exception e) {
            Log.w(TAG_QQ_CONFIRM, "launch QQ failed: " + e.getMessage());
            setQqQrStatus("无法打开手机 QQ，请点击「重新打开手机 QQ」重试，或改用扫码登录");
        }
        return false;
    }

    private void showQqConfirmLogin() {
        if (qqOneTapMode && qqLoginOverlay != null) return;
        if (qqLoginOverlay != null) closeQqLoginOverlay(false);
        qqLoginCancel = false;
        qqLoginFinished = false;
        qqOneTapMode = true;
        qqOneTapContent = "";
        qqOneTapWentToQq = false;
        final boolean night = darkMode;
        int bgColor = night ? 0xFF000000 : 0xFFFFFFFF;
        int textColor = night ? 0xFFF5F5F7 : 0xFF1D1D1F;
        int subColor = night ? 0xFFA1A1A6 : 0xFF6E6E73;
        int accent = night ? 0xFF409CFF : 0xFF0A84FF;
        int badgeColor = 0xFF0A84FF;

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setBackgroundColor(bgColor);
        wrap.setClickable(true);
        wrap.setFocusable(true);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(18), getStatusBarHeightPx() + dp(6), dp(10), dp(6));
        bar.setBackgroundColor(bgColor);
        TextView title = new TextView(this);
        title.setText("登录 QQ 音乐");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setTextColor(textColor);
        bar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView qrSwitch = new TextView(this);
        qrSwitch.setText("扫码登录");
        qrSwitch.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        qrSwitch.setPadding(dp(10), dp(9), dp(10), dp(9));
        qrSwitch.setTextColor(accent);
        qrSwitch.setOnClickListener(v -> {
            closeQqLoginOverlay(false);
            showQqLogin();
        });
        bar.addView(qrSwitch);
        TextView close = new TextView(this);
        close.setText("关闭");
        close.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        close.setPadding(dp(10), dp(9), dp(10), dp(9));
        close.setTextColor(accent);
        close.setOnClickListener(v -> closeQqLoginOverlay(true));
        bar.addView(close);
        wrap.addView(bar, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        LinearLayout center = new LinearLayout(this);
        center.setOrientation(LinearLayout.VERTICAL);
        center.setGravity(Gravity.CENTER_HORIZONTAL);
        center.setPadding(dp(28), dp(24), dp(28), dp(24));
        wrap.addView(center, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        TextView badge = new TextView(this);
        badge.setText("QQ");
        badge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 26);
        badge.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        badge.setTextColor(0xFFFFFFFF);
        badge.setGravity(Gravity.CENTER);
        GradientDrawable badgeBg = new GradientDrawable();
        badgeBg.setShape(GradientDrawable.OVAL);
        badgeBg.setColor(badgeColor);
        badge.setBackground(badgeBg);
        center.addView(badge, new LinearLayout.LayoutParams(dp(84), dp(84)));

        TextView headline = new TextView(this);
        headline.setText("已发送到手机 QQ");
        headline.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        headline.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        headline.setTextColor(textColor);
        headline.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams headlineLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        headlineLp.topMargin = dp(20);
        center.addView(headline, headlineLp);

        TextView status = new TextView(this);
        status.setText("正在生成登录请求…");
        status.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        status.setGravity(Gravity.CENTER);
        status.setTextColor(textColor);
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        stLp.topMargin = dp(14);
        center.addView(status, stLp);
        qqQrStatus = status;

        TextView tip = new TextView(this);
        tip.setText("第 1 步：在 QQ 授权页点「同意」\n第 2 步：等风控倒计时结束，点「继续」（约 10 秒，不要提前返回）\n第 3 步：回到 MusicSorter 自动登录；未弹出时点下方按钮重发");
        tip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tip.setGravity(Gravity.CENTER);
        tip.setLineSpacing(dp(4), 1f);
        tip.setTextColor(subColor);
        LinearLayout.LayoutParams tipLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tipLp.topMargin = dp(12);
        center.addView(tip, tipLp);

        TextView reopen = new TextView(this);
        reopen.setText("重新打开手机 QQ");
        reopen.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        reopen.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        reopen.setTextColor(0xFFFFFFFF);
        reopen.setGravity(Gravity.CENTER);
        reopen.setPadding(dp(22), dp(13), dp(22), dp(13));
        GradientDrawable reopenBg = new GradientDrawable();
        reopenBg.setColor(accent);
        reopenBg.setCornerRadius(dp(12));
        reopen.setBackground(reopenBg);
        reopen.setOnClickListener(v -> {
            if (qqLoginFinished) return;
            if (qqOneTapContent.isEmpty()) {
                setQqQrStatus("正在生成登录请求，请稍候…");
                return;
            }
            launchQqConfirm(qqOneTapContent);
        });
        LinearLayout.LayoutParams reopenLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        reopenLp.topMargin = dp(26);
        center.addView(reopen, reopenLp);

        TextView fallback = new TextView(this);
        fallback.setText("改用扫码登录");
        fallback.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        fallback.setTextColor(accent);
        fallback.setPadding(dp(12), dp(12), dp(12), dp(12));
        fallback.setOnClickListener(v -> {
            closeQqLoginOverlay(false);
            showQqLogin();
        });
        LinearLayout.LayoutParams fbLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        fbLp.topMargin = dp(8);
        center.addView(fallback, fbLp);

        qqLoginOverlay = wrap;
        rootView.addView(wrap, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        qqLoginThread = new Thread(() -> {
            QqClient.QrSession session = null;
            boolean launchedOnce = false;
            try {
                while (!qqLoginCancel) {
                    if (session == null) {
                        setQqQrStatus("正在生成登录请求…");
                        session = qqClient.createQr();
                        if (qqLoginCancel) return;
                        String content = session.content == null ? "" : session.content.trim();
                        if (content.isEmpty()) {
                            finishQqLoginError("无法生成手机 QQ 登录请求，请改用扫码登录", false);
                            return;
                        }
                        qqOneTapContent = content;
                        if (!launchedOnce) {
                            launchedOnce = true;
                            if (!launchQqConfirm(content)) return;
                        } else {
                            setQqQrStatus("登录请求已过期并已刷新，请点击「重新打开手机 QQ」");
                        }
                    }
                    QqClient.QrPoll poll = qqClient.pollQr(session.qrsig);
                    if (qqLoginCancel) return;
                    String state = poll.status;
                    if ("done".equals(state)) {
                        finishQqLoginSuccess(poll.account);
                        return;
                    } else if ("expired".equals(state)) {
                        setQqQrStatus("登录请求已过期，正在刷新…");
                        session = null;
                        Thread.sleep(700L);
                        continue;
                    } else if ("refused".equals(state)) {
                        finishQqLoginError(poll.message == null || poll.message.isEmpty() ? "已在手机 QQ 取消登录" : poll.message, false);
                        return;
                    } else if ("scanned".equals(state)) {
                        setQqQrStatus("等待手机 QQ 确认：请完成「同意 → 继续」");
                    }
                    long waitMs = "scanned".equals(state) ? 1300L : 1900L;
                    long end = System.currentTimeMillis() + waitMs;
                    while (System.currentTimeMillis() < end && !qqLoginCancel) {
                        Thread.sleep(Math.min(150L, Math.max(1L, end - System.currentTimeMillis())));
                    }
                }
            } catch (Exception e) {
                if (!qqLoginCancel) {
                    finishQqLoginError(e.getMessage() == null ? "QQ 音乐登录失败" : e.getMessage(), false);
                }
            }
        }, "MusicSorter-qq-confirm");
        qqLoginThread.start();
    }

    // ---------------- QQ 音乐扫码登录与原生任务 ----------------
    private void setQqQrStatus(final String text) {
        mainHandler.post(() -> {
            if (qqQrStatus != null && qqLoginOverlay != null) qqQrStatus.setText(text == null ? "" : text);
        });
    }

    private void cleanupQqLoginOverlay() {
        View overlay = qqLoginOverlay;
        qqLoginOverlay = null;
        qqQrImage = null;
        qqQrStatus = null;
        qqOneTapMode = false;
        qqOneTapContent = "";
        qqOneTapWentToQq = false;
        qqOneTapWaitSeq++;
        if (overlay != null && overlay.getParent() != null) {
            try { rootView.removeView(overlay); } catch (Exception ignored) {}
        }
    }

    private void closeQqLoginOverlay(boolean notifyCancel) {
        boolean shouldNotify = notifyCancel && !qqLoginFinished && qqLoginOverlay != null;
        qqLoginCancel = true;
        qqLoginFinished = true;
        cleanupQqLoginOverlay();
        if (shouldNotify) {
            callJs("window.__onQqLogin && window.__onQqLogin({ok:false,cancelled:true})");
        }
    }

    private void finishQqLoginSuccess(final JSONObject account) {
        mainHandler.post(() -> {
            if (qqLoginFinished) return;
            qqLoginFinished = true;
            qqLoginCancel = true;
            cleanupQqLoginOverlay();
            JSONObject res = new JSONObject();
            try {
                res.put("ok", true);
                res.put("nickname", account == null ? "QQ 音乐账号" : account.optString("nickname", "QQ 音乐账号"));
                res.put("userId", account == null ? "" : account.optString("userId", ""));
                res.put("vip", account != null && account.optBoolean("vip", false));
            } catch (Exception ignored) {}
            callJs("window.__onQqLogin && window.__onQqLogin(" + res.toString() + ")");
        });
        new Thread(() -> {
            if (qqClient == null) return;
            Boolean v = qqClient.refreshVip();
            if (v == null) return;
            try {
                JSONObject status = new JSONObject();
                status.put("qq", v.booleanValue());
                mainHandler.post(() -> callJs("window.__onVipStatus && window.__onVipStatus(" + status.toString() + ")"));
            } catch (Exception ignored) {}
        }, "MusicSorter-qq-vip").start();
    }

    private void finishQqLoginError(final String message, final boolean cancelled) {
        mainHandler.post(() -> {
            if (qqLoginFinished) return;
            qqLoginFinished = true;
            qqLoginCancel = true;
            cleanupQqLoginOverlay();
            JSONObject res = new JSONObject();
            try {
                res.put("ok", false);
                res.put("cancelled", cancelled);
                if (!cancelled) res.put("error", message == null ? "QQ 音乐登录失败" : message);
            } catch (Exception ignored) {}
            callJs("window.__onQqLogin && window.__onQqLogin(" + res.toString() + ")");
        });
    }

    private void showQqLogin() {
        if (qqLoginOverlay != null) return;
        qqLoginCancel = false;
        qqLoginFinished = false;
        qqOneTapMode = false;
        qqOneTapContent = "";
        qqOneTapWentToQq = false;
        final boolean night = darkMode;
        int bgColor = night ? 0xFF000000 : 0xFFFFFFFF;
        int textColor = night ? 0xFFF5F5F7 : 0xFF1D1D1F;
        int subColor = night ? 0xFFA1A1A6 : 0xFF6E6E73;
        int accent = night ? 0xFF409CFF : 0xFF0A84FF;
        int cardColor = night ? 0xFF1C1C1E : 0xFFF4F5F9;

        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setBackgroundColor(bgColor);
        wrap.setClickable(true);
        wrap.setFocusable(true);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(18), getStatusBarHeightPx() + dp(6), dp(10), dp(6));
        bar.setBackgroundColor(bgColor);
        TextView title = new TextView(this);
        title.setText("登录 QQ 音乐");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setTextColor(textColor);
        bar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        TextView oneTap = new TextView(this);
        oneTap.setText("手机QQ确认");
        oneTap.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        oneTap.setPadding(dp(10), dp(9), dp(10), dp(9));
        oneTap.setTextColor(accent);
        oneTap.setOnClickListener(v -> {
            closeQqLoginOverlay(false);
            showQqConfirmLogin();
        });
        bar.addView(oneTap);
        TextView close = new TextView(this);
        close.setText("关闭");
        close.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        close.setPadding(dp(10), dp(9), dp(10), dp(9));
        close.setTextColor(accent);
        close.setOnClickListener(v -> closeQqLoginOverlay(true));
        bar.addView(close);
        wrap.addView(bar, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        TextView hint = new TextView(this);
        hint.setText("使用手机 QQ 或 QQ 音乐扫描二维码，并在手机上确认登录；也可以点右上角「手机QQ确认」免扫码登录");
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        hint.setTextColor(subColor);
        hint.setPadding(dp(18), dp(2), dp(18), dp(4));
        wrap.addView(hint, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        LinearLayout center = new LinearLayout(this);
        center.setOrientation(LinearLayout.VERTICAL);
        center.setGravity(Gravity.CENTER_HORIZONTAL);
        center.setPadding(dp(24), dp(24), dp(24), dp(24));
        LinearLayout.LayoutParams centerLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f);
        wrap.addView(center, centerLp);

        FrameLayout qrBox = new FrameLayout(this);
        GradientDrawable qrBg = new GradientDrawable();
        qrBg.setColor(0xFFFFFFFF);
        qrBg.setCornerRadius(dp(18));
        qrBg.setStroke(dp(1), night ? 0xFF3A3A3C : 0xFFE2E5EC);
        qrBox.setBackground(qrBg);
        int qrSize = Math.min(dp(264), Math.max(dp(190), getResources().getDisplayMetrics().widthPixels - dp(120)));
        LinearLayout.LayoutParams qrBoxLp = new LinearLayout.LayoutParams(qrSize, qrSize);
        qrBoxLp.topMargin = dp(10);
        center.addView(qrBox, qrBoxLp);
        ImageView qr = new ImageView(this);
        qr.setScaleType(ImageView.ScaleType.FIT_CENTER);
        int qrPad = dp(12);
        FrameLayout.LayoutParams qrLp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT);
        qrLp.setMargins(qrPad, qrPad, qrPad, qrPad);
        qrBox.addView(qr, qrLp);
        qqQrImage = qr;

        TextView status = new TextView(this);
        status.setText("正在获取二维码…");
        status.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        status.setGravity(Gravity.CENTER);
        status.setTextColor(textColor);
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        stLp.topMargin = dp(18);
        center.addView(status, stLp);
        qqQrStatus = status;

        TextView tip = new TextView(this);
        tip.setText("二维码约 2 分钟有效，过期会自动刷新\n登录后可同步「我喜欢的音乐」和自建歌单");
        tip.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tip.setGravity(Gravity.CENTER);
        tip.setLineSpacing(dp(3), 1f);
        tip.setTextColor(subColor);
        LinearLayout.LayoutParams tipLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tipLp.topMargin = dp(8);
        center.addView(tip, tipLp);

        qqLoginOverlay = wrap;
        rootView.addView(wrap, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        qqLoginThread = new Thread(() -> {
            QqClient.QrSession session = null;
            try {
                while (!qqLoginCancel) {
                    if (session == null) {
                        setQqQrStatus("正在获取二维码…");
                        session = qqClient.createQr();
                        if (qqLoginCancel) return;
                        final String content = session.content == null ? "" : session.content.trim();
                        mainHandler.post(() -> {
                            if (qqQrImage != null && qqLoginOverlay != null && !content.isEmpty()) {
                                try {
                                    Bitmap bmp = encodeQrBitmap(content, dp(236));
                                    if (bmp != null) qqQrImage.setImageBitmap(bmp);
                                } catch (Exception ignored) {}
                            }
                        });
                        setQqQrStatus("请用手机 QQ 或 QQ 音乐扫码");
                    }
                    QqClient.QrPoll poll = qqClient.pollQr(session.qrsig);
                    if (qqLoginCancel) return;
                    String loginState = poll.status;
                    if ("done".equals(loginState)) {
                        finishQqLoginSuccess(poll.account);
                        return;
                    } else if ("expired".equals(loginState)) {
                        setQqQrStatus(poll.message == null || poll.message.isEmpty() ? "二维码已过期，正在刷新…" : poll.message);
                        session = null;
                        Thread.sleep(700L);
                        continue;
                    } else if ("refused".equals(loginState)) {
                        finishQqLoginError(poll.message == null || poll.message.isEmpty() ? "已取消 QQ 登录" : poll.message, false);
                        return;
                    } else {
                        setQqQrStatus(poll.message);
                    }
                    long waitMs = "scanned".equals(loginState) ? 1300L : 1900L;
                    long end = System.currentTimeMillis() + waitMs;
                    while (System.currentTimeMillis() < end && !qqLoginCancel) {
                        Thread.sleep(Math.min(150L, Math.max(1L, end - System.currentTimeMillis())));
                    }
                }
            } catch (Exception e) {
                if (!qqLoginCancel) {
                    finishQqLoginError(e.getMessage() == null ? "QQ 音乐登录失败" : e.getMessage(), false);
                }
            }
        }, "MusicSorter-qq-qr-login");
        qqLoginThread.start();
    }

    private void runQqSync() {
        JSONObject result = new JSONObject();
        try {
            JSONObject data = qqClient.fetchLibrary(
                    msg -> {
                        if (!qqCancelled && qqTaskRunning) {
                            callJs("window.__onNeteaseProgress && window.__onNeteaseProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> qqCancelled);
            if (qqCancelled) {
                result.put("ok", false);
                result.put("cancelled", true);
            } else {
                result = data;
            }
        } catch (QqClient.QqException e) {
            try {
                result.put("ok", false);
                result.put("cancelled", e.cancelled);
                result.put("expired", e.expired);
                result.put("message", e.getMessage());
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "同步失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            qqTaskRunning = false;
        }
        callJs("window.__onNeteaseLibrary && window.__onNeteaseLibrary(" + JSONObject.quote(result.toString()) + ")");
    }

    private void runQqWrite(final String planJson) {
        JSONObject result = new JSONObject();
        try {
            JSONObject plan = new JSONObject(planJson == null ? "{}" : planJson);
            JSONObject data = qqClient.writePlan(
                    plan,
                    msg -> {
                        if (!qqWriteCancelled && qqWriteRunning) {
                            callJs("window.__onNeteaseWriteProgress && window.__onNeteaseWriteProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> qqWriteCancelled);
            result = data;
        } catch (QqClient.QqException e) {
            try {
                result.put("ok", false);
                result.put("cancelled", e.cancelled);
                result.put("expired", e.expired);
                result.put("message", e.getMessage());
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "写入歌单失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            qqWriteRunning = false;
        }
        callJs("window.__onNeteaseWriteResult && window.__onNeteaseWriteResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private void runQqAction(final String payloadJson) {
        JSONObject result = new JSONObject();
        try {
            JSONObject req = new JSONObject(payloadJson == null ? "{}" : payloadJson);
            JSONObject data = qqClient.executeAction(
                    req,
                    msg -> {
                        if (!qqActionCancelled && qqActionRunning) {
                            callJs("window.__onNeteaseActionProgress && window.__onNeteaseActionProgress(" + JSONObject.quote(msg) + ")");
                        }
                    },
                    () -> qqActionCancelled);
            if (qqActionCancelled && data != null && data.optBoolean("ok", false)) data.put("cancelled", true);
            result = data == null ? new JSONObject() : data;
        } catch (QqClient.QqException e) {
            try {
                result.put("ok", false);
                result.put("cancelled", e.cancelled);
                result.put("expired", e.expired);
                result.put("message", e.getMessage());
            } catch (Exception ignored) {}
        } catch (Exception e) {
            try {
                result.put("ok", false);
                result.put("message", e.getMessage() == null ? "操作失败" : e.getMessage());
            } catch (Exception ignored) {}
        } finally {
            qqActionRunning = false;
        }
        callJs("window.__onNeteaseActionResult && window.__onNeteaseActionResult(" + JSONObject.quote(result.toString()) + ")");
    }

    private static class ProgressGlowView extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint pillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private ValueAnimator animator;
        private float phase = 0f;

        ProgressGlowView(Context context, int trackColor, int pillColor) {
            super(context);
            trackPaint.setColor(trackColor);
            trackPaint.setStyle(Paint.Style.STROKE);
            trackPaint.setStrokeCap(Paint.Cap.ROUND);
            pillPaint.setColor(pillColor);
            pillPaint.setStyle(Paint.Style.STROKE);
            pillPaint.setStrokeCap(Paint.Cap.ROUND);
        }

        void start() {
            if (animator != null) return;
            setLayerType(LAYER_TYPE_SOFTWARE, null);
            animator = ValueAnimator.ofFloat(0f, 1f);
            animator.setDuration(950L);
            animator.setRepeatMode(ValueAnimator.REVERSE);
            animator.setRepeatCount(ValueAnimator.INFINITE);
            animator.setInterpolator(new DecelerateInterpolator());
            animator.addUpdateListener(a -> {
                phase = (float) a.getAnimatedValue();
                invalidate();
            });
            animator.start();
        }

        void stop() {
            if (animator != null) {
                animator.cancel();
                animator = null;
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            stop();
            super.onDetachedFromWindow();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            float w = getWidth();
            float h = getHeight();
            float cy = h / 2f;
            float stroke = h * 0.86f;
            trackPaint.setStrokeWidth(stroke);
            pillPaint.setStrokeWidth(stroke);
            float pad = stroke / 2f;
            canvas.drawLine(pad, cy, w - pad, cy, trackPaint);
            float pillLen = Math.max(stroke * 8f, w * 0.32f);
            float span = Math.max(1f, w - pad * 2f - pillLen);
            float x0 = pad + span * phase;
            canvas.drawLine(x0, cy, x0 + pillLen, cy, pillPaint);
        }
    }
}