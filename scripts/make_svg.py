#!/usr/bin/env python3
"""Drawings for the G8-64 gauge, from the same parameters as the CAD (generate.py).

  print/paper/g8-64_label.svg + .pdf
                      the board's paper label, ACTUAL SIZE on a US Letter page
                      (print at 100 %, no scaling; check the 100 mm bar). The frame
                      pocket is cut out. Corner targets are ArUco DICT_4X4_50 ids 0-3.
  print/paper/g8-64_board.json
                      where the targets' corners are on the board (mm), for a reading script.
  docs/g8-64_overview.svg
                      the board with the gauge on it, a zoom and the readout.

  python3 make_svg.py [--lanes 16]      (--lanes 16: the G2-16 test gauge's files)

The PDF is printed by headless Google Chrome (set CHROME to its executable if it isn't in the usual
place); without Chrome the SVGs are still written.

Board coordinates are the CAD's world X, Y (mm). SVG: sx = X + margin_x, sy = board_front - Y.
(docs/research/concept-v1 has the first concept drawing.)
"""
import json, os, pathlib, shutil, subprocess, tempfile
import generate as gen
from assembly import profile

V = gen.V
HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
PAPER, DOCS = ROOT / "print" / "paper", ROOT / "docs"
PAGE_W, PAGE_H = 279.4, 215.9                     # US Letter, landscape
INCH = 25.4
PITCH, LANES = V["pitch"], int(V["lanes"])
ACTIVE, MX = V["active"], V["margin_x"]
BW, BH = ACTIVE + 2 * MX, V["board_front"] + V["board_back"]
FD, TRAVEL = V["frame_d"], V["travel"]
REST = V["rest"]                                  # tip Y with the pin pushed fully back (its fin clears the frame)
TAIL0 = REST - V["pin_l"]                         # tail end Y at value 0
CHISEL = V["pin_h"] - V["flat"]                   # tail chisel length (seen from above)
FIN_RUN = V["fin_run"]                            # the fin's leaning front face (seen from above)
EAR, CLR = V["ear"], V["pocket_clr"]
MARK = 14.0
INCHES = int(ACTIVE / INCH + 1e-6)
NAME, PREFIX = gen.NAME, gen.PREFIX
P = [profile(i) for i in range(LANES)]

def sx(X): return X + MX
def sy(Y): return V["board_front"] - Y
def tip_y(p): return REST + p              # world Y of a tip point at value p
def tail_y(p): return TAIL0 + p
def lane_x(i): return (i + 0.5) * PITCH

def pin_color(i):
    return "#c8102e" if i % 8 == 0 else "#1f5fbf" if i % 8 == 4 else "#1b1b1b"

