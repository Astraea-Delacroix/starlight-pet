"""Win32 window tracker for anchoring Starlight Pet to Antigravity without stealing focus."""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Iterable

IS_WIN32 = sys.platform == "win32"

IGNORED_OCCLUDER_PROCS = {
    "textinputhost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "lockapp.exe",
    "lxwp.exe",
    "jlwp.exe",
    "speedball.exe",
    "pythonw.exe",
}

DWMWA_EXTENDED_FRAME_BOUNDS = 9
GW_HWNDPREV = 3
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
MONITOR_DEFAULTTONEAREST = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


@dataclass(frozen=True)
class WindowBounds:
    hwnd: int
    # Physical pixel rectangle (DWM extended frame)
    phys_left: int
    phys_top: int
    phys_right: int
    phys_bottom: int
    # Monitor device name & scale ratio
    monitor_name: str
    dpi_scale: float

    @property
    def phys_width(self) -> int:
        return max(0, self.phys_right - self.phys_left)

    @property
    def phys_height(self) -> int:
        return max(0, self.phys_bottom - self.phys_top)


class Win32Tracker:
    """Finds Antigravity.exe window bounds, checks Z-order occlusion, sets no-activate style."""

    def __init__(self) -> None:
        self.available = IS_WIN32
        self._proc_name_cache: dict[int, tuple[float, str]] = {}
        self._cached_hwnd: int = 0
        self._cached_at: float = -1e9
        if not self.available:
            return

        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

        self.user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
        self.user32.IsWindow.argtypes = [wintypes.HWND]
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.IsIconic.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
        self.user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetWindow.restype = wintypes.HWND
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        self.user32.MonitorFromWindow.restype = wintypes.HANDLE
        self.user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFOEXW)]
        self.user32.GetMonitorInfoW.restype = wintypes.BOOL
        self.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]

        self._get_dpi_for_window = getattr(self.user32, "GetDpiForWindow", None)
        if self._get_dpi_for_window:
            self._get_dpi_for_window.argtypes = [wintypes.HWND]
            self._get_dpi_for_window.restype = wintypes.UINT

        self._get_ex_style = getattr(self.user32, "GetWindowLongPtrW", self.user32.GetWindowLongW)
        self._set_ex_style = getattr(self.user32, "SetWindowLongPtrW", self.user32.SetWindowLongW)
        self._get_ex_style.argtypes = [wintypes.HWND, ctypes.c_int]
        self._get_ex_style.restype = ctypes.c_ssize_t
        self._set_ex_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self._set_ex_style.restype = ctypes.c_ssize_t

        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.OpenProcess.restype = wintypes.HANDLE
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self.kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

        self.dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        self.dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    def _get_process_name(self, pid: int) -> str:
        now = time.monotonic()
        cached = self._proc_name_cache.get(pid)
        if cached and now - cached[0] < 12.0:
            return cached[1]
        name = ""
        hproc = self.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if hproc:
            try:
                buf_len = wintypes.DWORD(512)
                buf = ctypes.create_unicode_buffer(512)
                if self.kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(buf_len)):
                    full = buf.value
                    name = full.rsplit("\\", 1)[-1].lower()
            finally:
                self.kernel32.CloseHandle(hproc)
        self._proc_name_cache[pid] = (now, name)
        if len(self._proc_name_cache) > 256:
            cutoff = now - 30.0
            self._proc_name_cache = {k: v for k, v in self._proc_name_cache.items() if v[0] >= cutoff}
        return name

    def _read_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not self.user32.IsWindow(hwnd) or not self.user32.IsWindowVisible(hwnd) or self.user32.IsIconic(hwnd):
            return None
        r = RECT()
        hr = self.dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
        )
        if hr != 0:
            if not self.user32.GetWindowRect(hwnd, ctypes.byref(r)):
                return None
        if r.right <= r.left or r.bottom <= r.top:
            return None
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))

    def _read_monitor_info(self, hwnd: int) -> tuple[str, float]:
        hmon = self.user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        mon_name = ""
        if hmon and self.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            mon_name = str(mi.szDevice)
        dpi_scale = 1.0
        if self._get_dpi_for_window:
            dpi = self._get_dpi_for_window(hwnd)
            if dpi > 0:
                dpi_scale = dpi / 96.0
        return mon_name, dpi_scale

    def find_antigravity_window(self, ignore_hwnds: Iterable[int] = ()) -> WindowBounds | None:
        if not self.available:
            return None
        ignore_set = {int(h) for h in ignore_hwnds if h}
        now = time.monotonic()

        # Fast-path: reuse cached handle if still valid & visible
        if self._cached_hwnd and now - self._cached_at < 2.0:
            if self._cached_hwnd not in ignore_set:
                rect = self._read_rect(self._cached_hwnd)
                if rect and (rect[2] - rect[0]) >= 320 and (rect[3] - rect[1]) >= 220:
                    mon_name, scale = self._read_monitor_info(self._cached_hwnd)
                    return WindowBounds(self._cached_hwnd, *rect, mon_name, scale)

        self._cached_at = now
        candidates: list[tuple[int, int, tuple[int, int, int, int]]] = []
        fg_hwnd = int(self.user32.GetForegroundWindow() or 0)

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def enum_cb(hwnd, _lp):
            h = int(hwnd or 0)
            if not h or h in ignore_set:
                return True
            if not self.user32.IsWindowVisible(h) or self.user32.IsIconic(h):
                return True
            if self.user32.GetWindowTextLengthW(h) <= 0:
                return True
            pid = wintypes.DWORD(0)
            self.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == 0:
                return True
            if self._get_process_name(pid.value) != "antigravity.exe":
                return True
            rect = self._read_rect(h)
            if not rect:
                return True
            w = rect[2] - rect[0]
            ht = rect[3] - rect[1]
            if w < 360 or ht < 240:
                return True
            # Prefer foreground Antigravity window if multiple exist, else largest area
            score = (10_000_000 if h == fg_hwnd else 0) + w * ht
            candidates.append((score, h, rect))
            return True

        self.user32.EnumWindows(enum_cb, 0)
        if not candidates:
            self._cached_hwnd = 0
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        _, best_hwnd, best_rect = candidates[0]
        self._cached_hwnd = best_hwnd
        mon_name, scale = self._read_monitor_info(best_hwnd)
        return WindowBounds(best_hwnd, *best_rect, mon_name, scale)

    def is_point_occluded(self, target_hwnd: int, phys_x: int, phys_y: int, ignore_hwnd: int = 0) -> bool:
        """Walk GW_HWNDPREV above target_hwnd to check if a real opaque window covers (phys_x, phys_y)."""
        if not self.available or not target_hwnd:
            return False
        # Fast-pass: if Antigravity itself is the foreground window, never hide the pet
        if self.is_window_foreground(target_hwnd):
            return False
        cur = self.user32.GetWindow(target_hwnd, GW_HWNDPREV)
        steps = 0
        while cur and steps < 180:
            steps += 1
            h = int(cur)
            if h != ignore_hwnd and self.user32.IsWindowVisible(h) and not self.user32.IsIconic(h):
                ex = int(self._get_ex_style(h, GWL_EXSTYLE))
                if not (ex & WS_EX_TRANSPARENT) and not (ex & WS_EX_TOOLWINDOW):
                    pid = wintypes.DWORD(0)
                    self.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                    pname = self._get_process_name(pid.value) if pid.value else ""
                    if pname not in IGNORED_OCCLUDER_PROCS:
                        rect = self._read_rect(h)
                        if rect:
                            w = rect[2] - rect[0]
                            ht = rect[3] - rect[1]
                            if w > 200 and ht > 120:
                                if rect[0] <= phys_x <= rect[2] and rect[1] <= phys_y <= rect[3]:
                                    return True
            cur = self.user32.GetWindow(cur, GW_HWNDPREV)
        return False

    def is_window_foreground(self, hwnd: int) -> bool:
        if not self.available or not hwnd:
            return False
        return int(self.user32.GetForegroundWindow() or 0) == int(hwnd)

    def apply_no_activate(self, hwnd: int) -> None:
        if not self.available or not hwnd:
            return
        try:
            ex = int(self._get_ex_style(hwnd, GWL_EXSTYLE))
            self._set_ex_style(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def physical_to_logical(self, bounds: WindowBounds, screens: list) -> tuple[int, int, int, int]:
        """Convert physical DWM bounds to Qt logical screen coordinates using screen geometry + DPR."""
        matched_screen = None
        for scr in screens:
            s_name = scr.name()
            if bounds.monitor_name and s_name and (s_name.lower() == bounds.monitor_name.lower() or bounds.monitor_name.lower() in s_name.lower()):
                matched_screen = scr
                break
        if matched_screen is None and screens:
            matched_screen = screens[0]

        if matched_screen is None:
            s = bounds.dpi_scale or 1.0
            return (
                int(round(bounds.phys_left / s)),
                int(round(bounds.phys_top / s)),
                int(round(bounds.phys_width / s)),
                int(round(bounds.phys_height / s)),
            )

        # On Windows Qt6, screen.geometry() returns logical origin while GetMonitorInfoW returns physical origin.
        dpr = float(matched_screen.devicePixelRatio() or bounds.dpi_scale or 1.0)
        hmon = self.user32.MonitorFromWindow(bounds.hwnd, MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if hmon and self.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            mon_phys_x = int(mi.rcMonitor.left)
            mon_phys_y = int(mi.rcMonitor.top)
        else:
            mon_phys_x = 0
            mon_phys_y = 0

        geo = matched_screen.geometry()
        lx = int(round(geo.x() + (bounds.phys_left - mon_phys_x) / dpr))
        ly = int(round(geo.y() + (bounds.phys_top - mon_phys_y) / dpr))
        lw = int(round(bounds.phys_width / dpr))
        lh = int(round(bounds.phys_height / dpr))
        return (lx, ly, lw, lh)

    def logical_to_physical_point(self, bounds: WindowBounds, screens: list, lx: int, ly: int) -> tuple[int, int]:
        matched_screen = None
        for scr in screens:
            s_name = scr.name()
            if bounds.monitor_name and s_name and (s_name.lower() == bounds.monitor_name.lower() or bounds.monitor_name.lower() in s_name.lower()):
                matched_screen = scr
                break
        if matched_screen is None and screens:
            matched_screen = screens[0]
        if matched_screen is None:
            s = bounds.dpi_scale or 1.0
            return int(round(lx * s)), int(round(ly * s))

        dpr = float(matched_screen.devicePixelRatio() or bounds.dpi_scale or 1.0)
        hmon = self.user32.MonitorFromWindow(bounds.hwnd, MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        mon_phys_x = mon_phys_y = 0
        if hmon and self.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            mon_phys_x = int(mi.rcMonitor.left)
            mon_phys_y = int(mi.rcMonitor.top)
        geo = matched_screen.geometry()
        px = int(round(mon_phys_x + (lx - geo.x()) * dpr))
        py = int(round(mon_phys_y + (ly - geo.y()) * dpr))
        return px, py
