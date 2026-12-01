"""Build the Ford's textured relief meshes, ground contacts and solid walking surface.

Coordinates are native pixels: X runs east, Y south, Z up. Front faces sample the
original, animated Aseprite drawing. UVs with a negative U sample the joinery sheet.
"""
from pathlib import Path
import argparse
import json
import math
import random
import struct
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

art = Path(__file__).resolve().parents[2] / 'Agents Arena/Assets/Art/Ford'
folder = art / 'Map'
options = argparse.ArgumentParser(description=__doc__)
options.add_argument('--flat', action='store_true', help='Paint footprint shadows and passage for the eight-view scene')
flat = options.parse_args().flat
destination = art.parents[1] / 'FordFlat/Map' if flat else folder
destination.mkdir(exist_ok=True)
sizes = {p.stem: struct.unpack_from('<HH',p.read_bytes(),8) for p in art.rglob('*.aseprite')}
models = {}
rng = random.Random(413)
# Native timber, masonry and bark for the previously unseen ends/backs.
grain = Image.new('RGB',(96,96),'#49383b')
d = ImageDraw.Draw(grain)
for oy,palette in [(0,('#493237','#654740','#805c4a','#a58062')),
                   (32,('#39353c','#565059','#71676b','#928181')),
                   (64,('#3b3035','#53403c','#72564a','#95705a'))]:
    for y in range(oy,oy+32):
        for x in range(96):
            r=rng.random()
            idx=0 if (y-oy)%7==0 else 3 if (y-oy)%7==1 and r>.31 else (1 if r<.28 else 2)
            d.point((x,y),fill=palette[idx])
    for row in range(5):
        for x in range((row*17)%25,96,28):
            yy=oy+row*7
            d.line((x,yy,x, min(oy+31,yy+6)), fill=palette[0])
            if oy!=32: d.point((x+2,min(oy+31,yy+3)),fill=palette[0])
    if oy!=32:
        for _ in range(25):
            x=rng.randrange(90);y=oy+rng.randint(2,28)
            d.line((x,y,x+rng.randint(2,6),y),fill=palette[1])
if not flat: grain.save(folder/'Joinery.png')

class Model:
    def __init__(self,name):
        self.name=name
        self.w,self.h=sizes[name]
        self.vertices=[];self.base=[];self.shadow=[]
        models[name]=self

    def face(self,points,uv=None,shade=1,wood=None):
        if uv is None and wood is None:
            uv=[(x+self.w/2,self.h+y-z) for x,y,z in points]
        if wood is not None:
            a,b,c=points[:3]
            width=max(2,min(92,math.dist(a,b)))
            height=max(2,min(29,math.dist(b,c)))
            uv=[(-2,wood+1),(-2-width,wood+1),(-2-width,wood+1+height),(-2,wood+1+height)][:len(points)]
        for i in range(1,len(points)-1):
            for j in [0,i,i+1]:
                self.vertices.append((*points[j],*uv[j],shade))

    def box(self,x0,x1,y0,y1,z0,z1,wood=0,front=True):
        f=self.face
        f([(x0,y1,z1),(x1,y1,z1),(x1,y1,z0),(x0,y1,z0)],wood=None if front else wood)
        f([(x1,y0,z1),(x0,y0,z1),(x0,y0,z0),(x1,y0,z0)],shade=.88,wood=wood)
        for x,shade in [(x0,.90),(x1,.97)]:
            f([(x,y0,z1),(x,y1,z1),(x,y1,z0),(x,y0,z0)],shade=shade,wood=wood)
        f([(x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)],shade=1.05,wood=wood)

    def footprint(self,x0,x1,y0,y1,oval=False):
        self.base.append((x0,x1,y0,y1,oval))

    def card(self,x0,x1,yt,yb,depth):
        # Upright cutout in a true, fixed plane (bell, sail, open wheel spokes).
        self.face([(x0,depth,depth-yt),(x1,depth,depth-yt),(x1,depth,depth-yb),(x0,depth,depth-yb)])

    def ring(self,cx,cy,cz,rx,rz):
        for j in range(24):
            angles=[j*math.tau/24,(j+1)*math.tau/24]
            rim=[(cx+rx*math.cos(a),cz+rz*math.sin(a)) for a in angles]
            p,q=rim
            self.face([(p[0],cy-1,p[1]),(q[0],cy-1,q[1]),(q[0],cy+1,q[1]),(p[0],cy+1,p[1])],wood=64)
            for side in (cy-1,cy+1):
                pts=[(cx,side,cz),(p[0],side,p[1]),(q[0],side,q[1])]
                uv=[(self.w/2+x,self.h-3-z) for x,_,z in pts]
                self.face(pts,uv,1 if side==cy+1 else .88)

