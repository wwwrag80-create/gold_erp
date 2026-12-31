"""مشهد الدخول الفاتح: يضع الذهب على أرضٍ بيضاء ويحفظه للبرنامج.

    python3 pack_gate.py <من gate.py>.png ../../assets/gate/gold_light.jpg
    python3 pack_gate.py rule <من rule.py>.png ../../assets/gate/gold_rule.webp

(ببايثون النظام: numpy وPillow.) 5.12.149: الأرضية بيضاءُ صافية كباقي «فنية»،
والظلّ خفيفٌ بدفءٍ يسير — فلا لون إلا الذهب نفسه."""
import sys

import numpy as np
from PIL import Image

if sys.argv[1] == "rule":       # زخرفة الفاصل: ما قتم من ذهبها يُرفع
    a = np.asarray(Image.open(sys.argv[2]).convert("RGBA")).astype(np.float32)
    c = a[..., :3] / 255
    lum = (c * np.array([.3, .59, .11], np.float32)).sum(-1, keepdims=True)
    k = np.clip((.56 - lum) / .50, 0, 1) * .84
    a[..., :3] = 255 * (c * (1 - k)
                        + np.array([.87, .65, .20], np.float32) * k)
    Image.fromarray(np.rint(a).astype(np.uint8), "RGBA").save(
        sys.argv[3], "WEBP", quality=90, method=6)
    sys.exit()

src, out = sys.argv[1], sys.argv[2]
a = np.asarray(Image.open(src).convert("RGBA")).astype(np.float32) / 255.0
rgb, al = a[..., :3], a[..., 3:]
h, w = al.shape[:2]
y, x = np.mgrid[0:h, 0:w].astype(np.float32)
x, y = x / w, y / h
# الأرضية: أبيض، وأدنى الصورة أبيضُ مطفأ قليلاً، ويصفو خلف الذهب والحقول
low = np.array([247, 246, 243], np.float32) / 255
top = np.array([255, 255, 255], np.float32) / 255
k = np.clip((y - .30) / .75, 0, 1)[..., None] ** 1.4
bg = top * (1 - k) + low * k
glow = np.exp(-(((x - .27) / .34) ** 2 + ((y - .50) / .36) ** 2))[..., None]
clear = np.clip((x - .46) / .30, 0, 1)[..., None]
bg += (1 - bg) * np.clip(.55 * glow + .62 * clear, 0, 1)
# ما ليس ذهباً (الظلّ): رماديٌّ دافئ وأخفّ
shade = np.clip(1 - rgb.max(-1, keepdims=True) / .16, 0, 1) * (al < .97)
warm = np.array([120, 106, 82], np.float32) / 255
al = al * (1 - .42 * shade)
img = bg * (1 - al) + (rgb * (1 - shade) + warm * shade) * al
rng = np.random.default_rng(7)                    # رعشةٌ تمنع تدرّج الخطوط
img = img * 255 + rng.random(img.shape) - .5
Image.fromarray(np.clip(np.rint(img), 0, 255).astype(np.uint8)).save(
    out, "JPEG", quality=91, optimize=True, progressive=True, subsampling=0)
