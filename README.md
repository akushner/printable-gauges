# G8-64: a contour gauge you can read from a photo

The first gauge in **printable-gauges**. More gauges (radius and others) will join it, each with its own folder then.

![G8-64 on its reader board](snapshots/shot_iso.png)

A 3D-printed, 8-inch contour gauge whose captured profile can be read from a phone photo by a person, an LLM or a script, to ±1 mm or better.

- **Pins:** 64 pins at 1/8 in pitch slide in comb slots. Every inch pin is red and every half-inch pin is blue.
  - A keeper rod (a straight piece of 1.75 mm filament) runs through a slot in every pin, so the pins can't fall out. The two carriage bolts hold the rod in.
  - Each pin rises to a 12 mm fin at its tip, to push against the work and to grip.
- **Clamp:** a T-section lock bar presses the pins through a rubber strip. It is pulled down by two carriage bolts and wingnuts, and its top is engraved with an inch and cm scale. A peg under its 0 end drops into a hole in that end of the frame only, so it goes on one way round: the scale's 0 over lane 1.
- **Reading:** the frame drops into a printed board under a paper label that carries the reading grid.
  - Each pin's tip point and tail chisel sit on the paper, so a photo from above has no parallax error.
  - Four ArUco corner targets let software flatten the photo.

The full design notes, renders and checks are in [docs/design.html](docs/design.html).

G2-16 is a 2-inch, 16-pin version of the same design, for testing the mechanism before printing the whole gauge.

