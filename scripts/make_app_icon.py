#!/usr/bin/env python3
"""
make_app_icon.py — render the final, App-Store-ready HalalFind icon.

The winning concept: a map pin (discovery) with a crescent (halal) cut into the
head. Unlike the prototype in generate_icon.py, this outputs a FULL opaque
1024x1024 square with NO transparency and NO pre-rounded corners — exactly what
App Store Connect requires (iOS applies the rounded mask itself).

Two background treatments:
  A  white  — green pin on a clean white field (modern map/discovery look)
  B  green  — white pin on a brand-green field (bolder, pops at small sizes)

Usage:
    python3 make_app_icon.py            # renders both previews next to script
    python3 make_app_icon.py --use A    # also writes variant A to AppIcon.png
    python3 make_app_icon.py --use B
"""
import os, sys, argparse
from PIL import Image, ImageDraw

SCALE = 4
S = 1024 * SCALE
CX = S // 2

GREEN = (22, 163, 74)      # brand green-600 (matches .green usage in the app)
WHITE = (255, 255, 255)

def s(v): return int(v * SCALE)

def draw_pin(bg, pin, crescent_lit, crescent_cut) -> Image.Image:
    """Full-bleed square: background `bg`, pin in `pin`, crescent lit/cut colors."""
    img = Image.new('RGB', (S, S), bg)
    d = ImageDraw.Draw(img)

    pin_cx = CX
    pin_cy = s(430)
    head_r = s(250)

    # Pin head
    d.ellipse([pin_cx - head_r, pin_cy - head_r, pin_cx + head_r, pin_cy + head_r], fill=pin)
    # Pin tail (teardrop point)
    tail_top = pin_cy + int(head_r * 0.70)
    tail_tip = s(840)
    tail_half = s(86)
    d.polygon([(pin_cx - tail_half, tail_top),
               (pin_cx + tail_half, tail_top),
               (pin_cx, tail_tip)], fill=pin)

    # Crescent inside head: outer lit circle, inner offset cutout opening right
    cr = s(162)
    d.ellipse([pin_cx - cr, pin_cy - cr, pin_cx + cr, pin_cy + cr], fill=crescent_lit)
    cr2 = s(126)
    dx = s(68)
    d.ellipse([pin_cx - cr2 + dx, pin_cy - cr2, pin_cx + cr2 + dx, pin_cy + cr2], fill=crescent_cut)

    return img.resize((1024, 1024), Image.LANCZOS)

VARIANTS = {
    'A': ('iconA_white.png', lambda: draw_pin(WHITE, GREEN, WHITE, GREEN), 'White bg · green pin'),
    'B': ('iconB_green.png', lambda: draw_pin(GREEN, WHITE, GREEN, WHITE), 'Green bg · white pin'),
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--use', choices=['A', 'B'], help='write chosen variant to AppIcon.png')
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))

    for key, (fname, fn, label) in VARIANTS.items():
        fn().save(os.path.join(here, fname), 'PNG')
        print(f'[{key}] {label} -> {fname}')

    if args.use:
        fname, fn, label = VARIANTS[args.use]
        dest = os.path.join(here, '../HalalFind/Assets.xcassets/AppIcon.appiconset/AppIcon.png')
        fn().save(dest, 'PNG')
        print(f'\nInstalled [{args.use}] {label} -> AppIcon.png')

if __name__ == '__main__':
    main()
