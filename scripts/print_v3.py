#!/usr/bin/env python3
"""Bambu Studio project for a v3 ("Ruler") gauge: the coded pins, the marked lock bar and the frame.

  python3 print_v3.py                 G2-16 v3: 16 pins + 2 spare, and its lock bar   -> print/g2-16-v3-A1.3mf
  python3 print_v3.py --lanes 64      G8-64 v3: 64 pins + 4 spare (several plates), and its lock bar
  python3 print_v3.py --spares 0

Needs the per-colour STLs that generate.py writes for these parts (generate.py --v3; --v3 --lanes 16 for its bar), and
Bambu Studio. It borrows Bambu Studio's presets and command line from the plate tool, scripts/plates.py (a copy of
printable-steam-engines', kept the same: see the README), which lays out one-colour parts; this script writes the
multi-colour objects itself: each pin and the bar is one object whose bodies are parts, each with its filament.
From plates.py it uses: Bambu, Bed, project_settings, plate_origin, clock, and MODEL, RELS, REL, TYPES.

The frame is v1's (same file; it has a plate of its own here, so the project prints a whole v3: add the keeper
rod, bolts, washers, wingnuts and rubber strip). A gauge already built only needs the pins and the bar. No board
or label is needed. Colours share a plate here (the user's choice for these specialised parts): a pin prints on its
side, so its bands are a few colour changes in each of its nine layers; the bar prints top down, so its markers
are its first three layers. Plates: pins (black, red, blue, yellow), then the bar (white, black), then the frame
(white, or any one colour). The A1's AMS
holds four spools: load black in place of white for the pins, and white back for the bar.

Nothing is written unless Bambu Studio slices every plate, finds every object on it, and every filament a plate
should use comes out of the slice with some plastic (so each part really went to its colour).
"""
import argparse, importlib.util, json, math, os, pathlib, shutil, struct, sys, tempfile, uuid, zipfile
from xml.sax.saxutils import quoteattr

ROOT = pathlib.Path(__file__).resolve().parent.parent
STL = ROOT / "stl"
PLATES = ROOT / "scripts" / "plates.py"         # the plate tool, a copy of printable-steam-engines' (see the README)

# the project's filaments: the user's AMS spools (2026-12-14) for the code colours, plus black and white
FIL = [
    ("Black", "#1d1d1d", "Bambu PLA Basic @BBL A1"),          # pin bodies, bar markers
    ("Red silk", "#e05a64", "Generic PLA Silk @BBL A1"),      # code: red
    ("Blue PLA+", "#2f7fd0", "eSUN PLA+ @BBL A1"),            # code: blue
    ("Gold silk", "#e8c34a", "Generic PLA Silk @BBL A1"),     # code: yellow
    ("White", "#e6e6e6", "Bambu PLA Basic @BBL A1"),          # the bar
]
# --petg: the user's PETG spools (2026-12-16) for a trial: no PETG blue or yellow on hand, so teal stands in for blue
# and gold for yellow until a test pin's photo shows the reader tells them apart (PLA bands in a PETG body would not
# stick: the two barely bond). Pins only: the bar and frame come from the PLA project.
FIL_PETG = [
    ("Black", "#1d1d1d", "Generic PETG @BBL A1"),             # pin bodies
    ("Red", "#c8102e", "Generic PETG @BBL A1"),               # code: red
    ("Teal", "#00808a", "Generic PETG @BBL A1"),              # code: blue (stand-in)
    ("Gold", "#d9a830", "Generic PETG @BBL A1"),              # code: yellow (stand-in)
]
PIN_PARTS = [("black", 0), ("red", 1), ("blue", 2), ("yellow", 3)]
BAR_PARTS = [("white", 4), ("black", 0)]
PIN_SET = {"sparse_infill_density": "100%"}                  # 1.8 mm thick: solid anyway
BAR_SET = {"wall_loops": "4", "sparse_infill_density": "40%"}
FRAME_SET = {"wall_loops": "3", "sparse_infill_density": "15%"}   # as the v1 projects print it
FRAME_FIL = 4                                                  # White (any one colour will do)
MARGIN, GAP, TOWER = 4.0, 4.0, 60.0


