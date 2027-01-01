"""Central Pet Brain orchestrator uniting memory, emotion, personality, autonomy, and evolution."""

from __future__ import annotations

import ast
import operator
import random
import re
import threading
from typing import Any

from ..ai_ollama import check_ollama_status, ollama_chat_text
from ..config import AppConfig
from ..db import ActivityDB, today_str
from ..intelligence.behaviour import AutonomousEngine
from ..intelligence.computer_memory import ComputerMemoryEngine, is_computer_memory_query
from ..intelligence.emotion import EMOTIONS, EMOTION_STRATEGY, analyze_emotion
from ..intelligence.evolution import EvolutionEngine
from ..intelligence.memory import MemoryEngine
from ..intelligence.personality import PersonalityEngine
from ..intelligence.tasks import TaskEngine, is_task_command

QUICK_RIDDLES: list[tuple[str, str]] = [
    ("I have keys but no locks, space but no room, and you can enter yet never go inside. What am I?", "A keyboard!"),
    ("What gets wetter the more it dries?", "A towel!"),
    ("I speak without a mouth and hear without ears. I have no body, yet wind brings me to life. What am I?", "An echo!"),
    ("The more of me you take, the more you leave behind. What am I?", "Footsteps!"),
]

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_HISTORY_SKIP_SUBSTRINGS = (
    "Tip: start Ollama",
    "Ollama was busy on CPU",
    "Ollama is still starting up",
    "Ollama is awake",
    "Ollama turned off",
    "Could not find ollama.exe",
)


