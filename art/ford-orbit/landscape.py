"""Bake the little ford's fixed ground painting and rooted woodland atlas.

Run from anywhere with Python, NumPy, SciPy and Pillow. All source drawings
are read from the original Aseprite project; only the orbit scene receives exports.
"""
import json
import math
import random
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import distance_transform_edt
from scipy.spatial import ConvexHull

ROOT = Path(__file__).resolve().parents[2]
PAINT = ROOT / 'Agents Arena/Assets/Art/Ford'
OUT = ROOT / 'Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Landscape'
OUT.mkdir(parents=True, exist_ok=True)
rng = random.Random(1847)
noise = np.random.default_rng(1847)
PPU = 24
W, H = 96*PPU, 80*PPU
X, Z = np.meshgrid((np.arange(W)+.5)/PPU-48, 40-(np.arange(H)+.5)/PPU)
X, Z = X.astype('f'), Z.astype('f')


def ase_frame(path, number=0):
    data = path.read_bytes()
    width, height = struct.unpack_from('<HH', data, 8)
    offset = 128
    for _ in range(number):
        offset += struct.unpack_from('<I', data, offset)[0]
    size, _, chunks = struct.unpack_from('<IHH', data, offset)
    pos = offset + 16
    image = Image.new('RGBA', (width,height))
    for _ in range(chunks):
        length, kind = struct.unpack_from('<IH', data, pos)
        if kind == 0x2005:
            layer, x, y, opacity, encoding = struct.unpack_from('<HhhBH', data, pos+6)
            if encoding == 2:
                w,h = struct.unpack_from('<HH',data,pos+22)
                cel = Image.frombytes('RGBA', (w,h), zlib.decompress(data[pos+26:pos+length]))
                if opacity != 255:
                    cel.putalpha(cel.getchannel('A').point(lambda a: a*opacity//255))
                image.alpha_composite(cel,(x,y))
        pos += length
    return image


def px(x,z):
    return round((x+48)*PPU),round((40-z)*PPU)


def river(z):
    center = 11.82 + .95*np.sin((z+1.5)*.16) + .48*np.sin((z+1.5)*.42)
    width = 1.55 + .21*np.sin((z+1.5)*.31) + .1*np.cos(z*.79)
    return center, width


def field(scale):
    arr=noise.integers(0,255,(H//scale+2,W//scale+2),dtype=np.uint8)
    return np.asarray(Image.fromarray(arr).resize((W,H),Image.Resampling.BICUBIC),dtype='f')/255


def routes():
    # Every yard meets the bridle road. Small, softer trails enter the groves.
    parts = [
        ([(-48,-8),(-25,-6),(-17,-5.4),(-12,-3.8),(-7,-1.7),(-3,-1.1),(0,-1.5),(4,-1.45),(8.6,-1.5),(14.7,-1.5),(18,-2.3),(24,-4.5),(33,-4),(48,2)],1.38),
        ([(-9,-40),(-5,-20),(-2,-12),(-1.5,-7),(-.3,-3.3),(0,-1.5),(.4,1.4),(.3,5.3),(-.45,8.5),(1.5,13),(2.2,17),(1,23),(-8,40)],1.13),
        ([(8.5,-15),(6.8,-10),(7,-6),(7.6,-3.3),(8.4,-1.5),(8.7,1.8),(8.6,6.5),(7.9,10.5),(8.4,14),(9.3,22)],.54),
        ([(-4.16,2.54),(-4.18,1.83),(-3.6,.83),(-2.5,-.02),(-1.1,-1.3)],.78),
        ([(5.07,2.08),(5.1,1.45),(4.51,.55),(3.24,-1.33)],.63),
        ([(-4.6,-4.1),(-4,-3.3),(-2.8,-2.4),(-2.2,-1.2)],.57),
        ([(-6.2,2),(-7.3,3.2),(-8.6,7.7),(-12,11),(-16,12.4),(-23,10)],.42),
        ([(16.3,-2.1),(18,3),(17.4,7.2),(18.8,12.1),(19.6,17.2)],.49)
    ]
    mask=Image.new('L',(W,H))
    d=ImageDraw.Draw(mask)
    for nodes, radius in parts:
        points=[px(*p) for p in nodes]
        d.line(points,fill=255,width=round(2*radius*PPU),joint='curve')
        for u,v in points:
            r=radius*PPU
            d.ellipse((u-r,v-r,u+r,v+r),fill=255)
    for cx,cz,rx,rz in [(0,-1.5,3.2,1.85),(-4.05,2.7,2.5,1.05),(4.65,2,1.9,.84),(2.2,-2.6,1.32,.9),(-4.7,-4.4,1.65,1.3),(5.2,-3.35,1.5,.75)]:
        u,v=px(cx,cz)
        d.ellipse((u-rx*PPU,v-rz*PPU,u+rx*PPU,v+rz*PPU),fill=255)
    road = np.asarray(mask)>0
    return (distance_transform_edt(~road)-distance_transform_edt(road)).astype('f')/PPU


def paint_ground():
    coarse, patch, crumb = field(63),field(13),field(4)
    dist = routes()
    edge=dist+(patch-.5)*.50+(crumb-.5)*.17+(coarse-.5)*.53
    shore = np.abs(X-river(Z)[0])-river(Z)[1]
    terrain=np.empty((H,W,3),dtype='f')
    yy,xx=np.ogrid[:H,:W]
    sel=np.clip(((patch*.53+coarse*.47)*6-1.33).astype('i'),0,3)
    tx=(xx+((coarse-.5)*47+(patch-.5)*14).astype('i'))%32; tx=np.minimum(tx,31-tx)
    ty=(yy+((coarse-.5)*18+(crumb-.5)*2).astype('i'))%32; ty=np.minimum(ty,31-ty)
    def material(name):
        p=PAINT/'Terrain'/(name+'.aseprite')
        tiles=np.array([np.asarray(ase_frame(p,i).convert('RGB')) for i in range(4)],dtype='f')
        return tiles[sel,ty,tx]*.74+tiles[(sel+1)%4,(ty+7)%16,(tx+11)%16]*.26
    def glaze(rgb, alpha):
        terrain[:] += (rgb-terrain)*alpha[...,None]
    terrain[:] = material('Moss')
    glaze(material('Frost'),np.clip((coarse*.5+patch*.40+crumb*.12-.49)*3.9,0,.70))
    glaze(material('Gravel'),np.clip((.69-edge)*.32,0,.58))
    glaze(material('Earth'),np.clip((.20-edge)*2.2,0,.96))
    glaze(material('Gravel')*.93,np.clip((.76-shore)*1.17,0,.98))
    terrain += ((coarse-.5)*12+(patch-.5)*4)[...,None]
    terrain *= np.array([1.09,1.075,1.065],dtype='f')
    # The track is trampled mineral earth. Its shadow goes violet while the
    # last west light catches the slightly raised crest between the wheel ruts.
    terrain += np.clip(-edge,0,1)[...,None]*np.array([-3.,.4,2.2])
    hillside=np.clip((X*.025+Z*.027+.38)*.19,0,.21)
    glaze(np.array([39,43,58],dtype='f'),hillside)
    # Foliage layout also drives its world-space, metre-scaled contact shadows.
    items, species = woodland(dist, shore)
    shadow=Image.new('L',(W,H))
    sd=ImageDraw.Draw(shadow)
    def ellipse(cx,cz,rx,rz,value):
        x,y=px(cx,cz);sd.ellipse((x-rx*PPU,y-rz*PPU,x+rx*PPU,y+rz*PPU),fill=value)
    for a in sorted(items,key=lambda item:-item['h']):
        s,x,z,h=a['k'],a['x'],a['z'],a['h']
        if s<5:
            ellipse(x+h*.3,z+h*.24,h*.36,h*.28,88)
            ellipse(x,z,h*.14,h*.085,117)
        elif s in (5,11,12): ellipse(x+.15*h,z+.13*h,.55*h,.23*h,66)
    # Project the actual site bearings, roof ridges and mortised rails along the
    # same fixed sun as the model. All projections are world-space, including
    # the two slender handcart shafts, which lead out from its angled bed.
    ray_x,ray_z=.48/.88,.32/.88
    def cast(nodes, value=109):
        a=np.asarray([px(x+y*ray_x,z+y*ray_z) for x,y,z in nodes])
        if len(np.unique(a,axis=0))<3:return
        hull=ConvexHull(a)
        sd.polygon([tuple(p) for p in a[hull.vertices]],fill=value)
    def local(site, nodes):
        x,z,degrees=site
        angle=math.radians(degrees)
        c,s=math.cos(angle),math.sin(angle)
        return [(x+u*c+v*s,h,z-u*s+v*c) for u,h,v in nodes]
    def box(site, x,z,w,d,lower,upper):
        cast(local(site,[(x+side*w/2,h,z+end*d/2) for side in (-1,1) for end in (-1,1) for h in (lower,upper)]))
    def roof(site,w,d,eave,ridge):
        points=[(side*w/2,eave,edge*d/2) for side in (-1,1) for edge in (-1,1)]
        points.extend([(-w/2,ridge,0),(w/2,ridge,0)])
        cast(local(site,points))
    for site,w,d,eave,ridge,cx,cz,top in [
        ((-3.8,3.9,0),3.60,2.70,1.89,3.35,-1.04,.50,4.0),
        ((4.6,3.2,10),2.90,2.25,1.68,2.86,.80,.42,3.43)]:
        box(site,0,0,w,d,0,eave)
        roof(site,w+.48,d+.48,eave-.06,ridge+.06)
        box(site,cx,cz,.54,.57,1.6,top)
    roof((-4.7,-4.5,180),2.76,2.08,1.57,2.16)
    box((-4.7,-4.5,180),0,.80,2.40,.12,0,1.47)
    ellipse(2.42,-2.53,.63,.59,107)
    roof((2.3,-2.6,0),1.38,.93,1.47,1.82)
    cart=(5.20,-3.30,-26)
    box(cart,0,0,1.36,1.58,.19,.98)
    for side in (-1,1):box(cart,side*.35,-1.17,.09,1.04,.20,.45)

    def rails(points, height1,height2, postHeight, thickness):
        for i,(x,z) in enumerate(points):
            u,v=px(x,z)
            sd.line([(u,v),px(x+ray_x*postHeight,z+ray_z*postHeight)],
                    fill=116,width=round(PPU*thickness))
            if i:
                x0,z0=points[i-1]
                for h in (height1,height2):
                    sd.line([px(x0+ray_x*h,z0+ray_z*h),px(x+ray_x*h,z+ray_z*h)],
                            fill=115,width=max(2,round(PPU*thickness*.80)))
    rails([(-6.45,4.7),(-6.45,6.02),(-5.30,6.20),(-4.15,6.20),(-3.00,6.20)],.24,.60,.81,.13)
    rails([(-7.1,-3.2),(-7.28,-4.45),(-7.40,-5.70),(-6.45,-6.20),(-5.3,-6.20)],.24,.60,.81,.13)
    for side in (-1,1):
        rails([(8.57+(14.98-8.57)*i/4,-1.5+side*.925) for i in range(5)],.44,.79,.92,.155)
    shade=np.asarray(shadow.filter(ImageFilter.GaussianBlur(PPU*.065)),dtype='f')/255
    shade=np.clip(shade+(patch-.5)*.065,0,1)
    glaze(np.array([24,28,37],dtype='f'),shade*.76)
    picture=Image.fromarray(np.clip(terrain,0,255).astype('uint8'),'RGB')
    grain=ImageDraw.Draw(picture)
    def offset(col,lift):
        return tuple(min(255,max(0,c+v)) for c,v in zip(col,lift))
    # Loose flint and ochre leaves form small groups; separate roots are drawn tapering,
    # rather than distributing a uniform salt-and-pepper noise over the whole meadow.
    for _ in range(17500):
        u,v=rng.randrange(4,W-6),rng.randrange(4,H-6)
        if shore[v,u]<-.11: continue
        flint = dist[v,u]<.65 or shore[v,u]<1.25
        for i in range(rng.choice((1,1,2,3,5))):
            x=u+rng.randrange(-4,5);y=v+rng.randrange(-4,5)
            col=picture.getpixel((x,y)); sw=rng.choice((1,1,2,3))
            if flint:
                grain.line((x-1,y+1,x+sw,y+1),fill=offset(col,(-10,-10,-9)))
                grain.line((x,y,x+sw,y),fill=offset(col,(14,14,16)))
                if sw>1: grain.point((x,y-1),fill=offset(col,(24,22,24)))
            else:
                grain.line((x,y,x+sw,y-rng.choice((0,1))),fill=offset(col,(15,10,4)))
    for (cx,cz), heading in [((-4.13,1.90),-.18),((5.03,1.49),.12),((-3.75,-3.50),.6)]:
        for i in range(6):
            for j in range(rng.randint(2,4)):
                wx=cx+.31*j-.35+heading*i*.16+rng.uniform(-.06,.06);wz=cz-.30*i+rng.uniform(-.05,.05)
                u,v=px(wx,wz);w=rng.randint(4,7);h=rng.randint(3,6)
                c=picture.getpixel((u,v)); c=offset(c,(5,6,9))
                poly=[(u-w//2+1,v-h//2),(u+w//2-1,v-h//2),(u+w//2+1,v),(u+w//2-1,v+h//2),(u-w//2,v+h//2-1),(u-w//2-1,v)]
                grain.polygon(poly,fill=offset(c,(6,6,8)));grain.line(poly[:2],fill=offset(c,(19,17,18)))
                grain.line(poly[3:5],fill=offset(c,(-7,-8,-9)))
    # Broken wheel ruts near the handcart, converging on the bridge threshold.
    unmarked = picture.copy()
    for side in (-.35,.35):
        for i in range(119):
            if rng.random()<.36:continue
            x=3.0+i*.050;z=-1.62+side-.24*math.sin(i*.036)-.004*abs(i-66)
            u,v=px(x,z);col=unmarked.getpixel((u,v));grain.line((u,v,u+2,v),fill=offset(col,(-8,-8,-7)))
    picture.save(OUT/'Pasture.png',optimize=True)
    return items,species


def woodland(dist, shore):
    names=['Oak','Fir','BentFir','Birch','Willow','Briar','MeadowGrass','SilverGrass','Sedge','Reeds','Herbs','Boulder','HerbClump']
    items=[];trees=[]
    keep=[(-3.8,3.9,2.2,1.75),(4.6,3.2,1.9,1.65),(-4.7,-4.5,1.9,1.55),(2.3,-2.6,1.2,1.0),(5.2,-3.3,1.35,.91),(-7.5,-5.3,2.15,.65),(-3.8,6.15,3.1,.55)]
    def allowed(x,z,r,road):
        u,v=px(x,z)
        return (shore[v,u]>.12+r*.25 and dist[v,u]>road and
                all(abs(x-bx)>rx+r or abs(z-bz)>rz+r for bx,bz,rx,rz in keep))
    def put(k,x,z,h):
        items.append(dict(k=k,x=round(x,3),z=round(z,3),h=round(h,3),mirror=rng.random()<.5))
    # A few named glades establish silhouettes and leave the central doors in sight.
    anchors=[(-9.3,4.7,0),(-10.5,2.5,3),(-6.7,8.9,0),(4.6,10.1,2),(7.5,8.5,3),
             (8.5,-7.5,4),(15.3,3.4,4),(16.8,5.4,3),(4.9,-8.8,0),(-8,-8.4,2),
             (-11,-2.3,3),(5.6,7.2,0),(-11.5,9.2,1),(-2,-10.7,3)]
    for x,z,k in anchors:
        if allowed(x,z,.3,.35):
            put(k,x,z,rng.uniform(2.9,3.85)); trees.append((x,z))
    for _ in range(2900):
        x,z=rng.uniform(-36,36),rng.uniform(-30,30)
        if abs(x)<9.5 and abs(z)<8: continue
        clump=.47+.19*math.sin(x*.53+z*.16)+.20*math.cos(z*.43-x*.15)
        if rng.random()>clump or not allowed(x,z,.55,.72):continue
        if any((x-tx)**2+(z-tz)**2 < (2.8 if abs(x)<23 and abs(z)<19 else 3.2)**2 for tx,tz in trees):continue
        species=rng.choices((0,1,2,3),(.34,.24,.16,.26))[0]
        u,v=px(x,z)
        if shore[v,u]<1.1:species=4
        put(species,x,z,rng.uniform(2.75,4.45));trees.append((x,z))
    for _ in range(680):
        x,z=rng.uniform(-25.5,25.5),rng.uniform(-20.5,20.5)
        if not allowed(x,z,.04,.03):continue
        u,v=px(x,z)
        k=rng.choices((5,6,7,8,10,11,12),(.13,.25,.14,.11,.08,.11,.18))[0]
        if shore[v,u]<.95: k=rng.choice((9,9,8,7))
        size={5:(.5,.92),6:(.20,.36),7:(.27,.48),8:(.3,.5),9:(.57,1.00),10:(.24,.43),11:(.26,.62),12:(.29,.47)}[k]
        put(k,x,z,rng.uniform(*size))
    # Rills beside the inn steps, the wain and the coppice gate. Leave distinct
    # gaps between tufts for earth and for the player's feet to read clearly.
    for gx,gz in [(-6.5,1.8),(-5.1,.32),(-2.6,2.0),(-1.35,3.35),(2.75,1.54),
                  (6.52,1.4),(3.5,-3.65),(5.65,-4.77),(6.92,-2.75),(1.60,-4.54),
                  (-2.75,-4.7),(-6.8,-3.2),(-1.15,-5.92),(1.65,.65)]:
        for q in range(5):
            x=gx+rng.uniform(-.57,.57);z=gz+rng.uniform(-.36,.36)
            if not allowed(x,z,.015,-.26):continue
            kind=rng.choice((6,7,7,10,11,12))
            put(kind,x,z,rng.uniform(.13,.29) if kind==11 else rng.uniform(.21,.43))
    # Painted reed islands follow the sinuous banks; bridge ramps stay open.
    for i in range(105):
        z=rng.uniform(-23,23)
        if -3.05<z<.10:continue
        c,w=river(z); x=c+rng.choice((-1,1))*(w+rng.uniform(-.05,.28))
        put(rng.choice((8,9,9)),x,z,rng.uniform(.46,.84))
    return items,names


def paint_atlas(items,names):
    cell=128;atlas=Image.new('RGBA',(cell*4,cell*4))
    records=[]
    for i,name in enumerate(names):
        if name=='HerbClump':
            spr=Image.new('RGBA',(72,26))
            for kind,x,y in [('MeadowGrass',0,2),('Herbs',16,7),('Sedge',29,1)]:
                src=ase_frame(PAINT/'Woodland'/(kind+'.aseprite'))
                spr.alpha_composite(src,(x,y))
        else:
            spr=ase_frame(PAINT/('Objects' if name=='Boulder' else 'Woodland')/(name+'.aseprite'))
        bounds=spr.getchannel('A').point(lambda a:255 if a>80 else 0).getbbox()
        cut=spr.crop(bounds); w,h=cut.size; u=(i%4)*cell+3; v=(i//4)*cell+3
        atlas.alpha_composite(cut,(u,v))
        records.append(dict(name=name,u=u,v=atlas.height-v-h,w=w,h=h,root=round((spr.width*.5-bounds[0])/w,5)))
    atlas.save(OUT/'Woodland.png')
    (OUT/'Meadow.json').write_text(json.dumps(dict(types=records,plants=items),separators=(',',':'))+'\n')
    paint_bridge_shadows()
    paint_bridge_oak()


def paint_bridge_shadows():
    # Red projects all bridge timber onto the water. Green projects the raised
    # rails onto its own deck. Separate receiver heights preserve the headroom
    # beneath the crossing and keep the plank tops lit between the rail shadows.
    map_px=32
    def water_uv(x,z):return round((x-7)*map_px),round((3-z)*map_px)
    def height(x):return .092+.18*math.sin(math.pi*max(0,min(1,(x-8.45)/6.65)))
    dx,dz=.48/.88,.32/.88
    masks=[]
    for receiver in ('water','deck'):
        mask=Image.new('L',(10*map_px,8*map_px))
        m=ImageDraw.Draw(mask)
        def proj(x,y,z):
            rel=y-(-.378 if receiver=='water' else height(x))
            return water_uv(x+dx*max(0,rel),z+dz*max(0,rel))
        if receiver=='water':
            for i in range(21):
                x0,x1=8.45+6.65*i/21,8.45+6.65*(i+1)/21
                m.polygon([proj(x,height(x),z) for x,z in [(x0,-2.52),(x0,-.48),(x1,-.48),(x1,-2.52)]],fill=210)
        for sign in (-1,1):
            z=-1.5+sign*.925
            for i in range(5):
                x=8.57+(14.98-8.57)*i/4
                cap = .88 if i in (0,4) else .74
                m.line((proj(x,-.75,z),proj(x,height(x)+cap,z)),fill=229,width=6)
                if i:
                    lastX=8.57+(14.98-8.57)*(i-1)/4
                    for hh in (.25,.59):
                        m.line((proj(lastX,height(lastX)+hh,z),proj(x,height(x)+hh,z)),fill=210,width=3)
        masks.append(mask.filter(ImageFilter.GaussianBlur(.82)))
    Image.merge('RGB',(masks[0],masks[1],Image.new('L',masks[0].size))).save(OUT/'BridgeShadows.png')


def paint_bridge_oak():
    # Along the grain: raised silver-grey fibres, bruised heartwood, and split ends.
    # Wrap the drawing at both edges so that shorter rail sections can use the same plank.
    base, shade, split = '#77625b', '#665453', '#504149'
    silver, worn, bark = '#8c7b72', '#9c897b', '#6a5652'
    wood = Image.new('RGB', (64,32), base)
    draw = ImageDraw.Draw(wood)
    rng = random.Random(397)
    def stroke(points, color, width=1):
        for x in (-64,0,64):
            for y in (-32,0,32):
                draw.line([(a+x,b+y) for a,b in points],fill=color,width=width)
    for row in range(0,32,3):
        x = rng.randrange(64)
        length = rng.randrange(22,60)
        stroke([(x,row),(x+length//2,row),(x+length//2+2,row+1),(x+length,row+1)],
               rng.choice([silver,bark,shade]), rng.choice([1,2]))
    for x,y in [(9,7),(51,21)]:
        stroke([(x-14,y),(x-8,y),(x-4,y-2),(x+3,y-2),(x+8,y),(x+14,y)],silver)
        stroke([(x-7,y+1),(x-3,y-1),(x+2,y-1),(x+5,y+1),(x+2,y+2),(x-2,y+2)],shade)
        stroke([(x-3,y),(x+3,y)],split)
        stroke([(x-5,y+3),(x+3,y+3)],worn)
    for x,y in [(23,16),(52,2),(3,27)]:
        stroke([(x,y),(x+9,y),(x+12,y-1),(x+18,y-1)],split)
        stroke([(x+7,y+1),(x+13,y)],silver)
    wood.save(OUT/'FootbridgeOak.png')


if __name__=='__main__':
    plants,names=paint_ground()
    paint_atlas(plants,names)
    print(f'{W}×{H} fixed pasture; {len(plants)} rooted plant paintings')
