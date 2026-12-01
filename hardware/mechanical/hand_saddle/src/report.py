#!/usr/bin/env python3
"""Turn the check results into mechanical/checks/fit_report.md and check_results.json.

Usage:  python3 -I report.py <work dir> <checks dir>

Reads <work dir>/<variant>/fit_exact.json (check_fit.py), fit_mesh.json (check_mesh.py),
<work dir>/print_check.json (slice_check.py) and <work dir>/build_info.json (build_mount.py).
Every number in the report comes from those files; the pass criteria are written next to them.
"""
import datetime
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

WORK, OUTD = sys.argv[1], sys.argv[2]
os.makedirs(OUTD, exist_ok=True)


def load(*p):
    path = os.path.join(WORK, *p)
    return json.load(open(path)) if os.path.exists(path) else None


variants = [v for v in P.VARIANTS if load(v, "fit_mesh.json")]
EX = {v: load(v, "fit_exact.json") for v in variants}
ME = {v: load(v, "fit_mesh.json") for v in variants}
PR = load("print_check.json")
BI = load("build_info.json")
L = []
FAILS = []


def w(s=""):
    L.append(s)


def ok(cond, what):
    if not cond:
        FAILS.append(what)
    return "pass" if cond else "**FAIL**"


def f1(x, nd=1):
    return "–" if x is None else (("%." + str(nd) + "f") % x if isinstance(x, (int, float)) else str(x))


def cam_label(c):
    cc = P.CAMERAS[c]
    return "%s bracket (`%s.stl`: lens at %s, pitched %.0f°)" % (c, cc["file"], tuple(cc["lens"]), cc["pitch"])


EXPECTED_CONTACT = {
    "saddle | Top_Shell": "peg bottoms on the well floors",
    "saddle | pcb": "board lies on the seat",
    "saddle | bracket": "bracket base on the camera pad",
    "bracket | camera": "module on its standoffs",
    "inserts | pcb": "M2 inserts flush under the board",
    "inserts | bracket": "M3 inserts flush under the bracket",
    "screws_pcb | pcb": "screw heads on the board",
    "screws_cam | bracket": "screw heads on the bracket",
    "screws_shell | saddle": "screw heads on the counterbore floors",
    "screws_module | camera": "screw heads on the module"}
EXPECTED_OVERLAP = {
    "screws_shell | Hand_Plate": "thread engagement in the Ø2.0 pilots (expected)",
    "screws_shell | Wrist_Interface": "thread engagement in the Ø2.0 pilots (expected)",
    "inserts | saddle": "heat-set inserts melt into their holes (expected)",
    "screws_module | bracket": "M2 self-tapping screws in Ø1.8 pilots (expected)",
}
EXPECTED_NEAR = {
    "saddle | Palm_Shell": "the thumb-arm foot stops %.1f mm short of the palm shell (it bears on it only when the "
                           "arm is pushed towards the hand)" % P.ARM["foot"]["gap"],
}


def interference_table(v, A, label):
    w("| Pair | Intersection mm³ | Min distance mm | Result |")
    w("|---|---:|---:|---|")
    n_far = 0
    for k, r in A.items():
        a, b = k.split(" | ")
        vol, d = r["volume_mm3"], r["min_dist_mm"]
        if k in EXPECTED_OVERLAP:
            res = EXPECTED_OVERLAP[k]
        elif a.startswith("cable_") and b == "pcb" and a != "cable_CAM":
            res = "cable starts inside its plug (expected)"
        elif vol is None:
            res = ("contact (expected: %s)" % EXPECTED_CONTACT[k] if k in EXPECTED_CONTACT and d == 0
                   else ok(isinstance(d, str) or d > 0, "%s %s %s touches" % (v, label, k))
                   + " (PCB mesh is not a closed volume: distance only)")
        elif vol > 0.01:
            res = ok(False, "%s %s %s intersects %.2f mm3" % (v, label, k, vol))
        elif isinstance(d, (int, float)) and d == 0:
            res = ("contact (expected: %s)" % EXPECTED_CONTACT[k] if k in EXPECTED_CONTACT
                   else "contact" if a.startswith("screws") or a.startswith("inserts")
                   else ok(False, "%s %s %s unexpected contact" % (v, label, k)))
        elif k in EXPECTED_NEAR and isinstance(d, (int, float)) and d < 1.0:
            res = "pass: " + EXPECTED_NEAR[k]
        else:
            res = "pass"
        interesting = (isinstance(d, (int, float)) and d < 10) or (vol or 0) > 0.01 or k in EXPECTED_OVERLAP
        if interesting:
            w("| %s | %s | %s | %s |" % (k.replace(" | ", " ↔ "), f1(vol, 2), f1(d, 2), res))
        else:
            n_far += 1
    w()
    return n_far


