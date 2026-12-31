"""مشهد شاشة الدخول البيضاء (5.12.149): سبائك وخواتم على أرضٍ بيضاء، والكاميرا
تتأرجح حولها بهدوء — كمشهد الدخول الأول.

    python gate.py <مجلد> <الدقّة> <عدد الإطارات> <أول> <آخر> [النسبة]

كل إطارٍ موضعٌ واحد على قوس الأرجحة من طرفه إلى طرفه، والبرنامج يعرضها ذهاباً
وإياباً ويمزج كل إطارين متجاورين — فالحركة ناعمة بعددٍ قليل. ما رُسم يُتجاوز.
الخلفية شفافة، ثم `pack_gate.py` يجمعها."""
import os
import sys
out, sm, N, F0, F1 = sys.argv[1], *(int(x) for x in sys.argv[2:6])
pct = int(sys.argv[6]) if len(sys.argv) > 6 else 100
sys.argv = ['jewel.py', 'gate', out, str(sm)]
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'jewel.py')).read()
exec(src[:src.index("if mode=='sale':")])        # الموادّ والأساور والخواتم
SWAY = math.radians(11)                          # نصف قوس الأرجحة
s.render.resolution_x, s.render.resolution_y = 1040, 540
s.render.resolution_percentage = pct
s.render.use_persistent_data = True
s.cycles.use_adaptive_sampling, s.cycles.adaptive_threshold = True, .02
s.cycles.transmission_bounces = 12
s.cycles.seed = 7


def gold(name, col, rough, cast, scratch):
    """ذهبٌ كالحقيقي: لونه المقيس، وسطحه مصبوبٌ فيه تموّجٌ خفيفٌ وخدوشٌ دقيقة."""
    m = metal(name, col, rough, cast, 3)
    nt = m.node_tree
    p, first = nt.nodes['Principled BSDF'], None
    for x in nt.nodes:
        if x.type == 'BUMP':
            first = x
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (3, 90, 40)
    t = nt.nodes.new('ShaderNodeTexNoise')
    t.inputs['Scale'].default_value, t.inputs['Detail'].default_value = 4, 3
    b = nt.nodes.new('ShaderNodeBump')
    b.inputs['Strength'].default_value = scratch
    b.inputs['Distance'].default_value = .004
    nt.links.new(tc.outputs['Object'], mp.inputs[0])
    nt.links.new(mp.outputs[0], t.inputs[0])
    nt.links.new(t.outputs['Fac'], b.inputs['Height'])
    if first:
        nt.links.new(first.outputs[0], b.inputs['Normal'])
    nt.links.new(b.outputs[0], p.inputs['Normal'])
    return m


PURE = (1.0, .63, .17)
g = gold('g', PURE, .17, .05, .10)
g2 = gold('g2', PURE, .23, .08, .16)
for m in (G, G2):                               # الأساور والخواتم مصقولة
    m.node_tree.nodes['Principled BSDF'].inputs[
        'Base Color'].default_value = (1.0, .65, .20, 1)
tm = metal('t', tuple(c * .16 for c in PURE), .42)
face = [('24K', .50, -.52, 0), ('999.9', .24, .55, .13),
        ('FINE GOLD', .115, .55, -.17)]
for m, x, y, z, r in ((g, -1.45, .55, 0, 5), (g2, 1.30, .70, 0, -5),
                      (g, -.05, .62, .5, 2), (g2, .15, -.95, 0, -10)):
    q = ingot(m, face, tm)
    q.location, q.rotation_euler = (x, y, z), (0, 0, math.radians(r))
bangle((-2.35, -1.05, .10), (3, 2, 0), .74)
bangle((-2.28, -1.10, .29), (-4, 3, 0), .74)
bangle((-2.38, -1.08, .47), (5, -4, 0), .74)
stand = ring((2.15, -1.10, .56), (-16, 0, 26), D, .50, .062, .23)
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
floor = bpy.context.object
floor.is_shadow_catcher = True
w = bpy.data.materials.new('floor')
w.use_nodes = True
w.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (
    .9, .89, .87, 1)
floor.data.materials.append(w)
studio(s, .85)
area((-4.5, -2.5, 5.2), (0, 0, 0), 2.2, 250, (1, .98, .94), 3.6)
area((5.2, -.6, 3.4), (.5, 0, .2), .8, 120, (1, .95, .86), 4.5)
area((0, 5.2, 3.8), (0, 0, .4), 6, 210, (1, .99, .97), .8)
area((0, -7, 1.1), (0, 0, .3), 6, 60, (1, .96, .90), .30)
area((-1.2, .4, 6.4), (0, 0, 0), 3.8, 120, (1, .98, .95), .6)
area((1.6, -3.6, 5.6), (.4, -.5, .3), .35, 40, (1, .97, .92))
area((-2.6, -5.0, 4.2), (0, 0, .3), .25, 24, (1, .98, .95))
AIM = Vector((.50, -.45, .40))
START = Vector((-.6, -10.2, 6.3)) - AIM
c = cam(AIM + START, AIM, 50)
c.data.dof.use_dof = True
c.data.dof.aperture_fstop = 1.1
c.data.dof.focus_distance = (START.length - .9)
os.makedirs(out, exist_ok=True)
for f in range(F0, F1 + 1):
    path = os.path.join(out, f'{f:03d}.png')
    if os.path.exists(path):
        continue
    k = 2 * f / (N - 1) - 1                       # من -1 إلى 1
    a = SWAY * k
    v = Vector((START.x * math.cos(a) - START.y * math.sin(a),
                START.x * math.sin(a) + START.y * math.cos(a),
                START.z - .35 * k * k))
    c.location = AIM + v
    c.rotation_euler = (-v).to_track_quat('-Z', 'Y').to_euler()
    stand.rotation_euler[2] = math.radians(26 + 30 * k)
    render(path)
