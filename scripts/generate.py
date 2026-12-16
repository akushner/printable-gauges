#!/usr/bin/env python3
"""G8-64 readable contour gauge: generate the SolidCraft parts.

  python3 generate.py                 build every part: solidcraft/*.solidcraft and print-ready stl/*.stl
                                     (the command scripts and results go to scripts/build/)
  python3 generate.py frame pin       build only those
  python3 generate.py --lanes 16      the 2-inch test gauge G2-16 (frame, bar, board): same pins, bolts
                                     and strip, no crown (a bar that short barely bends). make_svg.py and
                                     assembly.py take --lanes too.
  python3 generate.py --v3            v3 "Ruler": its coded pins and its marked lock bar (g8-64-v3_*);
                                     --v3 --lanes 16: the G2-16 v3's bar (its pins are the G8-64 v3's).
                                     Frame and board are v1's. Multi-colour parts (pin_coded, the v3 bar) get one
                                     STL per colour (<part>_<colour>.stl) for print_v3.py, not one STL.

World axes, shared by every part so they assemble where they are drawn:
  X  across the gauge. Lane n (1..64) is centred at X = (n - 0.5) * pitch; X = 0 is
     the left edge of the active width, the same 0 as the ruler and the board.
  Y  along the pins. Y = 0 is the frame's front edge (the datum: tip extension 0);
     tips go to +Y, the frame is Y = -frame_d..0, tails go to -Y.
  Z  up. Z = 0 is the board's surface and the floor the pins slide on, so the pins'
     tip points and tail chisels touch the grid: no parallax at the reading points.

Each pin has a 12 mm fin at its tip (its front face leans back, so the point stays on the paper)
and a slot for the keeper rod, a piece of 1.75 mm filament that runs across the frame through every
rib and pin on the bolts' line. The slot's ends stop the pin at rest (tip at Y = rest, the fin 1 mm
clear of the frame) and at full travel; the bolts' shanks keep the rod in.

The lock bar presses the pins down onto the floor through a rubber or TPU strip,
pulled by a carriage bolt and wingnut in each ear (#10-24 by default; set
neck_sq for #8-32). The comb ribs between the pins set the pitch exactly, which is
why the clamp works from above rather than squeezing the stack sideways.
"""
import json, math, subprocess, sys, pathlib
import pincode

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent
BUILD, CAD, STL = HERE / "build", ROOT / "solidcraft", ROOT / "stl"

# name: (expression, unit, note). Expressions may use earlier names.
P = {
    "pitch":      ("0.125 in", "mm", "lane pitch: 8 pins per inch"),
    "lanes":      ("64", "", "number of pins"),
    "active":     ("lanes * pitch", "mm", "active width, 8.000 in"),
    "pin_w":      ("1.8 mm", "mm", "pin width (printed on its side, so this is layer height x 9)"),
    "slot_w":     ("2.05 mm", "mm", "comb slot; rib = pitch - slot_w (fit coupon tries 1.95-2.15)"),
    "pin_h":      ("7 mm", "mm", "pin depth (Z): tall enough to keep 2.45 mm of pin above and below the keeper slot"),
    "travel":     ("60 mm", "mm", "tip extension range"),
    "frame_d":    ("26 mm", "mm", "frame depth along the pins"),
    "tail_min":   ("6 mm", "mm", "tail always out past the frame's back"),
    "flat":       ("0.4 mm", "mm", "blunt flat left at the tip point and the tail chisel"),
    "fin_h":      ("12 mm", "mm", "tip fin height: something to push against and to grip"),
    "fin_lean":   ("20 deg", "deg", "fin front face leans back this far from vertical: the point stays on the paper"),
    "fin_top":    ("1.5 mm", "mm", "flat on top of the fin"),
    "fin_back":   ("60 deg", "deg", "fin back face, down to the pin top, from horizontal"),
    "fin_run":    ("(fin_h - flat) * tan(fin_lean)", "mm", "how far the fin's top sits back from the point"),
    "fin_l":      ("fin_run + fin_top + (fin_h - pin_h) / tan(fin_back)", "mm", "fin length along the pin"),
    "rest":       ("fin_l + 1 mm", "mm", "tip Y with the pin pushed fully back: the fin clears the frame by 1 mm"),
    "pin_l":      ("rest + travel + frame_d + tail_min", "mm", "pin length along its floor edge"),
    "rod_d":      ("1.75 mm", "mm", "keeper rod: a straight piece of 1.75 mm filament (1/16 in brass rod fits too)"),
    "rod_z":      ("pin_h / 2", "mm", "keeper rod height, through the middle of the pins"),
    "rod_hole":   ("2 mm", "mm", "rod hole in the frame: a diamond with this inscribed circle (no roof to print)"),
    "slot_h":     ("2.1 mm", "mm", "keeper slot height in each pin"),
    "slot_len":   ("travel + rod_d", "mm", "keeper slot length: its ends are the pin's two stops"),
    "slot_back":  ("rest + travel + frame_d / 2 + rod_d / 2", "mm", "slot's back end, from the tip point"),
    "floor_t":    ("4 mm", "mm", "floor under the pins = pocket depth in the board"),
    "pin_gap":    ("0.25 mm", "mm", "clearance over the pins under the bridges"),
    "bridge_t":   ("3 mm", "mm", "bridge thickness over the pins"),
    "bridge_w":   ("6 mm", "mm", "front and back bridge width"),
    "frame_top":  ("pin_h + pin_gap + bridge_t", "mm", "top of the frame"),
    "win_w":      ("frame_d - 2 * bridge_w", "mm", "window the lock bar drops into"),
    "rib_drop":   ("1 mm", "mm", "pins stand this far above the ribs in the window"),
    "ear":        ("18 mm", "mm", "frame end outside the active width"),
    "tpu":        ("1.5 mm", "mm", "rubber / TPU strip under the bar (1/16 in adhesive rubber works)"),
    "squash":     ("1 mm", "mm", "how far the bar ends may go down before they bottom on the ears"),
    "bolt_clear": ("5.2 mm", "mm", "clearance for #10-24 (also passes #8-32)"),
    "rod_len":    ("active + ear - bolt_clear - 1 mm", "mm", "keeper rod length: it lies between the two bolts"),
    "neck_sq":    ("5.4 mm", "mm", "carriage bolt square neck: #10 5.4, #8 4.65"),
    "neck_d":     ("3.4 mm", "mm", "square neck depth"),
    "head_d":     ("12.6 mm", "mm", "carriage head recess (#10 head 11.9)"),
    "head_h":     ("3.2 mm", "mm", "carriage head recess depth (#10 head 2.9)"),
    "layer":      ("0.2 mm", "mm", "print layer height (bridging slot over the head recess)"),
    "bar_w":      ("win_w - 0.4 mm", "mm", "lock bar tongue width (drops into the window)"),
    "web_h":      ("4 mm", "mm", "tongue height under the ruler top"),
    "bar_t":      ("5 mm", "mm", "ruler top thickness; the top is frame_d wide (T section)"),
    "tick_w":     ("0.6 mm", "mm", "engraved tick width (scale coupon tries 0.5-0.7)"),
    "tick_d":     ("0.6 mm", "mm", "engraving depth, ticks and numbers"),
    "tick_1":     ("4.5 mm", "mm", "tick length: inch and cm"),
    "tick_2":     ("3.5 mm", "mm", "tick length: 1/2 in and 5 mm"),
    "tick_4":     ("2.5 mm", "mm", "tick length: 1/4 in"),
    "num_h":      ("3.5 mm", "mm", "scale number height (Arial Rounded Bold: strokes ~0.65 mm)"),
    "crown":      ("1 mm", "mm", "lock bar underside bows down this much at the middle"),
    # key: the bar fits the frame only one way round (scale's 0 over lane 1): a peg under the 0 end, a hole in that
    # end's channel only. Turned the other way the peg meets solid floor and the bar stands 2 mm proud.
    "key_d":      ("3 mm", "mm", "key peg diameter under the lock bar"),
    "key_len":    ("squash + 2 mm", "mm", "key peg length below the tongue"),
    "key_x":      ("-(ear / 2 - bolt_clear / 2) / 2", "mm", "key centre: between the 0 end's bolt hole and the window"),
    "key_y":      ("-frame_d / 2 + 4.5 mm", "mm", "key centre: off the middle line, clear of the keeper rod's hole"),
    "key_hole":   ("3.4 mm", "mm", "key hole in the frame (in a frame printed before: drill 1/8 in)"),
    "bar_len":    ("active + 2 * ear - 1 mm", "mm", "lock bar length"),
    "margin_x":   ("23.4 mm", "mm", "board beyond the active width, each side"),
    "board_front": ("rest + travel + 16 mm", "mm", "board from the datum to its front edge"),
    "board_back": ("124 mm", "mm", "board from the datum to its back edge"),
    "skin":       ("1 mm", "mm", "board under the frame pocket"),
    "pocket_clr": ("0.2 mm", "mm", "frame pocket clearance each side"),
    # coded pins (pin_coded): colour bands along the top of the spine, read behind the frame (see pincode.py)
    "band_len":   (f"{pincode.BAND} mm", "mm", "code band length along the pin (change it in pincode.py, the reader reads it there)"),
    "band_d":     (f"{pincode.DEPTH} mm", "mm", "inlay depth into the pin's top face"),
    "code_start": ("rest + frame_d", "mm", "first band's front edge, back from the tip point: at the frame's back edge at rest"),
    # v3 lock bar: corner targets inlaid in its top (see pincode.py)
    "bar_mark":   (f"{pincode.BAR_MARK} mm", "mm", "v3: ArUco marker side on the lock bar top (6 cells, border included)"),
    "bar_inlay":  (f"{pincode.BAR_INLAY_D} mm", "mm", "v3: marker inlay depth (the bar's first layers: it prints top down)"),
    "bar_marks":  ("6", "", "v3: markers along the bar (3 on a G2-16)"),
    "bar_mark_x0": ("9.5 mm + bar_mark / 2", "mm", "v3: first marker's centre: 2 mm clear of the 'in' and 'cm' at the scale's 0"),
    "bar_mark_x1": ("active + ear / 2 - 13 mm - bar_mark / 2", "mm",
                    "v3: last marker's centre: 13 mm clear of the right bolt, so a wingnut's wings never cover it"),
}

