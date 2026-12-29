"""CadQuery 2.8.0, mm. Camera and ToF dimensions remain provisional."""
from pathlib import Path
import cadquery as cq
import json
OUT=Path(__file__).resolve().parent
W,H,D=42.,66.,22.
LENS_Y=-12.; LENS_D=14.
TAPE=0.5; CAMERA_DEPTH=11.0
# STEP processor top is z=-0.85; camera back touches tape on that surface.
BOARD_Z=CAMERA_DEPTH+TAPE+0.85
TOF_Y=16.; TOF_W=TOF_H=25.; TOF_SEAT=4.5
core=cq.importers.importStep(str(OUT/'LicheeRV_Nano_W_Step.step')).rotate((0,0,0),(0,0,1),90).translate((0,LENS_Y,BOARD_Z))
solids=core.solids().vals()
def box(w,h,d,x=0,y=0,z=0):
 return cq.Workplane('XY').box(w,h,d,centered=(True,True,False)).translate((x,y,z))
def cyl(r,d,x,y,z=0):
 return cq.Workplane('XY').circle(r).extrude(d).translate((x,y,z))
def rounded(w,h,d,z=0): return box(w,h,d,z=z).edges('|Z').fillet(3)
front=rounded(W,H,D).cut(box(W-4,H-4,D,z=2))
front=front.cut(cyl(LENS_D/2,4,0,LENS_Y,-1)).cut(box(12.7,5.7,4,0,TOF_Y,-1))
# Board short axis is now X. STEP board center before rotation: x=3.429.
for bw,bh,cy,seat in [(22.86,35.56,LENS_Y+3.429,BOARD_Z),(TOF_W,TOF_H,TOF_Y,TOF_SEAT)]:
 for sign in [-1,1]:
  front=front.union(box(2.5,bh+1,seat-2,sign*(bw/2-.5),cy,2))
  front=front.union(box(1.5,bh+1,seat,sign*(bw/2+1),cy,2))
 for sign in [-1,1]:
  for x in [-bw/2+4,bw/2-4]: front=front.union(box(5,1.5,seat,x,cy+sign*(bh/2+1),2))
fasteners=[(x,y) for x in [-16.5,16.5] for y in [-28.5,28.5]]
for x,y in fasteners: front=front.union(cyl(4,D-2,x,y,2)).cut(cyl(1.05,10,x,y,D-10))
# Remove actual component bounding envelopes plus 0.2 mm from cradle.
# PCB itself excluded: shelves support its face. Preserve nominal PCB outline.
keepouts=[]
for i,s in enumerate(solids):
 if i==511: continue
 b=s.BoundingBox();keepouts.append(box(b.xlen+.4,b.ylen+.4,b.zlen+.4,(b.xmin+b.xmax)/2,(b.ymin+b.ymax)/2,b.zmin-.2).val())
front=front.cut(cq.Compound.makeCompound(keepouts))
# USB-C on rotated +Y edge; accessible through upper wall via a plug tunnel.
usb=solids[235].BoundingBox()
front=front.cut(box(12, H/2-usb.ymin+2,7,0,(H/2+usb.ymin)/2,BOARD_Z-1.5))
back=rounded(W,H,2.5,D)
lip=box(W-4.6,H-4.6,2,z=D-2).cut(box(W-7.6,H-7.6,3,z=D-2.5))
for x,y in fasteners: lip=lip.cut(cyl(4.3,4,x,y,D-3))
back=back.union(lip)
for x,y in fasteners: back=back.cut(cyl(1.4,5,x,y,D-2)).cut(cyl(2.6,1.3,x,y,D+1.2))
for y in [-23,-17,-11,-5]: back=back.cut(box(18,2,4,0,y,D-.5))
# Camera proxy: tape to processor, 18 mm board at rear, narrower lens barrel.
camera=box(18,18,1,0,LENS_Y,CAMERA_DEPTH-1).union(cyl(6.7,CAMERA_DEPTH-1,0,LENS_Y))
tape=box(8,8,TAPE,0,LENS_Y,CAMERA_DEPTH)
report={'envelope_mm':[W,H,D+2.5], 'lens_center_mm':[0,LENS_Y], 'pcb_front_z_mm':BOARD_Z,'camera_depth_assumed_mm':CAMERA_DEPTH,'tape_assumed_mm':TAPE,'core_source':'LicheeRV_Nano_W_Step.step'}
for name,part in [('front',front),('back',back)]:
 assert part.val().isValid() and len(part.solids().vals())==1,(name,len(part.solids().vals()))
 cq.exporters.export(part,str(OUT/f'{name}.step'));cq.exporters.export(part,str(OUT/f'{name}.stl'))
 re=cq.importers.importStep(str(OUT/f'{name}.step'));assert re.val().isValid()
 report[name]={'valid':True,'solid_count':len(re.solids().vals())}
for name,a,b in [('case',front,back),('camera_front',front,camera),('core_front',front,core),('core_back',back,core)]:
 v=a.intersect(b).val().Volume();report[name+'_interference_mm3']=v;assert v<1e-5,(name,v)
a=cq.Assembly(name='case');a.add(front,name='front');a.add(back,name='back');a.export(str(OUT/'assembly.step'))
a.add(core,name='reference_core_board');a.add(camera,name='ASSUMED_camera');a.add(tape,name='ASSUMED_tape');a.export(str(OUT/'fit_reference_assembly.step'))
(OUT/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
cq.exporters.export(front,str(OUT/'front_preview.svg'),opt={'width':900,'height':800,'projectionDir':(1,-1,-1),'showHidden':False})
print(json.dumps(report,indent=2))
