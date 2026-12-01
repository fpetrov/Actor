"""Assemble or re-export editable bearing drawings with desktop Aseprite."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent


def texture_meta(image):
    reference=ROOT/'Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels/Wayfarers-Inn.png.meta'
    meta=Path(str(image)+'.meta')
    if meta.exists():return
    template=reference.read_text().replace('maxTextureSize: 2048','maxTextureSize: 8192')
    guid=uuid.uuid5(uuid.NAMESPACE_URL,'actor/ford-flat/'+image.parent.name+'/'+image.name).hex
    meta.write_text(re.sub(r'(?m)^guid: \w+$','guid: '+guid,template))


def run(sheets,manifest,documents,mode='assemble',editor=None,only=None,layers=None):
    rows=json.loads(Path(manifest).read_text())['views'];documents=Path(documents).resolve();sheets=Path(sheets).resolve()
    documents.mkdir(parents=True,exist_ok=True)
    if only:
        rows=[r for r in rows if r['name'] in only]
    editor=editor or os.environ.get('ASEPRITE',str(Path.home()/'Applications/Aseprite.app/Contents/MacOS/aseprite'))
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp); job=stage/'plates.json'
        job.write_text(json.dumps(dict(sheets=str(sheets),documents=str(documents),stage=str(stage),views=rows,mode=mode,layers=str(layers.resolve()) if layers else None)))
        if mode=='assemble' and any((documents/(r.get('texture',r['name'])+'.aseprite')).exists() for r in rows):
            raise FileExistsError('An original already exists. Choose another --documents directory or use export.')
        subprocess.run([editor,'-b','--script-param','job='+str(job),'--script',str(HERE/'export_drawings.lua')],check=True)
        for row in rows:
            stem=row.get('texture',row['name']);ext='.aseprite' if mode=='assemble' else '.png'
            source=stage/(stem+ext);dest=(documents if mode=='assemble' else sheets)/(stem+ext)
            if source.stat().st_size<150:raise ValueError(f'Empty Aseprite output for {stem}')
            # The temporary directory and repository can be on different mounts.
            dest.write_bytes(source.read_bytes())


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--sheets',type=Path,required=True);ap.add_argument('--manifest',type=Path,required=True)
    ap.add_argument('--layers',type=Path,help='Optional directory containing model/base/finish RGBA layers');ap.add_argument('--documents',type=Path,required=True);ap.add_argument('--aseprite');ap.add_argument('--only',nargs='+')
    ap.add_argument('--mode',choices=['assemble','export'],default='assemble')
    args=ap.parse_args();run(args.sheets,args.manifest,args.documents,args.mode,args.aseprite,args.only,args.layers)
