<p align="center">
  <img src="docs/assets/piko-banner.svg" alt="Grand Line Companion — Luffy's 3D Focus Voyage" width="100%" />
</p>

<h1 align="center">Grand Line Companion — Luffy's 3D Focus Voyage</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/Local%20AI-Ollama%20(100%25%20Offline)-10b981?style=for-the-badge" alt="Ollama Local AI" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0284c7?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/3D%20Voyage-30m%20Focus%20Pace-facc15?style=for-the-badge" alt="30-Minute Focus Voyage" />
  <img src="https://img.shields.io/badge/Tests-26%20Passing-34d399?style=for-the-badge" alt="26 Tests Passing" />
  <img src="https://img.shields.io/badge/License-MIT-c084fc?style=for-the-badge" alt="MIT License" />
</p>

<p align="center">
  <b>A 100% private, offline One Piece–themed Windows AI desktop companion. Sail slowly across 5 Grand Line islands over 30 minutes of deep focus, track your activity every 5 seconds with Incognito auto-stop privacy, and end each day with an AI coaching report + auto-synced Quest Log.</b>
</p>

---

## Live 3D Grand Line Focus Voyage

Every **30 minutes of deep focus** (`coding`, `study`, `writing`, `design`) sails Luffy across the desktop horizon and the interactive **3D Grand Line Ocean Stage** (`<canvas id="grandLine3D">`):

| Progress | Island Checkpoint | Pace & Behavior |
|---|---|---|
| `0%` | **Foosha Village (East Blue)** | **Full Sail (`1.0×`):** Deep work advances steadily toward Laugh Tale |
| `25%` | **Water 7** | **Gentle Breeze (`0.35×`):** Neutral browsing & communication |
| `50%` | **Sabaody Archipelago** | **Calm Belt Drift (`-0.15×`):** Entertainment/social drifts slightly back |
| `75%` | **Wano Country** | **Anchored (`0×`):** Idle, paused, or Incognito Privacy Shield active |
| `100%` | **Laugh Tale** | Triggers **Gomu Gomu Focus!**, awards Evolution XP & increments `voyages_completed_today` |

---

## Visual Showcase

### Meet the Straw Hat Crew & Classic Pets
Generated directly from the live pixel-art engine ([sprites.py](piko/sprites.py)) with One Piece signature move overlays, mood states, and unlockable accessories:

<p align="center">
  <img src="docs/assets/pets-showcase.png" alt="Grand Line Companion Sprites and Evolution Accessories" width="100%" />
</p>

### 4-Tab Companion Dashboard & Floating Quick-Chat Pet
<p align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Grand Line Companion Dashboard and Floating Pet Preview" width="100%" />
</p>

---

## Why Grand Line Companion? (Core USPs)

> **Signature USP — Zero-Leak Incognito Auto-Stop Shield:** Unlike ordinary trackers that only inspect the focused window title, Grand Line Companion scans **every visible, non-minimized window on your screen** (`EnumWindows` + browser `--incognito` / `-inprivate` / `--private-window` flags) **before** grabbing any screenshot. The instant a private browser window opens—even side-by-side or behind another app—your companion activates **Haki Privacy Shield** and **stops capturing screenshots automatically** until you close or minimize it.

| Capability | Typical Screen Trackers | Cloud AI Chatbots | **Grand Line Companion** |
|---|---|---|---|
| **Incognito & Split-Screen Privacy** | Still captures visible background Incognito windows | N/A | **Auto-stops screenshots when ANY visible Incognito/Private window is open** |
| **Focus-Paced 3D Journey** | Static charts | N/A | **5-island 30-min 3D voyage synced to desktop pet movement** |
| **Cost & Cloud Privacy** | Cloud uploads or subscriptions | Sends chats to third-party servers | **100% local on-device via Ollama (`$0`)** |
| **5s Visual Context** | App title only (no screen context) | Blind to your desktop workflow | **5s capture + `64×36` MAD diff + local vision** |
| **Wellness & Actionable To-Dos** | None | Manual copy-paste | **20-20-20 eye rest, stretch & hydration timers + auto-synced Quest Log** |
| **Screenshot Cleanup** | Stores images forever | N/A | **Auto-deletes raw JPEGs after daily summary** |

---

## System Architecture

### 1. 5-Second Privacy-First Capture, Voyage & Summary Pipeline

```mermaid
flowchart LR
    T["5s Ticker (Win32 + Pillow)"] --> P{"Visible Incognito,<br/>Blocklist, or Idle?"}
    P -- "Private / Incognito / Idle" --> R["Haki Shield / Anchored<br/>Auto-Stop Screenshot"]
    P -- "Safe & Active" --> J["Advance 30m Voyage<br/>Foosha -> Laugh Tale"]
    J --> D["64x36 Grayscale<br/>Frame Diff (MAD)"]
    D -- "Unchanged" --> M["Extend Active SQLite<br/>Segment (+5s)"]
    D -- "Changed / >=60s" --> K["Save 1280px JPEG<br/>Keyframe (Max 3 Pending)"]
    K --> V["Background Ollama Vision<br/>512px (Yields to Chat)"]
    V --> DB[("SQLite WAL<br/>piko.db")]
    M --> DB
    R --> DB
    DB --> EOD["21:30 or On-Demand<br/>Daily Summary + Auto To-Dos"]
    EOD --> W["Save Markdown +<br/>Auto-Wipe Raw JPEGs"]
```

