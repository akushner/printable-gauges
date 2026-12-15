"""The colour code along the top of a coded pin's spine: one place for the generator, the renderer and the reader.

Coded pins are black, with red, blue and yellow inlays set band_d deep into the top face behind the frame, in
bands BAND long. Bare black is the fourth symbol, so four filaments print it (one AMS). No band has the same
colour as the next, and every run of WINDOW bands occurs only once along the pin, so any WINDOW bands seen
behind the frame say how far the pin is out; the band edges then give the fraction of a band.

Pin-local coordinate s: mm along the pin from its tip point, negative going back (s = Y - tip Y).
The first band starts where the frame's back edge is when the pin is at rest (s = -(rest + frame_d)), and the
bands run back to where the tail chisel starts (s = -(pin_l - pin_h + flat)).
"""
import math

BAND = 1.5           # band length along the pin, mm
DEPTH = 1.0          # inlay depth into the top face, mm
WINDOW = 4           # bands that identify a position on their own (6 mm)
SYMBOLS = "KRBY"     # K = bare black pin, then the three inlay colours
NAMES = {"K": "black (bare pin)", "R": "red", "B": "blue", "Y": "yellow"}
HEX = {"K": "#1d1d1d", "R": "#c8102e", "B": "#2f7fd0", "Y": "#f2c230"}


def sequence(length, k=len(SYMBOLS), n=WINDOW):
    """Symbol indices: no two neighbours alike, every n-long window unique (depth-first, deterministic)."""
    seq = list(range(min(n, k)))
    seen = {tuple(seq)} if len(seq) == n else set()

    def dfs(s):
        if len(s) >= length:
            return s[:length]
        for c in range(k):
            if c == s[-1]:
                continue
            w = tuple(s[-n + 1:] + [c])
            if w in seen:
                continue
            seen.add(w)
            r = dfs(s + [c])
            if r:
                return r
            seen.discard(w)
        return None

    out = dfs(seq)
    if out is None:
        raise ValueError(f"no code of {length} bands with {k} symbols and unique {n}-windows")
    return out


def layout(rest, frame_d, pin_l, pin_h, flat):
    """(s_start, n_bands, symbols): bands run from s_start backwards, BAND each."""
    s0 = -(rest + frame_d)
    s1 = -(pin_l - pin_h + flat)
    nb = int(math.floor((s0 - s1) / BAND + 1e-9))
    return s0, nb, "".join(SYMBOLS[i] for i in sequence(nb))


def layout_from_board(B):
    p = B["pin"]
    return layout(B["rest"], -B["frame_box"]["y0"], p["pin_l"], p["pin_h"], p["flat"])


def bands(rest, frame_d, pin_l, pin_h, flat):
    """[(s_front, s_back, symbol)] for every band, s_front > s_back."""
    s0, nb, sym = layout(rest, frame_d, pin_l, pin_h, flat)
    return [(s0 - i * BAND, s0 - (i + 1) * BAND, sym[i]) for i in range(nb)]


# --------------------------------------------------------------------------- v3: markers inlaid in the lock bar
# The v3 gauge carries its own corner targets: black ArUco markers (DICT_4X4_50) inlaid INLAY_D deep in the lock
# bar's white top, in the strip between the inch and cm number rows. Ids 10+ so they never clash with a paper
# label's 0-3 (4-7 on a v3 label). A G8-64's bar has ids 10-15, a G2-16's 16-18, so the markers in a photo say
# which gauge it is. Bits: the inner 4 x 4 cells row by row from the marker's +Y edge, 1 = white (as cv2 draws them).
BAR_IDS = {10: "1111100110010001", 11: "0001000110100111", 12: "0000111010110111",
           13: "0010101000001111", 14: "0010010010110001", 15: "0010011000111110",
           16: "0100011001100101", 17: "0110011000000000", 18: "0110110001011110"}


def bar_ids(lanes, count):
    """The marker ids on a gauge's lock bar, left to right."""
    return ([10, 11, 12, 13, 14, 15] if lanes >= 64 else [16, 17, 18])[:count]
BAR_MARK = 7.2       # marker side, mm: 6 cells of 1.2 mm (3 nozzle widths), border included
BAR_INLAY_D = 0.6    # inlay depth, mm: the bar prints top down, so these are its first three layers


def bar_marker_cells(mid, x0, ytop):
    """Black cells of marker mid as (x0, y0, x1, y1) rectangles, the marker's top-left corner at (x0, ytop)
    (top = +Y). Runs of black along a row are merged."""
    c = BAR_MARK / 6
    grid = [[0] * 6 for _ in range(6)]
    for k, b in enumerate(BAR_IDS[mid]):
        r, q = divmod(k, 4)
        grid[r + 1][q + 1] = int(b)
    out = []
    for r in range(6):
        q = 0
        while q < 6:
            if grid[r][q]:
                q += 1
                continue
            e = q
            while e + 1 < 6 and not grid[r][e + 1]:
                e += 1
            out.append((x0 + q * c, ytop - (r + 1) * c, x0 + (e + 1) * c, ytop - r * c))
            q = e + 1
    return out