def load_plates():
    spec = importlib.util.spec_from_file_location("plates", PLATES)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def read_stl(path):
    with open(path, "rb") as f:
        f.seek(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read(50 * n)
    verts, index, tris = [], {}, []
    for v in struct.iter_unpack("<12x9f2x", data):
        t = []
        for k in (0, 3, 6):
            p = v[k:k + 3]
            if p not in index:
                index[p] = len(verts)
                verts.append(p)
            t.append(index[p])
        tris.append(t)
    return verts, tris


class Obj:
    """A multi-colour object: its parts' meshes turned into print orientation, sharing one origin (the middle of
    the object's footprint, its bottom at z 0)."""

    def __init__(self, name, files, turn, settings):
        self.name, self.settings = name, settings
        meshes = []
        for path, fil in files:
            v, t = read_stl(path)
            meshes.append(([turn(p) for p in v], t, fil))
        allv = [p for m in meshes for p in m[0]]
        lo = [min(p[i] for p in allv) for i in range(3)]
        hi = [max(p[i] for p in allv) for i in range(3)]
        self.size = (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])
        o = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2])
        self.parts = [([(x - o[0], y - o[1], z - o[2]) for x, y, z in v], t, fil) for v, t, fil in meshes]
        self.fils = sorted({fil for _, _, fil in self.parts})


def pin_turn(p):
    """Pin on its side: its x = 0 face on the bed. (x, y, z) -> (y, z, x), a turn."""
    x, y, z = p
    return (y, z, x)


def bar_turn(p):
    """Lock bar top down: turned half round X, so its top is on the bed (Obj sets the bottom at z 0)."""
    return (p[0], -p[1], -p[2])


def layout(objs, bed_w, bed_d, corner):
    """Rows of objects, left to right then away, kept out of the prime tower's corner. Returns plates of
    [(obj, x, y)] (x, y = the object's footprint middle on that plate)."""
    plates, cur, x, y, row_h = [], [], MARGIN, MARGIN, 0.0

    def clash(x0, y0, x1, y1):
        cx0, cy0, cx1, cy1 = corner
        return not (x1 + GAP <= cx0 or x0 >= cx1 + GAP or y1 + GAP <= cy0 or y0 >= cy1 + GAP)
    for o in objs:
        w, d = o.size[0], o.size[1]
        while True:
            if x + w > bed_w - MARGIN:
                x, y, row_h = MARGIN, y + row_h + GAP, 0.0
            if y + d > bed_d - MARGIN:
                plates.append(cur)
                cur, x, y, row_h = [], MARGIN, MARGIN, 0.0
                continue
            if clash(x, y, x + w, y + d):
                x += GAP
                if x + w > bed_w - MARGIN:
                    x, y, row_h = MARGIN, y + row_h + GAP, 0.0
                continue
            break
        cur.append((o, x + w / 2, y + d / 2))
        x += w + GAP
        row_h = max(row_h, d)
    if cur:
        plates.append(cur)
    return plates


