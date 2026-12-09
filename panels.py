"""Settings, calendar and history pages sharing the main application window."""

import calendar
from datetime import date
import tkinter as tk
from tkinter import font as tkfont

from storage import current_day, date_title, record_items, record_notes


class Panel:
    def __init__(self, app, title):
        self.app = app
        self.title = title
        self.window = app.root
        self.frame = tk.Frame(app.page_host, bg=app.colors["BG_PAPER"])

    @property
    def c(self):
        return self.app.colors

    def label(self, parent, text, size=11, **kwargs):
        foreground = kwargs.pop("fg", self.c["INK_PRIMARY"])
        return tk.Label(parent, text=text, font=(self.app.font_family, size),
                        bg=self.c["BG_PAPER"], fg=foreground, **kwargs)

    def button(self, parent, text, command, **kwargs):
        return tk.Button(parent, text=text, command=command,
                         bg=self.c["SURFACE"], fg=self.c["INK_PRIMARY"],
                         activebackground=self.c["SELECT_BG"], activeforeground=self.c["BTN_HOVER"],
                         font=(self.app.font_family, 11), relief="flat", bd=0,
                         cursor="hand2", padx=12, pady=8, **kwargs)

    def begin(self, heading_pady=(8, 20), show_heading=True):
        self.frame.configure(bg=self.c["BG_PAPER"])
        previous = getattr(self, "body", None)
        self.body = tk.Frame(self.frame, bg=self.c["BG_PAPER"])
        self.body.place(x=0, y=0, relwidth=1, relheight=1)
        if previous is not None and previous.winfo_exists():
            self.body.lower(previous)
        if show_heading:
            heading = self.label(self.body, self.title, 16, anchor="center")
            heading.pack(fill="x", padx=16, pady=heading_pady)
        self.app._sync_page_heading()
        self.app.material.schedule()

    def render(self):
        # Keep the current page visible while its replacement is laid out and
        # textured underneath. Commit only once the complete page is ready.
        previous = getattr(self, "body", None)
        self.render_content()
        self.window.update_idletasks()
        self.app.material.refresh()
        self.body.lift()
        if previous is not None and previous is not self.body and previous.winfo_exists():
            previous.destroy()

    def show(self):
        was_open = bool(self.app._panels)
        if self in self.app._panels:
            index = self.app._panels.index(self)
            for page in list(reversed(self.app._panels[index + 1:])):
                page.close()
        else:
            self.app._panels.append(self)
        self.app.page_host.place(x=0, y=self.app.header.winfo_reqheight(),
                                 relwidth=1, relheight=1, height=-self.app.header.winfo_reqheight())
        if not was_open:
            self.app.page_host.lower()
        self.frame.place(x=0, y=0, relwidth=1, relheight=1)
        for page in reversed(self.app._panels):
            if page is not self and page.frame.winfo_ismapped():
                self.frame.lower(page.frame)
                break
        self.render()
        self.frame.lift()
        for page in self.app._panels:
            if page is not self:
                page.frame.place_forget()
        self.app.page_host.lift()
        self.frame.focus_set()
        self.app._draw_settings_icon()
        return self

    def close(self):
        if self not in self.app._panels:
            return
        index = self.app._panels.index(self)
        for page in self.app._panels[index:]:
            page.frame.destroy()
        del self.app._panels[index:]
        if self.app._panels:
            self.app._panels[-1].frame.place(x=0, y=0, relwidth=1, relheight=1)
            self.app._panels[-1].frame.lift()
            self.app._panels[-1].frame.focus_set()
        else:
            self.app.page_host.place_forget()
            self.app.root.focus_set()
        self.app._draw_settings_icon()
        self.app._sync_page_heading()
        self.window.update_idletasks()
        self.app.material.refresh()
        self.app._schedule_collapse_check()


