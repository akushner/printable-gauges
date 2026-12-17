#!/opt/homebrew/bin/python3
"""Score the v3 ("Ruler") reader, read_gauge.py --ruler, on rendered photos whose answer is known.

  /opt/homebrew/bin/python3 ruler_test.py [OUTDIR]      (default ~/Developer/tmp/ruler_test)
  /opt/homebrew/bin/python3 ruler_test.py --lanes 16    the 2-inch G2-16 v3 (three markers on its bar)

The v3 gauge (generate.py --v3): coded pins long enough to show their code behind the lock bar at full travel, and
black ArUco markers inlaid in the lock bar's white top, so no paper label is needed. Each scenario renders a
12 MP phone photo (reader_test.py's renderer: pins as their real 3D shape with their colour bands, the frame and
bar as a box with the markers on it, a cast shadow, light falloff, blur, noise, JPEG) on a wooden table, the
bare board or the v3 paper label, and the reader's values are compared with the truth.
A lane off by more than 1 mm that the reader did not flag is a silent error: the test fails on any.
"""
import json, math, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
GAUGE = "g8-64-v3"
if "--lanes" in sys.argv:
    i = sys.argv.index("--lanes")
    n = int(sys.argv[i + 1])
    del sys.argv[i:i + 2]
    GAUGE = f"g{n // 8}-{n}-v3"
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path.home() / "Developer" / "tmp" / f"ruler_test_{GAUGE}"
OUT.mkdir(parents=True, exist_ok=True)
sys.argv = [sys.argv[0], str(OUT)]                # reader_test takes its scratch folder from argv
sys.path.insert(0, str(HERE))
import numpy as np, cv2
import reader_test as rt, read_gauge as rg, pincode

ROOT = HERE.parent
B = json.loads((ROOT / "print" / "paper" / f"{GAUGE}_board.json").read_text())
L, T = B["lanes"], B["travel"]
CX = L * B["pitch"] / 2
SIDE = 0.3 * L * B["pitch"]                       # how far to the side the "behind" camera stands


def ramp():
    return np.round(np.linspace(1.0, T - 1.0, L), 2)


