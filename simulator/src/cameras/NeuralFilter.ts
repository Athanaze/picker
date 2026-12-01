import {
  DEFAULT_NEURAL_FILTER_CONFIG,
  type NeuralFilterBackend,
  type NeuralFilterConfig,
  type NeuralFilterMode,
  type OpticalCameraId,
} from '../types/sim';

const STORAGE_KEY = 'raspberry_harvest_sim_neural_filter_v3';

export interface NeuralFilterExtendedConfig extends NeuralFilterConfig {
  lockSeed: boolean;
  negativePrompt: string;
  autoRefresh: boolean;
}

export const DEFAULT_EXTENDED_NEURAL_CONFIG: NeuralFilterExtendedConfig = {
  ...DEFAULT_NEURAL_FILTER_CONFIG,
  prompt:
    'RAW candid DSLR macro photograph of a sunlit organic raspberry farm, dense clustered velvety crimson and peach drupelet raspberries, deeply veined matte green Rubus leaves, matte 3D-printed black robotic arm, smooth matte blue-teal silicone robotic fingertips, empty clean dark foam plastic crate, natural dappled daylight, realistic depth of field',
  negativePrompt:
    'cgi, 3d render, plastic, glossy, cartoon, painting, leaf texture on robot, veined fingers, berries inside crate, extra berries, distorted fingers, blurry, oversaturated, neon, artifacts',
  strength: 0.28,
  controlnetWeight: 0.92,
  guidanceScale: 1.15,
  autoRefresh: DEFAULT_NEURAL_FILTER_CONFIG.autoRefresh ?? false,
  lockSeed: true,
};

export const NEURAL_BACKEND_PRESETS: Record<
  NeuralFilterBackend,
  { label: string; endpointUrl: string; hint: string }
> = {
  streamdiffusion: {
    label: 'Local RTX 3070 Sim2Real (LCM + Depth CN)',
    endpointUrl: 'http://127.0.0.1:8188/api/sim2real',
    hint: 'Local RTX 3070 FastAPI Depth-ControlNet + LCM-LoRA server (./neural-server/run.sh)',
  },
  comfyui: {
    label: 'ComfyUI Depth-ControlNet',
    endpointUrl: 'http://127.0.0.1:8188/api/sim2real',
    hint: 'Local ComfyUI bridge accepting RGB + linearized depth PNG',
  },
  cosmos: {
    label: 'NVIDIA Cosmos-Transfer',
    endpointUrl: 'http://127.0.0.1:8080/v1/transfer',
    hint: 'Cosmos-Transfer Depth+RGB sim-to-real world-model endpoint',
  },
  fal: {
    label: 'fal.ai Depth img2img',
    endpointUrl: 'https://fal.run/fal-ai/flux-controlnet-depth',
    hint: 'Cloud fast diffusion depth-controlnet (requires API Key)',
  },
  custom: {
    label: 'Custom HTTP Endpoint',
    endpointUrl: 'http://127.0.0.1:8188/api/sim2real',
    hint: 'Any custom POST JSON endpoint returning { dataUrl } or { enhancedBase64 }',
  },
};

export interface NeuralHealthStatus {
  checked: boolean;
  online: boolean;
  ready: boolean;
  loading: boolean;
  gpu: string | null;
  vramUsedMb: number | null;
  vramTotalMb: number | null;
  model: string | null;
  controlnet: string | null;
  lora: string | null;
  modes: string[];
  error: string | null;
  checkedAtMs: number;
}

export const INITIAL_NEURAL_HEALTH: NeuralHealthStatus = {
  checked: false,
  online: false,
  ready: false,
  loading: false,
  gpu: null,
  vramUsedMb: null,
  vramTotalMb: null,
  model: null,
  controlnet: null,
  lora: null,
  modes: ['fast', 'quality'],
  error: null,
  checkedAtMs: 0,
};

export interface NeuralFilterResult {
  cameraId: OpticalCameraId;
  rawDataUrl: string;
  depthDataUrl?: string;
  enhancedDataUrl: string | null;
  latencyMs: number;
  serverLatencyMs?: number;
  steps?: number;
  gpu?: string | null;
  vramUsedMb?: number | null;
  model?: string | null;
  seedUsed?: number;
  modeUsed?: NeuralFilterMode;
  error: string | null;
  timestampMs: number;
}

export interface NeuralFilterState {
  config: NeuralFilterExtendedConfig;
  health: NeuralHealthStatus;
  checkingHealth: boolean;
  busy: boolean;
  lastResult: NeuralFilterResult | null;
  lastError: string | null;
}

export type NeuralFilterListener = (state: NeuralFilterState) => void;

function loadStoredNeuralConfig(): NeuralFilterExtendedConfig {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_EXTENDED_NEURAL_CONFIG };
    const parsed = JSON.parse(raw) as Partial<NeuralFilterExtendedConfig>;
    return { ...DEFAULT_EXTENDED_NEURAL_CONFIG, ...parsed };
  } catch {
    return { ...DEFAULT_EXTENDED_NEURAL_CONFIG };
  }
}

