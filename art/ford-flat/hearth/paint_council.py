"""Paint the council fire and scaffold in registered map coordinates at native Ford scale."""
import math
from pathlib import Path
import sys
import uuid

import numpy as np
from PIL import Image, ImageDraw

ART = Path(__file__).resolve().parents[1]
ROOT = ART.parents[1]
sys.path.insert(0, str(ART))
import source_art

OUT = ROOT / 'Agents Arena/Assets/FordFlat/Resources/FordFlat/Council'
OUT.mkdir(exist_ok=True)
TAU = math.tau
DIRECTIONS = 128
PALETTES = {
    'timber': ['302529', '4a3535', '63453e', '785545', '916c57', 'ad8363'],
    'end': ['39282c', '533b36', '77553f', '916c50', 'b28862', 'c8a37c'],
    'stone': ['302d39', '45404b', '5d5661', '77717a', '918487', 'ae9c95'],
    'ash': ['302935', '423842', '4c414b','5e5055','6c5d61','7a6b6a'],
    'coal': ['2c232c','39282d','4f3336','78443a','ad5a39','c37747'],
    'iron': ['292630','37323b','4c4249','65565a','827274','a08b85'],
    'rope': ['462f31','594135','795a44','977551','ae8b61','c6a578'],
}
PIGMENTS={name:np.array([tuple(bytes.fromhex(v)) for v in values],dtype='u1') for name,values in PALETTES.items()}


