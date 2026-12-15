#!/bin/sh
# Renders for snapshots/ from the built designs (run assembly.py, both sizes, first).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
B="$ROOT/scripts/build"; C="$ROOT/solidcraft"; I="$ROOT/snapshots"
mkdir -p "$I"
shot() { solidcraft-cli snapshot --no-grid --no-axes "$@" > /dev/null; }
A="$C/g8-64_assembly.solidcraft"
shot --in "$A" --out "$I/shot_iso.png" --width 1600 --height 1000 --camera '{"target":[100,-10,0],"yaw":-0.95,"pitch":0.75,"distance":330}' &
shot --in "$A" --out "$I/shot_ear.png" --width 1400 --height 1000 --camera '{"target":[5,-13,8],"yaw":-0.7,"pitch":0.6,"distance":95}' &
shot --in "$A" --out "$I/shot_ear_section.png" --width 1400 --height 1000 --section 'y=-13,flip' --camera '{"target":[-5,-13,5],"yaw":0.0,"pitch":0.05,"distance":70}' &
shot --in "$A" --out "$I/shot_cross.png" --width 1400 --height 900 --section 'x=52,flip' --camera '{"target":[52,-13,6],"yaw":1.5708,"pitch":0.05,"distance":60}' &
wait
shot --in "$A" --out "$I/shot_scale.png" --width 1600 --height 700 --camera '{"target":[30,-13,15],"yaw":0.0,"pitch":1.2,"distance":95}' &
shot --in "$C/g8-64_bar.solidcraft" --out "$I/shot_bar.png" --width 1800 --height 700 --body "Lock bar:color=#3a3a3a" --camera '{"target":[45,-13,15],"yaw":-0.35,"pitch":0.9,"distance":120}' &
shot --in "$C/g8-64_scale.solidcraft" --out "$I/shot_scale_coupon.png" --width 1000 --height 900 --view top &
shot --in "$A" --out "$I/shot_pin_section.png" --width 1400 --height 800 --section 'x=52,flip' --camera '{"target":[52,-5,6],"yaw":1.5708,"pitch":0.05,"distance":110}' &
shot --in "$A" --out "$I/shot_fins.png" --width 1400 --height 900 --camera '{"target":[40,30,4],"yaw":-2.3,"pitch":0.45,"distance":110}' &
wait
shot --in "$C/g2-16_assembly.solidcraft" --out "$I/shot_g2_iso.png" --width 1400 --height 1000 --camera '{"target":[25,-10,0],"yaw":-0.8,"pitch":0.8,"distance":250}' &
wait
echo "renders in snapshots/"
