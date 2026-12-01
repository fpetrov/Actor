"""Make review sheets from the actual Play Mode camera, at one scale per object."""
import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HOUSES={'Bakehouse','Belfry','Carpentry','FerryHouse','Granary','HerbCottage','OilHouse','Shrine','Watermill'}
NAMES={'Bakehouse':'Пекарня','Belfry':'Колокольня','Carpentry':'Столярная мастерская','FerryHouse':'Дом перевозчика',
       'Granary':'Амбар','HerbCottage':'Дом травницы','OilHouse':'Маслобойня','Shrine':'Часовня','Watermill':'Мельница',
       'BarleySheaf':'Снопы','Boulder':'Валуны','Cart':'Телега','FallenTrunk':'Упавший ствол','Fence':'Ограда',
       'Footbridge':'Пешеходный мост','GraveMarker':'Надгробие','LampPost':'Фонарь','RepairBridge':'Ремонтируемый мост',
       'Rowboat':'Лодка','Sawhorse':'Козлы','Supplies':'Припасы','Well':'Колодец','Woodpile':'Поленница'}


def ui_font(size):
    for font in ('Arial.ttf','DejaVuSans.ttf','/System/Library/Fonts/Supplemental/Arial.ttf'):
        try:
            return ImageFont.truetype(font,size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def read(path):
    image=Image.open(path).convert('RGB')
    a=np.asarray(image,dtype='i2')
    difference=np.abs(a-a[0,0]).sum(axis=2)
    y,x=np.where(difference>15)
    image.putalpha(Image.fromarray(((difference>2)*255).astype("u1")))
    return image.crop((x.min(),y.min(),x.max()+1,y.max()+1))


def plates(directory, output):
    font=ui_font(16)
    small=ui_font(14)
    for group,known in [('houses',HOUSES),('props',set(NAMES)-HOUSES)]:
        names=sorted(known)
        width,row_h,label,cell=1580,154,160,176
        canvas=Image.new('RGB',(width,42+len(names)*row_h),(43,38,45))
        pen=ImageDraw.Draw(canvas)
        for i in range(8):
            pen.text((label+cell*(i+.5),21),str(i*45)+'°',anchor='mm',font=small,fill='#efddc5')
        for row,name in enumerate(names):
            y=42+row*row_h
            pen.text((10,y+row_h//2),NAMES[name],anchor='lm',font=font,fill='#efddc5')
            sprites=[read(directory/'objects'/name/f'{i*16:03}.png') for i in range(8)]
            scale=min((cell-12)/max(a.width for a in sprites),(row_h-8)/max(a.height for a in sprites),2)
            for i,a in enumerate(sprites):
                a=a.resize((int(a.width*scale),int(a.height*scale)),Image.Resampling.NEAREST)
                canvas.paste(a,(label+i*cell+(cell-a.width)//2,y+(row_h-a.height)//2),a)
            pen.line((7,y+row_h-1,width-7,y+row_h-1),fill='#473f46')
        canvas.save(output/(group+'-in-game.png'))


def comparison(before,after,output):
    font=ui_font(19)
    selected=[('HerbCottage',32),('Watermill',32),('Cart',16),('Well',48)]
    samples=[(read(before/'objects'/n/f'{k:03}.png'),read(after/'objects'/n/f'{k:03}.png')) for n,k in selected]
    w,h=1280,566
    canvas=Image.new('RGB',(w,h),'#2b262d');pen=ImageDraw.Draw(canvas)
    for i,((n,k),pair) in enumerate(zip(selected,samples)):
        pen.text((i*320+160,19),NAMES[n]+' · '+str(k*360//128)+'°',anchor='mm',fill='#efddc5',font=font)
        scale=min(285/max(a.width for a in pair),217/max(a.height for a in pair),3)
        for j,a in enumerate(pair):
            y=45+255*j
            a=a.resize((round(a.width*scale),round(a.height*scale)),Image.Resampling.NEAREST)
            canvas.paste(a,(i*320+(320-a.width)//2,y+(218-a.height)//2),a)
            pen.text((i*320+160,y+230),('Было','Сейчас')[j],anchor='mm',fill='#c8b9ad',font=font)
    canvas.save(output/'before-and-after.png')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before',type=Path)
    parser.add_argument('after',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    plates(args.after,args.output);comparison(args.before,args.after,args.output)
    with (args.output/'widths.tsv').open('w') as record:
        writer=csv.writer(record,delimiter='\t')
        writer.writerow(['object','angle','old_width_px','new_width_px','old_height_px','new_height_px'])
        for name in sorted(NAMES):
            for i in range(8):
                fig=[read(path/'objects'/name/f'{i*16:03}.png') for path in (args.before,args.after)]
                writer.writerow([name,i*45,fig[0].width,fig[1].width,fig[0].height,fig[1].height])
