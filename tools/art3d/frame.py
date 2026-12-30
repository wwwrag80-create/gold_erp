"""إطار اللوحات الفنية (5.12.146): حليةٌ ذهبية مجسّمة تُقطَّع تسع قطع.

    python frame.py bead|thin|orn <ملف.png> <الدقة> [بكسل لكل وحدة]

الوحدة = عرض الإطار. المشهد مربّعٌ 12×12: أركانه 4×4 ووسط كل ضلعٍ 4 —
فيُكرَّر الوسط بعدد حبّاتٍ صحيح ولا تُمطّ حبّة. البرنامج يستعمل `orn` وحده.
"""
from lib3d import *  # noqa: F403

mode, out, sm = sys.argv[1], sys.argv[2], int(sys.argv[3])
PX = int(sys.argv[4]) if len(sys.argv) > 4 else 64
N, R = 12.0, 1.62                      # الضلع، ونصف قطر الركن الخارجي
s = reset(int(N * PX), int(N * PX), sm)
s.view_settings.look = 'Medium High Contrast'
G = metal('g', (.97, .55, .13), .15, .05, 14)
GD = metal('gd', (.62, .34, .08), .34, .10, 18)


def loop(x):
    """نقاط مسارٍ على بُعد `x` من الحافة الخارجية: (الموضع، الناظم)."""
    pts, r = [], R - x
    h = N / 2 - R
    for cx, cy, a0 in ((h, h, 0), (-h, h, 90), (-h, -h, 180), (h, -h, 270)):
        for i in range(33):
            a = math.radians(a0 + 90 * i / 32)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def sweep(profile, mat, angle=34):
    bm = bmesh.new()
    rows = [[bm.verts.new((x, y, z)) for x, y in loop(px)]
            for px, z in profile]
    n = len(rows[0])
    for a, b in zip(rows, rows[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new('f')
    bm.to_mesh(me)
    o = bpy.data.objects.new('f', me)
    bpy.context.collection.objects.link(o)
    me.materials.append(mat)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle))
    o.select_set(False)
    return o


def half(x0, x1, z0, h, n=14):
    """نصف أسطوانةٍ بين موضعين — بارتفاع `h` فوق `z0`."""
    m, r = (x0 + x1) / 2, (x1 - x0) / 2
    return [(m - r * math.cos(math.pi * i / n),
             z0 + h * math.sin(math.pi * i / n)) for i in range(n + 1)]


def ball(x, y, z, r, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=(x, y, z),
                                         segments=20, ring_count=12)
    o = bpy.context.object
    for f in o.data.polygons:
        f.use_smooth = True
    o.data.materials.append(mat)
    return o


def beads(x, z, r, step):
    """حبّاتٌ متساوية: 14 في وسط كل ضلع (فيتكرّر بلا فاصل)، والركن يكمّلها."""
    base = ball(0, 0, -40, r, G)
    h, rr, e = N / 2 - R, R - x, N / 2 - x
    at = []
    k = int(h / step)
    for i in range(-k, k):
        t = (i + .5) * step
        at += [(t, e), (t, -e), (e, t), (-e, t)]
    rest = h - (k - .5) * step          # من آخر حبّةٍ إلى أول القوس
    whole = 2 * rest + rr * math.pi / 2
    m = int(round(whole / step))
    for i in range(1, m):
        q = i * whole / m
        if q < rest:
            u, v = e, h - rest + q
        elif q > whole - rest:
            u, v = h - rest + whole - q, e
        else:
            a = (q - rest) / rr
            u, v = h + rr * math.cos(a), h + rr * math.sin(a)
        at += [(u, v), (-u, v), (u, -v), (-u, -v)]
    for x_, y_ in at:
        o = bpy.data.objects.new('b', base.data)
        bpy.context.collection.objects.link(o)
        o.location = (x_, y_, z)


