"""Rev E5 paper fit check from released drill and placement coordinates."""
import argparse
import csv
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"sourcing"))
from via_map import PRODUCTION, ZIP, drills

OUT = ROOT/"media/E5-mounting.svg"


def drawing():
    with ZipFile(ZIP) as fab:
        bores = [xy for _,diam,xy in drills(fab.read("cam_io-NPTH.drl"), False) if diam==3.2]
    if sorted(bores) != [(15,8),(15,90),(94,8),(94,90)]:
        raise ValueError("Recheck mounting dimensions")
    with (PRODUCTION/"cpl_jlcpcb.csv").open(encoding="utf-8-sig") as f:
        at = {r["Designator"]: (float(r["Mid X"][:-2]), 100-float(r["Mid Y"][:-2]))
              for r in csv.DictReader(f)}
    if abs(at["J2"][0]+2.40-54.70)>.001 or abs(at["J2"][1]-10.625-4.08)>.001:
        raise ValueError("Recheck jack position")
    if at["J1"] != (31.5,91.8):
        raise ValueError("Recheck USB-C placement and grip")
    # One SVG unit is one mm on paper. Hole and board outlines use stroke centres.
    s = ['''<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">
<title>Camera controller Rev E5 mounting template, A4 actual size</title>
<rect width="210" height="297" fill="white"/>
<g font-family="DejaVu Sans,sans-serif" fill="#132d48">
<text x="18" y="23" font-size="7.2" font-weight="bold">Camera controller   /   Mounting template</text>
<text x="18" y="30" font-size="3.8">PICKER    •    REV E5    /    Component side    /    All dimensions in mm</text>
<path d="M18 33H192" stroke="#136958" stroke-width=".45"/>
<g transform="translate(56 58)" font-size="3" text-anchor="middle">
<rect width="98" height="100" rx="2" fill="white" stroke="#132d48" stroke-width=".25"/>
<path d="M49.2 4.08V-20.92H60.2V4.08Z" fill="#fce8d9" stroke="#aa4d15" stroke-width=".25"/>
<text x="72" y="-14" fill="#924015">Ø11 plug</text>
<path d="M54.7 -20.92V13" stroke="#aa4d15" stroke-width=".18" stroke-dasharray="2 1"/>
<text x="54.7" y="16">J2</text>
<rect x="20" y="96" width="23" height="2.4" rx="1.2" fill="#dae7ed" stroke="#526873" stroke-width=".2"/>
<rect x="22" y="98.4" width="19" height="1.6" fill="#fce8d9"/>
<path d="M22 98.4V100 M41 98.4V100" stroke="#aa4d15" stroke-width=".35"/>
<rect x="24.5" y="96.84" width="14" height="25" fill="#daf2e8" stroke="#136958" stroke-width=".25"/>
<path d="M27.03 91V96.84H35.97V91" fill="none" stroke="#136958" stroke-width=".2"/>
<text x="41" y="108" text-anchor="start" fill="#136958">USB-C grip   /   14 × 25</text>
<text x="41" y="113" text-anchor="start" fill="#136958">Allow room for the cable bend.</text>
<path d="M0 124V131M98 124V131M0 128H98M103 0H110M103 100H110M107 0V100" fill="none" stroke="#132d48" stroke-width=".18"/>
<text x="49" y="126.6">98</text><text transform="translate(105.5 50) rotate(-90)">100</text>
<text x="49" y="40" font-size="4.5" font-weight="bold">Camera IO   /   Rev E5</text>
<text x="49" y="48">4 × Ø3.2   •   M3 mounts</text>
<text x="49" y="54">79 horizontal   ×   82 vertical</text>
<text x="49" y="65" font-size="2.8" fill="#136958">Remove the marked strip before plugging in USB-C.</text>
<text x="49" y="70" font-size="2.8" fill="#136958">Keep Q1 insulated and allow for airflow.</text>''']
    for x,y in bores:
        s.append(f'<g transform="translate({x} {100-y})" fill="none" stroke="#132d48" stroke-width=".18">'
                 '<circle r="1.6"/><path d="M-3 0H3M0 -3V3"/></g>')
    for j in (3,4):
        x,y=at[f"J{j}"]
        for dx in (-1.75,1.75):
            s.append(f'<path d="M{x+dx} {y-4.65}v-25" stroke="#6eb3a4" stroke-width="2.5"/>')
        s.append(f'<text x="{x}" y="{y+5.3}">J{j}</text>')
    for ref,label in (("J1","USB-C"),("SW1","BOOT")):
        x,y=at[ref]
        s.append(f'<circle cx="{x}" cy="{y}" r="1" fill="#136958"/>'
                 f'<text font-size="2.4" x="{x}" y="{y-3}">{label}</text>')
    for i in range(5,15):
        x,y=at[f"J{i}"]
        s.append(f'<circle cx="{x}" cy="{y}" r=".9" fill="#136958"/>'
                 f'<text x="{x+(-6 if i<7 else 6)}" y="{y+1}">J{i}</text>')
    s.append('''</g>
<g font-size="3.7">
<text x="18" y="197" font-size="4.6" font-weight="bold">Check print scale first</text>
<text x="18" y="203">Print on A4 at actual size (100%). Turn off “fit to page” and page headers.</text>
<text x="18" y="210">Measure the line below and the 98 × 100 outline before transferring hole centres.</text>
<path d="M18 217V223M118 217V223M18 220H118" fill="none" stroke="#132d48" stroke-width=".3"/>
<text x="123" y="221">100 mm</text>
<text x="18" y="237" font-size="4.6" font-weight="bold">Fit on the robot</text>
<text x="18" y="246">Measure from the lower left. Hole centres are at X = 15 and 94, Y = 8 and 90.</text>
<text x="18" y="253">Trim the paper on the 98 × 100 mm outline. Use the four crosshairs for the M3 mounts.</text>
<text x="18" y="260">The coloured paths show wires and nominal DC and USB plugs. Allow extra</text>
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
