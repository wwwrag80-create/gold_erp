"""زخرفة الفاصل في شاشة الدخول البيضاء (5.12.149): لفائفُ سلكٍ ذهبيّ بماسة.

    python rule.py <ملف.png> <الدقّة>

الخلفية شفافة (1320×110)، ثم `pack_gate.py rule` يحفظها للبرنامج."""
import os
import sys

out, sm = sys.argv[1], int(sys.argv[2])
sys.argv = ['jewel.py', 'rule', out, str(sm)]
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'jewel.py')).read()
exec(src[:src.index("if mode=='sale':")].replace("mode,out,sm=", "_m,_o,_s=")
     .replace("reset(960,400,sm)", "reset(960,400,int(_s))"))
W = 12
s.render.resolution_x, s.render.resolution_y = 1320, 110
s.render.resolution_percentage = 100
FINE = metal('fine', GOLD[24], .20)
RICH = metal('rich', GOLD[22], .15, .04, 6)


def spline(pts, n):
    """منحنى ناعمٌ يمرّ بالنقاط كلها (Catmull-Rom) — n نقطة."""
    P = [Vector((*p, 0)) if len(p) == 2 else Vector(p) for p in pts]
    P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    m, res = len(P) - 3, []
    for k in range(n):
        x = k / (n - 1) * m
        i = min(int(x), m - 1)
        t = x - i
        a, b, c, d = P[i:i + 4]
        res.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d)
                         * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return res


def wire(points, r, mat, taper=(0, 0), cyclic=False):
    """سلكٌ مستدير، يرقّ عند طرفيه بقدر `taper` من طوله."""
    c = bpy.data.curves.new('w', 'CURVE')
    c.dimensions, c.bevel_depth, c.bevel_resolution = '3D', r, 4
    c.use_fill_caps = True
    sp = c.splines.new('POLY')
    n = len(points)
    sp.points.add(n - 1)
    for i, p in enumerate(points):
        t = i / (n - 1)
        k = 1.0
        if taper[0]:
            k = min(k, .12 + .88 * min(1, t / taper[0]) ** .8)
        if taper[1]:
            k = min(k, .12 + .88 * min(1, (1 - t) / taper[1]) ** .8)
        sp.points[i].co = (*p, 1)
        sp.points[i].radius = k
    sp.use_smooth = True
    o = bpy.data.objects.new('w', c)
    bpy.context.collection.objects.link(o)
    c.materials.append(mat)
    return o


def lights():
    studio(s, .80)
    k = W / 16
    area((-5 * k, 6 * k, 9 * k), (0, 0, 0), 3 * k, 620 * k * k,
         (1, .97, .90), 6 * k)
    area((6 * k, 7 * k, 6 * k), (0, 0, 0), 1.2 * k, 330 * k * k,
         (1, .93, .80), 8 * k)
    area((0, -8 * k, 5 * k), (0, 0, 0), 9 * k, 330 * k * k,
         (1, .96, .88), 1.0 * k)
    area((0, 0, 12 * k), (0, 0, 0), 7 * k, 420 * k * k, (1, .98, .94), 2.4 * k)


# لفائف متناظرة ترقّ إلى طرفيها، وفي وسطها ماسة
for sg in (-1, 1):
    def spiral(cx, cy, r0, turns, a0, dr, n=150):
        return [Vector((sg * (cx + (r0 - dr * k / n) * math.cos(
                    a0 + turns * 2 * math.pi * k / n)),
                    cy + (r0 - dr * k / n) * math.sin(
                    a0 + turns * 2 * math.pi * k / n), 0))
                for k in range(n + 1)]
    wire([Vector((sg * x, y, 0)) for x, y in
          ((p.x, p.y) for p in spline([(.42, 0), (.95, .19), (1.6, .05),
                                       (2.5, -.06), (3.9, 0),
                                       (5.85, 0)], 220))],
         .021, RICH, (0, .75))
    wire([Vector((sg * x, y, .02)) for x, y in
          ((p.x, p.y) for p in spline([(.42, 0), (.95, -.19), (1.6, -.05),
                                       (2.5, .06), (3.4, .0)], 160))],
         .017, FINE, (0, .6))
    wire(spiral(1.30, -.20, .17, 1.35, math.pi * .5, .13), .015, FINE,
         (.2, .2))
    wire(spiral(1.72, .20, .14, 1.35, -math.pi * .5, .11), .013, FINE,
         (.2, .2))
    for x, r in ((2.62, .040), (2.80, .030), (2.94, .022)):
        ball((sg * x, .0, .05), r, RICH)
brilliant((0, 0, .10), .22, D)
torus((0, 0, .08), (0, 0, 0), .245, .036, RICH)
for i in range(8):
    a = i * math.pi / 4 + math.pi / 8
    ball((.325 * math.cos(a), .325 * math.sin(a), .05), .030, RICH)
lights()
d = bpy.data.cameras.new('c')
d.type, d.ortho_scale = 'ORTHO', W
o = bpy.data.objects.new('c', d)
bpy.context.collection.objects.link(o)
o.location = (0, 0, 20)
s.camera = o
render(out)