def fence():
    m=Model('Fence')
    for z in (5,13):m.box(-19,19,-6,-3,z,z+3)
    for x in [-18,0,18]:
        m.box(x-2.5,x+2.5,-7,-2,0,20 if x else 17)
        m.footprint(x-2.5,x+2.5,-7,-2,True)
    m.footprint(-20,20,-6,-3)

def cart():
    m=Model('Cart')
    for y in (-18,-3):m.ring(-9,y,10,9.7,9.6)
    m.box(-24,10,-18,-5,9,15)
    for x0,x1,top in [(-23,-11,28),(-12,2,31),(2,9,26)]:m.box(x0,x1,-16,-6,15,top)
    for y in (-16,-4):m.box(8,26,y-1,y+1,11,13)
    m.footprint(-23,10,-19,-2)
    for y in (-16,-4):m.footprint(9,26,y-1,y+1)

def house(name,left,right,eave,ridge,depth,front,overhang=3):
    m=Model(name);w,h=m.w,m.h
    l,r=left-w/2,right-w/2
    back=front-depth;mid=(back+front)/2
    z=front-(eave-h); peak=mid-(ridge-h)
    peak=max(z+4,peak)
    # The chosen roof ridge matches the north drawing at its highest point.
    mid=ridge-h+peak
    m.footprint(l,r,back,front)
    m.box(l,r,back,front,0,z,front=False)
    # Mortised rear framing, a stone sill, and recessed shutter panels on the gable ends.
    for x in np.linspace(l+3,r-3,4):
        m.box(x-1.4,x+1.4,back-1.2,back+.3,2,z,wood=64,front=False)
    m.box(l,r,back-1.5,back+.5,0,4,wood=32,front=False)
    m.box(l,r,back-1.5,back+.5,z-3,z,wood=64,front=False)
    for a,b in [(l-1.5,l),(r,r+1.5)]:
        y=(back+front)/2
        m.box(a,b,y-4.5,y+4.5,z*.39,z*.72,wood=64,front=False)
        m.box(a-.2,b+.2,y-5,y+5,z*.39-1,z*.39+1,wood=32,front=False)
    # Front artwork and the carved sill precede the wall by a fraction of a native pixel.
    m.card(l,r,eave-h,front,front+.18)
    a,b=l-overhang,r+overhang
    near=front+2;far=back-2
    frontRoof=[(a,mid,peak),(b,mid,peak),(b,near,z),(a,near,z)]
    m.face(frontRoof)
    backRoof=[(b,mid,peak),(a,mid,peak),(a,far,z),(b,far,z)]
    m.face(backRoof,[(x+w/2,h+(mid if i<2 else near)-zz) for i,(x,y,zz) in enumerate(backRoof)],.89)
    for x in (a,b):
        m.face([(x,far,z),(x,near,z),(x,mid,peak)],wood=0,shade=.94)
    # The gutters, signs, working mill wheel and chimney keep their original frame UVs.
    m.card(-w/2,a,-h,1,front-2)
    m.card(b,w/2,-h,1,front-2)
    m.card(a,b,-h,ridge-h,mid)
    m.card(a,b,front,1,front)
    # Corner posts and exposed stone footing give the gable/rear their own silhouette.
    for x in (l+1,r-1):
        m.box(x-1.3,x+1.3,back-1,back+2,0,z,wood=64,front=False)
    for x in (l,r):
        m.box(x-1,x+1,back,front,0,3,wood=32,front=False)

def timber_frame(name,depth):
    m=Model(name);w,h=m.w,m.h
    m.card(-w/2,w/2,-h,0,-3)
    m.card(-w/2,w/2,-h,0,-3-depth)
    for sign in (-1,1):
        x=sign*w*.26
        m.box(x-2,x+2,-3-depth,-3,0,4,wood=64)
        m.box(x-2,x+2,-3-depth,-3,h*.65,h*.65+3)
    m.footprint(-w*.29,w*.29,-3-depth,-3)

def mound(name,left,right,front,depth,top,roundness):
    # A closed, rounded cross section. Each point samples the north drawing;
    # on the reverse slope project to the matching painted front slope.
    m=Model(name);w,h=m.w,m.h
    xc=(left+right)/2-w/2;rx=(right-left)/2
    cy=front-depth/2;ry=depth/2;crest=cy-(top-h)
    def point(theta,level):
        a=level*math.pi/2
        spread=(math.cos(a)**roundness)*(.95+.05*math.cos(3*theta))
        return (xc+rx*math.cos(theta)*spread,cy+ry*math.sin(theta)*spread,crest*math.sin(a))
    for j in range(32):
        t=j*math.tau/32;u=(j+1)*math.tau/32
        for k in range(8):
            pts=[point(t,k/8),point(u,k/8),point(u,(k+1)/8),point(t,(k+1)/8)]
            uv=[(x+w/2,h+cy+abs(y-cy)-z) for x,y,z in pts]
            m.face(pts,uv,.88+.12*max(0,math.sin(t)))
    m.footprint(xc-rx*.93,xc+rx*.93,front-depth,front,True)

