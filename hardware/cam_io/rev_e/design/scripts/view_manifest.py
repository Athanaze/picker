"""Verify the E4 gallery against its board, models, schematic and fabrication archive."""
import argparse
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DESIGN = ROOT / "design"
MANIFEST = ROOT / "media/render-inputs.sha256"


def manifest():
    pcb = DESIGN / "cam_io.kicad_pcb"
    sources = [pcb, DESIGN / "scripts/render.sh", DESIGN / "production/bom_jlcpcb.csv",
               DESIGN / "production/cpl_jlcpcb.csv"]
    models = re.findall(r'\(model "\$\{KIPRJMOD\}/([^"]+)"', pcb.read_text())
    if len(models) != 141:
        raise ValueError("Check every placement for a relative 3D model reference")
    sources += [DESIGN / f for f in sorted(set(models))]
    sources += [DESIGN / "cam_io.kicad_sch", DESIGN / "production/schematic.pdf",
                DESIGN / "production/cam_io.step", DESIGN / "production/cam_io_E4_gerbers.zip"]
    sources += [DESIGN / "scripts" / name for name in ("template.py", "illustrate.py", "copper_preview.py")]
    gallery = ROOT / "media"
    images = {gallery / f"E4-{name}.png" for name in
              ("top", "back", "assembled", "ports", "guide", "references", "copper", "planes")}
    images |= {gallery / "E4-mounting.svg", gallery / "E4-switch.svg", gallery / "E4-usb.svg"}
    actual = {p for p in gallery.iterdir() if p.suffix.lower() in (".svg", ".png", ".jpg", ".webp", ".jpeg")}
    if actual != images:
        raise SystemExit(f"Unexpected or missing gallery files: {sorted(actual ^ images)}")
    sources += sorted(images)
    return "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(ROOT)}\n"
                   for f in sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Record immediately after rendering")
    args = parser.parse_args()
    data = manifest()
    if args.write:
        MANIFEST.write_text(data)
    elif data != MANIFEST.read_text():
        raise SystemExit("Board, models, render settings or images changed. Run bash design/scripts/render.sh")
    print(f"Verified {len(data.splitlines())} render input and image hashes")
