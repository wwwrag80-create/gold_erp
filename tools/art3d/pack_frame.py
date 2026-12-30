"""من مجلد الرسم إلى `assets/art/frame`: قصُّ ما خارج الحافة، ورفعُ السطوع.

    python3 pack_frame.py <مجلد الرسم>          (يلزمه numpy وPillow)

الإطار يُصغَّر سبع مرات على الشاشة فتغمق أخاديده في المتوسّط: يُرفع سطوعه
هنا فيبقى ذهباً.
"""
import pathlib
import sys

import numpy as np
from PIL import Image

src = pathlib.Path(sys.argv[1])
out = pathlib.Path(__file__).resolve().parents[2] / "assets/art/frame"
out.mkdir(parents=True, exist_ok=True)


def outside(n, r):
    """قناع المستطيل المدوّر الخارجي (1 داخله) بحافةٍ ناعمة."""
    y, x = np.mgrid[0:n, 0:n] + .5
    dx = np.maximum(np.maximum(r - x, x - (n - r)), 0)
    dy = np.maximum(np.maximum(r - y, y - (n - r)), 0)
    return np.clip(r - np.hypot(dx, dy) + .5, 0, 1)


for name in ("bead", "thin", "orn"):
    a = np.asarray(Image.open(src / f"{name}.png").convert("RGBA")) / 255.0
    rgb, al = a[..., :3], a[..., 3]
    n = a.shape[0]
    k = .74 if name != "orn" else .86
    lit = rgb ** k * (1.12 if name != "orn" else 1.05)
    g = lit.mean(-1, keepdims=True)
    lit = np.clip(g + (lit - g) * 1.10, 0, 1)
    al = al * outside(n, 1.62 * n / 12.0)
    im = Image.fromarray((np.dstack([lit, al]) * 255 + .5).astype("uint8"),
                         "RGBA")
    im.save(out / f"{name}.webp", quality=92, method=6, alpha_quality=100)
    if name == "thin":
        # لما ترسمه ورقة التنسيق (`border-image`): الوحدة 5 بكسل، والقصّ 9 —
        # بأرضيته الداكنة في الصورة نفسها، فأركانه مدوّرةٌ نظيفة
        y = np.linspace(0, 1, n)[:, None, None]
        top, bot = (np.array(c) / 255.0 for c in ((62, 47, 15), (19, 14, 6)))
        body = np.dstack([np.broadcast_to(top + (bot - top) * y, (n, n, 3)),
                          outside(n, 1.62 * n / 12.0)])
        chip = Image.fromarray((body * 255 + .5).astype("uint8"), "RGBA")
        chip.alpha_composite(im)
        chip.resize((60, 60), Image.LANCZOS).save(out / "chip.png")
for name in ("stone", "marble"):
    im = Image.open(src / f"{name}.png")
    im.save(out / f"{name}.webp", quality=93 if name == "marble" else 82,
            method=6, alpha_quality=90)
for p in sorted(out.iterdir()):
    print(p.name, p.stat().st_size)