class Painting:
    def __init__(self): self.faces=[]

    def face(self, points, material, seed=0):
        points=np.asarray(points,float)
        normal=np.cross(points[1]-points[0],points[2]-points[0])
        normal=normal/np.linalg.norm(normal)
        self.faces.append((points,normal,material,seed))

    def stick(self, start, stop, breadth, thickness, material='timber', seed=0, sides=4):
        a,b=np.array(start,float),np.array(stop,float)
        axis=(b-a)/np.linalg.norm(b-a)
        v=np.cross(axis,[0,0,1] if abs(axis[2])<.8 else [0,1,0]);v/=np.linalg.norm(v)
        w=np.cross(axis,v)
        if sides==4:
            profile=[(-1,-1),(1,-1),(1,1),(-1,1)]
        else:
            profile=[(math.cos(TAU*i/sides),math.sin(TAU*i/sides)) for i in range(sides)]
        delta=[v*x*breadth/2+w*y*thickness/2 for x,y in profile]
        for i,d in enumerate(delta):
            e=delta[(i+1)%len(delta)]
            self.face([a+d,a+e,b+e,b+d],material,seed)
        cap='end' if material=='timber' else material
        self.face([a+d for d in reversed(delta)],cap,seed)
        self.face([b+d for d in delta],cap,seed)

    def stone(self,x,y,rx,ry,h,seed,material='stone'):
        rng=np.random.default_rng(seed);count=7
        ang=rng.uniform(0,TAU)+np.arange(count)*TAU/count
        base=np.stack((x+rx*np.cos(ang),y+ry*np.sin(ang),np.zeros(count)),1)
        ring=base.copy();ring[:,:2]+=(rng.random((count,2))-.5)*1.4
        ring[:,2]=h*rng.uniform(.34,.63,count)
        crown=base.copy();crown[:,:2]=[x,y]+(base[:,:2]-[x,y])*.64+[.3,-.3];crown[:,2]=h
        for i in range(count):
            j=(i+1)%count
            self.face([base[i],base[j],ring[j],ring[i]],material,seed)
            self.face([ring[i],ring[j],crown[j],crown[i]],material,seed)
        self.face(crown,material,seed)

    def render(self, frame, size, pivot):
        angle=TAU*frame/DIRECTIONS;c,s=math.cos(angle),math.sin(angle)
        width,height=size
        pixels=np.zeros((height,width,4),dtype='u1')
        depth=np.full((height,width),-1e6)
        for verts,n,material,seed in self.faces:
            screen=np.stack((verts[:,0]*c-verts[:,1]*s+pivot[0],verts[:,0]*s+verts[:,1]*c-verts[:,2]+pivot[1]),1)
            # The world pigment and incident daylight stay on the board at every azimuth.
            light=np.dot(n,[-.40,-.44,.79]); base=2.25+1.75*light+(.2*math.sin(seed*4))
            for k in range(1,len(verts)-1):
                idx=[0,k,k+1];a,b,d=screen[idx];u=b-a;v=d-a;det=u[0]*v[1]-v[0]*u[1]
                if abs(det)<.0001: continue
                x0=max(0,int(np.floor(min(a[0],b[0],d[0]))));x1=min(width,int(np.ceil(max(a[0],b[0],d[0]))))
                y0=max(0,int(np.floor(min(a[1],b[1],d[1]))));y1=min(height,int(np.ceil(max(a[1],b[1],d[1]))))
                if x0>=x1 or y0>=y1: continue
                yy,xx=np.mgrid[y0:y1,x0:x1];dx=xx+.5-a[0];dy=yy+.5-a[1]
                t=(dx*v[1]-dy*v[0])/det;q=(u[0]*dy-u[1]*dx)/det
                xyz=verts[0]+t[:,:,None]*(verts[k]-verts[0])+q[:,:,None]*(verts[k+1]-verts[0])
                x,y,z=xyz.transpose(2,0,1)
                zbuf=z+(.00001*k)
                sub=depth[y0:y1,x0:x1]
                use=(t>=-.000001)&(q>=-.000001)&(t+q<=1.000001)&(sub<=zbuf)
                if not np.any(use):continue
                # Break the lower edges of beams into broad, hand-painted grain clusters.
                grain=np.sin(.31*x+.26*y+.15*z+seed)
                if material=='timber':
                    cross=y*.9+z*1.25 if abs(n[2])>.65 else (x if abs(n[0])<.6 and z.max()>14 else z)
                    shade=np.sin(cross*2.07+grain*.83+seed)*.65 + grain*.24
                    if abs(n[2])>.6: shade+=np.where(np.cos(x*.28+y*1.8)>.87,-.58,0)
                elif material=='end': shade=.75*np.sin(np.hypot(x+seed%4,y+z)*2.6)+grain*.28
                elif material=='rope': shade=.8*np.sin((x+y+z)*2.6)
                else: shade=np.sin(x*.76+y*.52+seed)*np.cos(z*.84+y*.74)*.59+grain*.42
                tone=np.clip(np.rint(base+shade),0,5).astype('u1')
                target=pixels[y0:y1,x0:x1];target[use,:3]=PIGMENTS[material][tone[use]]
                target[use,3]=255;sub[use]=zbuf[use]
        return Image.fromarray(pixels)


def hearth():
    m=Painting(); rng=np.random.default_rng(719)
    m.stone(0,0,22,17,1.5,4,'ash')
    for i in range(15):
        a=i*TAU/15
        m.stone(20*math.cos(a),15.3*math.sin(a),rng.uniform(3.7,5.6),rng.uniform(3.1,4.2),rng.uniform(3,6.3),110+i)
    for i,(a,b,h) in enumerate([((-12,-5),(11,7),5),((-9,8),(12,-7),7),((-12,4),(8,-5),9),((-3,-10),(6,8),6)]):
        m.stick((*a,h),(*b,h+1),5,5,'coal' if i%2==0 else 'timber',15+i,7)
    for i in range(14):
        m.stone(rng.uniform(-10,10),rng.uniform(-7,7),rng.uniform(.9,2),1.5,1.5,180+i,'coal')
    return m


def deck():
    m=Painting()
    for x in [-12,12]:
        m.stick((x,-8,2),(x,8,2),4,3,'timber',12)
    for i in range(5):
        y=-8+4*i
        m.stick((-17,y,4.2),(17-.5*(i%2),y,4.2),3.8,3,'timber',25+i)
    return m


