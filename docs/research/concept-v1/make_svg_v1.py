#!/usr/bin/env python3
"""Draw the G8-64 readable contour gauge on its reader board, true scale in mm.

Everything that matters is a parameter here; the SVG is regenerated from them.
Board coordinates: x = 0 at the left edge of the active width, y = 0 at the
board's top edge, y grows downward (SVG convention).
"""
import math, pathlib

# ---- parameters (mm) -------------------------------------------------------
INCH = 25.4
LANES = 64                     # pins
PITCH = INCH / 8               # 3.175 mm: 8 pins per inch, 64 pins = 8.000"
ACTIVE = LANES * PITCH         # 203.2
PIN_W = 2.0                    # visible pin width (X)
RIB = PITCH - PIN_W            # 1.175 comb rib in the frame (>= 1 mm, prints)
TRAVEL = 60.0                  # tip extension range 0..60
FRAME_D = 26.0                 # frame depth along the pins (Y)
TAIL_MIN = 6.0                 # tail always sticks out this far
PIN_L = TRAVEL + FRAME_D + TAIL_MIN   # 92
EAR = 18.0                     # frame end beyond active width
MARGIN = 23.4                  # board side margin
BOARD_W = ACTIVE + 2 * MARGIN  # 250
DATUM_Y = 82.0                 # frame front edge = tip extension zero
FRAME_BACK = DATUM_Y + FRAME_D
TAIL0_Y = FRAME_BACK + TAIL_MIN + TRAVEL   # tail end when extension = 0
BOARD_H = 208.0
MARK = 14.0                    # fiducial size

PEG_Y = DATUM_Y + FRAME_D - 3.6       # register pegs in the ears' back corners
RULER_Y0, RULER_Y1 = DATUM_Y + 4.5, DATUM_Y + 19.5   # black lock bar = ruler

def tip_y(p):  return DATUM_Y - p
def tail_y(p): return TAIL0_Y - p
def lane_x(i): return (i + 0.5) * PITCH

# ---- an example profile: a crown-moulding-like ogee with a fillet and step --
def profile(x):
    u = x / ACTIVE
    base = 8 + 30 * (0.5 - 0.5 * math.cos(math.pi * min(1, u / 0.55)))   # cove rise
    ogee = 10 * math.sin(2 * math.pi * max(0, (u - 0.55)) / 0.45) if u > 0.55 else 0
    step = 9 if u > 0.80 else 0
    bead = 3.5 * math.exp(-((u - 0.22) / 0.035) ** 2)
    return round((base + ogee + step + bead) * 2) / 2        # to 0.5 mm

P = [profile(lane_x(i)) for i in range(LANES)]

def pin_color(i):
    if i % 8 == 0: return "#c8102e"      # red: every inch
    if i % 8 == 4: return "#1f5fbf"      # blue: every half inch
    return "#1b1b1b"                     # black