### 2. Central Pet Brain Orchestrator

```mermaid
flowchart TD
    U["User Chat / Quick Bubble"] --> E["Contextual Emotion Cue<br/>(User-Correctable, Non-Medical)"]
    U --> MEM["5-Type Memory Retrieval<br/>Personal · Episodic · Emotional · Routine · Relationship"]
    PER["Persistent Personality<br/>Luffy · Zoro · Chopper + 6 Traits"] --> BRAIN["Central Pet Brain<br/>orchestrator.py"]
    EVO["3-Axis Evolution & Wellness<br/>Physical · Intellectual · Personality + Breaks"] --> BRAIN
    E --> BRAIN
    MEM --> BRAIN
    BRAIN --> LLM["Local Ollama Chat<br/>(Priority Lock over Vision)"]
    LLM --> OUT["Aligned Reply + Signature Move +<br/>Async Memory Extraction + XP"]
```

---

## Core Features

1. **One Piece Crew, Signature Moves & 3D Grand Line Stage**
   - Switch between **Luffy**, **Zoro**, and **Chopper** (or classic **Piko**, **Hoot**, **Mochi**) with distinct anime voice personas and pixel sprites.
   - Trigger **Gomu Gomu Focus!**, **Santoryu Slash!**, **Sakura Heal!**, and **Haki Shield!** animations on both the floating desktop pet and the 3D ocean stage.
   - Earn Pirate Bounty ranks (`East Blue · 30M Berry` → `Yonko Focus · 3B Berry`) from your daily Focus Score.
2. **5-Second Tracking + Smart Frame Deduplication**
   - Polls active foreground `.exe`, window title, idle timer (`GetLastInputInfo`), and screen every **5 seconds**.
   - Only saves new keyframes when normalized `64×36` grayscale difference exceeds `0.025`, the active window changes, or `60s` passes.
3. **USP: Automatic Incognito & Split-Screen Privacy Shield + Auto-Wipe**
   - **Auto-Stops in Private Browsing:** Detects Chrome (`Incognito`), Edge (`InPrivate`), Firefox (`Private Browsing`), Brave (`(Private)` / `New Private Tab`), Opera, Vivaldi, Tor Browser, and `--incognito` / `-inprivate` / `--private-window` CLI flags.
   - **Whole-Screen Protection (`EnumWindows`):** Checks all visible, non-minimized, non-cloaked desktop windows—even if an Incognito window sits open on the side, screenshot capture stops automatically and resumes when closed.
   - **Blocklist + Auto-Wipe:** Checks custom process names and keywords (`1password`, `bitwarden`, `keepass`, `banking`, `.env`, etc.) **before** any grab, and deletes raw JPEGs after your daily summary (`delete_after_summary`).
4. **Wellness Reminders & Auto-Synced Quest To-Do List**
   - Built-in **20-20-20 Eye Rest**, **Stretch Break**, and **Hydration** timers with `+10m` snooze, idle auto-reset, and quiet-hours suppression.
   - End-of-Day coaching suggestions automatically populate your **Daily Quest To-Do List**; completing quests triggers a **Santoryu Slash!** celebration and awards XP.
5. **Central Pet Brain (`piko/brain/orchestrator.py`)**
   - **5-Type Memory Journal:** View, search, add, edit, pin, and delete `personal`, `episodic`, `emotional_context`, `routine`, and `relationship` memories.
   - **Correctable Emotion Cues:** Non-diagnostic conversational tone detection with 1-click user correction in Chat.
   - **Autonomous Routine & Fictional Dreams:** Quiet hours (`22:30–07:30`) and clearly labeled `[Fictional]` daydreams separated from real user activity.

---

## Accuracy, Benchmarks & Limitations

| Component | Mechanism | Measured / Observed Behavior |
|---|---|---|
| **App & Time Precision** | Win32 `GetForegroundWindow` + `psutil` + `GetLastInputInfo` | Tracks app switches and active duration to **±5 seconds**; triggers idle after `120s` with no input. |
| **Screen Change Detection** | `64×36` grayscale Mean Absolute Difference | Runs in `<1 ms` per tick; prevents redundant duplicate images on static screens. |
| **Rule Categorizer** | Process + keyword mapping ([window_info.py](piko/window_info.py)) | Instant (`<1 ms`) offline fallback across `coding`, `study`, `design`, `communication`, `entertainment`, `browsing`, `system`. |
| **Local Vision (`qwen2.5vl:3b`)** | `512px` downscaled JPEG via Ollama | Verified on **CPU-only Windows (12.7 GB RAM, 12 cores, no CUDA)**; caps pending queue to 3 latest frames and yields to user chat. |
| **Local Chat Latency** | `qwen2.5vl:3b` via Ollama on CPU | Measured **~1.3s** raw prompt and **~24s** on cold model load with full Pet Brain context; instant `"Thinking..."` UI indicator. |
| **Emotion Cues** | Lexicon + context cues ([emotion.py](piko/intelligence/emotion.py)) | Supportive cue only—**never medical/psychological advice**; user-correctable per message. |
| **Incognito & Privacy Shield** | Win32 `EnumWindows` + DWM cloaking check + cmdline flags ([privacy.py](piko/privacy.py)) | Stops screenshots whenever foreground **or** visible split-screen Incognito/Private/blocklisted windows are open; ignores minimized/hidden windows and auto-resumes when closed. |

