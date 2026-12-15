#!/opt/homebrew/bin/python3
"""Working assembly of the gauge in SolidCraft, with a test shape to press the pins against.

  /opt/homebrew/bin/python3 rig.py                     every test shape, G8-64
  /opt/homebrew/bin/python3 rig.py concave pipe        only those
  /opt/homebrew/bin/python3 rig.py --lanes 16 concave  the 2-inch G2-16
  /opt/homebrew/bin/python3 rig.py pipe --photo        also render a photo of the result and read it with read_gauge.py
  /opt/homebrew/bin/python3 rig.py --list              the test shapes
  /opt/homebrew/bin/python3 rig.py --pins coded pipe   coded pins (colour bands along the spine, read from a photo
                                                       by read_gauge.py --coded); files g8-64_coded_<shape>
  /opt/homebrew/bin/python3 rig.py --compare           plain and coded pins on the same shapes, each read from its
                                                       photo (grid reader / code reader), side by side
  --view straight|behind|front                         the photo's camera (default straight down)
  /opt/homebrew/bin/python3 rig.py --v3 --assembly     the gauge alone, pins on the example profile, interference
                                                       checked: solidcraft/g8-64-v3_assembly.solidcraft (--lanes 16: G2-16 v3)
  /opt/homebrew/bin/python3 rig.py --repress scripts/build/rig/g8-64_pipe.solidcraft
                                  after moving the shape in the app (and saving): press again from there

Each run writes scripts/build/rig/<gauge>_<shape>.solidcraft. Open it in SolidCraft:
  - The board is grounded; the frame, lock bar and hardware are fixed to it.
  - Every pin is on a slider joint "Lane n" (0 = pushed fully back, `travel` = fully out), limited
    like the real keeper slot. Drag a pin, or set its value in the joint's panel.
  - The test shape stands on the board on a planar joint "Shape on board": drag it about, or turn it.
  - Pins and shape are one contact set, saved switched off. Switch Contact Sets on and a pin dragged
    by hand stops on the shape. (SolidCraft's contact stops a moving part; it doesn't push other parts.)
    Coded rigs have no contact set: 64 coded pins of 25 bodies each are more than one set takes.
  - The motion study "Press" is a capture: the pins start fully out, the shape comes in from 60 mm
    further off and pushes each pin back from the step it touches it. Its values come from the script's
    contact search, so after moving the shape, save and run --repress to remake it.

The script plays the study, reads every lane's value back and compares it with the shape's true outline
at the lane's centre line (at board level). With --photo it renders the result as a phone photo
(reader_test.py's renderer, the shape lifted away) and runs read_gauge.py on it, so the table shows
the whole chain: shape -> pins -> photo -> reading. Results: scripts/build/rig/<gauge>_<shape>.json / .csv.
"""
import json, math, pathlib, shutil, subprocess, sys
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate as gen
import assembly
from generate import C, V

ROOT = HERE.parent
CAD, OUT = ROOT / "solidcraft", HERE / "build" / "rig"
PIN_FILE = CAD / "g8-64_pin.solidcraft"          # every gauge size uses the same pin
CODED_PIN_FILE = CAD / f"{gen.PIN_PREFIX}_pin_coded.solidcraft"    # v3 (--v3): the longer ruler pin
CODED = gen.V3                                    # set by --pins coded (and in turn by --compare); v3 pins are all coded
SURFACE = "table"                                 # v3 photos: --surface table|board|label
VIEW = "straight"                                 # --view: the rendered photo's camera
STEPS = 100
LANES = int(V["lanes"])
W_ACT = V["active"]


# --------------------------------------------------------------------------- test shapes
# Each shape is an outline in the board plane (x across, y away from the gauge; the face the pins
# meet is the low-y side), stood up `height` mm. `lean` tilts every side wall outwards (an extrude
# taper), so the face overhangs the pins at the top: the fin touches before the point does.
# `at` = where the outline's (0, 0) goes: x on the board, and y as a gauge value (travel from rest).

def circle(cx, cy, r, n=180):
    return [(cx + r * math.sin(2 * math.pi * k / n), cy - r * math.cos(2 * math.pi * k / n)) for k in range(n)]

def u_notch(width=50.8, depth=39.5, mouth=26.0, notch=34.5, n=40):
    """The concave test piece from the 2026-12 photos (as modelled from them): a plate with a round-bottomed U."""
    r, cx = mouth / 2, width / 2
    pts = [(0, 0), (cx - r, 0), (cx - r, notch - r)]
    pts += [(cx - r * math.cos(math.pi * k / n), notch - r + r * math.sin(math.pi * k / n)) for k in range(1, n)]
    return pts + [(cx + r, notch - r), (cx + r, 0), (width, 0), (width, depth), (0, depth)]

