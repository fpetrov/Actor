"""Compare real Play Mode composites against registered texels of overlapping sprites.

For each camera pose, FordFlatSpatialAudit saves the composite and independent
draws of separated sprites. At the same screen pixel, a greater projected ground
coordinate means the corresponding surface is nearer the orthographic camera.
Ignore translucent edges, nearly coincident surfaces, and indistinguishable ink.
"""
import argparse
import csv
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

TILE=8
PAD=16
SIZE=2504
MAP_CENTRE=(1024,704)


def rgb(path):
    return np.asarray(Image.open(path).convert('RGB'))


class Library:
    def __init__(self,folder):
        self.plates={}
        self.folder=folder
        self.sheet={}
        self.views={}
        for kind in ['Buildings','Objects']:
            for record in json.loads((folder/kind/'Drawings.json').read_text())['views']:
                self.plates[record['name']]=(kind,record)
    def image(self,name,channel):
        k=name,channel
        if k not in self.sheet:
            kind,rec=self.plates[name]
            self.sheet[k]=np.asarray(Image.open(self.folder/kind/(rec['texture']+channel+'.png')).convert('RGBA'))
        return self.sheet[k]
    def frame(self,name,phase,tick,key):
        cache=name,phase,tick,key
        if cache in self.views:return self.views[cache]
        kind,rec=self.plates[name]
        w,h=rec['width'],rec['height']
        if tick%16==0:
            y,x=(phase*2+key//4)*h,(key%4)*w
            a=self.image(name,'')[y:y+h,x:x+w]
            ground=self.image(name,'-LightFoot')[y:y+h,x:x+w]
            pad=0
        else:
            pad=PAD
            fullw,fullh=w+pad*2,h+pad*2;cols,rows=(fullw+7)//8,(fullh+7)//8
            index=self.image(name,'-TurnIndex')[::-1]
            ids=index.reshape(-1,4)[(phase*128+tick)*rows*cols:(phase*128+tick+1)*rows*cols,:3].astype(np.int32)
            tile=(ids[:,0]+ids[:,1]*256+ids[:,2]*65536).reshape(rows,cols)
            def unpack(channel):
                bank=self.image(name,channel)[::-1]
                bank=bank.reshape(bank.shape[0]//8,8,128,8,4).transpose(0,2,1,3,4).reshape(-1,8,8,4)
                return bank[tile].transpose(0,2,1,3,4).reshape(rows*8,cols*8,4)[:fullh,:fullw]
            a,ground=unpack('-TurnInk'),unpack('-TurnSite')
        self.views[cache]=(a,ground,rec['pivotX']+pad,rec['pivotY']+pad)
        return self.views[cache]


class Foot:
    def __init__(self,r,lib,groups,bg):
        self.id=int(r['id']);self.name=r['asset'];self.group=int(r['group'])
        self.part=int(r.get('part','-1' if self.name in ('Footbridge','RepairBridge') else '0'))
        self.card=r.get('card')=='1'
        if self.card:
            x,y,w,h=[int(r[n]) for n in ('left','top','width','height')]
            self.x,self.y=max(0,x),max(0,y);self.w=max(0,min(SIZE,x+w)-self.x);self.h=max(0,min(SIZE,y+h)-self.y)
            self.depth=np.full((self.h,self.w),float(r['depth']),dtype='f')
            patch=groups[self.group][self.y:self.y+self.h,self.x:self.x+self.w]
            self.opaque=np.abs(patch.astype('i2')-bg).sum(axis=2)>24
            self.inner=ndimage.binary_erosion(self.opaque,structure=np.ones((3,3),bool))
            self.near=self.far=self.depth
            return
        x,y=float(r['x']),float(r['y']);theta=math.radians(float(r['yaw']));s,c=math.sin(theta),math.cos(theta)
        flip=int(r['flip']);tick=int(r['tick']);key=int(r['key'])
        if flip:tick=(-tick)%128
        rgba,site,px,py=lib.frame(self.name,int(r['phase']),tick,key)
        if flip:
            rgba,site=rgba[:,::-1],site[:,::-1]
            px=rgba.shape[1]-px
        dx,dy=x-MAP_CENTRE[0],y-MAP_CENTRE[1]
        # The camera captures a native-size texel at the centre of every output pixel.
        self.x=math.ceil(SIZE*.5+c*dx-s*dy-px-.5)
        self.y=math.ceil(SIZE*.5+s*dx+c*dy-py-.5)
        self.w,self.h=rgba.shape[1],rgba.shape[0]
        sx=site[:,:,0].astype('f')-128
        self.depth=s*(x+(-sx if flip else sx))+c*(y+site[:,:,1].astype('f')-128)
        self.opaque=(rgba[:,:,3]>=250)&(site[:,:,3]>=250)
        if self.part:
            if tick%16:
                rail=(site[:,:,2]&7)>>1
                self.opaque &= rail==(self.part if self.part>0 else 0)
            else:
                kind,rec=lib.plates[self.name]; w,h=rec['width'],rec['height']
                sy,sx=(int(r['phase'])*2+key//4)*h,(key%4)*w
                for n,channel in ((1,'-NorthRail'),(2,'-SouthRail')):
                    mask=lib.image(self.name,channel)[sy:sy+h,sx:sx+w,3]
                    if flip:mask=mask[:,::-1]
                    if self.part<0:self.opaque &= mask==0
                    elif self.part==n:self.opaque &= mask>=250
        if self.part<0:
            # Only the railings can stand above people and plants. The walkable
            # floor and the terrain share the ground plane behind all billboards.
            self.depth[:]=-5000
        radius=1
        if abs(float(r['yaw'])*128/360-round(float(r['yaw'])*128/360))>.001:
            # Both nearest recorded headings contribute during a sub-tick exposure.
            # Their inverse warp can move the native sample; establish a conservative
            # depth interval over every texel within the maximum angular displacement.
            phase=int(r['phase']);fraction=float(r['yaw'])*128/360
            other=math.floor(fraction) if int(r['tick'])!=math.floor(fraction)%128 else math.ceil(fraction)
            other%=128
            if flip:other=(-other)%128
            other_key=(round(other/16))%8
            alternate,alt_site,ax,ay=lib.frame(self.name,phase,other,other_key)
            if flip:alt_site=alt_site[:,::-1];alternate=alternate[:,::-1]
            if alt_site.shape==site.shape and self.part==0:
                gx=alt_site[:,:,0].astype('f')-128
                alt_depth=s*(x+(-gx if flip else gx))+c*(y+alt_site[:,:,1].astype('f')-128)
                self.opaque &= (alternate[:,:,3]>=250)&(alt_site[:,:,3]>=250)
                self.far=np.minimum(self.depth,alt_depth)
                self.near=np.maximum(self.depth,alt_depth)
            else:self.far=self.near=self.depth
            # 2.8125° is the largest possible difference to either donor. Bound
            # displacement by the largest local horizontal radius on this object.
            coords=site[:,:,:2].astype('f')-128
            radial=np.sqrt(np.sum(coords*coords,axis=2))
            radius=1+math.ceil(float(radial[site[:,:,3]>200].max(initial=0))*2*math.sin(math.pi/128))
        else:self.far=self.near=self.depth
        self.far=ndimage.minimum_filter(self.far,2*radius+1)
        self.near=ndimage.maximum_filter(self.near,2*radius+1)
        # The game may shift a pixel at a rake, beam/roof seam, or foliage edge.
        # Test interiors of continuous surfaces with stable registration.
        self.inner=ndimage.binary_erosion(self.opaque,structure=np.ones((2*radius+1,2*radius+1),bool)) & (self.near-self.far<5+2*radius)
    def __repr__(self):return f'{self.name}#{self.id}'


def sheets(pose,lib):
    rows=list(csv.DictReader((pose/'subjects.tsv').open(),delimiter='\t'))
    groups=[rgb(p) for p in sorted(pose.glob('group-*.png'))]
    composite=rgb(pose/'composite.png')
    bg=composite[0,0]
    if not rows:raise ValueError('Empty map capture at '+str(pose))
    objects=[Foot(r,lib,groups,bg) for r in rows]
    unique=np.zeros(composite.shape[:2],dtype='u1')
    visible=np.nonzero(np.any(composite!=bg,axis=2))
    painted=composite[visible].astype('i2');counted=np.zeros(painted.shape[0],dtype='u1')
    for plate in groups:
        counted += (np.max(np.abs(plate[visible].astype('i2')-painted),axis=1)<=1)
    unique[visible]=counted
    nearby={}
    def neighbourhood(obj):
        for y in range(obj.y//64,(obj.y+obj.h)//64+1):
            for x in range(obj.x//64,(obj.x+obj.w)//64+1):yield x,y
    for i,obj in enumerate(objects):
        for cell in neighbourhood(obj):nearby.setdefault(cell,[]).append(i)
    all_count=bad_count=0;issues=[]
    for i,a in enumerate(objects):
        matches={j for cell in neighbourhood(a) for j in nearby[cell] if j>i}
        for j in matches:
            b=objects[j]
            if a.group==b.group or (a.card and b.card):continue
            x=max(a.x,b.x,0);y=max(a.y,b.y,0);ex=min(a.x+a.w,b.x+b.w,SIZE);ey=min(a.y+a.h,b.y+b.h,SIZE)
            if ex<=x or ey<=y:continue
            sa=np.s_[y-a.y:ey-a.y,x-a.x:ex-a.x];sb=np.s_[y-b.y:ey-b.y,x-b.x:ex-b.x];screen=np.s_[y:ey,x:ex]
            valid=a.inner[sa]&b.inner[sb]
            if not valid.any():continue
            az,bz=a.depth[sa],b.depth[sb]
            layers=(groups[a.group][screen].astype('i2'),groups[b.group][screen].astype('i2'))
            target=composite[screen].astype('i2')
            # Only compare pixels that actually came from one of these two
            # isolated draws. Another object can hide both from this bearing.
            seen=[np.max(np.abs(g-target),axis=2)<=1 for g in layers]
            valid &= (seen[0]^seen[1]) & (unique[screen]==1)
            valid &= (a.far[sa]>b.near[sb]+1.5)|(b.far[sb]>a.near[sa]+1.5)
            for g in layers:valid &= (abs(g-bg).sum(axis=2)>15)
            valid &= abs(layers[0]-layers[1]).sum(axis=2)>15
            count=int(valid.sum())
            if not count:continue
            wrong=valid & ((az>bz)!=seen[0])
            bad=int(wrong.sum())
            all_count+=count;bad_count+=bad
            issues.append(dict(a=str(a),b=str(b),billboard=bool(a.card or b.card),examined=count,incorrect=bad,examples=[(x+int(xp),y+int(yp),round(float(az[yp,xp]),2),round(float(bz[yp,xp]),2)) for yp,xp in np.argwhere(wrong)[:3]]))
    lib.views.clear()
    return dict(yaw=float(rows[0]['yaw']),placements=len(rows),comparablePairs=len(issues),examined=all_count,incorrect=bad_count,pairs=sorted(issues,key=lambda p:p['incorrect'],reverse=True))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('capture',type=Path)
    ap.add_argument('--drawings',type=Path,default=Path('Agents Arena/Assets/FordFlat/Resources/FordFlat'))
    ap.add_argument('--poses',type=int,default=24,help='Number of captured angles (older proofs used sixteen).')
    ap.add_argument('--follow',action='store_true',help='Consume each pose while the editor captures the full walk.')
    args=ap.parse_args()
    lib=Library(args.drawings);records=[]
    for number in range(args.poses):
        pose=args.capture/'map'/f'{number:02}'
        def ready():
            path=pose/'subjects.tsv'
            return path.exists() and path.stat().st_size>100
        while args.follow and not ready():time.sleep(1)
        if not ready():continue
        row=sheets(pose,lib);records.append(row)
        print(f"{row['yaw']:.2f}°: {row['incorrect']}/{row['examined']} wrong across {row['comparablePairs']} pairs",flush=True)
        out=args.capture/'map-depth.json'
        out.write_text(json.dumps(records,ensure_ascii=False,indent=2))
