"""Autonomous daily life simulation, quiet hours, and clearly-labeled fictional adventures."""

from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from ..ai_ollama import ollama_chat_json
from ..config import AppConfig
from ..db import ActivityDB, today_str

FICTIONAL_LOCATIONS = (
    "Whispering Paper Library",
    "Mossy Lantern Rooftop",
    "Clockwork Tea Garden",
    "Starlight Pixel Harbor",
    "Cloudstep Observatory",
)

FICTIONAL_DISCOVERIES = (
    "a tiny brass compass that points toward unfinished curiosity",
    "a floating origami crane carrying yesterday's half-remembered riddle",
    "a warm glowing pebble shaped like a semicolon",
    "a friendly sleepy hedgehog guarding a stack of miniature notebooks",
    "a jar of rainbow dust labeled 'Take a 5-minute stretch'",
)


def is_in_quiet_hours(now: datetime, start_hhmm: str, end_hhmm: str) -> bool:
    """Return True if current local HH:MM falls within user-configured quiet hours."""
    curr = now.strftime("%H:%M")
    if start_hhmm <= end_hhmm:
        return start_hhmm <= curr < end_hhmm
    # Overnight window e.g. 22:30 -> 07:30
    return curr >= start_hhmm or curr < end_hhmm


def select_pet_activity(
    *,
    energy: int,
    mood: str,
    user_available: bool,
    now: datetime,
    cfg: AppConfig,
) -> str:
    """Select the pet's simulated activity based on time of day, energy, mood, and quiet hours."""
    if is_in_quiet_hours(now, cfg.quiet_hours_start, cfg.quiet_hours_end) or energy < 20:
        return "resting"
    hour = now.hour
    if 6 <= hour < 11:
        return "waking_up"
    if mood == "bored":
        return "playing"
    if 18 <= hour < 22 and user_available:
        return "social_checkin"
    if user_available and energy >= 45:
        return "companion_watch"
    return "exploring"


