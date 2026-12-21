"""Transparent always-on-top desktop pet widget with speech bubble and quick summary popup."""

from __future__ import annotations

import random
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext
import webbrowser
from typing import Any

from PIL import Image, ImageTk

from .sprites import CHROMA_KEY, render_pet_frame
from .tracker_service import TrackerService


class PetWindow:
    """Floating transparent Windows desktop companion powered by Tkinter + Pillow."""

    def __init__(self, service: TrackerService) -> None:
        self.service = service
        self.root = tk.Tk()
        self.root.title("Piko AI Companion")
        self.root.overrideredirect(True)
        self.root.wm_attributes("-topmost", True)
        self.root.configure(bg=CHROMA_KEY)
        try:
            self.root.wm_attributes("-transparentcolor", CHROMA_KEY)
        except tk.TclError:
            pass

        self._frame_idx = 0
        self._photo: ImageTk.PhotoImage | None = None
        self._drag_origin: tuple[int, int] | None = None
        self._win_origin: tuple[int, int] | None = None
        self._dragged = False
        self._bubble_win: tk.Toplevel | None = None
        self._summary_win: tk.Toplevel | None = None
        self._roam_dx: int = -1
        self._roam_dy: int = 0
        self._roam_steps_left: int = 0
        self._roam_target_x: int | None = None
        self._roam_target_y: int | None = None
        self._facing_left: bool = False

        self.label = tk.Label(self.root, bg=CHROMA_KEY, bd=0, cursor="hand2")
        self.label.pack()

        self._position_initial()
        self._build_context_menu()
        self._bind_events()
        self._render_tick()

    def _position_initial(self) -> None:
        cfg = self.service.get_config()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        size = 96
        x = cfg.pet_x if cfg.pet_x is not None else sw - size - 40
        y = cfg.pet_y if cfg.pet_y is not None else sh - size - 80
        x = max(0, min(sw - size, x))
        y = max(0, min(sh - size, y))
        self.root.geometry(f"{size}x{size}+{x}+{y}")

    def _build_context_menu(self) -> None:
        self.menu = tk.Menu(self.root, tearoff=0, bg="#181b24", fg="#f3f4f6", activebackground="#334155")
        self.menu.add_command(label="Open Dashboard", command=self.open_dashboard)
        self.menu.add_command(label="Summarize My Day Now", command=self.summarize_now)
        self.menu.add_separator()
        self.menu.add_command(label="Pause / Resume", command=self.toggle_pause)
        self.menu.add_command(label="Pause 15 min", command=lambda: self.service.pause(15))
        self.menu.add_command(label="Pause 1 hour", command=lambda: self.service.pause(60))
        self.menu.add_command(label="Wipe Today's Screenshots", command=self.wipe_screenshots)
        self.menu.add_separator()

        skin_menu = tk.Menu(self.menu, tearoff=0, bg="#181b24", fg="#f3f4f6", activebackground="#334155")
        skin_menu.add_command(label="Luffy (Straw Hat)", command=lambda: self._switch_skin("luffy", "Luffy", "luffy"))
        skin_menu.add_command(label="Zoro (Santoryu)", command=lambda: self._switch_skin("zoro", "Zoro", "zoro"))
        skin_menu.add_command(label="Chopper (Doctor)", command=lambda: self._switch_skin("chopper", "Chopper", "chopper"))
        skin_menu.add_separator()
        skin_menu.add_command(label="Piko (Pixel Cat)", command=lambda: self._switch_skin("cat", "Piko", "default"))
        skin_menu.add_command(label="Hoot (Study Owl)", command=lambda: self._switch_skin("owl", "Hoot", "default"))
        skin_menu.add_command(label="Mochi (Mint Slime)", command=lambda: self._switch_skin("slime", "Mochi", "default"))
        self.menu.add_cascade(label="Switch Crew / Pet", menu=skin_menu)

        move_menu = tk.Menu(self.menu, tearoff=0, bg="#181b24", fg="#f3f4f6", activebackground="#334155")
        move_menu.add_command(label="Gomu Gomu Focus!", command=lambda: self.service.trigger_move("gum_gum_focus"))
        move_menu.add_command(label="Santoryu Triple Slash!", command=lambda: self.service.trigger_move("santoryu_slash"))
        move_menu.add_command(label="Chopper Sakura Heal!", command=lambda: self.service.trigger_move("chopper_heal"))
        move_menu.add_command(label="Haki Privacy Shield!", command=lambda: self.service.trigger_move("haki_shield"))
        self.menu.add_cascade(label="Signature Moves", menu=move_menu)
        self.menu.add_command(label="Journey Mode (Roam / Stay)", command=self.toggle_roaming)

        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self.quit_app)

    def _bind_events(self) -> None:
        self.label.bind("<ButtonPress-1>", self._on_press)
        self.label.bind("<B1-Motion>", self._on_drag)
        self.label.bind("<ButtonRelease-1>", self._on_release)
        self.label.bind("<Double-Button-1>", lambda _e: self.open_dashboard())
        self.label.bind("<Button-3>", self._on_right_click)

    def _on_press(self, event: tk.Event) -> None:
        self._drag_origin = (event.x_root, event.y_root)
        self._win_origin = (self.root.winfo_x(), self.root.winfo_y())
        self._dragged = False

    def _on_drag(self, event: tk.Event) -> None:
        if not self._drag_origin or not self._win_origin:
            return
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        if abs(dx) > 4 or abs(dy) > 4:
            self._dragged = True
        nx = self._win_origin[0] + dx
        ny = self._win_origin[1] + dy
        self.root.geometry(f"+{nx}+{ny}")
        if self._bubble_win and self._bubble_win.winfo_exists():
            self._position_bubble()

    def _on_release(self, _event: tk.Event) -> None:
        if self._dragged:
            self.service.update_config(
                {"pet_x": self.root.winfo_x(), "pet_y": self.root.winfo_y()}
            )
        else:
            self.toggle_bubble()
        self._drag_origin = None
        self._win_origin = None

    def _on_right_click(self, event: tk.Event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _switch_skin(self, skin: str, name: str, voice: str = "default") -> None:
        self.service.update_config({"pet_skin": skin, "pet_name": name, "anime_voice": voice})

    def toggle_roaming(self) -> None:
        cfg = self.service.get_config()
        self.service.update_config({"roaming_enabled": not cfg.roaming_enabled})

    def _step_journey(self, cfg: Any, snap: dict[str, Any]) -> None:
        """Move the floating pet smoothly across the screen like an ocean/desktop journey."""
        if not cfg.roaming_enabled:
            return
        if self._drag_origin is not None or snap["paused"] or snap["pet_mood"] == "sleeping":
            return
        if self._bubble_win and self._bubble_win.winfo_exists():
            return
        sw = max(400, self.root.winfo_screenwidth())
        sh = max(300, self.root.winfo_screenheight())
        size = 96
        cx, cy = self.root.winfo_x(), self.root.winfo_y()

        if self._roam_target_x is None or self._roam_target_y is None or self._roam_steps_left <= 0:
            # Prefer scenic cruising along the lower desktop horizon with occasional climbs
            self._roam_target_x = random.randint(24, sw - size - 24)
            if random.random() < 0.72:
                self._roam_target_y = sh - size - random.randint(58, 92)
            else:
                self._roam_target_y = random.randint(90, max(120, sh - size - 140))
            self._roam_steps_left = random.randint(18, 42)

        dx = self._roam_target_x - cx
        dy = self._roam_target_y - cy
        dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
        if dist < 10.0:
            self._roam_target_x = None
            self._roam_steps_left = 0
            return

        speed = 7.0 if snap.get("active_move") else 3.8
        step_x = round((dx / dist) * speed)
        step_y = round((dy / dist) * speed)
        # Gentle sailing/walking hop wave
        hop = -2 if (self._frame_idx % 4 in {1, 2}) else 2
        nx = max(0, min(sw - size, cx + step_x))
        ny = max(0, min(sh - size, cy + step_y + (hop if abs(step_y) < 3 else 0)))
        if step_x != 0:
            self._facing_left = step_x < 0
        self.root.geometry(f"+{nx}+{ny}")
        self._roam_steps_left -= 1

    def toggle_pause(self) -> None:
        snap = self.service.get_snapshot()
        if snap["paused"]:
            self.service.resume()
        else:
            self.service.pause()

    def open_dashboard(self) -> None:
        port = self.service.get_config().dashboard_port
        webbrowser.open(f"http://127.0.0.1:{port}")

    def wipe_screenshots(self) -> None:
        res = self.service.wipe_day_screenshots()
        messagebox.showinfo(
            "Screenshots Wiped",
            f"Deleted {res['files_removed']} screenshots ({round(res['bytes_freed']/1024, 1)} KB freed).",
        )

    def summarize_now(self) -> None:
        """Generate daily summary off the UI thread so the pet never freezes."""
        if getattr(self, "_summarizing", False):
            return
        self._summarizing = True
        if self._bubble_win and self._bubble_win.winfo_exists():
            self._bubble_title.configure(text="Summarizing your day...")

        def _worker() -> None:
            try:
                result = self.service.trigger_daily_summary()
                self.service.clear_summary_banner()
                self.root.after(
                    0,
                    lambda: self.show_summary_popup(result["summary"], result["cleaned"]),
                )
            finally:
                self._summarizing = False

        threading.Thread(target=_worker, name="piko-eod-ui", daemon=True).start()

    def toggle_bubble(self) -> None:
        if self._bubble_win and self._bubble_win.winfo_exists():
            self.close_bubble()
            return
        self._create_bubble()

    def close_bubble(self) -> None:
        """Close/minimize the speech bubble and clear pending auto-pop banners."""
        self.service.clear_summary_banner()
        if self._bubble_win and self._bubble_win.winfo_exists():
            self._bubble_win.destroy()
        self._bubble_win = None

    def _create_bubble(self) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        win.configure(bg="#111827")
        win.bind("<Escape>", lambda _e: self.close_bubble())

        frame = tk.Frame(win, bg="#111827", highlightbackground="#38bdf8", highlightthickness=1, padx=12, pady=10)
        frame.pack(fill="both", expand=True)

        header_row = tk.Frame(frame, bg="#111827")
        header_row.pack(fill="x")
        self._bubble_title = tk.Label(
            header_row, text="", bg="#111827", fg="#f9fafb", font=("Segoe UI", 10, "bold"), anchor="w"
        )
        self._bubble_title.pack(side="left", fill="x", expand=True)
        tk.Button(
            header_row, text="—", command=self.close_bubble,
            bg="#1e293b", fg="#cbd5e1", relief="flat", padx=7, pady=0, font=("Segoe UI", 9, "bold")
        ).pack(side="right", padx=(4, 0))

        self._bubble_body = tk.Label(
            frame, text="", bg="#111827", fg="#cbd5e1", font=("Segoe UI", 9), justify="left", wraplength=270, anchor="w"
        )
        self._bubble_body.pack(fill="x", pady=(4, 6))

        self._bubble_reply = tk.Label(
            frame, text="", bg="#1e293b", fg="#7dd3fc", font=("Segoe UI", 9), justify="left", wraplength=270, anchor="w", padx=6, pady=4
        )
        self._bubble_reply_visible = False

        chat_row = tk.Frame(frame, bg="#111827")
        chat_row.pack(fill="x", pady=(0, 8))
        self._chat_entry = tk.Entry(
            chat_row, bg="#1e293b", fg="#f8fafc", insertbackground="#f8fafc",
            relief="flat", font=("Segoe UI", 9)
        )
        self._chat_entry.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 4))
        self._chat_entry.bind("<Return>", lambda _e: self._send_quick_chat())
        tk.Button(
            chat_row, text="Send", command=self._send_quick_chat,
            bg="#0284c7", fg="white", relief="flat", padx=7, pady=2, font=("Segoe UI", 8, "bold")
        ).pack(side="right")

        btn_row = tk.Frame(frame, bg="#111827")
        btn_row.pack(fill="x")

        tk.Button(
            btn_row, text="Dashboard", command=self.open_dashboard,
            bg="#0284c7", fg="white", relief="flat", padx=8, pady=3, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            btn_row, text="Summary", command=self.summarize_now,
            bg="#10b981", fg="#052e16", relief="flat", padx=8, pady=3, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=(0, 4))
        self._bubble_pause_btn = tk.Button(
            btn_row, text="Pause", command=self.toggle_pause,
            bg="#334155", fg="white", relief="flat", padx=8, pady=3, font=("Segoe UI", 8)
        )
        self._bubble_pause_btn.pack(side="left")
        tk.Button(
            btn_row, text="Minimize", command=self.close_bubble,
            bg="#111827", fg="#94a3b8", relief="flat", padx=6, pady=2, font=("Segoe UI", 8, "bold")
        ).pack(side="right")

        self._bubble_win = win
        self._refresh_bubble_text()
        self._position_bubble()

    def _send_quick_chat(self) -> None:
        if not self._bubble_win or not self._bubble_win.winfo_exists():
            return
        msg = self._chat_entry.get().strip()
        if not msg:
            return
        self._chat_entry.delete(0, tk.END)
        self._show_bubble_reply("Thinking...")

        def _worker() -> None:
            res = self.service.chat_message(msg)
            reply = str(res.get("reply") or "")
            self.root.after(0, lambda: self._show_bubble_reply(reply))

        threading.Thread(target=_worker, name="piko-quick-chat", daemon=True).start()

    def _show_bubble_reply(self, text: str) -> None:
        if not self._bubble_win or not self._bubble_win.winfo_exists():
            return
        if not self._bubble_reply_visible:
            self._bubble_reply.pack(fill="x", pady=(0, 6), before=self._chat_entry.master)
            self._bubble_reply_visible = True
        self._bubble_reply.configure(text=text[:260])
        self._position_bubble()

    def _position_bubble(self) -> None:
        if not self._bubble_win or not self._bubble_win.winfo_exists():
            return
        self._bubble_win.update_idletasks()
        bw = max(270, self._bubble_win.winfo_reqwidth())
        bh = self._bubble_win.winfo_reqheight()
        px, py = self.root.winfo_x(), self.root.winfo_y()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()

        bx = min(max(8, px - bw + 96), sw - bw - 8)
        by = py - bh - 8 if py - bh - 8 > 8 else py + 102
        by = max(8, min(sh - bh - 8, by))
        self._bubble_win.geometry(f"{bw}x{bh}+{bx}+{by}")

    def _refresh_bubble_text(self) -> None:
        if not self._bubble_win or not self._bubble_win.winfo_exists():
            return
        cfg = self.service.get_config()
        snap = self.service.get_snapshot()
        ollama = snap.get("ollama") or {}
        ai_tag = (
            f"Ollama: {ollama['selected_vision_model']}"
            if ollama.get("selected_vision_model")
            else ("Ollama: text-only" if ollama.get("reachable") else "Local rules (Ollama offline)")
        )
        prof = snap.get("pet_profile") or {}
        stage = prof.get("physical_stage", "Sprout")
        act = prof.get("current_activity", "exploring")
        status_line = (
            "PAUSED"
            if snap["paused"]
            else (
                "SHIELD ACTIVE · sc stopped"
                if snap.get("incognito_shield_active")
                else f"{stage} · {act} · sc in {snap['next_capture_in_sec']}s"
            )
        )
        self._bubble_title.configure(text=f"{cfg.pet_name} · {status_line}")

        detail = snap["current_caption"] or snap["current_title"] or snap["current_app"]
        if len(detail) > 90:
            detail = detail[:87] + "..."
        nudge = snap.get("proactive_nudge") or ""
        w_alert = snap.get("wellness_alert")
        if w_alert:
            banner = f"\n♥ {w_alert['title']}: {w_alert['message']}"
        elif snap["summary_ready_banner"]:
            banner = f"\n★ {snap['summary_ready_banner']}"
        elif nudge:
            banner = f"\n💭 {nudge[:110]}"
        else:
            banner = ""
        self._bubble_body.configure(
            text=f"App: {snap['current_app']} [{snap['current_category']}]\n{detail}\n{ai_tag} · {snap['storage']['mb']} MB{banner}"
        )
        self._bubble_pause_btn.configure(text="Resume" if snap["paused"] else "Pause")

    def show_summary_popup(self, summary: dict[str, Any] | None, cleaned: dict[str, int] | None = None) -> None:
        """Display the End-of-Day summary in a styled, minimizable native window."""
        if self._summary_win and self._summary_win.winfo_exists():
            self._summary_win.destroy()

        win = tk.Toplevel(self.root)
        win.title("Piko — End-of-Day Summary")
        win.geometry("680x580")
        win.configure(bg="#0b1020")
        win.lift()

        if not summary:
            tk.Label(win, text="No summary generated yet.", bg="#0b1020", fg="#e2e8f0", font=("Segoe UI", 11)).pack(pady=24)
            self._summary_win = win
            return

        score = int(summary.get("focus_score", 0))
        score_color = "#34d399" if score >= 75 else ("#38bdf8" if score >= 50 else "#fbbf24")
        cleaned_cnt = (cleaned or {}).get("files_removed", summary.get("screenshots_cleaned", 0))
        deep_m = round(int(summary.get("deep_work_sec", 0)) / 60)
        switches = int(summary.get("context_switches", 0))

        top_card = tk.Frame(win, bg="#131a2e", highlightbackground="#26314f", highlightthickness=1, padx=16, pady=12)
        top_card.pack(fill="x", padx=16, pady=(14, 10))
        tk.Label(
            top_card, text=f"Daily Report · {summary['day']}", bg="#131a2e", fg="#f8fafc", font=("Segoe UI", 14, "bold")
        ).pack(anchor="w")
        kpi_row = tk.Frame(top_card, bg="#131a2e")
        kpi_row.pack(fill="x", pady=(8, 0))
        for lbl, val, col in [
            ("Focus Score", f"{score}/100", score_color),
            ("Deep Work", f"{deep_m}m", "#38bdf8"),
            ("Switches", str(switches), "#c084fc"),
            ("Cleaned", f"{cleaned_cnt} sc", "#fbbf24"),
        ]:
            pill = tk.Frame(kpi_row, bg="#19223b", padx=10, pady=6)
            pill.pack(side="left", padx=(0, 8))
            tk.Label(pill, text=lbl, bg="#19223b", fg="#94a3b8", font=("Segoe UI", 8)).pack(anchor="w")
            tk.Label(pill, text=val, bg="#19223b", fg=col, font=("Segoe UI", 12, "bold")).pack(anchor="w")

        text_box = scrolledtext.ScrolledText(
            win,
            wrap=tk.WORD,
            bg="#131a2e",
            fg="#e2e8f0",
            insertbackground="#e2e8f0",
            font=("Segoe UI", 10),
            relief="flat",
            padx=14,
            pady=12,
        )
        text_box.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        text_box.tag_configure("h1", foreground="#38bdf8", font=("Segoe UI", 13, "bold"), spacing3=6)
        text_box.tag_configure("h2", foreground="#34d399", font=("Segoe UI", 11, "bold"), spacing1=8, spacing3=4)
        text_box.tag_configure("quote", foreground="#e9d5ff", background="#1e1b38", font=("Segoe UI", 10, "italic"), lmargin1=10, lmargin2=10, spacing1=6, spacing3=6)
        text_box.tag_configure("bullet", foreground="#e2e8f0", lmargin1=12, lmargin2=24, spacing3=3)
        text_box.tag_configure("muted", foreground="#94a3b8", font=("Segoe UI", 9, "italic"))

        for raw_line in str(summary.get("summary_markdown") or "").splitlines():
            line = raw_line.strip()
            clean = line.replace("**", "")
            if clean.startswith("# "):
                text_box.insert(tk.END, clean[2:] + "\n", "h1")
            elif clean.startswith("## "):
                text_box.insert(tk.END, clean[3:] + "\n", "h2")
            elif clean.startswith("> "):
                text_box.insert(tk.END, clean[2:] + "\n", "quote")
            elif clean.startswith("- "):
                text_box.insert(tk.END, "• " + clean[2:] + "\n", "bullet")
            elif clean.startswith("*") and clean.endswith("*"):
                text_box.insert(tk.END, clean.strip("*") + "\n", "muted")
            else:
                text_box.insert(tk.END, clean + "\n")
        text_box.configure(state="disabled")

        btn_bar = tk.Frame(win, bg="#0b1020")
        btn_bar.pack(fill="x", padx=16, pady=(0, 14))
        tk.Button(
            btn_bar, text="Open Full Dashboard", command=self.open_dashboard,
            bg="#0284c7", fg="white", relief="flat", padx=12, pady=6, font=("Segoe UI", 9, "bold")
        ).pack(side="left")
        tk.Button(
            btn_bar, text="Close", command=win.destroy,
            bg="#334155", fg="white", relief="flat", padx=12, pady=6, font=("Segoe UI", 9)
        ).pack(side="right")

        self._summary_win = win

    def _render_tick(self) -> None:
        cfg = self.service.get_config()
        snap = self.service.get_snapshot()
        img = render_pet_frame(
            skin=cfg.pet_skin,
            mood=snap["pet_mood"],
            frame_idx=self._frame_idx,
            capture_flash=snap["is_capturing_flash"],
            scale=6,
            accessory=snap.get("equipped_accessory", "none"),
            active_move=snap.get("active_move", ""),
            move_frame=self._frame_idx,
        )
        if self._facing_left and cfg.roaming_enabled:
            img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        self._photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self._photo)
        self._frame_idx += 1
        self._step_journey(cfg, snap)

        if self._bubble_win and self._bubble_win.winfo_exists():
            self._refresh_bubble_text()
        elif snap["summary_ready_banner"] or snap.get("proactive_nudge") or snap.get("wellness_alert"):
            # Pop speech bubble gently for EOD summary, morning dream, or wellness break
            self._create_bubble()

        self.root.after(180 if cfg.roaming_enabled else 260, self._render_tick)

    def quit_app(self) -> None:
        self.service.stop()
        self.root.quit()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
