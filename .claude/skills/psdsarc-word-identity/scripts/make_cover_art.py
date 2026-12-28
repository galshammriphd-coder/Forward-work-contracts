#!/usr/bin/env python3
"""Redraw assets/cover-*.png from brand.json. Run only after the colours change.
The facets echo the logo's geometry; the logo itself is never cut up or recoloured."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
A = Path(__file__).resolve().parent.parent / "assets"
C = json.loads((A / "brand.json").read_text(encoding="utf-8"))["colors"]
W, H, SS = 210, 104, 24          # millimetres, pixels per mm before downsampling
K = (138, 104)                   # the point every shard rises from
shapes = [
    # quiet ground
    ("grey_light", [(0, 104), (0, 66), (34, 50), (62, 104)]), ("grey", [(0, 66), (0, 40), (34, 50)]),
    ("grey", [(34, 50), (70, 58), (62, 104)]), ("grey_light", [(70, 58), (96, 40), K, (62, 104)]),
    ("grey", [(96, 40), (112, 22), K]), ("grey_light", [(188, 46), (210, 30), (210, 62)]),
    ("grey", [(188, 46), (210, 62), (210, 80), K]), ("grey_light", [(210, 80), (210, 104), K]),
    # shards
    ("lime", [(112, 22), (128, 6), K]), ("blue", [(128, 6), (146, 20), K]), ("green", [(146, 20), (156, 18), K]),
    ("accent", [(156, 18), (166, 34), K]), ("lime", [(166, 34), (188, 46), K]),
]
im = Image.new("RGBA", (W * SS, H * SS), (255, 255, 255, 0))
d = ImageDraw.Draw(im)
for col, pts in shapes:
    d.polygon([(x * SS, y * SS) for x, y in pts], fill="#" + C[col])
for col, pts in shapes:
    q = [(x * SS, y * SS) for x, y in pts]
    d.line(q + [q[0]], fill="white", width=int(.7 * SS), joint="curve")
im = im.resize((W * 10, H * 10), Image.LANCZOS)
im = im.crop((0, 0, W * 10, 940))
im.save(A / "cover-ar.png", optimize=True)
ImageOps.mirror(im).save(A / "cover-en.png", optimize=True)
