#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""화면조작 비서 — 윈도우 11 로컬 화면을 보고 마우스·키보드로 목표를 수행한다.

사용법:
    python 화면조작.py "메모장 열고 안녕하세요 입력"

출력 규칙(자비스 연동) — 표준출력 한 줄 JSON:
    {"단계":3,"하는일":"메모장 클릭","상태":"진행"}
    {"확인필요":"파일 3개를 휴지통으로 보낼까요?"}   (표준입력 y/n 대기)
    {"완료":true,"결과":"..."}  또는  {"완료":false,"이유":"..."}

안전:
  · 로컬 전용(서버·포트 없음)  · Esc 2초 → 즉시 중단
  · 삭제/제거/결제/전송/설정 변경 전 확인  · 삭제는 휴지통만
  · 비밀번호·카드번호 칸에는 입력하지 않음
"""
from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# 2026-11-16: 자비스 접속 앱이 고친 실행기를 같이 묶어 띄울 때 설정(두뇌 주소)·기록은 설치된 곳 것을 씀(BISEO_CONFIG)
CONFIG_PATH = Path(os.environ.get("BISEO_CONFIG") or (HERE / "config.json"))


# ────────────────────────────── 설정 ──────────────────────────────
def load_config() -> dict:
    cfg = {
        "base_url": "http://localhost:8080/v1",
        "model": "qwen3.8-flash-next-iq3_s",
        "api_key": "local",
        "max_steps": 25,
        "step_timeout": 60,
        "screenshot_width": 1280,
        "screenshot_quality": 70,
        "ask_before_danger": True,
        "overlay": True,
        "log_dir": "logs",
    }
    try:
        if CONFIG_PATH.is_file():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception as e:                                    # noqa: BLE001
        print(f"[설정] config.json 읽기 실패: {e}", file=sys.stderr)
    return cfg


CFG = load_config()


# ────────────────────────────── 출력 ──────────────────────────────
_PRINT_LOCK = threading.Lock()


def emit(obj: dict) -> None:
    """표준출력에 한 줄 JSON (자비스가 읽는다)."""
    with _PRINT_LOCK:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def note(msg: str) -> None:
    """사람용 안내(표준에러) — JSON 스트림을 깨지 않는다."""
    sys.stderr.write(f"[비서] {msg}\n")
    sys.stderr.flush()


# ────────────────────────────── 로그 ──────────────────────────────
class Logger:
    def __init__(self) -> None:
        d = CONFIG_PATH.parent / str(CFG.get("log_dir") or "logs")
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / f"{datetime.now():%Y-%m-%d}.jsonl"

    def write(self, rec: dict) -> None:
        try:
            rec = dict(rec)
            rec.setdefault("시각", datetime.now().strftime("%H:%M:%S"))
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:                                     # noqa: BLE001
            pass


LOG = Logger()


# ────────────────────────────── 중단(Esc 2초) ──────────────────────────────
STOP = threading.Event()


def start_esc_watcher() -> None:
    """Esc 를 2초 이상 누르고 있으면 중단."""
    try:
        from pynput import keyboard
    except Exception as e:                                    # noqa: BLE001
        note(f"Esc 감시 비활성(pynput 없음): {e}")
        return
    state = {"down": 0.0}

    def on_press(key):
        try:
            if key == keyboard.Key.esc and not state["down"]:
                state["down"] = time.time()
        except Exception:                                     # noqa: BLE001
            pass

    def on_release(key):
        try:
            if key == keyboard.Key.esc and state["down"]:
                dur = time.time() - state["down"]
                state["down"] = 0.0
                if dur >= 2.0:
                    STOP.set()
                    note(f"Esc {dur:.1f}초 → 중단")
        except Exception:                                     # noqa: BLE001
            pass

    threading.Thread(target=lambda: keyboard.Listener(on_press=on_press, on_release=on_release).start(),
                     daemon=True).start()


# ────────────────────────────── 화면 테두리 + 단계 표시 ──────────────────────────────
class Overlay:
    """화면 테두리에 빛나는 표시 + 'AI 조작 중: (지금 단계)' 작은 창."""

    def __init__(self) -> None:
        self.root = None
        self.lbl = None
        self.ready = threading.Event()
        if not CFG.get("overlay", True):
            return
        threading.Thread(target=self._run, daemon=True).start()
        self.ready.wait(3.0)

    def _run(self) -> None:
        try:
            import tkinter as tk
        except Exception:                                     # noqa: BLE001
            return
        try:
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-alpha", 0.92)
            try:                                              # 클릭 통과(작업 방해 금지)
                root.attributes("-transparentcolor", "#010203")
            except Exception:                                 # noqa: BLE001
                pass
            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            root.geometry(f"{sw}x{sh}+0+0")
            cv = tk.Canvas(root, bg="#010203", highlightthickness=0)
            cv.pack(fill="both", expand=True)
            # 빛나는 테두리(3겹)
            for i, col in enumerate(("#22d3ee", "#0ea5e9", "#1e3a8a")):
                cv.create_rectangle(4 + i * 3, 4 + i * 3, sw - 4 - i * 3, sh - 4 - i * 3,
                                    outline=col, width=2)
            self.lbl = tk.Label(root, text="AI 조작 중", font=("맑은 고딕", 12, "bold"),
                                bg="#0f172a", fg="#67e8f9", padx=14, pady=6)
            self.lbl.place(x=sw // 2 - 170, y=sh - 74, width=340)
            # 1) 창이 포커스를 빼앗지 않게(NOACTIVATE) — 다른 앱 조작을 방해하면 안 된다
            try:
                hwnd = int(root.frame(), 16)
                u32 = ctypes.windll.user32
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE = 0x08000000
                WS_EX_TOOLWINDOW = 0x00000080
                ex = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            except Exception:                                 # noqa: BLE001
                pass
            self.root = root
            self.ready.set()
            root.mainloop()
        except Exception:                                     # noqa: BLE001
            self.ready.set()

    def step(self, n: int, what: str) -> None:
        if self.lbl is None:
            return
        try:
            self.root.after(0, lambda: self.lbl.config(text=f"AI 조작 중: {n}단계 · {what[:36]}"))
        except Exception:                                     # noqa: BLE001
            pass

    def close(self) -> None:
        try:
            if self.root is not None:
                self.root.after(0, self.root.destroy)
        except Exception:                                     # noqa: BLE001
            pass


# ────────────────────────────── UI Automation ──────────────────────────────

# 2026-11-16 고침(대표님 20:44 "사진 보면서 견적 확인 못 한다" — 출장 노트북 '매장 디자인' 폴더에서 사진을 못 엶):
#   ① 예전에는 맨 앞 창에서 부모를 12번 올라가 '데스크톱 1'(바탕화면 전체)부터 90개만 뽑아 작업 표시줄·펫 창·탐색기 왼쪽 칸에서
#     다 차 버림 → 사진 파일 항목이 목록에 안 나오고, 두뇌는 창 이름('매장 디자인 - 파일 탐색기')만 눌러 창 가운데를 3번 누르고 멈춤.
#     → 이제 '조작할 창 하나'(바탕화면 바로 아래 단계)만 뽑고, 목록 항목(파일 등)을 먼저 보여 줌. 화면 밖(최소화) 컨트롤은 뺌.
#   ② 창 제목을 click 하면 누르지 않고 '창 안 항목을 고르라'고 돌려줌. 더블클릭(double_click)·파일 열기(open)·창 바꾸기(focus) 행동 추가.
#   ③ 좌표 = 함께 보내는 화면 사진 기준(사진은 가로 1280 으로 줄임). 예전엔 컨트롤 목록은 실제 화면 좌표, 사진은 줄인 좌표라 click_xy 가 어긋났음.
OUR_TITLES = ("AI 조작 중", "캐릭터펫", "자비스 접속")
OUR_EXACT = ("자비스",)


def _is_ours(ctrl) -> bool:
    try:
        nm = (ctrl.Name or "").strip()
        cls = ""
        try:
            cls = ctrl.ClassName or ""
        except Exception:                                     # noqa: BLE001
            pass
        return nm.startswith("AI 조작 중") or cls in ("TkTopLevel", "TkChild")
    except Exception:                                         # noqa: BLE001
        return False


def _ours_title(title: str) -> bool:
    t = (title or "").strip()
    return t in OUR_EXACT or t.startswith(OUR_TITLES)


_LAST = {"ctrl": None}


def _virt():
    """가상 화면(모든 모니터) 왼쪽 위·크기 — 실제 화면 좌표(DPI 인식 2)."""
    try:
        m = ctypes.windll.user32.GetSystemMetrics
        x, y, w, h = m(76), m(77), m(78), m(79)
        if w > 0 and h > 0:
            return x, y, w, h
    except Exception:                                         # noqa: BLE001
        pass
    return 0, 0, 1920, 1080


def shot_scale() -> float:
    """화면 사진이 실제 화면보다 얼마나 작은지(가상 화면 가로 → screenshot_width)."""
    _x, _y, w, _h = _virt()
    wmax = int(CFG.get("screenshot_width") or 1280)
    return min(1.0, wmax / float(w)) if w > 0 else 1.0


def to_img(x: int, y: int) -> tuple:
    vx, vy, _w, _h = _virt()
    s = shot_scale()
    return int(round((x - vx) * s)), int(round((y - vy) * s))


def to_screen(x, y) -> tuple:
    vx, vy, _w, _h = _virt()
    s = shot_scale() or 1.0
    return int(round(float(x) / s + vx)), int(round(float(y) / s + vy))


def _top_of(ctrl):
    """컨트롤 → 그것이 든 맨 위 창(바탕화면 바로 아래). 바탕화면(루트)까지 올라가지 않는다."""
    top = ctrl
    for _ in range(30):
        try:
            p = top.GetParentControl()
        except Exception:                                     # noqa: BLE001
            p = None
        if p is None:
            return top  # top 이 루트(바탕화면)면 그대로 — 부르는 쪽이 걸러냄
        try:
            pp = p.GetParentControl()
        except Exception:                                     # noqa: BLE001
            pp = None
        if pp is None:
            return top  # p 가 루트 → top 이 맨 위 창
        top = p
    return top


def _title_of(h) -> str:
    u32 = ctypes.windll.user32
    try:
        n = u32.GetWindowTextLengthW(h)
        if n <= 0:
            return ""
        t = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, t, n + 1)
        return t.value.strip()
    except Exception:                                         # noqa: BLE001
        return ""


def _hwnd_ok(h) -> bool:
    """조작할 만한 보통 창인지 — 보임·최소화 아님·우리 테두리/도구 창 아님·작업 표시줄/바탕화면 아님·펫/자비스 창 아님."""
    u32 = ctypes.windll.user32
    try:
        if not h or not u32.IsWindowVisible(h) or u32.IsIconic(h):
            return False
        if u32.GetWindowLongW(h, -20) & (0x08000000 | 0x00000080):  # NOACTIVATE(우리 테두리)·TOOLWINDOW(작은 도구 창)
            return False
        buf = ctypes.create_unicode_buffer(260)
        u32.GetClassNameW(h, buf, 260)
        if buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "TkTopLevel"):
            return False
        title = _title_of(h)
        if not title or _ours_title(title) or title in ("Program Manager", "Windows 입력 환경", "Windows Input Experience"):
            return False
        cloaked = ctypes.c_int(0)
        try:
            ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED(숨은 앱·다른 가상 데스크톱)
        except Exception:                                     # noqa: BLE001
            pass
        return not cloaked.value
    except Exception:                                         # noqa: BLE001
        return False


def top_windows(limit: int = 12) -> list:
    """보이는 맨 위 창들(위에 있는 것부터) [(hwnd, 제목)] — 우리 창·펫·작업 표시줄 제외."""
    u32 = ctypes.windll.user32
    out = []
    h = u32.GetTopWindow(0)
    for _ in range(600):
        if not h or len(out) >= limit:
            break
        if _hwnd_ok(h):
            out.append((h, _title_of(h)))
        h = u32.GetWindow(h, 2)  # GW_HWNDNEXT
    return out


def pick_window(auto):
    """지금 조작할 맨 위 창 하나(컨트롤). ① 맨 앞 창 ② 방금 조작한 창 ③ 위에서부터 첫 보통 창. 우리 창·펫·바탕화면 제외."""
    u32 = ctypes.windll.user32
    try:
        fg = u32.GetForegroundWindow()
        if fg and _hwnd_ok(fg):
            c = auto.ControlFromHandle(fg)
            if c is not None:
                return c
        keep = _LAST.get("ctrl")
        if keep is not None:
            try:
                top = _top_of(keep)
                h = top.NativeWindowHandle
                if h and _hwnd_ok(h):
                    return top
            except Exception:                                 # noqa: BLE001
                pass
            _LAST["ctrl"] = None
        for h, _t in top_windows(1):
            c = auto.ControlFromHandle(h)
            if c is not None:
                return c
    except Exception as e:                                    # noqa: BLE001
        note(f"대상 창 선택 실패: {e}")
    return None


def _target(auto):
    w = pick_window(auto)
    return _top_of(w) if w is not None else None


ITEM_TYPES = ("ListItemControl", "DataItemControl")
KEEP_TYPES = ("ButtonControl", "EditControl", "ComboBoxControl", "MenuItemControl", "TabItemControl", "ListItemControl",
              "DocumentControl", "TreeItemControl", "HyperlinkControl", "CheckBoxControl", "RadioButtonControl", "DataItemControl")


def _walk_window(top, max_nodes: int = 2500):
    """창 안 컨트롤을 (컨트롤, 종류, 이름, 사각형) 으로. 화면 밖·크기 0 은 빼고(자식은 봄)."""
    vx, vy, vw, vh = _virt()
    out, seen = [], [0]

    def walk(ctrl, depth=0):
        if seen[0] >= max_nodes or depth > 40:
            return
        try:
            children = ctrl.GetChildren()
        except Exception:                                     # noqa: BLE001
            children = []
        for ch in children:
            if seen[0] >= max_nodes:
                return
            seen[0] += 1
            try:
                t = ch.ControlTypeName
                nm = (ch.Name or "").strip()
                r = ch.BoundingRectangle
                w, h = max(0, r.right - r.left), max(0, r.bottom - r.top)
                cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                if w > 0 and h > 0 and vx <= cx < vx + vw and vy <= cy < vy + vh:
                    out.append((ch, t, nm, r))
                walk(ch, depth + 1)
            except Exception:                                 # noqa: BLE001
                continue

    walk(top)
    return out


def uia_dump(max_items: int = 150) -> str:
    """조작할 창 하나의 컨트롤(목록 항목 먼저)과 다른 창 제목 — 좌표는 화면 사진 기준."""
    try:
        import uiautomation as auto
    except Exception as e:                                    # noqa: BLE001
        return f"(UIA 사용 불가: {e})"
    try:
        top = _target(auto)
        others = [t for _h, t in top_windows(10)]
        _vx, _vy, vw, vh = _virt()
        s = shot_scale()
        head = f"화면 사진 크기: 가로 {int(round(vw * s))} 세로 {int(round(vh * s))} (좌표는 모두 이 사진 기준)\n"
        if top is None:
            return head + "현재 창: (없음 — 열린 보통 창이 없습니다)\n다른 창: " + (", ".join(repr(x) for x in others) or "없음")
        win_name = (top.Name or "").strip()
        nodes = _walk_window(top)
        items, rest = [], []
        for ch, t, nm, r in nodes:
            if t in ITEM_TYPES and nm:
                items.append((ch, t, nm, r))
            elif nm or t in KEEP_TYPES:
                rest.append((ch, t, nm, r))

        def line(ch, t, nm, r):
            flag = ""
            try:
                if ch.IsPassword:
                    flag = " [비밀번호칸]"
            except Exception:                                 # noqa: BLE001
                pass
            x, y = to_img((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            return f"- {t.replace('Control', '')} 이름={nm!r} 중심=({x},{y}){flag}"

        n_items = min(len(items), max(40, max_items // 2))
        lines = [line(*x) for x in items[:n_items]]
        body = []
        if lines:
            body.append(f"목록 항목(파일 등 {len(items)}개" + (f", 앞 {n_items}개만" if len(items) > n_items else "") + "):")
            body += lines
        body.append("그 밖의 컨트롤:")
        body += [line(*x) for x in rest[:max(0, max_items - len(lines))]] or ["(없음)"]
        oth = [x for x in others if x != win_name]
        return (head + f"현재 창: {win_name!r}  (창 제목을 click 하지 말고 아래 항목을 고르세요)\n"
                + "\n".join(body) + "\n다른 창(focus 로 바꿀 수 있음): " + (", ".join(repr(x) for x in oth[:9]) or "없음"))
    except Exception as e:                                    # noqa: BLE001
        return f"(UIA 읽기 실패: {type(e).__name__}: {e})"


def focused_is_password() -> bool:
    try:
        import uiautomation as auto
        c = auto.GetFocusedControl()
        if c is None:
            return False
        try:
            if c.IsPassword:
                return True
        except Exception:                                     # noqa: BLE001
            pass
        nm = (c.Name or "").lower()
        return any(k in nm for k in ("password", "비밀번호", "암호", "pin", "카드", "card"))
    except Exception:                                         # noqa: BLE001
        return False


def window_title() -> str:
    try:
        import uiautomation as auto
        top = _target(auto)
        return (top.Name or "").strip() if top is not None else ""
    except Exception:                                         # noqa: BLE001
        return ""


def find_control(name: str, kind: str = ""):
    """조작할 창 안에서 이름이 같은 컨트롤(같은 것 없으면 이름이 들어 있는 것 하나). 창 자체는 돌려주지 않음."""
    try:
        import uiautomation as auto
    except Exception:                                         # noqa: BLE001
        return None
    try:
        top = _target(auto)
        if top is None:
            return None
        want = (name or "").strip().lower()
        if not want:
            return None
        exact, part = [], []
        for ch, t, nm, _r in _walk_window(top):
            low = nm.lower()
            if not low:
                continue
            kt = t.replace("Control", "")
            if kind and kind.lower() not in kt.lower():
                continue
            if low == want:
                exact.append((t in ITEM_TYPES, ch))
            elif len(want) >= 2 and want in low:
                part.append((t in ITEM_TYPES, ch))
        for group in (exact, part):
            if group:
                group.sort(key=lambda x: not x[0])  # 목록 항목(파일) 먼저
                return group[0][1]
        return None
    except Exception:                                         # noqa: BLE001
        return None


# ────────────────────────────── 파일 열기·창 바꾸기 ──────────────────────────────
NO_OPEN_EXT = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi", ".msp", ".scr",
               ".lnk", ".url", ".reg", ".hta", ".cpl", ".pif", ".jar", ".appx", ".msix", ".py", ".pyw"}


def _shell_folder(hwnd):
    """파일 탐색기 창(hwnd)이 지금 보고 있는 폴더 경로(없으면 None)."""
    shells = []
    try:
        import comtypes.client
        shells.append(comtypes.client.CreateObject("Shell.Application", dynamic=True))
    except Exception:                                         # noqa: BLE001
        pass
    if not shells:
        try:
            import win32com.client
            shells.append(win32com.client.Dispatch("Shell.Application"))
        except Exception:                                     # noqa: BLE001
            return None
    title = _title_of(hwnd)
    for sh in shells:
        try:
            ws = sh.Windows()
            cands = []
            for i in range(int(ws.Count)):
                try:
                    w = ws.Item(i)
                    if w is None or int(w.HWND) != int(hwnd):
                        continue
                    pth = str(w.Document.Folder.Self.Path)
                    loc = str(w.LocationName or "")
                    cands.append((0 if loc and title.startswith(loc) else 1, pth))
                except Exception:                             # noqa: BLE001
                    continue
            cands.sort()
            for _k, pth in cands:
                if pth and os.path.isdir(pth):
                    return pth
        except Exception:                                     # noqa: BLE001
            continue
    return None


def resolve_file(folder, name):
    """탐색기에 보이는 이름(확장자가 숨겨져 있을 수 있음) → 그 폴더 안 실제 파일(없으면 None). 하위 폴더·경로 문자는 안 받음."""
    name = (name or "").strip()
    if not folder or not name or any(c in name for c in '\\/:*?"<>|'):
        return None
    p = os.path.join(folder, name)
    if os.path.isfile(p):
        return p
    try:
        files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
    except OSError:
        return None
    low = name.lower()
    for f in sorted(files):
        if os.path.splitext(f)[0].lower() == low:
            return os.path.join(folder, f)
    return None


def _remember_foreground(auto) -> None:
    try:
        h = ctypes.windll.user32.GetForegroundWindow()
        if h and _hwnd_ok(h):
            _LAST["ctrl"] = auto.ControlFromHandle(h)
    except Exception:                                         # noqa: BLE001
        pass


def open_item(name: str):
    """파일 탐색기에 보이는 파일을 연결된 프로그램으로 연다(실행 파일·스크립트는 열지 않음). 경로를 못 찾으면 그 항목을 더블클릭."""
    try:
        import uiautomation as auto
    except Exception as e:                                    # noqa: BLE001
        return False, f"UIA 없음: {e}"
    if os.path.splitext((name or "").strip())[1].lower() in NO_OPEN_EXT:
        return False, f"{name!r} 은 프로그램·스크립트라 open 으로 열지 않음(대표님께 물어보세요)"
    top = _target(auto)
    if top is None:
        return False, "열 창이 없음"
    path = None
    try:
        h = top.NativeWindowHandle
        folder = _shell_folder(h) if h else None
        path = resolve_file(folder, name) if folder else None
    except Exception:                                         # noqa: BLE001
        path = None
    if path:
        if os.path.splitext(path)[1].lower() in NO_OPEN_EXT:
            return False, f"{os.path.basename(path)!r} 은 프로그램·스크립트라 open 으로 열지 않음(대표님께 물어보세요)"
        try:
            os.startfile(path)                                # noqa: S606 — 대표님이 보고 있는 폴더의 문서·사진만
            time.sleep(2.0)
            _remember_foreground(auto)
            return True, f"{os.path.basename(path)!r} 열기"
        except OSError as e:
            note(f"파일 열기 실패 → 더블클릭: {e}")
    ctrl = find_control(name)
    if ctrl is None:
        return False, f"{name!r} 항목을 찾지 못함(목록 항목 이름을 그대로 쓰세요)"
    try:
        ctrl.DoubleClick(simulateMove=False)
        time.sleep(1.5)
        _remember_foreground(auto)
        return True, f"{name!r} 더블클릭"
    except Exception as e:                                    # noqa: BLE001
        return False, f"{name!r} 더블클릭 실패: {e}"


def focus_window(name: str):
    """제목에 name 이 든 창을 맨 앞으로(최소화돼 있으면 되살림)."""
    try:
        import uiautomation as auto
    except Exception as e:                                    # noqa: BLE001
        return False, f"UIA 없음: {e}"
    want = (name or "").strip().lower()
    if not want:
        return False, "창 이름이 비어 있음"
    u32 = ctypes.windll.user32
    wins = top_windows(30)
    hit = [h for h, t in wins if t.lower() == want] or [h for h, t in wins if want in t.lower()]
    if not hit:
        h = u32.GetTopWindow(0)
        for _ in range(600):
            if not h:
                break
            if u32.IsIconic(h):
                t = _title_of(h)
                if t and want in t.lower() and not _ours_title(t):
                    hit = [h]
                    break
            h = u32.GetWindow(h, 2)
    if not hit:
        return False, f"{name!r} 창을 찾지 못함"
    h = hit[0]
    try:
        if u32.IsIconic(h):
            u32.ShowWindow(h, 9)  # SW_RESTORE
        c = auto.ControlFromHandle(h)
        try:
            c.SetActive()
        except Exception:                                     # noqa: BLE001
            u32.SetForegroundWindow(h)
        _LAST["ctrl"] = c
        time.sleep(0.5)
        return True, f"{(c.Name or name)!r} 창으로 바꿈"
    except Exception as e:                                    # noqa: BLE001
        return False, f"창 바꾸기 실패: {e}"


# ────────────────────────────── 화면 캡처 ──────────────────────────────
def screenshot_b64():
    """모든 모니터 화면 → 가로 screenshot_width 로 줄인 JPEG(좌표는 uia_dump·click_xy 와 같은 기준)."""
    try:
        from PIL import ImageGrab
        im = None
        for kw in ({"all_screens": True}, {}):
            try:
                im = ImageGrab.grab(**kw)
                if im is not None:
                    break
            except Exception:                                 # noqa: BLE001
                im = None
        if im is None:
            try:
                import pyautogui
                im = pyautogui.screenshot()
            except Exception as e2:                           # noqa: BLE001
                note(f"스크린샷 실패(모두): {e2}")
                return None
        s = shot_scale()
        if s < 1.0:
            im = im.resize((max(1, int(round(im.width * s))), max(1, int(round(im.height * s)))))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=int(CFG.get("screenshot_quality") or 70))
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as e:                                    # noqa: BLE001
        note(f"스크린샷 실패: {e}")
        return None


# ────────────────────────────── AI 호출 ──────────────────────────────
class Brain:
    def __init__(self) -> None:
        self.base = str(CFG["base_url"]).rstrip("/")
        self.model = str(CFG["model"])
        self.key = str(CFG.get("api_key") or "local")
        self.lock = threading.Lock()                          # 동시 요청 1개

    def ask(self, system: str, user_text: str, image_b64: str | None = None) -> str:
        import urllib.request
        content: list | str
        if image_b64:
            content = [{"type": "text", "text": user_text},
                       {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}]
        else:
            content = user_text
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": content}],
            "max_tokens": 400,
            "temperature": 0.2,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + "/chat/completions", data=data,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self.key}"})
        with self.lock:
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=float(CFG.get("step_timeout") or 60)) as r:
                obj = json.loads(r.read().decode("utf-8"))
            ms = int((time.time() - t0) * 1000)
        try:
            txt = obj["choices"][0]["message"].get("content") or ""
        except Exception:                                     # noqa: BLE001
            txt = ""
        LOG.write({"종류": "ai", "ms": ms, "응답": txt[:400]})
        return txt


# ────────────────────────────── 행동 실행 ──────────────────────────────
DANGER_WORDS = ("삭제", "제거", "결제", "송금", "보내기", "전송", "메일", "메시지", "설정", "초기화", "포맷", "제거")


def ask_confirm(question: str) -> bool:
    """표준출력 {"확인필요":...} → 표준입력 y/n."""
    emit({"확인필요": question})
    try:
        line = sys.stdin.readline()
    except Exception:                                         # noqa: BLE001
        return False
    ans = (line or "").strip().lower()
    LOG.write({"종류": "확인", "질문": question, "답": ans})
    return ans in ("y", "yes", "예", "ㅇ")


def _pyautogui():
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.05
    return pyautogui


def focus_editable() -> bool:
    """입력 가능한 컨트롤(Edit/Document)로 커서를 옮긴다. 이미 그 안이면 True."""
    try:
        import uiautomation as auto
    except Exception:                                         # noqa: BLE001
        return True
    try:
        c = auto.GetFocusedControl()
        if c is not None and any(k in c.ControlTypeName for k in ("Edit", "Document")):
            return True
    except Exception:                                         # noqa: BLE001
        pass
    try:
        top = _target(auto)
        if top is None:
            return False
        best, area = None, 0

        def walk(x):
            nonlocal best, area
            for ch in x.GetChildren():
                try:
                    if any(k in ch.ControlTypeName for k in ("Edit", "Document")):
                        r = ch.BoundingRectangle
                        a = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                        if a > area:
                            best, area = ch, a
                except Exception:                             # noqa: BLE001
                    pass
                walk(ch)

        walk(top)
        if best is not None:
            best.Click(simulateMove=False)
            time.sleep(0.2)
            return True
    except Exception as e:                                    # noqa: BLE001
        note(f"입력칸 포커스 실패: {e}")
    return False


def type_text(text: str) -> str:
    """한글 포함 텍스트 입력 — 클립보드 붙여넣기(가장 안정적)."""
    try:
        import pyperclip
        pyperclip.copy(text)
        g = _pyautogui()
        time.sleep(0.1)
        g.hotkey("ctrl", "v")
        time.sleep(0.2)
        return "붙여넣기로 입력"
    except Exception:                                         # noqa: BLE001
        g = _pyautogui()
        g.write(text, interval=0.03)
        return "타이핑으로 입력"


def run_action(act: dict) -> tuple[bool, str]:
    """행동 1개 실행 → (성공?, 설명)."""
    g = _pyautogui()
    kind = str(act.get("행동") or "").strip()

    if kind in ("run", "launch"):
        cmd = str(act.get("명령") or act.get("경로") or "").strip()
        if not cmd:
            return False, "실행 명령이 비어 있음"
        import subprocess
        subprocess.Popen(["cmd", "/c", "start", "", cmd])      # 로컬 실행만(셸 이름 허용)
        time.sleep(2.2)
        try:
            import uiautomation as auto
            h = ctypes.windll.user32.GetForegroundWindow()
            if h:
                _LAST["ctrl"] = auto.ControlFromHandle(h)
        except Exception:                                     # noqa: BLE001
            pass
        return True, f"{cmd} 실행"

    if kind in ("click", "double_click"):
        dbl = kind == "double_click"
        name = str(act.get("이름") or "").strip()
        wt = window_title()
        if name and wt and (name.lower() == wt.lower() or (len(name) >= 4 and name.lower() in wt.lower() and name.lower().endswith(("탐색기", "explorer")))):
            # 2026-11-16: 창 제목을 누르면 창 가운데만 눌려 진전이 없음(실사고) — 누르지 않고 고르라고 돌려줌
            return False, f"{name!r} 은 지금 창 제목이라 누르지 않음 — 창 안 '목록 항목'의 이름(파일 이름 등)으로 click/open 하세요"
        ctrl = find_control(name, str(act.get("종류") or "")) if name else None
        if ctrl is not None:
            try:
                (ctrl.DoubleClick if dbl else ctrl.Click)(simulateMove=False)
                _LAST["ctrl"] = ctrl
                time.sleep(1.2 if dbl else 0.4)
                if dbl:
                    try:
                        import uiautomation as auto
                        _remember_foreground(auto)
                    except Exception:                         # noqa: BLE001
                        pass
                return True, f"{name!r} {'더블클릭' if dbl else '클릭'}(UIA)"
            except Exception as e:                            # noqa: BLE001
                note(f"UIA 클릭 실패 → 좌표 클릭: {e}")
        # 좌표 폴백(화면 사진 기준 좌표 → 실제 화면 좌표)
        if act.get("x") is not None and act.get("y") is not None:
            sx, sy = to_screen(act["x"], act["y"])
            (g.doubleClick if dbl else g.click)(sx, sy)
            time.sleep(1.2 if dbl else 0.4)
            return True, f"좌표 {'더블클릭' if dbl else '클릭'}({act['x']},{act['y']})"
        return False, f"{name!r} 컨트롤을 찾지 못함(목록에 있는 이름 그대로 쓰거나 사진 좌표로 click_xy)"

    if kind in ("click_xy", "double_click_xy"):
        sx, sy = to_screen(act.get("x") or 0, act.get("y") or 0)
        (g.doubleClick if kind == "double_click_xy" else g.click)(sx, sy)
        time.sleep(1.2 if kind == "double_click_xy" else 0.4)
        return True, f"좌표 {'더블클릭' if kind == 'double_click_xy' else '클릭'}({act.get('x')},{act.get('y')})"

    if kind == "open":
        return open_item(str(act.get("이름") or act.get("파일") or ""))

    if kind == "focus":
        return focus_window(str(act.get("이름") or act.get("창") or ""))

    if kind == "type":
        text = str(act.get("텍스트") or "")
        if focused_is_password():
            return False, "현재 커서가 비밀번호/카드 입력칸 → 입력하지 않음"
        moved = focus_editable()
        if not moved:
            return False, "입력할 칸(Edit/Document)을 찾지 못함"
        how = type_text(text)
        return True, f"'{text[:20]}' {how}"

    if kind == "key":
        k = str(act.get("키") or "enter")
        g.press(k)
        time.sleep(0.3)
        return True, f"{k} 키"

    if kind == "hotkey":
        keys = act.get("키") or []
        if isinstance(keys, str):
            keys = [x.strip() for x in keys.replace("+", ",").split(",") if x.strip()]
        if not keys:
            return False, "키 조합이 비어 있음"
        g.hotkey(*keys)
        time.sleep(0.4)
        return True, f"{'+'.join(keys)}"

    if kind == "wait":
        time.sleep(min(10.0, float(act.get("초") or 1)))
        return True, "대기"

    if kind == "ask":
        q = str(act.get("질문") or "계속할까요?")
        ok = ask_confirm(q)
        return True, ("사용자 승인" if ok else "사용자 거부")

    if kind == "done":
        return True, str(act.get("요약") or "완료")

    return False, f"알 수 없는 행동: {kind!r}"


# ────────────────────────────── 프롬프트 ──────────────────────────────
SYSTEM = """너는 윈도우 11 화면을 직접 조작하는 비서다.
반드시 **JSON 한 개만** 출력한다(설명·코드블록 금지).

