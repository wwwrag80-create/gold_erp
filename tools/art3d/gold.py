from lib3d import *  # noqa: F403
k=int(sys.argv[-3]); out=sys.argv[-2]; sm=int(sys.argv[-1])
W,H=960,400
s=reset(W,H,sm)
g=metal('g',GOLD[k],.17,.12,5); g2=metal('g2',GOLD[k],.23,.18,7); tm=metal('t',tuple(c*.13 for c in GOLD[k]),.45)
std={18:'750',21:'875',22:'916',24:'999'}[k]
a=ingot(g,[(f'{k}K',.50,-.52,0),(std,.27,.55,.13),('FINE GOLD',.115,.55,-.17)],tm)
a.location=(.15,-.75,0); a.rotation_euler=(0,0,math.radians(-9))
b=ingot(g2,[(f'{k}K',.42,-.5,0),(std,.25,.5,0)],tm); b.location=(-.55,.62,0); b.rotation_euler=(0,0,math.radians(5))
c=ingot(g,[(f'{k}K',.42,-.5,0),(std,.25,.5,0)],tm); c.location=(1.75,.68,0); c.rotation_euler=(0,0,math.radians(-4))
d=ingot(g2,[(f'{k}K',.42,-.5,0),(std,.25,.5,0)],tm); d.location=(.62,.72,.5); d.rotation_euler=(0,0,math.radians(3))
random.seed(4)
for i in range(26):
    x=random.choice([random.uniform(-2.7,-1.45),random.uniform(1.75,3.2)]); y=random.uniform(-1.35,-.45); r=random.uniform(.05,.12)
    grain(g,(x,y,r*.7),r)
bpy.ops.mesh.primitive_plane_add(size=30); fl=bpy.context.object; fl.is_shadow_catcher=True
# استوديو تصوير المجوهرات (5.12.146): محيطٌ داكن ونوافذ ضوءٍ واضحة الحدّ —
# الذهب مرآةٌ، فلونه من تباين ما يعكسه لا من شدّة الضوء
studio(s,.34)
area((-4.5,-2.5,5.2),(0,0,0),1.7,230,(1,.95,.86),3.2); area((5.2,-.6,3.4),(0.5,0,.2),.7,120,(1,.90,.74),4.5)
area((0,5.2,3.8),(0,0,.4),6,210,(1,.96,.90),.7); area((0,-7,1.1),(0,0,.3),6,46,(1,.90,.74),.30)
area((-1.2,.4,6.4),(0,0,0),3.8,95,(1,.95,.88),.55); area((1.6,-3.6,5.6),(0.4,-.5,.3),.35,34,(1,.96,.9))
cam((-.5,-8.8,6.7),(.40,-.02,.33),59)
render(out)