def finger_table(fs, v, label):
    tn = list(next(iter(fs.values())).keys())
    w("| Finger | " + " | ".join(tn) + " |")
    w("|---|" + "---:|" * len(tn))
    for n, row in fs.items():
        cells = []
        for t in tn:
            c = row[t]["min_clearance_mm"]
            pose = row[t].get("at_pose")
            cells.append((f1(c) + (" (%s)" % pose if pose and c is not None and c < 15 else ""))
                         + ("" if c is None or c >= 3 else " **FAIL**"))
            if c is not None and c < 3:
                FAILS.append("%s %s finger %s vs %s" % (v, label, n, t))
        w("| %s | %s |" % (n, " | ".join(cells)))
    w()


def access_table(acc, v, label):
    w("| Item | Blocked by (mm³) | Result |")
    w("|---|---|---|")
    by_design = {"screw S3": "under the camera: remove the module (4 × M2) and the bracket (2 × M3) first",
                 "bracket screw C2": "under the module: fit C2 before the module, as in the assembly steps"}
    for k, hits in acc.items():
        note = next((t for p_, t in by_design.items() if k.startswith(p_)), None)
        if not hits:
            res = "free"
        elif note:
            res = "by design: " + note
        else:
            res = ok(False, "%s %s access %s" % (v, label, k))
        w("| %s | %s | %s |" % (k, ", ".join("%s %.0f" % (a, b) for a, b in hits.items()) or "–", res))
    w()


def latch_table(lz, v, label):
    w("| Zone ↔ cable | Intersection mm³ | Min distance mm | Result |")
    w("|---|---:|---:|---|")
    for k, r in lz.items():
        w("| %s | %s | %s | %s |" % (k.replace(" | ", " ↔ "), f1(r["volume_mm3"], 2), f1(r["min_dist_mm"], 2),
                                      ok(r["volume_mm3"] < 0.01 and r["min_dist_mm"] >= 1.0, "%s %s latch zone %s" % (v, label, k))))
    w()


def keepout_table(ko, v, label):
    w("| Intersection | mm³ | Result |")
    w("|---|---:|---|")
    for k, val in ko.items():
        if "bbox" in k:
            continue
        whole = "whole route" in k
        res = "expected: cable lies on the finger" if whole and val > 0 else ok(val < 0.01, "%s %s %s" % (v, label, k))
        w("| %s | %s | %s |" % (k.replace(" | ", ": "), f1(val, 2), res))
    bb = ko["bracket+camera bbox (x0,y0,z0,x1,y1,z1)"]
    w()
    w("Bracket + camera envelope: X %.1f..%.1f, Y %.1f..%.1f, Z %.1f..%.1f (K1: X 4.5..44.5, Y −28..12, Z 35..70; "
      "nothing else of ours is in that region)." % (bb[0], bb[3], bb[1], bb[4], bb[2], bb[5]))
    w()


def view_table(cv, v, label):
    w("| Pose | Finger | Point | h ° | v ° | Distance mm | In K2 | In the image | Visible | Blocked by mount or cables |")
    w("|---|---|---|---:|---:|---:|---|---|---|---|")
    for k, r in cv.items():
        pose, n, lab = k.split()
        if n == "thumb" and pose in ("open", "30%"):
            continue
        w("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            pose, n, lab, r["h_deg"], r["v_deg"], r["dist_mm"], "yes" if r["inside_k2"] else "no",
            "yes" if r.get("in_image") else "no", "yes" if r["visible"] else "no",
            ", ".join(r["blocked_by_mount_or_cables"]) or "–"))
    mount = ("saddle", "bracket", "pcb")
    blocked_in_fov = [k for k, r in cv.items() if r["inside_k2"] and set(r["blocked_by_mount_or_cables"]) & set(mount)]
    by_cable = [k for k, r in cv.items() if r["inside_k2"] and r["blocked_by_mount_or_cables"] == ["cables"]]
    w()
    w("Rays inside K2 blocked by the saddle, a bracket or the board: %s %s. Rays inside K2 that meet a cable first: "
      "%s (%s). The cable parts fixed on the saddle are outside K2 (§5), so these are the FSR cables lying on the "
      "fingers' backs, over the point. (Rays outside K2 that pass through the saddle point steeply down or "
      "backwards, where the camera cannot see anyway.) The thumb is behind and below the lens and is never in view." % (
          len(blocked_in_fov), ok(not blocked_in_fov, "%s %s camera rays" % (v, label)), len(by_cable),
          ", ".join(by_cable) or "none"))
    w()
    for lab, txt in (("nail", "Fingertips (the nail point on the back of each distal phalanx)"),
                     ("pip", "Middle knuckles (the back of each PIP joint)")):
        w("%s of index, middle and ring that are both inside the image of a typical module (%.0f° × %.0f°) and "
          "not hidden behind another part, per pose: %s." % (txt, P.IMG_HFOV, P.IMG_VFOV, ", ".join(
              "%s %d/3" % (pose, view_count(cv, pose, lab)) for pose in ("open", "30%", "half", "closed"))))
        w()


