"""Paint eight flat, registered views of the village props from their original drawings.

All dimensions below are source pixels. The small construction models exist only in
this script. The final atlases are ordinary nearest-neighbour RGBA illustrations.
"""
import json
import math
import re
import struct
import sys
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FORD = ROOT/'Agents Arena/Assets/Art/Ford'
DEST = ROOT/'Agents Arena/Assets/FordFlat/Resources/FordFlat/Objects'
META = ROOT/'Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels/Market-Cart.png.meta'
sys.path.insert(0, str(HERE.parent/'ford-orbit'))
from landscape import ase_frame
from prop_forms import draw_prop


def originals():
    data = (FORD/'Map/VillageGeometry.bytes').read_bytes()
    assert data[:4] == b'FRD1'
    offset = 8
    for _ in range(struct.unpack_from('<I',data,4)[0]):
        length = data[offset]
        name = data[offset+1:offset+1+length].decode()
        offset += length+1
        width,height,count = struct.unpack_from('<HHi',data,offset)
        vertices = np.frombuffer(data,'<f4',count=count*6,offset=offset+8).reshape(-1,3,6)
        offset += 8+count*24
        if (FORD/'Objects'/(name+'.aseprite')).is_file():
            yield name,width,height,vertices


class Illustration:
    def __init__(self, frame):
        self.frame = frame
        self.w,self.h = frame.size
        self.faces = []
        self.paper = np.array(frame)
        indices = distance_transform_edt(self.paper[:,:,3]==0,return_distances=False,return_indices=True)
        self.filled = self.paper[tuple(indices)]
        self.rail = 0

    def face(self, points, uv=None, tone=1., fill=False, pigment=None):
        pts = np.array(points)
        uv = np.array(uv) if uv is not None else np.stack([pts[:,0]+self.w/2,self.h+pts[:,1]-pts[:,2]],-1)
        for i in range(1,len(pts)-1):
            ids=[0,i,i+1]
            self.faces.append((pts[ids],uv[ids],tone,fill,self.rail,pigment))

    def panel(self, rect, y, tone=1.):
        l,t,r,b = rect
        self.face([(x-self.w/2,y,y+self.h-v) for x,v in [(l,t),(r,t),(r,b),(l,b)]],tone=tone)

    def block(self,l,t,r,b,y,thickness,side=None,cap=None):
        # Front measured in the original drawing; other surfaces have their own wood or metal samples.
        x0,x1=l-self.w/2,r-self.w/2
        z0,z1=self.h+y-b,self.h+y-t
        rear=y-thickness
        self.panel((l,t,r,b),y)
        def swatch(rect):
            a,p,q,d=rect
            return [(a,p),(q,p),(q,d),(a,d)]
        self.face([(x1,rear,z1),(x0,rear,z1),(x0,rear,z0),(x1,rear,z0)],swatch((l,t,r,b)),.88)
        for x,shade in [(x0,.84),(x1,.94)]:
            self.face([(x,y,z1),(x,rear,z1),(x,rear,z0),(x,y,z0)],swatch(side or (l+1,t,min(l+4,r),b)),shade,True)
        self.face([(x0,rear,z1),(x1,rear,z1),(x1,y,z1),(x0,y,z1)],swatch(cap or (l,t,r,min(t+3,b))),1.04,True)

    def deck(self,rect,z,shade=1.):
        l,t,r,b=rect
        self.face([(x-self.w/2,v-self.h+z,z) for x,v in ((l,t),(r,t),(r,b),(l,b))],tone=shade)


def model_for(name,original,geometry):
    model=Illustration(original)
    model.bridge=name in ('Footbridge','RepairBridge')
    draw_prop(model,name)
    return model


def project(points,bearing):
    a=math.radians(bearing*45); c,s=round(math.cos(a),12),round(math.sin(a),12)
    x,y,z=points.T
    far=s*x+c*y
    return np.stack([c*x-s*y,far-z,far+z],-1)


