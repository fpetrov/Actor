"""Encode the live Q/E orbit captured by FordOrbitVerification -fordOrbitTour."""
import argparse
import csv
from pathlib import Path
import subprocess

from PIL import Image


def encode(folder, output):
    with (folder / "frames.tsv").open(encoding="utf-8", newline="") as f:
        bearings = list(csv.DictReader(f, delimiter="\t"))
    if len(bearings) < 65:
        raise ValueError("The camera sweep is incomplete")
    move = sum((float(b["yaw"])-float(a["yaw"])+180) % 360-180 for a, b in zip(bearings,bearings[1:]))
    if abs(move-360) > .02:
        raise ValueError(f"Recorded only {move:.3f} degrees")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix.lower() == ".mp4":
        if [int(row["frame"]) for row in bearings] != list(range(len(bearings))):
            raise ValueError("Missing frame in the recorded orbit")
        # Keep the actual timing and display resolution of the running scene.
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-framerate", "30",
            "-i", str(folder / "%03d.png"), "-frames:v", str(len(bearings)),
            "-c:v", "libx264", "-preset", "medium", "-crf", "14",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)
        ], check=True)
        print(f"{output}: {len(bearings)} game frames at 30 fps, {move:.1f} degrees")
        return
    if output.suffix.lower() != ".gif":
        raise ValueError("Choose an .mp4 or .gif output")
    # Preserve every frame at speed. During the tail of the easing and the short
    # rests, nearly identical frames can share a longer exposure.
    selected = [0]
    for i in range(1, len(bearings)):
        prior = selected[-1]
        step = abs((float(bearings[i]["yaw"])-float(bearings[prior]["yaw"])+180) % 360-180)
        if step >= .5 or i-prior >= 4 or i == len(bearings)-1:
            selected.append(i)
    frames = [folder / f"{int(bearings[i]['frame']):03d}.png" for i in selected]
    # One palette across all headings keeps surfaces from changing colour between frames.
    palette_source = Image.new("RGB",(160*4,90*4))
    for i in range(16):
        with Image.open(frames[round(i*(len(frames)-1)/15)]) as im:
            palette_source.paste(im.convert('RGB').resize((160,90),Image.Resampling.BOX),((i%4)*160,(i//4)*90))
    palette = palette_source.quantize(colors=192,method=Image.Quantize.MEDIANCUT)
    images = []
    for src in frames:
        with Image.open(src) as im:
            painted = im.convert("RGB")
            images.append(painted.quantize(palette=palette,dither=Image.Dither.NONE))
    # GIF stores time in centiseconds. Alternating 30/30/40 ms keeps 30 fps timing exact.
    times = [10*(round(end*100/30)-round(start*100/30))
             for start,end in zip(selected, selected[1:]+[len(bearings)])]
    images[0].save(output,save_all=True,append_images=images[1:],duration=times,loop=0,optimize=False)
    print(f"{output}: {len(frames)} frames, {sum(times)/1000:.2f} s, {move:.1f} degrees")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args=parser.parse_args()
    encode(args.frames,args.output)
