from lib3d import *  # noqa: F403
mode,out,sm=sys.argv[-3],sys.argv[-2],int(sys.argv[-1])
s=reset(960,400,sm)
studio(s)
G=metal('g',(.95,.56,.13),.13,.05,9); G2=metal('g2',(.95,.60,.2),.26,.25,26)
def torus(loc,rot,R,r,mat=G,sx=1,sz=1):
    bpy.ops.mesh.primitive_torus_add(major_radius=R,minor_radius=r,major_segments=160,minor_segments=28,location=loc,rotation=[math.radians(x) for x in rot]); o=bpy.context.object
    o.scale=(1,1,sz)
    for f in o.data.polygons: f.use_smooth=True
    o.data.materials.append(mat); return o
def gem_mat(col=(1,1,1),ior=2.42):
    m=bpy.data.materials.new('d'); m.use_nodes=True; p=m.node_tree.nodes['Principled BSDF']; p.inputs['Base Color'].default_value=(*col,1); p.inputs['Roughness'].default_value=0; p.inputs['Transmission Weight'].default_value=1; p.inputs['IOR'].default_value=ior; return m
D=gem_mat(); EM=gem_mat((.02,.42,.16),1.58)
def brilliant(loc,r,mat,rot=(0,0,0)):
    bm=bmesh.new(); n=16
    def ring(R,z,o=0): return [bm.verts.new((R*math.cos(2*math.pi*(i+o)/n),R*math.sin(2*math.pi*(i+o)/n),z)) for i in range(n)]
    t=ring(.56*r,.34*r); m=ring(.82*r,.22*r,.5); g=ring(r,.03*r); g2=ring(r,-.03*r); c=bm.verts.new((0,0,-.86*r)); p=ring(.52*r,-.42*r,.5)
    bm.faces.new(t)
    for i in range(n):
        j=(i+1)%n
        bm.faces.new((t[i],m[i],t[j])); bm.faces.new((m[i],g[j],t[j])); bm.faces.new((m[i],g[i],g[j])); bm.faces.new((t[i],g[i],m[i]))
        bm.faces.new((g[i],g2[i],g2[j],g[j])); bm.faces.new((g2[i],p[i],g2[j])); bm.faces.new((p[i],p[j],g2[j])); bm.faces.new((p[i],c,p[j]))
    bmesh.ops.recalc_face_normals(bm,faces=bm.faces); me=bpy.data.meshes.new('b'); bm.to_mesh(me); o=bpy.data.objects.new('b',me); bpy.context.collection.objects.link(o); me.materials.append(mat); o.location=loc; o.rotation_euler=[math.radians(x) for x in rot]; return o
def ball(loc,r,mat=G):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r,location=loc,segments=24,ring_count=16); o=bpy.context.object
    for f in o.data.polygons: f.use_smooth=True
    o.data.materials.append(mat); return o
def ring(loc,rot,gem=D,R=.62,r=.075,gr=.27):
    root=bpy.data.objects.new('r',None); bpy.context.collection.objects.link(root)
    t=torus((0,0,0),(90,0,0),R,r,G,sz=1.35); t.parent=root
    b=brilliant((0,0,R+.27),gr,gem); b.parent=root
    for a in range(6):
        x,y=gr*.93*math.cos(a*math.pi/3),gr*.93*math.sin(a*math.pi/3)
        bpy.ops.mesh.primitive_cylinder_add(radius=.026,depth=.36,location=(x*.82,y*.82,R+.17)); c=bpy.context.object; c.rotation_euler=(-math.atan2(y*.36,.36)*1.0,math.atan2(x*.36,.36),0); c.data.materials.append(G); c.parent=root
        k=ball((x,y,R+.33),.036); k.parent=root
    for sg in (-1,1):
        for i in range(5):
            a=math.pi/2+sg*(.42+.15*i); q=brilliant(((R+r*.98)*math.cos(a),0,(R+r*.98)*math.sin(a)),.055,D,(0,90-math.degrees(a),0)); q.parent=root
    root.location=loc; root.rotation_euler=[math.radians(x) for x in rot]; return root
def chain(pts,r=.085,w=.022,step=.115):
    from mathutils.geometry import interpolate_bezier
    P=[Vector(p) for p in pts]; path=[]
    for i in range(len(P)-1):
        a,b=P[i],P[i+1]; pa=P[i-1] if i else a; nb=P[i+2] if i+2<len(P) else b
        path+=interpolate_bezier(a,a+(b-pa)/6*1.0,b-(nb-a)/6*1.0,b,120)[:-1]
    d=0; last=path[0]; k=0; bpy.ops.mesh.primitive_torus_add(major_radius=r,minor_radius=w,major_segments=28,minor_segments=10); base=bpy.context.object
    for f in base.data.polygons: f.use_smooth=True
    base.data.materials.append(G)
    for i in range(1,len(path)):
        d+=(path[i]-last).length; last=path[i]
        if d>=step:
            d=0; o=bpy.data.objects.new('l',base.data); bpy.context.collection.objects.link(o); t=(path[i]-path[i-1]).normalized()
            o.scale=(1.35,.86,1); o.location=path[i]+Vector((0,0,.045)); o.rotation_euler=(math.radians(68 if k%2 else 18),0,math.atan2(t.y,t.x)); k+=1
    base.location=(0,0,-50)
