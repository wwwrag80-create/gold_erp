"""مشهد شاشة الدخول الفاتح (5.12.148): سبائك وأطقمٌ على أرضٍ عاجية.

    python gate.py <ملف.png> <الدقّة> [النسبة]     # 100 = 1920×1080

الأشياء بظلالها على خلفيةٍ شفافة، ثم `pack_gate.py` يضعها على الأرضية."""
import os
import sys
out, sm = sys.argv[1], int(sys.argv[2])
pct = int(sys.argv[3]) if len(sys.argv) > 3 else 100
sys.argv = ['jewel.py', 'gate', out, str(sm)]
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'jewel.py')).read()
exec(src[:src.index("if mode=='sale':")])        # الموادّ والأساور والخواتم
s.render.resolution_x, s.render.resolution_y = 1920, 1080
s.render.resolution_percentage = pct
g = metal('g', GOLD[24], .16, .10, 5)
g2 = metal('g2', GOLD[24], .22, .16, 7)
tm = metal('t', tuple(c * .13 for c in GOLD[24]), .45)
face = [('24K', .50, -.52, 0), ('999.9', .24, .55, .13),
        ('FINE GOLD', .115, .55, -.17)]
for m, x, y, z, r in ((g, -1.45, .55, 0, 5), (g2, 1.30, .70, 0, -5),
                      (g, -.05, .62, .5, 2), (g2, .15, -.95, 0, -10)):
    q = ingot(m, face, tm)
    q.location, q.rotation_euler = (x, y, z), (0, 0, math.radians(r))
bangle((-2.35, -1.05, .10), (3, 2, 0), .74)
bangle((-2.28, -1.10, .29), (-4, 3, 0), .74)
bangle((-2.38, -1.08, .47), (5, -4, 0), .74)
ring((2.15, -1.10, .56), (-16, 0, 26), D, .50, .062, .23)
ring((-1.02, -1.75, .13), (82, 0, -38), D, .42, .052, .17)
chain([(1.55, -1.75, 0), (2.2, -2.05, 0), (3.1, -1.75, 0), (3.45, -.95, 0),
       (3.0, -.35, 0), (3.55, .15, 0)])
brilliant((1.45, -1.80, .13), .19, EM)
torus((1.45, -1.80, .12), (0, 0, 0), .205, .032)
for i in range(16):
    a = i * math.pi / 8
    brilliant((1.45 + .275 * math.cos(a), -1.80 + .275 * math.sin(a), .10),
              .045, D)
torus((1.45, -1.80, .07), (0, 0, 0), .275, .037)
bpy.ops.mesh.primitive_plane_add(size=60)
bpy.context.object.is_shadow_catcher = True
studio(s, .62)
area((-4.5, -2.5, 5.2), (0, 0, 0), 1.7, 230, (1, .97, .90), 3.2)
area((5.2, -.6, 3.4), (.5, 0, .2), .7, 120, (1, .92, .78), 4.5)
area((0, 5.2, 3.8), (0, 0, .4), 6, 210, (1, .98, .94), .7)
area((0, -7, 1.1), (0, 0, .3), 6, 60, (1, .93, .80), .30)
area((-1.2, .4, 6.4), (0, 0, 0), 3.8, 110, (1, .97, .92), .55)
area((1.6, -3.6, 5.6), (.4, -.5, .3), .35, 34, (1, .96, .9))
c = cam((-.6, -10.2, 6.3), (.25, -.3, .30), 31.5)
c.data.shift_x, c.data.shift_y = .212, .048       # الذهب يساراً، واليمين للحقول
render(out)
