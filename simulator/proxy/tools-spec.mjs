// Single source of truth for the 11 zero-cheat robotic MCP harness tools
// and hardware/coordinate specifications shared by proxy-server, mcp-server, and robot-cli.
//
// ONE template for every sensor profile (proxy-server --sensor-profile full|realistic|realistic-registers plus
// --extra-sensors add-ons, see proxy/sensor-profile.mjs): every sentence that depends on what the pilot can sense is
// written as `P.full ? <full text> : <realistic text>`; everything else (coordinate frame, playbooks, optics tips,
// tool schemas) is the same string in every profile. `full` reproduces the historical spec byte for byte.
// buildRobotSpec() returns the profile's { hardware, tools, text } and its specHash; SPEC_TEMPLATE_HASH hashes this
// template file itself (identical for every profile, so an A/B can prove both arms used the same template).

import crypto from 'node:crypto';
import fs from 'node:fs';

const SENSOR_PROFILE_NAMES = ['full', 'realistic', 'realistic-registers'];
const EXTRA_SENSOR_NAMES = [
  'bin-load-cell',
  'bin-beam',
  'fingertip-fsr',
  'tof-vl53l4cd',
  'tof-ideal',
  'rover-motor-current',
  'hand-supply-current',
];

function normalizeSelection(opts) {
  const o = opts && typeof opts === 'object' ? opts : { profile: opts };
  const profile = SENSOR_PROFILE_NAMES.includes(o.profile) ? o.profile : 'full';
  const extras = Array.from(
    new Set((Array.isArray(o.extraSensors) ? o.extraSensors : []).filter((e) => EXTRA_SENSOR_NAMES.includes(e))),
  ).sort();
  return { profile, extraSensors: profile === 'full' ? [] : extras };
}

function profileContext(sel) {
  const extras = new Set(sel.extraSensors);
  return {
    full: sel.profile === 'full',
    profile: sel.profile,
    registers: sel.profile === 'realistic-registers',
    has: (name) => extras.has(name),
  };
}

// ---------------------------------------------------------------------------------------------------------------
// Sensor sentences used by the realistic profiles (the full profile keeps its historical wording inline below)
// ---------------------------------------------------------------------------------------------------------------

function releaseConfirmText(P) {
  const parts = ['confirm the release on the mast camera (the berry visible inside the bin); the real robot has no bin counter'];
  if (P.has('bin-load-cell')) {
    parts.push(
      'or read harvestBin.binWeightG (load cell under the bin; one berry adds ~3-6 g; trust it only when harvestBin.binWeightStable is true)',
    );
  }
  if (P.has('bin-beam')) {
    parts.push('or harvestBin.binBeamBreaks (IR break-beam across the bin mouth: +1 per berry that falls in)');
  }
  return parts.join(', ');
}

function rangefinderSpec(P) {
  if (P.full) {
    return {
      field: 'wristRangefinderM',
      sensor: 'Simulated VL53L1X center-spot Time-of-Flight (ToF) laser rangefinder co-aligned with the wrist camera optical axis.',
      rangeM: [0.03, 1.50],
      noiseM: '±0.002 m',
      notes: 'Returns distance in meters to the center-pixel target (berry/leaf/cane), or null if pointing at sky/out-of-range. Combine with arm.eeOffsetInWristCam to gauge exact forward_m approach distance!',
    };
  }
  const status =
    'wristRangefinderStatus: "valid"; "sigmaFail" (very mixed depths inside the field of view, value still given but unreliable); "signalFail" (no usable return, value null); "minRangeClipped" (target closer than the minimum range, value inaccurate).';
  if (P.has('tof-ideal')) {
    return {
      field: 'wristRangefinderM',
      statusField: 'wristRangefinderStatus',
      sensor: 'ADD-ON narrow-spot depth sensor (tof-ideal: a laser spot / close-range depth camera class part) co-aligned with the wrist camera optical axis: the distance to the surface at the exact image centre.',
      rangeM: [0.03, 1.50],
      noiseM: '±0.002 m',
      notes: `Returns distance in meters to the center-pixel target (berry/leaf/cane), or null (status "signalFail") if pointing at sky/out-of-range. ${status} Combine with arm.eeOffsetInWristCam to gauge the forward_m approach distance.`,
    };
  }
  if (P.has('tof-vl53l4cd')) {
    return {
      field: 'wristRangefinderM',
      statusField: 'wristRangefinderStatus',
      sensor: 'ADD-ON VL53L4CD short-range Time-of-Flight ranger co-aligned with the wrist camera optical axis: ONE distance over an 18 deg (diagonal) square field of view (~±6.4 deg per image axis, a ~22 mm square footprint at 10 cm), photon-weighted toward near and central surfaces.',
      rangeM: [0.0, 0.55],
      noiseM: '±7-9 mm accuracy class (fixed per-episode bias + ~1 mm + 0.3 % read noise), 1 mm steps',
      notes: `On a ~20 mm berry with leaves behind it the reading blends berry and background (it reads long when the berry fills only part of the field of view). ${status} Beyond ~0.55 m outdoors there is no return. Combine with arm.eeOffsetInWristCam to gauge the forward approach distance and confirm the last centimetres visually.`,
    };
  }
  return {
    field: 'wristRangefinderM',
    statusField: 'wristRangefinderStatus',
    sensor: 'VL53L1X Time-of-Flight ranger co-aligned with the wrist camera optical axis (short distance mode): ONE distance over a square 27 deg (diagonal) field of view, ~±9.6 deg per image axis (a ~34 mm square footprint at 10 cm, ~51 mm at 15 cm), photon-weighted toward near and central surfaces.',
    rangeM: [0.04, 1.30],
    noiseM: '±20 mm accuracy class (fixed per-episode bias up to ±20 mm + ~1 mm + 0.5 % read noise), 1 mm steps',
    notes: `On a ~20 mm berry with leaves or canes behind it the reading blends berry and background (it reads long when the berry fills only part of the field of view). ${status} In direct midday sun readings beyond ~0.3 m sometimes fail (signalFail). Combine with arm.eeOffsetInWristCam to gauge the forward approach distance and confirm the last centimetres visually.`,
  };
}

function sensorProfileSpec(P) {
  const extras = [];
  if (P.has('bin-load-cell')) {
    extras.push(
      'bin-load-cell: harvestBin.binWeightG (HX711 + 5 kg bar load cell under the bin, tared at session start; ~±1.25 g noise + ±2.5 g repeatability, 0.1 g steps; berries weigh ~3-6 g each) and harvestBin.binWeightStable (false while the base moves and for 1 s after the weight changed).',
    );
  }
  if (P.has('bin-beam')) {
    extras.push(
      'bin-beam: harvestBin.binBeamBreaks (IR break-beam across the bin mouth counting falling berries since session start; two berries falling together can count as one).',
    );
  }
  if (P.has('fingertip-fsr')) {
    extras.push(
      'fingertip-fsr: hand.fingers.<f>.tipForceN and tipContact (one force-sensing resistor per fingertip pad: contact at >= 0.3 N, 0.05 N steps, saturates at 10 N, ~20 % per-sensor gain error). Any object on the pad registers (berry, leaf, cane, wire); it does not tell whether a berry came off the plant.',
    );
  }
  if (P.has('tof-vl53l4cd')) {
    extras.push('tof-vl53l4cd: replaces the VL53L1X with a narrower 18 deg short-range VL53L4CD (see rangefinder).');
  }
  if (P.has('tof-ideal')) {
    extras.push('tof-ideal: replaces the VL53L1X with an ideal narrow centre-spot depth reading (ablation; see rangefinder).');
  }
  if (P.has('rover-motor-current')) {
    extras.push(
      'rover-motor-current (LeRover-4WD only): base.motorCurrentMa[4] (instantaneous, 10 mA steps), base.lastMovePeakCurrentMa[4] and base.wheelStall (high current with no wheel motion for >= 0.3 s during the last move_base).',
    );
  }
  if (P.has('hand-supply-current')) {
    extras.push(
      'hand-supply-current: hand.supplyCurrentMa (INA219 on the hand supply, total of all 8 finger servos, 0.8 mA steps; rises when fingers push against something).',
    );
  }
  return {
    name: P.profile,
    summary:
      'Hardware-realistic sensing: only what the planned robot hardware and a standard driver report, plus host-side derivations. Servo positions and goals are known; there is NO collision, contact, touch, force, grip-squeeze or "holding object" sensing, no servo load/current, no bin counter, and odometry is relative to the session start with drift.',
    timing: 'Tool replies carry no sim-time or tool-duration fields (only thinkGapMs, your own think time).',
    autofocus:
      'cameras.<id>.focusDistanceM reports the last MANUAL focus setting; with autofocus on the lens position is not reported as a distance (observe() cameraMeta has no focus distance).',
    ...(P.registers
      ? {
          servoRegisters:
            'realistic-registers: extra Feetech servo registers a custom driver can read (no extra hardware). arm.servos.<joint>: loadPermille (Present_Load, PWM duty -1000..+1000 per mille, roughly P x position error plus a gravity bias, NOT a torque or contact measurement), currentMa (Present_Current, unsigned, 6.5 mA steps), speedRadS (50 steps/s resolution), temperatureC, voltageV, overload (Status bit: |load| >= 80 % for >= 2 s; cleared by the next goal). hand.fingers.<f>.servos[2]: loadPermille (SCS0009 Present_Load, with a large per-servo mechanical preload offset of up to +-900 per mille that must be baselined with the hand open) and overload. The SCS0009 has no current register.',
        }
      : {}),
    ...(extras.length > 0 ? { extraSensors: extras } : {}),
  };
}