def post():
    m=Painting()
    m.stone(0,0,4,3.4,3.7,29)
    m.stick((0,0,3),(0,0,53),4.6,4.1,'timber',13)
    for side in [-1,1]:
        m.stick((0,side*6,4),(0,side*1.4,15),2.2,2.6,'timber',15+side)
    m.stick((0,0,6),(0,0,8),5.1,4.8,'iron',6)
    m.stick((0,0,47),(0,0,49),5,4.8,'iron',10)
    # Short dowel seen in silhouette on the side facing the aisle.
    m.stick((0,-2.4,45),(0,2.9,45),1.65,1.65,'end',7,6)
    return m


def lintel():
    m=Painting()
    m.stick((-18,0,52),(18,0,52),5.3,5.3,'timber',34)
    for sign in [-1,1]:
        m.stick((15*sign,0,40),(6*sign,0,50),2.5,2.8,'timber',4)
    for x in [-13,0,13]:
        m.stick((x-1.2,0,52),(x+1.2,0,52),5.8,5.7,'rope',35+x)
    m.stick((0,0,50),(0,0,42),1.5,1.5,'rope',3,6)
    return m


def lever(step):
    m=Painting()
    m.stick((0,-1,5),(0,-1,10),3.2,4.3,'iron',3)
    a=math.radians(-36+step*13)
    end=(0,math.sin(a)*8,10+math.cos(a)*8)
    m.stick((0,-1,10),end,1.75,1.75,'iron',4)
    m.stick((0,end[1]-.3,end[2]-.5),(0,end[1]+.7,end[2]+1.1),2.8,2.8,'timber',8,6)
    return m


def flame(frame):
    # Four independent wakes pull off the logs; their outer curves, cores and sparks
    # share the twelve-pose cadence used by the village torch light.
    im=Image.new('RGBA',(60,66));d=ImageDraw.Draw(im);t=frame*TAU/12;floor=49
    def tongue(base,height,width,phase,col):
        sway=math.sin(t+phase)*2.2
        h=height*(.9+.11*math.sin(t+phase)+.055*math.sin(2*t-phase))
        sides=[]
        for i in range(8):
            p=i/7
            x=base+sway*p+math.sin(phase+4*p+t)*p*3.4
            root=math.sin(phase*2)*1.8-abs(base-30)*.20
            y=floor+root-h*p
            r=width*(1-p)**.73*(.83+.15*math.sin(6*p+phase+t))
            sides.append((x,y,r))
        poly=[(round(x-r),round(y)) for x,y,r in sides]+[(round(x+r),round(y)) for x,y,r in reversed(sides)]
        # Round the foot of every flame into the coals. A common horizontal
        # baseline across the five tongues reads as the edge of a paper cutout.
        x,y,r=sides[0]
        poly += [(round(x+r*.48),round(y+1)),(round(x),round(y+2)),(round(x-r*.7),round(y+1))]
        d.polygon(poly,fill=col)
    for phase,base,h,w in [(1,21,27,7),(4,35,24,8),(0,29,39,8),(3,39,19,6),(5,26,25,6)]:
        tongue(base,h,w,phase,'#af4934')
        tongue(base,h*.80,w*.83,phase+.14,'#de713f')
        tongue(base-.3,h*.53,w*.70,phase+.30,'#f39f4b')
        tongue(base-1,h*.27,w*.43,phase+.42,'#ffce73')
    for n in range(3):
        rise=(frame/12+n*.34)%1
        x=round(34+rise*8+math.sin(t+2*n)*2); y=round(23-rise*18)
        if .16<rise<.85:
            d.line([(x-2,y+1),(x,y),(x+2,y),(x+3,y-1)],fill=(116,100,107,95))
    for n in range(8):
        p=(frame/12+n*.317)%1; y=floor-8-int(37*p)
        x=int(21+n*2.4+5*p+math.sin(5*p+2*n)*1.8)
        if p<.80:
            d.line((x,y,x,y+int(p<.37)),fill='#ffc370' if p<.4 else '#d7845a')
    for x,y,w in [(18,50,3),(25,52,4),(30,50,2),(36,51,3),(39,48,2)]:
        d.line((x-1,y+1,x+w,y),fill='#713e37',width=2)
        d.line((x,y,x+w-1,y-1),fill='#cd693f')
        if (frame+x)%6<4:d.point((x+1,y),fill='#ffb764')
    return im


