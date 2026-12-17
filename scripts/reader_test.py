#!/opt/homebrew/bin/python3
"""Score read_gauge.py on rendered photos whose answer is known.

  /opt/homebrew/bin/python3 reader_test.py [OUTDIR]     (default ~/Developer/tmp/reader_test)

Each scenario renders a 12 MP "phone photo" with a pinhole camera: the paper label (rasterised from
print/paper/*_label.pdf with pdftoppm) on the board plane, the frame and lock bar as a box, and every pin
as its real 3D shape (body, 12 mm fin, tail chisel) at a known value, drawn far to near with flat
shading. Then a cast shadow, light falling off across the board, blur, noise and JPEG. The pins follow
a profile with smooth parts and sharp steps (steps are where a taller neighbour's fin hides a lane).
The reader is run on each photo and its tip, tail and combined values are compared with the truth.
"""
import json, math, pathlib, subprocess, sys
import numpy as np, cv2

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read_gauge as rg
import pincode

ROOT = HERE.parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path.home() / "Developer" / "tmp" / "reader_test"
OUT.mkdir(parents=True, exist_ok=True)
PAGE_W, PAGE_H = 279.4, 215.9
TEX = 8.0                                         # label texture px/mm
W, H = 4000, 3000                                 # 12 MP, 4:3
DIAG = math.hypot(W, H)
COL = {"gold": (70, 175, 215), "black": (35, 33, 32), "red": (40, 30, 190), "blue": (180, 95, 35),
       "grey": (192, 196, 200), "white": (232, 232, 230)}


def label_texture(name):
    png = OUT / f"{name}_label.png"
    if not png.exists():
        subprocess.run(["pdftoppm", "-r", f"{TEX * 25.4:.1f}", "-png", "-singlefile",
                        str(ROOT / "print" / "paper" / f"{name}_label.pdf"), str(png.with_suffix(""))], check=True)
    return cv2.imread(str(png))


def profile(L, travel, seed):
    rng = np.random.default_rng(seed)
    x = np.arange(L)
    ph = rng.uniform(0, 6.3, 3)
    v = 0.5 + 0.22 * np.sin(x / 6.1 + ph[0]) + 0.12 * np.sin(x / 2.3 + ph[1]) + 0.05 * np.sin(x / 1.1 + ph[2])
    for s in rng.choice(L - 6, size=max(1, L // 16), replace=False) + 3:          # sharp steps
        v[s:] += rng.choice([-1, 1]) * rng.uniform(0.15, 0.3)
    v = (v - v.min()) / (v.max() - v.min()) * 0.9 + 0.05
    return np.round(v * travel, 2)


def clip_y(poly, ylo, yhi):
    """A convex (y, z) polygon cut to ylo <= y <= yhi."""
    def clip(pts, keep, y):
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            if keep(a):
                out.append(a)
            if keep(a) != keep(b):
                out.append((y, a[1] + (b[1] - a[1]) * (y - a[0]) / (b[0] - a[0])))
        return out
    q = clip(list(poly), lambda a: a[0] >= ylo - 1e-9, ylo)
    return clip(q, lambda a: a[0] <= yhi + 1e-9, yhi) if len(q) >= 3 else []


def coded_pin(B, lane, v, body_col, frame_y0):
    """A coded pin as convex prisms with colours: black body, inlays on top behind the frame (pincode.py);
    the parts the frame hides are left out."""
    p = B["pin"]
    t = B["rest"] + v
    xc = (lane + 0.5) * B["pitch"]
    w = p["pin_w"] / 2
    fin, body = rg.pin_profiles(B)
    bl = pincode.bands(B["rest"], -frame_y0, p["pin_l"], p["pin_h"], p["flat"])
    zc = p["pin_h"] - pincode.DEPTH
    hexbgr = lambda h: (int(h[5:7], 16), int(h[3:5], 16), int(h[1:3], 16))
    parts = [(fin, body_col)]
    edges = [bl[0][0]] + [b[1] for b in bl]
    parts.append((clip_y(body, edges[0], 0), body_col))
    for s_f, s_b, c in bl:
        if c == "K":
            parts.append((clip_y(body, s_b, s_f), body_col))
        else:
            parts.append(([(s_b, 0), (s_f, 0), (s_f, zc), (s_b, zc)], body_col))
            parts.append(([(s_b, zc), (s_f, zc), (s_f, p["pin_h"]), (s_b, p["pin_h"])], hexbgr(pincode.HEX[c])))
    parts.append((clip_y(body, -p["pin_l"], edges[-1]), body_col))
    out = []
    for prof, col in parts:
        world = [(t + dy, z) for dy, z in prof]
        for lo, hi in ((0.0, 1e9), (-1e9, frame_y0)):
            pr = clip_y(world, lo, hi)
            if len(pr) >= 3 and np.ptp([a[0] for a in pr]) > 0.05:
                out.append((np.array([(x, y, z) for x in (xc - w, xc + w) for y, z in pr]), col, True))
    return out


def look_at(C, target):
    z = np.asarray(target, float) - C
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 1, 0]) if abs(z[1]) < 0.99 else np.cross(z, [1, 0, 0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z])                       # rows: camera axes in board coords (x right, y down, z ahead)
    return R, -R @ C


