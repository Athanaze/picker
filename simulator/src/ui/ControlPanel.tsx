import React, { useEffect, useState } from 'react';
import {
  Activity,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Bot,
  Box,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  CloudRain,
  Cpu,
  Dices,
  Flashlight,
  FlaskConical,
  Hand,
  Leaf,
  Lock,
  Move3d,
  Play,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Sliders,
  Sparkles,
  Sun,
  Unlock,
  Wind,
} from 'lucide-react';
import {
  FINGER_NAMES,
  PLANTATION_PRESETS,
  SO101_JOINT_NAMES,
  type FingerName,
  type FocusScenarioId,
  type GraspPreset,
  type HarnessStatus,
  type HarnessTraceEntry,
  type LLMConfig,
  type NeuralFilterBackend,
  type NeuralFilterMode,
  type PlantationPreset,
  type PlatformMode,
  type SimController,
  type SimSnapshot,
  type SO101JointName,
  type ToneMappingMode,
  type WeatherPreset,
} from '../types/sim';
import {
  getSharedNeuralFilter,
  NEURAL_BACKEND_PRESETS,
  type NeuralFilterState,
} from '../cameras/NeuralFilter';
import type { LLMHarness } from '../harness';
import { HarnessPanel } from './HarnessPanel';

export type StudioTab = 'harness' | 'robot' | 'environment';

export interface ControlPanelProps {
  controller: SimController;
  snapshot: SimSnapshot;
  harness: LLMHarness;
  harnessStatus: HarnessStatus;
  harnessTrace: HarnessTraceEntry[];
  harnessConfig: LLMConfig;
  open: boolean;
  activeTab: StudioTab;
  onSelectTab: (tab: StudioTab) => void;
  onToggleOpen: (open: boolean) => void;
}

const JOINT_LABELS: Record<SO101JointName, string> = {
  shoulder_pan: 'Shoulder Pan',
  shoulder_lift: 'Shoulder Lift',
  elbow_flex: 'Elbow Flex',
  wrist_flex: 'Wrist Flex',
  wrist_roll: 'Wrist Roll',
};

const FINGER_LABELS: Record<FingerName, string> = {
  index: 'Index',
  middle: 'Middle',
  ring: 'Ring',
  thumb: 'Thumb',
};

const GRASP_PRESETS: Array<{ id: GraspPreset; label: string }> = [
  { id: 'open', label: 'Open' },
  { id: 'spread', label: 'Spread' },
  { id: 'pinch', label: 'Pinch' },
  { id: 'tripod', label: 'Tripod' },
  { id: 'harvest_cup', label: 'Harvest Cup' },
  { id: 'curl', label: 'Curl' },
];

const WEATHER_LABELS: Array<{ id: WeatherPreset; label: string }> = [
  { id: 'golden_hour', label: 'Golden Hour' },
  { id: 'midday_sun', label: 'Midday Sun' },
  { id: 'overcast', label: 'Overcast' },
  { id: 'light_rain', label: 'Light Rain' },
  { id: 'gusty_wind', label: 'Gusty Wind' },
  { id: 'dusk', label: 'Dusk' },
];

const RAD_TO_DEG = 180 / Math.PI;