def moulding(width):
    """A crown-moulding-like face, the same curve as assembly.py's example capture."""
    xs = np.linspace(0, width, int(width) + 1)
    def y(x):
        u = min(max(x / width, 0), 1)
        base = 8 + 30 * (0.5 - 0.5 * math.cos(math.pi * min(1, u / 0.55)))
        ogee = 10 * math.sin(2 * math.pi * (u - 0.55) / 0.45) if u > 0.55 else 0
        step = 9 if u > 0.80 else 0
        bead = 3.5 * math.exp(-((u - 0.22) / 0.035) ** 2)
        return base + ogee + step + bead - 8
    face = [(x, y(x)) for x in xs]
    # the step at u = 0.8 as a real vertical step
    out = []
    for (x0, y0), (x1, y1) in zip(face, face[1:]):
        out.append((x0, y0))
        if abs(y1 - y0) > 4:
            out.append((x0 + 0.01, y1))
    out.append(face[-1])
    return out + [(width, 70), (0, 70)]

def steps(width):
    """Square steps that fall on and between lanes."""
    w = width / 4
    ys = [0, 10, 25, 45]
    pts = []
    for i, yv in enumerate(ys):
        pts += [(i * w, yv), ((i + 1) * w, yv)]
    return pts + [(width, 70), (0, 70)]

def shapes():
    mid = W_ACT / 2
    return {
        "block":    dict(outline=[(0, 0), (W_ACT + 10, 0), (W_ACT + 10, 30), (0, 30)], height=25, at=(-5, 30),
                         note="flat face across every lane at 30 mm: every lane should read 30.0"),
        "concave":  dict(outline=u_notch(), height=12, at=(mid - 25.4, 12),
                         note="the U-notched test plate photographed in December, mouth at 12 mm"),
        "pipe":     dict(outline=circle(0, 30.16, 30.16), height=40, at=(mid, 15),
                         note="2 in pipe (60.3 mm OD) standing on end, nearest point at 15 mm"),
        "moulding": dict(outline=moulding(W_ACT + 6), height=25, at=(-3, 4),
                         note="crown-moulding-like face with a bead and a sharp 9 mm step"),
        "steps":    dict(outline=steps(W_ACT + 6), height=25, at=(-3, 5),
                         note="square steps of 10, 15 and 20 mm: how a step between lanes reads"),
        "ramp":     dict(outline=[(0, 0), (W_ACT + 6, 56 * (W_ACT + 6) / W_ACT), (W_ACT + 6, 80), (0, 80)], height=25,
                         at=(-3, 2 - 56 * 3 / W_ACT), note="a straight face from 2 mm at lane 1 to 58 mm at the last lane: the whole travel"),
        "overhang": dict(outline=[(0, 0), (60, 0), (60, 30), (0, 30)], height=30, lean=25, at=(mid - 30, 30),
                         note="face leaning 25 deg over the pins: the fin top touches first"),
    }


def shape_cmds(name, s):
    cmds = [C("sketch.create", plane="XY", name="Outline"),
            C("sketch.line", points=[[round(x, 4), round(y, 4)] for x, y in s["outline"]], closed=True),
            C("sketch.finish")]
    ex = dict(name="Shape", body_name=name.capitalize(), sketch="Outline", distance=s["height"])
    if s.get("lean"):
        ex["taper"] = s["lean"]
    cmds.append(C("solid.extrude", **ex))
    cmds.append(C("appearance.assign", bodies=[name.capitalize()], color="#b98a5a"))
    return cmds


def true_profile(s, place=None):
    """The face at board level along each lane's centre line, as gauge values (None: nothing there).
    place: the shape's world placement (3 x 4 rows, as SolidCraft gives it); default where `at` puts it."""
    if place is None:
        ox, oy = s["at"]
        place = [[1, 0, 0, ox], [0, 1, 0, oy + V["rest"]], [0, 0, 1, 0]]
    m = np.asarray(place, float)
    pts = [(m[0, 0] * x + m[0, 1] * y + m[0, 3], m[1, 0] * x + m[1, 1] * y + m[1, 3] - V["rest"]) for x, y in s["outline"]]
    out = []
    for n in range(LANES):
        xc = (n + 0.5) * V["pitch"]
        ys = []
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            if (x0 - xc) * (x1 - xc) <= 0 and x0 != x1:
                ys.append(y0 + (y1 - y0) * (xc - x0) / (x1 - x0))
            elif x0 == x1 == xc:
                ys += [y0, y1]
        out.append(round(min(ys), 3) if ys else None)
    return out


# --------------------------------------------------------------------------- the assembly
def build_design(path, cmds, base=None):
    """Run a command script into a new design at path (or on the design `base`), save it, return the replies."""
    script = OUT / (path.stem + (".press.json" if base else ".json"))     # command scripts stay in scripts/build/rig
    script.write_text(json.dumps({"commands": cmds}, indent=1))
    res = script.with_suffix(".results.json")
    cmd = ["solidcraft-cli", "run", str(script)] + (["--in", str(base)] if base else ["--save", str(path)])
    r = subprocess.run(cmd + ["--quiet", "--results", "--json-out", str(res)], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:])
        try:
            print(json.dumps(json.loads(res.read_text()).get("error"), indent=1)[:3000])
        except Exception:
            pass
        raise SystemExit(f"{path.name}: build failed")
    out = json.loads(res.read_text())
    return out["results"] if isinstance(out, dict) else out


