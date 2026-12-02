"""Single-source design parameters for the Amazing Hand FSR400B actuator puck,
slip-on fingertip sleeve, contoured backing shim, and 2-cavity silicone mold.

All dimensions in mm, angles in degrees. Plain Python (no FreeCAD import) so
build_puck.py, check_fit.py, and render_puck.py share identical geometry.

Coordinate frame (Amazing Hand native finger frame):
  +X : lateral across finger width (Distal_Shell X in [-10.78, +10.78])
  +Y : distal along finger length (PIP ~52.2 -> fingertip apex 93.395)
  +Z : dorsal (+Z back of finger, -Z palmar grasping pad)
"""
import math

# ------------------------------------------------------------------------------
# Reference Pollen Robotics Amazing Hand CAD (CC BY 4.0; never committed here)
MAIN_COMMIT = "3e8241074df3436a3044ced4881e3bb2133aa725"
DISTAL_SHELL_REL = "cad/step/Amazing Hand Parts - Distal_Shell.step"
DISTAL_BONE_REL = "cad/step/Amazing Hand Parts - Distal.step"

# Measured envelope of Pollen Robotics Amazing Hand Parts - Distal_Shell.step
SHELL_Y_MIN = 52.213
SHELL_Y_MAX = 93.395
SHELL_HALF_W = 10.776
SHELL_Z_MIN = -10.038
SHELL_Z_MAX = 13.676
SHELL_PIN_Y = 74.44
SHELL_PIN_R = 3.00

# ------------------------------------------------------------------------------
# Interlink FSR400B Short Tail reference geometry (PDS-10004-C & fsr_wiring.md)
FSR_OUTER_D = 7.62          # outer adhesive / spacer ring diameter
FSR_ACTIVE_D = 5.08         # active sensing circle diameter (0.200 in)
FSR_THICK = 0.30            # PET + spacer + semiconductor stack thickness
FSR_TAIL_W = 4.10           # polyester flex-tail neck width
FSR_PIN_TAB_W = 6.35        # width at crimped 2.54 mm pin termination
FSR_TAIL_ARC_DEG = 90.0     # smooth quarter-turn from palmar pad to lateral flank
FSR_TAIL_STRAIGHT_L = 6.50  # straight lateral tail run to pin shoulder
FSR_PIN_PITCH = 2.54        # standard 0.1" crimped pins
FSR_PIN_LEN = 4.00          # crimped pin projection length
FSR_PIN_SQ = 0.64           # crimped pin cross-section
FSR_MIN_BEND_R_REQ = 4.00   # engineering minimum tail bend radius requirement
TAPE_THICK = 0.10           # thin <= 0.10 mm non-foam double-sided film tape

# ------------------------------------------------------------------------------
# Concentric actuator boss & alignment skirt (shared across Parts A, B, C)
BOSS_D = 4.40               # flat inner contact boss (< 5.08 mm active circle)
BOSS_RADIAL_MARGIN = (FSR_ACTIVE_D - BOSS_D) / 2.0   # 0.340 mm (>= 0.30 mm!)
BOSS_BASE_D = 5.04          # 41-deg print-safe frustum root (< 5.08 mm active!)
BOSS_STEP_A = 0.35          # Part A boss stand-off above annular spacer relief
BOSS_STEP_B = 0.32          # Part B boss stand-off (41.0 deg overhang tip-down!)
SKIRT_ID = 7.90             # Part A recessed alignment skirt ID (+0.14 mm/side)
SKIRT_RECESS = 0.35         # Part A skirt axial recess past boss contact face
SKIRT_TAIL_NOTCH_W = 4.80   # Part A tail exit notch width (+0.35 mm/side)

