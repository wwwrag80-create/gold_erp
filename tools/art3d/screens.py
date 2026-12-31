"""مجسّمُ كل شاشة (5.12.146) — يظهر في لوحة اسمها أعلى الشاشة.

    python screens.py <مجلد الناتج> <الدقّة> [اسم ...]

كل دالةٍ `s_<اسم>` مشهدٌ صغير بارتفاع نحو 2.2 وعرض نحو 3.2، وجهُه إلى -Y.
الأسماء هي ملفات `assets/art/screens/<اسم>.webp`.
"""
from lib3d import *  # noqa: F403
M = {}


def mats():
    M.clear()
    M['g'] = metal('g', (.95, .56, .13), .14, .04, 9)
    M['g2'] = metal('g2', (.95, .60, .2), .30, .22, 26)
    M['dk'] = metal('dk', (.45, .24, .05), .3, .1, 12)
    M['st'] = metal('st', (.78, .80, .84), .22, .04, 10)

    def ena(n, c, rough=.22, coat=.8, metalic=0.0):
        m = bpy.data.materials.new(n); m.use_nodes = True
        p = m.node_tree.nodes['Principled BSDF']
        p.inputs['Base Color'].default_value = (*c, 1)
        p.inputs['Roughness'].default_value = rough
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Metallic'].default_value = metalic
        M[n] = m
    # 5.12.148: مينا فاتحة صافية — لا كحليّ ولا بنيّ داكن في أي مجسّم
    ena('gr', (.045, .42, .19)); ena('nv', (.13, .36, .66)); ena('rd', (.66, .05, .06))
    ena('pa', (.86, .80, .66), .55, .1); ena('wh', (.9, .88, .82), .3, .4)
    ena('ink', (.22, .15, .08), .5, .2); ena('le', (.46, .25, .11), .42, .4)
    for n, c, ior in (('dia', (1, 1, 1), 2.3), ('em', (.02, .45, .17), 1.6), ('gl', (.9, .97, 1), 1.2)):
        m = bpy.data.materials.new(n); m.use_nodes = True
        p = m.node_tree.nodes['Principled BSDF']; p.inputs['Base Color'].default_value = (*c, 1)
        p.inputs['Roughness'].default_value = 0; p.inputs['Transmission Weight'].default_value = 1
        p.inputs['IOR'].default_value = ior; M[n] = m


R = math.radians


def _new(o, mat, bv=0, seg=4):
    o.data.materials.append(M[mat]) if isinstance(mat, str) else o.data.materials.append(mat)
    if bv: smooth(o, seg, bv)
    return o


def box(size, loc=(0, 0, 0), mat='g', bv=.05, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1); o = bpy.context.object; o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.location = loc; o.rotation_euler = [R(a) for a in rot]; return _new(o, mat, bv)


def cyl(r, h, loc=(0, 0, 0), mat='g', bv=.03, rot=(0, 0, 0), n=72, r2=None):
    if r2 is None: bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, vertices=n)
    else: bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, vertices=n)
    o = bpy.context.object; o.location = loc; o.rotation_euler = [R(a) for a in rot]
    return _new(o, mat, bv)


def ball(r, loc=(0, 0, 0), mat='g', sc=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, segments=48, ring_count=28); o = bpy.context.object
    o.location = loc; o.scale = sc
    for f in o.data.polygons: f.use_smooth = True
    return _new(o, mat)


