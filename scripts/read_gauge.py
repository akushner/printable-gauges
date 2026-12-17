#!/opt/homebrew/bin/python3
"""Read a contour gauge from a phone photo of it lying on its board.

  /opt/homebrew/bin/python3 read_gauge.py photo.jpg [--board print/paper/g8-64_board.json] [--focal35 26]
                                                    [--out DIR] [--coded | --ruler]

--coded reads coded pins (colour bands along the top of the spine, see pincode.py) from their bands
behind the frame instead of from their outlines: <photo>_code.csv / .json / _code_check.png.
--ruler reads the v3 gauge with no label: its lock bar carries ArUco markers (ids 10-15, or 16-18 on a G2-16), fitted
to them and to the bands on every pin (and the focal length too if there's no EXIF), and the bar's white top is
the colour reference: <photo>_ruler.csv / .json. If the v3 label (targets 4-7) is in the photo too, its targets
help fit the camera and the grid reader reads the same pins as a check; lanes that disagree are flagged.

Writes, next to the photo (or in --out):
  <photo>_reading.csv     one row per lane: x (mm), value read at the tip, at the tail, and the two combined
  <photo>_reading.json    the same, with the camera and how the board was found
  <photo>_check.jpg       the board straightened out, with the pins the reader fitted drawn over it
                          (green outline = fitted pin, red dot = tip point, orange dot = tail end)

How it works
  1. Corner targets. The four ArUco markers (DICT_4X4_50, ids 0-3; 4-7 on a v3 label) are found and their 16 corners fitted
     to where *_board.json says they are. Each board's json is tried and the one that fits best is
     used, so a G8-64 and a G2-16 photo need no option. Three markers are enough.
  2. Camera. From the same 16 corners the camera's position over the board is solved (a pinhole camera).
     The focal length comes from the photo's EXIF (35 mm equivalent), or --focal35, or is estimated from
     the board's perspective when the photo is tilted enough, else a phone's usual 26 mm is assumed.
  3. Straighten. The photo is resampled onto the board plane at 8 px/mm, so a lane is a column and a
     value is a row.
  4. Pin or paper. Each pixel is compared with the paper around it (brightness and colour, measured
     locally so uneven light does not matter). Dark or coloured is pin. Thin grid lines and printed
     numbers are cleaned away; white or very pale pins would not be seen.
  5. Fit, with parallax. A pin is 7 mm tall with a 12 mm fin, so off the camera's axis its top lands
     on the paper beside and beyond its tip point, and can cover the next lane. The reader therefore
     does not just look for where each lane's colour ends: it knows each pin's 3D shape (from the
     json), projects all 64 from the solved camera onto the board, and moves each pin until the
     projected silhouettes match what the photo shows, lane by lane, three passes. That is done twice,
     separately: once at the tips and once at the tails behind the frame.
  6. Check. Tip and tail are independent reads of the same pin. Both are reported, and lanes where
     they differ by more than 1 mm are flagged. The value is their mean (travel in mm from rest,
     the same number as on the label's grid).

Coded pins (--coded): steps 1-3 as above; then each lane's top face is sampled along the pin behind the
frame (projected at the pin's height, so parallax is undone), every sample is named black, red, blue,
yellow or paper, and the known band pattern is slid along the pin until it matches the most samples.
Every band edge and the tail end then count, so a few misread samples do not move the answer. A lane
whose best match is weak, or nearly as good somewhere else, is flagged.

Photo tips: whole board in view, all four corner targets visible, roughly straight down, soft even
light (no flash, no hard shadows). Standing back and zooming 2x cuts the parallax the reader must undo.
HEIC photos are converted with macOS sips.
"""
import argparse, csv, json, math, pathlib, struct, subprocess, sys, tempfile
import numpy as np, cv2
import pincode

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAPER = ROOT / "print" / "paper"
PX = 8.0                    # straightened image, px per mm
FLAG_MM = 1.0               # tip and tail disagreeing by more than this: flag the lane


# ---------------------------------------------------------------- photo in
def exif_tags(path):
    """The camera tags of a JPEG's EXIF that the reader uses, as numbers: FocalLengthIn35mmFilm (0xA405),
    DigitalZoomRatio (0xA404), FocalLength (0x920A). Missing ones are left out."""
    try:
        b = path.read_bytes()
        i = b.find(b"Exif\0\0")
        if i < 0:
            return {}
        t = b[i + 6:]
        e = "<" if t[:2] == b"II" else ">"
        u16 = lambda o: struct.unpack(e + "H", t[o:o + 2])[0]
        u32 = lambda o: struct.unpack(e + "I", t[o:o + 4])[0]
        ifd = lambda o: {u16(o + 2 + 12 * k): o + 2 + 12 * k for k in range(u16(o))}
        exif = ifd(u32(ifd(u32(4))[0x8769] + 8))
        out = {}
        if 0xA405 in exif:
            out["f35"] = float(u16(exif[0xA405] + 8))
        for tag, key in ((0xA404, "zoom"), (0x920A, "focal_mm")):
            if tag in exif:
                o = u32(exif[tag] + 8)
                den = u32(o + 4)
                if den:
                    out[key] = u32(o) / den
        return out
    except Exception:
        return {}


def focal35_from_exif(path):
    """The lens's focal length, 35 mm equivalent, from a JPEG's EXIF, or None. A phone's digital zoom crops the
    picture after the lens: some phones leave FocalLengthIn35mmFilm at the lens's own value and put the
    zoom in DigitalZoomRatio beside it, so the two are multiplied. (A phone that already counts the zoom in its
    35 mm figure writes a ratio of 1 or none.)"""
    t = exif_tags(path)
    if not t.get("f35"):
        return None
    z = t.get("zoom") or 1.0
    return t["f35"] * (z if 1.0 < z <= 20.0 else 1.0)


def load_photo(path):
    if path.suffix.lower() in (".heic", ".heif"):
        out = pathlib.Path(tempfile.mkdtemp()) / (path.stem + ".jpg")
        try:                                   # macOS converts it; elsewhere pillow-heif may, keeping the EXIF
            subprocess.run(["sips", "-s", "format", "jpeg", str(path), "--out", str(out)], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            try:
                import pillow_heif
                from PIL import Image
                pillow_heif.register_heif_opener()
                im = Image.open(path)
                im.save(out, "JPEG", quality=95, exif=im.info.get("exif", b""))
            except ImportError:
                sys.exit(f"{path.name} is HEIC, which this computer cannot open: send the photo as a JPEG "
                         "(iPhone: Settings > Camera > Formats > Most Compatible)")
        path = out
    img = cv2.imread(str(path))            # applies the EXIF orientation
    if img is None:
        sys.exit(f"cannot read {path}")
    return img, focal35_from_exif(path)


# ---------------------------------------------------------------- board and camera
def find_markers(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    det = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),
                                  cv2.aruco.DetectorParameters())
    corners, ids, _ = det.detectMarkers(g)
    sub = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.01)
    out = {}
    for c, i in zip(corners, ids.ravel() if ids is not None else []):
        out[int(i)] = cv2.cornerSubPix(g, c.reshape(-1, 1, 2).astype(np.float32), (5, 5), (-1, -1), sub).reshape(4, 2)
    return out


def match_board(markers, boards):
    """The board whose marker layout fits the photo best: (board, board pts, image pts, rms px)."""
    best = None
    for B in boards:
        ids = [i for i in sorted(markers) if str(i) in B["marker_corners"]]
        if len(ids) < 3:
            continue
        bp = np.float32([p for i in ids for p in B["marker_corners"][str(i)]])
        ip = np.float32([p for i in ids for p in markers[i]])
        H, _ = cv2.findHomography(bp, ip)
        rms = float(np.sqrt(np.mean(np.sum((cv2.perspectiveTransform(bp[:, None], H)[:, 0] - ip) ** 2, 1))))
        if best is None or rms < best[3]:
            best = (B, bp, ip, rms, H, ids)
    return best