// ---------------------------------------------------------------------------------------------------------------
// The template
// ---------------------------------------------------------------------------------------------------------------

function buildHardwareSpec(P) {
  return {
    simulator: 'Three.js + Rapier3D Raspberry-Harvesting Robotics Simulator',
    sensorFirewall:
      'STRICT ZERO-CHEATING POLICY: No ground-truth berry 3D coordinates, berry IDs, or oracle lists are exposed. ' +
      'Pilots operate exclusively from onboard optical camera PNGs (wrist, mast, front) + realistic hardware proprioception.',
    ...(P.full ? {} : { sensorProfile: sensorProfileSpec(P) }),
    coordinateFrame: {
      frame: 'robot_base',
      description: 'Right-handed Y-up frame attached to the mobile robot base (meters).',
      axes: {
        '+x': 'Robot RIGHT — extends directly into the hero raspberry bush canopy (+0.20..+0.44 m reach).',
        '+y': 'UP — vertical height above ground (arm shoulder ~0.41 m; reachable berry band ~0.44..0.82 m).',
        '-z': 'FORWARD along the walking lane toward the next bush (Bush 1 is ~1.0 m ahead along -z).',
        '+z': 'REAR toward the onboard HarvestBin.',
      },
      harvestBinDropMouthRobotLocal: [0.0, 0.58, 0.145],
      harvestBinDropTargetsByPlatform: {
        quadruped: { dropTargetRobotFrame: [0.0, 0.58, 0.145], binRimY: 0.5175 },
        rover: { dropTargetRobotFrame: [0.0, 0.56, 0.145], binRimY: 0.4975 },
      },
      harvestBinDropNotes:
        'HarvestBin is a RIGID hollow crate bolted to the rear deck (rim top y=0.5175 m on AgriPup-Q12, y=0.4975 m on LeRover-4WD; arm & fingers physically stop at contact!). ' +
        'Always read live proprioception.harvestBin.dropTargetRobotFrame ([0.0, 0.580, 0.145] on AgriPup-Q12; [0.0, 0.560, 0.145] on LeRover-4WD) — at pitch: -0.5 this clears the rigid bin rim by >= 3.5 cm! ' +
        'Lift high first (y >= dropY + 0.04) on the canopy side before slewing rear over z=+0.145 so the hand clears the rim cleanly from above without hitting "bin" walls (see binDropPlaybook). ' +
        (P.full
          ? 'Verify arm.isSettled === true && !arm.collisionStalled, then call set_hand_grasp({preset:"open"}) — opening with a berry in hand waits >= 0.65 s (up to 1.25 s) of sim time for the berry to land, so harvestBin.binnedCount is already updated in the result!'
          : `Verify arm.isSettled === true && !arm.stoppedShort, then call set_hand_grasp({preset:"open"}) and ${releaseConfirmText(P)}.`),
    },
    binDropPlaybook: [
      '1. After the detach pull, LIFT on the canopy side first: move_arm_delta({ dy: +0.06..0.12 }) (or move_arm_ik at the current x/z) until eePosRobotFrame.y >= harvestBin.dropTargetRobotFrame.y + 0.04 (~0.62 AgriPup-Q12 / ~0.60 LeRover-4WD). Never pan toward the bin while the hand is below the rim height.',
      '2. Pan over the bin at that height with a MODERATE speed (<= 0.8): move_arm_ik({ x: dropX + 0.03, y: <lift height>, z: dropZ, pitch: -0.35, speed: 0.8 }). Fast pans (speed >= 1.2) overshoot shoulder_pan and can swing the hand into the camera mast on the -x side of the bin.',
      '3. Lower onto the live drop target: move_arm_ik({ x: dropX, y: dropY, z: dropZ, pitch: -0.5 }) using harvestBin.dropTargetRobotFrame ([0.0, 0.580, 0.145] AgriPup-Q12 / [0.0, 0.560, 0.145] LeRover-4WD).',
      P.full
        ? '4. Check the result: isSettled === true && blockedByCollision === false (collisionStalled false). If blockedByCollision is true, back off upward (move_arm_delta({ dy: 0.08 }): started in contact it follows a straight line out of the rim in 1.5 cm waypoints, ~2.3-3.8 s of sim time at speed 1; if it returns blockedByCollision again, lift again; or move_arm_ik straight to the hover above the bin centre, y >= dropY + 0.1) and repeat from step 2. Do not open while blocked or still moving.'
        : '4. Check the result: isSettled === true && stoppedShort === false. If stoppedShort is true (the arm stopped short of the target, e.g. resting on the rim; jointErrorRad shows which joints are held back), back off upward (move_arm_delta({ dy: 0.08 }): started in contact it follows a straight line out of the rim, ~1.1-1.5 s of sim time at speed 1; or move_arm_ik straight to the hover above the bin centre, y >= dropY + 0.1) and repeat from step 2. Do not open while stopped short or still moving (isSettled false and stoppedShort false = still moving).',
      P.full
        ? '5. Open: set_hand_grasp({ preset: "open" }) and confirm harvestBin.binnedCount increased (also visible on the mast camera).'
        : `5. Open: set_hand_grasp({ preset: "open" }) and ${releaseConfirmText(P)}.`,
    ],
    rigidContactSemantics: P.full
      ? {
          inRigidContact:
            'A rigid obstacle limited the arm/fingers THIS frame (touching, <= 1 mm). The arm may still be making progress by sliding along it (e.g. lifting off the bin rim); not an error by itself.',
          sliding: 'In contact but still progressing toward the target: inRigidContact === true && blockedByCollision === false. Arm tools wait for settle at most 2.8 s of sim time (move_arm_ik), 2.6 s (set_arm_joints), or up to 0.8 s for a still-moving arm to finish plus 2.6 s for the nudge (move_arm_delta / move_arm_camera_delta; a contact back-off line instead ends as described in relativeMoveContactBackOff): a result with isSettled === false && inRigidContact === true means the arm was still sliding when the call returned. Then observe and re-issue the move (or nudge with move_arm_delta).',
          relativeMoveContactBackOff:
            'A move_arm_delta that STARTS in rigid contact (inRigidContact or blockedByCollision) is relative to the measured tool point, and when it is longer than 2 cm it follows a straight Cartesian line out in <= 1.5 cm waypoints (orientation blended from the last commanded pitch / roll to the requested one): the next waypoint is commanded once the tool point is within 6 mm of the current one or after 0.6 s, and the line stops at a confirmed stall; then the usual settle wait (<= 2.6 s). targetPosRobotFrame / targetRobotFrame report the requested target, not where a cut-short line stopped: compare eePosRobotFrame. While the hand slides along the obstacle the waypoints can run ahead of it: measured after a bin-rim slam at speed 1, dy 0.04 / 0.06 / 0.08 / 0.15 lift (within 4 mm of) the full distance in 2.3-4.8 s of sim time (0.25 on AgriPup-Q12 in 5.5 s), dy 0.10 / 0.12 / 0.20 / 0.30 (and 0.25 on LeRover-4WD) end blocked after at most 26 mm with the hand slid along the rim; then lift again or move_arm_ik straight to a hover above the obstacle. move_arm_camera_delta never follows a line (one IK move).',
          blockedByCollision:
            'CONFIRMED stall (= arm.collisionStalled): in rigid contact AND no meaningful progress toward the commanded target for >= 0.15 s of sim time. The move ended early at the obstacle; contactRole says what blocked it. Cleared by the next arm/finger command.',
          baseBlockedByCollision:
            "move_base result / base.blockedByCollision: base motion (drive, strafe, yaw or posture) was cut at a rigid contact of the carried arm/hand or the platform itself (e.g. fingertips on a trellis crossbar/wire, a wheel or leg on a raised bed); the base stopped dead. It holds there until the next move_base that actually moves (non-zero vx / yawRate, vy on the quadruped, or a posture change): a move_base with zero velocity (or only durationMs) keeps the hold and returns the same blockedByCollision / contactRole; the rover cannot strafe, so its vy is ignored (the result carries a note) and does not release the hold. Touching is not blocking: the base keeps moving along or away from an obstacle as long as the motion does not push deeper (e.g. a hand resting on a guide wire slides along it while the base drives; the body's trot/suspension bob pauses so the hand is not bounced into the wire; legs keep stepping, wheels keep rolling). Recovery: if contactLink is an ARM/HAND part (hand_*, wrist*, arm links), first move the arm off the obstacle (move_arm_delta / retract) and then drive. If it is a platform part (platform_leg_* / platform_wheel_* / chassis), back the base away (reverse / strafe away / turn away); a touching quadruped leg may slide up to ~3 cm while it is backed out. A back-off can itself be blocked (e.g. a turn that swings the rear into the bed): then try another direction.",
          rigidObstacles:
            'Rigid (cannot pass through, <= 1 mm penetration): "bin" (walls/rim/floor of the onboard HarvestBin), "base" (chassis, legs/wheels, camera mast & brace), "ground", "post" (trellis posts, crossbars & the wire staples on the crossbar ends), "wire" (trellis guide wires at y ~0.57 m and ~0.98 m, running along the row ~0.14 m in front of the posts), "pot" (Focus Lab). Canes and leaves are soft and part around the hand.',
        }
      : {
          stoppedShort:
            'arm.stoppedShort (also in every arm tool result): when the move returned the arm was NOT settled (a joint more than 0.014 rad from its goal, or the tool point off target) AND no joint was moving: the arm stopped short of the command because something holds it back (a rigid obstacle such as the bin rim, chassis, ground, a post or a wire, or a firm push into the canopy). jointErrorRad (goal - present per joint) shows which joints are held back. The servos do not report what was hit or where: look with observe(). Cleared when a later move reaches its target.',
          stillMoving:
            'isSettled === false && stoppedShort === false: the arm was still moving when the call returned (arm tools wait for settle at most 2.8 s of sim time (move_arm_ik), 2.6 s (set_arm_joints), or up to 0.8 s for a still-moving arm to finish plus 2.6 s for the nudge (move_arm_delta / move_arm_camera_delta; a back-off line instead ends as described in relativeMoveBackOff)), e.g. sliding along an obstacle. Observe and re-issue the move (or nudge with move_arm_delta).',
          relativeMoveBackOff:
            'The sim moves the arm the same way in every sensor profile. A move_arm_delta that starts with the hand against an obstacle (touching it, even lightly, or stopped short of its last target) is relative to the measured tool point, and when it is longer than 2 cm it follows a straight Cartesian line out in <= 1.5 cm waypoints (orientation blended from the last commanded pitch / roll to the requested one): the next waypoint is commanded once the tool point is within 6 mm of the current one or after 0.6 s, and the line stops at a stall; then the usual settle wait (<= 2.6 s). targetPosRobotFrame reports the requested target, not where a cut-short line stopped: compare eePosRobotFrame and check stoppedShort. Measured after a bin-rim slam at speed 1: dy 0.04 / 0.06 / 0.08 / 0.15 lift (within 4 mm of) the full distance in 2.3-4.8 s of sim time (0.25 on AgriPup-Q12 in 5.5 s), dy 0.10 / 0.12 / 0.20 / 0.30 (and 0.25 on LeRover-4WD) end stopped short after at most 26 mm with the hand slid along the rim; then lift again or move_arm_ik straight to a hover above the obstacle. move_arm_camera_delta never follows a line (one IK move).',
          noContactSensing:
            'There is no contact, collision, touch or bump sensing in this profile: no contact flag, no obstacle category, no servo load or current. A light touch or a slide along an obstacle is invisible to proprioception; only the cameras show it.',
          baseNoBumpSensing:
            'Base motion (drive, strafe, yaw or posture) is still cut at a rigid contact of the carried arm/hand or the platform itself (e.g. fingertips on a trellis crossbar/wire, a wheel or leg on a raised bed) and the base stops dead, but nothing reports it: move_base returns no blocked flag, and the wheel/leg odometry keeps counting while the wheels slip or the legs step against the obstacle. Compare base.odometryPos with what the front/mast cameras show after every drive. Recovery when the view did not change as commanded: first move the arm up/out of the canopy (move_arm_delta / retract) and then drive; if the platform itself is stuck, back the base away (reverse / strafe away / turn away). A back-off can itself be blocked: then try another direction.',
          rigidObstacles:
            'Rigid (cannot pass through, <= 1 mm penetration): "bin" (walls/rim/floor of the onboard HarvestBin), "base" (chassis, legs/wheels, camera mast & brace), "ground", "post" (trellis posts, crossbars & the wire staples on the crossbar ends), "wire" (trellis guide wires at y ~0.57 m and ~0.98 m, running along the row ~0.14 m in front of the posts), "pot" (Focus Lab). Canes and leaves are soft and part around the hand.',
        },
    arm: {
      model: 'SO-101 5-DOF Follower Arm (Feetech STS3215 servos)',
      jointsRad: {
        shoulder_pan: [-3.1416, 3.1416],
        shoulder_lift: [-1.75, 1.75],
        elbow_flex: [-1.85, 1.85],
        wrist_flex: [-1.85, 1.85],
        wrist_roll: [-3.1416, 3.1416],
      },
      nominalReachM: 0.44,
      initialStandoffRobotFrame: [0.24, 0.56, -0.10],
      proprioceptionFields: P.full
        ? {
            isSettled: 'Boolean: every joint is within 0.014 rad of its target and nearly still, and (for a reachable IK target) the IK tool point (the anatomical grasp pocket the IK drives) is within max(10 mm, ikErrorM + 6 mm) of the commanded target; or the arm is held by a confirmed rigid stall (see collisionStalled). For an unreachable target (ikReachable false) only the joint test applies.',
            trackingErrorM: 'Live distance (meters) between the IK tool point and targetPosRobotFrame (the same point isSettled and the IK use). eePosRobotFrame is the grasp-centre estimate, which with a CLOSED hand sits up to ~11 mm from the tool point (between the closed index/thumb tips), so eePos can read ~1 cm off target while trackingErrorM is small.',
            targetPosRobotFrame: 'Currently commanded IK target [x, y, z] in robot-base frame.',
            eeOffsetInWristCam: 'Exact { forwardM, rightM, upM } offset of the Amazing Hand fingertip grasp pocket relative to the wrist camera lens (~8.5 cm below lens axis, forward into frame).',
            collisionStalled: 'CONFIRMED rigid stall: an arm link, wrist camera, palm or finger is in rigid contact ("bin", "base", "ground", "post", "wire", "pot") AND the arm made no meaningful progress toward the target for >= 0.15 s sim; servo loads spike. Same as blockedByCollision in tool results.',
            inRigidContact: 'True while a rigid obstacle limits arm/finger motion this frame (touching at <= 1 mm). If collisionStalled is false the arm is still sliding along the obstacle toward its target.',
            contactRole: 'Category of the rigid obstacle being touched or blocking the arm ("bin" | "base" | "ground" | "post" | "wire" | "pot" | "obstacle" | null). Never an obstacle id or position.',
            baseBlockedByCollision: 'base.blockedByCollision / base.contactRole: the last base motion was stopped at a rigid contact (see rigidContactSemantics.baseBlockedByCollision).',
          }
        : {
            jointsRad: 'Present_Position of each STS3215 servo: 12-bit, 4096 counts per turn (0.00153 rad per count), +-1 count read noise.',
            jointGoalRad: 'Goal_Position last written to each servo (the joint angles the host IK or set_arm_joints commanded), same count resolution.',
            jointErrorRad: 'jointGoalRad - jointsRad per joint (radians).',
            isSettled: 'Boolean computed by the host from servo positions only: every joint within 0.014 rad of its goal and not moving, and (for a reachable IK target) the model-space FK tool point (the anatomical grasp pocket the IK drives) within max(10 mm, ikErrorM + 6 mm) of the commanded target. For an unreachable target (ikReachable false) only the joint test applies. No contact input: an arm held back by an obstacle is NOT settled (see stoppedShort).',
            stoppedShort: 'Boolean: not settled AND no joint moving when the call returned (position-only stall detection, as community SO-101 tools do; see rigidContactSemantics.stoppedShort).',
            trackingErrorM: 'Model-space FK distance (meters, 1 mm steps) between the IK tool point and targetPosRobotFrame (the same point isSettled and the IK use), from the measured joints. eePosRobotFrame is the grasp-centre estimate, which with a CLOSED hand sits up to ~11 mm from the tool point (between the closed index/thumb tips), so eePos can read ~1 cm off target while trackingErrorM is small.',
            targetPosRobotFrame: 'Currently commanded IK target [x, y, z] in robot-base frame.',
            eePosRobotFrame: 'Model-space forward kinematics of the measured arm joints and finger servos (grasp-centre estimate); real-arm calibration error, sag and backlash are not part of the report.',
            eeOffsetInWristCam: 'Hand-eye calibration { forwardM, rightM, upM }: offset of the Amazing Hand fingertip grasp pocket relative to the wrist camera lens (~8.5 cm below lens axis, forward into frame); it carries a fixed per-episode calibration error of a few mm (up to +-5 mm per axis).',
          },
      rigidCollisionRecovery: P.full
        ? 'Whenever blockedByCollision === true (or arm.collisionStalled === true), DO NOT keep pushing into the obstacle! ' +
          'Immediately back off away from contactRole (e.g., lift upward with move_arm_delta({ dy: 0.08 }) to clear "bin"/"base"/"ground", or retract/sidestep around "post"/"wire"), call observe(), and re-plan a collision-free waypoint. ' +
          'inRigidContact === true with blockedByCollision === false only means the hand is touching/sliding along an obstacle while still progressing.'
        : 'Whenever stoppedShort === true after a move, DO NOT keep pushing toward the same target! ' +
          'Immediately back off (e.g., lift upward with move_arm_delta({ dy: 0.08 }) away from the bin/chassis/ground, or retract/sidestep around a post/wire), call observe() to see what held the arm back, and re-plan a collision-free waypoint. ' +
          'isSettled === false with stoppedShort === false only means the arm was still moving (e.g. sliding along an obstacle) when the call returned.',
    },
    hand: {
      model: 'Pollen Robotics Amazing Hand (8-DOF, 4 compliant fingers, Feetech SCS0009 servos)',
      fingers: ['index', 'middle', 'ring', 'thumb'],
      presets: ['open', 'spread', 'pinch', 'tripod', 'harvest_cup', 'curl'],
      delicateHarvestGuidance:
        'True physical opposing-pad soft-body contact (ZERO magnetic snapping): a ~20 mm raspberry is only captured when opposing TPU fingertip pads physically press onto & cradle it. ' +
        'Center the berry tightly inside the opposing fingertip pocket (<= 1.5 cm alignment) before closing, then use preset="harvest_cup" with closure=0.82..0.88 (e.g. 0.84) and high compliance=0.85..0.92 (e.g. 0.88) for ~8-10% elastic squish with zero bruising. ' +
        'WARNING: stiff/low-compliance grasps (compliance < 0.35) permanently bruise or rupture/squish the drupelets! ' +
        (P.full
          ? 'Confirm grasp via hand.isHoldingObject, hand.fingerContacts, and hand.maxFingerLoad (Feetech current telemetry) + visual confirmation on wrist/mast cameras.'
          : 'Confirm grasp via the finger servo positions (hand.fingers.<f>.stoppedShort / flexError: a finger held back from its commanded closure = something between the pads; it cannot tell a berry from a leaf, a cane or the opposing finger) + visual confirmation on wrist/mast cameras. There is no tactile, force or "holding object" sensor.' +
            (P.has('fingertip-fsr') ? ' The fingertip FSR add-on reports hand.fingers.<f>.tipForceN / tipContact.' : '')),
      ...(P.full
        ? {
            telemetry: {
              fingerContacts:
                'hand.fingerContacts[index, middle, ring, thumb] / fingers.*.contact: true while the physical contact force on that finger is >= 0.08 N (low-passed over ~50 ms): a berry, a cane pressed against the finger, a rigid obstacle stopping it (wire, rim, post) or a loose fallen berry. It does not say WHAT is touched. Brushing a flexible cane lightly stays below the threshold; a finger pressed into a cane reads ~0.1-0.4 N.',
              servoLoads:
                'fingers.*.servoLoads[2] / maxFingerLoad: normalized SCS0009 load 0..1 = ~0.05-0.2 from finger posture and servo tracking effort + that finger\'s contact force (~0.24-0.34 per N, less at high compliance); >= 0.92 while a rigid obstacle stops the finger. An empty closed hand reads ~0.2.',
              gripSqueezeForceN:
                'Force squeezing ONE berry between the thumb and the opposing fingers: min(thumb force, index + middle + ring force on that same berry), low-passed over ~50 ms. 0 when nothing is squeezed (an empty close, a one-sided push, or a finger resting on a cane reads 0). A soft harvest_cup grasp (closure 0.84, compliance 0.88) squeezes ~0.3-0.7 N (measured 0.34-0.68 N).',
              isHoldingObject:
                'True while a detached berry is carried in the hand, or while a berry is squeezed between the thumb and an opposing finger with gripSqueezeForceN >= 0.1 N.',
            },
          }
        : {
            proprioceptionFields: {
              flex: 'Finger pose from the finger\'s two SCS0009 servo positions (10-bit, 1024 counts per 300 deg = 0.0051 rad per count, +-1 count noise), mapped to normalized flex (0 open .. 1 closed) and abduct (-1..1).',
              goalFlex: 'goalFlex / goalAbduct: the commanded finger goal (preset + closure, or set_hand_fingers).',
              flexError: 'goalFlex - flex.',
              stoppedShort: 'Either servo of the finger is >= 8 deg (0.14 rad) from its goal while the finger is not moving: the finger is held back (an object between the pads, a rigid obstacle, a leaf/cane, or the opposing finger).',
            },
          }),
    },
    mobileBase: {
      platforms: ['quadruped (AgriPup-Q12, omnidirectional + variable bodyHeight/bodyPitch)', 'rover (LeRover-4WD Mini, differential drive)'],
      limits: {
        vxMs: [-0.55, 0.55],
        vyMs: [-0.35, 0.35],
        yawRateRadS: [-0.9, 0.9],
        durationMs: [100, 3000],
        bodyHeightM: [0.24, 0.44],
        bodyPitchRad: [-0.25, 0.25],
      },
      collision: P.full
        ? 'Base motion is collision-checked: if the carried arm/hand or the platform would push into a rigid obstacle (trellis post/crossbar/wire, raised bed), the base stops dead and move_base returns blockedByCollision: true with contactRole. Stow or raise the arm clear of the canopy (e.g. x <= 0.24, y >= 0.62) before driving along the row.'
        : 'Base motion is collision-checked: if the carried arm/hand or the platform would push into a rigid obstacle (trellis post/crossbar/wire, raised bed), the base stops dead, but there is no bump sensor: move_base reports nothing and the odometry keeps counting (wheel slip / legs stepping). Stow or raise the arm clear of the canopy (e.g. x <= 0.24, y >= 0.62) before driving along the row.',
      ...(P.full
        ? {}
        : {
            odometry:
              'base.odometryPos [x, 0, z] and base.yawRad are dead-reckoned relative to the base pose at session start (origin [0, 0, 0], yaw 0, axes of the robot frame at start: +x right, -z forward; 1 cm steps), with a per-episode scale error, random walk and a slowly drifting gyro heading. base.bodyPitchRad / bodyRollRad come from a BNO086-class IMU (~1 deg bias + ~0.3 deg noise); bodyHeightM is leg forward kinematics on the quadruped (~5 mm noise).',
          }),
    },
    cameras: {
      wrist:
        'Low-profile eye-in-hand macro camera (~8.5 cm above fingertip grasp pocket, pitched slightly downward; default 24 mm / 64 deg FOV, f/6.3, focus 0.22 m, macro AF clamped [0.10..0.55 m]). Shows open & closed fingertips near the bottom edge for direct alignment.',
      mast: 'Elevated workspace camera showing arm, canopy reach envelope, and rear HarvestBin.',
      front: 'Wide navigation camera pointing forward (-z) along the orchard walking aisle.',
    },
    rangefinder: rangefinderSpec(P),
    duskOpticsGuidance: {
      wrist: 'Turn wrist LED ON (set_wrist_led({on:true})) and keep wrist exposureEv between -0.2 and 0.0 (avoid +0.4..+0.65 EV which blows out close leaves/berries under LED). Default f/6.3 keeps drupelets razor-sharp.',
      mast: 'Boost mast exposureEv to +0.6..+0.8 (and fStop ~4.0) in Dusk so the canopy workspace and rear HarvestBin interior stay clearly visible.',
    },
    visualServoingTips: [
      '1. Always start with observe() and record_thought() from the clear initial standoff (~[0.24, 0.56, -0.10]) to inspect mast/wrist/front views and pick a vivid crimson ripe target (avoid pale peach turning or green unripe berries).',
      '2. Move to a rough pre-approach with move_arm_ik (robot frame, e.g. x=0.22..0.28, y=0.52..0.68, z=-0.16..0.05) with hand open; verify arm.isSettled === true and low arm.trackingErrorM.',
      '3. Use move_arm_camera_delta({ forward_m, right_m, up_m }) for fine eye-in-hand centering: positive right_m moves right in wrist image, positive up_m moves up, positive forward_m moves deeper. ' +
        (P.full
          ? 'Use wristRangefinderM (VL53L1X ToF) + arm.eeOffsetInWristCam to judge exact remaining forward depth to the berry!'
          : 'Use wristRangefinderM (check wristRangefinderStatus) + arm.eeOffsetInWristCam to judge the remaining forward depth to the berry; the ToF field of view is wider than a berry, so trust it most when the berry fills the image centre.'),
      '4. Because grasping uses true opposing-pad soft-body contact (zero magnetic snapping), align the ~20 mm crimson berry tightly inside the opposing finger pocket (<= 1.5 cm alignment, wristRangefinderM ~0.08..0.14 m), then close softly with set_hand_grasp({ preset: "harvest_cup", closure: 0.84, compliance: 0.88 }) (recommended closure 0.82..0.88, compliance 0.85..0.92 for ~8-10% elastic squish & zero bruising; avoid compliance < 0.35 which permanently bruises or ruptures the berry!).',
      (P.full
        ? '5. Confirm grasp via proprioception (hand.isHoldingObject, hand.fingerContacts, maxFingerLoad). '
        : '5. Confirm grasp via the finger servos (hand.fingers.<f>.stoppedShort / flexError: index and thumb held back from the commanded closure) and the wrist camera. ') +
        'Pull gently back out of the canopy with move_arm_camera_delta({ forward_m: -0.09, up_m: 0.02 }) or move_arm_delta({ dx: -0.09, dy: 0.02 }) to detach the ripe drupelet cap cleanly from the white conical receptacle.',
      '6. Transit over the HarvestBin cleanly from ABOVE (binDropPlaybook): lift on the canopy side to y >= dropY + 0.04 first so fingertips stay well above the rigid bin rim (rim y=0.5175 m on AgriPup-Q12, y=0.4975 m on LeRover-4WD), pan over the bin at speed <= 0.8, then move to live harvestBin.dropTargetRobotFrame ([0.0, 0.580, 0.145] on AgriPup-Q12, [0.0, 0.560, 0.145] on LeRover-4WD, pitch: -0.5). ' +
        (P.full ? 'Confirm arm.isSettled === true && !arm.collisionStalled' : 'Confirm arm.isSettled === true && !arm.stoppedShort') +
        ', then call set_hand_grasp({ preset: "open" })!',
      (P.full
        ? '7. If ANY move returns blockedByCollision === true (confirmed stall; arm.collisionStalled, contactRole "bin"/"base"/"ground"/"post"/"wire"/"pot"), STOP pushing immediately: back off (e.g. move_arm_delta({ dy: 0.08 }) upward to clear bin/chassis/ground, or retract away from a trellis post or guide wire), call observe(), and re-plan a collision-free path. inRigidContact === true alone means touching/sliding while still progressing. '
        : '7. If ANY move returns stoppedShort === true (the arm stopped short of its target: something holds it back), STOP pushing immediately: back off (e.g. move_arm_delta({ dy: 0.08 }) upward to clear bin/chassis/ground, or retract away from a trellis post or guide wire), call observe(), and re-plan a collision-free path. isSettled === false && stoppedShort === false means the arm was still moving. ') +
        'Trellis guide wires are rigid too: berries hanging right at or just below a wire (y ~0.57 m) close to it are hard to enclose without the fingers landing on the wire.',
      '8. In Dusk or dark foliage shadows, call set_wrist_led({ on: true }), keep wrist exposureEv in -0.2..0.0 (avoid high positive EV on wrist under LED!), and boost mast exposureEv to +0.6..+0.8 for workspace/bin visibility.',
    ],
  };
}

