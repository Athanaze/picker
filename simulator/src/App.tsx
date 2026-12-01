import React, { useEffect, useRef, useState } from 'react';
import { SimEngine } from './core/SimEngine';
import { createEnvironmentModule } from './environment';
import { createMobilePlatformModule } from './platform';
import { createRobotAssembly } from './robot';
import { createPlantSystemModule } from './plants';
import { createOpticalCameraRig } from './cameras';
import { HUD } from './ui';
import { DEFAULT_PLANT_PHYSICS_CONFIG, type SimSnapshot } from './types/sim';

export default function App() {
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const [engine, setEngine] = useState<SimEngine | null>(null);
  const [snapshot, setSnapshot] = useState<SimSnapshot | null>(null);
  const [initError, setInitError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const isFocusLaunch =
    typeof window !== 'undefined' &&
    new URLSearchParams(window.location.search).get('mode') === 'focus';

  useEffect(() => {
    const container = viewportRef.current;
    if (!container) return;

    const sim = new SimEngine(container);
    const unsub = sim.subscribe((snap) => setSnapshot(snap));

    let cancelled = false;
    sim
      .init((eng) => {
        const environment = createEnvironmentModule(eng.physics);
        const platform = createMobilePlatformModule(eng.physics, 'quadruped');
        const robot = createRobotAssembly(eng.physics);
        const plants = createPlantSystemModule(eng.physics, DEFAULT_PLANT_PHYSICS_CONFIG);
        const cameras = createOpticalCameraRig();
        return {
          environment,
          platform,
          robot,
          plants,
          cameras,
        };
      })
      .then(() => {
        if (!cancelled) {
          setEngine(sim);
          setReady(true);
        }
      })
      .catch((err) => {
        console.error('[App] Failed to initialize SimEngine:', err);
        if (!cancelled) {
          setInitError(err instanceof Error ? err.message : String(err));
        }
      });

    return () => {
      cancelled = true;
      unsub();
      setEngine(null);
      setReady(false);
      sim.dispose();
    };
  }, []);

  return (
    <div className="sim-app-root">
      <div ref={viewportRef} className="sim-viewport" />

      {!ready && !initError && (
        <div className="sim-loading-overlay">
          <div className="sim-spinner" />
          <div style={{ fontWeight: 600, fontSize: 15, letterSpacing: '0.02em' }}>
            {isFocusLaunch
              ? 'Initializing RubusBot Physics Focus Lab…'
              : 'Initializing RubusBot Physics & Photorealistic Scene…'}
          </div>
          <div style={{ color: 'var(--text-secondary)', fontSize: 12 }}>
            {isFocusLaunch
              ? 'Loading Rapier3D WASM, SO-101 + Amazing Hand CAD & single soft-body raspberry plant'
              : 'Loading Rapier3D WASM, SO-101 + Amazing Hand CAD, flexing canes & optical cameras'}
          </div>
        </div>
      )}

      {initError && (
        <div className="sim-loading-overlay" style={{ pointerEvents: 'auto' }}>
          <div
            className="glass-panel-strong"
            style={{ padding: 20, maxWidth: 520, borderColor: 'rgba(244,63,94,0.5)' }}
          >
            <div style={{ color: '#fb7185', fontWeight: 700, marginBottom: 8 }}>
              Simulator Initialization Error
            </div>
            <div
              className="mono"
              style={{ fontSize: 12, color: '#e2e8f0', whiteSpace: 'pre-wrap' }}
            >
              {initError}
            </div>
          </div>
        </div>
      )}

      {ready && engine && snapshot && <HUD controller={engine} snapshot={snapshot} />}
    </div>
  );
}
