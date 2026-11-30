# Build the right-hand Pollen Amazing Hand + SO-ARM interface in the HAND FRAME used by
# MOUNTING_SPEC.md and export STL meshes (hand body, 4 fingers open/closed) plus fingertip
# reference points. Run with FreeCAD's command-line interpreter:
#
#   STEPDIR=<AmazingHand clone>/cad/step OUTDIR=<out dir> freecadcmd export_hand_meshes.py
#
# The Amazing Hand CAD (github.com/pollen-robotics/AmazingHand, mechanical design CC BY 4.0,
# Pollen Robotics) is NOT stored in this repository; clone it yourself.
#
# Hand frame (mm): origin = index-finger MCP (gimbal) centre; +X across the knuckles towards
# the ring finger; +Y along the fingers (distal); +Z dorsal (out of the back of the hand).
# This is the native frame of the R-Hand_Plate / R-Top_Shell / R-Palm_Shell /
# R-Wrist_Interface STEP files and of the finger STEP files for the index finger.
import os, math, json
import FreeCAD, Part, Mesh, MeshPart
from FreeCAD import Vector, Placement, Rotation, Matrix

D = os.environ["STEPDIR"]
OUT = os.environ["OUTDIR"]
P = "Amazing Hand Parts - "


def load(n):
    s = Part.Shape()
    s.read(os.path.join(D, n))
    return s


def xf(s, m):
    c = s.copy()
    c.transformShape(m)
    return c


def mesh_of(shapes):
    m = Mesh.Mesh()
    for s in shapes:
        m.addMesh(MeshPart.meshFromShape(Shape=s, LinearDeflection=0.3, AngularDeflection=0.35))
    return m


hand = {k: load(P + "R-" + k + ".step") for k in ("Hand_Plate", "Palm_Shell", "Top_Shell", "Wrist_Interface")}
# SO-ARM_Interface.step frame (x, y, z) -> hand frame (X = x, Y = -z, Z = y).
# Its 6 holes on a 42 mm circle land exactly on the R-Wrist_Interface holes; the hand-side
# face is at Y = -102.2, the servo-horn face at Y = -114.2, horn axis X = 24.5, Z = -11.5.
so = xf(load("SO-ARM_Interface.step"), Matrix(1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1))

fp = {k: load(P + k + ".step") for k in
      ("Gimbal", "Proximal", "Distal", "Proximal_Shell", "Distal_Shell", "Link", "Finger_Frame-1", "Finger_Frame-2")}

MCP_Y, PIP_Y = 0.0, 52.0          # joint axes (parallel to finger X) from the hole analysis


def finger(t1_deg, t2_deg):
    """Finger parts in the finger frame; flexion turns +Y towards -Z (the palm)."""
    base = [fp["Gimbal"], fp["Finger_Frame-1"], fp["Finger_Frame-2"]]
    r1 = Placement(Vector(0, 0, 0), Rotation(Vector(1, 0, 0), -t1_deg), Vector(0, MCP_Y, 0))
    prox = [xf(s, r1.toMatrix()) for s in (fp["Proximal"], fp["Proximal_Shell"], fp["Link"])]
    r2 = Placement(Vector(0, 0, 0), Rotation(Vector(1, 0, 0), -t2_deg), Vector(0, PIP_Y, 0))
    m2 = r1.multiply(r2).toMatrix()
    dist = [xf(s, m2) for s in (fp["Distal"], fp["Distal_Shell"])]
    return base + prox + dist


def frame(origin, ydir, zdir):
    y = Vector(*ydir).normalize()
    z = Vector(*zdir).normalize()
    x = y.cross(z)
    return x, y, z, Vector(*origin)


c6, s6 = math.cos(math.radians(6)), math.sin(math.radians(6))
c13, s13 = math.cos(math.radians(13.5)), math.sin(math.radians(13.5))
# Finger mounts derived from the 3-screw patterns: hand plate (index, middle, ring) and the
# wrist interface face Y = -85 (thumb).  origin = gimbal centre, ydir = finger axis, zdir = finger dorsal.
FINGERS = {
    "index":  ((0.0, 0.0, 0.0), (0, 1, 0), (0, 0, 1)),
    "middle": ((32.80, -6.04, 0.0), (s6, c6, 0), (0, 0, 1)),
    "ring":   ((65.00, -17.06, 0.0), (s13, c13, 0), (0, 0, 1)),
    "thumb":  ((0.0, -72.5, -39.6), (-0.342, 0, -0.940), (0, -1, 0)),
}
POSES = {"open": (0.0, 0.0), "closed": (86.0, 80.0)}   # Pollen overview: 86 deg MCP, 80 deg PIP

os.makedirs(OUT, exist_ok=True)
for name, s in hand.items():
    mesh_of([s]).write(os.path.join(OUT, "hand_" + name + ".stl"))
mesh_of([so]).write(os.path.join(OUT, "soarm_interface.stl"))
for pose, (a1, a2) in POSES.items():
    for fn, (o, yd, zd) in FINGERS.items():
        x, y, z, org = frame(o, yd, zd)
        m = Matrix(x.x, y.x, z.x, org.x, x.y, y.y, z.y, org.y, x.z, y.z, z.z, org.z, 0, 0, 0, 1)
        mesh_of([xf(s, m) for s in finger(a1, a2)]).write(os.path.join(OUT, "finger_%s_%s.stl" % (fn, pose)))


def fk(yf, zf, t1, t2):
    """Finger-frame point on the distal phalanx after flexion (degrees)."""
    t1, t2 = math.radians(t1), math.radians(t2)
    yy, zz = yf - PIP_Y, zf
    y2 = PIP_Y + yy * math.cos(t2) + zz * math.sin(t2)
    z2 = -yy * math.sin(t2) + zz * math.cos(t2)
    return y2 * math.cos(t1) + z2 * math.sin(t1), -y2 * math.sin(t1) + z2 * math.cos(t1)


pts = {}
for pose, (a1, a2) in POSES.items():
    for fn, (o, yd, zd) in FINGERS.items():
        x, y, z, org = frame(o, yd, zd)
        res = {}
        # pad = palmar fingertip surface where the FSR goes; tip = distal end; dorsal points on the shells
        for lab, (fy, fz) in (("pad", (82.0, -10.0)), ("tip", (93.4, 2.0)), ("dorsal_distal", (80.0, 13.0))):
            py, pz = fk(fy, fz, a1, a2)
            p = org + y * py + z * pz
            res[lab] = [round(p.x, 1), round(p.y, 1), round(p.z, 1)]
        t1 = math.radians(a1)
        for lab, (fy, fz) in (("dorsal_mcp", (0.0, 14.5)), ("dorsal_pip", (52.0, 14.0))):
            py, pz = fy * math.cos(t1) + fz * math.sin(t1), -fy * math.sin(t1) + fz * math.cos(t1)
            p = org + y * py + z * pz
            res[lab] = [round(p.x, 1), round(p.y, 1), round(p.z, 1)]
        pts["%s_%s" % (fn, pose)] = res
with open(os.path.join(OUT, "fingertips.json"), "w") as f:
    json.dump(pts, f, indent=1)
print("wrote", OUT)
