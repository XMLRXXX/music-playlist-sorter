from __future__ import annotations

import math
import re
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QGuiApplication, QIcon, QIconEngine, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)

# v2.5 Liquid Glass 视觉系统：与 Android 端同一套蓝紫青柔光 + 半透明玻璃 token
# 深色/浅色两套调色板在运行时可切换，旧常量名保持不变以兼容已有页面。
_LIGHT = {
    "BG": "#EBF1FB",
    "BG_TOP": "#EEF3FC",
    "BG_MID": "#EAF1FB",
    "BG_BOTTOM": "#EDF2FB",
    "SIDEBAR_BG": "rgba(255,255,255,188)",
    "SURFACE": "rgba(255,255,255,198)",
    "CARD": "rgba(255,255,255,186)",
    "SURFACE_ALT": "rgba(255,255,255,138)",
    "SURFACE_SOLID": "#F8FBFF",
    "BORDER": "rgba(255,255,255,190)",
    "SEPARATOR": "rgba(106,126,166,34)",
    "BORDER_STRONG": "rgba(106,126,166,70)",
    "HOVER_BG": "rgba(255,255,255,160)",
    "TEXT": "#0F1A2E",
    "TEXT_PRIMARY": "#0F1A2E",
    "TEXT_SECONDARY": "#485570",
    "TEXT_TERTIARY": "#5E6A83",
    "ACCENT": "#0A84FF",
    "ON_ACCENT": "#FFFFFF",
    "ACCENT_HOVER": "#2A96FF",
    "ACCENT_PRESSED": "#0071E3",
    "ACCENT_SOFT": "rgba(10,132,255,34)",
    "SUCCESS": "#248A3D",
    "SUCCESS_BRIGHT": "#30D158",
    "SUCCESS_SOFT": "rgba(48,209,88,34)",
    "WARNING": "#B25000",
    "WARNING_BRIGHT": "#FF9F0A",
    "WARNING_SOFT": "rgba(255,159,10,34)",
    "DANGER": "#D70015",
    "DANGER_BRIGHT": "#FF453A",
    "DANGER_SOFT": "rgba(255,69,58,34)",
    "GLASS_BG": "rgba(255,255,255,168)",
    "GLASS_BG_STRONG": "rgba(255,255,255,204)",
    "GLASS_EDGE": "rgba(255,255,255,238)",
    "GLASS_LINE": "rgba(255,255,255,180)",
    "NAV_BG": "rgba(255,255,255,186)",
    "TOPBAR_BTN_BG": "rgba(255,255,255,164)",
    "SEG_TRACK": "rgba(118,138,178,38)",
    "SEG_PILL": "rgba(255,255,255,238)",
    "SEG_BORDER": "rgba(255,255,255,222)",
    "TRACK_BG": "#DCE4F0",
    "TRACK_OFF": "#ececf0",
    "KNOB_BG": "#FFFFFF",
    "KNOB_BORDER": "#D2D2D7",
    "SCROLL_HANDLE": "rgba(78,98,138,90)",
    "SCROLL_HANDLE_HOVER": "rgba(78,98,138,140)",
    "GLOW_BLUE": "#4698FF",
    "GLOW_VIOLET": "#8C6EFF",
    "GLOW_TEAL": "#38CEBE",
    "GLOW_ORANGE": "#FFAA60",
}

_DARK = {
    "BG": "#05070F",
    "BG_TOP": "#05070F",
    "BG_MID": "#070C1A",
    "BG_BOTTOM": "#04060D",
    "SIDEBAR_BG": "rgba(20,27,48,194)",
    "SURFACE": "rgba(20,27,48,205)",
    "CARD": "rgba(20,27,48,196)",
    "SURFACE_ALT": "rgba(255,255,255,18)",
    "SURFACE_SOLID": "#11172A",
    "BORDER": "rgba(255,255,255,30)",
    "SEPARATOR": "rgba(255,255,255,20)",
    "BORDER_STRONG": "rgba(255,255,255,56)",
    "HOVER_BG": "rgba(255,255,255,18)",
    "TEXT": "#F3F6FF",
    "TEXT_PRIMARY": "#F3F6FF",
    "TEXT_SECONDARY": "#B1BCD4",
    "TEXT_TERTIARY": "#8794AE",
    "ACCENT": "#409CFF",
    "ON_ACCENT": "#06121F",
    "ACCENT_HOVER": "#5AAEFF",
    "ACCENT_PRESSED": "#2D8BF0",
    "ACCENT_SOFT": "rgba(64,156,255,48)",
    "SUCCESS": "#66D8A4",
    "SUCCESS_BRIGHT": "#66D8A4",
    "SUCCESS_SOFT": "rgba(66,200,140,40)",
    "WARNING": "#FFC069",
    "WARNING_BRIGHT": "#FFC069",
    "WARNING_SOFT": "rgba(255,159,10,40)",
    "DANGER": "#FF8A84",
    "DANGER_BRIGHT": "#FF8A84",
    "DANGER_SOFT": "rgba(255,105,97,40)",
    "GLASS_BG": "rgba(20,27,48,168)",
    "GLASS_BG_STRONG": "rgba(27,36,64,205)",
    "GLASS_EDGE": "rgba(255,255,255,36)",
    "GLASS_LINE": "rgba(255,255,255,26)",
    "NAV_BG": "rgba(15,22,42,186)",
    "TOPBAR_BTN_BG": "rgba(255,255,255,18)",
    "SEG_TRACK": "rgba(255,255,255,20)",
    "SEG_PILL": "#48484A",
    "SEG_BORDER": "rgba(255,255,255,26)",
    "TRACK_BG": "#2A3348",
    "TRACK_OFF": "#1B2233",
    "KNOB_BG": "#F3F6FF",
    "KNOB_BORDER": "#8794AE",
    "SCROLL_HANDLE": "rgba(235,240,255,80)",
    "SCROLL_HANDLE_HOVER": "rgba(235,240,255,130)",
    "GLOW_BLUE": "#347FFF",
    "GLOW_VIOLET": "#8A58FF",
    "GLOW_TEAL": "#22B0AA",
    "GLOW_ORANGE": "#FF964A",
}

_ACTIVE_MODE = "light"
_THEME_PREF = "system"
globals().update(_LIGHT)
_CHEVRON_DOWN = ""

# 8pt 栅格 / 字号 / 圆角 / 尺寸
GRID = 8
PAGE_MARGIN = 24
CARD_PADDING = 16
RADIUS_CARD = 20
RADIUS_CONTROL = 12
RADIUS_PILL = 999
CONTROL_HEIGHT = 38
BUTTON_HEIGHT = 38
TABLE_ROW_HEIGHT = 44
PLAYER_HEIGHT = 84
SHADOW_CARD = "0 2px 6px rgba(24,44,88,.06), 0 14px 34px rgba(48,78,138,.10)"
SHADOW_POPUP = "0 12px 34px rgba(24,44,88,.16)"

# 动效 token（秒转毫秒；可在设置页关闭）
REDUCE_MOTION = False
ANIM_RIPPLE_MS = 600
ANIM_PILL_MS = 180
ANIM_STEP_MS = 160


def preferred_mode() -> str:
    """用户偏好的主题模式：system / light / dark。"""
    return _THEME_PREF


def current_mode() -> str:
    """当前实际生效模式：light / dark。"""
    return _ACTIVE_MODE


def _system_is_dark() -> bool:
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is None:
            return False
        hints = app.styleHints()
        scheme = hints.colorScheme()
        try:
            return scheme == Qt.ColorScheme.Dark
        except Exception:
            return str(scheme).lower().endswith("dark")
    except Exception:
        return False


def resolve_mode(pref: str) -> str:
    pref = str(pref or "system").strip().lower()
    if pref == "dark":
        return "dark"
    if pref == "light":
        return "light"
    return "dark" if _system_is_dark() else "light"


def set_mode(mode: str) -> str:
    """切换当前生效的浅色/深色 token（不负责重绘，apply_theme 会处理 QSS 与调色板）。"""
    global _ACTIVE_MODE, _CHEVRON_DOWN
    actual = "dark" if str(mode).lower() == "dark" else "light"
    _ACTIVE_MODE = actual
    globals().update(_DARK if actual == "dark" else _LIGHT)
    _CHEVRON_DOWN = (_UI_ASSETS / ("chevron_down_dark.png" if actual == "dark" else "chevron_down_light.png")).as_posix()
    return actual


