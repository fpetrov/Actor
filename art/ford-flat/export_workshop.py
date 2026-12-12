"""Export the nine actual, textured Ford maquettes as one inspectable glTF scene.

This captures the construction faces called by the art workshop, before the native
silhouette pass and final pixel retouch. No game asset reads the result.
"""
import argparse
from dataclasses import dataclass
from io import BytesIO
import json
import math
from pathlib import Path
import struct
from unittest.mock import patch

import numpy as np
from PIL import Image

import building_art as timber
import special_buildings as landmarks


DEFAULT = Path(__file__).resolve().parent/'models/Ford-Buildings.glb'
SCENE_NAME = 'Vigil – building maquettes'
NAMES = ('Bakehouse','HerbCottage','Granary','Watermill','Belfry','Shrine','Carpentry','FerryHouse','OilHouse')
PPU = 32


@dataclass
class Surface:
    vertices: np.ndarray
    uv: np.ndarray
    texture: np.ndarray
    tint: float
    number: int
    native_face: bool


class RecordTimber(timber.Plate):
    def __init__(self,*args):
        super().__init__(*args)
        self.surfaces=[]

    def face(self,verts,tex,uv,shade=1):
        native=np.array(verts,dtype=float)
        native[:,0]-=self.w//2
        self.surfaces.append(Surface(native,np.array(uv),np.asarray(tex),shade,len(self.surfaces)+1,self.facade_ink))
        # Keep the workshop's own depth and face-visibility record for matching
        # each front pigment to the surface that actually carries it.
        super().face(verts,tex,uv,shade)


class RecordLandmark(landmarks.Studio):
    def __init__(self,*args):
        super().__init__(*args)
        self.surfaces=[]

    def face(self,xyz,tex,uv=None,light=1):
        if uv is None:
            w,h=tex.size
            uv=[(0,0),(w,0),(w,h),(0,h)]
        native=np.array(xyz,dtype=float)
        native[:,2]=self.z_origin+native[:,2]*self.z_scale
        normal=np.cross(native[1]-native[0],native[2]-native[0])
        native_face=abs(normal[1]-normal[2])>=.42*np.linalg.norm(normal)
        self.surfaces.append(Surface(native,np.array(uv),np.asarray(tex),light,len(self.surfaces)+1,native_face))
        super().face(xyz,tex,uv,light)


