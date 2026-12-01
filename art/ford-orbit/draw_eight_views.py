"""Paint native-resolution cels from the orthographic geometry guide, then edit/export in Aseprite."""
import argparse
import json
import math
import os
from pathlib import Path
import random
import subprocess
import tempfile
import uuid

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ASSET = ROOT / "Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels"
SOURCES = HERE / "cels"
PPU = 26
LAYERS = ("Original projection", "Dusk pigments", "Brushwork", "Carving and ornament", "Broken ink")
YAW = {"Dyers-House":10, "Woodcutters-Shed":180, "Market-Cart":-26}
ASENAME = str(Path.home() / "Applications/Aseprite.app/Contents/MacOS/aseprite")


def rgb(value):
    return np.frombuffer(bytes.fromhex(value.lstrip('#')), dtype=np.uint8)


def ramp(values):
    return np.array([rgb(c) for c in values.split()])


TIMBER = ramp("241e29 322836 443440 594349 6f5351 836259 997667 b3947c c8aa8c")
SLATE = ramp("282636 373343 494255 5b5267 70677d 83778a 998997 a79aa4 b4a8ab")
TERRACOTTA = ramp("352938 4a3540 644349 7f5350 94665a ad7963 be8c70 cda07d d6b18a")
FIELDSTONE = ramp("302d3c 403b4a 534b59 685d69 82747c 988b8c b0a09b c0b2a7 d0c2b5")
LIME = ramp("383440 504650 6b5a60 887674 9d8880 b29c8f c4b09e d4bfa8 e4cdb2")
STRAW = ramp("322c34 4c3e40 66504a 7a6354 987959 b19571 c5ae86 d8be8e e3cca0")
IRON = ramp("21232f 323443 414451 53525e 666774 85838b 9898a0 b5a9a8 ccc0b5")
SAGE = ramp("2d323b 3b423f 4c5049 62624f 7a785d 8c8770 a19978 b0a684 bdb992")
MADDER = ramp("372635 493140 663f4b 854e57 9b6365 b17e75 c9907c d4a18d e3b59c")
WOAD = ramp("25313f 334250 465969 586c7b 6c8090 8294a0 99a7aa aeb8b6 c5c6bc")
GOLD = ramp("664238 95613f bb7d4c d39450 e6aa62 f1bd74 f4cb8c f8db9f fce9bd")
MATERIALS = [TIMBER,LIME,FIELDSTONE,SLATE,TIMBER,TERRACOTTA,TERRACOTTA,IRON,STRAW,TIMBER,
             SAGE,GOLD,MADDER,WOAD,STRAW,TIMBER,TIMBER,SAGE,TIMBER,TIMBER,SAGE,TIMBER,
             WOAD,STRAW,FIELDSTONE,TIMBER]
LAYER_NAMES = ("guide","pigments","brush","ornament","ink")


def variation(x,y,seed=0):
    # Integer pigment marks are tied to the object's own grain in every view.
    a = (x.astype('int64')*17717 + y.astype('int64')*40123 + seed*1301) & 0xffffffff
    a = ((a ^ (a >> 13))*1597334677) & 0xffffffff
    return ((a ^ (a >> 15)) % 100)/100


def mix(a,b,k):
    return a*(1-k)+b*k


def plate_layout(entries):
    source = json.loads((HERE/'views/turntables.json').read_text())['objects']
    result = []
    for key, item in source.items():
        k = PPU/item['pixelsPerUnit']
        w,h = item['frames'][0]['rect'][2:]
        x,y = item['pivotInEachCell']
        px,py = math.ceil(x*k)+2, math.ceil(y*k)+2
        result.append(dict(name=key.replace('-',' '),texture=Path(item['image']).stem,
                           width=px+math.ceil((w-x)*k)+2, height=py+math.ceil((h-y)*k)+2,
                           pivotX=px,pivotY=py))
    if entries != result:
        raise ValueError("Drawings.json registration differs from the original turnaround.")


