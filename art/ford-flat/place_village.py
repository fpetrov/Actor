"""Prepare the eight-view village layout from the approved front-view map.

Projection overlaps are natural. Occupied *world* space, however, cannot be shared by a
well, a fence, a wheel or the roots of a plant. Use the registered ground coordinates of
the paintings so that cantilevers, mill wheels and cart shafts stay clear at every yaw.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, signal

ROOT = Path(__file__).resolve().parents[2]
FORD = ROOT/'Agents Arena/Assets/Art/Ford/Map'
FLAT = ROOT/'Agents Arena/Assets/FordFlat'
TREES = {'Fir','Oak','Birch','Willow','BentFir'}
TUFT = {'Briar':14,'Reeds':11,'Sedge':8,'Herbs':9,'MeadowGrass':8,'SilverGrass':9}
PEOPLE = {'Baker','BellKeeper','Herbalist','Miller','Carpenter'}
WATER = {'RiverFoam','RiverGlints','LanternReflection'}
BOOK = {view['name']:(group,view) for group in ('Buildings','Objects') for view in
        json.loads((FLAT/'Resources/FordFlat'/group/'Drawings.json').read_text())['views']}
sys.path.insert(0,str(ROOT/'art/village'))
from lighting import WINDOWS

HOUSES = {k for k,(g,_) in BOOK.items() if g=='Buildings'}
CROSSINGS={'Footbridge','RepairBridge','FordStones','Landing'}


@dataclass
class Mask:
    x: int
    y: int
    ink: np.ndarray

    def flip(self):
        return Mask(1-self.x-self.ink.shape[1], self.y, self.ink[:,::-1])

    def box(self, x, y):
        y += 1  # FordVillage places each drawing's pivot one pixel below its map entry.
        return x+self.x,y+self.y,x+self.x+self.ink.shape[1],y+self.y+self.ink.shape[0]


def ellipse(rx,ry,y=0):
    dy,dx=np.mgrid[-ry:ry+1,-rx:rx+1]
    return Mask(-rx,y-ry,dx**2/max(1,rx)**2+dy**2/max(1,ry)**2<=1)


def rect(l,t,r,b):
    return Mask(l,t,np.ones((b-t+1,r-l+1),bool))


def trimmed(a):
    yy,xx=np.where(a)
    x,y=xx.min(),yy.min()
    return Mask(int(x-128),int(y-128),a[y:yy.max()+1,x:xx.max()+1])


@lru_cache(None)
def footprint(name, flip=False):
    if flip:
        return footprint(name).flip()
    if name in BOOK:
        group,plate=BOOK[name]
        data=np.array(Image.open(FLAT/'Resources/FordFlat'/group/(name+'-LightFoot.png')))
        contacts=data[data[:,:,3]>63]
        ink=np.zeros((256,256),bool)
        ink[contacts[:,1],contacts[:,0]]=True
        ink=ndimage.binary_fill_holes(ndimage.binary_closing(ink,iterations=2))
        # A bridge reserves the walkable deck too. No decorative boulder or tree
        # may grow through it even though travellers can walk between the rails.
        if name in ('Footbridge','RepairBridge'):
            l,t,r,b=plate['footprint']
            ink[128+int(t):129+int(b),128+int(l):129+int(r)]=True
        return trimmed(ink)
    if name in PEOPLE or name=='Traveller':
        return ellipse(7,5,-3)
    if name in TREES:
        return ellipse(9,7,-5)
    if name in TUFT:
        radius=TUFT[name]
        return ellipse(radius,max(4,radius//2),-4)
    if name=='OilTorch':
        return ellipse(6,5,-3)
    if name=='KitchenGarden':
        return rect(-30,-33,25,-8)
    if name=='Landing':
        return rect(-27,-32,27,-7)
    if name=='FordStones':
        return rect(-79,-30,78,-9)
    raise ValueError('Unclassified village placement: '+name)


def kind(name):
    if name in WATER: return 'water'
    if name in TUFT: return 'foliage'
    return 'solid'


def overlap(a,b):
    x=max(a[0],b[0]);y=max(a[1],b[1]);r=min(a[2],b[2]);s=min(a[3],b[3])
    if x>=r or y>=s:return False
    return np.any(a[4][y-a[1]:s-a[1],x-a[0]:r-a[0]] & b[4][y-b[1]:s-b[1],x-b[0]:r-b[0]])


@lru_cache(None)
def rendered_footprint(name,flip=False):
    if flip:return rendered_footprint(name).flip()
    mask=footprint(name)
    if name not in BOOK:return mask
    # Independently verify the full circle, including sparse individual paint
    # pixels which disappear when closing the play-space silhouettes for placement.
    group,_=BOOK[name]
    image=np.zeros((256,256),bool)
    image[128+mask.y:128+mask.y+mask.ink.shape[0],128+mask.x:128+mask.x+mask.ink.shape[1]]=mask.ink
    for suffix in ('-LightFoot','-TurnSite'):
        data=np.array(Image.open(FLAT/'Resources/FordFlat'/group/(name+suffix+'.png')))
        contacts=data[data[:,:,3]>63]
        image[contacts[:,1],contacts[:,0]]=True
    return trimmed(image)


def pair_audit(objects):
    """Independent pairwise check. Sparse spatial buckets keep all 1,599 entries affordable."""
    seen=defaultdict(list)
    counts=Counter()
    pairs=[]
    for i,o in enumerate(objects):
        name=o['asset'];group=kind(name)
        if group=='water':continue
        mask=rendered_footprint(name,o.get('flip',False))
        box=mask.box(o['x'],o['y'])+(mask.ink,)
        cells=[(x,y) for x in range(box[0]//64,(box[2]-1)//64+1) for y in range(box[1]//64,(box[3]-1)//64+1)]
        candidates={j:(other,shape) for cell in cells for j,other,shape in seen[cell]}
        for j,(other,shape) in candidates.items():
            if group=='foliage' and kind(other)=='foliage': continue
            if overlap(box,shape):
                counts[' / '.join(sorted((group,kind(other))))]+=1
                pairs.append((j,i,other,name))
        for cell in cells:seen[cell].append((i,name,box))
    return dict(counts),pairs


def priority(name):
    if name in CROSSINGS:return -1
    if name in HOUSES:return 0
    if name in {'OilTorch','LampPost'}:return 1
    if name=='KitchenGarden':return 2
    if name=='Fence':return 3
    if name in PEOPLE:return 4
    if name=='Well':return 5
    if name in BOOK:return 6
    if name in TREES:return 7
    return 8


@lru_cache(None)
def padded(name,flip,pad):
    m=footprint(name,flip)
    if not pad:return m
    return Mask(m.x-pad,m.y-pad,ndimage.binary_dilation(np.pad(m.ink,pad),ellipse(pad,pad).ink))


def stamp(layer,mask,x,y):
    l,t,r,b=mask.box(x,y)
    h,w=layer.shape
    if l<0 or t<0 or r>w or b>h:
        raise ValueError(f'Placement outside map: {(l,t,r,b)}')
    layer[t:b,l:r]|=mask.ink


def invalid_at(layer, mask, x, y):
    l,t,r,b=mask.box(x,y)
    return l<0 or t<0 or b>layer.shape[0] or r>layer.shape[1] or np.any(layer[t:b,l:r]&mask.ink)


def invalid_positions(layer,mask,x,y,radius):
    # At result[dy,dx], the mask origin is x-radius+dx, y-radius+dy.
    l,t,r,b=mask.box(x-radius,y-radius)
    r+=2*radius;b+=2*radius
    h,w=layer.shape
    image=layer[max(0,t):min(h,b),max(0,l):min(w,r)]
    image=np.pad(image,((max(0,-t),max(0,b-h)),(max(0,-l),max(0,r-w))),constant_values=True)
    hits=signal.fftconvolve(image.astype('f'),mask.ink[::-1,::-1].astype('f'),mode='valid')
    return hits>.5


def corrected(layout,mill,mill_cargo):
    objects=layout['objects']
    ground=np.asarray(Image.open(FORD/'Footpaths.png').convert('L'))>127
    terrain=ndimage.distance_transform_edt(ground)-ndimage.distance_transform_edt(~ground)
    road=Image.new('1',(ground.shape[1],ground.shape[0]));roads=ImageDraw.Draw(road)
    for route in layout['routes']:
        roads.line([tuple(p) for p in route['points']],fill=1,width=max(5,round(route['width']*.4)))
    road=np.asarray(road)
    # A crossing appears as land in the passage image. Interpolate the centre
    # across the crossing so that transplanted reeds stay on their own bank.
    river=np.full(ground.shape[0],np.nan)
    for row in range(ground.shape[0]):
        water=np.flatnonzero(~ground[row,850:1550])+850
        runs=np.split(water,np.flatnonzero(np.diff(water)>1)+1)
        if len(water):
            widest=max(runs,key=len)
            if len(widest)>20:river[row]=(widest[0]+widest[-1])/2
    valid=np.flatnonzero(np.isfinite(river))
    river=np.interp(np.arange(len(river)),valid,river[valid])
    solid=np.zeros_like(ground)
    architecture=np.zeros_like(ground)
    stems=np.zeros_like(ground)
    spawn=ellipse(7,5,-3)
    for x,y in [(894,714),(layout['spawnX'],layout['spawnY'])]:stamp(solid,spawn,x,y)
    changes=[]
    for i in sorted(range(len(objects)),key=lambda n:priority(objects[n]['asset'])):
        obj=objects[i];name=obj['asset'];flip=obj.get('flip',False);x,y=obj['x'],obj['y']
        if name in WATER:continue
        initial=(x,y)
        if obj is mill_cargo:
            # Delivery baskets sit on the firm verge across the mill lane. On the
            # river side their pale handles line up with the spinning waterwheel,
            # even when the baskets' feet and the wheel's sill are far apart.
            x,y=mill['x']+33,mill['y']+76
        if name=='Reeds' and initial==(mill['x']-37,mill['y']-2):
            # The wheel race is kept clear of reeds. This clump belongs on its
            # upstream bank, even once the cargo has been carried away.
            x,y=mill['x']+8,mill['y']-85
        mask=footprint(name,flip)
        constraints=[(solid,padded(name,flip,9) if name=='Well' else mask)]
        if name in TUFT:constraints.append((stems,ellipse(4,4)))
        if name in TREES:
            radius={'Oak':49,'Willow':35,'Birch':26,'BentFir':30,'Fir':30}[name]
            constraints.append((architecture,ellipse(radius,radius,-5)))
        if any(invalid_at(block,shape,x,y) for block,shape in constraints):
            if name in CROSSINGS:
                raise ValueError(f'Fixed foundation intersects at {name}, {(x,y)}')
            if name not in TUFT and name not in PEOPLE and not invalid_at(road,mask,x,y):
                constraints.append((road,mask))
            radius=144
            yy,xx=np.mgrid[-radius:radius+1,-radius:radius+1]
            bad=np.logical_or.reduce([invalid_positions(block,shape,x,y,radius) for block,shape in constraints])
            ly=np.clip(y+yy,0,ground.shape[0]-1);lx=np.clip(x+xx,0,ground.shape[1]-1)
            # Keep reeds on their own bank and keep waterside boulders in their
            # original habitat. All movable village fixtures stand on dry soil.
            original=terrain[y,x];soil=terrain[ly,lx]
            if name in TUFT and not road[y,x]:
                bad|=road[ly,lx]
            if name in TUFT or name in TREES or name in {'Boulder','FallenTrunk','Rowboat'}:
                bad|=(soil>0)!=(original>0)
                if name in {'Reeds','Sedge','Rowboat'}:
                    bad|=np.abs(soil-original)>10
                    if abs(x-river[y])<150:bad|=(lx>river[ly])!=(x>river[y])
            else:
                bad|=soil<4
            cost=xx.astype(float)**2+yy.astype(float)**2
            if name=='Fence':
                neighbours=[q for j,q in enumerate(objects) if j!=i and q['asset']=='Fence' and
                            abs(q['x']-x)<60 and abs(q['y']-y)<=4]
                if neighbours:cost+=3*yy**2
            if not np.any(~bad):
                raise ValueError(f'No clear nearby location for {name} {x,y}')
            row,col=np.unravel_index(np.argmin(np.where(bad,np.inf,cost)),cost.shape)
            nx,ny=x+int(xx[row,col]),y+int(yy[row,col])
            x,y=nx,ny
        if (x,y)!=initial:
            changes.append(dict(index=i,asset=name,old=list(initial),new=[x,y]))
            obj.update(x=x,y=y)
        if name in TUFT:
            stamp(stems,ellipse(2,2),x,y)
        else:
            pad=10 if name=='Well' else 7 if name in HOUSES else 3
            stamp(solid,padded(name,flip,pad),x,y)
            if name in HOUSES:stamp(architecture,mask,x,y)
    return changes


class TurnInk:
    """Read the same lossless tile pages as the running village."""
    def __init__(self,name):
        group,v=BOOK[name]
        folder=FLAT/'Resources/FordFlat'/group
        self.pivot=np.asarray([v['pivotX']+16,v['pivotY']+16])
        self.size=(v['height']+32,v['width']+32)
        self.rows,self.cols=tuple((n+7)//8 for n in self.size)
        self.phases=v['phases']
        packed=np.asarray(Image.open(folder/(name+'-TurnIndex.png')).convert('RGB'))[::-1].reshape(-1,3)
        self.index=packed@np.array([1,256,65536])
        self.ink=np.asarray(Image.open(folder/(name+'-TurnInk.png')))[::-1,:,3]

    def silhouette(self,step):
        stamps=self.rows*self.cols
        out=np.zeros((self.rows*8,self.cols*8),bool)
        axis=np.arange(8)
        for phase in range(self.phases):
            page=(phase*128+step)*stamps
            ids=self.index[page:page+stamps].reshape(self.rows,self.cols)
            y=(ids//128*8)[:,:,None,None]+axis[None,None,:,None]
            x=(ids%128*8)[:,:,None,None]+axis[None,None,None,:]
            ink=self.ink[y,x].transpose(0,2,1,3).reshape(out.shape)
            out|=ink>32
        return out[:self.size[0],:self.size[1]]


def mill_yard_gap(mill,cargo):
    # Disjoint footprints alone permit the pale rice sacks to touch the wheel in
    # silhouette. Regress the actual paintings, with every phase of the wheel.
    wheel=TurnInk(mill['asset']);basket=TurnInk(cargo['asset'])
    delta=np.array([cargo['x']-mill['x'],cargo['y']-mill['y']])
    gaps=[]
    for step in range(128):
        angle=step*2*np.pi/128
        c,s=np.cos(angle),np.sin(angle)
        delta_screen=np.array([[c,-s],[s,c]])@delta
        left=wheel.silhouette(step)
        right=basket.silhouette(step)
        overlap=signal.fftconvolve(left.astype('f'),right[::-1,::-1].astype('f'),mode='full')>.5
        offset=delta_screen+wheel.pivot-basket.pivot+np.array(right.shape[::-1])-1
        # If the objects are moved farther apart later, pad the correlation
        # domain instead of clipping offsets back onto its border.
        extent=np.array(overlap.shape[::-1]);sample=np.rint(offset).astype(int)
        pad=int(max(0,*(-sample),*(sample-extent+1)))+1
        distance=ndimage.distance_transform_edt(~np.pad(overlap,pad))
        x,y=sample+pad
        gaps.append(float(distance[y,x]))
    result={'minimumFullCircle':min(gaps),'minimumFrom247to293':min(gaps[88:105]),'at270':gaps[96]}
    if result['minimumFullCircle']<4 or result['minimumFrom247to293']<6:
        raise ValueError(f'Wheel and cargo silhouettes touch or nearly touch: {result}')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--check',action='store_true')
    options=parser.parse_args()
    original=json.loads((FORD/'Village.json').read_text())
    mill=next(o for o in original['objects'] if o['asset']=='Watermill')
    cargo=min((o for o in original['objects'] if o['asset']=='Supplies'),
             key=lambda o:(o['x']-mill['x'])**2+(o['y']-mill['y'])**2)
    before,pairs=pair_audit(original['objects'])
    changes=corrected(original,mill,cargo)
    after,remaining=pair_audit(original['objects'])
    sightline=mill_yard_gap(mill,cargo)
    if remaining:raise ValueError(f'Occupied footprints remain: {remaining[:10]}')
    # Window locations belong to the original lighting field. When a lantern
    # has to move, the light bake below regenerates both the field and indices.
    moved_lights=[c for c in changes if c['asset'] in HOUSES or c['asset']=='LampPost']
    emitters=[]
    for obj in original['objects']:
        name,x,y=obj['asset'],obj['x'],obj['y']
        if name=='LampPost' and obj['clip']=='Lit':emitters.append(dict(x=x+6,y=y-4))
        sign=-1 if obj.get('flip') else 1
        for offset,sill,*_ in WINDOWS.get(name,()):
            emitters.append(dict(x=x+sign*offset,y=y+sill))
    original['lightSources']=emitters
    output=FLAT/'Map/Village.json'
    data=json.dumps(original,ensure_ascii=False,separators=(',',':'))+'\n'
    if options.check:
        if output.read_text()!=data:raise ValueError('Flat village layout is stale')
    else:
        output.write_text(data)
    if options.report:
        options.report.parent.mkdir(parents=True,exist_ok=True)
        options.report.write_text(json.dumps(dict(placements=len(original['objects']),before=before,after=after,
            beforePairs=pairs,adjustments=changes,movedLightFixtures=moved_lights,millYardPixels=sightline),indent=2)+'\n')
    print(len(changes),'relocated;',before,'before;',after,'after;',len(moved_lights),'relocated light fixtures')


if __name__=='__main__':
    main()
