"""Read Windows IME composition from Tk's native toplevel input context."""
import ctypes
from ctypes import wintypes
import sys


class CandidateForm(ctypes.Structure):
    _fields_ = [("index", wintypes.DWORD), ("style", wintypes.DWORD),
                ("point", wintypes.POINT), ("area", wintypes.RECT)]


class CompositionObserver:
    COMPSTR, CURSORPOS = 0x8, 0x80

    def __init__(self, entry):
        self.attached = False
        self.active = False
        self.hwnd = None
        self.entry = entry
        self._candidate_position = None
        self._placed_position = None
        if sys.platform != "win32":
            return
        self.hwnd = entry.winfo_toplevel().winfo_id()
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetFocus.restype = wintypes.HWND
        self.user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.user.SendMessageW.restype = ctypes.c_ssize_t
        self.imm = ctypes.WinDLL("imm32", use_last_error=True)
        self.imm.ImmGetContext.argtypes = [wintypes.HWND]
        self.imm.ImmGetContext.restype = wintypes.HANDLE
        self.imm.ImmReleaseContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
        self.imm.ImmGetCompositionStringW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        self.imm.ImmGetCompositionStringW.restype = ctypes.c_long
        self.imm.ImmNotifyIME.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        self.imm.ImmSetCandidateWindow.argtypes = [wintypes.HANDLE, ctypes.POINTER(CandidateForm)]
        self.common = ctypes.WinDLL("comctl32", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                               wintypes.WPARAM, wintypes.LPARAM,
                                               ctypes.c_size_t, ctypes.c_size_t)
        self.common.SetWindowSubclass.argtypes = [wintypes.HWND, self.callback_type, ctypes.c_size_t, ctypes.c_size_t]
        self.common.SetWindowSubclass.restype = wintypes.BOOL
        self.common.RemoveWindowSubclass.argtypes = [wintypes.HWND, self.callback_type, ctypes.c_size_t]
        self.common.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.common.DefSubclassProc.restype = ctypes.c_ssize_t
        self._callback = self.callback_type(self._native_message)
        self.attached = bool(self.common.SetWindowSubclass(self.hwnd, self._callback, id(self), 0))

    def _native_message(self, hwnd, message, wparam, lparam, _identifier, _data):
        # NEVER call Tk (including focus_get/after) from this native callback:
        # reentering Tcl here corrupts _tkinter's saved thread state. Focus is
        # supplied by GUI-thread focus events, and preedit is read by its timer.
        if self.active:
            if message == 0x10D:
                self._placed_position = None
            if message == 0x281:  # WM_IME_SETCONTEXT
                lparam &= ~0x80000000
            elif message in (0x10D, 0x10E):  # start/end: app owns inline display
                return 0
            elif message == 0x10F and not lparam & 0x800:  # result goes to Tk
                return 0
        return self.common.DefSubclassProc(hwnd, message, wparam, lparam)

    def sync_context(self, custom):
        self.active = custom
        self._placed_position = None
        if self.attached and self.user.GetFocus() == self.hwnd:
            # Keep the candidate-list flags. Only the inline composition is
            # custom-painted; ordinary Text/Entry controls get default IME UI.
            flags = 0x4000000F if custom else 0xC000000F
            self.user.SendMessageW(self.hwnd, 0x281, 1, flags)
            if not custom:
                context = self.imm.ImmGetContext(self.hwnd)
                if context:
                    try:
                        self.imm.ImmSetCandidateWindow(context, ctypes.byref(CandidateForm()))
                    finally:
                        self.imm.ImmReleaseContext(self.hwnd, context)

    def position(self, x, y):
        root = self.entry.winfo_toplevel()
        self._candidate_position = (self.entry.winfo_rootx()-root.winfo_rootx()+x,
                                    self.entry.winfo_rooty()-root.winfo_rooty()+y)

    def _position_windows(self, context):
        # Candidate lists remain native, anchored at the custom visible caret.
        if self._candidate_position and self._candidate_position != self._placed_position:
            if self.imm.ImmSetCandidateWindow(context, ctypes.byref(
                    CandidateForm(0, 0x40, wintypes.POINT(*self._candidate_position), wintypes.RECT()))):
                self._placed_position = self._candidate_position

    def read_composition(self):
        if not self.attached:
            return "", 0
        context = self.imm.ImmGetContext(self.hwnd)
        if not context:
            return "", 0
        try:
            self._position_windows(context)
            size = self.imm.ImmGetCompositionStringW(context, self.COMPSTR, None, 0)
            if size <= 0:
                return "", 0
            buffer = ctypes.create_string_buffer(size+2)
            size = self.imm.ImmGetCompositionStringW(context, self.COMPSTR, buffer, size)
            text = buffer.raw[:max(0, size)].decode("utf-16-le", errors="replace")
            cursor = self.imm.ImmGetCompositionStringW(context, self.CURSORPOS, None, 0)
            return text, max(0, cursor)
        finally:
            self.imm.ImmReleaseContext(self.hwnd, context)

    def complete(self):
        if not self.attached:
            return
        context = self.imm.ImmGetContext(self.hwnd)
        if context:
            try:
                self.imm.ImmNotifyIME(context, 0x15, 1, 0)
            finally:
                self.imm.ImmReleaseContext(self.hwnd, context)

    def close(self):
        if self.active:
            self.sync_context(False)
        if self.attached:
            self.common.RemoveWindowSubclass(self.hwnd, self._callback, id(self))
        self.attached = False
