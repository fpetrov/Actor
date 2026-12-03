"""Bake the drawings between the eight Aseprite keys, with animated paint and lighting.

A page is a pair of matching 8x8 ink/registration tiles. Identical tiles share
storage across angles and animation phases. Unity samples these lossless pages
directly, without decompressing or uploading textures when the camera turns.
The index RGB identifies the tile. Its alpha holds conservative coverage flags
for the painted layer and the bridge rails during a continuous turn.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

from draw_buildings import OUT, original, PROFILES, timber, lightfoot, special_buildings, emissions
from export_drawings import texture_meta
from turn_coverage import encode

STEPS, TILE, PAD = 128, 8, 16
BANK_COLS, INDEX_WIDTH = 128, 1024


def registered_drawing(group, plate, phase):
    name = plate['name']
    if name == 'WitchStall':
        from market.stall import intermediate
        return intermediate(plate)
    w,h = plate['width']+2*PAD,plate['height']+2*PAD
    pivot = plate['pivotX']+PAD,plate['pivotY']+PAD
    if group == 'Objects':
        from props import originals, model_for, RegisteredModel, ase_frame, FORD
        geometry = next(g for n,_,_,g in originals() if n==name)
        front = ase_frame(FORD/'Objects'/(name+'.aseprite'), phase)
        model = RegisteredModel(model_for(name,front,geometry))

        def draw(bearing):
            ink, rail, site, glow = model.turn(bearing,w,h,pivot)
            flags = np.zeros((h,w),np.uint8)
            if name in ('Footbridge','RepairBridge'):
                flags |= rail.astype('u1') << 1
            if name == 'LampPost' and phase:
                flags |= (glow[:,:,3]>127).astype('u1')
            return ink,site,flags
    else:
        front = original(name,phase)
        root = front.width,front.height+(front.height+1)//2
        x,y = round(root[0]-pivot[0]),round(root[1]-pivot[1])
        box = x,y,x+w,y+h

        def draw(bearing):
            if name in PROFILES:
                model = timber(name,front,bearing,phase,get_model=True)
                ink,site = Image.fromarray(model.pix),lightfoot(model)
            else:
                ink,site = special_buildings.render_with_light(name,front,bearing,phase)
            ink,site = ink.crop(box),site.crop(box)
            flags = (np.asarray(emissions(name,ink,site))[:,:,3]>127).astype('u1')
            return np.asarray(ink),np.asarray(site),flags
    return draw


def save_texture(path, array, linear):
    # Tile row zero is the bottom row in Unity UV coordinates.
    Image.fromarray(array[::-1]).save(path,compress_level=4)
    texture_meta(path)
    meta = Path(str(path)+'.meta')
    settings=meta.read_text().replace('isReadable: 1','isReadable: 0')
    if linear:
        settings=settings.replace('sRGBTexture: 1','sRGBTexture: 0')
    meta.write_text(settings)


def key_drawings(folder, p):
    """Import the eight edited Aseprite keys into the same coordinate system as each turn."""
    def sheet(suffix, required=False):
        path=folder/(p['name']+suffix+'.png')
        return np.array(Image.open(path).convert('RGBA')) if required or path.is_file() else None
    ink,site,em,north,south=[sheet(s,i<2) for i,s in enumerate(('', '-LightFoot', '-Emission', '-NorthRail', '-SouthRail'))]
    w,h=p['width'],p['height']
    def get(phase,bearing):
        left,top=(bearing%4)*w,(2*phase+bearing//4)*h
        rect=np.s_[top:top+h,left:left+w]
        flags=np.zeros((h,w),dtype=np.uint8)
        if em is not None:
            flags|=(em[rect][:,:,3]>127).astype('u1')
        if north is not None:
            flags|=(north[rect][:,:,3]>0).astype('u1')*2
            flags|=(south[rect][:,:,3]>0).astype('u1')*4
        pad=((PAD,PAD),(PAD,PAD),(0,0))
        return np.pad(ink[rect],pad),np.pad(site[rect],pad),np.pad(flags,((PAD,PAD),)*2)
    return get


def bake(job):
    group,p = job
    w,h = p['width']+2*PAD,p['height']+2*PAD
    cols,rows = (w+7)//8,(h+7)//8
    cells = np.zeros((rows*8,cols*8,8),'u1')
    # Tile zero is transparent on both sheets.
    empty = bytes(TILE*TILE*8)
    indices = {empty:0}
    tiles = [empty]
    table = np.zeros((p['phases'],STEPS,rows,cols),np.uint32)
    folder = OUT.parent/group
    get_key = key_drawings(folder,p)
    for phase in range(p['phases']):
        draw = registered_drawing(group,p,phase)
        for step in range(STEPS):
            ink,site,flags = get_key(phase,step//16) if step%16==0 else draw(step/16)
            if np.any(ink[[0,-1],:,3]) or np.any(ink[:,[0,-1],3]):
                raise ValueError(f"{p['name']} at {step}: painted ink touches the turn frame boundary")
            cells[:h,:w,:4] = ink
            cells[:h,:w,4:6] = site[:,:,:2]
            cells[:h,:w,6] = flags
            cells[:h,:w,7] = site[:,:,3]
            transparent=ink[:,:,3]==0
            cells[:h,:w][transparent]=0
            # The true-angle silhouette may land just outside a source silhouette.
            # Extend only the physical registration for inverse mapping into that border.
            valid=(site[:,:,3]>0)&~transparent
            distance,nearest=distance_transform_edt(~valid,return_indices=True)
            apron=transparent & (distance<=8)
            cells[:h,:w,4:6][apron]=site[nearest[0][apron],nearest[1][apron],:2]
            cells[:h,:w,6][apron]=128
            sheet = cells.reshape(rows,8,cols,8,8).transpose(0,2,1,3,4).reshape(rows*cols,-1)
            ids = []
            for tile in sheet:
                key = tile.tobytes()
                i = indices.get(key)
                if i is None:
                    i = len(tiles)
                    indices[key]=i
                    tiles.append(key)
                ids.append(i)
            table[phase,step]=np.reshape(ids,(rows,cols))
    bank_rows = (len(tiles)+BANK_COLS-1)//BANK_COLS
    if bank_rows*TILE>8192:
        raise ValueError('Turn sheet exceeds importer limit: '+p['name'])
    bank = np.zeros((bank_rows*BANK_COLS,8,8,8),'u1')
    bank[:len(tiles)] = np.frombuffer(b''.join(tiles),'u1').reshape(-1,8,8,8)
    bank=bank.reshape(bank_rows,BANK_COLS,8,8,8).transpose(0,2,1,3,4).reshape(bank_rows*8,BANK_COLS*8,8)
    save_texture(folder/(p['name']+'-TurnInk.png'),bank[:,:,:4],False)
    save_texture(folder/(p['name']+'-TurnSite.png'),bank[:,:,4:],True)
    save_texture(folder/(p['name']+'-TurnIndex.png'),encode(p,table,bank,INDEX_WIDTH),True)
    print(f"{p['name']}: {p['phases']*120} turn drawings, {len(tiles)} unique tiles",flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('names',nargs='*')
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    tasks=[(group,p) for group in ('Buildings','Objects') for p in json.loads((OUT.parent/group/'Drawings.json').read_text())['views'] if not args.names or p['name'] in args.names]
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(bake,tasks,chunksize=1))
