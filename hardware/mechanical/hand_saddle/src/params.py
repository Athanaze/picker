"""Design parameters of the FSR-board saddle and the hand-eye camera bracket.

All lengths in mm. Unless a comment says otherwise, coordinates are in the HAND FRAME of
MOUNTING_SPEC.md section 1: origin = index-finger MCP (gimbal) centre, +X across the knuckles
towards the ring finger, +Y along the fingers, +Z dorsal (out of the back of the hand).
That is the native frame of Pollen's R-Top_Shell / R-Hand_Plate / R-Wrist_Interface STEP files.

This file is plain Python (no FreeCAD import) so that every script (FreeCAD build, fit checks,
slicer check, Blender renders) reads the same numbers. Change a number here, then re-run
`make_all.sh`; nothing else holds a copy.
"""
import math

# ------------------------------------------------------------------------------------------
# Hand versions (MOUNTING_SPEC §1). The saddle is shaped from the version's top shell and its
# front pegs follow S3/S4. Check yours: the original wrist interface is 17.2 mm deep, the
# Enhanced one 22.2 mm.
MAIN_COMMIT = "3e8241074df3436a3044ced4881e3bb2133aa725"      # pollen-robotics/AmazingHand main
ENH_COMMIT = "31bfc548270a306829c7a3acdad19f643f53f618"       # branch Amazing-Hand-Enhanced
SOARM_COMMIT = "141aea7bcac2744d92998e30268c413202a56f96"     # TheRobotStudio/SO-ARM100 main
FINGER_FILES = {k: "cad/step/Amazing Hand Parts - %s.step" % k for k in
                ("Gimbal", "Proximal", "Distal", "Proximal_Shell", "Distal_Shell", "Link",
                 "Finger_Frame-1", "Finger_Frame-2")}
SOARM_INTERFACE_FILE = "cad/step/SO-ARM_Interface.step"

HAND_VERSIONS = {
    "original": {
        "screws": {"S1": (4.00, -91.00), "S2": (46.00, -91.00),
                   "S3": (16.13, -11.65), "S4": (47.54, -20.08)},
        "root": "AH_MAIN",   # env var: AmazingHand clone at MAIN_COMMIT
        "files": {
            "Top_Shell": "cad/step/Amazing Hand Parts - R-Top_Shell.step",
            "Hand_Plate": "cad/step/Amazing Hand Parts - R-Hand_Plate.step",
            "Wrist_Interface": "cad/step/Amazing Hand Parts - R-Wrist_Interface.step",
            "Palm_Shell": "cad/step/Amazing Hand Parts - R-Palm_Shell.step",
        },
    },
    "enhanced": {
        "screws": {"S1": (4.00, -91.00), "S2": (46.00, -91.00),
                   "S3": (16.32, -11.69), "S4": (48.29, -20.35)},
        "root": "AH_ENH",    # env var: AmazingHand clone at ENH_COMMIT (branch Amazing-Hand-Enhanced)
        "files": {
            "Top_Shell": "AmazingHand_Enhanced/cad/Step/Amazing Hand Enhanced Parts - R-Top_Shell.step",
            "Hand_Plate": "AmazingHand_Enhanced/cad/Step/Amazing Hand Enhanced Parts - R-Hand_Plate.step",
            "Wrist_Interface": "AmazingHand_Enhanced/cad/Step/Amazing Hand Enhanced Parts - R-Wrist_Interface.step",
            "Palm_Shell": "AmazingHand_Enhanced/cad/Step/Amazing Hand Enhanced Parts - R-Palm_Shell.step",
        },
    },
}

# ------------------------------------------------------------------------------------------
# Saddle body
SEAT_Z = 35.0            # flat top of the saddle = bottom face of the PCB (and of the camera bracket)
GAP = 0.4                # underside = top-shell surface + GAP (the saddle is located by the pegs only)
SKIN = 1.2               # top skin over the underside pockets (6 layers at 0.2 mm)
WALL = 1.6               # outer wall of the pocketed body (4 lines of a 0.4 nozzle)
RIB = 1.2                # rib width under the skin (3 lines)
CORRIDOR_FLOOR = 1.0     # solid material kept under a cable groove
# Footprint on the top shell, counter-clockwise, hand XY.
# Right flank widened to X 53.0..53.5 (Y -82..-14) so the F4/CAM cable channel stays >= 1.7 mm
# clear of the widened 28 mm Rev-B PCB's F3/F4 JST-GH latch fingertip zones.
FOOTPRINT = [(-1.0, -97.5), (51.0, -97.5), (53.0, -82.0), (53.5, -60.0), (53.5, -26.0),
             (53.5, -14.0), (45.0, 2.0), (0.0, 2.0), (-1.0, -40.0)]

