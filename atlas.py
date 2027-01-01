"""Tools for the 8-column desktop companion sprite format."""

import argparse
from math import atan2, pi
from pathlib import Path

from PIL import Image

W, H = 192, 208
SIZE = (8 * W, 11 * H)
# Milliseconds per drawing; rows 9 and 10 store static gaze directions.
TIMINGS = {
    "idle": (280, 110, 110, 140, 140, 320),
    "right": (120,) * 7 + (220,),
    "left": (120,) * 7 + (220,),
    "wave": (140,) * 3 + (280,),
    "jump": (140,) * 4 + (280,),
    "sad": (140,) * 7 + (240,),
    "wait": (150,) * 5 + (260,),
    "read": (120,) * 5 + (220,),
    "review": (150,) * 5 + (280,),
}
STATES = tuple(TIMINGS)


def direction(dx, dy):
    """Nearest clockwise 22.5-degree sector, in screen coordinates."""
    if not (dx or dy):
        return None
    return int((atan2(dx, -dy) * 8 / pi + 0.5) % 16)


def cell(sheet, row, col):
    x, y = col * W, row * H
    return sheet.crop((x, y, x + W, y + H))


def validate(sheet):
    if sheet.size != SIZE:
        raise ValueError(f"Expected {SIZE[0]} × {SIZE[1]}, got {sheet.size}")
    if sheet.mode != "RGBA" or sheet.getchannel("A").getextrema()[0] != 0:
        raise ValueError("A transparent background is required")
    counts = [len(v) for v in TIMINGS.values()] + [8, 8]
    for row, count in enumerate(counts):
        for col in range(8):
            alpha = cell(sheet, row, col).getchannel("A")
            bbox = alpha.point(lambda n: 255 if n > 16 else 0).getbbox()
            if col < count and not bbox:
                raise ValueError(f"Empty required frame ({row}, {col})")
            if col >= count and (row, col) != (0, 6) and alpha.getbbox():
                raise ValueError(f"Unexpected pixels in unused cell ({row}, {col})")
            if bbox and (0 in bbox[:2] or bbox[2] == W or bbox[3] == H):
                raise ValueError(f"Artwork touches cell edge ({row}, {col})")


def load(path):
    with Image.open(path, formats=("PNG", "WEBP")) as source:
        if source.size != SIZE or getattr(source, "is_animated", False):
            raise ValueError("Use a single 1536 × 2288 PNG or WebP sheet")
        sheet = source.convert("RGBA")
    validate(sheet)
    return sheet


def make_preview(sheet, path, states=STATES, include_gaze=True):
    """Render on a warm background so antialiased edges survive GIF encoding."""
    frames, delays = [], []

    def add(row, col, duration):
        canvas = Image.new("RGB", (W, H), "#f7f4ef")
        sprite = cell(sheet, row, col)
        canvas.paste(sprite, (0, 0), sprite)
        frames.append(canvas)
        delays.append(duration)

    for state in states:
        for i, delay in enumerate(TIMINGS[state]):
            add(STATES.index(state), i, delay)
    if include_gaze:
        for i in range(16):
            add(9 + i // 8, i % 8, 150)
    frames[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=delays,
        loop=0,
        disposal=2,
    )


def pack(root):
    """Assemble unscaled per-cell drawings. Refuse to silently crop a frame."""
    sheet = Image.new("RGBA", SIZE)
    for r, state in enumerate((*STATES, "gaze")):
        count = 16 if state == "gaze" else len(TIMINGS[state])
        for i in range(count):
            path = root / state / f"{i:02d}.png"
            with Image.open(path) as src:
                if src.size != (W, H):
                    raise ValueError(f"Expected {W} × {H} for {path}")
                sheet.paste(src.convert("RGBA"), ((i % 8) * W, (r + i // 8) * H))
    sheet.paste(cell(sheet, 0, 0), (6 * W, 0))
    validate(sheet)
    return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "preview", "pack", "demo"):
        cmd = sub.add_parser(name)
        if name != "demo":
            cmd.add_argument("source", type=Path)
        if name != "check":
            cmd.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "demo":
            from demo import make_demo

            sheet = make_demo()
            validate(sheet)
        elif args.command == "pack":
            sheet = pack(args.source)
        else:
            sheet = load(args.source)
        if args.command == "check":
            print("OK · 1536 × 2288 · 9 actions · 16 gaze directions")
            return
        suffix = ".gif" if args.command == "preview" else ".png"
        if args.output.suffix.lower() != suffix or args.output.exists():
            parser.error(f"Choose a new {suffix} path")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.command == "preview":
            make_preview(sheet, args.output)
        else:
            sheet.save(args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