function normalizeImageDataUrl(raw: string): string {
  if (raw.startsWith('data:image/')) return raw;
  if (raw.startsWith('http://') || raw.startsWith('https://')) return raw;
  return `data:image/png;base64,${raw}`;
}

function resolveHealthUrl(endpointUrl: string): string {
  try {
    const u = new URL(endpointUrl.trim());
    return `${u.origin}/health`;
  } catch {
    return 'http://127.0.0.1:8188/health';
  }
}

/**
 * Pluggable AI Sim-to-Real Neural Photorealism Filter Client.
 * Talks natively to our local RTX 3070 Depth-ControlNet + LCM-LoRA server
 * (`http://127.0.0.1:8188/api/sim2real` + `GET /health`), ComfyUI, Cosmos-Transfer,
 * fal.ai, or any custom HTTP img2img+depth endpoint.
 */
export class NeuralFilterClient {
  private config: NeuralFilterExtendedConfig;
  private health: NeuralHealthStatus = { ...INITIAL_NEURAL_HEALTH };
  private checkingHealth = false;
  private busy = false;
  private lastResult: NeuralFilterResult | null = null;
  private lastError: string | null = null;
  private readonly listeners = new Set<NeuralFilterListener>();

  constructor() {
    this.config = loadStoredNeuralConfig();
  }

  public subscribe(listener: NeuralFilterListener): () => void {
    this.listeners.add(listener);
    listener(this.getState());
    return () => {
      this.listeners.delete(listener);
    };
  }

  public getState(): NeuralFilterState {
    return {
      config: { ...this.config },
      health: { ...this.health, modes: [...this.health.modes] },
      checkingHealth: this.checkingHealth,
      busy: this.busy,
      lastResult: this.lastResult ? { ...this.lastResult } : null,
      lastError: this.lastError,
    };
  }

  public getConfig(): NeuralFilterExtendedConfig {
    return { ...this.config };
  }

