"""Export the original oil torch's wick and flying embers at their authored frame origins."""
import struct
import zlib
from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parents[2] / "Agents Arena" / "Assets"
SOURCE = ASSETS / "Art/Ford/Objects/OilTorch.aseprite"
OUTPUT = ASSETS / "FordOrbit/Resources/FordOrbit/BrazierFlame.png"


def export():
    data = SOURCE.read_bytes()
    frame_count, width, height, depth = struct.unpack_from("<4H", data, 6)
    assert depth == 32 and (width, height) == (32, 48) and frame_count == 13
    sheet = Image.new("RGBA", (32 * (frame_count - 1), 20))
    layers = []
    offset = 128
    for frame in range(frame_count):
        size, _, chunks = struct.unpack_from("<IHH", data, offset)
        cursor = offset + 16
        image = Image.new("RGBA", (width, height))
        for _ in range(chunks):
            length, kind = struct.unpack_from("<IH", data, cursor)
            body = cursor + 6
            if kind == 0x2004:
                n = struct.unpack_from("<H", data, body + 16)[0]
                layers.append(data[body+18:body+18+n].decode())
            if kind == 0x2005:
                layer, x, y, opacity, encoding = struct.unpack_from("<HhhBH", data, body)
                if layers[layer] in ("Wick and flame", "Drifting embers"):
                    assert encoding == 2 and opacity == 255
                    w, h = struct.unpack_from("<HH", data, body + 16)
                    pixels = zlib.decompress(data[body+20:cursor+length])
                    image.alpha_composite(Image.frombytes("RGBA", (w, h), pixels), (x, y))
            cursor += length
        if frame:
            assert image.getbbox() and image.getbbox()[3] == 20
            sheet.paste(image.crop((0, 0, 32, 20)), ((frame-1)*32, 0))
        offset += size
    sheet.save(OUTPUT, optimize=True)


if __name__ == "__main__":
    export()
