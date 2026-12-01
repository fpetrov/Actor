"""Assemble registered sheets and native art-review plates for the Ford buildings.

The reference contact is rendered directly from construction forms. At zero
degrees it is checked against each full-resolution, unmodified source frame.
"""
import argparse
import json
import math
import sys
from pathlib import Path
import struct
import uuid

import numpy as np
from PIL import Image,ImageDraw
from building_art import ROOT,SOURCES,PROFILES,original,render as timber,lightfoot
from export_drawings import texture_meta
import special_buildings
sys.path.insert(0,str(ROOT/'art/village'))
from lighting import PANES

OUT=ROOT/'Agents Arena/Assets/FordFlat/Resources/FordFlat/Buildings'
PROOF=ROOT/'build/ford-flat/art'
LANDMARKS=('Belfry','Shrine','Watermill')
# Native coordinates for the collision of the main game (x from the front
# anchor, negative y into the house). Keep the source's physical footprints.
WALLS={'Bakehouse':(20,121,-39,-8),'HerbCottage':(20,115,-40,-9),'FerryHouse':(20,112,-37,-8),
       'Carpentry':(18,129,-41,-8),'OilHouse':(25,104,-36,-8),'Granary':(19,101,-48,-16),
       'Shrine':(24,62,-37,-9),'Watermill':(36,126,-67,-9),'Belfry':(15,61,-31,-3)}
CLIPS={'Bakehouse':'Bake','Watermill':'Turn','Belfry':'Ring'}


def meta(path,kind):
    target=Path(str(path)+'.meta')
    if target.exists():return
    guid=uuid.uuid5(uuid.NAMESPACE_URL,'actor/ford-flat/'+str(path.relative_to(OUT.parent))).hex
    if kind=='directory':
        text=f'fileFormatVersion: 2\nguid: {guid}\nfolderAsset: yes\nDefaultImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n'
    else:
        text=f'fileFormatVersion: 2\nguid: {guid}\nTextScriptImporter:\n  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n'
    target.write_text(text)


