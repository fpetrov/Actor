"""Paint the village illumination field at the same pixel scale as its ground and sprites."""
import json
from pathlib import Path

import numpy as np
from PIL import Image

MAP = Path(__file__).resolve().parents[2] / "Agents Arena/Assets/Art/Ford/Map"
# Offsets of individual windows along the facade, followed by the sill's projection,
# the width of the opening, the ray's lateral drift and the length on the ground.
WINDOWS = {
    "Bakehouse": [(-23, -9, 17, -15, 29), (32, -9, 17, 17, 32)],
    "HerbCottage": [(-32, -12, 10, -10, 25), (32, -12, 10, 11, 28)],
    "OilHouse": [(25, -10, 10, 12, 27)],
    "Watermill": [(-5, -10, 13, -13, 30)],
    "Shrine": [(-9, -7, 4, -6, 13), (10, -7, 4, 7, 14)],
    "FerryHouse": [(-19, -11, 11, -10, 24)],
}


# Rectangles around the luminous panes in native pixels, relative to each facade's foot.
PANES = {
    "Bakehouse": [(-29, -39, -15, -28), (26, -39, 38, -28)],
    "HerbCottage": [(-36, -43, -26, -30), (28, -43, 37, -30)],
    "OilHouse": [(21, -53, 34, -39)],
    "Watermill": [(-12, -46, 2, -35)],
    "Shrine": [(-12, -39, -5, -30), (6, -39, 15, -30)],
    "FerryHouse": [(-25, -46, -10, -33)],
}


def bake(layout, soil):
    h, w = soil.shape[:2]
    rng = np.random.default_rng(72)

    def grain(step):
        coarse = rng.integers(0, 256, size=(h // step + 2, w // step + 2), dtype=np.uint8)
        return np.asarray(Image.fromarray(coarse).resize((w, h), Image.Resampling.BICUBIC)).astype(np.float32) / 255 - .5

    clumps = grain(4) * .72 + grain(11) * .28
    grit = grain(1)
    light = np.zeros((h, w), np.float32)
    roughness = np.clip((soil.mean(axis=2) - 65) / 70, -.5, .65)

    # R/G identify the two strongest contributing sources. B stores the second share;
    # A identifies a light on the facade itself. All four are data, including transparent texels.
    owners = np.zeros((h, w, 4), np.uint8)
    first = np.zeros_like(light)
    second = np.zeros_like(light)
    emitters = []

    def stamp(x, y, window=None):
        index = len(emitters) + 1
        emitters.append(dict(x=x, y=y))
        reach = 72
        x0, x1 = max(0, x - reach), min(w, x + reach + 1)
        y0, y1 = max(0, y - reach), min(h, y + reach + 1)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        dx, dy = xx - x, yy - y
        sl = np.s_[y0:y1, x0:x1]
        flecks = clumps[sl]
        if window:
            width, drift, length = window
            t = dy / length
            centre = dx - t * drift
            spread = width * (.48 + .27 * np.clip(t, 0, 1))
            side = centre / spread
            # Each pane paints a quadrilateral; the mullion continues through the whole beam.
            across = np.clip(((1 - np.abs(side)) * spread + flecks * 3.6) / (1 + 1.7 * np.clip(t, 0, 1)), 0, 1)
            ends = np.clip(np.minimum(dy + 1, (length - dy + flecks * 7) / 3.5), 0, 1)
            mullion = np.clip((np.abs(centre) - .7 - .4 * t) * 1.2, 0, 1)
            crosspiece = np.clip((np.abs(dy - length * .52) - .9) * .9, 0, 1)
            beam = across * ends * (.12 + .88 * mullion * crosspiece)
            radius = np.hypot((dx - .53 * drift) / (width * 2.35), (dy - length * .49) / (length * .92))
            bounce = np.maximum(0, 1 - radius + .13 * flecks) ** 1.12
            energy = beam * (.81 - .25 * np.clip(t, 0, 1)) + bounce * .49
        else:
            radius = np.hypot((dx - 4) / 43, (dy - 2) / 27)
            energy = np.maximum(0, 1 - radius + .13 * flecks) ** 1.35 * .87
            # The upright stands to the left of its lantern.
            pole_shadow = (dx < -5) & (np.abs(dy + .24 * (dx + 7)) < (1.3 + np.maximum(0, -dx) * .065))
            energy *= np.where(pole_shadow, .28, 1)
        # Low spots and pebbles interrupt the beam in clusters on the native grid.
        occluded = np.clip((-flecks - .055 + .09 * grit[sl]) * 4, 0, 1)
        energy *= (1 - .39 * occluded) * np.clip(1 + .30 * flecks + .22 * roughness[sl] + .10 * grit[sl], .65, 1.26)
        brighter = energy > first[sl]
        runner_up = (~brighter) & (energy > second[sl])
        ids = owners[sl]
        ids[:, :, 1] = np.where(brighter, ids[:, :, 0], np.where(runner_up, index, ids[:, :, 1]))
        ids[:, :, 0][brighter] = index
        second[sl] = np.where(brighter, first[sl], np.maximum(second[sl], energy))
        first[sl] = np.maximum(first[sl], energy)
        light[sl] = 1 - (1 - light[sl]) * (1 - np.clip(energy, 0, .98))

        return index

    def pane(x, y, bounds, sign, source):
        left, top, right, bottom = bounds
        if sign < 0:
            left, right = -right, -left
        owners[max(0, y+top):min(h, y+bottom), max(0, x+left):min(w, x+right), 3] = source

    for obj in layout["objects"]:
        name, x, y = obj["asset"], obj["x"], obj["y"]
        if name == "LampPost" and obj["clip"] == "Lit":
            source = stamp(x + 6, y - 4)
            pane(x, y, (4, -35, 9, -27), 1, source)
        for i, (offset, sill, width, drift, length) in enumerate(WINDOWS.get(name, ())):
            sign = -1 if obj["flip"] else 1
            source = stamp(x + sign * offset, y + sill, (width, sign * drift, length))
            pane(x, y, PANES[name][i], sign, source)
            if name == "OilHouse":
                for bounds in [(-45, -55, -35, -41), (-28, -53, -19, -40)]:
                    pane(x, y, bounds, sign, source)

    strength = (np.rint(light * 14) / 14).clip(0, 1)
    warm = np.zeros((h, w, 4), np.uint8)
    warm[:, :, 0] = 255
    warm[:, :, 1] = 133 + strength * 52
    warm[:, :, 2] = 39 + strength * 52
    warm[:, :, 3] = np.rint(strength * 255)
    warm[strength == 0] = 0
    owners[:, :, 2] = np.rint(255 * second / np.maximum(.0001, first + second)).astype(np.uint8)
    if len(emitters) >= 64:
        raise ValueError("Source index exceeds the Ford shader table")
    return Image.fromarray(warm), Image.fromarray(owners), emitters


def paint(layout, soil):
    return bake(layout, soil)[0]


if __name__ == "__main__":
    world = json.loads((MAP / "Village.json").read_text())
    terrain = np.asarray(Image.open(MAP / "Ground.png").convert("RGB"))
    light, owners, world["lightSources"] = bake(world, terrain)
    light.save(MAP / "LanternLight.png")
    owners.save(MAP / "LightSources.png")
    (MAP / "Village.json").write_text(json.dumps(world, ensure_ascii=False, separators=(",", ":")) + "\n")