def raster(model,bearing,width,height,pivot, *, hull=False, register=None):
    pixels=np.zeros((height,width,4),'u1')
    depth=np.full((height,width),-1e8)
    back=np.full((height,width),1e8)
    rails=np.zeros((height,width),'u1')
    departure=abs((bearing+4)%8-4)*math.pi/4
    front_weight=max(0.,1.-departure/(math.pi/4))
    for vertices,uv,shade,fill,rail,pigment in model.faces:
        pts=project(vertices,bearing)
        pts[:,:2]+=pivot
        (ax,ay,az),(bx,by,bz),(cx,cy,cz)=pts
        det=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy)
        if abs(det)<1e-6:continue
        l,t=np.maximum(0,np.floor(pts[:,:2].min(axis=0))).astype(int)
        r,b=np.minimum((width,height),np.ceil(pts[:,:2].max(axis=0))).astype(int)
        if r<=l or b<=t:continue
        py,px=np.mgrid[t:b,l:r]+.5
        a=((by-cy)*(px-cx)+(cx-bx)*(py-cy))/det
        v=((cy-ay)*(px-cx)+(ax-cx)*(py-cy))/det
        q=1-a-v
        sample=uv[0]*a[:,:,None]+uv[1]*v[:,:,None]+uv[2]*q[:,:,None]
        ix=np.clip(np.floor(sample[:,:,0]).astype(int),0,model.w-1)
        iy=np.clip(np.floor(sample[:,:,1]).astype(int),0,model.h-1)
        if pigment is not None:
            color=np.empty((*ix.shape,4),'u1')
            color[:]=pigment
        else:
            color=(model.filled if fill else model.paper)[iy,ix].copy()
        z=a*az+v*bz+q*cz
        old=depth[t:b,l:r]
        covered=(np.minimum(np.minimum(a,v),q)>=-1e-7)&(color[:,:,3]>0)
        color[:,:,:3]=np.clip(color[:,:,:3].astype(float)*shade,0,255).astype('u1')
        if register is not None:
            # Repaint only first-visible surfaces in the approved front camera.
            # Roofs, wheels and posts behind those surfaces retain separate UVs.
            point=vertices[0]+(vertices[1]-vertices[0])*v[:,:,None]+(vertices[2]-vertices[0])*q[:,:,None]
            ux=np.floor(point[:,:,0]+model.w/2+.000001).astype(int)
            uy=np.floor(model.h+point[:,:,1]-point[:,:,2]+.000001).astype(int)
            valid=(ux>=0)&(uy>=0)&(ux<model.w)&(uy<model.h)
            clipped_x=np.clip(ux,0,model.w-1);clipped_y=np.clip(uy,0,model.h-1)
            if front_weight>0:
                # Reveal hidden side material at the physical parallax rate.
                # At the first few degrees through a spoke or a twisted branch
                # only a narrow sliver of the previously hidden surface enters.
                outside=np.hypot(ux-clipped_x,uy-clipped_y)
                source_gap=register.gap[clipped_y,clipped_x]+outside
                front_y=register.front[clipped_y,clipped_x]
                relief=(np.abs(point[:,:,1]-front_y)+1.25)*math.tan(departure)
                relief+=(1-front_weight)**2*max(model.w,model.h)
                covered &= source_gap<=relief+.03
            ux=clipped_x;uy=clipped_y
            face=valid&(model.paper[uy,ux,3]>0)&(abs(point[:,:,1]+point[:,:,2]-register.reference[uy,ux])<.8)
            color[face]=model.paper[uy,ux][face]

        if hull:
            rear=back[t:b,l:r]
            np.minimum(rear,z,out=rear,where=covered)
        visible=covered&(z>=old-1e-6)
        old[visible]=z[visible]
        pixels[t:b,l:r][visible]=color[visible]
        rails[t:b,l:r][visible]=rail
    return pixels,rails,depth,back


