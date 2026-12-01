"""Prepare a visual review from the live spatial audit's actual gameplay captures."""
import argparse
import json
import csv
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont


def font(size):
    for name in ('Arial.ttf','DejaVuSans.ttf','/System/Library/Fonts/Supplemental/Arial.ttf'):
        try:return ImageFont.truetype(name,size)
        except OSError:pass
    return ImageFont.load_default()


def examples(before,after,output):
    # Identical angles and scale. The focal area follows the object after relocation.
    rows=[('Колесо мельницы, 270°','Watermill-route',12,(155,137,315,281),(155,137,315,281)),
          ('Ограда у колодца, 315°','Well-2',14,(157,28,317,172),(102,42,262,186))]
    image=Image.new('RGB',(922,604),'#2b272c');pen=ImageDraw.Draw(image)
    for i,(caption,site,view,a,b) in enumerate(rows):
        x=10+460*i;pen.text((x+6,7),caption,font=font(21),fill='#e8d4b6')
        for j,(origin,box) in enumerate([(before,a),(after,b)]):
            raw=Image.open(origin/'walk'/site/f'{view:02}.png');shot=raw.crop(box)
            w,h=300,270;shot=shot.resize((w,h),Image.Resampling.NEAREST)
            y=39+j*282;image.paste(shot,(x+83,y));pen.text((x+6,y+5),('Было','Стало')[j],font=font(16),fill='#e8d4b6')
    image.save(output/'mill-and-well.png')


def sweep(after,output):
    files=list(sorted((after/'inspection').glob('*-1.png')))
    if not files:return
    for start in range(0,len(files),10):
        image=Image.new('RGB',(1044,678),'#2b272c');pen=ImageDraw.Draw(image)
        for i,f in enumerate(files[start:start+10]):
            x,y=i%2*522,i//2*136
            for a in (0,1):
                tile=Image.open(f.with_name(f.stem[:-1]+str(a)+'.png'));tile.thumbnail((220,117),Image.Resampling.NEAREST);image.paste(tile,(x+44+a*232,y+10))
            pen.text((x+4,y+11),f.stem.split('-')[0],font=font(13),fill='#f1dfc8')
        image.save(output/f'checkpoints-{start+1:02}-{min(start+10,len(files)):02}.png')


def report(before,after,output):
    if not (after/'target-visibility.tsv').exists():return
    report={}
    for label,folder in [('before',before),('final',after)]:
        records=json.loads((folder/'map-depth.json').read_text())
        pairs=[pair for record in records for pair in record['pairs']]
        common=[pair for record in records if abs(record['yaw']/22.5-round(record['yaw']/22.5))<.001 for pair in record['pairs']]
        report[label]={'headings':[round(r['yaw'],3) for r in records],'comparablePairViews':len(pairs),
                       'comparablePixels':sum(p['examined'] for p in pairs),'wrongPixels':sum(p['incorrect'] for p in pairs),
                       'billboardPixels':sum(p['examined'] for p in pairs if p['billboard']),
                       'sixteenRegularHeadings':{'comparablePixels':sum(p['examined'] for p in common),'wrongPixels':sum(p['incorrect'] for p in common)}}
    visits=list(csv.DictReader((after/'walk.tsv').open(),delimiter='\t'))
    target_rows=[row.split('\t') for row in (after/'target-visibility.tsv').read_text().splitlines()]
    report['walk']={'locations':len(set(row['site'] for row in visits)),'photos':len(visits),
                    'checkpoints':len({p.stem.split('-')[0] for p in (after/'inspection').glob('*.png')}),
                    'checkpointPhotos':len(list((after/'inspection').glob('*.png'))),
                    'confirmedTargetPoints':len(target_rows),
                    'eachSeenInAtLeastTwoCaptures':all(int(row[3])>=2 for row in target_rows),
                    'eachSeenWhileTurned':all(int(row[4])==1 for row in target_rows)}
    (output/'spatial-results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('before',type=Path);ap.add_argument('after',type=Path);ap.add_argument('output',type=Path)
    args=ap.parse_args();args.output.mkdir(exist_ok=True,parents=True)
    examples(args.before,args.after,args.output);sweep(args.after,args.output);report(args.before,args.after,args.output)
