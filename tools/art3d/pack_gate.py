"""مشهد الدخول الفاتح: يضع الذهب على أرضٍ بيضاء ويحفظه للبرنامج.

    python3 pack_gate.py <مجلد زوايا gate.py> ../../assets/gate
    python3 pack_gate.py rule <من rule.py>.png ../../assets/gate/gold_rule.webp

(ببايثون النظام: numpy وPillow.) 5.12.149: الأرضية بيضاءُ صافية كباقي «فنية»،
والظلّ خفيفٌ بدفءٍ يسير — فلا لون إلا الذهب نفسه. والناتج اثنان: `gold_light.jpg`
(الشاشة كاملةً وفيها الزاوية الوسطى) و`gold_sway.zip` (الزوايا كلها: مستطيلُ
الذهب وحده، وحوافُّه بيضاءُ كالأرض فلا يُرى حدُّه)."""
import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = (1920, 1080)
SCALE = .78                     # مقاس الذهب على الشاشة من مقاس تصييره
AT = (203, 408)                 # موضع ركن الصورة المصيَّرة على الشاشة
CUT = (0.0, .19, .90, 1.0)      # ما يُحفظ منها: الذهب وظلّه بلا فراغٍ حوله


def rule(src, out):
    """زخرفة الفاصل: ما قتم من ذهبها يُرفع."""
    a = np.asarray(Image.open(src).convert("RGBA")).astype(np.float32)
    c = a[..., :3] / 255
    lum = (c * np.array([.3, .59, .11], np.float32)).sum(-1, keepdims=True)
    k = np.clip((.56 - lum) / .50, 0, 1) * .84
    a[..., :3] = 255 * (c * (1 - k)
                        + np.array([.87, .65, .20], np.float32) * k)
    Image.fromarray(np.rint(a).astype(np.uint8), "RGBA").save(
        out, "WEBP", quality=90, method=6)


def spread(value, known, steps):
    """يمدّ القيم المعروفة إلى جيرانها خطوةً خطوة: (القيم، بُعد كلٍّ عنها)."""
    value = value * known[..., None]
    far = np.where(known, 0, 99)
    for k in range(1, steps + 1):
        total, count = np.zeros_like(value), np.zeros(known.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0),
                       (1, 1), (1, -1), (-1, 1), (-1, -1)):
            total += np.roll(value * known[..., None], (dy, dx), (0, 1))
            count += np.roll(known, (dy, dx), (0, 1))
        new = ~known & (count > 0)
        value[new] = total[new] / count[new][:, None]
        far[new] = k
        known = known | new
    return value, far


def box(size):
    """(المقصوص من الصورة المصيَّرة، موضعه على الشاشة)."""
    w, h = size
    cut = [round(CUT[0] * w), round(CUT[1] * h),
           round(CUT[2] * w), round(CUT[3] * h)]
    return cut, [AT[0] + cut[0] * SCALE, AT[1] + cut[1] * SCALE,
                 (cut[2] - cut[0]) * SCALE, (cut[3] - cut[1]) * SCALE]


def frame(src):
    """زاويةٌ واحدة على أرضٍ بيضاء — والظلّ يتلاشى قبل الحافة تماماً.

    حوافُّ الذهب في الصورة المصيَّرة ممزوجةٌ بالسواد (فتُرى خطّاً أسود حول
    السبائك على الأبيض): لونها يُؤخذ من الذهب الذي يليها، ونسبتُها من
    شفافيتها بعد أن يُطرح منها الظلّ المجاور."""
    im = Image.open(src).convert("RGBA")
    a = np.asarray(im.crop(box(im.size)[0])).astype(np.float32) / 255
    rgb, al = a[..., :3], a[..., 3]
    h, w = al.shape
    lit = rgb.max(-1)
    solid = (al >= .985) & (lit >= .10)
    color, far = spread(rgb, solid, 3)
    shadow, _far = spread(al[..., None], (lit < .10) & (al < .985)
                          & (far > 2), 4)
    shadow = shadow[..., 0]
    edge = ~solid & (far <= 2)
    thin = ~solid & ~edge & (lit >= .10)            # سلكٌ أرفع من نقطتين
    gold = np.where(solid, 1.0, 0.0)
    gold[edge] = np.clip((al - shadow) / (1 - shadow + 1e-6), 0, 1)[edge]
    gold[thin] = al[thin]
    color[thin] = np.clip(rgb / np.maximum(al, .05)[..., None] ** .6,
                          0, 1)[thin]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32) + .5
    soft = np.clip((np.minimum(np.minimum(x, w - x), np.minimum(y, h - y))
                    - 6) / 46, 0, 1)
    dim = np.clip(shadow - .02, 0, 1) * .58 * soft * soft * (3 - 2 * soft)
    warm = np.array([120, 106, 82], np.float32) / 255
    floor = 1 - dim[..., None] * (1 - warm)
    gold = gold[..., None]
    return Image.fromarray(np.clip(np.rint(
        255 * (floor * (1 - gold) + color * gold)), 0, 255).astype(np.uint8))


def blob(src):
    f = io.BytesIO()
    frame(src).save(f, "WEBP", quality=88, method=6)
    return f.getvalue()


def main(folder, out):
    shots = sorted(Path(folder).glob("[0-9]*.png"))
    assert len(shots) % 2, "عددٌ فرديّ: للأرجحة وسط"
    mid = shots[len(shots) // 2]
    at = box(Image.open(mid).size)[1]
    bg = Image.new("RGB", SIZE, "white")
    X, Y = round(at[0]), round(at[1])
    W, H = round(at[2]), round(at[3])
    bg.paste(frame(mid).resize((W, H), Image.LANCZOS), (X, Y))
    bg.save(Path(out) / "gold_light.jpg", "JPEG", quality=92, optimize=True,
            progressive=True, subsampling=0)
    with ProcessPoolExecutor() as pool, zipfile.ZipFile(
            Path(out) / "gold_sway.zip", "w", zipfile.ZIP_STORED) as z:
        z.writestr("meta.json", json.dumps(
            {"count": len(shots), "box": [X, Y, W, H]}))
        for i, data in enumerate(pool.map(blob, shots)):
            z.writestr(f"{i:03d}.webp", data)


if __name__ == "__main__":
    rule(*sys.argv[2:4]) if sys.argv[1] == "rule" else main(*sys.argv[1:3])