def hardware():
    """Two designs: the rubber strip (it rests on every pin, so contact checks must see it apart from the rod),
    and the keeper rod with the bolts, washers and wingnuts."""
    names = gen.deps("active", "frame_d", "pin_h", "tpu", "rod_d", "rod_len", "ear", "bolt_clear", "rod_z",
                     "floor_t", "head_h", "crown")
    hw = assembly.hardware_cmds(V)
    strip = [c for c in hw if c["params"].get("name") == "Strip"]
    rest = [c for c in hw if c["params"].get("name") != "Strip"]
    build_design(OUT / f"{gen.PREFIX}_strip.solidcraft", gen.params_cmds(names) + strip +
                 [C("appearance.assign", bodies=["Strip"], color=assembly.COLOURS["Strip"])])
    build_design(OUT / f"{gen.PREFIX}_hardware.solidcraft", gen.params_cmds(names) + rest + [
        C("appearance.assign", bodies=["Rod"], color=assembly.COLOURS["Rod"]),
        C("appearance.assign", bodies=["Bolt L", "Bolt R", "Washer L", "Washer R", "Wingnut L", "Wingnut R"],
          color="#a7a9ac", pbr={"metallic": 0.9, "roughness": 0.35, "dielectric_ior": 1.5})])
    for kind in ("Pin", "Pin red", "Pin blue"):
        shutil.copyfile(PIN_FILE, OUT / f"{kind.lower().replace(' ', '_')}.solidcraft")
    v3 = (["--v3"] if gen.V3 else []) + (["--lanes", str(LANES)] if LANES != 64 else [])
    # each part where it lives: the pins (any size) under g8-64[-v3], frame and board v1's, the bar the gauge's own
    need = [("pin_coded", gen.PIN_PREFIX, ["--v3"] if gen.V3 else []),
            ("frame", gen.BASE_PREFIX, ["--lanes", str(LANES)] if LANES != 64 else []),
            ("board", gen.BASE_PREFIX, ["--lanes", str(LANES)] if LANES != 64 else []),
            ("bar", gen.PREFIX, v3)]
    for part, pre, flags in need:
        if not (CAD / f"{pre}_{part}.solidcraft").exists():
            subprocess.run([sys.executable, str(HERE / "generate.py"), *flags, part], check=True)
    if gen.V3 and not (ROOT / "print" / "paper" / f"{gen.PREFIX}_board.json").exists():
        subprocess.run([sys.executable, str(HERE / "make_svg.py"), *v3], check=True)
    shutil.copyfile(CODED_PIN_FILE, OUT / f"pin_coded{'_v3' if gen.V3 else ''}.solidcraft")


def pin_kind(n):
    if CODED:                                     # coded pins: one kind, black with inlays (no marker pins)
        return "Pin"
    return "Pin red" if n % 8 == 0 else "Pin blue" if n % 8 == 4 else "Pin"


def design_path(name):
    return OUT / f"{gen.PREFIX}{'_coded' if CODED and not gen.V3 else ''}_{name}.solidcraft"


def rig_cmds(name, s, shape_file):
    v = V
    cmds = [
        C("component.insert_design", path=str(CAD / f"{gen.BASE_PREFIX}_board.solidcraft"), name="Board", parent="root"),
        C("component.insert_design", path=str(CAD / f"{gen.BASE_PREFIX}_frame.solidcraft"), name="Frame", parent="root"),
        C("component.insert_design", path=str(CAD / f"{gen.PREFIX}_bar.solidcraft"), name="Lock bar", parent="root",
          translate=[0, 0, v["crown"]]),
        C("component.insert_design", path=str(OUT / f"{gen.PREFIX}_hardware.solidcraft"), name="Hardware", parent="root"),
        C("component.insert_design", path=str(OUT / f"{gen.PREFIX}_strip.solidcraft"), name="Strip", parent="root"),
        C("joint.as_built", type="rigid", a="Frame:1", b="Strip:1", name="Strip under bar"),
        C("joint.as_built", type="rigid", a="Board:1", b="Frame:1", name="Frame in board"),
        C("joint.as_built", type="rigid", a="Frame:1", b="Lock bar:1", name="Bar on frame"),
        C("joint.as_built", type="rigid", a="Frame:1", b="Hardware:1", name="Hardware in frame"),
    ]
    seen, occ = {}, []
    for n in range(LANES):
        kind = pin_kind(n)
        seen[kind] = seen.get(kind, 0) + 1
        occ.append(f"{kind}:{seen[kind]}")
        x0 = (n + 0.5) * v["pitch"] - v["pin_w"] / 2
        # one copy of the pin file per colour: a reused insert joins the first link to the same file
        pin_file = OUT / (f"pin_coded{'_v3' if gen.V3 else ''}.solidcraft" if CODED else
                          f"{kind.lower().replace(' ', '_')}.solidcraft")
        cmds.append(C("component.insert_design", path=str(pin_file), name=kind, parent="root", reuse=seen[kind] > 1,
                      translate=[round(x0, 4), round(v["rest"], 4), 0]))
    for n in range(LANES):
        xc = (n + 0.5) * v["pitch"]
        cmds.append(C("joint.as_built", type="slider", a="Frame:1", b=occ[n], name=f"Lane {n + 1}",
                      at={"occurrence": occ[n], "point": [round(xc, 4), round(v["rest"], 4), 0], "z": [0, 1, 0]},
                      limits=[[0, round(v["travel"], 4)]], quiet=True))
    if shape_file is None:                        # the plain assembly (--assembly): no test shape
        return finish_rig_cmds(cmds, occ, with_shape=False)
    ox, oy = s["at"]
    cmds += [
        C("component.insert_design", path=str(shape_file), name="Shape", parent="root",
          translate=[round(ox, 4), round(oy + v["rest"], 4), 0]),
        C("joint.as_built", type="planar", a="Board:1", b="Shape:1", name="Shape on board",
          at={"occurrence": "Shape:1", "point": [round(ox, 4), round(oy + v["rest"], 4), 0], "z": [0, 0, 1],
              "x": [1, 0, 0]}),          # x across the gauge, y away from it, angle about the shape's (0, 0)
    ]
    if not CODED:     # a coded pin is 25 bodies: 64 of them are too many for one contact set
        cmds += [C("contact.create", occurrences=occ + ["Shape:1"], name="Pins and shape"),
                 C("contact.enable_sets", enabled=False)]
    return finish_rig_cmds(cmds, occ, with_shape=True)