def photograph(name):
    original=timber.original(name,0)
    w,h=original.size
    if name in timber.PROFILES:
        with patch.object(timber,'Plate',RecordTimber):
            assembly=timber.render(name,original,0,register=False,get_model=True)
        mask=assembly.faces
        scale=1
    else:
        assembly=RecordLandmark(original,0)
        landmarks.build(assembly,name,original,0)
        mask=assembly.face_names
        scale=assembly.scale
    left,top=(w-w//2)*scale,(h+1)//2*scale
    return assembly.surfaces, np.asarray(original), mask[top:top+h*scale,left:left+w*scale],scale


def bake_triangle(points,uv,material,front,faces,scale):
    # Unwrap each real triangle in its own plane. This accommodates plank ends,
    # irregular roof facets and light-sensitive cloth cut-outs under one UV set.
    order=np.argsort([np.linalg.norm(points[(i+1)%3]-points[i]) for i in range(3)])
    edge=int(order[-1]); along=points[(edge+1)%3]-points[edge]
    if np.linalg.norm(along)<1.e-7:
        return None
    along/=np.linalg.norm(along)
    normal=np.cross(points[1]-points[0],points[2]-points[0])
    nl=np.linalg.norm(normal)
    if nl<1.e-7:
        return None
    across=np.cross(normal/nl,along)
    local=np.stack([points@along,points@across],axis=1)*1.5
    local-=local.min(axis=0)
    # Extra edge texels contain real pigment; nearest filtering cannot leak ink
    # from a neighbouring island into the pixel-art rendering.
    local+=2
    size=np.ceil(local.max(axis=0)).astype(int)+2
    a,b,c=local
    inv=np.linalg.inv(np.column_stack((b-a,c-a)))
    yy,xx=np.mgrid[:size[1],:size[0]]
    st=(np.stack([xx+.5,yy+.5],axis=-1)-a)@inv.T
    u,v=st[:,:,0,None],st[:,:,1,None]
    samples=uv[0]+u*(uv[1]-uv[0])+v*(uv[2]-uv[0])
    original=material.texture
    ix=np.clip(np.floor(samples[:,:,0]).astype(int),0,original.shape[1]-1)
    iy=np.clip(np.floor(samples[:,:,1]).astype(int),0,original.shape[0]-1)
    tex=original[iy,ix].copy()
    tex[:,:,:3]=np.clip(np.rint(tex[:,:,:3]*material.tint),0,255).astype('u1')
    xyz=points[0]+u*(points[1]-points[0])+v*(points[2]-points[0])
    h,w=front.shape[:2]
    px=w//2+xyz[:,:,0];py=h-xyz[:,:,1]-xyz[:,:,2]
    gx=np.clip(np.floor(px*scale).astype(int),0,faces.shape[1]-1)
    gy=np.clip(np.floor(py*scale).astype(int),0,faces.shape[0]-1)
    belongs=(faces[gy,gx]==material.number)&(px>=0)&(px<w)&(py>=0)&(py<h)&(tex[:,:,3]>0)
    pigments=front[np.clip(py.astype(int),0,h-1),np.clip(px.astype(int),0,w-1)]
    belongs &= (pigments[:,:,3]>0) & material.native_face
    tex[belongs]=pigments[belongs]
    return local, Image.fromarray(tex)


def flatten(name):
    surfaces,source,visible,scale=photograph(name)
    triangles=[]
    for face in surfaces:
        for k in range(1,len(face.vertices)-1):
            indices=[0,k,k+1]
            pt=face.vertices[indices]
            tile=bake_triangle(pt,face.uv[indices],face,source,visible,scale)
            if tile is None:
                continue
            local,art=tile
            triangles.append((pt,local,art))

    area=sum(img.width*img.height for _,_,img in triangles)
    width=max(1<<math.ceil(math.log2(math.sqrt(area)*1.10)),max(img.width for _,_,img in triangles))
    width=max(128,width)
    offsets=[None]*len(triangles)
    x=y=row_height=0
    for ix in sorted(range(len(triangles)),key=lambda i:-triangles[i][2].height):
        img=triangles[ix][2]
        if x+img.width>width:
            x=0;y+=row_height;row_height=0
        offsets[ix]=x,y
        x+=img.width
        row_height=max(row_height,img.height)
    height=1<<math.ceil(math.log2(y+row_height))
    atlas=Image.new('RGBA',(width,height))
    positions=[];texcoords=[];normals=[]
    for (points,local,art),xy in zip(triangles,offsets):
        atlas.paste(art,xy)
        # glTF +Y is up, +Z points toward the front porch. Ground scale matches
        # Unity (32 native pixels per metre); no camera transform is baked in.
        world=points.copy()/PPU
        world[:,2]*=-1
        n=np.cross(world[1]-world[0],world[2]-world[0]);n/=np.linalg.norm(n)
        normals.extend([n]*3);positions.extend(world);texcoords.extend((xy+local)/atlas.size)
    return (np.array(positions,dtype='<f4'),np.array(normals,dtype='<f4'),np.array(texcoords,dtype='<f4'),
            atlas,tuple(source.shape[:2][::-1]))


class Glb:
    def __init__(self):
        self.binary=bytearray()
        self.data={
            'asset':{'version':'2.0','generator':'Ford native-pixel workshop'},
            'extensionsUsed':['KHR_materials_unlit'],
            'scene':0,'scenes':[{'name':SCENE_NAME,'nodes':[]}],
            'meshes':[],'nodes':[],'bufferViews':[],'accessors':[],'materials':[],
            'samplers':[{'minFilter':9728,'magFilter':9728,'wrapS':33071,'wrapT':33071}],
            'textures':[],'images':[],
            'extras':{'nativePixelsPerMetre':32,'purpose':'Offline painted construction maquettes, pose 0 before cel edge retouch',
                      'gameProjection':'native screen x=x*cos+z*sin; native screen y=x*sin-z*cos-height, positive z toward rear'}
        }

    def record(self,category,entry):
        i=len(self.data[category]);self.data[category].append(entry);return i

    def view(self,blob,target=None):
        self.binary.extend(bytes((-len(self.binary))%4))
        offset=len(self.binary);self.binary.extend(blob)
        info={'buffer':0,'byteOffset':offset,'byteLength':len(blob)}
        if target:
            info['target']=target
        return self.record('bufferViews',info)

    def floats(self,values,bounds=False):
        view=self.view(values.tobytes(),34962)
        size=values.shape[1]
        item={'bufferView':view,'componentType':5126,'count':values.shape[0],'type':'VEC'+str(size)}
        if bounds:
            item.update(min=values.min(axis=0).tolist(),max=values.max(axis=0).tolist())
        return self.record('accessors',item)

    def building(self,name,ix):
        points,normals,uvs,pixels,source=flatten(name)
        stream=BytesIO();pixels.save(stream,'PNG',optimize=True)
        image=self.record('images',{'name':name+' pigments','bufferView':self.view(stream.getvalue()),'mimeType':'image/png'})
        tex=self.record('textures',{'source':image,'sampler':0})
        material=self.record('materials',{'name':name+' painted wood and stone','doubleSided':True,
            'alphaMode':'MASK','alphaCutoff':.5,'extensions':{'KHR_materials_unlit':{}},
            'pbrMetallicRoughness':{'baseColorTexture':{'index':tex},'metallicFactor':0.,'roughnessFactor':1.}})
        attributes={'POSITION':self.floats(points,True),'NORMAL':self.floats(normals),'TEXCOORD_0':self.floats(uvs)}
        mesh=self.record('meshes',{'name':name,'primitives':[{'attributes':attributes,'material':material,'mode':4}]})
        node=self.record('nodes',{'name':name,'mesh':mesh,'translation':[(ix%3-1)*5.5,0,(1-ix//3)*5.5],
            'extras':{'source':name+'.aseprite','sourceSize':list(source),'sourceFrame':0,'units':'metres'}})
        self.data['scenes'][0]['nodes'].append(node)

    def write(self,path):
        self.data['buffers']=[{'byteLength':len(self.binary)}]
        info=json.dumps(self.data,ensure_ascii=False,separators=(',',':')).encode('utf8')
        info+=b' '*((-len(info))%4)
        binary=self.binary+bytes((-len(self.binary))%4)
        size=12+8+len(info)+8+len(binary)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('wb') as out:
            out.write(struct.pack('<4sII',b'glTF',2,size))
            out.write(struct.pack('<I4s',len(info),b'JSON'));out.write(info)
            out.write(struct.pack('<I4s',len(binary),b'BIN\x00'));out.write(binary)


def verify(path):
    raw=path.read_bytes()
    magic,ver,n=struct.unpack_from('<4sII',raw)
    assert magic==b'glTF' and ver==2 and n==len(raw)
    length,kind=struct.unpack_from('<I4s',raw,12)
    assert kind==b'JSON' and length%4==0
    gltf=json.loads(raw[20:20+length]);start=20+length
    assert gltf['scenes'][gltf['scene']]['name']==SCENE_NAME
    blen,kind=struct.unpack_from('<I4s',raw,start)
    assert kind==b'BIN\x00' and blen%4==0
    buf=raw[start+8:]
    assert len(buf)==blen and 0<=blen-gltf['buffers'][0]['byteLength']<=3
    def read_view(index):
        entry=gltf['bufferViews'][index];offset=entry['byteOffset'];end=offset+entry['byteLength']
        assert offset%4==0 and 0<=offset<end<=len(buf)
        return buf[offset:end]
    def array(index):
        entry=gltf['accessors'][index];n=int(entry['type'][3:]);ret=np.frombuffer(read_view(entry['bufferView']),dtype='<f4').reshape(-1,n)
        assert len(ret)==entry['count'] and np.isfinite(ret).all()
        return ret
    count=0
    assert [n['name'] for n in gltf['nodes']]==list(NAMES)
    for node in gltf['nodes']:
        prim=gltf['meshes'][node['mesh']]['primitives'][0];att=prim['attributes']
        xyz=array(att['POSITION']);normal=array(att['NORMAL']);uv=array(att['TEXCOORD_0'])
        assert np.allclose(np.linalg.norm(normal,axis=1),1,atol=1.e-4)
        assert len(xyz)==len(uv)==len(normal) and len(xyz)%3==0 and uv.min()>=0 and uv.max()<=1
        tris=xyz.reshape(-1,3,3)
        assert np.linalg.norm(np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0]),axis=1).min()>1e-10
        material=gltf['materials'][prim['material']];ti=material['pbrMetallicRoughness']['baseColorTexture']['index']
        img=gltf['images'][gltf['textures'][ti]['source']]
        with Image.open(BytesIO(read_view(img['bufferView']))) as native:
            native.verify()
        count+=len(tris)
    return count


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,nargs='?',default=DEFAULT)
    args=parser.parse_args();file=Glb()
    for i,name in enumerate(NAMES):
        file.building(name,i)
    file.write(args.output);print(f'{args.output}: {len(NAMES)} textured maquettes, {verify(args.output)} triangles')
