import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  Bot,
  Brain,
  Camera,
  CheckCircle2,
  ChevronRight,
  Clock,
  FastForward,
  FileJson,
  Film,
  Pause,
  Play,
  RefreshCw,
  SkipBack,
  SkipForward,
  Sparkles,
  Upload,
  X,
  AlertTriangle,
} from 'lucide-react';
import {
  OPTICAL_CAMERA_IDS,
  type OpticalCameraId,
  type SimController,
  type SimSnapshot,
} from '../types/sim';
import type {
  RecordedTrace,
  TraceIndexEntry,
  TraceToolEvent,
} from '../types/trace';

export interface TracePlayerProps {
  controller: SimController;
  snapshot: SimSnapshot;
  traces: TraceIndexEntry[];
  loadingIndex: boolean;
  indexError: string | null;
  onRefreshIndex: () => Promise<void>;
}

type EventCategory =
  | 'observe'
  | 'think'
  | 'move'
  | 'grasp'
  | 'detach'
  | 'drop'
  | 'walk'
  | 'optics';

const CATEGORY_STYLE: Record<
  EventCategory,
  { label: string; color: string; bg: string; border: string }
> = {
  observe: {
    label: 'OBSERVE',
    color: '#38bdf8',
    bg: 'rgba(56, 189, 248, 0.18)',
    border: 'rgba(56, 189, 248, 0.45)',
  },
  think: {
    label: 'THINK',
    color: '#c084fc',
    bg: 'rgba(192, 132, 252, 0.18)',
    border: 'rgba(192, 132, 252, 0.45)',
  },
  move: {
    label: 'MOVE',
    color: '#22d3ee',
    bg: 'rgba(34, 211, 238, 0.18)',
    border: 'rgba(34, 211, 238, 0.45)',
  },
  grasp: {
    label: 'GRASP',
    color: '#f59e0b',
    bg: 'rgba(245, 158, 11, 0.18)',
    border: 'rgba(245, 158, 11, 0.45)',
  },
  detach: {
    label: 'DETACH',
    color: '#fb7185',
    bg: 'rgba(251, 113, 133, 0.2)',
    border: 'rgba(251, 113, 133, 0.5)',
  },
  drop: {
    label: 'DROP',
    color: '#34d399',
    bg: 'rgba(16, 185, 129, 0.2)',
    border: 'rgba(16, 185, 129, 0.5)',
  },
  walk: {
    label: 'WALK',
    color: '#818cf8',
    bg: 'rgba(129, 140, 248, 0.2)',
    border: 'rgba(129, 140, 248, 0.5)',
  },
  optics: {
    label: 'OPTICS',
    color: '#facc15',
    bg: 'rgba(250, 204, 21, 0.16)',
    border: 'rgba(250, 204, 21, 0.42)',
  },
};

const REPLAY_SPEEDS = [1, 2, 4, 8, 16] as const;

function classifyEvent(ev: TraceToolEvent): EventCategory {
  const tool = ev.tool.toLowerCase();
  const text = `${ev.thought ?? ''} ${ev.intent ?? ''}`.toLowerCase();

  if (tool === 'observe' || tool === 'capture_cameras') return 'observe';
  if (tool === 'record_thought') return 'think';
  if (tool === 'move_base') return 'walk';
  if (tool === 'set_camera_optics' || tool === 'set_wrist_led') return 'optics';
  if (tool === 'set_hand_grasp' || tool === 'hand_grasp_preset' || tool === 'set_hand_fingers') {
    const preset = String(ev.args.preset ?? '').toLowerCase();
    if (preset === 'open' || text.includes('drop') || text.includes('release')) {
      return 'drop';
    }
    return 'grasp';
  }
  if (
    tool === 'move_arm_camera_delta' ||
    tool === 'move_arm_delta' ||
    tool === 'move_arm_ik' ||
    tool === 'set_arm_joints'
  ) {
    if (text.includes('detach') || text.includes('pull')) return 'detach';
    return 'move';
  }
  return 'move';
}

function formatClockMs(ms: number, withTenths = true): string {
  const clamped = Math.max(0, ms);
  const totalSec = clamped / 1000;
  const mins = Math.floor(totalSec / 60);
  const secs = Math.floor(totalSec % 60);
  const tenths = Math.floor((clamped % 1000) / 100);
  const mm = String(mins).padStart(2, '0');
  const ss = String(secs).padStart(2, '0');
  return withTenths ? `${mm}:${ss}.${tenths}` : `${mm}:${ss}`;
}

