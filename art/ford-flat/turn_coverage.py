"""Conservative coverage of the registered paint that a turning screen pixel can reach."""
import math
import numpy as np
from scipy.ndimage import maximum_filter


def classify(plate, pages, bank):
    # The packed bank has 8x8 tiles, with ink RGBA followed by site RGBA.
    tiles = bank.reshape(-1, 8, 128, 8, 8).transpose(0, 2, 1, 3, 4).reshape(-1, 64, 8)
    alpha = tiles[:, :, 3]
    site = tiles[:, :, 4:]
    decorated = plate['name'] in ('HerbCottage', 'FerryHouse', 'Shrine')
    rail = (site[:, :, 2] >> 1) & 3
    # Both inverse-registration steps look up an original ground point, so the
    # displacements do not accumulate. Include the four-texel filter footprint.
    valid = (site[:, :, 3] != 0) | (site[:, :, 2] >= 128)
    xy = site[:, :, :2][valid].astype('f') - 128
    radius = math.sqrt(np.square(xy).sum(axis=1).max(initial=0))
    reach = math.ceil(2 * math.sin(math.pi/128) * radius) + 1
    if decorated:
        reach += 5  # maximum rounded garden sway in either direction
    neighbors = 2 * math.ceil(reach / 8) + 1

    def nearby(mask, outside=False):
        return maximum_filter(mask, size=(1, 1, neighbors, neighbors),
                              mode='constant', cval=outside)

    facts = np.zeros(pages.shape, 'u1')
    split = plate['name'] in ('Footbridge', 'RepairBridge')
    for part in range(3 if split else 1):
        accepted = (rail == part) if split else True
        paint = np.any((alpha > 0) & accepted, axis=1)[pages]
        gaps = ~np.all((alpha == 255) & accepted, axis=1)[pages]
        if decorated:
            # Either the moving garden or bare substrate can be picked.
            paint |= np.any(paint, axis=0, keepdims=True)
            gaps |= np.any(gaps, axis=0, keepdims=True)
        facts |= nearby(paint).astype('u1') << part
        facts |= nearby(gaps, outside=True).astype('u1') << (part + 3)
    return facts


def encode(plate, pages, bank, index_width):
    ids = pages.ravel()
    words = np.zeros(((ids.size + index_width - 1)//index_width * index_width, 4), 'u1')
    for channel in range(3):
        words[:ids.size, channel] = ids >> (8 * channel)
    words[:ids.size, 3] = classify(plate, pages, bank).ravel()
    return words.reshape(-1, index_width, 4)
