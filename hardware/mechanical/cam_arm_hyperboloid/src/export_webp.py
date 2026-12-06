#!/usr/bin/env python3
"""Export compressed 1200px-wide WebP copies of all 4 Blender Cycles studio renders
into `media/webp/`, keeping total combined size <= 120 KB (for Mission Control's Assembly Guide).
"""
import os
import sys
from pathlib import Path
from PIL import Image

MEDIA_DIR = Path(sys.argv[1]).resolve()
OUT_DIR = MEDIA_DIR / "webp"
OUT_DIR.mkdir(parents=True, exist_ok=True)

IMAGES = [
    "hyper_arm_hero.png",
    "hyper_arm_exploded_base.png",
    "hyper_arm_lattice_closeup.png",
    "hyper_arm_print_layout.png",
]
TARGET_W = 1200
MAX_TOTAL_BYTES = 120 * 1024  # 120 KB total across all 4 WebPs


def encode_all(quality: int) -> dict[str, int]:
    sizes = {}
    for fname in IMAGES:
        src = MEDIA_DIR / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing studio render: {src}")
        im = Image.open(src).convert("RGB")
        if im.width > TARGET_W:
            new_h = round(im.height * (TARGET_W / im.width))
            im = im.resize((TARGET_W, new_h), Image.Resampling.LANCZOS)
        dst = OUT_DIR / (src.stem + ".webp")
        im.save(dst, format="WEBP", quality=quality, method=6)
        sizes[dst.name] = dst.stat().st_size
    return sizes


def main() -> None:
    chosen_q = None
    chosen_sizes = None
    for q in (82, 76, 70, 64, 58, 52, 46, 40, 34):
        sizes = encode_all(q)
        total = sum(sizes.values())
        if total <= MAX_TOTAL_BYTES:
            chosen_q = q
            chosen_sizes = sizes
            break
    if chosen_sizes is None:
        raise RuntimeError(f"Could not fit 4 WebPs under {MAX_TOTAL_BYTES} bytes")
    total = sum(chosen_sizes.values())
    print(f"Exported 4x {TARGET_W}px WebPs at quality={chosen_q} (total {total / 1024.0:.1f} KB <= 120.0 KB):")
    for k, sz in chosen_sizes.items():
        print(f"  {k:36s}: {sz / 1024.0:5.1f} KB")


if __name__ == "__main__":
    main()