class SettingsPanel(Panel):
    def __init__(self, app):
        self.page = "main"
        super().__init__(app, "设置")

    def render_content(self):
        self.title = "设置" if self.page == "main" else "主题"
        self.begin()
        content = tk.Frame(self.body, bg=self.c["BG_PAPER"])
        content.pack(fill="x", padx=26, pady=(0, 18))
        self.menu_items = []
        if self.page == "main":
            self.menu_item(content, "theme", "主题", self.open_theme)
            self.menu_item(content, "calendar", "日历", self.open_calendar)
            self.menu_item(content, "save", "保存", self.save_now)
        else:
            for key, title in (("light", "浅色"), ("dark", "深色"), ("newjeans", "女警")):
                self.menu_item(content, key, title, lambda k=key: self.app.set_theme(k), self.app.theme == key)

    def menu_item(self, parent, icon, title, command, selected=False):
        row = tk.Frame(parent, bg=self.c["SURFACE"], cursor="hand2",
                       highlightthickness=1, highlightbackground=self.c["ACCENT"] if selected else self.c["SURFACE"])
        row.pack(fill="x", pady=6)
        graphic = tk.Canvas(row, width=28, height=28, bd=0, highlightthickness=0, bg=self.c["SURFACE"])
        graphic.pack(side="left", padx=(18, 14), pady=16)
        color = self.c["ACCENT"] if selected else self.c["INK_PRIMARY"]
        if icon in ("theme", "light"):
            graphic.create_oval(5, 5, 23, 23, outline=color, width=1.6)
            if icon == "theme":
                graphic.create_arc(5, 5, 23, 23, start=90, extent=180, fill=color, outline=color)
            else:
                for a, b, c, d in ((14, 0, 14, 3), (14, 25, 14, 28), (0, 14, 3, 14), (25, 14, 28, 14)):
                    graphic.create_line(a, b, c, d, fill=color, width=1.6)
        elif icon == "dark":
            graphic.create_oval(4, 3, 24, 24, fill=color, outline=color)
            graphic.create_oval(11, 0, 28, 18, fill=self.c["SURFACE"], outline=self.c["SURFACE"])
        elif icon == "newjeans":
            for x, iris in ((8, "#43A9DB"), (21, "#DF6CAE")):
                graphic.create_oval(x-6, 7, x+6, 22, fill="#FFFFFF", outline="#3D3046", width=1.2)
                graphic.create_oval(x-4, 8, x+5, 21, fill=iris, outline="")
                graphic.create_oval(x-2, 10, x+4, 20, fill="#16121D", outline="")
                graphic.create_oval(x-1, 11, x+1, 14, fill="#FFFFFF", outline="")
        elif icon == "calendar":
            graphic.create_rectangle(4, 6, 24, 24, outline=color, width=1.6)
            graphic.create_line(4, 12, 24, 12, fill=color, width=1.6)
            for x in (9, 19):
                graphic.create_line(x, 3, x, 9, fill=color, width=1.6)
            for x, y in ((9, 17), (18, 17), (9, 21), (18, 21)):
                graphic.create_rectangle(x, y, x + 1, y + 1, fill=color, outline=color)
        elif icon == "save":
            graphic.create_polygon(4, 4, 21, 4, 25, 8, 25, 25, 4, 25, outline=color, fill="", width=1.6)
            graphic.create_rectangle(9, 4, 19, 11, outline=color, width=1.6)
            graphic.create_rectangle(9, 17, 20, 25, outline=color, width=1.6)
        text = tk.Label(row, text=title, bg=self.c["SURFACE"], fg=color,
                        font=(self.app.font_family, 13), cursor="hand2")
        text.pack(side="left")

        def hover(active):
            background = self.c["SELECT_BG" if active else "SURFACE"]
            row.configure(bg=background)
            graphic.configure(bg=background)
            text.configure(bg=background)

        for widget in (row, graphic, text):
            widget.bind("<Button-1>", lambda _e: command())
            widget.bind("<Enter>", lambda _e: hover(True))
            widget.bind("<Leave>", lambda _e: hover(False))
        self.menu_items.append((title, graphic, text))

    def open_theme(self):
        self.page = "theme"
        self.render()

    def back(self):
        self.page = "main"
        self.render()

    def open_calendar(self):
        return self.app.open_calendar()

    def save_now(self):
        if self.app.save_state():
            self.app.show_status("已保存到本地", error=False)