# Each ground patch is (left, back, right, front, oval), in native map pixels.
# Compound shapes preserve the open track between the shafts, the walkable
# bridge deck, and the gap between the basket and the flour sacks.
GROUND_PATCHES = {
    'Fence':[(-20,-8.8,20,-6,False)]+[(x-2.8,-8.8,x+2.8,-3.4,True) for x in (-18,0,18)],
    'Cart':[(-25,-28,9,-2.4,False),(8,-15.9,26,-13.6,False),(8,-6.2,26,-4,False)],
    'Sawhorse':[(-16,-19.4,16,-2.1,False)],
    'Boulder':[(-15.2,-27.2,14.6,.3,True),(-17.8,-10.4,-5.2,-1,True),(5,-12.2,18.6,-2.4,True)],
    'Woodpile':[(-21,-30.6,22,-3.1,False)],
    'FallenTrunk':[(-24.4,-18.8,24.8,-1.8,True)],
    'BarleySheaf':[(-10.6,-24.2,10.6,-3.8,True)],
    'Supplies':[(-15.7,-11.3,-4.8,-.4,True),(-3.2,-8.8,7.8,-.7,True),(2.3,-16.7,13.8,-6.3,True)],
    'Rowboat':[(-14,-29.3,.5,-17.4,True),(-10,-26,6,-11.1,True),(-4,-21,11.4,-7.5,True)],
    'LampPost':[(-3.1,-7,-1.2,-5.2,False)],
    'GraveMarker':[(-9.5,-13,8.5,-7,False)],
    'Well':[(-17.25,-34.6,16.2,-1.4,True)],
}
for bridge_name in ('Footbridge','RepairBridge'):
    GROUND_PATCHES[bridge_name]=[
        box for y in (-46,-7.7) for box in [
            (-65.5,y-2.5,66,y,False),(-76,y-1.2,-60,y+3,False),(59,y-1.2,75,y+3,False)
        ]
    ]


def patch_bounds(patches):
    return [min(p[0] for p in patches),min(p[1] for p in patches),
            max(p[2] for p in patches),max(p[3] for p in patches)]


class RegisteredModel:
    """Fit visible original paint to the first surface of its construction.
    
    Transparent holes in the front illustration do not describe the side or
    rear of an object. Each of those surfaces has its own illustrated material.
    Missing front strokes inherit only the depth of their nearest support.
    """
    def __init__(self, model):
        self.model = model
        w,h = model.w,model.h
        guide,_,near,far = raster(model,0,w,h,(w/2,h),hull=True)
        known = (guide[:,:,3]>0)&(model.paper[:,:,3]>0)
        nearest = tuple(distance_transform_edt(~known,return_distances=False,return_indices=True))
        row = np.indices((h,w))[0]+.5-h
        # In the north view camera depth is y+z and screen row is y-z.
        self.front = ((near+row)*.5)[nearest]
        self.reference = near
        self.gap=distance_transform_edt(model.paper[:,:,3]==0)
        self.orphan = (model.paper[:,:,3]>0)&~known
        self.back = ((far+row)*.5)[nearest]
        self.back = np.minimum(self.back, self.front-1.0)

    def turn(self,bearing,w,h,pivot):
        original = self.model.paper
        sh,sw = original.shape[:2]
        im,rail,depth,_ = raster(self.model,bearing,w,h,pivot,register=self)
        screen_v,u = np.mgrid[0:h,0:w]+.5
        u-=pivot[0]; screen_v-=pivot[1]
        a=math.radians(45*bearing);s,c=round(math.sin(a),12),round(math.cos(a),12)
        departure=abs((bearing+4)%8-4)
        if 0<departure<.8:
            # Give fine original-only strokes their nearest physical support.
            # A front-facing brushstroke narrows progressively as it turns.
            sy,sx=np.nonzero(self.orphan)
            ground=self.front[sy,sx]
            zz=sh+ground-sy-.5
            wx=sx+.5-sw/2
            across=c*wx-s*ground+pivot[0]
            along=s*wx+c*ground
            row=np.floor(along-zz+pivot[1]).astype(int)
            col=np.floor(across).astype(int)
            thin=np.abs(col+.5-across)<.50*(1-(departure/.8)**2)
            for idx in np.flatnonzero(thin&(col>=0)&(col<w)&(row>=0)&(row<h)):
                yy,xx=row[idx],col[idx];d=along[idx]+zz[idx]
                if d>=depth[yy,xx]-.3:
                    depth[yy,xx]=d;im[yy,xx]=original[sy[idx],sx[idx]]
        if 0<departure<.625:
            # Expose a fraction of a texel at a time when an illustrated face
            # first turns away. Depth competition preserves the front pigment
            # on its own surface without projecting it onto the far wheel.
            sy,sx=np.nonzero((original[:,:,3]>0)&~self.orphan)
            ground=self.front[sy,sx]
            for dx,dy in ((-.23,-.23),(.23,.23),(0.,0.)):
                wx=sx+.5-sw/2+dx
                zz=sh+ground-sy-.5-dy
                along=s*wx+c*ground
                col=np.floor(c*wx-s*ground+pivot[0]).astype(int)
                row=np.floor(along-zz+pivot[1]).astype(int)
                d=along+zz
                valid=(col>=0)&(col<w)&(row>=0)&(row<h)
                idx=np.flatnonzero(valid)
                idx=idx[d[idx]>=depth[row[idx],col[idx]]-.75*(1-departure/.625)]
                # Multiple native texels can project onto one target texel.
                # Back-to-front writes leave the nearest visible brushstroke.
                idx=idx[np.argsort(d[idx],kind='stable')]
                yy,xx=row[idx],col[idx]
                depth[yy,xx]=np.maximum(depth[yy,xx],d[idx])
                im[yy,xx]=original[sy[idx],sx[idx]]
        if departure==0:
            # Composite the authentic painted elevation onto its physical depth.
            # Preserve anti-aliased ink, fine grass and the gaps between spokes.
            x0=int(pivot[0]-sw/2); y0=int(pivot[1]-sh)
            im[:]=0; im[y0:y0+sh,x0:x0+sw]=original
            painted=original[:,:,3]>0
            local_v=screen_v[y0:y0+sh,x0:x0+sw]
            depth[y0:y0+sh,x0:x0+sw]=np.where(painted,2*self.front-local_v,-1e8)
        visible=im[:,:,3]>0
        k=(depth+screen_v)*.5
        x=c*u+s*k;y=-s*u+c*k;z=k-screen_v
        source_x=np.floor(x+sw/2).astype(int);source_row=np.floor(y-z+sh).astype(int)
        post=(source_x<22)|(source_x>=136)
        if self.model.bridge:
            native=np.where((source_row<13)|(post&(source_row<18)),1,np.where((source_row>=44)|(post&(source_row>=37)),2,0))
            rail=np.where((departure==0)&visible,native,rail)
        lamp=np.zeros((h,w,4),'u1')
        glass=(rail==3)
        if departure==0:glass=(source_x>=21)&(source_x<=23)&(source_row>=15)&(source_row<20)
        lamp[visible&glass]=255
        contact=np.stack([x+128,y+128,z,im[:,:,3]],-1)
        contact=np.uint8(np.clip(np.rint(contact),0,255));contact[~visible]=0
        return im,rail,contact,lamp


