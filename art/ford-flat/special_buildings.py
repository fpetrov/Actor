"""Paint the three landmarks whose silhouettes cannot be described by a single house.

All geometry is workshop-only. World lengths and UVs are measured in native Ford
drawing pixels. Only the finished eight-way RGBA cels are shipped to the scene.
"""
from functools import lru_cache
import math
from source_art import ART, drawing, layers
from building_art import boarding, beam, gable_paint

import numpy as np
from PIL import Image, ImageDraw


MAP_SLOPE = 1.0
# Register the photographed volume to the actual passage map used by the 2D game.
# Values are (back-facing world offset, construction-depth scale), in native px.
GROUND = {(154,135):(38,58/68), (76,73):(18,28/39), (86,92):(23,28/24)}
NEAREST = Image.Resampling.NEAREST




def patch(image, rect, flip=False):
    cut = image.crop(rect)
    return cut.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip else cut


class Studio:
    def __init__(self, front, bearing, registration=None, clip=False):
        self.w,self.h = front.size
        self.pivot = self.w, self.h+(self.h+1)//2
        self.a = math.radians(bearing*45)
        self.scale = 2
        # At the east bearing the entire long footprint points down the image.
        # Leave room below the stable source pivot for its back foot and wheel.
        self.color = np.zeros(((2*self.h+96)*2,self.w*4,4),'u1')
        self.depth = np.full(self.color.shape[:2],-np.inf)
        self.images = {}
        self.registration = registration
        self.clip = clip
        self.fringe_distance = None
        self.fringe_tolerance = 0.
        self.z_origin,self.z_scale = GROUND[front.size]
        self.source = np.asarray(front)
        self.face_names = np.zeros(self.depth.shape,'i4')
        self.drawn_faces = 0

    def xyz(self, u,v,z):
        ground=self.z_origin+z*self.z_scale
        return (u-self.w//2,self.h-v-MAP_SLOPE*ground,z)

    def front(self, coords):
        return [self.xyz(*p) for p in coords]

    def project(self, coordinates):
        world = np.asarray(coordinates)
        x,y,z = world.T
        c,s = math.cos(self.a),math.sin(self.a)
        ground = self.z_origin + z*self.z_scale
        height = y
        across = x*c+ground*s
        away = -x*s+ground*c
        return np.column_stack(((self.pivot[0]+across)*self.scale,
                                (self.pivot[1]-height-MAP_SLOPE*away)*self.scale,
                                -away+MAP_SLOPE*height))

    def face(self, xyz, tex, uv=None, light=1):
        if uv is None:
            width,height = tex.size
            uv = [(0,0),(width,0),(width,height),(0,height)]
        self.drawn_faces += 1
        projected = self.project(xyz)
        if self.registration is not None:
            proof = self.registration.project(xyz)
        if id(tex) not in self.images:
            self.images[id(tex)] = tex,np.asarray(tex)
        bits = self.images[id(tex)][1]
        for i in range(1,len(xyz)-1):
            indices=[0,i,i+1]
            points=projected[indices]
            (x0,y0,z0),(x1,y1,z1),(x2,y2,z2)=points
            xmin=max(0,int(np.floor(min(x0,x1,x2))))
            ymin=max(0,int(np.floor(min(y0,y1,y2))))
            xmax=min(self.color.shape[1],int(np.ceil(max(x0,x1,x2))))
            ymax=min(self.color.shape[0],int(np.ceil(max(y0,y1,y2))))
            area=(x1-x0)*(y2-y0)-(x2-x0)*(y1-y0)
            if abs(area)<.005 or xmin>=xmax or ymin>=ymax:
                continue
            xx,yy=np.meshgrid(np.arange(xmin,xmax)+.5-x0,np.arange(ymin,ymax)+.5-y0)
            s=(xx*(y2-y0)-yy*(x2-x0))/area
            t=((x1-x0)*yy-(y1-y0)*xx)/area
            dep=z0+s*(z1-z0)+t*(z2-z0)
            zbuf=self.depth[ymin:ymax,xmin:xmax]
            valid=(s>=-1e-5)&(t>=-1e-5)&(s+t<=1.00001)&(dep>=zbuf-.00005)
            if not valid.any():
                continue
            (u0,v0),(u1,v1),(u2,v2)=np.array(uv)[indices]
            col=np.clip((u0+s*(u1-u0)+t*(u2-u0)).astype(int),0,bits.shape[1]-1)
            row=np.clip((v0+s*(v1-v0)+t*(v2-v0)).astype(int),0,bits.shape[0]-1)
            xy=bits[row,col]
            valid &= xy[:,:,3]>80

            pixels=xy[valid].copy()
            if light!=1:
                pixels[:,:3]=np.clip(pixels[:,:3]*light,0,255).astype('u1')
            if self.registration is not None:
                # Transfer native pigments only to the very same visible workshop
                # face, on every bearing, including glancing slates and floorboards.
                # Occluded and newly exposed surfaces keep their own paint.
                origin,du,dv=proof[indices]
                star=origin+s[valid,None]*(du-origin)+t[valid,None]*(dv-origin)
                col=np.clip(np.floor(star[:,0]).astype(int),0,self.registration.depth.shape[1]-1)
                row=np.clip(np.floor(star[:,1]).astype(int),0,self.registration.depth.shape[0]-1)
                matched=self.registration.face_names[row,col]==self.drawn_faces
                if not self.clip and self.fringe_distance is None:
                    a,b,c=(np.array(xyz)[indices])
                    normal=np.cross(b-a,c-a)
                    front_area=abs(normal[1]-normal[2]/self.z_scale)
                    if front_area<.42*np.linalg.norm(normal):
                        matched[:]=False
                su=col//self.scale-self.w+self.w//2
                sv=row//self.scale-(self.h+1)//2
                matched &= (su>=0)&(su<self.w)&(sv>=0)&(sv<self.h)
                pigments=self.source[np.clip(sv,0,self.h-1),np.clip(su,0,self.w-1)]
                matched &= pigments[:,3]>128
                pixels[matched]=pigments[matched]
                if self.clip or self.fringe_distance is not None:
                    coverage=(su>=0)&(su<self.w)&(sv>=0)&(sv<self.h)&(pigments[:,3]>0)
                    if self.fringe_distance is not None:
                        sx=col-(self.w-self.w//2)*self.scale
                        sy=row-((self.h+1)//2)*self.scale
                        dh,dw=self.fringe_distance.shape
                        dist=self.fringe_distance[np.clip(sy,0,dh-1),np.clip(sx,0,dw-1)]
                        coverage |= (su>=0)&(su<self.w)&(sv>=0)&(sv<self.h)&(dist<=self.fringe_tolerance)
                    was_valid=valid.copy()
                    valid[was_valid]=coverage
                    pixels=pixels[coverage]
            zbuf[valid]=dep[valid]
            self.face_names[ymin:ymax,xmin:xmax][valid]=self.drawn_faces
            self.color[ymin:ymax,xmin:xmax][valid]=pixels

    def panel(self, rect, z, texture, uv=None, light=1):
        l,t,r,b=rect
        self.face(self.front([(l,t,z),(r,t,z),(r,b,z),(l,b,z)]),texture,uv,light)

    def block(self, rect, z, extent, front, sides=None, top=None, rear=None, flip_back=False):
        l,t,r,b=rect
        a=self.front([(l,t,z),(r,t,z),(r,b,z),(l,b,z)])
        back=[(x,y,zz+extent) for x,y,zz in a]
        self.face([back[1],back[0],back[3],back[2]],rear if rear is not None else (front.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip_back else front),light=.94)
        self.face(a,front)
        if sides is None:
            sides=front.crop((0,0,max(1,min(5,front.width)),front.height))
        self.face([a[1],back[1],back[2],a[2]],sides,light=.95)
        self.face([back[0],a[0],a[3],back[3]],sides,light=.88)
        self.face([back[0],back[1],a[1],a[0]],top if top is not None else sides)
        self.face([a[3],a[2],back[2],back[3]],sides,light=.75)

    def lightfoot(self):
        # A nearest covered supersample supplies physical coordinates at thin
        # roof and foliage edges. Averaging two different surfaces breaks the
        # light along the wheel spokes and the gap beneath the bell.
        depth=self.depth
        h,w=depth.shape
        dz=depth.reshape(h//2,2,w//2,2).transpose(0,2,1,3).reshape(h//2,w//2,4)
        keep=np.isfinite(dz).sum(axis=2)>=2
        choice=dz.argmax(axis=2)
        row,col=np.indices(keep.shape)
        sample_y=row*2+choice//2;sample_x=col*2+choice%2
        front=np.where(keep,depth[sample_y,sample_x],0)
        across=(sample_x+.5)/2-self.pivot[0]
        up=self.pivot[1]-(sample_y+.5)/2
        ground=(MAP_SLOPE*up-front)/(1+MAP_SLOPE**2)
        height=(up+MAP_SLOPE*front)/(1+MAP_SLOPE**2)
        c,s=math.cos(self.a),math.sin(self.a)
        x,z=across*c-ground*s,across*s+ground*c
        rgba=np.stack([128+x,128-z,height,255*keep],axis=2)
        rgba[~keep]=0
        return Image.fromarray(np.clip(np.rint(rgba),0,255).astype('u1'))

    def finish(self):
        # Reduce in native pixels without creating a translucent grey edge.
        h,w=self.color.shape[:2]
        samples=self.color.reshape(h//2,2,w//2,2,4)
        opaque=samples[:,:,:,:,3]>80
        cnt=opaque.sum(axis=(1,3))
        out=np.zeros((h//2,w//2,4),'u1')
        out[:,:,:3]=((samples[:,:,:,:,:3]*opaque[:,:,:,:,None]).sum(axis=(1,3))/np.maximum(1,cnt)[:,:,None]).astype('u1')
        out[:,:,3]=np.where(cnt>=2,255,0)
        out[out[:,:,3]==0]=0
        return Image.fromarray(out)


def tiled(tile,size):
    im=Image.new('RGBA',size)
    for y in range(0,size[1],tile.height):
        for x in range(0,size[0],tile.width):
            # Reversing alternating planks breaks identifiable repetitions of a knot.
            bit=tile if (x//tile.width+y//tile.height)%2==0 else tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            im.paste(bit,(x,y))
    return im


def paste_scaled(image, source, rect, size, xy, flip=False):
    cut=patch(source,rect,flip).resize(size,NEAREST)
    image.alpha_composite(cut,xy)


@lru_cache(maxsize=1)
def mill_walls():
    original=layers('Watermill')[0]
    def wall(width,back=False):
        height=51
        result=boarding(width,height,209 if back else 321)
        stone=tiled(patch(original,(50,116,85,125)),(width,10))
        result.paste(stone,(0,height-10))
        # Complete footings, bevel at the beam cap and timber end grain are sampled
        # from the mill's front wall at their native height.
        for pos in (0,width-7,width//2-3):
            paste_scaled(result,original,(38,78,46,126),(7,50),(pos,1))
        paste_scaled(result,original,(50,107,88,115),(width,5),(0,35))
        highlight=patch(original,(48,78,92,83)).resize((width,5),NEAREST)
        result.paste(highlight,(0,0))
        if back:
            # A boarded loft hatch and one narrower lit window over the race.
            for x in (width//4-7,3*width//4-6):
                if x<width//2:
                    paste_scaled(result,original,(59,83,86,105),(18,16),(x,13))
                else:
                    paste_scaled(result,original,(104,86,132,119),(15,20),(x,11))
        else:
            paste_scaled(result,original,(61,83,83,103),(18,16),(width//2-9,11))
        return result
    return wall(70),wall(112,True)


def watermill(studio, phase):
    original=layers('Watermill')[0]
    wheel=layers('Watermill',phase)[1]
    side,rear=mill_walls()
    # The main pitched span and the lower, single-slope door annex are separate
    # volumes. The original front picture sees the annex roof at the far right.
    zfront,zback=-34,34
    # Front mill boards (the at-rest axle projects a few pixels forward).
    studio.block((35,75,104,127),zfront,68,patch(original,(35,75,104,127)),side,
                 rear=rear.crop((14,0,83,51)))
    # The left bearing housing is proud of the front wall, with a short return
    # under the roof overhang. The remainder of this bay is free for the wheel.
    studio.block((21,77,35,126),zfront-.4,19,patch(original,(21,77,35,126)),side)
    timber=patch(original,(47,84,58,101))
    fascia=patch(original,(28,77,96,81))
    ridge_z=1
    left,right=16,112
    a=studio.xyz(left,79,-40); b=studio.xyz(right,79,-40)
    c=studio.xyz(111,9,ridge_z); d=studio.xyz(23,9,ridge_z)
    backleft=(a[0]+5.5,a[1],38); backright=(b[0]-.9,b[1],38)
    front_uv=[(16,79),(112,79),(111,9),(23,9)]
    studio.face([a,b,c,d],original,front_uv)
    studio.face([backright,backleft,d,c],original,front_uv,light=.95)
    for e,ax,back,ridge in [(left,a,backleft,d),(right,b,backright,c)]:
        # Side gables use actual log courses capped by native worn slates.
        triangle=[ax,back,ridge]
        gable=gable_paint(40,48,"Watermill")
        studio.face(triangle,gable,[(0,48),(40,48),(20,0)],light=(.90 if e==left else .96))
    for lower,upper in [(a,b),(backleft,backright)]:
        studio.face([upper,lower,(lower[0],lower[1]-2,lower[2]),(upper[0],upper[1]-2,upper[2])],fascia)
    # Weathered red-brown verge boards run under both roof ends. They have a full
    # underside and stay visible even looking straight along a course of slates.
    for start,peak,end in [(a,d,backleft),(b,c,backright)]:
        for p,q in [(start,peak),(peak,end)]:
            studio.face([p,q,(q[0],q[1]-2,q[2]),(p[0],p[1]-2,p[2])],fascia,light=.90)
    # Shed slope along x with the same narrow slate courses as the original annex.
    fl=studio.xyz(103,72,-39); fr=studio.xyz(140,84,-39)
    bl=studio.xyz(103,26,32); br=studio.xyz(140,42,32)
    studio.face([fl,fr,br,bl],original,[(111,75),(140,84),(136,42),(111,30)])
    # Each plank follows its physical height below the lean-to. A rectangular
    # block with an untrimmed top punches through the slope when seen from the race.
    def top(x,z):
        u=(x-103)/37; v=(z+39)/71
        near_y=fl[1]*(1-u)+fr[1]*u; far_y=bl[1]*(1-u)+br[1]*u
        return (x-studio.w//2, near_y*(1-v)+far_y*v-1.8,z)
    floor=studio.xyz(103,126,zfront)[1]
    bottom=lambda q:(q[0],floor,q[2])
    af,bf,bb,ab=top(103,zfront),top(136,zfront),top(136,29),top(103,29)
    studio.face([af,bf,bottom(bf),bottom(af)],original,[(103,80),(136,83),(136,126),(103,126)])
    wall=side.resize((54,50),NEAREST)
    hwall=bf[1]-floor
    studio.face([bf,bb,bottom(bb),bottom(bf)],wall,
                [(0,0),(54,bf[1]-bb[1]),(54,hwall),(0,hwall)],light=.94)
    studio.face([bb,ab,bottom(ab),bottom(bb)],rear,[(84,10),(110,8),(110,50),(84,50)],light=.92)
    for start,end in [(fl,fr),(fr,br),(br,bl)]:
        lower=lambda q:(q[0],q[1]-2.6,q[2])
        studio.face([start,end,lower(end),lower(start)],fascia,light=.90)
    # Build the axle and an inclined vertical wheel from actual moving cels.
    # Both rims are joined with paddles. Its flank is a full wheel, while the
    # three-quarter drawing foreshortens to the familiar ellipse at the front.
    studio.block((18.5,93,31,101),-36,10,patch(original,(15,93,31,101)),patch(original,(37,82,43,98)))
    l,t,r,b=9,74,36,120
    def point(u,v,offset=0):
        # Under an oblique 2D projection a vertical circular wheel reads as
        # an ellipse in the front cel. Unwind that exact ellipse into the side
        # view in native map units, retaining the fixed central axle.
        z=-39+(1.55*(u-22)-.262*(v-97))/studio.z_scale
        world=studio.xyz(u,v,z)
        return (world[0]+offset,world[1],world[2]+offset*.42)
    quad=[point(l,t),point(r,t),point(r,b),point(l,b)]
    other=[point(l,t,5),point(r,t,5),point(r,b,5),point(l,b,5)]
    uv=[(l,t),(r,t),(r,b),(l,b)]
    studio.face(other,wheel,uv,light=.79)
    # Each vane sits on the same radius as its spoke and follows the mill timer.
    tex=patch(original,(38,83,45,95))
    for i in range(10):
        angle=(i+max(phase-1,0)/8)*math.tau/10
        a0,a1=angle-.065,angle+.065
        def rim(theta,offset):
            return point(22+10.5*math.cos(theta),97+20.2*math.sin(theta),offset)
        studio.face([rim(a0,0),rim(a1,0),rim(a1,5),rim(a0,5)],tex,light=.95)
    studio.face(quad,wheel,uv)


def line(studio,p,q,width,texture):
    p,q=np.array(p),np.array(q)
    unit=q-p
    unit/=np.linalg.norm(unit)
    near=np.array((1.,0.,0.)) if abs(unit[0])<.9 else np.array((0.,0.,1.))
    n=np.cross(near,unit)
    n/=np.linalg.norm(n)
    b=np.cross(unit,n)
    ends=[width*(n*math.cos(i*math.tau/6)+b*math.sin(i*math.tau/6)) for i in range(6)]
    for i in range(6):
        a,c=ends[i-1],ends[i]
        studio.face([p+a,q+a,q+c,p+c],texture,light=.93 if i>2 else 1.)


@lru_cache(maxsize=1)
def belfry_parts():
    frame=layers('Belfry')[0]
    # The far half of the floor and the apron continue behind the uprights.
    # Use clean tiles outside the coil. This keeps a baked copy of the rope
    # off the planks when the real coil is seen from the opposite direction.
    deck=tiled(patch(frame,(26,40,37,55)),(48,42))
    for yy in (2,15,30):
        paste_scaled(deck,frame,(25,40,40,43),(48,2),(0,yy))
    for xx in (1,44):
        paste_scaled(deck,frame,(14,55,20,63),(4,42),(xx,0))
    apron=tiled(patch(frame,(29,60,42,65)),(47,7))
    for xx in (0,40):
        paste_scaled(apron,frame,(15,59,22,65),(7,7),(xx,0))
    return frame,deck,apron


def belfry(studio,phase):
    frame,deck,apron=belfry_parts()
    # A low timber platform supporting one cross-frame. The open space behind
    # the bell is intentional, including when looking straight along the axle.
    zbase,extent=-21,39
    studio.block((14,58,62,66),zbase,extent,apron,sides=patch(frame,(28,58,39,64)),top=deck)
    for lo,hi in [(18,25.5),(50,57.5)]:
        texture=patch(frame,(int(lo),20,int(hi+1),55))
        end=patch(frame,(int(lo),10,int(hi+1),15))
        studio.block((lo,12.5,hi,57),-5,6.2,patch(frame,(int(lo),12,int(hi+1),57)),texture,top=end)
        # Tie feet run full depth at the two post positions. The angled brace
        # transfers the frame's weight into the rear half of the platform.
        # The little diagonal corbel in the two upper joints is cut from the
        # same plank as the post. Its far edge is drawn too at side bearings.
        outside,inside = (25.3,30.6) if lo<30 else (50.4,45.1)
        profile=[(outside,19.2),(inside,19.2),(outside,24.5)]
        face=studio.front([(x,v,-5.2) for x,v in profile])
        back=[(x,y,zz+5.2) for x,y,zz in face]
        studio.face(face,frame,profile)
        studio.face(back,frame,profile,light=.88)
        studio.face([face[1],back[1],back[2],face[2]],texture,light=.88)
        # Steady the tall open frame with a paired trestle. The two feet
        # spread over the platform depth and the pegged shoulders meet the
        # crossbeam; their silhouette stays recognizable looking along it.
        heel=studio.xyz((lo+hi)/2,58,-5)
        head=studio.xyz((lo+hi)/2,19,-5)
        for end_z in (-18,15):
            line(studio,(heel[0],heel[1]+1,end_z),head,1.9,texture)
        studio.block((lo-1,58,hi+1,60),-17,27,end,texture,top=end)
    studio.block((15,16.5,61,20),-6,8,patch(frame,(15,16,61,20)),
                 patch(frame,(17,13,23,19)),top=patch(frame,(22,13,53,16)))
    # Bronze body is lathed from the bell silhouette. Radius and colour bands
    # come from the original moving part. Rotation preserves its hollow lip
    # and rounded shoulders at every bearing, unlike a single vertical card.
    moving=layers('Belfry',phase)[1]
    lo,top,hi,bot=moving.getbbox()
    mid=(lo+hi)/2
    axis=studio.xyz(38,19,-1.5)
    delta=mid-38.
    profile=[(19.5,2.8),(22,4.6),(24,5.7),(26.7,6.4),(29.5,8.0),
             (31,9.8),(33.5,10.0),(35,9),(36.8,7.0),(38.6,3.7)]
    # Frame-position shift grows toward the skirt (a bell swings about its crown).
    def ring_point(v,rad,a):
        x=38+delta*np.clip((v-19)/15,0,1)+rad*math.cos(a)
        y=axis[1]-(v-19)
        return (x-studio.w//2,y,axis[2]+rad*math.sin(a)*.83/studio.z_scale)
    tex=np.array(moving.crop((lo,top,hi,bot)))
    # Fill transparent perimeter with nearest bronze so coarse rim angles can
    # never sample black void inside the cast metal.
    from scipy.ndimage import distance_transform_edt
    iy,ix=distance_transform_edt(tex[:,:,3]<128,return_distances=False,return_indices=True)
    bronze=Image.fromarray(tex[iy,ix])
    tw,th=bronze.size
    for (v0,r0),(v1,r1) in zip(profile,profile[1:]):
        for i in range(16):
            a=i*math.tau/16
            b=(i+1)*math.tau/16
            pts=[ring_point(v0,r0,a),ring_point(v0,r0,b),ring_point(v1,r1,b),ring_point(v1,r1,a)]
            sample=lambda angle,vert,rad: (tw*.5+math.cos(angle)*rad*.85,min(th-.1,max(0,vert-top)))
            uv=[sample(a,v0,r0),sample(b,v0,r0),sample(b,v1,r1),sample(a,v1,r1)]
            tint=.94+.06*math.cos((a+b)/2+.9)
            studio.face(pts,bronze,uv,light=tint)
    cap=Image.new('RGBA',(3,3),(106,101,77,255))
    crown_y,crown_r=profile[0]
    studio.face([ring_point(crown_y,crown_r,i*math.tau/12) for i in range(12)],
                cap,[(1,1)]*12)
    walnut=patch(frame,(26,13,38,18))
    line(studio,studio.xyz(38,16,-1.5),axis,1.8,walnut)
    clapper=studio.xyz(38+delta,38.6,-1.5)
    line(studio,ring_point(35,0,0),clapper,1.45,walnut)
    # Plaited bell pull hangs free above the trestle and rests in a loop.
    cord=patch(frame,(39,46,42,50))
    line(studio,studio.xyz(39.8+delta,37.2,-3),studio.xyz(40.5,48.4,-9),.69,cord)
    path=[(40.5,48.4,-9),(45,49.4,-11),(48.8,52.8,-15),(46.8,55.7,-20),
          (42.6,57.2,-22),(38.2,56.4,-21.5),(36.7,54.0,-19),(38.1,51.4,-14),(40.5,48.4,-9)]
    for p,q in zip(path,path[1:]):
        line(studio,studio.xyz(*p),studio.xyz(*q),.75,cord)


@lru_cache(maxsize=1)
def chapel_walls():
    original=layers('Shrine',1)[2]
    side=boarding(29,38,99)
    for x in (0,25):
        paste_scaled(side,original,(25,44,30,70),(4,33),(x,2))
    for y in (2,30):
        paste_scaled(side,original,(29,68,56,72),(29,3),(0,y))
    # A quiet single recess on each flank, a smaller one below the back gable.
    paste_scaled(side,original,(30,50,38,63),(7,11),(11,12))
    rear=boarding(38,34,719)
    for x in (0,33):
        paste_scaled(rear,original,(25,44,30,70),(5,29),(x,2))
    paste_scaled(rear,original,(30,68,56,74),(38,6),(0,28))
    paste_scaled(rear,original,(40,41,47,51),(6,8),(16,9))
    return original,side,rear


def shrine(studio,front):
    orig,side,rear=chapel_walls()
    z=-12
    roof=patch(orig,(21,21,66,46))
    # The carved icon occupies only the shallow recess in front. The plinth
    # continues round the back. Three superimposed blocks form the real steps.
    studio.block((25,43,62,73),z,24,patch(orig,(24,43,62,73)),side,rear=rear)
    for uv,depth,lenz in [((31,79,55,85),-23,10),((31,74,55,80),-19,8),
                            ((24,68,62,74),-16,29)]:
        studio.block(uv,depth,lenz,patch(orig,uv),patch(orig,(31,75,39,80)),
                     top=patch(orig,(32,74,53,77)))
    # A pair of short roof pitches spans front to back, unlike the mills
    # whose ridge lines run across the frontage. Map the original shingles
    # by rows taken from the chapel roof itself.
    peak=(43.4,26.9,z-2)
    le=(20.3,46.,z-2); re=(66.5,46.,z-2)
    p,l,r=studio.xyz(*peak),studio.xyz(*le),studio.xyz(*re)
    ext=20.
    # The front carved arch stands higher than the back course. The six-pixel
    # drop is measured from the far slate edges in the original, so the rear
    # pediment does not rise above that outline at the front bearing.
    back=lambda q:(q[0],q[1]-5.9,q[2]+ext)
    bp,bl,br=back(p),back(l),back(r)
    # This chapel is clad in small chilled-grey stones. Preserve the native
    # clusters of the slates; front and rear trim hide the clipped lower edge.
    # Each arch stone follows the diagonal of the corresponding original slope.
    # Project the actual roof panel onto both planes before fitting the verge.
    for eave,far,u in [(l,bl,20.3),(r,br,66.5)]:
        q=[bp,p,eave,far]
        studio.face(q,orig,[(43.4,16.0),(43.4,26.9),(u,46),(u,35.1)])
    # The face of the original pointed arch contains both sloped fascia and
    # the underside above the icon. Keep every dark pixel of its carved edge.
    studio.face([l,p,r],orig,[(20,46),(43.4,27.5),(66.5,46)])
    studio.face([br,bp,bl],rear,[(38,12),(19,1),(0,12)],light=.91)
    for a,b in [(l,p),(p,r)]:
        studio.face([a,b,(b[0],b[1]-2.4,b[2]),(a[0],a[1]-2.4,a[2])],roof,
                    [(0,4),(36,4),(36,14),(0,14)])
    # Stone cross: a carved stem and crossbar with real returns.
    crossmat=patch(orig,(42,10,46,20))
    studio.block((42,10.7,45.5,26.2),-8,3.2,patch(orig,(42,9,46,26)),crossmat)
    studio.block((38.5,13.4,49,15.5),-8.3,2.4,patch(orig,(39,12,49,16)),crossmat)
    # Ivy in frame zero lives at the two front footings. A second angled
    # short spray on the same root prevents an edge-on clump disappearing.
    # Short flanking stone pedestals are inset behind the two pots of ivy.
    # They can still be seen through the bare branches in the structure phase.
    for left,right in [(23,32),(54,63)]:
        studio.block((left,68,right,82),-15,9,patch(orig,(left,68,right,82)),
                     patch(orig,(43,72,52,80)),top=patch(orig,(31,68,39,72)))
    native=np.array(front)
    yy,xx=np.indices(native.shape[:2])
    fringe=(yy>=58)&((xx<32)|(xx>=55))&(
        (yy>=72)|(xx<24)|(xx>62)|((yy>60)&(xx>59)))
    native[~fringe]=0
    foliage=Image.fromarray(native)
    for l,r in [(14,32),(55,72)]:
        rect=(l,58,r,85)
        cut=patch(foliage,rect)
        if not cut.getbbox():
            continue
        studio.panel(rect,-17.3,cut)
        center=(l+r)/2
        # Only a few matching native sprigs curl round the corner.
        l2,r2=(17,25) if l==14 else (62,69)
        verts=[studio.xyz(center+(u-center)*.42,v,-13+(u-center)*.87)
               for u,v in [(l2,64),(r2,64),(r2,84),(l2,84)]]
        studio.face(verts,foliage,[(l2,64),(r2,64),(r2,84),(l2,84)])


def build(studio,name,front,phase):
    if name=='Watermill':
        watermill(studio,phase)
    elif name=='Belfry':
        belfry(studio,phase)
    elif name=='Shrine':
        shrine(studio,front)
    else:
        raise ValueError(name)


@lru_cache(maxsize=5)
def calibrated(name,phase):
    reference=drawing(name,phase)
    study=Studio(reference,0)
    build(study,name,reference,phase)
    return study


def raw_render(name,front,bearing,phase=0):
    """Actual textured model capture; never substitutes the original front image."""
    stage=Studio(front,bearing,calibrated(name,phase))
    build(stage,name,front,phase)
    return stage.finish()


@lru_cache(maxsize=5)
def rim_coordinates(name,phase):
    # Tiny chips, ivy tips and the jagged upper rim need a brush stroke just
    # outside the construction polygons. Register each uncovered half-pixel
    # to the frontmost physical support before turning the maquette again.
    from scipy.ndimage import distance_transform_edt
    study=calibrated(name,phase)
    left,top=study.w-study.w//2,(study.h+1)//2
    raw=study.depth[top*2:(top+study.h)*2,left*2:(left+study.w)*2]
    required=np.repeat(np.repeat(study.source[:,:,3]>0,2,0),2,1)
    absent=required&~np.isfinite(raw)
    nearest=distance_transform_edt(~np.isfinite(raw),return_distances=False,return_indices=True)
    points=[]
    for row in np.where(absent.any(axis=1))[0]:
        columns=np.flatnonzero(absent[row])
        for run in np.split(columns,np.flatnonzero(np.diff(columns)!=1)+1):
            for i in range(0,len(run),4):
                part=run[i:i+4]
                col=part[len(part)//2]
                r,c=nearest[:,row,col]
                v=study.h-(r+.5)/2
                map_z=(MAP_SLOPE*v-raw[r,c])/(1+MAP_SLOPE**2)
                z=(map_z-study.z_origin)/study.z_scale
                points.append((part[0]/2,row/2,(part[-1]+1)/2,(row+1)/2,z))
    return points


@lru_cache(maxsize=12)
def outside_native(name,phase):
    from scipy.ndimage import distance_transform_edt
    mask=np.asarray(drawing(name,phase))[:,:,3]==0
    return distance_transform_edt(mask.repeat(2,0).repeat(2,1))*.5


def render_with_light(name,front,bearing,phase=0):
    """Photograph the actual model and native cel paintings, and a lighting lookup."""
    if not 0<=bearing<8:
        raise ValueError('Expected one of eight camera bearings')
    native=math.isclose(bearing,0)
    # Only the matching native exposure can use the facade's silhouette.
    # At other bearings an unpainted pixel beside the cross, bell or wheel
    # may project onto perfectly solid wood on an entirely different face.
    study=Studio(front,bearing,calibrated(name,phase) if math.cos(bearing*math.pi/4)>.02 else None,clip=native)
    from_front=min(bearing,8-bearing)
    if name in ('Shrine','Belfry') and 0<from_front<.7:
        # The widened plinth has corners behind the native ink at 0°. Let
        # these emerge by a physical pixel at a time during the first turn.
        study.fringe_distance=outside_native(name,phase)
        study.fringe_tolerance=math.sin(from_front*math.pi/4)*front.width*.22
    build(study,name,front,phase)
    if native or study.fringe_distance is not None:
        for l,t,r,b,z in rim_coordinates(name,phase):
            study.panel((l,t,r,b),z,front,[(l,t),(r,t),(r,b),(l,b)])
    return study.finish(),study.lightfoot()


def render(name,front,bearing,phase=0):
    return render_with_light(name,front,bearing,phase)[0]


def lightfoot(name,front,bearing,phase=0):
    return render_with_light(name,front,bearing,phase)[1]
