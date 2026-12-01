"""Check editable Aseprite frames against the shipped pixels and registered 3D silhouettes."""
import argparse
import json
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
ART = Path(__file__).resolve().parent
CELS = ROOT / "Agents Arena/Assets/FordOrbit/Resources/FordOrbit/Cels"


def read_native_paint(path, expected_pivot):
    """Composite the flat RGBA paint layers independently of the production exporter."""
    data = path.read_bytes()
    _, magic, count, width, height, depth = struct.unpack_from("<I5H", data)
    if (magic, count, depth) != (0xA5E0, 8, 32):
        raise ValueError(f"{path.name} is not an eight-frame RGBA Aseprite drawing")
    layers, visible_paint, tags = [], set(), set()
    cels = {}
    pivot = None
    sheet = Image.new("RGBA", (width*4, height*2))
    frame_start = 128
    for i in range(count):
        frame_bytes, marker = struct.unpack_from("<IH", data, frame_start)
        if marker != 0xF1FA:
            raise ValueError(f"Invalid frame {i} in {path.name}")
        start = frame_start+16
        flat = Image.new("RGBA",(width,height))
        while start < frame_start+frame_bytes:
            size, kind = struct.unpack_from("<IH",data,start)
            if size < 6 or start+size > frame_start+frame_bytes:
                raise ValueError(f"Invalid chunk in {path.name}, frame {i}")
            body = start+6
            if kind == 0x2004:
                flags, layer_type, _, _, _, blend, opacity = struct.unpack_from("<6HB",data,body)
                if layer_type or blend:
                    raise ValueError(f"Unsupported group or blend used in {path.name}")
                layers.append((bool(flags&1), opacity))
            if kind == 0x2018:
                pos = body+10
                for _ in range(struct.unpack_from("<H",data,body)[0]):
                    first,last = struct.unpack_from("<HH",data,pos)
                    length = struct.unpack_from("<H",data,pos+17)[0]
                    name = data[pos+19:pos+19+length].decode()
                    tags.add((first,last,name))
                    pos += 19 + length
            if kind == 0x2022:
                _, flags = struct.unpack_from("<II",data,body)
                length, = struct.unpack_from("<H",data,body+12)
                if data[body+14:body+14+length] == b"Ground registration" and flags & 2:
                    key = body + 14 + length
                    px,py = struct.unpack_from("<ii",data,key+20+(16 if flags&1 else 0))
                    pivot = (px,py)
            if kind == 0x2005:
                li,x,y,cel_opacity,encoding = struct.unpack_from("<HhhBH",data,body)
                visible, layer_opacity = layers[li]
                if encoding in (0,2):
                    w,h = struct.unpack_from("<HH",data,body+16)
                    raw = data[body+20:start+size]
                    cel = Image.frombytes("RGBA",(w,h),zlib.decompress(raw) if encoding==2 else raw)
                elif encoding == 1:
                    reference, = struct.unpack_from("<H",data,body+16)
                    cel = cels[reference,li]
                else:
                    raise ValueError(f"Unsupported cel encoding {encoding} in {path.name}")
                cels[i,li] = cel
                if visible:
                    factor = layer_opacity*cel_opacity / 255**2
                    if factor < 1:
                        cel = cel.copy()
                        cel.putalpha(cel.getchannel("A").point(lambda a: round(a*factor)))
                    if cel.getbbox():
                        visible_paint.add(li)
                        flat.alpha_composite(cel,(x,y))
            start += size
        sheet.paste(flat,(i%4*width,i//4*height))
        frame_start += frame_bytes
    if len(visible_paint) < 2 or not any(not visible for visible,_ in layers):
        raise ValueError(f"{path.name} lacks editable overpaint or its hidden construction reference")
    if pivot != expected_pivot:
        raise ValueError(f"{path.name} foot in the Aseprite slice is {pivot}, imported as {expected_pivot}")
    if not all((i,i,f"{i*45:03} deg") in tags for i in range(8)):
        raise ValueError(f"{path.name} lacks angle tags")
    return sheet


def previous_shape(drawing, ppu):
    registry = json.loads((ART / "views/turntables.json").read_text())["objects"]
    ref = registry[drawing["name"].replace(" ","-")]
    w, h = drawing["width"], drawing["height"]
    factor = ref["pixelsPerUnit"]/ppu
    ox, oy = ref["pivotInEachCell"]
    transform = (factor,0,ox-factor*drawing["pivotX"],0,factor,oy-factor*drawing["pivotY"])
    sheet = Image.new("L",(w*4,h*2))
    with Image.open(ART / "views" / ref["image"]) as old:
        for i, bearing in enumerate(ref["frames"]):
            x,y,cw,ch = bearing["rect"]
            cel = old.crop((x,y,x+cw,y+ch)).getchannel("A").transform(
                (w,h),Image.Transform.AFFINE,transform,Image.Resampling.NEAREST)
            sheet.paste(cel,(i%4*w,i//4*h))
    return sheet


def validate(report, bake=None, geometry_report=None):
    drawings = json.loads((CELS / "Drawings.json").read_text())
    checked = []
    geometry = []
    stand = dict(name="Brazier stand", texture="BrazierStand", width=32, height=44, pivotX=16, pivotY=34)
    for drawing in [*drawings["views"], stand]:
        stem = drawing["texture"]
        source = ART / "cels" / (stem + ".aseprite")
        rgba = read_native_paint(source,(drawing["pivotX"],drawing["pivotY"]))
        with Image.open(CELS / (stem + ".png")) as shipped:
            runtime = shipped.convert("RGBA")
            if rgba.size != runtime.size or rgba.tobytes() != runtime.tobytes():
                raise ValueError(f"The shipped drawing differs from the visible layers in {source.name}")
        w, h = drawing["width"], drawing["height"]
        if (w*4, h*2) != rgba.size:
            raise ValueError(f"{stem} lost its registered cell dimensions")
        # Use the geometric exposure registered with this edition of the drawing.
        # The carpenter's bench, door mouldings and other solid additions legitimately
        # replace parts of a previous exposure. Artist-drawn twine and leaves can also
        # extend slightly beyond the model that supports them.
        with Image.open(CELS / (stem + "-Depth.png")) as depth:
            if depth.size != rgba.size:
                raise ValueError(f"{stem} lost the scale of its geometric reference")
            silhouette = depth.getchannel("A")
            if drawing is stand and silhouette.tobytes() != rgba.getchannel("A").tobytes():
                raise ValueError("The painted brazier and its registered geometry disagree")
            if bake:
                if (bake/(stem+"-Depth.png")).read_bytes() != (CELS/(stem+"-Depth.png")).read_bytes():
                    raise ValueError(f"The game is using an outdated depth exposure for {stem}")
                with Image.open(bake/(stem+"-Neutral.png")) as neutral:
                    if neutral.size != (rgba.width*2,rgba.height*2):
                        raise ValueError(f"Unexpected scale in the new exposure for {stem}")
                    silhouette = neutral.getchannel("A").resize(rgba.size,Image.Resampling.BOX)
            old = previous_shape(drawing, drawings["pixelsPerUnit"]) if geometry_report and drawing is not stand else None
            for i in range(8):
                left, top = i%4*w, i//4*h
                bounds = (left,top,left+w,top+h)
                reference = silhouette.crop(bounds)
                painted = rgba.crop(bounds).getchannel("A")
                model = np.asarray(reference) > 127
                ink = np.asarray(painted) > 127
                if not model.any() or not ink.any():
                    raise ValueError(f"Empty silhouette at {stem} {i*45}°")
                under = np.count_nonzero(model & (np.asarray(painted.filter(ImageFilter.MaxFilter(5))) < 128)) / model.sum()
                over = np.count_nonzero(ink & (np.asarray(reference.filter(ImageFilter.MaxFilter(5))) < 128)) / ink.sum()
                if max(under, over) > .08:
                    raise ValueError(f"{stem} {i*45}°: silhouette misplaced (lost {under:.1%}, added {over:.1%})")
                checked.append(dict(landmark=stem, bearing=i*45, originalPixels=int(model.sum()),
                                    paintedPixels=int(ink.sum()), missingBeyond2px=round(under,5),
                                    addedBeyond2px=round(over,5)))
                if old is not None:
                    before = old.crop(bounds)
                    added = model & (np.asarray(before.filter(ImageFilter.MaxFilter(5))) < 128)
                    lost = (np.asarray(before) > 127) & (np.asarray(reference.filter(ImageFilter.MaxFilter(5))) < 128)
                    geometry.append(dict(landmark=stem,bearing=i*45,
                                         addedGeometryPixels=int(added.sum()),removedGeometryPixels=int(lost.sum())))
    if len(checked) != 72:
        raise ValueError(f"Checked {len(checked)} of 72 drawings")
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(checked, indent=2)+"\n")
    if geometry_report:
        geometry_report.parent.mkdir(parents=True,exist_ok=True)
        geometry_report.write_text(json.dumps(geometry, indent=2)+"\n")
    print(f"{len(checked)} Aseprite frames round-trip exactly. Maximum silhouette loss outside the two-pixel margin: "
          f"{max(row['missingBeyond2px'] for row in checked):.1%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--bake", type=Path, help="Match the latest neutral Unity exposure and its depth register.")
    parser.add_argument("--geometry-report", type=Path, help="Report solid additions/removals since the original turntable.")
    args = parser.parse_args()
    validate(args.report, args.bake, args.geometry_report)
