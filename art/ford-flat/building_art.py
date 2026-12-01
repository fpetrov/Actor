"""Offline cut-and-paint workshop for the six timber buildings at the Ford.

All distances and texture addresses are native Aseprite pixels. The south
facade is lifted from its original drawing. Only this tool ever sees the
construction form: the game receives eight finished, flat images.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import math

import numpy as np
from PIL import Image,ImageDraw,ImageOps
from scipy.ndimage import distance_transform_edt

ROOT=Path(__file__).resolve().parents[2]
from source_art import ART as SOURCES, drawing as original
K=1.0



@dataclass(frozen=True)
class Profile:
    # Endposts, front/rear footprint, wall footing, near roof corners and ridge.
    posts: tuple
    depth: int
    front: int
    footing: int
    eave: tuple
    ridge: tuple


PROFILES={
    'Bakehouse':Profile((29,123),66,8,125, (23,90,128,90),(29,33,120,33)),
    'Carpentry':Profile((18,129),70,8,104, (14,50,133,50),(17,10,129,10)),
    'Granary':Profile((20,101),56,16,101,(14,45,106,45),(23,10,98,10)),
    'FerryHouse':Profile((21,110),58,8,94,(14,53,117,53),(26,17,105,17)),
    'HerbCottage':Profile((18,117),63,9,100,(14,49,121,49),(18,10,116,10)),
    'OilHouse':Profile((28,103),52,8,92,(23,32,106,45),(23,9,105,20)),
}


class Plate:
    """Orthographic painter with per-texel depth and unfiltered UVs."""
    def __init__(self,w,h,bearing):
        self.w,self.h=w,h
        self.s,self.c=math.sin(bearing*math.pi/4),math.cos(bearing*math.pi/4)
        self.pix=np.zeros((h*2+96,w*2,4),np.uint8)
        self.z=np.full(self.pix.shape[:2],-1.e6,dtype='f')
        self.reference=None
        self.oblique=not math.isclose(bearing % 8,0)
        self.faces=np.zeros(self.z.shape,'i2');self.next_face=0
        self.facade_ink=False

    def point(self,p):
        x,y,z=p; x-=self.w//2
        return (self.w+x*self.c+z*self.s,self.h+(self.h+1)//2-y+K*(x*self.s-z*self.c),
                x*self.s-z*self.c+K*y)

    def face(self,verts,tex,uv,shade=1):
        pos=np.array([self.point(p) for p in verts]); uvs=np.array(uv); tex=np.asarray(tex)
        positions=np.asarray(verts,dtype=float)
        self.next_face+=1
        for t in range(1,len(pos)-1):
            p0,p1,p2=pos[[0,t,t+1]];v0,v1,v2=uvs[[0,t,t+1]]
            a,b=p1[:2]-p0[:2],p2[:2]-p0[:2];det=a[0]*b[1]-a[1]*b[0]
            if abs(det)<.0001:continue
            lx=max(0,math.floor(min(p0[0],p1[0],p2[0])));rx=min(self.w*2,math.ceil(max(p0[0],p1[0],p2[0])))
            ly=max(0,math.floor(min(p0[1],p1[1],p2[1])));ry=min(self.pix.shape[0],math.ceil(max(p0[1],p1[1],p2[1])))
            if rx<=lx or ry<=ly:continue
            yy,xx=np.mgrid[ly:ry,lx:rx];xx=xx+.5-p0[0];yy=yy+.5-p0[1]
            f=(xx*b[1]-yy*b[0])/det;g=(a[0]*yy-a[1]*xx)/det
            within=(f>=-.00001)&(g>=-.00001)&(f+g<=1.00001)
            zz=p0[2]+(p1[2]-p0[2])*f+(p2[2]-p0[2])*g
            uv=v0+(v1-v0)*f[:,:,None]+(v2-v0)*g[:,:,None]
            def sample(address):
                u=np.clip(np.floor(address[:,:,0]).astype(int),0,tex.shape[1]-1)
                v=np.clip(np.floor(address[:,:,1]).astype(int),0,tex.shape[0]-1)
                return tex[v,u]
            ink=sample(uv).copy()
            if self.oblique and tex.shape[0]>2 and tex.shape[1]>2:
                # Integrate the slates, grain and native highlights over a screen
                # pixel. At 45 degrees their diagonal runs otherwise turn to moiré.
                # Keep the cut-paper outline on a sharp native pixel boundary.
                du=((v1-v0)*b[1]-(v2-v0)*a[1])/(4*det)
                dv=((v2-v0)*a[0]-(v1-v0)*b[0])/(4*det)
                taps=np.stack([sample(uv+i*du+j*dv) for i,j in ((-1,-1),(-1,1),(1,-1),(1,1))])
                opaque=taps[:,:,:,3].astype(float)/255
                weight=opaque.sum(axis=0)
                averaged=(taps[:,:,:,:3]*opaque[:,:,:,None]).sum(axis=0)/np.maximum(weight[:,:,None],1.e-5)
                ink[:,:,:3]=np.where(weight[:,:,None]>0,np.rint(averaged),ink[:,:,:3]).astype('u1')
            write=within & (ink[:,:,3]>0)&(zz>=self.z[ly:ry,lx:rx]-.0001)
            if shade!=1:ink[:,:,:3]=np.uint8(np.minimum(255,np.rint(ink[:,:,:3]*shade)))
            if self.reference is not None and (not self.oblique or self.facade_ink):
                if not np.any(write):continue
                original,canonical,face_ids=self.reference
                base,one,two=positions[[0,t,t+1]]
                point=base+(one-base)*f[:,:,None]+(two-base)*g[:,:,None]
                px,py,pz=np.moveaxis(point,2,0)
                sx=np.floor(px+1.e-7).astype(int)
                sy=np.floor(self.h-py-K*pz+1.e-7).astype(int)
                valid=(sx>=0)&(sx<self.w)&(sy>=0)&(sy<self.h)
                sx=np.clip(sx,0,self.w-1);sy=np.clip(sy,0,self.h-1)
                source=original[sy,sx]; guide=canonical[sy,sx]
                # Cut the actual form to the approved outer contour. Only visible
                # front surfaces receive source pigment; hidden walls have their own art.
                frontmost=valid & (face_ids[sy,sx]==self.next_face)
                if self.oblique:
                    frontmost &= source[:,:,3]>0
                ink[frontmost]=source[frontmost]
            self.pix[ly:ry,lx:rx][write]=ink[write];self.z[ly:ry,lx:rx][write]=zz[write]
            self.faces[ly:ry,lx:rx][write]=self.next_face

    def rect(self,verts,tex,shade=1):
        w,h=tex.size;self.face(verts,tex,[(0,0),(w,0),(w,h),(0,h)],shade)


def lightfoot(model):
    yy,xx=np.mgrid[:model.pix.shape[0],:model.pix.shape[1]]
    u=xx+.5-model.w;v=model.h+(model.h+1)//2-yy-.5
    depth=np.where(model.pix[:,:,3]>0,model.z,0)
    away=(v*K-depth)/(1+K*K)
    height=(v+depth*K)/(1+K*K)
    x=u*model.c-away*model.s;z=u*model.s+away*model.c
    channels=np.stack([128+x,128-z,height,model.pix[:,:,3]],axis=2)
    pixels=np.uint8(np.clip(np.rint(channels),0,255));pixels[pixels[:,:,3]==0]=0
    return Image.fromarray(pixels)


def resized(im,size):
    return im.resize(tuple(max(1,round(v)) for v in size),Image.Resampling.NEAREST)


def patch(im,source,rect,box,mirror=False):
    crop=original(source).crop(rect)
    if mirror:crop=ImageOps.mirror(crop)
    x,y,w,h=box
    crop=resized(crop,(w,h));im.alpha_composite(crop,(round(x),round(y)))


def solid_crop(im,rect):
    local=im.crop(rect);a=np.asarray(local); idx=distance_transform_edt(a[:,:,3]==0,return_distances=False,return_indices=True)
    return Image.fromarray(a[tuple(idx)])


def beam(im,x0,y0,x1,y1,width=3):
    d=ImageDraw.Draw(im)
    d.line((x0,y0,x1,y1),fill='#372e33',width=width+2)
    d.line((x0,y0-1,x1,y1-1), fill='#6c5043',width=width)
    d.line((x0,y0-width//2,x1,y1-width//2),fill='#94745b',width=1)
    d.point((x0,y0),fill='#524047');d.point((x1,y1),fill='#524047')


def boarding(width, height, seed=0):
    """Long split-oak boards. Each course has its own native pigment and grain."""
    rng=np.random.default_rng(seed)
    canvas=Image.new('RGBA',(width,height),(74,52,56,255))
    brush=ImageDraw.Draw(canvas)
    # These are the shadow, body and reflected-light colours of the granary oak.
    boards=[(105,74,73),(124,85,81),(131,91,83),(115,80,76),(128,90,84),(117,81,78)]
    y=-1
    while y<height:
        thickness=int(rng.integers(5,8))
        base=np.array(boards[int(rng.integers(len(boards)))])
        def pigment(offset):
            return tuple(int(v) for v in np.clip(base+offset,0,255))+(255,)
        brush.rectangle((0,y,width,y+thickness-1),fill=pigment(0))
        brush.line((0,y,width,y),fill=pigment((-29,-25,-24)))
        brush.line((0,y+1,width,y+1),fill=pigment((-10,-8,-8)))
        # Keep seams continuous but break the reflected light before it reaches a post.
        for x in range(-int(rng.integers(1,15)),width,18):
            end=x+int(rng.integers(6,19))
            brush.line((x,y+2,end,y+2),fill=pigment((11,9,7)))
            sy=y+int(rng.integers(3,thickness))
            brush.line((x+3,sy,end+2,sy),fill=pigment((-7,-5,-4)))
        if width>=18 and rng.random()<.54:
            x=int(rng.integers(7,width-6)); cy=y+thickness-2
            brush.line((x-4,cy,x-2,cy-1,x+1,cy-1,x+3,cy),fill=pigment((-16,-12,-11)))
            brush.line((x-1,cy+1,x+2,cy+1),fill=pigment((13,10,8)))
        y+=thickness
    return canvas


@lru_cache(maxsize=90)
def wall_art(name,width,height,side):
    """Native-pixel joinery and different furnishings for each of the three walls."""
    seed=sum(map(ord,name))+side*73
    image=boarding(width,height,seed)
    d=ImageDraw.Draw(image)
    if name=='Granary':
        # A raised storehouse: the deep shadow between its stone piers is open air.
        y=int(height*.62);d.rectangle((0,y,width,height),fill=(0,0,0,0))
        patch(image,'Granary',(20,72,100,80),(0,y-4,width,6))
        for x in [0,width//2-3,width-6] if side==2 else [0,width-6]:
            patch(image,'Granary',(23,78,32,101),(x,y,7,height-y))
    else:
        stone=solid_crop(original('Watermill'),(67,116,98,124))
        for x in range(0,width,28):image.alpha_composite(resized(stone,(28,5)),(x,height-5))
    for x in [0,width-5]+([width//2-2] if (side==2 and width>60) else []):
        post_h=(int(height*.62) if name=='Granary' else height-3)
        patch(image,'Carpentry',(18,57,26,96),(x,0,5,post_h),x==0)
        patch(image,'Carpentry',(18,96,27,104),(x,post_h-2,5,4))
    patch(image,'Carpentry',(29,49,54,56),(0,0,width,4))
    if side==2 and height<32:
        # The low service wing has a recessed hatch or casement sized to the
        # clear bay, with its sill above the foundations and posts at both ends.
        crops={'Bakehouse':('Bakehouse',(41,96,57,109)),
               'HerbCottage':('HerbCottage',(22,68,51,82)),
               'Granary':('Granary',(48,51,70,71)),
               'OilHouse':('OilHouse',(80,48,96,67)),
               'Carpentry':('Granary',(47,52,70,72)),
               'FerryHouse':('FerryHouse',(38,55,56,72))}
        donor,rect=crops[name]
        clear=(int(height*.62) if name=='Granary' else height-4)-5
        hh=min(rect[3]-rect[1],max(3,clear-2))
        ww=round(hh*(rect[2]-rect[0])/(rect[3]-rect[1]))
        patch(image,donor,rect,(width//4-ww//2,5,ww,hh))
        if clear>6:
            beam(image,width//2+5,5,width-7,min(5+clear-2,15),2)
        return image
    if name=='Granary':
        beam(image,5,5,13,13,2);beam(image,width-5,5,width-13,13,2)
        if side==2:
            patch(image,'Granary',(48,52,67,71),(width*.35,7,width*.25,max(12,int(height*.40))))
    elif name=='Carpentry':
        # The tool bay faces the path. The woodshop stores spare timber at its rear.
        if side==2:
            patch(image,'Carpentry',(29,69,50,98),(width*.13,height*.31,21,27))
            # Shuttered stockroom and a rail of unworked boards, distinct from
            # the working bench, axe and hanging saw on the open south facade.
            patch(image,'Granary',(47,51,68,72),(width*.57,height*.23,23,height*.74))
            for j in range(3):
                patch(image,'Carpentry',(18,60+j,26,96),(width*.32+j*5,height*.40,4,round(height*.49)-j),j%2)
            beam(image,round(width*.29),round(height*.77),round(width*.50),round(height*.77),2)
        else:
            beam(image,4,height-6,width-6,6,3)
            patch(image,'Carpentry',(98,87,110,95),(width//2-5,height-12,12,8))
    elif name=='FerryHouse':
        if side!=1:
            patch(image,'FerryHouse',(91,54,101,77),(width*.57,height*.20,10,24))
        if side==2:
            patch(image,'FerryHouse',(39,56,55,71),(width*.24,height*.22,16,14))
        else:beam(image,5,height-6,width-5,5,2)
    elif name=='HerbCottage':
        if side==2:
            patch(image,'HerbCottage',(21,67,52,82),(width*.19,height*.36,26,15))
            patch(image,'HerbCottage',(90,51,111,65),(width*.62,4,19,12))
        else:
            # Hang complete tied sprigs below a pegged drying rail. Individual
            # shutter fragments read as unattached green boxes on this little wall.
            across=width//3-7; y=max(4,(height-18)//2)
            brush=ImageDraw.Draw(image)
            for index,(dx,drop) in enumerate(((2,4),(9,3),(15,5))):
                cx=across+dx;cy=y+drop+4
                brush.line((cx,y,cx,cy),fill='#9a805e')
                brush.polygon([(cx-1,cy-2),(cx+1,cy-2),(cx+3,cy+2),
                               (cx+2,cy+5),(cx,cy+6),(cx-2,cy+4),(cx-3,cy+1)],fill='#493e4b')
                shade,lit=(('#716079','#a18da9'),('#747969','#a0a58a'),('#967755','#c0a170'))[index]
                brush.polygon([(cx-1,cy-1),(cx+1,cy-1),(cx+2,cy+2),(cx,cy+5),
                               (cx-2,cy+3),(cx-2,cy+1)],fill=shade)
                brush.line((cx-1,cy,cx-1,cy+2),fill=lit)
                brush.point((cx+1,cy+3),fill=lit)
            beam(image,across-1,y,across+18,y,2)
    elif name=='Bakehouse':
        if side==2:
            patch(image,'Bakehouse',(64,97,89,125),(width*.20,height*.30,22,height*.68))
            patch(image,'Bakehouse',(95,98,109,107),(width*.69,height*.38,13,9))
        else:
            patch(image,'Bakehouse',(41,96,56,108),(width*.30,height*.36,14,12))
    elif name=='OilHouse':
        if side==2:
            patch(image,'OilHouse',(22,70,39,92),(width*.13,height*.51,18,22))
            patch(image,'OilHouse',(80,47,97,67),(width*.65,height*.24,14,16))
        else:
            beam(image,width-5,5,5,height-5,3)
            patch(image,'OilHouse',(81,73,97,93),(width*.36,height*.60,14,17))
    return image


def gable_paint(width,height,name):
    # Narrow attic boarding has soft grain. Its continuous near-black joints
    # and sporadic reflected light match the inside of the original tool shop.
    seed=sum(map(ord,name))+43
    img=boarding(height,width,seed).transpose(Image.Transpose.TRANSPOSE)
    pigment=np.array(img)
    pigment[:,:,:3]=np.rint(pigment[:,:,:3]*.88).astype('u1')
    return Image.fromarray(pigment)


@lru_cache(maxsize=24)
def end_elevation(name,width,height,base_height,ridge_column,side):
    # One elevation supplies both sides of the geometric triangle edge. The
    # horizontal plate, sill, mortises and grain cross it uninterrupted.
    timber=wall_art(name,width,base_height,side)
    attic_height=max(1,height-base_height)
    panel=Image.new('RGBA',(width,height))
    panel.paste(gable_paint(width,attic_height+2,name))
    panel.paste(timber,(0,attic_height))
    beam(panel,0,attic_height,width-1,attic_height,3)
    beam(panel,ridge_column,0,ridge_column,attic_height-1,3)
    # Short, pegged knees leave the rest of the attic in shadow. Their ends
    # meet a real post and rail instead of disappearing at the polygon seam.
    if attic_height>13:
        spread=min(11,ridge_column-2,width-ridge_column-2)
        for sign in (-1,1):
            beam(panel,ridge_column,attic_height-spread-1,
                 ridge_column+sign*spread,attic_height-1,2)
    return panel


@lru_cache(maxsize=10)
def rear_slates(name,width,height):
    # Rebuild a full roof from complete rows of the original material. A long
    # back pitch has more courses; stretching the short front roof over it
    # makes its slate and thatch several times coarser than the facade.
    src=original(name);p=PROFILES[name]
    rows={'Bakehouse':(42,50,59,68,77,86),
          'Carpentry':(16,23,30,37,44),
          'Granary':(15,22,29,36,43),
          'FerryHouse':(24,37,50),
          'HerbCottage':(14,21,28,35,42),
          'OilHouse':(11,18,25,32)}[name]
    x0=max(p.ridge[0],p.eave[0])+3;x1=min(p.ridge[2],p.eave[2])-3
    # Work around overlaid chimney and porch, which belong only on the front.
    if name=='OilHouse':
        # This ridge falls across the frontage. Lay the shingle courses flat
        # in the material before wrapping the short front and long back slopes.
        bits=np.asarray(src)
        yy,xx=np.indices(bits.shape[:2])
        tilt=np.rint((xx-p.ridge[0])*(p.ridge[3]-p.ridge[1])/(p.ridge[2]-p.ridge[0])).astype(int)
        src=Image.fromarray(bits[np.clip(yy+tilt,0,src.height-1),xx])
    if name=='Bakehouse':x0=60
    if name=='HerbCottage':x0=23;x1=47
    result=Image.new('RGBA',(width,height));y=0;j=0
    while y<height:
        k=j%(len(rows)-1)
        course=solid_crop(src,(x0,rows[k],x1,rows[k+1]))
        x=-((j*11+3) % max(1,course.width))
        while x<width:
            result.paste(course,(x,y));x+=course.width
        y+=course.height;j+=1
    return result


def accessory(model,front,rect,z,thickness=0,substrate=None):
    """Cutout fixed to a particular physical plane, with narrow painted sides."""
    l,t,r,b=rect;art=front.crop(rect)
    def point(x,v,zz):return (x,model.h-v-K*z,zz)
    verts=[point(l,t,z),point(r,t,z),point(r,b,z),point(l,b,z)]
    if thickness:
        for x,side in ((l,0),(r,art.width-1)):
            strip=art.crop((side,0,side+1,art.height));model.rect([point(x,t,z),point(x,t,z+thickness),point(x,b,z+thickness),point(x,b,z)],strip,.85)
    model.rect(verts,art)


@lru_cache(maxsize=36)
def registration(name,phase):
    front=original(name,phase);w,h=front.size
    core=render(name,front,0,phase,register=False,get_model=True)
    x0,y0=w-w//2,(h+1)//2
    guide=core.z[y0:y0+h,x0:x0+w]
    source=np.array(front)
    raw=core.pix[y0:y0+h,x0:x0+w]
    extra=(source[:,:,3]>0)&(raw[:,:,3]==0)
    neighbours=distance_transform_edt(raw[:,:,3]==0,return_distances=False,return_indices=True)
    nearest=guide[tuple(neighbours)]
    return source, guide, core.faces[y0:y0+h,x0:x0+w], nearest, extra


def missing_edge_strokes(model,source,guide,extra):
    # At native scale an eave chip or the last pixel of a leaf can fall beyond
    # its construction plane. Paint these short runs at their supporting depth,
    # so they rotate in space along with the corresponding eave or flowerpot.
    locs=np.argwhere(extra)
    for row in np.unique(locs[:,0]):
        columns=np.flatnonzero(extra[row]); chunks=np.split(columns,np.flatnonzero(np.diff(columns)>1)+1)
        for group in chunks:
            start=int(group[0]);stop=int(group[-1])+1
            for x0 in range(start,stop,3):
                x1=min(x0+3,stop)
                ground=(K*(model.h-row-.5)-np.median(guide[row,x0:x1]))/(1+K*K)-.08
                top=model.h-row-K*ground;bottom=top-1
                ink=Image.fromarray(source[row:row+1,x0:x1])
                model.rect([(x0,top,ground),(x1,top,ground),(x1,bottom,ground),(x0,bottom,ground)],ink)


def render(name,front,bearing,phase=0,register=True,get_model=False):
    w,h=front.size
    p=PROFILES[name];model=Plate(w,h,bearing)
    if register and model.c>.01:
        source,guide,face_ids,nearest,extra=registration(name,phase)
        model.reference=(source,guide,face_ids)
    l,r=p.posts;fz=p.front; bz=fz+p.depth
    ex,ey,ex2,ey2=p.eave;tx,ty,tx2,ty2=p.ridge
    near=fz-2;far=bz+2;mid=near+(far-near)*.35
    if name=='OilHouse':mid=near+(far-near)*.27
    def H(v,z):return h-v-K*z
    def interp(u,x1,y1,x2,y2):return y1+(y2-y1)*(u-x1)/(x2-x1)
    def e(x):return H(interp(x,ex,ey,ex2,ey2),near)
    def peak(x):return H(interp(x,tx,ty,tx2,ty2),mid)
    def rear_eave(x):
        # A long rear catslide allows a full-width floor without projecting
        # above the native ridge. Its enclosing side boards stay dead level.
        return min(e(x),H(interp(x,tx,ty,tx2,ty2)+1.5,far))
    foot=H(p.footing,fz)
    # Each face is separately illustrated. Its silhouette and accessories are stable
    # in all projections, and the opposite facet can cover it at any camera bearing.
    facade=front.copy()
    # Erase the roof from the backplate. The little hood at the herbalist stays in the foreground.
    farr=np.array(facade);yy,xx=np.indices(farr.shape[:2]);farr[yy<interp(xx,ex,ey,ex2,ey2)-1,3]=0
    for a,b in [(0,l),(r,w)]:farr[:,a:b,3]=0
    face=Image.fromarray(farr)
    model.facade_ink=True
    model.face([(l,H(ey-6,fz),fz),(r,H(ey-6,fz),fz),(r,H(h,fz),fz),(l,H(h,fz),fz)],face,
               [(l,ey-6),(r,ey-6),(r,h),(l,h)])
    # End panels and rear wall leave a real gap beneath the granary floor.
    model.facade_ink=False
    for side,x in enumerate((l,r)):
        high=e(x); end_height=rear_eave(x)
        tip=tx if side==0 else tx2
        top=peak(tip)
        height=max(8,round(top-foot))
        base_height=max(8,min(height-3,round(.68*(high-foot))))
        surface=end_elevation(name,p.depth,height,base_height,round(mid-fz),side)
        def elevation(point):
            return (point[2]-fz,top-point[1])
        corners=[(x,high,fz),(x,end_height,bz),(x,foot,bz),(x,foot,fz)]
        triangle=[(x,high-.4,fz),(x,end_height-.4,bz),(tip,top,mid)]
        for outline in (corners,triangle):
            model.face(outline,surface,[elevation(q) for q in outline],.91 if side==0 else .97)
    eh=rear_eave(l);eh2=rear_eave(r)
    model.rect([(r,eh2,bz),(l,eh,bz),(l,foot,bz),(r,foot,bz)],wall_art(name,r-l,max(5,round((eh+eh2)/2-foot)),2),.92)
    roof=front.copy()
    # Repair material underneath the overlays before drawing those as small forms.
    if name=='Bakehouse':
        roof.paste(roof.crop((66,31,84,68)),(39,31))
        for x in range(39,56):
            if x<43: roof.paste(roof.crop((x+29,31,x+30,38)),(x,31))
    if name=='HerbCottage':
        roof.paste(roof.crop((87,30,116,50)),(52,30))
    if name=='FerryHouse':
        # Main reed surface begins below its lashed upper ridge. Its separate cap wraps the back.
        pass
    a=(tx,peak(tx),mid);b=(tx2,peak(tx2),mid);c=(ex2,e(ex2),near);d=(ex,e(ex),near)
    ends=[(ex2,rear_eave(ex2),far),(ex,rear_eave(ex),far)]
    full_height=round((peak(tx)-rear_eave(ex))+(far-mid))
    surface=rear_slates(name,ex2-ex,full_height)
    model.rect([a,b,*ends],surface,.91)
    model.facade_ink=True
    model.face([a,b,c,d],roof,[(tx,ty),(tx2,ty2),(ex2,ey2),(ex,ey)])
    model.facade_ink=False
    # The exposed underside follows the handmade outer lip of the roof.
    endgrain=solid_crop(original('Carpentry'),(30,50,58,55))
    for sign,cap,base,back in [(-1,a,d,(ex,rear_eave(ex),far)),(1,b,c,(ex2,rear_eave(ex2),far))]:
        for edge in (base,back):
            lower=lambda q:(q[0],q[1]-2.2,q[2])
            model.rect([cap,edge,lower(edge),lower(cap)],endgrain,.87 if sign<0 else .93)
    model.rect([d,c,(c[0],c[1]-2,c[2]),(d[0],d[1]-2,d[2])],endgrain,.90)
    rear_l=(ex,rear_eave(ex),far); rear_r=(ex2,rear_eave(ex2),far)
    model.rect([rear_r,rear_l,(rear_l[0],rear_l[1]-2.3,far),
                (rear_r[0],rear_r[1]-2.3,far)],endgrain,.88)
    model.facade_ink=True
    # Slender attachments that cross the envelope of the main front plate.
    if name=='Bakehouse':
        accessory(model,front,(14,88,34,110),fz-3,2)
        accessory(model,front,(36,110,64,129),fz-4,4)
        accessory(model,front,(96,110,121,129),fz-4,3)
        chimney_z=mid-8; x0,x1=39,55; z0,z1=chimney_z-3,chimney_z+5
        top,bottom=H(40,z0),H(65,z0)
        brick=solid_crop(front,(40,50,54,65));cap=solid_crop(front,(40,43,54,47))
        for x in (x0,x1):
            model.rect([(x,top,z0),(x,top,z1),(x,bottom,z1),(x,bottom,z0)],brick,.85 if x==x0 else .93)
        model.rect([(x0,top,z1),(x1,top,z1),(x1,bottom,z1),(x0,bottom,z1)],brick,.92)
        model.rect([(x0,top,z1),(x1,top,z1),(x1,top,z0),(x0,top,z0)],cap)
        accessory(model,front,(39,39,55,65),z0)
        if phase:
            # Smoke already has soft hand-painted alpha; extract only the changed original pixels.
            idle=np.array(original(name));phase_ink=np.array(front);active=np.any(phase_ink!=idle,axis=2)
            phase_ink[~active]=0;smoke=Image.fromarray(phase_ink);accessory(model,smoke,(20,0,66,48),z0-.3)
    elif name=='HerbCottage':
        x0,x1,xc=47,87,67;tip_h=H(33,near-4);e_h=H(57,near-4); eZ=near-4;inner=eZ+14
        # Two small pitched surfaces with the actual diagonal slate and soffit from the cottage.
        for out_x,uv in [(x0,[(47,56),(67,33),(67,30),(51,46)]),(x1,[(87,56),(67,33),(67,30),(83,46)])]:
            A=(out_x,e_h,eZ);B=(xc,tip_h,eZ);C=(xc,tip_h+5,inner);D=(out_x,e_h+5,inner)
            model.face([A,B,C,D],front,uv)
        model.face([(x0,e_h,eZ),(xc,tip_h,eZ),(x1,e_h,eZ)],front,[(x0,57),(xc,33),(x1,57)])
        if phase==0:
            for rect in [(22,81,53,105),(84,82,112,104)]:accessory(model,front,rect,fz-3,2)
    elif name=='Carpentry':
        accessory(model,front,(17,56,26,104),fz-1,3);accessory(model,front,(121,56,130,104),fz-1,3)
        accessory(model,front,(56,74,77,101),fz-3,2)
    elif name=='FerryHouse':
        accessory(model,front,(14,62,22,94),fz+1);accessory(model,front,(109,66,117,94),fz+1)
        accessory(model,front,(23,72,63,95),fz-3,2)
        # Lashed ridge pole spans the same pins on the far side of the thatch.
        accessory(model,front,(25,9,107,21),mid,2)
    elif name=='OilHouse':
        accessory(model,front,(14,34,31,63),fz-3,2);accessory(model,front,(18,67,41,96),fz-3,3)
        accessory(model,front,(77,70,99,96),fz-3,3)
    elif name=='Granary':
        accessory(model,front,(32,83,53,105),fz-3,4)
    # At the front bearing every ragged native fringe is restored from the
    # approved cel. At other bearings the freshly exposed surfaces carry their
    # own full paint. Reprojecting a grazing or hidden face from the front
    # transfers one line of pigment across an entire roof or cuts a door through it.
    if register and not model.oblique:
        missing_edge_strokes(model,source,nearest,extra)
    return model if get_model else Image.fromarray(model.pix)