def view_count(cv, pose, lab):
    return sum(1 for k, r in cv.items() if k.split()[0] == pose and k.split()[1] != "thumb" and k.split()[2] == lab
               and r.get("in_image") and r["visible"])


def loop_table(ml):
    w("| Cable | From (saddle edge) | To (proximal fixing) | Hump above the chord mm | Top Z | In K2 mm³ | Share of the loop in the image |")
    w("|---|---|---|---:|---:|---:|---:|")
    for k, r in ml.items():
        w("| %s | %s | %s | %.1f | %.1f | %.1f | %.0f %% |" % (k, tuple(r["from"]), tuple(r["to"]), r["hump_mm"], r["top_z"],
                                                          r["in_k2_mm3"], r["share_of_loop_in_image_pct"]))
    w()


def wrist_section(wr, v, label):
    w("The SO-101 follower URDF (SO-ARM100 `Simulation/SO101`) supplies the wrist link (roll servo + "
      "`wrist_roll_pitch`) and the lower arm (under-arm, wrist motor holder, wrist-flex servo). Mapping: "
      + wr["hand_to_gripper_frame"] + ". Method: " + wr["method"] + ".")
    w()
    rv = wr["roll_vs_wrist_link_min_clearance_mm"]
    w("- **Roll, full 360° in 10° steps**, against the wrist link: minimum clearance of the mount, board, "
      "camera, plugs and fixed cables **%.1f mm**; of the bare hand %.1f mm (the SO-ARM interface plate next "
      "to the servo, Pollen's design). %s" % (rv["mount_min"], rv["hand_min"], ok(rv["mount_min"] >= 3, "%s %s roll" % (v, label))))
    fr = wr["flex_range_vs_lower_arm"]
    rng = {json.dumps(x["hand_with_mount_free_flex_deg"]) for x in fr["per_roll_15deg"].values()}
    rng_h = {json.dumps(x["hand_only_free_flex_deg"]) for x in fr["per_roll_15deg"].values()}
    w("- **Flex %.0f..%.0f° (URDF limits) × roll 0..345° in 15° steps**, against the lower arm: collision-free "
      "flex range with the mount %s, without it %s, at every roll angle. Poses where only the mount or the "
      "camera would touch the arm: %d. %s" % (fr["flex_limits_deg"][0], fr["flex_limits_deg"][1],
                                             " / ".join(sorted(rng)), " / ".join(sorted(rng_h)),
                                             len(fr["poses_where_only_the_mount_or_camera_collides"]),
                                             ok(not fr["poses_where_only_the_mount_or_camera_collides"], "%s %s flex" % (v, label))))
    w("- Not checked: the cables' service loop across the roll joint (it is meant to move), the upper arm and "
      "base (far from the hand), and self-collision of the hand with a grasped object.")
    w()


def cam_cable_section(cc, v, label):
    a, b = cc["vs_bracket_after_tie"], cc["vs_camera_after_tie"]
    w("Camera cable from its tie point on the bracket %s to the CAM anchor, against the bracket: %s mm³, %s mm; "
      "against the camera: %s mm³, %s mm. Lowest point of that stretch: Z %s (on the saddle). %s" % (
          tuple(cc["tie_point_hand"]), f1(a["volume_mm3"], 2), f1(a["min_dist_mm"], 2), f1(b["volume_mm3"], 2),
          f1(b["min_dist_mm"], 2), cc["lowest_free_point_z"],
          ok((a["volume_mm3"] or 0) < 0.5 and (b["volume_mm3"] or 0) < 0.01,
             "%s %s camera cable vs bracket" % (v, label))))
    w()


w("# Fit and printability report: Amazing Hand dorsal saddle (`STM32G431` 28 × 34 mm) and camera brackets")
w()
w("Generated by `src/make_all.sh` (%s). Every number below was computed from the CAD by the scripts in "
  "[`src/`](../src/): exact B-rep probes in FreeCAD (`check_fit.py`), mesh booleans, ray casts and distance queries "
  "(`check_mesh.py`, trimesh + manifold3d), and the PrusaSlicer command line (`slice_check.py`). "
  "Target PCB: `fsr_usb_stm32g431` Rev-B (`28.0 × 34.0 × 1.6 mm`, `STM32G431CBT6` + `LSM6DSV` IMU + `ZTS6216` top-port mic). "
  "Hand versions checked: %s. Camera brackets checked: %s. Nothing here was measured on a printed part." %
  (datetime.date.today().isoformat(), ", ".join(variants), ", ".join(P.CAMERAS)))