fence();cart()
house('Bakehouse',20,121,85,33,31,-8)
house('HerbCottage',20,115,58,11,31,-9)
house('FerryHouse',20,112,52,14,29,-8)
house('Carpentry',18,129,54,10,33,-8)
house('OilHouse',25,104,49,17,28,-8)
house('Granary',19,101,53,12,32,-16)
house('Shrine',24,62,51,12,20,-9)
house('Watermill',36,126,72,12,35,-9)
timber_frame('Belfry',18);timber_frame('Sawhorse',10)
mound('Boulder',6,49,-2,22,3,.76)
mound('Woodpile',6,48,-3,20,3,.73)
mound('FallenTrunk',6,60,-4,14,2,.57)
mound('BarleySheaf',19,47,-6,16,4,.55)
mound('Supplies',6,39,-3,13,3,.40)
mound('Rowboat',18,45,-10,15,8,.38)
# Four glass faces and a fixed cantilever keep the hanging lantern above its pool.
m=Model('LampPost')
m.box(-3.6,-2.1,-7,-5,0,40,wood=64)
m.box(-3.6,7.7,-7.5,-4.9,38,40,wood=64)
m.card(-3,8,-42,-35,-6)
m.card(5,8,-42,-33,-6)
for yy in [-8,-4]:
    m.face([(4,yy,30),(9,yy,30),(9,yy,23),(4,yy,23)],[(20,14),(25,14),(25,21),(20,21)])
for xx in [4,9]:
    m.face([(xx,-8,30),(xx,-4,30),(xx,-4,23),(xx,-8,23)],[(20,14),(25,14),(25,21),(20,21)],.94)
m.box(4,9,-8,-4,30,31,wood=64,front=False)
m.footprint(-4,-2,-7,-5)
# The deck lies flat on the water, with two parapets and four raised end stones.
for name in ('Footbridge','RepairBridge'):
    m=Model(name)
    m.face([(-76,-44,0),(76,-44,0),(76,-10,0),(-76,-10,0)])
    for lip in [-44,-9]:
        m.box(-68,68,lip-1,lip+1,0,4,wood=32)
        m.footprint(-68,68,lip-1,lip+1)
        for x in [-68,68]:
            m.box(x-6,x+6,lip-3,lip+3,0,9,wood=32)
            m.footprint(x-6,x+6,lip-3,lip+3)
m=Model('GraveMarker');m.box(-8,8,-12,-7,0,21,wood=32);m.footprint(-8,8,-12,-7)
m=Model('Well')
for i in range(32):
    a,b=i*math.tau/32,(i+1)*math.tau/32
    def circ(t,k,z):return (18*k*math.cos(t),-13+11*k*math.sin(t),z)
    for k1,z1,k2,z2 in [(1,0,1,12),(1,12,.67,12),(.67,12,.67,4)]:
        pts=[circ(a,k1,z1),circ(b,k1,z1),circ(b,k2,z2),circ(a,k2,z2)]
        m.face(pts,[(x+m.w/2,m.h-13+abs(y+13)-z) for x,y,z in pts])
m.card(-22,22,-44,-17,-14);m.card(-21,21,-44,-17,-16);m.footprint(-18,18,-24,-2,True)

contact_masks={}
if flat:
    from scipy import ndimage
    manifest = art.parents[1]/'FordFlat/Resources/FordFlat/Buildings/Drawings.json'
    for building in json.loads(manifest.read_text())['views']:
        l,b,r,f = building['footprint']
        name=building['name']
        models[name].base = [(l,r,b,f,False)]
        # Below head height the mill's wheel, annex and the outboard corners of
        # stairs occupy space beyond the rectangular wall. Register those solid
        # parts on the same pixels used for passage, contact shade and hare trails.
        xyz=np.asarray(Image.open(manifest.parent/(name+'-LightFoot.png')))
        xyz=xyz[(xyz[:,:,3]>63)&(xyz[:,:,2]<=21)]
        contact=np.zeros((256,256),bool)
        contact[xyz[:,1],xyz[:,0]]=True
        contact=ndimage.binary_fill_holes(ndimage.binary_closing(contact,iterations=2))
        contact_masks[name]=Image.fromarray(np.uint8(contact)*255)
    objects=manifest.parent.parent/'Objects/Drawings.json'
    for prop in json.loads(objects.read_text())['views']:
        models[prop['name']].base=[(l,r,b,f,oval) for l,b,r,f,oval in prop['groundPatches']]

