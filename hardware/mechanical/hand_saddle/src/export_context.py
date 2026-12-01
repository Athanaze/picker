#!/usr/bin/env python3
"""Write the SO-101 wrist (roll servo, wrist_roll_pitch) and lower-arm meshes in the HAND frame,
for the renders. Run with the venv python:

    python -I export_context.py <SO-ARM100 clone> <out dir> [roll_deg] [flex_deg]

roll_deg is measured as in check_mesh.py (hand +Z = gripper +y at 0); flex_deg is the URDF
wrist_flex angle. The SO-ARM100 meshes are Apache-2.0 (TheRobotStudio); they are not committed.
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_mesh as CM  # noqa: E402

ARGS = sys.argv
root, out = ARGS[1], ARGS[2]
roll = math.radians(float(ARGS[3])) if len(ARGS) > 3 else 0.0
flex = math.radians(float(ARGS[4])) if len(ARGS) > 4 else 0.0
arm = CM.SO101(root)
grip_from_hand = CM.rotz(roll) @ arm.hand_to_grip
hand_from_grip = np.linalg.inv(grip_from_hand)
T_wrist = hand_from_grip @ arm.grip_from_wrist(0.0)          # wrist link -> gripper -> hand
T_lower = hand_from_grip @ arm.grip_from_lower(0.0, flex)    # lower arm -> gripper -> hand
names_w = ["so101_wrist_motor", "so101_wrist_roll_pitch"]
names_l = ["so101_lower_arm", "so101_motor_holder_wrist", "so101_wrist_flex_motor"]
os.makedirs(out, exist_ok=True)
for name, m in zip(names_w, arm.links["wrist_link"]):
    mm = m.copy()
    mm.apply_transform(T_wrist)
    mm.export(os.path.join(out, name + ".stl"))
for name, m in zip(names_l, arm.links["lower_arm_link"]):
    mm = m.copy()
    mm.apply_transform(T_lower)
    mm.export(os.path.join(out, name + ".stl"))
print("wrote SO-101 context meshes, roll %.0f deg, flex %.0f deg" % (math.degrees(roll), math.degrees(flex)))
