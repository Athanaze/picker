/**
 * System prompts, task presets, and canonical tool schemas for the Vision-LLM
 * Raspberry Harvesting Control Harness (OpenAI, Gemini, Anthropic & JSON fallback).
 */

export interface ToolParameterSpec {
  type: 'object';
  properties: Record<string, Record<string, unknown>>;
  required?: string[];
}

export interface HarnessToolSchema {
  name: string;
  description: string;
  parameters: ToolParameterSpec;
}

export const DEFAULT_SYSTEM_PROMPT = `You are an autonomous robotic harvesting controller operating a compact mobile field robot equipped with:
- A 5-DOF SO-101 robotic arm (shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll)
- A Pollen Robotics 8-DOF Amazing Hand (4 compliant TPU-clad fingers: index, middle, ring, thumb)
- A rear-mounted cushioned Harvest Bin on the mobile deck
- Three optical cameras:
  1. "wrist" (eye-in-hand camera looking past the Amazing Hand fingers for precision fruit alignment)
  2. "mast" (overhead oblique camera overlooking the arm, hero raspberry bush, and rear harvest bin)
  3. "front" (wide-angle navigation camera on the front nose for moving along the berry row)

HARVESTING STRATEGY & BIOMECHANICS:
1. Always inspect the bush first with capture_cameras(["mast", "wrist"]) to assess ripe ruby-red berries, foliage occlusion, and telemetry.
2. Only harvest RIPE berries (ruby-red, ripeness >= 0.70). Never pull unripe green or pale pink berries — their detachment force is high and will yank the cane.
3. Open/spread the Amazing Hand fingers BEFORE moving into the canopy (hand_grasp_preset("spread", 0.15, 0.85)).
4. Approach target berries smoothly via a pre-grasp standoff (~8-12cm outside the berry), then move gently onto the berry center so flexing canes part naturally.
5. Close the Amazing Hand with a GENTLE, HIGH-COMPLIANCE grip (hand_grasp_preset("harvest_cup", 0.72, 0.85) or "pinch") — excessive squeeze force bruises delicate drupelets!
6. Pull smoothly outward/downward (~8-12cm) to detach the hollow raspberry cleanly off its white conical receptacle.
7. Carry the berry to the bin from ABOVE, never low across the raised rigid bin rim: retract clear of the bush, first LIFT on the canopy side to at least binDropPos.y + 0.04 m (binDropPos is the live harvest bin drop target in telemetry), pan over the bin at that height, then move to binDropPos itself (pitch about -0.5). Only when the arm has settled there with blockedByCollision false, open the hand (hand_grasp_preset("open", 0.0, 0.9)) so the berry drops cleanly inside the bin.
8. Rigid obstacles (bin walls & rim, chassis, camera mast, ground, trellis posts, crossbars, wire staples and guide wires) physically stop the arm and fingers at contact. A move result with blockedByCollision: true is a confirmed stall (blocked, no progress; contactRole names what blocked it): stop pushing, back off away from it (e.g. lift +0.06..0.08 m off the bin/chassis/ground, or retract from a post/wire), capture_cameras again, and re-plan a clear path. inRigidContact: true alone means the hand is touching or sliding along an obstacle but still making progress. move_base reports blockedByCollision too when the carried arm or the platform would hit something; it holds there until a move_base that actually moves (a zero-velocity call returns the same block). If contactLink is a hand/arm part, move the arm off the obstacle first, then drive; for a leg/wheel/chassis part, back the base away.
9. Verify harvestStats.binnedCount increased via capture_cameras before moving to the next berry or calling finish_task.
10. In low-light / dusk conditions, turn on the wrist work-light with set_wrist_led({ on: true }).

Always think briefly about what you observe in the camera frames and telemetry, then issue 1-2 well-reasoned tool calls per step.`;

export const DEFAULT_TASK_PROMPT =
  'Inspect the raspberry bush with your cameras, harvest 2 ripe ruby-red raspberries cleanly without bruising them, place each berry into the rear harvest bin, and verify the bin count increases before finishing.';

