"""Index drawings with painted transparency for the flat village coverage pass."""
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'ford-orbit'))
from landscape import ase_frame

OUT = ROOT/'Agents Arena/Assets/FordFlat/Resources/FordFlat/SoftInk.json'
NATIVE = ROOT/'Agents Arena/Assets/Art/Ford'


def soft_paint(path):
    phases = struct.unpack_from('<H',path.read_bytes(),6)[0]
    for phase in range(phases):
        alpha = np.asarray(ase_frame(path,phase))[:,:,3]
        if np.any((alpha>0) & (alpha<255)):
            return True
    return False


if __name__=='__main__':
    drawings = {p.stem for p in NATIVE.rglob('*.aseprite') if soft_paint(p)}
    # Editable directional cels can acquire soft paint on the rear or side alone.
    for group in ('Buildings','Objects'):
        folder=OUT.parent/group
        for plate in json.loads((folder/'Drawings.json').read_text())['views']:
            with Image.open(folder/(plate['texture']+'.png')) as atlas:
                alpha=np.asarray(atlas.getchannel('A'))
                if np.any((alpha>0) & (alpha<255)):
                    drawings.add(plate['name'])
    OUT.write_text(json.dumps({'drawings':sorted(drawings)},indent=2)+'\n')