# Pegs and screws into the four original top-shell screw wells
WELL_FLOOR_Z = 18.5      # floor of the Ø5.0 wells (measured 18.4-18.6)
PEG_D = 4.8              # slides into the Ø5.0 well; tune to your printer
SCREW_CLEAR_D = 2.8      # clearance for the 2.5 mm screw through peg and plate
CBORE_D = 6.2            # counterbore for a 2.5 mm pan head (dk <= 5.0) plus driver play
# Screw head seat. The counterbore is wider than the peg, so the saddle body hangs on its pegs
# only through the ring between the saddle underside and this floor ("neck", 2.4 < r < 3.1).
# The underside sits at Z 28.4-29.6 around the front wells, so the floor must be well above it:
# 31.2 leaves a neck of at least NECK_MIN at every peg (check_mesh.py measures it).
CBORE_FLOOR_Z = 31.2
SCREW_LEN = 22.0         # 2.5 x 22 thread-forming (PT/WN 1411 type) or M2.5 x 22 screw: tip at Z 9.2
SCREW_LEN_ALT = 20.0     # still fits (tip at Z 11.2), with less thread; 25 mm would bottom out
NECK_MIN = 1.5           # criterion: saddle material between underside and counterbore floor (mm)
PILOT_TOP_Z, PILOT_BOTTOM_Z = 15.5, 7.5   # Ø2.0 pilot holes in the rigid PLA parts (cylindrical part)
BOSS_D = 8.0             # solid boss around each peg (pocket keep-out)
BRIDGE_LAYER = 0.2       # layer height of the stepped bridge above each counterbore (print layer)

# PCB: 28.0 x 34.0 x 1.6 mm STM32G431CBT6 4-tier sensor PCB (fsr_usb_stm32g431 Rev-B).
# Board-frame origin (rear-left corner, bottom face) sits at hand (10.5, -65.0, SEAT_Z),
# preserving the exact wrist-roll centerline (board x 14.0 -> hand X 24.5) and the exact
# 18.0 x 26.0 mm M2 heat-set insert pattern at hand (15.5, -35.0), (33.5, -35.0), (33.5, -61.0).
# Front edge sits at hand Y -31.0 (3.0 mm clear of camera keep-out K1 at Y -28.0).
PCB_ORIGIN = (10.5, -65.0, SEAT_Z)
PCB_W, PCB_L, PCB_T = 28.0, 34.0, 1.6
PCB_HOLES = {"H1": (5.0, 30.0), "H2": (23.0, 30.0), "H3": (23.0, 4.0)}   # board frame
# M2 heat-set inserts in the seat (hole for inserts with OD 3.5-3.6; use 2.9 for OD 3.2 inserts)
INSERT_M2_HOLE_D, INSERT_M2_DEPTH = 3.2, 3.2
INSERT_M2_BOSS_D = 7.0