def finish_rig_cmds(cmds, occ, with_shape):
    v = V
    looks = [("Board", "#f1eee6"), ("Frame", "#e6e6e6")] + ([("Shape", "#b98a5a")] if with_shape else [])
    if not gen.V3:                                # the v3 bar keeps its body colours (white, black markers)
        looks.append(("Lock bar", "#e6e6e6"))
    if not CODED:                                 # coded pins keep their own body colours (black, inlays)
        looks += [("Pin", "#d9b44a"), ("Pin red", "#c8102e"), ("Pin blue", "#1f5fbf")]
    for comp, col in looks:
        cmds.append(C("appearance.assign", components=[comp], color=col))
    # checks: what holds the pins back at 0 and out at `travel` (the keeper rod in the slot), then the press
    cmds += [
        C("joint.list", summary=True, quiet=True),
        C("joint.drive", joint="Lane 1", value=round(v["travel"] / 2, 4), quiet=True),
        C("joint.find_limits", joint="Lane 1", occurrences=[occ[0]], against=["Hardware:1"]),
        C("joint.drive", joint="Lane 1", value=0, quiet=True),
    ]
    return cmds, occ


def run_shape(name, photo=False, quiet=False):
    s = shapes()[name]
    OUT.mkdir(parents=True, exist_ok=True)
    shape_file = OUT / f"shape_{gen.PREFIX}_{name}.solidcraft"
    build_design(shape_file, shape_cmds(name, s))
    cmds, occ = rig_cmds(name, s, shape_file)
    design = design_path(name)
    res = build_design(design, cmds)
    summary, limits = res[-4], res[-2]
    lim = limits["values"][0]
    stop = lambda b: b if isinstance(b, str) else f"{b['a']} / {b['b']}"
    print(f"\n{gen.NAME}{' (coded pins)' if CODED and not gen.V3 else ''} + {name}: {s['note']}")
    print(f"  joints: {summary.get('summary', {}).get('by_type')}, floating chains {len(summary.get('floating', []))}")
    print(f"  lane 1 travel between the keeper slot's stops on the rod: {lim['min']:.2f} .. {lim['max']:.2f} mm "
          f"(stopped by {stop(lim['min_by'])} and {stop(lim['max_by'])}; slider limits 0 .. {V['travel']:g})")
    return press_and_report(design, name, photo, quiet)


def occurrences():
    seen, occ = {}, []
    for n in range(LANES):
        kind = pin_kind(n)
        seen[kind] = seen.get(kind, 0) + 1
        occ.append(f"{kind}:{seen[kind]}")
    return occ


