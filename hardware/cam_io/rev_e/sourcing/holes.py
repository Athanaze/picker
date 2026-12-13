"""Check nominal component holes and pad gaps against JLCPCB 4-layer, 1 oz limits."""
from itertools import combinations
from math import dist, hypot
from sexp import find, findall


def require(value, limit, label):
    if value < limit - 1e-6:
        raise ValueError(f"{label}: {value:.4f} mm below {limit:.3f} mm")


def outline(center, size, radius):
    # Axis-aligned box dilated by radius. A round hole has a point at its core.
    x, y = center
    dx, dy = (v / 2 - radius for v in size)
    return (x - dx, y - dy), (x + dx, y + dy), radius


def gap(a, b):
    lo, hi, radius = a
    other_lo, other_hi, other_r = b
    return hypot(*(max(0, lo[i] - other_hi[i], other_lo[i] - hi[i]) for i in range(2))) - radius - other_r


def point_line(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx*dx + dy*dy
    if not length_sq:
        return dist(p, a)
    t = max(0, min(1, ((p[0] - a[0])*dx + (p[1] - a[1])*dy)/length_sq))
    return dist(p, (a[0] + t*dx, a[1] + t*dy))


def track_gap(hole, line):
    # Slot centre line is horizontal or vertical. Include crossings and end caps.
    a, b, r = hole
    p, q, t = line
    if a == b:
        return point_line(a, p, q) - r - t
    i = 0 if a[0] == b[0] else 1
    if p[i] != q[i]:
        s = (a[i] - p[i]) / (q[i] - p[i])
        j = 1 - i
        if 0 <= s <= 1 and a[j] <= p[j] + s*(q[j] - p[j]) <= b[j]:
            return -r - t
    return min(point_line(a, p, q), point_line(b, p, q),
               point_line(p, a, b), point_line(q, a, b)) - r - t


def rpa_vin_outline(ref, p, rot):
    """Verify the TI RPA0010A VIN comb before bounding the entire copper and mask."""
    opts = find(p, "options")
    prim = find(p, "primitives")
    if (ref not in ("U3", "U4") or p[1] != "8" or rot != 90
            or find(p, "at")[1:] != [.95, -.65, 90] or find(p, "size")[1:] != [.40, 2.10]
            or set(find(p, "layers")[1:]) != {"F.Cu", "F.Mask", "F.Paste"}
            or not opts or find(opts, "anchor")[1] != "rect" or find(opts, "clearance")[1] != "outline"
            or not prim or len(prim) != 4):
        raise ValueError(f"{ref}.{p[1]}: unexpected custom pad or orientation")
    expected = [(.1, -.225, .75, .025), (.1, .275, .75, .525), (.1, .775, .75, 1.025)]
    teeth = []
    for rect in prim[1:]:
        if (rect[0] != "gr_rect" or find(rect, "width")[1] != 0 or find(rect, "fill")[1] != "yes"):
            raise ValueError(f"{ref}.8: expected solid VIN rectangles")
        teeth.append(tuple(find(rect, "start")[1:] + find(rect, "end")[1:]))
    if sorted(teeth) != expected:
        raise ValueError(f"{ref}.8: incorrect VIN comb dimensions")
    # Conservative local envelope x = .75 to 1.70, y = -1.70 to .40.
    # The regular transformation below rotates both centre and size by 90°.
    return (1.225, -.65), [.95, 2.10]


def verify_holes(board):
    # This design uses right-angle component rotations and one-to-one mask openings.
    if find(find(board, "setup"), "pad_to_mask_clearance")[1] != 0:
        raise ValueError("Recheck solder mask expansion")
    tracks = [(find(seg, "net")[1], (find(seg, "start")[1:], find(seg, "end")[1:],
                                     find(seg, "width")[1]/2)) for seg in findall(board, "segment")]
    holes, lands, rings, clearances, locators = [], [], [], [], []
    for fp in findall(board, "footprint"):
        ref = next(prop[2] for prop in findall(fp, "property") if prop[1] == "Reference")
        origin = find(fp, "at")
        rot = (origin[3] if len(origin) > 3 else 0) % 360
        for p in findall(fp, "pad"):
            if p[2] == "np_thru_hole" and ref != "J1":
                continue
            label = f"{ref}.{p[1]}"
            at = find(p, "at")
            custom = p[2:4] == ["smd", "custom"]
            if custom:
                (x, y), size = rpa_vin_outline(ref, p, rot)
            else:
                x, y = at[1:3]
                size = find(p, "size")[1:]
            dx, dy = {0: (x, y), 90: (y, -x), 180: (-x, -y), 270: (-y, x)}[rot]
            center = origin[1] + dx, origin[2] + dy
            rotation = at[3] if len(at) > 3 else 0
            if rotation % 90:
                raise ValueError(f"{label}: non-orthogonal pad rotation")
            if rotation % 180:
                size = size[::-1]
            if find(p, "solder_mask_margin") or find(fp, "solder_mask_margin"):
                raise ValueError(f"{label}: recheck solder mask expansion")
            if p[2] == "smd":
                if "F.Mask" not in find(p, "layers") or p[3] not in ("rect", "oval", "roundrect", "custom"):
                    raise ValueError(f"{label}: recheck surface pad shape or mask")
                ratio = find(p, "roundrect_rratio")[1] if p[3] == "roundrect" else .5 if p[3] == "oval" else 0
                lands.append((label, outline(center, size, ratio * min(size)), find(p, "net")[1]))
                continue
            drill = find(p, "drill")
            if p[2] == "np_thru_hole":
                # The locator diameters and positions are independently verified in placement.py.
                require(drill[1], .5, label + " NPTH diameter")
                hole = outline(center, [drill[1]] * 2, drill[1]/2)
                require(min(track_gap(hole, line) for _, line in tracks), .2, label + " NPTH to track")
                locators.append((label, hole))
                continue
            if (p[3] not in ("rect", "circle", "oval") or find(drill, "offset")
                    or "*.Mask" not in find(p, "layers")):
                raise ValueError(f"{label}: recheck shape or mask assumptions")
            if drill[1] == "oval":
                bore = drill[2:4]
                require(min(bore), .5, label + " slot width")
                require(max(bore), 2*min(bore), label + " slot length")
            else:
                bore = [drill[1]] * 2
            if rotation % 180:
                bore = bore[::-1]
            ring = min(pad - hole for pad, hole in zip(size, bore)) / 2
            require(ring, .20, label + " PTH ring")
            rings.append(ring)
            hole = outline(center, bore, min(bore)/2)
            holes.append((label, hole))
            lands.append((label, outline(center, size, 0 if p[3] == "rect" else min(size)/2), None))
            other = min(track_gap(hole, line) for net, line in tracks if net != find(p, "net")[1])
            require(other, .30, label + " PTH to other-net track")
            clearances.append(other)
    for (a, first), (b, second) in combinations(holes + locators, 2):
        require(gap(first, second), .45, f"{a} to {b} drill spacing")
    min_bridge = float("inf")
    for (a, first, net1), (b, second, net2) in combinations(lands, 2):
        bridge = gap(first, second)
        require(bridge, .10, f"{a} to {b} mask bridge")
        if net1 and net2 and net1 != net2:
            require(bridge, .15, f"{a} to {b} SMD spacing")
        min_bridge = min(min_bridge, bridge)
    for label, hole in locators:
        require(min(gap(hole, land) for _, land, _ in lands), .2, label + " NPTH to pad")
    print(f"{len(holes)} plated component holes. Minimum ring {min(rings):.3f} mm, "
          f"other-net track clearance {min(clearances):.3f} mm, pad mask bridge {min_bridge:.3f} mm.")