def evalp():
    """Evaluate P in mm (and plain numbers) for the expected volumes."""
    env = {"math": math, "tan": math.tan}
    for k, (e, u, _) in P.items():
        s = e.replace(" in", "*25.4").replace(" mm", "").replace(" deg", " * math.pi / 180")
        env[k] = eval(s, env)
    return env

# --lanes N (any script that imports this): a shorter gauge from the same design
if "--lanes" in sys.argv:
    _i = sys.argv.index("--lanes")
    _n = int(sys.argv[_i + 1]); del sys.argv[_i:_i + 2]
    P["lanes"] = (str(_n), "", P["lanes"][2])
    if _n < 64:
        P["crown"] = ("0 mm", "mm", "no crown: a bar this short barely bends")
        P["bar_marks"] = ("3", "", P["bar_marks"][2])

# --v3 (any script that imports this): the v3 "Ruler" gauge, read from a photo with no paper label. Its coded
# pins are long enough to show their code behind the lock bar at full travel, and the lock bar carries its own
# corner targets (black ArUco markers inlaid in its top). Same frame, rod, bolts and board. Files g8-64-v3_*.
V3 = "--v3" in sys.argv
if V3:
    sys.argv.remove("--v3")
    P["tail_min"] = ("20 mm", "mm", "v3: tail out past the frame's back at full travel: 4+ code bands in sight "
                     "behind the lock bar from a camera ~20 deg in front, then the tail chisel")

