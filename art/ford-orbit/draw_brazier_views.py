"""Dress the eight registered blacksmith's-tripod photographs in the village's inks."""
import argparse
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion

from draw_eight_views import ASENAME, ROOT, SOURCES, aseprite, ramp

DRAWING = dict(name="Oil brazier", texture="BrazierStand", width=32, height=44, pivotX=16, pivotY=34)
PPU = 32
IRON = ramp("282530 38333e 494650 615861 817377 9e8c83")
OAK = ramp("32252c 493438 64473f 805946 9b7052 bc8f68")
BRASS = ramp("4a3538 614438 865c45 ad805b d3a779 f1d39c")
ASH = ramp("26232e 35313c 4a4048 675657 8b7973 a39687")
LAYER_NAMES = ("guide","pigments","brush","ornament","ink")


def paint(source, staging):
    stem = DRAWING['texture']
    w,h = DRAWING['width'],DRAWING['height']
    with Image.open(source/(stem+'-Neutral.png')) as raw:
        guide = raw.convert('RGBA').resize((w*4,h*2), Image.Resampling.BOX)
    with Image.open(source/(stem+'-Depth.png')) as raw:
        depth = np.array(raw.convert('RGBA'))
    sheets = [guide] + [Image.new("RGBA",guide.size) for _ in range(4)]
    for i in range(8):
        col,row = i%4*w,i//4*h
        plate = depth[row:row+h,col:col+w,:]
        body = plate[:,:,3]>0
        edge = body & ~binary_erosion(body)
        layers = [np.zeros((h,w,4),dtype='uint8') for _ in range(4)]
        yaw = math.radians(45*i)
        pitch = math.radians(43)
        across = np.array([math.cos(yaw),0,-math.sin(yaw)])
        horizontal = np.array([math.sin(yaw),0,math.cos(yaw)])
        upward = horizontal*math.sin(pitch) + [0,math.cos(pitch),0]
        inward = horizontal*math.cos(pitch) - [0,math.sin(pitch),0]
        for py,px in zip(*body.nonzero()):
            data = plate[py,px].astype(int)
            distance = (data[0]*256+data[1])*24/65535-12
            point = (px+.5-DRAWING['pivotX'])/PPU*across + (DRAWING['pivotY']-py-.5)/PPU*upward + distance*inward
            x,y,z = point
            angle = math.atan2(z,x)
            radial = np.hypot(x,z)
            # A fixed run of hammer facets and rivets follows the forged lip around the bowl.
            key = .5+.46*math.cos(angle+2.4)
            spot = .5+.5*math.cos(6*angle+.4)
            kind = data[2]
            base,mark,ornament,outline = layers
            def dot(layer, palette, value):
                layer[py,px,:3]=palette[min(max(int(value),0),len(palette)-1)]
                layer[py,px,3]=255
            if kind==31:
                # Two crossed, split charcoal sticks and an ash chip, all bedded in the oil.
                # Their grey cuts read as warm fissures when the live wick is lit.
                dot(base,ASH,1)
                for cx,cz,rotation,length,width in [(-.055,-.025,.9,.12,.045),(.054,.035,-.53,.125,.052)]:
                    u=(x-cx)*math.cos(rotation)+(z-cz)*math.sin(rotation)
                    v=-(x-cx)*math.sin(rotation)+(z-cz)*math.cos(rotation)
                    if abs(u)<length and abs(v)<width:
                        dot(mark,ASH,2 if v<0 else 1)
                        if -.036<v<-.012 and -.09<u<.085:
                            dot(ornament,ASH,4 if u<-.01 else 3)
                        if .024<u<.047 and -.010<v<.018:
                            dot(ornament,ASH,0)
                if (x+.10)**2+(z-.075)**2<.025**2:
                    dot(ornament,ASH,4)
            elif kind==29:
                # Each leg has a hewn face with a single split just above its iron foot.
                leg = round(angle/(2*math.pi/3))*(2*math.pi/3)
                side = -x*math.sin(leg)+z*math.cos(leg)
                dot(base,OAK,2+int(key*2))
                if side<-.011 and .09<y<.73: dot(mark,OAK,1 if y<.44 else 2)
                if side>.018 and .15<y<.29: dot(ornament,OAK,5)
            elif kind in (28,30):
                dot(base,BRASS if kind==30 else IRON,2+int(2*key))
                if key>.6 and (kind==28 or spot>.60): dot(mark,BRASS,4)
                if spot>.94 and radial>.235: dot(ornament,BRASS,5)
            elif kind==27:
                dot(base,IRON,1+int(key*2))
                if y>.82:
                    dot(mark,IRON,2+int(1.8*key))
                    # Hammer a shallow petal between the six brass rivets.
                    if spot<.18 and .87<y<.937: dot(mark,IRON,1)
                    if spot>.94 and .895<y<.953: dot(ornament,BRASS,4 if key>.4 else 3)
                if .43<y<.48: dot(mark,IRON,3 if key>.5 else 1)
            else:
                dot(base,IRON,1)
                if radial>.20 and key>.65: dot(mark,IRON,3)
            # The ragged dark edge follows the splayed feet; the lit brass on the top
            # catches a sharp highlight instead of an all-around black outline.
            if edge[py,px] and kind in (26,27,29) and key<.42:
                dot(outline,IRON if kind!=29 else OAK,0 if y<.42 else 1)
        for target, layer in zip(sheets[1:],layers):
            target.paste(Image.fromarray(layer), (col,row))
    staging.mkdir(parents=True,exist_ok=True)
    for name, sheet in zip(LAYER_NAMES,sheets):
        sheet.save(staging/(stem+'-'+name+'.png'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['paint','assemble','export'])
    p.add_argument('--bake',type=Path,default=ROOT/'build/ford-cels/bake')
    p.add_argument('--staging',type=Path,default=ROOT/'build/ford-cels/workshop')
    p.add_argument('--sources',type=Path,default=SOURCES)
    p.add_argument('--aseprite',default=os.getenv('ASEPRITE',ASENAME))
    args=p.parse_args()
    if args.command=='paint':
        paint(args.bake,args.staging)
    else:
        aseprite([DRAWING],args.staging,args.sources,args.command,args.aseprite,args.bake)