const FINGER_OBJECT_SCHEMA = () => ({
  oneOf: [
    { type: 'number', minimum: 0, maximum: 1 },
    {
      type: 'object',
      additionalProperties: false,
      properties: {
        flex: { type: 'number', minimum: 0, maximum: 1 },
        abduct: { type: 'number', minimum: -1, maximum: 1 },
        compliance: { type: 'number', minimum: 0, maximum: 1 },
      },
    },
  ],
});

function observeProprioText(P) {
  if (P.full) {
    return 'realistic hardware proprioception (arm joints/EE pose/isSettled/trackingErrorM/collisionStalled/inRigidContact/contactRole/eeOffsetInWristCam/wrist optical axes, VL53L1X center-spot ToF wristRangefinderM, hand finger angles/servo loads/tactile contacts, mobile base odometry + blockedByCollision/contactRole, HarvestBin load-cell count/weight/dropTargetRobotFrame, and camera optics).';
  }
  const tof = P.has('tof-ideal')
    ? 'narrow centre-spot depth wristRangefinderM + wristRangefinderStatus'
    : P.has('tof-vl53l4cd')
      ? 'VL53L4CD 18 deg ToF wristRangefinderM + wristRangefinderStatus'
      : 'VL53L1X 27 deg cone ToF wristRangefinderM + wristRangefinderStatus';
  const extras = [];
  if (P.registers) extras.push('servo load/current/speed/temperature/voltage/overload registers');
  if (P.has('bin-load-cell')) extras.push('bin load cell binWeightG/binWeightStable');
  if (P.has('bin-beam')) extras.push('bin break-beam binBeamBreaks');
  if (P.has('fingertip-fsr')) extras.push('fingertip FSR tipForceN/tipContact');
  if (P.has('rover-motor-current')) extras.push('rover motor currents/wheelStall');
  if (P.has('hand-supply-current')) extras.push('hand supply current');
  return (
    'the robot\'s real hardware proprioception (arm servo positions/goals/errors, model-space FK EE pose/trackingErrorM, position-only isSettled/stoppedShort, eeOffsetInWristCam/wrist optical axes, ' +
    tof +
    ', hand finger servo positions/goals/flexError/stoppedShort, base odometry relative to the session start + IMU posture, HarvestBin dropTargetRobotFrame, and camera optics' +
    (extras.length > 0 ? `; add-ons: ${extras.join(', ')}` : '') +
    ').'
  );
}