def tor(R_, r, loc=(0, 0, 0), mat='g', rot=(90, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R_, minor_radius=r, major_segments=120, minor_segments=24)
    o = bpy.context.object; o.location = loc; o.rotation_euler = [R(a) for a in rot]
    for f in o.data.polygons: f.use_smooth = True
    return _new(o, mat)


def poly(pts, d=.2, loc=(0, 0, 0), mat='g', bv=.03, rot=(0, 0, 0)):
    """مضلّعٌ (x,z) بسماكة d."""
    bm = bmesh.new(); a = [bm.verts.new((x, -d / 2, z)) for x, z in pts]; b = [bm.verts.new((x, d / 2, z)) for x, z in pts]
    n = len(pts); bm.faces.new(a); bm.faces.new(b[::-1])
    for i in range(n): bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new('p'); bm.to_mesh(me)
    o = bpy.data.objects.new('p', me); bpy.context.collection.objects.link(o)
    o.location = loc; o.rotation_euler = [R(a) for a in rot]; return _new(o, mat, bv)


def tube(pts, r=.05, mat='g', loc=(0, 0, 0), smooth_=True, rot=(0, 0, 0), cyc=False):
    c = bpy.data.curves.new('t', 'CURVE'); c.dimensions = '3D'; c.bevel_depth = r; c.bevel_resolution = 6; c.use_fill_caps = True
    s = c.splines.new('NURBS' if smooth_ else 'POLY'); s.points.add(len(pts) - 1)
    for q, p in zip(s.points, pts): q.co = (*(p if len(p) == 3 else (p[0], 0, p[1])), 1)
    if smooth_: s.use_endpoint_u = True; s.order_u = 3; c.resolution_u = 16
    s.use_cyclic_u = cyc
    o = bpy.data.objects.new('t', c); bpy.context.collection.objects.link(o); c.materials.append(M[mat])
    o.location = loc; o.rotation_euler = [R(a) for a in rot]; return o


def txt(s, size, loc, mat='g', rot=(90, 0, 0), ext=.03):
    o = text(s, size, M[mat], ext); o.location = loc; o.rotation_euler = [R(a) for a in rot]; return o


def grp(objs, loc=(0, 0, 0), rot=(0, 0, 0), sc=1):
    e = bpy.data.objects.new('r', None); bpy.context.collection.objects.link(e)
    for o in objs:
        if o is not None and o.parent is None: o.parent = e
    e.location = loc; e.rotation_euler = [R(a) for a in rot]; e.scale = (sc,) * 3; return e


def arc(R_, a0, a1, n=40, c=(0, 0)):
    return [(c[0] + R_ * math.cos(R(a0 + (a1 - a0) * i / n)), c[1] + R_ * math.sin(R(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def arrow(L=1.4, w=.34, h=.8, hl=.62, d=.26, mat='g', loc=(0, 0, 0), rot=(0, 0, 0)):
    """سهمٌ إلى أعلى، قاعدته عند z=0."""
    return poly([(-w / 2, 0), (w / 2, 0), (w / 2, L - hl), (h / 2, L - hl), (0, L), (-h / 2, L - hl), (-w / 2, L - hl)], d, loc, mat, .045, rot)


def arc_arrow(R_=.95, a0=40, a1=330, r=.09, mat='g', y=0, hs=.30):
    t = tube([(x, y, z) for x, z in arc(R_, a0, a1)], r, mat)
    x, z = R_ * math.cos(R(a1)), R_ * math.sin(R(a1)); sg = 1 if a1 > a0 else -1
    dx, dz = -math.sin(R(a1)) * sg, math.cos(R(a1)) * sg; nx, nz = math.cos(R(a1)), math.sin(R(a1))
    h = poly([(x + nx * hs, z + nz * hs), (x - nx * hs, z - nz * hs), (x + dx * hs * 1.5, z + dz * hs * 1.5)], .2, (0, y, 0), mat, .04)
    return grp([t, h])


def sheet(w=1.3, h=1.75, lines=5, seal=None, mat='pa', head=True, d=.07):
    f = .30
    o = [poly([(-w / 2, 0), (w / 2, 0), (w / 2, h - f), (w / 2 - f, h), (-w / 2, h)], d, (0, 0, 0), mat, .02),
         poly([(w / 2, h - f), (w / 2 - f, h), (w / 2 - f, h - f)], .05, (0, -.05, 0), 'g', .012)]
    if head: o.append(box((w * .46, .05, .13), (-w * .16, -.05, h - .24), 'g', .02))
    for i in range(lines):
        ww = w * (.74 if i % 3 != 2 else .5)
        o.append(box((ww, .04, .055), (-(w * .74 - ww) / 2, -.045, h - .52 - i * .20), 'dk', .012))
    if seal: o += [cyl(.27, .10, (w / 2 - .22, -.10, .30), 'g', .03, (90, 0, 0)), cyl(.19, .12, (w / 2 - .22, -.12, .30), seal, .02, (90, 0, 0))]
    return grp(o)


def coin(r=.45, h=.10, loc=(0, 0, 0), rot=(0, 0, 0), mat='g'):
    return grp([cyl(r, h, (0, 0, 0), mat, .02), tor(r * .80, r * .035, (0, 0, h / 2), 'g', (0, 0, 0)),
                tor(r * .80, r * .035, (0, 0, -h / 2), 'g', (0, 0, 0)),
                cyl(r * .42, h * 1.25, (0, 0, 0), 'g2', .02, n=4)], loc, rot)


def stack(n, r=.42, loc=(0, 0, 0)):
    random.seed(n * 7 + int(loc[0] * 10)); h = .115
    return grp([coin(r, h * .92, (random.uniform(-.03, .03), random.uniform(-.03, .03), h * (i + .5))) for i in range(n)], loc)


def gem(r=.6, loc=(0, 0, 0), mat='dia', rot=(0, 0, 0)):
    bm = bmesh.new(); n = 16
    def ring(q, z, o=0): return [bm.verts.new((q * math.cos(2 * math.pi * (i + o) / n), q * math.sin(2 * math.pi * (i + o) / n), z)) for i in range(n)]
    t = ring(.56 * r, .34 * r); m = ring(.82 * r, .22 * r, .5); g = ring(r, .03 * r); g2 = ring(r, -.03 * r); c = bm.verts.new((0, 0, -.86 * r)); p = ring(.52 * r, -.42 * r, .5)
    bm.faces.new(t)
    for i in range(n):
        j = (i + 1) % n
        for f in ((t[i], m[i], t[j]), (m[i], g[j], t[j]), (m[i], g[i], g[j]), (t[i], g[i], m[i]), (g[i], g2[i], g2[j], g[j]), (g2[i], p[i], g2[j]), (p[i], p[j], g2[j]), (p[i], c, p[j])): bm.faces.new(f)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new('b'); bm.to_mesh(me)
    o = bpy.data.objects.new('b', me); bpy.context.collection.objects.link(o); me.materials.append(M[mat])
    o.location = loc; o.rotation_euler = [R(a) for a in rot]; return o


def ring(R_=.62, r=.085, gr=.30, mat='dia', loc=(0, 0, 0), rot=(0, 0, 0), sc=1):
    o = [tor(R_, r, (0, 0, R_)), gem(gr, (0, 0, 2 * R_ + .26), mat)]
    for a in range(6):
        x, y = gr * .80 * math.cos(a * math.pi / 3), gr * .80 * math.sin(a * math.pi / 3)
        o += [tube([(x * .3, y * .3, 2 * R_ - .03), (x * 1.0, y * 1.0, 2 * R_ + .14), (x * 1.12, y * 1.12, 2 * R_ + .34)], .032), ball(.045, (x * 1.12, y * 1.12, 2 * R_ + .34))]
    return grp(o, loc, rot, sc)


def ingot_(L=1.5, W=.7, H=.42, loc=(0, 0, 0), rot=(0, 0, 0), t=None):
    e = ingot(M['g'], [(t, .30, 0, 0)] if t else None, M['dk'], L, W, H, .11)
    return grp([e], loc, rot)


def check(sc=1, loc=(0, 0, 0), mat='gr', d=.22):
    return poly([(x * sc, z * sc) for x, z in ((-.62, .10), (-.36, .36), (-.10, .10), (.46, .74), (.72, .48), (-.10, -.42))], d, loc, mat, .04)


def lathe(prof, mat='g', loc=(0, 0, 0), sc=(1, 1, 1), n=64):
    """جسمٌ مخروط من مقطعه [(نصف القطر، الارتفاع)]."""
    bm = bmesh.new(); Q = [[bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z)) for i in range(n)] for r, z in prof]
    for a, b in zip(Q, Q[1:]):
        for i in range(n): bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bm.faces.new(Q[0][::-1]); bm.faces.new(Q[-1]); me = bpy.data.meshes.new('l'); bm.to_mesh(me)
    o = bpy.data.objects.new('l', me); bpy.context.collection.objects.link(o); o.location = loc; o.scale = sc
    for f in me.polygons: f.use_smooth = True
    me.materials.append(M[mat]); return o


def bust(sc=1, loc=(0, 0, 0), mat='g', body='g'):
    p = [(.74, 0), (.76, .05), (.76, .30), (.73, .46), (.64, .62), (.48, .75), (.30, .84), (.19, .92), (.17, 1.05)]
    return grp([lathe(p, body, sc=(1, .62, 1)), tor(.74, .035, (0, 0, .04), 'g2', (0, 0, 0)), ball(.40, (0, 0, 1.40), mat, (1, 1, 1.10))], loc, (0, 0, 0), sc)


def calendar(mark=None):
    o = [box((1.75, .28, 1.5), (0, 0, .75), 'pa', .07), box((1.79, .32, .44), (0, 0, 1.36), 'g', .07)]
    for x in (-.5, .5): o += [cyl(.10, .06, (x, -.17, 1.36), 'ink', .01, (90, 0, 0)), tor(.17, .045, (x, -.10, 1.52), 'st', (0, 90, 0))]
    if mark is None:
        for i in range(4):
            for j in range(3): o.append(box((.22, .05, .20), (-.57 + i * .38, -.15, .92 - j * .33), 'g' if (i + j * 4) != 6 else 'rd', .03))
    return grp(o)


def bars(hs=(.6, .95, 1.35, 1.85), cs=('g', 'g', 'g', 'g'), w=.42, gap=.60):
    n = len(hs)
    return grp([box((w, w, h), ((i - (n - 1) / 2) * gap, 0, h / 2), c, .05) for i, (h, c) in enumerate(zip(hs, cs))])


def pen(L=1.9, loc=(0, 0, 0), rot=(0, 0, 0), body='nv'):
    return grp([cyl(.02, .34, (0, 0, .17), 'g', 0, r2=.115), cyl(.13, .12, (0, 0, .40), 'g', .02), cyl(.135, L - .7, (0, 0, .46 + (L - .7) / 2), body, .03),
                cyl(.15, .09, (0, 0, L * .62), 'g', .02), cyl(.125, .22, (0, 0, L - .13), 'g', .06), box((.05, .06, .62), (0, -.17, L - .42), 'g', .02)], loc, rot)


def padlock(loc=(0, 0, 0), sc=1, body='g'):
    return grp([box((1.35, .55, 1.05), (0, 0, .52), body, .13), tube([(-.42, 0, .95), (-.42, 0, 1.45)] + [(x, 0, z) for x, z in arc(.42, 180, 0, 24, (0, 1.45))] + [(.42, 0, 1.45), (.42, 0, .95)], .105, 'st'),
                cyl(.15, .10, (0, -.27, .62), 'ink', .02, (90, 0, 0)), poly([(-.06, .60), (.06, .60), (.10, .26), (-.10, .26)], .10, (0, -.27, 0), 'ink', .01),
                tor(.20, .03, (0, -.29, .62), 'g2')], loc, (0, 0, 0), sc)


def gear(R_=.8, n=10, d=.34, loc=(0, 0, 0), mat='g', hole=.30, rot=0):
    pts = []
    for i in range(n):
        for f, q in ((-.30, .80), (-.17, 1), (.17, 1), (.30, .80)):
            a = 2 * math.pi * (i + f) / n + R(rot); pts.append((R_ * q * math.cos(a), R_ * q * math.sin(a)))
    return grp([poly(pts, d, (0, 0, 0), mat, .04), tor(R_ * .56, .045, (0, -d / 2, 0), 'g2'), cyl(R_ * hole, d * 1.25, (0, 0, 0), 'ink', .02, (90, 0, 0)), tor(R_ * hole, .05, (0, -d * .62, 0))], loc)


def book(w=1.25, h=1.7, d=.38, mat='nv', loc=(0, 0, 0), rot=(0, 0, 0), label=True):
    o = [box((w, .07, h), (0, -d / 2, h / 2), mat, .03), box((w, .07, h), (0, d / 2, h / 2), mat, .03), box((.08, d, h), (-w / 2 + .03, 0, h / 2), mat, .03),
         box((w - .10, d - .06, h - .10), (.0, 0, h / 2), 'pa', .01)]
    if label: o += [box((w * .56, .04, .30), (.02, -d / 2 - .04, h * .70), 'g', .02), box((w * .80, .03, .04), (.02, -d / 2 - .04, h * .16), 'g', .01), box((w * .80, .03, .04), (.02, -d / 2 - .04, h * .92), 'g', .01)]
    for x, z in ((w / 2 - .09, .09), (w / 2 - .09, h - .09)): o.append(box((.20, .05, .20), (x, -d / 2 - .03, z), 'g', .03))
    return grp(o, loc, rot)


# ══ المشاهد ══
def s_home(): grp([gem(1.25, (0, 0, 1.12), 'dia', (14, 0, 11))]); tor(1.0, .07, (0, 0, .10), 'g', (0, 0, 0))
def s_dashboard():
    for a0, a1, m in ((180, 122, 'rd'), (118, 62, 'g'), (58, 0, 'gr')):
        o, i = arc(1.35, a0, a1), arc(.88, a1, a0); poly(o + i, .30, (0, 0, .35), m, .04)
    poly([(-.10, 0), (.10, 0), (.025, 1.12), (-.025, 1.12)], .12, (0, -.24, .38), 'wh', .015, (0, 32, 0)); cyl(.20, .30, (0, -.24, .38), 'g', .05, (90, 0, 0))
    box((2.9, .5, .16), (0, 0, .10), 'g', .05)
def s_models():
    for x, z, sx, sz in ((0, .10, 2.2, .20), (0, 1.90, 2.2, .20), (-1.0, 1.0, .20, 2.0), (1.0, 1.0, .20, 2.0)): box((sx, .26, sz), (x, .1, z), 'g', .06)
    box((1.9, .06, 1.7), (0, .16, 1.0), 'nv', .01); ring(.42, .075, .26, 'dia', (0, -.02, .32), (0, 0, 12), 1.0)
def s_setmove(): ring(.50, .085, .28, 'dia', (0, 0, .42), (0, 0, 14)); grp([arc_arrow(1.14, 128, 400, .12, 'gr', 0, .34)], (0, .1, 1.08))
def s_statement(): grp([sheet(1.45, 2.05, 6)], (-.45, .25, 0), (0, 0, 8)); stack(7, .44, (.80, -.25, 0)); stack(4, .44, (1.40, .35, 0)); coin(.44, .10, (.35, -.75, .05))
def s_daily():
    grp([calendar()], (-.25, 0, .1), (0, 0, 10)); grp([cyl(.58, .16, (0, 0, 0), 'g', .04, (90, 0, 0)), cyl(.47, .18, (0, 0, 0), 'wh', .02, (90, 0, 0)), box((.06, .05, .34), (0, -.12, .14), 'ink', .01), box((.27, .05, .06), (.11, -.12, 0), 'ink', .01)], (.95, -.55, .55), (0, 0, 8))
def s_incoming():
    box((2.3, 1.0, .12), (0, 0, .06), 'nv', .04); box((2.3, .10, .55), (0, .48, .30), 'nv', .04); box((.10, 1.0, .55), (-1.12, 0, .30), 'nv', .04); box((.10, 1.0, .55), (1.12, 0, .30), 'nv', .04)
    box((2.3, .10, .34), (0, -.48, .19), 'nv', .04); box((2.34, .12, .06), (0, -.48, .37), 'g', .02)
    ingot_(.95, .55, .34, (-.55, 0, .14)); ingot_(.95, .55, .34, (.55, 0, .14)); arrow(1.45, .36, .98, .62, .30, 'g', (0, -.02, 2.15), (180, 0, 0))
def s_sale():
    poly([(-.82, 0), (.82, 0), (.95, 1.45), (-.95, 1.45)], .75, (0, 0, 0), 'gr', .06)
    for y in (-.30, .30): tube([(-.42, y, 1.35), (-.42, y, 1.85), (-.22, y, 2.15), (.22, y, 2.15), (.42, y, 1.85), (.42, y, 1.35)], .055)
    grp([cyl(.46, .06, (0, .02, 0), 'g', .02, (90, 0, 0)), poly([(-.17, .16), (.17, .16), (.30, .02), (0, -.28), (-.30, .02)], .10, (0, -.05, 0), 'wh', .03)], (0, -.42, .72)); box((1.9, .80, .09), (0, 0, 1.44), 'g', .03)
    stack(3, .36, (1.42, -.2, 0)); ring(.32, .055, .20, 'dia', (-1.42, -.35, 0), (0, 0, -18))
def s_buy():
    box((2.1, 1.25, .55), (0, 0, .28), 'le', .07); box((2.14, 1.29, .07), (0, 0, .50), 'g', .02); box((1.9, 1.05, .06), (0, 0, .55), 'nv', .02)
    grp([box((2.1, .16, 1.25), (0, 0, .62), 'le', .07), box((1.85, .05, 1.0), (0, -.09, .62), 'nv', .02), box((2.14, .10, .07), (0, -.05, .03), 'g', .02)], (0, .62, .58), (-14, 0, 0))
    for i, r in enumerate((3, -4, 5)): tor(.50, .06, (-.42, -.05, .66 + i * .13), 'g' if i != 1 else 'g2', (r, 3 - i * 3, 0))
    ring(.34, .06, .22, 'em', (.55, -.10, .55), (0, 0, 16)); cyl(.12, .10, (0, -.66, .33), 'g', .02, (90, 0, 0))
def s_posted(): grp([sheet(1.5, 2.1, 5)], (-.25, .1, 0), (0, 0, 6)); grp([cyl(.62, .20, (0, 0, 0), 'g', .05, (90, 0, 0)), cyl(.50, .24, (0, 0, 0), 'gr', .03, (90, 0, 0)), check(.52, (-.02, -.14, -.06), 'wh', .10)], (.78, -.45, .66), (0, 0, 4))
def _qr(loc, k=.20, n=7):
    random.seed(5); o = [box((k * (n + 1.1), .10, k * (n + 1.1)), (0, .05, 0), 'pa', .03)]
    F = [(a, b) for a in (0, n - 3) for b in (0, n - 3) if (a, b) != (n - 3, 0)]
    for i in range(n):
        for j in range(n):
            if any(a <= i < a + 3 and b <= j < b + 3 for a, b in F): continue
            on = random.random() < .45
            if on: o.append(box((k * .92, .10, k * .92), ((i - (n - 1) / 2) * k, -.03, (j - (n - 1) / 2) * k), 'g', .015))
    for a, b in F:
        x, z = (a + 1 - (n - 1) / 2) * k, (b + 1 - (n - 1) / 2) * k
        o += [box((k * 2.8, .10, k * 2.8), (x, -.03, z), 'g', .03), box((k * 1.9, .10, k * 1.9), (x, -.05, z), 'pa', .02), box((k * 1.0, .10, k * 1.0), (x, -.07, z), 'g', .02)]
    return grp(o, loc)
def s_taxsale(): grp([sheet(1.5, 2.1, 4)], (-.55, .2, 0), (0, 0, 8)); grp([_qr((0, 0, 0), .175)], (.72, -.40, .80), (0, 0, -6))
def s_taxbuy():
    grp([sheet(1.5, 2.1, 5)], (-.45, .2, 0), (0, 0, 8)); pts = []
    for i in range(32): a = 2 * math.pi * i / 32; q = .66 if i % 2 else .56; pts.append((q * math.cos(a), q * math.sin(a)))
    grp([poly([(-.38, -.2), (-.05, -.2), (-.12, -1.0), (-.28, -.82), (-.46, -.95)], .07, (0, .08, 0), 'rd', .01), poly([(.38, -.2), (.05, -.2), (.12, -1.0), (.28, -.82), (.46, -.95)], .07, (0, .08, 0), 'rd', .01),
         poly(pts, .16, (0, 0, 0), 'g', .03), cyl(.42, .20, (0, 0, 0), 'nv', .02, (90, 0, 0)), txt('%', .62, (0, -.12, 0), 'g', ext=.03)], (.80, -.42, 1.05), (0, 0, -4))
def s_vouchers(): stack(8, .60, (0, .1, 0)); arrow(1.75, .36, .92, .62, .28, 'gr', (-1.12, -.1, 0)); arrow(1.75, .36, .92, .62, .28, 'rd', (1.12, -.1, 1.75), (180, 0, 0)); 
def s_customers(): bust(1.08, (.62, .45, 0), 'g2', 'g2'); bust(1.08, (-.52, -.15, 0)); grp([coin(.40, .10, (0, 0, 0), (90, 0, 0))], (1.20, -.60, .42), (0, 0, -14))
def s_groups(): bust(.86, (-.98, .4, .05), 'g2', 'nv'); bust(.86, (.98, .4, .05), 'g2', 'nv'); bust(1.12, (0, -.2, 0), 'g', 'gr')
def s_fixing(): ingot_(2.7, 1.15, .55, (0, .1, 0)); padlock((0, -.05, .50), .92, 'g')
def s_journal():
    for sg in (-1, 1):
        pts = [(0, .12)] + [(sg * x, z) for x, z in ((.25, .26), (.6, .30), (1.0, .22), (1.35, .14))] + [(sg * 1.35, .06), (0, .0)]
        o = poly([(x, z) for x, z in pts], 1.7, (0, 0, 0), 'pa', .012); grp([o], (0, 0, .35), (38, 0, 0))
        for i in range(5): grp([box((.88, .035, .035), (sg * .68, -.0, .0), 'dk', .008, (0, sg * 4, 0))], (0, .60 * .79 - i * .27 * .79 - .20, .35 + .22 + .36 - i * .27 * .62), (38, 0, 0))
    grp([box((2.86, 1.84, .08), (0, 0, -.02), 'nv', .03), box((2.90, 1.88, .03), (0, 0, -.05), 'g', .01)], (0, 0, .35), (38, 0, 0))
    pen(2.0, (.20, -.85, .55), (-22, 40, 0))
def s_reports(): bars(); grp([tube([(-1.25, 0, 1.05), (-.45, 0, 1.45), (.10, 0, 1.45), (.80, 0, 2.15)], .07, 'gr', smooth_=False), poly([(-.22, 0), (.22, 0), (0, .36)], .18, (.92, 0, 2.27), 'gr', .03, (0, 45, 0))], (-.12, -.36, 0))
def s_analysis():
    bars((.55, .95, 1.4), ('nv', 'gr', 'g'), .40, .54); grp([tor(.72, .11, (0, 0, 0)), cyl(.68, .05, (0, 0, 0), 'gl', .01, (90, 0, 0)), cyl(.11, .30, (0, 0, -.94), 'g', .02), cyl(.155, .80, (0, 0, -1.42), 'le', .05), cyl(.16, .10, (0, 0, -1.80), 'g', .03)], (.32, -.75, 1.42), (0, -42, 0))
def s_close(): grp([calendar(1)], (0, 0, .1), (0, 0, 8)); grp([check(1.05, (0, 0, 0), 'gr', .26)], (.10, -.30, .60), (0, 0, 6)); 
def s_tree():
    def nd(x, z, s, m): box((s, s * .8, s * .72), (x, 0, z), m, .07)
    tube([(0, 1.75), (0, 1.15)], .05, 'g2', smooth_=False); tube([(-1.1, .55), (-1.1, 1.15), (1.1, 1.15), (1.1, .55)], .05, 'g2', smooth_=False); tube([(0, .5), (0, 1.15)], .05, 'g2', smooth_=False)
    nd(0, 1.80, .82, 'g'); nd(-1.1, .40, .72, 'nv'); nd(0, .40, .72, 'gr'); nd(1.1, .40, .72, 'rd')
def s_coding():
    grp([poly([(-1.25, .55), (-.70, 0), (1.25, 0), (1.25, 1.1), (-.70, 1.1)], .16, (0, 0, 0), 'g', .05), cyl(.13, .20, (-.80, 0, .55), 'ink', .02, (90, 0, 0)), tor(.16, .04, (-.80, -.09, .55), 'st')]
        + [box((w, .05, .66), (-.35 + x, -.10, .55), 'ink', .005) for x, w in ((0, .07), (.15, .03), (.26, .10), (.42, .04), (.54, .07), (.70, .03), (.80, .11), (.98, .04), (1.10, .08), (1.25, .05), (1.38, .08))], (.1, 0, .55), (0, -14, -6))
    tube([(-.95, .1, .92), (-1.35, .2, 1.35), (-1.1, .1, 1.95), (-.45, 0, 2.1)], .035, 'rd')
def s_subledger():
    x = -1.2
    for m, w, h, t in (('nv', .42, 1.85, 0), ('gr', .36, 1.65, 0), ('rd', .44, 1.95, 0), ('le', .38, 1.72, 0), ('nv', .40, 1.80, -13)):
        o = [box((w, 1.1, h), (0, 0, h / 2), m, .04)] + [box((w + .02, .06, .06), (0, -.54, z), 'g', .015) for z in (.22, .32, h - .22, h - .32)] + [box((w * .62, .04, .42), (0, -.55, h * .55), 'g', .02)]
        grp(o, (x + w / 2 + (.30 if t else 0), 0, .1 + (.06 if t else 0)), (0, t, 0)); x += w + .04
    box((2.9, 1.3, .14), (0, 0, .03), 'g', .04)
def s_opening():
    for x, y, z in ((-.78, 0, 0), (.78, 0, 0), (0, .02, .88)):
        box((1.4, 1.0, .82), (x, y, z + .41), 'le', .04)
        for zz in (.10, .72): box((1.44, 1.04, .08), (x, y, z + zz), 'g', .02)
        box((.22, .05, .26), (x, y - .53, z + .42), 'g', .03)
    grp([box((.72, .16, .22), (0, 0, 0), 'gr', .04), box((.22, .16, .72), (0, 0, 0), 'gr', .04)], (1.22, -.62, 1.30))
def s_losses():
    cyl(.62, .12, (0, 0, .06), 'g', .04); cyl(.42, .10, (0, 0, .16), 'g', .04); cyl(.075, 1.85, (0, 0, 1.1), 'g', .01); ball(.14, (0, 0, 2.10)); a = -7
    grp([cyl(.07, 2.4, (0, 0, 0), 'g', .01, (0, 90, 0))] , (0, 0, 1.88), (0, a, 0))
    for sg in (-1, 1):
        x = sg * 1.18; z = 1.88 + (.145 if sg > 0 else -.145)
        for dx, dy in ((-.44, 0), (.44, 0), (0, -.40)): tube([(x, 0, z), (x + dx, dy, z - 1.0)], .026, 'g', smooth_=False)
        cyl(.30, .16, (x, 0, z - 1.08), 'g', .04, r2=.52)
    for i in range(9): grain(M['g'], (-1.18 + .30 * math.cos(i * 2.4) * (i / 9), .28 * math.sin(i * 2.4) * (i / 9), .72 + .05 * (i % 3)), .12)
    gem(.24, (1.18, 0, 1.18), 'em')
def s_workshop():
    grp([box((1.0, .7, .22), (0, 0, .11), 'st', .05), box((.62, .5, .42), (0, 0, .42), 'st', .08), poly([(-.80, .62), (.62, .62), (1.35, .92), (1.35, 1.02), (-.80, 1.02)], .62, (0, 0, 0), 'st', .06)], (-.15, 0, 0))
    grp([cyl(.075, 1.7, (0, 0, .85), 'le', .02), box((.95, .36, .38), (0, 0, 1.68), 'g', .08), cyl(.10, .10, (0, 0, .08), 'g', .02)], (.95, -.25, 1.12), (0, -62, 0)); ingot_(.8, .42, .24, (-.35, -.05, 1.02))
def s_stocktake():
    grp([box((1.65, .12, 2.1), (0, 0, 1.05), 'le', .06), box((1.42, .06, 1.80), (0, -.08, .98), 'pa', .02), box((.72, .20, .22), (0, -.08, 2.02), 'g', .05), cyl(.14, .12, (0, -.08, 2.20), 'g', .03, (90, 0, 0))]
        + [o for i in range(4) for o in (box((.24, .06, .24), (-.48, -.12, 1.62 - i * .40), 'gr' if i < 3 else 'pa', .03), box((.80, .04, .07), (.16, -.12, 1.62 - i * .40), 'dk', .01))]
        + [check(.17, (-.49, -.17, 1.60 - i * .40), 'wh', .04) for i in range(3)], (-.30, .1, 0), (0, 0, 8)); pen(1.85, (.72, -.35, .10), (0, 18, 0), 'nv')
def s_transfer():
    grp([sheet(1.05, 1.5, 4, head=False)], (-1.05, .15, .28), (0, 0, 8)); grp([sheet(1.05, 1.5, 4, head=False, mat='wh')], (1.05, .15, .28), (0, 0, -8))
    arrow(1.75, .24, .66, .48, .24, 'gr', (-.86, -.42, 1.42), (0, 90, 0)); arrow(1.75, .24, .66, .48, .24, 'g', (.86, -.42, .72), (0, -90, 0))
def s_log():
    box((1.55, .08, 1.55), (0, 0, 1.05), 'pa', .02); box((1.55, .30, .10), (0, -.02, 1.86), 'pa', .05); 
    for z, y in ((1.98, .06), (.20, -.12)): cyl(.23, 1.62, (0, y, z), 'pa', .03, (0, 90, 0)); cyl(.10, 2.15, (0, y, z), 'g', .02, (0, 90, 0)); [ball(.17, (sx * 1.12, y, z)) for sx in (-1, 1)]
    for i in range(5): box((1.12 if i % 2 == 0 else .82, .04, .07), (0 if i % 2 == 0 else -.15, -.06, 1.58 - i * .24), 'dk', .01)
    grp([cyl(.27, .10, (0, 0, 0), 'rd', .04, (90, 0, 0)), tor(.17, .025, (0, -.05, 0), 'g')], (.62, -.42, .42))
def s_integrity():
    def sh(k): return [(x * k, z * k) for x, z in [(0, 1.18), (.45, 1.02), (.95, .92), (.95, .20), (.84, -.25), (.55, -.70), (0, -1.10), (-.55, -.70), (-.84, -.25), (-.95, .20), (-.95, .92), (-.45, 1.02)]]
    poly(sh(1), .26, (0, 0, 1.12), 'g', .06); poly(sh(.84), .30, (0, -.02, 1.12), 'nv', .04)
    for i, r in enumerate((.13, .27, .41, .55)):
        a = arc(r, 205 - i * 8, -25 + i * 8, 26, (0, 1.20)); tube([(x, -.20, z) for x, z in a], .038)
        for sg in (-1, 1):
            x0, z0 = a[-1] if sg > 0 else a[0]; tube([(x0, -.20, z0), (x0 * .97, -.20, z0 - .20), (x0 * .80, -.20, z0 - .42 + i * .05)], .038)
def s_health():
    pts = []
    for i in range(72): t = 2 * math.pi * i / 72; pts.append((16 * math.sin(t) ** 3 / 13.5, (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 13.5))
    poly(pts, .50, (0, 0, 1.22), 'rd', .16); tube([(-1.5, -.42, 1.22), (-.62, -.42, 1.22), (-.40, -.42, 1.55), (-.12, -.42, .70), (.18, -.42, 1.95), (.42, -.42, 1.22), (1.5, -.42, 1.22)], .065, 'g', smooth_=False)
def s_bank():
    box((2.8, 1.2, .16), (0, 0, .08), 'g', .03); box((2.55, 1.05, .14), (0, 0, .23), 'wh', .03)
    for x in (-.96, -.32, .32, .96): cyl(.14, 1.0, (x, -.30, .80), 'g', .01); box((.40, .40, .09), (x, -.30, .34), 'g', .02); box((.40, .40, .09), (x, -.30, 1.30), 'g', .02)
    box((2.2, .5, 1.0), (0, .25, .80), 'nv', .02); box((2.65, 1.1, .18), (0, 0, 1.43), 'wh', .03); poly([(-1.45, 0), (1.45, 0), (0, .72)], 1.1, (0, 0, 1.53), 'g', .05); cyl(.20, .10, (0, -.56, 1.80), 'nv', .02, (90, 0, 0)); tor(.20, .035, (0, -.60, 1.80))
def s_archive():
    box((2.3, 1.25, .85), (0, 0, .70), 'nv', .12); box((2.34, 1.29, .07), (0, 0, .95), 'g', .02); box((1.7, .30, .10), (0, -.60, .55), 'ink', .02); grp([sheet(1.35, 1.15, 3, head=False)], (0, .28, 1.02), (-10, 0, 0))
    grp([box((1.35, 1.0, .05), (0, 0, 0), 'pa', .01), box((.95, .05, .03), (0, .1, .035), 'dk', .005), box((.95, .05, .03), (0, -.12, .035), 'dk', .005)], (0, -.92, .42), (14, 0, 0)); [cyl(.075, .06, (x, -.64, .78), m, .015, (90, 0, 0)) for x, m in ((.72, 'gr'), (.92, 'rd'))]; box((1.9, 1.0, .20), (0, 0, .15), 'g', .04)
def s_edits(): grp([sheet(1.6, 2.1, 6)], (-.35, .15, 0), (0, 0, 6)); pen(2.35, (-.05, -.42, .42), (0, 40, 0), 'rd')
def s_deleted():
    n = 20
    cyl(.60, 1.45, (0, 0, .80), 'nv', .03, r2=.78)
    for i in range(n): a = 2 * math.pi * i / n; tube([(.62 * math.cos(a), .62 * math.sin(a), .10), (.80 * math.cos(a), .80 * math.sin(a), 1.50)], .024, 'g', smooth_=False)
    tor(.80, .07, (0, 0, 1.52), 'g', (0, 0, 0)); tor(.63, .06, (0, 0, .10), 'g', (0, 0, 0)); tor(.72, .035, (0, 0, .82), 'g', (0, 0, 0)); grp([sheet(.85, 1.15, 3, head=False)], (-.16, 0, 1.12), (0, -14, 14)); grp([sheet(.80, 1.0, 3, head=False, mat='wh')], (.30, .1, 1.05), (0, 16, -10))
def s_payroll():
    poly([(-1.25, 0), (1.25, 0), (1.25, 1.35), (-1.25, 1.35)], .16, (0, .10, 0), 'nv', .04)
    for i, (m, dz) in enumerate((('gr', .62), ('gr', .46))): grp([box((1.95, .05, .95), (0, 0, 0), 'gr', .02), box((1.75, .06, .76), (0, -.005, 0), 'pa', .02), cyl(.25, .08, (0, -.01, .04), 'g', .01, (90, 0, 0))], (-.06 + i * .16, .06 - i * .10, 1.0 + dz), (0, -5 + i * 9, 0))
    poly([(-1.25, 0), (1.25, 0), (1.25, 1.35), (0, .52), (-1.25, 1.35)], .12, (0, -.10, 0), 'nv', .03); tube([(-1.22, -.18, 1.33), (0, -.18, .52), (1.22, -.18, 1.33)], .028, 'g', smooth_=False); cyl(.20, .08, (0, -.20, .52), 'g', .03, (90, 0, 0)); stack(4, .36, (1.15, -.62, 0)); coin(.36, .10, (.42, -.80, .05))
def s_vat(): grp([sheet(1.6, 2.1, 5, head=False)], (-.55, .35, 0), (0, 0, 8)); [grp([tor(.26, .11, (sx * .46, 0, 1.0 - sx * .52))], (.62, -.35, .08)) for sx in (-1, 1)]; grp([cyl(.105, 1.85, (0, 0, 0), 'g', .03)], (.62, -.35, 1.08), (0, 32, 0))
def s_finance():
    grp([box((1.55, .30, 2.1), (0, 0, 1.05), 'nv', .10), box((1.20, .06, .44), (0, -.15, 1.70), 'gr', .03), txt('21', .36, (.32, -.19, 1.70), 'g', ext=.012)] + [box((.26, .10, .22), (-.42 + i * .42, -.16, 1.22 - j * .33), 'g' if i < 2 or j < 3 else 'rd', .04) for i in range(3) for j in range(4)], (-.55, 0, 0), (0, 0, 8)); grp([bars((.50, .85, 1.25), ('g', 'g', 'g'), .30, .38)], (.95, -.15, 0))
def s_pie():
    def sl(a0, a1, m, dx=0, dz=0, h=.42): poly([(0, 0)] + arc(1.12, a0, a1, 40), h, (dx, 0, dz), m, .03)
    grp([sl(95, 275, 'g'), sl(-20, 92, 'gr', 0.0, 0), sl(-82, -23, 'rd', .16, -.14, .42)][:0]); grp([o for o in bpy.context.collection.objects if o.parent is None and o.type == 'MESH'], (0, 0, 1.15), (-38, 0, 0))
def s_vault():
    box((2.2, 1.2, 2.1), (0, .25, 1.12), 'st', .12); box((1.86, .12, 1.76), (0, -.38, 1.12), 'nv', .06); tor(.55, .07, (0, -.50, 1.12)); cyl(.17, .28, (0, -.52, 1.12), 'g', .04, (90, 0, 0))
    for a in range(5): b = 2 * math.pi * a / 5 + .3; tube([(0, -.55, 1.12), (.74 * math.cos(b), -.55, 1.12 + .74 * math.sin(b))], .05, 'g', smooth_=False); ball(.09, (.74 * math.cos(b), -.55, 1.12 + .74 * math.sin(b)))
    for z in (.45, 1.80): cyl(.07, .34, (-1.05, -.42, z), 'g', .02)
    for x in (-.8, .8): box((.36, .36, .12), (x, -.1, .03), 'g', .02)
def s_start():
    cyl(.07, 2.35, (-.95, 0, 1.18), 'g', .01); ball(.13, (-.95, 0, 2.38)); cyl(.42, .12, (-.95, 0, .06), 'g', .04); bm = bmesh.new(); nx, nz = 40, 8; V = [[bm.verts.new((-.90 + 1.95 * i / nx, .16 * math.sin(i / nx * 6.5) * (i / nx) ** .5, 1.10 + 1.08 * j / nz + .05 * math.sin(i / nx * 6))) for j in range(nz + 1)] for i in range(nx + 1)]
    for i in range(nx):
        for j in range(nz): bm.faces.new((V[i][j], V[i + 1][j], V[i + 1][j + 1], V[i][j + 1]))
    me = bpy.data.meshes.new('f'); bm.to_mesh(me); o = bpy.data.objects.new('f', me); bpy.context.collection.objects.link(o); me.materials.append(M['gr']); s = o.modifiers.new('s', 'SOLIDIFY'); s.thickness = .05
    for f in me.polygons: f.use_smooth = True
    stack(5, .40, (.10, -.2, 0)); stack(3, .40, (.95, 0, 0))
def s_yearend():
    for z in (.10, 2.12): cyl(.85, .16, (0, 0, z), 'g', .05); cyl(.62, .10, (0, 0, z + (.12 if z < 1 else -.12)), 'g', .03)
    prof = [(.52, .22), (.60, .45), (.52, .78), (.10, 1.08), (.10, 1.14), (.52, 1.44), (.60, 1.77), (.52, 2.0)]; me = bpy.data.meshes.new('h'); bm = bmesh.new(); n = 48; Rr = [[bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z)) for i in range(n)] for r, z in prof]
    for a, b in zip(Rr, Rr[1:]):
        for i in range(n): bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bm.to_mesh(me); o = bpy.data.objects.new('h', me); bpy.context.collection.objects.link(o); me.materials.append(M['gl']); o.modifiers.new('s', 'SUBSURF').render_levels = 2
    for f in me.polygons: f.use_smooth = True
    cyl(.47, .42, (0, 0, .46), 'g2', .03, r2=.06); cyl(.05, .40, (0, 0, 1.36), 'g2', .0, r2=.40); cyl(.018, .8, (0, 0, .90), 'g2', 0)
    for a in (35, 145, 215, 325): cyl(.055, 1.95, (.74 * math.cos(R(a)), .74 * math.sin(R(a)), 1.11), 'g', .01)
def s_factory(): gear(.92, 11, .36, (-.45, 0, 1.20)); gear(.58, 8, .32, (.98, -.05, .74), 'g2', .30, 10); ingot_(.95, .5, .30, (-1.0, -.75, 0), (0, 0, 14))
def s_access():
    grp([tor(.52, .13, (0, 0, 0)), tor(.30, .03, (0, 0, 0), 'g2'), cyl(.11, 1.75, (1.30, 0, 0), 'g', .03, (0, 90, 0)), cyl(.16, .10, (.66, 0, 0), 'g', .02, (0, 90, 0)), box((.17, .16, .48), (1.92, 0, -.28), 'g', .03), box((.17, .16, .36), (1.58, 0, -.22), 'g', .03)], (-.95, -.50, .95), (0, 18, 0)); grp([padlock((0, 0, 0), 1.0, 'nv')], (.40, .35, .1))
# مجموعتا القائمة الجانبية (5.12.149)
def s_admin():
    n = 12; pts = []
    for i in range(n):
        for a, r in ((-9.5, .94), (-6, 1.18), (6, 1.18), (9.5, .94)): t = R(i * 360 / n + a); pts.append((r * math.sin(t), r * math.cos(t)))
    grp([poly(pts, .34, (0, 0, 0), 'g', .05), tor(.62, .05, (0, -.18, 0), 'g2'), cyl(.40, .40, (0, 0, 0), 'wh', .03, (90, 0, 0)), tor(.40, .05, (0, -.20, 0))], (-.42, .25, 1.22), (0, 8, 0))
    for x, h, m in ((.62, .75, 'nv'), (1.08, 1.15, 'gr'), (1.54, 1.60, 'g')): box((.36, .42, h), (x, -.45, h / 2 + .12), m, .06)
    box((3.4, 1.1, .14), (.12, 0, .06), 'g', .05)
def ena_gold():
    """ذهبٌ مشرق من كل زاوية (نصفه مينا): الوجه المائل لا يعكس عتمة."""
    m = bpy.data.materials.new('ge'); m.use_nodes = True; p = m.node_tree.nodes['Principled BSDF']
    for k, v in (('Base Color', (.93, .55, .10, 1)), ('Roughness', .24), ('Coat Weight', .8), ('Metallic', .25)): p.inputs[k].default_value = v
    return m
def s_crown():
    cyl(1.18, .16, (0, 0, .20), 'g', .06, n=96); cyl(1.10, .36, (0, 0, .42), 'g2', .03, n=96); tor(1.15, .075, (0, 0, .62), 'g', (0, 0, 0)); ball(1.02, (0, 0, .70), 'gr', (1, 1, .60))
    ge = ena_gold()
    for i in range(8):
        t = R(i * 45 + 22.5); x, y = math.sin(t), -math.cos(t)
        o = poly([(-.40, 0), (.40, 0), (.17, .42), (0, .92), (-.17, .42)], .12, (1.13 * x, 1.13 * y, .60), ge, .035, (0, 0, 0)); o.rotation_euler = (R(5), 0, t)
        ball(.13, (1.22 * x, 1.22 * y, 1.57)); ball(.085, (1.20 * x, 1.20 * y, .42), 'rd' if i % 2 else 'em')
    ball(.17, (0, 0, 1.40)); ball(.10, (0, 0, 1.62), 'wh')
def s_ledger(): book(1.45, 1.95, .5, 'nv', (-.2, 0, 0), (0, 0, 16)); coin(.42, .10, (1.05, -.5, .42), (78, 0, -10))


SC = {k[2:]: v for k, v in list(globals().items()) if k.startswith('s_')}


def one(name, out, sm, w=480, h=320):
    s = reset(w, h, sm); mats(); SC[name]()
    # زجاج العدسة والساعة الرملية والألماسة يُرى ما خلفه: بلا هذا يظهر أسود (5.12.148)
    s.cycles.film_transparent_glass = name in ('analysis', 'yearend', 'home')
    if name == 'home':              # الألماسة تعكس ما حولها: سماءٌ مضيئة لا عتمة
        bg = s.world.node_tree.nodes['Background']
        for ln in list(bg.inputs['Color'].links): s.world.node_tree.links.remove(ln)
        bg.inputs['Color'].default_value = (.80, .90, 1, 1); bg.inputs['Strength'].default_value = .75
    area((-4, -3.5, 5), (0, 0, .8), 1.6, 230, (1, .97, .92)); area((5, -1.5, 3.2), (.3, 0, .8), 1, 120, (1, .92, .8), 4)
    area((0, 5, 3.6), (0, 0, 1), 5, 190, (.9, .95, 1), 1.0); area((0, -7, 1.0), (0, 0, 1), 5, 120, (1, .96, .9), 1.7)
    area((0, -7, -2.0), (0, 0, .8), 6, 85, (1, .90, .74), 1.8)            # وجه الذهب القائم يعكس ما تحته
    area((0, -.5, 6.5), (0, 0, .6), 3.4, 130, (1, .98, .95), .9)
    # الكاميرا تقترب حتى يملأ المشهد إطاره
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    from mathutils import Vector as Ve
    pts = []
    for o in s.objects:
        if o.type in ('MESH', 'CURVE', 'FONT'):
            e = o.evaluated_get(dg); me = e.to_mesh(); pts += [o.matrix_world @ v.co for v in me.vertices]; e.to_mesh_clear()
    fwd = Ve((0, 9.0, -2.6)).normalized(); rt = Ve((1, 0, 0)); up = rt.cross(fwd)
    xs = [p.dot(rt) for p in pts]; ys = [p.dot(up) for p in pts]; ds = [p.dot(fwd) for p in pts]
    cx, cy, cd = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, (max(ds) + min(ds)) / 2
    W_, H_ = max(xs) - min(xs), max(ys) - min(ys); c = rt * cx + up * cy + fwd * cd
    view = max(W_, H_ * w / h) * 1.045; dist = 11.0; k = cam(c - fwd * dist, c, 50); k.data.sensor_width = 36; k.data.lens = 36 * dist / view
    s.render.threads_mode = 'FIXED'; s.render.threads = 2
    render(f'{out}/{name}.png')


if __name__ == '__main__':
    out, sm, names = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    for nm in names or list(SC):
        try:
            one(nm, out, sm); print('OK', nm, flush=True)
        except Exception as ex:                      # noqa: BLE001
            import traceback; traceback.print_exc(); print('BAD', nm, repr(ex), flush=True)