def press_and_report(design, name, photo=False, quiet=False):
    """Find where every pin meets the shape where it now stands, set the pins there, remake the Press study."""
    s, occ = shapes()[name], occurrences()
    # 1. pins back to 0, then how far each can go out before it meets the shape (joint.find_limits bisects to
    #    0.01 mm; driving into contact runs out of SolidCraft's sweep budget on many-sided shapes)
    cmds = [C("contact.enable_sets", enabled=False)]
    cmds += [C("joint.drive", joint=f"Lane {n + 1}", value=0, quiet=True) for n in range(LANES)]
    cmds += [C("occurrence.properties", occurrence="Shape:1"), C("joint.list", kinds=["planar"], quiet=True),
             C("motion.list")]
    cmds += [C("joint.find_limits", joint=f"Lane {n + 1}", occurrences=[occ[n]], against=["Shape:1"])
             for n in range(LANES)]
    res = build_design(design, cmds, base=design)
    place = res[LANES + 1]["placement"]["world"]["matrix"]
    shape_joint = res[LANES + 2]["joints"][0]
    jv = {v["name"]: v["value"] for v in shape_joint["values"]}
    studies = res[LANES + 3].get("studies", [])
    found = res[-LANES:]
    vals, clash = [], []
    for n, f in enumerate(found):
        if f.get("overlapping_at_start"):
            clash.append(n + 1)
        m = f["values"][0]["max"]
        vals.append(V["travel"] if m is None else min(V["travel"], max(0.0, m)))

    # 2. the pins where they stop, and the Press study: pins fully out, the shape 60 mm further off, the shape
    #    comes in and each pin is pushed back from the step it is touched (study steps STEPS)
    T = V["travel"]
    keys = [{"joint": "Shape on board", "index": 1, "points": [[0, round(jv["y"] + T, 4)], [STEPS, round(jv["y"], 4)]]},
            {"joint": "Shape on board", "index": 0, "points": [[0, round(jv["x"], 4)], [STEPS, round(jv["x"], 4)]]},
            {"joint": "Shape on board", "index": 2, "points": [[0, round(jv["angle"], 4)], [STEPS, round(jv["angle"], 4)]]}]
    for n, val in enumerate(vals):
        pts = [[0, round(T, 4)]]
        if val < T - 1e-6:
            k = round(STEPS * val / T, 3)
            pts += ([[k, round(T, 4)]] if 0 < k < STEPS else []) + [[STEPS, round(val, 4)]]
        else:
            pts += [[STEPS, round(T, 4)]]
        keys.append({"joint": f"Lane {n + 1}", "points": pts})
    cmds = [C("contact.enable_sets", enabled=False)]
    cmds += [C("joint.drive", joint=f"Lane {n + 1}", value=round(val, 4), quiet=True) for n, val in enumerate(vals)]
    if any(st.get("name") == "Press" for st in studies):
        cmds.append(C("motion.delete", study="Press"))
    # contact stays off when saved: the study's values already come from the contact search, and SolidCraft's
    # contact sweep runs out of budget on the study's big moves (turn Contact Sets on to drag a pin onto the shape)
    cmds += [C("motion.study", name="Press", steps=STEPS, keys=keys), C("file.save", path=str(design))]
    build_design(design, cmds, base=design)

    gauge = [round(v, 2) for v in vals]
    truth = true_profile(s, place)
    rows = []
    for n in range(LANES):
        t = truth[n]
        touching = gauge[n] < V["travel"] - 0.01
        rows.append({"lane": n + 1, "true": t, "pins": gauge[n], "touching": touching,
                     "pins_minus_true": round(gauge[n] - t, 2) if (t is not None and touching) else None})
    if photo:
        read_photo(design.stem, gauge, rows)

    moved = any(abs(jv[k]) > 1e-6 for k in jv)
    if moved:
        print(f"  shape moved in the app: x {jv['x']:+.2f} mm, y {jv['y']:+.2f} mm, turned {jv['angle']:+.2f} deg")
    if clash:
        print(f"  WARNING: the shape overlaps lanes {clash} with the pins pushed fully back: move it further off")
    hdr = f"  {'lane':>4} {'true':>7} {'pins':>7} {'diff':>6}" + (f" {'photo':>7} {'diff':>6}" if photo else "")
    if not quiet:
        print(hdr)
    for r in (rows if not quiet else []):
        f = lambda x: f"{x:7.2f}" if isinstance(x, (int, float)) else f"{'-':>7}"
        d = lambda x: f"{x:+6.2f}" if isinstance(x, (int, float)) else f"{'':>6}"
        line = f"  {r['lane']:4d} {f(r['true'])} {f(r['pins'])} {d(r['pins_minus_true'])}"
        if photo:
            line += f" {f(r.get('photo'))} {d(r.get('photo_minus_true'))}" + ("  weak" if r.get("weak") else "")
        if not r["touching"]:
            line += "  (no contact: pin fully out)"
        print(line)
    diffs = [abs(r["pins_minus_true"]) for r in rows if r["pins_minus_true"] is not None]
    if diffs:
        print(f"  pins vs true outline: {len(diffs)} lanes touching, mean {np.mean(diffs):.2f}, worst {max(diffs):.2f} mm")
    if photo:
        pd = [abs(r["photo_minus_true"]) for r in rows if r.get("photo_minus_true") is not None]
        if pd:
            how = "ruler reader, no label" if gen.V3 else "code reader" if CODED else "grid reader"
            print(f"  photo reading ({how}, {VIEW} view) vs true outline: mean {np.mean(pd):.2f}, worst {max(pd):.2f} mm")
    (OUT / f"{design.stem}.json").write_text(json.dumps(
        {"shape": name, "note": s["note"], "shape_joint": jv, "lanes": rows}, indent=1))
    with open(OUT / f"{design.stem}.csv", "w") as f:
        keys = list(rows[0].keys())
        f.write(",".join(keys) + "\n")
        for r in rows:
            f.write(",".join("" if r.get(k) is None else str(r.get(k)) for k in keys) + "\n")
    snap = OUT / f"{design.stem}.png"
    subprocess.run(["solidcraft-cli", "snapshot", "--no-grid", "--no-axes", "--in", str(design), "--out", str(snap),
                    "--width", "1600", "--height", "1000", "--camera",
                    json.dumps({"target": [W_ACT / 2, 10, 0], "yaw": -0.6, "pitch": 0.85, "distance": 2.0 * W_ACT + 60})],
                   capture_output=True)
    print(f"  design: {design}\n  picture: {snap}")
    return rows