def table_texture(seed=0):
    """A wooden table top filling the photo: brown, with grain."""
    rng = np.random.default_rng(seed + 100)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    g = np.sin((yy + 40 * np.sin(xx / 310.0) + 25 * np.sin(xx / 97.0)) / 9.0) * 0.5 + 0.5
    g = 0.75 + 0.25 * g + rng.normal(0, 0.04, (H, W)).astype(np.float32)
    base = np.array([62, 104, 150], np.float32)            # BGR: a mid oak
    return np.clip(base[None, None] * g[..., None], 0, 255).astype(np.uint8)


def render(B, tex, vals, C, target, f, main, bar, light=(0.4, -0.5, 1.0), shadow=0.35, falloff=0.35,
           blur=1.0, noise=4, jpeg=85, roll=0.0, seed=0, coded=False, surface="label", pins=None):
    """surface: "label" (the board with its paper label), "board" (the bare printed board) or "table" (no
    board: the gauge on a wooden table). A board json with bar_markers (v3) gets them drawn on the lock bar.
    pins: draw only the first this many pins (a gauge being filled); None draws them all."""
    rng = np.random.default_rng(seed)
    R, t = look_at(np.asarray(C, float), target)
    if roll:
        c, s = math.cos(roll), math.sin(roll)
        Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        R, t = Rz @ R, Rz @ t
    K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]])

    def proj(P):
        q = (K @ (R @ np.asarray(P, float).T + t[:, None])).T
        return q[:, :2] / q[:, 2:3]

    # paper: board plane z = 0 -> image is K [r1 r2 t]; texture px -> board mm
    bx0, bx1, by0, by1 = B["board"]["x0"], B["board"]["x1"], B["board"]["y0"], B["board"]["y1"]
    ox, oy = (PAGE_W - (bx1 - bx0)) / 2, (PAGE_H - (by1 - by0)) / 2
    # texture pixel i covers [i, i + 1) / TEX mm, so its centre (where warpPerspective puts it) is (i + 0.5) / TEX
    T = np.array([[1 / TEX, 0, bx0 - ox + 0.5 / TEX], [0, -1 / TEX, by1 + oy - 0.5 / TEX], [0, 0, 1]])
    Hp = K @ np.column_stack([R[:, 0], R[:, 1], t]) @ T
    img = table_texture(seed) if surface == "table" else np.full((H, W, 3), (95, 105, 118), np.uint8)
    if surface != "table":
        board = (cv2.warpPerspective(tex, Hp, (W, H), flags=cv2.INTER_AREA) if surface == "label" else
                 np.full((H, W, 3), (226, 234, 240), np.uint8))                # bare board: off-white PLA
        inside = np.zeros((H, W), np.uint8)
        cv2.fillConvexPoly(inside, np.round(proj([(bx0, by0, 0), (bx1, by0, 0), (bx1, by1, 0), (bx0, by1, 0)])).astype(np.int32), 1)
        img[inside > 0] = board[inside > 0]

    # solids: frame + bar box, pins (split where the frame hides them)
    fb = B["frame_box"]
    ztop = fb["z1"] - 8.25
    solids = [(rg.frame_piece(B) * [1, 1, ztop / fb["z1"]], COL["grey"]),
              (np.array([(x, y, z) for x in (fb["x0"] + 0.5, fb["x1"] - 0.5) for y in (fb["y0"], fb["y1"]) for z in (ztop, fb["z1"])]),
               COL[bar])]
    if "bar_markers" in B:                         # v3: black marker cells inlaid in the bar top (a hair proud, for the z-buffer)
        zt = B["bar_top"]
        for mid, cs in B["bar_markers"].items():
            cs = np.asarray(cs)
            x0, yt = cs[:, 0].min(), cs[:, 1].max()
            cells = pincode.bar_marker_cells(int(mid), x0, yt)
            if cs[0][0] > cs[2][0]:               # the bar turned end for end: each marker half a turn about its middle
                mx, my = cs[:, 0].mean(), cs[:, 1].mean()
                cells = [(2 * mx - a1, 2 * my - b1, 2 * mx - a0, 2 * my - b0) for a0, b0, a1, b1 in cells]
            for a0, b0, a1, b1 in cells:
                prof = [(b0, zt), (b1, zt), (b1, zt + 0.02), (b0, zt + 0.02)]
                solids.append((np.array([(x, y, z) for x in (a0, a1) for y, z in prof]), (28, 28, 28)))
    for n, v in enumerate(vals):
        if pins is not None and n >= pins:
            break
        if coded:                                 # coded pins: all black, inlaid colour bands (no marker pins)
            solids += coded_pin(B, n, v, COL["black"], fb["y0"])
            continue
        c = COL["red"] if n % 8 == 0 else COL["blue"] if n % 8 == 4 else COL[main]
        fin, body = rg.pin_pieces(B, n, v)
        solids.append((fin, c))
        ys = body[:, 1]
        front = body.copy(); front[:, 1] = np.maximum(ys, 0.0)
        back = body.copy(); back[:, 1] = np.minimum(ys, fb["y0"])
        for pc in (front, back):
            if np.ptp(pc[:, 1]) > 0.05:
                solids.append((pc, c))

    # cast shadow on the paper from a directional light
    Ld = np.asarray(light, float) / np.linalg.norm(light)
    sh = np.zeros((H, W), np.uint8)
    for P, *_ in solids:
        G = P[:, :2] - P[:, 2:3] * Ld[:2] / Ld[2]
        hull = cv2.convexHull(np.round(proj(np.column_stack([G, np.zeros(len(G))])) * 4).astype(np.int32))
        cv2.fillConvexPoly(sh, hull, 255, shift=2)
    sh = cv2.GaussianBlur(sh.astype(np.float32) / 255, (0, 0), 6)
    img = (img * (1 - shadow * sh)[..., None]).astype(np.uint8)

    # faces with a depth buffer (every pixel shows the nearest face), back faces culled, flat shading
    Cw = np.asarray(C, float)
    Kinv = np.linalg.inv(K)
    zbuf = np.full((H, W), np.inf, np.float32)
    for P, colr, *flags in solids:
        # flags[0] True: the piece is one segment of a longer pin, so its walls across the pin are inside the pin
        inner = bool(flags and flags[0])
        cen = P.mean(0)
        # prism faces: the two end caps (x = const) and the side quads between consecutive profile points
        n2 = len(P) // 2
        a, b = P[:n2], P[n2:]
        polys = [a, b[::-1]] + [np.array([a[i], a[(i + 1) % n2], b[(i + 1) % n2], b[i]]) for i in range(n2)]
        for q in polys:
            nrm = np.cross(q[1] - q[0], q[2] - q[0])
            if np.linalg.norm(nrm) < 1e-9:
                continue
            nrm /= np.linalg.norm(nrm)
            if np.dot(nrm, q.mean(0) - cen) < 0:
                nrm = -nrm
            if np.dot(nrm, Cw - q.mean(0)) <= 0:
                continue
            if inner and abs(nrm[1]) > 0.99:
                continue
            shade = 0.55 + 0.45 * max(0.0, float(nrm @ Ld))
            col = np.array([min(255, ch * shade) for ch in colr], np.uint8)
            uv = proj(q)
            x0, y0 = np.floor(uv.min(0)).astype(int) - 1
            x1, y1 = np.ceil(uv.max(0)).astype(int) + 2
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
            if x1 <= x0 or y1 <= y0:
                continue
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.fillConvexPoly(m, np.round((uv - [x0, y0]) * 16).astype(np.int32), 1, lineType=cv2.LINE_8, shift=4)
            vv, uu = np.nonzero(m)
            if not len(vv):
                continue
            # depth along the optical axis where each pixel's ray meets the face's plane
            nc = R @ nrm
            h = nc @ (R @ q[0] + t)
            rays = Kinv @ np.stack([uu + x0, vv + y0, np.ones(len(uu))])
            z = h / (nc @ rays)
            zs = zbuf[vv + y0, uu + x0]
            near = z < zs
            zbuf[vv[near] + y0, uu[near] + x0] = z[near]
            img[vv[near] + y0, uu[near] + x0] = col

    yy, xx = np.mgrid[0:H, 0:W]
    img = img * (1 - falloff * (xx / W * 0.7 + yy / H * 0.3))[..., None]
    img = np.clip(img + rng.normal(0, noise, img.shape), 0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (0, 0), blur)
    return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg])[1], 1)