function buildTools(P) {
  return [
    {
      name: 'observe',
      description:
        'Capture fresh optical PNG images from the selected onboard cameras (wrist, mast, front) along with ' +
        observeProprioText(P) +
        ' Zero ground-truth berry coordinates.',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          cameras: {
            type: 'array',
            description: 'Subset of cameras to capture. Defaults to ["wrist", "mast", "front"].',
            items: {
              type: 'string',
              enum: ['wrist', 'mast', 'front'],
            },
            default: ['wrist', 'mast', 'front'],
          },
        },
      },
    },
    {
      name: 'move_arm_camera_delta',
      description:
        'Eye-in-hand camera-aligned visual servoing nudge. Moves the SO-101 end-effector along the wrist camera optical axes: forward_m (+ into image depth toward target), right_m (+ toward right side of wrist image), up_m (+ toward top of wrist image), plus optional pitch/roll increments. Relative to the current IK target while the arm tracks it (or the measured tool point when the arm is held back short of it: tracking error above the settle tolerance max(12 mm, ikErrorM + 6 mm)). Waits for arm motion to settle in simulation time (up to 0.8 s for a still-moving arm to finish, then <= 2.6 s). ' +
        (P.full
          ? 'Started in rigid contact (inRigidContact or blockedByCollision) it is relative to the measured tool point; it is always a single IK move, never a back-off line: to back off a rigid contact use move_arm_delta (see rigidContactSemantics.relativeMoveContactBackOff).'
          : 'Started with the hand against an obstacle (touching it or stopped short) it is relative to the measured tool point; it is always a single IK move, never a back-off line: to back off an obstacle use move_arm_delta (see rigidContactSemantics.relativeMoveBackOff).'),
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          forward_m: {
            type: 'number',
            description: 'Delta along wrist camera optical forward axis in meters (typically -0.20 to +0.20).',
            minimum: -0.35,
            maximum: 0.35,
          },
          right_m: {
            type: 'number',
            description: 'Delta along wrist camera image-right axis in meters (typically -0.20 to +0.20).',
            minimum: -0.35,
            maximum: 0.35,
          },
          up_m: {
            type: 'number',
            description: 'Delta along wrist camera image-up axis in meters (typically -0.20 to +0.20).',
            minimum: -0.35,
            maximum: 0.35,
          },
          dpitch: {
            type: 'number',
            description: 'Incremental wrist pitch adjustment in radians.',
            minimum: -1.2,
            maximum: 1.2,
          },
          droll: {
            type: 'number',
            description: 'Incremental wrist roll adjustment in radians.',
            minimum: -1.6,
            maximum: 1.6,
          },
          speed: {
            type: 'number',
            description:
              'Motion speed multiplier (0.2 = slow/gentle, 1.0 = normal = 3.2 rad/s per joint). Joint speed is capped at the STS3215 servo no-load limit (4.7 rad/s), so speeds above ~1.5 move no faster.',
            minimum: 0.15,
            maximum: 2.0,
          },
        },
      },
    },
    {
      name: 'move_arm_delta',
      description:
        'Incremental end-effector nudge in the robot-base frame: +dx reaches right into the hero bush canopy, +dy moves vertically up, +dz moves rear toward the HarvestBin (-dz forward along the aisle). Relative to the current IK target while the arm tracks it (so repeated or zero deltas never creep), or to the measured tool point when the arm is held back short of it (tracking error above the settle tolerance max(12 mm, ikErrorM + 6 mm), e.g. stopped at an obstacle). Waits for arm motion to settle (up to 0.8 s for a still-moving arm to finish, then <= 2.6 s sim). ' +
        (P.full
          ? 'Started in rigid contact (inRigidContact or blockedByCollision) it is relative to the measured tool point, and a move longer than 2 cm follows a straight Cartesian line out in <= 1.5 cm waypoints that stops at a confirmed stall; targetPosRobotFrame stays the requested target (see rigidContactSemantics.relativeMoveContactBackOff).'
          : 'Started with the hand against an obstacle (touching it or stopped short) it is relative to the measured tool point, and a move longer than 2 cm follows a straight Cartesian line out in <= 1.5 cm waypoints that stops at a stall; targetPosRobotFrame stays the requested target (see rigidContactSemantics.relativeMoveBackOff).'),
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          dx: {
            type: 'number',
            description: 'Delta X in robot-base frame (meters; + into bush, - retract toward aisle).',
            minimum: -0.35,
            maximum: 0.35,
          },
          dy: {
            type: 'number',
            description: 'Delta Y in robot-base frame (meters; + up, - down).',
            minimum: -0.35,
            maximum: 0.35,
          },
          dz: {
            type: 'number',
            description: 'Delta Z in robot-base frame (meters; + rear toward bin, - forward along row).',
            minimum: -0.35,
            maximum: 0.35,
          },
          dpitch: {
            type: 'number',
            description: 'Incremental wrist pitch adjustment in radians.',
            minimum: -1.2,
            maximum: 1.2,
          },
          droll: {
            type: 'number',
            description: 'Incremental wrist roll adjustment in radians.',
            minimum: -1.6,
            maximum: 1.6,
          },
          speed: {
            type: 'number',
            description: 'Motion speed multiplier (0.15..2.0; joint speed is capped at the STS3215 limit of 4.7 rad/s, reached at ~1.5).',
            minimum: 0.15,
            maximum: 2.0,
          },
        },
      },
    },
    {
      name: 'move_arm_ik',
      description:
        'Move the SO-101 end-effector to an absolute target in the robot-base frame (meters: +x right into bush, +y height above ground, +z rear toward bin, -z forward along aisle). Joint-space move: long moves (especially near the arm base) may not follow a straight line, so lift/pull in shorter hops near obstacles. ' +
        (P.full
          ? 'Rigid obstacles ("bin", "base", "ground", "post", "wire", "pot") physically block motion at contact; the arm slides along them when it can (inRigidContact) and blockedByCollision === true means a confirmed stall — back off (e.g. lift +dy) and re-plan! '
          : 'Rigid obstacles (bin, chassis/mast, ground, trellis posts and wires, Focus Lab pot) physically block motion at contact; the arm slides along them when it can, and stoppedShort === true means it stopped short of the target — back off (e.g. lift +dy) and re-plan! ') +
        'Always read live harvestBin.dropTargetRobotFrame ([0.0, 0.580, 0.145] on AgriPup-Q12, [0.0, 0.560, 0.145] on LeRover-4WD at pitch: -0.5) and clear the bin rim from above before opening hand.',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        required: ['x', 'y', 'z'],
        properties: {
          x: {
            type: 'number',
            description: 'Target X in robot-base frame (meters; 0.0 = centerline/bin, +0.20..+0.42 = bush canopy).',
            minimum: -0.45,
            maximum: 0.55,
          },
          y: {
            type: 'number',
            description: 'Target Y height in robot-base frame (meters; ~0.35..0.85; HarvestBin drop target = 0.580 on AgriPup-Q12 / 0.560 on LeRover-4WD, rim top = 0.5175 / 0.4975).',
            minimum: 0.2,
            maximum: 0.95,
          },
          z: {
            type: 'number',
            description: 'Target Z in robot-base frame (meters; +0.145 = HarvestBin, -0.25..+0.15 = bush side).',
            minimum: -0.45,
            maximum: 0.4,
          },
          pitch: {
            type: 'number',
            description: 'Optional end-effector pitch in radians (0 = level horizontal, negative = tilted down).',
            minimum: -1.6,
            maximum: 1.6,
          },
          roll: {
            type: 'number',
            description: 'Optional wrist roll in radians.',
            minimum: -3.1416,
            maximum: 3.1416,
          },
          speed: {
            type: 'number',
            description: 'Motion speed multiplier (0.15..2.0; joint speed is capped at the STS3215 limit of 4.7 rad/s, reached at ~1.5).',
            minimum: 0.15,
            maximum: 2.0,
          },
        },
      },
    },
    {
      name: 'set_arm_joints',
      description:
        'Set direct 5-DOF joint angle targets (radians) on the SO-101 follower arm and wait for motion to settle.',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          shoulder_pan: { type: 'number', minimum: -3.1416, maximum: 3.1416 },
          shoulder_lift: { type: 'number', minimum: -1.75, maximum: 1.75 },
          elbow_flex: { type: 'number', minimum: -1.85, maximum: 1.85 },
          wrist_flex: { type: 'number', minimum: -1.85, maximum: 1.85 },
          wrist_roll: { type: 'number', minimum: -3.1416, maximum: 3.1416 },
        },
      },
    },
    {
      name: 'set_hand_grasp',
      description:
        'Command a coordinated grasp preset on the Pollen Robotics Amazing Hand (8-DOF, 4 compliant fingers). Uses true physical opposing-pad soft-body contact (zero magnetic snapping): center the ~20 mm berry tightly inside the opposing finger pocket (<= 1.5 cm), then use preset="harvest_cup" with closure=0.82..0.88 (e.g. 0.84) and high compliance=0.85..0.92 (e.g. 0.88) for gentle ~8-10% elastic squish without bruising (compliance < 0.35 permanently bruises or ruptures drupelets!). Use preset="open" above the HarvestBin to release. ' +
        (P.full
          ? 'Fingers stop on rigid obstacles (wire, rim, post): blockedByCollision / inRigidContact / contactRole / contactLink describe the FINGERS only (a finger stopped by a rigid obstacle; blocked = no finger progress for >= 0.15 s sim), so closing freely while the arm happens to rest on the rim is not a blocked grasp. armBlockedByCollision / armInRigidContact / armContactRole report the arm + hand state (as the arm tools do) separately.'
          : 'Fingers stop on the berry and on rigid obstacles (wire, rim, post): the result reports per finger fingerFlexError and fingerStoppedShort (held >= 8 deg of servo travel short of its goal while not moving), plus armStoppedShort for the arm; there is no touch, force or holding sensor.'),
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        required: ['preset'],
        properties: {
          preset: {
            type: 'string',
            enum: ['open', 'spread', 'pinch', 'tripod', 'harvest_cup', 'curl'],
            description: 'Hand grasp posture preset.',
          },
          closure: {
            type: 'number',
            description: 'Optional grasp closure override (0.0 = open .. 1.0 = tightly closed; recommended 0.82..0.88 for harvest_cup opposing-pad contact).',
            minimum: 0,
            maximum: 1,
          },
          compliance: {
            type: 'number',
            description: 'Finger servo compliance (0.0 = stiff/bruises or ruptures fruit .. 1.0 = ultra-soft compliant; recommended 0.85..0.92, avoid < 0.35).',
            minimum: 0,
            maximum: 1,
          },
        },
      },
    },
    {
      name: 'set_hand_fingers',
      description:
        'Fine per-finger control on the Amazing Hand (index, middle, ring, thumb). Each finger accepts either a numeric flex value (0..1) or an object { flex?, abduct?, compliance? }. ' +
        (P.full
          ? 'Fingers stop on rigid obstacles: blockedByCollision / inRigidContact / contactRole describe the FINGERS only; armBlockedByCollision / armInRigidContact / armContactRole report the arm + hand state separately (see set_hand_grasp).'
          : 'Fingers stop on objects and rigid obstacles: the result reports per finger fingerFlexError / fingerStoppedShort plus armStoppedShort (see set_hand_grasp).'),
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          index: FINGER_OBJECT_SCHEMA(),
          middle: FINGER_OBJECT_SCHEMA(),
          ring: FINGER_OBJECT_SCHEMA(),
          thumb: FINGER_OBJECT_SCHEMA(),
          compliance: {
            type: 'number',
            description: 'Global finger compliance override (0..1).',
            minimum: 0,
            maximum: 1,
          },
        },
      },
    },
    {
      name: 'move_base',
      description:
        'Drive the mobile platform along the raspberry aisle or adjust quadruped chassis posture. Positive vx moves forward along the row (-Z) toward the next bush (~1.0 m spacing). ' +
        (P.full
          ? 'Collision-checked: if the carried arm/hand or the platform would hit a rigid obstacle (trellis post/crossbar/wire, raised bed) the base stops at contact and the result reports blockedByCollision: true + contactRole (+ contactLink) — pull the arm back out of the canopy before driving on. The base holds at the contact until a move_base that actually moves (a zero-velocity call returns the same block; the rover ignores vy). Touching alone does not stop it (a hand resting on a wire slides along it). If contactLink is a hand/arm part, move the arm off first; for a platform part, back away (see rigidContactSemantics.baseBlockedByCollision).'
          : 'Collision-checked: if the carried arm/hand or the platform would hit a rigid obstacle (trellis post/crossbar/wire, raised bed) the base stops dead at contact, but nothing reports it (no bump sensor) and the odometry keeps counting as the wheels slip / legs step: check the front/mast cameras after driving, and pull the arm back out of the canopy before driving on. Touching alone does not stop it (a hand resting on a wire slides along it). The rover ignores vy (see rigidContactSemantics.baseNoBumpSensing).'),
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          vx: {
            type: 'number',
            description: 'Forward linear velocity in m/s (+ moves forward down row, - reverses).',
            minimum: -0.55,
            maximum: 0.55,
          },
          vy: {
            type: 'number',
            description: 'Lateral strafe velocity in m/s (quadruped only; + right toward bush, - left away from bush).',
            minimum: -0.35,
            maximum: 0.35,
          },
          yawRate: {
            type: 'number',
            description: 'Angular yaw velocity in rad/s (+ turns left/CCW, - turns right/CW).',
            minimum: -0.9,
            maximum: 0.9,
          },
          durationMs: {
            type: 'number',
            description: 'Simulated drive duration in milliseconds (100..3000, default 600).',
            minimum: 100,
            maximum: 3000,
          },
          bodyHeight: {
            type: 'number',
            description: 'Quadruped body height in meters (0.24..0.44; default 0.36). Posture changes follow a smooth bounded-jerk profile (<= 0.10 m/s, <= ~0.9 m/s^2, no velocity step, so binned berries are not tossed): 0.36 -> 0.40 m takes ~0.8 s, the full 0.24 <-> 0.44 m range ~2.4 s; the call waits until the posture has settled.',
            minimum: 0.24,
            maximum: 0.44,
          },
          bodyPitch: {
            type: 'number',
            description: 'Quadruped body pitch in radians (-0.25..0.25; same smooth profile, <= 0.4 rad/s).',
            minimum: -0.25,
            maximum: 0.25,
          },
        },
      },
    },
    {
      name: 'set_camera_optics',
      description:
        'Tune real optical lens and exposure parameters on an onboard camera (aperture fStop for depth of field, focusDistanceM, autofocus, exposureEv, focalLengthMm). Valid ranges: focalLengthMm 10..120 (equivalent focal length; VERTICAL FOV = 2*atan(30 mm / (2*f)): 10 mm = 112.6 deg, 24 mm = 64.0 deg, 120 mm = 14.3 deg; images are 512x384 so the focal length in pixels is 192 / tan(FOV/2), e.g. 307.2 px at 64 deg), fStop 1.4..16, focusDistanceM 0.06..8.0, exposureEv -3..+3. A value outside its range is clamped: the result then lists warnings naming the requested and the applied value (optics shows what is in effect). focusDistanceM is only used with autofocus false (the wrist autofocus searches 0.10..0.55 m).',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        required: ['camera'],
        properties: {
          camera: {
            type: 'string',
            enum: ['wrist', 'mast', 'front'],
            description: 'Target onboard optical camera.',
          },
          fStop: {
            type: 'number',
            description: 'Aperture f-number (1.4 = shallow bokeh .. 16 = deep sharp focus).',
            minimum: 1.4,
            maximum: 16,
          },
          focusDistanceM: {
            type: 'number',
            description: 'Manual focus plane distance in meters (0.06..8.0; used only with autofocus false).',
            minimum: 0.06,
            maximum: 8.0,
          },
          autofocus: {
            type: 'boolean',
            description: 'Enable or disable camera autofocus.',
          },
          exposureEv: {
            type: 'number',
            description: 'Exposure compensation in EV (-3.0..+3.0).',
            minimum: -3.0,
            maximum: 3.0,
          },
          focalLengthMm: {
            type: 'number',
            description: 'Equivalent focal length in mm (10..120; vertical FOV = 2*atan(15/f): 10 mm = 112.6 deg, 24 mm = 64.0 deg, 120 mm = 14.3 deg). Out-of-range values are clamped and reported in warnings.',
            minimum: 10,
            maximum: 120,
          },
        },
      },
    },
    {
      name: 'set_wrist_led',
      description:
        'Toggle the wrist-mounted macro illumination ring LED on or off (useful in dusk, rain, or dense shaded canopy interiors).',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        required: ['on'],
        properties: {
          on: {
            type: 'boolean',
            description: 'True to turn wrist LED on, false to turn off.',
          },
        },
      },
    },
    {
      name: 'record_thought',
      description:
        'Log the pilot LLM visual reasoning, target assessment, and next-step intent directly into the timed trace without moving the robot.',
      inputSchema: {
        type: 'object',
        additionalProperties: false,
        required: ['thought'],
        properties: {
          thought: {
            type: 'string',
            description: 'Concise visual observation and reasoning note.',
            minLength: 1,
          },
          intent: {
            type: 'string',
            description: 'Optional short tag for current phase (e.g. scan, approach, align, grasp, detach, transit_bin, release, walk_next_bush, verify).',
          },
        },
      },
    },
  ];
}

