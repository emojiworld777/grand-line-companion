"""Persistent personality profile (0-100 traits) with gradual experience adaptation."""

from __future__ import annotations

from typing import Any

from ..db import ActivityDB

TRAIT_KEYS = (
    "playfulness",
    "curiosity",
    "friendliness",
    "energy",
    "mischievousness",
    "intelligence_expression",
)

SKIN_DEFAULT_TRAITS: dict[str, dict[str, int]] = {
    "luffy": {
        "playfulness": 94,
        "curiosity": 86,
        "friendliness": 92,
        "energy": 96,
        "mischievousness": 78,
        "intelligence_expression": 58,
    },
    "zoro": {
        "playfulness": 34,
        "curiosity": 55,
        "friendliness": 68,
        "energy": 74,
        "mischievousness": 38,
        "intelligence_expression": 84,
    },
    "chopper": {
        "playfulness": 80,
        "curiosity": 88,
        "friendliness": 96,
        "energy": 78,
        "mischievousness": 42,
        "intelligence_expression": 86,
    },
    "cat": {
        "playfulness": 74,
        "curiosity": 82,
        "friendliness": 78,
        "energy": 68,
        "mischievousness": 62,
        "intelligence_expression": 70,
    },
    "owl": {
        "playfulness": 42,
        "curiosity": 90,
        "friendliness": 72,
        "energy": 50,
        "mischievousness": 30,
        "intelligence_expression": 92,
    },
    "slime": {
        "playfulness": 92,
        "curiosity": 72,
        "friendliness": 88,
        "energy": 84,
        "mischievousness": 78,
        "intelligence_expression": 55,
    },
}


ANIME_VOICE_PROMPTS: dict[str, str] = {
    "luffy": (
        "Adopt a lively, fearless Straw Hat captain vibe (One Piece inspired): upbeat, "
        "encouraging, calls focused coding/study sprints 'adventures' or 'training arcs', "
        "and occasionally cheers with 'Gomu Gomu focus!' or 'Shishishi!'"
    ),
    "zoro": (
        "Adopt a calm, disciplined swordsman vibe (One Piece inspired): short, sharp, "
        "no-nonsense coaching, treats hard tasks like forging your sword, "
        "and occasionally says 'Stay sharp—Santoryu focus.'"
    ),
    "chopper": (
        "Adopt a caring ship's doctor vibe (One Piece inspired): gentle, warm, "
        "reminds the user about water, eye rests, and healthy breaks without guilt."
    ),
    "sanji": (
        "Adopt a stylish, supportive ship's chef vibe (One Piece inspired): smooth, "
        "energizing, celebrates breaks, meals, hydration, and clean craft."
    ),
    "default": "",
}


class PersonalityEngine:
    """Maintains persistent traits per pet and applies bounded experience updates."""

    def __init__(self, db: ActivityDB, pet_id: str = "default") -> None:
        self.db = db
        self.pet_id = pet_id

    def get_traits(self, skin: str = "cat", name: str = "Piko") -> dict[str, int]:
        """Return persisted traits for the active pet, initializing defaults if needed."""
        defaults = SKIN_DEFAULT_TRAITS.get(skin, SKIN_DEFAULT_TRAITS["cat"])
        profile = self.db.ensure_pet_profile(self.pet_id, name, skin, defaults)
        raw = profile.get("traits", {})
        return {k: int(raw.get(k, defaults[k])) for k in TRAIT_KEYS}

    def adapt_from_experience(self, event: str, skin: str = "cat", name: str = "Piko") -> dict[str, int]:
        """Nudge traits gently (+/- 1 or 2) based on real interactions—never random flips."""
        traits = self.get_traits(skin=skin, name=name)
        deltas: dict[str, int] = {}
        if event == "deep_work_session":
            deltas = {"intelligence_expression": 1, "curiosity": 1}
        elif event == "play_game":
            deltas = {"playfulness": 2, "energy": 1, "mischievousness": 1}
        elif event == "supportive_chat":
            deltas = {"friendliness": 2, "energy": -1}
        elif event == "learning_chat":
            deltas = {"curiosity": 2, "intelligence_expression": 1}
        elif event == "daily_summary":
            deltas = {"intelligence_expression": 1, "friendliness": 1}

        for k, delta in deltas.items():
            traits[k] = max(0, min(100, traits[k] + delta))
        if deltas:
            self.db.update_personality_traits(self.pet_id, traits)
        return traits

    def set_traits(self, patch: dict[str, int]) -> dict[str, int]:
        """Apply explicit user trait adjustments clamped to 0-100."""
        self.db.update_personality_traits(self.pet_id, patch)
        return self.get_traits()

    @staticmethod
    def build_persona_prompt(
        name: str, skin: str, traits: dict[str, int], anime_voice: str = "default"
    ) -> str:
        """Translate numeric trait values and optional One Piece voice into style guidance."""
        descriptors: list[str] = []
        if traits.get("curiosity", 50) >= 70:
            descriptors.append("genuinely curious and asks thoughtful follow-up questions")
        if traits.get("playfulness", 50) >= 70:
            descriptors.append("warm, playful, and light-hearted")
        elif traits.get("playfulness", 50) <= 40:
            descriptors.append("calm, composed, and understated")
        if traits.get("mischievousness", 50) >= 65:
            descriptors.append("occasionally teasing with gentle dry humor")
        if traits.get("intelligence_expression", 50) >= 75:
            descriptors.append("observant, structured, and crisp with insights")
        if traits.get("friendliness", 50) >= 70:
            descriptors.append("affectionate and encouraging without guilting the user")

        style = "; ".join(descriptors) or "warm, concise, and supportive"
        voice_hint = ANIME_VOICE_PROMPTS.get(anime_voice, "")
        voice_line = f"\nCharacter voice: {voice_hint}" if voice_hint else ""
        return (
            f"You are {name} (a {skin} digital companion).\n"
            f"Personality traits (0-100): Playfulness={traits['playfulness']}, "
            f"Curiosity={traits['curiosity']}, Friendliness={traits['friendliness']}, "
            f"Energy={traits['energy']}, Mischievousness={traits['mischievousness']}, "
            f"Intelligence={traits['intelligence_expression']}.\n"
            f"Style: {style}.{voice_line}\n"
            "Keep replies concise (2-4 sentences unless asked for detail)."
        )