V = evalp()
NAME = f"G{int(V['lanes']) // 8}-{int(V['lanes'])}" + (" v3" if V3 else "")   # G8-64, G2-16 (test gauge), G8-64 v3
PREFIX = NAME.lower().replace(" ", "-")
BASE_PREFIX = PREFIX.removesuffix("-v3")                 # v3 uses v1's frame and board: g8-64_frame, g2-16_board
PIN_PREFIX = "g8-64" + ("-v3" if V3 else "")             # every gauge size uses the same pins: g8-64_pin, g8-64-v3_pin_coded
SHARED = {"frame", "board", "coupon", "scale", "pin"}     # v3 has its own pins (pin_coded) and bar only
N_CM = int(V["active"] // 10) + 1                       # cm ticks 0, 10, ... within the active width
N_5MM = int((V["active"] - 5) // 10) + 1                # 5, 15, ...

def params_cmds(names):
    cmds = []
    for k in names:
        e, u, note = P[k]
        cmds.append({"command": "parameters.add", "params": {"name": k, "expression": e, "unit": u, "comment": note}})
    return cmds

def deps(*names):
    """The names plus everything their expressions use, in P's order."""
    need, todo = set(), list(names)
    while todo:
        n = todo.pop()
        if n in need: continue
        need.add(n)
        for k in P:
            if k != n and k in P[n][0].replace("(", " ").replace(")", " ").replace("*", " ").replace("/", " ").replace("+", " ").replace("-", " ").split():
                todo.append(k)
    return [k for k in P if k in need]

def C(cmd, **p): return {"command": cmd, "params": p}

# ---------------------------------------------------------------------------
PIN_PARAMS = ("pin_w", "pin_h", "pin_l", "flat", "fin_h", "fin_lean", "fin_top", "fin_back", "fin_run", "fin_l",
              "rod_d", "rod_z", "slot_h", "slot_len", "slot_back")

def pin_outline(yt=0.0):
    """The pin's side profile (Y, Z) as parameter expressions, tip point at Y = yt: the fin, the body, the tail chisel."""
    t = f"{yt:g}"
    return [[t, "0"], [t, "flat"], [f"{t} - fin_run", "fin_h"], [f"{t} - fin_run - fin_top", "fin_h"],
            [f"{t} - fin_l", "pin_h"], [f"{t} - pin_l + pin_h - flat", "pin_h"], [f"{t} - pin_l", "flat"],
            [f"{t} - pin_l", "0"]]

def pin_cmds(body, x0=0.0, yt=0.0, tag=""):
    """A pin: its side profile drawn on a YZ plane at X = x0, pushed pin_w along +X, and the keeper slot cut
    through it. The slot's ends are the pin's stops against the rod (rest and full travel)."""
    sk = f"{body} profile"
    return [
        C("sketch.create", plane="YZ", offset=x0, name=sk),
        C("sketch.line", points=pin_outline(yt), closed=True),
        C("sketch.finish"),
        C("solid.extrude", name=f"{body} body", body_name=body, sketch=sk, distance="pin_w"),
        C("solid.box", name=f"{body} keeper slot", operation="cut", targets=[body],
          corner=[x0 - 1, f"{yt:g} - slot_back", "rod_z - slot_h / 2"], length="pin_w + 2 mm", width="slot_len",
          height="slot_h"),
    ]

def pin_volume(v):
    pts = []
    for y, z in pin_outline():
        pts.append(tuple(eval(e.replace(" mm", ""), {}, v) for e in (y, z)))
    area = 0.5 * abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])))
    return v["pin_w"] * (area - v["slot_len"] * v["slot_h"])

def pin():
    cmds = params_cmds(deps(*PIN_PARAMS))
    cmds += pin_cmds("Pin")
    cmds.append(C("body.print_face", body="Pin", point=[0, -V["pin_l"] / 2, 1]))
    return cmds, pin_volume(V), "Pin"

def pin_coded():
    """A coded pin: the plain pin, black, with red / blue / yellow inlays band_d deep in its top face behind the
    frame. Bare black is the fourth code colour. Each inlay is its own body (a part per colour for printing);
    recesses are cut one per run of neighbouring inlays, so no cut runs along a face an earlier cut made."""
    names = deps(*PIN_PARAMS, "band_len", "band_d", "code_start")
    cmds = params_cmds(names) + pin_cmds("Pin")
    _, nb, sym = pincode.layout(V["rest"], V["frame_d"], V["pin_l"], V["pin_h"], V["flat"])
    i = 0
    while i < nb:
        if sym[i] == "K":
            i += 1
            continue
        j = i
        while j + 1 < nb and sym[j + 1] != "K":
            j += 1
        cmds.append(C("solid.box", name=f"Code recess {i + 1}-{j + 1}", operation="cut", targets=["Pin"],
                      corner=[-1, f"-code_start - {j + 1} * band_len", "pin_h - band_d"], length="pin_w + 2 mm",
                      width=f"{j - i + 1} * band_len", height="band_d + 1 mm"))
        i = j + 1
    inlays = {}
    for i, c in enumerate(sym):
        if c == "K":
            continue
        b = f"Code {i + 1:02d} {c}"
        inlays.setdefault(c, []).append(b)
        cmds.append(C("solid.box", name=b, body_name=b, operation="new",
                      corner=[0, f"-code_start - {i + 1} * band_len", "pin_h - band_d"], length="pin_w",
                      width="band_len", height="band_d"))
    cmds.append(C("appearance.assign", bodies=["Pin"], color=pincode.HEX["K"]))
    for c, bs in inlays.items():
        cmds.append(C("appearance.assign", bodies=bs, color=pincode.HEX[c]))
    cmds.append(C("body.print_face", body="Pin", point=[0, -V["pin_l"] / 2, 1]))
    return cmds, pin_volume(V), "Pin"

MULTI_BODY = {"pin_coded"} | ({"bar"} if V3 else set())   # parts with more than one body (STL in model coordinates)

def colour_groups(name):
    """A multi-colour part's bodies by filament, for one STL each (stl/<prefix>_<part>_<colour>.stl, model
    coordinates): what a print project needs to give each colour its own filament."""
    if name == "pin_coded":
        _, _, sym = pincode.layout(V["rest"], V["frame_d"], V["pin_l"], V["pin_h"], V["flat"])
        g = {"black": ["Pin"]}
        for c, word in (("R", "red"), ("B", "blue"), ("Y", "yellow")):
            g[word] = [f"Code {i + 1:02d} {c}" for i, x in enumerate(sym) if x == c]
        return g
    if name == "bar" and V3:
        black = [n for mid in pincode.bar_ids(int(V["lanes"]), int(V["bar_marks"])) for n in marker_body_names(mid, f"Marker {mid}")]
        return {"white": ["Lock bar"], "black": black}
    return {}

