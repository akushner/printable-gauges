#!/usr/bin/env python3
"""From a photo of a printable-gauges contour gauge to the curve it captured, ready to design something else from.

  python3 profile_to_part.py photo.jpg [--name NAME] [--note "where it was measured"] [--out DIR]
  python3 profile_to_part.py reading.json        a read_gauge.py result (*_reading.json, *_ruler.json, *_code.json)
  python3 profile_to_part.py --check             is this computer ready: Python, NumPy, OpenCV with ArUco, gauge files

Options: --reader auto|grid|ruler|coded (default auto: from the markers in the photo), --focal35 MM (the lens, 35 mm
equivalent, if the photo has no EXIF), --thickness MM (test-fit plate, default 4), --margin MM (plate above the curve's
highest point, default 8), --smooth N (average N neighbouring lanes, default 1 = none), --no-pin-correction,
--keep-untouched (keep pins that touched nothing, at the ends of the gauge).

Writes, in --out (default: beside the input), each named <name>_... (default name: the photo's name):
  profile.csv       x_mm, y_mm per pin, and whether it was read, corrected or filled in
  profile.json      the same with everything needed to use it: coordinates, accuracy, the photo's reading, the note
  profile.svg       the curve as a drawing, in millimetres (opens in any browser and most CAD programs)
  profile.dxf       the same as a DXF (R12, lines), for CAD programs
  profile.png       the curve on a 10 mm grid, flagged pins in red: show this to the person who measured it
  fit_template.stl  a thin plate whose lower edge is the curve: print it (minutes) and hold it on the surface

Coordinates: x runs across the gauge, 0 at the start of its scale (the lock bar's 0 mark), one point per pin every
3.175 mm. y is the surface's height: the gauge was pressed onto the surface, and y is how far each point stands up
towards the gauge, 0 at the lowest point measured. So the object is below the curve, and anything made to sit on it
goes above. Accuracy: about +-1 mm, and nothing finer than the pin spacing (a pin is 1.8 mm wide with a flat tip).

How a value becomes a point: the gauge reads each pin's travel (how far it slid out). A flat pin tip on a slope
touches with its higher corner first, so on slopes it reads a little short; --pin-correction (on by default) adds
half the pin's width times the slope, never more than half a pin's width (0.9 mm). Pins that touched nothing (fully
out, at the ends) are left off; a pin the reader flagged is filled in from its neighbours and marked "filled".
"""
import argparse, csv, json, math, pathlib, struct, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

PIN_CAP_SLOPE = 1.0          # the slope correction stops at this slope: at most half a pin's width
UNTOUCHED_MM = 0.3           # a pin within this of full travel touched nothing


# --------------------------------------------------------------------------- environment
def check():
    ok = True
    print(f"python {sys.version.split()[0]}")
    try:
        import numpy
        print(f"numpy {numpy.__version__}: ok")
    except ImportError:
        print("numpy: MISSING"); ok = False
    try:
        import cv2
        has = hasattr(cv2, "aruco") and hasattr(cv2.aruco, "ArucoDetector")
        print(f"opencv {cv2.__version__}: {'ok, with ArUco' if has else 'NO ArUco detector (needs OpenCV 4.7 or later)'}")
        ok &= has
    except ImportError:
        print("opencv (cv2): MISSING"); ok = False
    boards = sorted((ROOT / "print" / "paper").glob("*_board.json"))
    print(f"gauge files in print/paper: {', '.join(b.stem.replace('_board', '') for b in boards) or 'NONE'}")
    ok &= bool(boards)
    for f in ("read_gauge.py", "pincode.py"):
        there = (HERE / f).exists()
        print(f"scripts/{f}: {'ok' if there else 'MISSING'}")
        ok &= there
    print("READY" if ok else "NOT READY")
    return ok


# --------------------------------------------------------------------------- reading
def read_photo(photo, reader, focal35, out_dir):
    """Run the right reader on the photo. Returns (info, board json)."""
    import read_gauge as rg
    img, _ = rg.load_photo(photo)
    ids = sorted(rg.find_markers(img))
    bar = [i for i in ids if 10 <= i <= 18]
    if reader == "auto":
        reader = "ruler" if bar else "grid"
    print(f"markers found {ids}: reading as {'v3, the ruler reader' if reader == 'ruler' else 'v2 coded pins' if reader == 'coded' else 'v1, the grid reader'}")
    if reader == "ruler":
        info, _, _ = rg.read_ruler(photo, focal35, out_dir, quiet=True)
    elif reader == "coded":
        info, _ = rg.read_code(photo, None, focal35, out_dir, quiet=True)
    else:
        info, _, _ = rg.read(photo, None, focal35, out_dir, quiet=True)
    return info


