"""화면조작 비교 시험(12차) 성공 판정 — 모델 말 대신 UIA 값·창 목록으로 따로 확인.

사용: python 비교_검증_1217.py <번호 1~10>
출력 마지막 줄: {"번호":N,"성공":bool,"근거":"...","상세":{...}}
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 비교_공용_1217 as C  # noqa: E402

C.set_dpi_aware()


def _auto():
    import uiautomation as auto
    return auto


def texts_of(hwnd: int, limit: int = 1200):
    """창 안의 Edit/Document 컨트롤 값을 읽는다."""
    auto = _auto()
    w = auto.ControlFromHandle(hwnd)
    got = []

    def walk(c, d=0):
        if d > 12:
            return
        try:
            chs = c.GetChildren()
        except Exception:  # noqa: BLE001
            return
        for ch in chs:
            try:
                ct = ch.ControlTypeName
                if "Edit" in ct or "Document" in ct:
                    v = None
                    try:
                        v = ch.GetValuePattern().Value
                    except Exception:  # noqa: BLE001
                        pass
                    if not v:
                        try:
                            v = ch.GetTextPattern().DocumentRange.GetText(limit)
                        except Exception:  # noqa: BLE001
                            pass
                    if v:
                        got.append(str(v))
                walk(ch, d + 1)
            except Exception:  # noqa: BLE001
                continue

    walk(w)
    return got


def names_of(hwnd: int, limit: int = 700, depth: int = 12):
    auto = _auto()
    w = auto.ControlFromHandle(hwnd)
    got = []

    def walk(c, d=0):
        if d > depth or len(got) >= limit:
            return
        try:
            nm = (c.Name or "").strip()
        except Exception:  # noqa: BLE001
            return
        if nm:
            got.append(nm)
        try:
            for ch in c.GetChildren():
                walk(ch, d + 1)
        except Exception:  # noqa: BLE001
            pass

    walk(w)
    return got


def _titles(wins):
    return [w["title"] for w in wins if w.get("title")]


# ── 목표별 판정 ────────────────────────────────────────────────
def notepad_text_win32(hwnd: int) -> str:
    """Win11 메모장 본문 — UIA 는 15초씩 걸려서 Win32 WM_GETTEXT(RichEditD2DPT) 로 읽는다."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    rows = []

    P = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _l):  # noqa: ANN001
        b = ctypes.create_unicode_buffer(200)
        u.GetClassNameW(h, b, 200)
        rows.append((int(h), b.value))
        return True

    u.EnumChildWindows(wintypes.HWND(hwnd), P(cb), 0)
    out = []
    for h, cls in rows:
        if cls not in ("RichEditD2DPT", "NotepadTextBox"):
            continue
        buf = ctypes.create_unicode_buffer(8192)
        try:
            u.SendMessageTimeoutW(wintypes.HWND(h), 0x000D, 8192, buf, 2, 800, None)  # WM_GETTEXT
        except Exception:  # noqa: BLE001
            continue
        if buf.value:
            out.append(buf.value)
    return "\n".join(out)


def v1(wins):  # 메모장 글쓰기
    cands = [w for w in wins if w["cls"] == "Notepad" or w["title"].endswith("메모장")]
    seen = []
    for w in cands:
        try:
            txt = notepad_text_win32(w["hwnd"])
        except Exception as e:  # noqa: BLE001
            txt = ""
            seen.append(f"{w['title']!r} 읽기오류 {e}")
            continue
        seen.append(f"{w['title']!r} 내용={txt[:120]!r}")
        if "안녕하세요" in txt and "반갑습니다" in txt:
            return True, f"메모장 창 {w['title']!r} 내용에 '안녕하세요'·'반갑습니다' 둘 다 있음", {"창": w["title"], "내용": txt[:200]}
    if not cands:
        return False, "메모장 창이 없음", {"창들": _titles(wins)[:20]}
    return False, "메모장 창은 있으나 '안녕하세요'+'반갑습니다'가 함께 있지 않음", {"본것": seen[:6]}