행동 목록(하나만):
{"행동":"run","명령":"notepad"}                     새 프로그램 실행(경로/이름)
{"행동":"click","이름":"저장","종류":"Button"}       UIA 컨트롤 이름으로 클릭
{"행동":"double_click","이름":"사진1.jpg"}          UIA 컨트롤 이름으로 더블클릭
{"행동":"open","이름":"사진1.jpg"}                  파일 탐색기에 보이는 파일을 연결된 프로그램으로 열기(사진·문서 열 때 이것)
{"행동":"focus","이름":"메모장"}                    다른 창을 맨 앞으로(목록의 '다른 창' 제목)
{"행동":"click_xy","x":120,"y":340}                좌표 클릭(컨트롤이 없을 때, 화면 사진 기준 좌표)
{"행동":"double_click_xy","x":120,"y":340}         좌표 더블클릭
{"행동":"type","텍스트":"안녕하세요"}               글자 입력(한글 가능)
{"행동":"key","키":"enter"}                        키 하나
{"행동":"hotkey","키":["ctrl","s"]}                키 조합
{"행동":"wait","초":1}                             잠깐 대기
{"행동":"done","요약":"한 일 요약"}                 목표 달성
{"행동":"ask","질문":"파일 3개를 휴지통으로 보낼까요?"}  사용자 확인

