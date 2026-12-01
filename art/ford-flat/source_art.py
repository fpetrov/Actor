"""Read the authored Ford building cels at their native RGBA precision."""
from functools import lru_cache
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image

ART=Path(__file__).resolve().parents[2]/'Agents Arena/Assets/Art/Ford/Buildings'


@lru_cache(maxsize=36)
def layers(name, frame=0):
    data = (ART/(name+'.aseprite')).read_bytes()
    w,h = struct.unpack_from('<HH',data,8)
    ptr = 128
    for _ in range(frame):
        ptr += struct.unpack_from('<I', data, ptr)[0]
    num = struct.unpack_from('<H',data,ptr+6)[0]
    ptr += 16
    images = {}
    for _ in range(num):
        size,kind = struct.unpack_from('<IH',data,ptr)
        if kind==0x2005:
            lid,x,y,opacity,encoding = struct.unpack_from('<HhhBH',data,ptr+6)
            if encoding!=2 or opacity!=255:
                raise ValueError('Unexpected Ford building cel format')
            cw,ch = struct.unpack_from('<HH',data,ptr+22)
            part = Image.frombytes('RGBA',(cw,ch),zlib.decompress(data[ptr+26:ptr+size]))
            im = Image.new('RGBA',(w,h))
            im.paste(part,(x,y))
            images[lid] = im
        ptr += size
    return images



@lru_cache(maxsize=36)
def drawing(name,phase=0):
    """Composite the source's normal-mode cels using Aseprite's integer channel math.

    Aseprite truncates the signed colour change toward zero. Pillow rounds to
    the nearest channel value, which changes a few pixels in smoke over slate.
    RGB below zero alpha is immaterial and is canonicalized to transparent black.
    """
    inks=iter(layers(name,phase).values())
    base=np.array(next(inks),dtype=np.int32)
    for image in inks:
        ink=np.asarray(image,dtype=np.int32)
        back=base[:,:,3];over=ink[:,:,3]
        product=back*over+128
        alpha=back+over-((product+(product>>8))>>8)
        delta=(ink[:,:,:3]-base[:,:,:3])*over[:,:,None]
        change=(np.abs(delta)//np.maximum(1,alpha[:,:,None]))*np.sign(delta)
        base[:,:,:3]+=change
        base[:,:,3]=alpha
    base[base[:,:,3]==0]=0
    return Image.fromarray(base.astype('u1'))
