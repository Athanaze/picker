"""Export copper geometry to stdout with KiCad's Python. Never save the board."""
import hashlib
import json
from pathlib import Path
import sys

import pcbnew as pcb

def mm(v):
    return [v.x/1e6,v.y/1e6]


def ring(shape):
    return [mm(shape.CPoint(i)) for i in range(shape.PointCount())]


def extract(path):
    board = pcb.LoadBoard(str(path))
    layers = {pcb.F_Cu:'F', pcb.B_Cu:'B'}
    tracks = board.Tracks()
    zones = [z for z in board.Zones() if not z.GetIsRuleArea()]
    refill = any(z.GetFilledPolysList(l).OutlineCount()==0
                 for z in zones for l in layers if z.IsOnLayer(l))
    if refill:
        pcb.ZONE_FILLER(board).Fill(board.Zones())
    polygons, usb, pads = [], [], []

    def emit(item,layer,shapes):
        for n in range(shapes.OutlineCount()):
            outer = ring(shapes.Outline(n))
            holes = [ring(shapes.Hole(n,j)) for j in range(shapes.HoleCount(n))]
            if len(outer)>=3:
                polygons.append((layers[layer],item.GetNetname().lstrip('/'),outer,holes))

    for layer in layers:
        for zone in zones:
            if zone.IsOnLayer(layer):
                emit(zone,layer,zone.GetFilledPolysList(layer))
        for fp in board.Footprints():
            for pad in fp.Pads():
                if pad.IsOnLayer(layer) and pad.GetAttribute()!=pcb.PAD_ATTRIB_NPTH:
                    emit(pad,layer,pad.GetEffectivePolygon(layer))
                    name = pad.GetNetname().lstrip('/')
                    if name in ('USB_DP','USB_DM'):
                        pads.append([name, fp.GetReference(), pad.GetNumber(), mm(pad.GetPosition())])
        for i in range(len(tracks)):
            item = tracks[i]
            if not item.IsOnLayer(layer):
                continue
            name = item.GetNetname().lstrip('/')
            if name in ('USB_DP','USB_DM'):
                if item.Type()!=pcb.PCB_TRACE_T or layer!=pcb.F_Cu:
                    raise ValueError('USB model requires straight top-side tracks')
                usb.append((name,mm(item.GetStart()),mm(item.GetEnd()),item.GetWidth()/1e6))
            if item.Type()==pcb.PCB_VIA_T:
                item = pcb.Cast_to_PCB_VIA(item)
            shape = pcb.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(shape,layer,0,1000,pcb.ERROR_INSIDE)
            emit(item,layer,shape)

    return dict(copper=polygons,usb=usb,pads=pads,kicad=pcb.GetBuildVersion(),refill=refill,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                thickness=board.GetDesignSettings().GetBoardThickness()/1e6)


if __name__ == '__main__':
    print(json.dumps(extract(Path(sys.argv[1])),separators=(',',':')))