This is v1, **Grid**. Two later versions use colour-banded pins; v3, **Ruler**, reads from a photo with no paper label at all. See [Versions](#versions). The design notes in `docs/design.html` cover v1.

## Printing

Everything is laid out for a Bambu Lab A1 with a 0.4 mm nozzle and PLA, one filament per plate. The AMS just picks each plate's spool. Print in this order, because each step's results set the next:

| Step | Project | What to check |
|---|---|---|
| 1 | `print/g8-64-coupons-A1.3mf` (0 h 37) | **Fit coupon:** pick the comb slot (`slot_w`, 1.95–2.15 mm) where a test pin slides freely without rattle, and the square hole that fits your carriage bolt's neck (`neck_sq`: 4.65 for #8, 5.4 for #10). **Scale coupon:** pick the tick width (`tick_w`, 1–3 dots = 0.5 / 0.6 / 0.7 mm) and try your fill: white wax crayon or paint, wiped off the surface. |
| 2 | `print/g2-16-A1.3mf` (3 h 03) | The 2-inch gauge: check that the pins slide with the wingnuts snug, lock when they're tight, and read within ±1 mm from a photo on its board. |
| 3 | `print/g8-64-A1.3mf` (8 h 00) | The full gauge. |

Already printed the first G2-16 (before the keeper rod)? `print/g2-16-reprint-A1.3mf` (2 h 38) has only the parts that changed: frame, board and pins. The lock bar is unchanged.

`print/g8-64-ams-A1.3mf` (8 h 48) is the full gauge set up for the spools in the AMS: AMS slots 1–4 hold gold silk, red silk, blue eSUN PLA+ and white PLA Basic. The frame, bar and board are white and most pins are gold. Silk filament prints slower, which is why it takes longer.

**v3 test (multi-colour):** `print/g2-16-v3-A1.3mf` (`scripts/print_v3.py`) is a whole 2-inch v3: 18 coded pins (16 and 2 spare) on one plate, its lock bar with three markers on another, and the frame (v1's, with the key hole) on a third. A G2-16 already built needs only the pins and the bar. No board or label is needed; add the rod, bolts, washers, wingnuts and rubber strip (see Hardware). Colours share a plate here, by choice: these parts need them.
- Plate 1, pins: Black, Red silk, Blue PLA+ and Gold silk (the yellow bands). Load black in place of white. About 2 h 49, 38 g, with 27 colour changes (four colours in each of the pin's nine layers).
- Plate 2, lock bar: White and Black (the markers are its first three layers). About 0 h 39.
- Plate 3, frame: White (any one colour). About 0 h 39. All three: 4 h 08, 69 g.
- Bambu Studio sliced both plates, and every red, blue and yellow line on the pin plate lies in the pins' top 1 mm, where the bands are.
- `print/g8-64-v3-A1.3mf` (`print_v3.py --lanes 64`) is the full G8-64 v3 the same way: 68 pins on three plates (3 h 36, 3 h 36, 2 h 37), the bar on plate 4 (1 h 20) and the frame on plate 5 (1 h 28); 12 h 38 in all. Not printed yet.

Set the values you chose in `scripts/generate.py` and run `scripts/build.sh` before steps 2 and 3. Each project has a plate drawing beside it (`.svg`).

**The paper label:**
- Print `print/paper/g8-64_label.pdf` (or `g2-16_label.pdf`) on US Letter at **100 % / actual size**, then check the 100 mm bar.
- Glue it to the board and cut out the frame pocket.
- `print/paper/*_board.json` gives the corner targets' positions in board millimetres, for a reading script.

**Hardware, per gauge:**
- 2 × #10-24 × 1-1/4 in carriage bolts, or #8-32 with `neck_sq` set to 4.65. (1 in bolts leave only about 5 mm of thread for the wingnut.)
- 2 washers and 2 wingnuts.
- A strip of 1/16 in adhesive rubber, 3/8 in wide: 8 in long for the full gauge, 2 in for the test gauge.
- The keeper rod: a straight piece of 1.75 mm filament, 215 mm long for the full gauge and 62.6 mm for the test gauge (`rod_len`). 1/16 in brass rod also fits.

**Assembly:**
1. With the carriage bolts out, slide the pins in, tail first, from the front.
2. Push all the pins back against a straight edge so their slots line up.
3. Slide the rod in through the hole in the end of an ear.
4. Fit the bolts. Their shanks keep the rod in.
5. Lay the rubber strip on the pins in the window. Keep it inside the window: the bar's key peg sits just past its end.
6. Put the lock bar on with the scale's 0 over lane 1: looking down with the pin tips pointing away from you, the 0 is on the left. Its peg drops into the hole at that end. Turned the other way, the peg sits on solid floor and the bar stands 2 mm proud.
7. Washers and wingnuts on. Snug lets the pins slide; tight locks them.

**A frame printed before the key (before 2026-12-16)** has no hole, and its two ends are alike, so either end can be lane 1's. Put a dab of marker on the new bar's peg, set the bar on the right way round (step 6), press it down and lift it off. Drill a 1/8 in hole 3 mm deep at the dot (a flag of tape on the bit marks the depth). The hole is 3.2 mm in from the end of the window, towards the bolt, and 2.5 mm from the channel's side nearer the pin tips. A bar without a peg still fits a frame with the hole.

## Reading a capture

Clamp the profile, drop the frame into the board's pocket, and photograph from above with all four corner targets in view.

- Lane *n* is centred at x = (*n* − 0.5) × 3.175 mm from the scale's 0.
- Its value is the travel in mm from rest, read where the tip point meets the grid. At rest a pin is pushed fully back against the keeper rod, and its tip sits on the grid's 0 line, 9.6 mm in front of the frame.
- Each pin can be read at its tip (upper grid) or its tail (lower grid), and the two readings must agree.
- To read it with a script: `/opt/homebrew/bin/python3 scripts/read_gauge.py photo.jpg` (a v3 gauge: `--ruler`, with the lock bar's markers in view; no board or label needed).
- To get the curve for designing something else: `scripts/profile_to_part.py photo.jpg --name NAME --note "where"`. It picks the reader from the targets it sees and writes the curve as CSV, JSON, SVG and DXF, a picture of it on a 10 mm grid, and `NAME_fit_template.stl`, a 4 mm plate whose edge is the curve, to print and test against the surface. x runs across the gauge from the scale's 0; y is the surface's height towards the gauge. On slopes it corrects for the flat pin tips (at most 0.9 mm). On rendered photos of the pipe, moulding and U-notch shapes the curve's shape came out within 0.05 to 0.25 mm on average, 0.9 mm at worst.

### Phone kit

For reading a photo with an AI assistant on a phone (or anywhere with a Python sandbox): tell it to read [`phone-kit/INSTRUCTIONS.md`](phone-kit/INSTRUCTIONS.md). It gets `phone-kit/printable-gauges-phone-kit.zip` (the reader, `profile_to_part.py` and the gauges' data files, 35 kB), checks the photo, reads it, shows the curve for an OK, and then designs from it. The instructions carry a worked example: a phone cradle that sits on a car's steering column cover. `scripts/make_phone_kit.py` remakes the zip from the repository's files (`build.sh` runs it).

Send the photo as the original file (share it to Files or a cloud drive, then attach it): messaging apps shrink photos and strip the EXIF the reader uses. iPhones save HEIC by default, which a sandbox may not open; Settings > Camera > Formats > Most Compatible gives JPEGs.

## Trying shapes in SolidCraft

`scripts/rig.py` builds a working assembly of the gauge with a test shape in front of it, presses the pins against the shape, and compares their readings with the shape's real outline. Run it with `/opt/homebrew/bin/python3`; it writes `scripts/build/rig/<gauge>_<shape>.solidcraft`, a picture and a table (`.json`, `.csv`).

- Test shapes (`rig.py --list`): `block` (the calibration: every lane must read 30.00), `concave` (the U-notched plate from the December photos), `pipe` (2 in pipe on end), `moulding`, `steps`, `ramp` (a straight face from 2 to 58 mm: the whole travel), `overhang` (a face leaning 25° over the pins).
- In the app:
  - Each pin is on a slider joint, "Lane 1" to "Lane 64". The joint runs from 0, pushed back against the keeper rod, to 60 mm out, like the real slot.
  - The shape sits on a planar joint, "Shape on board". Drag it or turn it.
  - The pins and the shape are one contact set. It's saved switched off, because the study's big moves run out of SolidCraft's contact budget. Switch Contact Sets on and a pin dragged by hand stops on the shape.
- The motion study "Press" shows a capture. The pins start fully out, the shape comes in from 60 mm further off, and each pin is pushed back from the step where the shape touches it.
- After moving the shape in the app, save, then run `rig.py --repress scripts/build/rig/g8-64_concave.solidcraft`. The script finds again where every pin meets the shape and sets the pins there. It also remakes the study and prints the new table.
- `--photo` also renders the result as a phone photo and reads it with `read_gauge.py`. The table then covers the whole chain: shape, pins, photo, reading. `--lanes 16` gives G2-16.
- `--pins coded` builds the rig with coded pins instead, and `--compare` runs both kinds against the same shapes. Each kind is read from its own rendered photo: plain pins by the grid reader, coded pins by the code reader. The results print side by side, with a summary of the misreads each reader didn't flag. `--view straight|behind|front` picks the camera.
- `--v3` builds the v3 rig (ruler pins, marked bar): `scripts/build/rig/g8-64-v3_<shape>.solidcraft`. With `--photo` the photo is taken on a wooden table (`--surface table|board|label`) and read by the ruler reader. `--v3 --compare` reads each shape twice, alone on the table and on the v3 label (ruler reader plus grid reader), and adds the v1 and v2 columns from the plain `--compare` run for the same shape and view. `--repress` on a v3 rig needs `--v3` too.
- `--v3 --assembly` (add `--lanes 16` for the 2-inch) builds the v3 gauge alone as an assembly: `solidcraft/g8-64-v3_assembly.solidcraft` / `g2-16-v3_assembly.solidcraft` (pictures in `snapshots/`). It has the board, frame, marked lock bar, rod, strip, bolts and wingnuts, and every coded pin on its "Lane n" slider, set to the example profile. The script checks the keeper slot's stops on the rod and runs an interference check of every body (none on either gauge: 2066 and 526 bodies).
- SolidCraft's contact stops a moving part but doesn't push other parts. That's why the script finds each pin's stop with `joint.find_limits` instead of dragging the shape into the pins.

## Versions

| | Name | Pins | Read with | Files |
|---|---|---|---|---|
| v1 | **Grid** | plain pins, one colour, with red and blue marker pins every 8 lanes | the paper label on the board: `read_gauge.py photo.jpg` | `g8-64_*` (what is printing now) |
| v2 | **Banded** | black pins with red, blue and yellow bands along the top behind the frame | the paper label for the camera, the bands for the values: `read_gauge.py --coded` | `solidcraft/g8-64_pin_coded.solidcraft`, rigs `g8-64_coded_*` |
| v3 | **Ruler** | v2's bands on pins 14 mm longer; six markers inlaid in the lock bar | nothing else: `read_gauge.py --ruler` (the label, if in the photo, adds a check) | `--v3`: `g8-64-v3_*`, `g2-16-v3_*` |

v2 was the step towards v3: its pins are too short to show their code near full travel, and it still needs the label. v3 is the one to print if a coded gauge is wanted.

### v2 Banded: coded pins

`solidcraft/g8-64_pin_coded.solidcraft` (`generate.py pin_coded`) is the plain pin in black, with red, blue and yellow inlays 1 mm deep in the top of its spine. The inlays sit behind the frame, in 1.5 mm bands. Bare black is the fourth code colour, so the pin needs four filaments, one AMS. No band has the same colour as the next, and each run of four bands (6 mm) appears only once along the pin. The code is defined in `scripts/pincode.py`.

- `read_gauge.py --coded photo.jpg` reads the bands behind the frame. It writes `_code.csv`, `_code.json` and `_code_check.png`. The check picture shows, for each lane, what the photo shows over what the value read predicts.
- Limit: past about 50 mm of travel the code has slid under the frame, and those lanes are flagged. v3 fixes this.

### v3 Ruler: no paper

Each pin is its own ruler: the band at the frame tells how far out it is. The gauge locates itself in the photo by six black ArUco markers (ids 10-15 on a G8-64, three with ids 16-18 on a G2-16; 7.2 mm) inlaid 0.6 mm deep in the lock bar's top, in the strip between the inch and cm numbers, and takes the bar's top (white, or a light grey) as its colour reference. So it reads on any table, with no board or label.

- Build: `python3 generate.py --v3` (the pins and the bar: `solidcraft/g8-64-v3_pin_coded`, `g8-64-v3_bar`), `python3 generate.py --v3 --lanes 16` (the G2-16 v3's bar; its pins are the same), and `python3 make_svg.py --v3 [--lanes 16]` (`print/paper/<gauge>-v3_board.json`, which the reader needs, and an optional label with targets 4-7). The frame and board are v1's files. The multi-colour parts get one STL per colour (`stl/g8-64-v3_pin_coded_red.stl`, ...), which `print_v3.py` puts together.
- The pins are 115.6 mm (tail_min 20 mm), so at full travel four or more bands stay in sight behind the lock bar from a camera up to ~20 degrees in front. 48 bands. Frame, rod, bolts and board are unchanged.
- Pins carry no lane number: every pin is the same and goes in any slot. The frame fixes which lane a pin is in, and the reader knows the lanes from the bar's markers.
- `read_gauge.py --ruler photo.jpg`: markers -> camera; then the camera is fitted again together with where every coloured band sits on every pin (the marker strip is only 7 mm deep, which alone leaves the camera's tilt along the pins loose: ~1 mm error from the front). With no EXIF the focal length is fitted too. Writes `_ruler.csv`, `.json`, `_ruler_check.png`.
- The first lock bar printed went on backwards (its scale's 0 beside the last lane): until 2026-12-16 the bar fitted either way round. Bars now have a key peg (see Assembly). The reader still reads both ways and keeps the one whose bands match, says so, and `profile_to_part.py` measures x from the scale's 0 as fitted.
- Focal length: EXIF FocalLengthIn35mmFilm times DigitalZoomRatio. Some phones at 2x zoom write 24 mm and a ratio of 2; phones that already count the zoom write a ratio of 1 or none.
- With the v3 label in the photo as well, the camera uses its targets too, the grid reader reads the same pins from their outlines, and a lane where the two disagree by more than 0.5 mm is flagged (`DISAGREE`).
- `ruler_test.py` (and `--lanes 16`): 23 rendered photos per gauge (table, bare board, label; straight, behind, front, steep, upside down, zoomed, far, hard shadow, markers covered, no EXIF, whole travel, all out, all in, the lock bar on backwards, the first print's colours: a grey bar, grey-blue, orange-gold and a dull red, and a gauge with only its first few pins in). All read, with no silent errors; worst unflagged lane 0.17 mm on the G8-64 v3 and 0.30 mm on the G2-16 v3, except a G2-16 with only 5 pins in, photographed tilted with no EXIF: all 5 read about 0.95 mm long. With EXIF the same photo reads within 0.15 mm. A steep (~35 degree) front photo of the G8-64 loses two lanes behind the bar (flagged).
- A short marker strip seen square on fits more than one camera (on a G2-16 from half a metre, 13 degrees tilted and a lane off), so the reader solves from several starting cameras and keeps the one whose markers fit best; if even that fits badly, every lane is flagged `CAMERA`.
- Printing: multi-colour on one plate (pins: black + red, blue, yellow; bar: white + black). The pins print on their side, so the bands are a few colours in each of the pin's nine layers; the bar prints top down, so its markers are its first three layers. Print projects: see [Printing](#printing).
- First real photos (2026-12-15, the printed G2-16 v3, phone photos): the markers and every band read. They showed three things the rendered photos had missed: the lock bar on backwards (above), an orange-gold that fell just outside the yellow test (widened), and printed bands a little short of 1.5 mm with soft ends (samples within 0.3 mm of a band's end no longer count, and the value is the middle of the best-scoring run). At rest the 16 lanes read within 0.15 mm of each other, all about 0.6 mm in front of the design's rest; a profile's heights are relative, so that cancels. A flash photo of a stepped profile read too, with its 3 end lanes flagged. Not yet checked: a surface of known shape.

## Layout

```
scripts/       the generators: everything else is made from these
  generate.py      parametric parts (all sizes and fits are parameters at its top); --lanes 16 for G2-16, --v3
  assembly.py      builds the v1 gauge with an example profile (solidcraft/<gauge>_assembly) and checks for interferences
  make_svg.py      the paper labels (SVG + PDF), board data and overview drawings
  render.sh        the pictures in snapshots/
  plates_manifests.py  the Bambu Studio projects in print/
  plates.py        the plate tool those projects are laid out with (a copy of printable-steam-engines': see below)
  build.sh         all of the above, in order
  aruco_test.py    corner-target test on simulated phone photos
  read_test.py     blind read test: grid board vs a colour code on the pins
  read_gauge.py    reads a photo of the gauge on its board: values per lane (CSV, JSON) and a check image
  reader_test.py   scores read_gauge.py on rendered photos with known values
  rig.py           SolidCraft assembly with jointed pins and a test shape: press, compare, optional photo read;
                   --pins coded, --compare (plain vs coded), --v3, --assembly (no shape)
  pincode.py       the coded pins' colour code (band length, colours, sequence) and the v3 bar markers, shared by
                   generate.py, renderer and reader
  ruler_test.py    scores read_gauge.py --ruler (v3, no label) on rendered photos with known values (--lanes 16: G2-16 v3)
  print_v3.py      Bambu Studio project for a whole v3 gauge (pins with bands, bar with markers, frame)
  profile_to_part.py  photo (or reading) -> the curve as CSV/JSON/SVG/DXF/PNG and a test-fit plate STL
  make_phone_kit.py   packs phone-kit/printable-gauges-phone-kit.zip
solidcraft/    the parts as SolidCraft designs, with their parameters (g8-64_*, g2-16_*: v1; g8-64-v3_*, g2-16-v3_*: v3),
               and the assemblies (<gauge>_assembly.solidcraft)
stl/           print-ready STLs, laid on their print faces; multi-colour parts one STL per colour, as modelled
LICENSE        CC BY-NC-SA 4.0 for the models, MIT for the code
print/         Bambu A1 projects (.3mf) with their plate drawings (.svg) and times (.txt)
  paper/         the printable graph-paper labels (PDF, SVG) and their target data (JSON); g2-16-v1_board.json is
                 the first-print G2-16 (5 mm pins, no fins), so read_gauge.py can read photos of it
docs/          design notes (design.html, v1), overview drawings, research
phone-kit/     INSTRUCTIONS.md for an AI assistant with a Python sandbox, and the kit zip it uses
snapshots/     renders of the assembly and parts (render.sh)
scripts/build/ scratch (not in git): CLI scripts and results, rig/ for rig.py's rigs and their parts, plates/ for the manifests
```

## Building

```
scripts/build.sh              # everything: parts, assemblies, labels, renders, Bambu projects (the slicing takes longest)
scripts/build.sh --no-print   # without the Bambu projects
```

**Needs:**
- Python 3.
- SolidCraft's `solidcraft-cli` (0.63 was used).
- Google Chrome, for the PDFs (set `CHROME` if it isn't in the usual place).
- For the Bambu projects, Bambu Studio (2.9.2 was used). The plate tool is `scripts/plates.py` (see below).
- The readers and their tests (`read_gauge.py`, `reader_test.py`, `ruler_test.py`, `aruco_test.py`, `rig.py --photo`) need NumPy and OpenCV with ArUco (`opencv-contrib-python`). On this machine they're in `/opt/homebrew/bin/python3`.
- The same layout as the sibling repo `printable-steam-engines`: `scripts/` (with `generate.py`, `build.sh`, `render.sh`), `solidcraft/`, `stl/`, `print/`, `snapshots/`, `docs/`. File names carry the gauge (`g8-64_`, `g2-16-v3_`), because four gauges share the folders.

Every part's volume is checked against a hand calculation on each build.

## Shared with printable-steam-engines

`scripts/plates.py`, the plate tool, is a copy of `printable-steam-engines/scripts/plates.py`, byte for byte. It was copied from that repo's commit `9faa8b1` (2026-12-11). Each repo keeps its own copy so that it stands alone, and the two copies must stay the same until these projects share one repo.

For whoever changes either copy, a person or a coding agent:
- Make the same change to both copies in the same session. `diff ../printable-steam-engines/scripts/plates.py scripts/plates.py` must print nothing.
- Keep gauge-only code out of it. What only this repo needs goes in `plates_manifests.py` or `print_v3.py`, which call into it. `print_v3.py` uses these names from it: `Bambu`, `Bed`, `project_settings`, `plate_origin`, `clock`, `MODEL`, `RELS`, `REL`, `TYPES`. A change to any of them must keep `print_v3.py` working.
- Afterwards, remake the print projects in both repos and check that they still pass their slicing checks. Here, run `python3 scripts/plates_manifests.py`, `python3 scripts/print_v3.py` and `python3 scripts/print_v3.py --lanes 64`. In printable-steam-engines, run `python3 ../scripts/plates.py --refresh` in each model's folder.
- Update the commit named above to the one the copies now match.

## Licence

The models (designs, assemblies, STLs, print projects, labels, pictures and documents) are
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): print them, change them, share them, but don't sell them. The code (`scripts/`) is MIT. See `LICENSE`.

## Status

- **2026-12-12:** the first G2-16 was printed and tested. With 1/16 in neoprene under the bar the pins held, and real captures came out close enough. Its pins could slide out, though.
- **2026-12-13:** added the keeper rod and the tip fins. To make room for the slot, the pins went from 5 to 7 mm tall and the frame grew 2 mm to match. The pins are 9.6 mm longer, and the board and label grew to match. The lock bar is unchanged. This version is checked in CAD but not printed yet.
- **2026-12-14:** the keeper-rod G2-16 was printed and worked well, using a thin brass rod (diameter not measured) as the keeper.
- **2026-12-15:** v1 G8-64 printing (gold silk pins, red silk and blue marker pins, white frame, bar and board). v2 and v3 designed and tested on rendered photos; the G2-16 v3's multi-colour parts (`print/g2-16-v3-A1.3mf`) are ready to print as the first real test of the colour code.
- **2026-12-15 (evening):** the first real photos of the G2-16 v3 read (see [v3 Ruler](#v3-ruler-no-paper)) once the reader handled the lock bar on backwards and the real filament colours.
- **2026-12-16:** the lock bar is keyed: a 3 mm peg under its 0 end and a hole in that end of the frame (`key_*` in `generate.py`). Rebuilt everything; assemblies show no interferences. A frame printed before this needs one 1/8 in hole (see Assembly).
- **2026-12-17:** first PETG coded pins (black, red, blue, yellow), photographed in the 8" frame under its lock bar (no wingnuts): every colour read, 10 and 11 pins read with matches 0.91 to 0.97, and the steps between the 11 pins agree with their ends measured in the photo to within 0.15 mm. Two full-size photos of it (EXIF: 24 mm at 2x, so 48 mm) give the same curve to within 0.19 mm (most lanes within 0.1); one reads every pin 0.45 mm further out than the other, which the unclamped bar can account for (its tongue is 0.4 mm narrower than the window). With only a few pins in, the reader picked the wrong way round for the bar; it now goes by the camera fit and the bands' match summed over the lanes, so empty lanes don't count.
- **Still to confirm by printing:**
  - The 1 mm crown on the full-size lock bar, which should make the middle pins grip as hard as the end ones.
  - Accuracy on a real surface of known shape (v3 photos read consistently; v1's corner targets are still tested only on simulated photos).
- **Reference:** the idea started from MakerWorld model 478612, a contour gauge copy tool. Nothing here is taken from its files.
