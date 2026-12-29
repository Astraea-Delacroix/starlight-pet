"""Precision HSV iris recolor for sleepy.png viewer's-right eye (pink-violet -> warm amber gold)."""

from __future__ import annotations

import colorsys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
SPRITE_PATH = ROOT_DIR / "assets" / "sprites" / "sleepy.png"
CHECK_PATH = ROOT_DIR / "scratch" / "sleepy_eye_check.png"


def recolor_iris(img: Image.Image) -> Image.Image:
    arr = np.array(img.convert("RGBA"), dtype=np.uint8)
    out = arr.copy()

    # Exact iris bounding box verified on sleepy_face_grid.png
    x0, x1 = 143, 164
    y0, y1 = 138, 149
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            r, g, b, a = int(arr[y, x, 0]), int(arr[y, x, 1]), int(arr[y, x, 2]), int(arr[y, x, 3])
            if a < 180:
                continue
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            h_deg = h * 360.0
            # Match only saturated magenta/pink/purple iris pixels (skip dark lash, skin, white highlight)
            if (265.0 <= h_deg <= 355.0) and s >= 0.22 and (0.28 <= v <= 0.96):
                # Map pink-violet iris smoothly to warm amber-gold (38°..45°), slightly warmer in darker pupil
                target_h = (36.0 + 10.0 * min(1.0, (v - 0.25) / 0.65)) / 360.0
                # Softly boost saturation and slightly warm brightness for luminous heterochromia match
                target_s = min(0.88, max(0.32, s * 1.15))
                target_v = min(0.98, v * 1.08)
                nr, ng, nb = colorsys.hsv_to_rgb(target_h, target_s, target_v)
                out[y, x, 0] = int(round(nr * 255.0))
                out[y, x, 1] = int(round(ng * 255.0))
                out[y, x, 2] = int(round(nb * 255.0))
    return Image.fromarray(out, mode="RGBA")


def main() -> int:
    orig = Image.open(SPRITE_PATH).convert("RGBA")
    fixed = recolor_iris(orig)

    # Side-by-side zoomed before/after comparison on #130F1F background
    box = (95, 118, 190, 178)
    z = 4
    c_before = orig.crop(box).resize(((box[2] - box[0]) * z, (box[3] - box[1]) * z), Image.Resampling.NEAREST)
    c_after = fixed.crop(box).resize(((box[2] - box[0]) * z, (box[3] - box[1]) * z), Image.Resampling.NEAREST)
    gap = 16
    sheet = Image.new("RGBA", (c_before.width * 2 + gap, c_before.height), (19, 15, 31, 255))
    sheet.alpha_composite(c_before, (0, 0))
    sheet.alpha_composite(c_after, (c_before.width + gap, 0))
    CHECK_PATH.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(CHECK_PATH, "PNG")

    fixed.save(SPRITE_PATH, "PNG")
    print(f"Recolored {SPRITE_PATH}; comparison saved to {CHECK_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