# As-built Rev-B board features (fsr_usb_stm32g431 layout_place.py & .step), board frame
GH_CENTRES_Y = {"F1": ("L", 11.5), "F2": ("L", 22.5), "F3": ("R", 22.5), "F4": ("R", 11.5)}
GH_FACE_X = {"L": 0.525, "R": 27.475}     # mating faces, 0.525 inside the left/right edges
GH_TOP_Z = 4.25                           # body height above the board top (STEP Z 1.59..5.84)
GH_PLUG = {"w": 4.6, "h": 3.4, "out": 5.0, "zc": 2.1}   # plug envelope outside the face
USB_FACE_Y, USB_CX = -0.30, 14.0
# Straight overmold envelope behind the receptacle. zc = height of the receptacle's centre above
# the board top (board STEP: receptacle Z 0.645..4.905 in the board frame, top face at 1.6, so its
# opening is centred about 1.65 above the top face). 30 mm long covers long silicone overmolds.
USB_PLUG = {"w": 12.5, "t": 8.0, "len": 30.0, "zc": 1.65}
BOOT_XY = (14.0, 14.55)                   # SW1 TS-1187A BOOT button (AN2606 Pattern 15 USB-DFU)
MK1_XY = (2.2, 17.0)                      # MK1 ZTS6216 top-port analog MEMS mic (must stay open!)
MK1_TOP_Z = 1.00                          # height above board top (STEP Z 1.795..2.595)
IMU_XY = (10.0, 31.1)                     # U3 LSM6DSVETR / LSM6DSVQTR 6-axis IMU
MCU_XY = (14.0, 22.4)                     # U1 STM32G431CBT6 LQFP-48
QWIIC_XY = (16.8, 30.6)                   # J6 Qwiic I2C1 expansion pads (DNP)
LED_STATUS_XY, LED_FAULT_XY = (2.4, 1.5), (2.1, 3.3)   # D2 Green STAT, D3 Red FAULT
# Bottom-side SWD/UART debug test pads (Ø1.0 mm on B.Cu; must remain isolated from metal fasteners)
BOTTOM_TEST_PADS = {
    "TP1": (16.4, 20.0), "TP2": (16.4, 22.0), "TP3": (13.8, 24.0),
    "TP4": (16.4, 24.0), "TP5": (11.6, 24.0), "TP6": (13.8, 21.6),
}
# Through-hole parts on the board's bottom face (pin-in-paste fillets, leg tips): the USB-C shell
# legs (4 plated slots at board x 9.68 / 18.32, y 2.29 / 6.50) and its 2 locating pegs (board
# x 11.11 / 16.89, y 5.97), read from fsr_usb_stm32g431.kicad_pcb. Shifted -1.0 mm in hand Y vs
# Rev-A (hand Y -64.4..-56.6). The seat has a 0.8 mm deep relief under each leg pair.
USB_LEG_RELIEF = {"rects": [(8.5, 11.9, 0.6, 8.4), (16.1, 19.5, 0.6, 8.4)], "depth": 0.8}   # board frame

# USB plug channel and tie anchor behind the board (board rear edge at Y -65.0). The channel floor
# is at "z"; behind it, from "y0" to the saddle's rear edge, the anchor zone is lowered to
# "anchor_z", so an overmold of any length (up to 12.5 wide and 2 x (centre - anchor_z) = 8.9 thick)
# passes over the anchor.
USB_CHANNEL = {"x0": 17.0, "x1": 32.0, "y0": -90.5, "y1": -65.0, "z": 32.5, "anchor_z": 33.8, "y_end": -99.0}
USB_ANCHOR = {"xc": 24.5, "yc": -93.0, "span": 11.0, "slot_w": 2.0, "slot_l": 4.0,
              "tunnel_h": 1.6, "tunnel_top": 32.8}    # for a <= 3.6 mm wide, <= 1.3 mm thick zip tie

# ------------------------------------------------------------------------------------------
# FSR cable grooves and zip-tie anchors on the saddle top (for 2.5 mm wide ties)
GROOVE_W, GROOVE_D = 2.8, 1.8      # FSR cable (2 x 28 AWG, about 1.8 mm) lies flush with the seat
GROOVE_W_CAM = 4.4                # the camera USB cable (about 3.5-4 mm) in its own groove
CABLE_R = {"F": 0.9, "USB": 1.9, "CAM": 1.8}
TIE = {"slot_w": 1.5, "slot_l": 3.0, "web": 0.9, "tunnel_h": 1.6, "tunnel_gap": 0.6}
# Groove polylines (hand XY); the cable sits in them between the plug and the saddle edge.
# Positioned cleanly outside the 28.0 x 34.0 mm PCB (X 10.5..38.5, Y -65.0..-31.0) and its plugs.
GROOVES = {
    "F1": [(5.2, -55.5), (3.0, -61.0), (1.5, -70.0), (0.5, -79.0), (-1.5, -82.0)],
    "F2": [(5.2, -41.0), (4.0, -36.5), (4.0, 2.5)],
    "F3": [(43.5, -40.5), (42.0, -36.5), (42.0, -5.0), (40.5, 2.5)],
    "F4": [(43.8, -53.0), (48.2, -50.5), (48.2, -40.0), (50.2, -35.0), (53.8, -32.0)],
    # camera cable: from the bracket's right side, over the F3 groove (in front of F3a), to the
    # F4 exit; on top of the F4 cable from (50.2, -35) to (48.2, -50.5) (tied with it at the F4
    # anchor); then its own groove to the CAM anchor and the USB anchor
    "CAM_front": [(41.0, -26.3), (44.5, -26.3), (49.5, -28.3), (50.2, -33.0)],
    "CAM": [(48.2, -50.5), (47.8, -56.0), (47.2, -62.0), (46.5, -82.0)],
}
# Tie anchors: (x, y, cable direction in degrees from +X)
ANCHORS = {
    "F1": (2.0, -67.0, 99.5),
    "F2a": (4.0, -30.0, 90.0), "F2b": (4.0, -8.0, 90.0),
    "F3a": (42.0, -32.5, 90.0), "F3b": (42.0, -9.0, 90.0),     # F3a 1.5 mm back: room for CAM_front
    "F4": (48.2, -46.5, 90.0),                                    # one tie round F4 and the camera cable
    "CAM": (46.85, -72.0, 92.0),
}

