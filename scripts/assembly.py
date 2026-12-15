#!/usr/bin/env python3
"""G8-64 assembly for checking and pictures: board, frame, 64 pins on an example
profile, keeper rod, rubber strip, crowned lock bar resting on it (unclamped), carriage bolts,
washers and wingnuts (proxies), as one design: solidcraft/<gauge>_assembly.solidcraft. Runs an
interference check (render.sh takes the snapshots). The v3 assemblies come from rig.py --v3 --assembly.

  python3 assembly.py
"""
import json, math, subprocess, pathlib
import generate as gen
from generate import C, V, P

OUT = gen.BUILD          # its command script and results; the assembly itself goes beside the parts, in solidcraft/

def profile(i):
    """Example capture, the same crown-moulding-like curve as the drawings (0.5 mm steps)."""
    x = (i + 0.5) * V["pitch"]
    u = x / V["active"]
    base = 8 + 30 * (0.5 - 0.5 * math.cos(math.pi * min(1, u / 0.55)))
    ogee = 10 * math.sin(2 * math.pi * max(0, (u - 0.55)) / 0.45) if u > 0.55 else 0
    step = 9 if u > 0.80 else 0
    bead = 3.5 * math.exp(-((u - 0.22) / 0.035) ** 2)
    return round((base + ogee + step + bead) * 2) / 2

COLOURS = {"Board": "#f1eee6", "Frame": "#cfcac0", "Lock bar": "#1d1d1d", "Strip": "#2f7d55", "Rod": "#e8a33d"}

def pin_colour(i):
    return "#c8102e" if i % 8 == 0 else "#1f5fbf" if i % 8 == 4 else "#222222"

def hardware_cmds(v):
    """Rubber strip, keeper rod, carriage bolts, washers and wingnuts (simple proxies), where they sit assembled."""
    cmds = []
    cmds.append(C("solid.box", name="Strip", body_name="Strip", corner=["0.2 mm", "-frame_d / 2 - 5 mm", "pin_h"],
                  length="active - 0.4 mm", width="10 mm", height="tpu"))
    # the keeper rod (1.75 mm filament) through the ribs and the pins' slots, between the two bolts
    cmds.append(C("solid.cylinder", name="Keeper rod", body_name="Rod", operation="new", diameter="rod_d",
                  height="rod_len", axis="X", base=["-ear / 2 + bolt_clear / 2 + 0.5 mm", "-frame_d / 2", "rod_z"]))
    # #10-24 x 1-1/4 carriage bolts, washers, wingnuts (simple proxies)
    seat = -v["floor_t"] + v["head_h"]                 # head's flat face
    bar_top = gen.bar_top(v) + v["crown"]
    for side, xb in (("L", -v["ear"] / 2), ("R", v["active"] + v["ear"] / 2)):
        yb = -v["frame_d"] / 2
        cmds += [
            C("solid.cylinder", name=f"Bolt head {side}", body_name=f"Bolt {side}", operation="new", diameter=11.9,
              height=2.9, base=[xb, yb, seat - 2.9]),
            C("solid.box", name=f"Bolt neck {side}", operation="join", targets=[f"Bolt {side}"],
              center=[xb, yb, seat + 1.6], length=5.05, width=5.05, height=3.2),
            C("solid.cylinder", name=f"Bolt shank {side}", operation="join", targets=[f"Bolt {side}"], diameter=4.8,
              height=31.75 - 3.2, base=[xb, yb, seat + 3.2]),
            C("solid.cylinder", name=f"Washer {side}", body_name=f"Washer {side}", operation="new", diameter=11.1,
              height=1.2, base=[xb, yb, bar_top]),
            C("solid.cylinder", name=f"Washer bore {side}", operation="cut", targets=[f"Washer {side}"],
              diameter=5.0, height=3, base=[xb, yb, bar_top - 1]),
            C("solid.cylinder", name=f"Wingnut hub {side}", body_name=f"Wingnut {side}", operation="new", diameter=10,
              height=7, base=[xb, yb, bar_top + 1.2]),
            C("solid.box", name=f"Wingnut wings {side}", operation="join", targets=[f"Wingnut {side}"],
              center=[xb, yb, bar_top + 1.2 + 5.5], length=2.5, width=24, height=7),
            C("solid.cylinder", name=f"Wingnut bore {side}", operation="cut", targets=[f"Wingnut {side}"],
              diameter=4.8, height=12, base=[xb, yb, bar_top]),
        ]
    return cmds

def build():
    v = V
    cmds = gen.params_cmds(list(P))
    cmds += gen.board_cmds(v) + gen.frame_cmds(v) + gen.bar_cmds(v)
    # bar rests on the strip at its crown (unclamped)
    cmds.append(C("solid.move", name="Bar resting", bodies=["Lock bar"], translate=[0, 0, "crown"]))
    # pins: lane 1, then copies moved to each lane at its extension (tip at rest + value)
    p = [profile(i) for i in range(int(v["lanes"]))]
    x0 = v["pitch"] / 2 - v["pin_w"] / 2
    cmds += gen.pin_cmds("Pin 1", x0, v["rest"] + p[0])
    for i in range(1, len(p)):
        cmds.append(C("solid.move", name=f"Pin {i + 1} place", bodies=["Pin 1"], copy=True, body_name=f"Pin {i + 1}",
                      translate=[i * v["pitch"], p[i] - p[0], 0]))
    cmds += hardware_cmds(v)
    for b, col in COLOURS.items():
        cmds.append(C("appearance.assign", bodies=[b], color=col))
    cmds.append(C("appearance.assign", bodies=["Bolt L", "Bolt R", "Washer L", "Washer R", "Wingnut L", "Wingnut R"],
                  color="#a7a9ac", pbr={"metallic": 0.9, "roughness": 0.35, "dielectric_ior": 1.5}))
    for colour in set(pin_colour(i) for i in range(len(p))):
        cmds.append(C("appearance.assign", bodies=[f"Pin {i + 1}" for i in range(len(p)) if pin_colour(i) == colour],
                      color=colour))
    # bolts in their holes and wingnuts on their bolts are meant to touch: leave those pairs out
    cmds.append(C("inspect.interference", exclude_pairs=[["Bolt L", "Wingnut L"], ["Bolt R", "Wingnut R"]]))
    return cmds, p

def main():
    cmds, p = build()
    OUT.mkdir(exist_ok=True)
    script = OUT / f"{gen.PREFIX}_assembly.json"
    script.write_text(json.dumps({"commands": cmds}, indent=1))
    res = OUT / f"{gen.PREFIX}_assembly.results.json"
    r = subprocess.run(["solidcraft-cli", "run", str(script), "--save", str(gen.CAD / f"{gen.PREFIX}_assembly.solidcraft"), "--quiet",
                        "--results", "--json-out", str(res)], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:]); raise SystemExit(1)
    inter = json.loads(res.read_text())[-1]
    inter = inter.get("result", inter)
    print("interferences:", json.dumps(inter.get("interferences"), indent=0)[:2500])
    print("unchecked:", inter.get("unchecked"))
    json.dump(p, open(OUT / f"{gen.PREFIX}_example_profile.json", "w"))

if __name__ == "__main__":
    main()