---

## Quick Start (Windows 10 / 11)

<details open>
<summary><b>Step-by-step Installation (~5 minutes)</b></summary>

### 1. Clone & Install Python Dependencies
```powershell
git clone https://github.com/emojiworld777/grand-line-companion.git
cd grand-line-companion
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Connect Free Local AI via Ollama
```powershell
winget install Ollama.Ollama
ollama pull qwen2.5vl:3b
```
- `qwen2.5vl:3b` (~3.2 GB) handles **both** 5-second screenshot vision and chat/daily summaries on 12 GB RAM CPU laptops.
- **Lighter 2-model alternative:** `ollama pull moondream` (~1.7 GB vision) + `ollama pull qwen2.5:3b` (~1.9 GB chat/summary).
- Connects automatically to `http://127.0.0.1:11434` with zero API keys.

### 3. Launch Grand Line Companion
```powershell
python run.py --open-dashboard
```
- **Floating Pet Controls:** Left-click for quick-chat bubble · Drag to move · Double-click for dashboard (`http://127.0.0.1:8765`) · Right-click to pause, fire signature moves, switch crew, or wipe screenshots.
- **Silent launcher:** Double-click `run_pet.bat` (`pythonw.exe`).
- **Auto-start on Windows Boot:** Toggle **Auto-start on Windows Boot** in `http://127.0.0.1:8765` → **Personality, Evolution & Settings** (creates a single-instance-safe Startup shortcut).
- **Boot logs & Task Scheduler reliability:** `run.py` writes timestamped launch/crash logs to `data/piko_boot.log` under `pythonw.exe`. For crash auto-restart (up to 3×) independent of any editor/terminal, register a current-user Task Scheduler job:
  ```powershell
  $pyw = (Get-Command pythonw).Source
  $dir = (Get-Location).Path
  $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$dir\run.py`"" -WorkingDirectory $dir
  $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
  Register-ScheduledTask -TaskName "GrandLineCompanionAutoStart" -Action $action -Trigger $trigger -Settings $settings -Force
  Start-ScheduledTask -TaskName "GrandLineCompanionAutoStart"
  ```
- **Dashboard URL note:** Always use **`http://127.0.0.1:8765`** (rather than `localhost:8765`) if another local server is bound to IPv6 `:: 8765`.

</details>

---

## Running Tests & Project Structure

```powershell
python -m pytest -v
```

<details>
<summary><b>Repository Layout</b></summary>

```text
grand-line-companion/
├── docs/assets/                    # Banner, crew showcase & 3D dashboard visuals
├── piko/
│   ├── ai_ollama.py                # Local Ollama client, vision & summary generator
│   ├── autostart.py                # Reversible Windows Startup .lnk helper
│   ├── capture.py                  # 5s screen capture & 64x36 MAD diff
│   ├── config.py                   # Persistent AppConfig & privacy defaults
│   ├── dashboard.py                # FastAPI server + 3D Grand Line 4-tab UI
│   ├── db.py                       # Thread-safe SQLite store (WAL mode)
│   ├── pet_ui.py                   # Floating transparent Tkinter crew + quick-chat
│   ├── privacy.py                  # Incognito/split-screen shield & retention cleanup
│   ├── sprites.py                  # One Piece & classic pixel-art sprites + move FX
│   ├── tracker_service.py          # 5s capture, 30m focus voyage, wellness & EOD
│   ├── window_info.py              # Win32 foreground window, idle timer & classifier
│   ├── brain/orchestrator.py       # Central Pet Brain unifying all subsystems
│   └── intelligence/               # Memory, personality, emotion, behaviour, evolution & wellness
├── tests/                          # 26 unit & integration tests
├── run.py                          # Entrypoint + Win32 single-instance mutex
├── run_pet.bat                     # Silent Windows launcher
├── requirements.txt                # Python dependencies
└── LICENSE                         # MIT License
```

</details>

## Privacy Note

Personal screenshots (`data/screenshots/`), SQLite logs/memories (`data/piko.db`), and daily reports (`data/summaries/`) are excluded by [.gitignore](.gitignore) and never leave your machine.

## License

MIT — see [LICENSE](LICENSE).