def v2(wins):  # 계산기 12×34
    cands = [w for w in wins if "계산기" in w["title"] or "Calculator" in w["title"]]
    for w in cands:
        try:
            nms = names_of(w["hwnd"], 800, 14)
        except Exception as e:  # noqa: BLE001
            continue
        hits = [n for n in nms if re.search(r"(?<!\d)408(?!\d)", n)]
        if hits:
            return True, f"계산기 표시에 408 이 보임: {hits[:3]}", {"창": w["title"], "408": hits[:3]}
    return False, ("계산기 창이 없음" if not cands else "계산기 창은 있으나 표시에 408 이 없음"), {"창들": [c["title"] for c in cands]}


def v3(wins):  # 엣지 네이버 오늘 날씨
    cands = [w for w in wins if w["cls"] == "Chrome_WidgetWin_1"]
    hits = [w["title"] for w in cands if ("날씨" in w["title"] or "weather" in w["title"].lower())]
    if hits:
        return True, f"브라우저 창 제목에 날씨 있음: {hits[:2]}", {"제목": hits[:2]}
    return False, "날씨 관련 브라우저 창 제목이 없음", {"브라우저창": [c["title"] for c in cands][:12]}


def v4(wins):  # 크롬 하이라이프PC 검색
    hits = [w["title"] for w in wins if "하이라이프" in w["title"]]
    if hits:
        return True, f"창 제목에 하이라이프 있음: {hits[:2]}", {"제목": hits[:2]}
    return False, "창 제목에 '하이라이프'가 없음", {"브라우저창": [w["title"] for w in wins if w["cls"] == "Chrome_WidgetWin_1"][:12]}


def v5(wins):  # 탐색기 C:\Users\pc\Desktop
    cands = [w for w in wins if w["cls"].startswith("CabinetWClass") or "파일 탐색기" in w["title"]]
    hits = [w["title"] for w in cands if ("바탕 화면" in w["title"] or "Desktop" in w["title"] or "데스크톱" in w["title"])]
    if hits:
        return True, f"탐색기 창 제목: {hits[:2]}", {"제목": hits[:2]}
    return False, ("탐색기 창이 없음" if not cands else "탐색기 창은 있으나 바탕 화면이 아님"), {"창들": [c["title"] for c in cands][:6]}


def v6(wins):  # 윈도우 설정 → 화면(밝기)
    cands = [w for w in wins if w["title"] == "설정" or w["title"] == "Settings"]
    for w in cands:
        try:
            nms = names_of(w["hwnd"], 500, 12)
        except Exception as e:  # noqa: BLE001
            continue
        hits = [n for n in nms if "밝기" in n]
        if hits:
            return True, f"설정 창에 '밝기' 항목 있음: {hits[:2]}", {"창": w["title"], "밝기": hits[:3]}
    return False, ("설정 창이 없음" if not cands else "설정 창은 있으나 '밝기' 항목이 안 보임"), {"창들": [c["title"] for c in cands]}


def v7(wins):  # PC ERP 열고 메뉴 이동
    hits = [w for w in wins if "PC ERP" in w["title"]]
    if hits:
        return True, f"PC ERP 창 있음: {hits[0]['title']!r} (cls {hits[0]['cls']})", {"창": hits[0]["title"], "pid": hits[0]["pid"]}
    return False, "PC ERP 창이 없음", {"창들": _titles(wins)[:20]}


def v8(wins):  # 그림판
    hits = [w for w in wins if w["cls"] == "MSPaintApp" or "그림판" in w["title"] or "Paint" in w["title"]]
    if hits:
        return True, f"그림판 창 있음: {hits[0]['title']!r}", {"창": hits[0]["title"]}
    return False, "그림판 창이 없음", {"창들": _titles(wins)[:20]}


def v9(wins):  # 작업관리자 (UIA 쓰지 않음 — Task Manager UIA 가 느려 멈춤)
    hits = [w for w in wins if w["cls"] == "TaskManagerWindow" or "작업 관리자" in w["title"]]
    if hits:
        return True, f"작업 관리자 창 있음: {hits[0]['title']!r} (cls {hits[0]['cls']})", {"창": hits[0]["title"], "pid": hits[0]["pid"]}
    return False, "작업 관리자 창이 없음", {"창들": _titles(wins)[:20]}