def body(job, facing, bones):
    src=source_art.drawing(job,[0,10,20,30][facing])
    # Source sheets include the village ground shadow as a separate cel.
    visible=src.crop((33,8,63,45))
    data=np.array(visible)
    # Hide the soft, pinned-to-the-ground cast shadow under the original boots.
    data[32:,:][data[32:,:,3]<230]=0
    body=Image.new('RGBA',(36,44))
    ink=Image.fromarray(data)
    if not bones:
        body.alpha_composite(ink.crop((0,13,30,37)),(3,16))
        head=ink.crop((0,0,30,16))
        tilt=-9 if facing in (0,1) else 9
        head=head.rotate(tilt,resample=Image.Resampling.NEAREST,center=(15,13))
        body.alpha_composite(head,(4,6))
        # Lower the glove on the near side; keep the role's own cuff, belt and folds.
        hand=(22,22,29,29) if facing in (0,1) else (5,22,12,29)
        glove=body.crop(hand);body.paste((0,0,0,0),hand)
        body.alpha_composite(glove,(hand[0],hand[1]+2))
        # Boots together and sleeves at rest, with the shoulders slumped into the collar.
        foot=body.crop((1,32,34,40));body.paste((0,0,0,0),(1,32,34,40))
        body.alpha_composite(foot.resize((29,8),Image.Resampling.NEAREST),(4,32))
        return body
    d=ImageDraw.Draw(body)
    dark='#342d35';shadow='#776a63';bone='#b4a28e';lit='#d4bf9f'
    def joint(line):
        d.line(line,fill=dark,width=4);d.line(line,fill=bone,width=2)
    joint([(15,15),(16,24),(16,27)]);d.ellipse((12,25,21,30),fill=shadow,outline=dark)
    for k in range(3):
        y=18+k*2;d.line([(12,y),(14,y+1),(18,y+1),(20,y)],fill=bone)
    for sign in [-1,1]:
        joint([(16+sign*3,17),(16+sign*6,22),(16+sign*6,26)])
        joint([(16+sign*2,29),(16+sign*3,33),(16+sign*3,37)])
        d.line((16+sign*3,38,16+sign*5,38),fill=shadow,width=2)
    d.ellipse((11,7,22,17),fill=bone,outline=dark)
    d.line((13,9,18,8),fill=lit,width=2)
    d.rectangle((14,15,19,17),fill=shadow)
    d.line((12,14,13,15,14,15),fill=dark);d.point((20,12),fill=shadow)
    d.line((14,17,18,17),fill=bone);d.point((17,17),fill=dark)
    d.line((14,10,15,9,17,9),fill=lit);d.point((15,13),fill=lit)
    for side in (-1,1):
        d.point((16+side*3,28),fill=lit)
        d.line((16+side*3,30,16+side*3,31),fill=shadow)
        d.point((16+side*3,34),fill=lit)
        d.line((16+side*6,24,16+side*6,25),fill=shadow)
    if facing!=2:
        d.point((16,13),fill=shadow)
        for x in ((13,18) if facing==0 else (18,) if facing==1 else (13,)):d.rectangle((x,11,x+1,12),fill=dark)
    # Reuse this villager's actual cap and a small surviving strip of dyed cloth.
    cap=ink.crop((4,0,25,9)).resize((16,7),Image.Resampling.NEAREST)
    body.alpha_composite(cap,(9,4))
    cloth=ink.crop((9,16,15,23));body.alpha_composite(cloth,(9,16))
    return body


