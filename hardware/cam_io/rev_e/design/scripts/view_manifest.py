"""Tie the four KiCad renders to the board, models, parts and render settings."""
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
    if len(models) != 137:
        raise ValueError("Check every placement for a relative 3D model reference")
    sources += [DESIGN / f for f in sorted(set(models))]
    sources += [ROOT / "media" / (name + ".png") for name in ("top", "back", "assembled", "ports")]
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
