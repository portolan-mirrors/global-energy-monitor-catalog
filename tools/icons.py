#!/usr/bin/env python3
"""Draw the catalog's icons: one per theme, one per collection, one for the root.

    python3 tools/icons.py            # write catalog/_assets/icons/*.png
    python3 tools/icons.py --sheet    # also write staging/icon-sheet.png to review

The Portolan spec's logo relation is `rel: "icon"`, and it notes that stac-js
rejects `image/svg+xml`, so a browser shows no SVG logo. These are therefore
PNG, drawn here with Pillow rather than converted from SVG, which keeps the
only dependency one the repository already has.

Every glyph is plain geometry in a 0 to 100 box, drawn four times oversampled
and reduced, which is what gives the edges their smoothness. A glyph is white
on a tile in its theme's colour, so a reader sees the theme at a glance and the
collection on a second look. Each theme owns one hue across its collections.

Add a collection: add a glyph function, then name it in GLYPHS under the
collection id. A collection with no glyph of its own falls back to its theme's.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import CATALOG, ROOT, registry  # noqa: E402

SIZE = 512          # published edge length in pixels
SS = 4              # oversampling factor
PAD = 10            # tile margin inside the canvas, in glyph units
RADIUS = 22         # tile corner radius, in glyph units

WHITE = (255, 255, 255, 255)
SOFT = (255, 255, 255, 115)      # secondary strokes and fills
SHADE = (0, 0, 0, 38)            # a touch of depth inside the tile

# One hue per GEM theme. Dark enough that white sits on it at 16 px, and far
# enough apart that six icons in a row read as six different things.
THEME_COLOUR = {
    "coal": (47, 43, 41),
    "oil-and-gas": (150, 95, 52),
    "renewables-and-other-power": (26, 125, 90),
    "heavy-industry": (88, 103, 119),
    "energy-transition": (45, 104, 173),
    "finance-and-corporates": (117, 74, 148),
}
ROOT_COLOUR = (31, 59, 73)


class Pen:
    """Draws in a 0..100 glyph box on an oversampled RGBA canvas."""

    def __init__(self, draw: ImageDraw.ImageDraw, scale: float):
        self.d = draw
        self.s = scale

    def _p(self, x: float, y: float) -> tuple[float, float]:
        return x * self.s, y * self.s

    def _pts(self, pts):
        return [self._p(x, y) for x, y in pts]

    def poly(self, pts, fill=WHITE):
        self.d.polygon(self._pts(pts), fill=fill)

    def rect(self, x0, y0, x1, y1, fill=WHITE, r=0):
        box = [*self._p(x0, y0), *self._p(x1, y1)]
        if r:
            self.d.rounded_rectangle(box, radius=r * self.s, fill=fill)
        else:
            self.d.rectangle(box, fill=fill)

    def circle(self, cx, cy, rad, fill=WHITE):
        self.d.ellipse([*self._p(cx - rad, cy - rad), *self._p(cx + rad, cy + rad)], fill=fill)

    def ellipse(self, cx, cy, rx, ry, fill=WHITE):
        self.d.ellipse([*self._p(cx - rx, cy - ry), *self._p(cx + rx, cy + ry)], fill=fill)

    def line(self, pts, w=5, fill=WHITE, round_ends=True):
        self.d.line(self._pts(pts), fill=fill, width=max(1, int(w * self.s)),
                    joint="curve")
        if round_ends:
            for x, y in pts[0], pts[-1]:
                self.circle(x, y, w / 2, fill=fill)

    def arc(self, cx, cy, rad, a0, a1, w=5, fill=WHITE, steps=48):
        pts = [(cx + rad * math.cos(math.radians(a)), cy + rad * math.sin(math.radians(a)))
               for a in [a0 + (a1 - a0) * i / steps for i in range(steps + 1)]]
        self.line(pts, w=w, fill=fill)

    def ring(self, cx, cy, rad, w=5, fill=WHITE):
        self.d.ellipse([*self._p(cx - rad, cy - rad), *self._p(cx + rad, cy + rad)],
                       outline=fill, width=max(1, int(w * self.s)))

    def arrow(self, tip, back, half=7, fill=WHITE):
        """A triangular head pointing at `tip`, its base centred on `back`."""
        (tx, ty), (bx, by) = tip, back
        dx, dy = tx - bx, ty - by
        n = math.hypot(dx, dy) or 1
        px, py = -dy / n * half, dx / n * half
        self.poly([tip, (bx + px, by + py), (bx - px, by - py)], fill=fill)

    def drop(self, cx, cy, rad, fill=WHITE):
        """A teardrop: a disc with a point on top."""
        self.circle(cx, cy, rad, fill=fill)
        self.poly([(cx, cy - rad * 2.25), (cx - rad * 0.86, cy + rad * 0.2),
                   (cx + rad * 0.86, cy + rad * 0.2)], fill=fill)

    def bolt(self, cx, cy, h, fill=WHITE):
        """A lightning bolt of total height h, centred on (cx, cy)."""
        u = h / 10
        self.poly([(cx + 1.4 * u, cy - 5 * u), (cx - 2.6 * u, cy + 0.6 * u),
                   (cx - 0.1 * u, cy + 0.6 * u), (cx - 1.4 * u, cy + 5 * u),
                   (cx + 2.7 * u, cy - 0.9 * u), (cx + 0.2 * u, cy - 0.9 * u)], fill=fill)

    def ground(self, y=78, x0=16, x1=84, w=5, fill=SOFT):
        self.line([(x0, y), (x1, y)], w=w, fill=fill)


# --------------------------------------------------------------------------
# Theme glyphs
# --------------------------------------------------------------------------
def g_coal(p: Pen) -> None:
    p.poly([(26, 70), (34, 52), (50, 48), (58, 62), (46, 74)])
    p.poly([(50, 74), (60, 58), (76, 60), (80, 72), (66, 78)], fill=SOFT)
    p.poly([(30, 76), (42, 70), (56, 76), (48, 82), (34, 82)])


def g_oil_and_gas(p: Pen) -> None:
    p.drop(42, 44, 13)
    p.rect(20, 66, 80, 76, r=5)
    p.rect(30, 62, 36, 80, fill=SOFT)
    p.rect(64, 62, 70, 80, fill=SOFT)


def g_renewables(p: Pen) -> None:
    p.circle(50, 50, 17)
    for a in range(0, 360, 45):
        r = math.radians(a)
        p.line([(50 + 23 * math.cos(r), 50 + 23 * math.sin(r)),
                (50 + 33 * math.cos(r), 50 + 33 * math.sin(r))], w=6)


def g_heavy_industry(p: Pen) -> None:
    p.rect(22, 54, 78, 80, r=3)
    p.rect(60, 28, 70, 56)
    p.rect(44, 38, 52, 56, fill=SOFT)
    p.poly([(22, 54), (34, 44), (34, 54)], fill=SOFT)
    p.rect(26, 62, 74, 66, fill=SHADE)


def g_energy_transition(p: Pen) -> None:
    p.arc(50, 50, 30, 125, 415, w=6, fill=SOFT)
    p.arrow((78, 36), (70, 50), half=10, fill=SOFT)
    p.bolt(50, 50, 46)


def g_finance(p: Pen) -> None:
    p.circle(42, 44, 21)
    p.circle(42, 44, 13, fill=SHADE)
    p.ellipse(62, 72, 22, 8, fill=SOFT)
    p.rect(40, 60, 84, 72, fill=SOFT)
    p.ellipse(62, 60, 22, 8)


def g_catalog(p: Pen) -> None:
    p.ring(50, 50, 30, w=6)
    p.arc(50, 50, 30, 200, 340, w=5, fill=SOFT)
    p.arc(50, 50, 30, 20, 160, w=5, fill=SOFT)
    p.ellipse(50, 50, 13, 30, fill=None)
    p.ring(50, 50, 30, w=6)
    p.bolt(50, 50, 40)


# --------------------------------------------------------------------------
# Coal
# --------------------------------------------------------------------------
def g_coal_mines(p: Pen) -> None:
    p.poly([(20, 80), (30, 42), (70, 42), (80, 80)])
    p.poly([(36, 80), (42, 54), (58, 54), (64, 80)], fill=SHADE)
    p.line([(30, 42), (50, 28), (70, 42)], w=6, fill=SOFT)
    p.rect(46, 24, 54, 32, fill=SOFT)


def g_coal_terminals(p: Pen) -> None:
    p.line([(30, 22), (30, 70)], w=7)
    p.line([(30, 28), (72, 40)], w=6)
    p.line([(62, 37), (62, 52)], w=4, fill=SOFT)
    p.poly([(20, 74), (84, 74), (76, 84), (28, 84)])
    p.poly([(50, 72), (62, 60), (74, 72)], fill=SOFT)


def g_methane_emitters(p: Pen) -> None:
    p.ground(78, 18, 82, w=6)
    p.poly([(34, 78), (50, 66), (66, 78)], fill=SOFT)
    p.circle(44, 48, 7)
    p.circle(58, 36, 9)
    p.circle(50, 22, 5, fill=SOFT)
    p.circle(33, 32, 4, fill=SOFT)


# --------------------------------------------------------------------------
# Oil and gas
# --------------------------------------------------------------------------
def g_oil_gas_plants(p: Pen) -> None:
    p.rect(24, 40, 38, 80, r=4)
    p.rect(46, 52, 58, 80, r=4, fill=SOFT)
    p.rect(64, 34, 76, 80, r=4)
    p.rect(26, 50, 36, 54, fill=SHADE)
    p.rect(66, 46, 74, 50, fill=SHADE)
    p.poly([(70, 20), (76, 32), (64, 32)])


def g_oil_gas_extraction(p: Pen) -> None:
    p.line([(30, 78), (50, 24), (70, 78)], w=6)
    p.line([(37, 60), (63, 60)], w=5, fill=SOFT)
    p.line([(33, 70), (67, 70)], w=5, fill=SOFT)
    p.ground(82, 16, 84, w=6)
    p.drop(50, 48, 9, fill=SOFT)


def g_gas_pipelines(p: Pen) -> None:
    p.line([(16, 62), (44, 62), (56, 40), (84, 40)], w=11)
    p.rect(38, 54, 44, 70, fill=SHADE)
    p.rect(56, 32, 62, 48, fill=SHADE)
    p.circle(16, 62, 7, fill=SOFT)
    p.circle(84, 40, 7, fill=SOFT)


def g_lng_terminals(p: Pen) -> None:
    p.circle(38, 48, 17)
    p.circle(68, 54, 11, fill=SOFT)
    p.line([(30, 66), (30, 80)], w=5)
    p.line([(46, 66), (46, 80)], w=5)
    p.line([(64, 66), (64, 80)], w=4, fill=SOFT)
    p.ground(82, 16, 84, w=6)


def g_lng_carriers(p: Pen) -> None:
    p.circle(37, 40, 13)
    p.circle(63, 42, 11, fill=SOFT)
    p.rect(20, 54, 82, 60, r=2, fill=SOFT)
    p.poly([(18, 62), (84, 62), (72, 80), (30, 80)])
    p.line([(14, 88), (86, 88)], w=5, fill=SOFT)


def g_oil_ngl_pipelines(p: Pen) -> None:
    p.line([(16, 44), (40, 44), (52, 68), (84, 68)], w=11)
    p.rect(34, 36, 40, 52, fill=SHADE)
    p.rect(52, 60, 58, 76, fill=SHADE)
    p.drop(70, 36, 9, fill=SOFT)


# --------------------------------------------------------------------------
# Renewables and other power
# --------------------------------------------------------------------------
def g_solar(p: Pen) -> None:
    p.poly([(18, 72), (34, 38), (86, 38), (74, 72)])
    p.line([(26, 72), (40, 38)], w=3, fill=SHADE)
    p.line([(42, 72), (54, 38)], w=3, fill=SHADE)
    p.line([(58, 72), (68, 38)], w=3, fill=SHADE)
    p.line([(24, 60), (80, 60)], w=3, fill=SHADE)
    p.line([(20, 72), (78, 72)], w=4, fill=SOFT)
    p.circle(26, 24, 8, fill=SOFT)


def g_wind(p: Pen) -> None:
    p.poly([(46, 44), (54, 44), (57, 84), (43, 84)])
    p.circle(50, 42, 6)
    for a in (-90, 30, 150):
        r = math.radians(a)
        tip = (50 + 32 * math.cos(r), 42 + 32 * math.sin(r))
        p.arrow(tip, (50 + 6 * math.cos(r), 42 + 6 * math.sin(r)), half=5)


def g_hydropower(p: Pen) -> None:
    p.poly([(16, 24), (34, 24), (40, 84), (16, 84)])
    p.poly([(84, 24), (66, 24), (60, 84), (84, 84)])
    for y in (44, 60, 76):
        p.arc(50, y - 20, 22, 35, 145, w=5, fill=SOFT)
    p.bolt(50, 48, 36)


def g_nuclear(p: Pen) -> None:
    for a in (-90, 30, 150):
        r0, r1 = math.radians(a - 26), math.radians(a + 26)
        p.poly([(50 + 15 * math.cos(r0), 50 + 15 * math.sin(r0)),
                (50 + 32 * math.cos(r0), 50 + 32 * math.sin(r0)),
                (50 + 32 * math.cos(math.radians(a)), 50 + 32 * math.sin(math.radians(a))),
                (50 + 32 * math.cos(r1), 50 + 32 * math.sin(r1)),
                (50 + 15 * math.cos(r1), 50 + 15 * math.sin(r1))])
    p.circle(50, 50, 9)
    p.ring(50, 50, 34, w=4, fill=SOFT)


def g_geothermal(p: Pen) -> None:
    p.rect(14, 68, 86, 76, r=4)
    p.poly([(26, 76), (74, 76), (66, 88), (34, 88)], fill=SOFT)
    for x in (32, 50, 68):
        p.arc(x, 48, 9, 90, 270, w=5)
        p.arc(x, 30, 9, -90, 90, w=5)
        p.line([(x, 60), (x, 68)], w=5, fill=SOFT)


def g_bioenergy(p: Pen) -> None:
    p.poly([(50, 20), (72, 40), (50, 62), (28, 40)])
    p.line([(50, 24), (50, 80)], w=5, fill=SOFT)
    p.arc(36, 52, 16, -80, -10, w=5, fill=SOFT)
    p.arc(64, 52, 16, 190, 260, w=5, fill=SOFT)
    p.ground(84, 28, 72, w=5)


# --------------------------------------------------------------------------
# Heavy industry
# --------------------------------------------------------------------------
def g_iron_steel_plants(p: Pen) -> None:
    p.poly([(22, 20), (56, 20), (50, 46), (28, 46)])
    p.line([(22, 20), (22, 16)], w=5, fill=SOFT)
    p.poly([(44, 44), (54, 44), (66, 72), (56, 74)], fill=SOFT)
    p.poly([(40, 72), (84, 72), (78, 86), (46, 86)])
    p.rect(44, 76, 80, 80, fill=SHADE)


def g_iron_ore_mines(p: Pen) -> None:
    p.ground(26, 14, 86, w=6)
    p.poly([(14, 30), (86, 30), (74, 44), (26, 44)])
    p.poly([(26, 48), (74, 48), (64, 62), (36, 62)], fill=SOFT)
    p.poly([(36, 66), (64, 66), (56, 80), (44, 80)])


def g_cement_plants(p: Pen) -> None:
    p.poly([(18, 54), (74, 30), (80, 44), (24, 68)])
    p.circle(32, 62, 8, fill=SOFT)
    p.circle(66, 40, 8, fill=SOFT)
    p.rect(14, 74, 86, 82, r=4)
    p.poly([(72, 20), (82, 20), (78, 32), (68, 32)], fill=SOFT)


def g_chemical_plants(p: Pen) -> None:
    p.rect(20, 28, 34, 80, r=6)
    p.rect(22, 44, 32, 48, fill=SHADE)
    p.rect(22, 60, 32, 64, fill=SHADE)
    p.poly([(52, 30), (62, 30), (62, 50), (78, 76), (36, 76)])
    p.poly([(44, 62), (70, 62), (78, 76), (36, 76)], fill=SOFT)
    p.circle(58, 70, 3, fill=SHADE)


# --------------------------------------------------------------------------
# Energy transition
# --------------------------------------------------------------------------
def g_power_plants(p: Pen) -> None:
    p.rect(18, 58, 30, 82, r=3, fill=SOFT)
    p.rect(36, 44, 48, 82, r=3)
    p.rect(54, 52, 66, 82, r=3, fill=SOFT)
    p.rect(72, 34, 84, 82, r=3)
    p.bolt(51, 32, 34)


# --------------------------------------------------------------------------
# Finance and corporates
# --------------------------------------------------------------------------
def g_energy_ownership(p: Pen) -> None:
    p.rect(38, 18, 62, 34, r=4)
    p.line([(50, 34), (50, 46)], w=5, fill=SOFT)
    p.line([(24, 46), (76, 46)], w=5, fill=SOFT)
    p.line([(24, 46), (24, 56)], w=5, fill=SOFT)
    p.line([(50, 46), (50, 56)], w=5, fill=SOFT)
    p.line([(76, 46), (76, 56)], w=5, fill=SOFT)
    for x in (24, 50, 76):
        p.rect(x - 11, 56, x + 11, 74, r=4)


def g_coal_finance(p: Pen) -> None:
    p.circle(38, 40, 19)
    p.circle(38, 40, 12, fill=SHADE)
    p.poly([(44, 74), (54, 58), (72, 60), (78, 74), (62, 80)], fill=SOFT)
    p.poly([(22, 78), (36, 70), (52, 78), (44, 84), (28, 84)])


def g_gas_finance(p: Pen) -> None:
    p.circle(38, 40, 19)
    p.circle(38, 40, 12, fill=SHADE)
    p.drop(66, 66, 13, fill=SOFT)


GLYPHS = {
    "catalog": g_catalog,
    "coal": g_coal,
    "oil-and-gas": g_oil_and_gas,
    "renewables-and-other-power": g_renewables,
    "heavy-industry": g_heavy_industry,
    "energy-transition": g_energy_transition,
    "finance-and-corporates": g_finance,
    "coal-mines": g_coal_mines,
    "coal-terminals": g_coal_terminals,
    "methane-emitters": g_methane_emitters,
    "oil-gas-plants": g_oil_gas_plants,
    "oil-gas-extraction": g_oil_gas_extraction,
    "gas-pipelines": g_gas_pipelines,
    "lng-terminals": g_lng_terminals,
    "lng-carriers": g_lng_carriers,
    "oil-ngl-pipelines": g_oil_ngl_pipelines,
    "solar": g_solar,
    "wind": g_wind,
    "hydropower": g_hydropower,
    "nuclear": g_nuclear,
    "geothermal": g_geothermal,
    "bioenergy": g_bioenergy,
    "iron-steel-plants": g_iron_steel_plants,
    "iron-ore-mines": g_iron_ore_mines,
    "cement-plants": g_cement_plants,
    "chemical-plants": g_chemical_plants,
    "power-plants": g_power_plants,
    "energy-ownership": g_energy_ownership,
    "coal-finance": g_coal_finance,
    "gas-finance": g_gas_finance,
}


def render(name: str, colour: tuple[int, int, int]) -> Image.Image:
    n = SIZE * SS
    scale = n / 100
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([PAD * scale, PAD * scale, (100 - PAD) * scale, (100 - PAD) * scale],
                        radius=RADIUS * scale, fill=(*colour, 255))
    glyph = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    GLYPHS[name](Pen(ImageDraw.Draw(glyph), scale))
    # Clip the glyph to the tile, so a stroke never bleeds past the rounded edge.
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [PAD * scale, PAD * scale, (100 - PAD) * scale, (100 - PAD) * scale],
        radius=RADIUS * scale, fill=255)
    img.alpha_composite(Image.composite(glyph, Image.new("RGBA", (n, n), (0, 0, 0, 0)), mask))
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def wanted() -> list[tuple[str, tuple[int, int, int]]]:
    """Every icon to draw: the root, each theme, each collection."""
    reg = registry()
    out = [("catalog", ROOT_COLOUR)]
    out += [(th["slug"], THEME_COLOUR[th["slug"]]) for th in reg["themes"]]
    out += [(t["id"], THEME_COLOUR[t["theme"]]) for t in reg["collections"]
            if t["id"] in GLYPHS]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet", action="store_true",
                    help="also write staging/icon-sheet.png for review")
    args = ap.parse_args()

    out = CATALOG / "_assets" / "icons"
    out.mkdir(parents=True, exist_ok=True)
    items = wanted()
    images = []
    for name, colour in items:
        img = render(name, colour)
        img.save(out / f"{name}.png", optimize=True)
        images.append((name, img))
    missing = [t["id"] for t in registry()["collections"] if t["id"] not in GLYPHS]
    print(f"wrote {len(images)} icon(s) to {out}")
    if missing:
        print(f"note   no glyph yet for: {', '.join(missing)}")

    if args.sheet:
        cols, cell = 8, 128
        rows = (len(images) + cols - 1) // cols
        for bg in ((245, 245, 245), (24, 24, 26)):
            sheet = Image.new("RGB", (cols * cell, rows * cell), bg)
            for i, (_, img) in enumerate(images):
                sheet.paste(img.resize((cell - 16, cell - 16), Image.LANCZOS),
                            ((i % cols) * cell + 8, (i // cols) * cell + 8),
                            img.resize((cell - 16, cell - 16), Image.LANCZOS))
            tag = "light" if bg[0] > 128 else "dark"
            path = ROOT / "staging" / f"icon-sheet-{tag}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(path)
            print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
