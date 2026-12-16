"""Three-axis pet evolution system: Physical, Intellectual, and Personality growth."""

from __future__ import annotations

import json
from typing import Any

from ..db import ActivityDB

PHYSICAL_TIERS: list[tuple[int, str, str]] = [
    (0, "Sprout", "none"),
    (120, "Companion", "scarf"),
    (360, "Guardian", "crown"),
    (800, "Ascendant", "aura"),
]

INTELLECTUAL_TIERS: list[tuple[int, str, str]] = [
    (0, "Observer", "Pattern Spotter"),
    (100, "Pattern Finder", "Memory Weaver"),
    (300, "Scholar", "Focus Strategist"),
    (700, "Sage", "Creative Partner"),
]

PERSONALITY_TIERS: list[tuple[int, str, str]] = [
    (0, "Awakening", "First Bond"),
    (90, "Expressive", "Inside Jokes"),
    (260, "Bonded", "Trusted Companion"),
    (600, "Soulmate", "Shared History"),
]


def _tier_for_xp(xp: int, tiers: list[tuple[int, str, str]]) -> tuple[str, str, int | None]:
    current_stage = tiers[0][1]
    unlocked_item = tiers[0][2]
    next_xp: int | None = None
    for idx, (req, stage, unlock) in enumerate(tiers):
        if xp >= req:
            current_stage = stage
            unlocked_item = unlock
            next_xp = tiers[idx + 1][0] if idx + 1 < len(tiers) else None
    return current_stage, unlocked_item, next_xp


class EvolutionEngine:
    """Awards positive, non-punitive XP across Physical, Intellectual, and Personality axes."""

    def __init__(self, db: ActivityDB, pet_id: str = "default") -> None:
        self.db = db
        self.pet_id = pet_id

    def award_xp(
        self,
        *,
        physical: int = 0,
        intellectual: int = 0,
        personality: int = 0,
        reason: str = "",
    ) -> dict[str, Any]:
        """Increment XP on the three axes and record any newly reached evolution milestones."""
        profile = self.db.get_pet_profile(self.pet_id)
        if not profile:
            return {}

        p_xp = int(profile.get("physical_xp", 0)) + max(0, physical)
        i_xp = int(profile.get("intellectual_xp", 0)) + max(0, intellectual)
        s_xp = int(profile.get("personality_xp", 0)) + max(0, personality)

        p_stage, p_acc, p_next = _tier_for_xp(p_xp, PHYSICAL_TIERS)
        i_stage, i_skill, i_next = _tier_for_xp(i_xp, INTELLECTUAL_TIERS)
        s_stage, s_badge, s_next = _tier_for_xp(s_xp, PERSONALITY_TIERS)

        accessories = list(profile.get("unlocked_accessories") or [])
        skills = list(profile.get("unlocked_skills") or ["Pattern Spotter"])

        for req, stg, acc in PHYSICAL_TIERS:
            if p_xp >= req and acc != "none" and acc not in accessories:
                accessories.append(acc)
                self.db.add_evolution_milestone(
                    pet_id=self.pet_id,
                    axis="physical",
                    milestone=f"Physical Stage: {stg}",
                    details=f"Unlocked accessory '{acc}' ({reason or 'shared time together'}).",
                )

        for req, stg, skl in INTELLECTUAL_TIERS:
            if i_xp >= req and skl not in skills:
                skills.append(skl)
                self.db.add_evolution_milestone(
                    pet_id=self.pet_id,
                    axis="intellectual",
                    milestone=f"Intellectual Stage: {stg}",
                    details=f"Unlocked ability '{skl}' ({reason or 'learning & memories'}).",
                )

        if s_stage != profile.get("personality_stage"):
            self.db.add_evolution_milestone(
                pet_id=self.pet_id,
                axis="personality",
                milestone=f"Personality Stage: {s_stage}",
                details=f"Reached '{s_badge}' bond ({reason or 'conversations & reflections'}).",
            )

        self.db.update_pet_fields(
            self.pet_id,
            {
                "physical_xp": p_xp,
                "intellectual_xp": i_xp,
                "personality_xp": s_xp,
                "physical_stage": p_stage,
                "intellectual_stage": i_stage,
                "personality_stage": s_stage,
                "unlocked_accessories_json": json.dumps(accessories),
                "unlocked_skills_json": json.dumps(skills),
            },
        )
        return {
            "physical": {"xp": p_xp, "stage": p_stage, "next_xp": p_next, "accessories": accessories},
            "intellectual": {"xp": i_xp, "stage": i_stage, "next_xp": i_next, "skills": skills},
            "personality": {"xp": s_xp, "stage": s_stage, "next_xp": s_next},
        }

    def get_progress(self) -> dict[str, Any]:
        """Return current evolution stages, XP, next thresholds, and milestone history."""
        profile = self.db.get_pet_profile(self.pet_id)
        if not profile:
            return {}
        p_xp = int(profile.get("physical_xp", 0))
        i_xp = int(profile.get("intellectual_xp", 0))
        s_xp = int(profile.get("personality_xp", 0))
        p_stage, _, p_next = _tier_for_xp(p_xp, PHYSICAL_TIERS)
        i_stage, _, i_next = _tier_for_xp(i_xp, INTELLECTUAL_TIERS)
        s_stage, _, s_next = _tier_for_xp(s_xp, PERSONALITY_TIERS)
        return {
            "physical": {
                "xp": p_xp,
                "stage": p_stage,
                "next_xp": p_next,
                "accessories": profile.get("unlocked_accessories", []),
            },
            "intellectual": {
                "xp": i_xp,
                "stage": i_stage,
                "next_xp": i_next,
                "skills": profile.get("unlocked_skills", []),
            },
            "personality": {
                "xp": s_xp,
                "stage": s_stage,
                "next_xp": s_next,
            },
            "history": self.db.get_evolution_history(self.pet_id, limit=20),
        }
