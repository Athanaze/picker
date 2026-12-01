#!/usr/bin/env python3
"""
Local RTX 3070 Real-Time Depth-Conditioned AI Sim-to-Real Server.

Geometry-locked SD 1.5 + Depth ControlNet + LCM-LoRA pipeline optimized for
8 GB VRAM NVIDIA GPUs (FP16, fused LCM-LoRA, PyTorch SDPA, VAE slicing, TF32).

Endpoints (default http://127.0.0.1:8188):
  - GET  /health       -> GPU telemetry, readiness, loaded models, supported modes
  - POST /api/sim2real -> RGB + optional linearized Depth PNG -> Photorealistic PNG
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
import contextlib
from typing import Any, Literal, Optional

import numpy as np
import torch
from diffusers import (
    ControlNetModel,
    LCMScheduler,
    StableDiffusionControlNetImg2ImgPipeline,
    StableDiffusionImg2ImgPipeline,
)
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
import uvicorn

# ---------------------------------------------------------------------------
# Configuration & Tuned Defaults
# ---------------------------------------------------------------------------

DEFAULT_MODEL_ID = os.environ.get(
    "SIM2REAL_MODEL_ID", "SG161222/Realistic_Vision_V5.1_noVAE"
)
DEFAULT_CONTROLNET_ID = os.environ.get(
    "SIM2REAL_CONTROLNET_ID", "lllyasviel/control_v11f1p_sd15_depth"
)
DEFAULT_LORA_ID = os.environ.get(
    "SIM2REAL_LORA_ID", "latent-consistency/lcm-lora-sdv1-5"
)
DEFAULT_VAE_ID = os.environ.get("SIM2REAL_VAE_ID", "")

DEFAULT_PROMPT = (
    "candid DSLR macro photograph of an agricultural harvesting robot arm in a sunlit raspberry farm, "
    "smooth matte blue-teal silicone robotic fingertips, matte black 3D-printed robotic arm links, "
    "empty clean dark foam plastic crate, velvety crimson ripe raspberry drupelets and unripe green berries, "
    "natural veined matte green Rubus leaves, authentic outdoor daylight photography, sharp focus"
)

DEFAULT_NEGATIVE_PROMPT = (
    "cartoon, CGI, 3D render, video game, plastic shine, smooth synthetic leaf, "
    "leaf texture on robot, veined fingers, berries inside crate, extra berries, floating berries, "
    "hallucinated fruit, deformed robot fingers, distorted mechanical arm, warped wires, "
    "blurry, oversaturated, neon, painting, illustration, watermark, text, logo"
)

MODE_TARGET_DENOISE_STEPS: dict[str, int] = {
    "fast": 4,
    "quality": 7,
}

DEFAULT_STRENGTH = 0.28
DEFAULT_CONTROLNET_WEIGHT = 0.92
DEFAULT_GUIDANCE_SCALE = 1.2
DEFAULT_SEED = 42
MAX_INFER_DIM = 768

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [sim2real] %(levelname)s %(message)s",
)
logger = logging.getLogger("sim2real")


# ---------------------------------------------------------------------------
# Pydantic Schemas (100% compatible with NeuralFilter.ts + extended params)
# ---------------------------------------------------------------------------


class Sim2RealRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # RGB input (accepts data URL or raw base64, plus aliases from NeuralFilter.ts)
    rgb: Optional[str] = None
    image_url: Optional[str] = None
    image: Optional[str] = None

    # Optional linearized depth PNG (near=white, far=black)
    depth: Optional[str] = None
    control_image_url: Optional[str] = None
    depth_image: Optional[str] = None

    # Conditioning & sampling parameters
    prompt: Optional[str] = None
    negativePrompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    strength: Optional[float] = Field(default=None, ge=0.05, le=0.90)
    controlnetWeight: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    controlnet_weight: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    steps: Optional[int] = Field(default=None, ge=2, le=20)
    guidanceScale: Optional[float] = Field(default=None, ge=1.0, le=6.0)
    guidance_scale: Optional[float] = Field(default=None, ge=1.0, le=6.0)
    seed: Optional[int] = Field(default=None)
    mode: Optional[Literal["fast", "quality"]] = Field(default=None)

    # Optional metadata sent by frontend
    cameraId: Optional[str] = None
    backend: Optional[str] = None
    outputFormat: Optional[Literal["png", "jpeg"]] = Field(default="png")


# ---------------------------------------------------------------------------
# Image & GPU Utilities
# ---------------------------------------------------------------------------


def decode_base64_image(raw: str, label: str = "image") -> Image.Image:
    """Decode a data URL or raw base64 image string into an RGB PIL.Image."""
    if not raw or not isinstance(raw, str):
        raise ValueError(f"Missing {label} payload")

    payload = raw.strip()
    if payload.startswith("data:"):
        comma_idx = payload.find(",")
        if comma_idx == -1:
            raise ValueError(f"Malformed data URL for {label}")
        payload = payload[comma_idx + 1 :]

    try:
        raw_bytes = base64.b64decode(payload, validate=False)
        img = Image.open(io.BytesIO(raw_bytes))
        return img.convert("RGB")
    except Exception as exc:
        raise ValueError(f"Failed to decode {label} base64 image: {exc}") from exc


def encode_image_base64(
    img: Image.Image, fmt: Literal["png", "jpeg"] = "png"
) -> tuple[str, str]:
    """Encode PIL.Image to (raw_base64, data_url)."""
    buf = io.BytesIO()
    if fmt == "jpeg":
        img.save(buf, format="JPEG", quality=93, optimize=False)
        mime = "image/jpeg"
    else:
        img.save(buf, format="PNG", compress_level=1)
        mime = "image/png"
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return b64, f"data:{mime};base64,{b64}"


def compute_sd15_dimensions(orig_w: int, orig_h: int) -> tuple[int, int]:
    """Clamp to MAX_INFER_DIM while preserving aspect ratio and rounding to multiples of 8."""
    scale = 1.0
    longest = max(orig_w, orig_h)
    if longest > MAX_INFER_DIM:
        scale = MAX_INFER_DIM / float(longest)
    w = max(64, int(round((orig_w * scale) / 8.0) * 8))
    h = max(64, int(round((orig_h * scale) / 8.0) * 8))
    return w, h


def get_gpu_telemetry() -> dict[str, Any]:
    """Return accurate GPU name and VRAM usage in MiB."""
    if not torch.cuda.is_available():
        return {
            "gpu": "CPU (CUDA unavailable)",
            "vramUsedMb": 0,
            "vramTotalMb": 0,
            "vramAllocatedMb": 0,
        }
    idx = torch.cuda.current_device()
    name = torch.cuda.get_device_name(idx)
    free_b, total_b = torch.cuda.mem_get_info(idx)
    used_b = total_b - free_b
    alloc_b = torch.cuda.memory_allocated(idx)
    return {
        "gpu": name,
        "vramUsedMb": int(round(used_b / (1024 * 1024))),
        "vramTotalMb": int(round(total_b / (1024 * 1024))),
        "vramAllocatedMb": int(round(alloc_b / (1024 * 1024))),
    }


def compute_img2img_schedule_steps(
    target_denoise_steps: int, strength: float, max_original_steps: int = 50
) -> tuple[int, int]:
    """
    Compute the total scheduler step count `num_inference_steps` so that
    Diffusers img2img (`int(num_inference_steps * strength)`) executes the
    requested number of actual UNet denoising passes with LCMScheduler.

    Returns (num_inference_steps, expected_actual_steps).
    """
    clamped_s = max(0.05, min(0.95, float(strength)))
    desired = max(1, int(target_denoise_steps))
    total_steps = math.ceil(desired / clamped_s)

    # Guard against floating point rounding like int(10 * 0.3) == 2
    while int(total_steps * clamped_s) < desired and total_steps < max_original_steps:
        total_steps += 1

    total_steps = min(total_steps, max_original_steps)
    actual_steps = max(1, min(total_steps, int(total_steps * clamped_s)))
    return total_steps, actual_steps


# ---------------------------------------------------------------------------
# Engine State & Model Loader
# ---------------------------------------------------------------------------


class Sim2RealEngine:
    def __init__(
        self,
        model_id: str = DEFAULT_MODEL_ID,
        controlnet_id: str = DEFAULT_CONTROLNET_ID,
        lora_id: str = DEFAULT_LORA_ID,
        vae_id: str = DEFAULT_VAE_ID,
    ) -> None:
        self.model_id = model_id
        self.controlnet_id = controlnet_id
        self.lora_id = lora_id
        self.vae_id = vae_id

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.dtype = torch.float16 if self.device == "cuda" else torch.float32

        self.depth_pipe: Optional[StableDiffusionControlNetImg2ImgPipeline] = None
        self.img2img_pipe: Optional[StableDiffusionImg2ImgPipeline] = None
        self.ready: bool = False
        self.loading: bool = False
        self.load_error: Optional[str] = None
        self.load_time_sec: float = 0.0
        self._infer_lock = threading.Lock()
        self._prompt_cache: OrderedDict[
            tuple[str, str, bool], tuple[torch.Tensor, Optional[torch.Tensor]]
        ] = OrderedDict()

    def load(self) -> None:
        if self.ready or self.loading:
            return
        self.loading = True
        self.load_error = None
        t0 = time.perf_counter()

        try:
            if self.device == "cuda":
                torch.backends.cuda.matmul.allow_tf32 = True
                torch.backends.cudnn.allow_tf32 = True
                # Keep cudnn.benchmark=False on 8GB laptop GPUs to avoid 40s workspace-heavy autotune stalls
                torch.backends.cudnn.benchmark = False
                logger.info(
                    "CUDA ready: %s | Initial VRAM: %s",
                    torch.cuda.get_device_name(0),
                    get_gpu_telemetry(),
                )
            else:
                logger.warning("CUDA not detected — falling back to CPU (slow!)")

            logger.info("Loading Depth ControlNet: %s", self.controlnet_id)
            controlnet = self._load_controlnet()

            logger.info("Loading SD 1.5 Photorealistic Backbone: %s", self.model_id)
            pipe = self._load_pipeline(controlnet)

            # Configure LCMScheduler for 4-7 step consistent fast denoising
            pipe.scheduler = LCMScheduler.from_config(
                pipe.scheduler.config,
                original_inference_steps=50,
            )

            # Load & fuse LCM-LoRA directly into FP16 UNet weights (zero runtime LoRA overhead)
            logger.info("Loading & fusing LCM-LoRA: %s", self.lora_id)
            lora_loaded = False
            for local_only in (True, False):
                for wname in ("pytorch_lora_weights.safetensors", None):
                    try:
                        lkwargs: dict[str, Any] = {"local_files_only": local_only}
                        if wname:
                            lkwargs["weight_name"] = wname
                        pipe.load_lora_weights(self.lora_id, **lkwargs)
                        lora_loaded = True
                        break
                    except Exception:
                        continue
                if lora_loaded:
                    break
            if not lora_loaded:
                pipe.load_lora_weights(self.lora_id)
            pipe.fuse_lora(lora_scale=1.0)
            pipe.unload_lora_weights()

            # Memory-efficient GPU residency (NO CPU offload bottleneck!)
            pipe.set_progress_bar_config(disable=True)
            if hasattr(pipe, "enable_vae_slicing"):
                pipe.enable_vae_slicing()
            elif hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
                pipe.vae.enable_slicing()

            # Keep a zero-extra-VRAM plain img2img view sharing identical GPU modules
            # IMPORTANT: create img2img_pipe BEFORE final .to(device, dtype=fp16) and pass torch_dtype
            # so diffusers from_pipe() never silently upcasts shared UNet/VAE back to float32!
            img2img_pipe = StableDiffusionImg2ImgPipeline.from_pipe(
                pipe, torch_dtype=self.dtype
            )
            img2img_pipe.set_progress_bar_config(disable=True)

            # Unconditionally cast ALL modules (including peft LoRA-fused weights) to FP16 on GPU
            pipe.to(self.device, dtype=self.dtype)
            if self.device == "cuda":
                # Ampere Tensor Cores run fastest in NHWC (channels_last)
                pipe.unet.to(memory_format=torch.channels_last)
                pipe.controlnet.to(memory_format=torch.channels_last)
                pipe.vae.to(memory_format=torch.channels_last)
                torch.cuda.empty_cache()

            unet_dtypes = {str(p.dtype) for p in pipe.unet.parameters()}
            logger.info(
                "Component dtypes: unet=%s vae=%s text_encoder=%s controlnet=%s | VRAM=%s",
                sorted(unet_dtypes),
                pipe.vae.dtype,
                pipe.text_encoder.dtype,
                pipe.controlnet.dtype,
                get_gpu_telemetry(),
            )

            self.depth_pipe = pipe
            self.img2img_pipe = img2img_pipe

            # Warm up CUDA kernels / cuDNN autotuner at native simulator resolution (512x384)
            logger.info("Running RTX 3070 512x384 warm-up pass...")
            self._warmup()

            self.load_time_sec = round(time.perf_counter() - t0, 2)
            self.ready = True
            logger.info(
                "Engine READY in %.2fs | Telemetry: %s",
                self.load_time_sec,
                get_gpu_telemetry(),
            )
        except Exception as exc:
            self.load_error = str(exc)
            logger.exception("Failed to initialize Sim2RealEngine: %s", exc)
            raise
        finally:
            self.loading = False

    def _load_controlnet(self) -> ControlNetModel:
        for local_only in (True, False):
            for variant in ("fp16", None):
                try:
                    kwargs: dict[str, Any] = {
                        "torch_dtype": self.dtype,
                        "use_safetensors": True,
                        "local_files_only": local_only,
                    }
                    if variant:
                        kwargs["variant"] = variant
                    return ControlNetModel.from_pretrained(self.controlnet_id, **kwargs)
                except Exception:
                    continue
        return ControlNetModel.from_pretrained(
            self.controlnet_id,
            torch_dtype=self.dtype,
            use_safetensors=True,
        )

    def _load_pipeline(
        self, controlnet: ControlNetModel
    ) -> StableDiffusionControlNetImg2ImgPipeline:
        base_kwargs: dict[str, Any] = {
            "controlnet": controlnet,
            "torch_dtype": self.dtype,
            "safety_checker": None,
            "requires_safety_checker": False,
            "use_safetensors": True,
        }
        # Try local cache first (instant offline startup), then remote fetch if uncached
        for local_only in (True, False):
            for variant in ("fp16", None):
                try:
                    kwargs = dict(base_kwargs, local_files_only=local_only)
                    if variant:
                        kwargs["variant"] = variant
                    return StableDiffusionControlNetImg2ImgPipeline.from_pretrained(
                        self.model_id, **kwargs
                    )
                except Exception:
                    continue
        return StableDiffusionControlNetImg2ImgPipeline.from_pretrained(
            self.model_id, **base_kwargs
        )

    def _warmup(self) -> None:
        dummy_rgb = Image.fromarray(
            np.full((384, 512, 3), 120, dtype=np.uint8), mode="RGB"
        )
        dummy_depth = Image.fromarray(
            np.full((384, 512, 3), 180, dtype=np.uint8), mode="RGB"
        )
        # Warm both batch=1 (cfg=1.0) and batch=2 (cfg>1.0) kernels so first API call is hot
        with self._infer_lock:
            for gs in (1.0, DEFAULT_GUIDANCE_SCALE):
                self._run_locked(
                    rgb_img=dummy_rgb,
                    depth_img=dummy_depth,
                    prompt=DEFAULT_PROMPT,
                    negative_prompt=DEFAULT_NEGATIVE_PROMPT,
                    strength=DEFAULT_STRENGTH,
                    controlnet_weight=DEFAULT_CONTROLNET_WEIGHT,
                    target_steps=4,
                    guidance_scale=gs,
                    seed=DEFAULT_SEED,
                )
        if self.device == "cuda":
            torch.cuda.synchronize()
            torch.cuda.empty_cache()

    def _get_prompt_embeds_locked(
        self, prompt: str, negative_prompt: str, do_cfg: bool
    ) -> tuple[torch.Tensor, Optional[torch.Tensor]]:
        assert self.depth_pipe is not None
        key = (prompt, negative_prompt if do_cfg else "", do_cfg)
        cached = self._prompt_cache.get(key)
        if cached is not None:
            self._prompt_cache.move_to_end(key)
            return cached

        with torch.inference_mode():
            prompt_embeds, neg_embeds = self.depth_pipe.encode_prompt(
                prompt=prompt,
                device=self.device,
                num_images_per_prompt=1,
                do_classifier_free_guidance=do_cfg,
                negative_prompt=negative_prompt if do_cfg else None,
            )
        val = (prompt_embeds, neg_embeds)
        self._prompt_cache[key] = val
        if len(self._prompt_cache) > 16:
            self._prompt_cache.popitem(last=False)
        return val

    def _run_locked(
        self,
        *,
        rgb_img: Image.Image,
        depth_img: Optional[Image.Image],
        prompt: str,
        negative_prompt: str,
        strength: float,
        controlnet_weight: float,
        target_steps: int,
        guidance_scale: float,
        seed: int,
    ) -> tuple[Image.Image, int]:
        assert self.depth_pipe is not None and self.img2img_pipe is not None

        orig_w, orig_h = rgb_img.size
        infer_w, infer_h = compute_sd15_dimensions(orig_w, orig_h)
        if (infer_w, infer_h) != (orig_w, orig_h):
            proc_rgb = rgb_img.resize((infer_w, infer_h), Image.Resampling.LANCZOS)
        else:
            proc_rgb = rgb_img

        proc_depth: Optional[Image.Image] = None
        if depth_img is not None and controlnet_weight > 0.0:
            if depth_img.size != (infer_w, infer_h):
                proc_depth = depth_img.resize(
                    (infer_w, infer_h), Image.Resampling.BILINEAR
                )
            else:
                proc_depth = depth_img

        num_schedule_steps, actual_steps = compute_img2img_schedule_steps(
            target_denoise_steps=target_steps,
            strength=strength,
        )

        do_cfg = float(guidance_scale) > 1.0
        prompt_embeds, neg_embeds = self._get_prompt_embeds_locked(
            prompt, negative_prompt, do_cfg
        )

        generator = torch.Generator(device=self.device).manual_seed(int(seed))

        autocast_ctx = (
            torch.amp.autocast("cuda", dtype=self.dtype)
            if self.device == "cuda"
            else contextlib.nullcontext()
        )
        with torch.inference_mode(), autocast_ctx:
            if proc_depth is not None:
                result = self.depth_pipe(
                    prompt_embeds=prompt_embeds,
                    negative_prompt_embeds=neg_embeds,
                    image=proc_rgb,
                    control_image=proc_depth,
                    strength=float(strength),
                    controlnet_conditioning_scale=float(controlnet_weight),
                    num_inference_steps=num_schedule_steps,
                    guidance_scale=float(guidance_scale),
                    generator=generator,
                    output_type="pil",
                )
            else:
                result = self.img2img_pipe(
                    prompt_embeds=prompt_embeds,
                    negative_prompt_embeds=neg_embeds,
                    image=proc_rgb,
                    strength=float(strength),
                    num_inference_steps=num_schedule_steps,
                    guidance_scale=float(guidance_scale),
                    generator=generator,
                    output_type="pil",
                )

        if self.device == "cuda":
            torch.cuda.synchronize()

        out_img: Image.Image = result.images[0]
        if out_img.size != (orig_w, orig_h):
            out_img = out_img.resize((orig_w, orig_h), Image.Resampling.LANCZOS)

        return out_img, actual_steps

    def enhance(self, req: Sim2RealRequest) -> dict[str, Any]:
        if not self.ready:
            raise RuntimeError(
                "Sim2Real engine is still warming up"
                if self.loading
                else f"Sim2Real engine not ready: {self.load_error}"
            )

        t0 = time.perf_counter()

        rgb_raw = req.rgb or req.image_url or req.image
        if not rgb_raw:
            raise ValueError("Request must include 'rgb' (or 'image_url') base64 image")
        rgb_img = decode_base64_image(rgb_raw, label="rgb")

        depth_raw = req.depth or req.control_image_url or req.depth_image
        depth_img = (
            decode_base64_image(depth_raw, label="depth") if depth_raw else None
        )

        mode = req.mode or "fast"
        target_steps = (
            int(req.steps)
            if req.steps is not None
            else MODE_TARGET_DENOISE_STEPS.get(mode, 4)
        )
        strength = (
            float(req.strength) if req.strength is not None else DEFAULT_STRENGTH
        )
        controlnet_weight = (
            float(req.controlnetWeight)
            if req.controlnetWeight is not None
            else (
                float(req.controlnet_weight)
                if req.controlnet_weight is not None
                else DEFAULT_CONTROLNET_WEIGHT
            )
        )
        guidance_scale = (
            float(req.guidanceScale)
            if req.guidanceScale is not None
            else (
                float(req.guidance_scale)
                if req.guidance_scale is not None
                else DEFAULT_GUIDANCE_SCALE
            )
        )
        # Keep LCM guidance in stable photorealistic range unless explicitly forced
        guidance_scale = max(1.0, min(4.0, guidance_scale))

        seed = int(req.seed) if req.seed is not None else DEFAULT_SEED
        prompt = (req.prompt or "").strip() or DEFAULT_PROMPT
        negative_prompt = (
            (req.negativePrompt or req.negative_prompt or "").strip()
            or DEFAULT_NEGATIVE_PROMPT
        )

        with self._infer_lock:
            out_img, actual_steps = self._run_locked(
                rgb_img=rgb_img,
                depth_img=depth_img,
                prompt=prompt,
                negative_prompt=negative_prompt,
                strength=strength,
                controlnet_weight=controlnet_weight,
                target_steps=target_steps,
                guidance_scale=guidance_scale,
                seed=seed,
            )

        out_fmt = req.outputFormat or "png"
        b64, data_url = encode_image_base64(out_img, fmt=out_fmt)
        latency_ms = int(round((time.perf_counter() - t0) * 1000.0))
        telemetry = get_gpu_telemetry()

        logger.info(
            "POST /api/sim2real cam=%s %dx%d mode=%s steps=%d strength=%.2f cn=%.2f depth=%s -> %dms (VRAM %d/%d MiB)",
            req.cameraId or "-",
            out_img.width,
            out_img.height,
            mode,
            actual_steps,
            strength,
            controlnet_weight,
            depth_img is not None,
            latency_ms,
            telemetry["vramUsedMb"],
            telemetry["vramTotalMb"],
        )

        return {
            "enhancedBase64": b64,
            "dataUrl": data_url,
            "latencyMs": latency_ms,
            "steps": actual_steps,
            "mode": mode,
            "usedDepth": depth_img is not None and controlnet_weight > 0.0,
            "strength": strength,
            "controlnetWeight": controlnet_weight,
            "seed": seed,
            "vramUsedMb": telemetry["vramUsedMb"],
            "vramTotalMb": telemetry["vramTotalMb"],
            "gpu": telemetry["gpu"],
            "model": self.model_id,
        }

    def health(self) -> dict[str, Any]:
        telemetry = get_gpu_telemetry()
        return {
            "ok": self.load_error is None,
            "ready": self.ready,
            "loading": self.loading,
            "error": self.load_error,
            "gpu": telemetry["gpu"],
            "vramUsedMb": telemetry["vramUsedMb"],
            "vramTotalMb": telemetry["vramTotalMb"],
            "model": self.model_id,
            "controlnet": self.controlnet_id,
            "lora": self.lora_id,
            "modes": ["fast", "quality"],
            "defaultParams": {
                "mode": "fast",
                "strength": DEFAULT_STRENGTH,
                "controlnetWeight": DEFAULT_CONTROLNET_WEIGHT,
                "guidanceScale": DEFAULT_GUIDANCE_SCALE,
                "seed": DEFAULT_SEED,
                "prompt": DEFAULT_PROMPT,
                "negativePrompt": DEFAULT_NEGATIVE_PROMPT,
            },
        }


# ---------------------------------------------------------------------------
# FastAPI Application
# ---------------------------------------------------------------------------

engine = Sim2RealEngine()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    loader_thread = threading.Thread(
        target=engine.load, name="sim2real-loader", daemon=True
    )
    loader_thread.start()
    yield


app = FastAPI(
    title="Raspberry Harvest Sim — Local RTX 3070 Sim-to-Real Server",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def get_health() -> dict[str, Any]:
    return engine.health()


@app.post("/api/sim2real")
async def post_sim2real(req: Sim2RealRequest) -> dict[str, Any]:
    if not engine.ready:
        raise HTTPException(
            status_code=503,
            detail="RTX 3070 Sim-to-Real model is still loading; retry shortly.",
        )
    try:
        return await asyncio.to_thread(engine.enhance, req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Inference error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local RTX 3070 Depth-Conditioned AI Sim-to-Real Server"
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("SIM2REAL_HOST", "127.0.0.1"),
        help="Bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("SIM2REAL_PORT", "8188")),
        help="Bind port (default: 8188)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override SD 1.5 backbone HuggingFace model ID",
    )
    args = parser.parse_args()

    if args.model:
        engine.model_id = args.model

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