def _eval_ast_math(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_math(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return _SAFE_OPS[type(node.op)](_eval_ast_math(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        left = _eval_ast_math(node.left)
        right = _eval_ast_math(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent too large")
        return _SAFE_OPS[type(node.op)](left, right)
    raise ValueError("unsupported expression")


def _try_eval_math(text: str) -> str | None:
    """Safely evaluate simple arithmetic queries like '2+2' or 'what is 12 * 8?'."""
    raw = text.strip()
    m = re.match(r"^(?:what(?:'s| is)\s+|calculate\s+|solve\s+)?([0-9\s.+\-*/()%^]+)\??$", raw, re.I)
    if not m:
        return None
    expr = m.group(1).strip().replace("^", "**")
    if not any(op in expr for op in ("+", "-", "*", "/", "%")):
        return None
    try:
        val = _eval_ast_math(ast.parse(expr, mode="eval"))
        if abs(val - round(val)) < 1e-9:
            return str(int(round(val)))
        return f"{val:.6g}"
    except Exception:
        return None


class PetBrain:
    """Single orchestration hub coordinating all companion subsystems consistently."""

    def __init__(self, db: ActivityDB, pet_id: str = "default") -> None:
        self.db = db
        self.pet_id = pet_id
        self.memory = MemoryEngine(db, pet_id=pet_id)
        self.computer_memory = ComputerMemoryEngine(db)
        self.tasks = TaskEngine(db)
        self.personality = PersonalityEngine(db, pet_id=pet_id)
        self.autonomy = AutonomousEngine(db, pet_id=pet_id)
        self.evolution = EvolutionEngine(db, pet_id=pet_id)

    def ensure_initialized(self, cfg: AppConfig) -> dict[str, Any]:
        """Ensure the pet profile and personality exist for current config."""
        self.personality.get_traits(skin=cfg.pet_skin, name=cfg.pet_name)
        profile = self.db.get_pet_profile(self.pet_id)
        if profile and (profile.get("name") != cfg.pet_name or profile.get("skin") != cfg.pet_skin):
            self.db.update_pet_fields(
                self.pet_id, {"name": cfg.pet_name, "skin": cfg.pet_skin}
            )
            profile = self.db.get_pet_profile(self.pet_id)
        return profile

    def handle_user_message(
        self,
        user_text: str,
        *,
        cfg: AppConfig,
        live_snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Process one user interaction through Emotion -> Memory -> Personality -> Response -> Evolution."""
        clean_msg = user_text.strip()
        if not clean_msg:
            return {"error": "Message cannot be empty"}

        self.ensure_initialized(cfg)
        day = today_str()
        ollama = check_ollama_status(cfg)
        model = ollama.selected_summary_model if ollama.reachable else None

        snap = live_snapshot or {}
        activity_ctx = (
            f"{snap.get('current_app', 'Desktop')} ({snap.get('current_category', 'other')})"
            + (f" — {snap['current_caption']}" if snap.get("current_caption") else "")
        )

        # 1. Instant contextual emotion cue (<1ms, non-blocking)
        emo = analyze_emotion(clean_msg, activity_context=activity_ctx)
        self.db.update_pet_fields(
            self.pet_id,
            {"user_emotion": emo.emotion, "user_emotion_corrected": 0},
        )

        # 2. Retrieve relevant 5-type memories, computer activity recall, or execute task command
        memories = self.memory.retrieve_relevant(
            clean_msg, limit=6, cfg=cfg, embed_model=model
        )
        memory_ids = [int(m["id"]) for m in memories]
        if is_task_command(clean_msg):
            self.computer_memory.sync_index(days_back=30)
            task_res = self.tasks.compare_papers(cfg=cfg, model=model)
            if task_res.get("ok"):
                reply = (
                    f"Done! I compared **{task_res['papers_count']}** paper(s) for **{task_res['day']}** "
                    f"and saved the structured report locally:\n`{task_res['report_path']}`\n\n"
                    f"Open **Pet Home → Task Agent & Paper Comparison** to view the full side-by-side table."
                )
            else:
                reply = str(task_res.get("error") or "Could not find papers to compare yet.")
            user_msg_id = self.db.add_message(
                pet_id=self.pet_id, day=day, role="user", content=clean_msg,
                detected_emotion=emo.emotion, pet_mood=emo.pet_mood, memory_ids=memory_ids,
            )
            pet_msg_id = self.db.add_message(
                pet_id=self.pet_id, day=day, role="assistant", content=reply,
                detected_emotion=emo.emotion, pet_mood="study", memory_ids=memory_ids,
            )
            return {
                "user_message_id": user_msg_id,
                "assistant_message_id": pet_msg_id,
                "reply": reply,
                "emotion": emo.to_dict(),
                "pet_mood": "study",
                "memories_used": memories,
                "memories_created_count": 0,
                "task_report": task_res,
                "model_used": model or "local-task-engine",
            }
        comp_recall: dict[str, Any] | None = None
        if is_computer_memory_query(clean_msg):
            self.computer_memory.sync_index()
            comp_recall = self.computer_memory.search(
                clean_msg, limit=12, cfg=cfg, embed_model=model
            )
            comp_recall["compressed_context"] = self.computer_memory.compress_results(
                comp_recall["hits"]
            )

        user_msg_id = self.db.add_message(
            pet_id=self.pet_id,
            day=day,
            role="user",
            content=clean_msg,
            detected_emotion=emo.emotion,
            pet_mood=emo.pet_mood,
            memory_ids=memory_ids,
        )

        # 3. Save deterministic memories right away; run deep LLM extraction asynchronously
        new_mems = self.memory.extract_and_store_from_message(clean_msg)
        if model and len(clean_msg.split()) >= 4:
            threading.Thread(
                target=self.memory.extract_and_store_from_message,
                args=(clean_msg,),
                kwargs={"cfg": cfg, "model": model},
                name="piko-mem-extract",
                daemon=True,
            ).start()

        # 4. Gather personality, evolution, and fictional life context
        traits = self.personality.get_traits(skin=cfg.pet_skin, name=cfg.pet_name)
        profile = self.db.get_pet_profile(self.pet_id)
        stats = self.db.get_day_stats(day)
        life_events = self.db.get_life_events(self.pet_id, limit=3)
        recent_msgs = self.db.get_recent_messages(self.pet_id, limit=8)

        # 5. Generate unified response aligned with mood/personality/memories
        reply_text = self._generate_reply(
            user_text=clean_msg,
            cfg=cfg,
            model=model,
            traits=traits,
            profile=profile,
            emo_analysis=emo.to_dict(),
            memories=memories,
            stats=stats,
            activity_ctx=activity_ctx,
            life_events=life_events,
            recent_msgs=recent_msgs,
            comp_recall=comp_recall,
        )

        # 6. Align pet mood, personality adaptation, and 3-axis evolution XP
        lower = clean_msg.lower()
        is_game = any(w in lower for w in ("riddle", "game", "play", "quiz", "trivia"))
        is_learning = any(w in lower for w in ("learn", "study", "exam", "explain", "code", "how"))
        if is_game:
            self.personality.adapt_from_experience("play_game", skin=cfg.pet_skin, name=cfg.pet_name)
        elif emo.emotion in {"sad", "stressed", "frustrated", "tired"}:
            self.personality.adapt_from_experience("supportive_chat", skin=cfg.pet_skin, name=cfg.pet_name)
        elif is_learning:
            self.personality.adapt_from_experience("learning_chat", skin=cfg.pet_skin, name=cfg.pet_name)

        evo = self.evolution.award_xp(
            physical=5,
            intellectual=12 if (new_mems or is_learning) else 6,
            personality=10 if is_game else 8,
            reason="interactive chat",
        )

        pet_msg_id = self.db.add_message(
            pet_id=self.pet_id,
            day=day,
            role="assistant",
            content=reply_text,
            detected_emotion=emo.emotion,
            pet_mood=emo.pet_mood,
            memory_ids=memory_ids,
        )

        return {
            "user_message_id": user_msg_id,
            "assistant_message_id": pet_msg_id,
            "reply": reply_text,
            "emotion": emo.to_dict(),
            "pet_mood": emo.pet_mood,
            "memories_used": memories,
            "memories_created_count": len(new_mems),
            "evolution": evo,
            "model_used": model or "local-companion-rules",
        }

    def correct_emotion(self, message_id: int, correct_emotion: str) -> dict[str, Any]:
        """Allow the user to correct an inferred emotion cleanly."""
        emo = correct_emotion.strip().lower()
        if emo not in EMOTIONS:
            emo = "neutral"
        self.db.correct_message_emotion(message_id, emo)
        self.db.update_pet_fields(
            self.pet_id, {"user_emotion": emo, "user_emotion_corrected": 1}
        )
        strat = EMOTION_STRATEGY.get(emo, EMOTION_STRATEGY["neutral"])
        return {"ok": True, "emotion": emo, "pet_mood": strat["pet_mood"]}

    def _generate_reply(
        self,
        *,
        user_text: str,
        cfg: AppConfig,
        model: str | None,
        traits: dict[str, int],
        profile: dict[str, Any],
        emo_analysis: dict[str, Any],
        memories: list[dict[str, Any]],
        stats: dict[str, Any],
        activity_ctx: str,
        life_events: list[dict[str, Any]],
        recent_msgs: list[dict[str, Any]],
        comp_recall: dict[str, Any] | None = None,
    ) -> str:
        persona = PersonalityEngine.build_persona_prompt(
            cfg.pet_name, cfg.pet_skin, traits, anime_voice=cfg.anime_voice
        )
        mem_block = "\n".join(
            f"- [{m['memory_type']}] {m['content']}" for m in memories
        ) or "- No prior memories saved yet."
        dream_block = "\n".join(
            f"- ({'Fictional' if e['is_fictional'] else 'Event'}) {e['title']}: {e['description']}"
            for e in life_events[:2]
        ) or "- Just hanging out on your desktop."

        comp_block = ""
        if comp_recall and comp_recall.get("hits"):
            comp_block = (
                f"\nPersonal Computer Memory Evidence ({comp_recall['window_label']}):\n"
                f"{comp_recall['compressed_context']}\n"
                f"Artifacts: files={comp_recall['artifacts']['files'][:6]}, "
                f"domains={comp_recall['artifacts']['domains'][:5]}, "
                f"errors={comp_recall['artifacts']['errors'][:5]}\n"
            )

        # Instant exact answer for simple arithmetic queries (e.g. "2+2" -> "4")
        math_ans = _try_eval_math(user_text)
        if math_ans is not None:
            return math_ans

        system_prompt = (
            f"{persona}\n\n"
            "IMPORTANT: Always answer the user's actual message directly, accurately, and naturally first "
            "(for greetings reply warmly, for math/facts give the exact answer, for coding help clearly). "
            "Keep your personality light and natural — NEVER reply with a single random word or repeat old catchphrases.\n\n"
            f"Context: app={activity_ctx}, Focus Score={stats.get('focus_score', 0)}/100, "
            f"Deep Work={round(stats.get('deep_work_sec', 0) / 60)}m, "
            f"emotion cue (non-medical)={emo_analysis['emotion']}.\n"
            f"Memories:\n{mem_block}\n"
            f"{comp_block}"
        )

        if model:
            chat_msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
            seen_assistant: set[str] = set()
            for rm in recent_msgs[:-1]:
                role = str(rm["role"])
                txt = str(rm["content"]).strip()
                if not txt:
                    continue
                if role == "assistant":
                    # Drop glitched, power-status, ultra-short, or repeated replies so 3B model never parrots them
                    if any(s in txt for s in _HISTORY_SKIP_SUBSTRINGS):
                        continue
                    if len(txt) < 16 or txt.lower() in seen_assistant:
                        continue
                    seen_assistant.add(txt.lower())
                chat_msgs.append({"role": role, "content": txt})
            chat_msgs.append({"role": "user", "content": user_text})
            out = ollama_chat_text(
                ollama_url=cfg.ollama_url,
                model=model,
                messages=chat_msgs,
                temperature=0.35,
                num_predict=220,
                timeout_sec=90.0,
            )
            if out:
                return out
            return (
                f"{cfg.pet_name} is here! Ollama was busy on CPU for a moment — "
                f"send your message again in a few seconds."
            )

        return self._offline_companion_reply(
            user_text=user_text,
            cfg=cfg,
            emo_analysis=emo_analysis,
            memories=memories,
            stats=stats,
            life_events=life_events,
            comp_recall=comp_recall,
        )

    @staticmethod
    def _offline_companion_reply(
        *,
        user_text: str,
        cfg: AppConfig,
        emo_analysis: dict[str, Any],
        memories: list[dict[str, Any]],
        stats: dict[str, Any],
        life_events: list[dict[str, Any]],
        comp_recall: dict[str, Any] | None = None,
    ) -> str:
        lower = user_text.lower()
        name = cfg.pet_name

        if comp_recall is not None:
            return ComputerMemoryEngine._offline_answer(comp_recall)

        clean_low = lower.strip("!.? ")
        if clean_low in {"hi", "hey", "hello", "helo", "yo", "hola", "good morning", "good evening"}:
            return (
                f"Hey! {name} here — ready when you are! "
                f"Type `wake up` to start local AI (Ollama), or ask about your focus/summary anytime."
            )

        if any(w in lower for w in ("riddle", "game", "play", "quiz")):
            q, a = random.choice(QUICK_RIDDLES)
            return f"Ooh, mini-riddle time! {q}\n(Hint: ask me or peek — answer: ||{a}||)"

        if "remember" in lower or "memory" in lower:
            if memories:
                top = "; ".join(m["content"] for m in memories[:3])
                return f"I remember these about us: {top}."
            return "I don't have saved memories yet — tell me about what you're working on or an upcoming goal and I'll remember!"

        if "day" in lower or "focus" in lower or "summary" in lower or "doing" in lower:
            mins = round(stats.get("deep_work_sec", 0) / 60)
            return (
                f"So far today your Focus Score is {stats.get('focus_score', 0)}/100 with {mins}m of deep work "
                f"and {stats.get('context_switches', 0)} window switches. Want me to generate your full End-of-Day summary?"
            )

        if "dream" in lower or "adventure" in lower:
            fict = next((e for e in life_events if e["is_fictional"]), None)
            if fict:
                return f"{fict['description']} (Just my little virtual daydream while keeping you company!)"

        mem_ref = f" I still remember: \"{memories[0]['content']}\"." if memories else ""
        emo = emo_analysis["emotion"]
        if emo in {"sad", "stressed", "frustrated"}:
            return (
                f"I hear you — things feel a bit heavy right now.{mem_ref} "
                f"Let's take just one tiny 2-minute step together (or pause for water), no rush."
            )
        if emo == "tired":
            return f"You sound worn out.{mem_ref} Keep it super light and give yourself permission to wrap up soon."
        if emo in {"happy", "excited"}:
            return f"Love that energy!{mem_ref} {name} is cheering you on!"
        if emo == "bored":
            q, _ = random.choice(QUICK_RIDDLES)
            return f"Boredom alert! Want a 60-second brain reset? {q}"

        return (
            f"Got it — I've noted that down!{mem_ref} "
            f"(Tip: start Ollama with a local model like `qwen2.5:3b` for rich open-ended conversation.)"
        )
