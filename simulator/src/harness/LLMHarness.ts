import {
  type HarnessStatus,
  type HarnessTraceEntry,
  type LLMConfig,
  type LLMProvider,
  type OpticalCameraId,
  type SimController,
  type ToolCallRecord,
} from '../types/sim';
import { getSharedNeuralFilter } from '../cameras/NeuralFilter';
import { AutonomousDemo } from './AutonomousDemo';
import {
  buildJsonFallbackAddendum,
  DEFAULT_SYSTEM_PROMPT,
  DEFAULT_TASK_PROMPT,
  HARNESS_TOOLS,
} from './PromptTemplates';
import { buildTelemetryPayload, sleepAbortable, ToolExecutor } from './ToolExecutor';

const STORAGE_KEY = 'raspberry_harvest_sim_llm_config_v1';

export const PROVIDER_DEFAULTS: Record<
  LLMProvider,
  { label: string; baseUrl: string; model: string; placeholderKey: string }
> = {
  openai: {
    label: 'OpenAI / Compatible (Ollama, LM Studio, OpenRouter, vLLM)',
    baseUrl: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
    placeholderKey: 'sk-... (leave empty for local Ollama / LM Studio)',
  },
  gemini: {
    label: 'Google Gemini Multimodal API',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
    model: 'gemini-2.5-flash',
    placeholderKey: 'AIza...',
  },
  anthropic: {
    label: 'Anthropic Claude Vision API',
    baseUrl: 'https://api.anthropic.com/v1',
    model: 'claude-3-7-sonnet-latest',
    placeholderKey: 'sk-ant-...',
  },
};

export function createDefaultLLMConfig(): LLMConfig {
  return {
    provider: 'openai',
    baseUrl: PROVIDER_DEFAULTS.openai.baseUrl,
    model: PROVIDER_DEFAULTS.openai.model,
    apiKey: '',
    systemPrompt: DEFAULT_SYSTEM_PROMPT,
    taskPrompt: DEFAULT_TASK_PROMPT,
    maxSteps: 16,
    stepDelayMs: 350,
    camerasToSend: ['wrist', 'mast'],
  };
}

function loadStoredConfig(): LLMConfig {
  const defaults = createDefaultLLMConfig();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as Partial<LLMConfig>;
    return {
      ...defaults,
      ...parsed,
      camerasToSend:
        Array.isArray(parsed.camerasToSend) && parsed.camerasToSend.length > 0
          ? parsed.camerasToSend
          : defaults.camerasToSend,
    };
  } catch {
    return defaults;
  }
}

interface ParsedLLMResponse {
  thought: string;
  toolCalls: Array<{ name: string; args: Record<string, unknown> }>;
}

interface ConversationTurn {
  role: 'user' | 'assistant';
  text: string;
  images?: Array<{ cameraId: OpticalCameraId; dataUrl: string }>;
}

function stripDataUrlPrefix(dataUrl: string): { mimeType: string; base64: string } {
  const match = /^data:([^;]+);base64,(.*)$/.exec(dataUrl);
  if (!match) {
    return { mimeType: 'image/jpeg', base64: dataUrl };
  }
  return { mimeType: match[1], base64: match[2] };
}

