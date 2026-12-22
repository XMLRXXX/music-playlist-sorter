# -*- mode: python ; coding: utf-8 -*-
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = SPECPATH
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


def _collect(package: str):
    try:
        return collect_all(package)
    except Exception as exc:  # 某些依赖在不同平台结构不同，缺省时仍允许继续分析
        print(f"[MusicSorter.spec] collect_all({package}) skipped: {exc}")
        return ([], [], [])


datas = []
binaries = []
hiddenimports = []

for pkg in ("music_sorter", "qqmusic_api", "niquests"):
    d, b, h = _collect(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += [
    "cryptography",
    "segno",
    "pydantic",
    "pydantic_core",
    "requests",
    "urllib3",
    "certifi",
    "charset_normalizer",
    "idna",
    "PySide6.QtMultimedia",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtPositioning",
]

a = Analysis(
    [os.path.join("packaging", "entry.py")],
    pathex=[SRC, ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "pytest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# 启动画面：在单文件 EXE 解压 / 加载 Qt 期间立即显示，Tcl 定时器驱动底部进度光条循环滑动。
splash = Splash(
    os.path.join(ROOT, "packaging", "splash.png"),
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    text_size=12,
    minify_script=True,
    always_on_top=False,
    center="active",
    max_img_size=(1140, 720),
)
_SPLASH_PROGRESS_ANIMATION = r"""
# 启动画面不置顶，并支持按住任意位置拖动窗口。
set _pyi_drag_px 0
set _pyi_drag_py 0
set _pyi_win_x 0
set _pyi_win_y 0
proc _pyi_drag_start {x y} {
    global _pyi_drag_px _pyi_drag_py _pyi_win_x _pyi_win_y
    set _pyi_drag_px $x
    set _pyi_drag_py $y
    set _pyi_win_x [winfo rootx .]
    set _pyi_win_y [winfo rooty .]
}
proc _pyi_drag_move {x y} {
    global _pyi_drag_px _pyi_drag_py _pyi_win_x _pyi_win_y
    set nx [expr {$_pyi_win_x + $x - $_pyi_drag_px}]
    set ny [expr {$_pyi_win_y + $y - $_pyi_drag_py}]
    wm geometry . +${nx}+${ny}
}
bind .root.canvas <ButtonPress-1> {_pyi_drag_start %X %Y}
bind .root.canvas <B1-Motion> {_pyi_drag_move %X %Y}
bind .root <ButtonPress-1> {_pyi_drag_start %X %Y}
bind .root <B1-Motion> {_pyi_drag_move %X %Y}

set _pyi_track_left [expr {int($image_width * 0.335)}]
set _pyi_track_left [expr {int($image_width * 0.335)}]
set _pyi_track_right [expr {int($image_width * 0.665)}]
set _pyi_track_y [expr {$image_height - int($image_height * 0.145)}]
.root.canvas create line $_pyi_track_left $_pyi_track_y $_pyi_track_right $_pyi_track_y -width 7 -fill "#d7dde8" -capstyle round
set _pyi_pill_len [expr {int($image_width * 0.105)}]
set _pyi_pill [.root.canvas create line $_pyi_track_left $_pyi_track_y [expr {$_pyi_track_left + $_pyi_pill_len}] $_pyi_track_y -width 7 -fill "#0a84ff" -capstyle round]
set _pyi_anim_phase 0.0
set _pyi_anim_dir 1
proc _pyi_animate_progress {} {
    global _pyi_anim_phase _pyi_anim_dir _pyi_track_left _pyi_track_right _pyi_track_y _pyi_pill _pyi_pill_len
    set span [expr {$_pyi_track_right - $_pyi_track_left - $_pyi_pill_len}]
    if {$span < 1} { set span 1 }
    set _pyi_anim_phase [expr {$_pyi_anim_phase + 0.022 * $_pyi_anim_dir}]
    if {$_pyi_anim_phase >= 1.0} { set _pyi_anim_phase 1.0; set _pyi_anim_dir -1 }
    if {$_pyi_anim_phase <= 0.0} { set _pyi_anim_phase 0.0; set _pyi_anim_dir 1 }
    set t [expr {$_pyi_anim_phase * $_pyi_anim_phase * (3.0 - 2.0 * $_pyi_anim_phase)}]
    set x0 [expr {$_pyi_track_left + $span * $t}]
    set x1 [expr {$x0 + $_pyi_pill_len}]
    .root.canvas coords $_pyi_pill $x0 $_pyi_track_y $x1 $_pyi_track_y
    after 28 _pyi_animate_progress
}
after 28 _pyi_animate_progress
"""
splash.script = splash.script + "\n" + _SPLASH_PROGRESS_ANIMATION
# Splash 在构造时即已写出首个资源文件，这里修改 script 后需要重新打包一次资源。
splash.assemble()

manifest_file = os.path.join(ROOT, "packaging", "MusicSorter.manifest")


exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    splash,
    splash.binaries,
    [],
    name="MusicSorter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=(sys.platform != "win32"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    manifest=manifest_file if sys.platform == "win32" and os.path.exists(manifest_file) else None,
    icon=os.path.join(ROOT, "packaging", "MusicSorter.ico") if sys.platform == "win32" else None,
)