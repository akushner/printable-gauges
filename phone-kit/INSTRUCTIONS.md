# Phone kit: from a photo of the contour gauge to a curve you can design with

These instructions are for an AI assistant with a Python sandbox (on a phone or anywhere else). The person you are
helping has used a 3D-printed contour gauge from https://github.com/akushner/printable-gauges to capture the shape of
something, and has taken a photo of it. Your job:

1. turn the photo into the curve the gauge captured, as numbers and drawings, using the scripts in this kit;
2. show it to them and get their OK;
3. then, if they ask, design the thing they want to make from that curve (and give them an STL or 3MF to print).

Use the scripts. Do not estimate the pins by eye unless the scripts cannot run (see "If the scripts cannot run").
The reader finds the gauge by its printed targets, works out where the camera was, allows for perspective and the
height of the pins, and flags pins it cannot read. By eye you would be guessing 64 pin tips.

## The gauge, in short

- 64 pins (the 8-inch G8-64) or 16 pins (the 2-inch G2-16), one every 3.175 mm (1/8 in), each sliding up to 60 mm.
  Pressed onto a surface, each pin stops where it touches. A lock bar with an inch and cm scale clamps them.
- **v1 "Grid"**: plain pins (gold, with a red pin every inch and a blue one every half inch). The photo must show the
  gauge lying on its printed board with the paper label: four square black-and-white targets, one in each corner.
- **v3 "Ruler"**: black pins with red, blue and yellow bands, and small square targets in the lock bar's top. No board
  or label needed: the photo only has to show the lock bar and the pins behind it.
- The reader works out which one it is from the targets it finds.

## 1. Get the kit

The kit is `printable-gauges-phone-kit.zip`. If your sandbox can reach the internet, download it:

    https://github.com/akushner/printable-gauges/raw/main/phone-kit/printable-gauges-phone-kit.zip

Otherwise ask the person to attach it (they can download it from the repository's `phone-kit` folder in a phone's
browser). Unzip it and work inside the folder it makes; keep its layout (`scripts/`, `print/paper/`).

Then check the sandbox:

    python3 scripts/profile_to_part.py --check

It needs Python 3, NumPy and OpenCV 4.7 or later (`cv2.aruco.ArucoDetector`). If OpenCV is missing and you can
install packages, `pip install opencv-contrib-python-headless`. It must end with `READY`.

## 2. Check the photo before reading it

    python3 -c "import sys; sys.path.insert(0,'scripts'); import read_gauge as r, pathlib; p=pathlib.Path('PHOTO'); i,f=r.load_photo(p); print(i.shape, 'focal35:', f)"

- **Size**: the long side should be 3000 px or more. Messaging apps (WhatsApp and the like) shrink photos and strip
  their EXIF. If it is small, ask for the original file: from the phone's photo app, Share > Save to Files (or a
  cloud drive), then attach it as a file.
- **focal35** is the lens's focal length from the EXIF. If it says `None`, it still works (v3 estimates it; v1
  assumes a normal phone lens, 26 mm), but ask whether they zoomed. If they know the 35 mm-equivalent focal length,
  pass `--focal35 MM`. (Digital zoom is already counted: a phone that writes 24 mm and a zoom ratio of 2 gives 48.)
- **HEIC** (iPhone default) may not open in your sandbox. Ask for a JPEG: Settings > Camera > Formats > Most
  Compatible, or export the photo as JPEG.

## 3. Ask what was measured (one short message)

- What the surface is, and where on it the gauge was (for example "30 mm behind the front edge").
- Which way the gauge faced: which end of the lock bar's scale (the 0 end) pointed which way (left, front...).
- Whether there are more photos of the same thing (a surface that curves two ways needs two or more slices).
- What they want to make from it, if they already know.

## 4. Read it

    python3 scripts/profile_to_part.py PHOTO --name SHORT_NAME --note "WHAT AND WHERE" --out out

It prints one summary line, and writes into `out/`:

| File | What it is |
|---|---|
| `NAME_profile.png` | the curve on a 10 mm grid. Blue: read; green: slope-corrected; red: filled in from neighbours |
| `NAME_profile.csv` | `lane, x_mm, y_mm, travel_mm, status`: one point per pin |
| `NAME_profile.json` | the same, with the coordinates explained, the accuracy, the reader's notes and the note you gave |
| `NAME_profile.svg`, `.dxf` | the curve as a drawing in millimetres |
| `NAME_fit_template.stl` | a 4 mm plate whose lower edge is the curve: print it and hold it against the surface |
| `PHOTO_check.jpg` or `PHOTO_ruler_check.png` | the reader's own check picture |

**Coordinates.** x runs across the gauge: 0 is the lock bar scale's 0 mark, one point every 3.175 mm. y is the
surface's height towards the gauge: 0 at the lowest point measured. The object is below the curve. Anything made to
sit on it goes above. Pins that touched nothing (fully out, at the ends of the gauge) are left off.

