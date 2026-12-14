#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p ../media
# KiCad can silently omit an unavailable model. Verify the exact assembly first.
PYTHONPATH=../sourcing python3 -B - <<'PY'
import json
from pathlib import Path
from catalog import PADS, read_bom
from placement import verify
from sexp import findall

placements = verify(read_bom(), json.loads(PADS.read_text()))
for ref, fp in placements.items():
    models = findall(fp, "model")
    if len(models) != 1:
        raise ValueError(f"{ref} needs one STEP model")
    path = Path(models[0][1].replace("${KIPRJMOD}", str(Path.cwd())))
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{ref} missing STEP model {path}")
print(f"Found all {len(placements)} assembly models")
PY
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
render_board() {
    local name=$1 w=$2 h=$3 zoom=$4
    shift 4
    kicad-cli pcb render --quality high --width "$w" --height "$h" --zoom "$zoom" --use-board-stackup-colors --output "$work/E4-$name.png" "$@" cam_io.kicad_pcb
}
render_board top 1980 1840 .86 --light-side .29 --light-side-elevation 70
render_board back 1980 1840 .86 --light-side .29 --light-side-elevation 70 --side bottom
render_board assembled 2048 1450 .836 --rotate '-33,0,-24' --pan '0,.15,0' --light-camera .37 --light-top .54 --light-side .35 --light-side-elevation 66
render_board ports 2048 1450 .97 --rotate '-57,0,-161' --light-camera .39 --light-top .59 --light-side .29 --light-side-elevation 65
python3 -B scripts/template.py --write
mv "$work"/E4-{top,back,assembled,ports}.png ../media/
python3 -B scripts/illustrate.py
python3 -B scripts/copper_preview.py
python3 -B scripts/view_manifest.py --write
