"""Offline mass and moment estimates for both five-sector light configurations."""
import argparse
from collections import Counter
import csv
from math import fsum
from pathlib import Path
import struct

from shapely import unary_union
import check_artwork as art

# Planning assumptions. Replace with measured masses and actual installed lever arm.
SECTORS = 5
LEVER_M = .50
GRAVITY = 9.80665
FR4, COPPER, MASK, SOLDER, ABS = 1.85, 8.96, 1.20, 7.40, 1.04  # g/cm³
VIA_MM, STENCIL_MM, SOLIDS = .018, .12, .50
PART_G = {'C516132': .015, 'C17887': .009}
NYLON_G = (3., 4.)  # 10 sets of short or long screws, washers, nuts
WIRING_G = 12.  # soldered jumpers, strain relief and moving feed


def mesh(name):
    """Signed volume of closed, consistently oriented binary STL in cm³."""
    data = (Path('diffuser') / (name + '.stl')).read_bytes()
    count, = struct.unpack_from('<I', data, 80)
    art.check(len(data) == 84 + 50*count, name + ' STL size')
    edges, terms = Counter(), []
    for tri in struct.iter_unpack('<12fH', data[84:]):
        a, b, c = tri[3:6], tri[6:9], tri[9:12]
        edges.update(((a,b), (b,c), (c,a)))
        terms.append(sum(a[i]*(b[i-2]*c[i-1]-b[i-1]*c[i-2]) for i in range(3)))
    volume = fsum(terms)/6000
    art.check(volume > 0 and all(n == edges[v,u] == 1 for (u,v),n in edges.items()),
              name + ' STL winding or closure')
    return volume


def report():
    plots = art.archive()
    profile = art.profile(plots['Edge_Cuts'])
    holes = unary_union(plots['PTH'] + plots['NPTH'])
    board = profile.difference(holes)

    def area(key):
        shapes = [art.plotted(p) for obj in plots[key] for p in obj.to_primitives()]
        return board.intersection(unary_union(shapes)).area

    layers = art.findall(art.find(art.find(art.load(art.PCB), 'setup'), 'stackup'), 'layer')
    thick = {layer[1]: float(art.find(layer, 'thickness')[1]) for layer in layers
             if art.findall(layer, 'thickness')}
    core = thick['dielectric 1']
    sides = ['F','B']
    foil = [area(s+'_Cu') for s in sides]
    cu = sum(a*thick[s+'.Cu'] for s,a in zip(sides, foil))
    mask = sum((board.area-area(s+'_Mask'))*thick[s+'.Mask'] for s in sides)
    # Treat PTH plot radii as finished. Plating displaces FR-4 in the core.
    barrel = core * sum(h.buffer(VIA_MM).area-h.area for h in plots['PTH'])
    paste = area('F_Paste') * STENCIL_MM * SOLIDS
    with (art.FAB/'BOM.csv').open() as f:
        parts = {r['LCSC Part #']:len(r['Designator'].split(',')) for r in csv.DictReader(f)}
    art.check(parts == {'C516132':15,'C17887':5}, 'Review part masses')
    laminate = (board.area*core-barrel)*FR4/1000
    copper = (cu+barrel)*COPPER/1000
    other = (mask*MASK + paste*SOLDER)/1000 + sum(parts[k]*v for k,v in PART_G.items())
    boards = SECTORS*(laminate + copper + other)
    hoop, short, tall, cover = [mesh(p) for p in ('alignment','spacer-3','spacer-12','diffuser')]
    variants = [('Exposed', 10*short, 0., NYLON_G[0]), ('Diffused', 10*tall, cover, NYLON_G[1])]
    rows = []
    for label, spacers, panel, fasteners in variants:
        plastic = ABS*(hoop + spacers + panel)
        grams = boards + plastic + fasteners + WIRING_G
        moment = grams/1000 * LEVER_M
        rows.append(f'| {label} | {boards:.1f} | {plastic:.1f} | {fasteners:g} | {WIRING_G:g} | '
                    f'**{grams:.1f}** | **{moment*GRAVITY:.3f}** | {moment*100:.2f} |')
    return f"""# Added load on the camera arm

Planning estimates for the [two mounting options](diffuser/README.md). The static bending moment at the pitch pivot assumes the entire added load acts {LEVER_M*100:g} cm horizontally from the axis. The camera, arm and any bracket attaching the hoop to the camera are **extra**.

| Ring | Five populated PCBs (g) | ABS (g) | Nylon (g) | Wiring (g) | Total (g) | N·m | kgf·cm |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(rows)}

## Where the mass comes from

* One sector has {board.area:.1f} mm² of board after drills and {foil[0]:.1f} / {foil[1]:.1f} mm² of front / back copper. The [Gerbers](fabrication/Gerbers.zip) and [KiCad stack](ring.kicad_pcb) give {laminate:.2f} g of laminate and {copper:.2f} g of copper per sector at the assumed densities. Allow {other:.2f} g more per sector for mask, reflow solder and [components](fabrication/BOM.csv). Legend ink and surface finish are omitted.
* Closed STL volumes give {hoop:.2f} cm³ for the alignment hoop, {10*short:.2f} or {10*tall:.2f} cm³ for ten spacers and {cover:.2f} cm³ for the optional diffuser. Assume solid ABS. The optical test strip stays off the arm.
* Adjustable estimates in [mass.py](mass.py) use g/cm³ of {FR4:g} for FR-4, {COPPER:g} for copper, {MASK:g} for mask, {SOLDER:g} for solder and {ABS:g} for ABS. Assume {VIA_MM*1000:g} µm via walls and {STENCIL_MM*1000:g} µm paste deposits with {SOLIDS:.0%} metal by volume. Allow {PART_G['C516132']*1000:g} mg per LED and {PART_G['C17887']*1000:g} mg per resistor. Nylon includes ten screws, ten nuts and twenty washers. Wiring covers hand-soldered links, strain relief and moving cable.

**Weigh the finished assembly before mounting it.** Include the bracket and find the actual centre of mass. Add each mass in kg × {GRAVITY} m/s² × horizontal distance in metres to the existing [boom](../mechanical/cam_arm_hyperboloid/README.md) moment. Every additional 10 g at this reach adds {LEVER_M:.2f} kgf·cm. Model the cable along its route and check balance, accelerations and continuous servo load separately. These estimates do not establish a safe payload.

Run `python3 mass.py --write` from the ring directory to regenerate, or `python3 mass.py` to verify offline.
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    path = Path(__file__).with_suffix('.md')
    if parser.parse_args().write:
        path.write_text(report(), encoding='utf-8')
    else:
        art.check(path.read_text(encoding='utf-8') == report(), 'Regenerate mass.md')
    print('Five-sector mass and pitch moment estimates match the plots, BOM and STL files.')
