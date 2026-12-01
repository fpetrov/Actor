"""Install authored, registered colour plates as one editable Aseprite layer below Retouch."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image

HERE = Path(__file__).resolve().parent
SOURCES = HERE / 'cels'
RUNTIME = HERE.parents[1] / 'Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels'
DEFAULT_EDITOR = Path.home() / 'Applications/Aseprite.app/Contents/MacOS/aseprite'


def apply(staging, layer, stems, replace=False, editor=None, below=None):
    editor = editor or os.environ.get('ASEPRITE', str(DEFAULT_EDITOR))
    # Work on copies. A Lua or export error leaves every artist document intact.
    with tempfile.TemporaryDirectory(dir=staging) as work:
        work = Path(work)
        rows = []
        for stem in stems:
            if Path(stem).name != stem:
                raise ValueError(f'Expected a drawing stem, got {stem}')
            source = SOURCES / (stem+'.aseprite')
            with Image.open(RUNTIME / (stem+'.png')) as existing, Image.open(staging/(stem+'.png')) as new:
                if existing.size != new.size or new.mode != 'RGBA':
                    raise ValueError(f'{stem} does not match its registered RGBA atlas')
            copy = work/source.name
            shutil.copyfile(source, copy)
            rows.append({'source': str(copy), 'sheet': str((staging/(stem+'.png')).resolve()),
                         'output': str(work/(stem+'.png'))})
        job = work/'job.json'
        job.write_text(json.dumps(dict(layer=layer, replace=replace, below=below or "", rows=rows)))
        subprocess.run([editor, '-b', '--script-param', 'job='+str(job.resolve()),
                        '--script', str(HERE/'apply_cel_layer.lua')], check=True)
        for stem in stems:
            result = work/(stem+'.png')
            with Image.open(result) as image:
                image.verify()
        for stem in stems:
            (work/(stem+'.aseprite')).replace(SOURCES/(stem+'.aseprite'))
            (work/(stem+'.png')).replace(RUNTIME/(stem+'.png'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staging', type=Path, required=True)
    parser.add_argument('--layer', required=True)
    parser.add_argument('--below', help='Place the generated layer immediately below this existing layer')
    parser.add_argument('--replace', action='store_true', help='Regenerate this named layer only')
    parser.add_argument('stems', nargs='+')
    args = parser.parse_args()
    apply(args.staging.resolve(), args.layer, args.stems, args.replace, below=args.below)
