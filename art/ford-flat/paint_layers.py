"""Separate the original construction, native underpainting and final cel brushwork.

The hidden layer records the source model screenshot at each bearing. Opaque
pigment can be painted over it directly. Where the finished edge has fractional
alpha, the underpainting is cut back before applying that exact pixel.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from building_art import ROOT,PROFILES,original,render
from draw_buildings import OUT,PROOF
from special_buildings import raw_render


def separate(row,sheets,output):
    name=row['name'];w,h=row['width'],row['height']
    front=original(name);cw,ch=front.size; ox=cw-row['pivotX'];oy=ch+(ch+1)//2-row['pivotY']
    source=Image.open(sheets/(name+'.png')).convert('RGBA');reference=Image.new('RGBA',source.size)
    for phase in range(row['phases']):
        front=original(name,phase)
        for bearing in range(8):
            capture=render(name,front,bearing,phase,register=False) if name in PROFILES else raw_render(name,front,bearing,phase)
            reference.paste(capture.crop((ox,oy,ox+w,oy+h)),(w*(bearing%4),h*(phase*2+bearing//4)))
    raw=np.asarray(reference);final=np.asarray(source);changed=np.any(raw!=final,axis=2)
    body=raw.copy();finish=np.zeros_like(raw)
    finish[changed]=final[changed]
    body[(final[:,:,3]==0)|(changed&(final[:,:,3]<255))]=0
    base=Image.fromarray(body);brush=Image.fromarray(finish)
    restored=Image.alpha_composite(base,brush)
    if not np.array_equal(np.asarray(restored),final):raise ValueError(name+' failed native composition')
    reference.save(output/(name+'-model.png'));base.save(output/(name+'-base.png'));brush.save(output/(name+'-finish.png'))
    return int((finish[:,:,3]>0).sum()),int((body[:,:,3]>0).sum())


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--sheets',type=Path,default=OUT)
    ap.add_argument('--output',type=Path,default=PROOF/'layers');args=ap.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    rows=json.loads((args.sheets/'Drawings.json').read_text())['views']
    for r in rows:print(r['name'],*separate(r,args.sheets,args.output),flush=True)
