from lib3d import *  # noqa: F403
import numpy as np
out=sys.argv[-2]; sm=int(sys.argv[-1])
s=reset(960,400,sm)
studio(s)
# ورقةٌ مزخرفة مجرّدة (ليست عملةً حقيقية): زخرفة «جيوشيه» خضراء
def note():
    w,h=1024,480; y,x=np.mgrid[0:h,0:w].astype(np.float32); X=(x-w/2)/w*2; Y=(y-h/2)/h*2
    base=np.stack([.80-.10*Y*0,.90+0*X,.80+0*X],-1); ink=np.zeros((h,w),np.float32)
    for i in range(9):
        ph=i*.7; c=.5+.32*np.sin(X*7+ph)*np.cos(X*2.1+i); d=np.abs((Y*.5+.5)-c*.9); ink=np.maximum(ink,.55*np.exp(-(d*150)**2/3))
    for cx,cy,R in ((0,0,.62),(-.72,0,.34),(.72,0,.34)):
        r=np.hypot((X-cx)*w/h,(Y-cy)); a=np.arctan2(Y-cy,(X-cx)*w/h)
        for k in range(5):
            rr=R*(.42+.13*k+.06*np.sin(12*a+k)); ink=np.maximum(ink,.9*np.exp(-((r-rr)*95)**2))
        ink=np.maximum(ink,.35*(r<R*.36))
    m=.055; fr=(np.abs(X)>1-m*.9)|(np.abs(Y)>1-m*2); fr2=(np.abs(X)>1-m*.35)|(np.abs(Y)>1-m*.8)
    ink=np.where(fr&~fr2,.85,ink); col=np.array([.03,.27,.14]); 
    img=base*(1-ink[...,None])+col*ink[...,None]; img=np.concatenate([img,np.ones((h,w,1))],-1).astype(np.float32)
    im=bpy.data.images.new('n',w,h); im.pixels.foreach_set(img[::-1].ravel()); im.pack(); return im
def mat_note(im):
    m=bpy.data.materials.new('n'); m.use_nodes=True; nt=m.node_tree; p=nt.nodes['Principled BSDF']
    t=nt.nodes.new('ShaderNodeTexImage'); t.image=im; nt.links.new(t.outputs[0],p.inputs['Base Color']); p.inputs['Roughness'].default_value=.6; return m
def mat_edge():
    m=bpy.data.materials.new('e'); m.use_nodes=True; nt=m.node_tree; p=nt.nodes['Principled BSDF']; p.inputs['Roughness'].default_value=.75
    tc=nt.nodes.new('ShaderNodeTexCoord'); mp=nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value=(.15,.15,60); w=nt.nodes.new('ShaderNodeTexNoise'); w.inputs['Scale'].default_value=3; w.inputs['Detail'].default_value=3
    r=nt.nodes.new('ShaderNodeValToRGB'); e=r.color_ramp.elements; e[0].position=.35; e[0].color=(.17,.34,.22,1); e[1].position=.65; e[1].color=(.78,.88,.78,1)
    nt.links.new(tc.outputs['Object'],mp.inputs[0]); nt.links.new(mp.outputs[0],w.inputs[0]); nt.links.new(w.outputs['Fac'],r.inputs[0]); nt.links.new(r.outputs[0],p.inputs['Base Color']); return m
NM=mat_note(note()); EM=mat_edge()
bm_=bpy.data.materials.new('band'); bm_.use_nodes=True; q=bm_.node_tree.nodes['Principled BSDF']; q.inputs['Base Color'].default_value=(.80,.60,.22,1); q.inputs['Metallic'].default_value=.9; q.inputs['Roughness'].default_value=.3
def bundle(loc,rot,L=2.3,W=1.08,H=.34):
    root=bpy.data.objects.new('r',None); bpy.context.collection.objects.link(root)
    bpy.ops.mesh.primitive_cube_add(size=1); o=bpy.context.object; o.scale=(L,W,H); o.location=(0,0,H/2); bpy.ops.object.transform_apply(location=False,scale=True)
    o.data.materials.append(EM); o.data.materials.append(NM)
    uv=o.data.uv_layers.active.data
    for f in o.data.polygons:
        if abs(f.normal.z)>.9:
            f.material_index=1
            for li in f.loop_indices:
                v=o.data.vertices[o.data.loops[li].vertex_index].co; uv[li].uv=(v.x/L+.5,v.y/W+.5)
    b=o.modifiers.new('b','BEVEL'); b.width=.018; b.segments=3
    o.parent=root
    bpy.ops.mesh.primitive_cube_add(size=1); k=bpy.context.object; k.scale=(.34,W+.018,H+.018); k.location=(0,0,H/2); k.data.materials.append(bm_); k.parent=root
    b=k.modifiers.new('b','BEVEL'); b.width=.02; b.segments=3
    root.location=loc; root.rotation_euler=(0,0,math.radians(rot)); return root
