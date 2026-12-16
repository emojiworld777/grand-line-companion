"""Procedural crisp pixel-art sprites for Piko (Cat), Hoot (Owl), and Mochi (Slime)."""

from __future__ import annotations

from PIL import Image, ImageDraw

CHROMA_KEY = "#010203"
CHROMA_RGB = (1, 2, 3)

# 16x16 pixel grids; '.' is transparent chroma key.
CAT_FRAMES: list[list[str]] = [
    [
        "................",
        "..OO........OO..",
        ".OPOO......OOPO.",
        ".OYYO......OYYO.",
        ".OYYYYOOOOYYYYO.",
        ".OYYYYYYYYYYYYO.",
        ".OYKYYYYYYYYKYO.",
        ".OYYWYYYYYYWYYO.",
        ".OYYYYPYYPYYYYO.",
        ".OOYYYYYYYYYYOO.",
        "..OYYYYWWYYYYO..",
        "..OYYYYYYYYYYO..",
        "..OOYYYYYYYYOO..",
        "...OYYO..OYYO...",
        "...OOO....OOO...",
        "................",
    ],
    [
        "................",
        "..OO........OO..",
        ".OPOO......OOPO.",
        ".OYYO......OYYO.",
        ".OYYYYOOOOYYYYO.",
        ".OYYYYYYYYYYYYO.",
        ".OYKYYYYYYYYKYO.",
        ".OYYWYYYYYYWYYO.",
        ".OYYYYPYYPYYYYO.",
        ".OOYYYYYYYYYYOO..",
        "..OYYYYWWYYYYO..",
        "..OYYYYYYYYYYOO.",
        "..OOYYYYYYYYOYO.",
        "...OYYO..OYYO...",
        "...OOO....OOO...",
        "................",
    ],
]

OWL_FRAMES: list[list[str]] = [
    [
        "................",
        "..BB........BB..",
        ".BWWB......BWWB.",
        ".BWBBBBBBBBBBWB.",
        ".BBWWWWBBWWWWBB.",
        ".BBWKWWBBWWKWBB.",
        ".BBWWWWYYWWWWBB.",
        "..BBBBYYYYBBBB..",
        "..BCCCCCCCCCCB..",
        "..BCWWCCCCWWCB..",
        "..BCCCCCCCCCCB..",
        "..BCCCCCCCCCCB..",
        "...BBBBBBBBBB...",
        "...YY......YY...",
        "................",
        "................",
    ],
    [
        "................",
        "..BB........BB..",
        ".BWWB......BWWB.",
        ".BWBBBBBBBBBBWB.",
        ".BBWWWWBBWWWWBB.",
        ".BBWKWBBBBWKWBB.",
        ".BBWWWWYYWWWWBB.",
        "..BBBBYYYYBBBB..",
        ".BBCCCCCCCCCCBB.",
        ".BBCWWCCCCWWCBB.",
        "..BCCCCCCCCCCB..",
        "..BCCCCCCCCCCB..",
        "...BBBBBBBBBB...",
        "...YY......YY...",
        "................",
        "................",
    ],
]

SLIME_FRAMES: list[list[str]] = [
    [
        "................",
        "................",
        ".....GGGGGG.....",
        "...GGGGGGGGGG...",
        "..GGWWGGGGGGGG..",
        "..GGGGGGGGGGGG..",
        ".GGGGKGGGGKGGGG.",
        ".GGGPGGGGGGPGGG.",
        ".GGGGGGGGGGGGGG.",
        ".GGGGGGGGGGGGGG.",
        ".GGGGGGGGGGGGGG.",
        "..GGGGGGGGGGGG..",
        "...GGGGGGGGGG...",
        "....GGGGGGGG....",
        "................",
        "................",
    ],
    [
        "................",
        "................",
        "................",
        "....GGGGGGGG....",
        "..GGGGGGGGGGGG..",
        ".GGWWGGGGGGGGGG.",
        ".GGGGKGGGGKGGGG.",
        ".GGGPGGGGGGPGGG.",
        ".GGGGGGGGGGGGGG.",
        ".GGGGGGGGGGGGGG.",
        ".GGGGGGGGGGGGGG.",
        ".GGGGGGGGGGGGGG.",
        "..GGGGGGGGGGGG..",
        "...GGGGGGGGGG...",
        "................",
        "................",
    ],
]

PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "cat": {
        "O": (42, 34, 48),       # dark outline
        "Y": (248, 168, 72),     # warm tabby orange
        "P": (244, 130, 146),    # nose / inner ear pink
        "K": (28, 32, 46),       # eyes
        "W": (255, 245, 232),    # cream highlights
    },
    "owl": {
        "B": (74, 58, 92),       # plum-brown feathers
        "W": (244, 240, 232),    # face disc
        "K": (24, 24, 34),       # pupils
        "Y": (246, 192, 66),     # beak & feet
        "C": (132, 112, 160),    # chest
    },
    "slime": {
        "G": (88, 214, 172),     # mint body
        "W": (224, 255, 244),    # glossy highlight
        "K": (24, 42, 48),       # eyes
        "P": (255, 148, 178),    # cheeks
    },
}