FEW = max(5, L // 6)                              # pins in a gauge still being filled (from lane 1)

# (name, camera, look-at, focal 35 mm eq. of the lens, focal the reader is told (None: no EXIF), profile, extra)
SCENARIOS = [
    ("straight down, table", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {}),
    ("behind and to the side, table", (CX - SIDE, -150, 340), (CX, -10, 0), 26, 26, "random", {"roll": 0.15}),
    ("from the front ~19 deg, table", (CX + 8, 110, 360), (CX, -15, 0), 26, 26, "random", {}),
    ("steep front ~32 deg, table", (CX, 190, 300), (CX, -20, 0), 26, 26, "random", {}),
    ("upside down (from the front)", (CX, 60, 400), (CX, -20, 0), 26, 26, "random", {"roll": math.pi}),
    ("whole travel ramp, straight", (CX, -20, 330), (CX, -20, 0), 26, 26, "ramp", {}),
    ("whole travel ramp, front", (CX + 8, 110, 360), (CX, -15, 0), 26, 26, "ramp", {}),
    ("untouched: every pin fully out", (CX, 40, 340), (CX, -20, 0), 26, 26, "out", {}),
    ("every pin pushed fully back", (CX, -20, 330), (CX, -20, 0), 26, 26, "in", {}),
    ("2x zoom from 660 mm", (CX, -20, 660), (CX, -20, 0), 52, 52, "random", {}),
    ("1x from 550 mm (fewer px/mm)", (CX, -20, 550), (CX, -20, 0), 26, 26, "random", {}),
    ("hard shadow, dim corner", (CX - 5, -5, 380), (CX, -20, 0), 26, 26, "random",
     {"shadow": 0.55, "falloff": 0.5, "light": (1.0, 0.3, 1.0)}),
    ("bare board, side light", (CX, -30, 340), (CX, -20, 0), 26, 26, "random", {"surface": "board", "light": (-1, 0.2, 0.8)}),
    ("markers covered (3 of 6, 1 of 3)", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {"cover": [10, 12, 15]}),
    ("no EXIF, 26 mm lens", (CX + 20, 60, 360), (CX, -20, 0), 26, None, "random", {}),
    ("no EXIF, 2x zoom (52 mm)", (CX, 60, 700), (CX, -20, 0), 52, None, "random", {}),
    ("with the v3 label too (both readers)", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {"surface": "label"}),
    ("with the label, from behind", (CX - SIDE, -150, 340), (CX, -10, 0), 26, 26, "random", {"surface": "label", "roll": 0.15}),
    ("lock bar on the other way round", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {"reversed": True}),
    ("bar reversed, upside down, no EXIF", (CX, 60, 400), (CX, -20, 0), 26, None, "random",
     {"reversed": True, "roll": math.pi}),
    ("real filaments: grey bar, dull bands", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {"real": True}),
    ("only the first few pins fitted", (CX, -20, 330), (CX, -20, 0), 26, 26, "random", {"pins": FEW}),
    ("first few pins, bar reversed, no EXIF", (CX, 60, 400), (CX, -20, 0), 26, None, "random",
     {"pins": FEW, "reversed": True}),
]

# the first printed G2-16 v3 as photographed: a grey lock bar (not white), a grey-blue, an orange-gold and a dull red
# (sampled from a phone photo against the bar's top, then lifted a little for the lit top face)
REAL_HEX = {"K": "#1d1d1d", "R": "#962c2d", "B": "#526482", "Y": "#bc8048"}


def cover_markers(img, ids, C, tgt, f, roll):
    """Paint a skin-coloured blob over the given bar markers (a thumb on the bar)."""
    R, t = rt.look_at(np.asarray(C, float), tgt)
    if roll:
        c, s = math.cos(roll), math.sin(roll)
        Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        R, t = Rz @ R, Rz @ t
    K = np.array([[f, 0, rt.W / 2], [0, f, rt.H / 2], [0, 0, 1]])
    for i in ids:
        cs = np.array(B["bar_markers"][str(i)])
        q = (K @ (R @ cs.mean(0) + t))
        u, v = q[:2] / q[2]
        rad = int(1.0 * f * B["bar_marker_size"] / q[2])
        cv2.ellipse(img, (int(u), int(v)), (rad, int(rad * 0.8)), 20, 0, 360, (120, 150, 205), -1)
    return img


def main():
    rows, silent_total = [], 0
    for k, (name, C, tgt, fl, told, prof, extra) in enumerate(SCENARIOS):
        extra = dict(extra)
        surface = extra.pop("surface", "table")
        # cover the asked number of markers, keeping two: on a G2-16 (three markers) that is one
        n_cover = min(len(extra.pop("cover", [])), max(0, len(B["bar_markers"]) - 2)) if "cover" in extra else 0
        ids = sorted(int(i) for i in B["bar_markers"])
        cover = [ids[0], ids[-1], ids[len(ids) // 2]][:n_cover]
        truth = {"random": lambda: rt.profile(L, T, seed=k + 11), "ramp": ramp,
                 "out": lambda: np.full(L, float(T)), "in": lambda: np.zeros(L)}[prof]()
        tex = rt.label_texture(GAUGE) if surface == "label" else None
        Bdraw = rg.reversed_bar(B) if extra.pop("reversed", False) else B
        real = extra.pop("real", False)
        hex_was = dict(pincode.HEX)
        if real:
            pincode.HEX.update(REAL_HEX)
        img = rt.render(Bdraw, tex, truth, C, tgt, rt.f35(fl), "black", "grey" if real else "white", seed=k, coded=True,
                        surface=surface, **extra)
        pincode.HEX.update(hex_was)
        if cover:
            img = cover_markers(img, cover, C, tgt, rt.f35(fl), extra.get("roll", 0.0))
        path = OUT / f"ruler{k + 1:02d}.jpg"
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        try:
            info, vals, grid = rg.read_ruler(path, focal35=told, out_dir=OUT, quiet=True)
        except SystemExit as e:
            print(f"{k + 1:2} {name:38} NOT READ: {e}")
            rows.append((name, None))
            continue
        e = vals - truth
        flag = np.array([d["check"] != "ok" for d in info["lanes"]])
        if "pins" in extra:                       # empty lanes must be flagged; the rest is scored on the fitted pins
            n_p = extra["pins"]
            empty_ok = bool(flag[n_p:].all())
            e, flag = e[:n_p], flag[:n_p]
            if not empty_ok:
                silent_total += 1
                print(f"     {int((~np.array([d['check'] != 'ok' for d in info['lanes']])[n_p:]).sum())} empty lanes not flagged")
        silent = int(((np.abs(e) > 1) & ~flag).sum())
        silent_total += silent
        ok = ~flag
        line = (f"{k + 1:2} {name:38} {info['px_per_mm']:4.1f} px/mm tilt {info['camera_tilt_deg']:4.1f}  "
                f"mean {np.abs(e).mean():.2f}  max {np.abs(e).max():5.2f}  "
                f"max unflagged {np.abs(e[ok]).max() if ok.any() else 0:5.2f}  flagged {int(flag.sum()):2}  silent {silent}")
        if grid is not None:
            line += f"  | grid max {np.abs(grid - truth).max():.2f}"
        print(line, flush=True)
        if silent:
            bad = np.where((np.abs(e) > 1) & ~flag)[0]
            print("     silent: " + ", ".join(f"lane {n + 1} read {vals[n]:.2f} truth {truth[n]:.2f}" for n in bad[:8]))
        rows.append((name, float(np.abs(e[ok]).max()) if ok.any() else 0.0))
    read = [r for r in rows if r[1] is not None]
    worst = max(r[1] for r in read)
    print(f"{len(read)} of {len(rows)} photos read; worst unflagged lane {worst:.2f} mm; silent errors {silent_total} -> "
          f"{'PASS' if silent_total == 0 and worst <= 1 and len(read) == len(rows) else 'FAIL'}")


if __name__ == "__main__":
    main()