# ---------------------------------------------------------------------------
def frame_cmds(v):
    ex, ey = -v["ear"] / 2, -v["frame_d"] / 2
    cmds = [
        C("solid.box", name="Frame block", body_name="Frame", corner=["-ear", "-frame_d", "-floor_t"],
          length="active + 2 * ear", width="frame_d", height="floor_t + frame_top"),
        C("solid.box", name="Pin tunnel", operation="cut", targets=["Frame"],
          corner=["pitch / 2 - slot_w / 2", "-frame_d - 1 mm", 0], length="slot_w", width="frame_d + 2 mm",
          height="pin_h + pin_gap"),
        C("solid.pattern.rectangular", name="Pin tunnels", features=["Pin tunnel"], dir1=[1, 0, 0],
          count1="lanes", spacing1="pitch"),
        C("solid.box", name="Window", operation="cut", targets=["Frame"],
          corner=[0, "-frame_d + bridge_w", "pin_h - rib_drop"], length="active", width="win_w", height="frame_top"),
        C("solid.box", name="Bar channel", operation="cut", targets=["Frame"],
          corner=["-ear - 1 mm", "-frame_d + bridge_w", "pin_h + tpu - squash"], length="active + 2 * ear + 2 mm",
          width="win_w", height="frame_top"),
        C("solid.cylinder", name="Head recess", operation="cut", targets=["Frame"], diameter="head_d",
          height="head_h + 1 mm", base=["-ear / 2", "-frame_d / 2", "-floor_t - 1 mm"]),
        C("solid.box", name="Neck square", operation="cut", targets=["Frame"],
          corner=["-ear / 2 - neck_sq / 2", "-frame_d / 2 - neck_sq / 2", "-floor_t + head_h - 0.01 mm"],
          length="neck_sq", width="neck_sq", height="neck_d + 0.01 mm"),
        # one-layer slot over the head recess: the roof then prints as bridges anchored at both
        # ends (along X first, then the square's sides along Y), not a ring hanging off one edge
        C("solid.box", name="Head bridge slot", operation="cut", targets=["Frame"],
          corner=["-ear / 2 - (head_d - 0.4 mm) / 2", "-frame_d / 2 - neck_sq / 2", "-floor_t + head_h - 0.01 mm"],
          length="head_d - 0.4 mm", width="neck_sq", height="layer + 0.01 mm"),
        C("solid.cylinder", name="Bolt hole", operation="cut", targets=["Frame"], diameter="bolt_clear",
          height="frame_top + floor_t", base=["-ear / 2", "-frame_d / 2", "-floor_t + head_h + neck_d - 0.01 mm"]),
        C("solid.mirror", name="Right ear bolt", features=["Head recess", "Neck square", "Head bridge slot", "Bolt hole"],
          plane={"origin": ["active / 2", 0, 0], "normal": [1, 0, 0]}),
    ]
    # keeper rod hole: a diamond (square on its corner, so no roof to print) along X through every rib and
    # both ears, on the bolts' line: the carriage bolts' shanks keep the rod in
    hr = "rod_hole / 2 * sqrt(2)"
    yc, zc0 = "-frame_d / 2", "rod_z"
    cmds += [
        C("sketch.create", plane="YZ", offset=-v["ear"] - 1, name="Rod hole outline"),
        C("sketch.line", points=[[yc, f"{zc0} - {hr}"], [f"{yc} + {hr}", zc0], [yc, f"{zc0} + {hr}"],
                                 [f"{yc} - {hr}", zc0]], closed=True),
        C("sketch.finish"),
        C("solid.extrude", name="Rod hole", operation="cut", targets=["Frame"], sketch="Rod hole outline",
          distance="active + 2 * ear + 2 mm"),
    ]
    cmds.append(C("solid.cylinder", name="Key hole", operation="cut", targets=["Frame"], diameter="key_hole",
                  height="key_len - squash + 2 mm", base=["key_x", "key_y", "pin_h + tpu - key_len - 1 mm"]))
    # outer corners of the ears, vertical edges
    zc = (-v["floor_t"] + v["frame_top"]) / 2
    xl, xr = -v["ear"], v["active"] + v["ear"]
    cmds.append(C("solid.fillet", name="Ear corners", radius=2,
                  edges=[[xl, 0, zc], [xl, -v["frame_d"], zc], [xr, 0, zc], [xr, -v["frame_d"], zc]]))
    return cmds

def frame_volume(v):
    L, D = v["active"] + 2 * v["ear"], v["frame_d"]
    H = v["floor_t"] + v["frame_top"]
    vol = L * D * H
    vol -= v["lanes"] * v["slot_w"] * D * (v["pin_h"] + v["pin_gap"])
    z_rib = v["pin_h"] - v["rib_drop"]
    tunnel_top = v["pin_h"] + v["pin_gap"]
    rib_x = v["active"] - v["lanes"] * v["slot_w"]
    vol -= v["active"] * v["win_w"] * (v["frame_top"] - tunnel_top)       # solid above the tunnels
    vol -= rib_x * v["win_w"] * (tunnel_top - z_rib)                       # rib tops in the window
    z_ch = v["pin_h"] + v["tpu"] - v["squash"]
    vol -= 2 * v["ear"] * v["win_w"] * (v["frame_top"] - z_ch)             # bar channel over the ears
    hole_len = z_ch - (-v["floor_t"] + v["head_h"] + v["neck_d"])
    vol -= 2 * (math.pi * (v["head_d"] / 2) ** 2 * v["head_h"] + v["neck_sq"] ** 2 * v["neck_d"]
                + math.pi * (v["bolt_clear"] / 2) ** 2 * hole_len)
    vol -= 4 * 4 * (1 - math.pi / 4) * H                                   # r = 2 fillets
    vol -= 2 * ((v["head_d"] - 0.4) * v["neck_sq"] - v["neck_sq"] ** 2) * v["layer"]   # bridging slots
    vol -= math.pi * (v["key_hole"] / 2) ** 2 * (v["key_len"] - v["squash"] + 1)       # key hole
    return vol

def frame():
    cmds = params_cmds(deps("active", "pin_h", "pin_gap", "frame_top", "win_w", "rib_drop", "ear", "tpu", "squash",
                            "bolt_clear", "neck_sq", "neck_d", "head_d", "head_h", "layer", "floor_t", "slot_w", "frame_d",
                            "rod_z", "rod_hole", "key_len", "key_x", "key_y", "key_hole"))
    cmds += frame_cmds(V)
    cmds.append(C("body.print_face", body="Frame", point=[V["active"] / 2, -1, -V["floor_t"]]))
    return cmds, frame_volume(V) - rod_hole_volume(V), "Frame"

