"""Read the KiCad board with the system Python used by the fields check."""
import json
import sys
from pathlib import Path

import pcbnew as pcb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fields"))
from extract import extract, mm

path = Path(sys.argv[1])
data = extract(path)
board = pcb.LoadBoard(str(path))
pads = {}
holes = []
for fp in board.Footprints():
    for pad in fp.Pads():
        net = pad.GetNetname().lstrip("/")
        if not net:
            continue
        xy = mm(pad.GetPosition())
        ref = fp.GetReference() + "." + pad.GetNumber()
        dx, dy = mm(pad.GetDrillSize())
        if round(pad.GetOrientationDegrees() / 90) % 2:
            dx, dy = dy, dx
        pads[ref] = (net, xy, min(mm(pad.GetSize())))
        if dx and dy and pad.GetAttribute() != pcb.PAD_ATTRIB_NPTH:
            holes.append((net, xy, dx, dy, ref))

tracks = board.Tracks()
for i in range(len(tracks)):
    t = tracks[i]
    if t.Type() != pcb.PCB_VIA_T:
        continue
    via = pcb.Cast_to_PCB_VIA(t)
    d = via.GetDrillValue() / 1e6
    holes.append((via.GetNetname().lstrip("/"), mm(via.GetPosition()), d, d, None))
print(json.dumps(dict(data, holes=holes, pads=pads), separators=(",", ":")))
