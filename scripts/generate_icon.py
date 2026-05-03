#!/usr/bin/env python3
"""Generate HalalFind app icon — crescent moon + star on green."""
from PIL import Image, ImageDraw
import math, os

# Draw at 2x then downscale for antialiasing
SCALE = 2
S = 1024 * SCALE
BG = (22, 163, 74)   # green-500
WHITE = (255, 255, 255)

img = Image.new('RGB', (S, S), BG)
draw = ImageDraw.Draw(img)

def s(v): return int(v * SCALE)

# ── Crescent moon ──────────────────────────────────────────────
# Outer white circle
CX, CY = s(450), s(512)
R_OUT = s(262)
draw.ellipse([CX - R_OUT, CY - R_OUT, CX + R_OUT, CY + R_OUT], fill=WHITE)

# Inner green circle (offset right → crescent opens right)
R_IN  = s(207)
DX    = s(112)
draw.ellipse([CX - R_IN + DX, CY - R_IN, CX + R_IN + DX, CY + R_IN], fill=BG)

# ── 5-pointed star (in the opening of the crescent) ────────────
SX, SY = s(752), s(376)
RO, RI = s(74), s(33)
pts = []
for i in range(10):
    r = RO if i % 2 == 0 else RI
    angle = math.radians(-90 + i * 36)
    pts.append((SX + r * math.cos(angle), SY + r * math.sin(angle)))
draw.polygon(pts, fill=WHITE)

# ── Downscale with LANCZOS for smooth edges ─────────────────────
img = img.resize((1024, 1024), Image.LANCZOS)

out = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    '../HalalFind/Assets.xcassets/AppIcon.appiconset/AppIcon.png'
)
img.save(out, 'PNG')
print(f'Saved → {out}')