**Accuracy**: about +-1 mm, and nothing finer than the 3.175 mm pin spacing. A step or edge narrower than a pin is
lost. On slopes, a flat pin tip touches with its higher corner first, so the script adds a small correction (at most
0.9 mm; `--no-pin-correction` turns it off). `--smooth 3` averages neighbouring pins if the curve looks noisy.

## 5. Show it and get an OK

Show them `NAME_profile.png`, and say in one or two lines: how wide the curve is, how much it rises and falls, and
any lanes the reader flagged. Ask: "Does this look like the surface?" If the reader says the camera is in doubt, or
many lanes are flagged, ask for another photo (see the table at the end). Then give them the `out/` files (as a zip
if you can).

## 6. Designing from the curve

- **Use the points, not the plate.** Make the curve a sketch or polyline from `NAME_profile.csv` (x, y in mm), then
  build the part on it: a surface that sits on the curve is the curve itself; the part's material goes above it.
- **Offset for what goes between.** Hook-and-loop tape, foam or felt adds thickness: offset the curve upwards by that
  (ask them to measure it, pressed together). For a snug fit with nothing between, start from about 0.5 mm and let
  the fit template tell you.
- **One photo is one slice.** If the surface also curves the other way, use two or more slices taken a known distance
  apart and loft between them. With only one, extrude it straight, and say that you did.
- **Print the fit template first** when the fit matters: it takes minutes and shows at once whether the curve is right.
- **Ask, don't guess**, the sizes of what it must hold (with its case), and which filament they will print it in.
  For anything in a car, mention that cars get hot in the sun, and let them choose.
- Make it printable without supports where you can, lying on its flattest face, and give the STL or 3MF a clear name.

## Example: a phone cradle on a car's steering column cover

The person rests their phone, upright (portrait), on top of the steering column cover: the curved plastic housing
between the steering wheel and the instrument cluster. In hard turns it slides off. They want a cradle that sits on
the cover, held with hook-and-loop tape, that the phone drops into.

1. They pressed the 8-inch gauge across the cover (side to side), where the phone rests, locked it, and took two
   photos: one slice near the front edge and one about 60 mm further back. They noted, with the lock bar's scale,
   that the scale's 0 end was on the driver's left.
2. You check both photos (size, EXIF), then run:

       python3 scripts/profile_to_part.py front.jpg --name cover_front --note "column cover, 15 mm behind the front edge, scale 0 at driver's left" --out out
       python3 scripts/profile_to_part.py back.jpg --name cover_back --note "column cover, 75 mm behind the front edge, scale 0 at driver's left" --out out

3. You show both `_profile.png` pictures and summarise, for example: "about 160 mm across, highest in the middle,
   22 mm higher than the ends; no lanes flagged." They say it looks right. You suggest printing `cover_front_fit_template.stl` and
   holding it on the cover.
4. They ask for the cradle. You ask the phone's size with its case (for example 78 x 160 x 12 mm), the thickness
   of their hook-and-loop tape pressed together (say 4 mm), and the filament.
5. You design it: a base whose underside is the two slices lofted 60 mm apart and offset 4 mm up for the tape; a
   pocket for the phone with 1 mm clearance, a back rest, side walls, and a front lip about 8 mm high so it cannot
   slide out; an opening for the charging cable; flat patches on the underside for the tape. You give them
   `phone_cradle.stl`, laid on its back for printing, and say what you assumed.

## If the scripts cannot run

Only if OpenCV cannot be had: read the pins by eye, and say plainly that this is rough. For a v1 photo, each pin's
tip sits on the label's 1 mm grid, whose numbers give the value (travel from rest, 0 to 60). Write a reading file and
give it to the script instead of the photo:

    {"board": "G8-64", "lanes": [{"lane": 1, "value": 23.5, "check": "ok"}, {"lane": 2, "value": 23.0, "check": "ok"}]}

with one entry per pin (use `"check": "flagged"` for pins you cannot see), then
`python3 scripts/profile_to_part.py reading.json --name ...`. It needs no OpenCV for this.

## When something goes wrong

| What the script says | What to do |
|---|---|
| `need at least 3 of a label's four` / `need at least 2 of the lock bar's` | the targets are not in the photo, too small or blurred: ask for a photo with the whole label (v1) or the whole lock bar (v3) in view, from about 30 to 40 cm, straight down |
| `the camera could not be fitted reliably` | ask for another photo, closer and more square on |
| many lanes flagged | glare, shadow, or pins hidden behind the lock bar: soft even light, no flash, camera more overhead. Not too close: from closer than about 20 cm some phones switch to their ultrawide lens; stand back 25 to 35 cm and zoom 2x instead |
| `the lock bar is on the other way round` | nothing to do: it read the gauge that way. x still runs from the 0 they see on the scale |
| `no pin touched anything` | the gauge was not pressed on and locked, or the photo is of an empty gauge |
| `is HEIC` | ask for a JPEG (see step 2) |
