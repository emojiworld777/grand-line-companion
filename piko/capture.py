"""5-second screen capture, perceptual frame diffing, and JPEG keyframe storage."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageGrab


def capture_screen(max_width: int = 1280) -> Image.Image | None:
    """Capture the primary screen and downscale proportionally to keep storage small."""
    try:
        img = ImageGrab.grab(all_screens=False)
    except Exception:
        return None

    if img.mode != "RGB":
        img = img.convert("RGB")

    if img.width > max_width:
        new_height = max(1, round(img.height * (max_width / img.width)))
        img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
    return img


def frame_signature(img: Image.Image) -> np.ndarray:
    """Compute a lightweight 64x36 normalized grayscale thumbnail vector."""
    thumb = img.convert("L").resize((64, 36), Image.Resampling.BILINEAR)
    return np.asarray(thumb, dtype=np.float32) / 255.0


def compute_frame_diff(
    prev_sig: np.ndarray | None, img: Image.Image
) -> tuple[float, np.ndarray]:
    """Return normalized Mean Absolute Difference [0..1] against prev_sig and new signature."""
    curr_sig = frame_signature(img)
    if prev_sig is None or prev_sig.shape != curr_sig.shape:
        return 1.0, curr_sig
    diff = float(np.mean(np.abs(curr_sig - prev_sig)))
    return diff, curr_sig


def should_save_keyframe(
    *,
    diff_score: float,
    diff_threshold: float,
    context_changed: bool,
    seconds_since_last_save: float,
    force_interval_sec: int,
) -> bool:
    """Decide whether a 5s capture represents enough new info to save as a keyframe."""
    if context_changed:
        return True
    if diff_score >= diff_threshold:
        return True
    if seconds_since_last_save >= force_interval_sec:
        return True
    return False


def save_keyframe_image(
    img: Image.Image, screenshots_root: Path, day: str, stem: str
) -> tuple[Path, int]:
    """Persist a keyframe JPEG under screenshots_root/day/stem.jpg and return path + size."""
    day_dir = Path(screenshots_root) / day
    day_dir.mkdir(parents=True, exist_ok=True)
    out_path = day_dir / f"{stem}.jpg"
    img.save(out_path, format="JPEG", quality=78, optimize=True)
    return out_path, out_path.stat().st_size
