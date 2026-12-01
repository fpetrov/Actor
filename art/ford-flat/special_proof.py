"""Compare the actual photographed landmark maquettes to the preserved front drawing."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from special_buildings import NEAREST, layers, render, render_with_light, raw_render, calibrated, Studio


def original(name,phase):
    source=layers(name,phase)
    image=Image.new('RGBA',next(iter(source.values())).size)
    for layer in source.values():
        image.alpha_composite(layer)
    return image


def proof(folder):
    folder.mkdir(parents=True,exist_ok=True)
    evidence={}
    for name in ['Watermill','Belfry','Shrine']:
        front=original(name,0)
        w,h=front.size
        reference=Image.new('RGBA',(2*w,2*h+96))
        reference.paste(front,(w-w//2,(h+1)//2))
        if not np.array_equal(np.asarray(reference), np.asarray(render(name,front,0))):
            raise AssertionError(name+' front engraving disagrees with the original')
        figure=raw_render(name,front,0)
        mask=np.asarray(reference)[:,:,3]>128
        made=np.asarray(figure)[:,:,3]>128
        both=mask&made
        report={'sourceVisible':int(mask.sum()),'modelVisible':int(made.sum()),'intersection':int(both.sum()),
                'union':int((mask|made).sum()),'iou':float(both.sum()/(mask|made).sum()),
                'referenceBounds':reference.getbbox(),'modelBounds':figure.getbbox()}
        evidence[name]=report
        overlap=np.zeros((*mask.shape,4),'u1')
        overlap[both]=(117,114,112,255)
        overlap[mask&~made]=(245,86,66,255)
        overlap[made&~mask]=(62,207,160,255)
        raw_pigments=calibrated(name,0).finish()
        pictures=[reference,raw_pigments,figure,Image.fromarray(overlap)]
        size=Image.fromarray(np.uint8(mask|made)*255).getbbox()
        size=size[0]-3,size[1]-3,size[2]+3,size[3]+3
        canvas=Image.new('RGB',(4*(size[2]-size[0]),size[3]-size[1]),'#3c3942')
        for j,art in enumerate(pictures):
            crop=art.crop(size);canvas.paste(crop,(crop.width*j,0),crop)
        canvas=canvas.resize((canvas.width*3,canvas.height*3),NEAREST)
        canvas.save(folder/(name+'-raw-check.png'))
        photos=[render(name,front,i) for i in range(8)]
        maxw=max(f.getbbox()[2]-f.getbbox()[0] for f in photos)+16
        maxh=max(f.getbbox()[3]-f.getbbox()[1] for f in photos)+24
        grid=Image.new('RGB',(maxw*4,maxh*2),'#39353d')
        for i,art in enumerate(photos):
            drawn=art.crop(art.getbbox())
            x=maxw*(i%4);y=maxh*(i//4)
            grid.paste(drawn,(x+(maxw-drawn.width)//2,y+maxh-drawn.height-4),drawn)
            ImageDraw.Draw(grid).text((x+3,y+2),str(i*45)+'°',fill='#c9b694')
        grid.resize((grid.width*2,grid.height*2),NEAREST).save(folder/(name+'-eight.png'))
    for name,record in evidence.items():
        phase_count=2 if name=='Shrine' else 9
        animated=[set() for _ in range(8)]
        for phase in range(phase_count):
            source=original(name,phase)
            w,h=source.size
            expected=Image.new('RGBA',(2*w,2*h+96))
            expected.paste(source,(w-w//2,(h+1)//2))
            for bearing in range(8):
                cel,lookup=render_with_light(name,source,bearing,phase)
                l,t,r,b=cel.getbbox()
                if min(l,t,cel.width-r,cel.height-b)<1:
                    raise AssertionError(f'{name}, bearing {bearing} phase {phase}, clipped')
                if bearing==0 and cel.tobytes()!=expected.tobytes():
                    raise AssertionError(f'{name} phase {phase}, front differs')
                if cel.getchannel('A').tobytes()!=lookup.getchannel('A').tobytes():
                    raise AssertionError(f'{name} phase {phase} angle {bearing}, light registration differs')
                animated[bearing].add(cel.tobytes())
                studio=Studio(source,bearing)
                world_z=12.
                test=studio.project([(5,0,(world_z-studio.z_origin)/studio.z_scale)])[0]
                a=bearing*np.pi/4
                flat_x=studio.pivot[0]+5*np.cos(a)+world_z*np.sin(a)
                flat_y=studio.pivot[1]+5*np.sin(a)-world_z*np.cos(a)
                if not np.allclose(test[:2]/studio.scale,[flat_x,flat_y]):
                    raise AssertionError(f'{name}: drawing slipped off the ground')
        record['phasesTested']=phase_count
        record['differentPosesByBearing']=[len(x) for x in animated]
        record['frontRGBAErrors']=0
        record['coordinateAlphaErrors']=0
    (folder/'model-alignment.json').write_text(json.dumps(evidence,indent=2)+'\n')
    return evidence


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path)
    print(proof(p.parse_args().folder))
