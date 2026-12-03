"""Paint the village tradespeople and creatures on the native Ford pixel grid."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from draw_buildings import meta
from export_drawings import texture_meta

DOCUMENTS = ROOT / 'art/ford-flat/cels/Market'
OUTPUT = ROOT / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Creatures'
EDITOR = os.environ.get('ASEPRITE', str(Path.home() / 'Applications/Aseprite.app/Contents/MacOS/aseprite'))
INK = '#241b22'
SKIN = ('#59383a', '#845346', '#b67857', '#d49770')
PALE = ('#4c4050', '#8b6f77', '#c09c96', '#e1c1ae')
FUR = ('#302925', '#4b3c34', '#685441', '#90765c')
CLOTH = {
    'Engineer': ('#363438', '#55484a', '#76635b', '#a0846d'),
    'Witch': ('#292730', '#403b4b', '#595361', '#887979'),
    'Vampire': ('#292430', '#393144', '#564552', '#75585f'),
    'Werewolf': ('#393136', '#564044', '#784f50', '#93655c'),
}


class Cel:
    def __init__(self, size, anchor, mirror=False):
        self.base = Image.new('RGBA', size)
        self.detail = Image.new('RGBA', size)
        self.paint = ImageDraw.Draw(self.base)
        self.tip = ImageDraw.Draw(self.detail)
        self.anchor = anchor
        self.mirror = mirror

    def points(self, points):
        x, y = self.anchor
        sign = -1 if self.mirror else 1
        return [(round(x + sign * px), round(y + py)) for px, py in points]

    def polygon(self, points, fill, outline=None, detail=False):
        draw = self.tip if detail else self.paint
        draw.polygon(self.points(points), fill=fill, outline=outline)

    def line(self, points, fill, width=1, detail=False):
        draw = self.tip if detail else self.paint
        draw.line(self.points(points), fill=fill, width=width)

    def dab(self, x, y, color):
        self.tip.point(self.points([(x,y)])[0], fill=color)


def limb(c, ax, ay, bx, by, dark, light, width):
    c.line([(ax,ay),(bx,by)], INK, width + 2)
    c.line([(ax,ay),(bx,by)], dark, width)
    c.line([(ax-1,ay),(bx-1,by-1)], light)
    c.dab(bx-1, by-1, light)


def boot(c,x,y,side):
    tip = x+3 if side else x-2
    c.polygon([(x-2,y-6),(x+2,y-6),(x+3,y-2),(tip+2,y-1),
               (tip+2,y+1),(x-3,y+1),(x-3,y-2)],'#3f3030',INK)
    c.line([(x-1,y-5),(x-1,y-2),(tip,y-1)],'#6a4c42',detail=True)


def wool(c,phase,night):
    # The broad muted fringe keeps the cloak distinct against both lantern light and snow.
    c.polygon([(-9,-28),(3,-29),(11,-26),(15+phase,-3),
        (8,-3),(5,-5),(0,-4),(-7,-6),(-13,-4),(-11,-17)],
        '#302933' if not night else '#332631',INK)
    c.polygon([(-8,-24),(-2,-26),(-3,-7),(-8,-6),(-10,-7)],'#504251',detail=True)
    c.polygon([(2,-25),(7,-23),(11+phase,-6),(7,-7),(5,-9)],'#624052' if night else '#463d48',detail=True)
    c.line([(-8,-23),(-8,-14),(-11,-7)],'#69525c',detail=True)
    c.line([(9,-18),(10+phase,-10),(12+phase,-6)],'#754653' if night else '#584956',detail=True)


def head(c,job,y,direction,t):
    side = direction in ('East','West')
    rear = direction == 'North'
    x = 2 if side else 0
    dark, skin, light, high = PALE if job in ('Witch','Vampire') else SKIN
    def xy(pts):
        return [(px+x,py+y) for px,py in pts]
    contours = [(-5,-7),(-2,-10),(4,-9),(7,-5),(7,-1),(9,1),(7,2),(7,4),(3,6),(-4,5),(-7,1)]
    if not side:
        contours=[(-6,-7),(-2,-10),(3,-10),(7,-6),(7,2),(5,5),(0,7),(-6,4),(-7,1)]
    c.polygon(xy(contours),skin,INK)
    c.polygon(xy([(-5,-4),(-3,-6),(4,-6),(5,-2),(3,3),(0,5),(-4,2)]),light)
    c.line(xy([(-3,-5),(-4,-2),(-2,1)]),high,detail=True)
    if not rear:
        if side:
            c.line(xy([(3,-2),(5,-2)]),INK,detail=True)
            c.dab(x+7,y,high)
            c.line(xy([(6,3),(4,3)]),dark,detail=True)
        else:
            c.line(xy([(-4,-2),(-2,-2)]),INK,detail=True)
            c.line(xy([(2,-2),(4,-2)]),INK,detail=True)
            c.dab(x+1,y+1,high)
            c.line(xy([(-2,3),(2,3)]),dark,detail=True)
        if job=='Vampire':
            c.dab(x+4,y-2,'#a2594a')
            if not side: c.dab(x-3,y-2,'#a2594a')
            c.dab(x+4,y+4,'#e2c6a7')
            if not side: c.dab(x-2,y+4,'#e2c6a7')
    if job=='Witch':
        if rear:
            c.polygon(xy([(-6,-4),(6,-4),(6,3),(2,7),(-6,5)]),'#62535c',INK)
            c.line(xy([(-4,-2),(-4,2),(-1,5)]),'#a08786',detail=True)
        c.polygon(xy([(-11,-6),(-8,-8),(-5,-8),(-4,-13),(-3,-16),(2,-19),(6,-17),(4,-16),
            (4,-12),(6,-9),(10,-8),(13,-6),(11,-4),(4,-4),(-5,-5),(-10,-4)]),'#3b354b',INK)
        c.polygon(xy([(-5,-9),(-3,-13),(1,-17),(4,-17),(2,-14),(1,-10)]),'#665766',detail=True)
        c.line(xy([(-6,-9),(-3,-8),(4,-8),(6,-9)]),'#806049',detail=True)
        c.line(xy([(-9,-6),(-4,-6),(1,-5),(9,-6)]),'#8c6c6a',detail=True)
        c.dab(x+1,y-8,'#dda36b')
        c.dab(x+2,y-9,'#c08255')
    elif job=='Engineer':
        if not rear:
            c.polygon(xy([(-6,0),(-4,3),(-1,2),(1,3),(4,2),(6,0),(5,5),(2,7),(-3,6),(-6,4)]),'#63564c')
            c.line(xy([(-4,3),(-3,5),(1,6),(3,5)]),'#ad9980',detail=True)
        else:
            c.polygon(xy([(-6,-4),(6,-4),(6,4),(2,6),(-6,4)]),'#63564c',INK)
        c.polygon(xy([(-8,-5),(-7,-9),(-4,-12),(3,-12),(7,-10),(9,-6),(9,-4),(-7,-4)]),'#5b4d3d',INK)
        c.polygon(xy([(-6,-8),(-4,-10),(1,-11),(4,-10),(3,-7),(-5,-7)]),'#9b805b',detail=True)
        c.line(xy([(-7,-6),(-2,-5),(4,-5),(8,-6)]),'#b4915f',detail=True)
        if not rear:
            for i in (3,) if side else (-4,3):
                c.polygon(xy([(i-2,-3),(i+1,-3),(i+2,-1),(i+1,0),(i-2,0)]),'#463a36','#a67b50',detail=True)
                c.dab(x+i,y-2,'#b4a386')
    else:
        if rear:
            c.polygon(xy([(-7,-7),(-4,-10),(3,-11),(7,-8),(7,2),(4,5),(-5,4),(-7,1)]),'#292631',INK)
            c.line(xy([(-4,-8),(-3,-6),(-4,2)]),'#5b4b53',detail=True)
        else:
            c.polygon(xy([(-7,-4),(-8,-7),(-5,-10),(-1,-11),(2,-12),(6,-10),(8,-7),(7,-4),
                (4,-5),(3,-7),(1,-6),(0,-4),(-2,-6),(-5,-5)]),'#2e2833',INK)
            c.line(xy([(-5,-8),(-2,-9),(0,-8),(3,-10),(5,-8)]),'#604c55',detail=True)


def humanoid(job,direction,kind,t):
    monster=job in ('Vampire','Werewolf')
    dims=(64,64) if monster else (52,58) if job=='Witch' else (52,52)
    root=(dims[0]//2,dims[1]-(10 if monster else 7))
    side=direction in ('East','West')
    rear=direction=='North'
    c=Cel(dims,root,direction=='West')
    speed=2*math.pi*t
    stride=math.sin(speed)
    gait=kind in ('Walk','Run')
    reach=math.sin(math.pi*t)**2 if kind=='Lunge' else 0
    bob=-round((abs(stride)*2 if gait else math.sin(speed)*.8) + 2*reach)
    spread=(5 if monster else 4)
    shift=round(reach*4) if side else 0
    dx=round(stride*(7 if kind=='Run' else 5)) if gait else 0
    feet=round(math.cos(speed)*2) if gait else 0
    if job=='Werewolf':
        werewolf(c, side, rear, bob, shift, dx, feet, reach)
        return c
    dark,mid,shade,highlight=CLOTH[job]
    if job=='Vampire':
        wool(c,round(dx*.42+reach*5),True)
    far_x=-spread+(dx if side else -round(dx*.4))
    near_x=spread+(-dx if side else round(dx*.4))
    limb(c,-4,-16+bob,far_x,-4+feet,dark,mid,4)
    boot(c,far_x,-1+feet,side)
    c.polygon([(-8,-24+bob),(-5,-28+bob),(4,-28+bob),(8,-24+bob),(9,-16+bob),
        (9,-12+bob),(4,-11+bob),(1,-13+bob),(-5,-11+bob),(-9,-14+bob)],mid,INK)
    c.polygon([(-7,-23+bob),(-2,-25+bob),(-2,-16+bob),(-5,-14+bob),(-7,-15+bob)],shade)
    c.line([(-6,-22+bob),(-6,-17+bob),(-5,-14+bob)],highlight,detail=True)
    limb(c,3,-15+bob,near_x,-4-feet,mid,shade,5)
    boot(c,near_x,-1-feet,side)
    if job=='Witch':
        c.polygon([(-7,-25+bob),(-10,-17+bob),(-8,-9+bob),(-5,-10+bob),(-2,-9+bob),(5,-10+bob),
            (10,-9+bob),(10,-13+bob),(8,-24+bob),(5,-26+bob)],dark,INK)
        c.line([(-7,-22+bob),(-7,-17+bob),(-8,-13+bob)],highlight,detail=True)
        if rear:
            c.line([(-5,-23+bob),(-4,-20+bob),(4,-20+bob),(6,-23+bob)],'#87736d',detail=True)
            c.line([(-2,-20+bob),(0,-22+bob),(2,-20+bob),(0,-17+bob)],'#62514b',detail=True)
            c.line([(0,-17+bob),(-1,-14+bob),(0,-11+bob)],'#675962',detail=True)
        else:
            c.polygon([(-4,-20+bob),(-1,-18+bob),(4,-20+bob),(2,-14+bob),(-2,-14+bob)],'#665343',detail=True)
            c.dab(1,-19+bob,'#c19459')
    elif job=='Engineer':
        c.polygon([(-6,-24+bob),(-3,-25+bob),(2,-22+bob),(5,-23+bob),(7,-13+bob),
            (0,-11+bob),(-6,-13+bob)],'#58443d',INK)
        if rear:
            c.line([(-5,-24+bob),(1,-19+bob),(4,-15+bob)],'#aa805a',detail=True)
            c.line([(4,-24+bob),(1,-21+bob),(-2,-17+bob),(-3,-15+bob)],'#aa805a',detail=True)
            c.line([(-6,-15+bob),(-2,-14+bob),(6,-15+bob)],'#9e795b',detail=True)
        else:
            c.line([(-6,-23+bob),(-3,-21+bob),(-3,-16+bob)],'#aa805a',detail=True)
            c.polygon([(1,-18+bob),(5,-18+bob),(6,-14+bob),(1,-14+bob)],'#41363a',detail=True)
            c.dab(4,-17+bob,'#c8a276')
            c.line([(3,-18+bob),(4,-21+bob)],'#9e9581',detail=True)
    else:
        # Crimson only on the tucked lining and clasp, not across the face or roof palette.
        c.polygon([(-8,-29+bob),(-10,-34+bob),(-4,-31+bob),(1,-29+bob),(8,-33+bob),(8,-26+bob),
            (2,-22+bob),(-5,-25+bob)],'#6b3e48',INK)
        if not rear:
            c.line([(-3,-23+bob),(-1,-16+bob)],'#746258',detail=True)
            c.dab(0,-24+bob,'#d6aa71')
            c.dab(1,-22+bob,'#b27b62')
    arm=round(dx*.52)
    across=round(reach*(16 if side else 8))
    limb(c,-6,-24+bob,-10-(arm if side else 0),-17+bob+round(reach*2),dark,shade,4)
    limb(c,7,-23+bob,10+across+arm,-15+bob-round(reach*5),mid,shade,5)
    skin=PALE if job in ('Witch','Vampire') else SKIN
    c.polygon([(9+across+arm,-17+bob-round(reach*5)),(12+across+arm,-16+bob-round(reach*5)),
        (12+across+arm,-13+bob-round(reach*5)),(9+across+arm,-13+bob-round(reach*5))],skin[1],INK)
    c.dab(11+across+arm,-15+bob-round(reach*5),skin[2])
    head(c,job,-29+bob+(-1 if monster else 1),direction,t)
    return c


def werewolf(c,side,rear,bob,shift,dx,feet,reach):
    dark, brown, mid, highlight=FUR
    leg_width=6
    fx=-6+dx if side else -7-round(dx*.45)
    nx=5-dx if side else 7+round(dx*.45)
    limb(c,-6,-22+bob,fx,-5+feet,dark,brown,leg_width)
    limb(c,-3,-19+bob,fx-1,-10+feet,brown,mid,7)
    limb(c,6,-24+bob,nx,-4-feet,brown,mid,leg_width+1)
    for x,y in ((fx,feet),(nx,-feet)):
        c.polygon([(x-4,-6+y),(x+2,-6+y),(x+5,-2+y),(x+5,y),(x-5,y),(x-6,-2+y)],brown,INK)
        c.line([(x-3,-4+y),(x-1,-2+y),(x+3,-2+y)],mid,detail=True)
        for claw in (x,x+2,x+4): c.dab(claw,y-1,'#b5a282')
    # Broad chest and stretched bipedal haunch remain distinct from the rabbit gait.
    c.polygon([(-10,-18+bob),(-7,-27+bob),(-13,-32+bob),(-12,-36+bob),(-8,-39+bob),
        (5,-39+bob),(12,-36+bob),(13,-29+bob),(9,-24+bob),(7,-18+bob),(2,-15+bob),(-7,-15+bob)],
        brown,INK)
    c.polygon([(-10,-32+bob),(-5,-37+bob),(2,-36+bob),(8,-33+bob),(5,-26+bob),
        (2,-26+bob),(2,-22+bob),(-5,-22+bob),(-7,-26+bob)],mid)
    for points in [((-9,-34),(-5,-35),(-3,-33)),((-7,-29),(-3,-30),(-1,-27)),
                   ((2,-35),(5,-33),(7,-30)),((3,-28),(5,-29),(6,-27))]:
        c.line([(x,y+bob) for x,y in points],highlight,detail=True)
    c.polygon([(-9,-22+bob),(-4,-21+bob),(1,-22+bob),(8,-21+bob),(8,-17+bob),
        (5,-15+bob),(1,-18+bob),(-1,-15+bob),(-4,-15+bob),(-9,-17+bob)],'#4b3539',INK)
    c.line([(-7,-20+bob),(-2,-19+bob),(4,-20+bob),(7,-19+bob)],'#9c6860',detail=True)
    for x in (-5,2,6): c.dab(x,-18+bob,'#82554f')
    for side_sign in (-1,1):
        r=round(reach*(15 if side and side_sign>0 else 8))
        ax=side_sign*(10+round(abs(dx)*.45)+r)
        ay=-16+bob-round(reach*8)
        limb(c,side_sign*10,-33+bob,side_sign*(12+round(r*.6)),-24+bob,brown,mid,8)
        limb(c,side_sign*(12+round(r*.6)),-24+bob,ax,ay,mid,highlight,7)
        c.polygon([(ax-3,ay-2),(ax+3,ay-2),(ax+4,ay+2),(ax+2,ay+5),(ax-3,ay+5),(ax-5,ay+2)],brown,INK)
        for x in (ax-3,ax,ax+2): c.line([(x,ay+2),(x+side_sign,ay+4)],'#b39b76',detail=True)
    y=-40+bob
    x = shift+1 if side else 0
    def at(pts):
        return [(x+a,y+b) for a,b in pts]
    c.polygon(at([(-10,4),(-7,-2),(-7,-10),(-2,-6),(3,-7),(7,-11),(8,-4),(10,0),
        (9,5),(6,9),(3,8),(-2,10),(-5,7),(-9,8)]),mid,INK)
    c.polygon(at([(-7,-8),(-7,-3),(-4,-3),(-5,-5)]),'#8b6662',detail=True)
    c.polygon(at([(6,-9),(4,-5),(7,-3)]),'#8b6662',detail=True)
    c.polygon(at([(-6,1),(-1,-4),(4,-4),(7,-1),(5,2),(2,1),(-3,3)]),highlight,detail=True)
    if not rear:
        if side:
            c.polygon(at([(2,1),(7,0),(10,1),(14,3),(14,6),(10,8),(7,6),(4,6)]),'#9a8166',INK)
            c.line(at([(9,5),(13,5)]),'#372522',detail=True)
            c.dab(x+6,y,'#e6a35a')
            c.dab(x+12,y+4,'#433337')
            c.dab(x+10,y+7,'#e1c6a4')
        else:
            c.polygon(at([(-4,2),(-1,-1),(3,0),(5,2),(5,6),(3,8),(-2,8),(-5,6)]),'#9a8166',INK)
            c.line(at([(-4,0),(-2,0)]),'#e6a35a',detail=True)
            c.line(at([(2,0),(4,0)]),'#d9964b',detail=True)
            c.line(at([(-2,3),(0,3),(1,4)]),'#392728',detail=True)
            c.line(at([(-3,6),(3,6)]),'#503432',detail=True)
            for i in (-3,3): c.dab(x+i,y+7,'#dec4a4')


def bat(t):
    c=Cel((84,58),(42,37))
    for i,(x,y,scale) in enumerate([(-27,10,.65),(26,5,.79),(-13,-3,.86),(15,-12,.70),(0,5,1.0),
                                   (-30,-10,.56),(26,-25,.66),(3,-24,.54)]):
        phase=t*math.pi*4+i*1.51
        lift=math.sin(phase)
        x+=math.sin(t*2*math.pi+i*2.6)*(2+i*.43)
        y+=math.cos(t*2*math.pi+i*1.3)*(3+i*.45)
        f=lambda points:[(x+a*scale,y+b*scale) for a,b in points]
        for s in (-1,1):
            c.polygon(f([(0,0),(3*s,-1),(7*s,-4+3.7*lift),(13*s,-3+4*lift),(11*s,4+2*lift),
                (9*s,2+lift),(6*s,5),(5*s,2),(s,3)]),'#46333e',INK)
            c.line(f([(2*s,0),(7*s,-3+3.7*lift),(11*s,-3+4*lift)]),'#77535b',detail=True)
        c.polygon(f([(-2,2),(-2,-1),(-3,-4),(-1,-3),(0,-2),(1,-3),(3,-4),(2,-1),(2,2),(0,4)]),'#604450',INK)
        c.dab(x+1,y-1,'#bd8862')
    return c


def swoop(t):
    c=Cel((58,54),(29,24))
    wave=math.cos(2*math.pi*t)
    spread=abs(math.sin(2*math.pi*t))
    for side in (-1,1):
        def wing(points):
            return [(side*x,y) for x,y in points]
        twist=math.sin(2*math.pi*t)*side
        wrist=(14+4*spread,-1+13*wave+1.2*twist)
        tip=(24+2*spread,1+16*wave+2*twist)
        ax,ay=wrist
        tx,ty=tip
        c.polygon(wing([(2,-3),(6,-5),wrist,tip,(tx-1,ty+6),(tx-6,ty+4),
            (tx-8,ty+10),(ax-4,ay+7),(ax-5,ay+11),(5,6),(2,9)]),'#47313d',INK)
        c.polygon(wing([(5,-4),(ax-1,ay+1),(tx-3,ty+1),
            (ax-5,ay+5),(5,4)]),'#5b3b46',detail=True)
        c.line(wing([(4,-4),(8,-4),wrist,(tx-2,ty+1)]),'#956067',detail=True)
        c.line(wing([wrist,(ax-3,ay+4),(ax-5,ay+8)]),'#87555d',detail=True)
        c.line(wing([wrist,(ax+2,ay+4),(tx-7,ty+8)]),'#673e4a',detail=True)
        c.dab(side*ax,ay,'#b07879')
    c.polygon([(-6,0),(-6,-4),(-8,-11),(-6,-10),(-3,-7),(3,-7),(6,-11),(8,-11),
        (6,-4),(6,2),(4,6),(2,7),(1,10),(-1,10),(-2,7),(-5,5)],'#4d3945',INK)
    c.polygon([(-5,-1),(-3,-5),(2,-5),(5,-2),(4,2),(1,3),(-4,2)],'#7a535e',detail=True)
    c.dab(-3,-2,'#dba369'); c.dab(3,-2,'#e9b873')
    c.line([(-1,1),(1,1)],'#30262e',detail=True)
    c.line([(-3,4),(0,5),(3,4)],'#5e404c',detail=True)
    c.dab(-2,3,'#b29a89'); c.dab(2,3,'#b29a89')
    return c


def sign():
    c=Cel((43,29),(21,26))
    c.polygon([(-3,1),(-2,-21),(2,-21),(3,1)],'#6b4b38',INK)
    c.polygon([(-19,-23),(-13,-24),(-6,-23),(4,-24),(17,-23),(19,-22),(19,-13),
               (16,-11),(8,-11),(3,-10),(-2,-11),(-13,-10),(-19,-11)],'#634639',INK)
    c.line([(-18,-21),(-10,-22),(-7,-21),(4,-22),(11,-22),(17,-21)],'#a17a55',detail=True)
    c.line([(-17,-12),(-8,-12),(1,-13),(8,-12),(16,-13)],'#4b352d',detail=True)
    letters={
        'З':('111','001','011','001','111'),'А':('010','101','111','101','101'),
        'К':('101','110','100','110','101'),'Р':('110','101','110','100','100'),
        'Ы':('1001','1001','1101','1011','1101'),'Т':('111','010','010','010','010'),
        'О':('010','101','101','101','010'),
    }
    at=-14
    for char in 'ЗАКРЫТО':
        for dy,line in enumerate(letters[char]):
            for dx,filled in enumerate(line):
                if filled=='1': c.dab(at+dx,-19+dy,'#e0c08b')
        at+=len(letters[char][0])+1
    for x in (-17,17):
        c.dab(x,-20,'#b39d7f');c.dab(x,-19,'#362c29')
    return c


def painted(signature):
    if signature=='BatFlight':
        return [(name,span,seconds,[bat(j/span) for j in range(span)]) for name,span,seconds in [('Flight',12,.052)]]
    if signature=='BatSwoop':
        return [('Flight',8,.045,[swoop(j/8) for j in range(8)])]
    if signature=='ClosedNotice':
        return [('Still',1,1,[sign()])]
    monster=signature in ('Vampire','Werewolf')
    patterns=[('Idle',8,.127),('Walk',12,.056),('Run',16,.047),('Lunge',13,.044)] if monster else [
        ('Idle',8,.155),('Walk',10,.065)]
    return [(kind+direction,span,seconds,[humanoid(signature,direction,kind,j/max(1,span-1 if kind=='Lunge' else span))
              for j in range(span)]) for direction in ('South','East','North','West') for kind,span,seconds in patterns]


def render():
    DOCUMENTS.mkdir(parents=True,exist_ok=True)
    OUTPUT.mkdir(parents=True,exist_ok=True);meta(OUTPUT,'directory')
    rows=[]
    with tempfile.TemporaryDirectory() as staging:
        sketches=Path(staging)
        for name in ('Witch','Engineer','Werewolf','Vampire','BatFlight','BatSwoop','ClosedNotice'):
            anim=painted(name)
            samples=iter(c for _,_,_,poses in anim for c in poses)
            first=next(samples)
            data={'name':name,'width':first.base.width,'height':first.base.height,
                  'columns':min(12,sum(rec[1] for rec in anim)),
                  'pivotX':first.anchor[0],'pivotY':first.anchor[1],'clips':[]}
            offset=0
            for clip,count,seconds,frames in anim:
                data['clips'].append({'name':clip,'start':offset,'count':count,'seconds':seconds})
                for j,cel in enumerate(frames,offset+1):
                    cel.base.save(sketches/f'{name}{j}-base.png')
                    cel.detail.save(sketches/f'{name}{j}-detail.png')
                offset+=count
            data['frameCount']=offset
            rows.append(data)
        job=sketches/'job.json'
        job.write_text(json.dumps(dict(drawings=rows,documents=str(DOCUMENTS),input=staging,output=str(OUTPUT))))
        subprocess.run([EDITOR,'-b','--script-param',f'job={job}', '--script',str(HERE/'assemble.lua')],check=True)
    for data in rows:
        path=OUTPUT/(data['name']+'.png')
        assert path.exists(),path
        texture_meta(path)
        importer=Path(str(path)+'.meta')
        importer.write_text(importer.read_text().replace('isReadable: 1','isReadable: 0'))
    path=OUTPUT/'Drawings.json'
    if path.exists():
        updated={row['name'] for row in rows}
        rows.extend(row for row in json.loads(path.read_text())['drawings'] if row['name'] not in updated)
    path.write_text(json.dumps(dict(drawings=rows),indent=2)+'\n')
    meta(path,'text')


if __name__=='__main__':
    render()
