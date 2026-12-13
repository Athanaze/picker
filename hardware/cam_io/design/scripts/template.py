"""Rev C paper fit check from released drill and placement coordinates."""
import argparse
import csv
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"sourcing"))
from via_map import PRODUCTION, ZIP, drills

OUT = ROOT/"media/mounting.svg"


def drawing():
    with ZipFile(ZIP) as fab:
        bores = [xy for _,diam,xy in drills(fab.read("cam_io-NPTH.drl"), False) if diam==3.2]
    if sorted(bores) != [(15,4),(15,86),(94,4),(94,86)]:
        raise ValueError("Recheck mounting dimensions")
    with (PRODUCTION/"cpl_jlcpcb.csv").open(encoding="utf-8-sig") as f:
        at = {r["Designator"]: (float(r["Mid X"][:-2]), 96-float(r["Mid Y"][:-2]))
              for r in csv.DictReader(f)}
    if abs(at["J2"][0]+2.35-54.70)>.001 or abs(at["J2"][1]-10.60-4.08)>.001:
        raise ValueError("Recheck jack position")
    # One SVG unit is one mm on paper. Hole and board outlines use stroke centres.
    s = ['''<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">
<title>Camera controller Rev C mounting template, A4 actual size</title>
<rect width="210" height="297" fill="white"/>
<g font-family="DejaVu Sans,sans-serif" fill="#132d48">
<text x="18" y="23" font-size="7.2" font-weight="bold">Camera controller   /   Mounting template</text>
<text x="18" y="33" font-size="3.8">PICKER    •    REV C    /    Component side    /    All dimensions in mm</text>
<path d="M18 39H192" stroke="#136958" stroke-width=".45"/>
<g transform="translate(56 74)" font-size="3" text-anchor="middle">
<rect width="98" height="96" rx="2" fill="white" stroke="#132d48" stroke-width=".25"/>
<path d="M0 6H98" stroke="#aa4d15" stroke-width=".25" stroke-dasharray="1 1"/>
<text x="80" y="4.3" fill="#924015" font-size="2.5">6 mm extension</text>
<path d="M49.2 4.08V-20.92H60.2V4.08Z" fill="#fce8d9" stroke="#aa4d15" stroke-width=".25"/>
<text x="54.7" y="-24" fill="#924015">Ø11 plug</text>
<path d="M54.7 -20.92V13" stroke="#aa4d15" stroke-width=".18" stroke-dasharray="2 1"/>
<text x="54.7" y="16">J2</text>
<path d="M0 100V107M98 100V107M0 104H98M103 0H110M103 96H110M107 0V96" fill="none" stroke="#132d48" stroke-width=".18"/>
<text x="49" y="102.6">98</text><text transform="translate(105.5 48) rotate(-90)">96</text>
<text x="49" y="40" font-size="4.5" font-weight="bold">Camera IO   /   Rev C</text>
<text x="49" y="48">4 × Ø3.2   •   M3 mounts</text>
<text x="49" y="54">79 horizontal   ×   82 vertical</text>
<text x="49" y="65" font-size="2.8" fill="#136958">USB-C cable enters from above</text>
<text x="49" y="70" font-size="2.8" fill="#136958">Keep Q1 insulated and allow for airflow.</text>''']
    for x,y in bores:
        s.append(f'<g transform="translate({x} {96-y})" fill="none" stroke="#132d48" stroke-width=".18">'
                 '<circle r="1.6"/><path d="M-3 0H3M0 -3V3"/></g>')
    for j in (3,4):
        x,y=at[f"J{j}"]
        for dx in (-1.75,1.75):
            s.append(f'<path d="M{x+dx} {y-4.65}v-25" stroke="#6eb3a4" stroke-width="2.5"/>')
        s.append(f'<text x="{x}" y="{y+5.3}">J{j}</text>')
    for ref,label in (("J1","USB-C"),("SW1","BOOT"),("SW2","RESET")):
        x,y=at[ref]
        s.append(f'<circle cx="{x}" cy="{y}" r="1" fill="#136958"/>'
                 f'<text font-size="2.4" x="{x}" y="{y-3}">{label}</text>')
    for i in range(5,15):
        x,y=at[f"J{i}"]
        s.append(f'<circle cx="{x}" cy="{y}" r=".9" fill="#136958"/>'
                 f'<text x="{x+(-6 if i<7 else 6)}" y="{y+1}">J{i}</text>')
    s.append('''</g>
<g font-size="3.7">
<text x="18" y="194" font-size="4.6" font-weight="bold">Check print scale first</text>
<text x="18" y="203">Print on A4 at actual size (100%). Turn off “fit to page” and page headers.</text>
<text x="18" y="210">Measure the line below and the 98 × 96 outline before transferring hole centres.</text>
<path d="M18 217V223M118 217V223M18 220H118" fill="none" stroke="#132d48" stroke-width=".3"/>
<text x="123" y="221">100 mm</text>
<text x="18" y="237" font-size="4.6" font-weight="bold">Fit on the robot</text>
<text x="18" y="246">Measure from the lower left. Hole centres are at X = 15 and 94, Y = 4 and 86.</text>
<text x="18" y="253">The dashed line marks the previous edge. Cut along the outer solid line.</text>
<text x="18" y="260">The coloured paths show straight wires and a nominal DC plug. Allow extra</text>
<text x="18" y="267">space for strain relief. Dots show placement references only. For actual body</text>
<text x="18" y="274">envelopes and connector heights, use the STEP assembly.</text>
</g></g></svg>
''')
    return '\n'.join(s)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    result = drawing()
    if cli.parse_args().write:
        OUT.write_text(result)
    elif OUT.read_text()!=result:
        raise SystemExit("Recheck the mounting template")
    print("Verified four M3 positions and mounting template")
