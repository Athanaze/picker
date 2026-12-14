"""Read the four copper layers, pads, drills and outline with KiCad's Python."""
from pathlib import Path
import importlib.util
import json
import sys

import pcbnew as pcb

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("fields", here.parent / "fields/extract.py")
fields = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fields)
mm = fields.mm
path = here.parents[1] / "design/cam_io.kicad_pcb"
data = fields.extract(path)
board = pcb.LoadBoard(str(path))
pads, holes = {}, []
for fp in board.Footprints():
    for pad in fp.Pads():
        dx, dy = mm(pad.GetDrillSize())
        xy = mm(pad.GetPosition())
        if round(pad.GetOrientationDegrees() / 90) % 2:
            dx, dy = dy, dx
        if dx:
            holes.append([xy, dx, dy, pad.GetAttribute() != pcb.PAD_ATTRIB_NPTH])
        if pad.GetNumber():
            poly = pad.GetEffectivePolygon(pcb.F_Cu)
            key = fp.GetReference() + "." + pad.GetNumber()
            pads[key] = fields.ring(poly.Outline(0))
tracks = board.Tracks()
for i in range(len(tracks)):
    item = tracks[i]
    if item.Type() == pcb.PCB_VIA_T:
        via = pcb.Cast_to_PCB_VIA(item)
        d = via.GetDrillValue() / 1e6
        holes.append([mm(via.GetPosition()), d, d, True])
outline = pcb.SHAPE_POLY_SET()
if not board.GetBoardPolygonOutlines(outline,False) or outline.OutlineCount() != 1:
    raise ValueError("Expected one contiguous board")
if outline.HoleCount(0) and '--cutouts' not in sys.argv:
    raise ValueError("Request cutouts and include them in the thermal mask")
if '--cutouts' in sys.argv:
    data['cutouts'] = [fields.ring(outline.Hole(0,i)) for i in range(outline.HoleCount(0))]
print(json.dumps(dict(data, holes=holes, pads=pads, edge=fields.ring(outline.Outline(0)))))