def focal_from_homography(H, c):
    """Focal length (px) from one view of a plane, principal point c, square pixels; None if ill-posed."""
    Hn = H.copy()
    Hn[0] -= c[0] * Hn[2]
    Hn[1] -= c[1] * Hn[2]
    h1, h2 = Hn[:, 0], Hn[:, 1]
    a = np.array([h1[0] * h2[0] + h1[1] * h2[1], h1[0] ** 2 + h1[1] ** 2 - h2[0] ** 2 - h2[1] ** 2])
    b = np.array([h1[2] * h2[2], h1[2] ** 2 - h2[2] ** 2])
    w = -(a @ b) / (a @ a)
    return 1 / np.sqrt(w) if w > 0 else None


def solve_camera(H, bp, ip, shape, f35):
    h, w = shape[:2]
    c = np.array([w / 2, h / 2])
    diag = np.hypot(w, h)
    obj = np.hstack([bp, np.zeros((len(bp), 1), np.float32)])

    def pose(f):
        K = np.array([[f, 0, c[0]], [0, f, c[1]], [0, 0, 1]])
        ok, rv, tv = cv2.solvePnP(obj, ip, K, None, flags=cv2.SOLVEPNP_IPPE)
        R, _ = cv2.Rodrigues(rv)
        C = (-R.T @ tv).ravel()
        tilt = np.degrees(np.arccos(abs(R[2, 2])))       # camera axis from straight down
        return K, rv, tv, C, tilt

    if f35:
        f, how = f35 / 43.27 * diag, f"{f35:g} mm equivalent (EXIF or --focal35)"
    else:
        f, how = 26 / 43.27 * diag, "26 mm equivalent assumed (no EXIF)"
        tilt = pose(f)[4]
        fe = focal_from_homography(H, c)
        if tilt > 12 and fe and 0.4 * diag < fe < 3 * diag:
            f, how = fe, f"{fe / diag * 43.27:.0f} mm equivalent, estimated from the board's perspective"
    K, rv, tv, C, tilt = pose(f)
    if C[2] <= 0:
        sys.exit("camera came out under the board: are the corner targets mirrored?")
    return {"K": K, "rvec": rv, "tvec": tv, "C": C, "tilt": tilt, "focal_px": f, "focal_how": how}


# ---------------------------------------------------------------- the pins' 3D shape
def pin_profiles(B):
    """The pin's side profile as convex polygons of (Y back from the tip point, Z), from the json."""
    if "pin_profiles" in B:
        return B["pin_profiles"]
    p = B["pin"]
    fin = [(0, 0), (0, p["flat"]), (-p["fin_run"], p["fin_h"]), (-p["fin_run"] - p["fin_top"], p["fin_h"]),
           (-p["fin_l"], p["pin_h"]), (-p["fin_l"], 0)]
    body = [(-p["fin_l"], 0), (-p["fin_l"], p["pin_h"]), (-p["pin_l"] + p["pin_h"] - p["flat"], p["pin_h"]),
            (-p["pin_l"], p["flat"]), (-p["pin_l"], 0)]
    return [fin, body]


def pin_pieces(B, lane, v):
    """The pin in lane (0-based) at value v as convex prisms: each an (N, 3) array of corners (board mm)."""
    t = B["rest"] + v
    xc = (lane + 0.5) * B["pitch"]
    w = B["pin"]["pin_w"] / 2
    return [np.array([(x, t + dy, z) for x in (xc - w, xc + w) for dy, z in prof]) for prof in pin_profiles(B)]


def frame_piece(B):
    f = B["frame_box"]
    return np.array([(x, y, z) for x in (f["x0"], f["x1"]) for y in (f["y0"], f["y1"]) for z in (0, f["z1"])])


class Ground:
    """Projects 3D board points onto the paper along the line to the camera: where they hide the paper."""

    def __init__(self, C, xa, yt):
        self.C, self.xa, self.yt = C, xa, yt

    def px(self, P):
        P = np.asarray(P, float)
        s = self.C[2] / (self.C[2] - P[:, 2])
        G = self.C[:2] + (P[:, :2] - self.C[:2]) * s[:, None]
        return np.stack([(G[:, 0] - self.xa) * PX, (self.yt - G[:, 1]) * PX], 1)

    def fill(self, mask, piece, dx=0):
        q = self.px(piece) - [dx, 0]
        hull = cv2.convexHull(np.round(q * 16).astype(np.int32))
        cv2.fillConvexPoly(mask, hull, 1, lineType=cv2.LINE_8, shift=4)


# ---------------------------------------------------------------- pin or paper
def paper_contrast(rect, ratio=False):
    """How much darker than the paper around it each pixel is (0 = paper, 1 = black), and how coloured."""
    f = rect.astype(np.float32) + 1
    # the paper's own colour, measured locally: a high percentile in 8 mm blocks (pins never fill a block)
    blk = int(8 * PX)
    hh, ww = f.shape[0] // blk + 1, f.shape[1] // blk + 1
    pad = np.pad(f, ((0, hh * blk - f.shape[0]), (0, ww * blk - f.shape[1]), (0, 0)), mode="edge")
    tiles = pad.reshape(hh, blk, ww, blk, 3).transpose(0, 2, 1, 3, 4).reshape(hh, ww, -1, 3)
    lum = tiles.mean(3)
    idx = np.argsort(lum, axis=2)[:, :, int(0.9 * lum.shape[2])]
    bg = np.take_along_axis(tiles, idx[:, :, None, None], 2)[:, :, 0]          # (hh, ww, 3)
    bl = bg.mean(2)
    dim = bl < 0.7 * np.median(bl)                                             # a block that was mostly pin
    if dim.any() and (~dim).any():
        good = np.where(~dim)
        for i, j in zip(*np.where(dim)):
            k = np.argmin((good[0] - i) ** 2 + (good[1] - j) ** 2)
            bg[i, j] = bg[good[0][k], good[1][k]]
    bg = cv2.resize(bg, (ww * blk, hh * blk), interpolation=cv2.INTER_LINEAR)[:f.shape[0], :f.shape[1]]
    bg = cv2.GaussianBlur(bg, (0, 0), 3 * PX)
    r = f / bg
    dark = 1 - r.mean(2)
    # colour that a shadow does not change: spread of the channels over the brightest one
    hue = (r.max(2) - r.min(2)) / np.maximum(r.max(2), 0.05)
    # the label's 1 mm blue grid lines: paper shows them, a pin hides them, a shadow only dims them.
    # Their strength = how much the blue-over-red tint varies over 1.6 mm along Y, relative to brightness
    # (not divided below 0.35: on a black pin the tint is all sensor noise and must not look like lines)
    c = (r[..., 0] - r[..., 2]) / np.maximum(r.mean(2), 0.35)
    k = (int(round(0.5 * PX / 2)) * 2 + 1, int(round(1.6 * PX / 2)) * 2 + 1)
    m1, m2 = cv2.blur(c, k), cv2.blur(c * c, k)
    lines = np.sqrt(np.maximum(m2 - m1 * m1, 0))
    return (dark, hue, lines, r) if ratio else (dark, hue, lines)