# Long rotation-independent footprints also feed hare routing and human collision.
layout=json.loads((destination/'Village.json').read_text()); walk=Image.open(folder/'Footpaths.png').convert('L')
blocks=ImageDraw.Draw(walk)
shadow=Image.new('RGBA',walk.size); shade=ImageDraw.Draw(shadow)
for obj in layout['objects']:
    if obj['asset'] in ('RepairBridge','Footbridge'):
        x,y=obj['x'],obj['y']+1
        blocks.rectangle((x-79,y-44,x+79,y-10),fill=255)
for obj in layout['objects']:
    name=obj['asset'];x,y=obj['x'],obj['y']+1
    if name in contact_masks:
        mask=contact_masks[name]
        if obj['flip']:
            mask=mask.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        left=x-127 if obj['flip'] else x-128
        walk.paste(0,(left,y-128),mask)
        shadow.paste((31,24,33,104),(left,y-128),mask)
    if name in models:
        for l,r,b,f,oval in models[name].base:
            if obj['flip']: l,r=-r,-l
            box=(round(x+l),round(y+b),round(x+r),round(y+f))
            (blocks.ellipse if oval else blocks.rectangle)(box,fill=0)
            halo=(box[0]-2,box[1]-1,box[2]+2,box[3]+1)
            fn=shade.ellipse if oval else shade.rectangle
            fn(halo,fill=(32,25,34,62));fn(box,fill=(31,24,33,104))
    elif name in {'LampPost','OilTorch','Oak','Fir','Birch','Willow','BentFir','Briar','Herbs'}:
        radius=5 if name in {'LampPost','OilTorch'} else 10 if name in {'Oak','Fir','Birch','Willow','BentFir'} else 4
        shade.ellipse((x-radius,y-radius+1,x+radius,y+radius-2),fill=(31,24,34,69))
        if name in {'Oak','Fir','Birch','Willow','BentFir'}:blocks.ellipse((x-4,y-8,x+4,y-1),fill=0)
        if name in {'OilTorch'}:blocks.ellipse((x-2,y-3,x+2,y+1),fill=0)
walk.save(destination/'VillagePassage.png')
def map_layers(path):
    data=path.read_bytes();offset=144; names=[];layers={}
    end=128+struct.unpack_from('<I',data,128)[0]
    while offset<end:
        size,kind=struct.unpack_from('<IH',data,offset);start=offset+6
        if kind==0x2004:
            n=struct.unpack_from('<H',data,start+16)[0]
            names.append(data[start+18:start+18+n].decode())
        if kind==0x2005:
            layer,x,y,_,cel=struct.unpack_from('<HhhBH',data,start)
            if cel==2 and names[layer] in ('Loam, frost and river','Dusk'):
                w,h=struct.unpack_from('<HH',data,start+16)
                im=Image.frombytes('RGBA',(w,h),zlib.decompress(data[start+20:offset+size]))
                result=Image.new('RGBA',walk.size);result.alpha_composite(im,(x,y));layers[names[layer]]=result
        offset+=size
    return layers
layers=map_layers(Path(__file__).with_name('Bell-at-the-Ford.aseprite'))
image=Image.alpha_composite(layers['Loam, frost and river'],shadow.filter(ImageFilter.GaussianBlur(1.0)))
terrain=Image.alpha_composite(image,layers['Dusk']).convert('RGB')
terrain.save(destination/'Ground.png')
if flat:
    from lighting import bake
    light,ownership,emitters=bake(layout,np.asarray(terrain))
    if emitters!=layout['lightSources']:
        raise ValueError('Flat layout and painted light registration differ; regenerate place_village.py')
    light.save(destination/'LanternLight.png')
    ownership.save(destination/'LightSources.png')
    print('Painted village ground and passage in', destination)
else:
    with (folder/'VillageGeometry.bytes').open('wb') as stream:
        stream.write(struct.pack('<4sI',b'FRD1',len(models)))
        for name,m in models.items():
            key=name.encode();stream.write(struct.pack('<B',len(key))+key)
            stream.write(struct.pack('<HHi',m.w,m.h,len(m.vertices)))
            stream.write(np.array(m.vertices,dtype='<f4').tobytes())
    print(len(models),'textured solids,',sum(len(m.vertices)//3 for m in models.values()),'triangles')
