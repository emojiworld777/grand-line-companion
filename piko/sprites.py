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

LUFFY_FRAMES: list[list[str]] = [
    [
        ".....YYYYYY.....",
        "...YYYYYYYYYY...",
        "..YRRRRRRRRRRY..",
        ".YYYYYYYYYYYYYY.",
        "...HHHHHHHHHH...",
        "...HSSSSSSSSH...",
        "...HSKSSSSKSH...",
        "...HSSTSSSSSH...",
        "...HSSSMMSSSH...",
        "....RRRRRRRR....",
        "...RRRSSSSSRR...",
        "...RRRGSSGRRR...",
        "...SSRRRRRRSS...",
        "....BB....BB....",
        "....OO....OO....",
        "................",
    ],
    [
        "................",
        ".....YYYYYY.....",
        "...YYYYYYYYYY...",
        "..YRRRRRRRRRRY..",
        ".YYYYYYYYYYYYYY.",
        "...HHHHHHHHHH...",
        "...HSSSSSSSSH...",
        "...HSKSSSSKSH...",
        "...HSSTSSSSSH...",
        "...HSSSMMSSSH...",
        "...SRRRRRRRRS...",
        "...RRRSSSSSRR...",
        "...RRRGSSGRRR...",
        "....BB....BB....",
        "....OO....OO....",
        "................",
    ],
]

ZORO_FRAMES: list[list[str]] = [
    [
        ".....GGGGGG.....",
        "...GGGGGGGGGG...",
        "..GGGGGGGGGGGG..",
        "..GGHHHHHHHHGG..",
        "...SSSSSSSSSS...",
        "...SSKSSSSKSS...",
        "...SSSSMSSSSS...",
        "....DDDDDDDD..S.",
        "...DDDEEEEEDD.Y.",
        "...DDDDDDDDDD.O.",
        "...DGGEEEEGGD...",
        "...DDGGGGGGDD...",
        "...DD..DD..DD...",
        "...OO..OO..OO...",
        "................",
        "................",
    ],
    [
        ".....GGGGGG.....",
        "...GGGGGGGGGG...",
        "..GGGGGGGGGGGG..",
        "..GGHHHHHHHHGG..",
        "...SSSSSSSSSS...",
        "...SSKSSSSKSS...",
        "...SSSSMSSSSS...",
        "..S.DDDDDDDD....",
        "..YDDDEEEEEDD...",
        "..O.DDDDDDDDD...",
        "...DGGEEEEGGD...",
        "...DDGGGGGGDD...",
        "...DD..DD..DD...",
        "...OO..OO..OO...",
        "................",
        "................",
    ],
]

CHOPPER_FRAMES: list[list[str]] = [
    [
        "..OO........OO..",
        ".OO..PPPPPP..OO.",
        "...PPPPXXPPPP...",
        "...PPPXXXXPPP...",
        "..PPPPPPPPPPPP..",
        "..PPBBBBBBBBPP..",
        "..BBBKBWKBWBBB..",
        "...BBBBBNNBBB...",
        "...BBBBMMBBBB...",
        "....BBBBBBBB....",
        "...BBWWWWWWBB...",
        "...BBBBBBBBBB...",
        "....BB....BB....",
        "....OO....OO....",
        "................",
        "................",
    ],
    [
        "................",
        "..OO........OO..",
        ".OO..PPPPPP..OO.",
        "...PPPPXXPPPP...",
        "...PPPXXXXPPP...",
        "..PPPPPPPPPPPP..",
        "..PPBBBBBBBBPP..",
        "..BBBKBWKBWBBB..",
        "...BBBBBNNBBB...",
        "...BBBBMMBBBB...",
        "...BBWWWWWWBB...",
        "...BBBBBBBBBB...",
        "....BB....BB....",
        "....OO....OO....",
        "................",
        "................",
    ],
]

PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "luffy": {
        "Y": (250, 204, 21),     # straw hat gold
        "R": (220, 38, 38),      # hat ribbon & vest red
        "H": (24, 24, 34),       # dark hair
        "S": (252, 208, 174),    # skin
        "K": (20, 20, 28),       # eyes
        "T": (190, 40, 60),      # scar
        "M": (180, 90, 80),      # grin
        "G": (245, 198, 66),     # gold button
        "B": (37, 99, 235),      # blue shorts
        "O": (120, 74, 42),      # sandals
    },
    "zoro": {
        "G": (34, 197, 94),      # marimo green hair
        "H": (22, 101, 52),      # hair shade / bandana
        "S": (246, 204, 172),    # skin
        "K": (22, 24, 32),       # eyes
        "M": (150, 96, 84),      # smirk
        "D": (26, 54, 42),       # dark green coat
        "E": (52, 211, 153),     # haramaki sash
        "Y": (250, 204, 21),     # sword guard
        "O": (18, 22, 28),       # boots / hilt
    },
    "chopper": {
        "P": (244, 114, 182),    # iconic pink hat
        "X": (248, 250, 252),    # white cross
        "B": (180, 122, 74),     # fur
        "O": (92, 58, 32),       # antlers / hooves
        "K": (22, 24, 34),       # eyes
        "W": (252, 228, 202),    # muzzle / belly
        "N": (56, 189, 248),     # blue nose
        "M": (156, 88, 72),      # smile
    },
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
    skin: str = "luffy",
    mood: str = "happy",
    frame_idx: int = 0,
    capture_flash: bool = False,
    scale: int = 6,
    accessory: str = "none",
    active_move: str = "",
    move_frame: int = 0,
) -> Image.Image:
    """Render a crisp scaled pixel-art sprite frame with optional signature move animation."""
    frame_map = {
        "luffy": LUFFY_FRAMES,
        "zoro": ZORO_FRAMES,
        "chopper": CHOPPER_FRAMES,
        "owl": OWL_FRAMES,
        "slime": SLIME_FRAMES,
        "cat": CAT_FRAMES,
    }
    if skin not in frame_map:
        skin = "luffy"
    frames = frame_map[skin]

    grid = [list(row[:16].ljust(16, ".")) for row in frames[frame_idx % len(frames)]]
    palette = PALETTES[skin]

    # Gentle eye blink on every 8th beat
    if mood == "sleeping" or (frame_idx % 8 == 7):
        for r in range(16):
            for c in range(16):
                if grid[r][c] == "K":
                    grid[r][c] = "O" if skin == "cat" else ("B" if skin == "owl" else "H" if skin in {"luffy", "zoro"} else "K")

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

    # Signature Move Animations (One Piece FX)
    if active_move == "gum_gum_focus":
        # Expanding crimson/gold Gomu Gomu impact rings & speedlines
        rad = 18 + (move_frame % 4) * 9
        cx, cy = 8 * scale, 8 * scale
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=(239, 68, 68), width=3)
        draw.ellipse([cx - rad + 5, cy - rad + 5, cx + rad - 5, cy + rad - 5], outline=(250, 204, 21), width=2)
        for sx, sy, ex, ey in [(1, 3, 4, 5), (15, 3, 12, 5), (1, 13, 4, 11), (15, 13, 12, 11)]:
            draw.line([sx * scale, sy * scale, ex * scale, ey * scale], fill=(254, 226, 226), width=2)
    elif active_move == "santoryu_slash":
        # Glowing emerald triple Santoryu / Oni Giri diagonal slashes
        shift = (move_frame % 4) * 4
        for offset in (-10, 0, 10):
            draw.line(
                [12 + shift, 84 + offset, 84 + shift // 2, 12 + offset],
                fill=(52, 211, 153),
                width=4,
            )
            draw.line(
                [16 + shift, 82 + offset, 80 + shift // 2, 14 + offset],
                fill=(236, 253, 245),
                width=2,
            )
    elif active_move == "chopper_heal":
        # Floating pink sakura petals & healing sparkle cross
        for idx, (px_i, py_i) in enumerate([(2, 3), (13, 2), (1, 9), (14, 8), (6, 1), (10, 2)]):
            dy = ((move_frame + idx) % 4) * 3
            cx, cy = px_i * scale, py_i * scale + dy
            draw.ellipse([cx - 4, cy - 3, cx + 4, cy + 3], fill=(244, 114, 182))
        cx, cy = 8 * scale, 2 * scale
        draw.line([cx - 6, cy, cx + 6, cy], fill=(252, 231, 243), width=3)
        draw.line([cx, cy - 6, cx, cy + 6], fill=(252, 231, 243), width=3)
    elif active_move == "haki_shield":
        # Obsidian & crimson Conqueror's / Armament Haki aura ring
        cx, cy = 8 * scale, 8 * scale
        r = 40 + (move_frame % 2) * 3
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(168, 85, 247), width=3)
        draw.ellipse([cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4], outline=(239, 68, 68), width=2)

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