function formatDurationSec(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatCompactArgs(args: Record<string, unknown>): string {
  const entries = Object.entries(args);
  if (entries.length === 0) return '';
  return entries
    .map(([k, v]) => {
      if (typeof v === 'number') return `${k}:${Math.round(v * 1000) / 1000}`;
      if (typeof v === 'string') return `${k}:"${v.length > 22 ? v.slice(0, 22) + '…' : v}"`;
      if (Array.isArray(v)) return `${k}:[${v.join(',')}]`;
      return `${k}:${String(v)}`;
    })
    .join(', ');
}

function isValidRecordedTrace(raw: unknown): raw is RecordedTrace {
  if (!raw || typeof raw !== 'object') return false;
  const obj = raw as Record<string, unknown>;
  return (
    obj.version === 1 &&
    typeof obj.meta === 'object' &&
    obj.meta !== null &&
    Array.isArray(obj.events) &&
    Array.isArray(obj.keyframes)
  );
}

export const TracePlayer: React.FC<TracePlayerProps> = ({
  controller,
  snapshot,
  traces,
  loadingIndex,
  indexError,
  onRefreshIndex,
}) => {
  const [drawerOpen, setDrawerOpen] = useState(true);
  const [subView, setSubView] = useState<'gallery' | 'timeline'>(() =>
    snapshot.replay.active ? 'timeline' : 'gallery',
  );
  const [loadingTraceId, setLoadingTraceId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [expandedSeq, setExpandedSeq] = useState<number | null>(null);
  const [lightboxImg, setLightboxImg] = useState<{
    cameraId: string;
    url: string;
    stepSeq: number;
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const scrubberRef = useRef<HTMLDivElement | null>(null);
  const draggingScrubberRef = useRef(false);
  const eventRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const replay = snapshot.replay;
  const loadedTrace = controller.getLoadedTrace();

  // Keep subView synchronized when a trace enters replay programmatically
  useEffect(() => {
    if (replay.active && loadedTrace) {
      setSubView('timeline');
    }
  }, [replay.active, loadedTrace]);

  const loadTraceFromEntry = useCallback(
    async (entry: TraceIndexEntry) => {
      setLoadingTraceId(entry.id);
      setLoadError(null);
      try {
        const url = entry.traceUrl || `/traces/${entry.id}/trace.json`;
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status} loading ${url}`);
        }
        const json: unknown = await res.json();
        if (!isValidRecordedTrace(json)) {
          throw new Error('Invalid trace.json schema (expected RecordedTrace v1).');
        }
        controller.enterReplayMode(json);
        setSubView('timeline');
        setDrawerOpen(true);
      } catch (err) {
        setLoadError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoadingTraceId(null);
      }
    },
    [controller],
  );

  const loadTraceFromFile = useCallback(
    async (file: File) => {
      setLoadError(null);
      try {
        const text = await file.text();
        const json: unknown = JSON.parse(text);
        if (!isValidRecordedTrace(json)) {
          throw new Error('Selected file is not a valid RecordedTrace v1 JSON.');
        }
        controller.enterReplayMode(json);
        setSubView('timeline');
        setDrawerOpen(true);
      } catch (err) {
        setLoadError(err instanceof Error ? err.message : String(err));
      }
    },
    [controller],
  );

  const events = loadedTrace?.events ?? [];

  // Locate active event & most recent captured optical camera images up to playheadMs
  const activeEvent = useMemo(() => {
    if (!loadedTrace || events.length === 0) return null;
    if (replay.activeEventSeq !== null) {
      const exact = events.find((e) => e.seq === replay.activeEventSeq);
      if (exact) return exact;
    }
    let last: TraceToolEvent | null = null;
    for (const ev of events) {
      if (ev.tStartMs <= replay.playheadMs + 15) {
        last = ev;
      } else {
        break;
      }
    }
    return last ?? events[0];
  }, [loadedTrace, events, replay.activeEventSeq, replay.playheadMs]);

  const activeImages = useMemo(() => {
    if (!loadedTrace || events.length === 0) return null;
    const merged: Partial<Record<OpticalCameraId, { url: string; seq: number }>> = {};
    for (const ev of events) {
      if (ev.tStartMs > replay.playheadMs + 50 && Object.keys(merged).length > 0) {
        break;
      }
      if (ev.images) {
        for (const camId of OPTICAL_CAMERA_IDS) {
          const u = ev.images[camId];
          if (u) {
            merged[camId] = { url: u, seq: ev.seq };
          }
        }
      }
    }
    return Object.keys(merged).length > 0 ? merged : null;
  }, [loadedTrace, events, replay.playheadMs]);

  // Smoothly keep the active timeline event scrolled into view during playback
  useEffect(() => {
    if (!replay.active || !activeEvent || subView !== 'timeline') return;
    const node = eventRefs.current[activeEvent.seq];
    if (node) {
      node.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [replay.active, activeEvent?.seq, subView]);

  const jumpPrevEvent = useCallback(() => {
    if (events.length === 0) return;
    const currentMs = replay.playheadMs;
    for (let i = events.length - 1; i >= 0; i--) {
      if (events[i].tStartMs < currentMs - 120) {
        controller.seekReplay(events[i].tStartMs);
        return;
      }
    }
    controller.seekReplay(0);
  }, [controller, events, replay.playheadMs]);

  const jumpNextEvent = useCallback(() => {
    if (events.length === 0) return;
    const currentMs = replay.playheadMs;
    for (let i = 0; i < events.length; i++) {
      if (events[i].tStartMs > currentMs + 80) {
        controller.seekReplay(events[i].tStartMs);
        return;
      }
    }
    controller.seekReplay(replay.totalDurationMs);
  }, [controller, events, replay.playheadMs, replay.totalDurationMs]);

  // Keyboard shortcuts during Replay Mode: Space (play/pause), Left/Right arrows (prev/next event)
  useEffect(() => {
    if (!replay.active) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target;
      if (
        target instanceof HTMLElement &&
        (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT')
      ) {
        return;
      }
      if (e.code === 'Space') {
        e.preventDefault();
        controller.setReplayPlaying(!replay.playing);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        jumpPrevEvent();
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        jumpNextEvent();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [controller, replay.active, replay.playing, jumpPrevEvent, jumpNextEvent]);

  const seekFromClientX = useCallback(
    (clientX: number) => {
      const el = scrubberRef.current;
      if (!el || replay.totalDurationMs <= 0) return;
      const rect = el.getBoundingClientRect();
      if (rect.width <= 0) return;
      const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      controller.seekReplay(frac * replay.totalDurationMs);
    },
    [controller, replay.totalDurationMs],
  );

  const progressPct =
    replay.totalDurationMs > 0
      ? Math.max(0, Math.min(100, (replay.playheadMs / replay.totalDurationMs) * 100))
      : 0;

  return (
    <>
      {/* Collapsed Right Rail for Replay Studio */}
      {!drawerOpen && (
        <div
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
            pointerEvents: 'auto',
          }}
        >
          <button
            type="button"
            data-testid="replay-open-drawer"
            onClick={() => setDrawerOpen(true)}
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 3,
              width: 50,
              padding: '7px 4px',
              borderRadius: 7,
              border: '1px solid rgba(56, 189, 248, 0.55)',
              background: 'rgba(56, 189, 248, 0.18)',
              color: '#e0f2fe',
              fontSize: 9.5,
              fontWeight: 700,
            }}
          >
            <Film size={14} />
            <span>Trace</span>
          </button>
        </div>
      )}

      {/* Right Trace Gallery & Synchronized LLM Vision / MCP Timeline Drawer */}
      {drawerOpen && (
        <aside
          data-testid="trace-player-drawer"
          className="glass-panel-strong"
          style={{
            position: 'absolute',
            top: 60,
            right: 10,
            bottom: 10,
            width: 348,
            zIndex: 20,
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
            pointerEvents: 'auto',
            borderColor: 'rgba(56, 189, 248, 0.28)',
          }}
        >
          {/* Drawer Header */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 6,
              padding: '8px 10px',
              borderBottom: '1px solid var(--border-subtle)',
              flexShrink: 0,
            }}
          >
            {subView === 'timeline' && loadedTrace ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                <button
                  type="button"
                  data-testid="replay-back-gallery"
                  onClick={() => setSubView('gallery')}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 3,
                    padding: '3px 6px',
                    borderRadius: 5,
                    border: '1px solid var(--border-subtle)',
                    background: 'rgba(15, 23, 42, 0.8)',
                    color: '#cbd5e1',
                    fontSize: 10.5,
                    fontWeight: 600,
                    flexShrink: 0,
                  }}
                >
                  <ArrowLeft size={11} />
                  Traces
                </button>
                <span
                  style={{
                    fontWeight: 700,
                    fontSize: 11.5,
                    color: '#f1f5f9',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  title={loadedTrace.meta.title}
                >
                  {loadedTrace.meta.title}
                </span>
              </div>
            ) : (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Film size={14} color="#38bdf8" />
                <span style={{ fontWeight: 700, fontSize: 12 }}>
                  Recorded Traces ({traces.length})
                </span>
              </div>
            )}

            <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
              {subView === 'gallery' && (
                <button
                  type="button"
                  data-testid="replay-refresh-traces"
                  title="Refresh /traces/index.json"
                  onClick={() => void onRefreshIndex()}
                  style={headerIconBtnStyle}
                >
                  <RefreshCw size={12} />
                </button>
              )}
              <button
                type="button"
                title="Collapse replay inspector"
                onClick={() => setDrawerOpen(false)}
                style={headerIconBtnStyle}
              >
                <ChevronRight size={14} />
              </button>
            </div>
          </div>

          {/* VIEW A: TRACE GALLERY + LOCAL FILE DROP */}
          {subView === 'gallery' && (
            <div
              data-testid="replay-gallery"
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                const f = e.dataTransfer.files?.[0];
                if (f) void loadTraceFromFile(f);
              }}
              style={{
                flex: 1,
                minHeight: 0,
                overflowY: 'auto',
                padding: 10,
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
              }}
            >
              {/* Drag & Drop / Local JSON Loader */}
              <div
                style={{
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: dragOver
                    ? '1.5px dashed #38bdf8'
                    : '1px dashed rgba(148, 163, 184, 0.28)',
                  background: dragOver
                    ? 'rgba(56, 189, 248, 0.14)'
                    : 'rgba(15, 23, 42, 0.55)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                  <FileJson size={15} color="#38bdf8" style={{ flexShrink: 0 }} />
                  <div style={{ fontSize: 10.5, color: 'var(--text-secondary)', lineHeight: 1.3 }}>
                    Drop any <span className="mono">trace.json</span> here or load from disk
                  </div>
                </div>
                <button
                  type="button"
                  data-testid="replay-upload-json"
                  onClick={() => fileInputRef.current?.click()}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '4px 8px',
                    borderRadius: 5,
                    border: '1px solid rgba(56, 189, 248, 0.55)',
                    background: 'rgba(56, 189, 248, 0.18)',
                    color: '#e0f2fe',
                    fontSize: 10.5,
                    fontWeight: 600,
                    flexShrink: 0,
                  }}
                >
                  <Upload size={11} />
                  Load
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,application/json"
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void loadTraceFromFile(f);
                    e.target.value = '';
                  }}
                />
              </div>

              {(indexError || loadError) && (
                <div
                  style={{
                    padding: '7px 9px',
                    borderRadius: 7,
                    background: 'rgba(244, 63, 94, 0.14)',
                    border: '1px solid rgba(244, 63, 94, 0.45)',
                    color: '#fda4af',
                    fontSize: 11,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                  }}
                >
                  <AlertTriangle size={13} style={{ flexShrink: 0 }} />
                  <span>{loadError ?? indexError}</span>
                </div>
              )}

              {loadingIndex && traces.length === 0 ? (
                <div
                  style={{
                    padding: 20,
                    textAlign: 'center',
                    color: 'var(--text-muted)',
                    fontSize: 11.5,
                  }}
                >
                  Loading recorded traces…
                </div>
              ) : traces.length === 0 ? (
                <div
                  style={{
                    padding: 16,
                    borderRadius: 8,
                    border: '1px solid var(--border-subtle)',
                    background: 'rgba(15, 23, 42, 0.5)',
                    textAlign: 'center',
                    color: 'var(--text-secondary)',
                    fontSize: 11.5,
                    lineHeight: 1.5,
                  }}
                >
                  No traces published in <span className="mono">/traces/index.json</span> yet.
                  Record a blind vision-only MCP session with{' '}
                  <span className="mono">proxy/robot-cli.mjs</span> and click Refresh, or drop a
                  saved <span className="mono">trace.json</span> above.
                </div>
              ) : (
                traces.map((entry) => {
                  const isLoaded = replay.active && replay.traceId === entry.id;
                  const isLoading = loadingTraceId === entry.id;
                  const thinkPct =
                    entry.totalWallDurationMs > 0
                      ? Math.round((entry.totalThinkMs / entry.totalWallDurationMs) * 100)
                      : 0;
                  return (
                    <div
                      key={entry.id}
                      data-testid={`trace-card-${entry.id}`}
                      role="button"
                      tabIndex={0}
                      onClick={() => void loadTraceFromEntry(entry)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          void loadTraceFromEntry(entry);
                        }
                      }}
                      style={{
                        padding: 9,
                        borderRadius: 9,
                        cursor: 'pointer',
                        border: isLoaded
                          ? '1.5px solid rgba(56, 189, 248, 0.85)'
                          : '1px solid var(--border-subtle)',
                        background: isLoaded
                          ? 'rgba(56, 189, 248, 0.14)'
                          : 'rgba(15, 23, 42, 0.72)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 6,
                        transition: 'border-color 0.15s ease',
                      }}
                    >
                      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                        {entry.thumbnailUrl && (
                          <img
                            src={entry.thumbnailUrl}
                            alt={entry.title}
                            style={{
                              width: 68,
                              height: 50,
                              borderRadius: 5,
                              objectFit: 'cover',
                              border: '1px solid rgba(148, 163, 184, 0.22)',
                              flexShrink: 0,
                              background: '#05080f',
                            }}
                          />
                        )}
                        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 3 }}>
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
                            <span
                              style={{
                                fontWeight: 700,
                                fontSize: 11.5,
                                color: '#f8fafc',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                whiteSpace: 'nowrap',
                              }}
                              title={entry.title}
                            >
                              {entry.title}
                            </span>
                            <span
                              className="mono"
                              style={{
                                fontSize: 9,
                                fontWeight: 700,
                                padding: '1px 5px',
                                borderRadius: 4,
                                textTransform: 'uppercase',
                                background:
                                  entry.status === 'completed'
                                    ? 'rgba(16, 185, 129, 0.22)'
                                    : 'rgba(245, 158, 11, 0.22)',
                                color: entry.status === 'completed' ? '#6ee7b7' : '#fcd34d',
                                flexShrink: 0,
                              }}
                            >
                              {isLoading ? 'LOADING' : entry.status}
                            </span>
                          </div>

                          {/* Pilot Badge */}
                          <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexWrap: 'wrap' }}>
                            <span
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 3,
                                padding: '1px 6px',
                                borderRadius: 4,
                                background: 'rgba(192, 132, 252, 0.16)',
                                border: '1px solid rgba(192, 132, 252, 0.35)',
                                color: '#e9d5ff',
                                fontSize: 9.5,
                                fontWeight: 600,
                              }}
                            >
                              <Bot size={9} />
                              {entry.pilotModel}
                            </span>
                            <span style={miniTagStyle}>
                              {entry.weatherPreset.replace('_', ' ')}
                            </span>
                            <span style={miniTagStyle}>
                              {entry.platformMode === 'quadruped' ? 'AgriPup-Q12' : 'LeRover-4WD'}
                            </span>
                          </div>
                        </div>
                      </div>

                      {entry.description && (
                        <div
                          style={{
                            fontSize: 10.5,
                            color: 'var(--text-secondary)',
                            lineHeight: 1.35,
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                          }}
                        >
                          {entry.description}
                        </div>
                      )}

                      {/* Harvest & Timing Stats Row */}
                      <div
                        className="mono"
                        style={{
                          display: 'grid',
                          gridTemplateColumns: 'repeat(4, 1fr)',
                          gap: 4,
                          padding: '5px 6px',
                          borderRadius: 6,
                          background: 'rgba(7, 11, 19, 0.72)',
                          fontSize: 9.5,
                        }}
                      >
                        <div>
                          <div style={{ color: 'var(--text-muted)', fontSize: 8.5 }}>BINNED</div>
                          <div style={{ color: '#34d399', fontWeight: 700 }}>
                            {entry.finalHarvestStats?.binnedCount ?? 0}
                          </div>
                        </div>
                        <div>
                          <div style={{ color: 'var(--text-muted)', fontSize: 8.5 }}>QUALITY</div>
                          <div style={{ color: '#38bdf8', fontWeight: 700 }}>
                            {Math.round(entry.finalHarvestStats?.averageQuality ?? 100)}%
                          </div>
                        </div>
                        <div>
                          <div style={{ color: 'var(--text-muted)', fontSize: 8.5 }}>DURATION</div>
                          <div style={{ color: '#e2e8f0', fontWeight: 700 }}>
                            {formatClockMs(entry.totalWallDurationMs, false)}
                          </div>
                        </div>
                        <div>
                          <div style={{ color: 'var(--text-muted)', fontSize: 8.5 }}>TOOLS</div>
                          <div style={{ color: '#cbd5e1', fontWeight: 700 }}>
                            {entry.toolCallCount}
                          </div>
                        </div>
                      </div>

                      {/* Active Robot vs LLM Think Latency Bar */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                        <div
                          className="mono"
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            fontSize: 9.5,
                            color: 'var(--text-secondary)',
                          }}
                        >
                          <span style={{ color: '#c084fc' }}>
                            Think: {formatDurationSec(entry.totalThinkMs)} ({thinkPct}%)
                          </span>
                          <span style={{ color: '#22d3ee' }}>
                            Active: {formatDurationSec(entry.totalActionMs)}
                          </span>
                        </div>
                        <div
                          style={{
                            height: 4,
                            borderRadius: 99,
                            background: 'rgba(34, 211, 238, 0.35)',
                            overflow: 'hidden',
                          }}
                        >
                          <div
                            style={{
                              width: `${Math.max(0, Math.min(100, thinkPct))}%`,
                              height: '100%',
                              background: 'linear-gradient(90deg, #a855f7, #c084fc)',
                            }}
                          />
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}

          {/* VIEW B: SYNCHRONIZED LLM VISION & MCP TIMELINE */}
          {subView === 'timeline' && loadedTrace && (
            <div
              data-testid="replay-timeline"
              style={{
                flex: 1,
                minHeight: 0,
                display: 'flex',
                flexDirection: 'column',
                gap: 7,
                padding: 9,
                overflow: 'hidden',
              }}
            >
              {/* Trace Meta Strip */}
              <div
                style={{
                  padding: '6px 8px',
                  borderRadius: 7,
                  background: 'rgba(15, 23, 42, 0.7)',
                  border: '1px solid var(--border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4,
                  flexShrink: 0,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      fontSize: 10.5,
                      fontWeight: 700,
                      color: '#e9d5ff',
                    }}
                  >
                    <Sparkles size={11} color="#c084fc" />
                    {loadedTrace.meta.pilotModel}
                  </span>
                  <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-secondary)' }}>
                    {loadedTrace.meta.weatherPreset} • seed #{loadedTrace.meta.plantSeed}
                  </span>
                </div>
                <div
                  className="mono"
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: 9.5,
                    color: 'var(--text-secondary)',
                  }}
                >
                  <span>
                    Binned:{' '}
                    <strong style={{ color: '#34d399' }}>
                      {loadedTrace.meta.finalHarvestStats.binnedCount}
                    </strong>{' '}
                    (Q{Math.round(loadedTrace.meta.finalHarvestStats.averageQuality)}%)
                  </span>
                  <span>
                    Think {formatDurationSec(loadedTrace.meta.totalThinkMs)} · Act{' '}
                    {formatDurationSec(loadedTrace.meta.totalActionMs)}
                  </span>
                </div>
              </div>

              {/* Pinned Exact Captured Optical Frames from Active Event */}
              <div
                data-testid="replay-active-frames"
                style={{
                  padding: 7,
                  borderRadius: 7,
                  background: 'rgba(9, 13, 22, 0.78)',
                  border: '1px solid var(--border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                  flexShrink: 0,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <span
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 4,
                      fontSize: 10,
                      fontWeight: 700,
                      letterSpacing: '0.04em',
                      color: '#7dd3fc',
                      textTransform: 'uppercase',
                    }}
                  >
                    <Camera size={11} />
                    Captured Optical Inputs (Click to Zoom)
                  </span>
                  {activeEvent && (
                    <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                      Event #{activeEvent.seq}
                    </span>
                  )}
                </div>

                {activeImages ? (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 5 }}>
                    {OPTICAL_CAMERA_IDS.map((cid) => {
                      const entry = activeImages[cid];
                      if (!entry) {
                        return (
                          <div
                            key={cid}
                            style={{
                              height: 68,
                              borderRadius: 5,
                              border: '1px dashed rgba(148,163,184,0.18)',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              fontSize: 9,
                              color: 'var(--text-muted)',
                              textTransform: 'uppercase',
                            }}
                          >
                            {cid} —
                          </div>
                        );
                      }
                      return (
                        <div
                          key={cid}
                          data-testid={`replay-active-img-${cid}`}
                          onClick={() =>
                            setLightboxImg({
                              cameraId: cid,
                              url: entry.url,
                              stepSeq: entry.seq,
                            })
                          }
                          style={{
                            position: 'relative',
                            height: 68,
                            borderRadius: 5,
                            overflow: 'hidden',
                            cursor: 'pointer',
                            border: '1px solid rgba(56, 189, 248, 0.35)',
                            background: '#05080f',
                          }}
                        >
                          <img
                            src={entry.url}
                            alt={`Captured ${cid} step ${entry.seq}`}
                            style={{
                              width: '100%',
                              height: '100%',
                              objectFit: 'cover',
                              display: 'block',
                            }}
                          />
                          <span
                            className="mono"
                            style={{
                              position: 'absolute',
                              bottom: 2,
                              left: 2,
                              padding: '0 4px',
                              borderRadius: 3,
                              background: 'rgba(5, 8, 16, 0.82)',
                              fontSize: 8.5,
                              fontWeight: 700,
                              color: '#e2e8f0',
                              textTransform: 'uppercase',
                            }}
                          >
                            {cid} #{entry.seq}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div style={{ fontSize: 10.5, color: 'var(--text-muted)', padding: '6px 0', textAlign: 'center' }}>
                    No camera images captured yet at this timestamp
                  </div>
                )}
              </div>

              {/* Scrollable Synchronized Event Timeline */}
              <div
                data-testid="replay-event-list"
                style={{
                  flex: 1,
                  minHeight: 0,
                  overflowY: 'auto',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 6,
                  paddingRight: 2,
                }}
              >
                {events.map((ev) => {
                  const cat = classifyEvent(ev);
                  const sty = CATEGORY_STYLE[cat];
                  const isActive = activeEvent?.seq === ev.seq;
                  const isExpanded = expandedSeq === ev.seq || isActive;

                  return (
                    <div
                      key={ev.seq}
                      ref={(el) => {
                        eventRefs.current[ev.seq] = el;
                      }}
                      data-testid={`replay-event-${ev.seq}`}
                      onClick={() => controller.seekReplay(ev.tStartMs)}
                      style={{
                        padding: 8,
                        borderRadius: 8,
                        cursor: 'pointer',
                        border: isActive
                          ? `1.5px solid ${sty.color}`
                          : '1px solid var(--border-subtle)',
                        background: isActive
                          ? 'rgba(30, 41, 59, 0.88)'
                          : 'rgba(15, 23, 42, 0.62)',
                        boxShadow: isActive ? `0 0 14px ${sty.bg}` : 'none',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 5,
                      }}
                    >
                      {/* Top Line: Seq + Category + Tool + Timing */}
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 5 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 5, minWidth: 0 }}>
                          <span
                            className="mono"
                            style={{
                              padding: '1px 5px',
                              borderRadius: 4,
                              fontSize: 9,
                              fontWeight: 800,
                              background: sty.bg,
                              border: `1px solid ${sty.border}`,
                              color: sty.color,
                              flexShrink: 0,
                            }}
                          >
                            #{ev.seq} {sty.label}
                          </span>
                          <span
                            className="mono"
                            style={{
                              fontSize: 10.5,
                              fontWeight: 600,
                              color: '#e2e8f0',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}
                          >
                            {ev.tool}
                          </span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                          {ev.ok ? (
                            <CheckCircle2 size={11} color="#34d399" />
                          ) : (
                            <AlertTriangle size={11} color="#fb7185" />
                          )}
                          <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                            {formatClockMs(ev.tStartMs)}
                          </span>
                        </div>
                      </div>

                      {/* Timing Pills: Think Gap & Action Duration */}
                      <div
                        className="mono"
                        style={{
                          display: 'flex',
                          gap: 8,
                          fontSize: 9.5,
                          color: 'var(--text-secondary)',
                        }}
                      >
                        <span style={{ color: ev.thinkGapMs >= 1000 ? '#d8b4fe' : 'var(--text-muted)' }}>
                          Think: {formatDurationSec(ev.thinkGapMs)}
                        </span>
                        <span>•</span>
                        <span style={{ color: '#67e8f9' }}>
                          Action: {formatDurationSec(ev.durationMs)}
                        </span>
                        {ev.intent && (
                          <>
                            <span>•</span>
                            <span style={{ color: '#fcd34d', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {ev.intent}
                            </span>
                          </>
                        )}
                      </div>

                      {/* LLM Visual Reasoning Thought */}
                      {ev.thought && (
                        <div
                          style={{
                            padding: '5px 7px',
                            borderRadius: 6,
                            background: 'rgba(192, 132, 252, 0.1)',
                            borderLeft: '2px solid #c084fc',
                            fontSize: 11,
                            color: '#f1f5f9',
                            lineHeight: 1.4,
                          }}
                        >
                          {ev.thought}
                        </div>
                      )}

                      {/* Inline Captured Thumbnails on this event */}
                      {ev.images && Object.keys(ev.images).length > 0 && (
                        <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                          {OPTICAL_CAMERA_IDS.map((cid) => {
                            const url = ev.images?.[cid];
                            if (!url) return null;
                            return (
                              <div
                                key={cid}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setLightboxImg({ cameraId: cid, url, stepSeq: ev.seq });
                                }}
                                style={{
                                  position: 'relative',
                                  width: 78,
                                  height: 56,
                                  borderRadius: 4,
                                  overflow: 'hidden',
                                  border: '1px solid rgba(148,163,184,0.28)',
                                  background: '#05080f',
                                }}
                              >
                                <img
                                  src={url}
                                  alt={`${cid} #${ev.seq}`}
                                  style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                                />
                                <span
                                  className="mono"
                                  style={{
                                    position: 'absolute',
                                    bottom: 1,
                                    left: 2,
                                    padding: '0 3px',
                                    borderRadius: 2,
                                    background: 'rgba(5,8,16,0.78)',
                                    fontSize: 8,
                                    color: '#e2e8f0',
                                    textTransform: 'uppercase',
                                  }}
                                >
                                  {cid}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {/* MCP Tool Call Args & Expandable Sensor Result JSON */}
                      <div
                        style={{
                          borderRadius: 5,
                          background: 'rgba(6, 10, 18, 0.82)',
                          border: '1px solid rgba(148, 163, 184, 0.16)',
                          overflow: 'hidden',
                        }}
                      >
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setExpandedSeq(expandedSeq === ev.seq ? null : ev.seq);
                          }}
                          className="mono"
                          style={{
                            width: '100%',
                            textAlign: 'left',
                            padding: '4px 7px',
                            background: 'transparent',
                            border: 'none',
                            color: '#7dd3fc',
                            fontSize: 10,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {ev.tool}({formatCompactArgs(ev.args)})
                        </button>
                        {isExpanded && (
                          <pre
                            className="mono"
                            style={{
                              margin: 0,
                              padding: '5px 7px',
                              borderTop: '1px solid rgba(148,163,184,0.14)',
                              fontSize: 9.5,
                              color: '#94a3b8',
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-word',
                              maxHeight: 130,
                              overflowY: 'auto',
                            }}
                          >
                            {JSON.stringify(
                              {
                                args: ev.args,
                                result: ev.resultSummary,
                                ...(ev.error ? { error: ev.error } : {}),
                              },
                              null,
                              2,
                            )}
                          </pre>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </aside>
      )}

      {/* Floating Bottom Transport & Interactive Event-Tick Scrubber Bar */}
      {replay.active && loadedTrace && (
        <div
          data-testid="replay-transport"
          className="glass-panel-strong"
          style={{
            position: 'absolute',
            left: 10,
            right: drawerOpen ? 368 : 70,
            bottom: 10,
            zIndex: 22,
            padding: '8px 12px 10px',
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
            pointerEvents: 'auto',
            borderColor: 'rgba(56, 189, 248, 0.34)',
          }}
        >
          {/* Row 1: Transport Controls, Real-Time Clock, Active Event / Thinking Indicator, Speed & Skip Think Gaps */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              flexWrap: 'wrap',
            }}
          >
            {/* Left: Prev / Play-Pause / Next + Live Real-Time Clock */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <button
                type="button"
                data-testid="replay-prev-event"
                title="Previous event (←)"
                onClick={jumpPrevEvent}
                style={transportBtnStyle}
              >
                <SkipBack size={13} />
              </button>

              <button
                type="button"
                data-testid="replay-play-pause"
                title={replay.playing ? 'Pause replay (Space)' : 'Play replay (Space)'}
                onClick={() => controller.setReplayPlaying(!replay.playing)}
                style={{
                  ...transportBtnStyle,
                  width: 34,
                  height: 30,
                  borderColor: replay.playing
                    ? 'rgba(56, 189, 248, 0.85)'
                    : 'rgba(16, 185, 129, 0.8)',
                  background: replay.playing
                    ? 'rgba(56, 189, 248, 0.24)'
                    : 'rgba(16, 185, 129, 0.24)',
                  color: '#f8fafc',
                }}
              >
                {replay.playing ? (
                  <Pause size={14} fill="currentColor" />
                ) : (
                  <Play size={14} fill="currentColor" />
                )}
              </button>

              <button
                type="button"
                data-testid="replay-next-event"
                title="Next event (→)"
                onClick={jumpNextEvent}
                style={transportBtnStyle}
              >
                <SkipForward size={13} />
              </button>

              <div
                data-testid="replay-time-readout"
                className="mono"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '3px 8px',
                  borderRadius: 6,
                  background: 'rgba(9, 13, 22, 0.78)',
                  border: '1px solid var(--border-subtle)',
                  fontSize: 11,
                  color: '#f1f5f9',
                }}
              >
                <Clock size={11} color="#38bdf8" />
                <span title="Timeline = recorded playback clock (think gaps as recorded). Play runs every motion at 1.00x of the recorded sim time.">
                  Timeline: <strong>{formatClockMs(replay.playheadMs)}</strong> /{' '}
                  {formatClockMs(replay.totalDurationMs)}
                  {replay.playheadSimSec !== undefined && (
                    <>
                      {' '}
                      · Sim: <strong>{formatClockMs(replay.playheadSimSec * 1000)}</strong>
                    </>
                  )}
                </span>
              </div>
            </div>

            {/* Center: Active Event Pill & Pulsing LLM Thinking Indicator */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
              {replay.currentThinkGap && (
                <span
                  data-testid="replay-thinking-badge"
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '3px 8px',
                    borderRadius: 99,
                    background: 'rgba(192, 132, 252, 0.24)',
                    border: '1px solid rgba(192, 132, 252, 0.75)',
                    color: '#f3e8ff',
                    fontSize: 10.5,
                    fontWeight: 700,
                    boxShadow: '0 0 12px rgba(192, 132, 252, 0.35)',
                  }}
                >
                  <Brain size={11} />
                  LLM Thinking…
                </span>
              )}

              {activeEvent && (
                <span
                  className="mono"
                  style={{
                    padding: '3px 7px',
                    borderRadius: 5,
                    background: CATEGORY_STYLE[classifyEvent(activeEvent)].bg,
                    border: `1px solid ${CATEGORY_STYLE[classifyEvent(activeEvent)].border}`,
                    color: CATEGORY_STYLE[classifyEvent(activeEvent)].color,
                    fontSize: 10.5,
                    fontWeight: 700,
                    whiteSpace: 'nowrap',
                  }}
                >
                  #{activeEvent.seq} {activeEvent.tool}
                </span>
              )}
            </div>

            {/* Right: Speed Selector (1x - 16x) & Skip Think Gaps Toggle */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <div
                style={{
                  display: 'flex',
                  padding: 2,
                  borderRadius: 6,
                  background: 'rgba(9, 13, 22, 0.82)',
                  border: '1px solid var(--border-subtle)',
                  gap: 2,
                }}
              >
                {REPLAY_SPEEDS.map((spd) => {
                  const active = replay.speed === spd;
                  return (
                    <button
                      key={spd}
                      type="button"
                      data-testid={`replay-speed-${spd}`}
                      title={spd === 1 ? '1× Real-Time' : `${spd}× Speed`}
                      onClick={() => controller.setReplaySpeed(spd)}
                      className="mono"
                      style={{
                        padding: '3px 6px',
                        borderRadius: 4,
                        border: 'none',
                        fontSize: 10.5,
                        fontWeight: 700,
                        background: active ? 'rgba(56, 189, 248, 0.28)' : 'transparent',
                        color: active ? '#e0f2fe' : 'var(--text-secondary)',
                      }}
                    >
                      {spd}×
                    </button>
                  );
                })}
              </div>

              <button
                type="button"
                data-testid="replay-skip-think"
                onClick={() =>
                  controller.setReplayCompressThinkGaps(!replay.compressThinkGaps)
                }
                title="Compress idle LLM thinking intervals > 1.2s down to ~0.7s"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '4px 8px',
                  borderRadius: 6,
                  fontSize: 10.5,
                  fontWeight: 700,
                  border: replay.compressThinkGaps
                    ? '1px solid rgba(192, 132, 252, 0.8)'
                    : '1px solid var(--border-subtle)',
                  background: replay.compressThinkGaps
                    ? 'rgba(192, 132, 252, 0.22)'
                    : 'rgba(15, 23, 42, 0.78)',
                  color: replay.compressThinkGaps ? '#f3e8ff' : 'var(--text-secondary)',
                  whiteSpace: 'nowrap',
                }}
              >
                <FastForward size={11} />
                Skip Think Gaps
              </button>
            </div>
          </div>

          {/* Row 2: Smooth Interactive Scrubber with Think Gap Bands & Color-Coded Event Ticks */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div
              ref={scrubberRef}
              data-testid="replay-scrubber"
              onPointerDown={(e) => {
                draggingScrubberRef.current = true;
                (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
                seekFromClientX(e.clientX);
              }}
              onPointerMove={(e) => {
                if (draggingScrubberRef.current) {
                  seekFromClientX(e.clientX);
                }
              }}
              onPointerUp={(e) => {
                draggingScrubberRef.current = false;
                if ((e.currentTarget as HTMLDivElement).hasPointerCapture(e.pointerId)) {
                  (e.currentTarget as HTMLDivElement).releasePointerCapture(e.pointerId);
                }
              }}
              style={{
                position: 'relative',
                height: 22,
                borderRadius: 6,
                background: 'rgba(9, 13, 22, 0.85)',
                border: '1px solid rgba(148, 163, 184, 0.22)',
                cursor: 'pointer',
                overflow: 'hidden',
              }}
            >
              {/* Shaded LLM Think Gap Spans */}
              {replay.totalDurationMs > 0 &&
                events.map((ev) => {
                  if (ev.thinkGapMs < 350) return null;
                  const gapStart = Math.max(0, ev.tStartMs - ev.thinkGapMs);
                  const leftPct = (gapStart / replay.totalDurationMs) * 100;
                  const widthPct = (ev.thinkGapMs / replay.totalDurationMs) * 100;
                  return (
                    <div
                      key={`gap-${ev.seq}`}
                      title={`LLM Think Gap: ${formatDurationSec(ev.thinkGapMs)}`}
                      style={{
                        position: 'absolute',
                        top: 0,
                        bottom: 0,
                        left: `${leftPct}%`,
                        width: `${Math.max(0.4, widthPct)}%`,
                        background: 'rgba(168, 85, 247, 0.18)',
                        pointerEvents: 'none',
                      }}
                    />
                  );
                })}

              {/* Elapsed Progress Fill */}
              <div
                style={{
                  position: 'absolute',
                  top: 0,
                  bottom: 0,
                  left: 0,
                  width: `${progressPct}%`,
                  background:
                    'linear-gradient(90deg, rgba(56,189,248,0.22), rgba(56,189,248,0.42))',
                  pointerEvents: 'none',
                }}
              />

              {/* Color-Coded Event Ticks */}
              {replay.totalDurationMs > 0 &&
                events.map((ev) => {
                  const cat = classifyEvent(ev);
                  const sty = CATEGORY_STYLE[cat];
                  const leftPct = Math.max(
                    0.4,
                    Math.min(99.6, (ev.tStartMs / replay.totalDurationMs) * 100),
                  );
                  return (
                    <div
                      key={`tick-${ev.seq}`}
                      title={`#${ev.seq} ${sty.label}: ${ev.tool} (${formatClockMs(ev.tStartMs)})`}
                      style={{
                        position: 'absolute',
                        top: 3,
                        bottom: 3,
                        left: `${leftPct}%`,
                        width: activeEvent?.seq === ev.seq ? 4 : 2.5,
                        transform: 'translateX(-50%)',
                        borderRadius: 2,
                        background: sty.color,
                        boxShadow:
                          activeEvent?.seq === ev.seq ? `0 0 8px ${sty.color}` : 'none',
                        pointerEvents: 'none',
                      }}
                    />
                  );
                })}

              {/* Glowing Playhead Marker */}
              <div
                style={{
                  position: 'absolute',
                  top: 0,
                  bottom: 0,
                  left: `${progressPct}%`,
                  width: 3,
                  transform: 'translateX(-50%)',
                  background: '#f8fafc',
                  boxShadow: '0 0 10px rgba(248, 250, 252, 0.95)',
                  pointerEvents: 'none',
                }}
              />
            </div>

            {/* Compact Color-Coded Event Legend */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
                fontSize: 9.5,
                color: 'var(--text-muted)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 9, flexWrap: 'wrap' }}>
                {(['observe', 'think', 'move', 'grasp', 'detach', 'drop', 'walk'] as EventCategory[]).map(
                  (c) => (
                    <span
                      key={c}
                      style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}
                    >
                      <span
                        style={{
                          width: 6,
                          height: 6,
                          borderRadius: '50%',
                          background: CATEGORY_STYLE[c].color,
                        }}
                      />
                      {CATEGORY_STYLE[c].label}
                    </span>
                  ),
                )}
              </div>
              <span className="mono" style={{ fontSize: 9.5 }}>
                Orbit/Zoom &amp; Views 1–4 active during replay
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Full-Resolution Captured Optical Image Lightbox */}
      {lightboxImg && (
        <div
          data-testid="replay-image-lightbox"
          onClick={() => setLightboxImg(null)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 95,
            background: 'rgba(3, 6, 12, 0.82)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 20,
            pointerEvents: 'auto',
          }}
        >
          <div
            className="glass-panel-strong"
            onClick={(e) => e.stopPropagation()}
            style={{
              padding: 12,
              maxWidth: 640,
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span className="mono" style={{ fontSize: 12, fontWeight: 700, color: '#38bdf8' }}>
                CAPTURED OPTICAL FRAME • {lightboxImg.cameraId.toUpperCase()} CAM • EVENT #
                {lightboxImg.stepSeq}
              </span>
              <button
                type="button"
                onClick={() => setLightboxImg(null)}
                style={{
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--text-secondary)',
                }}
              >
                <X size={15} />
              </button>
            </div>
            <img
              src={lightboxImg.url}
              alt={`${lightboxImg.cameraId} event ${lightboxImg.stepSeq}`}
              style={{ width: 580, maxWidth: '100%', borderRadius: 6, display: 'block' }}
            />
          </div>
        </div>
      )}
    </>
  );
};

const headerIconBtnStyle: React.CSSProperties = {
  padding: '4px 5px',
  borderRadius: 5,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(15, 23, 42, 0.72)',
  color: 'var(--text-secondary)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
};

const transportBtnStyle: React.CSSProperties = {
  width: 28,
  height: 28,
  borderRadius: 6,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(15, 23, 42, 0.82)',
  color: '#e2e8f0',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
};

const miniTagStyle: React.CSSProperties = {
  padding: '1px 5px',
  borderRadius: 4,
  background: 'rgba(30, 41, 59, 0.85)',
  border: '1px solid rgba(148, 163, 184, 0.18)',
  color: '#cbd5e1',
  fontSize: 9.5,
  textTransform: 'capitalize',
};
