#!/usr/bin/env python3
"""
Desktop Pomodoro Timer — 桌面番茄钟
A clean, native desktop Pomodoro timer built with tkinter.
No third-party dependencies required.
"""

import tkinter as tk
import json
import winsound
import ctypes
from pathlib import Path

# ═══════════════════════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════════════════════

APP_NAME = "Pomodoro Timer"
SETTINGS_FILE = Path.home() / ".pomodoro_settings.json"

# Mode definitions: (label, default_seconds, color)
MODES = {
    "work":        {"label": "专注工作", "seconds": 25 * 60, "color": "#E74C3C"},
    "short_break": {"label": "短休息",   "seconds":  5 * 60, "color": "#2ECC71"},
    "long_break":  {"label": "长休息",   "seconds": 15 * 60, "color": "#3498DB"},
}

COLORS = {
    "bg":           "#FAFAFA",
    "surface":      "#FFFFFF",
    "text_primary": "#2C3E50",
    "text_secondary": "#7F8C8D",
    "ring_bg":      "#E0E0E0",
    "btn_start":    "#27AE60",
    "btn_pause":    "#F39C12",
    "btn_reset":    "#95A5A6",
    "btn_skip":     "#7F8C8D",
    "shadow":       "#000000",
}

FONT_FAMILY = "Microsoft YaHei UI"
RING_WIDTH = 10
RING_RADIUS = 135
CANVAS_SIZE = 2 * (RING_RADIUS + RING_WIDTH + 10)


# ═══════════════════════════════════════════════════════════════════════════════
# Settings helpers
# ═══════════════════════════════════════════════════════════════════════════════

DEFAULT_SETTINGS = {
    "durations": {
        "work": 25,
        "short_break": 5,
        "long_break": 15,
    },
    "long_break_interval": 4,
    "always_on_top": True,
    "auto_fade": True,
    "auto_start_breaks": False,
    "auto_start_work": False,
    "sound_enabled": True,
    "current_task": "",
}


def load_settings():
    if SETTINGS_FILE.exists():
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = DEFAULT_SETTINGS.copy()
            merged.update(raw)
            if "durations" in raw:
                merged["durations"] = {**DEFAULT_SETTINGS["durations"], **raw["durations"]}
            return merged
        except (json.JSONDecodeError, KeyError):
            return DEFAULT_SETTINGS.copy()
    return DEFAULT_SETTINGS.copy()


def save_settings(s):
    SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════════
# Main Application
# ═══════════════════════════════════════════════════════════════════════════════