class AutonomousEngine:
    """Drives simulated pet routine, fictional dreams/adventures, and throttled nudges."""

    def __init__(self, db: ActivityDB, pet_id: str = "default") -> None:
        self.db = db
        self.pet_id = pet_id

    def step_autonomy(
        self,
        *,
        cfg: AppConfig,
        user_idle: bool,
        now: datetime | None = None,
        summary_model: str | None = None,
    ) -> dict[str, Any]:
        """Advance simulated energy/activity and periodically generate a fictional dream or note."""
        now = now or datetime.now()
        day = now.strftime("%Y-%m-%d")
        profile = self.db.get_pet_profile(self.pet_id)
        if not profile:
            return {}

        energy = int(profile.get("energy", 80))
        mood = str(profile.get("current_activity", "exploring"))
        quiet = is_in_quiet_hours(now, cfg.quiet_hours_start, cfg.quiet_hours_end)

        activity = select_pet_activity(
            energy=energy,
            mood=mood,
            user_available=not user_idle,
            now=now,
            cfg=cfg,
        )

        # Gentle natural energy oscillation (never drops to painful/punishing state)
        if activity == "resting":
            energy = min(100, energy + 4)
        elif activity in {"playing", "exploring"}:
            energy = max(25, energy - 2)
        else:
            energy = max(30, min(95, energy))

        self.db.update_pet_fields(
            self.pet_id,
            {
                "energy": energy,
                "current_activity": activity,
                "last_activity_at": now.isoformat(timespec="seconds"),
            },
        )

        events_today = [e for e in self.db.get_life_events(self.pet_id, limit=15) if e["day"] == day]
        has_morning_dream = any(e["event_type"] == "fictional_dream" for e in events_today)
        has_afternoon_adv = any(e["event_type"] == "fictional_adventure" for e in events_today)

        created_event: dict[str, Any] | None = None
        if not has_morning_dream and 6 <= now.hour < 14:
            created_event = self._create_fictional_story(
                day=day,
                event_type="fictional_dream",
                pet_name=cfg.pet_name,
                skin=cfg.pet_skin,
                traits=profile.get("traits", {}),
                cfg=cfg,
                model=summary_model,
            )
        elif not has_afternoon_adv and 14 <= now.hour < 21 and not quiet:
            created_event = self._create_fictional_story(
                day=day,
                event_type="fictional_adventure",
                pet_name=cfg.pet_name,
                skin=cfg.pet_skin,
                traits=profile.get("traits", {}),
                cfg=cfg,
                model=summary_model,
            )

        proactive_msg = self._maybe_proactive_nudge(
            profile=profile,
            cfg=cfg,
            now=now,
            quiet=quiet,
            user_idle=user_idle,
            created_event=created_event,
        )
        return {
            "activity": activity,
            "energy": energy,
            "quiet_hours": quiet,
            "created_event": created_event,
            "proactive_message": proactive_msg,
        }

    def create_adventure_now(
        self,
        *,
        cfg: AppConfig,
        summary_model: str | None = None,
        event_type: str = "fictional_adventure",
    ) -> dict[str, Any]:
        """Generate an on-demand clearly labeled fictional pet adventure or dream."""
        profile = self.db.get_pet_profile(self.pet_id)
        return self._create_fictional_story(
            day=today_str(),
            event_type=event_type,
            pet_name=cfg.pet_name,
            skin=cfg.pet_skin,
            traits=profile.get("traits", {}),
            cfg=cfg,
            model=summary_model,
        )

    def _create_fictional_story(
        self,
        *,
        day: str,
        event_type: str,
        pet_name: str,
        skin: str,
        traits: dict[str, Any],
        cfg: AppConfig,
        model: str | None,
    ) -> dict[str, Any]:
        kind_label = "Fictional Dream" if event_type == "fictional_dream" else "Fictional Adventure"
        title = ""
        desc = ""

        if model:
            prompt = (
                f"Write a short, whimsical {kind_label.lower()} (2 sentences max) experienced by {pet_name} (a {skin} digital pet) "
                f"in its own virtual world (curiosity={traits.get('curiosity', 70)}, playfulness={traits.get('playfulness', 70)}).\n"
                "Make clear it happened in its virtual imagination, never claiming real-world actions.\n"
                'Reply with ONLY JSON: {"title": "short 3-6 word title", "description": "2 vivid sentences"}'
            )
            res = ollama_chat_json(
                ollama_url=cfg.ollama_url,
                model=model,
                prompt=prompt,
                temperature=0.7,
                num_predict=140,
            )
            title = str(res.get("title") or "").strip()
            desc = str(res.get("description") or "").strip()

        if not title or not desc:
            loc = random.choice(FICTIONAL_LOCATIONS)
            item = random.choice(FICTIONAL_DISCOVERIES)
            if event_type == "fictional_dream":
                title = f"Dreamed of the {loc}"
                desc = (
                    f"[Fictional Dream] While resting last night, {pet_name} wandered through the {loc} "
                    f"and discovered {item}."
                )
            else:
                title = f"Explored the {loc}"
                desc = (
                    f"[Fictional Adventure] In its virtual world today, {pet_name} visited the {loc} "
                    f"and spotted {item}."
                )
        elif not desc.startswith("[Fictional"):
            desc = f"[{kind_label}] {desc}"

        eid = self.db.add_life_event(
            pet_id=self.pet_id,
            day=day,
            event_type=event_type,
            title=title,
            description=desc,
            is_fictional=True,
        )
        return {
            "id": eid,
            "day": day,
            "event_type": event_type,
            "title": title,
            "description": desc,
            "is_fictional": True,
        }

    def _maybe_proactive_nudge(
        self,
        *,
        profile: dict[str, Any],
        cfg: AppConfig,
        now: datetime,
        quiet: bool,
        user_idle: bool,
        created_event: dict[str, Any] | None,
    ) -> str:
        if not cfg.proactive_enabled or quiet or user_idle:
            return ""
        last_p = str(profile.get("last_proactive_at") or "")
        if last_p:
            try:
                elapsed_min = (now - datetime.fromisoformat(last_p)).total_seconds() / 60.0
                if elapsed_min < cfg.proactive_cooldown_min:
                    return ""
            except ValueError:
                pass

        if created_event:
            self.db.update_pet_fields(
                self.pet_id, {"last_proactive_at": now.isoformat(timespec="seconds")}
            )
            return f"{created_event['title']} — {created_event['description']}"
        return ""
