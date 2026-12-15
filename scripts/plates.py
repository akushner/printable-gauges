#!/usr/bin/env python3
"""Lay the printed parts out on plates and write them as a Bambu Studio project, ready to slice and print.

Run it from a model's folder (or give the folder as the first argument):

    python3 ../scripts/plates.py                         for the A1, one filament per plate
    python3 ../scripts/plates.py --printer H3C           another printer: bed and presets come from Bambu Studio
    python3 ../scripts/plates.py --printer H3C --mixed   fewest plates: filaments share a plate (AMS and the like)
    python3 ../scripts/plates.py --with glass            include a part the manifest calls optional
    python3 ../scripts/plates.py --printers              the printers Bambu Studio knows, with their beds
    python3 ../scripts/plates.py --refresh               remake every project in print/ whose parts have changed
    python3 ../scripts/plates.py --manifest parts.json   any other set of STLs; scripts/build/plates.json shows the format

The parts come from the model's scripts/build/plates.json, which its generate.py writes. The project
goes to the model's print/<name>-<printer>.3mf, with a drawing of the plates (.svg) and a table of
each plate's time and plastic (.txt) beside it.

Each part's outline on the bed is taken from its STL, one cell to the millimetre, and tried at eight
angles. Parts go down largest first, each where it keeps the group smallest, so that a part can sit
in a corner beside another that lies across the bed, or inside its openings. The fewest plates win;
after that, a part that takes most of the bed has it to itself, and parts lie square. A plate holds
one filament unless --mixed is given; a part whose manifest entry names a "support" filament also
brings that one, for the layers of support that touch it, and its plate keeps a corner for the
prime tower. Otherwise a part's support is printed in the part's own filament. The slicer wants one
layer height on a plate with a prime tower, so the parts on such a plate must agree on it. The parts
the manifest puts on a named plate (the fit test) come first; with --mixed, only the named plates
the manifest lists in "mixed_plates" are kept, if it has that list.

The project carries the printer, process and filament presets, a name for each plate, and each
part's filament and its own settings. Bambu Studio itself loads the project and saves it again, so
the file is in its own hand.

Nothing is written unless it passes two checks. The layout is drawn afresh from the finished file,
a quarter of a millimetre to the cell, and no part may be off the printable area or nearer another
than the gap. Then Bambu Studio slices every plate, and must report each part on its plate where it
was put, and on a plate with several filaments the prime tower inside the corner kept for it.

Needs Bambu Studio installed (2.9.2 was used). Set BAMBU_STUDIO to its executable if it is not in
the usual place. Sharing plates has been run for the A1, P3C and H3C; on the printers with two
nozzles (H2D, H2C, X2D) the slicer refuses the filament mapping, and they work one filament per plate.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
import zipfile
from xml.sax.saxutils import quoteattr

PAD = 24            # spare cells round the bed in the occupancy map, so a part's clearance can hang over the edge
PLATE_GAP = 0.2     # Bambu Studio sets its plates out in a grid, a fifth of a bed apart
TOWER = 60          # side of the corner kept for the prime tower on a plate that may hold several filaments
TOWER_MIXED = 70    # with --mixed: a plate may hold six or seven filaments, and their tower is wider
FINE = 4            # cells to the millimetre in the check of the finished layout
SUPPORT_SPREAD = 4.0  # how far a part's support may reach past its outline (the feet of tree support under a small
                      # barb: 3.7 mm): kept clear like a brim


# ============================================================ outlines as rows of bits
def read_stl(path):
    """Vertices (each once) and triangles of a binary STL."""
    with open(path, "rb") as f:
        f.seek(80)
        count = struct.unpack("<I", f.read(4))[0]
        data = f.read(50 * count)
    if len(data) != 50 * count:
        sys.exit("%s is not a binary STL" % path)
    verts, index, tris = [], {}, []
    for v in struct.iter_unpack("<12x9f2x", data):
        t = []
        for k in (0, 3, 6):
            p = v[k:k + 3]
            i = index.get(p)
            if i is None:
                i = index[p] = len(verts)
                verts.append(p)
            t.append(i)
        if t[0] != t[1] and t[1] != t[2] and t[0] != t[2]:
            tris.append(t)
    return verts, tris


class Shape:
    """A part's shadow on the bed at one angle.

    rows[j] has bit i set where the part covers the cell i, j. The cell 0, 0 has its corner at gx, gy
    in the part's own coordinates once turned; ext is the exact extent there: x0, y0, x1, y1.
    """

    def __init__(self, deg, rows, w, gx, gy, ext):
        self.deg, self.rows, self.w, self.h, self.gx, self.gy, self.ext = deg, rows, w, len(rows), gx, gy, ext

    def clear(self, brim, gap):
        """Work out the room this shape needs: its brim, then the gap to its neighbours."""
        self.b, self.f = brim, brim + gap
        self.occ = dilate(self.rows, self.b)
        fat = dilate(self.rows, self.f)
        self.fat_runs = [(j, runs(bits)) for j, bits in enumerate(fat) if bits]


def shadow(us, vs, tris, w, h):
    """Rows of bits for the cells a mesh covers, seen from above. us, vs: its vertices in cells, from the grid's corner.

    Every cell the mesh touches is set; what falls outside the grid is drawn on its edge.
    """
    rows, wm, hm = [0] * h, w - 1, h - 1
    for a, b, d in tris:
        ua, va, ub, vb, ud, vd = us[a], vs[a], us[b], vs[b], us[d], vs[d]
        # faces that look up cover the whole shadow of a closed solid, so the others are left out
        if (ub - ua) * (vd - va) - (ud - ua) * (vb - va) <= 0.0:
            continue
        r0, r1 = min(max(int(min(va, vb, vd)), 0), hm), min(max(int(max(va, vb, vd)), 0), hm)
        if r0 == r1:
            i0, i1 = min(max(int(min(ua, ub, ud)), 0), wm), min(max(int(max(ua, ub, ud)), 0), wm)
            rows[r0] |= ((2 << (i1 - i0)) - 1) << i0
            continue
        edges = ((ua, va, ub, vb), (ub, vb, ud, vd), (ud, vd, ua, va))
        for r in range(r0, r1 + 1):
            top, lo, hi = r + 1, 1e18, -1e18
            for p, q, e, t in edges:
                if r <= q <= top:
                    lo, hi = min(lo, p), max(hi, p)
                for line in (r, top):
                    if (q < line) != (t < line):
                        u = p + (e - p) * (line - q) / (t - q)
                        lo, hi = min(lo, u), max(hi, u)
            if hi >= lo:
                i0, i1 = min(max(int(lo), 0), wm), min(max(int(hi), 0), wm)
                rows[r] |= ((2 << (i1 - i0)) - 1) << i0
    return rows


def raster(verts, tris, deg):
    """The shadow of a mesh turned deg about the vertical, on a grid that starts at its own corner."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    xs = [c * x - s * y for x, y, _ in verts]
    ys = [s * x + c * y for x, y, _ in verts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = max(1, int(math.ceil(x1 - x0 - 1e-9))), max(1, int(math.ceil(y1 - y0 - 1e-9)))
    return Shape(deg, shadow([x - x0 for x in xs], [y - y0 for y in ys], tris, w, h), w, x0, y0, (x0, y0, x1, y1))


def quarter(s):
    """The same shape a quarter turn further, anticlockwise."""
    out = [0] * s.w
    for y, bits in enumerate(s.rows):
        bit = 1 << (s.h - 1 - y)
        while bits:
            low = bits & -bits
            out[low.bit_length() - 1] |= bit
            bits ^= low
    x0, y0, x1, y1 = s.ext
    return Shape(s.deg + 90, out, s.h, -(s.gy + s.h), s.gx, (-y1, x0, -y0, x1))


def dilate(rows, r):
    """Grow a shape by r cells all round. The result starts r cells lower and further left."""
    if r == 0:
        return list(rows)
    out = [0] * (len(rows) + 2 * r)
    half = [int(math.sqrt(r * r - d * d)) for d in range(-r, r + 1)]
    for y, bits in enumerate(rows):
        if not bits:
            continue
        bits <<= r
        wide = [bits]
        for k in range(1, r + 1):
            wide.append(wide[-1] | (bits << k) | (bits >> k))
        for d in range(2 * r + 1):
            out[y + d] |= wide[half[d]]
    return out


def runs(bits):
    """First and last cell of each run of set bits."""
    out, x = [], 0
    while bits:
        low = (bits & -bits).bit_length() - 1
        bits >>= low
        x += low
        n = (bits ^ (bits + 1)).bit_length() - 1
        out.append((x, x + n - 1))
        bits >>= n
        x += n
    return out


def smear(bits, n):
    """bits, together with bits moved down by 1, 2 ... n places."""
    have = 0
    while have < n:
        step = min(have + 1, n - have)
        bits |= bits >> step
        have += step
    return bits


def edge(rows):
    """The cells of a shape that have an empty neighbour: its outline, for the drawing."""
    out = []
    for j, r in enumerate(rows):
        below = rows[j - 1] if j else 0
        above = rows[j + 1] if j + 1 < len(rows) else 0
        out.append(r & ~(r & (r << 1) & (r >> 1) & below & above))
    return out


# ================================================================== parts and plates
class Part:
    def __init__(self, spec, root, filaments, defaults, mesh=None):
        self.name, self.title = spec["name"], spec.get("title", spec["name"])
        self.path = os.path.normpath(os.path.join(root, spec["stl"]))
        self.filament = filaments.index(spec["filament"])
        # the layers of support that touch a part may be in another filament (PETG under PLA)
        self.support = filaments.index(spec["support"]) if spec.get("support") else None
        self.settings = dict(defaults, **spec.get("settings", {}))
        self.layer = None
        if "layer_height" in self.settings:     # kept as text in one spelling: "0.20" and 0.2 both read "0.2"
            try:
                self.layer = "%g" % float(self.settings["layer_height"])
            except (TypeError, ValueError):
                where = "the settings of %s" % self.name if "layer_height" in spec.get("settings", {}) \
                    else 'the manifest\'s "defaults"'
                sys.exit('"layer_height" in %s is %r, which is not a number' % (where, self.settings["layer_height"]))
        self.group, self.optional = spec.get("plate"), spec.get("optional", False)
        self.verts, self.tris = mesh or read_stl(self.path)
        xs, ys, zs = zip(*self.verts)
        self.origin = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs))
        self.half = ((max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2)
        self.height = max(zs) - min(zs)
        brim = self.settings.get("brim_type", "auto_brim") not in ("no_brim", "auto_brim")
        self.brim = float(self.settings.get("brim_width", 0)) if brim else 0.0
        if self.settings.get("enable_support") == "1":      # support spreads past the part's own outline
            self.brim = max(self.brim, SUPPORT_SPREAD)

    def shapes(self, gap):
        """The distinct shadows of this part: at 0 and 45 degrees, and each a quarter turn on, three times."""
        if not hasattr(self, "_shapes"):
            found, seen = [], set()
            for deg in (0, 45):
                s = raster(self.verts, self.tris, deg)
                for _ in range(4):
                    key = (s.w, tuple(s.rows))
                    if key not in seen:
                        seen.add(key)
                        # two shadows can be a cell's diagonal nearer than their cells show
                        s.clear(int(math.ceil(self.brim)), int(math.ceil(gap + math.sqrt(2))))
                        found.append(s)
                    s = quarter(s)
            self._shapes = found
        return self._shapes

    def fitting(self, gap, bed):
        """The shadows the bed is large enough for."""
        return [s for s in self.shapes(gap) if s.w + 2 * s.b <= bed.x1 - bed.x0 and s.h + 2 * s.b <= bed.y1 - bed.y0]

    def square(self, gap, bed):
        """Of those, the ones with the smallest rectangle round them: the part lying square, which makes a tidier plate."""
        fit = self.fitting(gap, bed)
        least = min([s.w * s.h for s in fit] or [0])
        return [s for s in fit if s.w * s.h <= 1.05 * least]


class Bed:
    """A printer's plate, in millimetres: its size, the strip kept clear at its edge, and where not to print."""

    def __init__(self, width, depth, height, margin, zones):
        self.w, self.d, self.height, self.zones = int(width), int(depth), height, list(zones)
        self.x0, self.y0, self.x1, self.y1 = margin, margin, self.w - margin, self.d - margin

    def rows(self, k=1):
        """The zones to keep clear as rows of bits, k cells to the millimetre."""
        out = [0] * ((self.d + 2 * PAD) * k)
        for x0, y0, x1, y1 in self.zones:
            i0, i1 = max(0, int(x0 * k)), min(self.w * k, int(math.ceil(x1 * k))) - 1
            for y in range(max(0, int(y0 * k)), min(self.d * k, int(math.ceil(y1 * k)))):
                if i1 >= i0:
                    out[y + PAD * k] |= ((2 << (i1 - i0)) - 1) << (i0 + PAD * k)
        return out


class Plate:
    def __init__(self, bed):
        self.bed, self.rows, self.items, self.box = bed, bed.rows(), [], None
        self.name = ""

    def add(self, part, shape, x, y):
        b = shape.b
        for j, bits in enumerate(shape.occ):
            self.rows[y - b + PAD + j] |= bits << (x - b + PAD)
        box = (x - b, y - b, x + shape.w + b, y + shape.h + b)
        o = self.box
        self.box = box if o is None else (min(o[0], box[0]), min(o[1], box[1]), max(o[2], box[2]), max(o[3], box[3]))
        self.items.append((part, shape, x, y))

    def spot(self, shape, low):
        """The best place for a shape here: (cost, x, y), x and y being the cell its own corner goes to.

        With low set, the place whose top edge is lowest; otherwise the one that enlarges the
        rectangle round everything on the plate least.
        """
        bed, b, f, w, h = self.bed, shape.b, shape.f, shape.w, shape.h
        xlo, xhi, ylo, yhi = bed.x0 + b, bed.x1 - b - w, bed.y0 + b, bed.y1 - b - h
        if xhi < xlo or yhi < ylo:
            return None
        span, shift, rows, box, best = (1 << (xhi - xlo + 1)) - 1, xlo - f + PAD, self.rows, self.box, None
        for y in range(ylo, yhi + 1):
            if low and best is not None and y + h >= best[0][0]:
                break
            base, bad = y - f + PAD, 0
            for j, rr in shape.fat_runs:
                p = rows[base + j]
                if p:
                    for a, e in rr:
                        bad |= smear(p, e - a) >> a
            ok = ~(bad >> shift) & span
            if not ok:
                continue
            first = xlo + (ok & -ok).bit_length() - 1
            if low:
                tries = [((y + h, first), first)]
            elif box is None:
                tries = [(((w + 2 * b) * (h + 2 * b), y, first), first)]
            else:
                # the leftmost free place at or right of the rectangle's left edge, and the nearest to its left
                k = max(0, box[0] + b - xlo)
                at = [xlo + k + ((ok >> k) & -(ok >> k)).bit_length() - 1] if ok >> k else []
                under = ok & ((1 << k) - 1)
                at += [xlo + under.bit_length() - 1] if under else []
                tries = []
                for x in at:
                    area = ((max(box[2], x + w + b) - min(box[0], x - b))
                            * (max(box[3], y + h + b) - min(box[1], y - b)))
                    tries.append(((area, y, x), x))
            for cost, x in tries:
                if best is None or cost < best[0]:
                    best = (cost, x, y)
        return best

    def centre(self):
        """Move everything together to the middle of the bed, unless that would put a part where it may not print."""
        bed, box = self.bed, self.box
        dx, dy = (bed.x0 + bed.x1 - box[0] - box[2]) // 2, (bed.y0 + bed.y1 - box[1] - box[3]) // 2
        if not (dx or dy):
            return
        zone = bed.rows()
        for part, shape, x, y in self.items:
            for j, rr in shape.fat_runs:
                p = zone[y + dy - shape.f + PAD + j]
                for a, e in rr:
                    if p & (((2 << (e - a)) - 1) << (a + x + dx - shape.f + PAD)):
                        return
        items, self.rows, self.items, self.box = self.items, zone, [], None
        for part, shape, x, y in items:
            self.add(part, shape, x + dx, y + dy)

    def used(self):
        """Share of the bed's printable area under the parts."""
        cells = sum(bin(bits).count("1") for _, shape, _, _ in self.items for bits in shape.rows)
        return cells / float((self.bed.x1 - self.bed.x0) * (self.bed.y1 - self.bed.y0))


def pack(parts, bed, gap, low, square):
    plates = []
    for part in parts:
        for plate in plates + [Plate(bed)]:
            best = None
            for shape in (part.square(gap, bed) if square else part.fitting(gap, bed)):
                s = plate.spot(shape, low)
                if s and (best is None or s[0] < best[0][0]):
                    best = (s, shape)
            if best:
                plate.add(part, best[1], best[0][1], best[0][2])
                if plate not in plates:
                    plates.append(plate)
                break
        else:
            least = min(part.shapes(gap), key=lambda s: max(s.w, s.h))
            sys.exit("%s does not fit a %d x %d mm bed at any angle: it needs %d x %d mm clear"
                     % (part.name, bed.w, bed.d, least.w + 2 * least.b, least.h + 2 * least.b))
    return plates


def nest(parts, bed, gap):
    """Fewest plates for these parts.

    Of the ways that manage it, in this order: a part that takes most of the bed has it to itself (a
    small part that came loose beside it would spoil the longest print); parts lie square; and they
    lie closest together.
    """
    half = (bed.x1 - bed.x0) * (bed.y1 - bed.y0) / 2.0
    big = [p for p in parts if min([s.w * s.h for s in p.fitting(gap, bed)] or [0]) > half]
    rest = [p for p in parts if p not in big]
    best = None
    orders = (lambda p: -max(s.w * s.h for s in p.shapes(gap)), lambda p: -max(max(s.w, s.h) for s in p.shapes(gap)))
    for alone in ((True, False) if big and rest else (False,)):
        for square in (True, False):
            for order in orders:
                for low in (False, True):
                    if alone:
                        plates = [pack([p], bed, gap, low, square)[0] for p in big]
                        plates += pack(sorted(rest, key=order), bed, gap, low, square)
                    else:
                        plates = pack(sorted(parts, key=order), bed, gap, low, square)
                    score = (len(plates), not alone, not square,
                             sum((p.box[2] - p.box[0]) * (p.box[3] - p.box[1]) for p in plates))
                    if best is None or score < best[0]:
                        best = (score, plates)
    for plate in best[1]:
        plate.centre()
    return best[1]


# ====================================================================== Bambu Studio
class Bambu:
    """The installed Bambu Studio: its printer, process and filament presets, and its command line."""

    def __init__(self):
        places = [os.environ.get("BAMBU_STUDIO"), "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
                  shutil.which("bambu-studio"), shutil.which("BambuStudio"),
                  r"C:\Program Files\Bambu Studio\bambu-studio.exe"]
        self.exe = next((p for p in places if p and os.path.exists(p)), None)
        if not self.exe:
            print("Bambu Studio was not found; set BAMBU_STUDIO to its executable", file=sys.stderr)
            sys.exit(3)
        here = os.path.dirname(os.path.realpath(self.exe))
        places = [os.environ.get("BAMBU_PROFILES"), os.path.join(here, "..", "Resources", "profiles", "BBL"),
                  os.path.join(here, "resources", "profiles", "BBL"), os.path.join(here, "..", "resources", "profiles", "BBL")]
        self.profiles = next((p for p in places if p and os.path.isdir(p)), None)
        if not self.profiles:
            sys.exit("Bambu Studio's printer profiles were not found; set BAMBU_PROFILES to its profiles/BBL folder")

    def raw(self, kind, name):
        path = os.path.join(self.profiles, kind, name + ".json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return json.load(f)

    def preset(self, kind, name):
        """A preset with everything it inherits and includes folded in, which is what the command line needs."""
        d = self.raw(kind, name)
        if d is None:
            sys.exit("Bambu Studio has no %s preset called %s" % (kind, name))
        out = self.preset(kind, d["inherits"]) if d.get("inherits") else {}
        for inc in d.get("include", []):
            out.update({k: v for k, v in self.raw(kind, inc).items() if k not in ("name", "type", "instantiation")})
        out.update({k: v for k, v in d.items() if k not in ("include", "inherits")})
        return out

    def models(self):
        out = []
        for f in sorted(os.listdir(os.path.join(self.profiles, "machine"))):
            d = self.raw("machine", f[:-5]) if f.endswith(".json") else None
            if d and d.get("type") == "machine_model":
                out.append(d)
        return out

    def model(self, asked):
        want = asked.lower().replace("bambu lab ", "")
        for d in self.models():
            if d["name"].lower().replace("bambu lab ", "") == want:
                return d
        sys.exit("Bambu Studio has no printer called %s; --printers lists them" % asked)

    def filament(self, kind, machine):
        """The preset to print a material with on this printer: its own default for PLA, else a generic one."""
        first = machine["default_filament_profile"][0] if kind == "PLA" else None
        if first and self.raw("filament", first):
            return first
        for stem in (("Bambu PLA Basic", "Generic PLA") if kind == "PLA" else ("Generic %s" % kind,)):
            for f in sorted(os.listdir(os.path.join(self.profiles, "filament"))):
                if f.startswith(stem + " @") and self.raw("filament", f[:-5]).get("instantiation") == "true":
                    if machine["name"] in self.preset("filament", f[:-5]).get("compatible_printers", []):
                        return f[:-5]
        sys.exit("found no %s filament preset for %s; name one in the manifest" % (kind, machine["name"]))

    def run(self, where, *args):
        """Run the command line in a folder; its answer is what it leaves in result.json there."""
        result = os.path.join(where, "result.json")
        if os.path.exists(result):
            os.remove(result)
        cmd = [self.exe, "--datadir", os.path.join(where, "data"), "--debug", "1", "--outputdir", where] + list(args)
        done = subprocess.run(cmd, cwd=where, capture_output=True, text=True)
        answer = json.load(open(result)) if os.path.exists(result) else {}
        if done.returncode != 0 or answer.get("return_code", 0) != 0:
            tail = (done.stdout + done.stderr).strip().splitlines()[-6:]
            sys.exit("Bambu Studio failed (%s): %s\n%s"
                     % (done.returncode, answer.get("error_string", "no result"), "\n".join(tail)))
        return answer


def zones(machine, bed_w, bed_d):
    """Rectangles of the bed the printer's profile says to keep clear."""
    out = []
    for key in ("bed_exclude_area", "head_wrap_detect_zone", "wrapping_exclude_area"):
        pts = [tuple(float(v) for v in p.split("x")) for p in machine.get(key) or [] if "x" in p]
        if len(pts) >= 3:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            box = (max(0.0, min(xs)), max(0.0, min(ys)), min(bed_w, max(xs)), min(bed_d, max(ys)))
            if box[2] > box[0] and box[3] > box[1]:
                out.append(box)
    return out


CUBE = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0), (0, 0, 10), (10, 0, 10), (10, 10, 10), (0, 10, 10)]
CUBE_FACES = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
              (3, 0, 4), (3, 4, 7)]