def views():
    """Cameras for the rendered photo: (position, look-at, roll), board mm."""
    cx, h = W_ACT / 2, (330 if LANES == 64 else 260)
    return {"straight": ((cx, -20, h), (cx, -20, 0), 0.0),
            "behind": ((cx - 0.3 * W_ACT, -150, h + 10), (cx, -10, 0), 0.15),     # behind and to the side, ~24 deg
            "front": ((cx + 0.04 * W_ACT, 110, h + 30), (cx, -15, 0), 0.0)}       # from the tip side, ~19 deg


def read_photo(stem, gauge, rows):
    """Render the pins as a phone photo and read it back: the grid reader for plain pins, the code reader
    (read_gauge.py --coded) for coded pins."""
    argv, sys.argv = sys.argv, [sys.argv[0], str(OUT / "reader")]     # reader_test takes its scratch folder from argv
    import reader_test as rt, read_gauge as rg, cv2
    sys.argv = argv
    B = json.loads((ROOT / "print" / "paper" / f"{gen.PREFIX}_board.json").read_text())
    cam, tgt, roll = views()[VIEW]
    surface = SURFACE if gen.V3 else "label"
    img = rt.render(B, rt.label_texture(gen.PREFIX) if surface == "label" else None, np.array(gauge), cam, tgt,
                    rt.f35(26), "black", "white", seed=1, roll=roll, coded=CODED, surface=surface)
    path = OUT / f"{stem}_{VIEW}{'_' + surface if gen.V3 else ''}_photo.jpg"
    cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if gen.V3:                                    # v3: the ruler reader (with the label in view, the grid reader too)
        info, vals, grid = rg.read_ruler(path, focal35=26, out_dir=OUT, quiet=True)
        weak = [d["check"] != "ok" for d in info["lanes"]]
        for r, g in zip(rows, grid if grid is not None else [None] * len(rows)):
            r["grid"] = None if g is None else round(float(g), 2)
    elif CODED:
        info, vals = rg.read_code(path, focal35=26, out_dir=OUT, quiet=True)
        weak = [d["check"] != "ok" for d in info["lanes"]]
    else:
        info, tip, tail = rg.read(path, focal35=26, out_dir=OUT, quiet=True)
        vals = (tip + tail) / 2
        weak = [d["check"] != "ok" for d in info["lanes"]]
    for r, v, w in zip(rows, vals, weak):
        r["photo"] = round(float(v), 2)
        r["weak"] = bool(w)
        r["photo_minus_true"] = round(r["photo"] - r["true"], 2) if r["pins_minus_true"] is not None else None


def compare(names):
    """Plain and coded pins pressed on the same shapes, each read from its own photo; one table per shape."""
    global CODED
    summary = []
    for name in names:
        CODED = False
        plain = run_shape(name, photo=True, quiet=True)
        CODED = True
        coded = run_shape(name, photo=True, quiet=True)
        CODED = False
        print(f"\n{gen.NAME} + {name}, {VIEW} view: plain pins read by the grid reader vs coded pins read by the code reader")
        print(f"  {'lane':>4} {'true':>7} {'pins':>7} {'coded':>7} {'grid':>7} {'diff':>6} {'code':>7} {'diff':>6}")
        out = []
        for a, b in zip(plain, coded):
            f = lambda x: f"{x:7.2f}" if isinstance(x, (int, float)) else f"{'-':>7}"
            d = lambda x: f"{x:+6.2f}" if isinstance(x, (int, float)) else f"{'':>6}"
            gd = round(a["photo"] - a["pins"], 2)
            cd = round(b["photo"] - b["pins"], 2)
            print(f"  {a['lane']:4d} {f(a['true'])} {f(a['pins'])} {f(b['pins'])} {f(a['photo'])} {d(gd)}{'*' if a['weak'] else ' '}"
                  f"{f(b['photo'])} {d(cd)}{'*' if b['weak'] else ' '}")
            out.append({"lane": a["lane"], "true": a["true"], "pins_plain": a["pins"], "pins_coded": b["pins"],
                        "grid_read": a["photo"], "grid_minus_pins": gd, "grid_flagged": a["weak"],
                        "code_read": b["photo"], "code_minus_pins": cd, "code_flagged": b["weak"]})
        same = max(abs(a["pins"] - b["pins"]) for a, b in zip(plain, coded))
        g = [abs(o["grid_minus_pins"]) for o in out]
        c = [abs(o["code_minus_pins"]) for o in out]
        miss_g = sum(1 for o in out if abs(o["grid_minus_pins"]) > 1 and not o["grid_flagged"])
        miss_c = sum(1 for o in out if abs(o["code_minus_pins"]) > 1 and not o["code_flagged"])
        print(f"  (diff = photo reading minus the pins' real values; * = the reader flagged the lane)")
        print(f"  pins: plain and coded stop within {same:.2f} mm of each other (same outside shape)")
        print(f"  grid reader: mean {np.mean(g):.2f}, worst {max(g):.2f} mm, {sum(o['grid_flagged'] for o in out)} flagged, "
              f"{miss_g} lanes off by > 1 mm and not flagged")
        print(f"  code reader: mean {np.mean(c):.2f}, worst {max(c):.2f} mm, {sum(o['code_flagged'] for o in out)} flagged, "
              f"{miss_c} lanes off by > 1 mm and not flagged")
        keys = list(out[0])
        with open(OUT / f"{gen.PREFIX}_compare_{name}_{VIEW}.csv", "w") as fh:
            fh.write(",".join(keys) + "\n")
            for o in out:
                fh.write(",".join("" if o[k] is None else str(o[k]) for k in keys) + "\n")
        summary.append((name, np.mean(g), max(g), miss_g, np.mean(c), max(c), miss_c))
    print(f"\nsummary, {VIEW} view (photo reading minus the pins, mm; 'silent' = off by > 1 mm and not flagged)")
    print(f"  {'shape':9} {'grid mean':>9} {'worst':>6} {'silent':>6}   {'code mean':>9} {'worst':>6} {'silent':>6}")
    for n, gm, gw, gs, cm, cw, cs in summary:
        print(f"  {n:9} {gm:9.2f} {gw:6.2f} {gs:6d}   {cm:9.2f} {cw:6.2f} {cs:6d}")