class Svg:
    def __init__(self): self.out = []
    def add(self, s): self.out.append(s)
    def a(self, d):
        return " ".join(f'{"xml:space" if k == "xml_space" else k.replace("_", "-")}="{v}"' for k, v in d.items())
    def rect(self, x, y, w, h, **k): self.add(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" {self.a(k)}/>')
    def line(self, x1, y1, x2, y2, **k): self.add(f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" {self.a(k)}/>')
    def text(self, x, y, s, **k): self.add(f'<text x="{x:.3f}" y="{y:.3f}" {self.a(k)}>{s}</text>')
    def circle(self, x, y, r, **k): self.add(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r:.3f}" {self.a(k)}/>')

# corner targets: ArUco DICT_4X4_50 ids 0-3, inner 4x4 bits row by row, 1 = white
# (from cv2.aruco.generateImageMarker; 6x6 cells with the black border, one white cell of quiet zone)
IDS = {0: "1011010100110010", 1: "0000111110011010", 2: "0011001100101101", 3: "1001100101000110",
       4: "0101010010011110", 5: "0111100111001101", 6: "1001111000101110", 7: "1100010011110010"}
ID0 = 4 if gen.V3 else 0     # a v3 label has targets 4-7, so a photo says which pins it shows
TARGETS = {}          # id -> its corners in board mm (CAD X, Y), in ArUco order: TL, TR, BR, BL as printed
def target(g, cx, cy, mid):
    c = MARK / 6
    x0, y0 = cx - MARK / 2, cy - MARK / 2
    TARGETS[mid] = [[round(x - MX, 3), round(V["board_front"] - y, 3)]
                    for x, y in ((x0, y0), (x0 + MARK, y0), (x0 + MARK, y0 + MARK), (x0, y0 + MARK))]
    g.rect(x0 - c, y0 - c, MARK + 2 * c, MARK + 2 * c, fill="#fff")
    g.rect(x0, y0, MARK, MARK, fill="#000")
    for k, b in enumerate(IDS[mid]):
        if b == "1":
            r, q = divmod(k, 4)
            g.rect(x0 + (q + 1) * c, y0 + (r + 1) * c, c, c, fill="#fff")
    g.text(cx, cy + MARK / 2 + 3.0, f"ID {mid}", font_size=2.2, text_anchor="middle", fill="#555")

def board_face(g):
    """Everything printed on the label, in board coordinates (mm)."""
    g.rect(0, 0, BW, BH, fill="#fbfaf6")
    for zone, f in (("tip", tip_y), ("tail", tail_y)):
        for d in range(0, int(TRAVEL), 10):
            g.rect(sx(0), sy(f(d + 10)), ACTIVE, 10, fill="#eef4fb" if (d // 10) % 2 == 0 else "#fbfaf6")
        for p in range(0, int(TRAVEL) + 1):
            y = sy(f(p))
            w, col = (0.10, "#9fc3e8") if p % 5 else ((0.35, "#2f6db5") if p % 10 == 0 else (0.2, "#5d93cf"))
            g.line(sx(0), y, sx(ACTIVE), y, stroke=col, stroke_width=w)
        ya, yb = sy(f(TRAVEL)), sy(f(0))
        for i in range(LANES + 1):
            strong = i % 8 == 0
            g.line(sx(i * PITCH), ya, sx(i * PITCH), yb, stroke="#7aa6d6" if strong else "#d3e3f3",
                   stroke_width=0.3 if strong else 0.08)
        for p in range(0, int(TRAVEL) + 1, 5):
            y = sy(f(p)) + (1.0 if zone == "tail" else -0.5)   # tip side: above the line (0 is the rest line)
            big = p % 10 == 0
            kw = dict(font_size=3.0 if big else 2.2, font_weight="700" if big else "400", fill="#1d4f8c")
            g.text(sx(0) - 1.4, y, p, text_anchor="end", **kw)
            g.text(sx(ACTIVE) + 1.4, y, p, **kw)
        mid = (sy(f(TRAVEL)) + sy(f(0))) / 2
        cap = "TRAVEL mm" + ("  (read at the tip point)" if zone == "tip" else "  (read at the tail)")
        g.text(sx(-10.5), mid, cap, font_size=2.3, fill="#1d4f8c", text_anchor="middle",
               transform=f"rotate(-90 {sx(-10.5):.3f} {mid:.3f})")
    # lane numbers just past each grid, inch marks beyond them
    for yy, yi in ((sy(tip_y(TRAVEL)) - 2.0, sy(tip_y(TRAVEL)) - 5.2), (sy(tail_y(0)) + 3.6, sy(tail_y(0)) + 8.0)):
        for i in range(LANES):
            n = i + 1
            if n % 2 == 1 or n % 8 == 0:
                g.text(sx(lane_x(i)), yy, n, font_size=1.7, text_anchor="middle", fill=pin_color(i),
                       font_weight="700" if i % 4 == 0 else "400")
        for k in range(INCHES + 1):
            g.text(sx(k * INCH), yi, f'{k}"', font_size=2.8, font_weight="700", text_anchor="middle", fill="#333")
    fx = (MARK / 2 + 2.5, BW - MARK / 2 - 2.5)          # 2.5 mm from the edge: room for the quiet zone
    fy = (MARK / 2 + 2.5, BH - MARK / 2 - 5.5)
    target(g, fx[0], fy[0], ID0); target(g, fx[1], fy[0], ID0 + 1); target(g, fx[0], fy[1], ID0 + 3)
    target(g, fx[1], fy[1], ID0 + 2)
    cal = [
        f"{NAME} · {LANES} lanes · pitch 3.175 mm (1/8 in) · lane n centre x = (n − 0.5) × 3.175 mm from the ruler's 0",
        "Value = travel in mm from rest (pin pushed fully back), read where each pin meets the paper: "
        "its tip point (upper grid) or its tail chisel (lower grid); both must agree.",
        "Red pin = lanes 1, 9, 17 … (each inch) · Blue pin = lanes 5, 13, 21 … (each half inch) · Corner targets "
        "ID0 top left, ID1 top right, ID2 bottom right, ID3 bottom left.",
    ]
    fs = 2.05
    if BW < 150:            # narrow board: short lines that stay between the bottom targets
        cal = [f"{NAME} · {LANES} lanes · pitch 3.175 mm (1/8 in)", "lane n centre x = (n − 0.5) × 3.175 mm",
               "Value = travel in mm from rest (pushed fully back)", "read at the tip point or tail chisel: both agree",
               "Red = lanes 1, 9 (inches) · Blue = 5, 13 (half inches)", "Targets: ID0 TL · ID1 TR · ID2 BR · ID3 BL"]
        fs = 1.9
    y0 = sy(tail_y(0)) + 12.0
    for k, s in enumerate(cal):
        g.text(BW / 2, y0 + k * (fs + 1.15), s, font_size=fs, text_anchor="middle", fill="#333")

def pocket_rect():
    x0, x1 = sx(-EAR - CLR), sx(ACTIVE + EAR + CLR)
    y0, y1 = sy(CLR), sy(-FD - CLR)
    return x0, y0, x1 - x0, y1 - y0

def bar_scale(g):
    """The scale engraved in the lock bar's top (wax-filled), as generate.py cuts it: inch, 1/2, 1/4 on the
    front edge, cm and 5 mm on the back edge, 0 = lane 1's left edge."""
    col = "#d9d6cf"
    fs = V["num_h"] / 0.716                    # font size for that cap height
    for k in range(0, int(V["lanes"] / 2) + 1):          # quarter inches
        L = V["tick_1"] if k % 4 == 0 else V["tick_2"] if k % 2 == 0 else V["tick_4"]
        g.line(sx(k * INCH / 4), sy(0), sx(k * INCH / 4), sy(-L), stroke=col, stroke_width=V["tick_w"])
    for m in range(0, int(ACTIVE // 5) * 5 + 1, 5):
        L = V["tick_1"] if m % 10 == 0 else V["tick_2"]
        g.line(sx(m), sy(-FD), sx(m), sy(-FD + L), stroke=col, stroke_width=V["tick_w"])
    kw = dict(font_size=f"{fs:.2f}", font_weight="700", fill=col, text_anchor="middle")
    y_in = sy(-(V["tick_1"] + 0.8 + V["num_h"]))
    y_cm = sy(-FD + V["tick_1"] + 0.8)
    for k in range(INCHES + 1):
        g.text(sx(k * INCH), y_in, k, **kw)
    for k in range(int(ACTIVE // 10) + 1):
        g.text(sx(k * 10), y_cm, k, **kw)
    small = dict(font_size=f"{3 / 0.716:.2f}", font_weight="700", fill=col)
    g.text(sx(1), sy(-(V["tick_1"] + 0.8 + V["num_h"] + 0.7 + 3)), "in", **small)
    g.text(sx(1), sy(-FD + V["tick_1"] + 0.8 + V["num_h"] + 0.7), "cm", **small)

def label():
    page_w, page_h = PAGE_W, PAGE_H
    ox, oy = (page_w - BW) / 2, (page_h - BH) / 2
    g = Svg()
    g.add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_w}mm" height="{page_h}mm" '
          f'viewBox="0 0 {page_w} {page_h}" font-family="Helvetica, Arial, sans-serif">')
    g.add('<style>@page { size: 279.4mm 215.9mm; margin: 0 } html, body { margin: 0 }</style>')
    g.add(f'<g transform="translate({ox:.3f} {oy:.3f})">')
    board_face(g)
    x, y, w, h = pocket_rect()
    g.rect(x, y, w, h, fill="#ffffff")
    g.text(x + w / 2, y + h / 2 + 1.2, "CUT OUT the frame pocket on the dashed line", font_size=3, text_anchor="middle",
           fill="#888")
    g.rect(x, y, w, h, fill="none", stroke="#444", stroke_width=0.25, stroke_dasharray="2 1")
    g.rect(0, 0, BW, BH, fill="none", stroke="#999", stroke_width=0.2)      # trim line
    g.add('</g>')
    # 100 mm check bar, upright in the left margin (the board nearly fills the page's height)
    bx, by0 = ox / 2, (page_h - 100) / 2
    g.line(bx, by0, bx, by0 + 100, stroke="#000", stroke_width=0.3)
    for t in (0, 50, 100):
        g.line(bx - 1.2, by0 + t, bx + 1.2, by0 + t, stroke="#000", stroke_width=0.3)
    g.text(bx - 2.2, page_h / 2, "100 mm: measure to check the print is actual size", font_size=2.0, fill="#000",
           text_anchor="middle", transform=f"rotate(-90 {bx - 2.2:.3f} {page_h / 2:.3f})")
    g.add('</svg>')
    PAPER.mkdir(parents=True, exist_ok=True)
    (PAPER / f"{PREFIX}_label.svg").write_text("\n".join(g.out))

def gauge(g):
    """Frame, pins and lock bar seen from above, on the board."""
    for i in range(LANES):
        x = sx(lane_x(i) - V["pin_w"] / 2)
        ty, by = sy(tip_y(P[i])), sy(tip_y(P[i]) - V["pin_l"])
        g.rect(x, ty, V["pin_w"], by - ty, fill=pin_color(i))
        g.rect(x, ty, V["pin_w"], FIN_RUN, fill="#ffffff", fill_opacity="0.28")      # fin front face, lighter
        g.rect(x, by - CHISEL, V["pin_w"], CHISEL, fill="#ffffff", fill_opacity="0.28")  # tail chisel
    pts = " ".join(f"{sx(lane_x(i)):.3f},{sy(P[i]):.3f}" for i in range(LANES))
    g.add(f'<polyline points="{pts}" fill="none" stroke="#c46a00" stroke-width="0.35" stroke-dasharray="1.2 0.8"/>')
    fx0, fx1 = sx(-EAR), sx(ACTIVE + EAR)
    g.rect(fx0, sy(0), fx1 - fx0, FD, fill="#d6d1c7", stroke="#8c8880", stroke_width=0.3, rx=2)
    # lock bar: its ruler top covers the frame's depth
    g.rect(sx(-EAR + 0.5), sy(0), V["bar_len"], FD, fill="#1d1d1d", rx=2)
    bar_scale(g)
    for X in (-EAR / 2, ACTIVE + EAR / 2):       # washer and wingnut, wings front to back
        cx, cy = sx(X), sy(-FD / 2)
        g.circle(cx, cy, 5.5, fill="#b9bbbe", stroke="#777", stroke_width=0.25)
        g.rect(cx - 1.25, cy - 12, 2.5, 24, fill="#9fa2a6", stroke="#777", stroke_width=0.2, rx=0.6)
        g.circle(cx, cy, 4.8, fill="#a7a9ac", stroke="#777", stroke_width=0.25)
        g.circle(cx, cy, 2.3, fill="#8a8c8f")

def detail(g, ox, oy, scale, i0, i1):
    """Magnified tails of lanes i0..i1 on the lower grid."""
    ps = P[i0:i1 + 1]
    Ylo, Yhi = tail_y(min(ps)) - 4, tail_y(max(ps)) + 4
    X0, X1 = i0 * PITCH - 6, (i1 + 1) * PITCH + 2
    w, h = (X1 - X0) * scale, (Yhi - Ylo) * scale
    g.add(f'<g transform="translate({ox} {oy})"><clipPath id="cz"><rect width="{w:.2f}" height="{h:.2f}"/></clipPath>')
    g.add(f'<g clip-path="url(#cz)"><g transform="scale({scale}) translate({-sx(X0):.3f} {-sy(Yhi):.3f})">')
    board_face(g)
    for i in range(i0, i1 + 1):
        x = sx(lane_x(i) - V["pin_w"] / 2)
        by = sy(tip_y(P[i]) - V["pin_l"])
        g.rect(x, sy(-FD), V["pin_w"], by - sy(-FD), fill=pin_color(i))
        g.rect(x, by - CHISEL, V["pin_w"], CHISEL, fill="#fff", fill_opacity="0.28")
        g.text(sx(lane_x(i)), by + 1.5, f"{P[i]:g}", font_size=0.95, text_anchor="middle", fill="#c46a00", font_weight="700")
    g.add('</g></g>')
    g.rect(0, 0, w, h, fill="none", stroke="#555", stroke_width=0.4)
    g.add('</g>')
    return w, h

def overview():
    PW, PH = max(330, BW + 230), 300
    g = Svg()
    g.add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PW} {PH}" width="{PW * 3.5:.0f}" height="{PH * 3.5:.0f}" '
          f'font-family="Helvetica, Arial, sans-serif">')
    g.rect(0, 0, PW, PH, fill="#fff")
    g.text(10, 12, f"{NAME} on its reader board", font_size=6.4, font_weight="700", fill="#222")
    g.text(10, 18.5, f"True scale (mm). Board {BW:.0f} × {BH:.0f} mm; the frame drops into its pocket so the pins slide on the label. "
           "Example capture: a crown-moulding style profile.", font_size=3.0, fill="#555")
    g.add('<g transform="translate(10 26)">')
    board_face(g)
    gauge(g)
    g.rect(0, 0, BW, BH, fill="none", stroke="#999", stroke_width=0.4, rx=3)
    g.add('</g>')
    RX = 10 + BW + 12
    i1 = min(23, LANES - 1); i0 = max(0, i1 - 9)
    g.text(RX, 30, f"Zoom ×3: tails of lanes {i0 + 1}–{i1 + 1}", font_size=3.2, font_weight="700", fill="#222")
    w, h = detail(g, RX, 33, 3.0, i0, i1)
    g.text(RX, 33 + h + 4.5, "Read where each tail chisel meets the grid (orange). The chisel puts that edge on the paper,",
           font_size=2.5, fill="#444")
    g.text(RX, 33 + h + 8.0, "so a photo from above has no parallax error at the reading point.", font_size=2.5, fill="#444")
    ty = 33 + h + 18
    g.text(RX, ty, "Readout (lane : travel mm)", font_size=3.2, font_weight="700", fill="#222")
    for r in range(LANES // 8):
        s = "  ".join(f"{r * 8 + j + 1:>2}:{P[r * 8 + j]:<4g}" for j in range(8))
        g.text(RX, ty + 5 + r * 3.6, s, font_size=2.6, fill="#333", font_family="Menlo, monospace", xml_space="preserve")
    g.text(RX, ty + 38, "x_n = (n − 0.5) × 3.175 mm,  z_n = value  →  64-point profile (CSV / DXF / SolidCraft sketch)",
           font_size=2.3, fill="#555")
    g.add('</svg>')
    (DOCS / f"{PREFIX}_overview.svg").write_text("\n".join(g.out))

def board_json():
    """What a reading script needs: the targets (board mm, CAD axes) and how the grid maps to lanes and values."""
    d = {"units": "mm", "axes": "X across, 0 = lane 1's left edge; Y along the pins, 0 = frame front edge, tips +Y",
         "aruco_dictionary": "DICT_4X4_50", "marker_size": MARK, "marker_corners": {str(k): v for k, v in sorted(TARGETS.items())},
         "board": {"x0": -MX, "x1": ACTIVE + MX, "y0": -V["board_back"], "y1": V["board_front"]},
         "lanes": LANES, "pitch": PITCH, "lane_centre_x": "(n - 0.5) * pitch, n = 1..lanes",
         "rest": round(REST, 3), "tip_y": f"value + {REST:.3f}", "tail_y": f"value - {-TAIL0:.3f}",
         "tail_offset": round(TAIL0, 3), "travel": TRAVEL, "name": NAME,
         # for a reader that allows for parallax: the pin's side profile (Y back from the tip point, Z up) and
         # the frame with the lock bar on it as one box
         "pin": {k: round(V[k], 3) for k in ("pin_w", "pin_h", "pin_l", "flat", "fin_h", "fin_run", "fin_top", "fin_l")},
         "frame_box": {"x0": -EAR, "x1": ACTIVE + EAR, "y0": -FD, "y1": 0,
                       "z1": round(V["pin_h"] + V["tpu"] + V["web_h"] + V["bar_t"] + V["crown"], 3)},
         "pin_colours": "lane 1, 9, 17 ... red; 5, 13, 21 ... blue; the rest one main colour"}
    if gen.V3:
        # v3: coded pins (pincode.py) and corner targets inlaid in the lock bar's top, so a photo can be read
        # with no label; with this label in the photo too, the grid reader checks the code reader
        zt = d["frame_box"]["z1"]
        d["pin_colours"] = "coded: black with red / blue / yellow bands along the top behind the frame (pincode.py)"
        d["bar_markers"] = {str(k): c for k, c in gen.bar_markers(V, zt).items()}
        d["bar_marker_size"] = V["bar_mark"]
        d["bar_top"] = zt
    (PAPER / f"{PREFIX}_board.json").write_text(json.dumps(d, indent=1))

def pdf():
    """Print the label SVG to a one-page Letter PDF at actual size (vector), with headless Chrome."""
    chrome = os.environ.get("CHROME") or next((c for c in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "",
        shutil.which("chromium") or "") if c and os.path.exists(c)), None)
    out = PAPER / f"{PREFIX}_label.pdf"
    if not chrome:
        print("no Chrome found (set CHROME): PDF not made"); return
    svg = (PAPER / f"{PREFIX}_label.svg").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        html = pathlib.Path(tmp) / "label.html"
        html.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: {PAGE_W}mm {PAGE_H}mm; margin: 0 }} html, body {{ margin: 0; padding: 0 }}
svg {{ display: block; width: {PAGE_W}mm; height: {PAGE_H}mm }}</style></head><body>{svg}</body></html>""")
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-crash-reporter",
                        f"--user-data-dir={tmp}/profile", "--no-pdf-header-footer", f"--print-to-pdf={out}",
                        html.as_uri()], capture_output=True, timeout=120)
    print(f"wrote {out.relative_to(ROOT)}" if out.exists() else "Chrome did not write the PDF")

if __name__ == "__main__":
    label(); overview(); board_json(); pdf()
    print(f"board {BW:.1f} x {BH:.1f} mm; pocket {pocket_rect()[2]:.1f} x {pocket_rect()[3]:.1f} mm")