# ---- svg helpers -------------------------------------------------------------
out = []
def add(s): out.append(s)
def rect(x, y, w, h, **a):
    add(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" {attrs(a)}/>')
def line(x1, y1, x2, y2, **a):
    add(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" {attrs(a)}/>')
def text(x, y, s, **a):
    add(f'<text x="{x:.3f}" y="{y:.3f}" {attrs(a)}>{s}</text>')
def attrs(a):
    return " ".join(f'{"xml:space" if k == "xml_space" else k.replace("_", "-")}="{v}"' for k, v in a.items())

# fiducial: 6x6 cell marker with black border and a 4x4 id payload (placeholder
# for a real ArUco 4x4 marker, which the label generator would place here)
IDS = {0: "1011010011100110", 1: "0110101100011011", 2: "1100011010110101", 3: "0011110101001110"}
def fiducial(cx, cy, mid):
    c = MARK / 6
    x0, y0 = cx - MARK / 2, cy - MARK / 2
    rect(x0 - c * 0.5, y0 - c * 0.5, MARK + c, MARK + c, fill="#fff")
    rect(x0, y0, MARK, MARK, fill="#000")
    for k, b in enumerate(IDS[mid]):
        if b == "1":
            r, q = divmod(k, 4)
            rect(x0 + (q + 1) * c, y0 + (r + 1) * c, c, c, fill="#fff")
    text(cx, cy + MARK / 2 + 3.2, f"ID {mid}", font_size=2.4, text_anchor="middle", fill="#555")

# ---- the reader board ------------------------------------------------------
def board(ox, oy):
    add(f'<g transform="translate({ox} {oy})">')
    L, R = -MARGIN, ACTIVE + MARGIN
    rect(L, 0, BOARD_W, BOARD_H, fill="#fbfaf6", stroke="#9a9a9a", stroke_width=0.4, rx=3)

    # decade bands (alternate tint every 10 mm of extension) in both zones
    for zone in ("tip", "tail"):
        for d in range(0, int(TRAVEL), 10):
            y1 = tip_y(d + 10) if zone == "tip" else tail_y(d + 10)
            fill = "#eef4fb" if (d // 10) % 2 == 0 else "#fbfaf6"
            rect(0, y1, ACTIVE, 10, fill=fill)
    # grid lines: 1 mm fine, 5 mm medium, 10 mm bold
    for zone, f in (("tip", tip_y), ("tail", tail_y)):
        for p in range(0, int(TRAVEL) + 1):
            y = f(p)
            w, col = (0.10, "#9fc3e8") if p % 5 else ((0.35, "#2f6db5") if p % 10 == 0 else (0.2, "#5d93cf"))
            line(0, y, ACTIVE, y, stroke=col, stroke_width=w)
        # lane boundaries
        ya, yb = (f(TRAVEL), f(0))
        for i in range(LANES + 1):
            strong = i % 8 == 0
            line(i * PITCH, ya, i * PITCH, yb, stroke="#7aa6d6" if strong else "#cfe0f2",
                 stroke_width=0.3 if strong else 0.08)
        # row labels both sides, every 5
        for p in range(0, int(TRAVEL) + 1, 5):
            y = f(p) + 1.0
            big = p % 10 == 0
            fs = 3.0 if big else 2.2
            fw = "700" if big else "400"
            text(-1.4, y, p, font_size=fs, font_weight=fw, text_anchor="end", fill="#1d4f8c")
            text(ACTIVE + 1.4, y, p, font_size=fs, font_weight=fw, fill="#1d4f8c")

    # lane numbers outside both zones; inch numbers on the inch lines
    for zone_y in (tip_y(TRAVEL) - 2.2, tail_y(0) + 4.0):
        for i in range(LANES):
            n = i + 1
            if n % 2 == 1 or n % 8 == 0:
                col = pin_color(i)
                text(lane_x(i), zone_y, n, font_size=1.75, text_anchor="middle", fill=col,
                     font_weight="700" if i % 4 == 0 else "400")
    for k in range(9):
        x = k * INCH
        text(x, tip_y(TRAVEL) - 5.6, f'{k}"', font_size=3.0, font_weight="700", text_anchor="middle", fill="#333")
        text(x, tail_y(0) + 8.6, f'{k}"', font_size=3.0, font_weight="700", text_anchor="middle", fill="#333")

    # axis captions
    text(-12.5, (tip_y(TRAVEL) + tip_y(0)) / 2, "TIP EXTENSION mm", font_size=2.4, fill="#1d4f8c",
         text_anchor="middle", transform=f"rotate(-90 {-12.5} {(tip_y(TRAVEL) + tip_y(0)) / 2})")
    text(-12.5, (tail_y(TRAVEL) + tail_y(0)) / 2, "TIP EXTENSION mm (read at tail)", font_size=2.4,
         fill="#1d4f8c", text_anchor="middle",
         transform=f"rotate(-90 {-12.5} {(tail_y(TRAVEL) + tail_y(0)) / 2})")

    # fiducials in the four corners
    fx = (L + MARK / 2 + 2.5, R - MARK / 2 - 2.5)
    fy = (MARK / 2 + 3.5, BOARD_H - MARK / 2 - 6.5)
    fiducial(fx[0], fy[0], 0); fiducial(fx[1], fy[0], 1)
    fiducial(fx[0], fy[1], 3); fiducial(fx[1], fy[1], 2)

    # register pegs (frame drops onto these)
    for px in (-EAR / 2, ACTIVE + EAR / 2):
        add(f'<circle cx="{px:.3f}" cy="{PEG_Y:.3f}" r="1.6" fill="#666"/>')

    # self-describing calibration text (the photo carries its own key)
    cal = [
        "G8-64 CONTOUR GAUGE  ·  64 lanes  ·  pitch 3.175 mm (1/8 in)  ·  lane n centre x = (n - 0.5) × 3.175 mm",
        "Value = tip extension in mm past the frame's front edge. Read each lane at its TIP (upper grid) and at its TAIL (lower grid); the two must agree.",
        "Red pin = lane 1, 9, 17 … (every inch)   Blue pin = lane 5, 13, 21 … (every half inch)   Fiducial centres: ID0 top-left, ID1 top-right, ID2 bottom-right, ID3 bottom-left.",
    ]
    for k, s in enumerate(cal):
        text(ACTIVE / 2, BOARD_H - 12.6 + k * 3.4, s, font_size=2.15, text_anchor="middle", fill="#333")

    # ---- the gauge (sits on the board) ----
    # copied profile (the surface the tips touched), faint
    pts = " ".join(f"{lane_x(i):.3f},{tip_y(P[i]):.3f}" for i in range(LANES))
    ex = f"0,{tip_y(P[0]):.3f} {pts} {ACTIVE:.3f},{tip_y(P[-1]):.3f}"
    add(f'<polyline points="{ex} {ACTIVE:.3f},{tip_y(TRAVEL + 3):.3f} 0,{tip_y(TRAVEL + 3):.3f}" '
        f'fill="#c9a77a" fill-opacity="0.18" stroke="none"/>')
    # pins
    for i in range(LANES):
        x = lane_x(i) - PIN_W / 2
        ty = tip_y(P[i]); by = tail_y(P[i])
        r = PIN_W / 2
        d = (f"M{x:.3f},{by:.3f} L{x:.3f},{ty + r:.3f} A{r},{r} 0 0 1 {x + PIN_W:.3f},{ty + r:.3f} "
             f"L{x + PIN_W:.3f},{by:.3f} Z")
        add(f'<path d="{d}" fill="{pin_color(i)}"/>')
    # profile line through the contact points
    add(f'<polyline points="{pts}" fill="none" stroke="#c46a00" stroke-width="0.35" '
        f'stroke-dasharray="1.2 0.8" opacity="0.9"/>')
    # frame body (light PLA), covers the pins between the two edges
    rect(-EAR, DATUM_Y, ACTIVE + 2 * EAR, FRAME_D, fill="#d9d6cf", stroke="#8c8880", stroke_width=0.35, rx=2)
    # comb ribs visible at both edges
    for i in range(LANES + 1):
        for yy in (DATUM_Y, FRAME_BACK - 2.0):
            rect(i * PITCH - RIB / 2, yy, RIB, 2.0, fill="#bdb9b0")
    # lock bar = black ruler. Inch scale on the tip side: 1/8 in ticks fall on the
    # gaps between pins, so the ruler and the lanes agree. Millimetres on the tail side.
    rect(-EAR + 1.5, RULER_Y0, ACTIVE + 2 * EAR - 3, RULER_Y1 - RULER_Y0, fill="#1b1b1b", rx=1.5)
    for k in range(0, 8 * 16 + 1):
        x = k * INCH / 16
        L_ = 4.0 if k % 16 == 0 else 3.0 if k % 8 == 0 else 2.2 if k % 2 == 0 else 1.3
        line(x, RULER_Y0, x, RULER_Y0 + L_, stroke="#fff", stroke_width=0.22 if k % 2 == 0 else 0.15)
        if k % 16 == 0:
            text(x + 0.6, RULER_Y0 + 6.6, k // 16, font_size=2.6, font_weight="700", fill="#fff")
    for m in range(0, int(ACTIVE) + 1):
        L_ = 3.0 if m % 10 == 0 else 2.0 if m % 5 == 0 else 1.2
        line(m, RULER_Y1, m, RULER_Y1 - L_, stroke="#fff", stroke_width=0.15)
        if m % 10 == 0:
            text(m + 0.4, RULER_Y1 - 3.4, m // 10, font_size=1.9, fill="#fff")
    text(-0.8, RULER_Y0 + 5.0, "inch", font_size=1.7, text_anchor="end", fill="#fff")
    text(-0.8, RULER_Y1 - 2.0, "cm", font_size=1.7, text_anchor="end", fill="#fff")
    text(ACTIVE + 0.8, RULER_Y0 + 5.0, "G8-64", font_size=1.5, text_anchor="start", fill="#fff", font_weight="700")
    # knurled thumbscrews at the ends of the bar, outside the active width
    for sx in (-EAR / 2 - 1, ACTIVE + EAR / 2 + 1):
        add(f'<circle cx="{sx:.3f}" cy="{(RULER_Y0 + RULER_Y1) / 2 + 1.2:.3f}" r="3.3" fill="#b8b8b8" stroke="#777" stroke-width="0.3" stroke-dasharray="0.5 0.35"/>')
        add(f'<circle cx="{sx:.3f}" cy="{(RULER_Y0 + RULER_Y1) / 2 + 1.2:.3f}" r="1.1" fill="#777"/>')
    for px in (-EAR / 2, ACTIVE + EAR / 2):
        add(f'<circle cx="{px:.3f}" cy="{PEG_Y:.3f}" r="1.9" fill="#fbfaf6" stroke="#666" stroke-width="0.3"/>')
        add(f'<circle cx="{px:.3f}" cy="{PEG_Y:.3f}" r="1.6" fill="#666"/>')
    add('</g>')

# ---- zoom detail -------------------------------------------------------------
def detail(ox, oy, scale, i0, i1, zone):
    """Magnified window over lanes i0..i1 around the tails or tips."""
    f = tail_y if zone == "tail" else tip_y
    ps = [P[i] for i in range(i0, i1 + 1)]
    ylo = (f(max(ps)) - 4) if zone == "tail" else (f(max(ps)) - 4)
    yhi = (f(min(ps)) + 4)
    x0, x1 = i0 * PITCH - 6, (i1 + 1) * PITCH + 2
    w, h = (x1 - x0), (yhi - ylo)
    add(f'<g transform="translate({ox} {oy})">')
    add(f'<clipPath id="clip{zone}"><rect x="0" y="0" width="{w * scale:.3f}" height="{h * scale:.3f}"/></clipPath>')
    rect(0, 0, w * scale, h * scale, fill="#fbfaf6")
    add(f'<g clip-path="url(#clip{zone})"><g transform="scale({scale}) translate({-x0:.3f} {-ylo:.3f})">')
    for p in range(0, int(TRAVEL) + 1):
        y = f(p)
        if p % 10 == 0 or True:
            pass
    # bands + grid
    for d in range(0, int(TRAVEL), 10):
        y1 = f(d + 10) if zone == "tail" else f(d + 10)
        rect(0, min(f(d), f(d + 10)), ACTIVE, 10, fill="#eef4fb" if (d // 10) % 2 == 0 else "#fbfaf6")
    for p in range(0, int(TRAVEL) + 1):
        y = f(p)
        w_, col = (0.06, "#9fc3e8") if p % 5 else ((0.2, "#2f6db5") if p % 10 == 0 else (0.12, "#5d93cf"))
        line(0, y, ACTIVE, y, stroke=col, stroke_width=w_)
        if p % 5 == 0:
            text(x0 + 4.6, y + 0.45, p, font_size=1.3, text_anchor="end", fill="#1d4f8c",
                 font_weight="700" if p % 10 == 0 else "400")
    for i in range(i0, i1 + 1):
        x = lane_x(i) - PIN_W / 2
        r = PIN_W / 2
        if zone == "tail":
            by = tail_y(P[i])
            add(f'<rect x="{x:.3f}" y="{FRAME_BACK:.3f}" width="{PIN_W}" height="{by - FRAME_BACK:.3f}" fill="{pin_color(i)}"/>')
            text(lane_x(i), by + 1.6, f"{P[i]:g}", font_size=0.95, text_anchor="middle", fill="#c46a00", font_weight="700")
            text(lane_x(i), ylo + 1.3, i + 1, font_size=0.95, text_anchor="middle", fill=pin_color(i), font_weight="700")
        else:
            ty = tip_y(P[i])
            d = (f"M{x:.3f},{DATUM_Y:.3f} L{x:.3f},{ty + r:.3f} A{r},{r} 0 0 1 {x + PIN_W:.3f},{ty + r:.3f} "
                 f"L{x + PIN_W:.3f},{DATUM_Y:.3f} Z")
            add(f'<path d="{d}" fill="{pin_color(i)}"/>')
            text(lane_x(i), ty - 0.8, f"{P[i]:g}", font_size=0.95, text_anchor="middle", fill="#c46a00", font_weight="700")
    add('</g></g>')
    rect(0, 0, w * scale, h * scale, fill="none", stroke="#555", stroke_width=0.4)
    add('</g>')
    return w * scale, h * scale

# ---- section through the frame ----------------------------------------------
def section(ox, oy, s):
    """Cross-section across three lanes: comb, pins, TPU pad, lock bar (scale s)."""
    add(f'<g transform="translate({ox} {oy}) scale({s})">')
    D = 6.0   # pin depth into the photo
    base_t, wall = 1.6, 1.6
    n = 4
    W = n * PITCH
    rect(-1, 0, W + 2, base_t, fill="#d9d6cf", stroke="#8c8880", stroke_width=0.08)
    for i in range(n + 1):
        rect(i * PITCH - RIB / 2, base_t, RIB, D * 0.55, fill="#bdb9b0", stroke="#8c8880", stroke_width=0.06)
    for i in range(n):
        rect(lane_x(i) - PIN_W / 2, base_t + 0.1, PIN_W, D, fill=pin_color(0 if i == 0 else 1), rx=0.15)
    rect(-1, base_t + D + 0.15, W + 2, 1.0, fill="#4a9a6a")                        # TPU pad
    rect(-1, base_t + D + 1.15, W + 2, 2.4, fill="#1b1b1b")  # lock bar
    t = dict(font_size=0.42, fill="#333")
    text(W + 2.6, base_t / 2 + 0.3, "frame floor", **t)
    text(W + 2.6, base_t + 2, "comb rib 1.175", **t)
    text(W + 2.6, base_t + 4.4, "pin 2.0 × 6.0", **t)
    text(W + 2.6, base_t + D + 0.95, "TPU pad", **t)
    text(W + 2.6, base_t + D + 2.7, "lock bar = ruler (black)", **t)
    add('</g>')

# ---- page --------------------------------------------------------------------
PAGE_W, PAGE_H = 470, 330
add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PAGE_W} {PAGE_H}" width="{PAGE_W * 3.6:.0f}" '
    f'height="{PAGE_H * 3.6:.0f}" font-family="Helvetica, Arial, sans-serif">')
rect(0, 0, PAGE_W, PAGE_H, fill="#ffffff")
text(10, 12, "G8-64 — a contour gauge built to be read from a photo", font_size=6.4, font_weight="700", fill="#222")
text(10, 18.5, "Reader board shown at true scale (mm). Example capture: a crown-moulding style profile. "
     "Pins printed in three colours on three plates; board label laser-printed.", font_size=3.0, fill="#555")

BX, BY = 10 + MARGIN, 26
board(BX, BY)

# right column
RX = 10 + BOARD_W + 12
text(RX, 30, "Zoom ×3 — tails of lanes 15–24 (what gets read)", font_size=3.2, font_weight="700", fill="#222")
w, h = detail(RX, 33, 3.0, 14, 23, "tail")
text(RX, 33 + h + 4.5, "Orange = value read for each lane. Tail end square and crisp, sitting on a 1 mm grid;", font_size=2.5, fill="#444")
text(RX, 33 + h + 8.0, "row labels every 5 mm, alternating 10 mm bands so the decade can't be misread.", font_size=2.5, fill="#444")

sy = 33 + h + 16
text(RX, sy, "Section through the frame (×8)", font_size=3.2, font_weight="700", fill="#222")
section(RX + 4, sy + 4, 8.0)

ty = sy + 102
text(RX, ty, "Readout (lane : extension mm)", font_size=3.2, font_weight="700", fill="#222")
rows = [P[k:k + 8] for k in range(0, LANES, 8)]
for r, vals in enumerate(rows):
    s = "  ".join(f"{r * 8 + j + 1:>2}:{v:<4g}" for j, v in enumerate(vals))
    text(RX, ty + 5 + r * 3.6, s, font_size=2.6, fill="#333", font_family="Menlo, monospace", xml_space="preserve")
text(RX, ty + 5 + 8 * 3.6 + 2, "x_n = (n − 0.5) × 3.175 mm,  z_n = value  →  64-point profile, CSV / DXF / SolidCraft sketch",
     font_size=2.3, fill="#555")

add('</svg>')
path = pathlib.Path(__file__).with_name("g8-64_reader_board.svg")
path.write_text("\n".join(out))
print(path, f"pins {PIN_L} mm long, board {BOARD_W:.1f} x {BOARD_H} mm, active {ACTIVE:.1f} mm, rib {RIB:.3f}")