규칙:
- 삭제·제거·결제·메시지 전송·설정 변경 전에는 반드시 ask 로 먼저 물어본다.
- 비밀번호/카드 입력칸에는 절대 입력하지 않는다.
- type 은 입력칸을 자동으로 찾아 클릭하니, 목표 창이 앞에 있으면 바로 type 을 써도 된다.
- 한 번에 한 행동만. 화면을 바꾸는 행동 뒤에는 wait 를 섞어라.
- 이미 목표가 달성됐으면 done.
- 같은 행동을 반복하지 마라. 두 번 실패하면 다른 방법을 써라.
- 창 제목(예: '○○ - 파일 탐색기')을 click 하지 마라. 창 안의 '목록 항목' 이름을 써라.
- 파일·사진을 열 때는 open(이름=목록 항목 이름). 사진 뷰어에서 다음 사진은 key right.
- 좌표는 함께 보낸 화면 사진 기준이다(컨트롤 목록의 중심 좌표도 같은 기준).
"""


def build_user_prompt(goal: str, step: int, uia: str, last: str, hist: list | None = None) -> str:
    h = ""
    if hist:
        lines = " / ".join(f"{i + 1}) {x}" for i, x in enumerate(hist[-4:]))
        h = f"\n최근 한 일(반복 금지): {lines}\n"
    return f"""목표: {goal}