def rod_hole_volume(v, n=400):
    """Material the diamond rod hole takes out, by integrating over its cross-section: along each line in X,
    the frame's length less the tunnels (the hole is wholly inside them) and the bolt holes or neck squares."""
    hr = v["rod_hole"] / 2 * math.sqrt(2)
    yb, zc = -v["frame_d"] / 2, v["rod_z"]
    z_neck_top = -v["floor_t"] + v["head_h"] + v["neck_d"]
    L = v["active"] + 2 * v["ear"] - v["lanes"] * v["slot_w"]
    tot, cell = 0.0, (2 * hr / n) ** 2
    for i in range(n):
        dy = -hr + (i + 0.5) * 2 * hr / n
        for j in range(n):
            dz = -hr + (j + 0.5) * 2 * hr / n
            if abs(dy) + abs(dz) > hr:
                continue
            if zc + dz >= z_neck_top:                      # round bolt hole
                r = v["bolt_clear"] / 2
                gap = 2 * math.sqrt(r * r - dy * dy) if abs(dy) < r else 0.0
            else:                                          # square neck
                gap = v["neck_sq"] if abs(dy) < v["neck_sq"] / 2 else 0.0
            tot += (L - 2 * gap) * cell
    return tot

# ---------------------------------------------------------------------------
def bar_top_expr():
    return "pin_h + tpu + web_h + bar_t"

def bar_top(v):
    return v["pin_h"] + v["tpu"] + v["web_h"] + v["bar_t"]

# Engraved scales on the ruler top. 0 is the left edge of lane 1 (X = 0), as on the board.
# Each tick class is one box cut and a pattern; the classes interleave, so no two cuts share a face.
# (name, length param, first X, spacing, count)
INCH_TICKS = [("Inch", "tick_1", "0 in", "1 in", "lanes / 8 + 1"),
              ("Half inch", "tick_2", "0.5 in", "1 in", "lanes / 8"),
              ("Quarter inch", "tick_4", "0.25 in", "0.5 in", "lanes / 4")]
MM_TICKS = [("Centimetre", "tick_1", "0 mm", "10 mm", N_CM),
            ("Five mm", "tick_2", "5 mm", "10 mm", N_5MM)]
FONT = "Arial Rounded MT Bold"     # rounded stroke ends engrave cleanly; ships with macOS

def tick_cmds(v, body, top):
    cmds = []
    for side, ticks in (("front", INCH_TICKS), ("back", MM_TICKS)):
        for name, L, x0, sp, n in ticks:
            y = f"-{L}" if side == "front" else "-frame_d - 1 mm"
            cmds += [
                C("solid.box", name=f"{name} tick", operation="cut", targets=[body],
                  corner=[f"{x0} - tick_w / 2", y, f"{top} - tick_d"], length="tick_w", width=f"{L} + 1 mm",
                  height="tick_d + 1 mm"),
                C("solid.pattern.rectangular", name=f"{name} ticks", features=[f"{name} tick"], dir1=[1, 0, 0],
                  count1=n, spacing1=sp),
            ]
    return cmds

def tick_volume(v):
    lanes = v["lanes"]
    inch = (lanes / 8 + 1) * v["tick_1"] + lanes / 8 * v["tick_2"] + lanes / 4 * v["tick_4"]
    mm = N_CM * v["tick_1"] + N_5MM * v["tick_2"]
    return (inch + mm) * v["tick_w"] * v["tick_d"]

def number_cmds(v, body, top, face):
    """Inch numbers under the inch ticks, cm numbers over the mm ticks, read from the front (-Y side)."""
    cmds = [C("sketch.create", plane="XY", offset=top, name="Scale numbers")]
    y_in = "-(tick_1 + 0.8 mm + num_h)"                 # baseline: caps end 0.8 mm short of the inch ticks
    y_cm = "-frame_d + tick_1 + 0.8 mm"
    for k in range(int(v["lanes"] / 8) + 1):
        cmds.append(C("sketch.text", text=str(k), at=[f"{k} in", y_in], height="num_h", font=FONT, align="center"))
    for k in range(N_CM):
        cmds.append(C("sketch.text", text=str(k), at=[f"{k * 10} mm", y_cm], height="num_h", font=FONT, align="center"))
    # unit names in the band between the two rows of numbers, at the 0 end
    cmds += [C("sketch.text", text="in", at=["1 mm", "-(tick_1 + 0.8 mm + num_h + 0.7 mm + 3 mm)"], height="3 mm", font=FONT),
             C("sketch.text", text="cm", at=["1 mm", "-frame_d + tick_1 + 0.8 mm + num_h + 0.7 mm"], height="3 mm",
               font=FONT),
             C("sketch.finish"),
             C("solid.emboss", name="Scale numbers cut", sketch="Scale numbers", depth="tick_d", mode="deboss",
               face=face, targets=[body])]
    return cmds

def bar_cmds(v, numbers=True):
    top = bar_top_expr()
    zt = bar_top(v)
    xl, xr = -v["ear"] + 0.5, v["active"] + v["ear"] - 0.5
    zf = v["pin_h"] + v["tpu"] + v["web_h"] + v["bar_t"] / 2
    cmds = [
        # T section: a tongue that drops into the frame's window, under a ruler top as deep as the frame
        C("solid.box", name="Bar tongue", body_name="Lock bar", corner=["-ear + 0.5 mm", "-frame_d / 2 - bar_w / 2", "pin_h + tpu"],
          length="bar_len", width="bar_w", height="web_h"),
        C("solid.box", name="Ruler top", operation="join", targets=["Lock bar"],
          corner=["-ear + 0.5 mm", "-frame_d", "pin_h + tpu + web_h"], length="bar_len", width="frame_d", height="bar_t"),
        C("solid.fillet", name="Ruler corners", radius=2,
          edges=[[xl, 0, zf], [xl, -v["frame_d"], zf], [xr, 0, zf], [xr, -v["frame_d"], zf]]),
    ]
    # numbers first: this kernel version refuses to emboss text on the face once the tick cuts are in it
    if numbers:
        cmds.append(C("inspect.measure"))               # 1: the plain T (bar_volume)
        cmds += number_cmds(v, "Lock bar", top, [v["active"] / 2, -v["frame_d"] / 2, zt])
        cmds.append(C("inspect.measure"))               # 2: after the numbers
    cmds += tick_cmds(v, "Lock bar", top)
    if v["crown"] > 0:
      cmds += [
        C("parameters.add", name="crown_r", expression="((bar_len / 2) ^ 2 + crown ^ 2) / (2 * crown)", unit="mm",
          comment="radius of the crowned underside"),
        # the crown: a long shallow arc segment joined under the tongue
        C("solid.cylinder", name="Crown arc", body_name="Crown", operation="new", radius="crown_r", height="bar_w",
          axis="Y", base=["active / 2", "-frame_d / 2 - bar_w / 2", "pin_h + tpu - crown + crown_r"]),
        C("solid.box", name="Crown trim", operation="cut", targets=["Crown"],
          corner=["-2 * crown_r", "-frame_d", "pin_h + tpu"], length="4 * crown_r", width="frame_d",
          height="2 * crown_r + 10 mm"),
        C("solid.combine", name="Crown join", target="Lock bar", tools=["Crown"], operation="join"),
      ]
    cmds += [
        C("solid.cylinder", name="Bar bolt hole", operation="cut", targets=["Lock bar"], diameter="bolt_clear",
          height="web_h + bar_t + crown + 2 mm", base=["-ear / 2", "-frame_d / 2", "pin_h + tpu - crown - 1 mm"]),
        C("solid.mirror", name="Right bar bolt hole", features=["Bar bolt hole"],
          plane={"origin": ["active / 2", 0, 0], "normal": [1, 0, 0]}),
        # the key: a peg down from the tongue at the scale's 0 end (it prints pointing up: the bar prints top down)
        C("solid.cylinder", name="Key peg", operation="join", targets=["Lock bar"], diameter="key_d",
          height="key_len + 1 mm", base=["key_x", "key_y", "pin_h + tpu - key_len"]),
    ]
    return cmds