def compare_v3(names):
    """v3 pins pressed on each shape and read from two photos: on a wooden table (no label: the ruler reader alone)
    and on the v3 label (the ruler reader, plus the grid reader as a check). With the v1/v2 comparison's csv for
    the same shape and view (rig.py --compare without --v3), its grid (v1) and code (v2) columns are added."""
    global SURFACE
    summary = []
    for name in names:
        SURFACE = "table"
        rows = run_shape(name, photo=True, quiet=True)
        free = [dict(r) for r in rows]
        SURFACE = "label"
        read_photo(design_path(name).stem, [r["pins"] for r in rows], rows)
        old = {}
        f12 = OUT / f"g8-64_compare_{name}_{VIEW}.csv"
        if f12.exists():
            lines = f12.read_text().splitlines()
            keys = lines[0].split(",")
            for ln_ in lines[1:]:
                d = dict(zip(keys, ln_.split(",")))
                old[int(d["lane"])] = d
        print(f"\n{gen.NAME} + {name}, {VIEW} view: photo reading minus the pins' real values (* = the reader flagged it)")
        hdr = f"  {'lane':>4} {'pins':>6} {'v3 alone':>9} {'v3+label':>9} {'grid':>7}"
        if old:
            hdr += f" {'v1 grid':>8} {'v2 code':>8}"
        print(hdr)
        out = []
        for a, b in zip(free, rows):
            d = lambda x: f"{x:+6.2f}" if isinstance(x, (int, float)) else f"{'-':>6}"
            da = round(a["photo"] - a["pins"], 2)
            db = round(b["photo"] - b["pins"], 2)
            dg = round(b["grid"] - b["pins"], 2) if b.get("grid") is not None else None
            line = f"  {a['lane']:4d} {a['pins']:6.2f}   {d(da)}{'*' if a['weak'] else ' '}  {d(db)}{'*' if b['weak'] else ' '} {d(dg)}"
            o = {"lane": a["lane"], "true": a["true"], "pins": a["pins"], "v3_alone_minus_pins": da,
                 "v3_alone_flagged": a["weak"], "v3_label_minus_pins": db, "v3_label_flagged": b["weak"],
                 "grid_on_v3_minus_pins": dg}
            if old:
                od = old[a["lane"]]
                g1, c2 = float(od["grid_minus_pins"]), float(od["code_minus_pins"])
                line += f"  {d(g1)}{'*' if od['grid_flagged'] == 'True' else ' '} {d(c2)}{'*' if od['code_flagged'] == 'True' else ' '}"
                o.update(v1_grid_minus_pins=g1, v1_flagged=od["grid_flagged"] == "True",
                         v2_code_minus_pins=c2, v2_flagged=od["code_flagged"] == "True")
            print(line)
            out.append(o)

        def stat(key, flag):
            v = [abs(o[key]) for o in out if o.get(key) is not None]
            silent = sum(1 for o in out if o.get(key) is not None and abs(o[key]) > 1 and not o.get(flag, False))
            unfl = [abs(o[key]) for o in out if o.get(key) is not None and not o.get(flag, False)]
            return (np.mean(v), max(unfl) if unfl else 0.0, sum(bool(o.get(flag)) for o in out), silent) if v else None
        cols = [("v3 alone (no label)", "v3_alone_minus_pins", "v3_alone_flagged"),
                ("v3 + label (ruler)", "v3_label_minus_pins", "v3_label_flagged")]
        if old:
            cols += [("v1 grid reader", "v1_grid_minus_pins", "v1_flagged"), ("v2 code reader", "v2_code_minus_pins", "v2_flagged")]
        res = {c: stat(k, f) for c, k, f in cols}
        for c, r in res.items():
            if r:
                print(f"  {c:20} mean {r[0]:.2f}, worst unflagged {r[1]:.2f} mm, {r[2]} flagged, {r[3]} silent (> 1 mm, not flagged)")
        keys = list(out[0])
        with open(OUT / f"{gen.PREFIX}_compare_{name}_{VIEW}.csv", "w") as fh:
            fh.write(",".join(keys) + "\n")
            for o in out:
                fh.write(",".join("" if o.get(k) is None else str(o.get(k)) for k in keys) + "\n")
        summary.append((name, res))
    print(f"\nsummary, {VIEW} view: mean / worst unflagged (mm), flagged, silent")
    for name, res in summary:
        print(f"  {name:9} " + "   ".join(f"{c.split(' (')[0]}: {r[0]:.2f}/{r[1]:.2f} {r[2]}f {r[3]}s" for c, r in res.items() if r))


