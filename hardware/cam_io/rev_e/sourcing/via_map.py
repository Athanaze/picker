"""Render Rev E4 plugging instructions from the archived KiCad Excellon files."""
import argparse
import hashlib
from pathlib import Path
import re
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PRODUCTION = HERE.parent / 'design' / 'production'
ZIP = PRODUCTION / 'cam_io_E4_gerbers.zip'
OUTPUT = HERE / 'plugged-vias.svg'


def drills(raw, plated):
    """Read absolute metric coordinates and G85 slots, retaining the KiCad tool roles."""
    header, body = raw.decode('ascii').split('%')
    if '\nMETRIC\n' not in header or '\nG90\n' not in body:
        raise ValueError('Expected absolute metric Excellon')
    tools = {}
    role = None
    for line in header.splitlines():
        if 'TA.AperFunction,' in line:
            role = line.split(',')[-1]
        elif line.startswith('T'):
            tool, size = line.split('C')
            if role not in ('ViaDrill', 'ComponentDrill') or tool in tools:
                raise ValueError(line)
            tools[tool] = role, float(size)
            role = None
    xy = r'X([0-9.]+)Y([0-9.]+)'
    for line in body.splitlines():
        if line.startswith('T'):
            role, size = tools[line]
        elif line and line not in ('G90', 'G05', 'M30'):
            cut = re.fullmatch(xy + '(?:G85' + xy + ')?', line)
            if not cut:
                raise ValueError(line)
            points = tuple(float(p) for p in cut.groups() if p is not None)
            via = role == 'ViaDrill'
            if via != (size == .3) or via and (not plated or len(points) != 2):
                raise ValueError('Only Ø0.300 mm plated round vias may be plugged')
            group = 'via' if via else ('pth' if plated else 'npth')
            yield group, size, points