# Thumb-cable guide arm: leaves the left-rear edge, drops down the radial wall.
# The arm prints standing up (layers across its length), so it is made stiff (U channel, thick web,
# deep flanges, long gusset) and its tip has a foot that stops 0.3 mm short of the palm shell: a
# push towards the hand closes the gap and the tip bears on the hand instead of bending the root.
ARM = {"y0": -87.5, "y1": -76.5, "t": 2.4, "gap": 2.2, "z_tip": -25.0, "gusset": 11.0, "flange": (4.0, 1.4),
       "tie_z": (2.0, -14.5), "slot": (1.6, 3.0),    # tie slots: 1.6 wide x 3.0 tall + 45 deg roof
       "foot": {"h": 1.5, "gap": 0.3}}               # foot at the tip: face h tall, then a 45 deg chamfer

# Lightening windows through the saddle (hand XY rectangles); bosses, grooves and anchors are kept.
# Front edge shifted to Y -66.5 to leave a 1.5 mm solid rim behind the 34.0 mm Rev-B PCB (Y -65.0).
WINDOWS = [(6.0, 14.0, -88.5, -66.5), (35.0, 42.5, -88.5, -66.5)]

# Camera pad (top of the saddle) and its M3 inserts
CAM_PAD = (6.5, -28.0, 42.5, 2.0)
CAM_INSERTS = {"C1": (24.5, -23.0), "C2": (24.5, -7.0)}   # spec: -24 / -8; moved 1 mm forward so the
#                                                            C1 screw head sits fully on the bracket base
INSERT_M3_HOLE_D, INSERT_M3_DEPTH = 4.0, 4.5     # M3 x 4 insert, OD 4.2-4.6
INSERT_M3_BOSS_D = 9.0

# ------------------------------------------------------------------------------------------
# Hand-eye camera: 32 x 32 mm UVC module (SO-ARM100 wrist-camera family). Two bracket variants,
# same saddle interface (C1/C2), one STL each:
#   "25deg"  lens (24.5, 2, 50), pitched 25 deg: the MOUNTING_SPEC §3 pose. Sees far ahead of the
#            open fingers (approach); the fingertips leave the image at about 30 % closure.
#   "45deg"  lens (24.5, 8, 44) (6 mm forward and 6 mm down, the spec's +-6 mm), pitched 45 deg:
#            keeps the fingertips in view from open to half closed; sees less far ahead.
# Steeper than 25 deg with the spec's lens position would put the bracket base over the board.
CAMERAS = {
    "25deg": {"lens": (24.5, 2.0, 50.0), "pitch": 25.0, "file": "camera_bracket_32mm_25deg"},
    "45deg": {"lens": (24.5, 8.0, 44.0), "pitch": 45.0, "file": "camera_bracket_32mm_45deg"},
}
CAMERA = "25deg"                # the one in the assembly STEP files and most renders
LENS_C = CAMERAS[CAMERA]["lens"]       # lens front centre (MOUNTING_SPEC §3, +-6 mm allowed)
CAM_PITCH = CAMERAS[CAMERA]["pitch"]   # optical axis below +Y
CAM_LENS_L = 12.0               # module board front face -> lens front (M12 lens: 10-15)
IMG_HFOV, IMG_VFOV = 86.0, 70.0  # a typical module's image (86 deg horizontal, 4:3), for the view check
CAM_BOARD = 32.0
CAM_BOARD_T = 1.6
CAM_HOLE_SQ = 27.0              # M2 hole square (SO-ARM100 mount: 27.0; many modules: 28.0)
CAM_HFOV, CAM_VFOV = 100.0, 80.0   # keep-out K2 full angles (fits modules up to ~110 deg DFOV)

