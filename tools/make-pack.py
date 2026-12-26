#!/usr/bin/env python3
"""Build a .mcmpack from a folder: one config per pedal model plus an optional image.

    python3 tools/make-pack.py packs/visibox "Visibox"

Reads every *.json in the folder as a config and background.png (240x240) if it's
there, and writes <folder>/<folder name>.mcmpack. Install it from the Config
Editor's Install Pack…. The config files are checked by tests/test_packs.py.

Needs Pillow for the image.
"""

import base64
import io
import json
import sys
from pathlib import Path

SCREEN = (240, 240)
COLORS = 64  # each palette color costs the pedal 12 bytes of RAM


def background_bmp(png):
    """The image as the indexed BMP CircuitPython's OnDiskBitmap reads."""
    from PIL import Image

    image = Image.open(png).convert("RGB")
    if image.size != SCREEN:
        raise SystemExit(f"{png} is {image.size[0]}x{image.size[1]}; it must be 240x240")
    out = io.BytesIO()
    palette = image.quantize(COLORS)
    image.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG).save(out, "BMP")
    return out.getvalue()


def build(folder, name):
    pack = {"mcm_pack": 1, "name": name}
    png = folder / "background.png"
    if png.exists():
        pack["background"] = base64.b64encode(background_bmp(png)).decode()
    pack["configs"] = [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"), reverse=True)]
    return pack


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    folder = Path(sys.argv[1]).resolve()
    out = folder / f"{folder.name}.mcmpack"
    out.write_text(json.dumps(build(folder, sys.argv[2])))
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")
