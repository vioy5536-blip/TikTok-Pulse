#!/usr/bin/env python3
"""Build the Pulse icon set from the finished square picture.

`icon_out/TikTok-pulse.png` is a flattened icon: the background and the logo
are one picture, with no separate layers. For the launcher the build needs
three files regardless:

  full.png         what the old densities and the settings preview are scaled from
  background.png   the adaptive icon's background, edge to edge
  foreground.png   the adaptive icon's foreground, transparent on purpose

The launcher masks an adaptive icon itself, so a transparent foreground is the
honest split for a flattened picture: the background carries the whole image
and the mask decides whether the result is a circle, a squircle or a square.

The picture must already be a real 8-bit RGBA PNG. The original here arrived
with a .png name but JPEG bytes; `icon_out/TikTok-pulse-source.jpg` is that
original, and the conversion is a one-time step:

    magick icon_out/TikTok-pulse-source.jpg -strip -depth 8 -alpha on \\
      -define png:color-type=6 -interlace none PNG32:icon_out/TikTok-pulse.png

    python3 assets/make_pulse_icon.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from margyt import png  # noqa: E402

SIZE = 512


def transparent(size: int) -> png.Image:
    """An RGBA image that draws nothing: every channel, alpha included, is zero."""
    return png.Image(size, size, bytearray(size * size * 4))


def build(source: Path, out: Path, size: int = SIZE) -> list[Path]:
    raw = source.read_bytes()
    if not raw.startswith(png.SIGNATURE):
        raise ValueError(
            "%s is not a PNG; convert the original first (see this file's docstring)" % source)
    picture = png.decode(raw)
    if picture.width != picture.height:
        raise ValueError("%s is %dx%d, not square" % (source, picture.width, picture.height))
    if picture.width != size:
        picture = picture.resized(size)

    # A flattened icon is its own background; the foreground is deliberately empty.
    full = png.Image(size, size, bytearray(picture.pixels))
    background = png.Image(size, size, bytearray(picture.pixels))
    foreground = transparent(size)

    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, image in (("full.png", full),
                        ("background.png", background),
                        ("foreground.png", foreground)):
        target = out / name
        target.write_bytes(png.encode(image))
        written.append(target)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="make_pulse_icon",
        description="Generate icons/pulse from icon_out/TikTok-pulse.png.",
    )
    parser.add_argument("--source", default=os.path.join(ROOT, "icon_out", "TikTok-pulse.png"),
                        help="the finished square PNG (default: icon_out/TikTok-pulse.png)")
    parser.add_argument("--out", default=os.path.join(ROOT, "icons", "pulse"),
                        help="where the three layers go (default: icons/pulse)")
    parser.add_argument("--size", type=int, default=SIZE,
                        help="square size in pixels (default: 512)")
    args = parser.parse_args(argv)

    if args.size < 1:
        parser.error("--size must be positive")
    try:
        written = build(Path(args.source), Path(args.out), args.size)
    except (OSError, ValueError, png.PngError) as error:
        print("\033[1;31mpulse icon:\033[0m %s" % error, file=sys.stderr)
        return 1
    for path in written:
        print("wrote %s" % os.path.relpath(path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
