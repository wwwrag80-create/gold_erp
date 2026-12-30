"""رخام اللوحات (5.12.146) — رسمٌ حسابي بعروقٍ طبيعية.

    python3 stone.py dark|light <ملف.png>      (يلزمه numpy وPillow)

`dark`: عروقٌ ذهبية وغيومٌ على خلفيةٍ شفافة تُرسم فوق لون اللوحة أيّاً كان؛
`light`: رخامٌ عاجي بعروقٍ ذهبية باهتة لحاويات الذهب والنقد والإدخال.
"""
import sys

import numpy as np
from PIL import Image

W, H = 2400, 720
rng = np.random.default_rng(11)


def noise(fx, fy, seed):
    """ضجيجٌ ناعم بخطوةٍ تكعيبية."""
    r = np.random.default_rng(seed)
    gx, gy = int(fx) + 3, int(fy) + 3
    g = r.random((gy, gx))
    x = np.linspace(0, fx, W)
    y = np.linspace(0, fy, H)
    xi, yi = x.astype(int), y.astype(int)
    xf, yf = x - xi, y - yi
    xf, yf = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a = g[np.ix_(yi, xi)] * (1 - xf) + g[np.ix_(yi, xi + 1)] * xf
    b = g[np.ix_(yi + 1, xi)] * (1 - xf) + g[np.ix_(yi + 1, xi + 1)] * xf
    return a * (1 - yf)[:, None] + b * yf[:, None]


def fbm(f, seed, octs=6, asp=W / H):
    out, amp, tot = 0, 1.0, 0
    for o in range(octs):
        out = out + amp * noise(f * asp * 2 ** o, f * 2 ** o, seed + o * 17)
        tot += amp
        amp *= .5
    return out / tot


X, Y = np.meshgrid(np.linspace(0, W / H, W), np.linspace(0, 1, H))


def veins(ang, freq, warp, seed, thin):
    """خطوطٌ مائلة يلويها الضجيج — سمكُ العرق يتغيّر على طوله."""
    a = np.deg2rad(ang)
    t = (X * np.sin(a) + Y * np.cos(a)) * freq
    t = t + warp * (fbm(1.3, seed) - .5) * 2 + .22 * (fbm(6, seed + 5) - .5)
    d = np.abs((t % 1) - .5) * 2
    w = thin * (.25 + 1.6 * fbm(2.2, seed + 9) ** 2)
    keep = np.clip((fbm(1.1, seed + 13) - .40) * 5, 0, 1)
    return np.exp(-(d / w) ** 1.25) * keep


v1 = veins(38, 1.15, 1.25, 3, .022)
v2 = veins(-24, 1.7, 1.5, 41, .018) * .70
v3 = np.maximum(veins(62, 3.2, 1.9, 77, .016) * .50,
                veins(31, 4.4, 2.3, 119, .014) * .38)
halo = veins(38, 1.15, 1.25, 3, .13) * .07
cloud = fbm(1.6, 200, 7)
cloud = (cloud - cloud.min()) / (cloud.max() - cloud.min())
grain_ = rng.random((H, W))
fleck = np.where(grain_ > .9994, 1.0, 0.0)
fleck = np.maximum.reduce([np.roll(fleck, s, a) * k for s, a, k in (
    (0, 0, 1.0), (1, 0, .55), (1, 1, .55))])
v = np.clip(v1 + v2 + v3, 0, 1)

if sys.argv[1] == "dark":
    gold = np.clip(v * .92 + halo + fleck * .5, 0, 1)
    # الغيوم: أفتح أو أغمق من لون اللوحة بقليل
    c = (cloud - .5) * 2
    al_c = np.clip(np.abs(c) * .30, 0, .30)
    col_c = np.where(c > 0, 205, 0)
    hi = np.clip(v1 * 1.1, 0, 1)
    g_rgb = np.stack([214 + 34 * hi, 166 + 46 * hi, 78 + 62 * hi], -1)
    al_g = gold * .74
    al = al_g + al_c * (1 - al_g)
    rgb = (g_rgb * al_g[..., None]
           + col_c[..., None] * (al_c * (1 - al_g))[..., None])
    rgb = rgb / np.maximum(al, 1e-4)[..., None]
    im = np.dstack([rgb, al * 255])
    Image.fromarray(np.clip(im, 0, 255).astype("uint8"), "RGBA").save(
        sys.argv[2])
else:
    base = np.array([253, 249, 240.0])
    dk = np.array([236, 226, 206.0])
    c = np.clip((cloud - .25) * 1.1, 0, 1)[..., None]
    rgb = base * (1 - c * .55) + dk * c * .55
    gv = np.clip(v1 * .60 + v2 * .55 + v3 * .4 + halo * 1.2, 0, 1)[..., None]
    rgb = rgb * (1 - gv * .62) + np.array([190, 146, 62.0]) * gv * .62
    rgb += (grain_[..., None] - .5) * 2.0
    Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"), "RGB").save(
        sys.argv[2])
