"""화면조작 비교 시험(12차, 2026-12-17) 공용 도우미 — Win32 창 목록·유휴·닫기.

- 승격(RunAs) 파이썬에서만 UIA 창 목록이 보이므로, 이 모듈은 Win32(EnumWindows)만 쓴다.
- 지시문: 창·프로세스는 자기 PID만 닫는다. 최소 크기 미만(0x0) 창은 거른다.
"""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
kernel32 = ctypes.windll.kernel32

WM_CLOSE = 0x0010
DWMWA_CLOAKED = 14


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def set_dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def idle_seconds() -> float:
    """GetLastInputInfo 기준 마지막 입력 후 지난 초."""
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return 99999.0
    return max(0.0, (kernel32.GetTickCount() - li.dwTime) / 1000.0)


def foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


def is_window(hwnd: int) -> bool:
    return bool(user32.IsWindow(wintypes.HWND(hwnd)))


def enum_windows(visible_only: bool = True, min_w: int = 0, min_h: int = 0):
    """보이는 최상위 창 목록 [{hwnd,title,cls,pid,rect}]."""
    res = []

    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _l):  # noqa: ANN001
        try:
            if visible_only and not user32.IsWindowVisible(h):
                return True
            cloaked = wintypes.DWORD(0)
            try:
                dwmapi.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            except Exception:  # noqa: BLE001
                pass
            if cloaked.value:
                return True
            r = wintypes.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            w, hh = r.right - r.left, r.bottom - r.top
            if (min_w and w < min_w) or (min_h and hh < min_h):
                return True
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, buf, 512)
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, cls, 256)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            res.append({"hwnd": int(h), "title": buf.value, "cls": cls.value, "pid": int(pid.value),
                        "rect": [int(r.left), int(r.top), int(r.right), int(r.bottom)]})
        except Exception:  # noqa: BLE001
            pass
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return res


def proc_path(pid: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        sz = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def post_close(hwnd: int) -> None:
    try:
        user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
    except Exception:  # noqa: BLE001
        pass


def taskkill(pid: int) -> int:
    import subprocess
    r = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    return r.returncode


def pid_alive(pid: int) -> bool:
    return bool(kernel32.OpenProcess(0x1000, False, pid))
