"""生成 PyInstaller 启动画面底图（1140x720，进度光条动画由 splash 的 Tcl 脚本绘制）。"""
from __future__ import annotations

import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "splash.png"


def font(path: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size=size, index=index)


def main() -> None:
    W, H = 1140, 720
    base = Image.new("RGB", (W, H), "#f6f8fb")
    px = base.load()
    for y in range(H):
        t = y / (H - 1)
        # 顶部更亮，底部带一点冷灰蓝，接近浅色 Apple 风格
        r = int(252 + (238 - 252) * t)
        g = int(253 + (243 - 253) * t)
        b = int(255 + (249 - 255) * t)
        for x in range(W):
            px[x, y] = (r, g, b)

    # 图标后方柔和光晕
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((570 - 250, 238 - 200, 570 + 250, 238 + 200), fill=(208, 229, 255, 150))
    glow = glow.filter(ImageFilter.GaussianBlur(95))
    base = Image.alpha_composite(base.convert("RGBA"), glow).convert("RGB")

    draw = ImageDraw.Draw(base)
    # 极细边缘描边
    draw.rectangle((0, 0, W - 1, H - 1), outline="#dce3ee", width=2)

    icon_path = ROOT / "build" / "icon.png"
    if not icon_path.exists():
        icon_path = ROOT / "packaging" / "MusicSorter.ico"
    icon = Image.open(icon_path).convert("RGBA").resize((184, 184), Image.LANCZOS)
    # 轻微投影
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    ix, iy = (W - 184) // 2, 136
    sd.rounded_rectangle((ix + 6, iy + 14, ix + 178, iy + 186), radius=44, fill=(20, 60, 120, 62))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    base = Image.alpha_composite(base.convert("RGBA"), shadow).convert("RGB")
    base.paste(icon, (ix, iy), icon)

    draw = ImageDraw.Draw(base)
    title_font = font("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 50)
    sub_font = font("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 26, index=2)

    title = "MusicSorter"
    tb = draw.textbbox((0, 0), title, font=title_font)
    tw = tb[2] - tb[0]
    draw.text(((W - tw) / 2, 352), title, font=title_font, fill="#1d1d1f")

    sub = "正在准备歌单工作台"
    sb = draw.textbbox((0, 0), sub, font=sub_font)
    sw = sb[2] - sb[0]
    draw.text(((W - sw) / 2, 428), sub, font=sub_font, fill="#6e6e73")

    base.save(OUT, format="PNG", optimize=True)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes) {W}x{H}")


if __name__ == "__main__":
    sys.exit(main())
