"""Tests for frame perceptual diffing, keyframe saving, and pixel-art sprites."""

from pathlib import Path

from PIL import Image, ImageDraw

from piko.capture import compute_frame_diff, save_keyframe_image, should_save_keyframe
from piko.sprites import render_pet_frame


def test_frame_diff_identical_vs_changed() -> None:
    img1 = Image.new("RGB", (320, 180), (30, 40, 50))
    diff_first, sig1 = compute_frame_diff(None, img1)
    assert diff_first == 1.0

    diff_same, sig2 = compute_frame_diff(sig1, img1)
    assert diff_same == 0.0

    img2 = Image.new("RGB", (320, 180), (30, 40, 50))
    ImageDraw.Draw(img2).rectangle([20, 20, 260, 140], fill=(240, 240, 240))
    diff_changed, _ = compute_frame_diff(sig2, img2)
    assert diff_changed > 0.2


def test_should_save_keyframe_conditions() -> None:
    assert should_save_keyframe(
        diff_score=0.001,
        diff_threshold=0.025,
        context_changed=False,
        seconds_since_last_save=10,
        force_interval_sec=60,
    ) is False
    assert should_save_keyframe(
        diff_score=0.03,
        diff_threshold=0.025,
        context_changed=False,
        seconds_since_last_save=5,
        force_interval_sec=60,
    ) is True
    assert should_save_keyframe(
        diff_score=0.0,
        diff_threshold=0.025,
        context_changed=True,
        seconds_since_last_save=5,
        force_interval_sec=60,
    ) is True
    assert should_save_keyframe(
        diff_score=0.0,
        diff_threshold=0.025,
        context_changed=False,
        seconds_since_last_save=60,
        force_interval_sec=60,
    ) is True


def test_save_keyframe_image_and_sprites(tmp_path: Path) -> None:
    img = Image.new("RGB", (640, 360), (10, 20, 30))
    out, sz = save_keyframe_image(img, tmp_path, "2026-12-16", "123000_000")
    assert out.exists()
    assert sz > 100

    for skin in ("cat", "owl", "slime"):
        for mood in ("happy", "coding", "study", "distracted", "sleeping", "private", "summary_ready"):
            sprite = render_pet_frame(skin=skin, mood=mood, frame_idx=0, capture_flash=True, scale=6)
            assert sprite.size == (96, 96)