def board_for(name):
    for p in (ROOT / "print" / "paper").glob("*_board.json"):
        B = json.loads(p.read_text())
        if B.get("name") == name:
            return B
    return None


# --------------------------------------------------------------------------- the curve
def curve(info, B, pin_correction=True, smooth=1, keep_untouched=False):
    """Points [(lane, x, travel, status)] in gauge order, and the travel values made into heights."""
    pitch = B["pitch"] if B else 3.175
    travel = B["travel"] if B else 60.0
    pin_w = B["pin"]["pin_w"] if B else 1.8
    lanes = info["lanes"]
    n = len(lanes)
    v = [float(d["value"]) for d in lanes]
    flagged = [d.get("check", "ok") != "ok" for d in lanes]
    touched = [x < travel - UNTOUCHED_MM for x in v]
    # the run of pins that touched something (pins fully out at the ends touched nothing)
    use = list(range(n))
    if not keep_untouched:
        t = [i for i in range(n) if touched[i] and not flagged[i]]
        if not t:
            sys.exit("no pin touched anything: was the gauge pressed onto the surface and locked before the photo?")
        use = list(range(t[0], t[-1] + 1))
    good = [i for i in use if not flagged[i] and (touched[i] or keep_untouched)]
    if len(good) < 2:
        sys.exit("fewer than two pins read cleanly: take the photo again (see the instructions)")
    status = {}
    val = {}
    for i in use:
        if i in good:
            val[i], status[i] = v[i], "read"
        else:                                          # flagged, or an untouched pin inside the run: from its neighbours
            lo = max([g for g in good if g < i], default=None)
            hi = min([g for g in good if g > i], default=None)
            if lo is not None and hi is not None:
                val[i] = v[lo] + (v[hi] - v[lo]) * (i - lo) / (hi - lo)
            else:
                val[i] = v[lo if lo is not None else hi]
            status[i] = "filled"
    if smooth > 1:
        h = smooth // 2
        sm = {}
        for i in use:
            win = [val[j] for j in range(i - h, i + h + 1) if j in val]
            sm[i] = sum(win) / len(win)
        val = sm
    if pin_correction:
        corr = {}
        for i in use:
            if i - 1 in val and i + 1 in val and status[i] == "read":
                s = (val[i + 1] - val[i - 1]) / (2 * pitch)
                c = pin_w / 2 * min(abs(s), PIN_CAP_SLOPE)
                corr[i] = val[i] + c
                if c > 0.05:
                    status[i] = "corrected"
            else:
                corr[i] = val[i]
        val = corr
    low = max(val[i] for i in use)                    # the furthest pin tip = the lowest point of the surface
    # x from the scale's 0 on the lock bar as it was fitted: put on the other way round, its 0 is at the last lane
    rev = bool(info.get("bar_reversed"))
    pts = []
    for i in (reversed(use) if rev else use):
        x = (n - i - 0.5) * pitch if rev else (i + 0.5) * pitch
        pts.append({"lane": i + 1, "x_mm": round(x, 3), "y_mm": round(low - val[i], 3),
                    "travel_mm": round(v[i], 2), "status": status[i]})
    return pts


# --------------------------------------------------------------------------- outputs
def write_csv(path, pts):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["lane", "x_mm", "y_mm", "travel_mm", "status"])
        for p in pts:
            w.writerow([p["lane"], p["x_mm"], p["y_mm"], p["travel_mm"], p["status"]])


def write_svg(path, pts, top):
    xs = [p["x_mm"] for p in pts]
    x0, x1 = min(xs) - 5, max(xs) + 5
    h = top + 10
    d = " ".join(f"{p['x_mm']:.3f},{(top + 5 - p['y_mm']):.3f}" for p in pts)
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{x1 - x0:.1f}mm" height="{h:.1f}mm" '
                    f'viewBox="{x0:.3f} 0 {x1 - x0:.3f} {h:.3f}">\n'
                    f'<polyline points="{d}" fill="none" stroke="#1f5fbf" stroke-width="0.4"/>\n'
                    f'<!-- the measured surface; y up is towards the gauge (SVG y runs down, so it is drawn flipped) -->\n'
                    f'</svg>\n')


