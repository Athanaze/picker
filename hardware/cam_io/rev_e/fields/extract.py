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


def check_receptacle(fp):
    """Check the physical landing order on the component side, opening down."""
    if not fp or fp.GetFPIDAsString() != "cam_io:USB_C_SHOUHAN_TYPE-C-16P-QTWT":
        raise ValueError("J1 must use the C5187472 side-entry footprint")
    # C5187472 has 12 lands for the 16 contacts. Each outer power land
    # serves two pins. Check by physical order, independently of the symbol.
    contacts = []
    shields = []
    for pad in fp.Pads():
        if pad.GetAttribute() == pcb.PAD_ATTRIB_NPTH:
            continue
        if pad.GetAttribute() != pcb.PAD_ATTRIB_SMD or not pad.IsOnLayer(pcb.F_Cu):
            raise ValueError("J1 requires front SMT lands for both contacts and shield")
        delta = mm(pad.GetPosition() - fp.GetPosition())
        net = pad.GetNetname().lstrip("/")
        if abs(delta[0]) > 4:
            shields.append(net)
        else:
            contacts.append((delta[0], delta[1], pad.GetNumber(),
                             "NC" if net.startswith("unconnected-") else net))
    if shields != ["GND"] * 4:
        raise ValueError(f"J1 requires four grounded shield feet, found {shields}")
    contacts.sort()
    expected = ["GND", "VBUS", "NC", "CC1", "USB_DM", "USB_DP",
                "USB_DM", "USB_DP", "NC", "CC2", "VBUS", "GND"]
    if [net for x, y, pin, net in contacts] != expected:
        raise ValueError(f"J1 contact order disagrees with C5187472: {contacts}")
    names = "A1B12 A4B9 B8 A5 B7 A6 A7 B6 A8 B5 B4A9 B1A12".split()
    if [pin for x, y, pin, net in contacts] != names:
        raise ValueError("Check USB pin labels before calculating orientation-specific skew")
    xs = [-3.2, -2.4, -1.75, -1.25, -.75, -.25, .25, .75, 1.25, 1.75, 2.4, 3.2]
    for (x, y, pin, net), nominal in zip(contacts, xs):
        # The outer four lands are shortened next to the two locator holes.
        row_y = -2.335 if abs(nominal) > 2 else -2.31
        if abs(x-nominal) > .005 or abs(y-row_y) > .005:
            raise ValueError(f"J1.{pin} outside the intended contact row")


def check_usb_pins(board):
    """Review the named pad nets and pull values, independent of USB geometry."""
    expected = {
        "R1": ("5k1", {"1": "CC1", "2": "GND"}),
        "R2": ("5k1", {"1": "CC2", "2": "GND"}),
        "R3": ("4k7", {"1": "BOOT", "2": "USB_DP"}),
        "SW1": ("BOOT", {"1": "+3V3", "2": "BOOT"}),
        "U1": ("CH32X035G8R6", {"2": "USB_DM", "3": "USB_DP", "6": "+3V3", "7": "GND"}),
        "D1": ("SRV05-4", {"1": "USB_DM", "2": "GND", "5": "+3V3", "6": "USB_DP"}),
    }
    check_receptacle(board.FindFootprintByReference("J1"))
    for ref, (value, pins) in expected.items():
        fp = board.FindFootprintByReference(ref)
        if not fp or fp.GetValue() != value:
            raise ValueError(f"{ref}: expected {value}")
        for num, net in pins.items():
            nets = [pad.GetNetname().lstrip("/") for pad in fp.Pads() if pad.GetNumber() == num]
            if not nets or set(nets) != {net}:
                raise ValueError(f"{ref}.{num}: expected {net}, got {nets}")


def extract(path):
    # Validate the physical stack independently of the board's filename.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"design/scripts"))
    from sexp import find, findall, load
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    design = load(path)
    if find(find(design, "title_block"), "rev")[1] != "E5":
        raise ValueError("Check that the PCB and field report cover the same revision")
    stack = find(find(design, "setup"), "stackup")
    actual = [(x[1], find(x, "thickness")[1], (find(x, "epsilon_r") or [None, None])[1])
              for x in findall(stack, "layer") if find(x, "thickness")]
    if actual != [
        ("F.Mask", .01, None), ("F.Cu", .035, None), ("dielectric 1", .2104, 4.4),
        ("In1.Cu", .0152, None), ("dielectric 2", 1.065, 4.5),
        ("In2.Cu", .0152, None), ("dielectric 3", .2104, 4.4),
        ("B.Cu", .035, None), ("B.Mask", .01, None),
    ]:
        raise ValueError("Changed copper or dielectric stack. Revisit the field model.")
    board = pcb.LoadBoard(str(path))
    if board.GetCopperLayerCount() != 4:
        raise ValueError("Rev E5 requires four copper layers and two internal references")
    layers = {pcb.F_Cu:'F', pcb.In1_Cu:'I1', pcb.In2_Cu:'I2', pcb.B_Cu:'B'}
    check_usb_pins(board)
    tracks = board.Tracks()
    zones = [z for z in board.Zones() if not z.GetIsRuleArea()]
    refill = any(z.GetFilledPolysList(l).OutlineCount()==0
                 for z in zones for l in layers if z.IsOnLayer(l))
    if refill:
        pcb.ZONE_FILLER(board).Fill(board.Zones())
    polygons, usb, rear_usb, pads, signal_vias = [], [], [], [], []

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
                    if layer==pcb.F_Cu and name in ('USB_DP','USB_DM'):
                        pads.append([name, fp.GetReference(), pad.GetNumber(), mm(pad.GetPosition())])
        for i in range(len(tracks)):
            item = tracks[i]
            if not item.IsOnLayer(layer):
                continue
            name = item.GetNetname().lstrip('/')
            if name in ('USB_DP','USB_DM'):
                if item.Type()==pcb.PCB_VIA_T:
                    if layer==pcb.F_Cu:
                        signal_vias.append((name, mm(item.GetPosition())))
                elif item.Type()==pcb.PCB_TRACE_T:
                    if layer not in (pcb.F_Cu, pcb.B_Cu):
                        raise ValueError("Unsupported inner USB segment")
                    (usb if layer==pcb.F_Cu else rear_usb).append((name,mm(item.GetStart()),mm(item.GetEnd()),item.GetWidth()/1e6))
                else:
                    raise ValueError('USB model requires straight segments')
            if item.Type()==pcb.PCB_VIA_T:
                item = pcb.Cast_to_PCB_VIA(item)
            shape = pcb.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(shape,layer,0,1000,pcb.ERROR_INSIDE)
            emit(item,layer,shape)

    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError("PCB changed during extraction")
    return dict(copper=polygons,usb=usb,rear_usb=rear_usb,signal_vias=signal_vias,pads=pads,kicad=pcb.GetBuildVersion(),refill=refill,
                sha256=digest,
                thickness=board.GetDesignSettings().GetBoardThickness()/1e6)


if __name__ == '__main__':
    print(json.dumps(extract(Path(sys.argv[1])),separators=(',',':')))