def apply_theme(app=None, pref: str | None = None) -> str:
    """应用主题偏好并刷新全局 QSS / 调色板，返回实际生效的 light / dark。"""
    global _THEME_PREF
    if pref is not None:
        _THEME_PREF = str(pref or "system").strip().lower()
        if _THEME_PREF not in ("system", "light", "dark"):
            _THEME_PREF = "system"
    actual = set_mode(resolve_mode(_THEME_PREF))
    if app is not None:
        try:
            from PySide6.QtGui import QPalette
            pal = app.palette()
            qbg = QColor(BG_MID)
            qtext = QColor(TEXT)
            qsecondary = QColor(TEXT_SECONDARY)
            for role, color in (
                (QPalette.ColorRole.Window, qbg),
                (QPalette.ColorRole.WindowText, qtext),
                (QPalette.ColorRole.Base, QColor(SURFACE_SOLID)),
                (QPalette.ColorRole.AlternateBase, QColor(BG_TOP)),
                (QPalette.ColorRole.Text, qtext),
                (QPalette.ColorRole.Button, QColor(SURFACE_SOLID)),
                (QPalette.ColorRole.ButtonText, qtext),
                (QPalette.ColorRole.ToolTipBase, QColor(SURFACE_SOLID)),
                (QPalette.ColorRole.ToolTipText, qtext),
                (QPalette.ColorRole.Highlight, QColor(ACCENT)),
                (QPalette.ColorRole.HighlightedText, QColor("#FFFFFF" if actual == "light" else "#06121F")),
                (QPalette.ColorRole.PlaceholderText, qsecondary),
            ):
                pal.setColor(role, color)
            app.setPalette(pal)
        except Exception:
            pass
        try:
            app.setStyleSheet(build_stylesheet())
        except Exception:
            pass
    return actual


def apply_windows_popup_chrome(widget) -> None:
    """Windows 11：去掉 DWM 给顶层弹层加的系统方形描边与外层圆角，只保留自绘卡片。"""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        if not hwnd:
            return
        dwm = ctypes.windll.dwmapi
        border = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(34),
                                  ctypes.byref(border), ctypes.c_uint(4))
        corner = ctypes.c_int(1)  # DWMWCP_DONOTROUND
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), ctypes.c_uint(33),
                                  ctypes.byref(corner), ctypes.c_uint(4))
    except Exception:
        pass


def color_token(token: str, alpha: int | None = None) -> QColor:
    """把主题 token 名或 CSS 颜色字符串解析成 QColor；支持 rgba(r,g,b,a)（a 为 0~255）。"""
    raw = globals().get(str(token), token)
    s = str(raw or "").strip()
    m = re.match(r"rgba?\(([^)]+)\)", s)
    if m:
        parts = [x.strip() for x in m.group(1).split(",")]
        try:
            r, g, b = (int(float(x)) for x in parts[:3])
            a = int(float(parts[3])) if len(parts) > 3 else 255
            if len(parts) > 3 and float(parts[3]) <= 1.0 and "." in parts[3]:
                a = int(round(float(parts[3]) * 255))
            c = QColor(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), max(0, min(255, a)))
        except Exception:
            c = QColor(s)
    else:
        c = QColor(s)
    if alpha is not None:
        c.setAlpha(max(0, min(255, int(alpha))))
    return c


def paint_ambient_background(widget, painter: QPainter) -> None:
    """静态柔光背景：线性蓝白渐变 + 蓝/紫/青/橙径向光晕，不做常驻动画与实时模糊。"""
    rect = QRectF(widget.rect())
    w, h = max(1.0, rect.width()), max(1.0, rect.height())
    base = QLinearGradient(0.0, 0.0, 0.0, h)
    base.setColorAt(0.0, QColor(BG_TOP))
    base.setColorAt(0.55, QColor(BG_MID))
    base.setColorAt(1.0, QColor(BG_BOTTOM))
    painter.fillRect(rect, base)
    dark = _ACTIVE_MODE == "dark"
    max_dim = max(w, h)
    glows = [
        (0.88 * w, -0.06 * h, 0.62 * max_dim, GLOW_BLUE, 82 if dark else 72),
        (0.00 * w, 0.04 * h, 0.54 * max_dim, GLOW_VIOLET, 62 if dark else 50),
        (0.52 * w, 0.40 * h, 0.44 * max_dim, GLOW_TEAL, 34 if dark else 25),
        (0.92 * w, 0.88 * h, 0.38 * max_dim, GLOW_ORANGE, 32 if dark else 22),
    ]
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for cx, cy, radius, color_hex, alpha in glows:
        g = QRadialGradient(QPointF(cx, cy), max(1.0, radius))
        c0 = QColor(color_hex)
        c0.setAlpha(alpha)
        c1 = QColor(color_hex)
        c1.setAlpha(0)
        g.setColorAt(0.0, c0)
        g.setColorAt(0.52, c0 if alpha < 40 else QColor(color_hex))
        if alpha >= 40:
            mid = QColor(color_hex)
            mid.setAlpha(int(alpha * 0.28))
            g.setColorAt(0.52, mid)
        g.setColorAt(1.0, c1)
        painter.setBrush(g)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
    painter.restore()


def set_reduce_motion(enabled: bool) -> None:
    global REDUCE_MOTION
    REDUCE_MOTION = bool(enabled)

if sys.platform.startswith("win"):
    # 微软雅黑 UI 优先，避免 Segoe UI Variable 把中文交给未知回退字体造成发虚/粗细不一。
    FONT_STACK = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Noto Sans CJK SC", "Noto Sans"]
elif sys.platform == "darwin":
    FONT_STACK = ["PingFang SC", "SF Pro Text", "SF Pro Display", "Hiragino Sans GB"]
else:
    FONT_STACK = ["Noto Sans CJK SC", "Noto Sans", "DejaVu Sans"]

FONT_FAMILY = ", ".join(f'"{x}"' for x in FONT_STACK) + ", sans-serif"


# 设备像素对齐的字体排版参数（configure_typography 在 QApplication 创建后调用）
_FONT_DPR = 1.0


def configure_typography(dpr: float | None = None) -> float:
    """记录当前主屏 DPR，让字号按整数设备像素取整。

    Qt Widgets 的 pt 字号先在 96 DPI 下取整成逻辑像素，再乘以 DPR 绘制；在
    125%/150% 缩放下 10pt 会变成 13×1.5=19.5 设备像素，DirectWrite 只能按小数
    像素栅格化，文字边缘就会发虚。这里取最接近原字号、且乘以 DPR 后为整数的
    逻辑像素值，保证 Windows 上字形以整数设备像素光栅化。
    """
    global _FONT_DPR
    if dpr is None:
        app = QGuiApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        try:
            dpr = screen.devicePixelRatio() if screen is not None else 1.0
        except Exception:
            dpr = 1.0
    try:
        _FONT_DPR = max(0.5, min(4.0, float(dpr)))
    except (TypeError, ValueError):
        _FONT_DPR = 1.0
    return _FONT_DPR


def aligned_font_px(pt: float) -> int:
    """把 pt 字号映射为与当前 DPR 对齐的整数逻辑像素字号。

    优先在字号原值 ±10% 内找“设备像素为整数”的逻辑像素；遇到 1.875 这类
    无法在不明显改变字号的前提下对齐的缩放时，退回普通四舍五入，保持版面比例。
    """
    ideal = float(pt) * 96.0 / 72.0
    lo = max(1, int(math.floor(ideal)) - 2)
    hi = max(lo + 1, int(math.ceil(ideal)) + 2)
    max_delta = max(1.0, ideal * 0.10)
    candidates = []
    for px in range(lo, hi + 1):
        device = px * _FONT_DPR
        frac_err = abs(device - round(device))
        delta = abs(px - ideal)
        if delta <= max_delta + 1e-6 and frac_err <= 0.12:
            candidates.append((round(frac_err, 3), delta, px))
    if candidates:
        return min(candidates)[2]
    return max(1, int(round(ideal)))


def fs(pt: float) -> str:
    """样式表内联字号：返回已按设备像素对齐的 CSS px 值。"""
    return f"{aligned_font_px(pt)}px"


def font(size: float = 10, weight: int = 400, family: str | None = None) -> QFont:
    """按设备像素对齐的 px 字号；字重只保留 400 / 700，避免合成粗体与可变字体。"""
    f = QFont()
    f.setFamilies([family] if family else FONT_STACK)
    f.setPixelSize(aligned_font_px(size))
    if isinstance(weight, QFont.Weight):
        w = weight.value
    else:
        w = int(weight or 400)
    f.setWeight(QFont.Weight.Bold if w >= 600 else QFont.Weight.Normal)
    strategy = QFont.StyleStrategy.PreferAntialias
    if not sys.platform.startswith("win"):
        strategy |= QFont.StyleStrategy.NoSubpixelAntialias
    f.setStyleStrategy(strategy)
    f.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    return f


