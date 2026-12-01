"""Independently flatten original and turnaround Aseprite files, then audit the Unity atlases."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[2]
ART=ROOT/'Agents Arena/Assets/Art/Ford'
RUNTIME=ROOT/'Agents Arena/Assets/FordFlat/Resources/FordFlat'
SOURCES=Path(__file__).parent/'cels'
NATIVE_CHECK = """
local file = assert(io.open(app.params.job, 'r'))
local jobs=json.decode(file:read('*a'));file:close()
for _, f in ipairs(jobs) do
  local doc=assert(app.open(f.source))
  assert(#doc.frames==f.phases)
  local original=Image(doc.width,doc.height*f.phases,ColorMode.RGB)
  for p=0,f.phases-1 do original:drawSprite(doc,p+1,Point(0,p*doc.height)) end
  original:saveAs(f.original); doc:close()
  local cel=assert(app.open(f.turnaround))
  assert(#cel.frames==8*f.phases and #cel.tags==8)
  local w,h=cel.width,cel.height
  local atlas=Image(w*4,h*2*f.phases,ColorMode.RGB)
  for b=0,7 do for p=0,f.phases-1 do
    atlas:drawSprite(cel,b*f.phases+p+1,Point(b%4*w,(p*2+math.floor(b/4))*h))
  end end
  atlas:saveAs(f.export); cel:close()
end
"""


def contact(output, entries, section):
    try:
        font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',14)
    except OSError: font=ImageFont.load_default()
    thumbw=160 if section=='Buildings' else 112
    th=152 if section=='Buildings' else 94
    w=132+thumbw*8
    panel=Image.new('RGB',(w,(len(entries))*th+48),'#353137');d=ImageDraw.Draw(panel)
    d.text((10,12),'Дома Брода' if section=='Buildings' else 'Предметы Брода',font=font,fill='#eadbc3')
    for b in range(8):d.text((130+b*thumbw+thumbw//2-11,13),f'{b*45}°',font=font,fill='#dfc8a7')
    for idx,rec in enumerate(entries):
        y=48+idx*th
        source=Image.open(RUNTIME/section/(rec['name']+'.png'))
        cw,ch=rec['width'],rec['height']
        views=[source.crop((b%4*cw,b//4*ch,b%4*cw+cw,b//4*ch+ch)) for b in range(8)]
        views=[im.crop(im.getbbox()) for im in views]
        scale=min((thumbw-8)/max(i.width for i in views),(th-8)/max(i.height for i in views))
        d.line((0,y-3,w,y-3),fill='#50474b');d.text((10,y+th//2-8),rec['name'],font=font,fill='#e2d4c2')
        for b,i in enumerate(views):
            im=i.resize((max(1,round(i.width*scale)),max(1,round(i.height*scale))),Image.Resampling.NEAREST)
            panel.paste(im,(132+b*thumbw+(thumbw-im.width)//2,y+th-im.height-6),im)
    panel.save(output/(section.lower()+'-eight.png'))


def check(output):
    output.mkdir(parents=True,exist_ok=True)
    manifest = {s:json.loads((RUNTIME/s/'Drawings.json').read_text())['views'] for s in ('Buildings','Objects')}
    assert len(manifest['Buildings'])==9 and len(manifest['Objects'])==14
    report=[]
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder);jobs=[]
        for section,entries in manifest.items():
            contact(output,entries,section)
            for r in entries:
                n=r['name']; native=(SOURCES if section=='Buildings' else SOURCES/'Objects')/(n+'.aseprite')
                jobs.append(dict(source=str(ART/section/(n+'.aseprite')),turnaround=str(native.resolve()),phases=r['phases'],original=str(tmp/(n+'-front.png')),export=str(tmp/(n+'.png'))))
        job=tmp/'jobs.json';job.write_text(json.dumps(jobs))
        lua=tmp/'canonical.lua';lua.write_text(NATIVE_CHECK)
        editor=os.getenv('ASEPRITE',str(Path.home()/'Applications/Aseprite.app/Contents/MacOS/aseprite'))
        subprocess.run([editor,'-b','--script-param','job='+str(job),'--script',str(lua)],check=True)
        for section,entries in manifest.items():
            for r in entries:
                n=r['name'];cw,ch,sw,sh=r['width'],r['height'],r['sourceWidth'],r['sourceHeight']
                x,y=r['frontX'],r['frontY'];orig=np.asarray(Image.open(tmp/(n+'-front.png')).convert('RGBA'))
                sheet=np.asarray(Image.open(RUNTIME/section/(n+'.png')).convert('RGBA'))
                native=np.asarray(Image.open(tmp/(n+'.png')).convert('RGBA'))
                if not np.array_equal(sheet,native):
                    raise ValueError(f'{n}: Aseprite and gameplay differ')
                foot=np.asarray(Image.open(RUNTIME/section/(n+'-LightFoot.png')).convert('RGBA'))
                if not np.array_equal(foot[:,:,3]>0,sheet[:,:,3]>0):
                    raise ValueError(f'{n}: detached light registration')
                cells=0;minimum=1000000;edges=[];shifts=[];hidden_rgb=0
                for p in range(r['phases']):
                    f=sheet[(2*p)*ch:(2*p+1)*ch,:cw]
                    expected=np.zeros_like(f);expected[y:y+sh,x:x+sw]=orig[p*sh:(p+1)*sh,:sw]
                    # Aseprite can keep a palette colour behind alpha zero. The
                    # compositor/Unity never draws it. Report it separately and
                    # require exact RGB on every visible and translucent pixel.
                    changed=(f!=expected).any(axis=2)
                    visible=(f[:,:,3]>0)|(expected[:,:,3]>0)
                    hidden_rgb+=int((changed&~visible).sum())
                    if np.any(changed&visible):
                        diff=int((changed&visible).sum())
                        raise ValueError(f'{n} native source phase {p}: {diff} visible RGBA discrepancies')
                    for b in range(8):
                        i,j=b%4*cw,(2*p+b//4)*ch; part=sheet[j:j+ch,i:i+cw,3]>0
                        cells+=1;minimum=min(minimum,int(part.sum()))
                        if part[0].any() or part[-1].any() or part[:,0].any() or part[:,-1].any():edges.append((p,b))
                        v,u=np.nonzero(part);world=foot[j+v,i+u,:3].astype(float);world[:,:2]-=128
                        a=np.deg2rad(b*45);c,s=np.cos(a),np.sin(a)
                        dx=(c*world[:,0]-s*world[:,1])-(u+.5-r['pivotX'])
                        dy=(s*world[:,0]+c*world[:,1]-world[:,2])-(v+.5-r['pivotY'])
                        shifts.append(float(np.percentile(np.maximum(abs(dx),abs(dy)),95)))
                if minimum<12:raise ValueError(f'{n}: edge-on picture lost')
                report.append(dict(name=n,nativePhases=r['phases'],turnaroundCels=cells,
                                   sourceFrontDifferentVisiblePixels=0,unusedTransparentRgbDifferences=hidden_rgb,pngDifferentPixels=0,minVisibleTexels=minimum,
                                   canvasContact=edges,lightProjection95px=round(max(shifts),2)))
    (output/'drawing-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Verified',len(report),'Aseprite turnarounds,',sum(r['nativePhases'] for r in report),'original fronts,',sum(r['turnaroundCels'] for r in report),'source cels.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('out',type=Path);check(ap.parse_args().out)
