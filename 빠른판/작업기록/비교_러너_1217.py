"""화면조작 비교 시험 러너 (12차, 2026-12-17 · 14차 2026-12-18 안전장치 수정) — 승격(RunAs)·세션1에서 실행.

사용:
  python 비교_러너_1217.py --cases "원래:1:1,빠른:1:1" [--timeout 240] [--idle 60]
  python 비교_러너_1217.py --cases "원래:1:1,..." --dry   (엔진 안 돌리고 창 정리만)

케이스마다:
 1) 유휴 확인(대표님 입력 60초 없음 — 시험 중 내가 보낸 입력은 시험 입력으로 본다)
 2) 창 목록 스냅숏(전)  3) 엔진 실행·시간 측정  4) 출력의 마지막 {"완료":...} 확인
 5) UIA 검증(별도 프로세스, 60초 제한)  6) 화면 캡처(jpg)
 7) 새 창 닫기(자기 PID만)  8) 결과 JSON 저장

14차 수정(대표님 00:05 지적: 3·4번 전에 본진 크롬·엣지를 다 닫아 다른 작업이 멈췄다):
  · reset_for_goal(3,4) 의 "Chrome_WidgetWin_1 창 전부 닫기" 삭제 → 우리가 띄운 시험 브라우저 PID 만 닫는다.
  · 기본 크롬·엣지 Default\\Sessions 파일 삭제 삭제 → 시험 전용 프로필(--user-data-dir)만 쓴다.
  · 3·4번은 시험 프로필(시험결과\12차_비교\프로필\엣지_3|크롬_4)로 브라우저를 미리 띄우고,
    엔진이 run msedge|chrome 을 해도 같은 프로필을 쓰도록 PATH 앞에 shim\\msedge.cmd · shim\\chrome.cmd 를 끼운다.
  · 판정(비교_검증)은 이번 회차 새 창 + 시험 브라우저 PID 의 창만 본다(HIPC_검증_HWND·HIPC_검증_PID).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent                                   # 화면조작 비서
sys.path.insert(0, str(HERE))
import 비교_공용_1217 as C  # noqa: E402

PY = ROOT / ".venv" / "Scripts" / "python.exe"
ORIG = ROOT / "화면조작.py"
FAST = ROOT / "빠른판" / "화면조작_빠름.py"
OUTDIR = ROOT / "빠른판" / "시험결과" / "12차_비교"
CAP = OUTDIR / "capture"
VERIFY = HERE / "비교_검증_1217.py"
WS = Path(r"C:\hermes-bonjin\home\kanban\workspaces\t_8b41541f")
STATE = WS / "quiet_state.json"
MASTER = WS / "results.jsonl"

# 14차: 시험용 브라우저는 시험 전용 프로필(--user-data-dir)로만 띄운다 — 대표님 기본 프로필·세션 파일은 건드리지 않는다
BROWSERS = {
    "엣지": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "크롬": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
}
PROFILE_ROOT = OUTDIR / "프로필"
SHIM_DIR = OUTDIR / "shim"


def _tb_path() -> Path:
    return OUTDIR / "시험브라우저.json"


def load_tb() -> dict:
    try:
        d = json.loads(_tb_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_tb(d: dict) -> None:
    try:
        _tb_path().parent.mkdir(parents=True, exist_ok=True)
        _tb_path().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def browser_kind(num: int) -> str:
    return "엣지" if int(num) == 3 else "크롬"


def test_profile_dir(num: int) -> Path:
    return PROFILE_ROOT / ("엣지_3" if int(num) == 3 else "크롬_4")


def _live_browser_pids(pids) -> list:
    out = []
    for pid in pids or []:
        try:
            if not C.pid_alive(int(pid)):
                continue
            path = str(C.proc_path(int(pid)) or "").lower()
            if any(k in path for k in ("msedge", "chrome")):
                out.append(int(pid))
        except Exception:  # noqa: BLE001
            continue
    return out


def close_own_test_browsers(notes: dict | None = None, keep: int = 0) -> int:
    """14차: 우리가 띄운 시험용 브라우저(기록된 PID)만 닫는다 — 남의 창은 절대 건드리지 않는다."""
    tb = load_tb()
    pids = [int(p) for p in tb.get("pids", []) if int(p) != int(keep or 0)]
    alive = _live_browser_pids(pids)
    for pid in alive:
        for w in C.enum_windows(visible_only=True):
            if w["pid"] == pid:
                C.post_close(w["hwnd"])
    if alive:
        time.sleep(1.0)
    for pid in alive:
        if C.pid_alive(pid):
            C.taskkill(pid)
    if alive:
        time.sleep(0.5)
    tb["pids"] = [int(p) for p in tb.get("pids", []) if int(p) == int(keep or 0)]
    save_tb(tb)
    if notes is not None:
        notes["시험브라우저닫음"] = len(alive)
    return len(alive)


def launch_test_browser(num: int, notes: dict) -> int:
    """14차: 3·4번 과제 — 시험 전용 프로필(--user-data-dir)로 브라우저를 미리 띄운다 → PID."""
    kind = browser_kind(num)
    exe = BROWSERS.get(kind) or ""
    if not exe or not Path(exe).is_file():
        notes["시험브라우저오류"] = f"{kind} 실행파일 없음: {exe}"
        return 0
    prof = test_profile_dir(num)
    (prof / "Default").mkdir(parents=True, exist_ok=True)
    # 시험 프로필의 지난 세션만 지운다(대표님 기본 프로필 Sessions 는 안 건드림)
    sess = prof / "Default" / "Sessions"
    if sess.is_dir():
        n = 0
        for f in sess.glob("*"):
            try:
                f.unlink()
                n += 1
            except Exception:  # noqa: BLE001
                pass
        notes["시험프로필세션삭제"] = n
    args = [exe, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", "about:blank"]
    try:
        p = subprocess.Popen(args)
    except Exception as e:  # noqa: BLE001
        notes["시험브라우저오류"] = f"{type(e).__name__}: {e}"
        return 0
    pid = int(p.pid)
    tb = load_tb()
    tb["pids"] = [int(x) for x in list(tb.get("pids", []))] + [pid]
    save_tb(tb)
    t0 = time.time()
    while time.time() - t0 < 10:
        if any(w["pid"] == pid for w in C.enum_windows(visible_only=True, min_w=2, min_h=2)):
            break
        time.sleep(0.4)
    time.sleep(1.2)
    notes["시험브라우저"] = {"브라우저": kind, "pid": pid, "프로필": str(prof)}
    return pid


def make_browser_shim() -> Path:
    """14차: 엔진이 `run msedge|chrome` 를 해도 시험 프로필을 쓰도록 PATH 앞에 끼울 shim(.cmd)."""
    SHIM_DIR.mkdir(parents=True, exist_ok=True)
    for num, name in ((3, "msedge"), (4, "chrome")):
        exe = BROWSERS[browser_kind(num)]
        prof = test_profile_dir(num)
        prof.mkdir(parents=True, exist_ok=True)
        body = (f'@echo off\r\nstart "" "{exe}" --user-data-dir="{prof}" '
                f'--no-first-run --no-default-browser-check %*\r\n')
        (SHIM_DIR / f"{name}.cmd").write_text(body, encoding="utf-8")
    return SHIM_DIR

GOALS = {
    1: "메모장 열고 안녕하세요 반갑습니다 입력해줘",
    2: "계산기 열고 12 곱하기 34 계산해줘",
    3: "엣지 열고 네이버에서 오늘 날씨 검색해줘",
    4: "크롬 열고 하이라이프PC 검색해줘",
    5: "탐색기 열어서 C:\\Users\\pc\\Desktop 폴더 보여줘",
    6: "윈도우 설정에서 화면 밝기 보는 화면 열어줘",
    7: "PC ERP 프로그램을 열고 메뉴 하나 열어줘. 저장하거나 전송하지는 마. "
       "(프로그램 경로: C:\\Users\\pc\\AppData\\Local\\PC ERP\\partshouse-admin.exe)",
    8: "그림판 열고 간단히 선 그려줘",
    9: "작업관리자 열어줘",
    10: "엑셀 열고 새 파일 A1 칸에 12345 입력해줘. 저장은 하지 마",
}

# 대표님 앱으로 봐야 할(시험 중 앞으로 나와도 '방해' 아님) 기존 창 클래스
ALLOWED_PRE_CLASSES = {
    "Chrome_WidgetWin_1", "Notepad", "CabinetWClass", "ApplicationFrameWindow",
    "TaskManagerWindow", "MSPaintApp", "XLMAIN", "Tauri Window",
    "Shell_TrayWnd", "Progman", "WorkerW", "Windows.UI.Core.CoreWindow",
    "#32770", "TaskListThumbnailWnd", "Windows.UI.Composition.DesktopWindowContentBridge",
    "XamlExplorerHostIslandWindow", "ForegroundStaging", "MultitaskingViewFrame",
    "CASCADIA_HOSTING_WINDOW_CLASS",   # 허메스가 쓰는 터미널 창(우리 것)
}


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ── 유휴(대표님 입력 없음) 확인 ─────────────────────────────────
def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_state(st):
    try:
        STATE.write_text(json.dumps(st), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def wait_user_idle(target: float = 60.0, max_wait: float = 1200.0) -> float:
    """대표님 입력이 target 초 이상 없을 때까지 기다린다. 시험 중 내가 보낸 입력은 세지 않는다."""
    st = load_state()
    if "quiet_ref" not in st:
        st = {"quiet_ref": time.time() - C.idle_seconds(), "ours_until": 0.0}
    t_start = time.time()
    while True:
        now = time.time()
        idle = C.idle_seconds()
        last_input = now - idle
        if last_input <= float(st.get("ours_until", 0.0)) + 0.5:
            quiet_ref = float(st["quiet_ref"])
        else:
            quiet_ref = last_input
            st["quiet_ref"] = quiet_ref
        eff = now - quiet_ref
        if eff >= target:
            save_state(st)
            return eff
        if now - t_start > max_wait:
            save_state(st)
            return eff
        time.sleep(2.0)
        st_reload = load_state()
        if st_reload.get("quiet_ref") is not None and abs(st_reload.get("quiet_ref") - st["quiet_ref"]) > 1:
            st = st_reload


# ── 전경 감시(방해 감지) ──────────────────────────────────────
class FgMon(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.samples = []
        self.stop_evt = threading.Event()

    def run(self):
        while not self.stop_evt.is_set():
            try:
                h = C.foreground_hwnd()
                if h and (not self.samples or self.samples[-1] != h):
                    self.samples.append(h)
            except Exception:  # noqa: BLE001
                pass
            self.stop_evt.wait(0.35)


def disturbance(mon: FgMon, before_wins, new_wins, fg_start: int = 0):
    """시험 중 대표님 앱이 앞으로 나왔는지 — 기존 창 중 허용 밖 클래스가 전경에 뜬 경우.
    시험 시작 때 이미 전경이던 창(기준 상태)은 방해로 보지 않는다."""
    before_by_h = {w["hwnd"]: w for w in before_wins}
    new_h = {w["hwnd"] for w in new_wins}
    bad = []
    for h in mon.samples:
        if h == fg_start:
            continue
        w = before_by_h.get(h)
        if not w or h in new_h:
            continue
        cls = w.get("cls") or ""
        title = (w.get("title") or "").strip()
        if not title:
            continue
        if cls in ALLOWED_PRE_CLASSES or cls.startswith("WindowsForms10"):
            continue
        bad.append(f"{title[:40]} ({cls[:24]})")
    return bad


# ── 창 닫기 ───────────────────────────────────────────────────
def _click_discard_buttons(still):
    try:
        import uiautomation as auto
    except Exception:  # noqa: BLE001
        return False
    keys = ("저장 안 함", "저장안함", "아니요", "아니오", "아니오(N)", "저장 안함")
    for w in still:
        try:
            win = auto.ControlFromHandle(w["hwnd"])
        except Exception:  # noqa: BLE001
            continue
        btns = []

        def walk(c, d=0):
            if d > 8:
                return
            try:
                chs = c.GetChildren()
            except Exception:  # noqa: BLE001
                return
            for ch in chs:
                try:
                    ct = ch.ControlTypeName
                    if ct in ("ButtonControl", "HyperlinkControl"):
                        btns.append(ch)
                except Exception:  # noqa: BLE001
                    pass
                walk(ch, d + 1)

        walk(win)
        for b in btns:
            try:
                nm = (b.Name or "").strip()
            except Exception:  # noqa: BLE001
                continue
            if any(k in nm for k in keys):
                try:
                    b.GetInvokePattern().Invoke()
                    return True
                except Exception:  # noqa: BLE001
                    pass
    return False


def cleanup_windows(new_wins, before_pids, notes):
    if not new_wins:
        return
    new_pids = {w["pid"] for w in new_wins} - set(before_pids)
    own = [w for w in new_wins if w["pid"] in new_pids]      # 00:05 지시: 자기 PID(새 프로세스) 창만 닫는다
    others = [w for w in new_wins if w["pid"] not in new_pids]
    if others:
        notes["안닫은_남의창"] = [w["title"] for w in others]
    new_wins = own
    if not new_wins:
        return
    for w in new_wins:
        C.post_close(w["hwnd"])
    time.sleep(1.0)
    still = [w for w in new_wins if C.is_window(w["hwnd"])]
    if still:
        # UIA 걷기는 대화상자(#32770)·저장확인 창에만 — 크롬/엣지 창에 하면 아주 느리다
        dial = [w for w in still if w.get("cls") == "#32770" or "저장" in (w.get("title") or "")]
        if dial:
            _click_discard_buttons(dial)
            time.sleep(0.7)
    still = [w for w in new_wins if C.is_window(w["hwnd"])]
    new_pids = {w["pid"] for w in new_wins} - set(before_pids)
    kill = {w["pid"] for w in still if w["pid"] in new_pids}
    for pid in kill:
        C.taskkill(pid)
    if kill:
        time.sleep(0.8)
    still = [w for w in new_wins if C.is_window(w["hwnd"])]
    for w in still:
        C.post_close(w["hwnd"])
    if still:
        time.sleep(0.5)
    still = [w for w in new_wins if C.is_window(w["hwnd"])]
    notes["남은창"] = [f"{w['title']} ({w['cls']})" for w in still]


# ── 엔진 출력 해석 ────────────────────────────────────────────
def parse_engine_output(log_path: Path):
    txt = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    last = None
    steps = 0
    for ln in txt.splitlines():
        s = ln.strip()
        if s.startswith("{"):
            try:
                obj = json.loads(s)
            except Exception:  # noqa: BLE001
                continue
            if isinstance(obj, dict):
                if "완료" in obj:
                    last = obj
                if "단계" in obj and "하는일" in obj:
                    steps = max(steps, int(obj.get("단계") or 0))
    return last, steps


def run_verify(num: int, timeout: float = 75.0, extra_env: dict | None = None):
    t0 = time.time()
    env = dict(os.environ, **(extra_env or {}))
    try:
        r = subprocess.run([str(PY), "-X", "utf8", str(VERIFY), str(num)],
                           capture_output=True, timeout=timeout, cwd=str(ROOT), env=env)
        out = r.stdout.decode("utf-8", "replace")
        lines = [ln for ln in out.splitlines() if ln.strip().startswith("{")]
        if lines:
            d = json.loads(lines[-1])
            d["검증초"] = round(time.time() - t0, 1)
            return d
        return {"성공": None, "근거": f"검증 출력 없음 rc={r.returncode}: {r.stderr.decode('utf-8', 'replace')[:300]}",
                "상세": {}, "검증초": round(time.time() - t0, 1)}
    except subprocess.TimeoutExpired:
        return {"성공": None, "근거": f"검증 시간초과 {timeout:.0f}s", "상세": {}, "타임아웃": True,
                "검증초": round(time.time() - t0, 1)}


# ── 시험 전 상태 되돌리기 ─────────────────────────────────────
NOTEPAD_STATE = Path(os.environ.get("LOCALAPPDATA", r"C:\Users\pc\AppData\Local")) / "Packages" / \
    "Microsoft.WindowsNotepad_8wekyb3d8bbwe" / "LocalState"


def reset_for_goal(num: int, notes: dict) -> None:
    """앞 회차의 흔적이 다음 회차 판정에 섞이지 않게 시험 전에 되돌린다."""
    if num == 1:
        # Win11 메모장은 지난번 탭을 복원한다(실측: '안녕하세요' 탭이 되살아남) → 세션 파일 삭제
        n = 0
        for sub in ("TabState", "WindowState"):
            d = NOTEPAD_STATE / sub
            if d.is_dir():
                for f in d.glob("*.bin"):
                    try:
                        f.unlink()
                        n += 1
                    except Exception:  # noqa: BLE001
                        pass
        notes["메모장세션삭제"] = n
    if num in (3, 4):
        # (2026-12-18 00:05 대표님 지시) 남의 창(블로그 크롬 9222·대표님 엣지)을 닫거나 기본 크롬/엣지 세션 파일을
        # 지우지 않는다. 대신 시험 전용 프로필(--user-data-dir)로 브라우저를 미리 띄우고(shim으로 엔진 run 도 같은 프로필)
        notes["브라우저리셋"] = "안 함(00:05 지시 — 시험 전용 프로필 사용)"
        try:
            notes["브라우저닫음"] = close_own_test_browsers(notes)   # 14차: 우리가 띄운 시험 브라우저 PID 만 닫는다
            make_browser_shim()
            launch_test_browser(num, notes)
        except Exception as e:  # noqa: BLE001
            notes["시험브라우저오류"] = f"{type(e).__name__}: {e}"


def count_engine_asks(log_path: Path) -> dict:
    """14차: 엔진 출력에서 확인질문·일시정지 횟수를 센다(안전장치가 실제로 돌았나)."""
    out = {"확인질문수": 0, "일시정지수": 0}
    try:
        txt = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    except Exception:  # noqa: BLE001
        return out
    for ln in txt.splitlines():
        s = ln.strip()
        if not s.startswith("{"):
            continue
        try:
            o = json.loads(s)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(o, dict):
            if "확인필요" in o:
                out["확인질문수"] += 1
            if o.get("일시정지"):
                out["일시정지수"] += 1
    return out


# ── 케이스 실행 ───────────────────────────────────────────────
def run_case(engine: str, num: int, rep: int, timeout: float, idle_target: float) -> dict:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    CAP.mkdir(parents=True, exist_ok=True)
    tag = f"{engine}_{num}_{rep}"
    goal = GOALS[num]
    script = ORIG if engine == "원래" else FAST
    log_path = OUTDIR / f"12차_비교_{tag}.log"
    cap_path = CAP / f"{tag}.jpg"
    ans_path = OUTDIR / "stdin_y.txt"
    if not ans_path.exists():
        ans_path.write_text("y\n" * 60, encoding="utf-8")

    notes = {}
    reset_for_goal(num, notes)
    idle_eff = wait_user_idle(idle_target)
    before = C.enum_windows(visible_only=True, min_w=2, min_h=2)
    before_h = {w["hwnd"] for w in before}
    before_pids = {w["pid"] for w in before}

    fg_start = C.foreground_hwnd()
    mon = FgMon()
    mon.start()
    t0 = time.perf_counter()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    # 14차: 엔진이 run msedge|chrome 를 해도 시험 전용 프로필을 쓰도록 shim 폴더를 PATH 맨 앞에 끼운다
    try:
        env["PATH"] = str(SHIM_DIR) + os.pathsep + str(env.get("PATH") or "")
    except Exception:  # noqa: BLE001
        pass
    timed_out = False
    with open(ans_path, "rb") as fin, open(log_path, "wb") as fout:
        p = subprocess.Popen([str(PY), "-X", "utf8", str(script), goal], stdin=fin, stdout=fout,
                             stderr=subprocess.STDOUT, cwd=str(ROOT), env=env)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            rc = -9
            timed_out = True
    dt = time.perf_counter() - t0
    time.sleep(0.4)
    mon.stop_evt.set()
    mon.join(timeout=2)

    last, steps = parse_engine_output(log_path)
    model_done = (rc == 0) and isinstance(last, dict) and (last.get("완료") is True)
    model_text = ""
    if isinstance(last, dict):
        model_text = str(last.get("결과") if last.get("완료") else last.get("이유") or "")

    # 14차: 이번 회차 새 창 + 시험 브라우저 PID 의 창만 판정 대상으로 넘긴다(남의 창 제목으로 헛성공하지 않게)
    after = C.enum_windows(visible_only=True, min_w=2, min_h=2)
    new_wins = [w for w in after if w["hwnd"] not in before_h]
    tb_pids = {int(p) for p in load_tb().get("pids", [])}
    judge_hwnds = sorted({int(w["hwnd"]) for w in new_wins})
    judge_pids = sorted({int(w["pid"]) for w in after if int(w["pid"]) in tb_pids})
    v_env = {}
    if judge_hwnds:
        v_env["HIPC_검증_HWND"] = ",".join(str(h) for h in judge_hwnds)
    if judge_pids:
        v_env["HIPC_검증_PID"] = ",".join(str(p) for p in judge_pids)
    notes["판정창수"] = len(judge_hwnds)
    notes["판정pid수"] = len(judge_pids)

    ver = run_verify(num, extra_env=v_env)
    v_ok = ver.get("성공") is True

    # 캡처
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(cap_path, quality=72)
    except Exception as e:  # noqa: BLE001
        ver.setdefault("캡처오류", str(e))

    bad = disturbance(mon, before, new_wins, fg_start)

    cleanup_windows(new_wins, before_pids, notes)
    if num in (3, 4):
        close_own_test_browsers(notes)        # 14차: 시험 브라우저(자기 PID)만 닫는다
    eng_asks = count_engine_asks(log_path)
    notes["엔진확인질문수"] = eng_asks["확인질문수"]
    notes["엔진일시정지수"] = eng_asks["일시정지수"]

    if bad:
        verdict = "방해"
    elif model_done and v_ok:
        verdict = "성공"
    elif model_done and not v_ok:
        verdict = "헛성공"
    else:
        verdict = "실패"

    rec = {
        "엔진": engine, "번호": num, "회차": rep, "목표": goal,
        "판정": verdict, "성공여부": ("성공" if verdict == "성공" else ("헛성공" if verdict == "헛성공" else "실패")),
        "시간초": round(dt, 2), "타임아웃": timed_out, "rc": rc, "단계수": steps,
        "모델완료": bool(model_done), "모델말": model_text[:300],
        "검증성공": bool(v_ok), "검증근거": ver.get("근거"), "검증상세": ver.get("상세"),
        "검증초": ver.get("검증초"), "방해근거": bad,
        "유휴초": round(idle_eff, 1), "시각": now_str(),
        "캡처": str(cap_path), "엔진로그": str(log_path), "정리": notes,
    }
    out_json = OUTDIR / f"12차_비교_{tag}.json"
    out_json.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(MASTER, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True, help='"원래:1:1,빠른:1:1"')
    ap.add_argument("--timeout", type=float, default=240.0)
    ap.add_argument("--idle", type=float, default=60.0)
    args = ap.parse_args()

    C.set_dpi_aware()
    # 시작 시각이 오래됐으면 ours_until 초기화
    st = load_state()
    if "quiet_ref" not in st:
        st = {"quiet_ref": time.time() - C.idle_seconds(), "ours_until": 0.0}
        save_state(st)

    cases = []
    for tok in args.cases.split(","):
        tok = tok.strip()
        if not tok:
            continue
        eng, n, r = tok.split(":")
        cases.append((eng, int(n), int(r)))

    for eng, n, r in cases:
        print(f"[{now_str()}] 시작 {eng} 목표{n} 회차{r} — {GOALS[n][:40]}", flush=True)
        rec = run_case(eng, n, r, args.timeout, args.idle)
        st = load_state()
        st["ours_until"] = time.time() + 2.0
        save_state(st)
        print(f"[{now_str()}] {rec['판정']} {rec['시간초']}초 rc={rec['rc']} 모델완료={rec['모델완료']} "
              f"검증={rec['검증성공']} 근거={str(rec['검증근거'])[:120]} 방해={rec['방해근거']} "
              f"남은창={rec['정리'].get('남은창')}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
