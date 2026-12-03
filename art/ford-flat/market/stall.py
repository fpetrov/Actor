"""Photograph the timber stall, finish its Aseprite cels, then bake the turn atlas."""
import json
from functools import lru_cache
from pathlib import Path
import random
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from building_art import boarding, rear_slates
from draw_buildings import OUT, ROOT
from export_drawings import run, texture_meta
from special_buildings import GROUND, Studio, line

WIDTH, HEIGHT = 104, 85
NAME = 'WitchStall'
GROUND[(WIDTH, HEIGHT)] = (0,1)
MESH_GUIDE = Image.new('RGBA',(WIDTH,HEIGHT))
OCHRE = '#a88560'
EDGE = '#342b2c'


@lru_cache(maxsize=80)
def board(width,height,seed,chest=False):
    canvas=boarding(width,height,seed)
    d=ImageDraw.Draw(canvas)
    d.line((0,0,width-1,0),fill=OCHRE)
    d.line((0,height-1,width-1,height-1),fill=EDGE)
    if chest:
        for x in (1,width-3):
            d.line((x,0,x,height-1),fill='#514249',width=2)
            d.point((x,1), fill='#be9977')
        d.rectangle((width//2-1,2,width//2+1,4),fill='#927244')
        d.point((width//2,4),fill=EDGE)
    return canvas


@lru_cache(maxsize=7)
def tile(variant, color=False):
    canvas=Image.new('RGBA',(86,25))
    d=ImageDraw.Draw(canvas)
    if not color:
        d.rectangle((0,0,85,24),fill='#685f64')
        return canvas
    # The slate strokes are from the village sheet. Muted bruised plum on the
    # stall's oilcloth keeps wood, herbs and clay clear under the colder sky.
    source=rear_slates('HerbCottage',86,25).convert('RGBA')
    base=np.array(source)
    colors=base[:,:,:3].astype('i2')
    tint=np.array((6,-4,2))
    base[:,:,:3]=np.clip(colors+tint+variant,0,255).astype('u1')
    canvas=Image.fromarray(base)
    d=ImageDraw.Draw(canvas)
    rng=random.Random(7128+variant)
    for _ in range(31):
        x,y=rng.randrange(3,84),rng.randrange(1,23)
        shade=canvas.getpixel((x,y))
        d.line((x,y,min(x+rng.choice((0,1,2,3)),85),y),fill=tuple(min(255,v+13) for v in shade[:3])+(255,))
    d.line((0,24,85,24),fill=EDGE,width=1)
    for x,y in ((7,8),(18,18),(25,4),(43,17),(57,9),(65,21),(79,11)):
        d.point((x,y),fill='#977c78')
    return canvas


@lru_cache(maxsize=18)
def vessel(kind, facing='front'):
    canvas=Image.new('RGBA',(16,20))
    d=ImageDraw.Draw(canvas)
    palettes={
        'violet':('#433542','#684b63','#936b83','#be8c9d'),
        'amber':('#563d32','#967052','#b78c68','#d8ad6e'),
        'green':('#343c3b','#506051','#75846b','#a3ad89'),
        'soap':('#474043','#70666b','#a29189','#c8b6a0'),
    }
    if kind=='herbs':
        d.line((7,1,7,16),fill='#5b5043',width=2)
        for x,y in ((3,5),(6,4),(9,6),(3,9),(6,8),(10,11),(7,12)):
            d.line((7,4,x,y+6),fill='#5d674b')
            d.line((x,y+1,x+1,y+5),fill='#899071')
            d.point((x-1,y+2),fill='#b4a284')
        d.line((6,3,9,3),fill='#ad8a66')
        return canvas
    dark,mid,light,gleam=palettes[kind]
    points=[(6,1),(10,1),(10,6),(12,7),(13,10),(13,16),(11,18),(5,18),(3,16),(3,10),(5,7),(6,6)]
    if facing=='side':
        points=[(6,1),(9,1),(9,5),(12,8),(12,15),(10,18),(5,18),(4,15),(4,9),(6,6)]
    d.polygon(points,fill=mid,outline=EDGE)
    d.line((5,10,5,15),fill=light,width=2)
    d.line((12,10,12,16),fill=dark)
    d.line((6,16,9,16),fill=gleam)
    d.rectangle((6,1,9,3),fill='#a68b64',outline='#634a3a')
    d.point((7,8),fill=gleam)
    d.point((6,4),fill=light)
    if kind in ('violet','soap'):
        d.rectangle((7,11,10,14),fill='#a58c73')
        d.point((8,12),fill='#615044')
    return canvas


@lru_cache(maxsize=3)
def seal():
    m=Image.new('RGBA',(12,13))
    d=ImageDraw.Draw(m)
    d.polygon(((1,0),(10,0),(11,2),(11,10),(8,12),(2,11),(0,9),(0,2)),fill='#6b4e43',outline=EDGE)
    d.line((2,1,9,1),fill='#a77b57')
    d.line((3,8,8,4),fill='#dea973',width=2)
    d.line((7,3,9,3,9,6),fill='#d4ad81')
    d.point((4,4),fill='#a57f63')
    return m


def pose(bearing, color=True):
    model=Studio(MESH_GUIDE,bearing)
    tex=lambda w,h,s,chest=False: board(w,h,s,chest) if color else Image.new('RGBA',(w,h),('#655b53','#8a7768','#6d5961')[s%3])

    def front(x0,y0,x1,y1,z,pigment,light=1):
        model.face([(x0,y1,z),(x1,y1,z),(x1,y0,z),(x0,y0,z)],pigment,light=light)

    def side(x,z0,y0,z1,y1,pigment,light=1):
        model.face([(x,y1,z0),(x,y1,z1),(x,y0,z1),(x,y0,z0)],pigment,light=light)

    def top(x0,z0,x1,z1,y,pigment,light=1):
        model.face([(x0,y,z0),(x1,y,z0),(x1,y,z1),(x0,y,z1)],pigment,light=light)

    def box(x0,y0,z0,x1,y1,z1,seed):
        face=tex(x1-x0,y1-y0,seed)
        profile=tex(z1-z0,y1-y0,seed+1)
        front(x0,y0,x1,y1,z0,face)
        front(x0,y0,x1,y1,z1,face.transpose(Image.Transpose.FLIP_LEFT_RIGHT),.85)
        side(x0,z0,y0,z1,y1,profile,.86)
        side(x1,z0,y0,z1,y1,profile,.93)
        top(x0,z0,x1,z1,y1,tex(x1-x0,z1-z0,seed+2),1)
    # Fit the booth to its small forest clearing. Door opening on the east end.
    box(-36,0,0,36,3,26,4)
    for x in (-33,29):
        for z in (2,22):
            box(x,3,z,x+4,44,z+4,5)
    box(-32,3,23,30,37,25,12)
    box(-33,32,3,-29,39,23,17)
    box(28,33,3,32,40,23,18)
    box(-31,36,2,30,41,5,25)
    box(-32,3,3,14,13,15,52)
    box(-34,13,1,16,16,17,66)
    box(-28,3,17,-8,8,24,11)
    box(11,3,16,26,13,23,13)
    box(11,13,15,27,15,25,25)
    box(-28,17,21,-9,19,26,31)
    box(-27,33,20,26,35,24,37)
    box(28,17,9,31,21,20,62)
    box(-32,7,10,-27,9,22,65)

    if color:
        # Hang the same objects from real positions in every angle. Opposed
        # cards give the small bottles thickness without a baked billboard.
        for x,z,y,h,kind in ((-27,7,16,10,'green'),(-18,10,16,12,'violet'),(-8,7,16,9,'amber'),
                             (4,11,16,11,'soap'),(20,20,15,9,'amber'),(-23,17,17,13,'herbs')):
            front(x-4,y,x+4,y+h,z,vessel(kind))
            side(x,z-4,y,z+4,y+h,vessel(kind,'side'),.91)
        for x,z,h in ((-23,2,14),(-9,3,10),(7,3,12),(24,19,16),(-29,21,10),(9,27,15)):
            front(x-4,36-h,x+4,36,z,vessel('herbs'))
            side(x,z-3,36-h,z+3,36,vessel('herbs','side'),.90)
        # A crescent seal over the entrance, with the same iron hanging loop
        # on the exposed side in the quarter views.
        front(18,29,29,40,1,seal())
        side(29,1,29,3,42,tex(2,13,12),.85)
        front(18,23,24,29,21,vessel('violet'))
        front(-22,20,-15,31,27,vessel('amber'))
        front(-29,20,-23,28,27,vessel('green'))
        side(32,7,20,18,31,vessel('soap'),.86)
        side(-33,10,13,20,22,vessel('amber'),.87)
        side(-34,17,20,23,35,vessel('herbs'),.97)
        front(-28,5,-10,12,1,tex(18,7,35,True))
    # Heavy mismatched slates bear on a shallow transverse ridge. The far
    # edge has a similarly cut cornice so the back also reads as the same stall.
    ridge=[(-43,55,14),(43,54,14)]
    near=[(-43,41,-3),(43,40,-3)]
    rear=[(-43,44,31),(43,43,31)]
    model.face([ridge[0],ridge[1],near[1],near[0]],tile(2,color))
    model.face([ridge[1],ridge[0],rear[0],rear[1]],tile(-4,color),light=.89)
    strip=tex(86,3,47)
    model.face([near[0],near[1],(43,38,-3),(-43,39,-3)],strip,light=.92)
    model.face([rear[1],rear[0],(-43,42,31),(43,41,31)],strip,light=.84)
    line(model,(-43.,55.,14.),(43.,54.,14.),2,tex(40,2,31))
    for x,skew in ((-41,0),(41,-1)):
        end=tex(25,20,16)
        model.face([(x,41+skew,-1),(x,54+skew,14),(x,43+skew,29)],end,
                   uv=[(0,19),(12,0),(24,19)],light=.91 if x>0 else .8)

    return model


def details(model,color,foot):
    """Pixel ink on calibrated coordinates. Nothing is painted outside the model."""
    out=Image.new('RGBA',color.size)
    d=ImageDraw.Draw(out)
    # Coat the counter's iron nails, awning lashings, ridge damage and ceramics.
    # Projected points remain tied to the same object, even if a view occludes them.
    details=[((-30,15,0),'#c39c79'),((-14,15,0),'#967356'),((11,15,0),'#b99b6e'),
             ((20,26,2),'#c7a774'),((-29,28,3),'#b58b64'),((29,28,3),'#c0976b'),
             ((-33,41,-3),'#b49481'),((-19,40,-3),'#ad877c'),((8,40,-3),'#ac8a7e'),
             ((32,39,-3),'#ae8b7f'),((-35,42,31),'#9c7e6d'),((-14,43,31),'#a08072'),
             ((4,42,31),'#a78272'),((27,41,31),'#a38172'),
             ((-20,53,12),'#a17c73'),((4,54,13),'#947779'),((28,52,16),'#9f7f7b')]
    for point,ink in details:
        x,y,surface=model.project([point])[0]
        i,j=round(x/2),round(y/2)
        probe=(min(max(round(y),0),model.depth.shape[0]-1),min(max(round(x),0),model.depth.shape[1]-1))
        if abs(model.depth[probe]-surface)<4.1 and color.getpixel((i,j))[3]>0:
            d.point((i,j),fill=ink)
            if i+1<color.width and color.getpixel((i+1,j))[3]>0 and foot.getpixel((i+1,j))[3]>0:
                d.point((i+1,j),fill=ink)
    return out


def colored(bearing):
    m=pose(bearing)
    image,foot=m.finish(),m.lightfoot()
    return image,foot,details(m,image,foot)


def intermediate(plate):
    x,y=plate['modelLeft']-16,plate['modelTop']-16
    w,h=plate['width']+32,plate['height']+32
    def draw(bearing):
        base,rest,finish=colored(bearing)
        base.alpha_composite(finish)
        box=(x,y,x+w,y+h)
        return np.asarray(base.crop(box)),np.asarray(rest.crop(box)),np.zeros((h,w),'u1')
    return draw


def bake():
    from turn_drawings import bake as bake_atlas
    frames=[colored(bearing) for bearing in range(8)]
    guides=[pose(bearing,False).finish() for bearing in range(8)]
    bounds=[frame[0].getbbox() for frame in frames]
    box=(min(x[0] for x in bounds)-2,min(x[1] for x in bounds)-2,
         max(x[2] for x in bounds)+2,max(x[3] for x in bounds)+2)
    width,height=box[2]-box[0],box[3]-box[1]
    pivot=(WIDTH-box[0],HEIGHT+(HEIGHT+1)//2-box[1])
    data=dict(name=NAME,texture=NAME,width=width,height=height,pivotX=pivot[0],pivotY=pivot[1],
              phases=1,secondsPerPhase=.15,sourceWidth=width,sourceHeight=height,
              frontX=0,frontY=0,modelLeft=box[0],modelTop=box[1],footprint=[-36,-26,36,0],
              clip='Still',lightFoot=NAME+'-LightFoot')
    atlas_dimensions=(width*4,height*2)
    clean=Image.new('RGBA',atlas_dimensions)
    foot=Image.new('RGBA',atlas_dimensions)
    finish=Image.new('RGBA',atlas_dimensions)
    guide=Image.new('RGBA',atlas_dimensions)
    for a,(base,registration,detail) in enumerate(frames):
        at=(a%4*width,a//4*height)
        for image,ink in ((clean,base),(foot,registration),(finish,detail),(guide,guides[a])):
            image.paste(ink.crop(box),at)
    atlas=OUT/(NAME+'.png')
    with tempfile.TemporaryDirectory() as scratch:
        tmp=Path(scratch)
        original=tmp/'source'
        original.mkdir()
        record=tmp/'manifest.json'
        record.write_text(json.dumps({'views':[data]}))
        for label,image in [('model',guide),('base',clean),('finish',finish)]:
            image.save(tmp/(NAME+'-'+label+'.png'))
        clean.save(tmp/(NAME+'.png'))
        run(tmp,record,original,layers=tmp)
        document=original/(NAME+'.aseprite')
        destination=ROOT/'art/ford-flat/cels/Market'/document.name
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_bytes(document.read_bytes())
        run(OUT,record,original,mode='export')
    texture_meta(atlas)
    path=OUT/(NAME+'-LightFoot.png')
    foot.save(path,optimize=True)
    texture_meta(path)
    settings=Path(str(path)+'.meta')
    settings.write_text(settings.read_text().replace('sRGBTexture: 1','sRGBTexture: 0'))
    file=OUT/'Drawings.json'; manifest=json.loads(file.read_text())
    manifest['views']=[p for p in manifest['views'] if p['name']!=NAME]+[data]
    file.write_text(json.dumps(manifest,indent=2)+'\n')

    # Runtime marker for the same directional model. It carries the exact
    # ground anchor and the native south cel; FordFlat selects the remaining views.
    guide_folder=OUT.parent/'Creatures'
    export=guide_folder/(NAME+'.png')
    Image.open(atlas).crop((0,0,width,height)).save(export,optimize=True)
    texture_meta(export)
    meta_file=Path(str(export)+'.meta')
    meta_file.write_text(meta_file.read_text().replace('isReadable: 1','isReadable: 0'))
    descriptors=guide_folder/'Drawings.json'
    extension=json.loads(descriptors.read_text())
    extension['drawings']=[d for d in extension['drawings'] if d['name']!=NAME]+[
        dict(name=NAME,width=width,height=height,pivotX=pivot[0],pivotY=pivot[1],columns=1,
             frameCount=1,clips=[dict(name='Still',start=0,count=1,seconds=1)])]
    descriptors.write_text(json.dumps(extension,indent=2)+'\n')
    bake_atlas(('Buildings',data))


if __name__=='__main__':
    bake()