def write_dxf(path, pts):
    out = ["0", "SECTION", "2", "ENTITIES"]
    for a, b in zip(pts, pts[1:]):
        out += ["0", "LINE", "8", "PROFILE", "10", f"{a['x_mm']:.4f}", "20", f"{a['y_mm']:.4f}", "30", "0",
                "11", f"{b['x_mm']:.4f}", "21", f"{b['y_mm']:.4f}", "31", "0"]
    out += ["0", "ENDSEC", "0", "EOF"]
    path.write_text("\n".join(out) + "\n")


def write_png(path, pts, title):
    try:
        import numpy as np, cv2
    except ImportError:
        return False
    s = 6.0                                            # px per mm
    xs = [p["x_mm"] for p in pts]
    ys = [p["y_mm"] for p in pts]
    x0, x1 = math.floor(min(xs) / 10) * 10 - 10, math.ceil(max(xs) / 10) * 10 + 10
    y0, y1 = -10, math.ceil(max(ys) / 10) * 10 + 10
    W, H = int((x1 - x0) * s) + 1, int((y1 - y0) * s) + 60
    img = np.full((H, W, 3), 255, np.uint8)
    P = lambda x, y: (int(round((x - x0) * s)), int(round(H - 30 - (y - y0) * s)))
    for gx in range(int(x0), int(x1) + 1, 10):
        cv2.line(img, P(gx, y0), P(gx, y1), (225, 225, 225) if gx % 50 else (190, 190, 190), 1)
        if gx % 50 == 0:
            cv2.putText(img, f"{gx}", (P(gx, y0)[0] + 2, H - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (90, 90, 90), 1)
    for gy in range(int(y0), int(y1) + 1, 10):
        cv2.line(img, P(x0, gy), P(x1, gy), (225, 225, 225) if gy % 50 else (190, 190, 190), 1)
        cv2.putText(img, f"{gy}", (2, P(x0, gy)[1] - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (90, 90, 90), 1)
    cv2.polylines(img, [np.array([P(p["x_mm"], p["y_mm"]) for p in pts], np.int32)], False, (191, 95, 31), 2,
                  cv2.LINE_AA)
    for p in pts:
        col = {"read": (191, 95, 31), "corrected": (60, 160, 60), "filled": (40, 40, 220)}[p["status"]]
        cv2.circle(img, P(p["x_mm"], p["y_mm"]), 3, col, -1, cv2.LINE_AA)
    cv2.putText(img, title + "   (mm; blue read, green slope-corrected, red filled in)", (8, 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 40, 40), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), img)
    return True


def write_template(path, pts, top, thickness):
    """A plate: lower edge the curve, upper edge straight at y = top, thickness along z. Binary STL. Returns volume."""
    tris = []
    n = len(pts)
    bot = [(p["x_mm"], p["y_mm"]) for p in pts]
    up = [(p["x_mm"], top) for p in pts]

    def quad(a, b, c, d):                              # counter-clockwise seen from outside
        tris.append((a, b, c))
        tris.append((a, c, d))
    for i in range(n - 1):
        (xa, ya), (xb, yb) = bot[i], bot[i + 1]
        # top face (z = t) and bottom face (z = 0)
        quad((xa, ya, thickness), (xb, yb, thickness), (xb, top, thickness), (xa, top, thickness))
        quad((xa, ya, 0), (xa, top, 0), (xb, top, 0), (xb, yb, 0))
        # the curved edge (outward normal points down, -y) and the straight top edge (+y)
        quad((xa, ya, 0), (xb, yb, 0), (xb, yb, thickness), (xa, ya, thickness))
        quad((xa, top, 0), (xa, top, thickness), (xb, top, thickness), (xb, top, 0))
    # the two ends
    (xa, ya), (xb, yb) = bot[0], bot[-1]
    quad((xa, ya, 0), (xa, ya, thickness), (xa, top, thickness), (xa, top, 0))
    quad((xb, yb, 0), (xb, top, 0), (xb, top, thickness), (xb, yb, thickness))
    with open(path, "wb") as fh:
        fh.write(b"printable-gauges fit template".ljust(80, b" ") + struct.pack("<I", len(tris)))
        for a, b, c in tris:
            u = [b[k] - a[k] for k in range(3)]
            w = [c[k] - a[k] for k in range(3)]
            nx, ny, nz = u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]
            m = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            fh.write(struct.pack("<12fH", nx / m, ny / m, nz / m, *a, *b, *c, 0))
    area = sum((bot[i + 1][0] - bot[i][0]) * ((top - bot[i][1]) + (top - bot[i + 1][1])) / 2 for i in range(n - 1))
    return area * thickness, len(tris)


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", type=pathlib.Path, help="the photo, or a read_gauge.py result (.json)")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--reader", default="auto", choices=["auto", "grid", "ruler", "coded"])
    ap.add_argument("--focal35", type=float)
    ap.add_argument("--name")
    ap.add_argument("--note", default="", help="where and how it was measured, which end of the scale pointed where")
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--thickness", type=float, default=4.0)
    ap.add_argument("--margin", type=float, default=8.0)
    ap.add_argument("--smooth", type=int, default=1)
    ap.add_argument("--no-pin-correction", action="store_true")
    ap.add_argument("--keep-untouched", action="store_true")
    a = ap.parse_args()
    if a.check:
        sys.exit(0 if check() else 1)
    if not a.input:
        ap.error("give a photo or a reading .json (or --check)")
    out = a.out or a.input.parent
    out.mkdir(parents=True, exist_ok=True)
    name = a.name or a.input.stem.replace("_reading", "").replace("_ruler", "").replace("_code", "")
    if a.input.suffix.lower() == ".json":
        info = json.loads(a.input.read_text())
        source = f"reading {a.input.name}"
    else:
        info = read_photo(a.input, a.reader, a.focal35, out)
        source = f"photo {a.input.name}"
    B = board_for(info.get("board", ""))
    pts = curve(info, B, not a.no_pin_correction, a.smooth, a.keep_untouched)
    top = max(p["y_mm"] for p in pts) + a.margin
    stem = out / name
    write_csv(f"{stem}_profile.csv", pts)
    write_svg(pathlib.Path(f"{stem}_profile.svg"), pts, top)
    write_dxf(pathlib.Path(f"{stem}_profile.dxf"), pts)
    png = write_png(pathlib.Path(f"{stem}_profile.png"), pts, f"{name}: {info.get('board', 'gauge')}")
    vol, ntri = write_template(f"{stem}_fit_template.stl", pts, top, a.thickness)
    flagged = [d["lane"] for d in info["lanes"] if d.get("check", "ok") != "ok"]
    meta = {
        "name": name, "note": a.note, "source": source, "gauge": info.get("board"),
        "units": "mm",
        "coordinates": ("x across the gauge, 0 at the start of its scale (the lock bar's 0 mark), one point per pin; "
                        "y = the surface's height towards the gauge, 0 at the lowest point measured. The object is "
                        "below the curve; something made to sit on it goes above."),
        "pin_spacing_mm": B["pitch"] if B else 3.175,
        "accuracy": "about +-1 mm; nothing finer than the pin spacing; flat 1.8 mm pin tips",
        "pin_correction": None if a.no_pin_correction else f"half the pin width times the slope, at most {PIN_CAP_SLOPE * 0.9:.1f} mm",
        "smoothing_lanes": a.smooth,
        "reader": {k: info.get(k) for k in ("located_by", "markers", "camera_mm", "camera_tilt_deg", "focal", "px_per_mm",
                                             "camera_refined_by", "camera_in_doubt", "bar_reversed") if k in info},
        "flagged_lanes": flagged,
        "width_mm": round(pts[-1]["x_mm"] - pts[0]["x_mm"], 2),
        "height_range_mm": round(max(p["y_mm"] for p in pts), 2),
        "points": pts,
        "fit_template": {"file": f"{name}_fit_template.stl", "thickness_mm": a.thickness, "top_y_mm": round(top, 2),
                         "volume_mm3": round(vol, 1)},
    }
    pathlib.Path(f"{stem}_profile.json").write_text(json.dumps(meta, indent=1))
    filled = [p["lane"] for p in pts if p["status"] == "filled"]
    print(f"{len(pts)} points from lane {pts[0]['lane']} to {pts[-1]['lane']}: {meta['width_mm']} mm wide, "
          f"{meta['height_range_mm']} mm from lowest to highest point")
    if flagged:
        print(f"lanes the reader flagged: {flagged}" + (f"; filled in from neighbours: {filled}" if filled else ""))
    if info.get("bar_reversed"):
        print(f"the lock bar was on the other way round: x still runs from its scale's 0, which was at lane {len(info['lanes'])}")
    if info.get("camera_in_doubt"):
        print("WARNING: the camera could not be fitted reliably; every lane is in doubt. Take the photo again.")
    print(f"wrote {name}_profile.csv, .json, .svg, .dxf{', .png' if png else ''} and {name}_fit_template.stl "
          f"({ntri} triangles, {vol:.0f} mm3) in {out}")


if __name__ == "__main__":
    main()
