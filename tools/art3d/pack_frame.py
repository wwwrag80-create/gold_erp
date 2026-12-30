"""من مجلد الرسم إلى `assets/art/frame`: زخرفة الأركان، والرخامان.

    python3 pack_frame.py <مجلد الرسم>          (يلزمه numpy وPillow)

* `orn.webp`: أربعة مربّعات، كلُّ ركنٍ في ربعه مقصوصاً على حدّ نقشه —
  ويُرفع سطوعه، فالنقش يُصغَّر كثيراً على الشاشة فتغمق أخاديده في المتوسّط.
* `chip.png`: لوحةٌ داكنة صغيرة بأركانها لما ترسمه ورقة التنسيق
  (`border-image`): 90 بكسلاً، وضلع القصّ 30.
* `mould.webp` (5.12.148): برواز الواجهة 12×12 وحدة، والوحدة عرضه (48 بكسلاً).
* `rod.webp`: فاصل أعمدة الجدول، و`crest.webp`: تاج أعلى النافذة.
"""
import pathlib
import sys

import numpy as np
from PIL import Image

src = pathlib.Path(sys.argv[1])
out = pathlib.Path(__file__).resolve().parents[2] / "assets/art/frame"
out.mkdir(parents=True, exist_ok=True)

a = np.asarray(Image.open(src / "orn.png").convert("RGBA")) / 255.0
lit = a[..., :3] ** .80 * 1.08
g = lit.mean(-1, keepdims=True)
lit = np.clip(g + (lit - g) * 1.10, 0, 1)
im = Image.fromarray((np.dstack([lit, a[..., 3]]) * 255 + .5).astype("uint8"),
                     "RGBA")
n = im.width
ys, xs = np.where(a[: n // 2, : n // 2, 3] > .3)
lo = int(min(xs.min(), ys.min()))
m = int(max(xs.max(), ys.max())) - lo + 1        # ضلع النقش، من حافته
orn = Image.new("RGBA", (2 * m, 2 * m))
for fx in (0, 1):
    for fy in (0, 1):
        x, y = (n - lo - m if fx else lo), (n - lo - m if fy else lo)
        orn.paste(im.crop((x, y, x + m, y + m)), (fx * m, fy * m))
orn.save(out / "orn.webp", quality=94, method=6, alpha_quality=100)

N, K, R, B = 90, 30, 10, 5                       # اللوحة · القصّ · تدويرها · البعد
y, x = np.mgrid[0:N, 0:N] + .5
dx = np.maximum(np.maximum(R - x, x - (N - R)), 0)
dy = np.maximum(np.maximum(R - y, y - (N - R)), 0)
mask = np.clip(R - np.hypot(dx, dy) + .5, 0, 1)
top, bot = (np.array(c) / 255.0 for c in ((62, 47, 15), (19, 14, 6)))
body = np.dstack([np.broadcast_to(top + (bot - top) * (y / N)[..., None],
                                  (N, N, 3)), mask])
chip = Image.fromarray((body * 255 + .5).astype("uint8"), "RGBA")
k = K - B
for fx in (0, 1):
    for fy in (0, 1):
        c = orn.crop((fx * m, fy * m, fx * m + m, fy * m + m)).resize(
            (k, k), Image.LANCZOS)
        chip.alpha_composite(c, (N - K if fx else B, N - K if fy else B))
chip.save(out / "chip.png")
for name in ("stone", "marble"):
    Image.open(src / f"{name}.png").save(
        out / f"{name}.webp", quality=93 if name == "marble" else 82,
        method=6, alpha_quality=90)


def tone(im, up=.92, gain=1.0, sat=1.06):
    q = np.asarray(im.convert("RGBA")) / 255.0
    c = q[..., :3] ** up * gain
    m_ = c.mean(-1, keepdims=True)
    c = np.clip(m_ + (c - m_) * sat, 0, 1)
    return Image.fromarray((np.dstack([c, q[..., 3]]) * 255 + .5)
                           .astype("uint8"), "RGBA")


# البرواز: الخشب يُغمَّق (كالرخام الأسود) والذهب يُرفع — كلٌّ بحسب لونه
q = np.asarray(Image.open(src / "mould.png").convert("RGBA")) / 255.0
c = q[..., :3]
gold = np.clip((c[..., 0] - c[..., 2] - .16) / .18, 0, 1)[..., None]
c = (c ** 1.25 * .80) * (1 - gold) + np.clip(c ** .84 * 1.07, 0, 1) * gold
mould = Image.fromarray((np.dstack([c, q[..., 3]]) * 255 + .5).astype("uint8"),
                        "RGBA")
U = mould.width // 12                            # داخله شفّاف تماماً
hole = np.asarray(mould).copy()
hole[U:-U, U:-U] = 0
Image.fromarray(hole, "RGBA").save(out / "mould.webp", quality=95, method=6,
                                   alpha_quality=100)
parts = Image.open(src / "parts.png")
tone(parts.crop((32, 16, 96, 752))).save(
    out / "rod.webp", quality=94, method=6, alpha_quality=100)
tone(parts.crop((152, 304, 702, 432))).save(
    out / "crest.webp", quality=94, method=6, alpha_quality=100)
for p in sorted(out.iterdir()):
    print(p.name, p.stat().st_size)
