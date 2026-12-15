#!/usr/bin/env python3
"""Write the plate manifests for the plate tool (scripts/plates.py), then run it:

  python3 plates_manifests.py          writes scripts/build/plates/*.json and makes print/<name>-A1.3mf for each

Needs Bambu Studio. scripts/plates.py is a copy of printable-steam-engines' plate tool, kept the same as
that one (see the README, "Shared with printable-steam-engines").

One filament per plate on the A1; the AMS holds the four colours and picks each plate's spool.
Three projects, in printing order, because each step's fit results feed the next:
  g8-64-coupons   fit coupon (frame grey), scale coupon + 3 pins (black)
  g2-16           the 2-inch test gauge, with its board
  g2-16-reprint   the parts that changed for the keeper rod and fins (frame, board, pins): the lock bar is the same
  g8-64           the full gauge, with its board
  g8-64-ams       the same, with the spools in the user's AMS (white, gold silk, red silk, blue PLA+)
Regenerate the STLs first (generate.py, generate.py --lanes 16) after setting slot_w, neck_sq and tick_w.
"""
import json, os, pathlib, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLATES = ROOT / "scripts" / "plates.py"
MANIFESTS = ROOT / "scripts" / "build" / "plates"
FIL = [
    {"name": "Black", "colour": "#1d1d1d", "type": "PLA"},
    {"name": "Light grey", "colour": "#cfcac0", "type": "PLA"},
    {"name": "Red", "colour": "#c8102e", "type": "PLA"},
    {"name": "Blue", "colour": "#1f5fbf", "type": "PLA"},
]
# the user's AMS on 2026-12-14, in slot order 1-4, with the presets the spools are loaded as
AMS = [
    {"name": "Gold silk", "colour": "#e8c34a", "type": "PLA", "preset": "Generic PLA Silk @BBL A1"},
    {"name": "Red silk", "colour": "#e05a64", "type": "PLA", "preset": "Generic PLA Silk @BBL A1"},
    {"name": "Blue PLA+", "colour": "#2f7fd0", "type": "PLA", "preset": "eSUN PLA+ @BBL A1"},
    {"name": "White", "colour": "#e6e6e6", "type": "PLA", "preset": "Bambu PLA Basic @BBL A1"},
]
DEFAULTS = {"wall_loops": "3", "sparse_infill_density": "15%", "brim_type": "no_brim"}
PIN = {"sparse_infill_density": "100%"}                      # 1.8 mm thick: solid anyway, say so
BAR = {"wall_loops": "4", "sparse_infill_density": "40%"}     # a beam: stiffness matters
BOARD = {"sparse_infill_density": "10%"}

def part(name, title, stl, fil, settings=None, count=1, plate=None):
    return {"name": name, "title": title, "stl": f"../../../stl/{stl}", "filament": fil, "settings": settings or {},
            "plate": plate, "optional": False, "count": count}

def pins(prefix, black, red, blue, spare=0, colours=("Black", "Red", "Blue")):
    main, inch, half = colours
    tag = main.split()[0].lower()
    return [part(f"pin_{tag}", "Pin", f"{prefix}_pin.stl", main, PIN, black + spare),
            part("pin_red", "Pin (inch)", f"{prefix}_pin.stl", inch, PIN, red),
            part("pin_blue", "Pin (half inch)", f"{prefix}_pin.stl", half, PIN, blue)]

PROJECTS = {
    "g8-64-coupons": [
        part("fit_coupon", "Fit coupon", "g8-64_coupon.stl", "Light grey", plate="Fit test"),
        part("scale_coupon", "Scale coupon", "g8-64_scale.stl", "Black", plate="Fit test"),
        part("test_pin", "Test pin", "g8-64_pin.stl", "Black", PIN, 3, plate="Fit test"),
    ],
    "g2-16": [
        part("frame", "Frame", "g2-16_frame.stl", "Light grey"),
        part("bar", "Lock bar", "g2-16_bar.stl", "Black", BAR),
        part("board", "Board", "g2-16_board.stl", "Light grey", BOARD),
    ] + pins("g8-64", 12, 2, 2),            # the same pins as the full gauge
    "g2-16-reprint": [                      # keeper-rod update for a G2-16 already printed: its lock bar is unchanged
        part("frame", "Frame", "g2-16_frame.stl", "Light grey"),
        part("board", "Board", "g2-16_board.stl", "Light grey", BOARD),
    ] + pins("g8-64", 12, 2, 2),
    "g8-64": [
        part("frame", "Frame", "g8-64_frame.stl", "Light grey"),
        part("bar", "Lock bar", "g8-64_bar.stl", "Black", BAR),
        part("board", "Board", "g8-64_board.stl", "Light grey", BOARD),
    ] + pins("g8-64", 48, 8, 8),
    "g8-64-ams": [                          # g8-64 with the spools in the user's AMS: white grey parts, gold pins
        part("frame", "Frame", "g8-64_frame.stl", "White"),
        part("bar", "Lock bar", "g8-64_bar.stl", "White", BAR),   # PLA Basic: stiffer than silk, scale readable
        part("board", "Board", "g8-64_board.stl", "White", BOARD),
    ] + pins("g8-64", 48, 8, 8, colours=("Gold silk", "Red silk", "Blue PLA+")),
}

if __name__ == "__main__":
    if not PLATES.exists():
        sys.exit(f"no plate tool at {PLATES}")
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    names = sys.argv[1:] or list(PROJECTS)
    for name in names:
        used = {p["filament"] for p in PROJECTS[name]}
        m = {"name": name, "defaults": DEFAULTS, "filaments": [f for f in FIL + AMS if f["name"] in used],
             "parts": PROJECTS[name]}
        path = MANIFESTS / f"{name}.json"
        path.write_text(json.dumps(m, indent=1))
        # the full board is 250 mm on the A1's 256 mm bed: keep only a 2 mm strip clear at the edge
        r = subprocess.run([sys.executable, str(PLATES), str(ROOT), "--manifest", str(path), "--margin", "2"])
        if r.returncode:
            sys.exit(r.returncode)