# ------------------------------------------------------------------------------
# Part A: Standalone TPU 85A-95A Actuator Dome Puck (fsr400b_dome_puck)
# Printed inverted (berry touch pad flat on bed Z=0, boss & skirt facing +Z)
# so every inner relief, boss, skirt, and tail notch has 0.0 mm2 overhang.
PUCK_OD = 9.00              # outer fingertip touch pad diameter (8.0-9.0 mm)
PUCK_BED_D = 5.20           # bed-contact berry-gentle pad crest diameter
PUCK_DOME_CHORDS = [        # (z_mm, radius_mm) from Z=0; every segment <= 42 deg!
    (0.00, 2.60),           # flat-crowned soft berry contact land (Ø 5.20)
    (0.75, 3.25),           # 40.9 deg from vertical
    (1.50, 3.90),           # 40.9 deg from vertical
    (2.15, 4.35),           # 34.7 deg from vertical
    (2.50, 4.50),           # 23.2 deg from vertical -> Ø 9.00 outer pad
]
PUCK_CORE_TOP_Z = 2.85      # annular spacer-ring relief floor Z (0.35 mm core)
PUCK_BOSS_TOP_Z = PUCK_CORE_TOP_Z + BOSS_STEP_A       # 3.20 mm
PUCK_SKIRT_TOP_Z = PUCK_BOSS_TOP_Z + SKIRT_RECESS     # 3.55 mm total height

# ------------------------------------------------------------------------------
# Palmar Pad Frame on Amazing Hand Distal_Shell (local u, v, w coordinates)
#   u = (+1, 0, 0)                      : lateral (+X, flex-tail exit direction)
#   v = (0, +cos(tilt), +sin(tilt))     : distal along palmar tangent
#   w = (0, +sin(tilt), -cos(tilt))     : outward palmar normal (~ -Z)
PAD_Y = 81.00               # 12.4 mm from fingertip apex (clear of pin Y<=77.44)
PAD_Z0 = -9.95              # datum 0.03 mm outside Distal_Shell apex (-9.921)
PAD_TILT_DEG = 4.00         # matches local Distal_Shell palmar slope (+4.02 deg)

# Stackup along outward palmar normal +w from PAD_ORIGIN = (0, PAD_Y, PAD_Z0):
BACKING_D = 8.40            # contoured rigid PETG backing shim OD
BACKING_SHELL_GAP = 0.08    # adhesive clearance between Distal_Shell and shim
BACKING_W0 = 0.08           # center of shim back surface
BACKING_W1 = 0.50           # dead-flat FSR mounting face (0.42 mm center thick)
FSR_W0 = 0.55               # FSR400B bottom (+0.05 mm nominal adhesive gap)
FSR_W1 = FSR_W0 + FSR_THICK # 0.85 mm (FSR400B active membrane top face)

# Smooth developable cylindrical flex-tail wrap around +X lateral flank
TAIL_BEND_R = 7.20          # pure circular bend radius (7.20 mm >= 4.00 mm!)
# Arc length from disc edge (u=3.81) through 90 deg = 11.31 mm; +6.50 mm straight = 17.81 mm

# ------------------------------------------------------------------------------
# Part B: Slip-On TPU 85A-95A Amazing Hand Fingertip Sleeve (fingertip_fsr_sleeve)
# Printed Tip-Down (+Y nose flat on bed Z_print=0, proximal open rim facing +Z_print)
SLEEVE_Y_MIN = 64.00        # proximal collar rim (11.8 mm clear of PIP Y=52.2)
SLEEVE_Y_TIP_OUTER = 94.80  # outer nose flat print-bed face (+1.40 mm past tip)
SLEEVE_FIT_CLEAR = 0.28     # uniform radial slip-fit clearance around Distal_Shell
SLEEVE_WALL = 1.80          # nominal TPU sleeve wall thickness
SLEEVE_NOSE_MAX_SLOPE = 0.88  # tan(41.3 deg) < tan(45 deg) -> 0.0 mm2 overhang!

# Palmar integrated boss & berry dome on Part B (in Pad Frame +w):
SLEEVE_BOSS_W = 0.90        # flat Ø 4.40 mm boss face (+0.05 mm CAD clear to FSR_W1)
SLEEVE_RELIEF_W = SLEEVE_BOSS_W + BOSS_STEP_B  # 1.22 mm (+0.37 mm spacer air gap!)
SLEEVE_RELIEF_D = 8.90      # annular relief pocket OD (clears Ø 8.40 mm backing & Ø 7.62 FSR)
SLEEVE_DOME_OUTER_W = 3.15  # exterior palmar berry-contact pad peak (1.93 mm TPU)