function tryParseJsonToolFallback(text: string): ParsedLLMResponse | null {
  const trimmed = text.trim();
  if (!trimmed) return null;

  // Look for fenced ```json ... ``` or raw JSON object containing tool_calls / tool
  const fenceMatch = /```(?:json)?\s*([\s\S]*?)```/i.exec(trimmed);
  const candidate = fenceMatch ? fenceMatch[1].trim() : trimmed;
  const startIdx = candidate.indexOf('{');
  const endIdx = candidate.lastIndexOf('}');
  if (startIdx < 0 || endIdx <= startIdx) return null;

  try {
    const parsed = JSON.parse(candidate.slice(startIdx, endIdx + 1)) as Record<
      string,
      unknown
    >;
    const thought =
      typeof parsed.thought === 'string'
        ? parsed.thought
        : typeof parsed.reasoning === 'string'
          ? parsed.reasoning
          : '';
    const calls: Array<{ name: string; args: Record<string, unknown> }> = [];

    if (Array.isArray(parsed.tool_calls)) {
      for (const tc of parsed.tool_calls) {
        if (tc && typeof tc === 'object') {
          const rec = tc as Record<string, unknown>;
          const fn = (rec.function as Record<string, unknown> | undefined) ?? rec;
          if (typeof fn.name === 'string') {
            let argsObj: Record<string, unknown> = {};
            if (typeof fn.arguments === 'string') {
              try {
                argsObj = JSON.parse(fn.arguments) as Record<string, unknown>;
              } catch {
                argsObj = {};
              }
            } else if (fn.arguments && typeof fn.arguments === 'object') {
              argsObj = fn.arguments as Record<string, unknown>;
            } else if (rec.args && typeof rec.args === 'object') {
              argsObj = rec.args as Record<string, unknown>;
            }
            calls.push({ name: fn.name, args: argsObj });
          }
        }
      }
    } else if (typeof parsed.tool === 'string') {
      calls.push({
        name: parsed.tool,
        args: (parsed.arguments ?? parsed.args ?? {}) as Record<string, unknown>,
      });
    }

    if (calls.length > 0 || thought) {
      return { thought: thought || 'Parsed JSON action.', toolCalls: calls };
    }
  } catch {
    // Not JSON
  }
  return null;
}

export type HarnessListener = (state: {
  status: HarnessStatus;
  trace: HarnessTraceEntry[];
  config: LLMConfig;
}) => void;

/**
 * Dedicated Multi-Provider Vision-LLM Robotic Control Harness + Built-in Autonomous Demo.
 * Supports OpenAI-compatible (GPT-4o, OpenRouter, Ollama, LM Studio, vLLM),
 * Google Gemini Multimodal API, and Anthropic Claude Messages API.
 */
export class LLMHarness {
  private readonly controller: SimController;
  private readonly executor: ToolExecutor;
  private readonly demo: AutonomousDemo;

  private config: LLMConfig;
  private trace: HarnessTraceEntry[] = [];
  private history: ConversationTurn[] = [];
  private status: HarnessStatus = {
    running: false,
    mode: 'idle',
    stepCount: 0,
    lastError: null,
    statusText: 'Ready — Run Harvest Demo or connect a Vision-LLM',
  };

  private abortController: AbortController | null = null;
  private readonly listeners = new Set<HarnessListener>();

  constructor(controller: SimController) {
    this.controller = controller;
    this.executor = new ToolExecutor(controller);
    this.demo = new AutonomousDemo(controller, this.executor);
    this.config = loadStoredConfig();
  }

  /**
   * Registers this harness with SimController inside a React useEffect (never during render)
   * so React 19 StrictMode never triggers render-time state updates or dual-instance races.
   */
  public attachToController(): void {
    this.controller.setHarnessCallbacks?.({
      runDemo: (targetPickCount?: number) => this.runAutonomousDemo(targetPickCount ?? 2),
      pickBerryById: (berryId: string) => this.pickBerryById(berryId),
      stop: () => this.stop(),
      getStatus: () => this.getStatus(),
      getTrace: () => this.getTrace(),
    });
  }

