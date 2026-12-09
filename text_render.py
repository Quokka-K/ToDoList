"""One outlined text renderer for idle, editing and IME composition states."""
import tkinter as tk

from ime_input import CompositionObserver
from speech import outlined_text


class LiveOutlinedText:
    def __init__(self, entry, canvas, variable, font, enabled, colors, after_render=None):
        self.entry, self.canvas, self.variable, self.font = entry, canvas, variable, font
        self.enabled, self.colors = enabled, colors
        self.after_render = after_render
        self._alive = True
        self._render_id = self._blink_id = self._ime_id = None
        self._caret_visible = True
        self._composition = ""
        self._composition_cursor = 0
        self._composing = False
        self._utf16 = int(entry.tk.call("string", "length", "\U0001f600")) == 2
        self.ime = CompositionObserver(entry)
        entry.configure(xscrollcommand=self.schedule)
        entry.bind("<KeyRelease>", self._key_released, add="+")
        entry.bind("<FocusIn>", self._focus_in, add="+")
        entry.bind("<FocusOut>", self._focus_out, add="+")
        entry.bind("<<TraverseIn>>", self._traverse_in, add="+")
        entry.bind("<BackSpace>", self._backspace, add="+")
        entry.bind("<Destroy>", self._destroy, add="+")
        variable.trace_add("write", self.schedule)
        self.bind_surface(canvas)

    def bind_surface(self, surface):
        """Every part of the visible editor shares the same pointer handling."""
        surface.bind("<Button-1>", self._click)
        surface.bind("<B1-Motion>", self._drag)
        surface.bind("<ButtonRelease-1>", self.schedule)
        surface.bind("<Double-Button-1>", self._word)
        surface.bind("<Triple-Button-1>", self._select_all)
        surface.configure(takefocus=False)
        surface.bind("<BackSpace>", self._surface_delete)
        surface.bind("<Delete>", self._surface_delete)

    def _traverse_in(self, _event=None):
        if self.enabled():
            # Tk's Entry class selects the entire field on keyboard traversal.
            # Keep the caret instead; deliberate drag/Ctrl+A selections remain.
            self.entry.selection_clear()
            self._caret_visible = True
            self.schedule()
            return "break"

    def has_preedit(self):
        return self.enabled() and bool(self.ime.read_composition()[0])

    def _surface_delete(self, event):
        if self.enabled():
            self.entry.focus_force()
            self.entry.event_generate("<KeyPress>", keysym=event.keysym, state=event.state)
            self.schedule()
            return "break"

    def _backspace(self, event):
        if not self.enabled() or event.state & 0x4:
            return
        if self.has_preedit():
            return "break"  # The system IME owns edits to unconfirmed text.
        selected = self._selection()
        if selected:
            self.entry.delete(*selected)
        else:
            end = self.entry.index("insert")
            text = self.variable.get()
            position = self._python_index(text, end)
            if position > 0:
                start = position-1
                if self._utf16:
                    start = len(text[:start].encode('utf-16-le', errors='surrogatepass'))//2
                self.entry.delete(start, end)
        self.entry.selection_clear()
        self._caret_visible = True
        self.schedule()
        return "break"

    def _python_index(self, text, index):
        if not self._utf16:
            return max(0, min(len(text), index))
        units = 0
        for offset, character in enumerate(text):
            units += 2 if ord(character) > 0xFFFF else 1
            if units > index:
                return offset
        return len(text)

    def schedule(self, *_args):
        if self._alive and self._render_id is None:
            self._render_id = self.entry.after_idle(self._flush)

    def _flush(self):
        self._render_id = None
        self.refresh()

    def _key_released(self, _event=None):
        self._caret_visible = True
        self.schedule()

    def _focus_in(self, _event=None):
        self._caret_visible = True
        if self.enabled():
            self.ime.sync_context(True)
        self.schedule()

    def _focus_out(self, _event=None):
        self._composition, self._composing = "", False
        self._stop_ime()
        self._stop_blink()
        self.schedule()

    def _stop_blink(self):
        if self._blink_id is not None:
            self.entry.after_cancel(self._blink_id)
            self._blink_id = None

    def _stop_ime(self):
        if self._ime_id is not None:
            self.entry.after_cancel(self._ime_id)
            self._ime_id = None
        if self.ime.active:
            self.ime.sync_context(False)

    def _poll_ime(self):
        if self._ime_id is not None:
            self.entry.after_cancel(self._ime_id)
        self._ime_id = None
        if not self._alive or not self.enabled() or self.entry.focus_get() is not self.entry:
            return
        text, cursor = self.ime.read_composition()
        if (text, cursor, bool(text)) != (self._composition, self._composition_cursor, self._composing):
            self._preedit(text, cursor, bool(text))
        self._ime_id = self.entry.after(12, self._poll_ime)

    def _blink(self):
        self._blink_id = None
        self._caret_visible = not self._caret_visible
        self.refresh()

    def _preedit(self, text, cursor, active):
        self._composition, self._composition_cursor, self._composing = text, cursor, active
        self._caret_visible = True
        self.schedule()

    def _selection(self):
        if self.entry.selection_present():
            return self.entry.index("sel.first"), self.entry.index("sel.last")
        return None

    def refresh(self):
        if not self._alive:
            return
        if not self.enabled() or self.entry.winfo_manager() != "place":
            self.canvas.place_forget()
            self._stop_blink()
            self._stop_ime()
            return
        info = self.entry.place_info()
        width, height = int(info["width"]), int(info["height"])
        background, foreground, outline, selection = self.colors()
        self.canvas.configure(bg=background)
        self.canvas.place(x=int(info["x"]), y=int(info["y"]), width=width, height=height)
        self.canvas.delete("all")
        focused = self.entry.focus_get() is self.entry
        original = self.variable.get()
        caret = self._python_index(original, self.entry.index("insert"))
        first = self._python_index(original, self.entry.index("@0"))
        selected = self._selection()
        composition_span = None
        display = original
        if self._composing and focused:
            start, end = (selected if selected else (self.entry.index("insert"), self.entry.index("insert")))
            start, end = self._python_index(original, start), self._python_index(original, end)
            display = original[:start] + self._composition + original[end:]
            caret = start + self._python_index(self._composition, self._composition_cursor)
            composition_span = (start, start+len(self._composition))
            first = min(first, start)
            while first < caret and self.font.measure(display[first:caret]) > width-4:
                first += 1
            selected = None
        visible = display[first:]
        origin = 1
        if self.entry.cget("justify") == "center" and first == 0:
            origin = max(1, (width-self.font.measure(display))//2)
        if focused and selected:
            start, end = (self._python_index(original, value) for value in selected)
            x1 = origin + self.font.measure(display[first:max(first, start)])
            x2 = origin + self.font.measure(display[first:max(first, end)])
            self.canvas.create_rectangle(x1, 1, x2, height-1, fill=selection, outline="", tags="text_selection")
        outlined_text(self.canvas, origin, height//2, visible, self.font, foreground,
                      outline=outline, tags="outlined_entry_text", anchor="w")
        if composition_span:
            start, end = composition_span
            x1 = origin + self.font.measure(display[first:max(first, start)])
            x2 = origin + self.font.measure(display[first:max(first, end)])
            self.canvas.create_line(x1, height-2, x2, height-2, fill=outline, width=1, tags="ime_preedit")
        if focused:
            caret_x = min(width-2, origin + self.font.measure(display[first:max(first, caret)]))
            self.ime.position(caret_x, height)
            if not self.ime.active:
                self.ime.sync_context(True)
            if self._ime_id is None:
                self._ime_id = self.entry.after(12, self._poll_ime)
            if self._caret_visible:
                x = caret_x
                self.canvas.create_line(x, 2, x, height-2, fill=outline, width=1, tags="text_caret")
            if self._blink_id is None:
                self._blink_id = self.entry.after(500, self._blink)
        else:
            self._stop_blink()
            self._stop_ime()
        # The same surface stays above the native editing backend in ALL
        # states. Focus changes only selection/caret, never the text style.
        tk.Misc.lift(self.canvas)
        if self.after_render is not None:
            self.after_render()

    def _pointer_x(self, event):
        return event.x + event.widget.winfo_rootx() - self.canvas.winfo_rootx()

    def _position(self, event):
        # Entry.index('@x') identifies the character under x, not the closest
        # insertion gap. Our own painted text also has a different inset.
        # Hit-test the displayed glyph midpoints, then return a native Tk index.
        text = self.variable.get()
        first = self._python_index(text, self.entry.index('@0'))
        origin = 1
        if self.entry.cget('justify') == 'center' and first == 0:
            origin = max(1, (self.canvas.winfo_width()-self.font.measure(text))//2)
        x = self._pointer_x(event) - origin
        position = len(text)
        left = 0
        for offset in range(first, len(text)):
            right = self.font.measure(text[first:offset+1])
            if x < (left+right)/2:
                position = offset
                break
            left = right
        if self._utf16:
            return len(text[:position].encode('utf-16-le', errors='surrogatepass'))//2
        return position

    def _click(self, event):
        if self._composing:
            self.ime.complete()
            self._preedit("", 0, False)
            self.entry.after_idle(lambda: self._click(event) if self._alive else None)
            return "break"
        # A borderless window can retain a logical caret after another window
        # owns keyboard focus. A deliberate click must acquire native focus too.
        self.entry.focus_force()
        index = self._position(event)
        if event.state & 1:
            if not self.entry.selection_present():
                self.entry.selection_from(self.entry.index("insert"))
            self.entry.selection_to(index)
        else:
            self.entry.selection_clear()
            self.entry.selection_from(index)
        self.entry.icursor(index)
        self._caret_visible = True
        self.schedule()
        return "break"

    def _drag(self, event):
        x = self._pointer_x(event)
        if x < 0:
            self.entry.xview_scroll(-1, "units")
        elif x > self.canvas.winfo_width():
            self.entry.xview_scroll(1, "units")
        index = self._position(event)
        self.entry.selection_to(index)
        self.entry.icursor(index)
        self._caret_visible = True
        self.schedule()
        return "break"

    def _word(self, event):
        self.entry.focus_force()
        index = self._position(event)
        text = self.variable.get()
        start = int(self.entry.tk.call("string", "wordstart", text, index))
        end = int(self.entry.tk.call("string", "wordend", text, index))
        self.entry.selection_range(start, end)
        self.entry.icursor(end)
        self.schedule()
        return "break"

    def _select_all(self, _event=None):
        self.entry.focus_force()
        self.entry.selection_range(0, "end")
        self.entry.icursor("end")
        self.schedule()
        return "break"

    def _destroy(self, event):
        if event.widget is not self.entry:
            return
        self._alive = False
        for identifier in (self._render_id, self._blink_id, self._ime_id):
            if identifier is not None:
                self.entry.after_cancel(identifier)
        self.ime.close()