# Lateral flex-tail strain-relief channel & proximal zip-tie anchor on Part B:
TAIL_CHAN_W = 5.40          # flex-tail channel width in Y (clears 4.10 mm tail)
TAIL_CHAN_BAY_W = 7.20      # widened lateral pin bay width (clears 6.35 mm tabs)
TAIL_CHAN_RAD_CLEAR = 0.55  # radial clearance outside tail outer face (unpinched)
ZIP_Y_CENTER = 68.50        # proximal dorsal-lateral collar anchor Y center
ZIP_SLOT_W = 3.00           # zip-tie tunnel clear width along Y (fits 2.5 mm tie)
ZIP_SLOT_THICK = 1.80       # zip-tie tunnel radial thickness (fits 1.2 mm tie)
ZIP_COLLAR_EXTRA = 2.80     # thickened dorsal-lateral anchor boss wall

# ------------------------------------------------------------------------------
# Part C: 2-Cavity PETG Silicone Casting Mold (fsr400b_silicone_mold)
# Both halves placed side-by-side flat on print bed ZMin = 0.000 mm.
MOLD_LEN_X = 46.00          # X length of each mold half
MOLD_WID_Y = 22.00          # Y width of each mold half
MOLD_BASE_H = 7.20          # height of 2-cavity dome base
MOLD_LID_H = 5.60           # base thickness of core lid (pins/cores rise above)
MOLD_CAVITY_PITCH = 20.00   # cavities at X = -10.0, +10.0 mm
MOLD_CAVITY_D = 9.00        # true-spherical berry-gentle dome cavity OD
MOLD_CAVITY_DEPTH = 3.15    # total cavity depth (1.90 dome + 0.55 core + 0.70 boss/skirt)
MOLD_DOME_H = 1.90          # spherical cap depth -> R_sphere = (4.5^2+1.9^2)/(3.8) = 6.279 mm
MOLD_MOAT_ID = 10.60        # silicone overflow relief moat ID
MOLD_MOAT_OD = 12.60        # silicone overflow relief moat OD
MOLD_MOAT_DEPTH = 0.90      # overflow moat depth
MOLD_PIN_POS = [(-18.5, -6.5), (18.5, 6.5)]  # asymmetric diagonal registration
MOLD_PIN_D = 4.00           # alignment dowel pin OD (on core lid)
MOLD_SOCKET_D = 4.35        # alignment socket ID (in base, +0.175 mm/side)
MOLD_PIN_H = 3.60           # dowel pin height
MOLD_SOCKET_DEPTH = 4.20    # socket depth (0.60 mm bottom clearance)
MOLD_VENT_D = 1.40          # vertical air-bleed vent hole through core lid (clears R=2.20..3.95)
MOLD_PLATE_Y_GAP = 6.00     # bed spacing between base & core lid halves

# ------------------------------------------------------------------------------
# Print profiles & physics reference constants
TPU_DENSITY_G_CM3 = 1.21    # Shore 85A-95A TPU filament density
PETG_DENSITY_G_CM3 = 1.27   # PETG filament density
OPENEMS_PRELOAD_G = 26.0    # GRAPH_RF operating preload target (0.255 N)
OPENEMS_RES_4X_G = 0.016    # verified openEMS 4x OSR incremental force floor (g)
BARE_DEADZONE_G = 20.0      # bare Interlink FSR400B spacer actuation knee (g)


def pad_basis():
    """Return right-handed orthonormal (origin, u, v, w) in the Amazing Hand Distal_Shell frame.

    +u = (+1, 0, 0)                      : lateral (+X, flex-tail exit direction)
    +v = (0, -cos(tilt), -sin(tilt))     : proximal (-Y, aligns with +Z_print in tip-down print!)
    +w = (0, +sin(tilt), -cos(tilt))     : outward palmar normal (~ -Z); u x v = +w (det = +1)
    """
    t = math.radians(PAD_TILT_DEG)
    origin = (0.0, PAD_Y, PAD_Z0)
    u = (1.0, 0.0, 0.0)
    v = (0.0, -math.cos(t), -math.sin(t))
    w = (0.0, math.sin(t), -math.cos(t))
    return origin, u, v, w


def pad_to_hand(u_val, v_val, w_val):
    """Map local Pad Frame (u, v, w) coordinates to Amazing Hand (X, Y, Z)."""
    o, u, v, w = pad_basis()
    return (
        o[0] + u_val * u[0] + v_val * v[0] + w_val * w[0],
        o[1] + u_val * u[1] + v_val * v[1] + w_val * w[1],
        o[2] + u_val * u[2] + v_val * v[2] + w_val * w[2],
    )
