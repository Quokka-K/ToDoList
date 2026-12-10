"""Minimal desktop TodoList with daily local archives, themes and a history calendar."""

import ctypes
from ctypes import wintypes
import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox
import uuid

from storage import DayStore, current_day, date_title, local_now, record_day, REFRESH_POLICY
from themes import THEMES
from panels import SettingsPanel, CalendarPanel, HistoryPanel
from materials import SceneMaterial, clear_canvas_drawing
from speech import CharacterSprites, CHARACTER_COUNT, ROLE_COLORS, ROLE_INKS, speech_bubble, outlined_text, game_dialog
from text_render import LiveOutlinedText

# Enable High-DPI sharpness on Windows
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ── Layout Constants ──────────────────────────────────────────────────────────
DEFAULT_ROW_COUNT = 6
WINDOW_WIDTH = 360
ROW_HEIGHT = 72
HEADER_HEIGHT = 42
TITLE_HEIGHT = 76
PLAIN_TITLE_HEIGHT = 56
FOOTER_PAD = 18
CONTENT_PAD = 26
NOTE_PAD = 18
NOTE_BORDER = 2
NOTE_DIALOG_PAD_Y = (10, 14)
NOTE_MIN_LINES = 3
MAX_VISIBLE_ROWS = 10
DOCK_THICKNESS = 6           # Narrow gray line width/height when collapsed
SNAP_THRESHOLD = 28          # Distance in px to snap to screen edge

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "data.json")
ICON_FILE = os.path.join(APP_DIR, "assets", "logo.ico")


def today_title() -> str:
    return date_title(record_day())


def monitor_work_area(x: int, y: int, width: int, height: int):
    """Find the nearest display's usable desktop, including negative origins."""
    if sys.platform != "win32":
        return None

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
        user32.MonitorFromRect.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        rect = wintypes.RECT(x, y, x + width, y + height)
        monitor = user32.MonitorFromRect(ctypes.byref(rect), 2)
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right, r.bottom
    except (OSError, AttributeError):
        pass
    return None


def pick_font_family() -> str:
    """Select the cleanest sans-serif CJK/Latin font available on the system."""
    if sys.platform == "win32":
        return "Microsoft YaHei UI"
    if sys.platform == "darwin":
        return "PingFang SC"
    return "Noto Sans CJK SC"


