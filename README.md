# Piko — Local AI Desktop Companion & Activity Pet

A **100% private, offline-first Windows desktop companion** that lives on your screen as an animated pixel-art pet, tracks your work cadence every 5 seconds using local AI (**Ollama**), remembers conversations across days, and writes an actionable **End-of-Day Summary** before auto-deleting raw screenshots.

No cloud API keys, no telemetry, and no recurring API costs.

---

## Core Features

1. **5-Second Activity Tracking + Smart Frame Deduplication**
   - Polls the active foreground app, window title, user idle time, and screen every **5 seconds**.
   - Downscales frames and computes a lightweight `64x36` grayscale Mean Absolute Difference (MAD) so static screens don't spam disk or CPU.
2. **Privacy Shield & Auto-Cleanup**
   - Checks a configurable **process + keyword blocklist** (`1password`, `bitwarden`, `keepass`, `incognito`, `inprivate`, `banking`, `.env`, etc.) **before** capturing any screenshot.
   - Default retention (`delete_after_summary`) automatically deletes raw JPEG screenshots for a day as soon as the End-of-Day Summary is generated, keeping only compact text logs and summaries.
   - Includes 1-click **Pause (15m / 1h / manual)** and **Wipe Today's Screenshots** controls.
3. **Local AI Vision & End-of-Day Coaching (`Ollama`)**
   - Auto-detects local models at `http://127.0.0.1:11434` (recommended single model: `qwen2.5vl:3b`, or `moondream` + `qwen2.5:3b`).
   - Background vision worker captions keyframes at a CPU-friendly cadence (`45s` default) and yields immediately to user chat via a priority lock.
   - Generates a daily report with **Focus Score (0–100)**, **Time Breakdown**, **Context Switches**, **What You Did**, and **Concrete Tweaks for Tomorrow**.
4. **Central Pet Brain (`piko/brain/orchestrator.py`)**
   - **5-Type Long-Term Memory:** `personal`, `episodic`, `emotional_context`, `routine`, and `relationship` memories ranked by similarity, importance, recency, and pin status—editable/deletable in the Memory Journal.
   - **Persistent Personality Engine:** 6 bounded `0–100` traits (`playfulness`, `curiosity`, `friendliness`, `energy`, `mischievousness`, `intelligence_expression`) tailored per character (`Piko` cat, `Hoot` owl, `Mochi` slime).
   - **Correctable Emotion Cues:** Detects conversational tone (`happy`, `excited`, `frustrated`, `sad`, `bored`, `tired`, `stressed`, `neutral`) with 1-click user correction and explicit non-medical posture.
   - **Autonomous Life & Fictional Dreams:** Time-of-day routine with configurable quiet hours, proactive cooldowns, and clearly tagged `[Fictional]` daydreams/adventures kept separate from real owner logs.
   - **3-Axis Non-Punitive Evolution:** Tracks **Physical** (unlocks `scarf`, `crown`, `aura` pixel accessories), **Intellectual** (skills), and **Personality** growth without penalizing time away.
5. **Floating Desktop Pet + 4-Tab Local Web App**
   - Transparent, always-on-top Tkinter pixel-art widget with drag positioning, quick-chat speech bubble, native summary popup, and Windows Startup auto-launch support.
   - Offline FastAPI dashboard at `http://127.0.0.1:8765` with **Pet Home & Activity**, **AI Chat**, **Memory Journal**, and **Personality, Evolution & Settings**.

---

## How It Works (Architecture)

```text
Every 5s Tick (Win32 ctypes + PIL.ImageGrab)
   ├── Private app/keyword or Idle? ──▶ Skip screenshot, log redacted/idle tick
   └── Active & unblocked ──▶ 64x36 MAD diff vs previous frame
                                  ├── Unchanged ──▶ Extend active SQLite segment (+5s)
                                  └── Changed / >=60s ──▶ Save JPEG keyframe ──▶ Pending queue (max 3 live)
                                                                                     │
Background Vision Worker (yields to User Chat via priority lock) ◀───────────────────┘
   └── Resizes to 512px ──▶ Ollama (/api/chat) ──▶ Updates segment caption & category

User Chat / Quick Bubble ──▶ Pet Brain Orchestrator
   ├── Lexicon / Context Emotion Cue (user-correctable)
   ├── 5-Type Memory Retrieval (lexical/vector + importance + recency)
   ├── Persistent Personality Prompt + Evolution Stage + Desktop Context
   └── Local Ollama Reply (or deterministic offline fallback) ──▶ Async Memory Extraction + XP

End-of-Day (21:30 auto or On-Demand)
   └── Aggregates segments + captions ──▶ Ollama Daily Summary ──▶ Saves Markdown + Deletes raw JPEGs
```

---

## Accuracy, Performance & Limitations

Understanding what is exact vs. approximate helps you configure Piko effectively:

