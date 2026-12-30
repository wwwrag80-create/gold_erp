import bpy, bmesh, math, random, sys
from mathutils import Vector
EXPO=0.0
FONT='/home/user/gold_erp/assets/fonts/IBMPlexSansArabic-Bold.ttf'
def reset(w,h,samples=96):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s=bpy.context.scene; s.render.engine='CYCLES'; s.cycles.device='CPU'
    s.cycles.samples=samples; s.cycles.use_denoising=True; s.cycles.denoiser='OPENIMAGEDENOISE'
    s.cycles.max_bounces=8; s.cycles.glossy_bounces=6; s.cycles.transmission_bounces=8
    s.cycles.sample_clamp_indirect=6
    s.render.film_transparent=True; s.render.resolution_x=w; s.render.resolution_y=h
    s.render.image_settings.file_format='PNG'; s.render.image_settings.color_mode='RGBA'
    s.render.image_settings.color_depth='8'; s.view_settings.view_transform='Filmic'
    s.view_settings.look='High Contrast'; s.view_settings.exposure=EXPO
    wd=bpy.data.worlds.new('w'); s.world=wd; wd.use_nodes=True
    n=wd.node_tree.nodes; l=wd.node_tree.links; n.clear()
    out=n.new('ShaderNodeOutputWorld'); bg=n.new('ShaderNodeBackground'); tc=n.new('ShaderNodeTexCoord')
    sep=n.new('ShaderNodeSeparateXYZ'); rmp=n.new('ShaderNodeValToRGB')
    l.new(tc.outputs['Generated'],sep.inputs[0]); l.new(sep.outputs['Z'],rmp.inputs[0]); l.new(rmp.outputs[0],bg.inputs[0]); l.new(bg.outputs[0],out.inputs[0])
    e=rmp.color_ramp.elements; e[0].position=0; e[0].color=(.02,.015,.01,1); e[1].position=1; e[1].color=(.55,.55,.6,1)
    m=e.new(.18); m.color=(.05,.04,.03,1); m=e.new(.42); m.color=(.16,.14,.13,1)
    bg.inputs[1].default_value=.9
    return s
def studio(s,sky=.52):
    """تصوير المجوهرات (5.12.146): محيطٌ أغمق وتباينٌ أعلى — المعدن يلمع بما
    يعكسه من فرقٍ بين الضوء والظلّ."""
    s.view_settings.look='Very High Contrast'
    for nd in s.world.node_tree.nodes:
        if nd.type=='BACKGROUND': nd.inputs[1].default_value=sky
def area(loc,target,size,power,color=(1,1,1),sy=None):
    d=bpy.data.lights.new('a','AREA'); d.energy=power; d.color=color; d.size=size
    if sy: d.shape='RECTANGLE'; d.size_y=sy
    o=bpy.data.objects.new('a',d); bpy.context.collection.objects.link(o); o.location=loc
    o.rotation_euler=(Vector(target)-Vector(loc)).to_track_quat('-Z','Y').to_euler(); return o
def cam(loc,target,lens=70):
    d=bpy.data.cameras.new('c'); d.lens=lens; o=bpy.data.objects.new('c',d); bpy.context.collection.objects.link(o)
    o.location=loc; o.rotation_euler=(Vector(target)-Vector(loc)).to_track_quat('-Z','Y').to_euler(); bpy.context.scene.camera=o; return o
def metal(name,col,rough=.2,bump=.0,scale=8):
    m=bpy.data.materials.new(name); m.use_nodes=True; nt=m.node_tree; p=nt.nodes['Principled BSDF']
    p.inputs['Base Color'].default_value=(*col,1); p.inputs['Metallic'].default_value=1; p.inputs['Roughness'].default_value=rough
    if bump:
        t=nt.nodes.new('ShaderNodeTexNoise'); t.inputs['Scale'].default_value=scale; t.inputs['Detail'].default_value=6
        b=nt.nodes.new('ShaderNodeBump'); b.inputs['Strength'].default_value=bump; b.inputs['Distance'].default_value=.02
        nt.links.new(t.outputs['Fac'],b.inputs['Height']); nt.links.new(b.outputs[0],p.inputs['Normal'])
        r=nt.nodes.new('ShaderNodeMapRange'); r.inputs['To Min'].default_value=rough*.7; r.inputs['To Max'].default_value=rough*1.35
        nt.links.new(t.outputs['Fac'],r.inputs['Value']); nt.links.new(r.outputs[0],p.inputs['Roughness'])
    return m
GOLD={18:(.92,.56,.21),21:(.94,.53,.13),22:(.96,.52,.10),24:(1.0,.52,.065)}
def smooth(o,seg=5,w=.05):
    b=o.modifiers.new('b','BEVEL'); b.width=w; b.segments=seg; b.limit_method='ANGLE'; b.angle_limit=math.radians(28)
    for f in o.data.polygons: f.use_smooth=True
    bpy.context.view_layer.objects.active=o
def text(s,size,mat,ext=.004,font=FONT):
    c=bpy.data.curves.new('t','FONT'); c.body=s; c.size=size; c.extrude=ext; c.bevel_depth=.0025; c.bevel_resolution=2
    c.align_x='CENTER'; c.align_y='CENTER'
    try: c.font=bpy.data.fonts.load(font,check_existing=True)
    except Exception as e: print(e)
    o=bpy.data.objects.new('t',c); bpy.context.collection.objects.link(o); o.data.materials.append(mat); return o
def ingot(mat,txt=None,tm=None,L=2.5,W=1.05,H=.5,t=.15):
    """سبيكة: قاعدةٌ أعرض من وجهها، ووجهٌ غائر عليه الختم."""
    bm=bmesh.new()
    def ring(l,w,z): return [bm.verts.new((sx*l/2,sy*w/2,z)) for sx,sy in ((-1,-1),(1,-1),(1,1),(-1,1))]
    a=ring(L,W,0); b=ring(L-2*t,W-2*t*.85,H); m=.11
    c=ring(L-2*t-2*m,W-2*t*.85-2*m,H); d=ring(L-2*t-2*m-.05,W-2*t*.85-2*m-.05,H-.045)
    bm.faces.new(a[::-1]); bm.faces.new(d)
    for u,v in ((a,b),(b,c),(c,d)):
        for i in range(4): bm.faces.new((u[i],u[(i+1)%4],v[(i+1)%4],v[i]))
    me=bpy.data.meshes.new('i'); bm.normal_update(); bm.to_mesh(me); o=bpy.data.objects.new('ing',me)
    bpy.context.collection.objects.link(o); me.materials.append(mat); smooth(o,5,.035)
    root=bpy.data.objects.new('r',None); bpy.context.collection.objects.link(root); o.parent=root
    for s,sz,x,y in (txt or []):
        q=text(s,sz,tm or mat); q.location=(x,y,H-.045); q.parent=root
    return root
def grain(mat,loc,r):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3,radius=r,location=loc); o=bpy.context.object
    for v in o.data.vertices:
        k=1+.18*math.sin(v.co.x*40+loc[0]*9)+.14*math.sin(v.co.y*37+loc[1]*7); v.co*=k
    o.scale=(1,1,.72)
    for f in o.data.polygons: f.use_smooth=True
    o.data.materials.append(mat); return o
def render(path):
    bpy.context.scene.render.filepath=path; bpy.ops.render.render(write_still=True)
