"""Bake the village's display inks from the approved dusk painting, with equal space for rare materials."""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
source = Image.open(ROOT / "docs/art-direction/concepts/bell-at-the-ford-gameplay-top-down.png").convert("RGB")
swatches = set()
# Coordinates in fractions of the painting. Sample roof, windows and brook on their own
# so that the more plentiful soil and grass cannot remove the golds and blue slates.
for rect, count in [((0, 0, 1, 1), 36), ((0, .29, .16, .66), 16),
                    ((.73, .03, 1, .31), 18), ((.74, .53, .92, .91), 12),
                    ((.46, .53, .58, .69), 16)]:
    crop = source.crop(tuple(round(n * source.size[i % 2]) for i, n in enumerate(rect)))
    values = crop.quantize(count, method=Image.Quantize.MEDIANCUT).getpalette()
    swatches.update(tuple(values[i:i+3]) for i in range(0, count*3, 3))
# Flare cores and the smith's coals occupy only a handful of pixels in the painting.
swatches.update([(255, 237, 173), (253, 205, 110), (232, 158, 77), (178, 96, 52),
                 (112, 48, 43), (89, 40, 52), (27, 24, 34), (19, 23, 34)])
colors = np.array(sorted(swatches), dtype="float32") / 255


def perceptual(rgb):
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb+.055)/1.055)**2.4)
    cones = np.cbrt(linear @ np.array([[.412222,.211903,.088302], [.536333,.680700,.281719],
                                        [.051446,.107397,.629979]]))
    return cones @ np.array([[.210454,1.977998,.025904], [.793618,-2.428592,.782772],
                             [-.004072,.450594,-.808676]])


# Unity texture coordinates start at bottom left. Each horizontal row has one tile per blue level.
row, col = np.mgrid[:32,:1024]
cube = np.stack([col % 32, 31-row, col//32], axis=-1).reshape(-1,3)/31
distance = perceptual(cube)[:,None,:] - perceptual(colors)[None,:,:]
indices = (distance**2).sum(axis=2).argmin(axis=1)
texture = np.uint8(np.rint(colors[indices].reshape(32,1024,3)*255))
Image.fromarray(texture).save(ROOT / "Agents Arena/Assets/FordOrbit/Resources/FordOrbit/DuskPigments.png")