  public setConfig(patch: Partial<NeuralFilterExtendedConfig>): void {
    this.config = { ...this.config, ...patch };
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.config));
    } catch {
      // ignore storage quota errors
    }
    this.emit();
  }

  public switchBackend(backend: NeuralFilterBackend): void {
    const preset = NEURAL_BACKEND_PRESETS[backend];
    this.setConfig({
      backend,
      endpointUrl: preset.endpointUrl,
    });
  }

  private emit(): void {
    const snap = this.getState();
    for (const fn of this.listeners) {
      fn(snap);
    }
  }

  /**
   * Probes `GET /health` on the configured neural server to populate live GPU/VRAM/ready status.
   */
  public async checkHealth(signal?: AbortSignal): Promise<NeuralHealthStatus> {
    if (this.checkingHealth) return { ...this.health };
    this.checkingHealth = true;
    this.emit();

    const timeoutController = new AbortController();
    const timeoutId = setTimeout(() => timeoutController.abort(), 2800);
    const onExternalAbort = () => timeoutController.abort();
    signal?.addEventListener('abort', onExternalAbort, { once: true });

    try {
      const healthUrl = resolveHealthUrl(this.config.endpointUrl);
      const res = await fetch(healthUrl, {
        method: 'GET',
        cache: 'no-store',
        signal: timeoutController.signal,
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as Record<string, unknown>;
      const ok = Boolean(data.ok ?? true);
      const ready = Boolean(data.ready ?? ok);
      this.health = {
        checked: true,
        online: ok,
        ready,
        loading: Boolean(data.loading ?? false),
        gpu: typeof data.gpu === 'string' ? data.gpu : null,
        vramUsedMb: Number.isFinite(Number(data.vramUsedMb)) ? Number(data.vramUsedMb) : null,
        vramTotalMb: Number.isFinite(Number(data.vramTotalMb)) ? Number(data.vramTotalMb) : null,
        model: typeof data.model === 'string' ? data.model : null,
        controlnet: typeof data.controlnet === 'string' ? data.controlnet : null,
        lora: typeof data.lora === 'string' ? data.lora : null,
        modes: Array.isArray(data.modes)
          ? (data.modes as unknown[]).map((m) => String(m))
          : ['fast', 'quality'],
        error: null,
        checkedAtMs: Date.now(),
      };
      return { ...this.health };
    } catch (err) {
      this.health = {
        ...INITIAL_NEURAL_HEALTH,
        checked: true,
        online: false,
        ready: false,
        error: err instanceof Error ? err.message : 'Offline',
        checkedAtMs: Date.now(),
      };
      return { ...this.health };
    } finally {
      clearTimeout(timeoutId);
      signal?.removeEventListener('abort', onExternalAbort);
      this.checkingHealth = false;
      this.emit();
    }
  }

  /**
   * Sends a synchronized RGB + optional linearized Depth PNG to the configured
   * neural photorealism backend and returns the enhanced data URL & latency.
   */
  public async enhanceFrame(
    cameraId: OpticalCameraId,
    rawDataUrl: string,
    depthDataUrl?: string,
    signal?: AbortSignal,
  ): Promise<NeuralFilterResult> {
    const startMs = performance.now();
    this.busy = true;
    this.lastError = null;
    this.emit();

    const timeoutController = new AbortController();
    const timeoutId = setTimeout(() => timeoutController.abort(), 30000);
    const onExternalAbort = () => timeoutController.abort();
    signal?.addEventListener('abort', onExternalAbort, { once: true });

    const seedUsed = this.config.lockSeed
      ? Math.max(0, Math.round(this.config.seed))
      : Math.floor(Math.random() * 1_000_000);
    const modeUsed = this.config.mode;

    try {
      const url = this.config.endpointUrl.trim();
      if (!url) {
        throw new Error('Neural filter endpoint URL is empty.');
      }

      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
      };
      if (this.config.apiKey.trim()) {
        headers.Authorization =
          this.config.backend === 'fal'
            ? `Key ${this.config.apiKey.trim()}`
            : `Bearer ${this.config.apiKey.trim()}`;
      }

      const body: Record<string, unknown> = {
        backend: this.config.backend,
        cameraId,
        rgb: rawDataUrl,
        image_url: rawDataUrl,
        prompt: this.config.prompt,
        negativePrompt: this.config.negativePrompt,
        strength: this.config.strength,
        controlnetWeight: this.config.controlnetWeight,
        guidanceScale: this.config.guidanceScale,
        mode: modeUsed,
        seed: seedUsed,
      };
      if (this.config.sendDepth && depthDataUrl) {
        body.depth = depthDataUrl;
        body.control_image_url = depthDataUrl;
      }

      const res = await fetch(url, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
        signal: timeoutController.signal,
      });

      if (!res.ok) {
        const errText = await res.text().catch(() => '');
        throw new Error(`HTTP ${res.status}: ${errText.slice(0, 180) || res.statusText}`);
      }

      const data = (await res.json()) as Record<string, unknown>;
      const rawOutput =
        (typeof data.dataUrl === 'string' && data.dataUrl) ||
        (typeof data.enhancedBase64 === 'string' && data.enhancedBase64) ||
        (typeof data.image === 'string' && data.image) ||
        (typeof data.image_base64 === 'string' && data.image_base64) ||
        (typeof data.output === 'string' && data.output) ||
        (Array.isArray(data.images) &&
        data.images[0] &&
        typeof (data.images[0] as Record<string, unknown>).url === 'string'
          ? String((data.images[0] as Record<string, unknown>).url)
          : null);

      if (!rawOutput) {
        throw new Error('Endpoint responded 200 OK but returned no dataUrl / enhancedBase64 field.');
      }

      const serverLatencyMs = Number.isFinite(Number(data.latencyMs))
        ? Math.round(Number(data.latencyMs))
        : undefined;
      const steps = Number.isFinite(Number(data.steps)) ? Number(data.steps) : undefined;
      const gpu = typeof data.gpu === 'string' ? data.gpu : this.health.gpu;
      const vramUsedMb = Number.isFinite(Number(data.vramUsedMb))
        ? Number(data.vramUsedMb)
        : this.health.vramUsedMb;
      const model = typeof data.model === 'string' ? data.model : this.health.model;

      // Refresh online health fields seamlessly from response
      this.health = {
        ...this.health,
        checked: true,
        online: true,
        ready: true,
        gpu: gpu ?? this.health.gpu,
        vramUsedMb: vramUsedMb ?? this.health.vramUsedMb,
        model: model ?? this.health.model,
        error: null,
        checkedAtMs: Date.now(),
      };

      const result: NeuralFilterResult = {
        cameraId,
        rawDataUrl,
        depthDataUrl,
        enhancedDataUrl: normalizeImageDataUrl(rawOutput),
        latencyMs: Math.round(performance.now() - startMs),
        serverLatencyMs,
        steps,
        gpu,
        vramUsedMb,
        model,
        seedUsed,
        modeUsed,
        error: null,
        timestampMs: Date.now(),
      };
      this.lastResult = result;
      this.lastError = null;
      return result;
    } catch (err) {
      const msg =
        err instanceof DOMException && err.name === 'AbortError'
          ? 'Neural filter request timed out or cancelled.'
          : err instanceof Error
            ? err.message
            : String(err);
      const result: NeuralFilterResult = {
        cameraId,
        rawDataUrl,
        depthDataUrl,
        enhancedDataUrl: null,
        latencyMs: Math.round(performance.now() - startMs),
        seedUsed,
        modeUsed,
        error: msg,
        timestampMs: Date.now(),
      };
      this.lastResult = result;
      this.lastError = msg;
      return result;
    } finally {
      clearTimeout(timeoutId);
      signal?.removeEventListener('abort', onExternalAbort);
      this.busy = false;
      this.emit();
    }
  }
}

let sharedNeuralFilter: NeuralFilterClient | null = null;

export function getSharedNeuralFilter(): NeuralFilterClient {
  if (!sharedNeuralFilter) {
    sharedNeuralFilter = new NeuralFilterClient();
  }
  return sharedNeuralFilter;
}

export function createNeuralFilterClient(): NeuralFilterClient {
  return new NeuralFilterClient();
}