def project_settings(bambu, where, machine, process, filaments):
    """The settings block of a project for these presets, as Bambu Studio itself writes it."""
    def save(kind, name, label, **more):
        d = dict(bambu.preset(kind, name), **more)
        d["from"] = "system"
        path = os.path.join(where, label + ".json")
        with open(path, "w") as f:
            json.dump(d, f)
        return path

    with open(os.path.join(where, "seed.stl"), "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", len(CUBE_FACES)))
        for face in CUBE_FACES:
            f.write(struct.pack("<12fH", 0, 0, 0, *[c for i in face for c in CUBE[i]], 0))
    presets = [save("machine", machine["name"], "machine"), save("process", process, "process")]
    spools = [save("filament", preset, "filament%d" % i, filament_colour=[colour])
              for i, (_, colour, preset) in enumerate(filaments)]
    bambu.run(where, "--load-settings", ";".join(presets), "--load-filaments", ";".join(spools),
              "--export-3mf", "seed.3mf", "seed.stl")
    with zipfile.ZipFile(os.path.join(where, "seed.3mf")) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


# ==================================================================== the project file
MODEL = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
         'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
         'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
         'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n')
RELS = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n%s</Relationships>\n')
REL = ' <Relationship Target="%s" Id="rel-%d" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
TYPES = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
         ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
         ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
         ' <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>\n')


