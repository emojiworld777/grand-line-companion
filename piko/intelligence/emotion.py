"""Contextual emotional intelligence with user-correctable state (non-diagnostic)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..ai_ollama import ollama_chat_json
from ..config import AppConfig

EMOTIONS = (
    "happy",
    "excited",
    "frustrated",
    "sad",
    "bored",
    "tired",
    "stressed",
    "neutral",
)

EMOTION_STRATEGY: dict[str, dict[str, str]] = {
    "happy": {
        "pet_mood": "happy",
        "guidance": "Celebrate warmly with the user and reinforce what went well.",
    },
    "excited": {
        "pet_mood": "happy",
        "guidance": "Match their momentum enthusiastically and help channel energy into next step.",
    },
    "frustrated": {
        "pet_mood": "study",
        "guidance": "Stay calm, validate the friction briefly, and suggest one tiny concrete reset.",
    },
    "sad": {
        "pet_mood": "study",
        "guidance": "Offer warm, gentle companionship with zero pressure or toxic positivity.",
    },
    "bored": {
        "pet_mood": "distracted",
        "guidance": "Suggest a quick 2-minute riddle, mini-challenge, or fun creative break.",
    },
    "tired": {
        "pet_mood": "sleeping",
        "guidance": "Keep interaction brief, low-stimulation, and encourage resting soon.",
    },
    "stressed": {
        "pet_mood": "study",
        "guidance": "Offer a calm, grounding step-by-step anchor; never act as medical advice.",
    },
    "neutral": {
        "pet_mood": "happy",
        "guidance": "Respond naturally according to your personality traits and context.",
    },
}

LEXICON: dict[str, tuple[str, ...]] = {
    "excited": ("awesome", "amazing", "yay", "woohoo", "nailed it", "hyped", "finished", "shipped", "crushed it"),
    "happy": ("happy", "glad", "good day", "great", "proud", "relaxed", "nice"),
    "frustrated": ("annoyed", "stuck", "broken", "bug", "ugh", "hate this", "frustrated", "failing"),
    "sad": ("sad", "down", "lonely", "upset", "disappointed", "bummed"),
    "bored": ("bored", "nothing to do", "meh", "unmotivated", "dull"),
    "tired": ("tired", "sleepy", "exhausted", "drained", "yawn", "need sleep"),
    "stressed": ("stressed", "anxious", "overwhelmed", "deadline", "panic", "worried", "too much"),
}


@dataclass
class EmotionAnalysis:
    """Detected conversational emotion and corresponding non-diagnostic pet response posture."""

    emotion: str
    confidence: float
    pet_mood: str
    guidance: str
    disclaimer: str = "Supportive companion cue only — not a medical or psychological assessment."

    def to_dict(self) -> dict[str, Any]:
        return {
            "emotion": self.emotion,
            "confidence": self.confidence,
            "pet_mood": self.pet_mood,
            "guidance": self.guidance,
            "disclaimer": self.disclaimer,
        }


def analyze_emotion(
    message: str,
    *,
    activity_context: str = "",
    cfg: AppConfig | None = None,
    model: str | None = None,
) -> EmotionAnalysis:
    """Detect conversational emotional context using local Ollama or fast lexicon rules."""
    detected = ""
    confidence = 0.72

    if cfg and model and len(message.strip()) > 3:
        prompt = (
            f"User message: {message}\n"
            f"Recent desktop context: {activity_context or 'unknown'}\n\n"
            "Classify the user's current emotional tone into ONE of: "
            "[happy, excited, frustrated, sad, bored, tired, stressed, neutral].\n"
            'Reply with ONLY valid JSON: {"emotion": "...", "confidence": 0.0_to_1.0}'
        )
        res = ollama_chat_json(
            ollama_url=cfg.ollama_url,
            model=model,
            prompt=prompt,
            temperature=0.05,
            num_predict=80,
        )
        cand = str(res.get("emotion", "")).strip().lower()
        if cand in EMOTIONS:
            detected = cand
            confidence = max(0.3, min(0.99, float(res.get("confidence", 0.75))))

    if not detected:
        lower = message.lower()
        detected = "neutral"
        for emotion, cues in LEXICON.items():
            if any(c in lower for c in cues):
                detected = emotion
                confidence = 0.78
                break

    strat = EMOTION_STRATEGY.get(detected, EMOTION_STRATEGY["neutral"])
    return EmotionAnalysis(
        emotion=detected,
        confidence=confidence,
        pet_mood=strat["pet_mood"],
        guidance=strat["guidance"],
    )
