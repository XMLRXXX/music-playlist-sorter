"""生成 MusicSorter C1「MS 音轨标」全平台图标。

矢量比例由代码固定，先按 512px 母版绘制，再各端缩放导出，保证桌面、安卓与网页图标一致。
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
BASE = 512
SS = 4
W = BASE * SS


def px(v: float) -> int:
    return int(round(v * SS))


def _gradient_bg(shape: str) -> Image.Image:
    small = Image.new("RGB", (BASE, BASE))
    p = small.load()
    top = (43, 160, 255)
    bottom = (0, 82, 214)
    for y in range(BASE):
        t = y / (BASE - 1)
        tt = t * t * (3 - 2 * t)
        r = top[0] + (bottom[0] - top[0]) * tt
        g = top[1] + (bottom[1] - top[1]) * tt
        b = top[2] + (bottom[2] - top[2]) * tt
        for x in range(BASE):
            u = x / (BASE - 1)
            shine = max(0.0, 1.0 - math.hypot(u - 0.18, t - 0.12) / 0.8)
            r2 = min(255, int(r + 16 * shine))
            g2 = min(255, int(g + 22 * shine))
            b2 = min(255, int(b + 10 * shine))
            depth = max(0.0, math.hypot(u - 0.9, t - 0.95) - 0.45)
            r2 = max(0, int(r2 - 32 * depth))
            g2 = max(0, int(g2 - 42 * depth))
            b2 = max(0, int(b2 - 16 * depth))
            p[x, y] = (r2, g2, b2)
    bg = small.resize((W, W), Image.Resampling.BICUBIC).convert("RGBA")

    mask = Image.new("L", (W, W), 0)
    md = ImageDraw.Draw(mask)
    if shape == "circle":
        md.ellipse((0, 0, W - 1, W - 1), fill=255)
    elif shape == "square":
        md.rectangle((0, 0, W - 1, W - 1), fill=255)
    else:
        md.rounded_rectangle((0, 0, W - 1, W - 1), radius=px(116), fill=255)
    bg.putalpha(mask)

    if shape != "square":
        rim = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rim)
        if shape == "circle":
            rd.ellipse((px(4), px(4), W - px(4), W - px(4)), outline=(255, 255, 255, 64), width=px(3))
            rd.ellipse((px(1), px(1), W - px(1), W - px(1)), outline=(255, 255, 255, 28), width=px(1.5))
        else:
            rd.rounded_rectangle((px(4), px(4), W - px(4), W - px(4)), radius=px(113),
                                 outline=(255, 255, 255, 64), width=px(3))
            rd.rounded_rectangle((px(1), px(1), W - px(1), W - px(1)), radius=px(116),
                                 outline=(255, 255, 255, 28), width=px(1.5))
        bg = Image.alpha_composite(bg, rim)
    return bg


def _bezier(points, steps=48):
    p0, p1, p2, p3 = points
    out = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        out.append((x, y))
    return out


def _thick_polyline(draw: ImageDraw.ImageDraw, points, width, fill):
    draw.line(points, fill=fill, width=width, joint="curve")
    r = width / 2
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _glyph_layer(scale: float = 1.0) -> Image.Image:
    layer = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    white = (255, 255, 255, 255)
    sw = px(48)

    m_pts = [(px(x), px(y)) for x, y in ((99, 348), (99, 178), (166, 278), (233, 178), (233, 348))]
    _thick_polyline(draw, m_pts, sw, white)

    s_segments = [
        [(404, 210), (404, 188), (382, 174), (354, 174)],
        [(354, 174), (324, 174), (302, 190), (302, 214)],
        [(302, 214), (302, 239), (324, 250), (356, 260)],
        [(356, 260), (388, 270), (412, 284), (412, 312)],
        [(412, 312), (412, 338), (386, 351), (352, 351)],
        [(352, 351), (322, 351), (300, 338), (290, 316)],
    ]
    pts = []
    for seg in s_segments:
        pts.extend(_bezier([(px(x + 4), px(y - 2)) for x, y in seg]))
    _thick_polyline(draw, pts, sw, white)

    if abs(scale - 1.0) > 1e-4:
        new_size = max(1, int(round(W * scale)))
        small = layer.resize((new_size, new_size), Image.Resampling.LANCZOS)
        centered = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        # 视觉中心略低于几何中心，缩小时保持同一视觉重心
        off_x = (W - new_size) // 2
        off_y = (W - new_size) // 2 + px(4)
        centered.alpha_composite(small, (off_x, off_y))
        layer = centered
    return layer


def render_icon(size: int, shape: str = "squircle", glyph_scale: float = 1.0) -> Image.Image:
    bg = _gradient_bg(shape)
    glyph = _glyph_layer(glyph_scale)

    alpha = glyph.getchannel("A")
    shadow = Image.new("RGBA", (W, W), (0, 42, 112, 0))
    shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(px(7))).point(lambda v: int(v * 0.42)))
    shifted = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    shifted.alpha_composite(shadow, (0, px(5)))
    out = Image.alpha_composite(bg, shifted)
    out = Image.alpha_composite(out, glyph)
    return out.resize((size, size), Image.Resampling.LANCZOS)


def save_ico(master: Image.Image, path: Path) -> None:
    master.resize((256, 256), Image.Resampling.LANCZOS).save(
        path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def main() -> None:
    squircle_512 = render_icon(512, "squircle")
    squircle_256 = render_icon(256, "squircle")
    round_512 = render_icon(512, "circle")

    files: dict[Path, Image.Image] = {
        ROOT / "build" / "icon.png": squircle_512,
        ROOT / "src" / "music_sorter" / "resources" / "ui" / "app_icon.png": squircle_512,
        ROOT / "android" / "app" / "src" / "main" / "assets" / "www" / "icon.png": squircle_256,
        ROOT / "android" / "app" / "src" / "main" / "res" / "drawable-nodpi" / "ic_brand.png": squircle_256,
        # Android 自适应图标：满版渐变底 + 缩到安全区内的白色 MS，避免圆形/圆角遮罩裁切
        ROOT / "android" / "app" / "src" / "main" / "res" / "drawable-xxxhdpi" / "ic_launcher_foreground.png":
            render_icon(432, "square", glyph_scale=0.81),
    }
    mipmap_sizes = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for density, size in mipmap_sizes.items():
        base = ROOT / "android" / "app" / "src" / "main" / "res" / f"mipmap-{density}"
        files[base / "ic_launcher.png"] = render_icon(size, "squircle")
        files[base / "ic_launcher_round.png"] = round_512.resize((size, size), Image.Resampling.LANCZOS)

    for path, image in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, "PNG", optimize=True)
        print("wrote", path.relative_to(ROOT), image.size)

    ico_path = ROOT / "packaging" / "MusicSorter.ico"
    save_ico(squircle_512, ico_path)
    print("wrote", ico_path.relative_to(ROOT))


if __name__ == "__main__":
    main()