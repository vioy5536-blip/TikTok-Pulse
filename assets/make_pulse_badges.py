#!/usr/bin/env python3
"""Draw the six Pulse badges.

Every badge is the same round purple tile with the Pulse line across it and
one white symbol above: a femboy bow, a dunce cap, a crown, a heart, a star
and a tick.  They are drawn from an SVG and rendered with ImageMagick, so the
set can be redrawn without a picture editor.

    python3 assets/make_pulse_badges.py

The output is 192x192, 8-bit RGBA, written beside the other server icons.  The
names are the ones `server/badges.py` puts in its `PULSE` rows.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "server" / "icons"
SIZE = 192

#: the line every tile carries: the same pulse as the mod's other pictures
PULSE = ("22,118 56,118 70,92 88,144 108,84 124,118 170,118")

#: symbol -> the white drawing that sits above the line
SYMBOLS = {
    "pulse_femboy":
        '<path d="M84 30 L58 42 L58 70 L84 58 Z" fill="#fff"/>'
        '<path d="M108 30 L134 42 L134 70 L108 58 Z" fill="#fff"/>'
        '<circle cx="96" cy="44" r="10" fill="#fff"/>',
    "pulse_dumbass":
        '<path d="M96 22 L128 66 L64 66 Z" fill="#fff"/>'
        '<rect x="58" y="68" width="76" height="10" rx="5" fill="#fff"/>'
        '<circle cx="96" cy="20" r="7" fill="#fff"/>',
    "pulse_creator":
        '<path d="M62 64 L70 32 L84 50 L96 26 L108 50 L122 32 L130 64 Z" fill="#fff"/>'
        '<rect x="61" y="66" width="70" height="9" rx="4.5" fill="#fff"/>',
    "pulse_supporter":
        '<path d="M96 34 C88 20 64 22 62 40 C60 56 80 68 96 80 '
        'C112 68 132 56 130 40 C128 22 104 20 96 34 Z" fill="#fff"/>',
    "pulse_first":
        '<path d="M96 22 L103 44 L126 44 L107 58 L114 80 L96 66 '
        'L78 80 L85 58 L66 44 L89 44 Z" fill="#fff"/>',
    "pulse_tester":
        '<path d="M70 46 L88 64 L124 28" stroke="#fff" stroke-width="11" '
        'fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
}


def svg(symbol: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 192 192">
<defs>
<linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#9a72cd"/>
<stop offset="0.55" stop-color="#9770cb"/>
<stop offset="1" stop-color="#8259bb"/>
</linearGradient>
</defs>
<circle cx="96" cy="96" r="92" fill="url(#g)"/>
<circle cx="96" cy="96" r="90.5" fill="none" stroke="#ffffff" stroke-opacity="0.22" stroke-width="2"/>
<polyline points="{PULSE}" fill="none" stroke="#ffffff" stroke-width="9"
 stroke-linecap="round" stroke-linejoin="round"/>
{symbol}
</svg>
'''


def draw(name: str, out: Path) -> Path:
    """Render one name's SVG to an 8-bit RGBA PNG."""
    if name not in SYMBOLS:
        raise SystemExit("no such badge: %s" % name)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.with_suffix(".svg")
    work.write_text(svg(SYMBOLS[name]), encoding="utf-8")
    try:
        subprocess.run(["magick", "-background", "none", str(work), "-depth", "8",
                        "-define", "png:color-type=6", str(out)], check=True)
    finally:
        work.unlink(missing_ok=True)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="make_pulse_badges",
                                     description="Draw the six Pulse badge icons.")
    parser.add_argument("--out", default=str(OUT), help="folder to write the PNGs into")
    parser.add_argument("names", nargs="*", choices=sorted(SYMBOLS) or None,
                        help="which badges to draw; all six by default")
    args = parser.parse_args(argv)
    if shutil.which("magick") is None:
        print("ImageMagick's `magick` is needed to render the badges", file=sys.stderr)
        return 1
    out = Path(args.out)
    names = args.names or list(SYMBOLS)
    for name in names:
        print(draw(name, out / (name + ".png")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
