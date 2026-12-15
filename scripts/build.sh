#!/bin/sh
# Rebuild everything from the parameters in generate.py:
#   parts (solidcraft/, stl/), assembly checks, labels (print/paper/), drawings (docs/), renders (snapshots/), Bambu projects (print/).
#   ./build.sh            all of it
#   ./build.sh --no-print skip the Bambu projects (they need Bambu Studio and the plate tool)
set -e
cd "$(dirname "$0")"
python3 generate.py
python3 generate.py --lanes 16
python3 generate.py --v3            # v3 Ruler: coded pins, marked lock bar (frame and board are v1's)
python3 generate.py --v3 --lanes 16 # the G2-16 v3's bar
python3 assembly.py
python3 assembly.py --lanes 16
python3 make_svg.py
python3 make_svg.py --lanes 16
python3 make_svg.py --v3
python3 make_svg.py --v3 --lanes 16
./render.sh
python3 make_phone_kit.py
/opt/homebrew/bin/python3 rig.py --v3 --assembly              # v3 assemblies (jointed pins), with their pictures
/opt/homebrew/bin/python3 rig.py --v3 --lanes 16 --assembly
if [ "$1" != "--no-print" ]; then
    python3 plates_manifests.py
    python3 print_v3.py                  # v3 multi-colour parts: G2-16 v3
    python3 print_v3.py --lanes 64       # and G8-64 v3
fi