def pin_score(dark, hue, lines, sample, gridded, paper):
    """How much each pixel looks like pin, 0 (paper) to 1 (pin), and the numbers that set it.
    sample: pixels known to be pin (just behind the frame): how dark and how coloured a pin is in this photo.
    paper: pixels known to be bare paper: how strong the grid lines are.
    Darkness alone cannot tell a pale grey pin from a shadow or a grid line, so inside the gridded value
    ranges it is averaged with "the grid lines are hidden here", which a pin does and a shadow does not."""
    d_pin = float(np.median(dark[sample])) if sample.any() else 0.85
    h_pin = float(np.median(hue[sample])) if sample.any() else 0.0
    l_paper = float(np.median(lines[paper])) if paper.any() else 0.0
    if d_pin >= 0.6 or h_pin > 0.3:
        # black or coloured pins: a clear yes/no. A shadow up to ~60 % dark stays paper; harder ones do not
        # (the grid lines are too faint at phone resolution to tell a shadow from a pin: use soft light)
        thr = 0.68 if h_pin > 0.3 else float(np.clip(0.75 * d_pin, 0.2, 0.68))   # coloured: colour finds them
        m = dark > thr
        if h_pin > 0.3:
            m |= (hue > 0.5 * h_pin) & (dark > 0.08)
        m |= (hue > 0.45) & (dark > 0.15)
        m = m.astype(np.uint8)
        odd = lambda mm: int(round(mm * PX / 2)) * 2 + 1          # odd kernels: no half-pixel shift
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((odd(0.7), odd(0.7)), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((odd(1.5), 1), np.uint8))
        return m.astype(np.float32), {"pin_darkness": round(d_pin, 2), "pin_colour": round(h_pin, 2),
                                      "grid_lines": round(l_paper, 3), "mode": "dark or coloured pins"}
    # pale (grey) pins: graded
    p_dark = np.clip(dark / max(d_pin, 0.15), 0, 1)
    p = p_dark.copy()
    if l_paper > 0.02:
        p_grid = np.clip(1 - lines / l_paper, 0, 1)
        p = np.where(gridded, 0.5 * p_dark + 0.5 * p_grid, p_dark)
    if h_pin > 0.3:                                  # coloured pins (gold): colour marks them too
        p = np.maximum(p, np.clip(hue / h_pin, 0, 1) * (dark > 0.08))
    p = np.maximum(p, np.clip((hue - 0.3) / 0.25, 0, 1) * (dark > 0.15))      # red and blue pins
    p = cv2.GaussianBlur(p.astype(np.float32), (0, 0), 0.3 * PX)
    return p, {"pin_darkness": round(d_pin, 2), "pin_colour": round(h_pin, 2), "grid_lines": round(l_paper, 3),
               "mode": "pale pins: low contrast, read with care"}


# ---------------------------------------------------------------- fit
def fit(B, obs, ground, rows, init, frame_mask):
    """Move each pin until the projected silhouettes match obs within rows (a slice of the straightened image)."""
    L, pitch, travel = B["lanes"], B["pitch"], B["travel"]
    vals = np.array(init, float)
    half = int(2.5 * pitch * PX)
    reach = 6
    for sweep in range(3):
        for n in range(L):
            xc = (n + 0.5) * pitch
            u = int((xc - ground.xa) * PX)
            x0, x1 = max(0, u - half), min(obs.shape[1], u + half)
            o = obs[rows, x0:x1]
            base = frame_mask[:, x0:x1].copy()
            for k in range(max(0, n - reach), min(L, n + reach + 1)):
                if k != n:
                    for pc in pin_pieces(B, k, vals[k]):
                        ground.fill(base, pc, x0)
            base = base[rows]
            o = o.astype(np.float32)
            base_cost = float((base * (1 - 2 * o)).sum())
            wgt = np.where(base == 0, 1 - 2 * o, 0)            # what painting a pixel as pin costs there
            if sweep < 2:
                cand = np.arange(0, travel + 1e-6, 0.5)
            else:
                cand = np.arange(max(0, vals[n] - 0.6), min(travel, vals[n] + 0.6) + 1e-6, 0.05)
            best = None
            for v in cand:
                own = np.zeros(frame_mask[:, x0:x1].shape, np.uint8)
                for pc in pin_pieces(B, n, v):
                    ground.fill(own, pc, x0)
                c = base_cost + float(wgt[own[rows] > 0].sum())
                if best is None or c < best[0]:
                    best = (c, v)
            vals[n] = best[1]
    return vals


# ---------------------------------------------------------------- main
def straighten(photo, board_path=None, focal35=None):
    """Steps 1-3: find the board, solve the camera, resample the reading area onto the board plane."""
    img, f35 = load_photo(photo)
    f35 = focal35 or f35
    boards = [json.loads(p.read_text()) for p in ([board_path] if board_path else sorted(PAPER.glob("*_board.json")))]
    markers = find_markers(img)
    m = match_board(markers, boards)
    if m is None:
        sys.exit(f"found corner targets {sorted(markers)}: need at least 3 of a label's four (ids 0-3, or 4-7 on a v3 label)")
    B, bp, ip, rms, H, ids = m
    cam = solve_camera(H, bp, ip, img.shape, f35)
    return rectify(img, B, H, cam, rms, ids)