def write_3mf(P, path, title, plates, names, bed, settings, version):
    """Like plates.write_project, but an object is several meshes (parts), each with its own filament."""
    resources, items, rels, conf, members = [], [], [], [], {}
    k = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", P.TYPES)
        z.writestr("_rels/.rels", P.RELS % (P.REL % ("/3D/3dmodel.model", 1)))
        oid = 0
        for pi, plate in enumerate(plates):
            ox, oy = P.plate_origin(pi, len(plates), bed)
            for o, x, y in plate:
                k += 1
                member = "/3D/Objects/object_%d.model" % k
                text = [P.MODEL, ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n']
                mesh_ids = []
                for v, t, fil in o.parts:
                    oid += 1
                    mesh_ids.append((oid, fil))
                    text.append('  <object id="%d" p:UUID="%s" type="model">\n   <mesh>\n    <vertices>\n' % (oid, uuid.uuid4()))
                    text += ['     <vertex x="%.7g" y="%.7g" z="%.7g"/>\n' % p for p in v]
                    text.append('    </vertices>\n    <triangles>\n')
                    text += ['     <triangle v1="%d" v2="%d" v3="%d"/>\n' % tuple(tr) for tr in t]
                    text.append('    </triangles>\n   </mesh>\n  </object>\n')
                text.append(' </resources>\n <build/>\n</model>\n')
                z.writestr(member[1:], "".join(text))
                rels.append(P.REL % (member, k))
                oid += 1
                obj = oid
                comps = "".join('    <component p:path="%s" objectid="%d" p:UUID="%s" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
                                % (member, mid, uuid.uuid4()) for mid, _ in mesh_ids)
                resources.append('  <object id="%d" p:UUID="%s" type="model">\n   <components>\n%s   </components>\n  </object>\n'
                                 % (obj, uuid.uuid4(), comps))
                items.append('  <item objectid="%d" p:UUID="%s" transform="1 0 0 0 1 0 0 0 1 %.6f %.6f 0" printable="1"/>\n'
                             % (obj, uuid.uuid4(), ox + x, oy + y))
                own = "".join('    <metadata key=%s value=%s/>\n' % (quoteattr(a), quoteattr(str(b)))
                              for a, b in sorted(o.settings.items()))
                parts = "".join('    <part id="%d" subtype="normal_part">\n      <metadata key="name" value=%s/>\n'
                                '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                                '      <metadata key="extruder" value="%d"/>\n    </part>\n'
                                % (mid, quoteattr("%s %s" % (o.name, names[fil].lower())), fil + 1) for mid, fil in mesh_ids)
                conf.append('  <object id="%d">\n    <metadata key="name" value=%s/>\n    <metadata key="extruder" value="%d"/>\n'
                            '%s%s  </object>\n' % (obj, quoteattr(o.name), mesh_ids[0][1] + 1, own, parts))
                members.setdefault(pi, []).append(obj)
        z.writestr("3D/_rels/3dmodel.model.rels", P.RELS % "".join(rels))
        z.writestr("3D/3dmodel.model", P.MODEL + ' <metadata name="Application">BambuStudio-%s</metadata>\n'
                   ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <metadata name="Title">%s</metadata>\n'
                   ' <resources>\n%s </resources>\n <build p:UUID="%s">\n%s </build>\n</model>\n'
                   % (version, title, "".join(resources), uuid.uuid4(), "".join(items)))
        for i, plate in enumerate(plates):
            conf.append('  <plate>\n    <metadata key="plater_id" value="%d"/>\n    <metadata key="plater_name" value=%s/>\n'
                        '    <metadata key="locked" value="false"/>\n' % (i + 1, quoteattr(plate_name(plate, names))))
            conf += ['    <model_instance>\n      <metadata key="object_id" value="%d"/>\n'
                     '      <metadata key="instance_id" value="0"/>\n    </model_instance>\n' % ob for ob in members[i]]
            conf.append('  </plate>\n')
        z.writestr("Metadata/model_settings.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n%s</config>\n'
                   % "".join(conf))
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=4))


