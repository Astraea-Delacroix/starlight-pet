"""Slice, chroma-key (exterior flood-fill + green despill), and bottom-align
the 3x2 Starlight Pet chibi sprite sheet into transparent PNGs + logo.png.

Usage:
    python process_sprites.py <input_sheet.png> <output_sprites_dir> <logo_path> [preview_path]
"""

from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

POSE_NAMES = [
    "idle",
    "happy",
    "thinking",
    "coding",
    "sleepy",
    "alert",
]

TARGET_HEIGHT = 380
PADDING_X = 10
PADDING_TOP = 10
PADDING_BOTTOM = 6  # Clean transparent margin beneath shoes so zero hard bottom crop occurs.


def is_green_bg(rgb: np.ndarray) -> np.ndarray:
    """Detect chroma-key bright green pixels conservatively so whites/purples/golds survive."""
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    max_rb = np.maximum(r, b)
    # Green dominance test: bright green significantly exceeds both red and blue
    return (g > 110) & (g - max_rb > 45) & (g > r * 1.28) & (g > b * 1.28)


def soft_green_distance(rgb: np.ndarray) -> np.ndarray:
    """Return a [0..1] score where 1 is pure green background and 0 is foreground."""
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    max_rb = np.maximum(r, b)
    excess = g - max_rb
    # Smooth transition between excess=18 (foreground) and excess=85 (background)
    return np.clip((excess - 18.0) / (85.0 - 18.0), 0.0, 1.0)


def exterior_flood_fill(bg_mask: np.ndarray) -> np.ndarray:
    """Flood-fill from all four edges to keep only exterior background pixels."""
    h, w = bg_mask.shape
    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    def push(y: int, x: int) -> None:
        if 0 <= y < h and 0 <= x < w and not visited[y, x] and bg_mask[y, x]:
            visited[y, x] = True
            q.append((y, x))

    for x in range(w):
        push(0, x)
        push(h - 1, x)
    for y in range(h):
        push(y, 0)
        push(y, w - 1)

    while q:
        y, x = q.popleft()
        if y > 0 and not visited[y - 1, x] and bg_mask[y - 1, x]:
            visited[y - 1, x] = True
            q.append((y - 1, x))
        if y + 1 < h and not visited[y + 1, x] and bg_mask[y + 1, x]:
            visited[y + 1, x] = True
            q.append((y + 1, x))
        if x > 0 and not visited[y, x - 1] and bg_mask[y, x - 1]:
            visited[y, x - 1] = True
            q.append((y, x - 1))
        if x + 1 < w and not visited[y, x + 1] and bg_mask[y, x + 1]:
            visited[y, x + 1] = True
            q.append((y, x + 1))

    return visited


def dilate_bool(mask: np.ndarray, radius: int) -> np.ndarray:
    """Fast box dilation using numpy shifting."""
    out = mask.copy()
    for _ in range(radius):
        padded = np.pad(out, 1, mode="constant", constant_values=False)
        out = (
            padded[:-2, 1:-1]
            | padded[2:, 1:-1]
            | padded[1:-1, :-2]
            | padded[1:-1, 2:]
            | padded[:-2, :-2]
            | padded[:-2, 2:]
            | padded[2:, :-2]
            | padded[2:, 2:]
            | padded[1:-1, 1:-1]
        )
    return out


def keep_largest_component(fg_mask: np.ndarray) -> np.ndarray:
    """Remove tiny stray floating specks while keeping the main character body."""
    h, w = fg_mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    sizes: list[tuple[int, int]] = []
    cur = 0
    for y in range(h):
        for x in range(w):
            if fg_mask[y, x] and labels[y, x] == 0:
                cur += 1
                q = deque([(y, x)])
                labels[y, x] = cur
                cnt = 0
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and fg_mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = cur
                            q.append((ny, nx))
                sizes.append((cnt, cur))
    if not sizes:
        return fg_mask
    sizes.sort(reverse=True)
    max_size = sizes[0][0]
    keep = {lbl for cnt, lbl in sizes if cnt >= max(250, int(max_size * 0.015))}
    return np.isin(labels, list(keep))


