import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  KeyRound,
  Play,
  Sparkles,
  Square,
  StepForward,
  Terminal,
  Trash2,
  X,
} from 'lucide-react';
import {
  OPTICAL_CAMERA_IDS,
  type HarnessStatus,
  type HarnessTraceEntry,
  type LLMConfig,
  type LLMProvider,
  type OpticalCameraId,
} from '../types/sim';
import {
  DEFAULT_SYSTEM_PROMPT,
  PROVIDER_DEFAULTS,
  TASK_PRESETS,
  type LLMHarness,
} from '../harness';

export interface HarnessPanelProps {
  harness: LLMHarness;
  status: HarnessStatus;
  trace: HarnessTraceEntry[];
  config: LLMConfig;
}

export const HarnessPanel: React.FC<HarnessPanelProps> = ({
  harness,
  status,
  trace,
  config,
}) => {
  const [showConfig, setShowConfig] = useState(true);
  const [showSystemPrompt, setShowSystemPrompt] = useState(false);
  const [demoBerryCount, setDemoBerryCount] = useState<1 | 2 | 3>(2);
  const [lightboxImg, setLightboxImg] = useState<{
    cameraId: string;
    dataUrl: string;
  } | null>(null);
  const traceEndRef = useRef<HTMLDivElement | null>(null);

  // Auto-collapse config when demo/loop starts so Action Trace takes center stage
  useEffect(() => {
    if (status.running && trace.length >= 1) {
      setShowConfig(false);
    }
  }, [status.running, trace.length]);

  useEffect(() => {
    traceEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [trace.length]);

  const toggleCam = (id: OpticalCameraId) => {
    const exists = config.camerasToSend.includes(id);
    const next = exists
      ? config.camerasToSend.filter((c) => c !== id)
      : [...config.camerasToSend, id];
    if (next.length > 0) {
      harness.setConfig({ camerasToSend: next });
    }
  };

  return (
    <div
      data-testid="harness-panel"
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        gap: 8,
        overflow: 'hidden',
      }}
    >
      {/* Primary Execution Bar */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, flexShrink: 0 }}>
        <div style={{ display: 'flex', gap: 5, alignItems: 'stretch' }}>
          {!status.running ? (
            <button
              type="button"
              data-testid="harness-run-demo"
              onClick={() => void harness.runAutonomousDemo(demoBerryCount)}
              style={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 5,
                padding: '7px 8px',
                borderRadius: 7,
                border: '1px solid rgba(16, 185, 129, 0.6)',
                background:
                  'linear-gradient(135deg, rgba(16,185,129,0.28), rgba(5,150,105,0.22))',
                color: '#a7f3d0',
                fontWeight: 700,
                fontSize: 11.5,
              }}
            >
              <Sparkles size={13} />
              Demo ({demoBerryCount})
            </button>
          ) : (
            <button
              type="button"
              data-testid="harness-stop"
              onClick={() => harness.stop()}
              style={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 6,
                padding: '7px 10px',
                borderRadius: 7,
                border: '1px solid rgba(244, 63, 94, 0.7)',
                background: 'rgba(244, 63, 94, 0.25)',
                color: '#fecdd3',
                fontWeight: 700,
                fontSize: 11.5,
              }}
            >
              <Square size={12} fill="currentColor" />
              Stop ({status.mode.toUpperCase()})
            </button>
          )}

          {/* 1 / 2 / 3 Berry Target Picker */}
          {!status.running && (
            <div
              title="Number of ripe berries to harvest in Autonomous Demo"
              style={{
                display: 'flex',
                padding: 2,
                borderRadius: 6,
                border: '1px solid var(--border-subtle)',
                background: 'rgba(15, 23, 42, 0.8)',
                alignItems: 'center',
              }}
            >
              {([1, 2, 3] as const).map((cnt) => {
                const active = demoBerryCount === cnt;
                return (
                  <button
                    key={cnt}
                    type="button"
                    data-testid={`demo-count-${cnt}`}
                    onClick={() => setDemoBerryCount(cnt)}
                    className="mono"
                    style={{
                      padding: '3px 6px',
                      borderRadius: 4,
                      border: 'none',
                      fontSize: 10.5,
                      fontWeight: 700,
                      background: active ? 'rgba(16,185,129,0.3)' : 'transparent',
                      color: active ? '#a7f3d0' : 'var(--text-muted)',
                    }}
                  >
                    {cnt}
                  </button>
                );
              })}
            </div>
          )}

          <button
            type="button"
            disabled={status.running}
            onClick={() => void harness.startLLMLoop()}
            title="Start multi-step Vision-LLM inference loop"
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              padding: '7px 9px',
              borderRadius: 7,
              border: '1px solid rgba(56, 189, 248, 0.45)',
              background: status.running
                ? 'rgba(15, 23, 42, 0.4)'
                : 'rgba(56, 189, 248, 0.18)',
              color: status.running ? 'var(--text-muted)' : '#bae6fd',
              fontSize: 11.5,
              fontWeight: 600,
            }}
          >
            <Play size={12} />
            VLM
          </button>

          <button
            type="button"
            disabled={status.running}
            onClick={() => void harness.stepLLMOnce()}
            title="Execute single Vision-LLM step"
            style={{
              display: 'flex',
              alignItems: 'center',
              padding: '7px 8px',
              borderRadius: 7,
              border: '1px solid var(--border-subtle)',
              background: 'rgba(15, 23, 42, 0.75)',
              color: status.running ? 'var(--text-muted)' : 'var(--text-primary)',
            }}
          >
            <StepForward size={13} />
          </button>

          <button
            type="button"
            onClick={() => harness.clearTrace()}
            title="Clear trace"
            style={{
              display: 'flex',
              alignItems: 'center',
              padding: '7px 8px',
              borderRadius: 7,
              border: '1px solid var(--border-subtle)',
              background: 'rgba(15, 23, 42, 0.75)',
              color: 'var(--text-secondary)',
            }}
          >
            <Trash2 size={12} />
          </button>
        </div>

        {/* Status Bar */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '5px 8px',
            borderRadius: 6,
            background: status.lastError
              ? 'rgba(244, 63, 94, 0.14)'
              : 'rgba(15, 23, 42, 0.72)',
            border: status.lastError
              ? '1px solid rgba(244, 63, 94, 0.45)'
              : '1px solid var(--border-subtle)',
            fontSize: 11,
            color: status.lastError ? '#fda4af' : '#cbd5e1',
          }}
        >
          {status.lastError ? (
            <AlertTriangle size={12} color="#fb7185" style={{ flexShrink: 0 }} />
          ) : (
            <Bot
              size={12}
              color={status.running ? '#34d399' : '#38bdf8'}
              style={{ flexShrink: 0 }}
            />
          )}
          <span
            style={{
              flex: 1,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
            title={status.lastError ?? status.statusText}
          >
            {status.lastError ?? status.statusText}
          </span>
          <span className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
            #{status.stepCount}
          </span>
        </div>
      </div>

      {/* Collapsible Provider & Prompt Config */}
      <div
        style={{
          borderRadius: 8,
          border: '1px solid var(--border-subtle)',
          background: 'rgba(15, 23, 42, 0.55)',
          flexShrink: 0,
        }}
      >
        <button
          type="button"
          onClick={() => setShowConfig((v) => !v)}
          style={{
            width: '100%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '6px 9px',
            background: 'transparent',
            border: 'none',
            color: 'var(--text-primary)',
            fontSize: 11,
            fontWeight: 600,
          }}
        >
          <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
            {showConfig ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            VLM Provider &amp; Prompts
          </span>
          <span className="mono" style={{ fontSize: 10, color: '#38bdf8' }}>
            {config.provider} • {config.model}
          </span>
        </button>

        {showConfig && (
          <div
            style={{
              padding: '0 9px 9px',
              display: 'flex',
              flexDirection: 'column',
              gap: 6,
              borderTop: '1px solid var(--border-subtle)',
              paddingTop: 7,
            }}
          >
            {/* Provider Select */}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 4 }}>
              {(['openai', 'gemini', 'anthropic'] as LLMProvider[]).map((prov) => {
                const active = config.provider === prov;
                return (
                  <button
                    key={prov}
                    type="button"
                    onClick={() => harness.switchProvider(prov)}
                    style={{
                      padding: '4px 6px',
                      borderRadius: 5,
                      fontSize: 10.5,
                      fontWeight: 600,
                      textTransform: 'capitalize',
                      border: active
                        ? '1px solid rgba(56,189,248,0.75)'
                        : '1px solid var(--border-subtle)',
                      background: active
                        ? 'rgba(56,189,248,0.2)'
                        : 'rgba(15,23,42,0.7)',
                      color: active ? '#e0f2fe' : 'var(--text-secondary)',
                    }}
                  >
                    {prov === 'openai' ? 'OpenAI / Local' : prov}
                  </button>
                );
              })}
            </div>

            {/* Quick Local Endpoints when OpenAI-compatible */}
            {config.provider === 'openai' && (
              <div style={{ display: 'flex', gap: 4 }}>
                <button
                  type="button"
                  onClick={() =>
                    harness.setConfig({
                      baseUrl: 'https://api.openai.com/v1',
                      model: 'gpt-4o-mini',
                    })
                  }
                  style={miniPresetBtnStyle}
                >
                  OpenAI
                </button>
                <button
                  type="button"
                  onClick={() =>
                    harness.setConfig({
                      baseUrl: 'http://localhost:11434/v1',
                      model: 'llama3.2-vision',
                    })
                  }
                  style={miniPresetBtnStyle}
                >
                  Ollama
                </button>
                <button
                  type="button"
                  onClick={() =>
                    harness.setConfig({
                      baseUrl: 'http://localhost:1234/v1',
                      model: 'qwen2.5-vl-7b',
                    })
                  }
                  style={miniPresetBtnStyle}
                >
                  LM Studio
                </button>
                <button
                  type="button"
                  onClick={() =>
                    harness.setConfig({
                      baseUrl: 'https://openrouter.ai/api/v1',
                      model: 'openai/gpt-4o-mini',
                    })
                  }
                  style={miniPresetBtnStyle}
                >
                  OpenRouter
                </button>
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 5 }}>
              <label style={fieldLabelStyle}>
                <span>Base URL</span>
                <input
                  type="text"
                  value={config.baseUrl}
                  onChange={(e) => harness.setConfig({ baseUrl: e.target.value })}
                  style={{ width: '100%', fontSize: 11 }}
                />
              </label>
              <label style={fieldLabelStyle}>
                <span>Model</span>
                <input
                  type="text"
                  value={config.model}
                  onChange={(e) => harness.setConfig({ model: e.target.value })}
                  style={{ width: '100%', fontSize: 11 }}
                />
              </label>
            </div>

            <label style={fieldLabelStyle}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                <KeyRound size={10} /> API Key (browser localStorage only)
              </span>
              <input
                type="password"
                value={config.apiKey}
                placeholder={PROVIDER_DEFAULTS[config.provider].placeholderKey}
                onChange={(e) => harness.setConfig({ apiKey: e.target.value })}
                style={{ width: '100%', fontSize: 11 }}
              />
            </label>

            {/* Camera Feeds Sent to VLM */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
              <span style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                Vision Inputs:
              </span>
              <div style={{ display: 'flex', gap: 4 }}>
                {OPTICAL_CAMERA_IDS.map((cid) => {
                  const on = config.camerasToSend.includes(cid);
                  return (
                    <button
                      key={cid}
                      type="button"
                      onClick={() => toggleCam(cid)}
                      style={{
                        padding: '2px 7px',
                        borderRadius: 4,
                        fontSize: 10,
                        fontWeight: 600,
                        textTransform: 'uppercase',
                        border: on
                          ? '1px solid rgba(16,185,129,0.7)'
                          : '1px solid var(--border-subtle)',
                        background: on
                          ? 'rgba(16,185,129,0.18)'
                          : 'rgba(15,23,42,0.7)',
                        color: on ? '#6ee7b7' : 'var(--text-muted)',
                      }}
                    >
                      {cid}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Task Prompt + Presets */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 10, color: 'var(--text-secondary)' }}>Task Prompt</span>
                <div style={{ display: 'flex', gap: 3 }}>
                  {TASK_PRESETS.slice(0, 2).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => harness.setConfig({ taskPrompt: p.prompt })}
                      style={{ ...miniPresetBtnStyle, padding: '1px 5px', fontSize: 9.5 }}
                    >
                      {p.label.split(' ')[0]} {p.label.split(' ')[1]}
                    </button>
                  ))}
                </div>
              </div>
              <textarea
                rows={2}
                value={config.taskPrompt}
                onChange={(e) => harness.setConfig({ taskPrompt: e.target.value })}
                style={{ width: '100%', resize: 'vertical', fontSize: 11, lineHeight: 1.35 }}
              />
            </div>

            {/* Expandable System Prompt */}
            <div>
              <button
                type="button"
                onClick={() => setShowSystemPrompt((v) => !v)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 4,
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--text-secondary)',
                  fontSize: 10.5,
                  padding: 0,
                }}
              >
                {showSystemPrompt ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                System Prompt (Robotic Policy)
              </button>
              {showSystemPrompt && (
                <div style={{ marginTop: 4, display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <textarea
                    rows={5}
                    value={config.systemPrompt}
                    onChange={(e) => harness.setConfig({ systemPrompt: e.target.value })}
                    style={{ width: '100%', resize: 'vertical', fontSize: 10.5, lineHeight: 1.35 }}
                  />
                  <button
                    type="button"
                    onClick={() =>
                      harness.setConfig({ systemPrompt: DEFAULT_SYSTEM_PROMPT })
                    }
                    style={{ ...miniPresetBtnStyle, alignSelf: 'flex-end' }}
                  >
                    Reset System Prompt
                  </button>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Scrollable Rich Action Trace */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexShrink: 0,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 5,
            fontSize: 10.5,
            fontWeight: 700,
            letterSpacing: '0.05em',
            color: 'var(--text-secondary)',
            textTransform: 'uppercase',
          }}
        >
          <Terminal size={12} color="#38bdf8" />
          Action Trace ({trace.length})
        </div>
        <span className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
          HTTP: /api/sim/*
        </span>
      </div>

      <div
        data-testid="harness-trace"
        style={{
          flex: 1,
          minHeight: 0,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 7,
          paddingRight: 2,
        }}
      >
        {trace.length === 0 ? (
          <div
            style={{
              padding: 14,
              borderRadius: 8,
              border: '1px dashed var(--border-subtle)',
              textAlign: 'center',
              color: 'var(--text-muted)',
              fontSize: 11.5,
              lineHeight: 1.5,
            }}
          >
            Click <strong style={{ color: '#6ee7b7' }}>Run Demo Policy</strong> to watch a
            full zero-key closed-loop harvest cycle with live optical camera frames &amp; tool
            calls, or connect OpenAI / Gemini / Claude / Ollama above.
          </div>
        ) : (
          trace.map((entry) => (
            <TraceCard
              key={entry.id}
              entry={entry}
              onInspectImage={(cameraId, dataUrl) =>
                setLightboxImg({ cameraId, dataUrl })
              }
            />
          ))
        )}
        <div ref={traceEndRef} />
      </div>

      {/* Full-size Thumbnail Lightbox */}
      {lightboxImg && (
        <div
          onClick={() => setLightboxImg(null)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 90,
            background: 'rgba(3, 6, 12, 0.78)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 20,
          }}
        >
          <div
            className="glass-panel-strong"
            onClick={(e) => e.stopPropagation()}
            style={{ padding: 12, maxWidth: 560, display: 'flex', flexDirection: 'column', gap: 8 }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span className="mono" style={{ fontSize: 12, fontWeight: 700, color: '#38bdf8' }}>
                OPTICAL INPUT • {lightboxImg.cameraId.toUpperCase()} CAM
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
              src={lightboxImg.dataUrl}
              alt={lightboxImg.cameraId}
              style={{ width: 512, maxWidth: '100%', borderRadius: 6, display: 'block' }}
            />
          </div>
        </div>
      )}
    </div>
  );
};

const TraceCard: React.FC<{
  entry: HarnessTraceEntry;
  onInspectImage: (cameraId: string, dataUrl: string) => void;
}> = ({ entry, onInspectImage }) => {
  const [expandedTool, setExpandedTool] = useState<number | null>(null);

  return (
    <div
      data-testid={`trace-step-${entry.step}`}
      style={{
        padding: 8,
        borderRadius: 8,
        border: '1px solid var(--border-subtle)',
        background: 'rgba(15, 23, 42, 0.68)',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
          <span
            className="mono"
            style={{
              padding: '1px 5px',
              borderRadius: 4,
              fontSize: 10,
              fontWeight: 700,
              background:
                entry.source === 'demo'
                  ? 'rgba(16, 185, 129, 0.2)'
                  : 'rgba(56, 189, 248, 0.2)',
              color: entry.source === 'demo' ? '#6ee7b7' : '#7dd3fc',
            }}
          >
            {entry.source.toUpperCase()} #{entry.step}
          </span>
          {entry.status === 'ok' ? (
            <CheckCircle2 size={11} color="#34d399" />
          ) : (
            <AlertTriangle size={11} color="#fb7185" />
          )}
        </div>
        <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
          {new Date(entry.timestampMs).toLocaleTimeString([], {
            hour12: false,
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          })}
        </span>
      </div>

      {/* Camera Input Thumbnails */}
      {entry.images && entry.images.length > 0 && (
        <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
          {entry.images.map((img, idx) => (
            <div
              key={`${img.cameraId}-${idx}`}
              onClick={() => onInspectImage(img.cameraId, img.dataUrl)}
              style={{
                position: 'relative',
                width: 82,
                height: 60,
                borderRadius: 5,
                overflow: 'hidden',
                cursor: 'pointer',
                border: '1px solid rgba(148, 163, 184, 0.25)',
                background: '#05080f',
              }}
            >
              <img
                src={img.dataUrl}
                alt={`${img.cameraId} camera`}
                style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
              />
              <span
                className="mono"
                style={{
                  position: 'absolute',
                  bottom: 2,
                  left: 2,
                  padding: '0px 4px',
                  borderRadius: 3,
                  background: 'rgba(5, 8, 16, 0.78)',
                  fontSize: 8.5,
                  color: '#e2e8f0',
                  textTransform: 'uppercase',
                }}
              >
                {img.cameraId}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Assistant Thought */}
      <div style={{ fontSize: 11, color: '#e2e8f0', lineHeight: 1.4 }}>{entry.thought}</div>

      {/* Tool Calls & Results */}
      {entry.toolCalls.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {entry.toolCalls.map((tc, i) => {
            const isOpen = expandedTool === i;
            return (
              <div
                key={`${tc.name}-${i}`}
                style={{
                  borderRadius: 5,
                  border: tc.ok
                    ? '1px solid rgba(56, 189, 248, 0.22)'
                    : '1px solid rgba(244, 63, 94, 0.45)',
                  background: 'rgba(9, 13, 22, 0.78)',
                  overflow: 'hidden',
                }}
              >
                <button
                  type="button"
                  onClick={() => setExpandedTool(isOpen ? null : i)}
                  style={{
                    width: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 6,
                    padding: '4px 7px',
                    background: 'transparent',
                    border: 'none',
                    color: tc.ok ? '#7dd3fc' : '#fda4af',
                    fontSize: 10.5,
                  }}
                >
                  <span
                    className="mono"
                    style={{
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                      textAlign: 'left',
                    }}
                  >
                    {tc.name}({formatCompactArgs(tc.args)})
                  </span>
                  <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)', flexShrink: 0 }}>
                    {tc.durationMs}ms
                  </span>
                </button>
                {isOpen && (
                  <pre
                    className="mono"
                    style={{
                      margin: 0,
                      padding: '5px 7px',
                      borderTop: '1px solid var(--border-subtle)',
                      fontSize: 9.5,
                      color: '#94a3b8',
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      maxHeight: 140,
                      overflowY: 'auto',
                    }}
                  >
                    {JSON.stringify(tc.result, null, 2)}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

function formatCompactArgs(args: Record<string, unknown>): string {
  const entries = Object.entries(args);
  if (entries.length === 0) return '';
  return entries
    .map(([k, v]) => {
      if (typeof v === 'number') return `${k}:${Math.round(v * 100) / 100}`;
      if (typeof v === 'string') return `${k}:"${v.length > 18 ? v.slice(0, 18) + '…' : v}"`;
      if (Array.isArray(v)) return `${k}:[${v.join(',')}]`;
      return `${k}:${String(v)}`;
    })
    .join(', ');
}

const fieldLabelStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 3,
  fontSize: 10,
  color: 'var(--text-secondary)',
};

const miniPresetBtnStyle: React.CSSProperties = {
  padding: '2px 6px',
  borderRadius: 4,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(30, 41, 59, 0.75)',
  color: '#cbd5e1',
  fontSize: 10,
};