function buildSpecText(P, hw, tools) {
  const lines = [];
  lines.push('# Raspberry-Harvesting Robot — Vision-Only MCP Harness Specification');
  lines.push('');
  lines.push(`**Firewall:** ${hw.sensorFirewall}`);
  lines.push('');
  if (!P.full) {
    const sp = hw.sensorProfile;
    lines.push(`## Sensor Profile: \`${sp.name}\``);
    lines.push(`- ${sp.summary}`);
    lines.push(`- **Timing:** ${sp.timing}`);
    lines.push(`- **Autofocus:** ${sp.autofocus}`);
    if (sp.servoRegisters) lines.push(`- **Servo registers:** ${sp.servoRegisters}`);
    for (const e of sp.extraSensors || []) lines.push(`- **Add-on** ${e}`);
    lines.push('');
  }
  lines.push('## Robot-Base Coordinate System (meters, right-handed Y-up)');
  for (const [axis, desc] of Object.entries(hw.coordinateFrame.axes)) {
    lines.push(`- \`${axis}\`: ${desc}`);
  }
  lines.push(`- **HarvestBin drop target (robot-local):** \`[0.0, 0.580, 0.145]\` (AgriPup-Q12, rim \`0.5175 m\`) / \`[0.0, 0.560, 0.145]\` (LeRover-4WD, rim \`0.4975 m\`) — ${hw.coordinateFrame.harvestBinDropNotes}`);
  lines.push('');
  lines.push('## Hardware & Sensors');
  lines.push(`- **Arm:** ${hw.arm.model} (nominal reach ~${hw.arm.nominalReachM} m; clear start standoff ~[0.24, 0.56, -0.10])`);
  const rc = hw.rigidContactSemantics;
  if (P.full) {
    lines.push(`  - Proprioception includes \`arm.isSettled\`, \`arm.trackingErrorM\`, \`arm.targetPosRobotFrame\`, \`arm.collisionStalled\`, \`arm.inRigidContact\`, \`arm.contactRole\`, \`base.blockedByCollision\`, \`base.contactRole\`, and \`arm.eeOffsetInWristCam\` (\`{ forwardM, rightM, upM }\`).`);
    lines.push(`  - **Rigid-Obstacle Collision Blocking:** ${hw.arm.rigidCollisionRecovery}`);
    lines.push(`  - **Contact vs sliding vs stall:** \`inRigidContact\`: ${rc.inRigidContact} Sliding: ${rc.sliding} \`blockedByCollision\`: ${rc.blockedByCollision}`);
    lines.push(`  - **Contact back-off (move_arm_delta / move_arm_camera_delta):** ${rc.relativeMoveContactBackOff}`);
    lines.push(`  - **Base blocking:** ${rc.baseBlockedByCollision}`);
  } else {
    lines.push(`  - Proprioception includes \`arm.jointsRad\` (servo counts), \`arm.jointGoalRad\`, \`arm.jointErrorRad\`, \`arm.isSettled\` (position-only), \`arm.stoppedShort\`, \`arm.trackingErrorM\`, \`arm.targetPosRobotFrame\`, and \`arm.eeOffsetInWristCam\` (\`{ forwardM, rightM, upM }\`).`);
    for (const [k, v] of Object.entries(hw.arm.proprioceptionFields)) lines.push(`  - \`arm.${k}\`: ${v}`);
    lines.push(`  - **Rigid-Obstacle Collision Blocking:** ${hw.arm.rigidCollisionRecovery}`);
    lines.push(`  - **Stopped short vs still moving:** \`stoppedShort\`: ${rc.stoppedShort} Still moving: ${rc.stillMoving} ${rc.noContactSensing}`);
    lines.push(`  - **Back-off line (move_arm_delta / move_arm_camera_delta):** ${rc.relativeMoveBackOff}`);
    lines.push(`  - **Base blocking:** ${rc.baseNoBumpSensing}`);
  }
  lines.push(`  - **Rigid obstacles:** ${rc.rigidObstacles}`);
  if (P.full) {
    lines.push(`- **Rangefinder (\`wristRangefinderM\`):** ${hw.rangefinder.sensor} Range \`0.03..1.50 m\` (${hw.rangefinder.noiseM}; \`null\` on sky/out-of-range).`);
  } else {
    const rf = hw.rangefinder;
    lines.push(`- **Rangefinder (\`wristRangefinderM\` + \`wristRangefinderStatus\`):** ${rf.sensor} Range \`${rf.rangeM[0].toFixed(2)}..${rf.rangeM[1].toFixed(2)} m\` (${rf.noiseM}). ${rf.notes}`);
  }
  lines.push(`- **Hand:** ${hw.hand.model}`);
  lines.push(`  - ${hw.hand.delicateHarvestGuidance}`);
  if (P.full) {
    for (const [field, desc] of Object.entries(hw.hand.telemetry)) {
      lines.push(`  - \`${field}\`: ${desc}`);
    }
  }
  if (!P.full) {
    for (const [k, v] of Object.entries(hw.hand.proprioceptionFields)) lines.push(`  - \`hand.fingers.<f>.${k}\`: ${v}`);
    lines.push(`- **Base:** ${hw.mobileBase.collision}`);
    lines.push(`  - ${hw.mobileBase.odometry}`);
  }
  lines.push(`- **Cameras:**`);
  for (const [cam, desc] of Object.entries(hw.cameras)) {
    lines.push(`  - \`${cam}\`: ${desc}`);
  }
  lines.push(`- **Dusk Optics (pilot-verified):**`);
  lines.push(`  - \`wrist\`: ${hw.duskOpticsGuidance.wrist}`);
  lines.push(`  - \`mast\`: ${hw.duskOpticsGuidance.mast}`);
  lines.push('');
  lines.push('## Visual-Servoing Workflow');
  for (const tip of hw.visualServoingTips) {
    lines.push(tip);
  }
  lines.push('');
  lines.push('## Bin-Drop Playbook');
  for (const stepLine of hw.binDropPlaybook) {
    lines.push(stepLine);
  }
  lines.push('');
  lines.push(`## Available MCP Tools (${tools.length})`);
  for (const tool of tools) {
    const props = Object.keys(tool.inputSchema?.properties || {});
    const req = new Set(tool.inputSchema?.required || []);
    const sig = props.map((k) => (req.has(k) ? k : `${k}?`)).join(', ');
    lines.push(`- **\`${tool.name}({ ${sig} })\`**: ${tool.description}`);
  }
  return lines.join('\n');
}