class TodoRow(tk.Frame):
    """A single MUJI-style row: square checkbox on the left + underlined text input on the right."""

    def __init__(self, master, app, text: str = "", checked: bool = False, item_id=None):
        super().__init__(master, bg=app.colors["BG_PAPER"], height=ROW_HEIGHT)
        self.app = app
        self.item_id = item_id or uuid.uuid4().hex
        self.checked = checked
        self.character_index = 0
        self.pack_propagate(False)

        font_family = pick_font_family()
        self.font_normal = tkfont.Font(family=font_family, size=13, overstrike=0)
        self.font_strike = tkfont.Font(family=font_family, size=13, overstrike=1)

        # Inner container for vertical alignment
        inner = tk.Frame(self, bg=self.app.colors["BG_PAPER"])
        self.inner = inner
        inner.pack(fill="both", expand=True, padx=CONTENT_PAD, pady=(10, 6))

        # ── Left: Square Checkbox Canvas ──────────────────────────────────────
        self.box_size = 24
        self.checkbox = tk.Canvas(
            inner,
            width=self.box_size,
            height=self.box_size,
            bg=self.app.colors["BG_PAPER"],
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.checkbox.pack(side="left", anchor="s", pady=(0, 3), padx=(0, 12))
        self.checkbox.bind("<Button-1>", self._on_toggle)

        # ── Right: Borderless Text Entry + Bottom Hairline ────────────────────
        right_col = tk.Frame(inner, bg=self.app.colors["BG_PAPER"])
        self.right_col = right_col
        right_col.pack(side="left", fill="both", expand=True)

        self.var = tk.StringVar(value=text)
        self.entry = tk.Entry(
            right_col,
            textvariable=self.var,
            bg=self.app.colors["BG_PAPER"],
            fg=self.app.colors["INK_CHECKED"] if checked else self.app.colors["INK_PRIMARY"],
            insertbackground=self.app.colors["INK_PRIMARY"],
            selectbackground=self.app.colors["SELECT_BG"],
            selectforeground=self.app.colors["INK_PRIMARY"],
            bd=0,
            highlightthickness=0,
            relief="flat",
            font=self.font_strike if checked else self.font_normal,
        )
        self.entry.pack(side="top", fill="x", expand=True, pady=(0, 3))

        self.underline = tk.Frame(right_col, bg=self.app.colors["LINE_IDLE"], height=1)
        self.underline.pack(side="bottom", fill="x")
        self.bubble = tk.Canvas(right_col, bg=self.app.colors["BG_PAPER"], bd=0,
                                highlightthickness=0, height=52, cursor="xterm")
        self.bubble.bind("<Configure>", self._on_bubble_resize)
        self.text_preview = tk.Canvas(right_col, bd=0, highlightthickness=0, cursor="xterm")
        self.text_preview._skip_material = True
        self.completion_line = tk.Canvas(right_col, bd=0, highlightthickness=0, height=7, cursor="xterm")
        self.completion_line._skip_material = True

        # Bindings
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<BackSpace>", self._on_backspace)
        self.entry.bind("<Up>", self._on_arrow_up)
        self.entry.bind("<Down>", self._on_arrow_down)
        self.var.trace_add("write", self._on_text_change)

        self.live_text = LiveOutlinedText(
            self.entry, self.text_preview, self.var, self.font_normal,
            lambda: self.app.theme == "newjeans", self._text_colors,
            after_render=self._draw_completion_line)
        self.live_text.bind_surface(self.bubble)
        self.live_text.bind_surface(self.completion_line)

        self.apply_theme()

    def apply_theme(self, index=None):
        if index is not None:
            self.character_index = index % CHARACTER_COUNT
        special = self.app.theme == "newjeans"
        self.configure(height=self.app.row_height())
        self.inner.pack_configure(padx=14 if special else CONTENT_PAD,
                                  pady=(5, 5) if special else (10, 6))
        self.checkbox.pack_configure(side="left",
                                     pady=0 if special else (0, 3),
                                     padx=(0, 8) if special else (0, 12))
        self.font_normal.configure(weight="bold" if special else "normal")
        self.font_strike.configure(weight="bold" if special else "normal")
        if special:
            self.entry.pack_forget()
            self.underline.pack_forget()
            self.bubble.pack(fill="both", expand=True)
            self._place_editor()
        else:
            self.text_preview.place_forget()
            self.completion_line.place_forget()
            self.bubble.pack_forget()
            self.entry.place_forget()
            self.underline.pack(side="bottom", fill="x")
            self.entry.pack(side="bottom", fill="x", expand=False,
                            pady=(0, 2), after=self.underline)
        self._draw_checkbox()
        self._apply_text_style()
        self._draw_bubble()

    def _draw_bubble(self):
        if not self.winfo_exists():
            return
        if self.app.theme == "newjeans":
            speech_bubble(self.bubble, "", self.font_normal,
                          ROLE_COLORS[self.character_index], completed=self.checked)
            self._draw_text_preview()
            self._draw_completion_line()

    def _on_bubble_resize(self, _event=None):
        self._draw_bubble()
        if self.app.theme == "newjeans" and self.entry.winfo_manager() == "place":
            self._place_editor()

    def _place_editor(self):
        self.entry.place(x=22, y=max(6, (self.right_col.winfo_height()-27)//2),
                         width=max(30, self.right_col.winfo_width()-64), height=27)
        self.entry.lift()
        self._draw_text_preview()
        self._draw_completion_line()

    def _draw_text_preview(self):
        self.live_text.refresh()

    def _text_colors(self):
        return (ROLE_COLORS[self.character_index],
                "#C5D1D6" if self.checked else "#FFFFFF",
                "#526673" if self.checked else "#263B50", self.app.colors["SELECT_BG"])

    def _draw_completion_line(self):
        self.completion_line.delete("all")
        if self.app.theme != "newjeans" or not self.checked or not self.var.get():
            self.completion_line.place_forget()
            return
        width = max(1, min(self.font_normal.measure(self.var.get())+4,
                           self.right_col.winfo_width()-68))
        self.completion_line.configure(bg=ROLE_COLORS[self.character_index], width=width)
        y = max(6, (self.right_col.winfo_height()-27)//2) + 9
        self.completion_line.place(x=24, y=y, width=width, height=7)
        self.completion_line.create_line(0, 3, width, 3, fill="#FFFFFF", width=5,
                                         tags="completed_strike")
        self.completion_line.create_line(0, 3, width, 3, fill="#344E65", width=3,
                                         tags="completed_strike")
        tk.Misc.lift(self.completion_line)

    def focus_entry(self):
        if self.app.theme == "newjeans":
            self.entry.configure(bg=ROLE_COLORS[self.character_index])
            self._place_editor()
        self.entry.focus_set()
        if self.app.theme == "newjeans":
            self._draw_text_preview()

    def _draw_checkbox(self):
        clear_canvas_drawing(self.checkbox)
        self.box_size = 60 if self.app.theme == "newjeans" else 24
        self.checkbox.configure(width=self.box_size, height=self.box_size)
        if self.app.theme == "newjeans":
            image = self.app.sprites.get(self.character_index)
            self.checkbox.create_image(30, 30, image=image,
                                       tags=("newjeans_character", f"character_{self.character_index}"))
            if self.checked:
                self.checkbox.create_rectangle(40, 40, 58, 58, fill=ROLE_INKS[self.character_index], outline="#FFFFFF", width=2, tags="character_done")
                self.checkbox.create_line(44, 49, 48, 53, 55, 45, fill="#FFFFFF", width=2,
                                           capstyle=tk.PROJECTING, joinstyle=tk.MITER, tags="character_done")
            return
        outline = self.app.colors["BOX_CHECKED"] if self.checked else self.app.colors["BOX_OUTLINE"]
        # Sharp minimalist square
        self.checkbox.create_rectangle(
            2, 2, self.box_size - 2, self.box_size - 2,
            outline=outline,
            width=1.4,
            fill=self.app.colors["BG_PAPER"],
        )
        if self.checked:
            # Crisp centered checkmark inside the square
            self.checkbox.create_line(
                6.0, 12.0,
                10.5, 16.5,
                18.0, 7.5,
                fill=self.app.colors["INK_PRIMARY"],
                width=1.7,
                capstyle=tk.ROUND,
                joinstyle=tk.ROUND,
            )

    def _apply_text_style(self):
        if self.app.theme == "newjeans":
            self.entry.configure(fg="#C5D1D6" if self.checked else "#FFFFFF",
                                 font=self.font_normal, justify="left",
                                 bg=ROLE_COLORS[self.character_index])
            self._draw_bubble()
            return
        self.entry.configure(bg=self.app.colors["BG_PAPER"])
        if self.checked:
            self.entry.configure(fg=self.app.colors["INK_CHECKED"], font=self.font_strike)
        else:
            self.entry.configure(fg=self.app.colors["INK_PRIMARY"], font=self.font_normal)

    def _on_toggle(self, _event=None):
        self.checked = not self.checked
        if self.app.theme == "newjeans" and self.entry.winfo_manager() == "place":
            self.app.root.focus_set()
        self._draw_checkbox()
        self._apply_text_style()
        self.app.schedule_save()

    def _on_focus_in(self, _event=None):
        self.underline.configure(bg=self.app.colors["LINE_FOCUS"])
        if self.app.theme == "newjeans":
            self._draw_text_preview()

    def _on_focus_out(self, _event=None):
        if self.app.theme == "newjeans":
            # The focus event is authoritative even when called before Tk's
            # focus query catches up; the idle pass keeps its viewport intact.
            self.app.root.after_idle(self._draw_bubble)
            return
        self.underline.configure(bg=self.app.colors["LINE_IDLE"])

    def _on_text_change(self, *_args):
        self._draw_bubble()
        self.app.schedule_save()

    def _on_return(self, _event=None):
        """On an empty row, Enter creates a new row below.
        On a non-empty row, Enter moves to the next row or creates one if at the end."""
        idx = self.app.rows.index(self)
        if self.var.get() == "":
            self.app.insert_row(idx + 1, focus=True)
        else:
            if idx + 1 < len(self.app.rows):
                self.app.focus_row(idx + 1)
            else:
                self.app.insert_row(idx + 1, focus=True)
        return "break"

    def _on_backspace(self, _event=None):
        """On an empty row, Backspace deletes the current row (keeping at least 1 row)."""
        if self.live_text.has_preedit():
            return "break"
        if self.var.get() == "":
            self.app.delete_row(self)
            return "break"
        return None

    def _on_arrow_up(self, _event=None):
        idx = self.app.rows.index(self)
        if idx > 0:
            self.app.focus_row(idx - 1)
        return "break"

    def _on_arrow_down(self, _event=None):
        idx = self.app.rows.index(self)
        if idx + 1 < len(self.app.rows):
            self.app.focus_row(idx + 1)
        return "break"

    def to_dict(self) -> dict:
        return {"id": self.item_id, "text": self.var.get(), "checked": self.checked}


class MujiTodoApp:
    """Minimalist MUJI-style desktop TodoList with screen-edge docking."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.store = DayStore(DATA_FILE)
        moment = local_now()
        self._initial_state = self.store.prepare_state(self.store.load_state(), record_day(moment), reset_legacy=moment.hour >= 7)
        self.theme = self._initial_state.get("theme", "light")
        if self.theme not in THEMES:
            self.theme = "light"
        self.colors = THEMES[self.theme]
        self.pinned = self._initial_state.get("pinned", False) is True
        self.material = None
        self.sprites = CharacterSprites(root, os.path.join(APP_DIR, "assets"))
        self.font_family = pick_font_family()
        self._panels = []
        self._rolling_day = False
        self._record_date = self._initial_state["date"]
        self._refresh_policy = self._initial_state.get("refresh_policy")
        self.earlier_items = []
        self.earlier_notes = []
        self.completed_archive = []
        self._status_after_id = None
        self.last_save_error = None
        self.root.title("MUJI TodoList")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=self.colors["BORDER_OUTER"])

        if os.path.exists(ICON_FILE):
            try:
                self.root.iconbitmap(ICON_FILE)
            except Exception:
                pass

        self.rows: list[TodoRow] = []
        self.dock_edge: str | None = None   # "left", "right", "top", or None
        self.is_collapsed: bool = False
        self._dragging: bool = False
        self._drag_offset_x: int = 0
        self._drag_offset_y: int = 0
        self._collapse_after_id: str | None = None
        self._save_after_id: str | None = None
        self._anim_after_id: str | None = None
        self._note_resize_id: str | None = None
        self._date_after_id: str | None = None
        self._title_is_date = True
        self._setting_date_title = False
        self._loading = True

        # Saved expanded position
        self.win_x: int = 0
        self.win_y: int = 120

        self._build_ui()
        self.material = SceneMaterial(self, os.path.join(APP_DIR, "assets", "newjeans_pixel_bg.png"))
        self._load_state()
        self._configure_theme_layout()
        self._loading = False
        self._schedule_note_resize()
        self._bind_dock_events()
        self._refresh_date_title()
        self.save_state()
        self.material.schedule()

    def _build_ui(self):
        # ── Expanded Panel Container (1px hairline border via root bg) ────────
        self.panel = tk.Frame(self.root, bg=self.colors["BG_PAPER"])
        self.panel.pack(fill="both", expand=True, padx=1, pady=1)

        # Blank top margin remains draggable, without a visible handle.
        self.header = tk.Frame(self.panel, bg=self.colors["BG_PAPER"], height=HEADER_HEIGHT, cursor="fleur")
        self.header.pack(side="top", fill="x")
        self.header.pack_propagate(False)

        # Minimalist Close Button (×)
        self.close_btn = tk.Label(
            self.header,
            text="×",
            bg=self.colors["BG_PAPER"],
            fg=self.colors["BTN_IDLE"],
            font=(pick_font_family(), 22),
            cursor="hand2",
            padx=10,
        )
        self.close_btn.place(relx=1.0, rely=0.5, anchor="e", x=-6)
        self.close_btn.bind("<Enter>", lambda _e: self.close_btn.configure(fg=self.colors["BTN_HOVER"]))
        self.close_btn.bind("<Leave>", lambda _e: self.close_btn.configure(fg=self.colors["BTN_IDLE"]))
        self.close_btn.bind("<Button-1>", lambda _e: self.quit_app())

        self.settings_btn = tk.Canvas(self.header, width=38, height=34, bd=0,
                                     highlightthickness=0, bg=self.colors["BG_PAPER"], cursor="hand2")
        self.settings_btn.place(x=8, rely=0.5, anchor="w")
        self._draw_settings_icon()
        self.settings_btn.bind("<Button-1>", self.navigate_back)
        self.settings_btn.bind("<Enter>", lambda _e: self._draw_settings_icon(hover=True))
        self.settings_btn.bind("<Leave>", lambda _e: self._draw_settings_icon())
        self.pin_btn = tk.Canvas(self.header, width=34, height=34, bd=0,
                                 highlightthickness=0, bg=self.colors["BG_PAPER"],
                                 cursor="hand2", takefocus=True)
        self.pin_btn.place(x=50, rely=0.5, anchor="w")
        self.pin_btn.bind("<Button-1>", self.toggle_pin)
        self.pin_btn.bind("<space>", self.toggle_pin)
        self.pin_btn.bind("<Return>", self.toggle_pin)
        self.pin_btn.bind("<Enter>", lambda _e: self._draw_pin_icon(hover=True))
        self.pin_btn.bind("<Leave>", lambda _e: self._draw_pin_icon())
        self.pin_btn.bind("<FocusIn>", lambda _e: self._draw_pin_icon(hover=True))
        self.pin_btn.bind("<FocusOut>", lambda _e: self._draw_pin_icon())
        self._draw_pin_icon()
        self.page_heading_font = tkfont.Font(family=self.font_family, size=20, weight="bold")
        self.page_heading = tk.Canvas(self.header, width=160, height=38, bg=self.colors["BG_PAPER"],
                                       bd=0, highlightthickness=0, cursor="fleur")
        for sequence, callback in (("<ButtonPress-1>", self._start_drag),
                                   ("<B1-Motion>", self._on_drag),
                                   ("<ButtonRelease-1>", self._end_drag)):
            self.page_heading.bind(sequence, callback)

        # Editable heading, deliberately without an underline or border.
        self.title_frame = tk.Frame(self.panel, bg=self.colors["BG_PAPER"], height=TITLE_HEIGHT)
        self.title_frame.pack(side="top", fill="x")
        self.title_frame.pack_propagate(False)
        self.title_var = tk.StringVar(value=date_title(self._record_date))
        self.title_entry = tk.Entry(
            self.title_frame, textvariable=self.title_var,
            justify="center",
            font=(pick_font_family(), 18, "bold"),
            bg=self.colors["BG_PAPER"], fg=self.colors["INK_PRIMARY"], insertbackground=self.colors["INK_PRIMARY"],
            selectbackground=self.colors["SELECT_BG"], selectforeground=self.colors["INK_PRIMARY"],
            bd=0, highlightthickness=0, relief="flat",
        )
        self.title_entry.pack(fill="x", padx=CONTENT_PAD, pady=(8, 16))
        self.title_art = tk.Canvas(self.title_frame, bg=self.colors["BG_PAPER"], bd=0,
                                   highlightthickness=0, height=52, cursor="xterm")
        self.title_font = tkfont.Font(family=self.font_family, size=18, weight="bold")
        self.title_entry.configure(font=self.title_font)
        self.title_preview = tk.Canvas(self.title_frame, bg="#FFFFFF", bd=0,
                                       highlightthickness=0, cursor="xterm")
        self.title_preview._skip_material = True
        self.title_art.bind("<Configure>", lambda _e: self._draw_title_art())
        self.title_art.bind("<Button-1>", lambda _e: self._edit_title())
        self.title_entry.bind("<FocusOut>", self._finish_title_edit)
        self.title_entry.bind("<Return>", self._on_title_return)
        self.title_var.trace_add("write", self._on_title_change)
        self.title_live = LiveOutlinedText(
            self.title_entry, self.title_preview, self.title_var, self.title_font,
            lambda: self.theme == "newjeans",
            lambda: ("#FFFFFF", "#F06EB5", "#263B50", self.colors["SELECT_BG"]))

        # Drag bindings on the blank header and the margin around the title.
        for widget in (self.header, self.title_frame):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)
            widget.bind("<Button-3>", self._show_context_menu)

        # Bottom note stays visible while the list scrolls independently.
        self.note_frame = tk.Frame(
            self.panel, bg=self.colors["BG_PAPER"], highlightthickness=NOTE_BORDER,
            highlightbackground=self.colors["NOTE_OUTLINE"], highlightcolor=self.colors["LINE_FOCUS"], bd=0,
        )
        self.note_frame.pack(side="bottom", fill="x", padx=NOTE_PAD, pady=(14, FOOTER_PAD))
        self._note_focused = False
        self.note_art = tk.Canvas(self.note_frame, bg=self.colors["BG_PAPER"], bd=0,
                                  highlightthickness=0, cursor="xterm")
        self.note_art.bind("<Configure>", lambda _e: self._draw_note_dialog())
        self.note_art.bind("<Button-1>", lambda _e: self.note_text.focus_set())
        self.note_font = tkfont.Font(family=pick_font_family(), size=12)
        self.note_line_height = max(self.note_font.metrics("linespace"),
                                    tkfont.Font(family=pick_font_family(), size=12, weight="bold").metrics("linespace"))
        self.note_text = tk.Text(
            self.note_frame, height=NOTE_MIN_LINES, width=1, wrap="char",
            font=self.note_font, bg=self.colors["BG_PAPER"], fg=self.colors["INK_PRIMARY"],
            insertbackground=self.colors["INK_PRIMARY"], selectbackground=self.colors["SELECT_BG"],
            selectforeground=self.colors["INK_PRIMARY"], bd=0, highlightthickness=0,
            padx=12, pady=10, undo=True,
        )
        self.note_text.pack(fill="both", expand=True)
        self.note_text.bind("<<Modified>>", self._on_note_modified)
        self.note_text.bind("<Configure>", self._schedule_note_resize)
        self.note_text.bind("<FocusIn>", lambda _e: self._set_note_focus(True))
        self.note_text.bind("<FocusOut>", lambda _e: self._set_note_focus(False))

        self.status_label = tk.Label(self.panel, text="", bg=self.colors["BG_PAPER"],
                                     fg=self.colors["ERROR"], font=(self.font_family, 9), cursor="hand2")
        self.status_label.bind("<Button-1>", lambda _e: self.save_state())

        # Scrollable List Area (invisible scrollbar for pure MUJI look)
        self.scroll_canvas = tk.Canvas(
            self.panel, bg=self.colors["BG_PAPER"], highlightthickness=0, bd=0
        )
        self.scroll_canvas.pack(side="top", fill="both", expand=True)

        self.list_frame = tk.Frame(self.scroll_canvas, bg=self.colors["BG_PAPER"])
        self.list_window_id = self.scroll_canvas.create_window(
            (0, 0), window=self.list_frame, anchor="nw"
        )

        self.list_frame.bind("<Configure>", self._on_list_configure)
        self.scroll_canvas.bind("<Configure>", self._on_canvas_configure)
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)

        # ── Collapsed Dock Bar (narrow gray line when docked to screen edge) ──
        self.dock_bar = tk.Frame(self.root, bg=self.colors["DOCK_LINE_IDLE"], cursor="hand2")
        self.dock_bar.bind("<Enter>", self._on_dock_bar_enter)
        self.dock_bar.bind("<Leave>", lambda _e: self.dock_bar.configure(bg=self.colors["DOCK_LINE_IDLE"]))
        self.dock_bar.bind("<Button-1>", self._on_dock_bar_enter)
        self.dock_bar.bind("<Button-3>", self._show_context_menu)

        # Right-click context menu
        self.menu = tk.Menu(self.root, tearoff=0, bg=self.colors["BG_PAPER"], fg=self.colors["INK_PRIMARY"], bd=1)
        self.menu.add_command(label="吸附到左侧边缘", command=lambda: self.snap_to_edge("left"))
        self.menu.add_command(label="吸附到右侧边缘", command=lambda: self.snap_to_edge("right"))
        self.menu.add_command(label="吸附到顶部边缘", command=lambda: self.snap_to_edge("top"))
        self.menu.add_command(label="取消边缘吸附", command=self.undock)
        self.menu.add_separator()
        self.menu.add_command(label="新增一行", command=lambda: self.insert_row(len(self.rows), focus=True))
        self.menu.add_command(label="清理已完成项", command=self.clear_completed)
        self.menu.add_command(label="立即保存", command=self.save_state)
        self.menu.add_separator()
        self.menu.add_command(label="退出", command=self.quit_app)
        self.page_host = tk.Frame(self.panel, bg=self.colors["BG_PAPER"])
        self.root.bind("<Escape>", self.navigate_back)

    def _draw_settings_icon(self, hover=False):
        clear_canvas_drawing(self.settings_btn)
        color = self.colors["BTN_HOVER" if hover else "BTN_IDLE"]
        if self._panels:
            self.settings_btn.create_line(21, 9, 13, 17, 21, 25, fill=color, width=2,
                                          capstyle=tk.ROUND, joinstyle=tk.ROUND)
            self.settings_btn.create_line(13, 17, 28, 17, fill=color, width=2, capstyle=tk.ROUND)
            return
        for y in (10, 17, 24):
            self.settings_btn.create_line(9, y, 28, y, fill=color, width=2, capstyle=tk.ROUND)

    def _draw_pin_icon(self, hover=False):
        clear_canvas_drawing(self.pin_btn)
        color = self.colors["PIN_ACTIVE"] if self.pinned else self.colors["BTN_HOVER" if hover else "BTN_IDLE"]
        # Upright pushpin: head, narrowed neck, shoulder and pointed stem.
        self.pin_btn.create_polygon(12, 7, 22, 7, 22, 10, 20, 10,
                                    20, 16, 24, 20, 10, 20, 14, 16,
                                    14, 10, 12, 10,
                                    fill=color if self.pinned else "", outline=color,
                                    width=2, joinstyle=tk.MITER, tags="pin_icon")
        self.pin_btn.create_line(17, 20, 17, 28, fill=color, width=2,
                                 capstyle=tk.PROJECTING, tags="pin_icon")

    def toggle_pin(self, _event=None):
        self.pinned = not self.pinned
        self._cancel_collapse_timer()
        if self.pinned and self.is_collapsed:
            self._expand_panel()
        self._draw_pin_icon()
        self.schedule_save()
        if not self.pinned:
            self._schedule_collapse_check()
        return "break"

    def open_settings(self):
        for panel in self._panels:
            if isinstance(panel, SettingsPanel):
                return panel.show()
        return SettingsPanel(self).show()

    def _sync_page_heading(self):
        self.page_heading.delete("page_heading")
        if self._panels and isinstance(self._panels[-1], CalendarPanel):
            self.page_heading.place(relx=0.5, rely=0.5, anchor="center")
            if self.theme == "newjeans":
                outlined_text(self.page_heading, 80, 19, "日历", self.page_heading_font,
                              "#F06EB5", tags="page_heading")
            else:
                self.page_heading.create_text(80, 19, text="日历", font=self.page_heading_font,
                                               fill=self.colors["INK_PRIMARY"], tags="page_heading")
            self.material.schedule()
        else:
            self.page_heading.place_forget()

    def row_height(self):
        return ROW_HEIGHT

    def title_height(self):
        return TITLE_HEIGHT if self.theme == "newjeans" else PLAIN_TITLE_HEIGHT

    def footer_pad(self):
        # Shift the plain-theme body upward while keeping the default window
        # dimensions identical across themes.
        return FOOTER_PAD + TITLE_HEIGHT - self.title_height()

    def _draw_title_art(self):
        if self.theme == "newjeans":
            speech_bubble(self.title_art, "", self.title_font, "#F06EB5", tail=False)
            self.title_live.refresh()

    def _edit_title(self):
        if self.theme == "newjeans":
            self.title_entry.configure(bg="#FFFFFF", fg="#F06EB5")
            self.title_entry.place(x=34, y=14, width=WINDOW_WIDTH-68, height=34)
        self.title_entry.focus_set()
        self.title_live.refresh()

    def _finish_title_edit(self, _event=None):
        if self.theme == "newjeans":
            self._draw_title_art()

    def _configure_theme_layout(self):
        self.title_frame.configure(height=self.title_height())
        if self.theme == "newjeans":
            self.title_entry.pack_forget()
            self.title_art.pack(fill="x", padx=18, pady=(6, 14))
            self.title_entry.configure(bg="#FFFFFF", fg="#F06EB5")
            self.title_entry.place(x=34, y=14, width=WINDOW_WIDTH-68, height=34)
            self._draw_title_art()
        else:
            self.title_preview.place_forget()
            self.title_art.pack_forget()
            self.title_entry.place_forget()
            self.title_entry.configure(bg=self.colors["BG_PAPER"], fg=self.colors["INK_PRIMARY"])
            self.title_entry.pack(fill="x", padx=CONTENT_PAD, pady=(8, 8))
            self.title_live.refresh()
        self.note_font.configure(weight="bold" if self.theme == "newjeans" else "normal")
        self.note_frame.pack_configure(pady=(14, self.footer_pad()))
        self.note_text.configure(bg="#FFFFFF" if self.theme == "newjeans" else self.colors["BG_PAPER"],
                                 fg=self.colors["INK_PRIMARY"])
        if self.theme == "newjeans":
            self.note_frame.configure(highlightthickness=0)
            self.note_art.place(x=0, y=0, relwidth=1, relheight=1)
            self.note_text.configure(padx=4, pady=0)
            self.note_text.pack_configure(padx=10, pady=NOTE_DIALOG_PAD_Y)
            self.note_text.lift()
            self._draw_note_dialog()
        else:
            self.note_art.place_forget()
            self.note_frame.configure(highlightthickness=NOTE_BORDER)
            self.note_text.configure(padx=12, pady=10)
            self.note_text.pack_configure(padx=0, pady=0)
        for index, row in enumerate(self.rows):
            row.apply_theme(index)
        self._update_window_size()

    def _draw_note_dialog(self):
        if self.theme == "newjeans":
            game_dialog(self.note_art, self._note_focused)

    def _set_note_focus(self, focused):
        self._note_focused = focused
        self.note_frame.configure(highlightbackground=self.colors["LINE_FOCUS" if focused else "NOTE_OUTLINE"])
        self._draw_note_dialog()

    def navigate_back(self, _event=None):
        if not self._panels:
            if getattr(_event, "keysym", None) == "Escape":
                return "break"
            self.open_settings()
        else:
            current = self._panels[-1]
            if isinstance(current, SettingsPanel) and current.page != "main":
                current.back()
            else:
                current.close()
        return "break"

    def open_calendar(self):
        self.save_state()
        for panel in self._panels:
            if isinstance(panel, CalendarPanel):
                return panel.show()
        return CalendarPanel(self).show()

    def open_history(self, day):
        if day == self._record_date:
            self.save_state()
        for panel in self._panels:
            if isinstance(panel, HistoryPanel) and panel.day == day:
                return panel.show()
        return HistoryPanel(self, day).show()

    def set_theme(self, theme):
        if theme not in THEMES or theme == self.theme:
            return
        previous = self.colors
        self.material.clear()
        self.theme, self.colors = theme, THEMES[theme]
        translations = {value.lower(): self.colors[key] for key, value in previous.items()}

        def recolor(widget):
            if isinstance(widget, tk.Toplevel):
                return  # Secondary windows rebuild with their own colour roles.
            options = set(widget.keys())
            changes = {}
            for option in ("bg", "fg", "insertbackground", "selectbackground", "selectforeground",
                           "highlightbackground", "highlightcolor", "activebackground", "activeforeground"):
                if option in options:
                    value = str(widget.cget(option)).lower()
                    if value in translations:
                        changes[option] = translations[value]
            if changes:
                widget.configure(**changes)
            for child in widget.winfo_children():
                recolor(child)

        recolor(self.root)
        self.root.configure(bg=self.colors["BORDER_OUTER"])
        self.dock_bar.configure(bg=self.colors["DOCK_LINE_IDLE"])
        self.note_frame.configure(highlightbackground=self.colors["NOTE_OUTLINE"])
        self.close_btn.configure(fg=self.colors["BTN_IDLE"])
        self.status_label.configure(fg=self.colors["ERROR"] if self.last_save_error else self.colors["ACCENT"])
        self._configure_theme_layout()
        self._draw_settings_icon()
        self._draw_pin_icon()
        for panel in list(self._panels):
            panel.render()
        self.material.schedule()
        self.schedule_save()

    def show_status(self, text, error=True):
        if self._status_after_id is not None:
            self.root.after_cancel(self._status_after_id)
            self._status_after_id = None
        self.status_label.configure(text=text, fg=self.colors["ERROR" if error else "ACCENT"])
        self.status_label.place(relx=0.5, rely=1.0, anchor="s", y=-1)
        self.status_label.lift()
        if not error:
            self._status_after_id = self.root.after(2200, self._hide_status)

    def _hide_status(self):
        if self._status_after_id is not None:
            self.root.after_cancel(self._status_after_id)
        self._status_after_id = None
        self.status_label.place_forget()

    def _on_title_change(self, *_args):
        if not self._setting_date_title:
            self._title_is_date = False
        self.schedule_save()
        self._draw_title_art()

    def _set_date_title(self):
        self._setting_date_title = True
        try:
            self.title_var.set(date_title(self._record_date))
            self._title_is_date = True
        finally:
            self._setting_date_title = False

    def _refresh_date_title(self):
        if self._date_after_id is not None:
            self.root.after_cancel(self._date_after_id)
        self._ensure_current_day()
        if self._title_is_date and self.title_var.get() != date_title(self._record_date):
            self._set_date_title()
        self._date_after_id = self.root.after(1000, self._refresh_date_title)

    def _on_title_return(self, _event=None):
        self.focus_row(0)
        return "break"

    def _on_note_modified(self, _event=None):
        if not self.note_text.edit_modified():
            return
        self.note_text.edit_modified(False)
        self._schedule_note_resize()
        self.schedule_save()

    def _schedule_note_resize(self, _event=None):
        if self._note_resize_id is None:
            self._note_resize_id = self.root.after_idle(self._resize_note)

    def _resize_note(self):
        self._note_resize_id = None
        # Tk counts actual wrapped display lines, including CJK and manual breaks.
        if self.is_collapsed or self._anim_after_id is not None:
            return
        count = self.note_text.count("1.0", "end-1c", "displaylines")
        lines = (count[0] if count else 0) + 1
        _, top, _, bottom = self._work_area()
        max_lines = max(NOTE_MIN_LINES, min(12, (bottom - top) // (3 * self.note_font.metrics("linespace"))))
        height = max(NOTE_MIN_LINES, min(lines, max_lines))
        if int(self.note_text.cget("height")) != height:
            self.note_text.configure(height=height)
        self._update_window_size()

    # ── List Operations ───────────────────────────────────────────────────────
    def _work_area(self):
        area = monitor_work_area(self.win_x, self.win_y, WINDOW_WIDTH, HEADER_HEIGHT + TITLE_HEIGHT + ROW_HEIGHT)
        if area is not None:
            return area
        x, y = self.root.winfo_vrootx(), self.root.winfo_vrooty()
        return x, y, x + self.root.winfo_vrootwidth(), y + self.root.winfo_vrootheight()

    def _set_geometry(self, width: int, height: int, x: int, y: int):
        # Explicit '+' keeps negative desktop coordinates absolute in Tk.
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _calc_expanded_height(self) -> int:
        visible = max(1, min(len(self.rows), MAX_VISIBLE_ROWS))
        # Bold and normal fonts can differ by one pixel per line on Windows.
        # Reserve the same line metrics for every theme, including blank notes.
        note_content = max(self.note_text.winfo_reqheight(),
                           self.note_line_height * int(self.note_text.cget("height"))
                           + 2 * int(self.note_text.cget("pady")))
        note_chrome = sum(NOTE_DIALOG_PAD_Y) if self.theme == "newjeans" else 2 * NOTE_BORDER
        note_height = note_content + note_chrome + 14 + self.footer_pad()
        desired = HEADER_HEIGHT + self.title_height() + visible * self.row_height() + note_height + 2
        _, top, _, bottom = self._work_area()
        return min(desired, bottom - top)

    def _update_window_size(self):
        if self.is_collapsed:
            return
        h = self._calc_expanded_height()
        left, top, right, bottom = self._work_area()

        if self.dock_edge == "left":
            self.win_x = left
        elif self.dock_edge == "right":
            self.win_x = right - WINDOW_WIDTH
        elif self.dock_edge == "top":
            self.win_y = top

        self.win_y = max(top, min(self.win_y, max(top, bottom - h)))
        self.win_x = max(left, min(self.win_x, max(left, right - WINDOW_WIDTH)))
        self._set_geometry(WINDOW_WIDTH, h, self.win_x, self.win_y)

    def insert_row(self, index: int, text: str = "", checked: bool = False, focus: bool = False):
        row = TodoRow(self.list_frame, self, text=text, checked=checked)
        self.rows.insert(index, row)
        self._repack_rows()
        self._update_window_size()
        if focus:
            row.focus_entry()
        self.schedule_save()
        return row

    def delete_row(self, row: TodoRow):
        if len(self.rows) <= 1:
            return
        idx = self.rows.index(row)
        self.rows.pop(idx)
        row.destroy()
        self._repack_rows()
        self._update_window_size()
        target_idx = max(0, idx - 1)
        self.focus_row(target_idx, end=True)
        self.schedule_save()

    def clear_completed(self):
        self._ensure_current_day()
        known = {item["id"] for item in self.completed_archive}
        self.completed_archive.extend(row.to_dict() for row in self.rows
                                      if row.checked and row.var.get().strip() and row.item_id not in known)
        remaining = [r for r in self.rows if not r.checked]
        for r in self.rows:
            if r.checked:
                r.destroy()
        self.rows = remaining
        while len(self.rows) < DEFAULT_ROW_COUNT:
            self.rows.append(TodoRow(self.list_frame, self))
        self._repack_rows()
        self._update_window_size()
        self.schedule_save()

    def _repack_rows(self):
        # Reorder in place: unmapping every row exposes the bare window and
        # drops the native editor focus while its background is being rebuilt.
        packed = self.list_frame.pack_slaves()
        for index, r in enumerate(self.rows):
            position = {"after": self.rows[index-1]} if index else (
                {"before": packed[0]} if packed and packed[0] is not r else {})
            r.pack(side="top", fill="x", **position)
            if r.character_index != index % CHARACTER_COUNT:
                r.apply_theme(index)

    def focus_row(self, index: int, end: bool = False):
        if 0 <= index < len(self.rows):
            entry = self.rows[index].entry
            self.rows[index].focus_entry()
            if end:
                entry.icursor(tk.END)

    def _on_list_configure(self, _event=None):
        self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.scroll_canvas.itemconfigure(self.list_window_id, width=event.width)

    def _on_mousewheel(self, event):
        if self._panels:
            return
        if event.widget.winfo_toplevel() is not self.root:
            return
        if event.widget is self.note_text:
            return  # Text handles its own wheel scrolling.
        if not self.is_collapsed and self.list_frame.winfo_height() > self.scroll_canvas.winfo_height():
            delta = -1 if event.delta > 0 else 1
            self.scroll_canvas.yview_scroll(delta, "units")
            self.material.schedule()

    # ── Dragging & Edge Docking ───────────────────────────────────────────────
    def _start_drag(self, event):
        if self.is_collapsed:
            return
        self._cancel_collapse_timer()
        if self._anim_after_id is not None:
            self.root.after_cancel(self._anim_after_id)
            self._anim_after_id = None
        self.dock_edge = None
        self._dragging = True
        self._drag_offset_x = event.x_root - self.root.winfo_x()
        self._drag_offset_y = event.y_root - self.root.winfo_y()

    def _on_drag(self, event):
        if not self._dragging:
            return
        new_x = event.x_root - self._drag_offset_x
        new_y = event.y_root - self._drag_offset_y
        self.win_x = new_x
        self.win_y = new_y
        h = self._calc_expanded_height()
        self._set_geometry(WINDOW_WIDTH, h, new_x, new_y)

    def _end_drag(self, _event):
        if not self._dragging:
            return
        self._dragging = False
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        self.win_x, self.win_y = x, y
        left, top, right, _ = self._work_area()

        if abs(x - left) <= SNAP_THRESHOLD:
            self.snap_to_edge("left")
        elif abs(x + WINDOW_WIDTH - right) <= SNAP_THRESHOLD:
            self.snap_to_edge("right")
        elif abs(y - top) <= SNAP_THRESHOLD:
            self.snap_to_edge("top")
        else:
            self.dock_edge = None
            self.win_x = x
            self.win_y = y
            self._update_window_size()
            self._schedule_note_resize()
            self.schedule_save()

    def snap_to_edge(self, edge: str):
        self.dock_edge = edge
        if self.is_collapsed:
            self._expand_panel(animate=False)
        self._update_window_size()
        self.schedule_save()
        # Check if pointer is already outside -> collapse shortly
        self._schedule_collapse_check()

    def undock(self):
        self.dock_edge = None
        if self.is_collapsed:
            self._expand_panel(animate=False)
        left, top, right, bottom = self._work_area()
        margin_x = min(60, max(0, (right - left - WINDOW_WIDTH) // 2))
        margin_y = min(60, max(0, (bottom - top - self._calc_expanded_height()) // 2))
        self.win_x = max(left + margin_x, min(self.win_x, right - WINDOW_WIDTH - margin_x))
        self.win_y = max(top + margin_y, min(self.win_y, bottom - self._calc_expanded_height() - margin_y))
        self._update_window_size()
        self.schedule_save()

    def _bind_dock_events(self):
        self.root.bind("<Leave>", self._on_root_leave)
        self.root.bind("<Enter>", self._on_root_enter)

    def _on_root_enter(self, _event=None):
        self._cancel_collapse_timer()

    def _on_root_leave(self, _event=None):
        if self.dock_edge and not self.pinned and not self.is_collapsed and not self._dragging:
            self._check_and_collapse()

    def _schedule_collapse_check(self):
        self._cancel_collapse_timer()
        if self.pinned:
            return
        self._collapse_after_id = self.root.after_idle(self._check_and_collapse)

    def _cancel_collapse_timer(self):
        if self._collapse_after_id is not None:
            self.root.after_cancel(self._collapse_after_id)
            self._collapse_after_id = None

    def _is_pointer_inside(self) -> bool:
        try:
            px, py = self.root.winfo_pointerxy()
            rx = self.root.winfo_rootx()
            ry = self.root.winfo_rooty()
            rw = self.root.winfo_width()
            rh = self.root.winfo_height()
            return rx <= px < rx + rw and ry <= py < ry + rh
        except Exception:
            return False

    def _check_and_collapse(self):
        self._cancel_collapse_timer()
        if self.pinned or not self.dock_edge or self.is_collapsed or self._dragging:
            return
        if not self._is_pointer_inside():
            self._collapse_to_line()

    def _collapse_to_line(self):
        if self.pinned or self.is_collapsed or not self.dock_edge:
            return
        if self._anim_after_id is not None:
            self.root.after_cancel(self._anim_after_id)
            self._anim_after_id = None
        self.is_collapsed = True
        self.root.focus_set()  # Release focus from text entries while hidden
        self.panel.pack_forget()
        self.dock_bar.configure(bg=self.colors["DOCK_LINE_IDLE"])
        self.dock_bar.pack(fill="both", expand=True)

        left, top, right, _ = self._work_area()
        h = self._calc_expanded_height()

        if self.dock_edge == "left":
            self._set_geometry(DOCK_THICKNESS, h, left, self.win_y)
        elif self.dock_edge == "right":
            self._set_geometry(DOCK_THICKNESS, h, right - DOCK_THICKNESS, self.win_y)
        elif self.dock_edge == "top":
            self._set_geometry(WINDOW_WIDTH, DOCK_THICKNESS, self.win_x, top)

    def _on_dock_bar_enter(self, _event=None):
        self.dock_bar.configure(bg=self.colors["DOCK_LINE_HOVER"])
        if self.is_collapsed:
            self._expand_panel()

    def _expand_panel(self, animate: bool = False):
        """Reveal the complete panel at once; retain the old argument for callers."""
        if not self.is_collapsed:
            return
        if self._anim_after_id is not None:
            self.root.after_cancel(self._anim_after_id)
            self._anim_after_id = None
        self.is_collapsed = False
        self._cancel_collapse_timer()
        # Request the final geometry directly, without intermediate widths/heights.
        self._update_window_size()
        self.dock_bar.pack_forget()
        self.panel.pack(fill="both", expand=True, padx=1, pady=1)
        self._schedule_note_resize()
        self.material.schedule()

    def _show_context_menu(self, event):
        self._cancel_collapse_timer()
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    # ── Persistence ───────────────────────────────────────────────────────────
    def schedule_save(self):
        if self._loading:
            return
        if self._save_after_id is not None:
            self.root.after_cancel(self._save_after_id)
        self._save_after_id = self.root.after(250, self.save_state)

    def _payload(self):
        return {
            "version": 2,
            "date": self._record_date,
            "refresh_policy": self._refresh_policy,
            "theme": self.theme,
            "title": self.title_var.get(),
            "title_mode": "date" if self._title_is_date else "custom",
            "note": self.note_text.get("1.0", "end-1c"),
            "dock_edge": self.dock_edge,
            "pinned": self.pinned,
            "win_x": self.win_x,
            "win_y": self.win_y,
            "items": [row.to_dict() for row in self.rows],
            "completed_archive": list(self.completed_archive),
            "earlier_items": list(self.earlier_items),
            "earlier_notes": list(self.earlier_notes),
        }

    def _ensure_current_day(self):
        moment = local_now()
        today = record_day(moment)
        if self._rolling_day or self._loading:
            return False
        if self._refresh_policy != REFRESH_POLICY and moment.hour < 7:
            return False
        if today == self._record_date and self._refresh_policy == REFRESH_POLICY:
            return False
        self._rolling_day = True
        try:
            state = self.store.prepare_state(self._payload(), today, reset_legacy=moment.hour >= 7)
            self._loading = True
            self._record_date = state["date"]
            self._refresh_policy = state.get("refresh_policy")
            self.earlier_items = state.get("earlier_items", [])
            self.earlier_notes = state.get("earlier_notes", [])
            self.completed_archive = state.get("completed_archive", [])
            self._title_is_date = state.get("title_mode") == "date"
            if self._title_is_date:
                self._set_date_title()
            else:
                self.title_var.set(state.get("title", ""))
            self.note_text.delete("1.0", "end")
            self.note_text.insert("1.0", state.get("note", ""))
            self.note_text.edit_modified(False)
            self.note_text.edit_reset()
            self._replace_rows(state.get("items", []))
            self._schedule_note_resize()
            self.store.save(self._payload())
            for panel in list(self._panels):
                panel.render()
            return True
        except (OSError, ValueError) as error:
            self.last_save_error = str(error)
            self.show_status("保存失败，点击重试")
            return False
        finally:
            self._rolling_day = False
            self._loading = False

    def save_state(self):
        if self._save_after_id is not None:
            self.root.after_cancel(self._save_after_id)
        self._save_after_id = None
        self._ensure_current_day()
        try:
            self.store.save(self._payload())
            self.last_save_error = None
            self._hide_status()
            return True
        except (OSError, ValueError) as error:
            self.last_save_error = str(error)
            self.show_status("保存失败，点击重试")
            return False

    def _load_state(self):
        data = self._initial_state
        screen_w = self.root.winfo_screenwidth()
        self.win_x = int(data.get("win_x", screen_w - WINDOW_WIDTH - 40))
        self.win_y = int(data.get("win_y", 120))
        self.dock_edge = data.get("dock_edge") if data.get("dock_edge") in ("left", "right", "top") else None
        self._record_date = data["date"]
        self._refresh_policy = data.get("refresh_policy")
        self.earlier_items = data.get("earlier_items", [])
        self.earlier_notes = data.get("earlier_notes", [])
        self.completed_archive = data.get("completed_archive", [])
        saved_title = str(data.get("title", ""))
        if data.get("title_mode") == "date" or (
            "title_mode" not in data and saved_title in ("", "Nono元气满满的一天")
        ):
            self._set_date_title()
        else:
            self.title_var.set(saved_title)
        self.note_text.insert("1.0", str(data.get("note", "")))
        self.note_text.edit_modified(False)
        self.note_text.edit_reset()
        self._replace_rows(data.get("items", []))
        if self.dock_edge:
            self._schedule_collapse_check()

    def _replace_rows(self, items):
        for row in self.rows:
            row.destroy()
        self.rows = []
        items = list(items)
        if not any(item.get("text", "").strip() or item.get("checked") for item in items):
            items = []
        while len(items) < DEFAULT_ROW_COUNT:
            items.append({"text": "", "checked": False})
        for item in items:
            self.rows.append(TodoRow(self.list_frame, self, text=str(item.get("text", "")),
                                    checked=bool(item.get("checked", False)), item_id=item.get("id")))
        self._repack_rows()
        self._update_window_size()

    def quit_app(self):
        if not self.save_state():
            messagebox.showerror("尚未保存", "本地保存失败，请检查文件夹后重试。\n\n" + self.last_save_error, parent=self.root)
            return
        self.material.clear()
        for timer in (self._collapse_after_id, self._anim_after_id, self._note_resize_id, self._date_after_id, self._status_after_id):
            if timer is not None:
                self.root.after_cancel(timer)
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        app = MujiTodoApp(root)
    except (OSError, ValueError) as error:
        messagebox.showerror("无法读取 TodoList", "本地数据未被覆盖。\n\n" + str(error), parent=root)
        root.destroy()
        return
    root.protocol("WM_DELETE_WINDOW", app.quit_app)
    root.mainloop()


if __name__ == "__main__":
    main()