# Bracket (camera frame: x = hand +X, y = module "up", z = optical axis; origin = board front centre)
BRK = {
    "standoff": 4.5,            # module back face -> plate front face (room for back-side parts)
    "plate_t": 3.0,
    "plate": 33.0,              # square plate behind the module
    "window": 18.0,             # central window for the module's connector / cable
    "standoff_d": 5.6, "pilot_d": 1.8,   # M2 x 6 self-tapping (the small Feetech servo screws)
    "base_x": (12.5, 36.5), "base_front_y": -3.0, "base_t": 4.0,
    "gusset_x": ((12.5, 15.0), (34.0, 36.5)), "gusset_front_y": -18.0,
    "screw_d": 3.4,             # M3 clearance
    "leg_gap": 8.4,             # gap between the two legs, over the C1 screw
    "notch": (7.4, 0.0),        # notch from the plate's lower edge into the window: C1 head + key path
    # camera-cable tie slots in the right leg (camera frame x); their y is the lowest position whose
    # slot still ends 0.8 mm above the base (tie_y() below), so the cable is held close to the saddle
    "tie_slot": (1.4, 2.6), "tie_x": (5.5, 8.5),
}

# ------------------------------------------------------------------------------------------
# Derived helpers


def use_camera(name):
    """Switch the camera pose used by every helper below (and by the scripts) to CAMERAS[name]."""
    global CAMERA, LENS_C, CAM_PITCH
    CAMERA = name
    LENS_C = CAMERAS[name]["lens"]
    CAM_PITCH = CAMERAS[name]["pitch"]


def cam_axes(pitch_deg=None):
    p = math.radians(CAM_PITCH if pitch_deg is None else pitch_deg)
    d = (0.0, math.cos(p), -math.sin(p))      # optical axis (forward, down)
    u = (0.0, math.sin(p), math.cos(p))       # image up
    r = (1.0, 0.0, 0.0)                       # image right = hand +X
    return r, u, d


def cam_board_origin():
    _, _, d = cam_axes()
    return tuple(LENS_C[i] - CAM_LENS_L * d[i] for i in range(3))


def plate_z():
    """(front, rear) faces of the bracket plate, camera frame z."""
    zf = -CAM_BOARD_T - BRK["standoff"]
    return zf, zf - BRK["plate_t"]


def tie_y():
    """Camera-frame y of the camera-cable tie slots: as low as possible on the leg while the
    slot's lower end, on the plate's front face, stays 0.8 mm above the bracket base."""
    _, u, d = cam_axes()
    o = cam_board_origin()
    zf, _ = plate_z()
    zt = SEAT_Z + BRK["base_t"] + 0.8
    # o_z + y u_z + zf d_z = zt at the slot's lower end y - tl/2
    return (zt - o[2] - zf * d[2]) / u[2] + BRK["tie_slot"][1] / 2


def cam_to_hand(x, y, z):
    """Camera frame (origin = module board front centre) -> hand frame."""
    r, u, d = cam_axes()
    o = cam_board_origin()
    return tuple(o[i] + x * r[i] + y * u[i] + z * d[i] for i in range(3))


def board_to_hand(x, y, z=0.0):
    return (PCB_ORIGIN[0] + x, PCB_ORIGIN[1] + y, PCB_ORIGIN[2] + z)


VARIANTS = ("original", "enhanced")
DESIGN_DATE = "2026-12-01"      # written into the STEP headers (keeps rebuilds byte-identical)
CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = ("Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, "
               "licensed CC BY 4.0 (" + CC_BY_URL + "), changes were made")   # no ';' (STEP header)