def render_pet_frame(
    skin: str = "cat",
    mood: str = "happy",
    frame_idx: int = 0,
    capture_flash: bool = False,
    scale: int = 6,
    accessory: str = "none",
) -> Image.Image:
    """Render a crisp scaled pixel-art sprite frame on a chroma-key transparent canvas."""
    if skin == "owl":
        frames = OWL_FRAMES
    elif skin == "slime":
        frames = SLIME_FRAMES
    else:
        skin = "cat"
        frames = CAT_FRAMES

    grid = [list(row[:16].ljust(16, ".")) for row in frames[frame_idx % len(frames)]]
    palette = PALETTES[skin]

    # Gentle eye blink on every 8th beat
    if mood == "sleeping" or (frame_idx % 8 == 7):
        for r in range(16):
            for c in range(16):
                if grid[r][c] == "K":
                    grid[r][c] = "O" if skin == "cat" else ("B" if skin == "owl" else "K")

    base = Image.new("RGB", (16, 16), CHROMA_RGB)
    px = base.load()
    for r in range(16):
        for c in range(16):
            ch = grid[r][c]
            if ch in palette:
                px[c, r] = palette[ch]

    img = base.resize((16 * scale, 16 * scale), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(img)

    # Mood overlays drawn cleanly on integer grid multiples
    if mood == "coding":
        # Tiny neon cyan coder glasses across row 6
        y1, y2 = 6 * scale, 7 * scale + scale // 2
        draw.rectangle([3 * scale, y1, 6 * scale, y2], outline=(56, 226, 255), width=2)
        draw.rectangle([10 * scale, y1, 13 * scale, y2], outline=(56, 226, 255), width=2)
        draw.line([6 * scale, y1 + 3, 10 * scale, y1 + 3], fill=(56, 226, 255), width=2)
    elif mood == "private":
        # Dark privacy shades
        y1, y2 = 6 * scale, 7 * scale + scale // 2
        draw.rectangle([3 * scale, y1, 6 * scale, y2], fill=(22, 24, 32), outline=(168, 85, 247), width=2)
        draw.rectangle([10 * scale, y1, 13 * scale, y2], fill=(22, 24, 32), outline=(168, 85, 247), width=2)
        draw.line([6 * scale, y1 + 3, 10 * scale, y1 + 3], fill=(168, 85, 247), width=2)
    elif mood == "study":
        # Golden sparkle top-right
        cx, cy = 13 * scale, 2 * scale
        draw.line([cx - 5, cy, cx + 5, cy], fill=(255, 214, 70), width=2)
        draw.line([cx, cy - 5, cx, cy + 5], fill=(255, 214, 70), width=2)
    elif mood == "distracted":
        # Little sweat/alert drop top-right
        draw.ellipse([13 * scale, 2 * scale, 14 * scale + 3, 4 * scale], fill=(96, 180, 255))
    elif mood == "sleeping":
        # Crisp pixel 'Z' floating top-right
        offset = (frame_idx % 2) * 3
        zx, zy = 12 * scale, (2 * scale) - offset
        draw.line([zx, zy, zx + 8, zy], fill=(148, 163, 184), width=2)
        draw.line([zx + 8, zy, zx, zy + 8], fill=(148, 163, 184), width=2)
        draw.line([zx, zy + 8, zx + 8, zy + 8], fill=(148, 163, 184), width=2)
    elif mood == "summary_ready":
        # Bright star badge top-right
        cx, cy = 13 * scale, 2 * scale
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(250, 204, 21))

    # Physical Evolution Accessories
    if accessory == "scarf":
        draw.rectangle([4 * scale, 10 * scale, 12 * scale, 11 * scale], fill=(239, 68, 68))
        draw.rectangle([10 * scale, 11 * scale, 11 * scale + 3, 13 * scale], fill=(220, 38, 38))
    elif accessory in {"crown", "aura"}:
        # Pixel golden crown centered on top
        draw.rectangle([5 * scale, 2 * scale, 11 * scale, 3 * scale], fill=(250, 204, 21))
        draw.rectangle([5 * scale, 1 * scale, 6 * scale, 2 * scale], fill=(250, 204, 21))
        draw.rectangle([8 * scale - 2, 1 * scale, 8 * scale + 3, 2 * scale], fill=(250, 204, 21))
        draw.rectangle([10 * scale, 1 * scale, 11 * scale, 2 * scale], fill=(250, 204, 21))
        if accessory == "aura":
            spark = (56, 226, 255) if frame_idx % 2 == 0 else (250, 204, 21)
            for sx, sy in [(2, 4), (14, 4), (1, 10), (14, 10)]:
                draw.rectangle([sx * scale, sy * scale, sx * scale + 3, sy * scale + 3], fill=spark)

    # Status / 5s capture indicator dot bottom-right
    dot_r = max(4, scale - 1)
    dx, dy = 14 * scale, 14 * scale
    if mood == "sleeping":
        dot_color = (245, 158, 11)  # amber paused/sleeping
    elif mood == "private":
        dot_color = (168, 85, 247)  # purple privacy shield
    elif capture_flash:
        dot_color = (52, 211, 153)  # bright emerald flash on 5s capture
    else:
        dot_color = (16, 185, 129)  # steady emerald active
    draw.ellipse([dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r], fill=dot_color, outline=(18, 22, 30), width=2)

    return img