class PomodoroApp:
    def __init__(self):
        self.settings = load_settings()
        self.mode = "work"
        self.remaining = self._mode_seconds()
        self.total = self.remaining
        self.running = False
        self.completed_sessions = 0
        self._after_id = None
        self._fade_id = None
        self._fading = False
        self._mouse_inside = False

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

        self._build_root()
        self._build_ui()
        self._draw_ring()
        self._update_display()
        self._apply_always_on_top()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Enter>", self._on_mouse_enter)
        self.root.bind("<Leave>", self._on_mouse_leave)
        self.root.bind("<Button-3>", self._on_right_click)

        # Keyboard shortcuts
        self.root.bind("<space>", lambda e: self._on_toggle())
        self.root.bind("<Return>", lambda e: self._on_toggle())
        self.root.bind("r", lambda e: self._on_reset())
        self.root.bind("s", lambda e: self._on_skip())
        self.root.bind("f", lambda e: self._toggle_always_on_top_key())
        self.root.bind("<Escape>", lambda e: self.root.iconify())

    # ── Window ──────────────────────────────────────────────────────────────

    def _build_root(self):
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=COLORS["bg"])
        self.root.resizable(False, False)

        w, h = 440, 560
        ws = self.root.winfo_screenwidth()
        hs = self.root.winfo_screenheight()
        x = (ws - w) // 2
        y = (hs - h) // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        try:
            self.root.iconbitmap(default="")
        except tk.TclError:
            pass

    # ── UI Construction ─────────────────────────────────────────────────────

    def _build_ui(self):
        main = tk.Frame(self.root, bg=COLORS["bg"])
        main.pack(fill=tk.BOTH, expand=True, padx=32, pady=(28, 16))

        # Timer canvas — ring + time only
        self.canvas = tk.Canvas(
            main, width=CANVAS_SIZE, height=CANVAS_SIZE,
            bg=COLORS["bg"], highlightthickness=0,
        )
        self.canvas.pack()

        # Time number — Canvas text, no background rectangle
        self._time_id = self.canvas.create_text(
            CANVAS_SIZE // 2, CANVAS_SIZE // 2,
            text="25:00", font=(FONT_FAMILY, 48, "bold"),
            fill=COLORS["text_primary"], anchor=tk.CENTER,
        )
        self.canvas.tag_bind(self._time_id, "<Button-1>", lambda e: self._on_toggle())
        self.canvas.bind("<MouseWheel>", lambda e: self._adjust_time(5 if e.delta > 0 else -5))

        # Mode indicator — colored by mode
        self.lbl_mode = tk.Label(
            main, text="", font=(FONT_FAMILY, 14, "bold"),
            bg=COLORS["bg"],
        )
        self.lbl_mode.pack(pady=(14, 4))

        # Task label — click to edit
        self.lbl_task = tk.Label(
            main, text="", font=(FONT_FAMILY, 10, "italic"),
            fg=COLORS["text_secondary"], bg=COLORS["bg"], cursor="hand2",
        )
        self.lbl_task.pack(pady=(0, 4))
        self.lbl_task.bind("<Button-1>", lambda e: self._on_task_click())

        # Session dots
        self.dots_frame = tk.Frame(main, bg=COLORS["bg"])
        self.dots_frame.pack(pady=(14, 18))
        self.dots = []
        interval = self.settings["long_break_interval"]
        for i in range(interval):
            dot = tk.Canvas(self.dots_frame, width=14, height=14, bg=COLORS["bg"], highlightthickness=0)
            dot.pack(side=tk.LEFT, padx=4)
            self.dots.append(dot)
        self._update_dots()

        # Toggle button — the only prominent button
        self.btn_toggle = tk.Button(
            main, text="▶  开  始", font=(FONT_FAMILY, 16, "bold"),
            fg="#FFFFFF", bg=COLORS["btn_start"],
            activebackground=self._darken(COLORS["btn_start"]),
            relief=tk.FLAT, bd=0, padx=56, pady=12, cursor="hand2",
            command=self._on_toggle,
        )
        self.btn_toggle.pack(fill=tk.X, padx=20, pady=(0, 4))

        # Inline notification label (briefly shown, normally hidden)
        self.lbl_notify = tk.Label(
            main, text="", font=(FONT_FAMILY, 11),
            fg=COLORS["text_primary"], bg=COLORS["bg"],
        )
        self.lbl_notify.pack(pady=(4, 0))

        # Bottom bar
        bottom = tk.Frame(main, bg=COLORS["bg"])
        bottom.pack(fill=tk.X, pady=(20, 0))

        self.lbl_sessions = tk.Label(
            bottom, text="", font=(FONT_FAMILY, 10),
            fg=COLORS["text_secondary"], bg=COLORS["bg"],
        )
        self.lbl_sessions.pack(side=tk.LEFT)

        self.btn_pin = tk.Button(
            bottom, text="📌", font=(FONT_FAMILY, 10),
            fg=COLORS["text_secondary"], bg=COLORS["bg"],
            activebackground=COLORS["bg"], relief=tk.FLAT, bd=0,
            cursor="hand2", command=self._toggle_always_on_top_key,
        )
        self.btn_pin.pack(side=tk.RIGHT, padx=(0, 4))

        btn_settings = tk.Button(
            bottom, text="⚙", font=(FONT_FAMILY, 12),
            fg=COLORS["text_secondary"], bg=COLORS["bg"],
            activebackground=COLORS["bg"], relief=tk.FLAT, bd=0,
            cursor="hand2", command=self._open_settings,
        )
        btn_settings.pack(side=tk.RIGHT)

        self._update_session_label()
        self._update_pin_button()
        self._update_task_label()

        # Build right-click menu
        self._build_context_menu()

    def _update_dots(self):
        interval = self.settings["long_break_interval"]
        cycle = self.completed_sessions % interval
        if self.mode == "long_break" and cycle == 0 and self.completed_sessions > 0:
            cycle = interval
        for i, dot in enumerate(self.dots):
            dot.delete("all")
            filled = i < cycle
            dot.create_oval(
                2, 2, 12, 12,
                fill=MODES[self.mode]["color"] if filled else COLORS["ring_bg"],
                outline="", tags="d",
            )

    def _rebuild_dots(self):
        interval = self.settings["long_break_interval"]
        for dot in self.dots:
            dot.destroy()
        self.dots.clear()
        for i in range(interval):
            dot = tk.Canvas(self.dots_frame, width=14, height=14, bg=COLORS["bg"], highlightthickness=0)
            dot.pack(side=tk.LEFT, padx=3)
            self.dots.append(dot)
        self._update_dots()

    # ── Ring Drawing ────────────────────────────────────────────────────────

    def _draw_ring(self, fraction=1.0):
        self.canvas.delete("ring")
        cx = cy = CANVAS_SIZE // 2
        r = RING_RADIUS
        w = RING_WIDTH

        # Background ring
        self.canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            outline=COLORS["ring_bg"], width=w, tags="ring",
        )

        if fraction <= 0:
            return

        # Progress arc — drawn clockwise from top (270°)
        angle = fraction * 360
        start = 90  # 12 o'clock in tkinter coords
        extent = -angle
        color = MODES[self.mode]["color"]

        self.canvas.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=start, extent=extent,
            outline=color, width=w, style="arc", tags="ring",
        )

    # ── Display Updates ─────────────────────────────────────────────────────

    def _update_display(self):
        mins = self.remaining // 60
        secs = self.remaining % 60
        self.canvas.itemconfigure(self._time_id, text=f"{mins:02d}:{secs:02d}")

        mode_label = MODES[self.mode]["label"]
        mode_color = MODES[self.mode]["color"]
        if self.mode == "work":
            self.lbl_mode.configure(text=f"● {mode_label}", fg=mode_color)
        elif self.mode == "short_break":
            self.lbl_mode.configure(text=f"☕ {mode_label}", fg=mode_color)
        else:
            self.lbl_mode.configure(text=f"🌴 {mode_label}", fg=mode_color)

        self.root.title(f"{mins:02d}:{secs:02d} · {mode_label}")

        fraction = self.remaining / self.total if self.total > 0 else 0
        self._draw_ring(fraction)
        self._update_dots()
        self._update_session_label()

    def _update_session_label(self):
        total = self.completed_sessions
        self.lbl_sessions.configure(text=f"🍅×{total}")

    def _update_task_label(self):
        task = self.settings.get("current_task", "")
        if task:
            self.lbl_task.configure(text=task, fg=COLORS["text_secondary"])
        else:
            self.lbl_task.configure(text="点击设置任务...", fg="#CCCCCC")

    # ── Timer Engine ────────────────────────────────────────────────────────

    def tick(self):
        if not self.running:
            return
        if self.remaining <= 0:
            self._timer_complete()
            return

        self.remaining -= 1
        self._update_display()
        self._after_id = self.root.after(1000, self.tick)

    def _on_toggle(self):
        if self.running:
            self._do_pause()
        else:
            self._do_start()

    def _do_start(self):
        self.running = True
        self._update_toggle_button()
        self._after_id = self.root.after(1000, self.tick)
        if self.settings.get("auto_fade", True):
            self._schedule_fade()

    def _do_pause(self):
        self.running = False
        if self._after_id:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self._update_toggle_button()
        self._cancel_fade()
        self.root.attributes("-alpha", 1.0)

    def _update_toggle_button(self):
        if self.running:
            self.btn_toggle.configure(
                text="⏸  暂  停", bg=COLORS["btn_pause"],
                activebackground=self._darken(COLORS["btn_pause"]),
            )
        else:
            self.btn_toggle.configure(
                text="▶  开  始", bg=COLORS["btn_start"],
                activebackground=self._darken(COLORS["btn_start"]),
            )

    def _on_reset(self):
        self._do_pause()
        self.remaining = self._mode_seconds()
        self.total = self.remaining
        self._update_display()

    def _on_skip(self):
        self._do_pause()
        self._timer_complete(skip=True)

    def _timer_complete(self, skip=False):
        self.running = False
        if self._after_id:
            self.root.after_cancel(self._after_id)
            self._after_id = None

        self._cancel_fade()
        self.root.attributes("-alpha", 1.0)
        self._update_toggle_button()

        if self.mode == "work" and not skip:
            self.completed_sessions += 1
            self._update_session_label()

        if not skip:
            if self.settings["sound_enabled"]:
                self._play_sound()
            self._show_inline_notification()

        # Determine next mode
        if self.mode == "work":
            interval = self.settings["long_break_interval"]
            if self.completed_sessions > 0 and self.completed_sessions % interval == 0:
                next_mode = "long_break"
            else:
                next_mode = "short_break"
        else:
            next_mode = "work"

        self._switch_mode(next_mode)

        if self.settings.get("auto_start_breaks") or self.settings.get("auto_start_work"):
            self.root.after(1500, self._do_start)

    def _switch_mode(self, new_mode):
        self.mode = new_mode
        self.remaining = self._mode_seconds()
        self.total = self.remaining
        self._update_display()

    # ── Helpers ─────────────────────────────────────────────────────────────

    def _mode_seconds(self):
        key_map = {"work": "work", "short_break": "short_break", "long_break": "long_break"}
        minutes = self.settings["durations"].get(key_map[self.mode], 25)
        return minutes * 60

    def _adjust_time(self, delta):
        if self.running:
            return
        mode_key = {"work": "work", "short_break": "short_break", "long_break": "long_break"}
        key = mode_key[self.mode]
        current = self.settings["durations"][key]
        new_val = max(1, min(60, current + delta))
        if new_val == current:
            return
        self.settings["durations"][key] = new_val
        save_settings(self.settings)
        self.remaining = new_val * 60
        self.total = self.remaining
        self._update_display()

    def _play_sound(self):
        winsound.Beep(880, 150)
        winsound.Beep(1100, 150)
        winsound.Beep(1320, 250)

    def _show_inline_notification(self):
        mode_label = MODES[self.mode]["label"]
        if self.mode == "work":
            msg = f"🍅 {mode_label}完成，休息一下吧"
        else:
            msg = f"☕ {mode_label}结束，继续加油"
        self.lbl_notify.configure(text=msg, fg=MODES[self.mode]["color"])

        def clear():
            self.lbl_notify.configure(text="")
        self.root.after(4000, clear)

    # ── Auto-fade ───────────────────────────────────────────────────────────

    def _schedule_fade(self):
        self._cancel_fade()
        if not self.running:
            return
        self._fade_id = self.root.after(3000, self._fade_to_light)

    def _cancel_fade(self):
        if self._fade_id:
            self.root.after_cancel(self._fade_id)
            self._fade_id = None

    def _fade_to_light(self):
        if not self.running or self._mouse_inside:
            return
        self._fading = True
        self._fade_step(1.0, 0.25, 8)

    def _fade_to_full(self):
        self._cancel_fade()
        self._fading = True
        self._fade_step(self.root.attributes("-alpha"), 1.0, 5)

    def _fade_step(self, from_a, to_a, steps):
        if steps <= 0:
            self.root.attributes("-alpha", to_a)
            self._fading = False
            return
        current = from_a + (to_a - from_a) / steps
        self.root.attributes("-alpha", max(0.1, min(1.0, current)))
        self._fade_id = self.root.after(30, lambda: self._fade_step(current, to_a, steps - 1))

    def _on_mouse_enter(self, event=None):
        self._mouse_inside = True
        self._cancel_fade()
        if self.running and self.root.attributes("-alpha") < 0.9:
            self._fade_to_full()

    def _on_mouse_leave(self, event=None):
        self._mouse_inside = False
        if self.running and self.settings.get("auto_fade", True):
            self._schedule_fade()

    # ── Right-click Context Menu ────────────────────────────────────────────

    def _build_context_menu(self):
        self.ctx_menu = tk.Menu(self.root, tearoff=0, font=(FONT_FAMILY, 10))

        # Time presets submenu
        time_menu = tk.Menu(self.ctx_menu, tearoff=0, font=(FONT_FAMILY, 10))
        for mins in [15, 20, 25, 30, 45, 60]:
            time_menu.add_command(
                label=f"{mins} 分钟",
                command=lambda m=mins: self._set_mode_duration(m),
            )
        self.ctx_menu.add_cascade(label="调整时间", menu=time_menu)
        self.ctx_menu.add_separator()

        self.ctx_menu.add_command(label="跳过当前阶段", command=self._on_skip)
        self.ctx_menu.add_command(label="重置", command=self._on_reset)
        self.ctx_menu.add_separator()

        self.var_menu_top = tk.BooleanVar(value=self.settings["always_on_top"])
        self.ctx_menu.add_checkbutton(label="始终置顶", variable=self.var_menu_top,
                                      command=self._toggle_always_on_top_key)
        self.var_menu_fade = tk.BooleanVar(value=self.settings.get("auto_fade", True))
        self.ctx_menu.add_checkbutton(label="自动渐隐", variable=self.var_menu_fade,
                                      command=self._toggle_auto_fade)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="设置...", command=self._open_settings)

    def _on_right_click(self, event):
        self.var_menu_top.set(self.settings["always_on_top"])
        self.var_menu_fade.set(self.settings.get("auto_fade", True))
        self.ctx_menu.tk_popup(event.x_root, event.y_root)

    def _set_mode_duration(self, minutes):
        mode_key = {"work": "work", "short_break": "short_break", "long_break": "long_break"}
        key = mode_key[self.mode]
        self.settings["durations"][key] = minutes
        save_settings(self.settings)
        self.remaining = minutes * 60
        self.total = self.remaining
        self._update_display()

    def _toggle_auto_fade(self):
        self.settings["auto_fade"] = self.var_menu_fade.get()
        save_settings(self.settings)
        if not self.settings["auto_fade"]:
            self._cancel_fade()
            self.root.attributes("-alpha", 1.0)
        elif self.running and not self._mouse_inside:
            self._schedule_fade()

    # ── Task Input ──────────────────────────────────────────────────────────

    def _on_task_click(self):
        if self.running:
            return

        self.lbl_task.pack_forget()
        self.task_entry = tk.Entry(
            self.lbl_task.master, font=(FONT_FAMILY, 10, "italic"),
            fg=COLORS["text_primary"], bg=COLORS["surface"],
            relief=tk.FLAT, bd=1, justify=tk.CENTER,
        )
        self.task_entry.insert(0, self.settings.get("current_task", ""))
        self.task_entry.pack(pady=(0, 4), ipadx=4, ipady=2, before=self.dots_frame)
        self.task_entry.focus_set()
        self.task_entry.select_range(0, tk.END)
        self.task_entry.bind("<Return>", lambda e: self._on_task_confirm())
        self.task_entry.bind("<FocusOut>", lambda e: self._on_task_confirm())
        self.task_entry.bind("<Escape>", lambda e: self._on_task_cancel())

    def _on_task_confirm(self):
        text = self.task_entry.get().strip()
        if hasattr(self, "task_entry") and self.task_entry.winfo_exists():
            self.task_entry.destroy()
            del self.task_entry
        self.settings["current_task"] = text
        save_settings(self.settings)
        self.lbl_task.pack(pady=(0, 4), before=self.dots_frame)
        self._update_task_label()

    def _on_task_cancel(self):
        if hasattr(self, "task_entry") and self.task_entry.winfo_exists():
            self.task_entry.destroy()
            del self.task_entry
        self.lbl_task.pack(pady=(0, 4), before=self.dots_frame)

    def _toggle_always_on_top_key(self):
        self.settings["always_on_top"] = not self.settings["always_on_top"]
        save_settings(self.settings)
        self._apply_always_on_top()
        self._update_pin_button()
        self.var_menu_top.set(self.settings["always_on_top"])

    def _apply_always_on_top(self):
        self.root.attributes("-topmost", self.settings["always_on_top"])

    def _update_pin_button(self):
        if self.settings["always_on_top"]:
            self.btn_pin.configure(fg="#E74C3C", text="📌")
        else:
            self.btn_pin.configure(fg=COLORS["text_secondary"], text="📍")

    @staticmethod
    def _darken(hex_color, factor=0.85):
        r, g, b = int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)
        r, g, b = int(r * factor), int(g * factor), int(b * factor)
        return f"#{r:02x}{g:02x}{b:02x}"

    # ── Settings Dialog ─────────────────────────────────────────────────────

    def _open_settings(self):
        was_running = self.running
        if was_running:
            self._do_pause()

        dlg = tk.Toplevel(self.root)
        dlg.title("设置")
        dlg.configure(bg=COLORS["bg"])
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        w, h = 340, 320
        x = self.root.winfo_x() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")

        content = tk.Frame(dlg, bg=COLORS["bg"])
        content.pack(fill=tk.BOTH, expand=True, padx=20, pady=16)

        tk.Label(
            content, text="时长设置 (分钟)", font=(FONT_FAMILY, 12, "bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg"],
        ).pack(anchor=tk.W, pady=(0, 10))

        entries = {}
        fields = [("work", "专注工作"), ("short_break", "短休息"), ("long_break", "长休息")]
        for key, label in fields:
            row = tk.Frame(content, bg=COLORS["bg"])
            row.pack(fill=tk.X, pady=3)
            tk.Label(
                row, text=label, font=(FONT_FAMILY, 11),
                fg=COLORS["text_secondary"], bg=COLORS["bg"], width=10, anchor=tk.W,
            ).pack(side=tk.LEFT)
            var = tk.StringVar(value=str(self.settings["durations"][key]))
            ent = tk.Entry(
                row, textvariable=var, font=(FONT_FAMILY, 11),
                width=6, justify=tk.CENTER, relief=tk.SOLID, bd=1,
            )
            ent.pack(side=tk.LEFT, padx=(8, 0))
            entries[key] = var

        tk.Label(
            content, text="长休息间隔（个番茄）", font=(FONT_FAMILY, 11),
            fg=COLORS["text_secondary"], bg=COLORS["bg"],
        ).pack(anchor=tk.W, pady=(14, 4))

        interval_var = tk.StringVar(value=str(self.settings["long_break_interval"]))
        tk.Entry(
            content, textvariable=interval_var, font=(FONT_FAMILY, 11),
            width=6, justify=tk.CENTER, relief=tk.SOLID, bd=1,
        ).pack(anchor=tk.W)

        tk.Frame(content, bg=COLORS["bg"], height=10).pack()

        sound_var = tk.BooleanVar(value=self.settings["sound_enabled"])
        tk.Checkbutton(
            content, text="声音提醒", variable=sound_var,
            font=(FONT_FAMILY, 10), fg=COLORS["text_secondary"],
            bg=COLORS["bg"], activebackground=COLORS["bg"],
            selectcolor=COLORS["surface"],
        ).pack(anchor=tk.W)

        fade_var = tk.BooleanVar(value=self.settings.get("auto_fade", True))
        tk.Checkbutton(
            content, text="专注时自动渐隐", variable=fade_var,
            font=(FONT_FAMILY, 10), fg=COLORS["text_secondary"],
            bg=COLORS["bg"], activebackground=COLORS["bg"],
            selectcolor=COLORS["surface"],
        ).pack(anchor=tk.W)

        def save_and_close():
            try:
                for key in fields:
                    val = int(entries[key[0]].get())
                    if val < 1 or val > 60:
                        raise ValueError
                    self.settings["durations"][key[0]] = val
                new_interval = int(interval_var.get())
                if new_interval < 1 or new_interval > 10:
                    raise ValueError
                self.settings["long_break_interval"] = new_interval
                self.settings["sound_enabled"] = sound_var.get()
                self.settings["auto_fade"] = fade_var.get()
                save_settings(self.settings)
                self.var_menu_fade.set(fade_var.get())
                self._rebuild_dots()
                self._on_reset()
                self.root.after(50, lambda: dlg.destroy())
            except ValueError:
                dlg.destroy()

        btn_row = tk.Frame(content, bg=COLORS["bg"])
        btn_row.pack(pady=(16, 0))
        tk.Button(
            btn_row, text="保存", font=(FONT_FAMILY, 10, "bold"),
            fg="#FFF", bg=COLORS["btn_start"], relief=tk.FLAT, bd=0,
            padx=20, pady=5, cursor="hand2", command=save_and_close,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            btn_row, text="取消", font=(FONT_FAMILY, 10),
            fg=COLORS["text_secondary"], bg=COLORS["ring_bg"], relief=tk.FLAT, bd=0,
            padx=20, pady=5, cursor="hand2", command=dlg.destroy,
        ).pack(side=tk.LEFT, padx=4)

        dlg.wait_window()

        if was_running:
            self.root.after(100, self._do_start)

    def _on_close(self):
        self.running = False
        if self._after_id:
            self.root.after_cancel(self._after_id)
        self._cancel_fade()
        self.root.destroy()


# ═══════════════════════════════════════════════════════════════════════════════
# Entry point
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    app = PomodoroApp()
    app.root.mainloop()
