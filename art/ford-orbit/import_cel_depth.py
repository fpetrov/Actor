"""Import the linear, lossless depth register from FordOrbitCelBake.Run into the orbit scene."""
import argparse
import json
import re
import uuid
from pathlib import Path

from PIL import Image

RESOURCE = Path(__file__).resolve().parents[2] / 'Agents Arena/Assets/FordOrbit/Resources/FordOrbit'
CELS = RESOURCE / 'Cels'


def install(folder):
    layout = json.loads((CELS/'Drawings.json').read_text())
    template = (RESOURCE/'DuskPigments.png.meta').read_text().replace('sRGBTexture: 1','sRGBTexture: 0')
    template=template.replace('isReadable: 0','isReadable: 1')
    stand = dict(texture="BrazierStand", width=32, height=44)
    for view in [*layout['views'], stand]:
        name = view['texture']+'-Depth.png'
        source = folder/name
        with Image.open(source) as image:
            assert image.size == (4*view['width'], 2*view['height']) and image.mode=='RGBA', name
            for i in range(8):
                w,h=view['width'],view['height']
                x,y=i%4*w,i//4*h
                alpha=image.crop((x,y,x+w,y+h)).getchannel('A')
                assert alpha.getextrema()==(0,255), (name,i)
        (CELS/name).write_bytes(source.read_bytes())
        meta=CELS/(name+'.meta')
        if meta.exists():
            meta.write_text(meta.read_text().replace('isReadable: 0','isReadable: 1'))
        else:
            guid=uuid.uuid5(uuid.NAMESPACE_URL, 'actor/ford-orbit/cels/'+name).hex
            meta.write_text(re.sub(r'guid: [a-f0-9]+','guid: '+guid,template,count=1))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bake_folder',type=Path)
    install(parser.parse_args().bake_folder)