def plate_origin(i, count, bed):
    """Where Bambu Studio puts the corner of plate i: left to right in rows, the rows going away in -y."""
    cols = int(math.ceil(math.sqrt(count) - 1e-9))
    return (i % cols) * bed.w * (1 + PLATE_GAP), -(i // cols) * bed.d * (1 + PLATE_GAP)


def placement(plates, bed):
    """For every part: its plate, the turn and the move that put it there, and the box the slicer should report.

    That box is the one round the part's own bounding box once turned, which is how Bambu Studio measures.
    """
    out = []
    for i, plate in enumerate(plates):
        ox, oy = plate_origin(i, len(plates), bed)
        for part, shape, x, y in plate.items:
            c, s = math.cos(math.radians(shape.deg)), math.sin(math.radians(shape.deg))
            px, py = part.origin[0], part.origin[1]
            tx, ty = ox + x - shape.gx + c * px - s * py, oy + y - shape.gy + s * px + c * py
            ex, ey = abs(c) * part.half[0] + abs(s) * part.half[1], abs(s) * part.half[0] + abs(c) * part.half[1]
            out.append((i, part, (c, s, tx, ty), (tx - ex, ty - ey, tx + ex, ty + ey)))
    return out


def write_project(path, title, plates, bed, settings, version):
    """A Bambu Studio project: one mesh file per part, where each sits, the plates, and the settings."""
    placed = placement(plates, bed)
    resources, items, rels, objects, members = [], [], [], [], {}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS % (REL % ("/3D/3dmodel.model", 1)))
        for k, (plate, part, (c, s, tx, ty), _) in enumerate(placed):
            mesh, obj, member = 2 * k + 1, 2 * k + 2, "/3D/Objects/object_%d.model" % (k + 1)
            ox, oy, oz = part.origin
            text = [MODEL, ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n'
                    '  <object id="%d" p:UUID="%s" type="model">\n   <mesh>\n    <vertices>\n' % (mesh, uuid.uuid4())]
            text += ['     <vertex x="%.7g" y="%.7g" z="%.7g"/>\n' % (x - ox, y - oy, zz - oz) for x, y, zz in part.verts]
            text.append('    </vertices>\n    <triangles>\n')
            text += ['     <triangle v1="%d" v2="%d" v3="%d"/>\n' % tuple(t) for t in part.tris]
            text.append('    </triangles>\n   </mesh>\n  </object>\n </resources>\n <build/>\n</model>\n')
            z.writestr(member[1:], "".join(text))
            rels.append(REL % (member, k + 1))
            resources.append('  <object id="%d" p:UUID="%s" type="model">\n   <components>\n    <component p:path="%s" '
                             'objectid="%d" p:UUID="%s" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n   </components>\n  </object>\n'
                             % (obj, uuid.uuid4(), member, mesh, uuid.uuid4()))
            items.append('  <item objectid="%d" p:UUID="%s" transform="%.9g %.9g 0 %.9g %.9g 0 0 0 1 %.6f %.6f 0" '
                         'printable="1"/>\n' % (obj, uuid.uuid4(), c, s, -s, c, tx, ty))
            own = "".join('    <metadata key=%s value=%s/>\n' % (quoteattr(key), quoteattr(str(val)))
                          for key, val in sorted(part.settings.items()))
            objects.append('  <object id="%d">\n    <metadata key="name" value=%s/>\n    <metadata key="extruder" value="%d"/>\n'
                           '%s    <part id="%d" subtype="normal_part">\n      <metadata key="name" value=%s/>\n'
                           '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n    </part>\n  </object>\n'
                           % (obj, quoteattr(part.name), part.filament + 1, own, mesh, quoteattr(part.name)))
            members.setdefault(plate, []).append(obj)
        z.writestr("3D/_rels/3dmodel.model.rels", RELS % "".join(rels))
        z.writestr("3D/3dmodel.model", MODEL + ' <metadata name="Application">BambuStudio-%s</metadata>\n'
                   ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <metadata name="Title">%s</metadata>\n'
                   ' <resources>\n%s </resources>\n <build p:UUID="%s">\n%s </build>\n</model>\n'
                   % (version, title, "".join(resources), uuid.uuid4(), "".join(items)))
        for i, plate in enumerate(plates):
            objects.append('  <plate>\n    <metadata key="plater_id" value="%d"/>\n    <metadata key="plater_name" value=%s/>\n'
                           '    <metadata key="locked" value="false"/>\n' % (i + 1, quoteattr(plate.name)))
            objects += ['    <model_instance>\n      <metadata key="object_id" value="%d"/>\n'
                        '      <metadata key="instance_id" value="0"/>\n    </model_instance>\n' % obj for obj in members[i]]
            objects.append('  </plate>\n')
        z.writestr("Metadata/model_settings.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n%s</config>\n'
                   % "".join(objects))
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=4))
    return placed