def bar_markers(v, z=None):
    """v3 lock bar targets: id -> corners [x, y, z] in ArUco order (TL, TR, BR, BL; top = +Y), centred on the
    bar's middle line between the two rows of scale numbers. z: the bar top (default: as drawn, no crown)."""
    z = bar_top(v) if z is None else z
    m, n = v["bar_mark"], int(v["bar_marks"])
    out = {}
    for k, mid in enumerate(pincode.bar_ids(int(v["lanes"]), n)):
        xc = v["bar_mark_x0"] + k * (v["bar_mark_x1"] - v["bar_mark_x0"]) / (n - 1)
        x0, yt = xc - m / 2, -v["frame_d"] / 2 + m / 2
        out[mid] = [[round(x, 4), round(y, 4), round(z, 4)] for x, y in ((x0, yt), (x0 + m, yt), (x0 + m, yt - m), (x0, yt - m))]
    return out

def marker_cmds(v):
    """v3: each marker is a recess bar_inlay deep in the bar top, its white cells joined back to the bar, and a
    black inlay body (the full square with the white cells cut out) that fills the rest of the recess."""
    top = bar_top_expr()
    c = v["bar_mark"] / 6
    cmds, black = [], []
    for k, mid in enumerate(pincode.bar_ids(int(v["lanes"]), int(v["bar_marks"]))):
        x0 = f"bar_mark_x0 + {k} * (bar_mark_x1 - bar_mark_x0) / (bar_marks - 1) - bar_mark / 2"
        yt = "-frame_d / 2 + bar_mark / 2"
        cell_x = lambda q: f"{x0} + {q} * bar_mark / 6"
        cell_y = lambda r: f"{yt} - {r} * bar_mark / 6"
        body = f"Marker {mid}"
        black += marker_body_names(mid, body)
        cmds.append(C("solid.box", name=f"{body} recess", operation="cut", targets=["Lock bar"],
                      corner=[x0, f"-frame_d / 2 - bar_mark / 2", f"{top} - bar_inlay"], length="bar_mark",
                      width="bar_mark", height="bar_inlay + 1 mm"))
        # white runs per row of the inner 4 x 4
        bits = pincode.BAR_IDS[mid]
        runs = []
        for r in range(4):
            q = 0
            while q < 4:
                if bits[4 * r + q] == "0":
                    q += 1
                    continue
                e = q
                while e + 1 < 4 and bits[4 * r + e + 1] == "1":
                    e += 1
                runs.append((r + 1, q + 1, e - q + 1))
                q = e + 1
        for j, (r, q, n) in enumerate(runs):
            cmds.append(C("solid.box", name=f"{body} white {j + 1}", operation="join", targets=["Lock bar"],
                          corner=[cell_x(q), cell_y(r + 1), f"{top} - bar_inlay - 0.01 mm"], length=f"{n} * bar_mark / 6",
                          width="bar_mark / 6", height="bar_inlay + 0.01 mm"))
        cmds.append(C("solid.box", name=f"{body} inlay", body_name=body, operation="new",
                      corner=[x0, f"-frame_d / 2 - bar_mark / 2", f"{top} - bar_inlay"], length="bar_mark",
                      width="bar_mark", height="bar_inlay"))
        for j, (r, q, n) in enumerate(runs):
            cmds.append(C("solid.box", name=f"{body} cell {j + 1}", operation="cut", targets=[body],
                          corner=[cell_x(q), cell_y(r + 1), f"{top} - bar_inlay - 1 mm"], length=f"{n} * bar_mark / 6",
                          width="bar_mark / 6", height="bar_inlay + 2 mm"))
    cmds.append(C("appearance.assign", bodies=black, color=pincode.HEX["K"]))
    return cmds

def marker_body_names(mid, body):
    """The bodies a marker's inlay ends up as: one per group of black cells joined edge to edge (a lone black cell
    inside is its own body; the kernel names the extra ones "<body> (1)", ...)."""
    bits = pincode.BAR_IDS[mid]
    black = {(r, q) for r in range(6) for q in range(6)
             if r in (0, 5) or q in (0, 5) or bits[4 * (r - 1) + (q - 1)] == "0"}
    groups, seen = 0, set()
    for c in black:
        if c in seen:
            continue
        groups += 1
        todo = [c]
        while todo:
            r, q = todo.pop()
            if (r, q) in seen or (r, q) not in black:
                continue
            seen.add((r, q))
            todo += [(r + 1, q), (r - 1, q), (r, q + 1), (r, q - 1)]
    return [body] + [f"{body} ({i})" for i in range(1, groups)]

def marker_black_area(v):
    m = v["bar_mark"]
    return sum(m * m * (1 - pincode.BAR_IDS[i].count("1") / 36) for i in pincode.bar_ids(int(v["lanes"]), int(v["bar_marks"])))

def bar_extra(v):
    """Volume the ticks and bolt holes take and the crown adds, after the numbers."""
    L = v["bar_len"]
    c, s = L / 2, v["crown"]
    seg = t = 0.0
    if s > 0:
        R = (c * c + s * s) / (2 * s)
        seg = R * R * math.acos((R - s) / R) - (R - s) * math.sqrt(2 * R * s - s * s)
        x = (-v["ear"] / 2) - (v["active"] / 2)
        t = max(0.0, math.sqrt(R * R - x * x) - (R - s))             # crown thickness at the bolt
    key = math.pi * (v["key_d"] / 2) ** 2 * v["key_len"]              # the key peg (the crown over it is < 0.2 mm)
    return (seg * v["bar_w"] - 2 * math.pi * (v["bolt_clear"] / 2) ** 2 * (v["web_h"] + v["bar_t"] + t) - tick_volume(v)
            + key)