w()
w("Frames and names: Amazing Hand frame (origin = index MCP gimbal centre, +X towards ring finger, +Y along fingers, "
  "+Z dorsal, mm). *Saddle* = the printed part on the back of the hand, *bracket* = a camera bracket, *camera* = a 32 × 32 mm UVC module "
  "stand-in (board, M12 holder, lens), *plugs* = JST GH plug envelopes (%.1f × %.1f × %.1f mm outside each "
  "mating face) and the USB-C overmold envelope (%.1f × %.1f × %.0f mm, centred on the receptacle), *cables* = the "
  "cable centre lines of `params.cable_routes()` swept with their radius (FSR %.1f, USB %.1f, camera %.1f mm)."
  % (P.GH_PLUG["w"], P.GH_PLUG["h"], P.GH_PLUG["out"], P.USB_PLUG["w"], P.USB_PLUG["t"], P.USB_PLUG["len"],
     P.CABLE_R["F"], P.CABLE_R["USB"], P.CABLE_R["CAM"]))
w()
w("Sections 1–9 use the default camera, %s. Section 10 repeats every camera-dependent check for the other "
  "bracket(s)." % cam_label(P.CAMERA))
w()

for v in variants:
    ex, me = EX[v], ME[v]
    lab0 = P.CAMERA
    w("## Hand version: %s" % v)
    w()
    # ------------------------------------------------------------------ interference
    w("### 1. Interference and clearance (fingers open and fully closed)")
    w()
    w("Criterion: no printed part, the PCB, the camera or a plug intersects the hand (volume 0). "
      "Contact (distance 0) is expected only where a part is meant to bear: peg bottoms on the well floors, "
      "the board and the bracket on the saddle top. Distances below 25 mm are exact to about 0.05 mm; "
      "'>25' means the bounding boxes are more than 25 mm apart.")
    w()
    n_far = interference_table(v, me["interference"], lab0)
    w("All other %d pairs are 10 mm or more apart (saddle, bracket, camera, PCB, plugs and fixed cables "
      "against the top shell, hand plate, wrist interface, palm shell, SO-ARM interface and all four "
      "fingers in both poses)." % n_far)
    w()
    cam_cable_section(me["cam_cable"], v, lab0)
    # ------------------------------------------------------------------ pegs and screws
    w("### 2. Pegs, screws, peg necks and the PCB interface")
    w()
    w("Exact B-rep probes in FreeCAD, except the necks (ray casts on the saddle mesh).")
    w()
    w("| Screw | Peg bottom Z | Well floor Z | Radial gap peg/well | Rigid part | Pilot top Z | Ø2.0 pilot cylinder bottom Z (drill-point tip) | "
      "Thread engagement | Tip above the cylinder bottom | Result |")
    w("|---|---:|---:|---:|---|---:|---|---:|---:|---|")
    for k, pg in ex["pegs"].items():
        sc = ex["screws"][k]
        cond = (abs(pg["peg_bottom_minus_floor_mm"] or 0) < 0.05 and (pg["radial_gap_mm"] or 0) > 0
                and (sc["thread_engagement_mm"] or 0) >= 5.0 and (sc["tip_to_cylinder_bottom_mm"] or 0) >= 1.0)
        w("| %s | %s | %s | %s | %s | %s | %s (%s) | %s | %s | %s |" % (
            k, f1(pg["peg_bottom_z"], 2), f1(max(pg["well_floor_z"]) if pg["well_floor_z"] else None, 2),
            f1(pg["radial_gap_mm"], 2), sc["rigid_part"], f1(sc["pilot_top_z"], 1), f1(sc["pilot_cylinder_bottom_z"], 1),
            f1(sc["pilot_bottom_z"], 1), f1(sc["thread_engagement_mm"], 1), f1(sc["tip_to_cylinder_bottom_mm"], 1),
            ok(cond, v + " screw " + k)))
    w()
    sc0 = list(ex["screws"].values())[0]
    w("Screw: %.0f mm long, head seat (counterbore floor) at Z %.1f, so the tip is at Z %.1f. Criteria: peg bottom on "
      "the well floor, peg narrower than the well, at least 5 mm of thread, tip at least 1 mm above the bottom of "
      "the pilot's cylindrical part (the drill-point cone below it is not counted). A %.0f mm screw also fits "
      "(tip at Z %.1f, %s mm of thread); a %.0f mm one would end %.1f mm below the cylinder bottom." % (
          P.SCREW_LEN, P.CBORE_FLOOR_Z, P.CBORE_FLOOR_Z - P.SCREW_LEN, P.SCREW_LEN_ALT,
          sc0["alt_screw"]["tip_z"], f1(sc0["alt_screw"]["thread_engagement_mm"]), P.SCREW_LEN + 3,
          (sc0["pilot_cylinder_bottom_z"] or 0) - (P.CBORE_FLOOR_Z - P.SCREW_LEN - 3)))
    w()
    w("**Peg necks.** The counterbore (Ø%.1f) is wider than the peg (Ø%.1f), so the saddle body hangs on each peg "
      "only through the ring between them, from the saddle's underside up to the counterbore floor. Its height is "
      "measured along %d vertical rays per peg (every 2° at radii %s mm). Criterion: at least %.1f mm everywhere." % (
          P.CBORE_D, P.PEG_D, list(me["neck"].values())[0]["rays"], " to ".join(f1(x, 2) for x in list(me["neck"].values())[0]["ring_r_mm"]),
          P.NECK_MIN))
    w()
    w("| Peg | Neck min mm | 5th percentile | Median | Result |")
    w("|---|---:|---:|---:|---|")
    for k, n in me["neck"].items():
        w("| %s | %.2f | %.2f | %.2f | %s |" % (k, n["min_mm"], n["p5_mm"], n["median_mm"],
                                              ok(n["min_mm"] >= P.NECK_MIN, "%s neck %s" % (v, k))))
    w()
    pcb = ex["pcb"]
    w("| PCB interface | Value | Result |")
    w("|---|---|---|")
    w("| M2 holes read from the board STEP (hand XY) | %s | |" % pcb["m2_holes_in_step"])
    w("| Largest offset hole ↔ insert axis | %s mm | %s |" % (pcb["hole_to_insert_max_offset"],
                                                         ok(pcb["hole_to_insert_max_offset"] is not None and pcb["hole_to_insert_max_offset"] < 0.05, v + " pcb holes")))
    w("| Saddle material above the seat plane inside the board outline | %s mm³ | %s |" % (
        pcb["saddle_material_above_seat_mm3"], ok(pcb["saddle_material_above_seat_mm3"] < 0.01, v + " seat")))
    w("| Board outline area with saddle material right under it | %s %% (the rest: insert holes, the plug-side "
      "grooves and the two %.1f mm reliefs under the USB-C shell legs) | %s |" % (
          pcb["board_area_supported_pct"], P.USB_LEG_RELIEF["depth"], ok(pcb["board_area_supported_pct"] > 80, v + " support")))
    w("| Board top of tallest part (GH connectors J1–J4) | Z %s | |" % pcb["pcb_top_z_max"])
    w("| Exact B-rep intersection: full 196-solid `fsr_usb_stm32g431.step` ↔ saddle | %.4f mm³ | %s |" % (
        pcb["brep_pcb_vs_saddle_mm3"], ok(pcb["brep_pcb_vs_saddle_mm3"] < 0.01, v + " brep pcb vs saddle")))
    for c in P.CAMERAS:
        vb, db = pcb["brep_pcb_vs_bracket_" + c]
        vc, dc_ = pcb["brep_pcb_vs_camera_" + c]
        w("| Exact B-rep: `fsr_usb_stm32g431.step` ↔ %s bracket / camera | %.3f / %.3f mm³ (min %.2f / %.2f mm) | %s |" % (
            c, vb, vc, db, dc_, ok(vb < 0.01 and vc < 0.01 and db >= 2.0, "%s brep pcb vs %s" % (v, c))))
    w()
    if "pcb_manifold" in me:
        w("**Per-component `manifold3d` 3D boolean interference (`fsr_usb_stm32g431.step` solids):**")
        w()
        w("| Component solid | Watertight | vs Saddle (mm³ / mm) | vs %s Bracket (mm³ / mm) | vs %s Camera (mm³ / mm) | vs Hand max mm³ (min mm) | Result |" % (lab0, lab0))
        w("|---|---|---:|---:|---:|---:|---|")
        for pk, r in sorted(me["pcb_manifold"].items()):
            vs, vb, vc = r["vs_saddle"], r["vs_bracket"], r["vs_camera"]
            hv = r["vs_hand_max_vol_mm3"]
            cond = (r["is_volume"] and (vs["volume_mm3"] or 0.0) < 0.01 and (vb["volume_mm3"] or 0.0) < 0.01
                    and (vc["volume_mm3"] or 0.0) < 0.01 and (hv is None or hv < 0.01))
            w("| `%s` | %s | %s / %s | %s / %s | %s / %s | %s (%s) | %s |" % (
                pk, "yes" if r["is_volume"] else "NO",
                f1(vs["volume_mm3"], 3), f1(vs["min_dist_mm"], 2),
                f1(vb["volume_mm3"], 3), f1(vb["min_dist_mm"], 2),
                f1(vc["volume_mm3"], 3), f1(vc["min_dist_mm"], 2),
                f1(hv, 3), f1(r["vs_hand_min_dist_mm"], 2),
                ok(cond, "%s pcb_manifold %s" % (v, pk))))
        w()
    if "bottom_test_pads_isolation" in pcb:
        w("**Bottom debug test pads (`TP1–TP6` on `B.Cu`) vs. metal fasteners & brass inserts:**")
        w()
        w("| Pad | Hand XY (mm) | Nearest metal (mm) | Breakdown (inserts / PCB screws / shell screws / cam screws) | Result |")
        w("|---|---|---:|---|---|")
        for tp, r in sorted(pcb["bottom_test_pads_isolation"].items()):
            pm = r["per_metal_mm"]
            w("| `%s` | %s | %.2f | %.2f / %.2f / %.2f / %.2f | %s |" % (
                tp, tuple(r["hand_xy"]), r["min_dist_mm"],
                pm["inserts"], pm["screws_pcb"], pm["screws_shell"], pm["screws_cam"],
                ok(r["min_dist_mm"] >= 3.0, "%s %s metal clearance" % (v, tp))))
        w()
    w("Section thickness under features (saddle underside = shell + %.1f mm), and the USB anchor bridge:" % P.GAP)
    w()
    w("| Feature | Material left | Result |")
    w("|---|---:|---|")
    for k, s in ex["sections"].items():
        val = list(s.values())[0]
        w("| %s | %.2f mm | %s |" % (k, val, ok(val >= 0.6, v + " section " + k)))
    w()
    # ------------------------------------------------------------------ fingers
    w("### 3. Finger sweep: flexion, extension and abduction")
    w()
    w("Poses, with Pollen's finger parts: %s. Minimum clearance (±0.5 mm, surface samples) to each of our "
      "parts over all poses; the pose of the minimum is given when it is under 15 mm. Criterion: ≥ 3 mm." %
      "; ".join(me["finger_poses"]))
    w()
    finger_table(me["finger_sweep"], v, lab0)
    # ------------------------------------------------------------------ access
    w("### 4. Tool and finger access from above (everything assembled)")
    w()
    w("A vertical cylinder above each item (driver Ø6 for the shell screws, Ø4.5 for the PCB screws, "
      "Ø6 hex key for the bracket screws, Ø10 fingertip for BOOT, Ø8 fingertip over each GH latch) is "
      "intersected with the bracket, camera, PCB and cables.")
    w()
    access_table(me["access"], v, lab0)
    if "mk1_acoustic" in me:
        mk = me["mk1_acoustic"]
        mk_ok = (not mk["cylinder_d4_all_hits"] and not mk["cylinder_d6_mount_hits_mm3"]
                 and not mk["cone_60deg_h30_hits_mm3"])
        w("**`MK1` (`ZTS6216`) top-port acoustic clearance** at hand %s: vertical Ø4 cylinder (incl. PCB) = `%s`, "
          "vertical Ø6 cylinder (mount/plugs/cables) = `%s`, 60° upward acoustic cone (height 30 mm) = `%s` — **%s**." % (
              tuple(mk["hand_xyz"]), mk["cylinder_d4_all_hits"] or "none",
              mk["cylinder_d6_mount_hits_mm3"] or "none", mk["cone_60deg_h30_hits_mm3"] or "none",
              ok(mk_ok, "%s %s MK1 acoustic" % (v, lab0))))
        w()
    w("Status & fault LED (`D2`/`D3`) line of sight: " + ", ".join("%s %s" % (k, s) for k, s in me["led_line_of_sight"].items()) + ".")
    w()
    w("**Latch and BOOT zones.** The same Ø8 (latch) and Ø10 (BOOT) cylinders, extended down to the seat, "
      "against the camera and USB cables as they lie on the saddle (so that neither can rest on a plug, a latch "
      "or the button). Criterion: no intersection and at least 1 mm clear.")
    w()
    latch_table(me["latch_zones"], v, lab0)
    # ------------------------------------------------------------------ keep-outs
    w("### 5. Camera keep-outs K1 and K2")
    w()
    w("K1 = box X 4.5..44.5, Y −28..12, Z 35..70 reserved for the camera and bracket; K2 = optical pyramid "
      "from the lens centre %s, axis pitched %.0f° down, ±%.0f° horizontal × ±%.0f° vertical, 250 mm long. "
      "Criterion: nothing but the bracket, the camera and its own cable in K1, nothing of ours in K2 (the FSR "
      "cables on the fingers are visible by nature)." % (str(P.LENS_C), P.CAM_PITCH, P.CAM_HFOV / 2, P.CAM_VFOV / 2))
    w()
    keepout_table(me["keepouts"], v, lab0)
    # ------------------------------------------------------------------ camera view
    w("### 6. Hand-eye camera view of the fingers")
    w()
    w("Rays from the lens centre to points on each finger. *h*/*v* = angle right/up of the optical axis. "
      "*In K2* = inside ±%.0f° × ±%.0f°. *In the image* = inside the %.0f° × %.0f° image of a typical module. "
      "*Visible* = the first hand surface on the ray is within 3 mm of the point. Points: *nail* = dorsal surface of "
      "the distal phalanx (y 80), *tip* = finger end, *pad* = the FSR on the palmar side, *pip* = back of the middle "
      "joint (y 52). Once the fingers curl, their tips hide behind their own backs for any camera above the knuckles." % (
          P.CAM_HFOV / 2, P.CAM_VFOV / 2, P.IMG_HFOV, P.IMG_VFOV))
    w()
    view_table(me["camera_view"], v, lab0)
    # ------------------------------------------------------------------ slack loops
    w("### 7. Finger-cable slack loops over the knuckles")
    w()
    w("The mounting spec asks for ≥ 22 mm of slack over each MCP joint. If that loop is left standing up, it "
      "is a circular arc from the last point on the saddle to the first fixing on the proximal phalanx, 22 mm "
      "longer than the chord. Its size and how much of it the camera sees (not a pass/fail criterion; the "
      "README says to lay the loop flat instead):")
    w()
    loop_table(me["mcp_loops"])
    # ------------------------------------------------------------------ wrist
    if "wrist" in me:
        w("### 8. SO-101 wrist roll and wrist flex")
        w()
        wrist_section(me["wrist"], v, lab0)
    # ------------------------------------------------------------------ cables
    w("### 9. FSR cable lengths")
    w()
    w("Route = centre line with the fingers open, from inside the GH plug to the solder joint beside the "
      "FSR; cut length = route + %.1f mm flex allowance (dorsal path growth at MCP 86° + PIP 80°) + 15 mm, "
      "rounded up to 5 mm. Buy 300 mm cables." % (14.5 * math.radians(P.CLOSED[0]) + 14.0 * math.radians(P.CLOSED[1])))
    w()
    w("| Cable | Route mm | Cut to mm |")
    w("|---|---:|---:|")
    for k, c in me["cables"].items():
        if k.startswith("F"):
            w("| %s | %.0f | **%d** |" % (k, c["route_open_mm"], c["cut_length_mm"]))
    w()
    # ------------------------------------------------------------------ other cameras
    for c in P.CAMERAS:
        if c == P.CAMERA:
            continue
        cm = me["cameras"][c]
        P.use_camera(c)
        w("### 10. Camera-dependent checks with the %s" % cam_label(c))
        w()
        w("Interference of the bracket, camera, module screws and camera cable:")
        w()
        interference_table(v, cm["interference_camera"], c)
        if "pcb_manifold_camera" in cm:
            w("Per-component `manifold3d` PCB interference vs %s bracket & camera:" % c)
            w()
            w("| Component solid | vs %s Bracket (mm³ / mm) | vs %s Camera (mm³ / mm) | Result |" % (c, c))
            w("|---|---:|---:|---|")
            for pk, r in sorted(cm["pcb_manifold_camera"].items()):
                vb, vc = r["vs_bracket"], r["vs_camera"]
                cond = r["is_volume"] and (vb["volume_mm3"] or 0.0) < 0.01 and (vc["volume_mm3"] or 0.0) < 0.01
                w("| `%s` | %s / %s | %s / %s | %s |" % (
                    pk, f1(vb["volume_mm3"], 3), f1(vb["min_dist_mm"], 2),
                    f1(vc["volume_mm3"], 3), f1(vc["min_dist_mm"], 2),
                    ok(cond, "%s %s pcb_manifold %s" % (v, c, pk))))
            w()
        cam_cable_section(cm["cam_cable"], v, c)
        w("Finger sweep (all poses of §3) against the bracket and camera:")
        w()
        finger_table(cm["finger_sweep_camera"], v, c)
        w("Access from above:")
        w()
        access_table(cm["access"], v, c)
        if "mk1_acoustic" in cm:
            mk = cm["mk1_acoustic"]
            mk_ok = (not mk["cylinder_d4_all_hits"] and not mk["cylinder_d6_mount_hits_mm3"]
                     and not mk["cone_60deg_h30_hits_mm3"])
            w("`MK1` (`ZTS6216`) top-port acoustic clearance: vertical Ø4 (incl. PCB) = `%s`, vertical Ø6 (mount/plugs/cables) = `%s`, "
              "60° upward cone = `%s` — **%s**." % (
                  mk["cylinder_d4_all_hits"] or "none", mk["cylinder_d6_mount_hits_mm3"] or "none",
                  mk["cone_60deg_h30_hits_mm3"] or "none", ok(mk_ok, "%s %s MK1 acoustic" % (v, c))))
            w()
        w("Status & fault LED (`D2`/`D3`) line of sight: " + ", ".join("%s %s" % (k, s) for k, s in cm["led_line_of_sight"].items()) + ".")
        w()
        latch_table(cm["latch_zones"], v, c)
        w("Keep-outs (K2 from the lens at %s, pitched %.0f°):" % (str(P.LENS_C), P.CAM_PITCH))
        w()
        keepout_table(cm["keepouts"], v, c)
        w("Camera view:")
        w()
        view_table(cm["camera_view"], v, c)
        w("Slack loops left standing up:")
        w()
        loop_table(cm["mcp_loops"])
        if "wrist" in cm:
            w("SO-101 wrist sweeps:")
            w()
            wrist_section(cm["wrist"], v, c)
        P.use_camera(lab0)

