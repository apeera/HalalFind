#!/usr/bin/env python3
"""
Generate HalalFind app icon prototypes.

Concepts:
  1  pin-crescent   — map pin shape with crescent moon cut into it (recommended)
  2  fork-crescent  — fork whose tines curve into a crescent
  3  classic        — original crescent + star on green

Usage:
    pip install Pillow
    python3 generate_icon.py            # renders all 3 concepts as PNGs
    python3 generate_icon.py --use 1    # also writes concept 1 to AppIcon.png
"""

import math, os, sys, argparse
from PIL import Image, ImageDraw, ImageFilter

SCALE = 4          # render at 4x, downscale for smooth AA
S = 1024 * SCALE
CX = S // 2
CY = S // 2

GREEN  = (22, 163, 74)    # brand green-600
DGREEN = (15, 118, 55)    # darker green for pin body gradient substitute
WHITE  = (255, 255, 255)
OFFWHITE = (240, 255, 245)

def s(v): return int(v * SCALE)


# ── Concept 1: Map pin + crescent ──────────────────────────────────────────────
# A classic teardrop map pin. A crescent moon is cut into the circular head.

def draw_concept_1() -> Image.Image:
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pin_cx = CX
    pin_cy = s(420)
    head_r = s(270)

    # Pin head (circle)
    draw.ellipse(
        [pin_cx - head_r, pin_cy - head_r, pin_cx + head_r, pin_cy + head_r],
        fill=GREEN
    )

    # Pin tail (triangle pointing down)
    tail_top = pin_cy + int(head_r * 0.72)
    tail_tip = s(900)
    tail_half = s(92)
    draw.polygon([
        (pin_cx - tail_half, tail_top),
        (pin_cx + tail_half, tail_top),
        (pin_cx, tail_tip),
    ], fill=GREEN)

    # Crescent inside pin head
    # Outer white circle
    cr = s(178)
    draw.ellipse([pin_cx - cr, pin_cy - cr, pin_cx + cr, pin_cy + cr], fill=WHITE)
    # Inner green circle offset → crescent opens right
    cr2 = s(138)
    dx  = s(74)
    draw.ellipse([pin_cx - cr2 + dx, pin_cy - cr2, pin_cx + cr2 + dx, pin_cy + cr2], fill=GREEN)

    return img.resize((1024, 1024), Image.LANCZOS)


# ── Concept 2: Fork with crescent tines ───────────────────────────────────────
# A fork, centered. The three tines sweep outward and curve to form a crescent arc.

def draw_concept_2() -> Image.Image:
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Green background square with rounded corners
    rr = s(220)
    draw.rounded_rectangle([0, 0, S, S], radius=rr, fill=GREEN)

    # Handle — thick vertical bar, bottom-center
    hx = CX
    handle_top = s(520)
    handle_bot = s(910)
    hw = s(46)
    draw.rounded_rectangle(
        [hx - hw, handle_top, hx + hw, handle_bot],
        radius=s(40), fill=WHITE
    )

    # Tines: 3 prongs that fan out and arc into a crescent
    tine_base_y = handle_top
    tine_tip_y  = s(160)
    tine_w      = s(34)

    # Center tine — straight up
    draw.rounded_rectangle(
        [hx - tine_w // 2, tine_tip_y, hx + tine_w // 2, tine_base_y],
        radius=s(24), fill=WHITE
    )

    # Left tine — arcs up-left
    offsets = [(-s(130), -s(40)), (s(130), -s(40))]
    for ox, oy in offsets:
        tx = hx + ox
        ty = tine_tip_y + (-oy if oy < 0 else oy)
        draw.rounded_rectangle(
            [tx - tine_w // 2, ty, tx + tine_w // 2, tine_base_y],
            radius=s(24), fill=WHITE
        )

    # Arc connecting tine tips — forms the crescent curve
    arc_cx = hx + s(120)   # offset right so it reads as crescent opening left
    arc_r  = s(190)
    arc_r2 = s(140)
    # Outer arc (white)
    draw.ellipse([arc_cx - arc_r, tine_tip_y - s(20),
                  arc_cx + arc_r, tine_tip_y + s(300)], fill=WHITE)
    # Inner cutout (green) — creates crescent
    draw.ellipse([arc_cx - arc_r2 + s(30), tine_tip_y + s(10),
                  arc_cx + arc_r2 + s(30), tine_tip_y + s(280)], fill=GREEN)

    return img.resize((1024, 1024), Image.LANCZOS)


# ── Concept 3: Classic crescent + star ────────────────────────────────────────
# Original design from the old generate_icon.py, kept for comparison.

def draw_concept_3() -> Image.Image:
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    rr = s(220)
    draw.rounded_rectangle([0, 0, S, S], radius=rr, fill=GREEN)

    # Crescent
    cx, cy = s(450), s(512)
    r_out = s(262)
    draw.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=WHITE)
    r_in = s(207)
    dx   = s(112)
    draw.ellipse([cx - r_in + dx, cy - r_in, cx + r_in + dx, cy + r_in], fill=GREEN)

    # Star
    sx, sy = s(752), s(376)
    ro, ri = s(74), s(33)
    pts = []
    for i in range(10):
        r = ro if i % 2 == 0 else ri
        angle = math.radians(-90 + i * 36)
        pts.append((sx + r * math.cos(angle), sy + r * math.sin(angle)))
    draw.polygon(pts, fill=WHITE)

    return img.resize((1024, 1024), Image.LANCZOS)


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--use', type=int, choices=[1, 2, 3],
                        help='Write chosen concept to AppIcon.png in Assets.xcassets')
    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = script_dir  # previews saved next to script

    concepts = [
        ('concept1_pin_crescent.png',  draw_concept_1, 'Pin + Crescent (recommended)'),
        ('concept2_fork_crescent.png', draw_concept_2, 'Fork + Crescent tines'),
        ('concept3_classic.png',       draw_concept_3, 'Classic crescent + star'),
    ]

    for filename, fn, label in concepts:
        img = fn()
        path = os.path.join(out_dir, filename)
        # White background for PNG preview legibility
        bg = Image.new('RGBA', (1024, 1024), (255, 255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        bg.convert('RGB').save(path, 'PNG')
        print(f'[{label}] → {path}')

    if args.use:
        chosen_fn = concepts[args.use - 1][1]
        chosen_label = concepts[args.use - 1][2]
        img = chosen_fn()
        icon_path = os.path.join(
            script_dir,
            '../HalalFind/Assets.xcassets/AppIcon.appiconset/AppIcon.png'
        )
        img.convert('RGB').save(icon_path, 'PNG')
        print(f'\nWrote [{chosen_label}] → {icon_path}')


if __name__ == '__main__':
    main()