  public subscribe(listener: HarnessListener): () => void {
    this.listeners.add(listener);
    listener({
      status: this.getStatus(),
      trace: this.getTrace(),
      config: this.getConfig(),
    });
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(): void {
    const payload = {
      status: this.getStatus(),
      trace: this.getTrace(),
      config: this.getConfig(),
    };
    for (const listener of this.listeners) {
      listener(payload);
    }
  }

  public getConfig(): LLMConfig {
    return { ...this.config, camerasToSend: [...this.config.camerasToSend] };
  }

  public setConfig(partial: Partial<LLMConfig>): void {
    const next: LLMConfig = {
      ...this.config,
      ...partial,
      camerasToSend: partial.camerasToSend
        ? [...partial.camerasToSend]
        : [...this.config.camerasToSend],
    };
    this.config = next;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.config));
    } catch {
      // Ignore storage quota / privacy mode errors
    }
    this.emit();
  }

  public switchProvider(provider: LLMProvider): void {
    const defaults = PROVIDER_DEFAULTS[provider];
    this.setConfig({
      provider,
      baseUrl: defaults.baseUrl,
      model: defaults.model,
    });
  }

  public getStatus(): HarnessStatus {
    return { ...this.status };
  }

  public getTrace(): HarnessTraceEntry[] {
    return [...this.trace];
  }

  public clearTrace(): void {
    this.trace = [];
    this.history = [];
    this.status = {
      ...this.status,
      stepCount: 0,
      lastError: null,
      statusText: this.status.running
        ? this.status.statusText
        : 'Trace cleared — Ready',
    };
    this.emit();
  }

  public stop(): void {
    if (this.abortController) {
      this.abortController.abort();
      this.abortController = null;
    }
    // Always stop mobile base velocity immediately on abort
    this.controller.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 }, 0);
    if (this.status.running) {
      this.status = {
        ...this.status,
        running: false,
        mode: 'idle',
        statusText: 'Stopped by user',
      };
      this.emit();
    }
  }

  private pushTrace(entry: HarnessTraceEntry): void {
    this.trace = [...this.trace.slice(-49), entry];
    this.emit();
  }

  /**
   * Runs the built-in Zero-API-Key Closed-Loop Autonomous Harvest Demo (default 2 berries).
   */
  public async runAutonomousDemo(targetPickCount = 2): Promise<void> {
    await this.runDemoInternal(targetPickCount, undefined);
  }

  /**
   * Click-to-pick helper: runs a single closed-loop autonomous pick targeting one user-selected berry.
   */
  public async pickBerryById(berryId: string): Promise<void> {
    await this.runDemoInternal(1, berryId);
  }

  private async runDemoInternal(
    targetPickCount: number,
    specificBerryId?: string,
  ): Promise<void> {
    if (this.status.running) {
      this.stop();
    }

    const ac = new AbortController();
    this.abortController = ac;
    this.trace = [];
    this.history = [];
    this.status = {
      running: true,
      mode: 'demo',
      stepCount: 0,
      lastError: null,
      statusText: specificBerryId
        ? `Picking selected berry ${specificBerryId}...`
        : `Starting ${targetPickCount}-berry Autonomous Harvest Demo...`,
    };
    this.emit();

    try {
      await this.demo.run(
        {
          onTraceEntry: (entry) => this.pushTrace(entry),
          onStatus: (statusText, stepCount) => {
            this.status = {
              ...this.status,
              statusText,
              stepCount,
            };
            this.emit();
          },
        },
        ac.signal,
        targetPickCount,
        specificBerryId,
      );

      if (!ac.signal.aborted) {
        const snap = this.controller.getState();
        this.status = {
          running: false,
          mode: 'idle',
          stepCount: this.status.stepCount,
          lastError: null,
          statusText: `Demo done — ${snap.harvest.binnedCount} berry(s) binned (${Math.round(snap.harvest.averageQuality)}% quality)`,
        };
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          statusText: 'Demo stopped',
        };
      } else {
        const msg = err instanceof Error ? err.message : String(err);
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          lastError: msg,
          statusText: `Demo error: ${msg}`,
        };
      }
    } finally {
      if (this.abortController === ac) {
        this.abortController = null;
      }
      this.emit();
    }
  }

  /**
   * Starts the multi-step Vision-LLM control loop against the configured provider.
   */
  public async startLLMLoop(): Promise<void> {
    if (this.status.running) return;
    const ac = new AbortController();
    this.abortController = ac;
    this.history = [];

    this.status = {
      running: true,
      mode: 'llm',
      stepCount: 0,
      lastError: null,
      statusText: `Starting ${this.config.provider} (${this.config.model}) loop...`,
    };
    this.emit();

    try {
      for (let i = 0; i < this.config.maxSteps; i++) {
        if (ac.signal.aborted) break;
        const finished = await this.executeOneLLMStep(ac.signal);
        if (finished || ac.signal.aborted) break;
        await sleepAbortable(this.config.stepDelayMs, ac.signal);
      }

      if (!ac.signal.aborted) {
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          statusText:
            this.status.statusText.startsWith('Finished')
              ? this.status.statusText
              : `Completed ${this.status.stepCount} LLM step(s)`,
        };
      }
    } catch (err) {
      if (!(err instanceof DOMException && err.name === 'AbortError')) {
        const msg = err instanceof Error ? err.message : String(err);
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          lastError: msg,
          statusText: `LLM Error: ${msg}`,
        };
      }
    } finally {
      if (this.abortController === ac) {
        this.abortController = null;
      }
      this.emit();
    }
  }

  /**
   * Executes a single Vision-LLM perception -> reasoning -> tool action step.
   */
  public async stepLLMOnce(): Promise<void> {
    if (this.status.running) return;
    const ac = new AbortController();
    this.abortController = ac;

    this.status = {
      ...this.status,
      running: true,
      mode: 'llm',
      lastError: null,
      statusText: `Stepping ${this.config.provider} (${this.config.model})...`,
    };
    this.emit();

    try {
      await this.executeOneLLMStep(ac.signal);
      if (!ac.signal.aborted) {
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          statusText: `Step ${this.status.stepCount} complete`,
        };
      }
    } catch (err) {
      if (!(err instanceof DOMException && err.name === 'AbortError')) {
        const msg = err instanceof Error ? err.message : String(err);
        this.status = {
          ...this.status,
          running: false,
          mode: 'idle',
          lastError: msg,
          statusText: `LLM Error: ${msg}`,
        };
      }
    } finally {
      if (this.abortController === ac) {
        this.abortController = null;
      }
      this.emit();
    }
  }

  private async executeOneLLMStep(signal: AbortSignal): Promise<boolean> {
    const stepNum = this.status.stepCount + 1;
    this.status = {
      ...this.status,
      stepCount: stepNum,
      statusText: `Step ${stepNum}: Capturing optical cameras & calling ${this.config.model}...`,
    };
    this.emit();

    // 1. Capture live optical camera feeds (+ optional AI Neural Sim-to-Real enhancement)
    const camIds: OpticalCameraId[] =
      this.config.camerasToSend.length > 0
        ? this.config.camerasToSend
        : ['wrist', 'mast'];
    const neuralFilter = getSharedNeuralFilter();
    const neuralCfg = neuralFilter.getConfig();
    const useNeural = neuralCfg.enabled && neuralCfg.applyToLLM;

    const capturedImages: Array<{ cameraId: OpticalCameraId; dataUrl: string }> = [];
    for (const id of camIds) {
      const shot = this.controller.captureCamera(id, 'image/jpeg', useNeural && neuralCfg.sendDepth);
      let finalUrl = shot.dataUrl;
      if (useNeural) {
        const enhanced = await neuralFilter.enhanceFrame(
          id,
          shot.dataUrl,
          shot.depthDataUrl,
          signal,
        );
        if (enhanced.enhancedDataUrl) {
          finalUrl = enhanced.enhancedDataUrl;
        }
      }
      capturedImages.push({ cameraId: id, dataUrl: finalUrl });
    }

    const snap = this.controller.getState();
    const telemetryJson = JSON.stringify(
      buildTelemetryPayload(snap, {
        arm: this.controller.getRigidCollisionState?.() ?? null,
        base: this.controller.getBaseCollisionState?.() ?? null,
      }),
    );

    const userPrompt =
      stepNum === 1
        ? `TASK: ${this.config.taskPrompt}\n\nCURRENT TELEMETRY:\n${telemetryJson}\n\nAttached optical camera frames: ${camIds.join(', ')}. Choose your next action(s).`
        : `STEP ${stepNum} OBSERVATION.\nCURRENT TELEMETRY:\n${telemetryJson}\n\nAttached optical camera frames: ${camIds.join(', ')}. Continue toward the task goal or call finish_task.`;

    this.history.push({
      role: 'user',
      text: userPrompt,
      images: capturedImages,
    });
    // Keep sliding context window lean (last 6 turns; strip images from older turns)
    if (this.history.length > 8) {
      this.history = this.history.slice(-8);
    }

    // 2. Call the selected Vision-LLM provider
    const parsed = await this.callProvider(signal);

    // 3. Execute returned tool calls cleanly against SimController
    const records: ToolCallRecord[] = [];
    let finished = false;
    let finishSummary = '';

    for (const tc of parsed.toolCalls) {
      if (signal.aborted) break;
      const exec = await this.executor.execute(tc.name, tc.args, signal);
      records.push({
        name: tc.name,
        args: tc.args,
        result: exec.result,
        ok: exec.ok,
        durationMs: exec.durationMs,
      });
      if (exec.capturedImages.length > 0) {
        capturedImages.push(...exec.capturedImages);
      }
      if (exec.finished) {
        finished = true;
        finishSummary = exec.finishSummary ?? 'Mission finished.';
      }
    }

    const assistantSummary =
      `Thought: ${parsed.thought}\nTool results: ` +
      JSON.stringify(records.map((r) => ({ name: r.name, ok: r.ok, result: r.result })));

    this.history.push({ role: 'assistant', text: assistantSummary });

    this.pushTrace({
      id: `llm-${Date.now()}-${stepNum}`,
      step: stepNum,
      timestampMs: Date.now(),
      source: 'llm',
      thought: parsed.thought || '(No reasoning text returned)',
      images: capturedImages,
      toolCalls: records,
      status: records.every((r) => r.ok) ? 'ok' : 'error',
    });

    if (finished) {
      this.status = {
        ...this.status,
        statusText: `Finished: ${finishSummary}`,
      };
      this.emit();
    }

    return finished;
  }

  private async callProvider(signal: AbortSignal): Promise<ParsedLLMResponse> {
    const cfg = this.config;
    if (cfg.provider === 'gemini') {
      return this.callGemini(cfg, signal);
    }
    if (cfg.provider === 'anthropic') {
      return this.callAnthropic(cfg, signal);
    }
    return this.callOpenAICompatible(cfg, signal);
  }

  private async callOpenAICompatible(
    cfg: LLMConfig,
    signal: AbortSignal,
  ): Promise<ParsedLLMResponse> {
    const base = cfg.baseUrl.replace(/\/+$/, '');
    const endpoint = base.endsWith('/chat/completions')
      ? base
      : `${base}/chat/completions`;

    const isLocalEndpoint =
      base.includes('localhost') ||
      base.includes('127.0.0.1') ||
      base.includes('0.0.0.0');

    if (!cfg.apiKey.trim() && !isLocalEndpoint) {
      throw new Error(
        'API key required for cloud OpenAI endpoint (or point Base URL to local Ollama/LM Studio, or click "Run Harvest Demo" for zero-key mode).',
      );
    }

    const messages: Array<Record<string, unknown>> = [
      {
        role: 'system',
        content: cfg.systemPrompt + buildJsonFallbackAddendum(),
      },
    ];

    this.history.forEach((turn, idx) => {
      const isLatestUser = idx === this.history.length - 1 && turn.role === 'user';
      if (turn.role === 'user' && isLatestUser && turn.images && turn.images.length > 0) {
        const content: Array<Record<string, unknown>> = [
          { type: 'text', text: turn.text },
        ];
        for (const img of turn.images) {
          content.push({
            type: 'text',
            text: `[Camera: ${img.cameraId}]`,
          });
          content.push({
            type: 'image_url',
            image_url: { url: img.dataUrl, detail: 'low' },
          });
        }
        messages.push({ role: 'user', content });
      } else {
        messages.push({ role: turn.role, content: turn.text });
      }
    });

    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    if (cfg.apiKey.trim()) {
      headers.Authorization = `Bearer ${cfg.apiKey.trim()}`;
    }

    const body: Record<string, unknown> = {
      model: cfg.model,
      messages,
      temperature: 0.2,
      max_tokens: 900,
      tools: HARNESS_TOOLS.map((t) => ({
        type: 'function',
        function: {
          name: t.name,
          description: t.description,
          parameters: t.parameters,
        },
      })),
      tool_choice: 'auto',
    };

    const res = await fetch(endpoint, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      signal,
    });

    if (!res.ok) {
      const errText = await res.text().catch(() => '');
      throw new Error(`OpenAI API HTTP ${res.status}: ${errText.slice(0, 240)}`);
    }

    const data = (await res.json()) as {
      choices?: Array<{
        message?: {
          content?: string | null;
          tool_calls?: Array<{
            function?: { name?: string; arguments?: string };
          }>;
        };
      }>;
    };

    const msg = data.choices?.[0]?.message;
    const textContent = msg?.content ?? '';
    const nativeCalls: Array<{ name: string; args: Record<string, unknown> }> = [];

    if (Array.isArray(msg?.tool_calls)) {
      for (const tc of msg.tool_calls) {
        const fnName = tc.function?.name;
        if (!fnName) continue;
        let parsedArgs: Record<string, unknown> = {};
        try {
          parsedArgs = tc.function?.arguments
            ? (JSON.parse(tc.function.arguments) as Record<string, unknown>)
            : {};
        } catch {
          parsedArgs = {};
        }
        nativeCalls.push({ name: fnName, args: parsedArgs });
      }
    }

    if (nativeCalls.length > 0) {
      return {
        thought: textContent.trim() || `Invoking ${nativeCalls.map((c) => c.name).join(', ')}`,
        toolCalls: nativeCalls,
      };
    }

    const fallback = tryParseJsonToolFallback(textContent);
    if (fallback) return fallback;

    return { thought: textContent.trim(), toolCalls: [] };
  }

  private async callGemini(
    cfg: LLMConfig,
    signal: AbortSignal,
  ): Promise<ParsedLLMResponse> {
    if (!cfg.apiKey.trim()) {
      throw new Error(
        'Google Gemini API key required (or click "Run Harvest Demo" for zero-key mode).',
      );
    }

    const base = cfg.baseUrl.replace(/\/+$/, '');
    const endpoint = `${base}/models/${encodeURIComponent(cfg.model)}:generateContent?key=${encodeURIComponent(cfg.apiKey.trim())}`;

    const contents = this.history.map((turn, idx) => {
      const isLatestUser = idx === this.history.length - 1 && turn.role === 'user';
      const parts: Array<Record<string, unknown>> = [{ text: turn.text }];
      if (isLatestUser && turn.images) {
        for (const img of turn.images) {
          const { mimeType, base64 } = stripDataUrlPrefix(img.dataUrl);
          parts.push({ text: `[Camera: ${img.cameraId}]` });
          parts.push({ inline_data: { mime_type: mimeType, data: base64 } });
        }
      }
      return {
        role: turn.role === 'assistant' ? 'model' : 'user',
        parts,
      };
    });

    const body = {
      systemInstruction: {
        parts: [{ text: cfg.systemPrompt }],
      },
      contents,
      tools: [
        {
          functionDeclarations: HARNESS_TOOLS.map((t) => ({
            name: t.name,
            description: t.description,
            parameters: t.parameters,
          })),
        },
      ],
      generationConfig: {
        temperature: 0.2,
        maxOutputTokens: 900,
      },
    };

    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });

    if (!res.ok) {
      const errText = await res.text().catch(() => '');
      throw new Error(`Gemini API HTTP ${res.status}: ${errText.slice(0, 240)}`);
    }

    const data = (await res.json()) as {
      candidates?: Array<{
        content?: {
          parts?: Array<{
            text?: string;
            functionCall?: { name?: string; args?: Record<string, unknown> };
          }>;
        };
      }>;
    };

    const parts = data.candidates?.[0]?.content?.parts ?? [];
    const thoughts: string[] = [];
    const toolCalls: Array<{ name: string; args: Record<string, unknown> }> = [];

    for (const part of parts) {
      if (part.text) thoughts.push(part.text);
      if (part.functionCall?.name) {
        toolCalls.push({
          name: part.functionCall.name,
          args: part.functionCall.args ?? {},
        });
      }
    }

    const thought = thoughts.join('\n').trim();
    if (toolCalls.length === 0) {
      const fallback = tryParseJsonToolFallback(thought);
      if (fallback) return fallback;
    }

    return {
      thought: thought || `Invoking ${toolCalls.map((c) => c.name).join(', ')}`,
      toolCalls,
    };
  }

  private async callAnthropic(
    cfg: LLMConfig,
    signal: AbortSignal,
  ): Promise<ParsedLLMResponse> {
    if (!cfg.apiKey.trim()) {
      throw new Error(
        'Anthropic API key required (or click "Run Harvest Demo" for zero-key mode).',
      );
    }

    const base = cfg.baseUrl.replace(/\/+$/, '');
    const endpoint = base.endsWith('/messages') ? base : `${base}/messages`;

    const messages = this.history.map((turn, idx) => {
      const isLatestUser = idx === this.history.length - 1 && turn.role === 'user';
      if (turn.role === 'user' && isLatestUser && turn.images && turn.images.length > 0) {
        const content: Array<Record<string, unknown>> = [
          { type: 'text', text: turn.text },
        ];
        for (const img of turn.images) {
          const { mimeType, base64 } = stripDataUrlPrefix(img.dataUrl);
          content.push({ type: 'text', text: `[Camera: ${img.cameraId}]` });
          content.push({
            type: 'image',
            source: {
              type: 'base64',
              media_type: mimeType,
              data: base64,
            },
          });
        }
        return { role: 'user', content };
      }
      return { role: turn.role, content: turn.text };
    });

    const body = {
      model: cfg.model,
      max_tokens: 900,
      temperature: 0.2,
      system: cfg.systemPrompt,
      tools: HARNESS_TOOLS.map((t) => ({
        name: t.name,
        description: t.description,
        input_schema: t.parameters,
      })),
      messages,
    };

    const res = await fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': cfg.apiKey.trim(),
        'anthropic-version': '2023-06-01',
        'anthropic-dangerous-direct-browser-access': 'true',
      },
      body: JSON.stringify(body),
      signal,
    });

    if (!res.ok) {
      const errText = await res.text().catch(() => '');
      throw new Error(`Anthropic API HTTP ${res.status}: ${errText.slice(0, 240)}`);
    }

    const data = (await res.json()) as {
      content?: Array<{
        type?: string;
        text?: string;
        name?: string;
        input?: Record<string, unknown>;
      }>;
    };

    const blocks = data.content ?? [];
    const thoughts: string[] = [];
    const toolCalls: Array<{ name: string; args: Record<string, unknown> }> = [];

    for (const block of blocks) {
      if (block.type === 'text' && block.text) {
        thoughts.push(block.text);
      } else if (block.type === 'tool_use' && block.name) {
        toolCalls.push({
          name: block.name,
          args: block.input ?? {},
        });
      }
    }

    const thought = thoughts.join('\n').trim();
    if (toolCalls.length === 0) {
      const fallback = tryParseJsonToolFallback(thought);
      if (fallback) return fallback;
    }

    return {
      thought: thought || `Invoking ${toolCalls.map((c) => c.name).join(', ')}`,
      toolCalls,
    };
  }
}

export function createLLMHarness(controller: SimController): LLMHarness {
  return new LLMHarness(controller);
}