def plate_name(plate, names):
    kinds = sorted({"Pins" if o.name.startswith("Pin") else o.name for o, _, _ in plate})
    fils = sorted({f for o, _, _ in plate for f in o.fils})
    return "%s (%s)" % (" + ".join(kinds), ", ".join(names[f] for f in fils))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lanes", type=int, default=16)
    ap.add_argument("--spares", type=int, help="spare pins (default 2 for a G2-16, 4 for a G8-64)")
    ap.add_argument("--keep", action="store_true", help="keep the working folder")
    ap.add_argument("--petg", action="store_true", help="pins only, in the PETG trial colours -> print/petg-trial/")
    ap.add_argument("--test", type=int, metavar="N", help="with --petg: just N pins on one plate, to photograph first")
    a = ap.parse_args()
    global FIL
    if a.test and not a.petg:
        ap.error("--test goes with --petg")
    if a.petg:
        FIL = FIL_PETG
    prefix = f"g{a.lanes // 8}-{a.lanes}-v3"
    spares = a.spares if a.spares is not None else (2 if a.lanes <= 16 else 4)
    pins = "g8-64-v3"                              # every gauge size uses the same pins
    base = f"g{a.lanes // 8}-{a.lanes}"                 # the frame is v1's (generate.py --lanes N)
    need = [STL / f"{pins}_pin_coded_{c}.stl" for c, _ in PIN_PARTS]
    if not a.petg:
        need += [STL / f"{prefix}_bar_{c}.stl" for c, _ in BAR_PARTS] + [STL / f"{base}_frame.stl"]
    missing = [p.name for p in need if not p.exists()]
    if missing:
        sys.exit(f"missing {', '.join(missing)}: run generate.py --v3 (pins) and generate.py --v3 --lanes N bar")
    P = load_plates()
    bambu = P.Bambu()
    model = bambu.model("A1")
    machine = bambu.preset("machine", "%s 0.4 nozzle" % model["name"])
    process = machine["default_print_profile"]
    bw, bd = [float(v) for v in machine["printable_area"][2].split("x")]
    right, back = [float(v) >= 0.5 for v in machine.get("default_wipe_tower_pos", "0x1").split("x")]
    cx = bw - MARGIN - TOWER if right else MARGIN
    cy = bd - MARGIN - TOWER if back else MARGIN
    corner = (cx, cy, cx + TOWER, cy + TOWER)

    n_pins = a.test or a.lanes + spares
    pins = [Obj(f"Pin {i + 1}", [(STL / f"{pins}_pin_coded_{c}.stl", f) for c, f in PIN_PARTS], pin_turn, PIN_SET)
            for i in range(n_pins)]
    plates = layout(pins, bw, bd, corner)
    if not a.petg:
        bar = Obj("Lock bar", [(STL / f"{prefix}_bar_{c}.stl", f) for c, f in BAR_PARTS], bar_turn, BAR_SET)
        frame = Obj("Frame", [(STL / f"{base}_frame.stl", FRAME_FIL)], lambda p: p, FRAME_SET)   # STL already bottom down
        plates += layout([bar], bw, bd, corner) + layout([frame], bw, bd, corner)
    names = [f[0] for f in FIL]
    bed = P.Bed(bw, bd, float(machine["printable_height"]), int(MARGIN), [])

    work = tempfile.mkdtemp(prefix="print_v3-")
    out = ROOT / "print" / f"{prefix}-A1.3mf"
    if a.petg:
        out = ROOT / "print" / "petg-trial" / (f"v3-test-pins-petg-A1.3mf" if a.test else f"{prefix}-pins-petg-A1.3mf")
    try:
        settings = P.project_settings(bambu, work, machine, process, FIL)
        if model.get("default_bed_type"):
            settings["curr_bed_type"] = model["default_bed_type"]
        settings["enable_prime_tower"] = "1"
        settings["wipe_tower_x"] = ["%g" % (corner[0] + 10)] * len(plates)
        settings["wipe_tower_y"] = ["%g" % (corner[1] + 12)] * len(plates)
        title = f"{prefix.upper()} coded pins, marked lock bar and frame for the {model['name']}"
        if a.petg:
            title = f"{'Test' if a.test else prefix.upper()} coded pins in PETG (trial colours) for the {model['name']}"
        write_3mf(P, os.path.join(work, "draft.3mf"), title, plates, names, bed, settings, settings["version"])
        bambu.run(work, "--arrange", "0", "--export-3mf", "project.3mf", "draft.3mf")
        answer = bambu.run(work, "--arrange", "0", "--slice", "0", "project.3mf")
        sliced = {s["id"]: s for s in answer.get("sliced_plates", [])}
        problems, lines = [], []
        total_t = total_g = 0.0
        for i, plate in enumerate(plates):
            s = sliced.get(i + 1)
            if not s:
                problems.append(f"plate {i + 1} was not sliced")
                continue
            got = {o["name"] for o in s.get("objects", [])}
            for o, _, _ in plate:
                if o.name not in got:
                    problems.append(f"plate {i + 1}: the slicer did not find {o.name}")
            used = {}
            for f in s.get("filaments", []):
                used[int(f.get("id", 0))] = float(f.get("total_used_g", 0))
            want = sorted({f for o, _, _ in plate for f in o.fils})
            base = 0 if 0 in used else 1          # Bambu Studio 2.9 numbers the slice's filaments from 1
            for f in want:
                g = used.get(f + base, 0.0)
                if g <= 0:
                    problems.append(f"plate {i + 1}: no {names[f]} came out of the slice (was a part given its filament?)")
            if s.get("warning_message"):
                problems.append(f"plate {i + 1}: {s['warning_message']}")
            t, g = s["total_predication"], sum(used.values())
            total_t, total_g = total_t + t, total_g + g
            lines.append(f"plate {i + 1}: {plate_name(plate, names)}: {len(plate)} objects, {P.clock(t)}, {g:.0f} g  ("
                         + ", ".join(f"{names[f]} {used.get(f + base, 0):.1f} g" for f in want) + ")")
        lines.append(f"all {len(plates)} plates: {P.clock(total_t)}, {total_g:.0f} g (plastic includes purge and prime tower)")
        for ln in lines:
            print(ln)
        if problems:
            a.keep = True
            sys.exit("NOT WRITTEN:\n  " + "\n  ".join(problems))
        out.parent.mkdir(exist_ok=True)
        shutil.copyfile(os.path.join(work, "project.3mf"), out)
        out.with_suffix(".txt").write_text("\n".join(lines) + "\n")
        print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} MB); Bambu Studio sliced every plate, found every "
              f"object, and every colour came out of the slice")
    finally:
        if a.keep:
            print("working folder kept:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