def rectify(img, B, H, cam, rms, ids):
    """Resample the reading area of the board plane (z = 0) onto a straight grid, H: board plane -> photo."""
    L, pitch, travel = B["lanes"], B["pitch"], B["travel"]
    # straightened image of the reading area: X across the lanes, Y from behind the tails to past the tips
    xa, xb = -4.0, L * pitch + 4.0
    yt = B["rest"] + travel + 8.0
    yb = B["tail_offset"] - 10.0
    W, Hh = int((xb - xa) * PX), int((yt - yb) * PX)
    A = np.array([[1 / PX, 0, xa], [0, -1 / PX, yt], [0, 0, 1]])
    rect = cv2.warpPerspective(img, H @ A, (W, Hh), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    # the photo's scale on the board, at the middle of the reading area
    mid = np.float32([[[L * pitch / 2, B["rest"] + travel / 2]], [[L * pitch / 2 + 10, B["rest"] + travel / 2]]])
    pm = cv2.perspectiveTransform(mid, H)
    return dict(B=B, cam=cam, H=H, rms=rms, ids=ids, rect=rect, xa=xa, yt=yt, ground=Ground(cam["C"], xa, yt),
                px_per_mm=round(float(np.linalg.norm(pm[1] - pm[0]) / 10), 1), img=img)


def read(photo, board_path=None, focal35=None, out_dir=None, quiet=False):
    S = straighten(photo, board_path, focal35)
    B, cam, H, rms, ids, rect, xa, yt = (S[k] for k in ("B", "cam", "H", "rms", "ids", "rect", "xa", "yt"))
    L, pitch, travel = B["lanes"], B["pitch"], B["travel"]
    dark, hue, lines = paper_contrast(rect)
    ground = S["ground"]
    frame_mask = np.zeros(dark.shape, np.uint8)
    ground.fill(frame_mask, frame_piece(B))
    row = lambda Y: int(round((yt - Y) * PX))
    # where a pin always is: lane centres, 1.5-4.5 mm behind the frame (a pin's tail never ends nearer)
    sample = np.zeros(dark.shape, bool)
    y0 = B["frame_box"]["y0"]
    for n in range(L):
        u = int(((n + 0.5) * pitch - xa) * PX)
        sample[row(y0 - 1.5):row(y0 - 4.5), u - 2:u + 3] = True
    sample &= frame_mask == 0
    # where the label has its 1 mm grid (the tip and tail value ranges), and paper that is always bare:
    # the gaps between lanes there (a pin is 1.8 mm wide in a 3.175 mm pitch)
    gridded = np.zeros(dark.shape, bool)
    for lo in (B["rest"], B["tail_offset"]):
        gridded[row(lo + travel - 0.5):row(lo + 0.5), :] = True
    gridded[:, :int(-xa * PX)] = False
    gridded[:, int((L * pitch - xa) * PX):] = False
    paper = np.zeros(dark.shape, bool)
    for n in range(1, L):
        u = int((n * pitch - xa) * PX)
        paper[:, u - 1:u + 2] = True
    paper &= gridded & (frame_mask == 0) & (dark < 0.15)
    obs, classify = pin_score(dark, hue, lines, sample, gridded, paper)

    tip_rows = slice(row(B["rest"] + travel + 7), row(2.0))
    tail_rows = slice(row(B["frame_box"]["y0"] - 2), row(B["tail_offset"] - 8))
    init = np.full(L, travel / 2)
    tip = fit(B, obs, ground, tip_rows, init, frame_mask)
    tail = fit(B, obs, ground, tail_rows, tip, frame_mask)
    value = (tip + tail) / 2
    flag = np.abs(tip - tail) > FLAG_MM

    # outputs
    out_dir = pathlib.Path(out_dir) if out_dir else photo.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / photo.stem
    lanes = []
    for n in range(L):
        lanes.append({"lane": n + 1, "x_mm": round((n + 0.5) * pitch, 3), "tip": round(float(tip[n]), 2),
                      "tail": round(float(tail[n]), 2), "value": round(float(value[n]), 2), "check": "DIFFER" if flag[n] else "ok"})
    with open(f"{stem}_reading.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(lanes[0]))
        wr.writeheader()
        wr.writerows(lanes)
    C = cam["C"]
    info = {"photo": str(photo), "board": B["name"], "classify": classify, "markers": ids, "marker_fit_rms_px": round(rms, 2),
            "camera_mm": [round(float(c), 1) for c in C], "camera_tilt_deg": round(float(cam["tilt"]), 1),
            "focal": cam["focal_how"], "value": "travel in mm from rest (the label grid's number)",
            "lanes": lanes}
    info["px_per_mm"] = S["px_per_mm"]
    pathlib.Path(f"{stem}_reading.json").write_text(json.dumps(info, indent=1))

    # check image: the straightened photo, the pin mask tinted, and the fitted pins outlined
    chk = rect.copy()
    chk[obs > 0.5] = (0.6 * chk[obs > 0.5] + 0.4 * np.array([255, 0, 255])).astype(np.uint8)
    for n in range(L):
        for v, rows in ((tip[n], tip_rows), (tail[n], tail_rows)):
            sil = np.zeros(obs.shape, np.uint8)
            for pc in pin_pieces(B, n, v):
                ground.fill(sil, pc)
            band = np.zeros(obs.shape, np.uint8)
            band[rows] = sil[rows]
            cs, _ = cv2.findContours(band, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(chk, cs, -1, (0, 200, 0), 1)
        x = int(((n + 0.5) * pitch - xa) * PX)
        cv2.circle(chk, (x, row(B["rest"] + tip[n])), 3, (0, 0, 255) if not flag[n] else (0, 255, 255), -1)
        cv2.circle(chk, (x, row(B["tail_offset"] + tail[n])), 3, (0, 140, 255) if not flag[n] else (0, 255, 255), -1)
    cv2.imwrite(f"{stem}_check.jpg", chk, [cv2.IMWRITE_JPEG_QUALITY, 90])

    if not quiet:
        print(f"{photo.name}: {B['name']}, corner targets {ids} (fit {rms:.2f} px), {info['px_per_mm']} px/mm")
        print(f"pins {classify['pin_darkness']:.2f} darker than the paper, colour {classify['pin_colour']:.2f}: "
              f"grid lines {classify['grid_lines']:.3f}")
        print(f"camera {C[2]:.0f} mm above the board, {cam['tilt']:.1f} deg from straight down; focal {cam['focal_how']}")
        print("lane  x mm   tip   tail  value")
        for d in lanes:
            print(f"{d['lane']:4} {d['x_mm']:6.1f} {d['tip']:5.1f} {d['tail']:5.1f} {d['value']:6.1f}"
                  f"{'   tip and tail differ' if d['check'] != 'ok' else ''}")
        print(f"{int(flag.sum())} of {L} lanes flagged; wrote {stem.name}_reading.csv, _reading.json, _check.jpg")
    return info, tip, tail


# --------------------------------------------------------------------------- coded pins
CODE_STEP = 0.05            # value search step, mm
CODE_MIN_MATCH = 0.75       # best match must name at least this share of the samples right
CODE_MIN_MARGIN = 0.05      # and beat the best match more than two bands away by this share
CODE_LOW = -1.5             # values searched from here: a pin can sit a little in front of the design's rest
CODE_EDGE = 0.3             # samples this close to a band's ends don't count (printed bands come out narrower, edges blur)


def label_colours(r):
    """Name paper-relative colours (..., 3) BGR: 0 black, 1 red, 2 blue, 3 yellow, 4 paper / anything else."""
    b, g, rr = r[..., 0], r[..., 1], r[..., 2]
    lab = np.full(r.shape[:-1], 4, np.int8)
    lab[(rr > 0.35) & (rr > 1.8 * g) & (rr > 1.5 * b)] = 1
    lab[(b > 0.3) & (b > 1.3 * rr) & (b > 1.05 * g)] = 2
    lab[(rr > 0.4) & (g > 0.3) & (g > 0.45 * rr) & (b < 0.65 * np.minimum(rr, g))] = 3     # yellow to gold
    lab[r.max(-1) < 0.35] = 0
    return lab


def read_code(photo, board_path=None, focal35=None, out_dir=None, quiet=False, S=None, r=None, open_bg=False,
              suffix="_code", write=True):
    """Read coded pins from their colour bands behind the frame. Returns (info, values).
    S, r: a straightened view and its colours relative to white, if the caller has them (v3: from the lock bar's
    markers and its white top). open_bg: nothing known lies past the tails (no board): those samples don't count.
    write=False: no files; the check picture comes back in info["_check"] (v3 tries several readings, keeps one)."""
    S = S or straighten(photo, board_path, focal35)
    B, rect, ground, xa, yt = S["B"], S["rect"], S["ground"], S["xa"], S["yt"]
    L, pitch, travel, rest = B["lanes"], B["pitch"], B["travel"], B["rest"]
    p = B["pin"]
    s0, nb, sym = pincode.layout_from_board(B)
    if r is None:
        _, _, _, r = paper_contrast(rect, ratio=True)

    # samples along each lane's top face, from just behind the frame back past the longest tail
    y0 = B["frame_box"]["y0"]
    Ys = np.arange(y0 - 0.4, B["tail_offset"] - 3.0, -1 / PX)
    lab = np.zeros((L, len(Ys)), np.int8)
    for n in range(L):
        xc = (n + 0.5) * pitch
        votes = np.zeros((len(Ys), 5))
        for dx in (-0.45, 0.0, 0.45):
            P = np.stack([np.full_like(Ys, xc + dx), Ys, np.full_like(Ys, p["pin_h"])], 1)
            q = ground.px(P).astype(np.float32)
            smp = np.stack([cv2.remap(r[..., c].astype(np.float32), q[:, 0:1], q[:, 1:2], cv2.INTER_LINEAR)[:, 0]
                            for c in range(3)], 1)
            votes[np.arange(len(Ys)), label_colours(smp)] += 1
        lab[n] = votes.argmax(1)

    # what each value predicts at each sample: the band's colour, or black pin body (the tail chisel slopes
    # down, so it is left out: weight 0). Past the tail it depends on the neighbours, see pass 2.
    code = np.array(["KRBY".index(c) for c in sym], np.int8)
    vals = np.arange(CODE_LOW, travel + 0.5 + 1e-9, CODE_STEP)
    s = Ys[None, :] - (rest + vals[:, None])                     # (values, samples) pin-local position
    k = np.floor((s0 - s) / pincode.BAND).astype(int)
    exp = np.where(s > s0, 0, 4).astype(np.int8)
    inb = (k >= 0) & (k < nb)
    exp[inb] = code[k[inb]]
    s_last = s0 - nb * pincode.BAND
    exp[(s <= s_last) & (s > -p["pin_l"] + p["pin_h"])] = 0     # bare body between the last band and the chisel
    chisel = (s <= -p["pin_l"] + p["pin_h"]) & (s > -p["pin_l"] - 0.5)
    f = (s0 - s) / pincode.BAND
    edge = (np.abs(f - np.round(f)) * pincode.BAND < CODE_EDGE) & (f > -0.5) & (f < nb + 0.5)
    beyond = s <= -p["pin_l"] - 0.5

    # samples the frame hides from a camera in front of its back face (the ray up to the camera enters the frame)
    C = np.asarray(S["cam"]["C"], float)
    fb = B["frame_box"]
    hidden = np.zeros(len(Ys), bool)
    if C[1] > y0:
        z_at = p["pin_h"] + (y0 - Ys) / (C[1] - Ys) * (C[2] - p["pin_h"])
        hidden = z_at < fb["z1"]

    def decode(n, tail_exp):
        # past the tail: tail_exp (pass 2), or in pass 1 anything but a band colour (5 = black or paper).
        # A band colour counts fully; plain black and what lies past the tail count half (both are common
        # everywhere and say little on their own).
        e = np.where(beyond, 5 if tail_exp is None else tail_exp[None, :], exp)
        w = np.where((e >= 1) & (e <= 3), 1.0, 0.5) * (~chisel & ~edge & ~hidden[None, :])
        if open_bg:
            w = w * ~beyond
        l = lab[n][None, :]
        hit = (e == l) | ((e == 5) & ((l == 0) | (l == 4)))
        score = (hit * w).sum(1) / np.maximum(w.sum(1), 1e-9)
        i = int(np.argmax(score))
        # with the band ends left out, a run of values scores (nearly) the same: take its middle
        lo, hi = i, i
        while lo > 0 and score[lo - 1] >= score[i] - 0.005:
            lo -= 1
        while hi < len(score) - 1 and score[hi + 1] >= score[i] - 0.005:
            hi += 1
        i = (lo + hi) // 2
        far = np.abs(vals - vals[i]) > 2 * pincode.BAND
        return i, score[i], (float(score[far].max()) if far.any() else 0.0)

    # pass 1: past the tail, anything but a band colour; pass 2: past the tail, paper unless the ray from the camera through the
    # pin's top line meets a neighbouring pin (as placed by pass 1) on its way down to the board
    first = [decode(n, None)[0] for n in range(L)]
    v1 = vals[first]
    zs = np.linspace(0, p["pin_h"], 8)
    values, lanes = np.zeros(L), []
    for n in range(L):
        xc = (n + 0.5) * pitch
        P = np.stack([np.full_like(Ys, xc), Ys, np.full_like(Ys, p["pin_h"])], 1)
        covered = np.zeros(len(Ys), bool)
        for z in zs:
            Q = P + (P - C) * (p["pin_h"] - z) / (C[2] - p["pin_h"])
            for m in range(max(0, n - 3), min(L, n + 4)):
                if m == n:
                    continue
                tip = rest + v1[m]
                covered |= (np.abs(Q[:, 0] - (m + 0.5) * pitch) < p["pin_w"] / 2) & (Q[:, 1] < tip) & \
                           (Q[:, 1] > tip - p["pin_l"])
        i, best, second = decode(n, np.where(covered, 0, 4).astype(np.int8))
        v = float(vals[i])
        ok = best >= CODE_MIN_MATCH and best - second >= CODE_MIN_MARGIN
        values[n] = v
        seen = int(((s[i] <= s0) & (s[i] > s_last) & ~hidden).sum() / PX / pincode.BAND)
        lanes.append({"lane": n + 1, "x_mm": round((n + 0.5) * pitch, 3), "value": round(v, 2),
                      "match": round(float(best), 3), "next_best": round(second, 3), "bands_seen": seen,
                      "check": "ok" if ok else "WEAK"})

    out_dir = pathlib.Path(out_dir) if out_dir else photo.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / photo.stem
    cam = S["cam"]
    info = {"photo": str(photo), "board": B["name"], "markers": S["ids"], "marker_fit_rms_px": round(S["rms"], 2),
            "camera_mm": [round(float(c), 1) for c in cam["C"]], "camera_tilt_deg": round(float(cam["tilt"]), 1),
            "focal": cam["focal_how"], "px_per_mm": S["px_per_mm"], "code": sym, "band_mm": pincode.BAND,
            "value": "travel in mm from rest, from the colour bands behind the frame", "lanes": lanes}

    # check picture: per lane, what the photo shows (top) over what the value read predicts (bottom)
    pal = np.array([[30, 30, 30], [46, 16, 200], [208, 127, 47], [48, 194, 242], [235, 235, 235]], np.uint8)
    rows = []
    for n in range(L):
        i = int(np.argmin(np.abs(vals - values[n])))
        rows += [pal[lab[n]]] * 4 + [pal[exp[i]]] * 4 + [np.full((len(Ys), 3), 255, np.uint8)] * 2
    chk = np.stack(rows)
    chk = cv2.resize(chk, (chk.shape[1] * 2, chk.shape[0]), interpolation=cv2.INTER_NEAREST)
    if not write:
        info["_check"] = chk
        return info, values
    with open(f"{stem}{suffix}.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(lanes[0]))
        wr.writeheader()
        wr.writerows(lanes)
    pathlib.Path(f"{stem}{suffix}.json").write_text(json.dumps(info, indent=1))
    cv2.imwrite(f"{stem}{suffix}_check.png", chk)

    if not quiet:
        print(f"{photo.name}: {B['name']} coded pins, corner targets {S['ids']}, {S['px_per_mm']} px/mm, "
              f"camera {cam['C'][2]:.0f} mm up, {cam['tilt']:.1f} deg")
        print("lane  value  match  next  bands")
        for d in lanes:
            print(f"{d['lane']:4} {d['value']:6.2f}  {d['match']:.2f}  {d['next_best']:.2f}  {d['bands_seen']:4}"
                  f"{'   weak' if d['check'] != 'ok' else ''}")
        print(f"{sum(d['check'] != 'ok' for d in lanes)} of {L} lanes weak; wrote {stem.name}{suffix}.csv, .json, {suffix}_check.png")
    return info, values


# --------------------------------------------------------------------------- v3: read with no label
RULER_AGREE_MM = 0.5        # with a label in the photo too: code and grid readings further apart than this are flagged
RULER_CAM_PX = 1.0          # no label: after the camera is fitted to the pins too, the markers must still fit this well
RULER_CAM_RATIO = 2.5       # ... or within this many times their fit on their own


def camera_starts(cam, obj, ip, markers, ids, B):
    """Cameras to start the fit from: the markers' own solution, both of the plane's two solutions, and one
    straight overhead (turned as the marker row runs in the photo, as far off as the markers' size says)."""
    K = cam["K"]
    zt = obj[0][2]
    obj0 = (np.asarray(obj, np.float64) - [0, 0, zt]).astype(np.float32)
    ipf = np.asarray(ip, np.float32)
    out = [cam]

    def make(rv, tv, refine=True):
        if refine:
            rv, tv = cv2.solvePnPRefineLM(np.asarray(obj, np.float32), ipf, K, None, rv, tv)
        R, _ = cv2.Rodrigues(rv)
        c = dict(cam)
        c.update(rvec=rv, tvec=tv, C=(-R.T @ tv).ravel(), tilt=float(np.degrees(np.arccos(abs(R[2, 2])))))
        return c
    try:
        _, rvs, tvs, _ = cv2.solvePnPGeneric(obj0, ipf, K, None, flags=cv2.SOLVEPNP_IPPE)
        for rv, tv in zip(rvs, tvs):
            R, _ = cv2.Rodrigues(rv)
            out.append(make(rv, tv - R[:, 2:3] * zt))
    except cv2.error:
        pass
    # overhead: world X runs along the marker row's direction in the photo
    cen = {i: markers[i].mean(0) for i in ids}
    wc = {i: np.mean(B["bar_markers"][str(i)], 0) for i in ids}
    a_ids = sorted(ids, key=lambda i: wc[i][0])
    d = cen[a_ids[-1]] - cen[a_ids[0]]
    a = math.atan2(d[1], d[0])
    R = np.array([[math.cos(a), math.sin(a), 0], [math.sin(a), -math.cos(a), 0], [0, 0, -1.0]])
    side = np.mean([np.linalg.norm(markers[i][1] - markers[i][0]) for i in ids])
    D = K[0, 0] * B["bar_marker_size"] / side
    g = np.mean([wc[i] for i in ids], 0)
    C = np.array([g[0], g[1], zt + D])
    rv, _ = cv2.Rodrigues(R)
    tv = (-R @ C).reshape(3, 1)
    # where the markers' middle lands on the photo now, against where it is: slide the camera to match
    q = cv2.projectPoints(np.array([g]), rv, tv, K, None)[0].reshape(2)
    m = np.mean([cen[i] for i in ids], 0)
    shift = R.T @ np.array([*(m - q) * D / K[0, 0], 0])
    C = C - shift
    # not fitted to the markers alone: from overhead that fit runs off to one of the two tilted solutions; the fit
    # to the markers and the bands together starts from here instead
    out.append(make(rv, (-R @ C).reshape(3, 1), refine=False))
    # drop starts that came to the same camera
    keep = []
    for c in out:
        if all(np.linalg.norm(np.asarray(c["C"]) - np.asarray(k["C"])) > 5 for k in keep):
            keep.append(c)
    return keep


def bar_white(img, cam, B, n_bins=24):
    """The lock bar's white top as the colour reference (v3, no paper): its brightness along the bar, sampled on the
    marker strip's middle line between the markers. Returns f(x) -> BGR white at gauge X."""
    zt, yc = B["bar_top"], np.mean([c[1] for cs in B["bar_markers"].values() for c in cs])
    half = B["bar_marker_size"] / 2 + 1.0
    xs = np.arange(1.0, B["lanes"] * B["pitch"] - 1.0, 0.25)
    mx = [np.mean([c[0] for c in cs]) for cs in B["bar_markers"].values()]
    xs = xs[np.min(np.abs(xs[:, None] - np.array(mx)[None]), 1) > half]
    P = np.stack([xs, np.full_like(xs, yc), np.full_like(xs, zt)], 1)
    q, _ = cv2.projectPoints(P, cam["rvec"], cam["tvec"], cam["K"], None)
    q = q.reshape(-1, 2)
    smp = np.stack([cv2.remap(img[..., c].astype(np.float32), q[:, 0:1].astype(np.float32), q[:, 1:2].astype(np.float32),
                              cv2.INTER_LINEAR)[:, 0] for c in range(3)], 1) + 1
    edges = np.linspace(xs.min(), xs.max(), n_bins + 1)
    cx, cw = [], []
    for a, b in zip(edges, edges[1:]):
        m = (xs >= a) & (xs < b)
        if m.sum() >= 3:
            lum = smp[m].mean(1)
            top = smp[m][lum >= np.percentile(lum, 50)]
            cx.append((a + b) / 2)
            cw.append(np.median(top, 0))
    cx, cw = np.array(cx), np.array(cw)
    return lambda x: np.stack([np.interp(x, cx, cw[:, c]) for c in range(3)], -1)


def reversed_bar(B):
    """The board with its lock bar turned end for end: every marker corner turned half a turn about the frame's
    middle (corner order kept: each marker turns with the bar)."""
    xc, yc = B["lanes"] * B["pitch"] / 2, B["frame_box"]["y0"] / 2
    B = dict(B)
    B["bar_markers"] = {k: [[2 * xc - c[0], 2 * yc - c[1], c[2]] for c in cs] for k, cs in B["bar_markers"].items()}
    return B


def solve_camera_3d(obj, ip, shape, f35, planar_z=None):
    """Pinhole camera from 3D points (board mm) and their pixels. planar_z: every point lies at this height (the
    bar's markers alone), solved as a plane first."""
    h, w = shape[:2]
    c = np.array([w / 2, h / 2])
    diag = np.hypot(w, h)
    f, how = (f35 / 43.27 * diag, f"{f35:g} mm equivalent (EXIF or --focal35)") if f35 else \
             (26 / 43.27 * diag, "26 mm equivalent assumed (no EXIF)")
    K = np.array([[f, 0, c[0]], [0, f, c[1]], [0, 0, 1]])
    obj = np.asarray(obj, np.float64)
    ip = np.asarray(ip, np.float64)
    # first guess from one plane: the label's targets if there are any (they spread wider), else the bar's
    z0 = 0.0 if (np.abs(obj[:, 2]) < 1e-6).sum() >= 12 else obj[0, 2] if planar_z is None else planar_z
    sub = np.abs(obj[:, 2] - z0) < 1e-6
    ok, rv, tv = cv2.solvePnP((obj[sub] - [0, 0, z0]).astype(np.float32), ip[sub].astype(np.float32), K, None,
                              flags=cv2.SOLVEPNP_IPPE)
    R, _ = cv2.Rodrigues(rv)
    tv = tv - R[:, 2:3] * z0
    rv, tv = cv2.solvePnPRefineLM(obj.astype(np.float32), ip.astype(np.float32), K, None, rv, tv)
    R, _ = cv2.Rodrigues(rv)
    C = (-R.T @ tv).ravel()
    q, _ = cv2.projectPoints(obj, rv, tv, K, None)
    rms = float(np.sqrt(np.mean(np.sum((q.reshape(-1, 2) - ip) ** 2, 1))))
    tilt = np.degrees(np.arccos(abs(R[2, 2])))
    return {"K": K, "rvec": rv, "tvec": tv, "C": C, "tilt": tilt, "focal_px": f, "focal_how": how}, rms


def band_spots(img, cam, B, vals, white):
    """Where each visible inlay band of each pin is in the photo: [(lane, band middle s, u, v)]. A band is looked
    for in a window round where the current camera and values put it (its own length plus 1.2 mm each way: the
    next band of the same colour is at least 1.5 mm further), and kept only if about the right number of pixels
    has its colour (a band the frame or a neighbour half hides would pull the spot off its middle)."""
    p, pitch, rest = B["pin"], B["pitch"], B["rest"]
    y0 = B["frame_box"]["y0"]
    C = np.asarray(cam["C"], float)
    bl = pincode.bands(rest, -y0, p["pin_l"], p["pin_h"], p["flat"])
    zt = p["pin_h"]
    proj = lambda P: cv2.projectPoints(np.asarray(P, np.float64), cam["rvec"], cam["tvec"], cam["K"], None)[0].reshape(-1, 2)

    def hidden(Y):              # the ray from the pin top up to the camera enters the frame (camera in front of it)
        if C[1] <= y0:
            return False
        return zt + (y0 - Y) / (C[1] - Y) * (C[2] - zt) < B["frame_box"]["z1"] + 0.5
    out = []
    h, w = img.shape[:2]
    for n in range(B["lanes"]):
        xc = (n + 0.5) * pitch
        t = rest + vals[n]
        wn = white(np.array([xc]))[0]
        for sf, sb, c in bl:
            if c == "K":
                continue
            yf, yb = t + sf, t + sb
            if yf > y0 - 0.5 or hidden(yf + 1.0) or yb < t - p["pin_l"] + p["pin_h"]:
                continue
            win = proj([(xc - 1.3, yb - 1.2, zt), (xc + 1.3, yb - 1.2, zt), (xc + 1.3, yf + 1.2, zt), (xc - 1.3, yf + 1.2, zt)])
            top = proj([(xc - p["pin_w"] / 2, yb, zt), (xc + p["pin_w"] / 2, yb, zt), (xc + p["pin_w"] / 2, yf, zt),
                        (xc - p["pin_w"] / 2, yf, zt)])
            d1, d2 = top[2] - top[0], top[3] - top[1]
            a = 0.5 * abs(d1[0] * d2[1] - d1[1] * d2[0])
            u0, v0 = np.floor(win.min(0)).astype(int)
            u1, v1 = np.ceil(win.max(0)).astype(int) + 1
            if u0 < 0 or v0 < 0 or u1 > w or v1 > h or a < 4:
                continue
            m = np.zeros((v1 - v0, u1 - u0), np.uint8)
            cv2.fillConvexPoly(m, np.round(win - [u0, v0]).astype(np.int32), 1)
            r = (img[v0:v1, u0:u1].astype(np.float32) + 1) / wn
            sel = (label_colours(r) == "KRBY".index(c)) & (m > 0)
            cnt = int(sel.sum())
            if not 0.7 * a <= cnt <= 2.0 * a:
                continue
            vv, uu = np.nonzero(sel)
            out.append((n, (sf + sb) / 2, u0 + uu.mean(), v0 + vv.mean()))
    return out


def refine_camera(cam, B, vals, spots, obj, ip, free_f=False, iters=10):
    """Camera and pins together: the markers' corners, and the band spots on every pin, each a known distance
    along its pin. Unknowns: the camera (6, and its focal length if free_f: a photo with no EXIF), and per lane the
    pin's value and a small sideways offset (a band's colour shows on the pin's near side too, which moves its spot
    sideways, not along the pin; held near 0, so the lanes' known spacing still counts). The pins run in one known
    direction 11.5 mm below the markers, so the spots fix the camera's tilt along them, which the bar's narrow
    strip of markers leaves loose, and its distance (hence the focal length). Returns (camera, rms px markers,
    rms px spots)."""
    L, pitch, rest, zt = B["lanes"], B["pitch"], B["rest"], B["pin"]["pin_h"]
    obj, ip = np.asarray(obj, np.float64), np.asarray(ip, np.float64)
    ln = np.array([o[0] for o in spots], int)
    sc = np.array([o[1] for o in spots])
    uv = np.array([o[2:] for o in spots])
    vals = np.asarray(vals, float)
    K0 = cam["K"]
    DX_W = 3.0                                     # px of residual per mm of sideways offset
    x = np.concatenate([np.ravel(cam["rvec"]), np.ravel(cam["tvec"]), [0.0], np.zeros(2 * L)])
    npose = 7

    def Kof(x):
        K = K0.copy()
        K[0, 0] = K[1, 1] = K0[0, 0] * (1 + x[6])
        return K

    def resid(x):
        rv, tv, dv, dx = x[:3], x[3:6], x[npose:npose + L], x[npose + L:]
        K = Kof(x)
        P = np.stack([(ln + 0.5) * pitch + dx[ln], rest + vals[ln] + dv[ln] + sc, np.full(len(ln), zt)], 1)
        q1 = cv2.projectPoints(obj, rv, tv, K, None)[0].reshape(-1, 2) - ip
        q2 = cv2.projectPoints(P, rv, tv, K, None)[0].reshape(-1, 2) - uv
        return np.concatenate([q1.ravel(), q2.ravel(), DX_W * dx])

    pose_cols = list(range(6)) + ([6] if free_f else [])
    nm = len(obj) * 2
    lam = 1e-3
    r = resid(x)
    for _ in range(iters):
        J = np.zeros((len(r), len(x)))
        for k in pose_cols:
            d = np.zeros_like(x); d[k] = 1e-6
            J[:, k] = (resid(x + d) - r) / 1e-6
        for off in (npose, npose + L):             # per-lane columns: each spot depends on its own lane only
            d = np.zeros_like(x); d[off:off + L] = 1e-4
            dr = (resid(x + d) - r) / 1e-4
            for i, n in enumerate(ln):
                J[nm + 2 * i:nm + 2 * i + 2, off + n] = dr[nm + 2 * i:nm + 2 * i + 2]
        J[nm + 2 * len(ln):, npose + L:] = DX_W * np.eye(L)
        A = J.T @ J + np.diag(np.full(len(x), 1e-6))   # lanes with no spots, and a fixed focal: still solvable
        g = J.T @ r
        if not free_f:
            A[6, :] = A[:, 6] = 0
            A[6, 6] = 1
            g[6] = 0
        while True:
            step = np.linalg.solve(A + lam * np.diag(np.diag(A)), -g)
            r2 = resid(x + step)
            if r2 @ r2 < r @ r:
                x, r, lam = x + step, r2, lam / 3
                break
            lam *= 10
            if lam > 1e6:
                step = np.zeros_like(x)
                break
        if np.abs(step[:7]).max() < 1e-8:
            break
    rv, tv = x[:3].reshape(3, 1), x[3:6].reshape(3, 1)
    R, _ = cv2.Rodrigues(rv)
    out = dict(cam)
    out.update(rvec=rv, tvec=tv, C=(-R.T @ tv).ravel(), tilt=float(np.degrees(np.arccos(abs(R[2, 2])))), K=Kof(x))
    if free_f:
        f = Kof(x)[0, 0]
        diag = 2 * np.hypot(K0[0, 2], K0[1, 2])
        out["focal_px"] = f
        out["focal_how"] = f"{f / diag * 43.27:.0f} mm equivalent, estimated from the markers and the pins (no EXIF)"
    q = r[:nm].reshape(-1, 2)
    qs = r[nm:nm + 2 * len(ln)].reshape(-1, 2)
    return out, float(np.sqrt(np.mean(np.sum(q ** 2, 1)))), float(np.sqrt(np.mean(np.sum(qs ** 2, 1))))


def read_ruler(photo, focal35=None, out_dir=None, quiet=False):
    """v3 gauge: read the coded pins with no label, locating the gauge by the markers in its lock bar and taking
    its white top as the colour reference. If the v3 label is in the photo too, its targets join the bar's in
    the camera solve, and the grid reader reads the same pins from their outlines as a check."""
    img, f35 = load_photo(photo)
    f35 = focal35 or f35
    markers = find_markers(img)
    best = None
    for path in sorted(PAPER.glob("*_board.json")):
        B = json.loads(path.read_text())
        if "bar_markers" not in B:
            continue
        nb = [i for i in sorted(markers) if str(i) in B["bar_markers"]]
        if best is None or len(nb) > len(best[2]):
            best = (path, B, nb)
    if best is None or len(best[2]) < 2:
        sys.exit(f"found targets {sorted(markers)}: need at least 2 of the lock bar's (ids 10-15 on a G8-64, 16-18 on a G2-16)")
    bpath, B0, bar_ids = best
    paper_ids = [i for i in sorted(markers) if str(i) in B0["marker_corners"]]
    paper = len(paper_ids) >= 3
    ids = bar_ids + paper_ids

    def attempt(B):
        """Read with the lock bar as B has it. Returns (B, camera, marker fit, info, values)."""
        obj = [c for i in bar_ids for c in B["bar_markers"][str(i)]]
        ip = [p for i in bar_ids for p in markers[i]]
        if paper:
            obj += [c + [0.0] for i in paper_ids for c in B["marker_corners"][str(i)]]
            ip += [p for i in paper_ids for p in markers[i]]
        cam, rms = solve_camera_3d(obj, ip, img.shape, f35, planar_z=None if paper else B["bar_top"])

        def view(cam):
            R, _ = cv2.Rodrigues(cam["rvec"])
            H0 = cam["K"] @ np.column_stack([R[:, 0], R[:, 1], np.ravel(cam["tvec"])])
            S = rectify(img, B, H0 / H0[2, 2], cam, rms, ids)
            if paper:
                return S, None, None                   # the label's paper is the white
            wf = bar_white(img, cam, B)
            xs = S["xa"] + (np.arange(S["rect"].shape[1]) + 0.5) / PX
            return S, (S["rect"].astype(np.float32) + 1) / wf(xs)[None, :, :], wf

        if paper:
            S, r, wf = view(cam)
            info, vals = read_code(photo, out_dir=out_dir, quiet=True, S=S, r=r, open_bg=False, write=False)
        else:
            def solve(cam):
                """Read, then fit the camera to the markers and the bands together, and read again: the bar's markers
                alone leave its tilt along the pins loose. With no EXIF the focal length is fitted too, until it
                settles (it starts from a guess of 26 mm)."""
                S, r, wf = view(cam)
                info, vals = read_code(photo, out_dir=out_dir, quiet=True, S=S, r=r, open_bg=True, write=False)
                refined = None
                for rnd in range(8 if not f35 else 2):
                    spots = band_spots(img, cam, B, vals, wf)
                    if len(spots) < 40:
                        break
                    f_was = cam["K"][0, 0]
                    cam, rms_m, rms_s = refine_camera(cam, B, vals, spots, obj, ip, free_f=not f35, iters=30)
                    refined = (len(spots), rms_m, rms_s)
                    S, r, wf = view(cam)
                    info, vals = read_code(photo, out_dir=out_dir, quiet=True, S=S, r=r, open_bg=True, write=False)
                    if rnd >= 1 and abs(cam["K"][0, 0] / f_was - 1) < 0.003:
                        break
                return cam, info, vals, refined

            # A short strip of markers seen nearly square on fits more than one camera: tilted a few degrees one way or
            # the other and moved sideways (on a G2-16 from half a metre, 13 deg and a lane's width off at the pins).
            # Each start is solved through; the one whose markers then fit best is kept. A wrong start ends with the
            # bands of the next lane fitted, which the markers' corners only allow with a worse fit.
            tries = []
            for c0 in camera_starts(cam, obj, ip, markers, bar_ids, B):
                res = solve(c0)
                tries.append(res)
            tries.sort(key=lambda t: (t[3][1] if t[3] else 1e9, t[3][2] if t[3] else 1e9))
            cam, info, vals, refined = tries[0]
            if refined:
                info["camera_refined_by"] = (f"{refined[0]} band spots on the pins (markers {refined[1]:.2f} px, spots "
                                             f"{refined[2]:.2f} px rms; best of {len(tries)} starts)")
                # the markers fitted much worse than on their own: the camera is in doubt, so is every lane
                if refined[1] > max(RULER_CAM_PX, RULER_CAM_RATIO * rms):
                    info["camera_in_doubt"] = True
                    for d in info["lanes"]:
                        d["check"] = "CAMERA"
            else:
                info["camera_in_doubt"] = True
                for d in info["lanes"]:
                    d["check"] = "CAMERA"
        return B, cam, rms, info, vals

    # The lock bar fits the frame either way round (its outline, tongue and bolt holes are symmetric), and its
    # markers then say the pins run the other way. Both are read; with the label in the photo too its targets
    # settle it (the wrong way round fits them badly), else the way whose camera holds and whose colour bands match
    # best, summed over the lanes (a half-filled gauge has many empty lanes, which says nothing either way).
    tries = [attempt(B0), attempt(reversed_bar(B0))]
    if paper:
        pick = min(tries, key=lambda t: t[2])
    else:
        pick = max(tries, key=lambda t: (not t[3].get("camera_in_doubt"), sum(d["match"] for d in t[3]["lanes"])))
    B, cam, rms, info, vals = pick
    info["bar_reversed"] = pick is tries[1]
    info["located_by"] = "lock bar markers" + (" and the label's targets" if paper else " only (no label)")
    info["colour_reference"] = "the label's paper" if paper else "the lock bar's top"
    grid = None
    if paper:
        g_info, tip, tail = read(photo, bpath, focal35, out_dir, quiet=True)
        grid = (tip + tail) / 2
        for d, gv, gd in zip(info["lanes"], grid, g_info["lanes"]):
            d["grid"] = round(float(gv), 2)
            d["grid_check"] = gd["check"]
            d["agree"] = bool(abs(d["value"] - gv) <= RULER_AGREE_MM)
            if not d["agree"]:
                d["check"] = "DISAGREE"
    out_dir = pathlib.Path(out_dir) if out_dir else photo.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / photo.stem
    cv2.imwrite(f"{stem}_ruler_check.png", info.pop("_check"))
    pathlib.Path(f"{stem}_ruler.json").write_text(json.dumps(info, indent=1))
    with open(f"{stem}_ruler.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(info["lanes"][0]))
        wr.writeheader()
        wr.writerows(info["lanes"])
    if not quiet:
        print(f"{photo.name}: {B['name']}, located by {info['located_by']} (fit {rms:.2f} px), {info['px_per_mm']} px/mm, "
              f"camera {cam['C'][2]:.0f} mm up, {cam['tilt']:.1f} deg; colours against {info['colour_reference']}")
        print("lane  value  match  bands" + ("   grid" if paper else ""))
        for d in info["lanes"]:
            print(f"{d['lane']:4} {d['value']:6.2f}  {d['match']:.2f}  {d['bands_seen']:4}" +
                  (f"  {d['grid']:6.2f}" if paper else "") + ("" if d["check"] == "ok" else f"   {d['check'].lower()}"))
        if info["bar_reversed"]:
            print(f"the lock bar is on the other way round (its scale's 0 is at lane {B['lanes']}); read that way")
        nflag = sum(d["check"] != "ok" for d in info["lanes"])
        print(f"{nflag} of {B['lanes']} lanes flagged; wrote {stem.name}_ruler.csv, .json, _ruler_check.png")
    return info, vals, grid


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=pathlib.Path)
    ap.add_argument("--board", type=pathlib.Path, help="a *_board.json (default: try all in print/paper)")
    ap.add_argument("--focal35", type=float, help="lens focal length, 35 mm equivalent (default: from EXIF)")
    ap.add_argument("--out", help="folder for the outputs (default: beside the photo)")
    ap.add_argument("--coded", action="store_true", help="coded pins: read the colour bands behind the frame")
    ap.add_argument("--ruler", action="store_true", help="v3 gauge: no label needed (targets in the lock bar)")
    a = ap.parse_args()
    if a.ruler:
        read_ruler(a.photo, a.focal35, a.out)
    else:
        (read_code if a.coded else read)(a.photo, a.board, a.focal35, a.out)