def paint_glyph(painter: QPainter, kind: str, rect: QRectF, color: QColor) -> None:
    """在 rect 内绘制简洁的线性图标（20x20 逻辑坐标）。"""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    sx = rect.width() / 20.0
    sy = rect.height() / 20.0
    painter.translate(rect.x(), rect.y())
    painter.scale(sx, sy)
    pen = QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "wizard":
        painter.drawEllipse(QPointF(6.0, 14.6), 2.7, 2.2)
        painter.drawEllipse(QPointF(14.0, 12.9), 2.7, 2.2)
        path = QPainterPath()
        path.moveTo(8.7, 14.6)
        path.lineTo(8.7, 5.2)
        path.lineTo(16.7, 3.2)
        path.lineTo(16.7, 12.9)
        painter.drawPath(path)
        p2 = QPainterPath()
        p2.moveTo(8.7, 8.3)
        p2.lineTo(16.7, 6.3)
        painter.setPen(QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(p2)
    elif kind == "playlist":
        for y, dot_x in ((5.5, 3.0), (10.0, 3.0), (14.5, 3.0)):
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(dot_x, y), 1.15, 1.15)
            painter.setPen(pen)
            painter.drawLine(QPointF(7.0, y), QPointF(17.0, y))
    elif kind == "like":
        path = QPainterPath()
        path.moveTo(10, 16.2)
        path.cubicTo(4.0, 12.2, 2.5, 9.3, 2.5, 7.0)
        path.cubicTo(2.5, 4.6, 4.3, 3.2, 6.4, 3.2)
        path.cubicTo(8.0, 3.2, 9.3, 4.1, 10, 5.4)
        path.cubicTo(10.7, 4.1, 12.0, 3.2, 13.6, 3.2)
        path.cubicTo(15.7, 3.2, 17.5, 4.6, 17.5, 7.0)
        path.cubicTo(17.5, 9.3, 16.0, 12.2, 10, 16.2)
        painter.setBrush(color if color.lightness() < 180 else Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    elif kind == "taxonomy":
        path = QPainterPath()
        path.moveTo(3.0, 3.5)
        path.lineTo(11.0, 3.5)
        path.lineTo(17.0, 9.8)
        path.lineTo(10.0, 16.5)
        path.lineTo(3.0, 9.8)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawEllipse(QPointF(6.8, 7.0), 1.15, 1.15)
    elif kind == "settings":
        painter.drawEllipse(QPointF(10, 10), 2.7, 2.7)
        import math
        for i in range(8):
            ang = i * math.pi / 4
            x1, y1 = 10 + 4.6 * math.cos(ang), 10 + 4.6 * math.sin(ang)
            x2, y2 = 10 + 7.0 * math.cos(ang), 10 + 7.0 * math.sin(ang)
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif kind == "search":
        painter.drawEllipse(QPointF(8.5, 8.5), 5.0, 5.0)
        painter.drawLine(QPointF(12.3, 12.3), QPointF(17.0, 17.0))
    elif kind == "check":
        path = QPainterPath()
        path.moveTo(4.0, 10.3)
        path.lineTo(8.3, 14.5)
        path.lineTo(16.2, 5.6)
        painter.drawPath(path)
    elif kind == "plus":
        painter.drawLine(QPointF(10, 4.0), QPointF(10, 16.0))
        painter.drawLine(QPointF(4.0, 10), QPointF(16.0, 10))
    elif kind == "folder":
        path = QPainterPath()
        path.moveTo(2.5, 6.0)
        path.lineTo(8.0, 6.0)
        path.lineTo(9.8, 8.0)
        path.lineTo(17.5, 8.0)
        path.lineTo(17.5, 15.5)
        path.lineTo(2.5, 15.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "spark":
        path = QPainterPath()
        path.moveTo(10, 2.0)
        path.lineTo(11.8, 8.2)
        path.lineTo(18.0, 10.0)
        path.lineTo(11.8, 11.8)
        path.lineTo(10, 18.0)
        path.lineTo(8.2, 11.8)
        path.lineTo(2.0, 10.0)
        path.lineTo(8.2, 8.2)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind in ("heart", "heart_outline", "heart_filled"):
        path = QPainterPath()
        path.moveTo(10, 16.4)
        path.cubicTo(4.0, 12.3, 2.4, 9.4, 2.4, 7.1)
        path.cubicTo(2.4, 4.7, 4.3, 3.2, 6.5, 3.2)
        path.cubicTo(8.1, 3.2, 9.4, 4.1, 10, 5.5)
        path.cubicTo(10.6, 4.1, 11.9, 3.2, 13.5, 3.2)
        path.cubicTo(15.7, 3.2, 17.6, 4.7, 17.6, 7.1)
        path.cubicTo(17.6, 9.4, 16.0, 12.3, 10, 16.4)
        if kind == "heart_filled":
            painter.setBrush(color)
            painter.setPen(QPen(color, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    elif kind == "shuffle":
        # 随机播放：两条交叉路线 + 右端箭头
        mode_pen = QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin)
        painter.setPen(mode_pen)
        p1 = QPainterPath()
        p1.moveTo(3.0, 5.8)
        p1.lineTo(5.6, 5.8)
        p1.cubicTo(9.2, 5.8, 10.6, 14.2, 14.2, 14.2)
        p1.lineTo(16.6, 14.2)
        p2 = QPainterPath()
        p2.moveTo(3.0, 14.2)
        p2.lineTo(5.6, 14.2)
        p2.cubicTo(9.2, 14.2, 10.6, 5.8, 14.2, 5.8)
        p2.lineTo(16.6, 5.8)
        painter.drawPath(p1)
        painter.drawPath(p2)
        painter.drawLine(QPointF(14.4, 3.7), QPointF(16.8, 5.8))
        painter.drawLine(QPointF(14.4, 7.9), QPointF(16.8, 5.8))
        painter.drawLine(QPointF(14.4, 12.1), QPointF(16.8, 14.2))
        painter.drawLine(QPointF(14.4, 16.3), QPointF(16.8, 14.2))
    elif kind == "play_order":
        # 顺序播放：三行列表 + 右下小播放三角，走到队尾即停
        mode_pen = QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin)
        painter.setPen(mode_pen)
        painter.drawLine(QPointF(3.2, 5.2), QPointF(13.0, 5.2))
        painter.drawLine(QPointF(3.2, 9.8), QPointF(11.2, 9.8))
        painter.drawLine(QPointF(3.2, 14.4), QPointF(8.6, 14.4))
        tri = QPainterPath()
        tri.moveTo(13.4, 11.1)
        tri.lineTo(17.4, 15.2)
        tri.lineTo(13.4, 19.3)
        tri.closeSubpath()
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(tri)
    elif kind in ("list_loop", "single_loop"):
        # 列表循环：双向闭环箭头；单曲循环：同一回环中间加数字 1
        mode_pen = QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin)
        painter.setPen(mode_pen)
        top = QPainterPath()
        top.moveTo(5.4, 11.6)
        top.lineTo(5.4, 8.0)
        top.cubicTo(5.4, 6.2, 6.9, 4.8, 8.7, 4.8)
        top.lineTo(14.5, 4.8)
        painter.drawPath(top)
        painter.drawLine(QPointF(12.4, 2.8), QPointF(15.0, 4.8))
        painter.drawLine(QPointF(12.4, 6.8), QPointF(15.0, 4.8))
        bottom = QPainterPath()
        bottom.moveTo(14.6, 8.4)
        bottom.lineTo(14.6, 12.0)
        bottom.cubicTo(14.6, 13.8, 13.1, 15.2, 11.3, 15.2)
        bottom.lineTo(5.5, 15.2)
        painter.drawPath(bottom)
        painter.drawLine(QPointF(7.6, 13.2), QPointF(5.0, 15.2))
        painter.drawLine(QPointF(7.6, 17.2), QPointF(5.0, 15.2))
        if kind == "single_loop":
            one_pen = QPen(color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                           Qt.PenJoinStyle.RoundJoin)
            painter.setPen(one_pen)
            painter.drawLine(QPointF(9.3, 8.7), QPointF(10.4, 7.9))
            painter.drawLine(QPointF(10.4, 7.9), QPointF(10.4, 12.3))
            painter.drawLine(QPointF(9.0, 12.3), QPointF(11.8, 12.3))
    elif kind == "prev":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(4.0, 5.0, 2.0, 10.0), 1.0, 1.0)
        tri = QPainterPath()
        tri.moveTo(15.4, 4.7)
        tri.lineTo(15.4, 15.3)
        tri.lineTo(7.1, 10.0)
        tri.closeSubpath()
        painter.setPen(QPen(color, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(tri)
    elif kind == "next":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(14.0, 5.0, 2.0, 10.0), 1.0, 1.0)
        tri = QPainterPath()
        tri.moveTo(4.6, 4.7)
        tri.lineTo(4.6, 15.3)
        tri.lineTo(12.9, 10.0)
        tri.closeSubpath()
        painter.setPen(QPen(color, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(tri)
    elif kind == "play":
        tri = QPainterPath()
        tri.moveTo(6.7, 4.3)
        tri.lineTo(15.5, 10.0)
        tri.lineTo(6.7, 15.7)
        tri.closeSubpath()
        painter.setBrush(color)
        painter.setPen(QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(tri)
    elif kind == "pause":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(5.7, 4.5, 3.2, 11.0), 1.4, 1.4)
        painter.drawRoundedRect(QRectF(11.1, 4.5, 3.2, 11.0), 1.4, 1.4)
    elif kind in ("volume", "mute"):
        sp = QPainterPath()
        sp.moveTo(2.6, 8.0)
        sp.lineTo(5.8, 8.0)
        sp.lineTo(9.6, 4.8)
        sp.lineTo(9.6, 15.2)
        sp.lineTo(5.8, 12.0)
        sp.lineTo(2.6, 12.0)
        sp.closeSubpath()
        painter.setBrush(color)
        painter.drawPath(sp)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if kind == "volume":
            painter.drawArc(QRectF(8.2, 6.7, 6.3, 6.6), -55 * 16, 110 * 16)
            painter.drawArc(QRectF(7.4, 4.4, 10.6, 11.2), -45 * 16, 90 * 16)
        else:
            painter.drawLine(QPointF(12.4, 8.0), QPointF(16.8, 12.4))
            painter.drawLine(QPointF(16.8, 8.0), QPointF(12.4, 12.4))
    elif kind == "more":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        for cx in (4.6, 10.0, 15.4):
            painter.drawEllipse(QPointF(cx, 10.0), 1.35, 1.35)
    elif kind == "comment":
        path = QPainterPath()
        path.addRoundedRect(QRectF(2.8, 4.0, 14.4, 10.2), 3.2, 3.2)
        path.moveTo(6.3, 14.0)
        path.lineTo(5.0, 17.0)
        path.lineTo(9.2, 14.0)
        painter.drawPath(path)
    elif kind == "queue":
        for y in (6.0, 10.0, 14.0):
            painter.drawLine(QPointF(3.5, y), QPointF(12.6, y))
        tri = QPainterPath()
        tri.moveTo(14.0, 4.8)
        tri.lineTo(17.5, 6.9)
        tri.lineTo(14.0, 9.0)
        tri.closeSubpath()
        painter.setBrush(color)
        painter.drawPath(tri)
    elif kind == "sound":
        painter.setPen(QPen(color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, y1, y2 in ((4.4, 8.0, 12.5), (7.9, 4.5, 15.5), (11.4, 6.5, 13.5), (14.9, 3.2, 16.8)):
            painter.drawLine(QPointF(x, y1), QPointF(x, y2))
    elif kind == "close":
        painter.drawLine(QPointF(5.2, 5.2), QPointF(14.8, 14.8))
        painter.drawLine(QPointF(14.8, 5.2), QPointF(5.2, 14.8))
    painter.restore()


def make_icon(kind: str, color: str = TEXT_SECONDARY, size: int = 20) -> QIcon:
    """按 1x/1.5x/2x/3x 生成多倍图，系统缩放时不再拿单张小图硬缩。"""
    icon = QIcon()
    for scale in (1.0, 1.5, 2.0, 3.0):
        px = max(1, int(round(size * scale)))
        pix = QPixmap(px, px)
        pix.setDevicePixelRatio(scale)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        paint_glyph(painter, kind, QRectF(0, 0, size, size), QColor(color))
        painter.end()
        icon.addPixmap(pix)
    return icon


class SvgIconEngine(QIconEngine):
    """按目标矩形实时矢量绘制 SVG，任意 DPI（125%/150%/175%）都保持清晰。"""

    def __init__(self, renderer):
        super().__init__()
        self._renderer = renderer

    def paint(self, painter, rect, mode, state):  # noqa: N802
        try:
            painter.save()
            if mode == QIcon.Mode.Disabled:
                painter.setOpacity(0.4)
            self._renderer.render(painter, QRectF(rect))
            painter.restore()
        except Exception:
            pass

    def pixmap(self, size, mode, state):  # noqa: N802
        pm = QPixmap(size)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.paint(painter, QRectF(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        return pm

    def clone(self):  # noqa: N802
        return SvgIconEngine(self._renderer)


def tabler_icon(name: str, color: str = TEXT_SECONDARY, size: int = 20) -> QIcon:
    """用矢量图标引擎渲染 Tabler Icons（MIT）单色 SVG；资源缺失时回退内置图标。"""
    path = _ICON_DIR / f"{name}.svg"
    if not path.exists():
        return make_icon(name, color, size)
    try:
        from PySide6.QtSvg import QSvgRenderer

        key = (name, color, size)
        cached = _TABLER_CACHE.get(key)
        if cached is not None:
            return QIcon(cached)
        svg = path.read_text(encoding="utf-8").replace("currentColor", color)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        if not renderer.isValid():
            return make_icon(name, color, size)
        icon = QIcon(SvgIconEngine(renderer))
        _TABLER_CACHE[key] = icon
        return QIcon(icon)
    except Exception:
        return make_icon(name, color, size)


def apply_button_icon(button, name: str, color: str | None = None, size: int = 18) -> None:
    """给按钮设置 Tabler 图标并同步图标色与文字色（主按钮用白色图标）。"""
    icon_color = color
    if icon_color is None:
        icon_color = "#ffffff" if button.objectName() in ("primary", "danger") else TEXT_PRIMARY
    button.setIcon(tabler_icon(name, icon_color, size))
    button.setIconSize(QSize(18, 18))


def _paint_app_icon(painter: QPainter, size: int) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = QRectF(4, 4, size - 8, size - 8)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#42a5ff"))
    grad.setColorAt(1.0, QColor("#0056d6"))
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.235, size * 0.235)
    painter.fillPath(path, QBrush(grad))
    painter.setPen(QPen(QColor(255, 255, 255, 50), 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), size * 0.23, size * 0.23)
    painter.setPen(QPen(QColor(255, 255, 255, 245), size * 0.055, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    s = size
    painter.setBrush(QColor(255, 255, 255, 245))
    painter.drawEllipse(QPointF(s * 0.37, s * 0.69), s * 0.092, s * 0.074)
    painter.drawEllipse(QPointF(s * 0.67, s * 0.61), s * 0.092, s * 0.074)
    npath = QPainterPath()
    npath.moveTo(s * 0.455, s * 0.69)
    npath.lineTo(s * 0.455, s * 0.305)
    npath.lineTo(s * 0.755, s * 0.235)
    npath.lineTo(s * 0.755, s * 0.61)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(npath)
    painter.setPen(QPen(QColor(255, 255, 255, 180), s * 0.042, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(s * 0.455, s * 0.43), QPointF(s * 0.755, s * 0.36))


def app_icon(size: int = 128) -> QIcon:
    icon = QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256):
        pix = QPixmap(px, px)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        _paint_app_icon(painter, px)
        painter.end()
        icon.addPixmap(pix)
    return icon


_UI_ASSETS = Path(__file__).resolve().parent.parent / "resources" / "ui"
_ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons" / "tabler"
_TABLER_CACHE: dict[tuple[str, str, int], QIcon] = {}
_CHECK_ICON = (_UI_ASSETS / "check_white.png").as_posix()
_DASH_ICON = (_UI_ASSETS / "dash_white.png").as_posix()


def indicator_icon_path(kind: str = "check") -> str:
    """流派树自绘复选框用的 3x 原图路径（不重绘图标）。"""
    name = "dash_white@3x.png" if str(kind) == "dash" else "check_white@3x.png"
    return (_UI_ASSETS / name).as_posix()
_SPIN_UP_ICON = (_ICON_DIR / "spin-up.svg").as_posix()
_SPIN_DOWN_ICON = (_ICON_DIR / "spin-down.svg").as_posix()
_CHEVRON_DOWN = (_UI_ASSETS / "chevron_down_light.png").as_posix()


def build_stylesheet() -> str:
    css = _build_stylesheet_raw()
    # 把所有 pt 字号统一换成设备像素对齐的 px，避免 QSS 绕过 theme.font()。
    return re.sub(
        r"font-size:\s*([0-9]+(?:\.[0-9]+)?)\s*pt",
        lambda m: f"font-size: {aligned_font_px(float(m.group(1)))}px",
        css,
    )


def _build_stylesheet_raw() -> str:
    return f"""
* {{
    color: {TEXT};
    outline: none;
}}
QMainWindow, QDialog {{
    background: {BG};
}}
QWidget#appRoot, QWidget#pageRoot {{
    background: {BG};
}}
QFrame#sidebar {{
    background: {SIDEBAR_BG};
    border-right: 1px solid #e3e3e8;
}}
QLabel#brandTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#brandSub {{
    font-size: 9pt;
    color: {TEXT_TERTIARY};
}}
QLabel#pageTitle {{
    font-size: 20pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#pageSubtitle {{
    font-size: 10pt;
    color: {TEXT_SECONDARY};
}}
QLabel#sectionTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#cardTitle {{
    font-size: 11pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#muted {{
    color: {TEXT_SECONDARY};
    font-size: 9pt;
}}
QLabel#tinyMuted {{
    color: {TEXT_TERTIARY};
    font-size: 9pt;
}}
QLabel#bigNumber {{
    font-size: 30pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#metricNumber {{
    font-size: 18pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#accentText {{
    color: {ACCENT};
    font-weight: 700;
}}
QLabel#dangerText {{
    color: {DANGER};
}}
QLabel#successText {{
    color: {SUCCESS};
}}
QLabel#warningText {{
    color: {WARNING};
}}
QFrame#card, QWidget#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#softCard {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#banner {{
    background: {ACCENT_SOFT};
    border: 1px solid #cfe4ff;
    border-radius: 12px;
}}
QFrame#warnBanner {{
    background: {WARNING_SOFT};
    border: 1px solid #ffd9b3;
    border-radius: 12px;
}}
QFrame#successBanner {{
    background: {SUCCESS_SOFT};
    border: 1px solid #c9ead2;
    border-radius: 12px;
}}
QFrame#dangerBanner {{
    background: {DANGER_SOFT};
    border: 1px solid #ffc9c5;
    border-radius: 12px;
}}
QFrame#topBar {{
    background: {BG};
    border: none;
}}
QPushButton {{
    border: none;
    border-radius: 9px;
    padding: 8px 16px;
    font-size: 10pt;
    font-weight: 400;
    background: #e9e9ee;
    color: {TEXT};
}}
QPushButton:hover {{ background: #dfdfe6; }}
QPushButton:pressed {{ background: #d3d3db; }}
QPushButton:disabled {{ color: #a7a7ad; background: #f1f1f4; }}
QPushButton#primary {{
    background: {ACCENT};
    color: #ffffff;
    font-weight: 700;
    padding: 9px 20px;
}}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{ background: #b9d8fa; color: #ffffff; }}
QPushButton#secondary {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    color: {TEXT};
    padding: 8px 16px;
}}
QPushButton#secondary:hover {{ background: #f6f6f8; }}
QPushButton#secondary:disabled {{ color: #aaaab0; border-color: {BORDER}; background: #fafafc; }}
QPushButton#ghost {{
    background: transparent;
    color: {ACCENT};
    font-weight: 400;
    padding: 6px 10px;
}}
QPushButton#ghost:hover {{ background: {ACCENT_SOFT}; }}
QPushButton#ghost:disabled {{ color: #a7a7ad; background: transparent; }}
QPushButton#danger {{
    background: {DANGER_SOFT};
    color: {DANGER};
    font-weight: 700;
    padding: 9px 18px;
}}
QPushButton#danger:hover {{ background: #ffdfdf; }}
QPushButton#danger:disabled {{ background: #f5f5f7; color: #b0b0b5; }}
QPushButton#link {{
    background: transparent;
    color: {ACCENT};
    padding: 2px 4px;
    font-weight: 400;
}}
QPushButton#link:hover {{ text-decoration: underline; background: transparent; }}
QPushButton#navBtn {{
    text-align: left;
    padding: 9px 12px;
    border-radius: 9px;
    background: transparent;
    color: #3a3a3c;
    font-size: 10pt;
    font-weight: 400;
}}
QPushButton#navBtn:hover {{ background: #e5e5ea; }}
QPushButton#navBtn:checked {{
    background: #e2e2e8;
    color: {TEXT};
    font-weight: 700;
}}
QPushButton#segBtn {{
    border-radius: 7px;
    padding: 5px 14px;
    background: transparent;
    color: {TEXT_SECONDARY};
    font-weight: 400;
}}
QPushButton#segBtn:hover {{ color: {TEXT}; }}
QPushButton#segBtn:checked {{
    background: {SURFACE};
    color: {TEXT};
    font-weight: 700;
}}
QFrame#segmented {{
    background: #e7e7ec;
    border-radius: 9px;
}}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 10pt;
    selection-background-color: #b9dcff;
    selection-color: {TEXT};
}}
QComboBox {{ padding-right: 30px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background: #f4f4f6;
    color: #9a9aa0;
    border-color: {BORDER};
}}
QSpinBox, QDoubleSpinBox {{
    padding: 4px 30px 4px 9px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    height: 14px;
    margin: 3px 3px 0px 0px;
    border: none;
    border-radius: 4px;
    background: transparent;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    height: 14px;
    margin: 0px 3px 3px 0px;
    border: none;
    border-radius: 4px;
    background: transparent;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background: rgba(10, 132, 255, 0.12);
}}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{
    background: rgba(10, 132, 255, 0.24);
}}
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled,
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled {{
    background: transparent;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{_SPIN_UP_ICON}");
    width: 8px;
    height: 8px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{_SPIN_DOWN_ICON}");
    width: 8px;
    height: 8px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: 28px;
}}
QComboBox::down-arrow {{
    image: url("{_CHEVRON_DOWN}");
    width: 12px;
    height: 12px;
}}
QComboBox::down-arrow:disabled {{ image: none; }}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px;
    padding: 4px 8px;
}}
QCheckBox {{
    spacing: 8px;
    font-size: 10pt;
    color: {TEXT};
}}
/* 独立复选框统一由 CleanCheckBox 按设备像素自绘（与表格/流派树同一套 16px 指示器）。 */
QCheckBox::indicator,
QCheckBox::indicator:hover,
QCheckBox::indicator:checked,
QCheckBox::indicator:indeterminate,
QCheckBox::indicator:disabled,
QCheckBox::indicator:checked:disabled {{
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 0px;
    background: transparent;
    image: none;
}}
/* 表格复选框统一由 CleanCheckDelegate 按设备像素自绘，QSS 只保留 16px 点击热区。 */
QTableView::indicator, QTableWidget::indicator, QHeaderView::indicator,
QTableView::indicator:hover, QTableWidget::indicator:hover, QHeaderView::indicator:hover,
QTableView::indicator:checked, QTableWidget::indicator:checked, QHeaderView::indicator:checked,
QTableView::indicator:indeterminate, QTableWidget::indicator:indeterminate, QHeaderView::indicator:indeterminate,
QTableView::indicator:disabled, QTableWidget::indicator:disabled, QHeaderView::indicator:disabled {{
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 0px;
    background: transparent;
    image: none;
}}
QTreeWidget, QTableWidget, QListWidget {{
    background: {SURFACE};
    border: none;
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    alternate-background-color: #fafafc;
    font-size: 10pt;
}}
QTreeWidget::item, QListWidget::item {{
    padding: 5px 4px;
    border-radius: 6px;
}}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: #f4f4f7; }}
QTreeWidget::item:selected, QListWidget::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QTableWidget::item {{
    padding: 6px 8px;
    border-bottom: 1px solid #f1f1f4;
}}
QTableWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QHeaderView::section {{
    background: {SURFACE};
    color: {TEXT_TERTIARY};
    font-size: 9pt;
    font-weight: 700;
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 8px;
    text-align: left;
}}
QListWidget#playlistList::item {{
    padding: 0px;
    margin: 2px 0;
    border-radius: 10px;
}}
QListWidget#playlistList::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: rgba(60, 60, 67, 0.26);
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(60, 60, 67, 0.42); }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
}}
QScrollBar::handle:horizontal {{
    background: rgba(60, 60, 67, 0.26);
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QProgressBar {{
    background: #ececf0;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    border-radius: 4px;
    background: {ACCENT};
}}
QSplitter::handle {{ background: transparent; width: 12px; }}
QToolTip {{
    background: #ffffff;
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 5px 8px;
    border-radius: 6px;
    font-size: 10pt;
}}
QFrame#hoverTip {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QLabel#hoverTipText {{
    color: {TEXT};
    background: transparent;
    font-size: 10pt;
}}

/* ---------- 2.1 底部播放栏 / 歌词 / 队列 ---------- */
QFrame#playerBar {{
    background: #fcfcfd;
    border-top: 1px solid #e3e3e8;
}}
QLabel#playerTitle {{
    font-size: 10pt;
    font-weight: 700;
    color: {TEXT};
    background: transparent;
}}
QLabel#vipBadge {{
    font-size: 8pt;
    font-weight: 700;
    color: #b25000;
    background: #fff5e6;
    border: 1px solid #f0c58f;
    border-radius: 4px;
    padding: 1px 4px;
}}
QLabel#timeLabel {{
    font-size: 9pt;
    color: {TEXT_TERTIARY};
    background: transparent;
}}
QPushButton#playerIconBtn {{
    background: transparent;
    border-radius: 16px;
    padding: 0px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}}
QPushButton#playerIconBtn:hover {{ background: #ececf0; }}
QPushButton#playerIconBtn:pressed {{ background: #e0e0e6; }}
QPushButton#playerIconBtn:checked {{ background: {ACCENT_SOFT}; }}
QPushButton#playerIconBtn:disabled {{ background: transparent; }}
QPushButton#playerMiniBtn {{
    background: transparent;
    border-radius: 8px;
    padding: 2px 6px;
    min-height: 26px;
    max-height: 26px;
    font-size: 9pt;
    color: {TEXT_SECONDARY};
    text-align: left;
}}
QPushButton#playerMiniBtn:hover {{ background: #f0f0f4; color: {TEXT}; }}
QPushButton#playerMiniBtn:disabled {{ background: transparent; }}
QPushButton#playBtn {{
    background: {ACCENT};
    border: none;
    border-radius: 22px;
    padding: 0px;
    min-width: 44px;
    max-width: 44px;
    min-height: 44px;
    max-height: 44px;
}}
QPushButton#playBtn:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#playBtn:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#playBtn:disabled {{ background: #eef0f3; }}
QPushButton#qualityBtn {{
    background: #f0f0f4;
    color: {TEXT_SECONDARY};
    border: none;
    border-radius: 8px;
    padding: 0px;
    min-width: 40px;
    max-width: 40px;
    min-height: 26px;
    max-height: 26px;
    font-size: 9pt;
    font-weight: 700;
}}
QPushButton#qualityBtn:hover {{ background: #e6e6ec; }}
QPushButton#qualityBtn[active="true"] {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QFrame#qualityPopupCard {{
    background: #ffffff;
    border: 1px solid #d9d9e0;
    border-radius: 12px;
}}
QFrame#qualityItem {{
    background: transparent;
    border-radius: 9px;
}}
QFrame#qualityItem:hover {{ background: #f2f2f7; }}
QLabel#qualityDesc {{
    color: {TEXT_TERTIARY};
    background: transparent;
    font-size: 8.5pt;
}}
QLabel#qualityVip {{
    background: #fff1d6;
    color: #b86b00;
    border-radius: 4px;
    padding: 1px 4px;
    font-size: 7pt;
    font-weight: 700;
}}
QPushButton#lyricsBtn {{
    background: transparent;
    color: {TEXT_SECONDARY};
    border-radius: 9px;
    padding: 0px;
    min-width: 30px;
    max-width: 30px;
    min-height: 28px;
    max-height: 28px;
    font-size: 10pt;
    font-weight: 700;
}}
QPushButton#lyricsBtn:hover {{ background: #ececf0; color: {TEXT}; }}
QPushButton#lyricsBtn:checked {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QFrame#playerSep {{
    background: #e3e3e8;
    border: none;
    min-width: 1px;
    max-width: 1px;
    min-height: 22px;
    max-height: 22px;
}}
/* seekSlider 由 SeekSlider.paintEvent 自绘（细轨道 + 圆形滑块），不再走 QSS 子控件，避免 Windows 禁用态画出粗灰框。 */
QSlider#volumeSlider::groove:horizontal {{
    height: 3px;
    background: #e2e2e7;
    border-radius: 2px;
}}
QSlider#volumeSlider::sub-page:horizontal {{
    height: 3px;
    background: #8e8e93;
    border-radius: 2px;
}}
QSlider#volumeSlider::handle:horizontal {{
    width: 10px;
    height: 10px;
    margin: -4px 0;
    border-radius: 5px;
    background: #ffffff;
    border: 1px solid #b8b8be;
}}
QMenu {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 22px 7px 12px;
    border-radius: 6px;
    font-size: 10pt;
    color: {TEXT};
}}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QFrame#lyricsPanel, QFrame#queuePanel {{
    background: #ffffff;
    border: 1px solid {BORDER_STRONG};
    border-radius: 16px;
}}
QLabel#panelTitle {{
    font-size: 11pt;
    font-weight: 700;
    color: {TEXT};
    background: transparent;
}}
QLabel#panelSub {{
    font-size: 9pt;
    color: {TEXT_TERTIARY};
    background: transparent;
}}
QPushButton#panelClose {{
    background: transparent;
    border-radius: 12px;
    padding: 0px;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}}
QPushButton#panelClose:hover {{ background: #f0f0f4; }}
QListWidget#lyricsList, QListWidget#queueList {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget#lyricsList::item {{
    padding: 6px 10px;
    border-radius: 8px;
    color: {TEXT_TERTIARY};
}}
QListWidget#lyricsList::item:hover {{ background: #f6f6f8; }}
QListWidget#lyricsList::item:selected {{ background: transparent; color: {ACCENT}; }}
QListWidget#queueList::item {{
    padding: 8px 10px;
    border-radius: 8px;
    color: {TEXT};
}}
QListWidget#queueList::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QDialog#commentsDialog {{
    background: {SURFACE};
}}
QTextBrowser#commentsView {{
    background: transparent;
    border: none;
    font-size: 10pt;
}}
/* ===================== v2.2 组件样式 ===================== */
QLineEdit#yearInput {{
    background: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS_CONTROL}px;
    padding: 4px 10px;
    font-size: 10pt;
    color: {TEXT};
}}
QLineEdit#yearInput:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit#yearInput[invalid="true"] {{
    border: 1px solid {DANGER};
    color: {DANGER};
    background: {DANGER_SOFT};
}}
QLineEdit#searchInput {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS_CONTROL}px;
    padding: 4px 10px;
    font-size: 10pt;
    color: {TEXT};
}}
QLineEdit#searchInput:focus {{ border: 1px solid {ACCENT}; }}
QTreeWidget#genreTree {{
    background: transparent;
    border: none;
    outline: none;
    font-size: 10pt;
    padding: 0px;
}}
QFrame#tagChip {{
    background: #f2f2f7;
    border: 1px solid {BORDER};
    border-radius: 11px;
}}
QFrame#tagChip[kind="accent"] {{
    background: {ACCENT_SOFT};
    border: 1px solid #cfe6ff;
}}
QFrame#tagChip[kind="success"] {{
    background: {SUCCESS_SOFT};
    border: 1px solid #c9e9d2;
}}
QFrame#tagChip[kind="warning"] {{
    background: {WARNING_SOFT};
    border: 1px solid #f4d6b5;
}}
QFrame#tagChip[kind="danger"] {{
    background: {DANGER_SOFT};
    border: 1px solid #f5c3c0;
}}
QFrame#tagChip QLabel#tagChipText {{
    background: transparent;
    font-size: 9pt;
    color: {TEXT};
}}
QPushButton#chipClose {{
    background: transparent;
    border: none;
    color: {TEXT_TERTIARY};
    font-size: 10pt;
    padding: 0px;
}}
QPushButton#chipClose:hover {{ background: rgba(0,0,0,0.08); border-radius: 9px; color: {TEXT}; }}
QFrame#statCard {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#statCard[accent="true"] {{
    background: {ACCENT_SOFT};
    border: 1px solid #cfe6ff;
}}
QLabel#statTitle {{ background: transparent; color: {TEXT_SECONDARY}; font-size: 9pt; }}
QLabel#statValue {{ background: transparent; color: {TEXT}; font-size: 20pt; font-weight: 700; }}
QLabel#statCaption {{ background: transparent; color: {TEXT_TERTIARY}; font-size: 9pt; }}
QPushButton#primary, QPushButton#secondary, QPushButton#ghost, QPushButton#danger {{
    font-size: 10pt;
    font-weight: 700;
    padding: 6px 14px;
}}
QPushButton#primary {{ background: {ACCENT}; color: #ffffff; border: 1px solid {ACCENT}; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{ background: #a9d3ff; border-color: #a9d3ff; color: #ffffff; }}
QPushButton#secondary {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER_STRONG}; }}
QPushButton#secondary:hover {{ background: {SURFACE_ALT}; border-color: #c4c4ca; }}
QPushButton#secondary:disabled {{ color: {TEXT_TERTIARY}; background: {SURFACE_ALT}; }}
QPushButton#ghost {{ background: transparent; color: {ACCENT}; border: 1px solid transparent; }}
QPushButton#ghost:hover {{ background: {ACCENT_SOFT}; }}
QPushButton#danger {{ background: {DANGER}; color: #ffffff; border: 1px solid {DANGER}; }}
QPushButton#danger:hover {{ background: #c20013; }}
QPushButton#danger:disabled {{ background: #f0a8ae; border-color: #f0a8ae; }}
QPushButton#navPill {{
    text-align: left;
    padding: 10px 14px;
    border-radius: 10px;
    border: none;
    background: transparent;
    color: {TEXT};
    font-size: 11pt;
    font-weight: 400;
}}
QPushButton#navPill:hover {{ background: rgba(0,0,0,0.05); }}
QPushButton#navPill:checked {{
    background: transparent;
    color: {ACCENT};
    font-weight: 400;
}}
QLabel#navSection {{
    color: {TEXT_SECONDARY};
    font-size: 10pt;
    font-weight: 700;
}}
QFrame#navIndicator {{
    background: {ACCENT_SOFT};
    border: 1px solid #d3e7ff;
    border-radius: 10px;
}}
QFrame#playerBar {{
    background: #ffffff;
    border-top: 1px solid {BORDER};
}}
QTreeWidget::indicator, QTreeView::indicator {{
    width: 16px;
    height: 16px;
    border: 1.5px solid #c7c7cc;
    border-radius: 4px;
    background: {SURFACE};
}}
QTreeWidget::indicator:hover, QTreeView::indicator:hover {{ border-color: {ACCENT}; }}
QTreeWidget::indicator:checked, QTreeView::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    image: url("{_CHECK_ICON}");
}}
QTreeWidget::indicator:indeterminate, QTreeView::indicator:indeterminate {{
    background: {ACCENT};
    border-color: {ACCENT};
    image: url("{_DASH_ICON}");
}}
QTreeWidget::indicator:unchecked:disabled, QTreeView::indicator:unchecked:disabled {{
    background: #f2f2f7;
    border-color: #e5e5ea;
}}
QFrame#resultRow {{
    background: #f8f9fb;
    border: 1px solid #eef0f3;
    border-radius: 10px;
}}
QFrame#resultRow:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT};
}}

/* ===================== v2.5 Liquid Glass 桌面换肤 ===================== */
QMainWindow {{
    background: {BG_MID};
}}
QDialog {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {BG_TOP}, stop:0.55 {BG_MID}, stop:1 {BG_BOTTOM});
}}
QWidget#appRoot, QWidget#pageRoot, QWidget#contentRoot, QWidget#ambientRoot, QStackedWidget {{
    background: transparent;
}}
QFrame#sidebar {{
    background: {SIDEBAR_BG};
    border: 1px solid {GLASS_EDGE};
    border-radius: 24px;
}}
QLabel#brandTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#brandTag {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
    border-radius: 8px;
    padding: 1px 4px;
    color: {ACCENT};
    font-size: 7.5pt;
    font-weight: 700;
}}
QLabel#brandSub {{
    font-size: 9pt;
    color: {TEXT_TERTIARY};
}}
QLabel#pageTitle {{
    font-size: 24pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#pageSubtitle {{
    font-size: 10.5pt;
    color: {TEXT_SECONDARY};
}}
QLabel#sectionTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#cardTitle {{
    font-size: 11pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#muted {{
    color: {TEXT_SECONDARY};
    font-size: 9.5pt;
}}
QLabel#tinyMuted {{
    color: {TEXT_TERTIARY};
    font-size: 9pt;
}}
QLabel#accentText {{
    color: {ACCENT};
}}
QFrame#card, QWidget#card {{
    background: {CARD};
    border: 1px solid {GLASS_EDGE};
    border-radius: 20px;
}}
QFrame#softCard {{
    background: {SURFACE_ALT};
    border: 1px solid {GLASS_LINE};
    border-radius: 16px;
}}
QFrame#statCard {{
    background: {CARD};
    border: 1px solid {GLASS_EDGE};
    border-radius: 18px;
}}
QFrame#statCard[accent="true"] {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
}}
QFrame#banner {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
    border-radius: 16px;
}}
QFrame#warnBanner {{
    background: {WARNING_SOFT};
    border: 1px solid {WARNING};
    border-radius: 16px;
}}
QFrame#successBanner {{
    background: {SUCCESS_SOFT};
    border: 1px solid {SUCCESS};
    border-radius: 16px;
}}
QFrame#dangerBanner {{
    background: {DANGER_SOFT};
    border: 1px solid {DANGER};
    border-radius: 16px;
}}
QFrame#topBar {{
    background: {GLASS_BG};
    border: 1px solid {GLASS_EDGE};
    border-radius: 20px;
}}
QPushButton {{
    background: {GLASS_BG};
    border: 1px solid {GLASS_LINE};
    border-radius: 18px;
    padding: 8px 16px;
    color: {TEXT};
    font-size: 10pt;
}}
QPushButton:hover {{ background: {GLASS_BG_STRONG}; border-color: {GLASS_EDGE}; }}
QPushButton:pressed {{ background: {SURFACE_ALT}; }}
QPushButton:disabled {{ color: {TEXT_TERTIARY}; background: {SURFACE_ALT}; border-color: {GLASS_LINE}; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT_HOVER}, stop:1 {ACCENT});
    color: {ON_ACCENT};
    border: 1px solid {ACCENT};
    border-radius: 19px;
    font-weight: 700;
    padding: 7px 20px;
    min-height: 22px;
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT_PRESSED});
}}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{ background: {SURFACE_ALT}; color: {TEXT_TERTIARY}; border-color: {GLASS_LINE}; }}
QPushButton#secondary {{
    background: {GLASS_BG_STRONG};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 19px;
    padding: 7px 16px;
    min-height: 22px;
}}
QPushButton#secondary:hover {{ background: {SURFACE_SOLID}; border-color: {ACCENT}; }}
QPushButton#secondary:disabled {{ color: {TEXT_TERTIARY}; background: {SURFACE_ALT}; border-color: {BORDER_STRONG}; }}
QPushButton#ghost {{
    background: transparent;
    color: {ACCENT};
    border: 1px solid transparent;
    border-radius: 16px;
    padding: 6px 12px;
}}
QPushButton#ghost:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#ghost:disabled {{ color: {TEXT_TERTIARY}; background: transparent; border-color: transparent; }}
QPushButton#danger {{
    background: {DANGER_SOFT};
    color: {DANGER};
    border: 1px solid {DANGER};
    border-radius: 19px;
    font-weight: 700;
    padding: 7px 18px;
    min-height: 22px;
}}
QPushButton#danger:hover {{ background: {DANGER_SOFT}; border-color: {DANGER}; }}
QPushButton#danger:disabled {{ background: {SURFACE_ALT}; color: {TEXT_TERTIARY}; border-color: {GLASS_LINE}; }}
QPushButton#link {{
    background: transparent;
    color: {ACCENT};
    border: none;
    padding: 2px 4px;
}}
QPushButton#link:hover {{ text-decoration: underline; background: transparent; }}
QPushButton#navPill {{
    text-align: left;
    padding: 11px 15px;
    border-radius: 14px;
    background: transparent;
    border: 1px solid transparent;
    color: {TEXT_SECONDARY};
    font-size: 10.5pt;
    font-weight: 400;
}}
QPushButton#navPill:hover {{ background: {SURFACE_ALT}; color: {TEXT}; }}
QPushButton#navPill:checked {{
    background: transparent;
    color: {ACCENT};
    font-weight: 700;
    border-color: transparent;
}}
QLabel#navSection {{
    color: {TEXT_TERTIARY};
    font-size: 9pt;
    font-weight: 700;
}}
QFrame#navIndicator {{
    background: {ACCENT_SOFT};
    border: 1px solid {ACCENT};
    border-radius: 14px;
}}
QPushButton#topIconBtn, QPushButton#themeBtn {{
    background: {TOPBAR_BTN_BG};
    border: 1px solid {GLASS_LINE};
    border-radius: 18px;
    padding: 0px;
    min-width: 36px;
    max-width: 36px;
    min-height: 36px;
    max-height: 36px;
}}
QPushButton#themeBtn {{
    max-width: 56px;
    min-width: 56px;
}}
QPushButton#topIconBtn:hover, QPushButton#themeBtn:hover {{ background: {SURFACE_SOLID}; border-color: {ACCENT}; }}
QWidget#windowControls {{ background: transparent; border: none; }}
QPushButton#winCtrlBtn, QPushButton#winCtrlClose {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 0px;
}}
QPushButton#winCtrlBtn:hover {{
    background: {SURFACE_ALT};
    border-color: {GLASS_LINE};
}}
QPushButton#winCtrlBtn:pressed {{ background: {BORDER_STRONG}; }}
QPushButton#winCtrlClose:hover {{
    background: #E5484D;
    border-color: #E5484D;
}}
QPushButton#winCtrlClose:pressed {{
    background: #C93C40;
    border-color: #C93C40;
}}
QFrame#segmented {{
    background: {SEG_TRACK};
    border: 1px solid {GLASS_LINE};
    border-radius: 19px;
}}
QPushButton#segBtn {{
    background: transparent;
    border: none;
    border-radius: 15px;
    padding: 5px 14px;
    color: {TEXT_SECONDARY};
}}
QPushButton#segBtn:hover {{ color: {TEXT}; }}
QPushButton#segBtn:checked {{ background: {SEG_PILL}; color: {TEXT}; font-weight: 700; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {GLASS_BG_STRONG};
    border: 1px solid {GLASS_LINE};
    border-radius: 14px;
    padding: 8px 12px;
    color: {TEXT};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QComboBox {{ padding-right: 30px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {ACCENT};
    background: {SURFACE_SOLID};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QPlainTextEdit:disabled {{
    background: {SURFACE_ALT};
    color: {TEXT_TERTIARY};
    border-color: {GLASS_LINE};
}}
QLineEdit#yearInput, QLineEdit#searchInput {{
    background: {GLASS_BG_STRONG};
    border: 1px solid {GLASS_LINE};
    border-radius: 14px;
    padding: 5px 12px;
    color: {TEXT};
}}
QLineEdit#yearInput:focus, QLineEdit#searchInput:focus {{ border: 1px solid {ACCENT}; background: {SURFACE_SOLID}; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_SOLID};
    border: 1px solid {GLASS_LINE};
    border-radius: 14px;
    padding: 5px;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    outline: none;
}}
QCheckBox {{
    color: {TEXT};
    spacing: 8px;
}}
/* 独立复选框统一由 CleanCheckBox 按设备像素自绘（与表格/流派树同一套 16px 指示器）。 */
QCheckBox::indicator,
QCheckBox::indicator:hover,
QCheckBox::indicator:checked,
QCheckBox::indicator:indeterminate,
QCheckBox::indicator:disabled,
QCheckBox::indicator:checked:disabled {{
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 0px;
    background: transparent;
    image: none;
}}
/* 表格复选框统一由 CleanCheckDelegate 按设备像素自绘，QSS 只保留 16px 点击热区。 */
QTableView::indicator, QTableWidget::indicator, QHeaderView::indicator,
QTableView::indicator:hover, QTableWidget::indicator:hover, QHeaderView::indicator:hover,
QTableView::indicator:checked, QTableWidget::indicator:checked, QHeaderView::indicator:checked,
QTableView::indicator:indeterminate, QTableWidget::indicator:indeterminate, QHeaderView::indicator:indeterminate,
QTableView::indicator:disabled, QTableWidget::indicator:disabled, QHeaderView::indicator:disabled {{
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 0px;
    background: transparent;
    image: none;
}}
QTreeWidget, QTableWidget, QListWidget {{
    background: transparent;
    border: none;
    border-radius: 14px;
    gridline-color: transparent;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    alternate-background-color: transparent;
    color: {TEXT};
}}
QTreeWidget::item, QListWidget::item {{
    padding: 6px 6px;
    border-radius: 10px;
}}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {SURFACE_ALT}; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QTableWidget::item {{
    padding: 6px 8px;
    border-bottom: 1px solid {SEPARATOR};
    color: {TEXT};
}}
QTableWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QHeaderView::section {{
    background: transparent;
    color: {TEXT_TERTIARY};
    font-size: 9pt;
    font-weight: 700;
    border: none;
    border-bottom: 1px solid {SEPARATOR};
    padding: 8px;
    text-align: left;
}}
QListWidget#playlistList::item {{
    padding: 0px;
    margin: 3px 0;
    border-radius: 14px;
}}
QTreeWidget#genreTree {{
    background: transparent;
    border: none;
    outline: none;
    color: {TEXT};
}}
QTreeWidget::indicator, QTreeView::indicator {{
    width: 17px;
    height: 17px;
    border: 1.5px solid {BORDER_STRONG};
    border-radius: 5px;
    background: {GLASS_BG_STRONG};
}}
QTreeWidget::indicator:checked, QTreeView::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{_CHECK_ICON}"); }}
QTreeWidget::indicator:indeterminate, QTreeView::indicator:indeterminate {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{_DASH_ICON}"); }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 3px; }}
QScrollBar::handle:vertical {{ background: {SCROLL_HANDLE}; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {SCROLL_HANDLE_HOVER}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {SCROLL_HANDLE}; border-radius: 4px; min-width: 32px; }}
QScrollBar::handle:horizontal:hover {{ background: {SCROLL_HANDLE_HOVER}; }}
QProgressBar {{ background: {TRACK_BG}; border: none; border-radius: 4px; height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QToolTip {{
    background: {SURFACE_SOLID};
    color: {TEXT};
    border: 1px solid {GLASS_LINE};
    padding: 6px 9px;
    border-radius: 8px;
}}
QFrame#hoverTip {{
    background: {SURFACE_SOLID};
    border: 1px solid {GLASS_LINE};
    border-radius: 12px;
}}
QLabel#hoverTipText {{ color: {TEXT}; background: transparent; }}
QFrame#tagChip {{
    background: {SURFACE_ALT};
    border: 1px solid {GLASS_LINE};
    border-radius: 13px;
}}
QFrame#tagChip[kind="accent"] {{ background: {ACCENT_SOFT}; border: 1px solid {ACCENT}; }}
QFrame#tagChip[kind="success"] {{ background: {SUCCESS_SOFT}; border: 1px solid {SUCCESS}; }}
QFrame#tagChip[kind="warning"] {{ background: {WARNING_SOFT}; border: 1px solid {WARNING}; }}
QFrame#tagChip[kind="danger"] {{ background: {DANGER_SOFT}; border: 1px solid {DANGER}; }}
QFrame#tagChip QLabel#tagChipText {{ background: transparent; color: {TEXT}; font-size: 9pt; }}
QPushButton#chipClose {{ background: transparent; border: none; border-radius: 8px; color: {TEXT_TERTIARY}; padding: 0; min-width: 16px; min-height: 16px; }}
QPushButton#chipClose:hover {{ background: {SURFACE_ALT}; color: {TEXT}; }}
QScrollArea#resultScroll, QScrollArea#resultScroll > QWidget > QWidget {{
    background: transparent;
    border: none;
}}
QWidget#resultListHost {{ background: transparent; }}
QFrame#resultRow {{
    background: {SURFACE_ALT};
    border: 1px solid {GLASS_LINE};
    border-radius: 14px;
}}
QFrame#resultRow:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QFrame#playerBar {{
    background: {GLASS_BG_STRONG};
    border: 1px solid {GLASS_EDGE};
    border-radius: 24px;
}}
QLabel#playerTitle {{ color: {TEXT}; }}
QLabel#vipBadge {{
    color: {WARNING};
    background: {WARNING_SOFT};
    border: 1px solid {WARNING};
    border-radius: 6px;
    padding: 1px 5px;
}}
QLabel#timeLabel {{ color: {TEXT_TERTIARY}; }}
QPushButton#playerIconBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 0px;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
}}
QPushButton#playerIconBtn:hover {{ background: {SURFACE_ALT}; border-color: {GLASS_LINE}; }}
QPushButton#playerIconBtn:pressed {{ background: {ACCENT_SOFT}; }}
QPushButton#playerIconBtn:checked {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#playerMiniBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    color: {TEXT_SECONDARY};
    font-size: 9pt;
    min-height: 26px; max-height: 26px;
    padding: 2px 6px;
}}
QPushButton#playerMiniBtn:hover {{ background: {SURFACE_ALT}; color: {TEXT}; }}
QPushButton#playBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT_HOVER}, stop:1 {ACCENT});
    border: none;
    border-radius: 22px;
    padding: 0px;
    min-width: 44px; max-width: 44px; min-height: 44px; max-height: 44px;
}}
QPushButton#playBtn:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#playBtn:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#playBtn:disabled {{ background: {SURFACE_ALT}; }}
QPushButton#qualityBtn {{
    background: {SURFACE_ALT};
    color: {TEXT_SECONDARY};
    border: 1px solid {GLASS_LINE};
    border-radius: 13px;
    padding: 0;
    min-width: 40px; max-width: 40px; min-height: 24px; max-height: 24px;
    font-size: 9pt;
    font-weight: 700;
}}
QPushButton#qualityBtn:hover {{ background: {GLASS_BG_STRONG}; color: {TEXT}; }}
QPushButton#qualityBtn[active="true"] {{ background: {ACCENT_SOFT}; color: {ACCENT}; border-color: {ACCENT}; }}
QPushButton#lyricsBtn {{
    background: transparent;
    color: {TEXT_SECONDARY};
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 0;
    min-width: 28px; max-width: 28px; min-height: 26px; max-height: 26px;
    font-size: 10pt;
    font-weight: 700;
}}
QPushButton#lyricsBtn:hover {{ background: {SURFACE_ALT}; color: {TEXT}; }}
QPushButton#lyricsBtn:checked {{ background: {ACCENT_SOFT}; color: {ACCENT}; border-color: {ACCENT}; }}
QFrame#playerSep {{ background: {SEPARATOR}; border: none; min-width: 1px; max-width: 1px; min-height: 22px; max-height: 22px; }}
QSlider#volumeSlider::groove:horizontal {{ height: 4px; background: {TRACK_BG}; border-radius: 2px; }}
QSlider#volumeSlider::sub-page:horizontal {{ height: 4px; background: {ACCENT}; border-radius: 2px; }}
QSlider#volumeSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: {KNOB_BG}; border: 1px solid {KNOB_BORDER}; }}
QFrame#qualityPopupCard {{
    background: {SURFACE_SOLID};
    border: 1px solid {GLASS_LINE};
    border-radius: 16px;
}}
QFrame#qualityItem {{ background: transparent; border-radius: 12px; }}
QFrame#qualityItem:hover {{ background: {SURFACE_ALT}; }}
QLabel#qualityDesc {{ color: {TEXT_TERTIARY}; }}
QLabel#qualityVip {{ background: {WARNING_SOFT}; color: {WARNING}; border-radius: 5px; padding: 1px 4px; font-size: 7pt; font-weight: 700; }}
QMenu {{
    background: {SURFACE_SOLID};
    border: 1px solid {GLASS_LINE};
    border-radius: 14px;
    padding: 6px;
}}
QMenu::item {{ padding: 8px 24px 8px 12px; border-radius: 9px; color: {TEXT}; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QFrame#lyricsPanel, QFrame#queuePanel {{
    background: {GLASS_BG_STRONG};
    border: 1px solid {GLASS_EDGE};
    border-radius: 20px;
}}
QLabel#panelTitle {{ color: {TEXT}; }}
QLabel#panelSub {{ color: {TEXT_TERTIARY}; }}
QPushButton#panelClose {{ background: transparent; border: 1px solid transparent; border-radius: 12px; padding: 0; }}
QPushButton#panelClose:hover {{ background: {SURFACE_ALT}; }}
QListWidget#lyricsList::item {{ padding: 6px 10px; border-radius: 10px; color: {TEXT_TERTIARY}; }}
QListWidget#lyricsList::item:hover {{ background: {SURFACE_ALT}; }}
QListWidget#lyricsList::item:selected {{ background: transparent; color: {ACCENT}; }}
QListWidget#queueList::item {{ padding: 8px 10px; border-radius: 10px; color: {TEXT}; }}
QListWidget#queueList::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QDialog#commentsDialog {{ background: {SURFACE_SOLID}; }}
/* 第 3 步流派树：勾选框只保留 16px 热区，底框与勾选态由 GenreCheckDelegate 按设备像素自绘 */
QTreeWidget#genreTree::indicator,
QTreeWidget#genreTree::indicator:hover,
QTreeWidget#genreTree::indicator:checked,
QTreeWidget#genreTree::indicator:indeterminate,
QTreeWidget#genreTree::indicator:disabled {{
    width: 16px;
    height: 16px;
    border: none;
    border-radius: 0px;
    background: transparent;
    image: none;
}}
/* 播放模式主按钮：无选中圆框，常态透明，悬停柔光底，图标由 PlayModeButton 切换为 ACCENT */
QPushButton#playerModeBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 0px;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
}}
QPushButton#playerModeBtn:hover {{ background: {ACCENT_SOFT}; border-color: {GLASS_LINE}; }}
QPushButton#playerModeBtn:pressed {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#playerModeBtn:disabled {{ background: transparent; border-color: transparent; }}
QFrame#playModePopup {{ background: transparent; border: none; }}
/* 卡片背景由 PlayModePopup 自绘：应用内背景取样模糊 + 半透明染色 + 描边；QSS 不再填实色 */
QFrame#playModePopupCard {{
    background: transparent;
    border: none;
    border-radius: 14px;
}}
QFrame#playModeItem {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}}
QFrame#playModeItem[hovered="true"] {{ background: {SURFACE_ALT}; border-color: {GLASS_LINE}; }}
QFrame#playModeItem[selected="true"] {{ background: {ACCENT_SOFT}; border-color: {GLASS_LINE}; }}
"""