def scroll(pts, r0, r1, mat=G):
    """غصنٌ يستدقّ على مسارٍ من نقاط."""
    c = bpy.data.curves.new('s', 'CURVE')
    c.dimensions = '3D'
    c.bevel_depth = 1.0
    c.bevel_resolution = 6
    c.use_fill_caps = True
    sp = c.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, (x, y, z) in enumerate(pts):
        sp.points[i].co = (x, y, z, 1)
        f = i / (len(pts) - 1.0)
        sp.points[i].radius = r0 + (r1 - r0) * f
    sp.use_smooth = True
    o = bpy.data.objects.new('s', c)
    bpy.context.collection.objects.link(o)
    c.materials.append(mat)
    return o


def leaf(x, y, z, a, ln, w, mat=G):
    """ورقةٌ محدّبة بضلعٍ في وسطها."""
    bm = bmesh.new()
    n, m = 18, 10
    rows = []
    for i in range(n + 1):
        f = i / n
        half_w = w * math.sin(math.pi * f ** .72) * (1 - .12 * f)
        row = []
        for j in range(m + 1):
            t = j / m * 2 - 1
            hh = .30 * w * (1 - t * t) - .16 * w * math.exp(-(t * 6) ** 2)
            row.append(bm.verts.new((ln * f, half_w * t,
                                     hh * (math.sin(math.pi * f) ** .6)
                                     if 0 < f < 1 else 0)))
        rows.append(row)
    for p, q in zip(rows, rows[1:]):
        for j in range(m):
            bm.faces.new((p[j], q[j], q[j + 1], p[j + 1]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    me = bpy.data.meshes.new('l')
    bm.to_mesh(me)
    for f in me.polygons:
        f.use_smooth = True
    o = bpy.data.objects.new('l', me)
    bpy.context.collection.objects.link(o)
    me.materials.append(mat)
    o.location, o.rotation_euler = (x, y, z), (0, 0, math.radians(a))
    return o


def spiral(cx, cy, r, a0, turns, sg, z=.14, n=60, lead=()):
    out_ = list(lead)
    for i in range(n + 1):
        f = i / n
        a = math.radians(a0) + sg * f * turns * 2 * math.pi
        q = r * (1 - .80 * f)
        out_.append((cx + q * math.cos(a), cy + q * math.sin(a),
                     z + .05 * f))
    return out_


def ornament():
    """ركنٌ واحد (الأيمن الأعلى) ثم يُعاد مرآةً في الثلاثة."""
    before = set(bpy.data.objects)
    # محلياً: الركن (0،0) والضلعان إلى الموجب — ثم يُقلب إلى مكانه
    for sw in (False, True):
        def P(q):
            return [(y, x, z) if sw else (x, y, z) for x, y, z in q]
        sg = 1
        lead = [(.62 + .055 * i, .42 - .10 * math.sin(i / 14 * math.pi),
                 .12) for i in range(15)]
        scroll(P(spiral(1.62, .72, .34, -100, 1.35, sg, lead=lead)),
               .085, .045)
        tail = [(1.55 + 1.05 * f, .40 + .10 * math.sin(f * math.pi * 1.1),
                 .10) for f in [i / 24 for i in range(25)]]
        scroll(P(tail), .075, .018)
        ball(*P([(1.62, .72, .17)])[0], .085, G)
        for x, y, a, ln, w in ((1.98, .46, 24, .52, .15),
                               (2.30, .47, 10, .46, .11),
                               (1.18, .52, 62, .50, .14)):
            leaf(*P([(x, y, .10)])[0], 90 - a if sw else a, ln, w)
    leaf(.50, .50, .12, 45, .98, .25)
    leaf(.46, .46, .10, 14, .62, .16)
    leaf(.46, .46, .10, 76, .62, .16)
    ball(.50, .50, .16, .17, G)
    made = [o for o in bpy.data.objects if o not in before]
    e = N / 2 - 1.02
    from mathutils import Matrix
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        m = (Matrix.Translation((sx * e, sy * e, 0))
             @ Matrix.Diagonal((-sx, -sy, 1, 1)))
        for o in made:
            q = o.copy()
            bpy.context.collection.objects.link(q)
            bpy.context.view_layer.update()
            q.matrix_world = m @ o.matrix_basis
    for o in made:
        bpy.data.objects.remove(o)


if mode == 'bead':
    # الحبّات نصف العرض: تُرى والإطار بحجمه على الشاشة (7 بكسل)
    prof = ([(0.0, 0.0), (0.0, .16), (.02, .20)]
            + half(.03, .40, .14, .30)
            + [(.41, .12), (.86, .12)]
            + half(.87, .98, .10, .13, 8) + [(1.0, 0.0)])
    sweep(prof, G)
    beads(.635, .20, .205, .4)
elif mode == 'thin':
    prof = ([(0.0, 0.0), (0.0, .14), (.03, .20), (.08, .22), (.12, .18)]
            + half(.14, .66, .14, .32)
            + [(.68, .06), (.80, .06)]
            + half(.81, .97, .08, .14, 10) + [(1.0, 0.0)])
    sweep(prof, G)
else:
    ornament()

bpy.ops.mesh.primitive_plane_add(size=60)
bpy.context.object.is_shadow_catcher = True
# استوديو في السماء نفسها (بالاتجاه لا بالموضع): الضلع مضاءٌ بالتساوي على
# طوله، فلا يظهر تكرارُ القطعة — واللمعة الطويلة يضيفها البرنامج
wd = s.world.node_tree
nn, ln = wd.nodes, wd.links
nn.clear()
tc = nn.new('ShaderNodeTexCoord')
acc = nn.new('ShaderNodeRGB')
acc.outputs[0].default_value = (.075, .065, .055, 1)
acc = acc.outputs[0]
for d_, c0, c1, pw, col in (
        ((0, 0, 1), .80, 1.0, .62, (1, .96, .90)),
        ((-.62, .62, .50), .86, .97, 5.2, (1, .97, .90)),
        ((0, .92, .40), .90, .98, 2.6, (1, .98, .95)),
        ((-.92, 0, .40), .90, .98, 2.6, (1, .95, .86)),
        ((.60, -.60, .52), .90, .98, 1.1, (.88, .93, 1))):
    v = nn.new('ShaderNodeVectorMath')
    v.operation = 'DOT_PRODUCT'
    v.inputs[1].default_value = Vector(d_).normalized()
    ln.new(tc.outputs['Generated'], v.inputs[0])
    r_ = nn.new('ShaderNodeMapRange')
    r_.interpolation_type = 'SMOOTHSTEP'
    r_.inputs['From Min'].default_value = c0
    r_.inputs['From Max'].default_value = c1
    r_.inputs['To Max'].default_value = pw
    ln.new(v.outputs['Value'], r_.inputs['Value'])
    m_ = nn.new('ShaderNodeMix')
    m_.data_type, m_.blend_type = 'RGBA', 'ADD'
    m_.clamp_result = False
    ln.new(r_.outputs[0], m_.inputs[0])
    m_.clamp_factor = False
    ln.new(acc, m_.inputs[6])
    m_.inputs[7].default_value = (*col, 1)
    acc = m_.outputs[2]
bgn = nn.new('ShaderNodeBackground')
wo = nn.new('ShaderNodeOutputWorld')
ln.new(acc, bgn.inputs[0])
ln.new(bgn.outputs[0], wo.inputs[0])
su = bpy.data.lights.new('su', 'SUN')
su.energy, su.angle, su.color = 1.6, .35, (1, .96, .88)
so = bpy.data.objects.new('su', su)
bpy.context.collection.objects.link(so)
so.rotation_euler = Vector((6, -6, -9)).to_track_quat('-Z', 'Y').to_euler()
d = bpy.data.cameras.new('c')
d.type = 'ORTHO'
d.ortho_scale = N
o = bpy.data.objects.new('c', d)
bpy.context.collection.objects.link(o)
o.location = (0, 0, 20)
s.camera = o
render(out)