def key_cell(cell_img: Image.Image, flatten_bottom_line: bool = False) -> Image.Image:
    """Convert one cell image on #00FF00 background into a clean despilled RGBA image."""
    rgba = np.array(cell_img.convert("RGBA"), dtype=np.uint8)
    rgb = rgba[..., :3]

    raw_bg = is_green_bg(rgb)
    r = rgb[..., 0].astype(np.float32)
    g = rgb[..., 1].astype(np.float32)
    b = rgb[..., 2].astype(np.float32)
    max_rb = np.maximum(r, b)
    # Catch enclosed green pockets between hair strands / arms / ahoge (including JPEG-compressed dark green rims)
    enclosed_green = (g > 65) & (g - max_rb > 26) & (g > r * 1.18) & (g > b * 1.18)
    ext_bg = exterior_flood_fill(raw_bg) | enclosed_green
    # Also remove tiny 1-3px green-halo border touching any background pixel
    near_bg = dilate_bool(ext_bg, 2)
    soft_green_rim = near_bg & (g - max_rb > 12)
    ext_bg = ext_bg | soft_green_rim

    # Clean stray specks in foreground
    fg = keep_largest_component(~ext_bg)
    ext_bg = ~fg

    alpha = np.where(ext_bg, 0.0, 255.0).astype(np.float32)

    # 3-pixel edge band for anti-aliased alpha unmixing and green despill
    edge_band = dilate_bool(ext_bg, 3) & fg
    # Wider despill band to eliminate any faint green bounce on hair strands & white lace
    despill_band = dilate_bool(ext_bg, 8) & fg

    out_rgb = rgb.astype(np.float32).copy()

    # Alpha unmixing on 3px edge band where green mixed with outline/hair
    green_score = soft_green_distance(rgb)
    edge_alpha = np.clip(1.0 - green_score * 0.95, 0.0, 1.0) * 255.0
    lean_green = edge_band & (g > max_rb + 6)
    alpha[lean_green] = np.minimum(alpha[lean_green], edge_alpha[lean_green])

    # Global safe green suppression (character has ZERO intentional green anywhere)
    avg_rb = 0.5 * (out_rgb[..., 0] + out_rgb[..., 2])
    spill_target = np.minimum(out_rgb[..., 1], 0.5 * (max_rb + avg_rb) + 2.0)
    mask_despill = (despill_band & (out_rgb[..., 1] > max_rb)) | (fg & (out_rgb[..., 1] - max_rb > 14))
    out_rgb[..., 1][mask_despill] = spill_target[mask_despill]

    # Hard clamp green channel on immediate outline pixels so zero green halo remains
    very_edge = dilate_bool(ext_bg, 2) & fg
    out_rgb[..., 1][very_edge] = np.minimum(
        out_rgb[..., 1][very_edge],
        np.maximum(out_rgb[..., 0][very_edge], out_rgb[..., 2][very_edge]) - 1.0,
    )

    result = np.zeros_like(rgba)
    result[..., :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    result[..., 3] = np.clip(alpha, 0, 255).astype(np.uint8)
    zero_a = result[..., 3] == 0
    result[zero_a] = 0
    return Image.fromarray(result, mode="RGBA")


def crop_and_align(img: Image.Image, target_height: int = TARGET_HEIGHT, trim_bottom_px: int = 0) -> Image.Image:
    """Crop tightly around non-transparent pixels, scale to target_height, bottom-align."""
    arr = np.array(img)
    alpha = arr[..., 3]
    ys, xs = np.where(alpha > 16)
    if len(ys) == 0:
        raise ValueError("Cell became completely transparent after chroma keying!")

    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    if trim_bottom_px > 0:
        y1 = max(y0 + 10, y1 - trim_bottom_px)
    cropped = img.crop((x0, y0, x1, y1))

    cw, ch = cropped.size
    avail_h = target_height - PADDING_TOP - PADDING_BOTTOM
    scale = avail_h / float(ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (nw + PADDING_X * 2, target_height), (0, 0, 0, 0))
    canvas.paste(resized, (PADDING_X, target_height - PADDING_BOTTOM - nh), resized)
    return canvas


def build_logo(src_rgba: Image.Image, out_path: Path, size: int = 256) -> None:
    """Create a square 256x256 icon centered on the cute upper portrait/full body with ~8% margin."""
    arr = np.array(src_rgba)
    ys, xs = np.where(arr[..., 3] > 20)
    cropped = src_rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    inner = int(round(size * 0.88))
    cropped.thumbnail((inner, inner), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ox = (size - cropped.width) // 2
    oy = (size - cropped.height) // 2
    canvas.paste(cropped, (ox, oy), cropped)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG")


def build_preview(sprites: dict[str, Image.Image], out_path: Path) -> None:
    """Render a dark violet-starlight (#130F1F) contact sheet to visually inspect full-body cutouts."""
    cols, rows = 3, 2
    cell_w, cell_h = 390, 440
    sheet = Image.new("RGBA", (cols * cell_w, rows * cell_h), (19, 15, 31, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for idx, name in enumerate(POSE_NAMES):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        draw.rectangle([x0 + 12, y0 + 12, x0 + cell_w - 12, y0 + cell_h - 12], outline=(216, 184, 250, 65), width=1)
        floor_y = y0 + cell_h - 34
        # Draw subtle anti-gravity starlight ring baseline
        draw.ellipse([x0 + 100, floor_y - 10, x0 + cell_w - 100, floor_y + 10], outline=(245, 201, 123, 150), width=2)
        sp = sprites[name]
        px = x0 + (cell_w - sp.width) // 2
        py = floor_y - sp.height + 6
        sheet.alpha_composite(sp, (px, py))
        draw.text((x0 + 22, floor_y + 10), f"{name} ({sp.width}x{sp.height})", fill=(242, 238, 250, 255), font=font)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "PNG")


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: python process_sprites.py <input_sheet.png> <output_sprites_dir> <logo_path> [preview_path]")
        return 1

    sheet_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    logo_path = Path(sys.argv[3])
    preview_path = Path(sys.argv[4]) if len(sys.argv) >= 5 else None

    out_dir.mkdir(parents=True, exist_ok=True)
    sheet = Image.open(sheet_path).convert("RGBA")
    sw, sh = sheet.size
    print(f"Loaded sprite sheet: {sw}x{sh} from {sheet_path}")

    # Find horizontal and vertical gap dividers cleanly using non-green projection
    arr = np.array(sheet)[..., :3]
    non_bg = ~is_green_bg(arr)

    col_density = non_bg.sum(axis=0)
    row_density = non_bg.sum(axis=1)

    def find_splits(density: np.ndarray, parts: int) -> list[tuple[int, int]]:
        n = len(density)
        approx = n / parts
        cuts = [0]
        for i in range(1, parts):
            center = int(round(i * approx))
            lo = max(0, center - int(approx * 0.25))
            hi = min(n - 1, center + int(approx * 0.25))
            window = density[lo:hi]
            best = lo + int(np.argmin(window))
            cuts.append(best)
        cuts.append(n)
        return [(cuts[i], cuts[i + 1]) for i in range(parts)]

    col_ranges = find_splits(col_density, 3)
    row_ranges = find_splits(row_density, 2)
    print(f"Split cols: {col_ranges}, rows: {row_ranges}")

    sprites: dict[str, Image.Image] = {}
    for idx, name in enumerate(POSE_NAMES):
        r, c = divmod(idx, 3)
        y0, y1 = row_ranges[r]
        x0, x1 = col_ranges[c]
        cell = sheet.crop((x0, y0, x1, y1))
        keyed = key_cell(cell)
        aligned = crop_and_align(keyed, TARGET_HEIGHT)
        out_file = out_dir / f"{name}.png"
        aligned.save(out_file, "PNG")
        sprites[name] = aligned
        print(f"  Saved {name}.png -> {aligned.size}")

    build_logo(sprites["happy"], logo_path, size=256)
    print(f"  Saved logo -> {logo_path}")

    if preview_path is not None:
        build_preview(sprites, preview_path)
        print(f"  Saved preview -> {preview_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
