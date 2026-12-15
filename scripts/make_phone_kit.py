#!/usr/bin/env python3
"""Pack the phone kit: phone-kit/printable-gauges-phone-kit.zip, made from the repository's own files.

  python3 make_phone_kit.py

It holds phone-kit/INSTRUCTIONS.md, the reader (scripts/read_gauge.py, pincode.py), scripts/profile_to_part.py
and every gauge's data file (print/paper/*_board.json), in the same folders, so the scripts run from the unzipped
folder. The files keep a fixed date, so the zip only changes when one of them does. Run it after changing any of
them (build.sh does).
"""
import pathlib, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
KIT = ROOT / "phone-kit"
OUT = KIT / "printable-gauges-phone-kit.zip"
FILES = [(KIT / "INSTRUCTIONS.md", "INSTRUCTIONS.md")]
FILES += [(ROOT / "scripts" / f, f"scripts/{f}") for f in ("read_gauge.py", "pincode.py", "profile_to_part.py")]
FILES += [(p, f"print/paper/{p.name}") for p in sorted((ROOT / "print" / "paper").glob("*_board.json"))]


def main():
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for src, name in FILES:
            info = zipfile.ZipInfo(f"printable-gauges-phone-kit/{name}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.endswith(".py") else 0o644) << 16
            z.writestr(info, src.read_bytes())
    print(f"wrote {OUT.relative_to(ROOT)}: {len(FILES)} files, {OUT.stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