# ------------------------------------------------------------------------------------------
# Fingers (from the 3-screw patterns, MOUNTING_SPEC §1): origin = gimbal centre,
# ydir = finger axis, zdir = finger dorsal. MCP axis at the gimbal, PIP 52 mm out.
FINGERS = {
    "index": ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "middle": ((32.80, -6.04, 0.0), (math.sin(math.radians(6.0)), math.cos(math.radians(6.0)), 0.0), (0.0, 0.0, 1.0)),
    "ring": ((65.00, -17.06, 0.0), (math.sin(math.radians(13.5)), math.cos(math.radians(13.5)), 0.0), (0.0, 0.0, 1.0)),
    "thumb": ((0.0, -72.5, -39.6), (-0.342, 0.0, -0.940), (0.0, -1.0, 0.0)),
}
MCP_Y, PIP_Y, TIP_Y = 0.0, 52.0, 93.4
CLOSED = (86.0, 80.0)            # MCP, PIP flexion of the "fully closed" pose (Pollen overview)
# Extra poses for the finger sweep, besides the 11 flexion steps open -> closed:
# (label, MCP flexion, PIP flexion, abduction about the gimbal's dorsal axis), degrees.
# Pollen's demo drives the gimbal sideways a lot (e.g. Move_Index(-60, 0), servo angles); +-30
# degrees of abduction at four flexion levels, and 10 degrees of MCP extension, cover that.
FINGER_POSES_EXTRA = [("ext10", -10.0, 0.0, 0.0)] + [
    ("ab%+03d_f%03d" % (a, f * 100), CLOSED[0] * f, CLOSED[1] * f, float(a))
    for a in (-30, 30) for f in (0.0, 0.3, 0.6, 1.0)]


def finger_point(name, yf, zf, t1=0.0, t2=0.0, xf=0.0, ab=0.0):
    """Point given in a finger's own frame (x lateral, y along, z dorsal), flexed by t1 (MCP)
    and t2 (PIP) degrees and turned sideways by ab degrees about the gimbal's dorsal axis,
    returned in the hand frame."""
    o, yd, zd = FINGERS[name]
    xd = (yd[1] * zd[2] - yd[2] * zd[1], yd[2] * zd[0] - yd[0] * zd[2], yd[0] * zd[1] - yd[1] * zd[0])
    a1, a2 = math.radians(t1), math.radians(t2)
    x, y, z = xf, yf, zf
    if yf > PIP_Y:                       # distal phalanx: rotate about the PIP axis first
        yy = y - PIP_Y
        y, z = PIP_Y + yy * math.cos(a2) + z * math.sin(a2), -yy * math.sin(a2) + z * math.cos(a2)
    y, z = y * math.cos(a1) + z * math.sin(a1), -y * math.sin(a1) + z * math.cos(a1)
    b = math.radians(ab)
    x, y = x * math.cos(b) - y * math.sin(b), x * math.sin(b) + y * math.cos(b)
    return tuple(o[i] + x * xd[i] + y * yd[i] + z * zd[i] for i in range(3))


