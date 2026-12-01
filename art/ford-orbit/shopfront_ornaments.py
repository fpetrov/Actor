"""Fit the original bakery and herb-shop brushwork to the orbit village shopfronts."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from apply_cel_layer import apply
from draw_eight_views import ASSET, PPU, ROOT, YAW, capture_positions
from landscape import ase_frame


LAYER = 'Shopfront - bread, herbs and sign'
STEMS = ('Wayfarers-Inn', 'Dyers-House')
BUILDINGS = ROOT / 'Agents Arena/Assets/Art/Ford/Buildings'


def bunch(source, left):
    # Clip each bunch around its own string and curled outer leaves. Plaster
    # showing between the two bunches must still come from the receiving wall.
    crop = source.crop((left, 50, left+23, 65))
    alpha = Image.new('L', crop.size)
    pen = ImageDraw.Draw(alpha)
    for polygon in [[(2,0),(4,0),(4,4),(7,7),(8,10),(6,13),(4,14),(2,12),(0,10),(0,7),(2,5)],
                    [(10,0),(12,0),(12,4),(15,7),(15,10),(13,14),(10,14),(8,11),(8,8),(10,5)],
                    [(18,0),(20,0),(20,4),(22,7),(22,10),(20,12),(18,13),(16,10),(16,7),(18,4)]]:
        pen.polygon(polygon, fill=255)
    crop.putalpha(alpha)
    return crop


def stamp(plate, art, u, v, surface):
    pixels = np.asarray(art)
    rows, cols = pixels.shape[:2]
    inside = surface & (u>=0) & (u<1) & (v>=0) & (v<1)
    r = np.clip((v*rows).astype(int), 0, rows-1)
    c = np.clip((u*cols).astype(int), 0, cols-1)
    ink = pixels[r, c]
    inside &= ink[:,:,3] > 0
    plate[inside] = ink[inside]


def paint(entry, bearing, neutral, surface, motifs):
    stem = entry['texture']
    valid, picked, rx, ry, _ = capture_positions(surface, neutral, bearing)
    depth = (picked[:,:,0].astype(float)*256+picked[:,:,1])/65535*24-12
    pitch = math.radians(43)
    yaw = math.radians(bearing*45 - YAW.get(stem, 0))
    u = (rx+.5-2*entry['pivotX'])/(2*PPU)
    up = (2*entry['pivotY']-ry-.5)/(2*PPU)
    ahead = up*math.sin(pitch) + depth*math.cos(pitch)
    x = u*math.cos(yaw)+ahead*math.sin(yaw)
    z = -u*math.sin(yaw)+ahead*math.cos(yaw)
    y = up*math.cos(pitch)-depth*math.sin(pitch)
    mat = picked[:,:,2]
    plate = np.zeros(picked.shape, dtype='u1')
    if stem=='Wayfarers-Inn':
        counter = valid & (x>-1.56) & (x<-.745) & (z<-1.39) & (y>.68) & (y<.91)
        stamp(plate, motifs['rim'], (x+1.53)/.76, (.82-y)/.14, counter & (mat==19) & (z<-1.65))
        # Four domed loaves. Each carries a cut in the crust from the original basket.
        nearest = np.clip(np.rint((x+1.15)/.166+1.5), 0, 3)
        local_x = x+1.15 - (nearest-1.5)*.166
        local_z = z+1.54 - .042*np.sin(nearest*4)
        stamp(plate, motifs['loaf'], np.clip(local_x/.204+.5,0,.999),
              np.clip(.38-local_z/.38-(y-.83)*3.8,0,.999), counter & (mat==8))
        sign_u = (z+2.075)/.47
        sign_u = np.where(x>-1.4,sign_u,1-sign_u)
        stamp(plate, motifs['sign'], sign_u,(1.67-y)/.445, valid & (mat==10))
        stamp(plate, motifs['box'], (x-.655)/.81,(.617-y)/.24,
              valid & (mat==19) & (z<-1.60) & (x>.64))
    else:
        wall = valid & (mat==1)
        stamp(plate, motifs['lavender'], (x-.87)/.52,(.78-y)/.36,
              wall & (abs(z+1.125)<.012))
        # One sheltered rack on each gable wall, with the sprigs facing out.
        # Their wall positions stay fixed when a shutter or a brace passes in front.
        right = abs(x-1.45)<.012
        left = abs(x+1.45)<.012
        stamp(plate, motifs['green'], (z-.44)/.56,(1.52-y)/.38, wall & right)
        stamp(plate, motifs['lavender'], (-z-.39)/.54,(1.54-y)/.36, wall & left)
    return Image.fromarray(plate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bake', type=Path, default=ROOT/'build/ford-cels/bake')
    parser.add_argument('--staging', type=Path, default=ROOT/'build/ford-cels/shopfront')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    bakery = ase_frame(BUILDINGS/'Bakehouse.aseprite')
    herb = ase_frame(BUILDINGS/'HerbCottage.aseprite')
    sign = bakery.crop((14,96,30,108)).resize((32,32),Image.Resampling.NEAREST)
    # Retain the old board edge and repaint the sign with the inn's own goose.
    sign.paste(bakery.crop((15,96,18,107)).resize((24,21),Image.Resampling.NEAREST),(4,5))
    emblem = Image.open(ASSET.parent/'Workshop.png').convert('RGBA').crop((256,128,384,256)).resize((32,32),Image.Resampling.NEAREST)
    colors = {(227,207,158),(163,151,131),(201,151,87),(65,57,67)}
    for yy in range(5,24):
        for xx in range(4,28):
            pixel = emblem.getpixel((xx,yy))
            if pixel[:3] in colors:
                sign.putpixel((xx,yy),pixel)
    motifs = dict(sign=sign, rim=bakery.crop((38,119,61,126)), loaf=bakery.crop((45,111,53,118)),
                  box=herb.crop((87,94,110,101)), lavender=bunch(herb,23), green=bunch(herb,91))
    args.staging.mkdir(parents=True,exist_ok=True)
    for entry in json.loads((ASSET/'Drawings.json').read_text())['views']:
        stem = entry['texture']
        if stem not in STEMS:
            continue
        w,h = entry['width'],entry['height']
        neutral = Image.open(args.bake/(stem+'-Neutral.png')).convert('RGBA')
        surface = Image.open(args.bake/(stem+'-Surface.png')).convert('RGBA')
        sheet = Image.new('RGBA',(4*w,2*h))
        for frame in range(8):
            x,y = frame%4*w,frame//4*h
            rect = (2*x,2*y,2*(x+w),2*(y+h))
            cel = paint(entry,frame,np.asarray(neutral.crop(rect)),np.asarray(surface.crop(rect)),motifs)
            sheet.paste(cel,(x,y))
        if not sheet.getbbox():
            raise ValueError('No decorations visible for '+stem)
        sheet.save(args.staging/(stem+'.png'))
    if args.apply:
        apply(args.staging.resolve(), LAYER, STEMS)


if __name__=='__main__':
    main()
