from __future__ import annotations

import ctypes
from ctypes import wintypes


MONITOR_DEFAULTTONEAREST = 2


class Point(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class Rect(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", Rect),
        ("work", Rect),
        ("flags", wintypes.DWORD),
    ]


user32 = ctypes.windll.user32
user32.GetCursorPos.argtypes = [ctypes.POINTER(Point)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.MonitorFromPoint.argtypes = [Point, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
user32.GetMonitorInfoW.restype = wintypes.BOOL


def enable_per_monitor_dpi_awareness() -> None:
    try:
        setter = user32.SetProcessDpiAwarenessContext
        setter.argtypes = [ctypes.c_void_p]
        setter.restype = wintypes.BOOL
        if setter(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass

    try:
        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def cursor_position(fallback: tuple[int, int]) -> tuple[int, int]:
    point = Point()
    if user32.GetCursorPos(ctypes.byref(point)):
        return int(point.x), int(point.y)
    return fallback


def monitor_work_area(position: tuple[int, int]) -> tuple[int, int, int, int]:
    point = Point(position[0], position[1])
    monitor = user32.MonitorFromPoint(point, MONITOR_DEFAULTTONEAREST)
    info = MonitorInfo()
    info.size = ctypes.sizeof(MonitorInfo)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return info.work.left, info.work.top, info.work.right, info.work.bottom
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