def cable_routes():
    """FSR + camera cable centre lines (hand frame), fingers open. Used for the renders, the
    cable-length table and the keep-out checks. The first point is inside the GH plug."""
    zc = PCB_ORIGIN[2] + PCB_T + GH_PLUG["zc"]          # plug centre height
    zg = SEAT_Z - GROOVE_D + CABLE_R["F"]                # cable lying in a groove, flush with the seat
    L = PCB_ORIGIN[0] + GH_FACE_X["L"]
    R = PCB_ORIGIN[0] + GH_FACE_X["R"]
    y = {k: PCB_ORIGIN[1] + v[1] for k, v in GH_CENTRES_Y.items()}
    ff = lambda n, yf, z=15.5: finger_point(n, yf, z)          # noqa: E731  (dorsal shell + cable)
    ux, uy = PCB_ORIGIN[0] + USB_CX, PCB_ORIGIN[1] + USB_FACE_Y
    uz = PCB_ORIGIN[2] + PCB_T + USB_PLUG["zc"]                 # USB plug centre height
    za = USB_CHANNEL["anchor_z"]                                # floor of the USB anchor zone
    rc = CABLE_R["CAM"]
    zgc = SEAT_Z - GROOVE_D + rc                                # camera cable lying in its groove
    ty = tie_y()
    return {
        "F1": [(L + 2.0, y["F1"], zc), (L - GH_PLUG["out"], y["F1"], zc), (4.5, y["F1"] - 2.0, zc - 1.0),
               (3.0, -61.0, zg), (1.5, -70.0, zg), (0.5, -79.0, zg), (-3.0, -82.0, SEAT_Z + 0.6),
               (-12.0, -82.0, SEAT_Z + 0.6), (-21.5, -82.0, SEAT_Z - 1.0), (-23.2, -82.0, 25.0),
               (-23.2, -82.0, 0.0), (-23.2, -82.0, -24.0), (-20.0, -84.0, -40.0),
               finger_point("thumb", 22.0, 15.0), finger_point("thumb", 40.0, 15.0),
               finger_point("thumb", 60.0, 14.5), finger_point("thumb", 75.0, 13.5),
               finger_point("thumb", 82.0, 9.0, xf=-9.0)],
        "F2": [(L + 2.0, y["F2"], zc), (L - GH_PLUG["out"], y["F2"], zc), (4.5, y["F2"] + 2.0, zc - 2.0),
               (4.0, -36.5, zg), (4.0, -20.0, zg), (4.0, 0.0, zg), (3.5, 5.0, 31.0), (2.0, 9.0, 24.0),
               ff("index", 12.0, 17.5), ff("index", 30.0), ff("index", 45.0), ff("index", 60.0, 15.0),
               ff("index", 75.0, 13.5), finger_point("index", 82.0, 9.0, xf=-9.0)],
        "F3": [(R - 2.0, y["F3"], zc), (R + GH_PLUG["out"], y["F3"], zc), (44.0, y["F3"] + 2.0, zc - 2.0),
               (42.0, -36.5, zg), (42.0, -20.0, zg), (42.0, -5.0, zg), (40.5, 2.5, 33.0), (38.5, 7.0, 24.0),
               ff("middle", 10.0, 17.5), ff("middle", 30.0), ff("middle", 45.0), ff("middle", 60.0, 15.0),
               ff("middle", 75.0, 13.5), finger_point("middle", 82.0, 9.0, xf=9.0)],
        "F4": [(R - 2.0, y["F4"], zc), (R + GH_PLUG["out"], y["F4"], zc), (46.2, y["F4"] + 1.5, zc - 2.0),
               (48.2, -50.5, zg), (48.2, -40.0, zg), (50.2, -35.0, zg), (53.8, -32.0, SEAT_Z - 1.5),
               (57.0, -27.0, 30.0), ff("ring", 2.0, 19.0), ff("ring", 15.0, 16.5), ff("ring", 30.0),
               ff("ring", 45.0), ff("ring", 60.0, 15.0), ff("ring", 75.0, 13.5),
               finger_point("ring", 82.0, 9.0, xf=9.0)],
        "USB": [(ux, uy - 8.0, uz), (ux, uy - 26.0, uz - 0.6), (24.5, -93.0, za + CABLE_R["USB"]),
                (24.5, -100.0, SEAT_Z + 1.0), (24.5, -108.0, 30.0), (24.5, -118.0, 36.0)],
        # module connector -> through the plate window -> tie slots on the right leg -> off the leg's
        # right edge, down onto the saddle -> over the F3 groove -> own groove -> on top of the F4
        # cable (tied with it) -> own groove -> CAM anchor -> on top of the USB cable at its anchor
        "CAM": [cam_to_hand(0.0, 2.0, -9.5), cam_to_hand(7.0, 0.0, -11.5), cam_to_hand(7.0, ty, -10.9),
                cam_to_hand(13.5, ty - 1.5, -10.9), (40.0, -26.6, 38.8), (42.0, -26.3, SEAT_Z + rc),
                (44.5, -26.3, zgc), (49.5, -28.3, zgc), (50.2, -33.0, zgc), (49.8, -35.6, SEAT_Z + rc),
                (48.2, -40.0, SEAT_Z + rc), (48.2, -50.5, SEAT_Z + rc), (47.8, -56.0, zgc), (47.2, -62.0, zgc),
                (46.5, -82.0, zgc), (26.5, -93.0, za + 2 * CABLE_R["USB"] + rc), (26.0, -100.0, SEAT_Z + 4.6),
                (25.5, -108.0, 33.5), (25.5, -118.0, 39.5)],
    }