# ------------------------------------------------------------------ printing
if PR:
    w("## Printability (PrusaSlicer %s command line)" % "2.9")
    w()
    s = PR["settings"]
    w("Settings: %s, %s mm nozzle, %s mm layers, %s perimeters, %s top / %s bottom layers, %s %s infill, "
      "no supports, no brim; filament density %s g/cm³. Times use PrusaSlicer's default machine limits "
      "(a Prusa-MK3-class printer); a fast printer is quicker." % (
          s["filament_type"], s["nozzle_diameter"], s["layer_height"], s["perimeters"], s["top_solid_layers"],
          s["bottom_solid_layers"], s["fill_density"], s["fill_pattern"], s["filament_density"]))
    w()
    w("| Part (print orientation) | Size mm | Manifold | Filament | Time | Auto-support would add | Facets facing down > 45° / at 45° |")
    w("|---|---|---|---:|---:|---|---:|")
    for n, r in PR["parts"].items():
        inf = r["info"]
        ns = r["no_support"]
        au = r.get("auto_support", {})
        regions = au.get("support_regions_print_frame", [])
        w("| `%s.stl` | %.1f × %.1f × %.1f | %s | %s g, %.2f m | %s | %s | %.1f / %.1f mm² |" % (
            n, float(inf["size_x"]), float(inf["size_y"]), float(inf["size_z"]), inf.get("manifold"),
            ns.get("filament used [g]"), float(ns.get("filament used [mm]", 0)) / 1000.0,
            ns.get("estimated printing time (normal mode)"),
            ("%.2f g in %d island(s)" % (float(au.get("filament used [g]", 0)) - float(ns.get("filament used [g]", 0)), len(regions)))
            if au.get("support_extruded_mm") else "nothing",
            r["overhang_analysis"]["overhang_steeper_than_45deg_mm2"], r["overhang_analysis"].get("overhang_at_45deg_mm2", 0.0)))
    w()
    sad = [(n, r) for n, r in PR["parts"].items() if "saddle" in n]
    zmax = max((isl[5] for _, r in sad for isl in r.get("auto_support", {}).get("support_regions_print_frame", [])), default=0)
    w("*Auto-support would add*: PrusaSlicer with automatic supports on (default threshold, \"don't support "
      "bridges\" on, as in Prusa's printer profiles). On the brackets: see the table. On the saddle it adds small "
      "islands, all within %.1f mm of the bed (seat side) apart from specks at the thumb arm, under short ceilings: "
      "the cable-groove floors (%.1f mm and %.1f mm wide), the zip-tie tunnels (%.1f mm), the four Ø%.1f counterbores "
      "(built as two-layer sacrificial bridges: a slot, then a square), the USB-plug channel (%.0f mm wide) and the "
      "lowered USB anchor zone behind it, and the two USB-leg reliefs. Each of these is a bridge anchored on both "
      "sides and prints without support; supports inside 3 mm grooves would only be hard to remove. Slice with "
      "supports **off**. With \"don't support bridges\" off as well it would add %s. Overhang facets: faces "
      "pointing more than 45° downwards (and, apart, faces at exactly 45°: tie-slot roofs, gussets, the thumb-arm "
      "foot's chamfer, the 45° bracket's base), not on the bed, measured on the STL itself (the horizontal ceilings "
      "above are counted separately). Support amounts are the extra filament PrusaSlicer reports." % (
          zmax, P.GROOVE_W, P.GROOVE_W_CAM, P.TIE["slot_l"], P.CBORE_D, P.USB_CHANNEL["x1"] - P.USB_CHANNEL["x0"],
          ", ".join("%s %.2f g" % (n.replace("fsr_saddle_", "saddle "), float(r.get("auto_support_bridges_too", {}).get("filament used [g]", 0))
                                    - float(r["no_support"].get("filament used [g]", 0))) for n, r in sad)))
    w()
    msgs = []
    for n, r in sad:
        for m in r["no_support"]["messages"]:
            m = m.replace("print warning:", "").strip().rstrip(":").strip()
            if m and "=>" not in m and "exported" not in m.lower() and not m.endswith(".stl") and m not in msgs:
                msgs.append(m)
    w("Warnings PrusaSlicer printed for the saddle without supports: `%s`. %s" % (
        "; ".join(msgs) or "none",
        "PrusaSlicer does not say which features it means; the only bridges in the part are the short ceilings "
        "listed above (groove floors, tie tunnels, counterbore bridges, the 15 mm USB channel and anchor-zone "
        "ceilings), so these warnings are expected for it. The README explains them." if msgs else ""))
    w()

w("## Summary")
w()
w("Failed criteria: %s." % ("none" if not FAILS else "; ".join(FAILS)))
w()
with open(os.path.join(OUTD, "fit_report.md"), "w") as fh:
    fh.write("\n".join(L) + "\n")
summary = {"date": datetime.date.today().isoformat(), "variants": variants, "failed": FAILS,
           "exact": EX, "mesh": ME, "print": PR, "build": BI}
txt = json.dumps(summary, indent=1, sort_keys=True)
for path, tag in ((os.path.abspath(WORK), "<work>"), (os.path.expanduser("~"), "~")):
    txt = txt.replace(path, tag)          # no local paths in the committed results
with open(os.path.join(OUTD, "check_results.json"), "w") as fh:
    fh.write(txt + "\n")
print("report written; failed criteria:", FAILS or "none")
