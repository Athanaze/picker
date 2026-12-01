# Local RTX 3070 Real-Time AI Sim-to-Real Server

Geometry-locked Depth-Conditioned photorealism enhancement server for **Raspberry Harvest Sim**, tuned for local 8 GB VRAM NVIDIA GPUs (benchmarked on **NVIDIA GeForce RTX 3070 Laptop GPU, 8192 MiB / 7894 MiB usable VRAM, 40–55W TDP**).

## Architecture

- **Photorealistic SD 1.5 Backbone (FP16)**: `SG161222/Realistic_Vision_V5.1_noVAE`
- **Geometry Lock (Depth ControlNet, FP16)**: `lllyasviel/control_v11f1p_sd15_depth` — consumes the pixel-aligned linearized Depth PNG (`near = white`, `far = black`) exported by `OpticalCameraRig.ts`, locking every raspberry drupelet, cane, SO-101 arm link, HarvestBin, and Amazing Hand fingertip to simulator ground truth.
- **Real-Time Consistency Sampler**: `latent-consistency/lcm-lora-sdv1-5` fused directly into the FP16 UNet weights + `LCMScheduler` (`4` actual denoising steps in `fast` mode, `7` actual denoising steps in `quality` mode), with deterministic CUDA seed for zero temporal flicker.
- **RTX 3070 Optimizations**:
  - 100% GPU residency in true FP16 (`unet`, `controlnet`, `vae`, `text_encoder` verified FP16 after LoRA fusion & `from_pipe`)
  - NHWC `channels_last` layout for Ampere Tensor Cores + PyTorch SDPA + TF32 matmul + VAE slicing
  - 16-entry LRU CLIP prompt-embedding cache (skips CLIP text encoding on repeated frames)
  - Cache-first offline model loader (`local_files_only=True` before network fallback)
  - Shared zero-extra-VRAM RGB-only fallback pipeline when `depth` is omitted

## Measured RTX 3070 Laptop GPU Benchmarks (`512×384`)

| Mode / Configuration | Denoise Steps | Depth Lock | Steady-State Avg | Min Latency | Peak VRAM | Determinism (`seed=42`) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `fast` (`strength=0.28, cn=0.92, cfg=1.0`) | 4 | Yes | **612.8 ms** | **555 ms** | **3,592 / 7,894 MiB** | `maxDiff = 0` |
| `fast` (`strength=0.28, cn=0.92, cfg=1.2`) | 4 | Yes | **621.8 ms** | **607 ms** | **3,592 / 7,894 MiB** | `maxDiff = 0` |
| `fast` (Frontend defaults `s=0.36, cn=0.88, cfg=1.5`) | 4 | Yes | **660.0 ms** | **607 ms** | **3,592 / 7,894 MiB** | `maxDiff = 0` |
| `quality` (`strength=0.28, cn=0.92, cfg=1.2`) | 7 | Yes | **948.4 ms** | **916 ms** | **3,592 / 7,894 MiB** | `maxDiff = 0` |
| `fast` RGB-only fallback (no depth PNG) | 4 | No | **497 ms** | **449 ms** | **3,592 / 7,894 MiB** | `maxDiff = 0` |

- **Idle VRAM after warmup**: `3,052 MiB / 7,894 MiB` (38.7%)
- **Peak VRAM under inference**: `3,592 MiB / 7,894 MiB` (45.5%, >4.3 GB free headroom)
- **Cached offline boot + dual-batch warmup**: `~24 s`

## Quick Start

```bash
./neural-server/run.sh
```

The server binds to `http://127.0.0.1:8188` with CORS (`*`) enabled so the Vite frontend (`http://localhost:5173` or any local QA port) connects immediately.

Stop cleanly with `Ctrl+C` or `SIGTERM`.

Custom host/port/model overrides:
```bash
./neural-server/run.sh --host 127.0.0.1 --port 8188
# or env vars: SIM2REAL_HOST, SIM2REAL_PORT, SIM2REAL_MODEL_ID
```

## HTTP API Contract

### `GET /health`

Responds immediately even during startup (`loading: true, ready: false`), then transitions to `ready: true`:

```json
{
  "ok": true,
  "ready": true,
  "loading": false,
  "error": null,
  "gpu": "NVIDIA GeForce RTX 3070 Laptop GPU",
  "vramUsedMb": 3052,
  "vramTotalMb": 7894,
  "model": "SG161222/Realistic_Vision_V5.1_noVAE",
  "controlnet": "lllyasviel/control_v11f1p_sd15_depth",
  "lora": "latent-consistency/lcm-lora-sdv1-5",
  "modes": ["fast", "quality"],
  "defaultParams": {
    "mode": "fast",
    "strength": 0.28,
    "controlnetWeight": 0.92,
    "guidanceScale": 1.2,
    "seed": 42
  }
}
```

### `POST /api/sim2real`

Request JSON (accepts base64 data URLs or raw base64; also accepts `image_url` and `control_image_url` aliases):
```json
{
  "rgb": "data:image/png;base64,...",
  "depth": "data:image/png;base64,...",
  "mode": "fast",
  "strength": 0.28,
  "controlnetWeight": 0.92,
  "guidanceScale": 1.2,
  "seed": 42,
  "prompt": "...",
  "negativePrompt": "..."
}
```

Response JSON:
```json
{
  "enhancedBase64": "...",
  "dataUrl": "data:image/png;base64,...",
  "latencyMs": 612,
  "steps": 4,
  "mode": "fast",
  "usedDepth": true,
  "strength": 0.28,
  "controlnetWeight": 0.92,
  "seed": 42,
  "vramUsedMb": 3592,
  "vramTotalMb": 7894,
  "gpu": "NVIDIA GeForce RTX 3070 Laptop GPU",
  "model": "SG161222/Realistic_Vision_V5.1_noVAE"
}
```