def audit(plates, placed, bed, gap):
    """Check the layout as it was written, not as it was planned.

    Each part is drawn afresh, a quarter of a millimetre to the cell, from the turn and the move that
    went into the file. A part must lie on the printable area with its brim, and its brim must be gap
    clear of every other part's brim and of the zones to keep clear.
    """
    k, problems = FINE, []
    pad, reach = PAD * k, int(gap * k)
    wide, high = (bed.w + 2 * PAD) * k, (bed.d + 2 * PAD) * k
    span = ((1 << ((bed.x1 - bed.x0) * k)) - 1) << (bed.x0 * k + pad)
    printable = range(bed.y0 * k + pad, bed.y1 * k + pad)
    near = 1 - 1e-7         # a part that only touches a line is not over it
    for i, plate in enumerate(plates):
        ox, oy = plate_origin(i, len(plates), bed)
        taken = bed.rows(k)
        for n, part, (c, s, tx, ty), _ in placed:
            if n != i:
                continue
            px, py = part.origin[0], part.origin[1]
            us = [((c * (x - px) - s * (y - py)) * near + tx - ox) * k + pad for x, y, _ in part.verts]
            vs = [((s * (x - px) + c * (y - py)) * near + ty - oy) * k + pad for x, y, _ in part.verts]
            rows, brim = shadow(us, vs, part.tris, wide, high), int(math.ceil(part.brim * k))
            own = [bits >> brim for bits in dilate(rows, brim)[brim:brim + high]]
            room = [bits >> (brim + reach) for bits in dilate(rows, brim + reach)[brim + reach:brim + reach + high]]
            if any(bits & ~(span if j in printable else 0) for j, bits in enumerate(own)):
                problems.append("plate %d: %s reaches past the printable area" % (i + 1, part.name))
            if any(a & b for a, b in zip(room, taken)):
                problems.append("plate %d: %s is not %g mm clear of another part or of a zone kept clear"
                                % (i + 1, part.name, gap))
            taken = [a | b for a, b in zip(own, taken)]
    return problems