def emissions(name,paint,foot):
    """Locate actual panes in native ground space; loaves, reeds and flowers stay diffuse."""
    data=np.asarray(paint);r,g,b=np.moveaxis(data[:,:,:3].astype('i'),2,0)
    xyz=np.asarray(foot);x=xyz[:,:,0].astype('i')-128;z=128-xyz[:,:,1].astype('i');y=xyz[:,:,2].astype('i')
    # Front art addresses relative to the original bottom/centre pivot.
    v=-z-y;glazing=np.zeros(r.shape,bool)
    for left,top,right,bottom in PANES.get(name,[]):
        glazing|=(x>=left-1)&(x<=right+1)&(v>=top-1)&(v<=bottom+1)
    if name=='OilHouse':
        glazing|=((x>=-46)&(x<=-33)&(v>=-54)&(v<=-42))|((x>=-29)&(x<=-20)&(v>=-53)&(v<=-41))
    if name in PROFILES:
        p=PROFILES[name];w=original(name).width;l,rt=(v-w//2 for v in p.posts)
        back=p.front+p.depth;on_back=np.abs(z-back)<=1
        glazing &= z<=p.front+2
        # Additional windows actually illustrated on side/rear wall panels.
        # These constraints follow their original cropped pane on wall_art().
        floor=original(name).height-p.footing-p.front
        if name in ('Bakehouse','HerbCottage','FerryHouse','OilHouse'):
            glazing|=on_back&(y>floor+3)&(y<original(name).height-p.eave[3]-p.front-3)
        if name=='Bakehouse':
            ends=(abs(x-l)<=1)|(abs(x-rt)<=1)
            glazing|=ends&(z>p.front+5)&(z<back-5)&(y>floor+7)&(y<floor+37)
    elif name=='Watermill':
        # The side race and rear surfaces each have an additional small pane.
        glazing=(glazing&(z<=12))|((z>12)&(y>=12)&(y<=44))
    elif name=='Shrine':
        glazing &= z<19
    else:
        glazing[:]=False
    gold=(r>=182)&(g>=144)&(g-b>=29)&(r-g<89)
    mask=glazing & gold & (xyz[:,:,3]>0) & (data[:,:,3]>0)
    veil=np.zeros_like(data);veil[mask]=255
    return Image.fromarray(veil)


def render_object(name):
    phases=struct.unpack_from('<H',(SOURCES/(name+'.aseprite')).read_bytes(),6)[0]
    front=original(name);w,h=front.size
    box=[w-w//2,(h+1)//2,w-w//2+w,(h+1)//2+h]
    data=[];coords=[];audit=[]
    for phase in range(phases):
        src=original(name,phase);paint=timber if name in PROFILES else special_buildings.render
        if name in PROFILES:
            models=[timber(name,src,a,phase,get_model=True) for a in range(8)]
            views=[Image.fromarray(m.pix) for m in models]
            fields=[lightfoot(m) for m in models]
        elif hasattr(special_buildings,'render_with_light'):
            pairs=[special_buildings.render_with_light(name,src,a,phase) for a in range(8)]
            views,fields=map(list,zip(*pairs))
        else:
            views=[paint(name,src,a,phase) for a in range(8)]
            fields=[Image.new('RGBA',im.size) for im in views]
        coords.append(fields)
        # The left bound includes every source pixel of the native document,
        # including transparent margins. Wider views can extend beyond it.
        for im in views:
            b=im.getbbox();assert b and min(b[0],b[1],im.width-b[2],im.height-b[3])>=1, (name,b)
            box=[min(box[0],b[0]-1),min(box[1],b[1]-1),max(box[2],b[2]+1),max(box[3],b[3]+1)]
        data.append(views)
        native=views[0].crop((w-w//2,(h+1)//2,w-w//2+w,(h+1)//2+h));a=np.array(src);b=np.array(native)
        if np.any(a!=b):raise AssertionError((name,phase,'source pixels drifted',np.any(a!=b,axis=2).sum()))
        if name in PROFILES:
            raw=timber(name,src,0,phase,register=False)
        elif hasattr(special_buildings,'raw_render'):
            raw=special_buildings.raw_render(name,src,0,phase)
        else:raw=None
        record={'phase':phase,'finalFrontDifferences':int(np.any(a!=b,axis=2).sum())}
        if raw is not None:
            ref=Image.new('RGBA',raw.size);ref.paste(src,(w-w//2,(h+1)//2))
            u,v=np.array(ref)[:,:,3]>0,np.array(raw)[:,:,3]>0
            record['constructionIoU']=round(np.count_nonzero(u&v)/np.count_nonzero(u|v),6)
            record['constructionMissing']=int(np.sum(u&~v));record['constructionExtra']=int(np.sum(~u&v))
        audit.append(record)
        if phase==0:
            proof=PROOF/name;proof.mkdir(parents=True,exist_ok=True)
            src.save(proof/'original.png');native.save(proof/'model-front.png')
            if raw is not None:raw.save(proof/'construction.png')
            views[1].save(proof/'model-045.png')
    fw,fh=box[2]-box[0],box[3]-box[1];atlas=Image.new('RGBA',(fw*4,fh*2*phases))
    light=Image.new('RGBA',atlas.size)
    for j,views in enumerate(data):
        for i,im in enumerate(views):
            xy=(fw*(i%4),fh*(i//4+j*2));atlas.paste(im.crop(box),xy);light.paste(coords[j][i].crop(box),xy)
    footprint_file=OUT/(name+'-LightFoot.png');light.save(footprint_file,optimize=True);texture_meta(footprint_file)
    foot_meta=Path(str(footprint_file)+'.meta');foot_meta.write_text(foot_meta.read_text().replace('sRGBTexture: 1','sRGBTexture: 0'))
    path=OUT/(name+'.png');atlas.save(path,optimize=True);texture_meta(path)
    em=OUT/(name+'-Emission.png');emissions(name,atlas,light).save(em,optimize=True);texture_meta(em)
    if name in PROFILES:
        profile=PROFILES[name];l,r=profile.posts;back=-profile.front-profile.depth;fore=-profile.front
    else:
        l,r,back,fore=WALLS[name] if name in WALLS else (w*.21,w*.79,-21,-3)
    rec=dict(name=name,texture=name,width=fw,height=fh,pivotX=w-box[0],pivotY=h+(h+1)//2-box[1],
        phases=phases,secondsPerPhase=.14,sourceWidth=w,sourceHeight=h,frontX=w-w//2-box[0],frontY=(h+1)//2-box[1],
        footprint=[l-w/2,back,r-w/2,fore],clip=CLIPS.get(name,'Structure' if phases==2 else 'Still'),
        emission=name+'-Emission',lightFoot=name+'-LightFoot')
    return rec,audit


def review(rows):
    w,h=1170,168; out=Image.new('RGB',(w,h*len(rows)+40),'#332e35');d=ImageDraw.Draw(out)
    cols=(110,315,521,720,947); titles=('Original','Construction: no final ink','Registered model / 0 deg','45 deg','225 deg')
    for x,t in zip(cols,titles):d.text((x-55,13),t,fill='#f1dbbc')
    for index,row in enumerate(rows):
        name=row['name'];base=PROOF/name;y=40+index*h;d.text((8,y+3),name,fill='#f2dcbd')
        sheet=Image.open(OUT/(name+'.png'));cw,ch=row['width'],row['height']
        images=[Image.open(base/'original.png'),Image.open(base/'construction.png') if (base/'construction.png').exists() else None,Image.open(base/'model-front.png'),sheet.crop((cw,0,2*cw,ch)),sheet.crop((cw,ch,2*cw,2*ch))]
        for x,im in zip(cols,images):
            if im is None:continue
            p=im.crop(im.getbbox());out.paste(p,(x-p.width//2,y+h-p.height-6),p)
        d.line((7,y+h-2,w-7,y+h-2),fill='#55454c')
    out.save(PROOF/'buildings-source-model-stars.png')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--only',nargs='+');arg=ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True);meta(OUT,'directory');PROOF.mkdir(parents=True,exist_ok=True)
    names=arg.only or sorted(p.stem for p in SOURCES.glob('*.aseprite'))
    old=OUT/'Drawings.json';records={};report={}
    if old.exists():records={e['name']:e for e in json.loads(old.read_text())['views']}
    reportFile=PROOF/'model-registration.json'
    if reportFile.exists():report=json.loads(reportFile.read_text())
    for name in names:
        records[name],report[name]=render_object(name);print(name,records[name]['phases'],'phases,',report[name][0],flush=True)
    ordered=[records[n] for n in sorted(records)]
    old.write_text(json.dumps({'pixelsPerUnit':32,'views':ordered},indent=2)+'\n');meta(old,'text')
    reportFile.write_text(json.dumps(report,indent=2)+'\n');review(ordered)
