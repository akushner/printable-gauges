#!/usr/bin/env python3
"""Blind read test: render pins at phone-photo resolution, read them by eye, score.

  python3 read_test.py make          -> writes test SVGs, truth hidden in truth.json
  python3 read_test.py score code "WUR KWR ..."   (codes, bottom->top, one per pin)
  python3 read_test.py score grid "12 13.5 ..."   (values, one per lane)

Code scheme: the other tool's 4-colour De Bruijn B(4,3) bands, 1 mm per band,
1.4 mm pins at 1.56 mm pitch, read through a 3 mm window.
Grid scheme: G8-64 tails (2.0 mm pins, 3.175 pitch) on the reader-board grid.
Both rendered at 20 px/mm (an 8 in gauge filling a 4000 px wide photo), with a
slight blur. That is a best case; a real photo adds glare, tilt and colour cast.
"""
import json, math, random, sys, pathlib

HERE = pathlib.Path(__file__).parent.parent / "docs" / "research" / "read-test"
TRUTH = HERE / "truth.json"
PX = 20  # px per mm
COL = {"W": "#efefea", "K": "#161616", "R": "#c62828", "U": "#1559c0"}

def de_bruijn(k, n):
    a, seq = [0] * k * n, []
    def db(t, p):
        if t > n:
            if n % p == 0: seq.extend(a[1:p + 1])
        else:
            a[t] = a[t - p]; db(t + 1, p)
            for j in range(a[t - p] + 1, k):
                a[t] = j; db(t + 1, t)
    db(1, 1)
    return seq

SYM = "WKRU"
SEQ = [SYM[i] for i in de_bruijn(4, 3)]          # 64 symbols
CODE = {"".join(SEQ[v:v + 3]): v for v in range(62)}  # bottom->top, value v mm

def svg_wrap(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w * PX:.0f}" '
            f'height="{h * PX:.0f}"><defs><filter id="b"><feGaussianBlur stdDeviation="0.12"/></filter></defs>'
            f'<rect width="{w}" height="{h}" fill="#d8d4cc"/><g filter="url(#b)">{body}</g></svg>')

def make():
    rng = random.Random()
    seed = rng.randrange(10**9); rng = random.Random(seed)
    # smooth random profile
    def prof(n, lo, hi):
        ph = [rng.uniform(0, 6.3) for _ in range(3)]
        return [round(lo + (hi - lo) * (0.5 + 0.25 * math.sin(i / 3.1 + ph[0]) + 0.15 * math.sin(i / 1.7 + ph[1])
                                        + 0.1 * math.sin(i / 0.9 + ph[2])), 1) for i in range(n)]
    # --- code test: 24 pins
    n, pitch, pw = 24, 1.56, 1.4
    vals = prof(n, 3, 55)
    W, H = n * pitch + 8, 40.0
    win_y = 22.0            # window bottom edge (frame coords); window is 3 mm tall
    body = []
    for i, v in enumerate(vals):
        x = 4 + i * pitch
        # band b occupies pin-local [b, b+1); pin shifted so band v sits at the window bottom
        for b in range(64):
            y_top = win_y - (b + 1 - v)      # svg y grows downward
            if y_top > H or y_top + 1 < 0: continue
            body.append(f'<rect x="{x:.3f}" y="{y_top:.3f}" width="{pw}" height="1" fill="{COL[SEQ[b]]}"/>')
    # frame with a 3 mm read window
    body.append(f'<path d="M0,{win_y - 9} H{W} V{win_y + 9} H0 Z M3,{win_y - 3} V{win_y} H{W - 3} V{win_y - 3} Z" '
                f'fill="#9b968c" fill-rule="evenodd"/>')
    body.append(f'<rect x="3" y="{win_y - 3}" width="{W - 6}" height="3" fill="none" stroke="#c00" stroke-width="0.15"/>')
    for i in range(0, n, 5):
        body.append(f'<text x="{4 + i * pitch + pw / 2:.2f}" y="{win_y + 4}" font-size="1.6" text-anchor="middle" '
                    f'font-family="Helvetica">{i + 1}</text>')
    (HERE / "test_code.svg").write_text(svg_wrap(W, H, "".join(body)))
    code_truth = vals

    # --- grid test: 22 lanes of the G8-64 board, tails over the grid
    n2, pitch2, pw2 = 22, 3.175, 2.0
    vals2 = prof(n2, 3, 57)
    W2, H2 = n2 * pitch2 + 14, 78.0
    t0 = 70.0                 # tail end y for extension 0
    body = []
    for d in range(0, 60, 10):
        body.append(f'<rect x="8" y="{t0 - d - 10}" width="{n2 * pitch2}" height="10" '
                    f'fill="{"#eef4fb" if (d // 10) % 2 == 0 else "#fbfaf6"}"/>')
    for p in range(61):
        y = t0 - p
        sw, c = (0.10, "#9fc3e8") if p % 5 else ((0.35, "#2f6db5") if p % 10 == 0 else (0.2, "#5d93cf"))
        body.append(f'<line x1="8" y1="{y}" x2="{8 + n2 * pitch2}" y2="{y}" stroke="{c}" stroke-width="{sw}"/>')
        if p % 5 == 0:
            body.append(f'<text x="7.2" y="{y + 0.9}" font-size="{2.8 if p % 10 == 0 else 2.0}" text-anchor="end" '
                        f'fill="#1d4f8c" font-family="Helvetica" font-weight="{700 if p % 10 == 0 else 400}">{p}</text>')
    for i, v in enumerate(vals2):
        x = 8 + (i + 0.5) * pitch2 - pw2 / 2
        c = "#c8102e" if i % 8 == 0 else "#1f5fbf" if i % 8 == 4 else "#1b1b1b"
        body.append(f'<rect x="{x:.3f}" y="0" width="{pw2}" height="{t0 - v:.3f}" fill="{c}"/>')
    for i in range(n2):
        if i % 2 == 0 or i % 8 == 7:
            body.append(f'<text x="{8 + (i + 0.5) * pitch2:.2f}" y="{t0 + 3.5}" font-size="1.7" text-anchor="middle" '
                        f'font-family="Helvetica">{i + 1}</text>')
    (HERE / "test_grid.svg").write_text(svg_wrap(W2, H2, "".join(body)))
    TRUTH.write_text(json.dumps({"seed": seed, "code": code_truth, "grid": vals2}))
    print("wrote test_code.svg, test_grid.svg (truth hidden)")

def score(kind, s):
    t = json.loads(TRUTH.read_text())[kind]
    toks = s.split()
    assert len(toks) == len(t), f"{len(toks)} reads for {len(t)} pins"
    worst, bad = 0, 0
    for i, (tok, tv) in enumerate(zip(toks, t)):
        if kind == "code":
            v = CODE.get(tok)
            if v is None:
                print(f"pin {i + 1:2}: {tok} is not a valid code (truth {tv})"); bad += 1; continue
            err = v - tv   # first mostly-visible band b means truth in (b-0.5, b+0.5]
        else:
            err = float(tok) - tv
        worst = max(worst, abs(err))
        flag = "  <-- over 1 mm" if abs(err) > 1 else ""
        bad += abs(err) > 1
        print(f"pin {i + 1:2}: read {tok:>5}  truth {tv:5.1f}  err {err:+5.1f}{flag}")
    print(f"{kind}: {len(t) - bad}/{len(t)} within 1 mm, worst {worst:.1f} mm")

if __name__ == "__main__":
    if sys.argv[1] == "make": make()
    else: score(sys.argv[2], sys.argv[3])