def render(*, check_audit=True):
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    if check_audit:
        audit = (PRODUCTION / 'artwork-audit.txt').read_text()
        if f'{digest} {ZIP.name}' not in audit or '342 plugged Ø0.300 mm vias' not in audit:
            raise ValueError('Rebuild and audit the Rev E4 fabrication archive first')
    with ZipFile(ZIP) as archive:
        holes = [h for name in ('PTH', 'NPTH')
                 for h in drills(archive.read(f'cam_io-{name}.drl'), name == 'PTH')]
    round_pth = sum(g == 'pth' and len(xy) == 2 for g, _, xy in holes)
    slots = sum(g == 'pth' and len(xy) == 4 for g, _, xy in holes)
    if (len(set(holes)) != 409 or len(holes) != 409 or
            [sum(h[0] == g for h in holes) for g in ('via', 'pth', 'npth')] != [342, 58, 9] or
            (round_pth, slots) != (55, 3)):
        raise ValueError('Hole count changed. Review Rev E4 map and instructions.')
    locators = sorted(xy for group, size, xy in holes if group == 'npth' and size == .70)
    if locators != [(28.61, 5.44), (34.39, 5.44)]:
        raise ValueError('Check the J1 locator drills and inset.')
    # Coordinates in mm, origin at lower left. The same geometry is reused in the inset.
    marks = []
    for group, size, (x, y, *end) in holes:
        if group == 'via':
            marks.append(f'<circle cx="{x:g}" cy="{y:g}" r=".15" fill="#b42318" stroke="#f45137" stroke-width=".22"/>')
        elif end:
            marks.append(f'<path d="M{x:g} {y:g}L{end[0]:g} {end[1]:g}" stroke="#234266" stroke-width="{size:g}" stroke-linecap="round"/>')
        else:
            color = '#234266' if group == 'pth' else '#acbac7'
            marks.append(f'<circle cx="{x:g}" cy="{y:g}" r="{size/2:g}" fill="{color}"/>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1536" height="1272" viewBox="0 0 1536 1272">
<title>Cam IO Rev E4 • Solder mask plugging map</title>
<desc>Top view. Plug the 342 red vias of 0.300 mm drill diameter only. All 58 plated component holes and slots and 9 unplated holes must stay open.</desc>
<defs>
<g id="drills">
{chr(10).join(marks)}
</g>
<clipPath id="detail"><rect x="1102" y="765" width="396" height="288" rx="8"/></clipPath>
</defs>
<rect width="1536" height="1272" fill="white"/>
<g font-family="DejaVu Sans, sans-serif" fill="#132d48">
<rect width="1536" height="136" fill="#132d48"/>
<text x="52" y="65" font-size="46" font-weight="bold" fill="white">Via plugging map</text>
<text x="54" y="108" font-size="23" fill="#d4e3f1">Cam IO   /   Rev E4   /   Component side   /   98 × 96 mm</text>
<text x="1482" y="79" font-size="26" fill="white" text-anchor="end">Fabrication reference only</text>
<text x="546" y="179" font-size="20" text-anchor="middle">J2   •   12 V input edge</text>
<g transform="translate(56 1160) scale(10 -10)">
<rect width="98" height="96" rx="2" fill="#f4f7fa" stroke="#607a90" stroke-width=".2"/>
<use xlink:href="#drills"/>
<rect x="26" y=".55" width="11" height="8" fill="none" stroke="#487da2" stroke-width=".15" stroke-dasharray=".6 .3"/>
</g>
<text x="371" y="1191" font-size="19" text-anchor="middle">J1   •   USB-C</text>
<path d="M1070 200V1160" stroke="#ced8e1" stroke-width="2"/>
<g font-size="22">
<circle cx="1118" cy="224" r="10" fill="#b42318" stroke="#f45137" stroke-width="5"/>
<text x="1145" y="233" fill="#b42318" font-size="27" font-weight="bold">Plug 342 vias</text>
<text x="1104" y="276">Ø0.300 mm drill only</text>
<text x="1104" y="310">Fill with solder mask ink.</text>
<text x="1104" y="344">Cover both faces.</text>
<path d="M1102 382H1498" stroke="#ced8e1" stroke-width="2"/>
<circle cx="1118" cy="430" r="11" fill="#234266"/>
<text x="1145" y="439" font-size="25" font-weight="bold">Keep 58 PTH open</text>
<text x="1104" y="483">{round_pth} round holes</text>
<text x="1104" y="517">{slots} slots at J2</text>
<circle cx="1118" cy="582" r="11" fill="#acbac7"/>
<text x="1145" y="591" font-size="25" font-weight="bold">Keep 9 NPTH open</text>
<text x="1104" y="633">Mounting, tooling and</text>
<text x="1104" y="667">Ø0.70 mm USB locator holes</text>
<text x="1104" y="745" font-weight="bold">J1   /   Top view, enlarged</text>
<g clip-path="url(#detail)">
<rect x="1102" y="765" width="396" height="288" fill="#f4f7fa"/>
<use xlink:href="#drills" transform="translate(166 1072.8) scale(36 -36)"/>
</g>
<text x="1104" y="1102" font-size="19">Red marks enlarged for clarity.</text>
<text x="1104" y="1135" font-size="19">Use drill files for dimensions.</text>
</g>
<path d="M56 1210H1498" stroke="#ced8e1" stroke-width="2"/>
<text x="56" y="1248" font-family="DejaVu Sans Mono, monospace" font-size="18">{ZIP.name}   /   SHA-256   {digest}</text>
</g>
</svg>
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Regenerate the SVG')
    args = parser.parse_args()
    image = render()
    if args.write:
        OUTPUT.write_text(image, encoding='utf-8')
    elif image != OUTPUT.read_text(encoding='utf-8'):
        raise SystemExit('Stale map. Review artwork, then run via_map.py --write.')
    print('Verified 342 vias, 58 component holes including 3 slots and 9 NPTH.')