지금 {step}단계 (최대 {CFG['max_steps']}단계)
직전 결과: {last}{h}
{uia}

위 상태에서 다음에 할 **한 가지 행동**을 JSON 한 개로만 답하라.
직전에 한 행동을 그대로 반복하지 마라. 필요하면 좌표 클릭·키 입력 등 다른 방법을 써라."""


def parse_action(text: str) -> dict | None:
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    # 첫 { ... } 블록
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    raw = m.group()
    for cand in (raw, raw.replace("'", '"')):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except Exception:                                     # noqa: BLE001
            continue
    return None


# ────────────────────────────── 메인 ──────────────────────────────
def main() -> int:
    if len(sys.argv) < 2:
        note('사용법: python 화면조작.py "메모장 열고 안녕하세요 입력"')
        emit({"완료": False, "이유": "목표 문장이 없습니다"})
        return 2
    goal = " ".join(sys.argv[1:]).strip()
    note(f"목표: {goal}")

    # DPI 일관성(좌표 어긋남 방지)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:                                         # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:                                     # noqa: BLE001
            pass

    start_esc_watcher()
    overlay = Overlay()
    brain = Brain()
    LOG.write({"종류": "시작", "목표": goal})

    fails: dict[str, int] = {}
    history: list[str] = []
    last = "없음"
    try:
        for step in range(1, int(CFG["max_steps"]) + 1):
            if STOP.is_set():
                emit({"완료": False, "이유": "사용자가 Esc 로 중단했습니다"})
                return 3
            uia = uia_dump()
            LOG.write({"종류": "uia", "단계": step, "텍스트": uia[:1800]})
            img = screenshot_b64()
            txt = brain.ask(SYSTEM, build_user_prompt(goal, step, uia, last, history), img)
            act = parse_action(txt)
            if act is None:
                last = f"모델 응답을 해석 못함: {txt[:120]!r}"
                note(last)
                emit({"단계": step, "하는일": "응답 해석 실패", "상태": "진행"})
                continue

            what = act.get("행동") or "?"
            target = str(act.get("이름") or act.get("명령") or act.get("질문") or act.get("텍스트") or "")
            emit({"단계": step, "하는일": f"{what} {target}".strip(), "상태": "진행"})
            overlay.step(step, f"{what} {target}".strip())
            LOG.write({"종류": "행동", "단계": step, "내용": act})

            # 위험 행동 확인
            joined = f"{what} {target} {act.get('명령') or ''} {act.get('텍스트') or ''}"
            if CFG.get("ask_before_danger", True) and what not in ("ask", "done", "wait"):
                if any(wd in joined for wd in DANGER_WORDS):
                    if not ask_confirm(f"{joined.strip()} — 실행할까요?"):
                        last = "사용자가 거부함(다른 방법을 시도하라)"
                        emit({"단계": step, "하는일": "사용자 거부", "상태": "진행"})
                        continue

            ok, how = run_action(act)
            last = ("성공: " if ok else "실패: ") + how
            emit({"단계": step, "하는일": how[:60], "상태": "진행" if ok else "재시도"})
            LOG.write({"종류": "결과", "단계": step, "ok": ok, "설명": how})

            if what == "done":
                emit({"완료": True, "결과": how})
                return 0

            history.append(f"{what} {target} → {'성공' if ok else '실패'}")
            key = f"{what}:{target}"
            fails[key] = 0 if ok else fails.get(key, 0) + 1
            # 같은 행동 3회 연속(성공이어도) → 진전 없음으로 보고 중단
            if len(history) >= 3 and len({h.split(' →')[0] for h in history[-3:]}) == 1 and history[-1].split(' →')[0] != "done":
                emit({"완료": False, "이유": f"같은 행동 3회 반복({key}) — 진전이 없습니다"})
                return 1
            if fails[key] >= 3:
                emit({"완료": False, "이유": f"같은 행동({key})이 3번 실패 — 마지막 오류: {how}"})
                return 1
            time.sleep(0.5)
        emit({"완료": False, "이유": f"{CFG['max_steps']}단계 안에 목표를 달성하지 못했습니다"})
        return 1
    except KeyboardInterrupt:
        emit({"완료": False, "이유": "사용자가 중단했습니다(Ctrl+C)"})
        return 3
    except Exception as e:                                    # noqa: BLE001
        emit({"완료": False, "이유": f"{type(e).__name__}: {e}"})
        return 1
    finally:
        overlay.close()


if __name__ == "__main__":
    sys.exit(main())