def f35(mm):
    return mm / 43.27 * DIAG


SCENARIOS = [
    # name, board, camera position (board mm), look-at, focal (35 mm eq), main pin colour, bar colour, extra
    ("G8 straight down, 1x, 330 mm up", "g8-64", (101, -20, 330), (101, -20, 0), 26, "gold", "white", {}),
    ("G8 straight down, 2x zoom, 620 mm up", "g8-64", (101, -20, 620), (101, -20, 0), 52, "gold", "white", {}),
    ("G8 tilted from the front ~20 deg", "g8-64", (110, 110, 360), (101, -15, 0), 26, "black", "black", {}),
    ("G8 tilted from behind + to the side", "g8-64", (40, -150, 340), (101, -10, 0), 26, "gold", "white", {"roll": 0.15}),
    ("G8 hard shadow, dim corner, black pins", "g8-64", (95, -5, 380), (101, -20, 0), 26, "black", "black",
     {"shadow": 0.55, "falloff": 0.5, "light": (1.0, 0.3, 1.0)}),
    ("G8 upside down (photo from the front)", "g8-64", (101, 60, 400), (101, -20, 0), 26, "gold", "white", {"roll": math.pi}),
    ("G2 straight down, 1x, 260 mm up", "g2-16", (25, -20, 260), (25, -20, 0), 26, "gold", "white", {}),
]