def shingled_roof(texture, side):
    """A complete staggered slope in native drawing pixels. The swatches repeat only beyond the eaves."""
    clay = texture == 'Dyers-House'
    reed = texture == 'Woodcutters-Shed'
    colors = STRAW if reed else TERRACOTTA if clay else SLATE
    seed = sum(map(ord,texture)) + (11 if side < 0 else 79)
    pen = random.Random(seed)
    image = Image.new('RGB',(192,112),tuple(colors[2]))
    d = ImageDraw.Draw(image)
    c = lambda i: tuple(np.uint8(mix(colors[4], colors[min(8,max(0,i))], .62)))
    if reed:
        # Sewn thatch: recessed willow ligatures, uneven combed bundles, broken sunlit tips.
        for y in range(110,-12,-9):
            for x in range(pen.randint(-10,0),192,7):
                length=pen.choice((10,11,11,12)); k=pen.choice((2,3,3,4,4))
                d.polygon(((x-1,y),(x+8,y),(x+7,y+length-2),(x+5,y+length),(x+3,y+length-1),(x+1,y+length)),fill=c(k))
                for j in (1,3,5):
                    z = pen.randint(1,6)
                    d.line((x+j,y+z,x+j-1,y+length-pen.randrange(3)),fill=c(k+pen.choice((0,1,1))))
                if pen.random()<.5: d.line((x+2,y+5,x+4,y+6),fill=c(k-1))
        return np.array(image)
    # Start at the eave and work back to the ridge, as slates are laid. Cadences
    # differ between the two buildings: stubby hewn slate versus long curved clay.
    height, widths = (7,(8,9,9,10)) if clay else (7,(8,9,10,10,11))
    def shade(level):
        lower = max(0,min(7,math.floor(level)))
        return tuple(np.uint8(mix(colors[lower],colors[lower+1],level-lower)))
    for row in range(18,-2,-1):
        y = row * height
        x = pen.randint(-10,-2) - (row%2)*3
        while x < image.width:
            wid=pen.choice(widths); end=x+wid
            fall=pen.choice((0,0,0,1)); bot=y+height+1
            base=3.57+pen.choice((-.32,-.18,-.14,0,0,.12,.22,.38))
            # A low-contrast, quiet interior lets the broken lips carry the
            # tile silhouette. Only the short, overlapped tip gets deep ink.
            d.polygon([(x,y),(end-1,y),(end-1,bot),(x,bot)],fill=shade(base-.48))
            d.polygon([(x+1,y),(end-1,y),(end-1,bot-2),(end-2,bot-1+fall),
                       (x+2,bot-1+fall),(x+1,bot-2)],fill=shade(base))
            d.line((x+2,y+2,end-2,y+2),fill=shade(base-.17))
            d.line((x+1,bot-1+fall,x+wid//2+pen.randrange(2),bot-1+fall),fill=shade(base-1.17))
            if pen.random()<.71:
                u=pen.randint(2,3); v=pen.randint(u+1,wid-2)
                d.line((x+u,bot-2,x+v,bot-2),fill=shade(base+.60))
            if clay and pen.random()<.6:
                d.line((x+2,y+3,x+2,y+pen.choice((4,5))),fill=shade(base+.30))
            if pen.random()<.10:
                d.line((x+wid-3,bot-3,x+wid-2,bot-4),fill=shade(base-.33))
            x=end
    # Lichen follows the damp run below one chimney. Keep it local, with a few
    # crescent-shaped colonies in muted olive and silver on this particular face.
    stain_x = 96 + (-25 if texture=='Wayfarers-Inn' else 16)
    for _ in range(18 if side>0 else 5):
        x=stain_x+int(pen.gauss(0,4)); y=22+int(abs(pen.gauss(0,12)))
        ink=pen.choice(('#655f64','#827b71','#918c7d') if not clay else ('#81635a','#997866','#a88b72'))
        d.line((x,y,x+pen.choice((0,1,2)),y),fill=ink)
    return np.array(image)


def wood_texture(seed):
    pen=random.Random(seed)
    im=Image.new('RGB',(144,88)); d=ImageDraw.Draw(im)
    for row in range(-1,13):
        top=row*7
        k=pen.choice((3,3,4))
        d.rectangle((0,top,143,top+6),fill=tuple(TIMBER[k]))
        d.line((0,top,143,top),fill=tuple(TIMBER[1]))
        d.line((0,top+1,143,top+1),fill=tuple(TIMBER[k-1]))
        for j in range(9):
            x=pen.randrange(144); y=top+pen.randint(2,5)
            d.line((x,y,x+pen.randint(3,15),y),fill=tuple(TIMBER[pen.choice((k-1,k+1))]))
        x=pen.randrange(12,132)
        d.line([(x-6,top+4),(x-2,top+3),(x+2,top+3),(x+5,top+4)],fill=tuple(TIMBER[k-1]))
        d.line((x-1,top+4,x+2,top+4),fill=tuple(TIMBER[1]))
    return np.asarray(im)


def capture_positions(data, raw, frame):
    """Select a covered supersample at a material boundary; never average front and back depth."""
    height,width = data.shape[0]//2,data.shape[1]//2
    positions = [(0,0),(0,1),(1,0),(1,1)]
    ids=np.stack([data[y::2,x::2,2].astype(int) for y,x in positions])
    covered=np.stack([data[y::2,x::2,3]>128 for y,x in positions])
    tally=np.array([((ids==i)&covered).sum(axis=0) for i in ids])
    pick=np.argmax(np.where(covered,tally,-1),axis=0)
    rows,cols=np.indices((height,width))
    ry=rows*2+pick//2;rx=cols*2+pick%2
    sample=data[ry,rx]
    mask=covered.sum(axis=0)>=2
    # Fine wheel spokes and fence rails with only one geometric sample still
    # matter. Keep isolated samples if adjacent to two real painted neighbours.
    sparse=covered.any(axis=0)
    mask |= sparse & (ndi.convolve(mask.astype('u1'),np.ones((3,3),'u1'),mode='constant')>=2)
    rawrgb=raw[:,:,:3].astype(float)
    rgb_sum=np.zeros((height,width,3),float)
    weight=np.zeros((height,width),float)
    for n,(y,x) in enumerate(positions):
        matching=covered[n] & (ids[n]==sample[:,:,2])
        weight+=matching
        rgb_sum+=rawrgb[y::2,x::2]*matching[:,:,None]
    guide=np.uint8(np.clip(rgb_sum/np.maximum(1,weight[:,:,None]),0,255))
    return mask,sample,rx,ry,guide


def painting(entry, frame, neutral, surface, panels, grain):
    name=entry['texture']; mask,s,rx,ry,guide=capture_positions(surface,neutral,frame)
    material=s[:,:,2].astype(int); pal=np.stack(MATERIALS)
    if material[mask].max() >= len(pal):
        raise ValueError(f"{name}: unexpected material id {material[mask].max()}")
    material[~mask]=0
    depth=((s[:,:,0].astype(float)*256+s[:,:,1])/65535)*24-12
    u=(rx+.5-2*entry['pivotX'])/(PPU*2); v=(2*entry['pivotY']-ry-.5)/(PPU*2)
    pitch=math.radians(43); yaw=math.radians(frame*45-YAW.get(name,0))
    horizontal=v*math.sin(pitch)+depth*math.cos(pitch)
    x=u*math.cos(yaw)+horizontal*math.sin(yaw); z=-u*math.sin(yaw)+horizontal*math.cos(yaw)
    y=v*math.cos(pitch)-depth*math.sin(pitch)
    def rgba(colors,coverage):
        im=np.empty((*mask.shape,4),dtype='u1')
        im[:,:,:3]=colors;im[:,:,3]=coverage*255;im[~coverage]=0
        return Image.fromarray(im)
    light=guide @ [.23,.59,.18]
    # Separate the broad material values before painting the structures over them.
    # The original candle core is the only hue permitted to reach ivory.
    lev=np.interp(light,[0,33,52,71,91,112,136,167,201,235,255],[0,.6,1.5,2.5,3.5,4.4,5.4,6.4,7,7.8,8])
    base=pal[material,np.clip(np.rint(lev),0,8).astype(int)]
    preserve=np.isin(material,[6,7,10,11,12,13,14,16,17,18,19,20,22,23])
    base=np.clip(mix(base,guide,np.where(preserve,.45,.22)[:,:,None]),0,255).astype('u1')
    layers=[rgba(guide,mask),rgba(base,mask)]
    brush=np.zeros_like(guide); paint=np.zeros_like(mask)
    ornaments=np.zeros_like(guide); ornament=np.zeros_like(mask)
    def stroke(area,color,detail=False):
        area=area & mask
        buf, ink=(ornaments,ornament) if detail else (brush,paint)
        buf[area]=color[area] if isinstance(color,np.ndarray) and color.ndim==3 else color
        ink |= area
    def swatch(colors,n):
        return colors[np.clip(n.astype(int),0,8)]
    # Material IDs protect the chimney, eave, dormer glass, and even the thin
    # ironwork when a motif is hidden by another face on the way around the building.
    if name in ('Wayfarers-Inn','Dyers-House','Ford-Well','Woodcutters-Shed'):
        roof=(material==3)|(material==5)|(material==8)
        roof &= mask
        if name=='Ford-Well': w,d,e,p=1.38,.93,1.47,1.82
        elif name=='Wayfarers-Inn': w,d,e,p=4.08,3.18,1.83,3.41
        elif name=='Dyers-House': w,d,e,p=3.38,2.73,1.62,2.92
        else: w,d,e,p=2.76,2.08,1.57,2.16
        slope=math.hypot(1,(p-e)/(.5*d))
        # The little gable at the inn runs perpendicular to its main ridge.
        dormer=(name=='Wayfarers-Inn') & (z<-.45) & (abs(x-.50)<.48) & (y>p-abs(z)*(p-e)/(.5*d)+.07)
        across=np.where(dormer,z+.91,x)
        down=np.where(dormer,abs(x-.50)*1.40,abs(z)*slope)
        side=np.where(dormer,x-.50,z)
        a=((np.floor(across*29).astype(int)+96)%192)
        b=np.clip(np.floor(down*29).astype(int),0,111)
        pigment=np.where((side>0)[:,:,None],panels[1][b,a],panels[0][b,a]).astype(float)
        pigment*=np.where(side>0,.88,1.04)[:,:,None]
        # Last light skims a connected bank of worn slates on the western
        # half; its broad copper-grey band stays fixed as the camera turns.
        glancing=np.clip(.68-.21*across-.24*down+.13*np.sin(2.6*across-.6*down),0,1)
        glancing=np.floor(glancing*4)/4
        pigment+=glancing[:,:,None]*np.array([6.,4.,4.])

        # Broad cool shade collects below stacks, in the declivity at the eave
        # and in a little irregular patch of weather on the back slope.
        chimney = (-1.04 if name=='Wayfarers-Inn' else .80)
        soot = np.maximum(0,1-np.abs(x-chimney)/.54)*np.maximum(0,1-abs(z-.52)/.86)
        pigment *= (1.-.075*np.floor(soot*3)/3-.045*np.clip(down/(.5*d*slope),0,1))[:,:,None]
        roof_color=np.uint8(np.clip(pigment,0,255))
        stroke(roof,roof_color)
        log=(material==0)&mask
        sidewall=abs(x)>(w*.5-.28)
        along=np.where(sidewall,z,x)
        plank=grain[np.floor(-y*26+70).astype(int)%88,np.floor(along*26+72).astype(int)%144].astype(float)
        lit=np.clip(.97+.22*(light-92)/90,.69,1.15)
        plank*=lit[:,:,None]
        stroke(log,np.uint8(np.clip(mix(plank,base,.12),0,255)))
    # Emissive cells retain a small clipped middle of light. Greens and reds
    # on the original sill boxes and drying rack retain their local-family dyes.
    lit=material==11
    luminous=np.clip(np.floor((light-75)/20),0,8).astype(int)
    stroke(lit,GOLD[luminous])
    sx=np.floor(x*PPU).astype(int);sy=np.floor(y*PPU).astype(int);sz=np.floor(z*PPU).astype(int)
    def dot(xc,yc,rad_x,rad_y,a,b):
        return ((a-xc)/rad_x)**2+((b-yc)/rad_y)**2<1
    # Winter ivy at the inn's northern gable, a small rust-red rambling rose on
    # the street corner and indigo spatter on the dyer's lime next to her vat.
    if name in ('Wayfarers-Inn','Dyers-House'):
        inn=name=='Wayfarers-Inn'
        wall=np.isin(material,[0,1,4,9,21]) & (y>.20)
        if inn:
            face=wall & (x< -1.77) & (abs(z)<1.23) & (y<1.84)
            for stem,origin in [(1,.62),(-1,.68)]:
                t=np.clip((y-.18)/1.47,0,1)
                path=origin+stem*.44*t+.08*np.sin(t*13)
                stroke(face & (abs(z-path)<.028),rgb('#46423d'),True)
                for leaf in range(10 if stem==1 else 8):
                    ly=.27+leaf*.135; f=(ly-.18)/1.47
                    limb=origin+stem*.44*f+.08*math.sin(f*13)
                    side=1 if leaf%2 else -1
                    leafmask=dot(limb+.062*side,ly+.031,.10,.055,z,y)
                    stroke(face&leafmask,SAGE[3+(leaf%3)],True)
                    stroke(face&leafmask&(z>limb+.06*side)&(y>ly+.035),SAGE[5],True)
                    if leaf in (2,6,7):stroke(face&dot(limb,ly-.031,.037,.041,z,y),MADDER[4],True)
        else:
            face=wall & (x < -1.39) & (abs(z)<1.10) & (y<1.48)
            pen=random.Random(924)
            for j in range(40):
                lx=pen.gauss(.30,.28);ly=pen.gauss(.56,.19);r=pen.uniform(.016,.055)
                stroke(face&dot(lx,ly,r,r*pen.uniform(.7,1.8),z,y),WOAD[pen.choice((2,3,4,4,5))],True)
            # Six small petals on a freestanding printed cloth panel, painted
            # as offset pairs around a madder centre rather than pixel noise.
            cloth=np.isin(material,[12,13,22])
            repeat=(sx+2*sy)%7
            stroke(cloth&(sy%6==1)&(repeat<2),rgb('#bca37e'),True)
            stroke(cloth&(sy%6==2)&(repeat==3),rgb('#aa8f75'),True)
        # Soot marks pick up brick courses near both chimney mouths.
        cap=4 if inn else 3.43
        soot=(material==6)&(y>cap-.32)&(variation(sx,sz+sy//2,71)>.55)
        stroke(soot,FIELDSTONE[2],True)
    if name=='Ford-Well':
        ring=(material==24)|(material==2)
        angle=np.arctan2(z,x)
        colony=np.sin(angle*9+.41)+.45*np.sin(angle*21)
        stroke(ring&(colony>.91)&(y>.42)&(variation(sx,sz+sy,2)>.48),SAGE[4],True)
        stroke(ring&(colony>1.17)&(y>.44)&(variation(sx,sz+sy,3)>.59),SAGE[6],True)
        eye=(material==15)&(y<.10)&(np.hypot(x,z)<.42)
        stroke(eye,WOAD[0])
        stroke(eye&dot(-.07,.13,.12,.027,x,z),WOAD[3],True)
    if name=='Market-Cart':
        box=(material==4)&(abs(x+.14)<.26)&(y>.64)&(z>.11)
        hoop=(abs(sx+8)%9<1)&(sy%7>1)
        stroke(box&hoop,SAGE[3],True)
        hub=(abs(x)>.68)&(np.hypot(y-.41,z-.13)<.105)
        stroke(hub & (sx%4==0),IRON[5],True)
        bundle=(material==8)&(y>.67)
        stroke(bundle&(np.abs(sz+5)%7<1),MADDER[3],True)
    if name in ('Inn-yard-fence','Coppice-fence'):
        # Each gate has a tarnished nail and rusty knot at a different fixed post.
        v_z = z if name=='Inn-yard-fence' else -z
        post=(abs(x)<.12)&(abs(v_z)<.12)
        stroke(post&(y>.45)&(y<.53),rgb('#75624e'),True)
        rail=(material==4)|(material==9)
        knot=(np.sin(z*13+x*9)>.74)&(y>.22)&(y<.65)&(variation(sx,sy,7)>.72)
        stroke(rail&knot,SAGE[3],True)
    if name=='Reeves-bridge':
        # Raised plank ends, worn nail heads and old binding. The deck is a
        # separate plane from the parapets, which stay visibly darker.
        deck=(abs(z)<.86)&(y>-.23)&(y<.06)&(material==25)
        board=np.floor((x+3.325)/(6.65/21))
        k=np.where(variation(board,board*0,31)>.52,4,3)
        grainmark=variation(np.floor(z*9+np.sin(x*11)),board*3+(sx%7),11)
        deckcolor=swatch(TIMBER,k+np.where(grainmark>.88,1,0))
        stroke(deck,np.uint8(mix(deckcolor,base,.36)))
        nail=deck & (abs(abs(z)-.64)<.037) & (np.abs(((x+3.325)%(6.65/21))-.12)<.027)
        stroke(nail,IRON[2],True)
        stroke((material==25)&(abs(z)>.85)&(abs(x)>3.05)&(y>.30)&(y<.42)&(sy%2==0),STRAW[5],True)

    def projected_line(start,end,color,thickness=1.0):
        # Small contour additions really hang from the same peg in 3D. Each
        # dab is depth-tested against the orthographic bake, including the
        # opposing wall, visible sign face and every railing that crosses it.
        def project(point):
            xx,yy,zz=point
            across=xx*math.cos(yaw)-zz*math.sin(yaw)
            ahead=xx*math.sin(yaw)+zz*math.cos(yaw)
            up=yy*math.cos(pitch)+ahead*math.sin(pitch)
            return (entry['pivotX']+PPU*across,entry['pivotY']-PPU*up,
                    ahead*math.cos(pitch)-yy*math.sin(pitch))
        ax,ay,ad=project(start); bx,by,bd=project(end)
        xmin=max(0,math.floor(min(ax,bx)-2));xmax=min(mask.shape[1],math.ceil(max(ax,bx)+2))
        ymin=max(0,math.floor(min(ay,by)-2));ymax=min(mask.shape[0],math.ceil(max(ay,by)+2))
        gy,gx=np.mgrid[ymin:ymax,xmin:xmax];gx=gx+.5;gy=gy+.5
        tt=np.clip(((gx-ax)*(bx-ax)+(gy-ay)*(by-ay))/max(.000001,(bx-ax)**2+(by-ay)**2),0,1)
        radius=max(.59,thickness*.5)
        draw=(np.square(gx-ax-tt*(bx-ax))+np.square(gy-ay-tt*(by-ay))) < radius**2
        sl=np.s_[ymin:ymax,xmin:xmax]
        draw &= (~mask[sl]) | (ad+tt*(bd-ad)<depth[sl]+.047)
        ornaments[sl][draw]=rgb(color); ornament[sl] |= draw

    if name=='Wayfarers-Inn':
        points=[(-1.41,1.28,-2.00),(-1.42,1.19,-2.04),(-1.44,1.14,-2.04),(-1.45,1.07,-2.09)]
        for i in range(3):projected_line(points[i],points[i+1],'#514b41')
        for a,b,c in [(points[1],(-1.49,1.17,-2.07),'#7f8463'),
                      (points[2],(-1.39,1.10,-2.10),'#8d8867'),
                      (points[3],(-1.49,1.02,-2.11),'#a06f61')]:
            projected_line(a,b,c,1.7)
    if name=='Dyers-House':
        for j,(xx,tip) in enumerate(((-1.11,1.09),(-.68,1.12),(-.245,1.07))):
            ytip=tip
            projected_line((xx,1.28,-1.548),(xx+.008,ytip+.055,-1.562),'#aa9b80')
            projected_line((xx+.008,ytip+.073,-1.563),(xx+.028,ytip,-1.59),
                           '#9b6569' if j==1 else '#647789',2.10)
    layers.extend((rgba(brush,paint),rgba(ornaments,ornament)))
    current=np.where(ornament[:,:,None],ornaments,np.where(paint[:,:,None],brush,base))
    current_luma=current @ [.23,.59,.18]
    # Reserve the darkest contours for undersides. Tiny rails, wheel spokes and
    # suspended sign chains keep their middle value wherever only one cell wide.
    distance=ndi.distance_transform_edt(mask)
    border=mask & (distance<=1)
    thickness=ndi.convolve(mask.astype('u1'),np.ones((3,3),'u1'),mode='constant')
    lower=~np.pad(mask[1:,:],((0,1),(0,0)),constant_values=False)
    # Select the original local material for the edge ink, so twilight slate,
    # bark and cloth each retain their hue even at the silhouette.
    k=np.clip(np.rint(current_luma/44),1,4).astype(int)
    edgecolor=pal[material,k]
    dark=np.where(thickness<5,.22,np.where(lower,.88,.59))
    edgecolor=np.uint8(mix(current,edgecolor,dark[:,:,None]))
    layers.append(rgba(edgecolor,border&(material!=11)&~ornament))
    return layers


def draw(plates, output, entries):
    output.mkdir(parents=True,exist_ok=True)
    for e in entries:
        stem=e['texture']; w,h=e['width'],e['height']
        neutral=Image.open(plates/(stem+'-Neutral.png')).convert('RGBA')
        surface=Image.open(plates/(stem+'-Surface.png')).convert('RGBA')
        if not neutral.size==surface.size==(8*w,4*h):
            raise ValueError(f'{stem}: wrong registration of bake {neutral.size}')
        sheets=[Image.new('RGBA',(4*w,2*h)) for _ in LAYERS]
        panels=[shingled_roof(stem,side) for side in (-1,1)]
        grain=wood_texture(sum(map(ord,stem)))
        for n in range(8):
            lx=(n%4)*w; ly=(n//4)*h
            rect=(2*lx,2*ly,2*(lx+w),2*(ly+h))
            layers=painting(e,n,np.asarray(neutral.crop(rect)),np.asarray(surface.crop(rect)),panels,grain)
            for sheet,layer in zip(sheets,layers):
                sheet.paste(layer,(lx,ly))
        for layer,sheet in zip(LAYER_NAMES,sheets):
            sheet.save(output/(stem+'-'+layer+'.png'),optimize=True)


def aseprite(entries, staging, sources, command, installed, bake):
    assemble=command=='assemble'
    if assemble:
        occupied=[e['texture'] for e in entries if (sources/(e['texture']+'.aseprite')).exists()]
        if occupied:
            raise FileExistsError('These Aseprite originals already exist: '+', '.join(occupied)+
                                  '. Choose a fresh --sources directory to compare a rebake.')
    elif any(not (sources/(e['texture']+'.aseprite')).exists() for e in entries):
        raise FileNotFoundError('Missing editable originals.')
    sources.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'turnaround.lua'
        quote=lambda v: json.dumps(str(v),ensure_ascii=False)
        lines=['local rows = {']
        for e in entries:
            lines.append('{'+','.join([quote(e['texture']),str(e['width']),str(e['height']),str(e['pivotX']),str(e['pivotY'])])+'},')
        lines+=['}', 'local sources='+quote(sources.resolve()), 'local staged='+quote(staging.resolve()),
                'local output='+quote(ASSET), 'local bake='+quote(bake.resolve()),
                'local finishing='+('true' if command in ('assemble','glaze') else 'false'),
                'local rebasing='+('true' if command=='rebase' else 'false'),
                'local assemble='+('true' if assemble else 'false')]
        path.write_text('\n'.join(lines)+'\n'+(HERE/'finish_cels.lua').read_text()+'\n'+(HERE/'assemble_cels.lua').read_text())
        subprocess.run([installed,'-b','--script',str(path)],check=True)
    template=(ASSET.parent/'Workshop.png.meta').read_text().replace('enableMipMap: 1','enableMipMap: 0').replace('isReadable: 0','isReadable: 1')
    import re
    for e in entries:
        p=ASSET/(e['texture']+'.png')
        if Image.open(p).size != (4*e['width'],2*e['height']):
            raise ValueError(f'Export geometry changed for {p.name}')
        meta=Path(str(p)+'.meta')
        if not meta.exists():
            meta.write_text(re.sub(r'guid: [a-f0-9]+','guid: '+uuid.uuid4().hex,template))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('paint','assemble','rebase','glaze','export'))
    parser.add_argument('--only',nargs='+',help='Process these drawing stems')
    parser.add_argument('--bake',type=Path,default=ROOT/'build/ford-cels/bake')
    parser.add_argument('--staging',type=Path,default=ROOT/'build/ford-cels/workshop')
    parser.add_argument('--sources',type=Path,default=SOURCES)
    parser.add_argument('--aseprite',default=os.environ.get('ASEPRITE',ASENAME))
    args=parser.parse_args()
    data=json.loads((ASSET/'Drawings.json').read_text()); entries=data['views']
    assert data['pixelsPerUnit']==PPU
    plate_layout(entries)
    if args.only:
        if set(args.only)-{e['texture'] for e in entries}:
            parser.error('Unknown drawing in --only')
        entries=[e for e in entries if e['texture'] in args.only]
    if args.command=='paint':
        draw(args.bake,args.staging,entries)
    else:
        aseprite(entries,args.staging,args.sources,args.command,args.aseprite,args.bake)