def bar_volume(v):
    """The plain T with its rounded corners, before the scale, crown and bolt holes."""
    vol = v["bar_len"] * (v["bar_w"] * v["web_h"] + v["frame_d"] * v["bar_t"])
    vol -= 4 * 4 * (1 - math.pi / 4) * v["bar_t"]                  # r = 2 corners of the ruler top
    return vol

def bar():
    cmds = params_cmds(deps("active", "frame_d", "pin_h", "tpu", "ear", "bar_w", "web_h", "bar_t", "crown", "bar_len",
                            "bolt_clear", "squash", "key_d", "key_len", "key_x", "key_y", "tick_w", "tick_d", "tick_1", "tick_2", "tick_4", "num_h",
                            *(("bar_mark", "bar_inlay", "bar_marks", "bar_mark_x0", "bar_mark_x1") if V3 else ())))
    cmds += bar_cmds(V)
    if V3:
        cmds += marker_cmds(V)
    cmds.append(C("body.print_face", body="Lock bar", point=[V["active"] / 2, -V["frame_d"] / 2, bar_top(V)]))
    return cmds, (bar_volume(V), bar_extra(V)), "Lock bar"

# ---------------------------------------------------------------------------
SCALE_W = [0.5, 0.6, 0.7]          # 1, 2, 3 dots; 2 dots is the drawn tick_w

def scale_coupon():
    """Three rows of the cm / 5 mm scale engraved at tick widths 0.5, 0.6, 0.7 (1-3 dots), with 0-2 numbers
    under the middle row. Print it top face down, like the bar, and fill it the way you'll fill the bar."""
    v = V
    cmds = params_cmds(deps("tick_d", "tick_1", "tick_2", "num_h"))
    X0, X1, Y0, T = -8.0, 23.0, -29.0, 2.4
    cmds.append(C("solid.box", name="Scale plate", body_name="Scale coupon", corner=[X0, Y0, -T], length=X1 - X0,
                  width=-Y0, height=T))
    vol = (X1 - X0) * -Y0 * T
    tops = [-1.5, -10.0, -21.5]
    lens = {0: v["tick_1"], 5: v["tick_2"]}
    for j, (w, yt) in enumerate(zip(SCALE_W, tops)):
        for m in range(0, 21, 5):
            L = lens[m % 10]
            cmds.append(C("solid.box", name=f"Row {j + 1} tick {m}", operation="cut", targets=["Scale coupon"],
                          corner=[m - w / 2, yt - L, -v["tick_d"]], length=w, width=L, height=v["tick_d"] + 1))
            vol -= w * L * v["tick_d"]
        for d in range(j + 1):
            cmds.append(C("solid.cylinder", name=f"Row {j + 1} dot {d + 1}", operation="cut", targets=["Scale coupon"],
                          diameter=1.2, height=2, base=[-4.5, yt - 1.0 - d * 1.9, -v["tick_d"]]))
            vol -= math.pi * 0.36 * v["tick_d"]
    cmds.append(C("inspect.measure"))
    cmds.append(C("sketch.create", plane="XY", offset=0, name="Coupon numbers"))
    yb = tops[1] - v["tick_1"] - 0.8 - v["num_h"]
    for k in range(3):
        cmds.append(C("sketch.text", text=str(k), at=[k * 10, yb], height="num_h", font=FONT, align="center"))
    cmds += [C("sketch.finish"),
             C("solid.emboss", name="Coupon numbers cut", sketch="Coupon numbers", depth="tick_d", mode="deboss",
               face=[15, -27.5, 0], targets=["Scale coupon"]),
             C("body.print_face", body="Scale coupon", point=[X0 + 1, Y0 + 1, 0])]
    return cmds, vol, "Scale coupon"

# ---------------------------------------------------------------------------
def board_cmds(v):
    return [
        C("solid.box", name="Board plate", body_name="Board", corner=["-margin_x", "-board_back", "-floor_t - skin"],
          length="active + 2 * margin_x", width="board_front + board_back", height="floor_t + skin"),
        C("solid.box", name="Frame pocket", operation="cut", targets=["Board"],
          corner=["-ear - pocket_clr", "-frame_d - pocket_clr", "-floor_t"], length="active + 2 * ear + 2 * pocket_clr",
          width="frame_d + 2 * pocket_clr", height="floor_t + 1 mm"),
        C("solid.fillet", name="Board corners", radius=3, edges=[
            [-v["margin_x"], v["board_front"], -2], [v["active"] + v["margin_x"], v["board_front"], -2],
            [-v["margin_x"], -v["board_back"], -2], [v["active"] + v["margin_x"], -v["board_back"], -2]]),
    ]

def board_volume(v):
    W, D, T = v["active"] + 2 * v["margin_x"], v["board_front"] + v["board_back"], v["floor_t"] + v["skin"]
    pocket = (v["active"] + 2 * v["ear"] + 2 * v["pocket_clr"]) * (v["frame_d"] + 2 * v["pocket_clr"]) * v["floor_t"]
    return W * D * T - pocket - 4 * 9 * (1 - math.pi / 4) * T

def board():
    cmds = params_cmds(deps("active", "margin_x", "board_front", "board_back", "floor_t", "skin", "ear", "frame_d",
                            "pocket_clr"))
    cmds += board_cmds(V)
    cmds.append(C("body.print_face", body="Board", point=[0, -50, -V["floor_t"] - V["skin"]]))
    return cmds, board_volume(V), "Board"

# ---------------------------------------------------------------------------
FIT_SLOTS = [1.95, 2.00, 2.05, 2.10, 2.15]

