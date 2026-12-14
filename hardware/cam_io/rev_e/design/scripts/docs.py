"""Check published camera-controller instructions, diagrams and linked release files."""
import csv
from pathlib import Path
import re
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from sexp import find, findall, load

ROOT = Path(__file__).resolve().parents[2]
CAMERA = ROOT.parent
REPO = CAMERA.parents[1]
GALLERY = ROOT / "media"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_labels(text, revision, bom, path):
    for label in re.findall(r"\brev(?:ision)?[ -]([a-z]\d*)\b", text, re.I):
        require(label.upper() == revision, f"Unexpected revision {label} in {path}")
    for number in re.findall(r"\bBOM[ -]?(\d+)\b", text, re.I):
        require(number == bom, f"Unexpected BOM {number} in {path}")


def check_link(page, href):
    name, _, fragment = href.partition("#")
    dest = (page.parent / unquote(name)).resolve() if name else page
    if page.is_relative_to(CAMERA) or dest.is_relative_to(CAMERA):
        require(dest.is_relative_to(REPO) and dest.exists(), f"{page}: missing {href}")
        if dest.is_relative_to(CAMERA) and fragment and dest.suffix == ".md":
            titles = re.findall(r"^#+ (.+)$", dest.read_text(), re.M)
            anchors = {re.sub(r"[^\w -]", "", t.lower()).replace(" ", "-") for t in titles}
            require(unquote(fragment) in anchors, f"{page}: missing heading {href}")
    return dest


def main():
    board = load(ROOT / "design/cam_io.kicad_pcb")
    rev = find(find(board, "title_block"), "rev")[1]
    kits = list((ROOT / "JLCPCB").glob("*.zip"))
    require(len(kits) == 1, "Expected one upload kit")
    version = re.fullmatch(rf"Rev-{re.escape(rev)}-BOM(\d+)-UNPACK-FIRST.zip", kits[0].name)
    require(version, "Kit revision differs from the board")
    bom = version[1]
    with (ROOT / "design/production/cpl_jlcpcb.csv").open() as f:
        count = len(list(csv.DictReader(f)))
    require(f"{count} parts" in (ROOT / "README.md").read_text(), "Check fitted count in board guide")
    require(f"{count} placements" in (ROOT / "JLCPCB/START-HERE.txt").read_text(),
            "Check placement count in order instructions")
    # Shared contacts may have several physical lands on one pin.
    pins = {(find(fp,"property")[2],p[1]) for fp in findall(board,"footprint")
            for p in findall(fp,"pad") if p[2] != "np_thru_hole"}
    require(f"{len(pins)} unique schematic pins" in (ROOT/"README.md").read_text(),
            "Check pin count against the placement and netlist audit")
    managed = [CAMERA / name for name in ("README.md", "BRINGUP.md", "firmware/README.md",
                                            "sourcing/switzerland.md", "cooling/fit.txt")]
    managed += [ROOT / "README.md", ROOT / "PREORDER.md", *ROOT.glob("*/*.md"),
                *ROOT.glob("JLCPCB/*.txt"), *GALLERY.glob("*.svg"), CAMERA / "cooling/layout.svg"]
    external = [REPO / name for name in ("README.md", "hardware/README.md",
                "hardware/mechanical/cam_arm_hyperboloid/README.md", "hardware/ring_light/README.md",
                "robot/pi-setup/README.md", "robot/pi-setup/99-picker-hardware.rules")]
    shown = set()
    for page in managed + external:
        source = page.read_text()
        if page in managed:
            check_labels(source, rev, bom, page)
        else:
            # Other boards and mechanisms in these pages have independent revisions.
            for line in re.split(r"[,;\n]", source):
                if re.search(r"(?:camera (?:arm|controller)|cam_io/rev_|cam-io-)", line, re.I):
                    check_labels(line, rev, bom, page)
        if page.suffix == ".svg":
            title = ET.parse(page).findtext("{http://www.w3.org/2000/svg}title", "")
            require(rev in title, f"{page}: diagram title missing board revision")
        if page.suffix == ".md":
            for href in re.findall(r"\]\(([^()\s]+)\)", source):
                if href.startswith(("https:", "http:", "mailto:", "//")):
                    continue
                dest = check_link(page, href)
                if page == GALLERY / "README.md" and dest.parent == GALLERY:
                    shown.add(dest)
    for asset in GALLERY.iterdir():
        if asset.suffix in (".png", ".svg"):
            require(asset.name.startswith(rev + "-") and asset in shown, f"Check gallery asset {asset}")
    print(f"Verified {len(managed)} controller documents and graphics plus {len(external)} project pages "
          f"and rule files against Rev {rev}, BOM {bom}, {count} placements.")


if __name__ == "__main__":
    main()