bundle((-.75,.55,0),6); bundle((-.72,.55,.35),3); bundle((-.66,.58,.70),8)
bundle((1.55,.75,0),-7); bundle((1.5,.72,.35),-3)
bundle((.35,-.72,0),-10)
G=metal('g',(.95,.56,.12),.2); SV=metal('s',(.82,.83,.86),.2)
def coin(mat,loc,rot=(0,0,0),r=.36,h=.075):
    bm=bmesh.new(); n=96; prof=[(0,h/2-.022),(r*.80,h/2-.022),(r*.84,h/2),(r*.97,h/2),(r,h/2-.012),(r,-h/2+.012),(r*.97,-h/2),(0,-h/2)]
    vs=[]
    for i in range(n):
        a=2*math.pi*i/n; vs.append([bm.verts.new((R*math.cos(a)*(1+(.008*(i%2) if R==r else 0)),R*math.sin(a)*(1+(.008*(i%2) if R==r else 0)),z)) for R,z in prof[1:-1]])
    for i in range(n):
        j=(i+1)%n
        for k in range(len(vs[0])-1): bm.faces.new((vs[i][k],vs[i][k+1],vs[j][k+1],vs[j][k]))
    bm.faces.new([v[0] for v in vs][::-1] if False else [v[0] for v in vs]); bm.faces.new([v[-1] for v in vs][::-1])
    # نجمةٌ ثمانية على الوجه
    pts=[]; 
    for i in range(16):
        a=math.pi*i/8; R=r*(.62 if i%2==0 else .44); pts.append((R*math.cos(a),R*math.sin(a)))
    z0,z1=h/2-.022,h/2-.004; lo=[bm.verts.new((x,y,z0)) for x,y in pts]; hi=[bm.verts.new((x*.93,y*.93,z1)) for x,y in pts]
    bm.faces.new(hi)
    for i in range(16): bm.faces.new((lo[i],lo[(i+1)%16],hi[(i+1)%16],hi[i]))
    bmesh.ops.recalc_face_normals(bm,faces=bm.faces); me=bpy.data.meshes.new('c'); bm.to_mesh(me); o=bpy.data.objects.new('c',me); bpy.context.collection.objects.link(o); me.materials.append(mat)
    o.location=loc; o.rotation_euler=[math.radians(x) for x in rot]; return o
random.seed(2)
for i in range(7): coin(G,(2.35+random.uniform(-.03,.03),-.62+random.uniform(-.03,.03),.04+i*.077),(0,0,i*23))
for i in range(4): coin(SV,(-1.62+random.uniform(-.03,.03),-.80+random.uniform(-.03,.03),.04+i*.077),(0,0,i*31))
coin(G,(-2.35,-.55,.04)); coin(SV,(3.05,-.95,.04),(0,0,20)); coin(G,(1.62,-1.18,.04),(0,0,9)); coin(G,(-1.05,-1.22,.13),(18,-8,0))
bpy.ops.mesh.primitive_plane_add(size=30); bpy.context.object.is_shadow_catcher=True
area((-4,-3.5,5),(0,0,0),2.6,190,(1,.97,.92)); area((5,-1,3.2),(0.5,0,.2),1.0,85,(1,.92,.8),4); area((0,5,3.4),(0,0,.4),5,150,(.9,.95,1),1.0)
area((0,-6,.9),(0,0,.3),5,26,(1,.95,.88),.35); area((0,0,6.5),(0,0,0),3.4,130,(1,.98,.95),1.1)
cam((-.4,-8.8,6.9),(.36,-.05,.33),58)
render(out)