def coupon():
    """Five comb slots (1-5 dots) under a bridge, and #8 / #10 square neck holes."""
    v = V
    pitch, n = v["pitch"], len(FIT_SLOTS)
    W = n * pitch + 2 * 3
    L = 12.0
    top = v["pin_h"] + v["pin_gap"] + v["bridge_t"]
    cmds = params_cmds(deps("pitch", "pin_h", "pin_gap", "bridge_t", "floor_t"))
    cmds += [C("solid.box", name="Coupon block", body_name="Fit coupon", corner=[-3, -L, -2], length=W, width=L,
               height=2 + top)]
    vol = W * L * (2 + top)
    for i, sw in enumerate(FIT_SLOTS):
        x = (i + 0.5) * pitch - sw / 2
        cmds.append(C("solid.box", name=f"Slot {sw:.2f}", operation="cut", targets=["Fit coupon"],
                      corner=[x, -L - 1, 0], length=sw, width=L + 2, height=v["pin_h"] + v["pin_gap"]))
        vol -= sw * L * (v["pin_h"] + v["pin_gap"])
    # open window over the back 6 mm so a pin can be seen and pressed, as in the frame
    cmds.append(C("solid.box", name="Coupon window", operation="cut", targets=["Fit coupon"],
                  corner=[0, -L + 3, v["pin_h"] - 1], length=n * pitch, width=L - 6, height=top))
    tunnel_top = v["pin_h"] + v["pin_gap"]
    rib_x = n * pitch - sum(FIT_SLOTS)
    vol -= n * pitch * (L - 6) * (top - tunnel_top) + rib_x * (L - 6) * (tunnel_top - (v["pin_h"] - 1))
    # square neck test tab
    tab_w = 16.0
    cmds.append(C("solid.box", name="Neck tab", operation="join", targets=["Fit coupon"],
                  corner=[-3, 0, -2], length=W, width=tab_w, height=4))
    vol += W * tab_w * 4
    for j, (sq, xc) in enumerate(((4.65, W / 4 - 3), (5.4, 3 * W / 4 - 3))):
        cmds.append(C("solid.box", name=f"Neck {sq}", operation="cut", targets=["Fit coupon"],
                      corner=[xc - sq / 2, tab_w / 2 - sq / 2, -3], length=sq, width=sq, height=6))
        vol -= sq * sq * 4
    # orientation notch at the narrow-slot end (slot 1 = 1.95 mm, slot 5 = 2.15 mm)
    cmds.append(C("solid.box", name="Narrow end notch", operation="cut", targets=["Fit coupon"],
                  corner=[-3 - 1, tab_w - 3, -3], length=4, width=4, height=10))
    vol -= 3 * 3 * 4
    cmds.append(C("body.print_face", body="Fit coupon", point=[0, 4, -2]))
    return cmds, vol, "Fit coupon"

PARTS = {"pin": pin, "pin_coded": pin_coded, "frame": frame, "bar": bar, "board": board, "coupon": coupon, "scale": scale_coupon}

def run(name):
    if V3 and name in SHARED:
        print(f"{name}: v3 uses v1's ({BASE_PREFIX}_{name}): build it without --v3"); return False
    if name in ("pin", "pin_coded") and V["lanes"] != 64:
        print(f"{name}: every gauge size uses the same pins ({PIN_PREFIX}_{name}): build them without --lanes"); return False
    cmds, vol, body = PARTS[name]()
    for d in (BUILD, CAD, STL):
        d.mkdir(exist_ok=True)
    script = BUILD / f"{PREFIX}_{name}.json"
    stl = STL / f"{PREFIX}_{name}.stl"
    cmds = cmds + [C("inspect.measure")]
    if name not in MULTI_BODY:      # laid on its print face, ready to slice
        cmds.append(C("file.export", path=str(stl), format="stl", lay_on_print_faces=True, overwrite=True))
    else:          # one STL per colour, for the multi-colour print project (print_v3.py)
        for colour, bs in colour_groups(name).items():
            if bs:
                cmds.append(C("file.export_stl", path=str(STL / f"{PREFIX}_{name}_{colour}.stl"), bodies=bs))
    script.write_text(json.dumps({"commands": cmds}, indent=1))
    res = BUILD / f"{PREFIX}_{name}.results.json"
    r = subprocess.run(["solidcraft-cli", "run", str(script), "--save", str(CAD / f"{PREFIX}_{name}.solidcraft"),
                        "--quiet", "--results", "--json-out", str(res)], capture_output=True, text=True)
    if r.returncode:
        print(f"{name}: FAILED\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"); return False
    results = json.loads(res.read_text())
    ms = []
    for x in results:
        x = x.get("result", x) if isinstance(x, dict) else x
        if isinstance(x, dict) and "total" in x and "bodies" in x:
            ms.append(x)
    meas = ms[-1]
    got = ms[0]["total"]["volume_mm3"]
    extra = None
    if isinstance(vol, tuple):                     # (volume at the first measure, change after the second)
        vol, extra = vol
    if len(ms) > 1:
        print(f"{name:7}     engraved text removed {got - ms[1]['total']['volume_mm3']:.1f} mm3")
    if extra is not None:
        fin, want = meas["total"]["volume_mm3"], ms[1]["total"]["volume_mm3"] + extra
        print(f"{name:7}     final {fin:.1f} expected {want:.1f} ({(fin - want) / want * 100:+.3f} %)")
        if abs(fin - want) / want > 0.003:
            print(f"{name:7} BAD final volume"); return False
    bodies = [b["name"] for b in meas["bodies"]]
    if name == "bar" and V3:
        mk = sum(b["volume_mm3"] for b in meas["bodies"] if b["name"].startswith("Marker"))
        want = marker_black_area(V) * V["bar_inlay"]
        n_mk = sum(b["name"].startswith("Marker") for b in meas["bodies"])
        # a black cell that touches no other black cell is its own body (marker 12 has one)
        print(f"{name:7}     marker inlays: {n_mk} bodies, {mk:.2f} mm3, expected {want:.2f}")
        if n_mk < int(V["bar_marks"]) or abs(mk - want) > 0.01:
            print(f"{name:7} BAD marker inlays"); return False
    bb = [b for b in meas["bodies"] if b["name"] == body][0]["bbox"]
    ok = abs(got - vol) / vol < 0.003 and (bodies == [body] or (name in MULTI_BODY and body in bodies))
    print(f"{name:7} {'ok ' if ok else 'BAD'} volume {got:10.1f} expected {vol:10.1f} ({(got - vol) / vol * 100:+.3f} %) "
          f"bodies {bodies} bbox {[round(c, 2) for c in bb['min']]} .. {[round(c, 2) for c in bb['max']]}")
    return ok

if __name__ == "__main__":
    names = sys.argv[1:] or ((["pin_coded", "bar"] if V["lanes"] == 64 else ["bar"]) if V3 else
                             list(PARTS) if V["lanes"] == 64 else ["frame", "bar", "board"])
    sys.exit(0 if all([run(n) for n in names]) else 1)