def tower(path):
    """Where the slicer built the prime tower on a plate, read from its G-code: x0, y0, x1, y1, or None.

    Only moves that lay plastic while travelling count. The retraction before the nozzle leaves a part
    for the tower, and the priming after it comes back, carry the tower's label but happen at the part.
    Where the nozzle is comes from every move, labelled or not: the travel to the tower comes before
    its label.
    """
    on, x, y, box = False, None, None, None
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("; FEATURE: "):
                on = line.startswith("; FEATURE: Prime tower")
            elif line[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
                words = {w[0]: w[1:] for w in line.split(";")[0].split()[1:]}
                try:
                    start = (x, y)
                    x, y = float(words.get("X", x)), float(words.get("Y", y))
                except (TypeError, ValueError):
                    continue
                if on and ("X" in words or "Y" in words) and "E" in words and not words["E"].startswith("-") \
                        and None not in start:
                    for px, py in (start, (x, y)):
                        box = (px, py, px, py) if box is None else (min(box[0], px), min(box[1], py), max(box[2], px), max(box[3], py))
    return box


# ======================================================================== the drawing
def shade(colour, k):
    return "#%02x%02x%02x" % tuple(int(int(colour[i:i + 2], 16) * k) for i in (1, 3, 5))


def bars(rows, x, y):
    """A shape as one stroke per run of cells."""
    return "".join("M%d %gh%d" % (x + a, y + j + 0.5, e - a + 1) for j, bits in enumerate(rows) for a, e in runs(bits))


def draw(path, plates, bed, colours, notes, mark):
    """The plates from above, as an SVG: each part in its filament's colour, its brim paler round it.

    mark goes in as a comment: it names what the project was made from, so --refresh can tell when to remake it.
    """
    cols = min(len(plates), 3)
    cw, ch = bed.w + 24, bed.d + 44
    wide, high = cols * cw, ((len(plates) + cols - 1) // cols) * ch
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" font-family="Helvetica, Arial, sans-serif">\n'
           '<!-- %s -->\n<rect width="%d" height="%d" fill="#ffffff"/>\n' % (wide, high, wide * 2, mark, wide, high)]
    for i, plate in enumerate(plates):
        gx, gy = (i % cols) * cw + 12, (i // cols) * ch + 30
        out.append('<text x="%d" y="%d" font-size="9" font-weight="bold" fill="#222">%d  %s</text>\n'
                   '<text x="%d" y="%d" font-size="6.5" fill="#555">%s</text>\n'
                   % (gx, gy - 14, i + 1, plate.name, gx, gy - 5, notes[i]))
        # the bed's y runs up the page
        out.append('<g transform="translate(%d %d) scale(1 -1)" shape-rendering="crispEdges">\n'
                   '<rect width="%d" height="%d" fill="#f3f2ee" stroke="#8a8a86" stroke-width="0.8"/>\n' % (gx, gy + bed.d, bed.w, bed.d))
        for x0, y0, x1, y1 in bed.zones:
            out.append('<rect x="%g" y="%g" width="%g" height="%g" fill="#d9d6cc"/>\n' % (x0, y0, x1 - x0, y1 - y0))
        for part, shape, x, y in plate.items:
            colour = colours[part.filament]
            if shape.b:
                out.append('<path d="%s" stroke="%s" stroke-opacity="0.3" fill="none"/>\n'
                           % (bars(shape.occ, x - shape.b, y - shape.b), colour))
            out.append('<path d="%s" stroke="%s" fill="none"><title>%s</title></path>\n<path d="%s" stroke="%s" fill="none"/>\n'
                       % (bars(shape.rows, x, y), colour, part.name, bars(edge(shape.rows), x, y), shade(colour, 0.55)))
        out.append('</g>\n')
        for part, shape, x, y in plate.items:
            if shape.w >= 3.2 * len(part.name) and shape.h >= 9:
                colour = colours[part.filament]
                dark = sum(int(colour[k:k + 2], 16) for k in (1, 3, 5)) < 380
                out.append('<text x="%g" y="%g" font-size="5.5" text-anchor="middle" fill="%s">%s</text>\n'
                           % (gx + x + shape.w / 2.0, gy + bed.d - y - shape.h / 2.0 + 2, "#ffffff" if dark else "#222222", part.name))
    out.append('</svg>\n')
    with open(path, "w") as f:
        f.write("".join(out))


# ============================================================================== run
def clock(seconds):
    return "%dh%02d" % (seconds // 3600, seconds % 3600 // 60)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("model", nargs="?", default=".", help="the model's folder (default: here)")
    ap.add_argument("--printer", default="A1", help="a printer as Bambu Studio names it, with or without 'Bambu Lab' (default A1)")
    ap.add_argument("--nozzle", default="0.4")
    ap.add_argument("--process", help="process preset (default: the printer's own default)")
    ap.add_argument("--mixed", action="store_true", help="let filaments share a plate: fewest plates")
    ap.add_argument("--hotend", default="Standard", choices=["Standard", "High Flow"],
                    help="the hotends of a printer that changes them (default Standard)")
    ap.add_argument("--pla", help="filament preset for the PLA, as Bambu Studio names it (default: the printer's own)")
    ap.add_argument("--gap", type=float, default=4.0, help="least distance between parts, mm (default 4)")
    ap.add_argument("--margin", type=int, default=4, help="strip kept clear at the bed's edge, mm (default 4)")
    ap.add_argument("--with", dest="extra", nargs="+", default=[], metavar="PART", help="optional parts to include")
    ap.add_argument("--only", nargs="+", metavar="PART", help="lay out just these parts")
    ap.add_argument("--manifest", help="the parts to lay out (default: the model's scripts/build/plates.json)")
    ap.add_argument("--out", help="the project to write (default: the model's print/<name>-<printer>.3mf)")
    ap.add_argument("--printers", action="store_true", help="list the printers and stop")
    ap.add_argument("--refresh", action="store_true",
                    help="remake each project already in print/ (the A1's if there is none), unless nothing it is made from changed")
    ap.add_argument("--if-changed", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-slice", action="store_true", help="skip the slicing check")
    ap.add_argument("--keep", action="store_true", help="keep the working folder and say where it is")
    args = ap.parse_args()

    bambu = Bambu()
    if args.printers:
        for d in bambu.models():
            m = bambu.raw("machine", "%s %s nozzle" % (d["name"], args.nozzle))
            if m:
                m = bambu.preset("machine", m["name"])
                w, dp = [float(v) for v in m["printable_area"][2].split("x")]
                print("%-22s %3.0f x %3.0f x %3.0f mm" % (d["name"].replace("Bambu Lab ", ""), w, dp, float(m["printable_height"])))
        return

    home = os.path.abspath(args.model)
    if not args.manifest:
        args.manifest = os.path.join(home, "scripts", "build", "plates.json")
        if not os.path.exists(args.manifest):      # the model's generator writes it
            subprocess.run([sys.executable, os.path.join(home, "scripts", "generate.py")], check=True,
                           stdout=subprocess.DEVNULL)
    with open(args.manifest) as f:
        manifest = json.load(f)
    root = os.path.dirname(os.path.abspath(args.manifest))
    folder, stem = os.path.join(home, "print"), manifest.get("name", "parts") + "-"
    if args.refresh:        # a project's name says which printer it is for and whether filaments share plates
        tags = sorted(f[len(stem):-4] for f in os.listdir(folder) if f.startswith(stem) and f.endswith(".3mf")) \
            if os.path.isdir(folder) else []
        # Only names that end in a printer: another manifest's projects can share the start of the name
        # (the governor's, "<model>-governor-A1", beside the engine's "<model>-A1").
        known = {d["name"].replace("Bambu Lab ", "").replace(" ", "-").lower() for d in bambu.models()}
        tags = [t for t in tags if (t[:-len("-mixed")] if t.endswith("-mixed") else t).lower() in known]
        rest = [a for a in sys.argv[1:] if a != "--refresh"]
        for tag in tags or ["A1"]:
            mixed = tag.endswith("-mixed")
            printer = (tag[:-len("-mixed")] if mixed else tag).replace("-", " ")
            done = subprocess.run([sys.executable, os.path.abspath(__file__)] + rest + ["--printer", printer, "--if-changed"]
                                  + (["--mixed"] if mixed else []))
            if done.returncode:
                sys.exit(done.returncode)
        return

    model = bambu.model(args.printer)
    machine = bambu.preset("machine", "%s %s nozzle" % (model["name"], args.nozzle))
    process = args.process or machine["default_print_profile"]
    width, depth = [float(v) for v in machine["printable_area"][2].split("x")]
    # The corner the printer's profile puts the prime tower in is kept for it on a plate that holds more
    # than one filament: every plate with --mixed, otherwise a plate with a part whose supports differ.
    keep_out = zones(machine, width, depth)
    right, back = [float(v) >= 0.5 for v in machine.get("default_wipe_tower_pos", "0x1").split("x")]
    side = TOWER_MIXED if args.mixed else TOWER
    x0 = width - args.margin - side if right else args.margin
    y0 = depth - args.margin - side if back else args.margin
    corner = (x0, y0, x0 + side, y0 + side)
    if args.mixed:
        keep_out.append(corner)
    bed = Bed(width, depth, float(machine["printable_height"]), args.margin, keep_out)
    tower_bed = Bed(width, depth, float(machine["printable_height"]), args.margin, keep_out + [corner])

    names = [f["name"] for f in manifest["filaments"]]
    wanted = [p for p in manifest["parts"]
              if (p["name"] in args.only if args.only else (not p.get("optional") or p["name"] in args.extra))]
    missing = set((args.only or []) + args.extra) - set(p["name"] for p in manifest["parts"])
    if missing:
        sys.exit("the manifest has no part called %s" % ", ".join(sorted(missing)))
    # The filament numbers of a part's support are written below, from the part's filament and its "support"
    # filament. A manifest that writes one itself would have it overwritten, so that stops here instead.
    for where, settings in [('the manifest\'s "defaults"', manifest.get("defaults", {}))] + [
            ("the settings of %s" % p["name"], p.get("settings", {})) for p in wanted]:
        for key in ("support_filament", "support_interface_filament"):
            if key in settings:
                sys.exit('leave "%s" out of %s. A part\'s support is printed in the part\'s own filament; for the '
                         'layers of support that touch the part, name another filament as "support" in the part\'s '
                         'entry.' % (key, where))
    parts = []
    for spec in wanted:
        first = None
        for n in range(spec.get("count", 1)):
            part = Part(spec, root, names, manifest.get("defaults", {}), first and (first.verts, first.tris))
            first = first or part
            if n:
                part.name = "%s (%d)" % (part.name, n + 1)
            if part.height > bed.height:
                sys.exit("%s is %.0f mm tall; the printer builds %.0f" % (part.name, part.height, bed.height))
            parts.append(part)
    # With filaments sharing plates, a named plate that is there only to keep one filament to a plate
    # goes; the manifest lists the ones to keep (the fit test, printed before everything else).
    if args.mixed and "mixed_plates" in manifest:
        for p in parts:
            if p.group not in manifest["mixed_plates"]:
                p.group = None
    # only the filaments in use go into the project, in the manifest's order
    in_use = [i for i in range(len(names)) if any(i in (p.filament, p.support) for p in parts)]
    for p in parts:
        p.filament = in_use.index(p.filament)
        if p.support is not None:
            p.support = in_use.index(p.support)
            p.settings["support_interface_filament"] = str(p.support + 1)
        if p.settings.get("enable_support") == "1":
            # A part's support is printed in the part's own filament, and so are the layers that touch the part
            # unless the manifest names a "support" filament for them. Left to the slicer, a plate that filaments
            # share gets each layer of support in whichever filament is loaded at the time, so one part's support
            # comes out in two colours.
            p.settings["support_filament"] = str(p.filament + 1)
            if p.support is None:
                p.settings["support_interface_filament"] = str(p.filament + 1)
    filaments = []
    for i in in_use:
        f = manifest["filaments"][i]
        pla = args.pla if args.pla and f.get("type", "PLA") == "PLA" else None
        filaments.append((f["name"], f["colour"], pla or f.get("preset") or bambu.filament(f.get("type", "PLA"), machine)))

    short = model["name"].replace("Bambu Lab ", "").replace(" ", "-")
    out = os.path.abspath(args.out or os.path.join(folder, "%s%s%s.3mf" % (stem, short, "-mixed" if args.mixed else "")))
    picture = os.path.splitext(out)[0] + ".svg"
    mark = hashlib.sha256()
    with open(os.path.abspath(__file__), "rb") as f:
        mark.update(f.read())
    mark.update(json.dumps([wanted, manifest.get("defaults"), filaments, machine["name"], process, args.mixed, args.gap,
                            args.margin] + ([args.hotend] if args.hotend != "Standard" else []), sort_keys=True).encode())
    for p in parts:
        with open(p.path, "rb") as f:
            mark.update(f.read())
    mark = "made from %s" % mark.hexdigest()[:20]
    table = os.path.splitext(out)[0] + ".txt"      # the report's table, kept beside the project
    if args.if_changed and os.path.exists(out) and os.path.exists(picture) and mark in open(picture).read(400):
        print("unchanged: %s" % os.path.relpath(out))
        # the table as it was when the project was made, for whoever reads this report (a guide's times and grams)
        if os.path.exists(table):
            with open(table) as f:
                sys.stdout.write(f.read())
        return

    # the groups that may share a plate, in printing order: the named plates first
    usual = "%g" % float(bambu.preset("process", process)["layer_height"])
    stages, groups = [], []
    for p in parts:
        if p.group not in stages:
            stages.append(p.group)
    for stage in sorted(stages, key=lambda s: s is None):
        members = [p for p in parts if p.group == stage]
        spools = sorted(set(p.filament for p in members))
        under = set(p.support for p in members if p.support is not None) - set(spools)    # filaments only support uses
        if not args.mixed or (len(spools) == 1 and not under):
            for k in spools:
                label = filaments[k][0] if stage is None else stage if len(spools) == 1 else "%s, %s" % (stage, filaments[k][0])
                groups.append((label, [p for p in members if p.filament == k]))
        else:               # filaments together need a prime tower, and that needs one layer height on the plate
            layers = sorted(set(p.layer or usual for p in members), key=float, reverse=True)
            name = stage or (filaments[spools[0]][0] if len(spools) == 1 else "Parts")
            for layer in layers:
                label = name + (", %s mm layers" % layer if len(layers) > 1 else "")
                groups.append((label, [p for p in members if (p.layer or usual) == layer]))
    plates = []
    for label, members in groups:
        towered = args.mixed or any(p.support not in (None, p.filament) for p in members)
        # the slicer refuses a plate that has a prime tower and more than one layer height: say which parts clash
        spools = set(p.filament for p in members) | set(p.support for p in members if p.support is not None)
        heights = sorted(set(p.layer or usual for p in members), key=float, reverse=True)
        if len(spools) > 1 and len(heights) > 1:
            sys.exit("plate %s holds %d filaments, so it needs a prime tower, and then every part on it must have one "
                     "layer height. It has %s. Give the parts a plate of their own, or one layer height."
                     % (label, len(spools), "; ".join("%s mm (%s)" % (h, " ".join(
                         p.name for p in members if (p.layer or usual) == h)) for h in heights)))
        found = nest(members, tower_bed if towered else bed, args.gap)
        for n, plate in enumerate(found):
            plate.name = label if len(found) == 1 else "%s, %d of %d" % (label, n + 1, len(found))
            plate.tower = towered
        plates += found

    work = tempfile.mkdtemp(prefix="plates-")
    try:
        settings = project_settings(bambu, work, machine, process, filaments)
        if model.get("default_bed_type"):
            settings["curr_bed_type"] = model["default_bed_type"]
        rack = [int(v) for v in machine.get("extruder_max_nozzle_count", ["1"])]
        if len(rack) > 1 or rack[0] > 1:
            # A printer with two nozzles, or one that changes hotends, has to be told how many it holds. It
            # reports that itself once connected; until then the project says every place is filled with a
            # standard nozzle, as Bambu Studio's own estimating mode does.
            settings["extruder_nozzle_stats"] = ["%s#%d" % (args.hotend, n) for n in rack]
            if len(rack) == 1:
                settings["extruder_nozzle_count"] = [str(rack[0])]
                settings["extruder_nozzle_volume_type"] = [args.hotend] * rack[0]
                settings["nozzle_volume_type"] = [args.hotend]
        if any(p.tower for p in plates):      # the tower's own corner; its brim and ribs reach a little beyond it
            settings["wipe_tower_x"] = ["%g" % (corner[0] + 10)] * len(plates)
            settings["wipe_tower_y"] = ["%g" % (corner[1] + 12)] * len(plates)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        title = "%s for the %s" % (manifest.get("name", "parts"), model["name"])
        placed = write_project(os.path.join(work, "draft.3mf"), title, plates, bed, settings, settings["version"])
        # Bambu Studio loads the draft and writes the project in its own hand, with a picture of each plate
        bambu.run(work, "--arrange", "0", "--export-3mf", "project.3mf", "draft.3mf")

        notes, problems = ["%d parts" % len(p.items) for p in plates], audit(plates, placed, bed, args.gap)
        sliced = {}
        if not args.no_slice:
            answer = bambu.run(work, "--arrange", "0", "--slice", "0", "project.3mf")
            sliced = {s["id"]: s for s in answer.get("sliced_plates", [])}
            want = {}
            for i, part, _, box in placed:
                want.setdefault(i + 1, {})[part.name] = box
            for n in sorted(want):
                got = {o["name"]: o["bbox"] for o in sliced.get(n, {}).get("objects", [])}
                if n not in sliced:
                    problems.append("plate %d was not sliced" % n)
                for name, box in want[n].items():
                    b = got.get(name)
                    if b is None:
                        problems.append("plate %d: the slicer did not find %s on it" % (n, name))
                    elif max(abs(b["x"] - box[0]), abs(b["y"] - box[1]), abs(b["x"] + b["width"] - box[2]),
                             abs(b["y"] + b["depth"] - box[3])) > 0.05:
                        problems.append("plate %d: %s is not where it was put" % (n, name))
                if sliced.get(n, {}).get("warning_message"):
                    problems.append("plate %d: %s" % (n, sliced[n]["warning_message"]))
                built = tower(os.path.join(work, "plate_%d.gcode" % n)) if plates[n - 1].tower and n in sliced else None
                if built and (built[0] < corner[0] or built[1] < corner[1] or built[2] > corner[2] or built[3] > corner[3]):
                    problems.append("plate %d: the prime tower, x %.0f to %.0f and y %.0f to %.0f, is larger than the corner kept "
                                    "for it; make TOWER larger" % (n, built[0], built[2], built[1], built[3]))

        lines = []

        def say(line):
            print(line)
            lines.append(line)
        say("%s, bed %d x %d mm, %s, %s" % (machine["name"], bed.w, bed.d, process,
                                          "filaments share plates" if args.mixed else "one filament per plate"))
        wide = max(len(p.name) for p in plates)
        row = "%-3s %-" + str(wide) + "s  %4s %6s %8s  %s"
        say(row % ("", "plate", "bed", "time", "plastic", "parts"))
        total_t = total_g = 0.0
        for i, plate in enumerate(plates):
            used = sorted(set(part.filament for part, _, _, _ in plate.items))
            under = sorted(set(part.support for part, _, _, _ in plate.items if part.support is not None) - set(used))
            names = ", ".join(filaments[k][0] for k in used) + "".join(", %s for support" % filaments[k][0] for k in under)
            s = sliced.get(i + 1)
            t = s["total_predication"] if s else 0
            g = sum(f["total_used_g"] for f in s["filaments"]) if s else 0
            total_t, total_g = total_t + t, total_g + g
            if s:
                notes[i] = "%s, %s, %.0f g" % (names, clock(t), g)
            say(row % (i + 1, plate.name, "%.0f%%" % (100 * plate.used()), clock(t) if s else "-", "%.0f g" % g if s else "-",
                       " ".join(part.name for part, _, _, _ in plate.items)))
            if len(used) > 1 or under:      # the filaments a plate needs loaded, when there is more than one
                say(row % ("", "", "", "", "", "in " + names))
        if sliced:
            say(row % ("", "all %d" % len(plates), "", clock(total_t), "%.0f g" % total_g, ""))
        if problems:        # nothing is put where it might be printed from
            args.keep = True
            sys.exit("NOT ACCEPTED, and %s was not written:\n  %s" % (os.path.relpath(out), "\n  ".join(problems)))
        shutil.copyfile(os.path.join(work, "project.3mf"), out)
        draw(picture, plates, bed, [f[1] for f in filaments], notes, mark)
        if sliced:
            with open(table, "w") as f:
                f.write("\n".join(lines) + "\n")
        print("wrote %s (%.1f MB) and its drawing" % (os.path.relpath(out), os.path.getsize(out) / 1e6))
        print("the layout passed its check" + (", and Bambu Studio sliced every plate and found each part where it was put"
                                               if sliced else "; it was not sliced"))
    finally:
        if args.keep:
            print("working folder kept:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