class CalendarPanel(Panel):
    def __init__(self, app):
        today = date.fromisoformat(current_day())
        self.year, self.month = today.year, today.month
        self.day_cells = {}
        super().__init__(app, "日历")

    def render_content(self):
        self.begin(show_heading=False)
        self.year_label = self.label(self.body, f"{self.year}年", 13)
        self.year_label.pack(fill="x", padx=14, pady=(2, 2))
        controls = tk.Frame(self.body, bg=self.c["BG_PAPER"])
        controls.pack(fill="x", padx=14, pady=(0, 10))
        controls.columnconfigure(1, weight=1)
        self.prev_year_btn = self.button(controls, "‹", lambda: self.shift_year(-1))
        self.prev_year_btn.configure(pady=4, disabledforeground=self.c["INK_CHECKED"],
                                     state="disabled" if self.year == 1900 else "normal")
        self.prev_year_btn.grid(row=0, column=0, sticky="w")
        self.next_year_btn = self.button(controls, "›", lambda: self.shift_year(1))
        self.next_year_btn.configure(pady=4, disabledforeground=self.c["INK_CHECKED"],
                                     state="disabled" if self.year == 9999 else "normal")
        self.next_year_btn.grid(row=0, column=2, sticky="e")
        months = tk.Frame(controls, bg=self.c["BG_PAPER"])
        months.grid(row=0, column=1)
        self.prev_month_btn = self.button(months, "‹", lambda: self.shift_month(-1))
        self.prev_month_btn.configure(pady=4, disabledforeground=self.c["INK_CHECKED"],
                                      state="disabled" if (self.year, self.month) == (1900, 1) else "normal")
        self.prev_month_btn.pack(side="left")
        self.month_label = self.label(months, f"{self.month}月", 12, width=5)
        self.month_label.pack(side="left")
        self.next_month_btn = self.button(months, "›", lambda: self.shift_month(1))
        self.next_month_btn.configure(pady=4, disabledforeground=self.c["INK_CHECKED"],
                                      state="disabled" if (self.year, self.month) == (9999, 12) else "normal")
        self.next_month_btn.pack(side="left")
        grid = tk.Frame(self.body, bg=self.c["BG_PAPER"])
        grid.pack(fill="x", padx=14)
        self.day_cells = {}
        for column, text in enumerate("一二三四五六日"):
            grid.columnconfigure(column, weight=1, uniform="day")
            self.label(grid, text, 10, fg=self.c["INK_CHECKED"]).grid(row=0, column=column, pady=(0, 10))
        today = current_day()
        for row, week in enumerate(calendar.monthcalendar(self.year, self.month), 1):
            for column, day in enumerate(week):
                if not day:
                    continue
                key = date(self.year, self.month, day).isoformat()
                exists = self.app.store.has_day(key)
                cell = tk.Label(grid, text=f"{day}\n{'•' if exists else ' '}",
                                bg=self.c["SURFACE"] if key == today else self.c["BG_PAPER"],
                                fg=self.c["ACCENT"] if exists else self.c["INK_PRIMARY"],
                                font=(self.app.font_family, 11), cursor="hand2", pady=1)
                cell.grid(row=row, column=column, sticky="nsew", padx=2, pady=1)
                cell.bind("<Double-Button-1>", lambda _e, value=key: self.app.open_history(value))
                self.day_cells[key] = cell
        self.label(self.body, "双击日期查看待办  ·  圆点表示有记录", 9,
                   fg=self.c["INK_CHECKED"]).pack(pady=(14, 16))

    def set_month(self, year, month):
        try:
            year, month = int(year), int(month)
            if not 1900 <= year <= 9999 or not 1 <= month <= 12:
                raise ValueError
        except (ValueError, TypeError):
            return False
        if (year, month) != (self.year, self.month):
            self.year, self.month = year, month
            self.render()
        return True

    def shift_year(self, delta):
        self.set_month(self.year + delta, self.month)

    def shift_month(self, delta):
        index = self.year * 12 + self.month - 1 + delta
        year, month = index // 12, index % 12 + 1
        self.set_month(year, month)


class HistoryPanel(Panel):
    def __init__(self, app, day):
        self.day = day
        super().__init__(app, date_title(day))

    def render_content(self):
        self.begin()
        self.label(self.body, "当日记录 · 只读", 9, fg=self.c["INK_CHECKED"]).pack(anchor="w", padx=20, pady=(0, 14))
        height = max(5, min(19, (self.app.root.winfo_height() - 150) // 30))
        frame = tk.Frame(self.body, bg=self.c["BG_PAPER"])
        frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self.text = tk.Text(frame, wrap="word", width=1, height=height, bd=0,
                            highlightthickness=0, bg=self.c["BG_PAPER"], fg=self.c["INK_PRIMARY"],
                            selectbackground=self.c["SELECT_BG"], selectforeground=self.c["INK_PRIMARY"],
                            font=(self.app.font_family, 12), spacing3=10, cursor="arrow")
        scrollbar = tk.Scrollbar(frame, command=self.text.yview, width=10)
        scrollbar.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(side="left", fill="both", expand=True)
        self.strike_font = tkfont.Font(family=self.app.font_family, size=12, overstrike=1)
        self.text.tag_configure("done", foreground=self.c["INK_CHECKED"], font=self.strike_font)
        self.text.tag_configure("muted", foreground=self.c["INK_CHECKED"])
        try:
            record = self.app.store.read_day(self.day)
            if not record:
                self.text.insert("end", "这一天暂无记录。", "muted")
            elif "markdown" in record:
                self.text.insert("end", record["markdown"])
            else:
                title = record.get("title", "")
                if record.get("title_mode") == "custom" and title:
                    self.text.insert("end", title + "\n\n")
                items = record_items(record)
                if not items:
                    self.text.insert("end", "没有填写待办事项。\n", "muted")
                for item in items:
                    checked = item.get("checked")
                    self.text.insert("end", ("☑  " if checked else "☐  ") + item["text"] + "\n", "done" if checked else ())
                notes = record_notes(record)
                if notes:
                    self.text.insert("end", "\n随记\n", "muted")
                    self.text.insert("end", "\n\n".join(notes))
        except (OSError, ValueError) as error:
            self.text.insert("end", "暂时无法读取这一天的记录：\n" + str(error))
        self.text.configure(state="disabled")