def bangle(loc,rot,R=.92): 
    o=torus(loc,rot,R,.062,G,sz=1.5); q=torus(loc,rot,R,.064,G2,sz=.7); return o
if mode=='sale':
    bangle((-1.65,.55,.10),(3,2,0)); bangle((-1.58,.50,.29),(-4,3,0)); bangle((-1.70,.52,.47),(5,-4,0)); 
    b=bangle((-1.05,.95,.92),(76,0,24)); 
    ring((.42,-.62,.70),(-16,0,26)); ring((1.38,-.95,.15),(82,0,-38),D,.5,.06,.2)
    chain([(-.1,1.35,0),(.7,.62,0),(1.7,1.15,0),(2.75,.75,0),(3.1,-.15,0),(2.45,-.75,0),(2.05,-.2,0),(2.6,.25,0)])
    b=brilliant((2.62,.30,.13),.22,EM,(0,0,0)); torus((2.62,.30,.12),(0,0,0),.235,.035)
    for i in range(16): brilliant((2.62+.31*math.cos(i*math.pi/8),.30+.31*math.sin(i*math.pi/8),.10),.05,D)
    torus((2.62,.30,.07),(0,0,0),.31,.04)
else:
    # المشتريات: علبة مجوهرات مفتوحة وأساور داخلة
    vel=bpy.data.materials.new('v'); vel.use_nodes=True; p=vel.node_tree.nodes['Principled BSDF']; p.inputs['Base Color'].default_value=(.012,.045,.10,1); p.inputs['Roughness'].default_value=.85; p.inputs['Sheen Weight'].default_value=.8
    lea=bpy.data.materials.new('l'); lea.use_nodes=True; p=lea.node_tree.nodes['Principled BSDF']; p.inputs['Base Color'].default_value=(.01,.025,.055,1); p.inputs['Roughness'].default_value=.32; p.inputs['Coat Weight'].default_value=.5
    def box(loc,size,mat,rot=(0,0,0),bv=.05):
        bpy.ops.mesh.primitive_cube_add(size=1,location=loc,rotation=[math.radians(x) for x in rot]); o=bpy.context.object; o.scale=size; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True); o.data.materials.append(mat); smooth(o,4,bv); return o
    box((.2,.35,.25),(2.7,1.7,.5),lea); box((.2,.35,.51),(2.45,1.45,.05),vel,bv=.02); box((.2,1.28,1.15),(2.7,.16,1.5),lea,(-14,0,0)); box((.2,1.18,1.13),(2.4,.05,1.22),vel,(-14,0,0),.02)
    for x0 in (-1.17,1.57): pass
    torus((-.35,.35,.60),(2,0,0),.60,.055,G,sz=1.5); torus((-.35,.35,.74),(-3,3,0),.60,.055,G2,sz=1.5); torus((-.33,.34,.88),(3,-3,0),.60,.055,G,sz=1.5)
    ring((.95,.18,1.02),(-14,0,22),EM,.46,.06,.22)
    ring((-2.05,-.55,.60),(-14,0,-24),D,.55,.065,.24)
    chain([(1.9,.2,0),(2.6,.55,0),(3.0,-.05,0),(2.4,-.6,0),(1.6,-.85,0),(.8,-1.0,0),(-.1,-.95,0)])
    b=brilliant((-.25,-.98,.13),.2,D); torus((-.25,-.98,.12),(0,0,0),.215,.035); torus((-.25,-.98,.07),(0,0,0),.29,.035)
bpy.ops.mesh.primitive_plane_add(size=30); bpy.context.object.is_shadow_catcher=True
area((-4,-3.5,5),(0,0,0),1.6,200,(1,.97,.92)); area((5,-1,3.2),(0.5,0,.2),.8,95,(1,.92,.8),4); area((0,5,3.4),(0,0,.4),5,170,(.9,.95,1),1.0)
area((0,-6,.9),(0,0,.3),5,34,(1,.95,.88),.35); area((0,0,6.5),(0,0,0),3.4,130,(1,.98,.95),.9); area((-2,-6,6),(0,0,.5),.5,70); area((3,-6,5),(0,0,.5),.4,60)
cam((-.3,-9.4,6.4),(.50 if mode=='sale' else .30,0,.62 if mode=='sale' else .80),51 if mode=='sale' else 47)
render(out)
