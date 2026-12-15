#!/opt/homebrew/bin/python3
"""Do the label's corner targets work? Distort a render of g8-64_label.svg like a phone photo
(tilt, rotation, blur, uneven light, noise, JPEG), find the four ArUco markers, fit the board
from their 16 corners, and measure where grid points land against the truth.

  /opt/homebrew/bin/python3 aruco_test.py label.png [board.json]   (label.png: the label SVG rendered at 4x;
                                                                    board.json defaults to print/paper/g8-64_board.json)
"""
import json, sys, pathlib
import numpy as np, cv2

HERE = pathlib.Path(__file__).parent
B = json.loads(pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else HERE.parent / "print" / "paper" / "g8-64_board.json").read_text())
img = cv2.imread(sys.argv[1])
PAGE_W, PAGE_H = 279.4, 215.9
ppm = img.shape[1] / PAGE_W
ox = (PAGE_W - (B["board"]["x1"] - B["board"]["x0"])) / 2
oy = (PAGE_H - (B["board"]["y1"] - B["board"]["y0"])) / 2

def board_to_src(pts):          # board mm (CAD X, Y) -> rendered label px
    pts = np.asarray(pts, float)
    return np.stack([(ox + pts[:, 0] - B["board"]["x0"]) * ppm, (oy + B["board"]["y1"] - pts[:, 1]) * ppm], 1)

# test points: the grid where pins are read (tip and tail zones), every half inch by every 5 mm
xs = np.arange(0, B["lanes"] * B["pitch"] + 0.1, 12.7)
vals = range(0, int(B["travel"]) + 1, 5)
test = np.array([[x, y] for x in xs for y in [B["rest"] + v for v in vals] + [B["tail_offset"] + v for v in vals]])

d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
det = cv2.aruco.ArucoDetector(d, cv2.aruco.DetectorParameters())
rng = np.random.default_rng(1)
h0, w0 = img.shape[:2]
src_quad = np.float32([[0, 0], [w0, 0], [w0, h0], [0, h0]])

def scenario(name, quad, out_w, out_h, blur=1.2, noise=4, jpeg=80, light=0.35):
    H = cv2.getPerspectiveTransform(src_quad, np.float32(quad))
    ph = cv2.warpPerspective(img, H, (out_w, out_h), flags=cv2.INTER_AREA, borderValue=(90, 90, 90))
    yy, xx = np.mgrid[0:out_h, 0:out_w]
    shade = 1 - light * (xx / out_w * 0.7 + yy / out_h * 0.3)          # light falling off across the board
    ph = np.clip(ph * shade[..., None] + rng.normal(0, noise, ph.shape), 0, 255).astype(np.uint8)
    ph = cv2.GaussianBlur(ph, (0, 0), blur)
    ph = cv2.imdecode(cv2.imencode(".jpg", ph, [cv2.IMWRITE_JPEG_QUALITY, jpeg])[1], 1)
    corners, ids, _ = det.detectMarkers(cv2.cvtColor(ph, cv2.COLOR_BGR2GRAY))
    found = sorted(int(i) for i in ids.ravel()) if ids is not None else []
    if len(found) < 4:
        print(f"{name:34} markers {found}: NOT ALL FOUND"); return ph, False
    sub = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.01)
    g = cv2.cvtColor(ph, cv2.COLOR_BGR2GRAY)
    img_pts, board_pts = [], []
    for c, i in zip(corners, ids.ravel()):
        c = cv2.cornerSubPix(g, c.reshape(-1, 1, 2).astype(np.float32), (5, 5), (-1, -1), sub).reshape(4, 2)
        img_pts += c.tolist(); board_pts += B["marker_corners"][str(int(i))]
    He, _ = cv2.findHomography(np.float32(board_pts), np.float32(img_pts))
    truth_px = cv2.perspectiveTransform(board_to_src(test).reshape(-1, 1, 2).astype(np.float32), H)
    est = cv2.perspectiveTransform(truth_px, np.linalg.inv(He)).reshape(-1, 2)
    err = np.linalg.norm(est - test, axis=1)
    scale = np.linalg.norm(cv2.perspectiveTransform(np.float32([[[0, 0]], [[100, 0]]]), He)[1] -
                           cv2.perspectiveTransform(np.float32([[[0, 0]], [[100, 0]]]), He)[0]) / 100
    print(f"{name:34} markers {found}  {scale:4.1f} px/mm  grid error mean {err.mean():.2f} max {err.max():.2f} mm")
    return ph, err.max() < 0.5

W, Hh = 4000, 3000        # 12 MP photo
def quad(cx, cy, sx, sy, rot=0.0, keystone=0.0, skew=0.0):
    pts = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], float) * [sx / 2, sy / 2]
    pts[:2, 0] *= 1 - keystone; pts[:, 0] += pts[:, 1] * skew           # far edge shorter (tilted phone)
    c, s = np.cos(rot), np.sin(rot)
    return pts @ np.array([[c, s], [-s, c]]) + [cx, cy]
ok = []
r = [("straight down, fills the frame", quad(2000, 1500, 3700, 2860), W, Hh),
     ("tilted 15 deg (keystone)", quad(2000, 1500, 3500, 2500, keystone=0.12), W, Hh),
     ("tilted 30 deg + rotated 8 deg", quad(2000, 1500, 3200, 2100, rot=0.14, keystone=0.25), W, Hh),
     ("upside down", quad(2000, 1500, 3500, 2700, rot=np.pi), W, Hh),
     ("small in frame (5 px/mm)", quad(2000, 1500, 1400, 1080, rot=-0.1, keystone=0.08), W, Hh),
     ("small, tilted, dim (4 px/mm)", quad(2000, 1500, 1150, 820, rot=0.3, keystone=0.2, skew=0.05), W, Hh)]
for k, (n, q, w, h) in enumerate(r):
    ph, good = scenario(n, q, w, h, light=0.5 if "dim" in n else 0.35)
    ok.append(good)
    if k == 2:
        cv2.imwrite(str(pathlib.Path(sys.argv[1]).with_name("aruco_tilted.jpg")), ph)
print("all within 0.5 mm" if all(ok) else "SOME FAILED")