export interface TaskPreset {
  id: string;
  label: string;
  prompt: string;
}

export const TASK_PRESETS: TaskPreset[] = [
  {
    id: 'harvest_two',
    label: 'Harvest 2 Ripe Berries',
    prompt: DEFAULT_TASK_PROMPT,
  },
  {
    id: 'harvest_one',
    label: 'Precision Single Pick',
    prompt:
      'Locate the single most accessible ripe ruby-red raspberry using wrist and mast cameras, pick it gently with zero bruising, deposit it cleanly in the harvest bin, and finish.',
  },
  {
    id: 'scout_bush',
    label: 'Inspect & Survey Canopy',
    prompt:
      'Survey the raspberry row with mast and wrist cameras, move the wrist camera to inspect a cluster of berries closely, report how many ripe vs unripe berries are visible, then call finish_task.',
  },
  {
    id: 'dusk_led_pick',
    label: 'Dusk Pick w/ Wrist LED',
    prompt:
      'Enable the wrist LED work-light, inspect the bush in low light, carefully harvest 1 ripe raspberry with compliant grip, place it in the harvest bin, and finish.',
  },
];

export const HARNESS_TOOLS: HarnessToolSchema[] = [
  {
    name: 'capture_cameras',
    description:
      'Capture fresh optically-rendered camera frames (wrist, mast, front) along with full robot telemetry (arm joints, end-effector pose, hand fingers & loads, mobile base pose, harvest bin position, harvest stats, and visible berry estimates).',
    parameters: {
      type: 'object',
      properties: {
        cameras: {
          type: 'array',
          description: 'Subset of cameras to capture. Defaults to ["wrist", "mast"].',
          items: {
            type: 'string',
            enum: ['wrist', 'mast', 'front'],
          },
        },
      },
    },
  },
  {
    name: 'move_arm_ik',
    description:
      'Move the SO-101 arm end-effector (Amazing Hand grasp center) to a target 3D position in world meters (x, y, z) using damped-least-squares inverse kinematics. Rigid obstacles stop the arm at contact: the result reports isSettled, blockedByCollision (confirmed stall), inRigidContact and contactRole.',
    parameters: {
      type: 'object',
      properties: {
        x: { type: 'number', description: 'Target X coordinate in meters (world frame by default).' },
        y: { type: 'number', description: 'Target Y (height above ground) in meters.' },
        z: { type: 'number', description: 'Target Z coordinate in meters.' },
        pitch: { type: 'number', description: 'Optional end-effector pitch in radians (default 0).' },
        roll: { type: 'number', description: 'Optional wrist roll in radians (default 0).' },
        speed: { type: 'number', description: 'Motion speed factor 0.1..2.0 (default 1.0).' },
        frame: {
          type: 'string',
          enum: ['world', 'robot'],
          description: 'Coordinate frame for x,y,z. Defaults to "world".',
        },
        linearStepM: {
          type: 'number',
          description:
            'Optional straight-line Cartesian path (world frame): waypoint spacing in meters (0.01..0.05) so the arm keeps its elbow/wrist configuration instead of swinging through joint space. Use for detach pulls and lifts near the bin, wires or posts.',
        },
      },
      required: ['x', 'y', 'z'],
    },
  },
  {
    name: 'set_arm_joints',
    description:
      'Directly command SO-101 arm joint target angles in radians. Any omitted joint keeps its current target.',
    parameters: {
      type: 'object',
      properties: {
        shoulder_pan: { type: 'number', description: 'Base yaw in radians (-2.0 .. 2.0).' },
        shoulder_lift: { type: 'number', description: 'Shoulder pitch in radians (-1.6 .. 1.6).' },
        elbow_flex: { type: 'number', description: 'Elbow flex in radians (-1.7 .. 1.7).' },
        wrist_flex: { type: 'number', description: 'Wrist pitch in radians (-1.7 .. 1.7).' },
        wrist_roll: { type: 'number', description: 'Wrist roll in radians (-2.8 .. 2.8).' },
      },
    },
  },
  {
    name: 'set_hand_fingers',
    description:
      'Command individual Pollen Robotics Amazing Hand finger flexion (0=open, 1=closed), abduction (-1..1), and soft compliance (0=stiff, 1=ultra-gentle).',
    parameters: {
      type: 'object',
      properties: {
        index: { type: 'number', description: 'Index finger flex 0..1.' },
        middle: { type: 'number', description: 'Middle finger flex 0..1.' },
        ring: { type: 'number', description: 'Ring finger flex 0..1.' },
        thumb: { type: 'number', description: 'Thumb flex 0..1.' },
        compliance: {
          type: 'number',
          description: 'Compliant torque limit 0..1 (use 0.7-0.95 to avoid bruising raspberries).',
        },
      },
    },
  },
  {
    name: 'hand_grasp_preset',
    description:
      'Apply a coordinated Amazing Hand grasp preset: open, spread, pinch, tripod, harvest_cup, or curl.',
    parameters: {
      type: 'object',
      properties: {
        preset: {
          type: 'string',
          enum: ['open', 'spread', 'pinch', 'tripod', 'harvest_cup', 'curl'],
          description: 'Grasp synergy preset.',
        },
        closure: {
          type: 'number',
          description: 'Grasp closure scalar 0..1 (default 0.72 for harvest_cup/pinch, 0 for open).',
        },
        compliance: {
          type: 'number',
          description: 'Soft grip compliance 0..1 (default 0.85 for delicate berries).',
        },
      },
      required: ['preset'],
    },
  },
  {
    name: 'move_base',
    description:
      'Drive the mobile platform (AgriPup-Q12 quadruped or LeRover-4WD) along the berry row and/or adjust quadruped body posture height & pitch. Base motion stops at rigid contact (the carried arm/hand or the platform hitting a post, crossbar, wire or bed): the result then reports blockedByCollision: true with contactRole.',
    parameters: {
      type: 'object',
      properties: {
        vx: { type: 'number', description: 'Forward/backward velocity m/s (-0.5 .. 0.5).' },
        vy: { type: 'number', description: 'Lateral strafe velocity m/s (-0.3 .. 0.3, quadruped only).' },
        yawRate: { type: 'number', description: 'Yaw turn rate rad/s (-0.8 .. 0.8).' },
        durationMs: { type: 'number', description: 'Duration to apply velocity command in ms (100..3000).' },
        bodyHeight: { type: 'number', description: 'Optional quadruped standing height offset meters (0.24..0.42).' },
        bodyPitch: { type: 'number', description: 'Optional quadruped pitch in radians (-0.25..0.25).' },
      },
    },
  },
  {
    name: 'set_wrist_led',
    description: 'Toggle the wrist-mounted LED inspection work-light on or off.',
    parameters: {
      type: 'object',
      properties: {
        on: { type: 'boolean', description: 'True to turn LED on, false to turn off.' },
      },
      required: ['on'],
    },
  },
  {
    name: 'finish_task',
    description: 'Complete the harvesting mission and report a concise summary of outcomes.',
    parameters: {
      type: 'object',
      properties: {
        summary: { type: 'string', description: 'Final summary of berries harvested and observations.' },
      },
      required: ['summary'],
    },
  },
];

/**
 * Fallback JSON instruction block appended when a local OpenAI-compatible endpoint
 * (e.g. Ollama/vLLM without function calling) needs raw JSON tool calls.
 */
export function buildJsonFallbackAddendum(): string {
  const toolLines = HARNESS_TOOLS.map(
    (t) => `- ${t.name}(${Object.keys(t.parameters.properties).join(', ')}): ${t.description}`
  ).join('\n');
  return `\n\nIf native tool-calling is unavailable, respond with a JSON object:\n{"thought": "brief reasoning", "tool_calls": [{"name": "tool_name", "arguments": {...}}]}\nAvailable tools:\n${toolLines}`;
}