def meta(path):
    guid=uuid.uuid5(uuid.NAMESPACE_URL,'actor/council/'+path.name).hex
    if path.is_dir(): content='folderAsset: yes\nDefaultImporter:\n  externalObjects: {}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n'
    else:
        template=(OUT.parent/'Hearth/Fittings.png.meta').read_text().split('TextureImporter:',1)[1]
        content='TextureImporter:'+template
    (Path(str(path)+'.meta')).write_text(f'fileFormatVersion: 2\nguid: {guid}\n'+content)


def sheet(name,rows,columns):
    frames=list(rows);w,h=frames[0].size
    atlas=Image.new('RGBA',(w*columns,h*((len(frames)+columns-1)//columns)))
    for i,im in enumerate(frames):
        box=im.getbbox()
        assert box and box[0]>0 and box[1]>0 and box[2]<w and box[3]<h,(name,i,box)
        atlas.paste(im,(i%columns*w,i//columns*h))
    path=OUT/(name+'.png');atlas.save(path,optimize=True);meta(path)


def main():
    meta(OUT)
    for name,model,size,pivot in [
        ('EmberRing',hearth(),(62,60),(31,32)),('Planks',deck(),(48,48),(24,28)),
        ('Upright',post(),(20,66),(10,59)),('Lintel',lintel(),(52,80),(26,75)),
    ]:
        sheet(name,(model.render(i,size,pivot) for i in range(DIRECTIONS)),16)
    # Raise the pivot in the atlas rect; its world origin remains at map level.
    models=[lever(i) for i in range(7)]
    sheet('Latch',(model.render(i,(26,32),(13,25)) for model in models for i in range(DIRECTIONS)),16)
    sheet('Fire',map(flame,range(12)),6)
    source_art.ART=ROOT/'Agents Arena/Assets/Art/Ford/Actors'
    jobs=['Lamplighter','Baker','Herbalist','Miller','BellKeeper','Carpenter']
    sheet('Remembered',(body(job,f,bones) for bones in (False,True) for job in jobs for f in range(4)),8)


def audit_atlases():
    """Check every baked pose, including the seam between 357.1875° and 0°."""
    layouts=[('EmberRing',62,60,128),('Planks',48,48,128),('Upright',20,66,128),
             ('Lintel',52,80,128),('Latch',26,32,896),('Fire',60,66,12),('Remembered',36,44,48)]
    for name,w,h,count in layouts:
        pixels=np.asarray(Image.open(OUT/(name+'.png')).convert('RGBA'))
        rows,cols=pixels.shape[0]//h,pixels.shape[1]//w
        assert (rows*h,cols*w,rows*cols)==(pixels.shape[0],pixels.shape[1],count),name
        frames=pixels.reshape(rows,h,cols,w,4).transpose(0,2,1,3,4).reshape(count,h,w,4)
        mask=frames[:,:,:,3]>0
        assert np.all(mask.any(axis=(1,2))),name
        assert not (mask[:,0].any() or mask[:,-1].any() or mask[:,:,0].any() or mask[:,:,-1].any()),name
        if count%128==0:
            banks=mask.reshape(-1,128,h,w)
            adjacent=np.roll(banks,-1,axis=1)
            overlap=(banks&adjacent).sum(axis=(2,3))/(banks|adjacent).sum(axis=(2,3))
            assert overlap.min()>.70,(name,overlap.min())
        else:
            assert len({frame.tobytes() for frame in frames})==count,name
        print(f'{name}: {count} native poses verified')


if __name__=='__main__':
    if sys.argv[1:]!=['--check']:main()
    audit_atlases()