def write_meta(path, linear=False):
    meta=Path(str(path)+'.meta')
    if meta.exists():return
    template=META.read_text()
    template=re.sub(r'guid: [a-f0-9]+','guid: '+uuid.uuid4().hex,template,count=1)
    template=template.replace('maxTextureSize: 2048','maxTextureSize: 8192')
    if linear:template=template.replace('sRGBTexture: 1','sRGBTexture: 0')
    meta.write_text(template)


def export():
    DEST.mkdir(parents=True,exist_ok=True)
    rows=[]
    for name,w,h,geometry in originals():
        path=FORD/'Objects'/(name+'.aseprite')
        phase_count=struct.unpack_from('<H',path.read_bytes(),6)[0]
        model=model_for(name,ase_frame(path),geometry)
        # The fitted outline can extend past a construction corner, e.g. a
        # broken twig behind the log. Include its true projected extent too.
        calibrated=RegisteredModel(model)
        sy,sx=np.where(model.paper[:,:,3]>0)
        corners=[]
        for near in (calibrated.front,calibrated.back):
            ground=near[sy,sx]
            for dx,dy in ((0,0),(0,1),(1,0),(1,1)):
                corners.append(np.stack([sx+dx-w/2,ground,h+ground-(sy+dy)],-1))
        verts=np.concatenate([face[0] for face in model.faces]+corners)
        # Every intermediate bearing must fit, including the long bridge on a
        # diagonal. The largest projection of a ground point is its radius.
        radius=np.hypot(verts[:,0],verts[:,1]);z=verts[:,2]
        extent=np.array([[-radius.max(),min((-radius-z).min(),-h)],
                         [radius.max(),max((radius-z).max(),0)],[-w/2,0],[w/2,0]])
        # Integral padding around the native canvas also preserves half-pixel
        # ground pivots on odd-width originals, without rounding the art itself.
        x0=math.floor(extent[:,0].min()+w/2)-2
        y0=math.floor(extent[:,1].min()+h)-2
        width=math.ceil(extent[:,0].max()+w/2)-x0+2
        height=math.ceil(extent[:,1].max()+h)-y0+2
        px,py=w/2-x0,h-y0
        sheets={key:Image.new('RGBA',(width*4,height*2*phase_count)) for key in (['','-NorthRail','-SouthRail'] if name.endswith('bridge') or name=='RepairBridge' else [''])}
        sheets['-LightFoot']=Image.new('RGBA',sheets[''].size)
        if name=='LampPost':sheets['-Emission']=Image.new('RGBA',sheets[''].size)
        for phase in range(phase_count):
            original=ase_frame(path,phase)
            if phase:model=model_for(name,original,geometry)
            fitted=RegisteredModel(model)
            for bearing in range(8):
                pixels,rail,contact,lamp=fitted.turn(bearing,width,height,(px,py))
                if bearing==0:
                    recovered=pixels[-y0:-y0+h,-x0:-x0+w]
                    if not np.array_equal(recovered,np.array(original)):
                        raise ValueError(f'{name}: fitted 3D front disagrees with source phase {phase}')
                pos=(bearing%4*width,(phase*2+bearing//4)*height)
                sheets[''].paste(Image.fromarray(pixels),pos)
                sheets['-LightFoot'].paste(Image.fromarray(contact),pos)
                if name=='LampPost' and phase>0:
                    sheets['-Emission'].paste(Image.fromarray(lamp),pos)
                for key,idx in [('-NorthRail',1),('-SouthRail',2)]:
                    if key in sheets:
                        sheets[key].paste(Image.fromarray(np.where((rail==idx)[:,:,None],pixels,0).astype('u1')),pos)
        for key,sheet in sheets.items():
            file=DEST/(name+key+'.png')
            sheet.save(file,optimize=True)
            write_meta(file,linear=key in ('-LightFoot','-Emission'))
        patches=GROUND_PATCHES[name]
        bounds={}
        if model.bridge:
            bounds['northRailBounds']=patch_bounds(patches[:3])
            bounds['southRailBounds']=patch_bounds(patches[3:])
        rows.append(dict(name=name,texture=name,width=width,height=height,pivotX=px,pivotY=py,
                         footprint=patch_bounds(patches),groundPatches=patches,**bounds,sourceWidth=w,sourceHeight=h,frontX=-x0,frontY=-y0,phases=phase_count,secondsPerPhase=.15))
    (DEST/'Drawings.json').write_text(json.dumps(dict(pixelsPerUnit=32,views=rows),indent=2)+'\n')


def paint_layers(output):
    """Keep the construction, unregistered pigment and final paint editable."""
    output.mkdir(parents=True,exist_ok=True)
    rows={row['name']:row for row in json.loads((DEST/'Drawings.json').read_text())['views']}
    for name,_,_,geometry in originals():
        row=rows[name]
        w,h=row['width'],row['height'];pivot=(row['pivotX'],row['pivotY'])
        final=np.array(Image.open(DEST/(name+'.png')).convert('RGBA'))
        base=np.zeros_like(final)
        for phase in range(row['phases']):
            image=ase_frame(FORD/'Objects'/(name+'.aseprite'),phase)
            model=model_for(name,image,geometry)
            for bearing in range(8):
                x=bearing%4*w;y=(phase*2+bearing//4)*h
                base[y:y+h,x:x+w]=raster(model,bearing,w,h,pivot)[0]
        Image.fromarray(base).save(output/(name+'-model.png'))
        changed=np.any(base!=final,axis=2)
        finish=np.zeros_like(final)
        finish[changed]=final[changed]
        base[(final[:,:,3]==0)|(changed&(final[:,:,3]<255))]=0
        layers=Image.alpha_composite(Image.fromarray(base),Image.fromarray(finish))
        if not np.array_equal(np.asarray(layers),final):
            raise ValueError(name+' has inconsistent editable layers')
        Image.fromarray(base).save(output/(name+'-base.png'))
        Image.fromarray(finish).save(output/(name+'-finish.png'))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--paint-layers',type=Path,help='Prepare Aseprite layers from the existing exported object sheets')
    options=parser.parse_args()
    if options.paint_layers:paint_layers(options.paint_layers)
    else:export()