function sha16(s) {
  return crypto.createHash('sha256').update(s).digest('hex').slice(0, 16);
}

/** Hash of this template file (identical across profiles: proves both A/B arms used the same template). */
export const SPEC_TEMPLATE_HASH = (() => {
  try {
    return sha16(fs.readFileSync(new URL(import.meta.url)));
  } catch {
    return null;
  }
})();

const specCache = new Map();

/**
 * The pilot-facing spec of one sensor profile: { profile, extraSensors, hardware, tools, text, specHash,
 * specTemplateHash }. specHash = sha256 (first 16 hex) of the generated hardware + tools + text.
 */
export function buildRobotSpec(opts = {}) {
  const sel = normalizeSelection(opts);
  const key = `${sel.profile}|${sel.extraSensors.join(',')}`;
  if (specCache.has(key)) return specCache.get(key);
  const P = profileContext(sel);
  const hardware = buildHardwareSpec(P);
  const tools = buildTools(P);
  const text = buildSpecText(P, hardware, tools);
  const spec = {
    profile: sel.profile,
    extraSensors: sel.extraSensors,
    hardware,
    tools,
    text,
    specHash: sha16(JSON.stringify({ hardware, tools, text })),
    specTemplateHash: SPEC_TEMPLATE_HASH,
  };
  specCache.set(key, spec);
  return spec;
}

const FULL_SPEC = buildRobotSpec({ profile: 'full' });

// Historical exports (full profile). Tool names and input schemas are identical in every profile.
export const ROBOT_HARDWARE_SPEC = FULL_SPEC.hardware;
export const ROBOT_MCP_TOOLS = FULL_SPEC.tools;
export const ROBOT_TOOL_NAMES = ROBOT_MCP_TOOLS.map((t) => t.name);
export const ROBOT_TOOL_MAP = new Map(ROBOT_MCP_TOOLS.map((t) => [t.name, t]));

/** Spec text of a profile (default: full, the historical text). Accepts a profile name or { profile, extraSensors }. */
export function formatSpecText(opts = {}) {
  return buildRobotSpec(opts).text;
}