def v10(wins):  # 엑셀 A1에 12345
    cands = [w for w in wins if w["cls"] == "XLMAIN" or "Excel" in w["title"]]
    for w in cands:
        try:
            nms = names_of(w["hwnd"], 1500, 16)
        except Exception:  # noqa: BLE001
            nms = []
        hits = [n for n in nms if "12345" in n]
        if hits:
            return True, f"엑셀 창 {w['title']!r} 에 12345 값 있음", {"창": w["title"], "12345": hits[:3]}
        # 값 패턴(Value)으로도 확인
        try:
            tx = texts_of(w["hwnd"])
        except Exception:  # noqa: BLE001
            tx = []
        if any("12345" in t for t in tx):
            return True, f"엑셀 창 {w['title']!r} 입력값에 12345 있음", {"창": w["title"]}
    # 2차: 엔터 뒤 선택이 A2 로 넘어가면 수식 입력줄이 비어 안 보인다(실측) → 창을 앞으로(안 되면 클릭) → Ctrl+Home → 다시 읽는다
    for w in cands:
        try:
            import ctypes
            import pyautogui
            u32 = ctypes.windll.user32
            hwnd = w["hwnd"]
            u32.ShowWindow(hwnd, 9)
            u32.SetForegroundWindow(hwnd)
            time.sleep(0.4)
            if u32.GetForegroundWindow() != hwnd:
                r = w.get("rect") or [0, 0, 1200, 800]
                pyautogui.click((r[0] + r[2]) // 2, r[1] + int((r[3] - r[1]) * 0.55))
                time.sleep(0.5)
            pyautogui.hotkey("ctrl", "home")
            time.sleep(0.8)
            tx = texts_of(hwnd)
            if any("12345" in t for t in tx):
                return True, f"엑셀 창 {w['title']!r} — A1 로 옮겨 수식줄에서 12345 확인", {"창": w["title"], "값": [t[:80] for t in tx][:8]}
            nms = names_of(hwnd, 800, 12)
            if any("12345" in n for n in nms):
                return True, f"엑셀 창 {w['title']!r} — A1 로 옮긴 뒤 12345 확인", {"창": w["title"]}
        except Exception:  # noqa: BLE001
            continue
    return False, ("엑셀 창이 없음" if not cands else "엑셀 창은 있으나 12345 값이 안 보임"), {"창들": [c["title"] for c in cands][:4]}


FUNCS = {1: v1, 2: v2, 3: v3, 4: v4, 5: v5, 6: v6, 7: v7, 8: v8, 9: v9, 10: v10}


def main() -> int:
    num = int(sys.argv[1])
    wins = C.enum_windows(visible_only=True, min_w=2, min_h=2)
    # 14차: 러너가 넘긴 창(HIPC_검증_HWND·HIPC_검증_PID)만 판정한다 — 남의 창 제목으로 헛성공하지 않게.
    #   둘 다 없거나 걸러진 창이 없으면 예전처럼 전체 창으로 본다.
    try:
        hset = {int(x) for x in (os.environ.get("HIPC_검증_HWND") or "").split(",") if x.strip().lstrip("-").isdigit()}
        pset = {int(x) for x in (os.environ.get("HIPC_검증_PID") or "").split(",") if x.strip().lstrip("-").isdigit()}
        if hset or pset:
            only = [w for w in wins if (w.get("hwnd") in hset) or (w.get("pid") in pset)]
            if only:
                wins = only
    except Exception:  # noqa: BLE001
        pass
    try:
        ok, reason, detail = FUNCS[num](wins)
    except Exception as e:  # noqa: BLE001
        ok, reason, detail = False, f"검증 오류 {type(e).__name__}: {e}", {}
    print(json.dumps({"번호": num, "성공": bool(ok), "근거": reason, "상세": detail}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