export const ControlPanel: React.FC<ControlPanelProps> = ({
  controller,
  snapshot,
  harness,
  harnessStatus,
  harnessTrace,
  harnessConfig,
  open,
  activeTab,
  onSelectTab,
  onToggleOpen,
}) => {
  const [ikPitch, setIkPitch] = useState(0.0);
  const [ikRoll, setIkRoll] = useState(0.0);
  const [seedInput, setSeedInput] = useState(String(snapshot.plantConfig.seed));
  const [neuralState, setNeuralState] = useState<NeuralFilterState>(() =>
    getSharedNeuralFilter().getState(),
  );

  useEffect(() => {
    setSeedInput(String(snapshot.plantConfig.seed));
  }, [snapshot.plantConfig.seed]);

  useEffect(() => {
    return getSharedNeuralFilter().subscribe((st) => setNeuralState(st));
  }, []);

  // Probe live RTX 3070 / neural server health when Environment tab opens
  useEffect(() => {
    if (open && activeTab === 'environment') {
      void getSharedNeuralFilter().checkHealth();
    }
  }, [open, activeTab]);

  const testNeuralOnWrist = async () => {
    const filter = getSharedNeuralFilter();
    const shot = controller.captureCamera('wrist', 'image/jpeg', filter.getConfig().sendDepth);
    await filter.enhanceFrame('wrist', shot.dataUrl, shot.depthDataUrl);
  };

  const handleTabClick = (tab: StudioTab) => {
    if (open && activeTab === tab) {
      onToggleOpen(false);
    } else {
      onSelectTab(tab);
      onToggleOpen(true);
    }
  };

  const nudgeIK = (dx: number, dy: number, dz: number) => {
    const [ex, ey, ez] = snapshot.arm.endEffectorPos;
    controller.moveArmIK({
      x: ex + dx,
      y: Math.max(0.15, ey + dy),
      z: ez + dz,
      pitch: ikPitch,
      roll: ikRoll,
      frame: 'world',
      speed: 1.0,
    });
  };

  const setIKCoord = (axis: 0 | 1 | 2, val: number) => {
    if (!Number.isFinite(val)) return;
    const pos: [number, number, number] = [...snapshot.arm.endEffectorPos];
    pos[axis] = val;
    controller.moveArmIK({
      x: pos[0],
      y: pos[1],
      z: pos[2],
      pitch: ikPitch,
      roll: ikRoll,
      frame: 'world',
      speed: 1.0,
    });
  };

  const driveStart = (vx: number, vy: number, yawRate: number) => {
    controller.setBaseVelocity({ vx, vy, yawRate });
  };
  const driveStop = () => {
    controller.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 }, 0);
  };

  const platformSpecs = controller.getAllPlatformSpecs();

  return (
    <>
      {/* Sleek Floating Right Tab Rail when Drawer is Collapsed */}
      {!open && (
        <div
          data-testid="studio-rail"
          className="glass-panel"
          style={{
            position: 'absolute',
            top: 62,
            right: 10,
            zIndex: 20,
            padding: 5,
            display: 'flex',
            flexDirection: 'column',
            gap: 5,
          }}
        >
          <RailButton
            testId="rail-tab-harness"
            icon={<Bot size={14} />}
            label="LLM"
            active={harnessStatus.running}
            onClick={() => handleTabClick('harness')}
          />
          <RailButton
            testId="rail-tab-robot"
            icon={<Cpu size={14} />}
            label="Robot"
            onClick={() => handleTabClick('robot')}
          />
          <RailButton
            testId="rail-tab-environment"
            icon={<Sun size={14} />}
            label="Env"
            onClick={() => handleTabClick('environment')}
          />
        </div>
      )}

      {/* Collapsible Right Studio Drawer */}
      {open && (
        <aside
          data-testid="studio-drawer"
          className="glass-panel-strong"
          style={{
            position: 'absolute',
            top: 60,
            right: 10,
            bottom: 10,
            width: 318,
            zIndex: 20,
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
          }}
        >
          {/* Drawer Header & Tab Switcher */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              padding: '7px 8px',
              borderBottom: '1px solid var(--border-subtle)',
              flexShrink: 0,
            }}
          >
            <TabButton
              testId="drawer-tab-harness"
              active={activeTab === 'harness'}
              icon={<Bot size={13} />}
              label="LLM Harness"
              badge={harnessStatus.running ? 'LIVE' : undefined}
              onClick={() => onSelectTab('harness')}
            />
            <TabButton
              testId="drawer-tab-robot"
              active={activeTab === 'robot'}
              icon={<Cpu size={13} />}
              label="Robot"
              onClick={() => onSelectTab('robot')}
            />
            <TabButton
              testId="drawer-tab-environment"
              active={activeTab === 'environment'}
              icon={<Sun size={13} />}
              label="Env"
              onClick={() => onSelectTab('environment')}
            />
            <button
              type="button"
              title="Collapse studio drawer"
              onClick={() => onToggleOpen(false)}
              style={{
                padding: '4px 5px',
                borderRadius: 5,
                border: '1px solid var(--border-subtle)',
                background: 'rgba(15, 23, 42, 0.6)',
                color: 'var(--text-secondary)',
                display: 'flex',
                alignItems: 'center',
              }}
            >
              <ChevronRight size={14} />
            </button>
          </div>

          {/* Active Tab Body */}
          <div
            style={{
              flex: 1,
              minHeight: 0,
              padding: 10,
              overflowY: activeTab === 'harness' ? 'hidden' : 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 10,
            }}
          >
            {activeTab === 'harness' && (
              <HarnessPanel
                harness={harness}
                status={harnessStatus}
                trace={harnessTrace}
                config={harnessConfig}
              />
            )}

            {activeTab === 'robot' && (
              <>
                {/* 1. SO-101 5-DOF Arm Joints */}
                <SectionCard
                  title="SO-101 5-DOF Follower Arm"
                  icon={<Cpu size={12} color="#38bdf8" />}
                  right={
                    <button
                      type="button"
                      onClick={() => controller.setWristLed(!snapshot.arm.wristLedOn)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 4,
                        padding: '2px 6px',
                        borderRadius: 4,
                        fontSize: 10,
                        border: snapshot.arm.wristLedOn
                          ? '1px solid rgba(250, 204, 21, 0.7)'
                          : '1px solid var(--border-subtle)',
                        background: snapshot.arm.wristLedOn
                          ? 'rgba(250, 204, 21, 0.2)'
                          : 'rgba(15,23,42,0.7)',
                        color: snapshot.arm.wristLedOn ? '#fef08a' : 'var(--text-secondary)',
                      }}
                    >
                      <Flashlight size={10} />
                      LED {snapshot.arm.wristLedOn ? 'ON' : 'OFF'}
                    </button>
                  }
                >
                  {SO101_JOINT_NAMES.map((j) => {
                    const js = snapshot.arm.joints[j];
                    const deg = js.actual * RAD_TO_DEG;
                    return (
                      <div key={j} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10.5 }}>
                          <span style={{ color: 'var(--text-secondary)' }}>{JOINT_LABELS[j]}</span>
                          <span className="mono" style={{ color: '#e2e8f0' }}>
                            {deg.toFixed(1)}°{' '}
                            <span style={{ color: 'var(--text-muted)', fontSize: 9.5 }}>
                              ({Math.round(js.load * 100)}%)
                            </span>
                          </span>
                        </div>
                        <input
                          type="range"
                          min={js.min}
                          max={js.max}
                          step={0.02}
                          value={js.target}
                          onChange={(e) =>
                            controller.setArmJoints({ [j]: parseFloat(e.target.value) })
                          }
                        />
                      </div>
                    );
                  })}
                </SectionCard>

                {/* 2. 3D IK End-Effector Target */}
                <SectionCard
                  title="3D End-Effector IK"
                  icon={<Move3d size={12} color="#34d399" />}
                  right={
                    <span
                      className="mono"
                      style={{
                        fontSize: 9.5,
                        padding: '1px 5px',
                        borderRadius: 4,
                        background: snapshot.arm.ikReachable
                          ? 'rgba(16,185,129,0.2)'
                          : 'rgba(245,158,11,0.22)',
                        color: snapshot.arm.ikReachable ? '#6ee7b7' : '#fcd34d',
                      }}
                    >
                      {snapshot.arm.ikReachable ? 'OK' : 'LIMIT'} •{' '}
                      {(snapshot.arm.ikErrorM * 1000).toFixed(0)}mm
                    </span>
                  }
                >
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 5 }}>
                    {(['X', 'Y', 'Z'] as const).map((axis, idx) => (
                      <div key={axis} style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                        <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-secondary)' }}>
                          {axis} (m)
                        </span>
                        <input
                          type="number"
                          step={0.02}
                          value={Number(snapshot.arm.endEffectorPos[idx].toFixed(3))}
                          onChange={(e) =>
                            setIKCoord(idx as 0 | 1 | 2, parseFloat(e.target.value))
                          }
                          style={{ width: '100%', fontSize: 11, padding: '3px 5px' }}
                        />
                        <div style={{ display: 'flex', gap: 3 }}>
                          <button
                            type="button"
                            onClick={() =>
                              nudgeIK(idx === 0 ? -0.025 : 0, idx === 1 ? -0.025 : 0, idx === 2 ? -0.025 : 0)
                            }
                            style={nudgeBtnStyle}
                          >
                            −
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              nudgeIK(idx === 0 ? 0.025 : 0, idx === 1 ? 0.025 : 0, idx === 2 ? 0.025 : 0)
                            }
                            style={nudgeBtnStyle}
                          >
                            +
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                    <MiniSlider
                      label="Pitch"
                      valueText={`${(ikPitch * RAD_TO_DEG).toFixed(0)}°`}
                      min={-1.2}
                      max={1.0}
                      step={0.05}
                      value={ikPitch}
                      onChange={(v) => {
                        setIkPitch(v);
                        const [x, y, z] = snapshot.arm.endEffectorPos;
                        controller.moveArmIK({ x, y, z, pitch: v, roll: ikRoll });
                      }}
                    />
                    <MiniSlider
                      label="Roll"
                      valueText={`${(ikRoll * RAD_TO_DEG).toFixed(0)}°`}
                      min={-1.8}
                      max={1.8}
                      step={0.05}
                      value={ikRoll}
                      onChange={(v) => {
                        setIkRoll(v);
                        const [x, y, z] = snapshot.arm.endEffectorPos;
                        controller.moveArmIK({ x, y, z, pitch: ikPitch, roll: v });
                      }}
                    />
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 4 }}>
                    <button
                      type="button"
                      onClick={() =>
                        controller.setArmJoints({
                          shoulder_pan: -0.35,
                          shoulder_lift: -0.35,
                          elbow_flex: 0.85,
                          wrist_flex: -0.45,
                          wrist_roll: 0,
                        })
                      }
                      style={smallActionBtnStyle}
                    >
                      Ready Pose
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        controller.moveArmIK({
                          x: snapshot.base.position[0] + 0.30,
                          y: 0.62,
                          z: snapshot.base.position[2] - 0.12,
                          pitch: 0.05,
                        })
                      }
                      style={smallActionBtnStyle}
                    >
                      Over Bush
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        controller.moveArmIK({
                          x: snapshot.binWorldPos[0],
                          y: snapshot.binWorldPos[1] + 0.13,
                          z: snapshot.binWorldPos[2],
                          pitch: -0.35,
                        })
                      }
                      style={smallActionBtnStyle}
                    >
                      Over Bin
                    </button>
                  </div>
                </SectionCard>

                {/* 3. Pollen Robotics Amazing Hand (8-DOF) */}
                <SectionCard
                  title="Amazing Hand (8-DOF Compliant)"
                  icon={<Hand size={12} color="#f59e0b" />}
                  right={
                    <span className="mono" style={{ fontSize: 9.5, color: '#fcd34d' }}>
                      {snapshot.hand.gripSqueezeForceN.toFixed(2)} N
                      {snapshot.hand.heldBerryId ? ` • HELD` : ''}
                    </span>
                  }
                >
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 4 }}>
                    {GRASP_PRESETS.map((gp) => {
                      const active = snapshot.hand.preset === gp.id;
                      return (
                        <button
                          key={gp.id}
                          type="button"
                          onClick={() =>
                            controller.setHandPreset(
                              gp.id,
                              gp.id === 'open' || gp.id === 'spread' ? 0.08 : 0.78,
                              snapshot.hand.compliance,
                            )
                          }
                          style={{
                            padding: '4px 5px',
                            borderRadius: 5,
                            fontSize: 10.5,
                            fontWeight: 600,
                            border: active
                              ? '1px solid rgba(245, 158, 11, 0.8)'
                              : '1px solid var(--border-subtle)',
                            background: active
                              ? 'rgba(245, 158, 11, 0.22)'
                              : 'rgba(15, 23, 42, 0.75)',
                            color: active ? '#fef3c7' : 'var(--text-secondary)',
                          }}
                        >
                          {gp.label}
                        </button>
                      );
                    })}
                  </div>

                  <MiniSlider
                    label="Soft Compliance (Bruise / Squish Guard)"
                    valueText={`${Math.round(snapshot.hand.compliance * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.hand.compliance}
                    onChange={(v) => controller.setHandFingers({ compliance: v })}
                  />

                  {(snapshot.harvest.bruisedCount > 0 ||
                    (snapshot.harvest.squishedCount ?? 0) > 0) && (
                    <div
                      data-testid="robot-damage-banner"
                      className="mono"
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        padding: '4px 7px',
                        borderRadius: 5,
                        fontSize: 10,
                        background:
                          (snapshot.harvest.squishedCount ?? 0) > 0
                            ? 'rgba(244, 63, 94, 0.16)'
                            : 'rgba(245, 158, 11, 0.14)',
                        border:
                          (snapshot.harvest.squishedCount ?? 0) > 0
                            ? '1px solid rgba(244, 63, 94, 0.5)'
                            : '1px solid rgba(245, 158, 11, 0.45)',
                        color:
                          (snapshot.harvest.squishedCount ?? 0) > 0 ? '#fda4af' : '#fde68a',
                      }}
                    >
                      <span>Bruised: {snapshot.harvest.bruisedCount}</span>
                      <span>Squished: {snapshot.harvest.squishedCount ?? 0}</span>
                    </div>
                  )}

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {FINGER_NAMES.map((fn) => {
                      const fs = snapshot.hand.fingers[fn];
                      return (
                        <div
                          key={fn}
                          style={{
                            padding: '5px 7px',
                            borderRadius: 6,
                            background: 'rgba(9, 13, 22, 0.55)',
                            border: '1px solid rgba(148,163,184,0.12)',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 4,
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10.5 }}>
                            <span style={{ fontWeight: 600, color: '#e2e8f0' }}>
                              {FINGER_LABELS[fn]}
                            </span>
                            <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                              F:{Math.round(fs.flex * 100)}% A:{fs.abduct.toFixed(2)} •{' '}
                              {fs.contactForceN.toFixed(2)}N
                            </span>
                          </div>
                          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                              <span style={{ fontSize: 9, color: 'var(--text-muted)', width: 22 }}>
                                Flx
                              </span>
                              <input
                                type="range"
                                min={0}
                                max={1}
                                step={0.02}
                                value={fs.targetFlex}
                                onChange={(e) =>
                                  controller.setHandFingers({
                                    [fn]: { flex: parseFloat(e.target.value) },
                                  })
                                }
                              />
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                              <span style={{ fontSize: 9, color: 'var(--text-muted)', width: 22 }}>
                                Abd
                              </span>
                              <input
                                type="range"
                                min={-1}
                                max={1}
                                step={0.05}
                                value={fs.targetAbduct}
                                onChange={(e) =>
                                  controller.setHandFingers({
                                    [fn]: { abduct: parseFloat(e.target.value) },
                                  })
                                }
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </SectionCard>

                {/* 4. Mobile Base D-Pad & Posture */}
                <SectionCard
                  title={`Mobile Base (${snapshot.base.specs.name})`}
                  icon={<Move3d size={12} color="#a78bfa" />}
                  right={
                    <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                      WASD / Hold
                    </span>
                  }
                >
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(3, 1fr)',
                      gap: 4,
                      maxWidth: 186,
                      margin: '0 auto',
                    }}
                  >
                    <DriveButton
                      title="Turn Left (Q)"
                      icon={<RotateCcw size={12} />}
                      onDown={() => driveStart(0, 0, 0.7)}
                      onUp={driveStop}
                    />
                    <DriveButton
                      title="Forward (W)"
                      icon={<ArrowUp size={13} />}
                      onDown={() => driveStart(0.4, 0, 0)}
                      onUp={driveStop}
                    />
                    <DriveButton
                      title="Turn Right (E)"
                      icon={<RotateCw size={12} />}
                      onDown={() => driveStart(0, 0, -0.7)}
                      onUp={driveStop}
                    />
                    <DriveButton
                      title={snapshot.base.mode === 'quadruped' ? 'Strafe Left (A)' : 'Turn Left (A)'}
                      icon={<ArrowLeft size={13} />}
                      onDown={() =>
                        snapshot.base.mode === 'quadruped'
                          ? driveStart(0, -0.25, 0)
                          : driveStart(0, 0, 0.65)
                      }
                      onUp={driveStop}
                    />
                    <DriveButton
                      title="Reverse (S)"
                      icon={<ArrowDown size={13} />}
                      onDown={() => driveStart(-0.4, 0, 0)}
                      onUp={driveStop}
                    />
                    <DriveButton
                      title={snapshot.base.mode === 'quadruped' ? 'Strafe Right (D)' : 'Turn Right (D)'}
                      icon={<ArrowRight size={13} />}
                      onDown={() =>
                        snapshot.base.mode === 'quadruped'
                          ? driveStart(0, 0.25, 0)
                          : driveStart(0, 0, -0.65)
                      }
                      onUp={driveStop}
                    />
                  </div>

                  {snapshot.base.mode === 'quadruped' ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 4 }}>
                      <MiniSlider
                        label="Body Height (Crouch / Reach)"
                        valueText={`${snapshot.base.bodyHeight.toFixed(2)} m`}
                        min={0.25}
                        max={0.42}
                        step={0.01}
                        value={snapshot.base.bodyHeight}
                        onChange={(v) => controller.setBasePose({ bodyHeight: v })}
                      />
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                        <MiniSlider
                          label="Body Pitch"
                          valueText={`${(snapshot.base.bodyPitch * RAD_TO_DEG).toFixed(0)}°`}
                          min={-0.22}
                          max={0.22}
                          step={0.01}
                          value={snapshot.base.bodyPitch}
                          onChange={(v) => controller.setBasePose({ bodyPitch: v })}
                        />
                        <MiniSlider
                          label="Body Roll"
                          valueText={`${(snapshot.base.bodyRoll * RAD_TO_DEG).toFixed(0)}°`}
                          min={-0.2}
                          max={0.2}
                          step={0.01}
                          value={snapshot.base.bodyRoll}
                          onChange={(v) => controller.setBasePose({ bodyRoll: v })}
                        />
                      </div>
                    </div>
                  ) : (
                    <div
                      style={{
                        fontSize: 10.5,
                        color: 'var(--text-muted)',
                        textAlign: 'center',
                        marginTop: 2,
                      }}
                    >
                      LeRover-4WD has fixed deck height ({snapshot.base.bodyHeight.toFixed(2)} m).
                      Switch to AgriPup-Q12 for active crouch/pitch posture.
                    </div>
                  )}
                </SectionCard>
              </>
            )}

            {activeTab === 'environment' && (
              <>
                {/* 1. Weather Presets & Lighting */}
                <SectionCard
                  title="Weather & Sky Presets"
                  icon={<CloudRain size={12} color="#38bdf8" />}
                  right={
                    <button
                      type="button"
                      onClick={() => controller.setWristLed(!snapshot.arm.wristLedOn)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 4,
                        padding: '2px 6px',
                        borderRadius: 4,
                        fontSize: 10,
                        border: snapshot.arm.wristLedOn
                          ? '1px solid rgba(250, 204, 21, 0.7)'
                          : '1px solid var(--border-subtle)',
                        background: snapshot.arm.wristLedOn
                          ? 'rgba(250, 204, 21, 0.2)'
                          : 'rgba(15,23,42,0.7)',
                        color: snapshot.arm.wristLedOn ? '#fef08a' : 'var(--text-secondary)',
                      }}
                    >
                      <Flashlight size={10} />
                      LED
                    </button>
                  }
                >
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
                    {WEATHER_LABELS.map((w) => {
                      const active = snapshot.weather.preset === w.id;
                      return (
                        <button
                          key={w.id}
                          type="button"
                          onClick={() => controller.setWeatherPreset(w.id)}
                          style={{
                            padding: '5px 7px',
                            borderRadius: 5,
                            fontSize: 11,
                            fontWeight: 600,
                            border: active
                              ? '1px solid rgba(56, 189, 248, 0.8)'
                              : '1px solid var(--border-subtle)',
                            background: active
                              ? 'rgba(56, 189, 248, 0.2)'
                              : 'rgba(15, 23, 42, 0.75)',
                            color: active ? '#e0f2fe' : 'var(--text-secondary)',
                          }}
                        >
                          {w.label}
                        </button>
                      );
                    })}
                  </div>

                  <MiniSlider
                    label="Sun Elevation"
                    valueText={`${Math.round(snapshot.weather.sunElevationDeg)}°`}
                    min={-2}
                    max={85}
                    step={1}
                    value={snapshot.weather.sunElevationDeg}
                    onChange={(v) => controller.setWeather({ sunElevationDeg: v })}
                  />
                  <MiniSlider
                    label="Sun Azimuth"
                    valueText={`${Math.round(snapshot.weather.sunAzimuthDeg)}°`}
                    min={0}
                    max={360}
                    step={2}
                    value={snapshot.weather.sunAzimuthDeg}
                    onChange={(v) => controller.setWeather({ sunAzimuthDeg: v })}
                  />
                  <MiniSlider
                    label="Wind Speed"
                    valueText={`${snapshot.weather.windSpeedMs.toFixed(1)} m/s`}
                    min={0}
                    max={14}
                    step={0.2}
                    value={snapshot.weather.windSpeedMs}
                    onChange={(v) => controller.setWeather({ windSpeedMs: v })}
                  />
                  <MiniSlider
                    label="Wind Gustiness"
                    valueText={`${Math.round(snapshot.weather.windGustiness * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.weather.windGustiness}
                    onChange={(v) => controller.setWeather({ windGustiness: v })}
                  />
                  <MiniSlider
                    label="Cloud Cover"
                    valueText={`${Math.round(snapshot.weather.cloudCover * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.weather.cloudCover}
                    onChange={(v) => controller.setWeather({ cloudCover: v })}
                  />
                  <MiniSlider
                    label="Rain Intensity"
                    valueText={`${Math.round(snapshot.weather.rainIntensity * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.weather.rainIntensity}
                    onChange={(v) => controller.setWeather({ rainIntensity: v })}
                  />
                  <MiniSlider
                    label="Atmospheric Fog"
                    valueText={snapshot.weather.fogDensity.toFixed(3)}
                    min={0}
                    max={0.06}
                    step={0.002}
                    value={snapshot.weather.fogDensity}
                    onChange={(v) => controller.setWeather({ fogDensity: v })}
                  />
                </SectionCard>

                {/* 2. GPU Photorealism Post-FX Pipeline */}
                <SectionCard
                  title="GPU Photorealism Post-FX"
                  icon={<Sliders size={12} color="#a78bfa" />}
                  right={
                    <button
                      type="button"
                      data-testid="toggle-postfx"
                      onClick={() =>
                        controller.setPostFX({ enabled: !snapshot.postFx.enabled })
                      }
                      style={{
                        padding: '2px 7px',
                        borderRadius: 4,
                        fontSize: 10,
                        fontWeight: 700,
                        border: snapshot.postFx.enabled
                          ? '1px solid rgba(16,185,129,0.75)'
                          : '1px solid var(--border-subtle)',
                        background: snapshot.postFx.enabled
                          ? 'rgba(16,185,129,0.22)'
                          : 'rgba(15,23,42,0.75)',
                        color: snapshot.postFx.enabled ? '#6ee7b7' : 'var(--text-muted)',
                      }}
                    >
                      {snapshot.postFx.enabled ? 'ON' : 'OFF'}
                    </button>
                  }
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                    <span style={{ fontSize: 10.5, color: 'var(--text-secondary)' }}>Tone Mapping</span>
                    <div style={{ display: 'flex', gap: 4 }}>
                      {(['agx', 'aces'] as ToneMappingMode[]).map((tm) => {
                        const active = snapshot.postFx.toneMapping === tm;
                        return (
                          <button
                            key={tm}
                            type="button"
                            data-testid={`tonemap-${tm}`}
                            onClick={() => controller.setPostFX({ toneMapping: tm })}
                            style={{
                              padding: '2px 8px',
                              borderRadius: 4,
                              fontSize: 10,
                              fontWeight: 700,
                              textTransform: 'uppercase',
                              border: active
                                ? '1px solid rgba(56,189,248,0.8)'
                                : '1px solid var(--border-subtle)',
                              background: active
                                ? 'rgba(56,189,248,0.22)'
                                : 'rgba(15,23,42,0.75)',
                              color: active ? '#e0f2fe' : 'var(--text-secondary)',
                            }}
                          >
                            {tm}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <MiniSlider
                    label="Exposure"
                    valueText={`${snapshot.postFx.exposure.toFixed(2)}×`}
                    min={0.65}
                    max={1.85}
                    step={0.02}
                    value={snapshot.postFx.exposure}
                    onChange={(v) => controller.setPostFX({ exposure: v })}
                  />
                  <MiniSlider
                    label="GTAO Contact AO"
                    valueText={`${Math.round(snapshot.postFx.aoStrength * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.postFx.aoStrength}
                    onChange={(v) => controller.setPostFX({ aoStrength: v })}
                  />
                  <MiniSlider
                    label="Sunlit HDR Bloom"
                    valueText={`${Math.round(snapshot.postFx.bloomStrength * 100)}%`}
                    min={0}
                    max={0.6}
                    step={0.02}
                    value={snapshot.postFx.bloomStrength}
                    onChange={(v) => controller.setPostFX({ bloomStrength: v })}
                  />
                  <MiniSlider
                    label="FidelityFX CAS Sharpness"
                    valueText={`${Math.round(snapshot.postFx.casSharpness * 100)}%`}
                    min={0}
                    max={1}
                    step={0.02}
                    value={snapshot.postFx.casSharpness}
                    onChange={(v) => controller.setPostFX({ casSharpness: v })}
                  />
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                    <span style={{ fontSize: 10.5, color: 'var(--text-secondary)' }}>
                      Viewport Orchard Bokeh DoF
                    </span>
                    <button
                      type="button"
                      data-testid="toggle-viewport-dof"
                      onClick={() =>
                        controller.setPostFX({ viewportDof: !snapshot.postFx.viewportDof })
                      }
                      style={{
                        padding: '2px 7px',
                        borderRadius: 4,
                        fontSize: 10,
                        fontWeight: 700,
                        border: snapshot.postFx.viewportDof
                          ? '1px solid rgba(56,189,248,0.75)'
                          : '1px solid var(--border-subtle)',
                        background: snapshot.postFx.viewportDof
                          ? 'rgba(56,189,248,0.2)'
                          : 'rgba(15,23,42,0.75)',
                        color: snapshot.postFx.viewportDof ? '#bae6fd' : 'var(--text-muted)',
                      }}
                    >
                      {snapshot.postFx.viewportDof ? 'ON' : 'OFF'}
                    </button>
                  </div>
                  {snapshot.postFx.viewportDof && (
                    <MiniSlider
                      label="Viewport Bokeh Strength"
                      valueText={`${Math.round(snapshot.postFx.viewportDofStrength * 100)}%`}
                      min={0}
                      max={1}
                      step={0.05}
                      value={snapshot.postFx.viewportDofStrength}
                      onChange={(v) => controller.setPostFX({ viewportDofStrength: v })}
                    />
                  )}
                </SectionCard>

                {/* 3. AI Sim-to-Real Neural Filter Stage (Local RTX 3070 / External GPU) */}
                <SectionCard
                  title="AI Neural Sim-to-Real Filter"
                  icon={<Sparkles size={12} color="#38bdf8" />}
                  right={
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                      <button
                        type="button"
                        title="Check GPU /health"
                        onClick={() => void getSharedNeuralFilter().checkHealth()}
                        style={{
                          padding: '2px 4px',
                          borderRadius: 4,
                          border: '1px solid var(--border-subtle)',
                          background: 'rgba(15,23,42,0.75)',
                          color: 'var(--text-secondary)',
                          display: 'flex',
                        }}
                      >
                        <RefreshCw size={10} />
                      </button>
                      <button
                        type="button"
                        data-testid="toggle-neural-filter"
                        onClick={() =>
                          getSharedNeuralFilter().setConfig({
                            enabled: !neuralState.config.enabled,
                          })
                        }
                        style={{
                          padding: '2px 7px',
                          borderRadius: 4,
                          fontSize: 10,
                          fontWeight: 700,
                          border: neuralState.config.enabled
                            ? '1px solid rgba(56,189,248,0.8)'
                            : '1px solid var(--border-subtle)',
                          background: neuralState.config.enabled
                            ? 'rgba(56,189,248,0.22)'
                            : 'rgba(15,23,42,0.75)',
                          color: neuralState.config.enabled ? '#e0f2fe' : 'var(--text-muted)',
                        }}
                      >
                        {neuralState.config.enabled ? 'ENABLED' : 'OFF'}
                      </button>
                    </div>
                  }
                >
                  {/* Live GPU /health Badge */}
                  <div
                    data-testid="env-neural-health-badge"
                    className="mono"
                    style={{
                      padding: '4px 7px',
                      borderRadius: 5,
                      fontSize: 9.5,
                      fontWeight: 700,
                      border: neuralState.health.online
                        ? '1px solid rgba(16,185,129,0.6)'
                        : '1px solid rgba(245,158,11,0.4)',
                      background: neuralState.health.online
                        ? 'rgba(16,185,129,0.14)'
                        : 'rgba(245,158,11,0.1)',
                      color: neuralState.health.online ? '#a7f3d0' : '#fde68a',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                    title={
                      neuralState.health.online
                        ? `${neuralState.health.gpu ?? 'GPU'} · ${neuralState.health.model ?? ''}`
                        : 'Offline — run ./neural-server/run.sh'
                    }
                  >
                    {neuralState.health.online
                      ? `● ${neuralState.health.gpu ?? 'GPU'}${
                          neuralState.health.vramTotalMb
                            ? ` ${(neuralState.health.vramTotalMb / 1024).toFixed(0)}GB`
                            : ''
                        } · ${neuralState.health.ready ? 'ONLINE' : 'LOADING…'}`
                      : '○ Offline — run ./neural-server/run.sh'}
                  </div>

                  <select
                    value={neuralState.config.backend}
                    onChange={(e) =>
                      getSharedNeuralFilter().switchBackend(
                        e.target.value as NeuralFilterBackend,
                      )
                    }
                    style={{ width: '100%', fontSize: 11 }}
                  >
                    {(Object.keys(NEURAL_BACKEND_PRESETS) as NeuralFilterBackend[]).map(
                      (bk) => (
                        <option key={bk} value={bk}>
                          {NEURAL_BACKEND_PRESETS[bk].label}
                        </option>
                      ),
                    )}
                  </select>
                  <input
                    type="text"
                    value={neuralState.config.endpointUrl}
                    placeholder="http://127.0.0.1:8188/api/sim2real"
                    onChange={(e) =>
                      getSharedNeuralFilter().setConfig({ endpointUrl: e.target.value })
                    }
                    style={{ width: '100%', fontSize: 10.5 }}
                  />

                  {/* Fast / Quality Mode + Seed Lock */}
                  <div style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
                    {(['fast', 'quality'] as NeuralFilterMode[]).map((m) => {
                      const active = neuralState.config.mode === m;
                      return (
                        <button
                          key={m}
                          type="button"
                          onClick={() => getSharedNeuralFilter().setConfig({ mode: m })}
                          style={{
                            ...smallActionBtnStyle,
                            flex: 1,
                            borderColor: active
                              ? 'rgba(16,185,129,0.75)'
                              : 'var(--border-subtle)',
                            background: active
                              ? 'rgba(16,185,129,0.2)'
                              : 'rgba(15,23,42,0.75)',
                            color: active ? '#a7f3d0' : 'var(--text-secondary)',
                          }}
                        >
                          {m === 'fast' ? 'Fast (4st)' : 'Quality (7st)'}
                        </button>
                      );
                    })}
                    <input
                      type="number"
                      value={neuralState.config.seed}
                      title="Fixed deterministic seed"
                      onChange={(e) => {
                        const v = parseInt(e.target.value, 10);
                        if (Number.isFinite(v)) {
                          getSharedNeuralFilter().setConfig({ seed: v });
                        }
                      }}
                      style={{ width: 54, fontSize: 10.5, padding: '3px 5px' }}
                    />
                    <button
                      type="button"
                      title={neuralState.config.lockSeed ? 'Seed locked' : 'Random seed'}
                      onClick={() =>
                        getSharedNeuralFilter().setConfig({
                          lockSeed: !neuralState.config.lockSeed,
                        })
                      }
                      style={{
                        ...smallActionBtnStyle,
                        padding: '4px 6px',
                        color: neuralState.config.lockSeed ? '#7dd3fc' : 'var(--text-muted)',
                      }}
                    >
                      {neuralState.config.lockSeed ? <Lock size={11} /> : <Unlock size={11} />}
                    </button>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                    <MiniSlider
                      label="Denoise"
                      valueText={neuralState.config.strength.toFixed(2)}
                      min={0.1}
                      max={0.85}
                      step={0.02}
                      value={neuralState.config.strength}
                      onChange={(v) =>
                        getSharedNeuralFilter().setConfig({ strength: v })
                      }
                    />
                    <MiniSlider
                      label="Depth CN"
                      valueText={neuralState.config.controlnetWeight.toFixed(2)}
                      min={0.3}
                      max={1.2}
                      step={0.05}
                      value={neuralState.config.controlnetWeight}
                      onChange={(v) =>
                        getSharedNeuralFilter().setConfig({ controlnetWeight: v })
                      }
                    />
                  </div>
                  <div style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
                    <button
                      type="button"
                      onClick={() =>
                        getSharedNeuralFilter().setConfig({
                          sendDepth: !neuralState.config.sendDepth,
                        })
                      }
                      style={{
                        ...smallActionBtnStyle,
                        flex: 1,
                        borderColor: neuralState.config.sendDepth
                          ? 'rgba(56,189,248,0.6)'
                          : 'var(--border-subtle)',
                        color: neuralState.config.sendDepth ? '#bae6fd' : 'var(--text-muted)',
                      }}
                    >
                      Depth PNG: {neuralState.config.sendDepth ? 'ON' : 'OFF'}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        getSharedNeuralFilter().setConfig({
                          applyToLLM: !neuralState.config.applyToLLM,
                        })
                      }
                      style={{
                        ...smallActionBtnStyle,
                        flex: 1,
                        borderColor: neuralState.config.applyToLLM
                          ? 'rgba(16,185,129,0.6)'
                          : 'var(--border-subtle)',
                        color: neuralState.config.applyToLLM ? '#a7f3d0' : 'var(--text-muted)',
                      }}
                    >
                      Filter VLM: {neuralState.config.applyToLLM ? 'ON' : 'OFF'}
                    </button>
                  </div>
                  <button
                    type="button"
                    data-testid="btn-test-neural-wrist"
                    disabled={neuralState.busy}
                    onClick={() => void testNeuralOnWrist()}
                    style={{
                      ...smallActionBtnStyle,
                      borderColor: 'rgba(56,189,248,0.55)',
                      background: 'rgba(56,189,248,0.16)',
                      color: '#e0f2fe',
                    }}
                  >
                    {neuralState.busy
                      ? 'Synthesizing on GPU…'
                      : 'Test Neural Filter on Wrist Cam'}
                  </button>
                  {neuralState.lastError && (
                    <div style={{ fontSize: 10, color: '#fda4af', lineHeight: 1.35 }}>
                      {neuralState.lastError}
                    </div>
                  )}
                  {neuralState.lastResult?.enhancedDataUrl && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
                        <img
                          src={neuralState.lastResult.rawDataUrl}
                          alt="Raw Wrist"
                          style={{ width: '100%', borderRadius: 4, display: 'block' }}
                        />
                        <img
                          src={neuralState.lastResult.enhancedDataUrl}
                          alt="Neural Enhanced Wrist"
                          style={{ width: '100%', borderRadius: 4, display: 'block' }}
                        />
                      </div>
                      <div className="mono" style={{ fontSize: 9.5, color: '#6ee7b7', textAlign: 'right' }}>
                        {neuralState.lastResult.serverLatencyMs ?? neuralState.lastResult.latencyMs}ms
                        {neuralState.lastResult.steps ? ` · ${neuralState.lastResult.steps} steps` : ''}
                        {neuralState.lastResult.gpu ? ` · ${neuralState.lastResult.gpu}` : ''}
                      </div>
                    </div>
                  )}
                </SectionCard>

                {/* 4. Plantation & Berry Grape-Cluster Density Controls */}
                <SectionCard
                  title="Plantation & Berry Clusters"
                  icon={<Leaf size={12} color="#10b981" />}
                  right={
                    <span className="mono" style={{ fontSize: 9.5, color: '#6ee7b7' }}>
                      {snapshot.plantStats
                        ? `${snapshot.plantStats.caneCount}c · ${snapshot.plantStats.interactiveBerryCount}+${snapshot.plantStats.visualBerryCount}b`
                        : `${snapshot.berries.length} berries`}
                    </span>
                  }
                >
                  {/* 4 One-Click Plantation Density Presets */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 4 }}>
                    {(['sparse', 'standard', 'lush', 'jungle'] as PlantationPreset[]).map(
                      (presetId) => {
                        const spec = PLANTATION_PRESETS[presetId];
                        const active = snapshot.plantConfig.plantationPreset === presetId;
                        return (
                          <button
                            key={presetId}
                            type="button"
                            data-testid={`plantation-preset-${presetId}`}
                            title={spec.description}
                            onClick={() => controller.setPlantationPreset(presetId)}
                            style={{
                              padding: '5px 4px',
                              borderRadius: 5,
                              fontSize: 10.5,
                              fontWeight: 700,
                              border: active
                                ? '1px solid rgba(16, 185, 129, 0.85)'
                                : '1px solid var(--border-subtle)',
                              background: active
                                ? 'rgba(16, 185, 129, 0.24)'
                                : 'rgba(15, 23, 42, 0.78)',
                              color: active ? '#a7f3d0' : 'var(--text-secondary)',
                            }}
                          >
                            {spec.label}
                          </button>
                        );
                      },
                    )}
                  </div>

                  {/* All 5 Plantation & Cluster Sliders */}
                  <MiniSlider
                    label="Plantation Density"
                    valueText={`${(snapshot.plantConfig.plantationDensity ?? 1.45).toFixed(2)}×`}
                    min={0.5}
                    max={2.5}
                    step={0.05}
                    value={snapshot.plantConfig.plantationDensity ?? 1.45}
                    onChange={(v) => controller.setPlantConfig({ plantationDensity: v })}
                  />
                  <MiniSlider
                    label="Canopy Foliage"
                    valueText={`${Math.round((snapshot.plantConfig.foliageDensity ?? snapshot.plantConfig.leafDensity) * 100)}%`}
                    min={0.5}
                    max={2.2}
                    step={0.05}
                    value={snapshot.plantConfig.foliageDensity ?? snapshot.plantConfig.leafDensity}
                    onChange={(v) =>
                      controller.setPlantConfig({ foliageDensity: v, leafDensity: v })
                    }
                  />
                  <MiniSlider
                    label="Berry Abundance"
                    valueText={`${(snapshot.plantConfig.clusterAbundance ?? 1.65).toFixed(2)}×`}
                    min={0.5}
                    max={2.5}
                    step={0.05}
                    value={snapshot.plantConfig.clusterAbundance ?? 1.65}
                    onChange={(v) => controller.setPlantConfig({ clusterAbundance: v })}
                  />
                  <MiniSlider
                    label="Grape Tightness"
                    valueText={`${Math.round((snapshot.plantConfig.clusterTightness ?? 0.82) * 100)}%`}
                    min={0.15}
                    max={1.0}
                    step={0.03}
                    value={snapshot.plantConfig.clusterTightness ?? 0.82}
                    onChange={(v) => controller.setPlantConfig({ clusterTightness: v })}
                  />
                  <MiniSlider
                    label="Ripe Crimson Ratio"
                    valueText={`${Math.round((snapshot.plantConfig.ripeRatio ?? 0.55) * 100)}%`}
                    min={0.2}
                    max={0.9}
                    step={0.05}
                    value={snapshot.plantConfig.ripeRatio ?? 0.55}
                    onChange={(v) => controller.setPlantConfig({ ripeRatio: v })}
                  />

                  <div
                    style={{
                      borderTop: '1px solid var(--border-subtle)',
                      paddingTop: 6,
                      marginTop: 2,
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 5,
                    }}
                  >
                    <div style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
                      <span style={{ fontSize: 10.5, color: 'var(--text-secondary)' }}>Seed:</span>
                      <input
                        type="number"
                        value={seedInput}
                        onChange={(e) => setSeedInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            const parsed = parseInt(seedInput, 10);
                            if (Number.isFinite(parsed)) controller.regeneratePlants(parsed);
                          }
                        }}
                        style={{ width: 68, fontSize: 11, padding: '3px 6px' }}
                      />
                      <button
                        type="button"
                        onClick={() => {
                          const parsed = parseInt(seedInput, 10);
                          controller.regeneratePlants(Number.isFinite(parsed) ? parsed : undefined);
                        }}
                        style={smallActionBtnStyle}
                      >
                        Apply
                      </button>
                      <button
                        type="button"
                        data-testid="btn-regenerate-seed"
                        onClick={() => controller.regeneratePlants()}
                        style={{
                          ...smallActionBtnStyle,
                          display: 'flex',
                          alignItems: 'center',
                          gap: 4,
                        }}
                      >
                        <Dices size={11} /> Random
                      </button>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
                      <MiniSlider
                        label="Cane Stiff"
                        valueText={`${snapshot.plantConfig.caneStiffness.toFixed(2)}×`}
                        min={0.25}
                        max={2.0}
                        step={0.05}
                        value={snapshot.plantConfig.caneStiffness}
                        onChange={(v) => controller.setPlantConfig({ caneStiffness: v })}
                      />
                      <MiniSlider
                        label="Cane Damp"
                        valueText={`${snapshot.plantConfig.caneDamping.toFixed(2)}×`}
                        min={0.25}
                        max={2.0}
                        step={0.05}
                        value={snapshot.plantConfig.caneDamping}
                        onChange={(v) => controller.setPlantConfig({ caneDamping: v })}
                      />
                    </div>

                    <div className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)', textAlign: 'right' }}>
                      Live Peak Cane Flex: {(snapshot.caneMaxDeflectionM * 100).toFixed(1)} cm
                    </div>
                  </div>
                </SectionCard>

                {/* 3. Mobile Field Platform Engineering Comparison Card */}
                <SectionCard
                  title="Mobile Platform Comparison"
                  icon={<Wind size={12} color="#f59e0b" />}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                    {(['quadruped', 'rover'] as PlatformMode[]).map((mode) => {
                      const spec = platformSpecs[mode];
                      const active = snapshot.base.mode === mode;
                      return (
                        <div
                          key={mode}
                          onClick={() => controller.setPlatformMode(mode)}
                          style={{
                            padding: 8,
                            borderRadius: 7,
                            cursor: 'pointer',
                            border: active
                              ? '1px solid rgba(16, 185, 129, 0.75)'
                              : '1px solid var(--border-subtle)',
                            background: active
                              ? 'rgba(16, 185, 129, 0.12)'
                              : 'rgba(9, 13, 22, 0.6)',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 4,
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <span style={{ fontWeight: 700, fontSize: 11.5, color: active ? '#a7f3d0' : '#f1f5f9' }}>
                              {spec.name}
                            </span>
                            <span className="mono" style={{ fontSize: 10, color: '#38bdf8' }}>
                              {spec.estimatedCostUsd}
                            </span>
                          </div>
                          <div style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                            {spec.tagline}
                          </div>
                          <div className="mono" style={{ fontSize: 9.5, color: '#cbd5e1' }}>
                            Payload {spec.payloadKg}kg • Mass {spec.massKg}kg •{' '}
                            {spec.footprintM.map((n) => `${Math.round(n * 100)}cm`).join('×')}
                          </div>
                          <div style={{ fontSize: 10, color: '#86efac', lineHeight: 1.35 }}>
                            + {spec.pros[0]}
                          </div>
                          <div style={{ fontSize: 10, color: '#fca5a5', lineHeight: 1.35 }}>
                            − {spec.cons[0]}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </SectionCard>
              </>
            )}
          </div>
        </aside>
      )}
    </>
  );
};

const RailButton: React.FC<{
  testId: string;
  icon: React.ReactNode;
  label: string;
  active?: boolean;
  onClick: () => void;
}> = ({ testId, icon, label, active, onClick }) => (
  <button
    type="button"
    data-testid={testId}
    onClick={onClick}
    style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      gap: 3,
      width: 48,
      padding: '7px 4px',
      borderRadius: 7,
      border: active
        ? '1px solid rgba(16, 185, 129, 0.7)'
        : '1px solid var(--border-subtle)',
      background: active ? 'rgba(16, 185, 129, 0.2)' : 'rgba(15, 23, 42, 0.75)',
      color: active ? '#a7f3d0' : '#e2e8f0',
      fontSize: 9.5,
      fontWeight: 600,
    }}
  >
    {icon}
    <span>{label}</span>
  </button>
);

const TabButton: React.FC<{
  testId: string;
  active: boolean;
  icon: React.ReactNode;
  label: string;
  badge?: string;
  onClick: () => void;
}> = ({ testId, active, icon, label, badge, onClick }) => (
  <button
    type="button"
    data-testid={testId}
    onClick={onClick}
    style={{
      flex: 1,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 4,
      padding: '5px 6px',
      borderRadius: 6,
      fontSize: 11,
      fontWeight: 600,
      border: active
        ? '1px solid rgba(56, 189, 248, 0.7)'
        : '1px solid transparent',
      background: active ? 'rgba(56, 189, 248, 0.18)' : 'transparent',
      color: active ? '#f0f9ff' : 'var(--text-secondary)',
    }}
  >
    {icon}
    <span>{label}</span>
    {badge && (
      <span
        style={{
          fontSize: 8.5,
          padding: '0 4px',
          borderRadius: 99,
          background: '#10b981',
          color: '#022c22',
          fontWeight: 800,
        }}
      >
        {badge}
      </span>
    )}
  </button>
);

const SectionCard: React.FC<{
  title: string;
  icon?: React.ReactNode;
  right?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, icon, right, children }) => (
  <div
    style={{
      padding: 9,
      borderRadius: 8,
      border: '1px solid var(--border-subtle)',
      background: 'rgba(15, 23, 42, 0.56)',
      display: 'flex',
      flexDirection: 'column',
      gap: 7,
    }}
  >
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 700 }}>
        {icon}
        <span>{title}</span>
      </div>
      {right}
    </div>
    {children}
  </div>
);

const MiniSlider: React.FC<{
  label: string;
  valueText: string;
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (val: number) => void;
}> = ({ label, valueText, min, max, step, value, onChange }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10.5 }}>
      <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
      <span className="mono" style={{ color: '#e2e8f0' }}>
        {valueText}
      </span>
    </div>
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(parseFloat(e.target.value))}
    />
  </div>
);

const DriveButton: React.FC<{
  title: string;
  icon: React.ReactNode;
  onDown: () => void;
  onUp: () => void;
}> = ({ title, icon, onDown, onUp }) => (
  <button
    type="button"
    title={title}
    onPointerDown={onDown}
    onPointerUp={onUp}
    onPointerLeave={onUp}
    onPointerCancel={onUp}
    style={{
      height: 30,
      borderRadius: 6,
      border: '1px solid var(--border-subtle)',
      background: 'rgba(30, 41, 59, 0.8)',
      color: '#e2e8f0',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
    }}
  >
    {icon}
  </button>
);

const nudgeBtnStyle: React.CSSProperties = {
  flex: 1,
  padding: '2px 0',
  borderRadius: 4,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(30, 41, 59, 0.85)',
  color: '#e2e8f0',
  fontSize: 11,
  fontWeight: 700,
};

const smallActionBtnStyle: React.CSSProperties = {
  padding: '4px 7px',
  borderRadius: 5,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(30, 41, 59, 0.78)',
  color: '#cbd5e1',
  fontSize: 10.5,
  fontWeight: 600,
};

// ============================================================================
// Physics Focus Lab Floating Control Panel
// ============================================================================

export interface FocusLabPanelProps {
  controller: SimController;
  snapshot: SimSnapshot;
  armDrawerOpen?: boolean;
  onToggleArmDrawer?: () => void;
}

const FOCUS_SCENARIOS: Array<{
  id: FocusScenarioId;
  label: string;
  hint: string;
  accent: string;
}> = [
  {
    id: 'gentle_pick',
    label: 'Gentle Pick & Drop',
    hint: 'Compliant cup · receptacle slip-off · carry',
    accent: '#34d399',
  },
  {
    id: 'side_poke',
    label: 'Cluster Side Poke',
    hint: 'Brush cluster · pendulum pedicel sway',
    accent: '#38bdf8',
  },
  {
    id: 'squish_release',
    label: 'Squish & Release',
    hint: 'Elastic pad dent · smooth rebound',
    accent: '#a78bfa',
  },
  {
    id: 'hard_crush',
    label: 'Hard Crush / Rupture',
    hint: 'Stiff curl · bruise dent & juice splash',
    accent: '#fb7185',
  },
  {
    id: 'unripe_tug',
    label: 'Unripe Cane Tug',
    hint: 'Pull green berry · cane flexes, stays attached',
    accent: '#fbbf24',
  },
];

export const FocusLabPanel: React.FC<FocusLabPanelProps> = ({
  controller,
  snapshot,
  armDrawerOpen = false,
  onToggleArmDrawer,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [closure, setClosure] = useState(0.86);
  const [compliance, setCompliance] = useState(() =>
    Math.max(0.05, Math.min(0.95, snapshot.hand.compliance)),
  );

  useEffect(() => {
    const c = Math.max(0.05, Math.min(0.95, snapshot.hand.compliance));
    setCompliance((prev) => (Math.abs(prev - c) > 0.025 ? c : prev));
  }, [snapshot.hand.compliance]);

  const activeScenario = snapshot.focusScenarioRunning ?? null;

  const fb = snapshot.fingerContactFeedback;
  const fbPads = fb ? fb.forcesN.filter((f) => f > 0.02).length : 0;
  const fbForceSum = fb
    ? fb.forcesN[0] + fb.forcesN[1] + fb.forcesN[2] + fb.forcesN[3]
    : 0;
  const fingersInContact = FINGER_NAMES.filter(
    (f) => snapshot.hand.fingers[f].contactForceN > 0.02,
  ).length;
  let maxBerryPads = 0;
  let peakElastic = 0;
  let peakPlastic = 0;
  let anySquished = Boolean(fb?.anyRuptured);
  for (const b of snapshot.berries) {
    if ((b.contactFingerCount ?? 0) > maxBerryPads) {
      maxBerryPads = b.contactFingerCount ?? 0;
    }
    if ((b.elasticStrain ?? 0) > peakElastic) peakElastic = b.elasticStrain ?? 0;
    if ((b.plasticStrain ?? 0) > peakPlastic) peakPlastic = b.plasticStrain ?? 0;
    if (b.squished) anySquished = true;
  }
  const activePads = Math.max(maxBerryPads, fingersInContact, fbPads);
  const squeezeN = Math.max(
    snapshot.hand.gripSqueezeForceN,
    snapshot.hand.totalContactForceN,
    fbForceSum,
  );

  const applyQuickPreset = (preset: 'open' | 'harvest_cup' | 'curl') => {
    const nextClosure = preset === 'open' ? 0.0 : preset === 'harvest_cup' ? 0.86 : 0.96;
    setClosure(nextClosure);
    controller.setHandPreset(preset, nextClosure, compliance);
  };

  const handleClosureChange = (val: number) => {
    setClosure(val);
    if (val <= 0.04) {
      controller.setHandPreset('open', 0.0, compliance);
    } else {
      const activePreset: GraspPreset =
        snapshot.hand.preset === 'curl' ? 'curl' : 'harvest_cup';
      controller.setHandPreset(activePreset, val, compliance);
    }
  };

  const handleComplianceChange = (val: number) => {
    const clamped = Math.max(0.05, Math.min(0.95, val));
    setCompliance(clamped);
    if (
      snapshot.hand.preset === 'harvest_cup' ||
      snapshot.hand.preset === 'curl' ||
      snapshot.hand.preset === 'pinch'
    ) {
      controller.setHandPreset(snapshot.hand.preset, closure, clamped);
    } else {
      controller.setHandFingers({ compliance: clamped });
    }
  };

  return (
    <aside
      data-testid="focus-lab-panel"
      className="glass-panel-strong"
      style={{
        position: 'absolute',
        left: 10,
        bottom: 10,
        width: collapsed ? 210 : 268,
        zIndex: 22,
        pointerEvents: 'auto',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        borderColor: 'rgba(56, 189, 248, 0.34)',
      }}
    >
      {/* Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
          padding: '7px 9px',
          borderBottom: collapsed ? 'none' : '1px solid var(--border-subtle)',
          background: 'rgba(15, 23, 42, 0.55)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <FlaskConical size={13} color="#38bdf8" />
          <span style={{ fontSize: 11.5, fontWeight: 700, color: '#e0f2fe' }}>
            Physics Focus Lab
          </span>
          {activeScenario && (
            <span
              className="mono"
              style={{
                fontSize: 9,
                padding: '1px 5px',
                borderRadius: 99,
                background: 'rgba(16, 185, 129, 0.24)',
                border: '1px solid rgba(16, 185, 129, 0.65)',
                color: '#a7f3d0',
              }}
            >
              RUN
            </span>
          )}
        </div>
        <button
          type="button"
          data-testid="focus-panel-collapse"
          title={collapsed ? 'Expand Focus Lab panel' : 'Collapse Focus Lab panel'}
          onClick={() => setCollapsed((v) => !v)}
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--text-secondary)',
            padding: 2,
            display: 'flex',
            alignItems: 'center',
          }}
        >
          {collapsed ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>
      </div>

      {!collapsed && (
        <div
          style={{
            padding: 9,
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
            maxHeight: 'calc(100vh - 110px)',
            overflowY: 'auto',
          }}
        >
          {/* 1-Click Reproducible Soft-Body Scenarios */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                fontSize: 10,
                fontWeight: 700,
                color: 'var(--text-muted)',
                textTransform: 'uppercase',
                letterSpacing: '0.05em',
              }}
            >
              <span>Test Scenarios</span>
              {activeScenario && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <span className="mono" style={{ color: '#6ee7b7', textTransform: 'none' }}>
                    {activeScenario}
                  </span>
                  {controller.stopFocusScenario && (
                    <button
                      type="button"
                      data-testid="focus-stop-scenario"
                      onClick={() => controller.stopFocusScenario?.()}
                      style={{
                        padding: '1px 5px',
                        borderRadius: 4,
                        border: '1px solid rgba(244, 63, 94, 0.75)',
                        background: 'rgba(244, 63, 94, 0.22)',
                        color: '#fecdd3',
                        fontSize: 9,
                        fontWeight: 700,
                        textTransform: 'none',
                      }}
                    >
                      Stop
                    </button>
                  )}
                </div>
              )}
            </div>

            {FOCUS_SCENARIOS.map((sc) => {
              const isRunning = activeScenario === sc.id;
              const busyOther = activeScenario !== null && !isRunning;
              return (
                <button
                  key={sc.id}
                  type="button"
                  data-testid={`focus-scenario-${sc.id}`}
                  disabled={activeScenario !== null}
                  onClick={() => void controller.runFocusScenario(sc.id)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 6,
                    padding: '6px 8px',
                    borderRadius: 6,
                    textAlign: 'left',
                    border: isRunning
                      ? `1px solid ${sc.accent}`
                      : '1px solid var(--border-subtle)',
                    background: isRunning
                      ? 'rgba(16, 185, 129, 0.18)'
                      : 'rgba(15, 23, 42, 0.72)',
                    opacity: busyOther ? 0.52 : 1,
                    cursor: activeScenario !== null ? 'wait' : 'pointer',
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 700,
                        color: isRunning ? '#f8fafc' : '#e2e8f0',
                      }}
                    >
                      {sc.label}
                    </span>
                    <span
                      style={{
                        fontSize: 9.5,
                        color: 'var(--text-muted)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {sc.hint}
                    </span>
                  </div>
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      width: 20,
                      height: 20,
                      borderRadius: 5,
                      flexShrink: 0,
                      background: isRunning ? `${sc.accent}33` : 'rgba(30, 41, 59, 0.85)',
                      color: sc.accent,
                    }}
                  >
                    <Play size={10} fill="currentColor" />
                  </span>
                </button>
              );
            })}
          </div>

          {/* Plant Reset + Debug Colliders & Forces Toggle */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 5 }}>
            <button
              type="button"
              data-testid="focus-reset-plant"
              onClick={() => {
                controller.stopFocusScenario?.();
                controller.resetSim();
              }}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 5,
                padding: '6px 7px',
                borderRadius: 6,
                border: '1px solid var(--border-subtle)',
                background: 'rgba(30, 41, 59, 0.78)',
                color: '#e2e8f0',
                fontSize: 10.5,
                fontWeight: 600,
              }}
            >
              <RotateCcw size={11} />
              Reset Plant
            </button>
            <button
              type="button"
              data-testid="focus-toggle-debug"
              onClick={() => controller.setPhysicsDebug(!snapshot.physicsDebug)}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 5,
                padding: '6px 7px',
                borderRadius: 6,
                border: snapshot.physicsDebug
                  ? '1px solid rgba(34, 211, 238, 0.85)'
                  : '1px solid var(--border-subtle)',
                background: snapshot.physicsDebug
                  ? 'rgba(34, 211, 238, 0.22)'
                  : 'rgba(30, 41, 59, 0.78)',
                color: snapshot.physicsDebug ? '#cffafe' : '#cbd5e1',
                fontSize: 10.5,
                fontWeight: 700,
              }}
            >
              <Box size={11} />
              Debug {snapshot.physicsDebug ? 'ON' : 'OFF'}
            </button>
          </div>

          {/* Manual Quick Hand Grasp & Compliance Controls */}
          <div
            style={{
              padding: 8,
              borderRadius: 7,
              background: 'rgba(15, 23, 42, 0.65)',
              border: '1px solid var(--border-subtle)',
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 4,
                  fontSize: 10.5,
                  fontWeight: 700,
                  color: '#e2e8f0',
                }}
              >
                <Hand size={11} color="#38bdf8" />
                Manual Squeeze &amp; Grip
              </span>
              <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                {snapshot.hand.preset}
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.25fr 1fr', gap: 4 }}>
              {(
                [
                  { id: 'open', label: 'Open' },
                  { id: 'harvest_cup', label: 'Harvest Cup' },
                  { id: 'curl', label: 'Curl' },
                ] as Array<{ id: 'open' | 'harvest_cup' | 'curl'; label: string }>
              ).map((p) => {
                const active = snapshot.hand.preset === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    data-testid={`focus-hand-${p.id}`}
                    onClick={() => applyQuickPreset(p.id)}
                    style={{
                      padding: '4px 5px',
                      borderRadius: 5,
                      fontSize: 10,
                      fontWeight: 700,
                      border: active
                        ? '1px solid rgba(56, 189, 248, 0.8)'
                        : '1px solid var(--border-subtle)',
                      background: active
                        ? 'rgba(56, 189, 248, 0.22)'
                        : 'rgba(30, 41, 59, 0.72)',
                      color: active ? '#e0f2fe' : '#cbd5e1',
                    }}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10 }}>
                <span style={{ color: 'var(--text-secondary)' }}>Grip Closure</span>
                <span className="mono" style={{ color: '#e2e8f0' }}>
                  {Math.round(closure * 100)}%
                </span>
              </div>
              <input
                type="range"
                data-testid="focus-closure-slider"
                min={0}
                max={1}
                step={0.02}
                value={closure}
                onChange={(e) => handleClosureChange(parseFloat(e.target.value))}
              />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10 }}>
                <span style={{ color: 'var(--text-secondary)' }}>
                  Compliance ({compliance <= 0.25 ? 'Stiff Crush' : compliance >= 0.7 ? 'Soft TPU' : 'Medium'})
                </span>
                <span className="mono" style={{ color: compliance <= 0.25 ? '#fda4af' : '#a7f3d0' }}>
                  {compliance.toFixed(2)}
                </span>
              </div>
              <input
                type="range"
                data-testid="focus-compliance-slider"
                min={0.05}
                max={0.95}
                step={0.01}
                value={compliance}
                onChange={(e) => handleComplianceChange(parseFloat(e.target.value))}
              />
            </div>
          </div>

          {/* Live Compact Soft-Body Strain & Contact Footer */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 6,
              padding: '5px 7px',
              borderRadius: 6,
              background: anySquished
                ? 'rgba(244, 63, 94, 0.16)'
                : 'rgba(15, 23, 42, 0.55)',
              border: anySquished
                ? '1px solid rgba(244, 63, 94, 0.55)'
                : '1px solid var(--border-subtle)',
              fontSize: 9.5,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Activity size={11} color={anySquished ? '#fb7185' : '#38bdf8'} />
              <span className="mono" style={{ color: '#cbd5e1' }}>
                {activePads}p · {squeezeN.toFixed(2)}N · ε{Math.round(peakElastic * 100)}% · P
                {Math.round(peakPlastic * 100)}%
              </span>
            </div>
            {onToggleArmDrawer && (
              <button
                type="button"
                data-testid="focus-toggle-arm-drawer"
                onClick={onToggleArmDrawer}
                title="Open manual SO-101 arm IK & 8-DOF finger sliders"
                style={{
                  padding: '2px 5px',
                  borderRadius: 4,
                  border: armDrawerOpen
                    ? '1px solid rgba(56, 189, 248, 0.7)'
                    : '1px solid var(--border-subtle)',
                  background: armDrawerOpen
                    ? 'rgba(56, 189, 248, 0.2)'
                    : 'rgba(30, 41, 59, 0.8)',
                  color: armDrawerOpen ? '#e0f2fe' : '#94a3b8',
                  fontSize: 9.5,
                  fontWeight: 600,
                }}
              >
                Arm IK
              </button>
            )}
          </div>
        </div>
      )}
    </aside>
  );
};
