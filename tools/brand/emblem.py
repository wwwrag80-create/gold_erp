# -*- coding: utf-8 -*-
"""شعار البرنامج المحايد (5.12) — خاتمٌ ذهبيّ يحيط بماسةٍ مقطوعة.

البرنامج يُباع لأكثر من شركة، فلا يحمل شعار شركةٍ بعينها: هذا الشعار
للبرنامج نفسه (بوابة الدخول، أيقونة التطبيق، أيقونة الرابط حين لا شعار
للمصنع). شعار كل مصنعٍ يبقى في «هوية المصنع» ويُطبع على أوراقه.

يُولِّد SVG (أشكالٌ بسيطة تُقرأ حتى بمقاس 16 بكسل، وفتحاتٌ حقيقية بين
الأوجه — فيُتتبَّع للمجسّم ثلاثي الأبعاد كما هو):

    python tools/brand/emblem.py         # يكتب tools/brand/build/*.svg
    node tools/brand/render.cjs          # يصيّرها PNG (Chromium)
    python3.13 tools/brand/make_assets.py  # الأيقونات والصور في assets
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent / "build"
C = 512.0                       # مركز اللوحة 1024×1024

# ── الماسة (منظرٌ جانبي لقطعٍ لامع): التاج فوق الحزام والجناح تحته
GIRDLE_Y, GIRDLE_X = 486.0, 268.0          # الحزام: من 268 إلى 756
TABLE_Y, TABLE_X = 352.0, 372.0            # الطاولة: من 372 إلى 652
CULET = (C, 792.0)                         # رأس الجناح


def _diamond():
    gl, gr = GIRDLE_X, 2 * C - GIRDLE_X
    tl, tr = TABLE_X, 2 * C - TABLE_X
    return (f"M{tl},{TABLE_Y} L{tr},{TABLE_Y} L{gr},{GIRDLE_Y} "
            f"L{CULET[0]},{CULET[1]} L{gl},{GIRDLE_Y} Z")


def _facets():
    """خطوط الأوجه — تُقصّ من الماسة فتصير فتحاتٍ رفيعة: الحزام، ومتعرّجٌ
    في التاج (أوجهٌ مثلثة متعاقبة)، وخطّان في الجناح يلتقيان قرب رأسه."""
    gl, gr = GIRDLE_X, 2 * C - GIRDLE_X
    tl, tr = TABLE_X, 2 * C - TABLE_X
    z1, z2 = C - (C - tl) * 0.52, C + (C - tl) * 0.52   # رؤوس المتعرّج
    cx, cy = CULET

    def toward(x0, y0, k):
        return x0 + (cx - x0) * k, y0 + (cy - y0) * k
    return [((gl - 40, GIRDLE_Y), (gr + 40, GIRDLE_Y)),         # الحزام
            ((tl, TABLE_Y), (z1, GIRDLE_Y)), ((z1, GIRDLE_Y), (C, TABLE_Y)),
            ((C, TABLE_Y), (z2, GIRDLE_Y)), ((z2, GIRDLE_Y), (tr, TABLE_Y)),
            ((z1, GIRDLE_Y), toward(z1, GIRDLE_Y, 0.70)),
            ((z2, GIRDLE_Y), toward(z2, GIRDLE_Y, 0.70))]


def _sparkle(x, y, r, k=0.22):
    """بريقٌ رباعيّ الأطراف."""
    w = r * k
    pts = [(x, y - r), (x + w, y - w), (x + r, y), (x + w, y + w),
           (x, y + r), (x - w, y + w), (x - r, y), (x - w, y - w)]
    return "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + " Z"


def svg(fill="url(#g)", simple=False, bg=None, pad=0.0, gap=17.0):
    """SVG الشعار.

    simple: للأيقونات الصغيرة — بلا الحلقة الداخلية الرفيعة ولا البريق،
            وفتحاتٌ أعرض.
    bg:     لونُ بلاطةٍ مستديرة الأركان خلفه (أيقونة التطبيق).
    """
    ring_o, ring_i = 478.0, 426.0
    inner_o, inner_i = 404.0, 394.0
    if simple:
        gap = 30.0
        ring_o, ring_i = 486.0, 404.0
    s = 1.0 - pad
    defs = (
        '<linearGradient id="g" x1="0.15" y1="0.05" x2="0.85" y2="0.95">'
        '<stop offset="0" stop-color="#FFF1B8"/>'
        '<stop offset="0.28" stop-color="#E9C766"/>'
        '<stop offset="0.55" stop-color="#C99A2E"/>'
        '<stop offset="0.78" stop-color="#E6C25A"/>'
        '<stop offset="1" stop-color="#8E6A17"/></linearGradient>'
        '<linearGradient id="bgg" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#2A2219"/>'
        '<stop offset="1" stop-color="#120E0A"/></linearGradient>'
        '<mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="1024" height="1024">'
        '<rect width="1024" height="1024" fill="black"/>'
        f'<path d="{_diamond()}" fill="white"/>'
        + "".join(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" '
                  f'y2="{b[1]:.1f}" stroke="black" stroke-width="{gap}" '
                  'stroke-linecap="round"/>' for a, b in _facets())
        + '</mask>')
    body = []
    if bg:
        body.append('<rect x="0" y="0" width="1024" height="1024" rx="210" '
                    f'fill="{bg}"/>')
    g = [f'<path fill-rule="evenodd" fill="{fill}" d="'
         f'M{C},{C - ring_o} a{ring_o},{ring_o} 0 1,0 0.01,0 Z '
         f'M{C},{C - ring_i} a{ring_i},{ring_i} 0 1,0 0.01,0 Z"/>']
    if not simple:
        g.append(f'<path fill-rule="evenodd" fill="{fill}" d="'
                 f'M{C},{C - inner_o} a{inner_o},{inner_o} 0 1,0 0.01,0 Z '
                 f'M{C},{C - inner_i} a{inner_i},{inner_i} 0 1,0 0.01,0 Z"/>')
        g.append(f'<path fill="{fill}" d="{_sparkle(728, 300, 64)}"/>')
        g.append(f'<path fill="{fill}" d="{_sparkle(300, 724, 34)}"/>')
    g.append(f'<rect width="1024" height="1024" fill="{fill}" mask="url(#m)"/>')
    tr = f' transform="translate({C * (1 - s)},{C * (1 - s)}) scale({s})"'
    body.append(f'<g{tr}>' + "".join(g) + '</g>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="1024" '
            'height="1024" viewBox="0 0 1024 1024"><defs>' + defs
            + '</defs>' + "".join(body) + '</svg>')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "emblem_gold.svg": svg(),                              # البوابة والشعار
        "emblem_flat.svg": svg(fill="#D4AF37"),                # التتبّع ثلاثي الأبعاد
        "emblem_mono.svg": svg(fill="#000000"),                # للطباعة الأحادية
        "icon_tile.svg": svg(bg="url(#bgg)", pad=0.20),        # أيقونة التطبيق
        "icon_small.svg": svg(bg="url(#bgg)", pad=0.14, simple=True),  # 16–32
    }
    for n, t in files.items():
        (OUT / n).write_text(t, encoding="utf-8")
        print("  ✔", n)


if __name__ == "__main__":
    main()
