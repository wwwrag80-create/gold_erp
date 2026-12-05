# -*- coding: utf-8 -*-
"""يصنع أصول شعار البرنامج من ناتج render.cjs (Pillow):

  assets/logo.png        شعار البرنامج (ذهبيٌّ شفاف 512)
  assets/logo_gold.png   الشعار للبوابة والتتبّع ثلاثي الأبعاد (600)
  assets/logo.ico        أيقونة التطبيق: 16–32 مبسّطة · 48–256 كاملة
  assets/brand/*         النسخ الأصلية (SVG/PNG) لمن يحتاجها
"""
import shutil
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE / "build"
A = ROOT / "assets"


def _crop_square(im, margin=0.02):
    """يقصّ الفراغ الشفاف حول الشعار ويبقيه مربّعاً بهامشٍ صغير."""
    box = im.getbbox()
    w, h = box[2] - box[0], box[3] - box[1]
    side = int(max(w, h) * (1 + 2 * margin))
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.alpha_composite(im.crop((cx - side // 2, cy - side // 2,
                                 cx - side // 2 + side, cy - side // 2 + side)))
    return out


def main():
    gold = _crop_square(Image.open(OUT / "emblem_gold.png").convert("RGBA"))
    gold.resize((512, 512), Image.LANCZOS).save(A / "logo.png", optimize=True)
    gold.resize((600, 600), Image.LANCZOS).save(A / "logo_gold.png", optimize=True)
    tile = Image.open(OUT / "icon_tile.png").convert("RGBA")
    small = Image.open(OUT / "icon_small.png").convert("RGBA")
    frames = [small.resize((s, s), Image.LANCZOS) for s in (16, 24, 32)] + \
             [tile.resize((s, s), Image.LANCZOS) for s in (48, 64, 128, 256)]
    big = frames[-1]
    big.save(A / "logo.ico", format="ICO",
             sizes=[f.size for f in frames], append_images=frames[:-1])
    b = A / "brand"
    b.mkdir(exist_ok=True)
    for n in ("emblem_gold.svg", "emblem_mono.svg", "icon_tile.svg"):
        shutil.copy(OUT / n, b / n)
    tile.resize((512, 512), Image.LANCZOS).save(b / "icon_512.png", optimize=True)
    Image.open(OUT / "emblem_mono.png").convert("RGBA").resize(
        (512, 512), Image.LANCZOS).save(b / "emblem_mono.png", optimize=True)
    for p in (A / "logo.png", A / "logo_gold.png", A / "logo.ico"):
        print("  ✔", p.relative_to(ROOT), f"{p.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