| Component | How it is measured | Observed Accuracy / Behavior |
|---|---|---|
| **App & Time Tracking** | Win32 `GetForegroundWindow`, `psutil`, `GetLastInputInfo` every `5s` | Exact active process & window-title tracking accurate to **±5 seconds**; idle breaks detected after `120s` (configurable) with no keyboard/mouse input. |
| **Screen Change Detection** | `64×36` grayscale Mean Absolute Difference (`diff_threshold = 0.025`) | Filters identical static frames without running heavy ML models; forced keyframe every `60s` catches subtle updates. |
| **Rule-Based Classification** | Keyword & `.exe` matching (`piko/window_info.py`) | Instant (`<1 ms`) fallback categorization into `coding`, `study`, `design`, `communication`, `entertainment`, `browsing`, `system`, `other`. Generic browsers without recognizable tab titles fall back to `browsing` unless vision captions them. |
| **Local AI Vision (`qwen2.5vl:3b`)** | `512px` downscaled JPEG sent to Ollama | Verified on **CPU-only Windows (12.7 GB RAM, 12 cores, no CUDA)**: reads IDE/browser context accurately in 1-sentence captions; stale backlogs (>3 pending) are pruned to `rule_only` so CPU stays responsive. |
| **Local Chat Latency** | `qwen2.5vl:3b` via Ollama on CPU-only laptop | Measured **~1.3s** raw prompt and **~24s** on cold model load with full Pet Brain prompt; subsequent turns while model is resident in RAM are faster. |
| **Emotion Cues** | Lexicon + context cues (`piko/intelligence/emotion.py`) | Best-effort conversational tone hint only—**never a medical or psychological assessment**, and users can correct any misread emotion in 1 click. |
| **Privacy Filtering** | Process name & window title substring match | Skips screenshot **before** capture when matched. Apps that do not expose sensitive state in the window title must be added to blocked processes/keywords or paused manually. |

---

## Installation (Windows 10 / 11)

### 1. Prerequisites
- **Python 3.10+** (tested on **Python 3.12.10** with built-in `tkinter`)
- **Ollama** (optional for offline rule mode, required for local AI vision & open-ended chat)

### 2. Clone & Install Dependencies
```powershell
git clone https://github.com/<your-username>/piko-pet.git
cd piko-pet
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
*(If running with your global Python 3.12 where dependencies are already installed, you can skip creating `.venv`.)*

### 3. Install & Connect Local AI (100% Free via Ollama)
```powershell
winget install Ollama.Ollama
ollama pull qwen2.5vl:3b
```
- `qwen2.5vl:3b` (~3.2 GB) handles **both** 5-second screenshot vision and chat/daily summaries on a 12 GB RAM CPU laptop.
- **Even lighter 2-model option:** `ollama pull moondream` (vision, ~1.7 GB) + `ollama pull qwen2.5:3b` (chat/summary, ~1.9 GB).
- No API key is required—Piko auto-connects to `http://127.0.0.1:11434`.

### 4. Launch Piko
```powershell
python run.py --open-dashboard
```
- Or double-click `run_pet.bat` to launch silently via `pythonw.exe` and open the dashboard.
- Run headless without the floating desktop widget: `python run.py --headless --open-dashboard`

### 5. Optional: Auto-Start on Windows Boot
- Open `http://127.0.0.1:8765` → **Personality, Evolution & Settings** → set **Auto-start on Windows Boot** to **Enabled** and click **Save Settings**.
- Or enable via CLI:
  ```powershell
  python -c "from piko.autostart import enable_autostart; print(enable_autostart())"
  ```
- This creates a reversible Windows Startup shortcut (`PikoAICompanion.lnk`) running `pythonw.exe run.py` silently, protected by a single-instance mutex so duplicate pets never spawn.

---

## Running Tests

The repository includes an automated `pytest` suite covering privacy blocklists, retention cleanup, frame diffing, SQLite activity merging, Ollama mocks, Pet Brain memory/personality/emotion/autonomy/evolution, FastAPI endpoints, and Windows Startup shortcut management:

```powershell
python -m pytest -v
```

---

## Project Structure

```text
piko-pet/
├── run.py                          # Entrypoint + Win32 single-instance lock
├── run_pet.bat                     # Silent Windows launcher (pythonw.exe)
├── requirements.txt                # Runtime & test dependencies
├── piko/
│   ├── ai_ollama.py                # Local Ollama discovery, vision & summary client
│   ├── autostart.py                # Windows Startup .lnk shortcut helper
│   ├── capture.py                  # 5s screen grab, 64x36 MAD diff, JPEG keyframe save
│   ├── config.py                   # Persistent AppConfig & defaults
│   ├── dashboard.py                # FastAPI server + 4-tab offline companion web UI
│   ├── db.py                       # Thread-safe SQLite repository (WAL mode)
│   ├── pet_ui.py                   # Floating transparent Tkinter pet + quick-chat bubble
│   ├── privacy.py                  # Pre-capture blocklist & retention cleanup
│   ├── sprites.py                  # Procedural pixel-art sprites & evolution accessories
│   ├── tracker_service.py          # 5s capture, priority-locked vision & EOD scheduler
│   ├── window_info.py              # Win32 foreground window, idle timer & rule classifier
│   ├── brain/
│   │   └── orchestrator.py         # Central Pet Brain unifying all companion systems
│   └── intelligence/
│       ├── behaviour.py            # Time-of-day routine, quiet hours & fictional dreams
│       ├── emotion.py              # Correctable, non-diagnostic emotional cues
│       ├── evolution.py            # Physical, Intellectual & Personality progression
│       ├── memory.py               # 5-type long-term memory extraction & ranking
│       └── personality.py          # Persistent 6-trait profiles & gradual adaptation
└── tests/                          # Unit & API integration test suite
```

## Privacy Guarantee for GitHub Forks

All user data—raw screenshots (`data/screenshots/`), SQLite activity & memory database (`data/piko.db`), and generated daily Markdown reports (`data/summaries/`)—is strictly excluded by `.gitignore`. Never commit the `data/` directory.

## License

MIT — see [LICENSE](LICENSE).