def build_assembly():
    """The gauge as an assembly with no test shape: board, frame, lock bar, rod, strip, bolts and wingnuts, and every pin
    on its slider, set out to the example profile of assembly.py. Checks: the keeper slot's stops on the rod, and an
    interference check of every body against every other (pairs inside one part are skipped: a coded pin's inlays
    fill its recesses exactly). Writes scripts/build/<gauge>_assembly.solidcraft and a picture."""
    import assembly as asm
    cmds, occ = rig_cmds("assembly", None, None)
    vals = [min(V["travel"], asm.profile(n)) for n in range(LANES)]
    cmds += [C("joint.drive", joint=f"Lane {n + 1}", value=round(val, 4), quiet=True) for n, val in enumerate(vals)]
    cmds.append(C("inspect.interference", skip_within="occurrence"))
    design = CAD / f"{gen.PREFIX}_assembly.solidcraft"
    res = build_design(design, cmds)
    summary, limits, inter = res[-LANES - 5], res[-LANES - 3], res[-1]
    inter = inter.get("result", inter)
    lim = limits["values"][0]
    stop = lambda b: b if isinstance(b, str) else f"{b['a']} / {b['b']}"
    print(f"{gen.NAME} assembly: {design}")
    print(f"  joints: {summary.get('summary', {}).get('by_type')}, floating chains {len(summary.get('floating', []))}")
    print(f"  lane 1 travel between the keeper slot's stops on the rod: {lim['min']:.2f} .. {lim['max']:.2f} mm "
          f"(stopped by {stop(lim['min_by'])} and {stop(lim['max_by'])}; slider limits 0 .. {V['travel']:g})")
    print(f"  pins set to the example profile, {min(vals):.1f} .. {max(vals):.1f} mm")
    print(f"  interference: {inter.get('count')} overlaps in {inter.get('checked')} bodies "
          f"({inter.get('pairs_intersected')} pairs intersected, {len(inter.get('unchecked') or [])} unchecked)")
    for i in (inter.get("interferences") or [])[:10]:
        print(f"    {i.get('a')} / {i.get('b')}: {i.get('volume_mm3', i.get('volume'))} mm3")
    snap = ROOT / "snapshots" / f"{gen.PREFIX}_assembly.png"
    subprocess.run(["solidcraft-cli", "snapshot", "--no-grid", "--no-axes", "--in", str(design), "--out", str(snap),
                    "--width", "1600", "--height", "1000", "--camera",
                    json.dumps({"target": [W_ACT / 2, -20, 0], "yaw": -0.6, "pitch": 0.8, "distance": 1.6 * W_ACT + 180})],
                   capture_output=True)
    print(f"  picture: {snap}")
    return inter


def main():
    args = sys.argv[1:]
    if "--list" in args:
        for k, s in shapes().items():
            print(f"{k:9} {s['note']}")
        return
    global CODED, VIEW
    photo = "--photo" in args
    vals_of = lambda flag: args[args.index(flag) + 1] if flag in args else None
    if vals_of("--view"):
        VIEW = vals_of("--view")
        if VIEW not in views():
            raise SystemExit(f"--view: one of {', '.join(views())}")
    CODED = gen.V3 or vals_of("--pins") == "coded"
    global SURFACE
    SURFACE = vals_of("--surface") or SURFACE
    if "--repress" in args:
        design = pathlib.Path(vals_of("--repress")).resolve()
        if ("-v3_" in design.name) != gen.V3:
            raise SystemExit("a v3 rig needs --v3 (and a v1/v2 rig must not have it)")
        name = design.stem.split("_", 1)[1]
        CODED = gen.V3 or name.startswith("coded_")
        name = name.removeprefix("coded_")
        print(f"{gen.NAME} + {name}: pressing again where the shape stands in {design.name}")
        press_and_report(design, name, photo)
        return
    skip = {vals_of(f) for f in ("--view", "--pins", "--repress", "--surface")}
    names = [a for a in args if not a.startswith("--") and a not in skip] or list(shapes())
    for n in names:
        if n not in shapes():
            raise SystemExit(f"unknown shape {n}: try --list")
    OUT.mkdir(parents=True, exist_ok=True)
    hardware()
    if "--assembly" in args:
        build_assembly()
        return
    if "--compare" in args:
        (compare_v3 if gen.V3 else compare)(names)
        return
    for n in names:
        run_shape(n, photo)


if __name__ == "__main__":
    main()
