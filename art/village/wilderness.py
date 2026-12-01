"""Bake the village's connected hare trails and clear rune sites from the authored art."""
import argparse
import json
import random
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, label

art = Path(__file__).resolve().parents[2] / 'Agents Arena/Assets/Art/Ford'
folder = art / 'Map'
options = argparse.ArgumentParser(description=__doc__)
options.add_argument('--flat', action='store_true', help='Read the footprint map of the eight-view scene')
flat = options.parse_args().flat
destination = art.parents[1] / 'FordFlat/Map' if flat else folder
layout = json.loads((destination / 'Village.json').read_text())
width, height = layout['width'], layout['height']
walk = Image.open(destination / 'VillagePassage.png').convert('L')
occupied = Image.new('1', walk.size)
ink = ImageDraw.Draw(occupied)


def bounds(path):
    data = path.read_bytes()
    w,h = struct.unpack_from('<HH',data,8)
    end = 128 + struct.unpack_from('<I',data,128)[0]
    offset = 144
    boxes = []
    while offset < end:
        size,kind = struct.unpack_from('<IH',data,offset)
        if kind == 0x2005:
            x,y,_,cel = struct.unpack_from('<hhBH',data,offset+8)
            if cel == 2:
                cw,ch = struct.unpack_from('<HH',data,offset+22)
                rgba = Image.frombytes('RGBA',(cw,ch),zlib.decompress(data[offset+26:offset+size]))
                box = rgba.getchannel('A').getbbox()
                if box: boxes.append((box[0]+x,box[1]+y,box[2]+x,box[3]+y))
        offset += size
    box = ((min(b[0] for b in boxes),min(b[1] for b in boxes),
            max(b[2] for b in boxes),max(b[3] for b in boxes)) if boxes else (0,0,w,h))
    return w,h,box

sizes = {p.stem: bounds(p) for p in art.rglob('*.aseprite')}
for obj in layout['objects']:
    w,h,box = sizes[obj['asset']]
    x,y = obj['x'],obj['y']
    # Reserve the full painted canvas, including branches over the approach.
    left,top,right,bottom = box
    if obj.get('flip'): left,right=w-right,w-left
    ink.rectangle((x-w//2+left-2,y-h+top-2,x-w//2+right+2,y-h+bottom+2),fill=1)
stride=6
safe=distance_transform_edt(np.array(walk)>0)>4
safe[:8,:]=safe[-8:,:]=False
safe[:,:8]=safe[:,-8:]=False
grid=safe[::stride,::stride].copy()
islands,_=label(grid)
home=islands[round(layout['spawnY']/stride),round(layout['spawnX']/stride)]
assert home
grid=islands==home
(destination/'HareTrails.bytes').write_bytes(grid.astype('uint8').tobytes())
occupied=np.asarray(occupied)
soil=np.asarray(walk)
# Integral image tests the entire stone, its approach and the debris landing area.
integral=np.pad(occupied.astype('int32'),((1,0),(1,0))).cumsum(0).cumsum(1)
integral=np.pad(integral,((36,36),(36,36)),mode='edge')
yy,xx=np.ogrid[:height,:width]
x0,x1=xx+36-22,xx+36+33
y0,y1=yy+36-34,yy+36+8
clear=integral[y1,x1]-integral[y0,x1]-integral[y1,x0]+integral[y0,x0]==0
zones=[('Западный луг',475,727,240,176),('Роща травницы',425,392,328,246),
       ('Тропа у святилища',872,325,230,160),('Мельничный берег',1480,634,190,220),
       ('Южный брод',951,1095,290,220),('Луг у пристани',1570,1054,340,230)]
rng=random.Random(982)
sites=[]
for district,cx,cy,rx,ry in zones:
    points=[]
    for _ in range(24000):
        x=round(rng.randint(cx-rx,cx+rx)/stride)*stride
        y=round(rng.randint(cy-ry,cy+ry)/stride)*stride
        if ((x-cx)/rx)**2+((y-cy)/ry)**2>1 or not clear[y,x] or not grid[y//stride,x//stride]: continue
        if soil[y-8:y+9,x-16:x+36].min()<128: continue
        if all((x-p['x'])**2+(y-p['y'])**2>44**2 for p in sites+points):
            points.append(dict(x=x,y=y,zone=district))
            if len(points)==10:break
    assert len(points)>=2,(district,len(points))
    sites.extend(points)
(destination/'RuneClearings.json').write_text(json.dumps({'step':stride,'sites':sites},ensure_ascii=False,indent=2)+'\n')
print(len(sites),'clearings;',grid.shape,grid.sum(),'reachable trail nodes')