def main():
    summary = []
    for k, (name, prefix, C, tgt, fl, main_c, bar_c, extra) in enumerate(SCENARIOS):
        B = json.loads((ROOT / "print" / "paper" / f"{prefix}_board.json").read_text())
        truth = profile(B["lanes"], B["travel"], seed=k + 1)
        img = render(B, label_texture(prefix), truth, C, tgt, f35(fl), main_c, bar_c, seed=k, **extra)
        path = OUT / f"scene{k + 1}.jpg"
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        # the rendered JPEG has no EXIF: odd scenarios pass the focal length, even ones make the reader estimate it
        info, tip, tail = rg.read(path, focal35=fl if k % 2 == 0 else None, out_dir=OUT, quiet=True)
        val = (tip + tail) / 2
        e_tip, e_tail, e_val = tip - truth, tail - truth, val - truth
        line = (f"{name:42} cam {info['camera_tilt_deg']:4.1f} deg {info['px_per_mm']:4.1f} px/mm  "
                f"tip max {np.abs(e_tip).max():4.2f}  tail max {np.abs(e_tail).max():4.2f}  "
                f"value mean {np.abs(e_val).mean():4.2f} max {np.abs(e_val).max():4.2f} mm  "
                f"flagged {sum(d['check'] != 'ok' for d in info['lanes'])}  [{info['focal'][:40]}]")
        print(line, flush=True)
        summary.append((name, float(np.abs(e_val).max())))
        bad = np.where(np.abs(e_val) > 1)[0]
        if len(bad):
            print("   over 1 mm: " + ", ".join(f"lane {n + 1} read {val[n]:.1f} truth {truth[n]:.1f}" for n in bad[:10]))
    worst = max(s[1] for s in summary)
    print(f"worst lane over all scenarios: {worst:.2f} mm -> {'PASS' if worst <= 1 else 'FAIL'} (+/-1 mm)")


if __name__ == "__main__":
    main()
