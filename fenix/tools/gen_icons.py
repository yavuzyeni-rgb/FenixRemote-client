#!/usr/bin/env python3
"""FenixRemote ikon setini tek kaynaktan üretir.

Kaynak: fenix/brand/phoenix-mask.png (Anka kuşu, şeffaf zemin, yüksek çözünürlük)
         fenix/brand/phoenix-mark.svg (aynı şeklin vektörü, potrace)
Renkler: FenixLog marka kırmızısı #780004 / #a30a10

Kullanım (repo kökünden):  python3 fenix/tools/gen_icons.py
Gerekli: Pillow; macOS'ta .icns için iconutil.
"""
from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
BRAND = ROOT / "fenix" / "brand"
RED_DARK = (0x78, 0x00, 0x04)
RED_LIGHT = (0xA3, 0x0A, 0x10)
WHITE = (255, 255, 255)

MASK = Image.open(BRAND / "phoenix-mask.png").split()[3]


def glyph(size: int, color, box: float) -> Image.Image:
    """Şeffaf kare üzerinde ortalanmış Anka; box = kuşun kareye oranı."""
    target = int(size * box)
    m = MASK.copy()
    m.thumbnail((target, target), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), color + (0,))
    layer = Image.new("RGBA", m.size, color + (255,))
    layer.putalpha(m)
    out.alpha_composite(layer, ((size - m.size[0]) // 2, (size - m.size[1]) // 2))
    return out


def gradient(size: int) -> Image.Image:
    """Sol üstten (açık kırmızı) sağ alta (koyu kırmızı) çapraz geçiş."""
    g = Image.new("RGBA", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(RED_LIGHT[i] + (RED_DARK[i] - RED_LIGHT[i]) * t) for i in range(3)) + (255,)
    return g


def app_icon(size: int, *, inset: float = 0.0, radius: float = 0.2235, bird: float = 0.64) -> Image.Image:
    """Kırmızı yuvarlatılmış kare + beyaz Anka. inset: kenar boşluğu oranı (macOS ızgarası için)."""
    S = size * 4  # süper örnekleme
    pad = int(S * inset)
    inner = S - 2 * pad
    bg = gradient(256).resize((inner, inner), Image.BICUBIC)
    if radius > 0:
        mask = Image.new("L", (inner, inner), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, inner - 1, inner - 1), int(inner * radius), fill=255)
        bg.putalpha(mask)
    bg.alpha_composite(glyph(inner, WHITE, bird))
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.alpha_composite(bg, (pad, pad))
    return out.resize((size, size), Image.LANCZOS)


def save(img: Image.Image, rel: str, *, opaque: bool = False):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if opaque:
        img = img.convert("RGB")
    img.save(p)
    print("  ", rel, img.size)


def save_ico(img: Image.Image, rel: str, sizes):
    p = ROOT / rel
    img.save(p, format="ICO", sizes=[(s, s) for s in sizes])
    print("  ", rel, sizes)


def icon_svg() -> str:
    """flutter/assets/icon.svg: arayüzde kullanılan vektör logo (kırmızı kare + beyaz Anka)."""
    src = (BRAND / "phoenix-mark.svg").read_text()
    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', src)
    w, h = float(vb.group(1)), float(vb.group(2))
    g = re.search(r"(<g transform=.*</g>)", src, re.S).group(1)
    g = re.sub(r'fill="#[0-9a-fA-F]+"', 'fill="#ffffff"', g)
    side = 1024
    scale = side * 0.64 / max(w, h)
    tx, ty = (side - w * scale) / 2, (side - h * scale) / 2
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">'
        '<defs><linearGradient id="r" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#a30a10"/><stop offset="1" stop-color="#780004"/>'
        "</linearGradient></defs>"
        '<rect width="1024" height="1024" rx="229" fill="url(#r)"/>'
        f'<g transform="translate({tx:.2f},{ty:.2f}) scale({scale:.5f})">{g}</g></svg>\n'
    )


def main():
    print("Masaüstü (res/):")
    master = app_icon(1024)
    save(master, "res/icon.png")
    for s, name in [(32, "32x32"), (64, "64x64"), (128, "128x128"), (256, "128x128@2x")]:
        save(app_icon(s), f"res/{name}.png")
    save_ico(master, "res/icon.ico", [16, 24, 32, 48, 64, 128, 256])
    save_ico(glyph(256, RED_DARK, 0.92), "res/tray-icon.ico", [16, 24, 32])
    # macOS: Apple ızgarası (824/1024 içerik), menü çubuğu şablon ikonu (siyah)
    mac = app_icon(1024, inset=100 / 1024, radius=0.2237)
    save(mac, "res/mac-icon.png")
    save(glyph(60, (0, 0, 0), 0.92), "res/mac-tray-dark-x2.png")
    save(glyph(48, (0, 0, 0), 0.92), "res/mac-tray-light-x2.png")

    print("macOS AppIcon.icns:")
    if shutil.which("iconutil"):
        with tempfile.TemporaryDirectory() as td:
            iset = pathlib.Path(td) / "AppIcon.iconset"
            iset.mkdir()
            for s in (16, 32, 128, 256, 512):
                mac.resize((s, s), Image.LANCZOS).save(iset / f"icon_{s}x{s}.png")
                mac.resize((s * 2, s * 2), Image.LANCZOS).save(iset / f"icon_{s}x{s}@2x.png")
            subprocess.run(["iconutil", "-c", "icns", str(iset), "-o",
                            str(ROOT / "flutter/macos/Runner/AppIcon.icns")], check=True)
            print("   flutter/macos/Runner/AppIcon.icns")
    else:
        print("   iconutil yok, atlandı")

    print("Windows:")
    save_ico(master, "flutter/windows/runner/resources/app_icon.ico", [16, 24, 32, 48, 64, 128, 256])

    print("iOS (köşeler sistem tarafından yuvarlanır, saydamlık yok):")
    ios_master = app_icon(1024, radius=0)
    iosdir = "flutter/ios/Runner/Assets.xcassets/AppIcon.appiconset"
    for f in sorted((ROOT / iosdir).glob("Icon-App-*.png")):
        px = Image.open(f).size[0]
        save(ios_master.resize((px, px), Image.LANCZOS), f"{iosdir}/{f.name}", opaque=True)

    print("Android:")
    for d in sorted((ROOT / "flutter/android/app/src/main/res").glob("mipmap-*dpi")):
        rel = d.relative_to(ROOT)
        n = Image.open(d / "ic_launcher.png").size[0]
        save(app_icon(n), f"{rel}/ic_launcher.png")
        round_icon = app_icon(n, radius=0.5)
        save(round_icon, f"{rel}/ic_launcher_round.png")
        fg = Image.open(d / "ic_launcher_foreground.png").size[0]
        save(glyph(fg, WHITE, 0.50), f"{rel}/ic_launcher_foreground.png")  # 108dp içinde 72dp güvenli alan
        st = Image.open(d / "ic_stat_logo.png").size[0]
        save(glyph(st, WHITE, 0.90), f"{rel}/ic_stat_logo.png")

    print("Flutter arayüz logosu:")
    (ROOT / "flutter/assets/icon.svg").write_text(icon_svg())
    print("   flutter/assets/icon.svg")


if __name__ == "__main__":
    main()
