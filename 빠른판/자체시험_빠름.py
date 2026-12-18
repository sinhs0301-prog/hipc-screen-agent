"""화면조작 비서 빠른판 — 화면 없이 돌릴 수 있는 자체 점검(로직 검증 + 대장 실호출 1회).

실행: .venv\\Scripts\\python.exe 빠른판\\자체시험_빠름.py
통과 기준: FAIL 0 (모든 항목 OK)
마우스는 움직이지 않는다(smooth_move 는 모의 setpos 로만 검사).
"""
import atexit
import base64
import importlib.util as iu
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

spec = iu.spec_from_file_location("biseo_빠름", HERE / "화면조작_빠름.py")
B = iu.module_from_spec(spec)
sys.argv = ["화면조작_빠름.py", "자체점검"]
spec.loader.exec_module(B)

# 8차 보강: 자체시험 기록은 이 시험 전용 jsonl 에 남긴다. 실사용 실행이나 다른 AI 의 시험이 같은
# logs\<날짜>.jsonl 에 동시에 쓰면 줄이 섞여 시험이 흔들리므로(log_recs 위치 세기가 어긋남).
_TEST_LOG_DIR = Path(tempfile.mkdtemp(prefix="biseo_자체시험_로그_"))
atexit.register(shutil.rmtree, _TEST_LOG_DIR, True)
B.LOG.path = _TEST_LOG_DIR / "자체시험.jsonl"

# 14차: 자체시험 중에는 '사람 입력 없음' 으로 본다(실제 마우스 400ms 규칙에 시험이 흔들리지 않게).
#   사람 입력 시험(44)에서만 잠깐 바꿔 끼운다. Esc 두 번 감시(pynput 스레드)도 시험에서는 띄우지 않는다.
B.idle_seconds = lambda: 99999.0
B._ESC2_STARTED = True

ok, fail = 0, 0


def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  OK    {name}" + (f"  · {detail}" if detail else ""))
    else:
        fail += 1
        print(f"  FAIL  {name}" + (f"  · {detail}" if detail else ""))


print("== 1. 설정 ==")
check("base_url", str(B.CFG["base_url"]).startswith("http"), B.CFG["base_url"])
check("model", bool(B.CFG["model"]), B.CFG["model"])
check("max_steps=25", int(B.CFG["max_steps"]) == 25)
check("대장 주소(:8083)", ":8083" in str(B.CFG["base_url"]), B.CFG["base_url"])
check("model=qwen4", str(B.CFG["model"]) == "qwen4", B.CFG["model"])
check("reasoning_effort=none", str(B.CFG.get("reasoning_effort")) == "none", str(B.CFG.get("reasoning_effort")))
check("max_tokens=500", int(B.CFG.get("max_tokens") or 0) == 500, str(B.CFG.get("max_tokens")))
check("screenshot_width=1280", int(B.CFG["screenshot_width"]) == 1280)
check("screenshot_quality=70", int(B.CFG["screenshot_quality"]) == 70)
check("smooth=true", B.CFG.get("smooth") is True)
check("cursor_ms 기본값=60(2차)", int(B.CONFIG_DEFAULTS.get("cursor_ms")) == 60, str(B.CONFIG_DEFAULTS.get("cursor_ms")))
check("cursor_mark 기본값=true(8차)", B.CONFIG_DEFAULTS.get("cursor_mark") is True, str(B.CONFIG_DEFAULTS.get("cursor_mark")))
check("config cursor_ms=60(2차 빠른 커서)", isinstance(B.CFG.get("cursor_ms"), int) and B.CFG["cursor_ms"] == 60, str(B.CFG.get("cursor_ms")))
check("config cursor_mark(bool)", isinstance(B.CFG.get("cursor_mark"), bool), str(B.CFG.get("cursor_mark")))
check("cursor_mark_ms=400", int(B.CFG.get("cursor_mark_ms")) == 400, str(B.CFG.get("cursor_mark_ms")))
check("overlay=false", B.CFG.get("overlay") is False)
check("log_dir=logs", str(B.CFG.get("log_dir")) == "logs")
check("원본 모듈 경로", Path(B.B.__file__).resolve() == (HERE.parent / "화면조작.py").resolve(), str(Path(B.B.__file__).resolve()))
print("== 1b. 2차 대기값(config) ==")
want_pauses = {
    "pause_click": 0.10, "pause_double_click": 0.2, "pause_type": 0.10, "pause_key": 0.07,
    "pause_hotkey": 0.10, "pause_run": 0.6, "pause_open": 0.6,
    "click_change_timeout": 0.4, "wait_change_interval": 0.05,
}
for k, v in want_pauses.items():
    got = float(B.CFG.get(k))
    check(f"{k}={v}", abs(got - v) < 1e-9, str(got))
seq_gap = float(B.CFG.get("pause_sequence", 0.06))
check("pause_sequence 0.04~0.08", 0.04 <= seq_gap <= 0.08, str(seq_gap))

print("== 2. AI 응답 JSON 해석 ==")
cases = [
    ('{"행동":"run","명령":"notepad"}', "run"),
    ('```json\n{"행동":"click","이름":"저장"}\n```', "click"),
    ('설명... {"행동":"type","텍스트":"안녕"} ...끝', "type"),
    ("{ '행동': 'key', '키': 'enter' }", "key"),
]
for raw, want in cases:
    a = B.B.parse_action(raw)
    check(f"해석 {want}", bool(a) and a.get("행동") == want, str(a)[:60])
check("깨진 응답 → None", B.B.parse_action("아무말") is None)
seq_raw = '{"행동":"연속","말":"계산기에서 12×34를 누릅니다","동작":[{"행동":"click_xy","x":48,"y":367},{"행동":"click_xy","x":138,"y":367},{"행동":"key","키":"enter"}]}'
seq_parsed = B.B.parse_action(seq_raw)
check("연속 동작 파싱", bool(seq_parsed) and seq_parsed.get("행동") == "연속"
      and isinstance(seq_parsed.get("동작"), list) and len(seq_parsed["동작"]) == 3
      and seq_parsed["동작"][0].get("행동") == "click_xy", str(seq_parsed)[:80])
check("연속 + 말 파싱", bool(seq_parsed) and seq_parsed.get("말") == "계산기에서 12×34를 누릅니다", str(seq_parsed.get("말") if seq_parsed else ""))
code_seq = B.B.parse_action('```json\n{"행동":"연속","동작":[{"행동":"key","키":"1"}]}\n```')
check("코드블록 안 연속도 파싱", bool(code_seq) and code_seq.get("행동") == "연속" and len(code_seq.get("동작", [])) == 1)

print("== 3. 위험 행동 감지 ==")
for word in ("삭제", "결제", "보내기", "설정"):
    hit = any(wd in f"click {word} 버튼" for wd in B.B.DANGER_WORDS)
    check(f"'{word}' 감지", hit)

print("== 4. 확인(y/n) 처리 ==")
old_stdin = sys.stdin
sys.stdin = io.StringIO("y\n")
check("y → True", B.B.ask_confirm("테스트?") is True)
sys.stdin = io.StringIO("n\n")
check("n → False", B.B.ask_confirm("테스트?") is False)
sys.stdin = old_stdin

print("== 5. 로그 기록 ==")
n0 = len(B.LOG.path.read_text(encoding="utf-8").splitlines()) if B.LOG.path.exists() else 0
B.LOG.write({"종류": "자체시험", "값": 1})
n1 = len(B.LOG.path.read_text(encoding="utf-8").splitlines())
check("jsonl 추가", n1 > n0, str(B.LOG.path.name))

print("== 6. 출력 규칙(JSON 한 줄) ==")
buf = io.StringIO()
old = sys.stdout
sys.stdout = buf
B.emit({"단계": 1, "하는일": "테스트", "상태": "진행"})
sys.stdout = old
line = buf.getvalue().strip()
check("한 줄 JSON", line.startswith("{") and line.endswith("}"), line)
check("키 이름(단계/하는일/상태)", all(k in json.loads(line) for k in ("단계", "하는일", "상태")))
buf = io.StringIO()
old = sys.stdout
sys.stdout = buf
B.emit({"완료": True, "결과": "끝"})
sys.stdout = old
d = json.loads(buf.getvalue().strip())
check("완료 계약(완료/결과)", d.get("완료") is True and "결과" in d, str(d))
buf = io.StringIO()
old = sys.stdout
sys.stdout = buf
B.emit({"확인필요": "할까요?"})
sys.stdout = old
check("확인필요 계약", "확인필요" in json.loads(buf.getvalue().strip()))

print("== 7. 행동 실행기(화면 없는 부분) ==")
r1 = B.run_action({"행동": "wait", "초": 0.1})
check("wait", r1[0] is True, r1[1])
r2 = B.run_action({"행동": "없는행동"})
check("알 수 없는 행동 → 실패", r2[0] is False, r2[1])
check("run_action 이 (ok,설명,행동_ms,대기_ms) 4개", len(r1) == 4 and r1[3] >= 80, str(r1))

print("== 8. 대장 실호출 1회(작은 글 질문, 그림 없이) ==")
brain = B.Brain()
question = "1+1=? 숫자만 답해"
t0 = time.perf_counter()
try:
    ans, ai_ms = brain.ask(B.SYSTEM, question)
    err = ""
except Exception as e:                                    # noqa: BLE001
    ans, ai_ms, err = "", -1, f"{type(e).__name__}: {e}"
wall_ms = int((time.perf_counter() - t0) * 1000)
check("대장 응답 도착", bool(ans.strip()), f"답={ans.strip()[:30]!r} {ai_ms}ms" + (f" 오류={err}" if err else ""))
check("3초 안에 답", 0 <= wall_ms < 3000, f"실측 {wall_ms}ms (벽시계) / {ai_ms}ms (요청)")

print("== 9. 요청 본문(reasoning_effort·max_tokens·이미지) ==")
body = brain.build_body("S", "질문", None)
check("기본 reasoning_effort=none", body.get("reasoning_effort") == "none", str(body.get("reasoning_effort")))
check("기본 max_tokens=500", int(body.get("max_tokens")) == 500, str(body.get("max_tokens")))
check("model=qwen4", body.get("model") == "qwen4")
check("그림 없으면 content=문자열", body["messages"][1]["content"] == "질문")
body2 = brain.build_body("S", "질문", "QUJD", reasoning_effort="low", max_tokens=350)
check("지정 reasoning_effort=low", body2.get("reasoning_effort") == "low")
check("지정 max_tokens=350", body2.get("max_tokens") == 350)
u = body2["messages"][1]["content"]
check("그림 1장 첨부(텍스트+image_url)", isinstance(u, list) and len(u) == 2
      and u[1]["image_url"]["url"] == "data:image/jpeg;base64,QUJD", str(u)[:80])
check("system 메시지 포함", body2["messages"][0]["role"] == "system")

print("== 10. 빈 응답 → low 재시도(모의) ==")


class FakeBrain(B.Brain):
    def __init__(self, replies):
        super().__init__()
        self.replies = list(replies)
        self.bodies = []

    def _stream_post(self, b):
        # 5차: 스트림 모의는 안 함 — ask 가 비스트림 _post 로 폴백해 예전 시험 그대로 통과(실서버로 안 샌다).
        raise ConnectionError("모의 SSE 없음")

    def _post(self, b):
        self.bodies.append(json.loads(json.dumps(b)))
        return self.replies.pop(0)


fb = FakeBrain([("", 120), ('{"행동":"done","요약":"끝"}', 80)])
txt, ms = fb.ask("S", "질문", "QUJD")
check("빈 응답이면 2번 호출", len(fb.bodies) == 2, str(len(fb.bodies)))
check("1차 none → 2차 low", [b.get("reasoning_effort") for b in fb.bodies] == ["none", "low"],
      str([b.get("reasoning_effort") for b in fb.bodies]))
check("재시도 응답 채택", '"done"' in txt and ms == 200, f"{txt[:30]} ms={ms}")
fb2 = FakeBrain([('{"행동":"done","요약":"끝"}', 50)])
txt2, ms2 = fb2.ask("S", "질문", None)
check("정상 응답이면 1번만 호출", len(fb2.bodies) == 1 and ms2 == 50, str(len(fb2.bodies)))

print("== 11. 부드러운 커서(smooth_move·좌표 계산, 모의) ==")
check("smooth_move 존재", callable(getattr(B, "smooth_move", None)))
check("mouse_click 존재", callable(getattr(B, "mouse_click", None)))
pts = B.smooth_points(0, 0, 100, 50, 10)
check("시작→끝 도착점 정확", pts[-1] == (100, 50), str(pts[-1]))
check("단조 증가", all(pts[i][0] <= pts[i + 1][0] and pts[i][1] <= pts[i + 1][1] for i in range(len(pts) - 1)))
check("가운데=중간점(ease-in-out)", pts[4] == (50, 25), str(pts[4]))
check("처음이 느리고 가운데가 빠름", (pts[0][0] - 0) < (pts[5][0] - pts[4][0]),
      f"첫걸음 {pts[0][0]} < 중간걸음 {pts[5][0] - pts[4][0]}")
check("ease 경계값", B.ease_in_out(0) == 0.0 and B.ease_in_out(1) == 1.0 and B.ease_in_out(0.5) == 0.5)
calls, sleeps = [], []
res = B.smooth_move(100, 50, 160, setpos=lambda x, y: calls.append((x, y)),
                    getpos=lambda: (0, 0), sleeper=lambda s: sleeps.append(s))
check("모의 이동 호출 수 = ms/16", len(calls) == 10, f"{len(calls)}회")
check("모의 이동 마지막=목표", calls[-1] == (100, 50) and res == (100, 50), str(calls[-1]))
check("간격 약 16ms", sleeps and all(abs(s - 0.016) < 1e-6 for s in sleeps), f"{sleeps[:1]}")
calls2 = []
old_smooth = B.CFG["smooth"]
B.CFG["smooth"] = False
B.smooth_move(100, 50, 160, setpos=lambda x, y: calls2.append((x, y)), getpos=lambda: (0, 0), sleeper=lambda s: None)
B.CFG["smooth"] = old_smooth
check("smooth=false → 즉시 1회 이동", calls2 == [(100, 50)], str(calls2))
# 2차 재적용: config cursor_ms(60ms) 로 부르면 16ms 간격 약 4스텝으로 미끄러지듯 도달한다(모의).
calls60, sleeps60 = [], []
B.smooth_move(100, 50, None, setpos=lambda x, y: calls60.append((x, y)),
              getpos=lambda: (0, 0), sleeper=lambda s: sleeps60.append(s))
check("cursor_ms=60 → 약 4스텝·15ms 간격(모의)", len(calls60) == 4 and calls60[-1] == (100, 50)
      and all(abs(s - 0.015) < 1e-6 for s in sleeps60), f"{len(calls60)}회 {sleeps60[:1]}")
sx, sy = B.B.to_screen(640, 360)
bx, by = B.B.to_img(sx, sy)
check("사진 좌표↔화면 좌표 왕복", abs(bx - 640) <= 1 and abs(by - 360) <= 1, f"({sx},{sy})→({bx},{by})")

print("== 12. 단계별 시간 로그(캡처/ai/행동/대기) jsonl ==")
before = len(B.LOG.path.read_text(encoding="utf-8").splitlines()) if B.LOG.path.exists() else 0
B.log_step_timing(77, 11, 22, 33, 44, 110, what="시험")
after_lines = B.LOG.path.read_text(encoding="utf-8").splitlines()
rec = json.loads(after_lines[-1]) if len(after_lines) > before else {}
check("단계시간 줄 추가", len(after_lines) == before + 1)
check("종류=단계시간", rec.get("종류") == "단계시간", str(rec)[:100])
check("캡처_ms/ai_ms/행동_ms/대기_ms 있음",
      all(k in rec for k in ("캡처_ms", "ai_ms", "행동_ms", "대기_ms")) and
      (rec["캡처_ms"], rec["ai_ms"], rec["행동_ms"], rec["대기_ms"]) == (11, 22, 33, 44), str(rec))
check("합계_ms 있음", rec.get("합계_ms") == 110, str(rec.get("합계_ms")))
t_wc = time.perf_counter()
B.wait_change(None, 0.05, 0.05)
dt_wc = time.perf_counter() - t_wc
check("wait_change 최소 대기", dt_wc >= 0.04, f"{int(dt_wc * 1000)}ms")

print("== 13. 연속 동작(매크로) 실행(모의) ==")
seq_act = {
    "행동": "연속", "말": "계산기에서 12×34를 누릅니다",
    "동작": [{"행동": "click_xy", "x": 48, "y": 367}, {"행동": "click_xy", "x": 138, "y": 367},
             {"행동": "key", "키": "enter"}],
}
calls = []
real_run_action = B.run_action


def fake_run_action(a, prev_thumb=None, fast=False):
    calls.append((a.get("행동"), fast, a.get("x"), a.get("키")))
    return True, "모의", 1, 0


B.run_action = fake_run_action
try:
    ok_s, how_s, ams_s, wms_s = B.run_sequence(seq_act, None)
finally:
    B.run_action = real_run_action
check("연속 실행 성공", ok_s is True, how_s)
check("각 동작을 차례로 부름(3회)", [c[0] for c in calls] == ["click_xy", "click_xy", "key"], str(calls))
check("연속 안 동작은 fast=True", all(c[1] is True for c in calls), str(calls))
check("연속 설명 '연속 3개 실행'", "연속 3개" in how_s, how_s)
check("연속 결과 4개(ok,설명,행동_ms,대기_ms)", isinstance(wms_s, int) and isinstance(ams_s, int), str((ams_s, wms_s)))
check("동작 사이 간격(pause_sequence)만큼 대기", wms_s >= int(0.04 * 1000 * 2), f"대기 {wms_s}ms")
check("validate_sequence 허용 목록", B.validate_sequence(seq_act)[1] is None, str(B.validate_sequence(seq_act)[1]))


class FakeG:
    def __init__(self):
        self.keys = []

    def press(self, k):
        self.keys.append(k)

    def hotkey(self, *k):
        pass


fg = FakeG()
real_pg = B.B._pyautogui
B.B._pyautogui = lambda: fg
try:
    ok_d, how_d, _, w_d = B.run_action({"행동": "연속", "동작": [{"행동": "key", "키": "1"}, {"행동": "key", "키": "2"}]})
finally:
    B.B._pyautogui = real_pg
check("run_action('연속') → 안쪽 동작 차례로 실행(모의 키)", ok_d is True and fg.keys == ["1", "2"] and "연속 2개" in how_d,
      f"{how_d} / 누른 키 {fg.keys} / 대기 {w_d}ms")
check("연속 간격은 동작 사이 1번만(60ms±)", 40 <= w_d <= 120, f"대기 {w_d}ms")

# 연속 실행 중 실패하면 거기서 멈추고 실패 반환
calls.clear()


def fake_fail_second(a, prev_thumb=None, fast=False):
    calls.append(a.get("행동"))
    if len(calls) == 2:
        return False, "두 번째 실패", 1, 0
    return True, "모의", 1, 0


B.run_action = fake_fail_second
try:
    ok_f, how_f, _, _ = B.run_sequence(seq_act, None)
finally:
    B.run_action = real_run_action
check("연속 중 실패 → 실패 반환·뒤 동작 안 함", ok_f is False and len(calls) == 2 and "2/3" in how_f,
      f"{how_f} / 호출 {calls}")

print("== 14. 연속 검증 — 중첩·허용 밖 행동 거부 ==")
nested = {"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1},
                                {"행동": "연속", "동작": [{"행동": "key", "키": "enter"}]}]}
ok_n, how_n, _, _ = B.run_sequence(nested, None)
check("연속 중첩 거부", ok_n is False and "연속" in how_n, how_n)
for bad_kind in ("run", "open", "focus", "ask", "done"):
    bad = {"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1}, {"행동": bad_kind, "명령": "notepad"}]}
    ok_b, how_b, _, _ = B.run_sequence(bad, None)
    check(f"연속 안 {bad_kind} 거부", ok_b is False and bad_kind in how_b, how_b)
ok_e, how_e, _, _ = B.run_sequence({"행동": "연속", "동작": []}, None)
check("빈 동작 목록 거부", ok_e is False, how_e)
ok_x, how_x, _, _ = B.run_sequence({"행동": "연속"}, None)
check("동작 없는 연속 거부", ok_x is False, how_x)
ok_m, how_m, _, _ = B.run_sequence({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1}] * 41}, None)
check("40개 초과 거부", ok_m is False and "많" in how_m, how_m)

print("== 15. '말' — 하면서 말하기(emit/로그/오버레이) ==")


class FakeOverlay:
    def __init__(self):
        self.seen = []

    def step(self, n, what):
        self.seen.append((n, what))


log_before = len(B.LOG.path.read_text(encoding="utf-8").splitlines()) if B.LOG.path.exists() else 0
fo = FakeOverlay()
buf = io.StringIO()
old = sys.stdout
sys.stdout = buf
ret_say = B.speak(5, "지금 계산기에서 12×34를 누릅니다", fo)
sys.stdout = old
say_lines = [x for x in buf.getvalue().splitlines() if x.strip()]
say_obj = json.loads(say_lines[0]) if say_lines else {}
check("말 있으면 True", ret_say is True)
check("stdout 한 줄 JSON {단계,말}", len(say_lines) == 1 and say_obj.get("단계") == 5
      and say_obj.get("말") == "지금 계산기에서 12×34를 누릅니다", str(say_obj))
check("오버레이에 말 표시", bool(fo.seen) and fo.seen[-1] == (5, "지금 계산기에서 12×34를 누릅니다"), str(fo.seen))
after_say = B.LOG.path.read_text(encoding="utf-8").splitlines() if B.LOG.path.exists() else []
say_log = json.loads(after_say[-1]) if len(after_say) > log_before else {}
check("로그 종류=말·단계·말", say_log.get("종류") == "말" and say_log.get("단계") == 5
      and say_log.get("말") == "지금 계산기에서 12×34를 누릅니다", str(say_log))
buf = io.StringIO()
old = sys.stdout
sys.stdout = buf
ret_none = B.speak(6, "", fo)
sys.stdout = old
check("말 없으면 아무것도 안 냄(하위 호환)", ret_none is False and buf.getvalue() == "")
# 연속 + 말 조합: 말이 따로 나오고 진행 emit 은 '연속 N개'
check("SYSTEM 프롬프트: 연속 안내", "연속" in B.SYSTEM and "예측 가능한 여러 클릭" in B.SYSTEM
      and "한 번에 한 행동이 원칙" in B.SYSTEM and "버튼 목록 힌트" in B.SYSTEM)
check("SYSTEM 프롬프트: 말·요약 안내", '"말"' in B.SYSTEM and "요약" in B.SYSTEM and "한국어 한 문장" in B.SYSTEM)

print("== 16. 3차 설정값(config + 코드 기본값) ==")
want3 = {
    "change_threshold": 1.0, "wait_change_timeout": 2.0, "change_frame_threshold": 0.5,
    "focus_wait_ms": 120, "type_clip_ms": 30, "type_paste_ms": 60,
    "prefetch_change_threshold": 1.0,
}
for k, v in want3.items():
    got = float(B.CFG.get(k))
    check(f"{k}={v}", abs(got - v) < 1e-9, str(got))
check("prefetch=true", B.CFG.get("prefetch") is True, str(B.CFG.get("prefetch")))
check("pause_run=0.6 유지", abs(float(B.CFG.get("pause_run")) - 0.6) < 1e-9, str(B.CFG.get("pause_run")))
check("pause_open=0.6 유지", abs(float(B.CFG.get("pause_open")) - 0.6) < 1e-9, str(B.CFG.get("pause_open")))
old_cp = B.CONFIG_PATH
B.CONFIG_PATH = HERE / "__없는_설정_시험__.json"
defaults = B.load_config()
B.CONFIG_PATH = old_cp
for k, v in want3.items():
    got = float(defaults.get(k))
    check(f"코드 기본값 {k}={v}", abs(got - v) < 1e-9, str(got))
check("코드 기본값 prefetch=true", defaults.get("prefetch") is True, str(defaults.get("prefetch")))

print("== 16b. 4차 설정값(config + 코드 기본값) ==")
check("prefetch_require_change=true", B.CFG.get("prefetch_require_change") is True,
      str(B.CFG.get("prefetch_require_change")))
check("prefetch_wait_ms=800", int(B.CFG.get("prefetch_wait_ms") or 0) == 800, str(B.CFG.get("prefetch_wait_ms")))
check("코드 기본값 prefetch_require_change=true", defaults.get("prefetch_require_change") is True,
      str(defaults.get("prefetch_require_change")))
check("코드 기본값 prefetch_wait_ms=800", int(defaults.get("prefetch_wait_ms") or 0) == 800,
      str(defaults.get("prefetch_wait_ms")))

print("== 17. focus 빠르게(모의) ==")


class FakeU32:
    def __init__(self, fg, set_ok=True):
        self.fg = fg
        self.set_ok = set_ok
        self.calls = []

    def GetForegroundWindow(self):
        return self.fg

    def IsIconic(self, h):
        return False

    def ShowWindow(self, h, n):
        self.calls.append(("ShowWindow", h, n))
        return True

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        if self.set_ok:
            self.fg = h
            return 1
        return 0

    def GetWindowThreadProcessId(self, h, x):
        return 111

    def AttachThreadInput(self, a, b, on):
        self.calls.append(("AttachThreadInput", on))
        return 1

    def BringWindowToTop(self, h):
        self.calls.append(("BringWindowToTop", h))
        return 1


u_front = FakeU32(fg=77)
okf, was = B.activate_foreground(77, u32=u_front)
check("이미 맨 앞 창 → (True, 이미맨앞)·호출 없음", (okf, was) == (True, True) and u_front.calls == [], str(u_front.calls))
u_back = FakeU32(fg=77)
okf, was = B.activate_foreground(88, u32=u_back)
check("뒤 창 → SetForegroundWindow 로 맨 앞", (okf, was) == (True, False) and ("SetForegroundWindow", 88) in u_back.calls, str(u_back.calls))


class FakeU32Blocked(FakeU32):
    def __init__(self, fg):
        super().__init__(fg, set_ok=False)
        self.n = 0

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        self.n += 1
        if self.n >= 2:
            self.fg = h
            return 1
        return 0


u_blk = FakeU32Blocked(77)
okf, was = B.activate_foreground(88, u32=u_blk)
check("SetForegroundWindow 막히면 AttachThreadInput+BringWindowToTop 재시도",
      okf is True and was is False and ("AttachThreadInput", True) in u_blk.calls
      and ("BringWindowToTop", 88) in u_blk.calls and ("AttachThreadInput", False) in u_blk.calls,
      str(u_blk.calls))
real_tw = B.B.top_windows
B.B.top_windows = lambda n=12: [(88, "메모장 - 테스트")]
sleeps = []
try:
    ok_f, how_f = B._fast_focus_window("메모장", None, None, sleeper=lambda s: sleeps.append(s),
                                        activator=lambda h: (True, True))
    check("이미 맨 앞 focus → sleep 0", ok_f is True and sleeps == [], f"{how_f} / sleeps={sleeps}")
    sleeps.clear()
    ok_f2, how_f2 = B._fast_focus_window("메모장", None, None, sleeper=lambda s: sleeps.append(s),
                                         activator=lambda h: (True, False))
    check("뒤 창 focus → 120ms 한 번만(500ms 아님)", ok_f2 is True and sleeps == [0.12], f"{how_f2} / sleeps={sleeps}")
    sleeps.clear()
    ok_f3, how_f3 = B._fast_focus_window("없는창", None, None, sleeper=lambda s: sleeps.append(s),
                                         activator=lambda h: (True, False))
    check("없는 창 focus → 실패·sleep 0", ok_f3 is False and "찾지 못함" in how_f3 and sleeps == [], how_f3)
finally:
    B.B.top_windows = real_tw

print("== 17b. 6차: focus 실패 처리·대체 수단(모의) ==")


class FakeUia:
    """uiautomation 대역 — ControlFromHandle 이 정해진 객체를 돌려준다."""
    def __init__(self, ctrl):
        self.ctrl = ctrl
        self.handles = []

    def ControlFromHandle(self, h):
        self.handles.append(h)
        return self.ctrl


class FakeU32Alt(FakeU32):
    """SetForegroundWindow 가 Alt 를 누른 동안에만 성공하는 가짜 user32."""
    def __init__(self, fg):
        super().__init__(fg, set_ok=False)
        self.alt = False
        self.key_calls = []

    def keybd_event(self, vk, scan, flags, extra):
        self.key_calls.append((vk, flags))
        self.alt = (flags & 2) == 0

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        if self.alt:
            self.fg = h
            return 1
        return 0


class FakeU32Min(FakeU32):
    """최소화→복원(ShowWindow 6, 9) 뒤에만 SetForegroundWindow 가 성공."""
    def __init__(self, fg):
        super().__init__(fg, set_ok=False)
        self.minimized = False
        self.restored = False

    def keybd_event(self, vk, scan, flags, extra):
        self.calls.append(("keybd", vk, flags))

    def ShowWindow(self, h, n):
        self.calls.append(("ShowWindow", h, n))
        if n == 6:
            self.minimized = True
        elif n == 9 and self.minimized:
            self.restored = True
        return True

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        if self.restored:
            self.fg = h
            return 1
        return 0


class FakeU32Pos(FakeU32):
    """SetForegroundWindow·ShowWindow 로는 안 되고 SetWindowPos(HWND_TOP) 만 성공."""
    def __init__(self, fg):
        super().__init__(fg, set_ok=False)

    def keybd_event(self, vk, scan, flags, extra):
        self.calls.append(("keybd", vk, flags))

    def SetWindowPos(self, h, after, x, y, cx, cy, flags):
        self.calls.append(("SetWindowPos", h, after, flags))
        if after == 0 and (flags & 0x0040):
            self.fg = h
            return 1
        return 0


class FakeU32Never(FakeU32):
    """무슨 수를 써도 맨 앞이 안 되는 가짜 user32."""
    def __init__(self, fg):
        super().__init__(fg, set_ok=False)

    def keybd_event(self, vk, scan, flags, extra):
        self.calls.append(("keybd", vk, flags))

    def SetWindowPos(self, h, after, x, y, cx, cy, flags):
        self.calls.append(("SetWindowPos", h, after, flags))
        return 1


u_alt = FakeU32Alt(fg=77)
ok_alt = B.force_foreground(88, u32=u_alt, sleeper=lambda s: None)
check("대체① Alt 누른 채 SetForegroundWindow → True",
      ok_alt is True and u_alt.fg == 88 and u_alt.key_calls == [(0x12, 0), (0x12, 2)],
      f"{ok_alt} / key={u_alt.key_calls}")
u_min = FakeU32Min(fg=77)
ok_min = B.force_foreground(88, u32=u_min, sleeper=lambda s: None)
seq_min = [c for c in u_min.calls if c[0] != "keybd"]
check("대체② 최소화(6)→복원(9)→SetForegroundWindow → True",
      ok_min is True and u_min.fg == 88 and seq_min == [
          ("SetForegroundWindow", 88), ("ShowWindow", 88, 6), ("ShowWindow", 88, 9),
          ("SetForegroundWindow", 88)],
      f"{ok_min} / {seq_min}")
u_pos = FakeU32Pos(fg=77)
ok_pos = B.force_foreground(88, u32=u_pos, sleeper=lambda s: None)
sp = [c for c in u_pos.calls if c[0] == "SetWindowPos"]
check("대체③ SetWindowPos(HWND_TOP, SHOWWINDOW) → True",
      ok_pos is True and u_pos.fg == 88 and sp == [("SetWindowPos", 88, 0, 0x43)], f"{ok_pos} / {sp}")
u_never = FakeU32Never(fg=77)
ok_never = B.force_foreground(88, u32=u_never, sleeper=lambda s: None)
check("대체 수단 다 실패 → False", ok_never is False and u_never.fg == 77, str(ok_never))

real_tw2 = B.B.top_windows
real_auto_mod = sys.modules.get("uiautomation")
B.B.top_windows = lambda n=12: [(88, "메모장 - 테스트")]
old_ctrl = B.B._LAST.get("ctrl")
fake_uia_ok = FakeUia("CTRL-OK")
fake_uia_ok2 = FakeUia("CTRL-OK2")
fake_uia_fail = FakeUia("CTRL-FAIL")
try:
    # ① okf=False 인 activator → 대체 수단도 실패하면 False + '맨 앞 확인 실패' 문구, sleep 0, ctrl 안 바꿈
    sys.modules["uiautomation"] = fake_uia_fail
    B.B._LAST["ctrl"] = "CTRL-BEFORE"
    fb_calls = []
    sleeps = []
    ok_f4, how_f4 = B._fast_focus_window(
        "메모장", None, None, sleeper=lambda s: sleeps.append(s),
        activator=lambda h: (False, False),
        fallback=lambda h: fb_calls.append(h) or False)
    check("① okf=False·대체 실패 → False 반환·'맨 앞 확인 실패' 문구",
          ok_f4 is False and "맨 앞 확인 실패" in how_f4 and "창으로 바꿈" not in how_f4,
          f"{ok_f4} {how_f4}")
    check("① 대체 수단 1회 시도·실패 시 sleep 0·ctrl 유지",
          fb_calls == [88] and sleeps == [] and B.B._LAST.get("ctrl") == "CTRL-BEFORE",
          f"fb={fb_calls} sleeps={sleeps} ctrl={B.B._LAST.get('ctrl')!r}")
    # ② 대체 수단이 성공하면 True, focus_wait_ms 대기 + ctrl 설정
    sys.modules["uiautomation"] = fake_uia_ok
    B.B._LAST["ctrl"] = "CTRL-BEFORE"
    fb_calls2 = []
    sleeps2 = []
    ok_f5, how_f5 = B._fast_focus_window(
        "메모장", None, None, sleeper=lambda s: sleeps2.append(s),
        activator=lambda h: (False, False),
        fallback=lambda h: fb_calls2.append(h) or True)
    check("② okf=False·대체 성공 → True·120ms 대기·ctrl 설정",
          ok_f5 is True and "대체 수단" in how_f5 and "창으로 바꿈" in how_f5
          and sleeps2 == [0.12] and fb_calls2 == [88] and B.B._LAST.get("ctrl") == "CTRL-OK"
          and fake_uia_ok.handles == [88],
          f"{ok_f5} {how_f5} / sleeps={sleeps2} ctrl={B.B._LAST.get('ctrl')!r}")
    # ③ 성공 경로는 예전과 같음(대체 수단 안 부름, 문구·대기·ctrl 동일)
    sys.modules["uiautomation"] = fake_uia_ok2
    B.B._LAST["ctrl"] = "CTRL-BEFORE"
    fb_calls3 = []

    def _fb_should_not_run(h):
        fb_calls3.append(h)
        raise AssertionError("성공 경로에서 대체 수단이 불렸다")

    sleeps3 = []
    ok_f6, how_f6 = B._fast_focus_window(
        "메모장", None, None, sleeper=lambda s: sleeps3.append(s),
        activator=lambda h: (True, False), fallback=_fb_should_not_run)
    title88 = B.B._title_of(88) or "메모장"
    check("③ 성공 경로(뒤 창): 문구·120ms·ctrl 예전과 같음·대체 수단 안 부름",
          ok_f6 is True and how_f6 == f"{title88!r} 창으로 바꿈" and sleeps3 == [0.12]
          and fb_calls3 == [] and B.B._LAST.get("ctrl") == "CTRL-OK2"
          and fake_uia_ok2.handles == [88],
          f"{ok_f6} {how_f6} / sleeps={sleeps3} fb={fb_calls3}")
    # ③-2 이미 맨 앞: sleep 0 유지
    sys.modules["uiautomation"] = FakeUia("CTRL-OK3")
    sleeps4 = []
    ok_f7, how_f7 = B._fast_focus_window(
        "메모장", None, None, sleeper=lambda s: sleeps4.append(s),
        activator=lambda h: (True, True), fallback=_fb_should_not_run)
    check("③-2 이미 맨 앞 성공: sleep 0·대체 수단 안 부름",
          ok_f7 is True and sleeps4 == [] and fb_calls3 == [] and how_f7 == f"{title88!r} 창으로 바꿈",
          f"{ok_f7} {how_f7} / sleeps={sleeps4}")
finally:
    B.B.top_windows = real_tw2
    if real_auto_mod is None:
        sys.modules.pop("uiautomation", None)
    else:
        sys.modules["uiautomation"] = real_auto_mod
    if old_ctrl is not None:
        B.B._LAST["ctrl"] = old_ctrl
    elif "ctrl" in B.B._LAST:
        B.B._LAST.pop("ctrl", None)

# ④ run_action('focus') 경로: 실패가 실제로 ok=False 로 전달되는지(모의)
real_act_fg = B.activate_foreground
real_force_fg = B.force_foreground
real_tw3 = B.B.top_windows
real_pg3 = B.B._pyautogui
B.activate_foreground = lambda h: (False, False)
B.force_foreground = lambda h: False
B.B.top_windows = lambda n=12: [(88, "메모장 - 테스트")]
B.B._pyautogui = lambda: FakeG2() if "FakeG2" in globals() else object()
try:
    ra_ok, ra_how, _a_ms, _w_ms = B.run_action({"행동": "focus", "이름": "메모장"})
finally:
    B.activate_foreground = real_act_fg
    B.force_foreground = real_force_fg
    B.B.top_windows = real_tw3
    B.B._pyautogui = real_pg3
check("④ run_action focus 실패 → ok=False·'맨 앞 확인 실패'",
      ra_ok is False and "맨 앞 확인 실패" in ra_how, f"{ra_ok} {ra_how}")

print("== 18. type 빠르게(fast_type_text, 모의) ==")
events = []


class FakeG2:
    def __init__(self, fail_hotkey=False):
        self.fail_hotkey = fail_hotkey
        self.writes = []

    def hotkey(self, *k):
        if self.fail_hotkey:
            raise RuntimeError("hotkey 실패")
        events.append(("hotkey",) + k)

    def write(self, text, interval=0):
        events.append(("write", text, interval))
        self.writes.append(text)


def rec_sleep(s):
    events.append(("sleep", round(s, 4)))


how_t = B.fast_type_text("안녕하세요", g=FakeG2(), copy=lambda t: events.append(("copy", t)), sleeper=rec_sleep)
check("copy→30ms→ctrl+v→60ms→붙여넣기", how_t == "붙여넣기로 입력"
      and events == [("copy", "안녕하세요"), ("sleep", 0.03), ("hotkey", "ctrl", "v"), ("sleep", 0.06)], str(events))
events.clear()


def bad_copy(t):
    raise RuntimeError("클립보드 실패")


how_fb = B.fast_type_text("백업", g=FakeG2(), copy=bad_copy, sleeper=rec_sleep)
check("클립보드 실패 → 타이핑 폴백", how_fb == "타이핑으로 입력" and events == [("write", "백업", 0.03)], str(events))
t0 = time.perf_counter()
how_r = B.fast_type_text("빠름", g=FakeG2(), copy=lambda t: None)
dt_ft = time.perf_counter() - t0
check("실제 대기 0.09초 근처(원본 0.3초 아님)", how_r == "붙여넣기로 입력" and 0.08 <= dt_ft < 0.25, f"{int(dt_ft * 1000)}ms")

events.clear()
real_pg = B.B._pyautogui
real_pw = B.B.focused_is_password
real_fe = B.B.focus_editable
real_cc = B._clip_copy
fg3 = FakeG2()
B.B._pyautogui = lambda: fg3
B.B.focused_is_password = lambda: False
B.B.focus_editable = lambda: True
B._clip_copy = lambda t: events.append(("copy", t))
try:
    t0 = time.perf_counter()
    ok_ty, how_ty, a_ty, w_ty = B.run_action({"행동": "type", "텍스트": "안녕하세요"}, None, prefetch=True)
    dt_ty = time.perf_counter() - t0
    check("type(prefetch): 붙여넣기 경로·pause_type 없음·0.25초 안",
          ok_ty is True and "붙여넣기로 입력" in how_ty and w_ty == 0 and dt_ty < 0.25,
          f"{how_ty} wait={w_ty}ms 총 {int(dt_ty * 1000)}ms")
    ok_ty2, how_ty2, a_ty2, w_ty2 = B.run_action({"행동": "type", "텍스트": "안녕하세요"}, None, prefetch=False)
    check("type(prefetch=false): pause_type(100ms) 유지", ok_ty2 is True and "붙여넣기로 입력" in how_ty2 and w_ty2 >= 80,
          f"wait={w_ty2}ms")
finally:
    B.B._pyautogui = real_pg
    B.B.focused_is_password = real_pw
    B.B.focus_editable = real_fe
    B._clip_copy = real_cc

print("== 19. wait_change 새 기준·프리페치 대기 생략(모의) ==")
N_TH = 64 * 36
zeros = bytes(N_TH)


def ones(n):
    b = bytearray(N_TH)
    b[:n] = b"\x01" * n
    return bytes(b)


old_grab, old_mt = B.grab_image, B.make_thumb
B.make_thumb = lambda im: bytes(im)
try:
    jump = bytes([3]) * 921 + bytes(N_TH - 921)          # 차이 ≈ 1.199 (>= change_threshold 1.0)
    B.grab_image = lambda: jump
    t0 = time.perf_counter()
    B.wait_change(zeros, 0.05, 1.0)
    dt_j = time.perf_counter() - t0
    check("차이 1.2(>=1.0) → min_wait 50ms 뒤 바로 감지", 0.04 <= dt_j < 0.5, f"{int(dt_j * 1000)}ms")

    small = ones(int(N_TH * 0.7))                         # 차이 ≈ 0.70 (< 1.0 이지만 >= 0.5)
    seq_frames = iter([zeros, small, small])
    B.grab_image = lambda: next(seq_frames, small)
    t0 = time.perf_counter()
    B.wait_change(zeros, 0.0, 1.0)
    dt_s = time.perf_counter() - t0
    check("최근 두 장 차이 0.7(>=0.5) → timeout(1.0초) 안 기다리고 조기 종료", 0.03 <= dt_s < 0.5, f"{int(dt_s * 1000)}ms")

    B.grab_image = lambda: zeros
    t0 = time.perf_counter()
    B.wait_change(zeros, 0.0, 0.2)
    dt_z = time.perf_counter() - t0
    check("변화 없음 → timeout(0.2초) 근처까지 대기", dt_z >= 0.18, f"{int(dt_z * 1000)}ms")

    calls_mc = []
    real_mc = B.mouse_click
    B.mouse_click = lambda *a, **k: calls_mc.append(a)
    gcount = [0]

    def g_count():
        gcount[0] += 1
        return zeros

    old_dct = B.CFG.get("double_click_change_timeout")
    B.CFG["double_click_change_timeout"] = 0.4
    B.grab_image = g_count
    try:
        t0 = time.perf_counter()
        ok_p, _, a_p, w_p = B.run_action({"행동": "double_click_xy", "x": 10, "y": 10}, zeros, prefetch=True)
        dt_p = time.perf_counter() - t0
        check("prefetch=True: 최소 대기(0.2초)만·화면 폴링 0회",
              ok_p is True and gcount[0] == 0 and 0.18 <= dt_p < 0.6 and w_p >= 180,
              f"grab {gcount[0]}회 wait {w_p}ms 총 {int(dt_p * 1000)}ms")
        gcount[0] = 0
        t0 = time.perf_counter()
        ok_q, _, a_q, w_q = B.run_action({"행동": "double_click_xy", "x": 10, "y": 10}, zeros, prefetch=False)
        dt_q = time.perf_counter() - t0
        check("prefetch=False: wait_change 폴링(0.4초까지)",
              ok_q is True and gcount[0] > 0 and dt_q >= 0.35, f"grab {gcount[0]}회 총 {int(dt_q * 1000)}ms")
    finally:
        B.CFG["double_click_change_timeout"] = old_dct
        B.mouse_click = real_mc

    real_ra = B.run_action
    B.run_action = lambda a, prev_thumb=None, fast=False, prefetch=False: (True, "모의", 1, 0)
    wc_calls = [0]
    real_wc = B.wait_change
    B.wait_change = lambda *a, **k: wc_calls.__setitem__(0, wc_calls[0] + 1) or 0.0
    try:
        ok_sp, how_sp, _, w_sp = B.run_sequence(
            {"행동": "연속", "동작": [{"행동": "key", "키": "1"}, {"행동": "key", "키": "2"}]}, None, prefetch=True)
    finally:
        B.run_action = real_ra
        B.wait_change = real_wc
    check("연속 prefetch=True → 끝 wait_change 생략", ok_sp is True and wc_calls[0] == 0 and 40 <= w_sp <= 150,
          f"wait_change {wc_calls[0]}회, 대기 {w_sp}ms")
finally:
    B.grab_image = old_grab
    B.make_thumb = old_mt

print("== 20. 프리페치 흐름(모의 main) ==")


def run_mock_main(script, screens, prefetch_flag=True, cfg=None, argv=None, run_fn=None):
    """모의 main 실행. run_fn 을 주면 run_action 대신 그것을 쓴다(12차: 실패 가드 시험용)."""
    order = []
    waits = []
    prompts = []
    screens = list(screens)
    overrides = dict(cfg or {})
    overrides.setdefault("stream_mode", False)     # 5차: 기존 시험은 스트림 모드 꺼진 예전 흐름으로 돌린다
    old_cfg = {k: B.CFG.get(k) for k in overrides}

    def mock_capture():
        if not screens:
            raise AssertionError("capture 호출 과다")
        item = screens.pop(0)
        order.append(("cap", item[0]))
        return item

    class MockBrain:
        def __init__(self):
            self.model = "mock"
            self.base = "http://mock"
            self.lock = threading.Lock()
            self.calls = []
            self.replies = list(script)

        def ask(self, system, user_text, image_b64=None, frames=1, step=0, **kw):
            with self.lock:
                self.calls.append((user_text, image_b64, frames, step, system))
                order.append(("ask", image_b64))
                r = self.replies.pop(0)
            if r == "__없음__":
                raise AssertionError("ask 호출 과다")
            if isinstance(r, Exception):
                raise r
            return r

    holder = {}

    def make_brain():
        holder["brain"] = MockBrain()
        return holder["brain"]

    acts = []

    def fake_run(a, prev_thumb=None, fast=False, prefetch=False):
        acts.append((a.get("행동"), prefetch))
        order.append(("act", a.get("행동")))
        res = a.get("요약") if a.get("행동") == "done" else f"{a.get('행동')} 완료"
        return True, res, 2, 0

    names = ("capture", "Brain", "run_action", "build_user_prompt", "screen_size", "foreground_title",
             "wait_change")
    old = {k: getattr(B, k) for k in names}
    old_sew = B.B.start_esc_watcher
    old_pf = B.CFG.get("prefetch")
    old_sf = B.CFG.get("save_frames")
    old_timing = B.log_step_timing
    old_argv = sys.argv
    timings = []
    outp = io.StringIO()
    old_stdout = sys.stdout
    try:
        B.CFG["prefetch"] = prefetch_flag
        B.CFG["save_frames"] = False
        B.CFG.update(overrides)
        B.wait_change = lambda prev, min_wait, timeout: \
            waits.append((prev, round(float(min_wait), 3), round(float(timeout), 3))) or 0.0
        B.capture = mock_capture
        B.Brain = make_brain
        B.run_action = run_fn or fake_run

        def bub(goal, step, last, hist=None, size=None, fg_title="", frames=1, ages=None, inspect_note=None):
            prompts.append((frames, size))
            return f"step={step} last={last} hist={list(hist or [])}"

        B.build_user_prompt = bub
        B.screen_size = lambda: (1280, 720)
        B.foreground_title = lambda: ""
        B.B.start_esc_watcher = lambda: None

        def rec_timing(step, cap_ms, ai_ms, act_ms, wait_ms, total_ms=None, what="", extra=None):
            timings.append({"단계": step, "캡처_ms": cap_ms, "ai_ms": ai_ms, "행동_ms": act_ms,
                            "대기_ms": wait_ms, "what": what, "extra": extra})
            return {}

        B.log_step_timing = rec_timing
        sys.argv = list(argv) if argv else ["화면조작_빠름.py", "시험 목표"]
        sys.stdout = outp
        B.B.STOP.clear()
        rc = B.main()
    finally:
        sys.stdout = old_stdout
        sys.argv = old_argv
        for k, v in old.items():
            setattr(B, k, v)
        B.B.start_esc_watcher = old_sew
        B.CFG["prefetch"] = old_pf
        B.CFG["save_frames"] = old_sf
        for k, v in old_cfg.items():
            if v is None:
                B.CFG.pop(k, None)
            else:
                B.CFG[k] = v
        B.log_step_timing = old_timing
        B.B.STOP.clear()
    outs = [json.loads(x) for x in outp.getvalue().splitlines() if x.strip()]
    return rc, outs, holder["brain"].calls, order, acts, timings, waits, prompts


T0 = bytes(N_TH)
T_CHANGED = bytes([2]) * N_TH                            # T0 과 차이 2.0 (>= 1.0 → 바뀜)

# A) 화면 그대로 → 요청 때 보낸 응답 그대로 채택(재질문 없음) — 3차 흐름(prefetch_require_change=false)
rc_a, outs_a, calls_a, order_a, acts_a, tim_a, waits_a, prompts_a = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"끝"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
check("A. [3차 흐름] 화면 그대로 → 응답 채택(대장 요청 2번)", rc_a == 0 and len(calls_a) == 2, f"rc={rc_a} 요청 {len(calls_a)}번")
check("A. 동작 직후 캡처(IMG2)로 다음 단계(2) 요청",
      len(calls_a) == 2 and calls_a[1][1] == "IMG2" and "step=2" in calls_a[1][0] and "성공:" in calls_a[1][0],
      str(calls_a[1][0][:70]) if len(calls_a) > 1 else "")
check("A. 순서: cap→ask→act→cap(즉시)→ask→cap(확인)→act",
      [x[0] for x in order_a] == ["cap", "ask", "act", "cap", "ask", "cap", "act"], str(order_a))
check("A. run_action 에 prefetch=True 전달", acts_a == [("click_xy", True), ("done", True)], str(acts_a))
check("A. 완료 출력", bool(outs_a) and outs_a[-1].get("완료") is True and outs_a[-1].get("결과") == "끝",
      str(outs_a[-1] if outs_a else None))
t2a = [t for t in tim_a if t["단계"] == 2]
check("A. 2단계 로그: 재질문 0·프리페치_대기_ms·화면차이 0.0·프리페치_버림 False",
      bool(t2a) and t2a[0]["extra"] and t2a[0]["extra"].get("재질문") == 0
      and t2a[0]["extra"].get("프리페치_버림") is False
      and "프리페치_대기_ms" in t2a[0]["extra"] and t2a[0]["extra"].get("화면차이") == 0.0,
      str(t2a[0]["extra"] if t2a else None))
check("A. require_change=false → wait_change 호출 없음", waits_a == [], str(waits_a))

# B) 응답을 기다리는 사이 화면이 바뀜 → 그 응답은 버리고 새 캡처로 1회 재질문 — 3차 흐름(require_change=false)
rc_b, outs_b, calls_b, order_b, acts_b, tim_b, waits_b, prompts_b = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5),
     ('{"행동":"key","키":"x"}', 5),
     ('{"행동":"done","요약":"재질문 결과"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T_CHANGED)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
check("B. [3차 흐름] 화면 바뀜 → 새 캡처(IMG3)로 한 번 더 요청(총 3번)", rc_b == 0 and len(calls_b) == 3 and calls_b[2][1] == "IMG3",
      f"rc={rc_b} 요청 {len(calls_b)}번 이미지 {[c[1] for c in calls_b]}")
check("B. 재질문에도 2단계 정보(step=2·성공) 유지",
      len(calls_b) > 2 and "step=2" in calls_b[2][0] and "성공:" in calls_b[2][0], str(calls_b[2][0][:70]) if len(calls_b) > 2 else "")
check("B. prefetch 응답(key x)은 버리고 재질문 응답(done) 채택",
      acts_b == [("click_xy", True), ("done", True)] and bool(outs_b) and outs_b[-1].get("결과") == "재질문 결과",
      f"{acts_b} / {outs_b[-1] if outs_b else None}")
t2b = [t for t in tim_b if t["단계"] == 2]
check("B. 2단계 로그: 재질문 1·화면차이 2.0",
      bool(t2b) and t2b[0]["extra"] and t2b[0]["extra"].get("재질문") == 1
      and abs(float(t2b[0]["extra"].get("화면차이", 0)) - 2.0) < 0.01, str(t2b[0]["extra"] if t2b else None))
check("B. 순서에 재질문 ask(IMG3)가 포함",
      [x[0] for x in order_b] == ["cap", "ask", "act", "cap", "ask", "cap", "ask", "act"], str(order_b))
same_b, diff_b = B.prefetch_adopt(T0, T_CHANGED)
same_c, diff_c = B.prefetch_adopt(T0, T0)
check("prefetch_adopt: 같은 썸네일 → 채택", same_c is True and diff_c == 0.0, f"{same_c} {diff_c}")
check("prefetch_adopt: 바뀐 썸네일 → 재질문", same_b is False and abs(diff_b - 2.0) < 0.01, f"{same_b} {diff_b}")

# C) prefetch=false → 예전 흐름(단계마다 캡처→요청, 동작 뒤 추가 캡처 없음)
rc_c, outs_c, calls_c, order_c, acts_c, tim_c, waits_c, prompts_c = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"예전 흐름"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False)
check("C. prefetch=false → 단계마다 1장씩(캡처 2·요청 2)",
      rc_c == 0 and len(calls_c) == 2 and len(order_c) == 6
      and [x[0] for x in order_c] == ["cap", "ask", "act", "cap", "ask", "act"], str(order_c))
check("C. prefetch=false → run_action 에 prefetch=False", acts_c == [("click_xy", False), ("done", False)], str(acts_c))
check("C. prefetch=false → 완료 출력", bool(outs_c) and outs_c[-1].get("완료") is True and outs_c[-1].get("결과") == "예전 흐름",
      str(outs_c[-1] if outs_c else None))
check("C. prefetch=false → 단계시간에 프리페치 기록 없음", all(t["extra"] is None for t in tim_c),
      str([t["extra"] for t in tim_c]))
check("C. prefetch=false → wait_change(프리페치용) 호출 없음", waits_c == [], str(waits_c))

print("== 21. 4차 프리페치 — 바뀐 화면일 때만 채택(모의 main) ==")
T_SMALL = bytes([1]) * 1613 + bytes(N_TH - 1613)        # T0 과 차이 ≈ 0.70 (< change_threshold 1.0)
ch_s, d_s = B.prefetch_screen_changed(T_CHANGED, T0)
ch_0, d_0 = B.prefetch_screen_changed(T0, T0)
ch_sm, d_sm = B.prefetch_screen_changed(T_SMALL, T0)
ch_n, d_n = B.prefetch_screen_changed(None, T0)
check("prefetch_screen_changed: 차이 2.0(>=1.0) → 바뀜", ch_s is True and abs(d_s - 2.0) < 0.01, f"{ch_s} {d_s:.2f}")
check("prefetch_screen_changed: 차이 0.0 → 안 바뀜", ch_0 is False and d_0 == 0.0, f"{ch_0} {d_0}")
check("prefetch_screen_changed: 차이 0.7(<1.0) → 안 바뀜", ch_sm is False and abs(d_sm - 0.7) < 0.01, f"{ch_sm} {d_sm:.2f}")
check("prefetch_screen_changed: 캡처 없음 → 예전처럼 바뀜으로", ch_n is True, str(ch_n))

# ① 요청_thumb == 이전_thumb(변화 없음) → 프리페치 응답 버리고 wait_change 뒤 동기 질문
rc_1, outs_1, calls_1, order_1, acts_1, tim_1, waits_1, prompts_1 = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5),
     ('{"행동":"key","키":"x"}', 5),                        # 옛 화면에 대한 프리페치 응답 → 버려야 함
     ('{"행동":"done","요약":"동기 질문 결과"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T_CHANGED)], prefetch_flag=True)
check("① 변화 없음 → 프리페치 응답 버리고 동기 질문(done 채택, 대장 요청 3번)",
      rc_1 == 0 and len(calls_1) == 3 and acts_1 == [("click_xy", True), ("done", True)]
      and bool(outs_1) and outs_1[-1].get("결과") == "동기 질문 결과",
      f"rc={rc_1} 요청 {len(calls_1)}번 acts={acts_1} 결과={outs_1[-1] if outs_1 else None}")
check("① 순서: cap→ask→act→cap(즉시)→[옛 응답 버림]→cap(새 화면)→ask(동기)→act",
      [x[0] for x in order_1] == ["cap", "ask", "act", "cap", "ask", "cap", "ask", "act"], str(order_1))
check("① 동기 질문은 새로 캡처한 IMG3·2단계 정보(step=2·성공)로",
      len(calls_1) == 3 and calls_1[2][1] == "IMG3" and "step=2" in calls_1[2][0] and "성공:" in calls_1[2][0],
      str(calls_1[2][0][:70]) if len(calls_1) > 2 else "")
check("① wait_change(이전_thumb, 0, 0.8초) 1번 호출", waits_1 == [(T0, 0.0, 0.8)], str(waits_1))
t2_1 = [t for t in tim_1 if t["단계"] == 2]
e1 = t2_1[0]["extra"] if t2_1 else None
check("① 2단계 로그: 프리페치_버림 True·재질문 0·화면변화 0.0·화면차이 2.0·프리페치_대기_ms",
      bool(e1) and e1.get("프리페치_버림") is True and e1.get("재질문") == 0
      and e1.get("화면변화") == 0.0 and abs(float(e1.get("화면차이", -1)) - 2.0) < 0.01
      and "프리페치_대기_ms" in e1, str(e1))

# ①b 조금만 바뀐 화면(차이 0.7 < 1.0)도 아직 안 바뀐 것으로 보고 프리페치 버림
rc_1b, outs_1b, calls_1b, order_1b, acts_1b, tim_1b, waits_1b, prompts_1b = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5),
     ('{"행동":"key","키":"y"}', 5),
     ('{"행동":"done","요약":"작은 변화도 동기"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T_SMALL), ("IMG3", 7, T_CHANGED)], prefetch_flag=True)
e1b = ([t for t in tim_1b if t["단계"] == 2] or [{}])[0].get("extra")
check("①b 차이 0.7(<1.0) → 프리페치 버림·동기 질문",
      rc_1b == 0 and acts_1b == [("click_xy", True), ("done", True)] and outs_1b[-1].get("결과") == "작은 변화도 동기"
      and waits_1b == [(T0, 0.0, 0.8)] and bool(e1b) and e1b.get("프리페치_버림") is True
      and abs(float(e1b.get("화면변화", -1)) - 0.7) < 0.01, str(e1b))

# ② 요청_thumb 이 이전_thumb 과 충분히 다름 → 프리페치 응답 채택(재질문·wait_change 없음)
rc_2, outs_2, calls_2, order_2, acts_2, tim_2, waits_2, prompts_2 = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"채택 결과"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T_CHANGED), ("IMG3", 7, T_CHANGED)], prefetch_flag=True)
check("② 바뀐 화면(차이 2.0) → 프리페치 응답 채택(대장 요청 2번·wait_change 0번)",
      rc_2 == 0 and len(calls_2) == 2 and [c[1] for c in calls_2] == ["IMG1", "IMG2"]
      and acts_2 == [("click_xy", True), ("done", True)] and outs_2[-1].get("결과") == "채택 결과"
      and waits_2 == [], f"요청 {len(calls_2)}번 waits={waits_2} acts={acts_2}")
check("② 순서: cap→ask→act→cap(즉시)→ask→cap(확인)→act",
      [x[0] for x in order_2] == ["cap", "ask", "act", "cap", "ask", "cap", "act"], str(order_2))
e2 = ([t for t in tim_2 if t["단계"] == 2] or [{}])[0].get("extra")
check("② 2단계 로그: 프리페치_버림 False·재질문 0·화면변화 2.0·화면차이 0.0",
      bool(e2) and e2.get("프리페치_버림") is False and e2.get("재질문") == 0
      and abs(float(e2.get("화면변화", -1)) - 2.0) < 0.01 and e2.get("화면차이") == 0.0, str(e2))

# ③ 바뀐 화면으로 프리페치 후보 → 응답 뒤 또 바뀜 → 응답 버리고 새 캡처로 재질문(1회)
rc_3, outs_3, calls_3, order_3, acts_3, tim_3, waits_3, prompts_3 = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5),
     ('{"행동":"key","키":"x"}', 5),
     ('{"행동":"done","요약":"재질문 채택"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T_CHANGED), ("IMG3", 7, T0)], prefetch_flag=True)
check("③ 응답 뒤 또 바뀜 → 재질문(대장 요청 3번·IMG3 사용·wait_change 0번)",
      rc_3 == 0 and len(calls_3) == 3 and calls_3[2][1] == "IMG3"
      and acts_3 == [("click_xy", True), ("done", True)] and outs_3[-1].get("결과") == "재질문 채택"
      and waits_3 == [], f"요청 {len(calls_3)}번 waits={waits_3} acts={acts_3}")
check("③ 순서: cap→ask→act→cap(즉시)→ask→cap(확인)→ask(재질문)→act",
      [x[0] for x in order_3] == ["cap", "ask", "act", "cap", "ask", "cap", "ask", "act"], str(order_3))
e3 = ([t for t in tim_3 if t["단계"] == 2] or [{}])[0].get("extra")
check("③ 2단계 로그: 프리페치_버림 False·재질문 1·화면변화 2.0·화면차이 2.0",
      bool(e3) and e3.get("프리페치_버림") is False and e3.get("재질문") == 1
      and abs(float(e3.get("화면변화", -1)) - 2.0) < 0.01
      and abs(float(e3.get("화면차이", -1)) - 2.0) < 0.01, str(e3))

# ⑦ 실제 사고 재현(모의): 연속[type ' 안녕하세요'] 직후 옛 화면으로 프리페치 → 응답은 '또 입력' → 버림
rc_7, outs_7, calls_7, order_7, acts_7, tim_7, waits_7, prompts_7 = run_mock_main(
    [('{"행동":"연속","동작":[{"행동":"key","키":"end"},{"행동":"type","텍스트":" 안녕하세요"}]}', 5),
     ('{"행동":"연속","동작":[{"행동":"type","텍스트":"안녕하세요"},{"행동":"key","키":"enter"}]}', 5),  # 옛 화면 답(중복)
     ('{"행동":"done","요약":"한 번만 입력됨"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T_CHANGED)], prefetch_flag=True)
check("⑦ 메모장 중복 입력 재현 → 옛 화면 프리페치 응답 버리고 동기 질문으로 done(중복 없음)",
      rc_7 == 0 and acts_7 == [("연속", True), ("done", True)]
      and outs_7[-1].get("결과") == "한 번만 입력됨" and waits_7 == [(T0, 0.0, 0.8)],
      f"acts={acts_7} 결과={outs_7[-1] if outs_7 else None} waits={waits_7}")

# 21b. 4차 안전장치(선택⑤) — 직전 type 과 같은 글자를 또 type 하려는데 화면이 그대로면 다시 질문
check("action_typed_texts: type", B.action_typed_texts({"행동": "type", "텍스트": "안녕"}) == ["안녕"])
check("action_typed_texts: 연속 안 type",
      B.action_typed_texts({"행동": "연속", "동작": [{"행동": "key", "키": "end"},
                                                  {"행동": "type", "텍스트": " 안녕하세요"}]}) == [" 안녕하세요"])
check("action_typed_texts: 클릭은 없음", B.action_typed_texts({"행동": "click_xy", "x": 1, "y": 2}) == [])
check("same_typed_text: 앞 공백 무시", B.same_typed_text(" 안녕하세요", "안녕하세요") is True
      and B.same_typed_text("안녕", "잘가") is False)
check("repeats_typed_text: 같은 글자 잡음",
      B.repeats_typed_text({"행동": "연속", "동작": [{"행동": "type", "텍스트": "안녕하세요"}]},
                           ["안녕하세요"]) == "안녕하세요")
check("repeats_typed_text: 다른 글자는 통과",
      B.repeats_typed_text({"행동": "type", "텍스트": "다른말"}, ["안녕하세요"]) == "")

# ④ 같은 글자 재입력 + 화면 그대로(차이 0) → wait_change 뒤 새 캡처로 재질문
rc_4, outs_4, calls_4, order_4, acts_4, tim_4, waits_4, prompts_4 = run_mock_main(
    [('{"행동":"type","텍스트":"안녕하세요"}', 5),
     ('{"행동":"연속","동작":[{"행동":"type","텍스트":" 안녕하세요"},{"행동":"key","키":"enter"}]}', 5),
     ('{"행동":"done","요약":"안전장치 결과"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0), ("IMG4", 8, T_CHANGED)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
check("④ 같은 글자 또 type + 화면 그대로 → 기다렸다 새 캡처(IMG4)로 재질문·결과 채택",
      rc_4 == 0 and len(calls_4) == 3 and calls_4[2][1] == "IMG4"
      and [x[0] for x in order_4] == ["cap", "ask", "act", "cap", "ask", "cap", "cap", "ask", "act"]
      and acts_4 == [("type", True), ("done", True)] and outs_4[-1].get("결과") == "안전장치 결과"
      and waits_4 == [(T0, 0.0, 0.8)],
      f"요청 {len(calls_4)}번 이미지 {[c[1] for c in calls_4]} order={order_4} acts={acts_4} waits={waits_4}")
e4 = ([t for t in tim_4 if t["단계"] == 2] or [{}])[0].get("extra")
check("④ 2단계 로그: 같은글자_재질문 1·기다림 기록",
      bool(e4) and e4.get("같은글자_재질문") == 1 and "같은글자_기다림_ms" in e4, str(e4))

# ⑤ 같은 글자 재입력이지만 화면이 직전과 다름(차이 2.0) → 그대로 허용(재질문 없음)
rc_5, outs_5, calls_5, order_5, acts_5, tim_5, waits_5, prompts_5 = run_mock_main(
    [('{"행동":"type","텍스트":"안녕하세요"}', 5),
     ('{"행동":"연속","동작":[{"행동":"type","텍스트":"안녕하세요"},{"행동":"key","키":"enter"}]}', 5),
     ('{"행동":"done","요약":"화면 바뀜이라 허용"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T_CHANGED), ("IMG3", 7, T_CHANGED),
     ("IMG4", 7, T_CHANGED), ("IMG5", 7, T_CHANGED)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
e5 = ([t for t in tim_5 if t["단계"] == 2] or [{}])[0].get("extra")
check("⑤ 화면이 바뀌었으면 같은 글자 type 허용(재질문 없음·wait_change 0번)",
      rc_5 == 0 and [a[0] for a in acts_5] == ["type", "연속", "done"]
      and outs_5[-1].get("결과") == "화면 바뀜이라 허용" and waits_5 == []
      and not (e5 and e5.get("같은글자_재질문")), f"acts={acts_5} waits={waits_5} extra={e5}")

# ⑥ 다른 글자 type + 화면 그대로 → 안전장치 해당 없음(재질문 없음)
rc_6, outs_6, calls_6, order_6, acts_6, tim_6, waits_6, prompts_6 = run_mock_main(
    [('{"행동":"type","텍스트":"안녕하세요"}', 5),
     ('{"행동":"type","텍스트":"다른말"}', 5),
     ('{"행동":"done","요약":"다른 글자는 허용"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0), ("IMG4", 7, T0), ("IMG5", 7, T0)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
e6 = ([t for t in tim_6 if t["단계"] == 2] or [{}])[0].get("extra")
check("⑥ 다른 글자는 화면 그대로여도 허용(재질문 없음·wait_change 0번)",
      rc_6 == 0 and [a[0] for a in acts_6] == ["type", "type", "done"]
      and outs_6[-1].get("결과") == "다른 글자는 허용" and waits_6 == []
      and not (e6 and e6.get("같은글자_재질문")), f"acts={acts_6} waits={waits_6} extra={e6}")

def log_lines():
    return B.LOG.path.read_text(encoding="utf-8").splitlines() if B.LOG.path.exists() else []


def log_recs(n0):
    out = []
    for x in log_lines()[n0:]:
        try:
            out.append(json.loads(x))
        except Exception:          # 빈 줄·깨진 줄은 건너뛴다
            pass
    return out


print("== 22. 5차 설정값(stream) ==")
want5 = {"stream_fps": 8, "stream_frames": 4, "stream_ring": 8}
check("CFG stream_mode is True", B.CFG.get("stream_mode") is True, str(B.CFG.get("stream_mode")))
for k, v in want5.items():
    check(f"CFG {k}={v}", B.CFG.get(k) == v, str(B.CFG.get(k)))
old_cp22 = B.CONFIG_PATH
B.CONFIG_PATH = HERE / "__없는_설정_시험__.json"
defaults22 = B.load_config()
B.CONFIG_PATH = old_cp22
check("코드 기본값 stream_mode is True", defaults22.get("stream_mode") is True, str(defaults22.get("stream_mode")))
for k, v in want5.items():
    check(f"코드 기본값 {k}={v}", defaults22.get(k) == v, str(defaults22.get(k)))
cfgf22 = json.loads((HERE / "config_빠름.json").read_text(encoding="utf-8"))
check("config_빠름.json stream_mode is True", cfgf22.get("stream_mode") is True, str(cfgf22.get("stream_mode")))
for k, v in want5.items():
    check(f"config_빠름.json {k}={v}", cfgf22.get(k) == v, str(cfgf22.get(k)))

print("== 23. 링 버퍼(FrameRing)·프레임 인코딩 ==")
ring23 = B.FrameRing(8)
for i in range(12):
    ring23.push(f"B{i}", bytes([i % 256]) * 16, w=64, h=36, ts=1000.0 + i)
check("12장 push → len 8", len(ring23) == 8, str(len(ring23)))
check("total_pushed=12", ring23.total_pushed == 12, str(ring23.total_pushed))
snap23 = ring23.snapshot()
check("snapshot 오래된→최신(seq 5..12)", [f["b64"] for f in snap23] == [f"B{i}" for i in range(4, 12)]
      and [f["seq"] for f in snap23] == list(range(5, 13)),
      str([f["b64"] for f in snap23]))
check("snapshot[-1] == latest()", snap23[-1]["seq"] == ring23.latest()["seq"])
s423 = ring23.snapshot(4)
check("snapshot(4) = 마지막 4장", [f["b64"] for f in s423] == ["B8", "B9", "B10", "B11"],
      str([f["b64"] for f in s423]))
seqs23 = [f["seq"] for f in snap23]
check("seq 오름차순·중복 없음", seqs23 == sorted(seqs23) and len(set(seqs23)) == len(seqs23), str(seqs23))
check("maxlen=8 유지", ring23.maxlen == 8 and len(ring23) == 8)
check("last_seq=12", ring23.last_seq() == 12, str(ring23.last_seq()))
ring23.clear()
check("clear 후 0", len(ring23) == 0 and ring23.snapshot() == [] and ring23.latest() is None)
r423 = B.FrameRing(4)
for i in range(6):
    r423.push(f"X{i}")
check("링 크기 4도 동일", len(r423) == 4 and [f["b64"] for f in r423.snapshot()] == ["X2", "X3", "X4", "X5"],
      str([f["b64"] for f in r423.snapshot()]))
rw23 = B.ring_wait_frame(r423, after_seq=6, timeout=0.03)
check("ring_wait_frame: 새 프레임 없음 → 타임아웃 후 최신", rw23 is not None and rw23["seq"] == r423.last_seq(),
      str(rw23 and rw23["seq"]))
im23 = Image.new("RGB", (1280, 720), (200, 30, 30))
b6423, th23, w23, h23 = B.encode_stream_frame(im23)
raw23 = base64.b64decode(b6423)
im23b = Image.open(io.BytesIO(raw23))
check("프레임 = JPEG 640x360", raw23[:2] == b"\xff\xd8" and im23b.size == (640, 360) and (w23, h23) == (640, 360),
      f"{im23b.size} ({w23},{h23})")
check("thumb = 64*36 바이트", len(th23) == 64 * 36, str(len(th23)))
b64q23, _, wq23, hq23 = B.encode_stream_frame(im23, quality=90)
check("quality 인자 차이", b64q23 != b6423 and (wq23, hq23) == (640, 360))
b64w23, _, ww23, hw23 = B.encode_stream_frame(im23, width=320)
check("width 인자(320폭)", (ww23, hw23) == (320, 180), f"({ww23},{hw23})")

print("== 24. 도는 캡처 스레드(StreamCapturer, 모의 grabber) ==")
im24 = Image.new("RGB", (1280, 720), (10, 120, 200))
ring24 = B.FrameRing(4)
cap24 = B.StreamCapturer(ring24, fps=20, grabber=lambda: im24)
check("interval = 1/20", abs(cap24.interval - 0.05) < 1e-9, str(cap24.interval))
cap24.start()
check("시작 뒤 is_alive", cap24.is_alive() is True)
time.sleep(0.5)
cap24.stop()
check("stop 뒤 is_alive False", cap24.is_alive() is False)
check("10차 변화 게이트: 같은 화면이면 등록이 크게 줄어듦", 2 <= cap24.frames <= 4,
      f"등록 {cap24.frames}/캡처 {cap24.captured} (게이트 전이면 0.5초에 약 10장)")
check("그래도 캡처 자체는 요청 속도대로 계속 됨", cap24.captured >= 8, f"캡처 {cap24.captured}")
check("10차: 게이트가 같은 화면을 버림(dropped)", cap24.dropped >= 3, f"버림 {cap24.dropped}")
check("errors == 0", cap24.errors == 0, str(cap24.errors))
check("링에 들어간 수는 상한(4) 이하", 1 <= len(ring24) <= 4, str(len(ring24)))
fr24 = ring24.snapshot()
sq24 = [f["seq"] for f in fr24]
check("프레임 seq 증가·마지막이 최신", sq24 == sorted(sq24) and fr24[-1]["seq"] == ring24.latest()["seq"], str(sq24))
check("인코딩 통계", cap24.avg_encode_ms() >= 0 and cap24.enc_ms_max >= 0 and cap24.period_ms_max >= 0,
      f"avg={cap24.avg_encode_ms():.1f} max={cap24.enc_ms_max:.1f} 간격최대={cap24.period_ms_max:.1f}")
ring24b = B.FrameRing(4)
cap24b = B.StreamCapturer(ring24b, fps=20, grabber=lambda: None)
cap24b.start()
time.sleep(0.35)
check("실패 grabber → errors 증가", cap24b.errors >= 3, str(cap24b.errors))
check("실패 중에도 스레드 계속 삶", cap24b.is_alive() is True)
check("실패 중 링 비어 있음·frames 0", len(ring24b) == 0 and cap24b.frames == 0)
cap24b.stop()
check("실패 캡처도 stop 으로 끝", cap24b.is_alive() is False)

print("== 25. user 프롬프트(프레임 순서·크기)·build_body ==")
fn25 = B.frame_order_note(4)
check("frame_order_note 문구", fn25.startswith("사진 순서:") and "3프레임 전 화면" in fn25
      and "4)은 지금 화면(마지막)" in fn25 and "좌표는 **마지막 사진** 기준." in fn25, fn25)
old_ub25 = B.CFG.get("uia_buttons")
B.CFG["uia_buttons"] = False
p425 = B.build_user_prompt("목표", 3, "직전", ["요약1"], size=(640, 360), frames=4)
check("4장: '사진 순서' 있음", "사진 순서" in p425)
check("4장: '지금 화면(마지막)' 있음", "지금 화면(마지막)" in p425)
check("4장: '마지막 사진 기준'(볼드 제거)", "마지막 사진 기준" in p425.replace("**", ""))
check("4장: '가로 640 세로 360'", "가로 640 세로 360" in p425)
p125 = B.build_user_prompt("목표", 3, "직전", size=(640, 360))
check("1장(기본): '사진 순서' 없음", "사진 순서" not in p125)
check("1장(기본): '(좌표는 모두 이 사진 기준)'", "(좌표는 모두 이 사진 기준)" in p125)
p1b25 = B.build_user_prompt("목표", 3, "직전", size=(640, 360), frames=1)
check("1장: frames=1 키워드도 동일", p1b25 == p125)
real_bh25 = B.buttons_hint
B.buttons_hint = lambda maxn=40: "누를 수 있는 버튼(이름(중심x,중심y), UIA 실측): 저장(100,200) 닫기(300,40)"
B.CFG["uia_buttons"] = True
try:
    p4b25 = B.build_user_prompt("목표", 1, "직전", size=(640, 360), frames=4)
    p1c25 = B.build_user_prompt("목표", 1, "직전", size=(640, 360), frames=1)
    check("버튼 힌트 포함(4장)", "저장(100,200)" in p4b25 and "닫기(300,40)" in p4b25)
    check("버튼 힌트 포함(1장)", "저장(100,200)" in p1c25 and "닫기(300,40)" in p1c25)
finally:
    B.buttons_hint = real_bh25
    if old_ub25 is None:
        B.CFG.pop("uia_buttons", None)
    else:
        B.CFG["uia_buttons"] = old_ub25
brain25 = B.Brain()
body425 = brain25.build_body("S", "질문", ["QUJD", "REVF", "R0hK", "LENO"], stream=True)
c425 = body425["messages"][1]["content"]
check("4장 → user content 길이 5", isinstance(c425, list) and len(c425) == 5, str(len(c425) if isinstance(c425, list) else c425))
check("첫 번째 = 텍스트", isinstance(c425, list) and c425[0] == {"type": "text", "text": "질문"})
check("image_url 순서 그대로", isinstance(c425, list)
      and [c["image_url"]["url"] for c in c425[1:]] == [f"data:image/jpeg;base64,{x}" for x in ("QUJD", "REVF", "R0hK", "LENO")])
body125 = brain25.build_body("S", "질문", "QUJD")
check("단일 문자열 → content 길이 2", isinstance(body125["messages"][1]["content"], list)
      and len(body125["messages"][1]["content"]) == 2)
check("stream 기본 False", body125.get("stream") is False, str(body125.get("stream")))
check("stream=True 지정", body425.get("stream") is True)
check("images_arg: 0장 None", B.images_arg([]) is None and B.images_arg(None) is None)
check("images_arg: 1장 문자열", B.images_arg(["A"]) == "A")
check("images_arg: 여러 장 목록", B.images_arg(["A", "B"]) == ["A", "B"])

print("== 26. SSE 스트림 응답(로컬 서버, 조기 반환·폴백) ==")
import http.server

SSE_P0 = '{"행동":"click_xy","x":12,'
SSE_P1 = '"y":34,"말":"누릅니다"}'
SSE_P2 = ' 뒤 문장 TRAILING'
SSE_STATE = {"mode": "stream", "plain": '{"행동":"done","요약":"폴백"}'}
SSE_REQ = []


class SSEHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def handle_error(self, request, client_address):
        pass

    def _sse_line(self, piece):
        return ("data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}, ensure_ascii=False) + "\n\n").encode("utf-8")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:                                         # noqa: BLE001
            body = {}
        SSE_REQ.append(body)
        mode = SSE_STATE["mode"]
        is_stream = bool(body.get("stream"))
        if is_stream and mode == "stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            w = self.wfile
            w.write(self._sse_line(SSE_P0))
            w.flush()
            w.write(self._sse_line(SSE_P1))                       # 여기서 JSON 이 닫힌다
            w.flush()
            time.sleep(0.6)                                       # 클라이언트는 기다리면 안 된다
            try:
                w.write(self._sse_line(SSE_P2))
                w.write(b"data: [DONE]\n\n")
                w.flush()
            except Exception:                                     # noqa: BLE001
                pass                                              # 클라이언트가 먼저 닫음
        elif is_stream and mode == "empty":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif is_stream and mode == "err500":
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            data = json.dumps({"choices": [{"message": {"content": SSE_STATE["plain"]}}]},
                              ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


srv26 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SSEHandler)
srv26.daemon_threads = True
port26 = srv26.server_address[1]
threading.Thread(target=srv26.serve_forever, daemon=True).start()
old_url26 = B.CFG["base_url"]
B.CFG["base_url"] = f"http://127.0.0.1:{port26}/v1"
brain26 = B.Brain()
SSE_STATE["mode"] = "stream"
SSE_REQ.clear()
n026 = len(log_lines())
t026 = time.perf_counter()
txt26, ms26 = brain26.ask(B.SYSTEM, "질문", ["QUJD", "REVF"], frames=4, step=77)
wall26 = int((time.perf_counter() - t026) * 1000)
check("26. 조기 반환: TRAILING 없음", txt26.strip() != "" and "TRAILING" not in txt26, txt26[:50])
check("26. 벽시계 < 500ms(뒤 0.6초 안 기다림)", wall26 < 500, f"실측 {wall26}ms / 요청 {ms26}ms")
check("26. 서버가 받은 body stream=True", bool(SSE_REQ) and SSE_REQ[-1].get("stream") is True,
      str(SSE_REQ[-1].get("stream")) if SSE_REQ else "")
check("26. 서버가 받은 body reasoning_effort=none", bool(SSE_REQ) and SSE_REQ[-1].get("reasoning_effort") == "none")
c26 = SSE_REQ[-1]["messages"][1]["content"] if SSE_REQ and isinstance(SSE_REQ[-1]["messages"][1]["content"], list) else []
check("26. image_url 2개(순서대로)", [c["image_url"]["url"] for c in c26[1:]] ==
      ["data:image/jpeg;base64,QUJD", "data:image/jpeg;base64,REVF"], str(c26)[:80])
check("26. 조각 누적: 닫히기 전 None", B.extract_action_json(SSE_P0) is None)
full26 = SSE_P0 + SSE_P1
d26 = B.extract_action_json(full26)
check("26. '}' 온 순간 dict(행동·x·y·말)", bool(d26) and d26.get("행동") == "click_xy"
      and d26.get("x") == 12 and d26.get("y") == 34 and d26.get("말") == "누릅니다", str(d26))
pa26 = B.B.parse_action(full26)
check("26. B.parse_action 같은 결과", bool(pa26) and pa26.get("행동") == "click_xy"
      and pa26.get("x") == 12 and pa26.get("y") == 34)
dc26 = B.extract_action_json("```json\n" + full26 + "\n```")
check("26. 코드펜스 포함도 파싱", bool(dc26) and dc26.get("행동") == "click_xy")
dd26 = B.extract_action_json("설명 글자 " + full26 + " 끝")
check("26. 앞 설명 있어도 파싱", bool(dd26) and dd26.get("행동") == "click_xy")
new26 = log_recs(n026)
st26 = [r for r in new26 if r.get("종류") == "스트림"]
check("26. 스트림 로그 1줄", len(st26) == 1, str(new26)[:120])
e26 = st26[0] if st26 else {}
check("26. 로그 단계77·프레임수4", e26.get("단계") == 77 and e26.get("프레임수") == 4, str(e26))
check("26. 첫토큰_ms 있음·>=0", "첫토큰_ms" in e26 and int(e26.get("첫토큰_ms", -1)) >= 0, str(e26.get("첫토큰_ms")))
check("26. 완성_ms <= 벽시계+여유", int(e26.get("완성_ms", 1 << 30)) <= wall26 + 150,
      f"완성 {e26.get('완성_ms')} / 벽시계 {wall26}")
check("26. 조기완료 True·폴백 False", e26.get("조기완료") is True and e26.get("폴백") is False)
SSE_STATE["mode"] = "empty"
SSE_REQ.clear()
n026b = len(log_lines())
txtf26, _ = brain26.ask(B.SYSTEM, "질문", "QUJD", frames=1, step=78)
check("26. 빈 SSE → 폴백 응답에 '폴백'", "폴백" in txtf26, txtf26[:40])
stf26 = [r for r in log_recs(n026b) if r.get("종류") == "스트림"]
check("26. 폴백 로그(폴백 True)", bool(stf26) and stf26[-1].get("폴백") is True and stf26[-1].get("단계") == 78,
      str(stf26[-1]) if stf26 else "")
SSE_STATE["mode"] = "err500"
n026c = len(log_lines())
txt526, _ = brain26.ask(B.SYSTEM, "질문", "QUJD", frames=1, step=79)
check("26. SSE 500 오류 → 폴백", "폴백" in txt526, txt526[:40])
st526 = [r for r in log_recs(n026c) if r.get("종류") == "스트림"]
check("26. 500 폴백 로그(폴백 True)", bool(st526) and st526[-1].get("폴백") is True)
SSE_STATE["mode"] = "plain"
old_sm26 = B.CFG["stream_mode"]
B.CFG["stream_mode"] = False
SSE_REQ.clear()
n026d = len(log_lines())
brain26.ask(B.SYSTEM, "질문", "QUJD", frames=1, step=80)
check("26. stream_mode false → body stream False", bool(SSE_REQ) and SSE_REQ[-1].get("stream") is False,
      str(SSE_REQ[-1].get("stream")) if SSE_REQ else "")
check("26. stream_mode false → 스트림 로그 없음",
      not any(r.get("종류") == "스트림" for r in log_recs(n026d)))
SSE_REQ.clear()
brain26.ask(B.SYSTEM, "질문", "QUJD", frames=1, step=81, stream=False)
check("26. stream=False 인자도 비스트림", bool(SSE_REQ) and SSE_REQ[-1].get("stream") is False)
B.CFG["stream_mode"] = old_sm26
B.CFG["base_url"] = old_url26
srv26.shutdown()
srv26.server_close()
check("26. 서버 shutdown/close", True, f"포트 {port26}")

print("== 27. stream_mode=false 흐름(비스트림) ==")


class CountBrain(B.Brain):
    def __init__(self):
        super().__init__()
        self.stream_calls = 0
        self.bodies = []

    def _stream_post(self, body):
        self.stream_calls += 1
        return "", 0, 0, False

    def _post(self, body):
        self.bodies.append(json.loads(json.dumps(body)))
        return '{"행동":"done","요약":"모의27"}', 7


old_sm27 = B.CFG["stream_mode"]
B.CFG["stream_mode"] = False
n027 = len(log_lines())
cb27 = CountBrain()
txt27, ms27 = cb27.ask("S", "질문", "QUJD", frames=2, step=9)
check("27. _stream_post 안 불림", cb27.stream_calls == 0, str(cb27.stream_calls))
check("27. 요청 body stream False", cb27.bodies and cb27.bodies[-1].get("stream") is False)
check("27. 스트림 로그 없음", not any(r.get("종류") == "스트림" for r in log_recs(n027)))
cb27b = CountBrain()
cb27b.ask("S", "질문", "QUJD", stream=True)
check("27. stream=True 인자면 _stream_post 호출", cb27b.stream_calls == 1, str(cb27b.stream_calls))
B.CFG["stream_mode"] = old_sm27
rc27, outs27, calls27, order27, acts27, tim27, waits27, prompts27 = run_mock_main(
    [('{"행동":"click_xy","x":1,"y":2}', 5), ('{"행동":"done","요약":"모의27 흐름"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0)], prefetch_flag=True,
    cfg={"prefetch_require_change": False})
check("27. 모의 main: 사진 1장(문자열)·frames=1",
      rc27 == 0 and len(calls27) == 2 and all(isinstance(c[1], str) and c[2] == 1 for c in calls27),
      str([(c[1], c[2], c[3]) for c in calls27]))
check("27. 모의 main: build_user_prompt frames=1 기록", bool(prompts27) and all(p[0] == 1 for p in prompts27),
      str(prompts27[:2]))

print("== 28. 스트림 모드 모의 main(링+가짜 캡처 스레드) ==")
TH28 = bytes(2304)
pre28 = [(f"P{i}", TH28, 640, 360) for i in range(4)]


def run_mock_main_stream(script, pre_frames, cfg=None):
    """스트림 모드 모의 main: 가짜 ctx(링+가짜 캡처 스레드)로 B.main() 을 돌린다.
    가짜 캡처는 0.05초 뒤부터 10ms 마다 새 프레임('S<seq>')을 링에 넣는다."""
    order = []
    prompts = []
    clicks = []
    waits = []
    overrides = dict(cfg or {})
    overrides.setdefault("stream_mode", True)
    old_cfg = {k: B.CFG.get(k) for k in overrides}

    ring = B.FrameRing(8)
    for b64, th, w, h in pre_frames:
        ring.push(b64, th, w, h)
    stop_ev = threading.Event()

    class FakeCap:
        def __init__(self):
            self.frames = 0
            self.errors = 0
            self.enc_ms_max = 1.0
            self.period_ms_max = 2.0
            self.started = 0
            self.stopped = 0
            self.thread = None

        def start(self):
            self.started += 1

            def loop():
                time.sleep(0.05)
                while not stop_ev.is_set():
                    ring.push(f"S{ring.last_seq() + 1}", pre_frames[0][1], 640, 360)
                    self.frames += 1
                    time.sleep(0.01)

            self.thread = threading.Thread(target=loop, daemon=True)
            self.thread.start()
            return self

        def stop(self, timeout=1.5):
            self.stopped += 1
            stop_ev.set()
            if self.thread is not None:
                self.thread.join(timeout)

        def is_alive(self):
            return bool(self.thread and self.thread.is_alive())

        def avg_encode_ms(self):
            return 1.5

    cap = FakeCap()
    ctx = {"ring": ring, "capturer": cap, "interval": 0.125, "fps": 8.0, "max_frames": 4}

    class MockBrain2:
        def __init__(self):
            self.model = "mock2"
            self.base = "http://mock2"
            self.lock = threading.Lock()
            self.calls = []
            self.replies = list(script)

        def ask(self, system, user_text, image_b64=None, frames=1, step=0, **kw):
            with self.lock:
                self.calls.append((user_text, image_b64, frames, step, system))
                order.append(("ask", image_b64))
                r = self.replies.pop(0)
            if r == "__없음__":
                raise AssertionError("ask 호출 과다")
            if isinstance(r, Exception):
                raise r
            return r

    holder = {}

    def make_brain2():
        holder["brain"] = MockBrain2()
        return holder["brain"]

    acts = []
    real_ra28 = B.run_action

    def wrap_run28(a, prev_thumb=None, fast=False, prefetch=False):
        # 실제 run_action 을 태워 to_screen_fast 환산(마지막 사진 크기 기준)까지 검사한다.
        r = real_ra28(a, prev_thumb, fast=fast, prefetch=prefetch)
        acts.append((a.get("행동"), prefetch))
        order.append(("act", a.get("행동")))
        return r

    names = ("Brain", "run_action", "build_user_prompt", "screen_size", "foreground_title",
             "wait_change", "make_stream_context", "mouse_click")
    old = {k: getattr(B, k) for k in names}
    old_sew = B.B.start_esc_watcher
    old_pg = B.B._pyautogui
    old_virt = B.B._virt
    old_pf = B.CFG.get("prefetch")
    old_sf = B.CFG.get("save_frames")
    old_timing = B.log_step_timing
    old_argv = sys.argv
    timings = []
    outp = io.StringIO()
    old_stdout = sys.stdout
    try:
        B.CFG["prefetch"] = True
        B.CFG["save_frames"] = False
        B.CFG.update(overrides)
        B.wait_change = lambda prev, min_wait, timeout: \
            waits.append((prev, round(float(min_wait), 3), round(float(timeout), 3))) or 0.0
        B.make_stream_context = lambda: ctx
        B.Brain = make_brain2
        B.run_action = wrap_run28
        B.mouse_click = lambda x, y, button="left", double=False: clicks.append((x, y))

        def bub2(goal, step, last, hist=None, size=None, fg_title="", frames=1, ages=None, inspect_note=None):
            prompts.append((frames, size))
            return f"step={step} last={last} hist={list(hist or [])}"

        B.build_user_prompt = bub2
        B.screen_size = lambda: (1280, 720)
        B.foreground_title = lambda: ""
        B.B.start_esc_watcher = lambda: None
        B.B._pyautogui = lambda: FakeG2()
        B.B._virt = lambda: (0, 0, 2560, 1600)

        def rec_timing2(step, cap_ms, ai_ms, act_ms, wait_ms, total_ms=None, what="", extra=None):
            timings.append({"단계": step, "캡처_ms": cap_ms, "ai_ms": ai_ms, "행동_ms": act_ms,
                            "대기_ms": wait_ms, "what": what, "extra": extra})
            return {}

        B.log_step_timing = rec_timing2
        sys.argv = ["화면조작_빠름.py", "스트림 목표"]
        sys.stdout = outp
        B.B.STOP.clear()
        rc = B.main()
    finally:
        sys.stdout = old_stdout
        sys.argv = old_argv
        for k, v in old.items():
            setattr(B, k, v)
        B.B.start_esc_watcher = old_sew
        B.B._pyautogui = old_pg
        B.B._virt = old_virt
        B.CFG["prefetch"] = old_pf
        B.CFG["save_frames"] = old_sf
        for k, v in old_cfg.items():
            if v is None:
                B.CFG.pop(k, None)
            else:
                B.CFG[k] = v
        B.log_step_timing = old_timing
        B.B.STOP.clear()
        stop_ev.set()
    outs = [json.loads(x) for x in outp.getvalue().splitlines() if x.strip()]
    return rc, outs, holder["brain"].calls, order, acts, timings, waits, prompts, clicks, cap


rc28, outs28, calls28, order28, acts28, tim28, waits28, prompts28, clicks28, cap28 = run_mock_main_stream(
    [('{"행동":"click_xy","x":320,"y":180,"말":"누릅니다"}', 5),
     ('{"행동":"done","요약":"스트림 끝"}', 5)],
    pre28, cfg={"prefetch_require_change": False})
c128 = calls28[0] if calls28 else None
imgs128 = c128[1] if c128 and isinstance(c128[1], list) else []
check("28. 첫 판단: 사진 4장 목록·frames=4·step=1",
      bool(c128) and len(imgs128) == 4 and c128[2] == 4 and c128[3] == 1,
      str(c128[2:]) if c128 else "")
check("28. 마지막이 최신 프레임", bool(imgs128) and (imgs128[-1] == "P3" or imgs128[-1].startswith("S")),
      str(imgs128))
check("28. 두 번째 요청도 4장·frames=4·step=2",
      len(calls28) >= 2 and isinstance(calls28[1][1], list) and len(calls28[1][1]) == 4
      and calls28[1][2] == 4 and calls28[1][3] == 2,
      str((len(calls28[1][1]) if isinstance(calls28[1][1], list) else calls28[1][1], calls28[1][2], calls28[1][3]))
      if len(calls28) >= 2 else "")
check("28. build_user_prompt: size=(640,360)·frames=4",
      bool(prompts28) and prompts28[0] == (4, (640, 360)), str(prompts28[:1]))
check("28. click_xy 실행(모의 마우스)", acts28 == [("click_xy", True), ("done", True)], str(acts28))
check("28. to_screen_fast 환산: (320,180)→(1280,800)",
      bool(clicks28) and clicks28[0] == (1280, 800), str(clicks28[:1]))
B.set_shown_frame((640, 360))
real_virt28 = B.B._virt
B.B._virt = lambda: (0, 0, 2560, 1600)
try:
    tsf28 = B.to_screen_fast(320, 180)
finally:
    B.B._virt = real_virt28
    B.set_shown_frame(None)
check("28. to_screen_fast 직접: _SHOWN_FRAME 기준 (1280,800)", tsf28 == (1280, 800), str(tsf28))
check("28. 캡처 스레드 start/stop 호출", cap28.started == 1 and cap28.stopped == 1 and cap28.is_alive() is False,
      f"start={cap28.started} stop={cap28.stopped}")
check("28. finally 뒤 _SHOWN_FRAME 0,0", B._SHOWN_FRAME == {"w": 0, "h": 0}, str(B._SHOWN_FRAME))
check("28. 완료 출력", rc28 == 0 and bool(outs28) and outs28[-1].get("완료") is True
      and outs28[-1].get("결과") == "스트림 끝", str(outs28[-1] if outs28 else None))

print("== 29. 7차: 모드 설정·CLI 해석·SYSTEM 문구 ==")
check("config mode=drive", str(B.CFG.get("mode")) == "drive", str(B.CFG.get("mode")))
check("decider_max_tokens 있음(작게)", 1 <= B.cfg_int("decider_max_tokens", 8) <= 16, str(B.CFG.get("decider_max_tokens")))
check("instant_scroll 있음", B.cfg_int("instant_scroll", 3) >= 1, str(B.CFG.get("instant_scroll")))
old_m29 = B.CFG.get("mode")
try:
    check("resolve_mode 기본=drive", B.resolve_mode(None) == "drive")
    check("resolve_mode dry", B.resolve_mode("dry") == "dry")
    check("resolve_mode 대문자 GUIDE", B.resolve_mode("GUIDE") == "guide")
    check("resolve_mode background", B.resolve_mode("background") == "background")
    check("resolve_mode bg 별칭", B.resolve_mode("bg") == "background")
    check("resolve_mode 모르는 값→drive", B.resolve_mode("이상한값") == "drive")
    B.CFG["mode"] = "background"
    check("current_mode 는 CFG 를 따른다", B.current_mode() == "background")
    B.CFG["mode"] = "모름"
    check("current_mode 모르는 값→drive", B.current_mode() == "drive")
finally:
    B.CFG["mode"] = old_m29
cli1 = B.parse_cli(["--모드", "dry", "메모장", "열기"])
check("parse_cli --모드 dry + 목표", cli1["mode"] == "dry" and cli1["goal"] == "메모장 열기", str(cli1))
cli2 = B.parse_cli(["--명령", "다음 탭"])
check("parse_cli --명령", cli2["instant"] == "다음 탭" and cli2["goal"] == "", str(cli2))
cli3 = B.parse_cli(["--mode=background", "--말하기", "on", "--voice-file", "a.wav", "목표"])
check("parse_cli --mode= · --말하기 on · --voice-file · 목표",
      cli3["mode"] == "background" and cli3["say"] is True and cli3["voice_file"] == "a.wav" and cli3["goal"] == "목표", str(cli3))
cli4 = B.parse_cli(["그냥", "목표"])
check("parse_cli 깃발 없으면 전부 목표", cli4["goal"] == "그냥 목표" and cli4["mode"] is None
      and cli4["instant"] is None and cli4["say"] is False, str(cli4))
check("parse_cli --말하기 off", B.parse_cli(["--말하기", "off", "x"])["say"] is False)
check("SYSTEM_GUIDE 는 SYSTEM 과 다르고 가르치는 말투", B.SYSTEM_GUIDE != B.SYSTEM and "가르쳐" in B.SYSTEM_GUIDE
      and "안내자" in B.SYSTEM_GUIDE)
check("SYSTEM_GUIDE 에 기존 SYSTEM 포함", B.SYSTEM in B.SYSTEM_GUIDE)
check("system_prompt guide → SYSTEM_GUIDE", B.system_prompt("guide") is B.SYSTEM_GUIDE)
check("system_prompt dry → SYSTEM", B.system_prompt("dry") is B.SYSTEM)
check("system_prompt background → SYSTEM", B.system_prompt("background") is B.SYSTEM)
check("system_prompt drive → SYSTEM", B.system_prompt("drive") is B.SYSTEM)

print("== 30. 7차: 모드 4종 실행(모의 — 실제 입력·마우스 없음) ==")


class _NoCall:
    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def __call__(self, *a, **k):
        self.calls.append((self.name, a))
        raise AssertionError(f"{self.name} 가 불리면 안 됨")


class _FakeG3:
    def __init__(self):
        self.presses, self.hotkeys, self.scrolls, self.clicks = [], [], [], []

    def press(self, k):
        self.presses.append(k)

    def hotkey(self, *k):
        self.hotkeys.append(tuple(k))

    def scroll(self, n):
        self.scrolls.append(n)

    def click(self, *a, **k):
        self.clicks.append((a, k))


dry_calls = []
old_pg30 = B.B._pyautogui
old_mc30 = B.mouse_click
old_fe30 = B.B.focus_editable
old_pw30 = B.B.focused_is_password
old_of30 = B._fast_open_item
old_ff30 = B._fast_focus_window
old_bc30 = B.background_click
old_gc30 = B._get_cursor
old_mode30 = B.CFG.get("mode")
try:
    B.B._pyautogui = _NoCall("pyautogui", dry_calls)
    B.mouse_click = _NoCall("mouse_click", dry_calls)
    B.B.focus_editable = _NoCall("focus_editable", dry_calls)
    B.B.focused_is_password = _NoCall("focused_is_password", dry_calls)
    B._fast_open_item = _NoCall("_fast_open_item", dry_calls)
    B._fast_focus_window = _NoCall("_fast_focus_window", dry_calls)
    B.background_click = _NoCall("background_click", dry_calls)
    B._get_cursor = lambda: (321, 654)
    dry_acts = [
        {"행동": "click_xy", "x": 10, "y": 20},
        {"행동": "double_click_xy", "x": 10, "y": 20},
        {"행동": "click", "이름": "저장"},
        {"행동": "double_click", "이름": "파일"},
        {"행동": "type", "텍스트": "안녕하세요"},
        {"행동": "key", "키": "enter"},
        {"행동": "hotkey", "키": ["ctrl", "s"]},
        {"행동": "run", "명령": "notepad"},
        {"행동": "open", "이름": "a.txt"},
        {"행동": "focus", "이름": "메모장"},
        {"행동": "스크롤", "방향": "아래"},
        {"행동": "클릭"},
    ]
    for m30 in ("dry", "guide"):
        B.CFG["mode"] = m30
        bad = []
        for a30 in dry_acts:
            ok30, how30, ams30, wms30 = B.run_action(a30, prefetch=True)
            if not (ok30 is True and "입력 생략" in how30 and m30 in how30):
                bad.append((a30.get("행동"), ok30, how30))
        check(f"{m30}: 12가지 행동 모두 성공·'입력 생략'·입력함수 0회", not bad and not dry_calls, str(bad or dry_calls))
    B.CFG["mode"] = "dry"
    ok30s, how30s, _, _ = B.run_action({"행동": "연속", "동작": [
        {"행동": "click_xy", "x": 1, "y": 2}, {"행동": "type", "텍스트": "가"},
        {"행동": "key", "키": "enter"}]}, prefetch=True)
    check("dry: 연속(3개) 도 입력함수 0회로 성공", ok30s is True and "연속 3개" in how30s and not dry_calls,
          f"{how30s} {dry_calls}")
finally:
    B.B._pyautogui = old_pg30
    B.mouse_click = old_mc30
    B.B.focus_editable = old_fe30
    B.B.focused_is_password = old_pw30
    B._fast_open_item = old_of30
    B._fast_focus_window = old_ff30
    B.background_click = old_bc30
    B._get_cursor = old_gc30
    B.CFG["mode"] = old_mode30


class _FakeU32BG:
    def __init__(self, hwnd=4242, fg=4242, off=(10, 20)):
        self.hwnd, self.fg, self.off = hwnd, fg, off
        self.posts = []
        self.point = None

    def WindowFromPoint(self, pt):
        self.point = (pt.x, pt.y)
        return self.hwnd

    def ScreenToClient(self, h, pref):
        p = pref._obj
        p.x -= self.off[0]
        p.y -= self.off[1]
        return 1

    def PostMessageW(self, h, msg, wp, lp):
        self.posts.append((int(h), int(msg), int(wp), int(lp)))
        return 1

    def GetForegroundWindow(self):
        return self.fg

    def MapVirtualKeyW(self, vk, t):
        return 0x20


u32bg = _FakeU32BG()
okbc, howbc = B.background_click(100, 200, u32=u32bg)
lpbc = ((200 - 20) << 16) | (100 - 10)
check("background_click: WindowFromPoint(100,200)", u32bg.point == (100, 200), str(u32bg.point))
check("background_click: WM_LBUTTONDOWN/UP + 클라이언트 좌표 lparam",
      okbc is True and u32bg.posts == [(4242, B.WM_LBUTTONDOWN, 1, lpbc), (4242, B.WM_LBUTTONUP, 0, lpbc)],
      f"{howbc} {u32bg.posts}")
u32bg2 = _FakeU32BG()
okbc2, howbc2 = B.background_click(100, 200, double=True, u32=u32bg2)
check("background_click 더블: DOWN/UP/DBLCLK/UP 4번",
      okbc2 is True and [p[1] for p in u32bg2.posts] == [B.WM_LBUTTONDOWN, B.WM_LBUTTONUP,
                                                           B.WM_LBUTTONDBLCLK, B.WM_LBUTTONUP],
      str(u32bg2.posts))
u32bg3 = _FakeU32BG(hwnd=0)
okbc3, howbc3 = B.background_click(1, 2, u32=u32bg3)
check("background_click: 창 없으면 실패", okbc3 is False and "창이 없음" in howbc3 and not u32bg3.posts, howbc3)

bg_mouse = []
old_u32_30 = B._u32
old_ts30 = B.B.to_screen
old_mc30 = B.mouse_click
old_pg30 = B.B._pyautogui
old_gc30 = B._get_cursor
old_mode30 = B.CFG.get("mode")
try:
    B.B.to_screen = lambda x, y: (x, y)
    B.mouse_click = lambda *a, **k: bg_mouse.append((a, k))
    g3 = _FakeG3()
    B.B._pyautogui = lambda: g3
    B._get_cursor = lambda: (300, 400)
    B.CFG["mode"] = "background"

    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    ok30, how30, _, _ = B.run_action({"행동": "click_xy", "x": 100, "y": 200}, prefetch=True)
    check("background click_xy → PostMessage 클릭, mouse_click 0회",
          ok30 is True and "배경" in how30 and len(u32bg.posts) == 2 and not bg_mouse, f"{how30} {bg_mouse}")
    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    ok30, how30, _, _ = B.run_action({"행동": "double_click_xy", "x": 100, "y": 200}, prefetch=True)
    check("background double_click_xy → 4번 PostMessage, mouse_click 0회",
          ok30 is True and len(u32bg.posts) == 4 and not bg_mouse, f"{how30} {u32bg.posts}")

    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    ok30, how30, _, _ = B.run_action({"행동": "key", "키": "enter"}, prefetch=True)
    check("background key enter → WM_KEYDOWN/UP(0x0D), pyautogui.press 0회",
          ok30 is True and [(p[1], p[2]) for p in u32bg.posts] == [(0x0100, 0x0D), (0x0101, 0x0D)]
          and not g3.presses, f"{how30} {u32bg.posts} presses={g3.presses}")

    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    ok30, how30, _, _ = B.run_action({"행동": "hotkey", "키": ["ctrl", "s"]}, prefetch=True)
    check("background hotkey ctrl+s → down ctrl·s → up s·ctrl, PostMessage, pyautogui 0회",
          ok30 is True and [(p[1], p[2]) for p in u32bg.posts] ==
          [(0x0100, 0x11), (0x0100, 0x53), (0x0101, 0x53), (0x0101, 0x11)] and not g3.hotkeys,
          f"{how30} {u32bg.posts} hotkeys={g3.hotkeys}")

    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    ok30, how30, _, _ = B.run_action({"행동": "스크롤", "방향": "아래", "양": 3}, prefetch=True)
    wp30 = u32bg.posts[0][2] if u32bg.posts else 0
    check("background 스크롤 아래 → WM_MOUSEWHEEL 음수 델타(-360), 휠 좌표 (300,400)",
          ok30 is True and len(u32bg.posts) == 1 and u32bg.posts[0][1] == B.WM_MOUSEWHEEL
          and ((wp30 >> 16) & 0xFFFF) == (0x10000 - 360) and u32bg.posts[0][3] == ((400 << 16) | 300)
          and not g3.scrolls, f"{how30} wp={wp30} posts={u32bg.posts}")

    class _FakePat:
        def __init__(self):
            self.Value = "기존 "
            self.set_val = None

        def SetValue(self, v):
            self.set_val = v

    class _FakeCtl:
        ControlTypeName = "EditControl"

        def __init__(self):
            self.pat = _FakePat()

        def GetValuePattern(self):
            return self.pat

    ctl30 = _FakeCtl()
    paste_calls = []
    how_t30 = B.background_type_text("안녕", paste=lambda t: paste_calls.append(t) or "x",
                                     focused=lambda: ctl30)
    check("background type ① UIA ValuePattern.SetValue(기존+글자)",
          how_t30 == "UIA 값 입력" and ctl30.pat.set_val == "기존 안녕" and not paste_calls,
          f"{how_t30} {ctl30.pat.set_val} {paste_calls}")
    how_t30b = B.background_type_text("안녕", paste=lambda t: f"붙여넣기({t})", focused=lambda: None)
    check("background type ② UIA 안 되면 클립보드 붙여넣기 폴백", how_t30b == "배경 붙여넣기(안녕)", how_t30b)

    uia_bg = []
    old_fu = B._focused_uia_control
    old_ft = B.fast_type_text
    old_pw = B.B.focused_is_password
    old_fe = B.B.focus_editable
    try:
        B._focused_uia_control = lambda: None
        B.fast_type_text = lambda t, **kw: uia_bg.append(t) or "붙여넣기로 입력"
        B.B.focused_is_password = lambda: False
        B.B.focus_editable = _NoCall("focus_editable", [])
        ok30, how30, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, prefetch=True)
        check("background type → 붙여넣기 폴백·focus_editable 클릭 안 함",
              ok30 is True and "배경 붙여넣기로 입력" in how30 and uia_bg == ["안녕"], f"{how30} {uia_bg}")
    finally:
        B._focused_uia_control = old_fu
        B.fast_type_text = old_ft
        B.B.focused_is_password = old_pw
        B.B.focus_editable = old_fe

    B.CFG["mode"] = "drive"
    g3d = _FakeG3()
    B.B._pyautogui = lambda: g3d
    drive_mouse = []
    B.mouse_click = lambda *a, **k: drive_mouse.append((a, k))
    okd1, howd1, _, _ = B.run_action({"행동": "click_xy", "x": 100, "y": 200}, prefetch=True)
    okd2, howd2, _, _ = B.run_action({"행동": "key", "키": "enter"}, prefetch=True)
    okd3, howd3, _, _ = B.run_action({"행동": "hotkey", "키": ["ctrl", "s"]}, prefetch=True)
    okd4, howd4, _, _ = B.run_action({"행동": "스크롤", "방향": "아래"}, prefetch=True)
    okd5, howd5, _, _ = B.run_action({"행동": "클릭"}, prefetch=True)
    check("drive: click_xy → mouse_click 호출", okd1 is True and len(drive_mouse) >= 1 and "배경" not in howd1, f"{howd1} {drive_mouse[:1]}")
    check("drive: key → pyautogui.press", okd2 is True and g3d.presses == ["enter"], str(g3d.presses))
    check("drive: hotkey → pyautogui.hotkey", okd3 is True and g3d.hotkeys == [("ctrl", "s")], str(g3d.hotkeys))
    check("drive: 스크롤 → pyautogui.scroll(-3)", okd4 is True and g3d.scrolls == [-3], str(g3d.scrolls))
    check("drive: 클릭 → mouse_click(현재 커서 300,400)", okd5 is True and len(drive_mouse) == 2
          and drive_mouse[-1][0][:2] == (300, 400), str(drive_mouse))
finally:
    B._u32 = old_u32_30
    B.B.to_screen = old_ts30
    B.mouse_click = old_mc30
    B.B._pyautogui = old_pg30
    B._get_cursor = old_gc30
    B.CFG["mode"] = old_mode30

print("== 31. 7차: 즉시 명령 문법(모델 호출 0) ==")
B.INSTANT_LAST["text"] = None
pi = B.parse_instant
a = pi("스크롤 아래")
check("'스크롤 아래' → 스크롤 아래 3", a and a.get("행동") == "스크롤" and a.get("방향") == "아래" and a.get("양") == 3, str(a))
a = pi("스크롤 아래 조금 더")
check("'스크롤 아래 조금 더' → 양 6", a and a.get("양") == 6 and a.get("방향") == "아래", str(a))
a = pi("스크롤 위")
check("'스크롤 위' → 위 3", a and a.get("방향") == "위" and a.get("양") == 3, str(a))
a = pi("scroll down")
check("'scroll down' → 아래 3", a and a.get("행동") == "스크롤" and a.get("방향") == "아래", str(a))
a = pi("scroll up a bit more")
check("'scroll up a bit more' → 위 6", a and a.get("방향") == "위" and a.get("양") == 6, str(a))
a = pi("다음 탭")
check("'다음 탭' → hotkey ctrl+tab", a and a.get("행동") == "hotkey" and a.get("키") == ["ctrl", "tab"], str(a))
a = pi("이전 탭")
check("'이전 탭' → hotkey ctrl+shift+tab", a and a.get("키") == ["ctrl", "shift", "tab"], str(a))
a = pi("new tab")
check("'new tab' → hotkey ctrl+t", a and a.get("키") == ["ctrl", "t"], str(a))
a = pi("확대")
check("'확대' → hotkey ctrl+plus", a and a.get("키") == ["ctrl", "+"], str(a))
a = pi("zoom out")
check("'zoom out' → hotkey ctrl+minus", a and a.get("키") == ["ctrl", "-"], str(a))
a = pi("뒤로")
check("'뒤로' → hotkey alt+left", a and a.get("키") == ["alt", "left"], str(a))
a = pi("forward")
check("'forward' → hotkey alt+right", a and a.get("키") == ["alt", "right"], str(a))
for word, keys in (("복사", ["ctrl", "c"]), ("붙여넣기", ["ctrl", "v"]), ("전체 선택", ["ctrl", "a"]),
                   ("copy", ["ctrl", "c"]), ("paste", ["ctrl", "v"]), ("select all", ["ctrl", "a"])):
    a = pi(word)
    check(f"'{word}' → {keys}", a and a.get("행동") == "hotkey" and a.get("키") == keys, str(a))
a = pi("엔터")
check("'엔터' → key enter", a and a.get("행동") == "key" and a.get("키") == "enter", str(a))
a = pi("enter")
check("'enter' → key enter", a and a.get("행동") == "key" and a.get("키") == "enter", str(a))
a = pi("타입 안녕하세요")
check("'타입 안녕하세요' → type", a and a.get("행동") == "type" and a.get("텍스트") == "안녕하세요", str(a))
a = pi("type hello world")
check("'type hello world' → type", a and a.get("행동") == "type" and a.get("텍스트") == "hello world", str(a))
a = pi("클릭")
check("'클릭' → 클릭", a and a.get("행동") == "클릭", str(a))
a = pi("열기 메모장")
check("'열기 메모장' → run notepad", a and a.get("행동") == "run" and a.get("명령") == "notepad", str(a))
a = pi("open calc")
check("'open calc' → run calc", a and a.get("행동") == "run" and a.get("명령") == "calc", str(a))
a = pi("열기 크롬")
check("'열기 크롬' → run chrome", a and a.get("명령") == "chrome", str(a))
a = pi("ctrl+t")
check("'ctrl+t' → hotkey ctrl+t", a and a.get("행동") == "hotkey" and a.get("키") == ["ctrl", "t"], str(a))
a = pi("cmd+t")
check("'cmd+t' → ctrl+t", a and a.get("키") == ["ctrl", "t"], str(a))
a = pi("Ctrl+Shift+Tab")
check("'Ctrl+Shift+Tab' → ctrl+shift+tab", a and a.get("키") == ["ctrl", "shift", "tab"], str(a))
a = pi("alt+left")
check("'alt+left' → hotkey alt+left", a and a.get("키") == ["alt", "left"], str(a))
for nm in ("메모장 열고 안녕하세요 입력", "계산기 열고 12×34 계산", "엣지 열고 날씨 검색",
           "날씨 알려줘", ""):
    check(f"문법 아님: {nm!r} → None", pi(nm) is None, str(pi(nm)))
a = pi("다시")
check("직전 명령 없을 때 '다시' → None", a is None, str(a))
B.INSTANT_LAST["text"] = "스크롤 아래"
a = pi("조금 더")
check("'조금 더' → 직전 스크롤 반복·양 2배(6)", a and a.get("행동") == "스크롤" and a.get("양") == 6
      and a.get("반복") is True, str(a))
a = pi("again")
check("'again' → 직전 스크롤 반복(6)", a and a.get("양") == 6 and a.get("반복") is True, str(a))
B.INSTANT_LAST["text"] = "복사"
a = pi("다시")
check("'다시' → 직전 복사 반복(ctrl+c)", a and a.get("키") == ["ctrl", "c"] and a.get("반복") is True, str(a))
B.INSTANT_LAST["text"] = None

print("== 32. 7차: 즉시 명령 실행(모의 — 실제 입력 없음) ==")


def _instant_out(text, **kw):
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        res = B.run_instant(text, **kw)
    finally:
        sys.stdout = old
    lines = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    return res, lines


old_pg32 = B.B._pyautogui
old_mc32 = B.mouse_click
old_gc32 = B._get_cursor
old_pw32 = B.B.focused_is_password
old_fe32 = B.B.focus_editable
old_ft32 = B.fast_type_text
old_u32_32 = B._u32
old_mode32 = B.CFG.get("mode")
old_abd32 = B.CFG.get("ask_before_danger")
g32 = _FakeG3()
mc32 = []
type32 = []
popen32 = []


def _boom_popen(*a, **k):
    popen32.append(a)
    raise AssertionError("Popen 이 불리면 안 됨")


try:
    B.B._pyautogui = lambda: g32
    B.mouse_click = lambda *a, **k: mc32.append((a, k))
    B._get_cursor = lambda: (500, 600)
    B.B.focused_is_password = lambda: False
    B.B.focus_editable = lambda: True
    B.fast_type_text = lambda t, **kw: type32.append(t) or "붙여넣기로 입력"
    B.CFG["mode"] = "drive"
    B.CFG["ask_before_danger"] = True
    B.INSTANT_LAST["text"] = None

    r32, o32 = _instant_out("엔터")
    check("실행 '엔터' → pyautogui.press('enter')·완료 True·즉시 True·JSON 1줄",
          r32.get("완료") is True and r32.get("즉시") is True and g32.presses == ["enter"]
          and len(o32) == 1 and o32[0].get("완료") is True, f"{r32} {o32}")
    r32, _ = _instant_out("다음 탭")
    check("실행 '다음 탭' → hotkey ctrl+tab", r32.get("완료") is True and g32.hotkeys[-1] == ("ctrl", "tab"), str(r32))
    r32, _ = _instant_out("ctrl+shift+tab")
    check("실행 'ctrl+shift+tab' → hotkey", r32.get("완료") is True and g32.hotkeys[-1] == ("ctrl", "shift", "tab"), str(r32))
    r32, _ = _instant_out("타입 안녕")
    check("실행 '타입 안녕' → type(모의 fast_type_text)", r32.get("완료") is True and type32 == ["안녕"]
          and "붙여넣기로 입력" in r32.get("결과", ""), f"{r32} {type32}")
    r32, _ = _instant_out("스크롤 아래")
    check("실행 '스크롤 아래' → pyautogui.scroll(-3)", r32.get("완료") is True and g32.scrolls[-1] == -3, str(g32.scrolls))
    r32, _ = _instant_out("조금 더")
    check("실행 '조금 더' → 직전 스크롤 반복(-6)", r32.get("완료") is True and g32.scrolls[-1] == -6, str(g32.scrolls))
    B.INSTANT_LAST["text"] = None
    r32, _ = _instant_out("스크롤 아래 조금 더")
    r32b, _ = _instant_out("다시")
    check("실행 '다시' → '스크롤 아래 조금 더' 반복(-12)", r32.get("완료") is True and r32b.get("완료") is True
          and g32.scrolls[-3:] == [-6, -6, -12], str(g32.scrolls))
    r32, _ = _instant_out("클릭")
    check("실행 '클릭' → mouse_click(500,600)", r32.get("완료") is True and mc32 and mc32[-1][0][:2] == (500, 600),
          f"{r32} {mc32[-1:]}")

    old_popen = subprocess.Popen
    subprocess.Popen = _boom_popen
    try:
        r32, _ = _instant_out("열기 메모장", mode="dry")
    finally:
        subprocess.Popen = old_popen
    check("실행 '열기 메모장' (dry) → run notepad·Popen 안 함·입력 생략",
          r32.get("완료") is True and "notepad" in r32.get("결과", "") and "입력 생략" in r32.get("결과", "")
          and not popen32 and B.current_mode() == "drive", f"{r32} popen={popen32}")

    asked32 = []
    r32, _ = _instant_out("열기 설정", mode="dry", asker=lambda q: asked32.append(q) or True)
    check("위험 단어('설정') → 확인 질문 후 진행", r32.get("완료") is True and len(asked32) == 1
          and "열기 설정" in asked32[0], f"{r32} {asked32}")
    asked32b = []
    r32, _ = _instant_out("열기 설정", mode="dry", asker=lambda q: asked32b.append(q) or False)
    check("위험 단어 확인 거부 → 완료 False·'거부'", r32.get("완료") is False and "거부" in r32.get("이유", "")
          and len(asked32b) == 1, str(r32))

    u32bg = _FakeU32BG()
    B._u32 = lambda: u32bg
    g32b_presses = list(g32.presses)
    g32b_hot = list(g32.hotkeys)
    r32, _ = _instant_out("ctrl+t", mode="background")
    check("즉시 'ctrl+t' background → PostMessage ctrl+t, pyautogui 0회",
          r32.get("완료") is True and [(p[1], p[2]) for p in u32bg.posts] ==
          [(0x0100, 0x11), (0x0100, 0x54), (0x0101, 0x54), (0x0101, 0x11)]
          and g32.presses == g32b_presses and g32.hotkeys == g32b_hot, f"{r32} {u32bg.posts}")
    check("run_instant 모드 복원(drive)", B.current_mode() == "drive", B.current_mode())

    r32, o32 = _instant_out("그냥 문장")
    check("문법 아님 → 완료 False·즉시 True JSON", r32.get("완료") is False and r32.get("즉시") is True
          and o32 and o32[-1].get("즉시") is True, str(r32))
finally:
    B.B._pyautogui = old_pg32
    B.mouse_click = old_mc32
    B._get_cursor = old_gc32
    B.B.focused_is_password = old_pw32
    B.B.focus_editable = old_fe32
    B.fast_type_text = old_ft32
    B._u32 = old_u32_32
    B.CFG["mode"] = old_mode32
    B.CFG["ask_before_danger"] = old_abd32
    B.INSTANT_LAST["text"] = None


def _main_capture(argv, mode="dry", speak=None):
    old_argv = sys.argv
    old_mode = B.CFG.get("mode")
    old_speak = B.speak_text
    spoken = []
    buf = io.StringIO()
    old = sys.stdout
    try:
        B.CFG["mode"] = mode
        B.speak_text = (lambda t: spoken.append(t) or True) if speak else old_speak
        sys.argv = list(argv)
        sys.stdout = buf
        rc = B.main()
    finally:
        sys.argv = old_argv
        sys.stdout = old
        B.CFG["mode"] = old_mode
        B.speak_text = old_speak
        B.INSTANT_LAST["text"] = None
    outs = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
    return rc, outs, spoken


rc_i, outs_i, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--명령", "엔터"])
check("main --명령 '엔터'(dry): 모델 호출 0·즉시 JSON·rc 0",
      rc_i == 0 and len(outs_i) == 1 and outs_i[0].get("즉시") is True and outs_i[0].get("완료") is True
      and outs_i[0].get("명령") == "엔터" and "입력 생략" in outs_i[0].get("결과", ""), f"rc={rc_i} {outs_i}")
rc_i, outs_i, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "다음 탭"])
check("main 첫 목표 '다음 탭'(dry): 즉시명령으로 처리", rc_i == 0 and len(outs_i) == 1
      and outs_i[0].get("즉시") is True and outs_i[0].get("명령") == "다음 탭", f"rc={rc_i} {outs_i}")
rc_i, outs_i, spoken_i = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--말하기", "on", "엔터"], speak=True)
check("main --말하기 on: 종료 시 결과를 speak_text 로 읽는다", rc_i == 0 and len(spoken_i) == 1
      and "입력 생략" in spoken_i[0], f"rc={rc_i} spoken={spoken_i}")

rc_u, outs_u, calls_u, order_u, acts_u, tim_u, waits_u, prompts_u = run_mock_main(
    [('{"행동":"done","요약":"보통 흐름 끝"}', 5)],
    [("IMG1", 5, T0)], prefetch_flag=True, cfg={"prefetch_require_change": False},
    argv=["화면조작_빠름.py", "--명령", "메모장 열고 안녕하세요 입력"])
check("main --명령 문법 아님 → 보통 흐름(모델 1회·완료)",
      rc_u == 0 and len(calls_u) == 1 and outs_u[-1].get("완료") is True
      and not outs_u[-1].get("즉시") and "보통 흐름 끝" == outs_u[-1].get("결과"), f"rc={rc_u} {outs_u[-1:]}")

rc_g, outs_g, calls_g, order_g, acts_g, tim_g, waits_g, prompts_g = run_mock_main(
    [('{"행동":"done","요약":"가이드 끝"}', 5)],
    [("IMG1", 5, T0)], prefetch_flag=True, cfg={"prefetch_require_change": False, "mode": "drive"},
    argv=["화면조작_빠름.py", "--모드", "guide", "메모장 가이드"])
check("main --모드 guide → SYSTEM_GUIDE 를 두뇌에 전달",
      rc_g == 0 and bool(calls_g) and calls_g[0][4] is B.SYSTEM_GUIDE, str(calls_g[0][4][-60:] if calls_g else None))
all_log_g = [json.loads(x) for x in B.LOG.path.read_text(encoding="utf-8").splitlines() if x.strip()]
starts_g = [r for r in all_log_g if r.get("종류") == "시작" and r.get("목표") == "메모장 가이드"]
ends_g = [r for r in all_log_g if r.get("종류") == "종료"]
check("guide: 시작 로그에 모드=guide", bool(starts_g) and starts_g[-1].get("모드") == "guide",
      str(starts_g[-1].get("모드") if starts_g else None))
check("guide: 종료 로그에 모드=guide·단계수", bool(ends_g) and ends_g[-1].get("모드") == "guide"
      and ends_g[-1].get("단계수") == 1, str(ends_g[-1] if ends_g else None))

rc_d, outs_d, calls_d, order_d, acts_d, tim_d, waits_d, prompts_d = run_mock_main(
    [('{"행동":"done","요약":"드라이 끝"}', 5)],
    [("IMG1", 5, T0)], prefetch_flag=True, cfg={"prefetch_require_change": False, "mode": "drive"},
    argv=["화면조작_빠름.py", "--모드", "dry", "메모장 연습"])
check("main --모드 dry → 기본 SYSTEM 을 두뇌에 전달",
      rc_d == 0 and bool(calls_d) and calls_d[0][4] is B.SYSTEM)
all_log_d = [json.loads(x) for x in B.LOG.path.read_text(encoding="utf-8").splitlines() if x.strip()]
starts_d = [r for r in all_log_d if r.get("종류") == "시작" and r.get("목표") == "메모장 연습"]
check("dry: 시작 로그에 모드=dry", bool(starts_d) and starts_d[-1].get("모드") == "dry",
      str(starts_d[-1].get("모드") if starts_d else None))
B.CFG["mode"] = "drive"

print("== 33. 7차: 판단 모델(decider) — 예/아니오 해석(모의) ==")
for raw33, want33 in [("예", True), ("예.", True), ("네", True), ("Yes", True), ("yes, dangerous", True),
                      ("맞음", True), ("true", True), ("답: 예", True),
                      ("아니오", False), ("아니오.", False), ("아니요!", False), ("아니", False),
                      ("No", False), ("no.", False), ("false", False), ("아니오, 안전합니다", False),
                      ("아뇨", False)]:
    got33 = B.parse_yes_no(raw33)
    check(f"parse_yes_no({raw33!r}) → {want33}", got33 is want33, str(got33))
for raw33 in ("", "   ", "잘 모르겠습니다", "글쎄요"):
    check(f"parse_yes_no({raw33!r}) → None", B.parse_yes_no(raw33) is None, str(B.parse_yes_no(raw33)))


class _DecBrain(B.Brain):
    def __init__(self, reply, exc=None):
        super().__init__()
        self.reply, self.exc, self.bodies = reply, exc, []

    def _post(self, body):
        self.bodies.append(json.loads(json.dumps(body)))
        if self.exc:
            raise self.exc
        return self.reply


db_yes = _DecBrain(("예", 14))
n33 = len(log_lines())
check("decide('위험한가?') 모의 → True", B.decide("이 행동이 위험한가?", brain=db_yes) is True)
body33 = db_yes.bodies[0] if db_yes.bodies else {}
check("decide 본문: reasoning_effort=none·max_tokens 작게(8)·stream False·temperature 0",
      body33.get("reasoning_effort") == "none" and int(body33.get("max_tokens", 999)) <= 16
      and body33.get("stream") is False and float(body33.get("temperature", 1)) == 0.0, str({k: body33.get(k) for k in ("reasoning_effort", "max_tokens", "stream", "temperature")}))
check("decide 본문: model=config model·system 판단기·user 질문",
      body33.get("model") == str(B.CFG.get("model")) and "판단기" in body33["messages"][0]["content"]
      and "위험한가" in str(body33["messages"][1]["content"]), str(body33.get("model")))
check("decide 본문: 그림 없음(content 문자열)", isinstance(body33["messages"][1]["content"], str))
check("decide 로그 종류=판단·해석=예", any(r.get("종류") == "판단" and r.get("해석") == "예" for r in log_recs(n33)),
      str([r for r in log_recs(n33) if r.get("종류") == "판단"][-1:]))
db_no = _DecBrain(("아니오.", 11))
check("decide 모의 '아니오.' → False", B.decide("이 단계가 끝났나?", brain=db_no) is False)
db_bad = _DecBrain(("음...", 11))
check("decide 해석 불가 답 → None", B.decide("질문", brain=db_bad) is None)
db_err = _DecBrain(("예", 1), exc=ConnectionError("모의 끊김"))
check("decide 호출 실패 → None(예외 없음)", B.decide("질문", brain=db_err) is None)
check("decide post 주입 경로 → True", B.decide("질문", post=lambda q: ("예", 3)) is True)
check("decide 빈 질문 → None", B.decide("   ", post=lambda q: ("예", 3)) is None)

d33 = []
check("위험 단어 없음 → False·decider 안 부름",
      B.danger_needs_confirm("click_xy 10,20 저장버튼", decider=lambda q: d33.append(q) or True) is False and not d33,
      str(d33))
check("위험 단어 '삭제' + decider 예 → True(사용자에게 묻는다)",
      B.danger_needs_confirm("click 삭제 버튼", decider=lambda q: d33.append(q) or True) is True and len(d33) == 1
      and "삭제" in d33[0] and "위험" in d33[0], str(d33))
check("위험 단어 + decider 아니오 → False(묻지 않고 진행)",
      B.danger_needs_confirm("click 삭제 버튼", decider=lambda q: False) is False)
check("위험 단어 + decider None(실패) → True(안전하게 묻는다)",
      B.danger_needs_confirm("click 삭제 버튼", decider=lambda q: None) is True)

print("== 34. 7차: 벤치·되짚기(bench_빠름.py · replay_빠름.py, 모의) ==")


def _load7(name, fname):
    sp = iu.spec_from_file_location(name, HERE / fname)
    m = iu.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


bench7 = _load7("bench_빠름_t", "bench_빠름.py")
replay7 = _load7("replay_빠름_t", "replay_빠름.py")
tmp7 = Path(tempfile.mkdtemp(prefix="biseo7_"))
try:
    names7 = [g.get("이름") for g in bench7.GOALS]
    check("bench 목표 3종(메모장·계산기·엣지)", len(bench7.GOALS) == 3
          and names7[0] == "메모장" and names7[1] == "계산기" and "엣지" in names7[2], str(names7))
    check("bench 목표 문장: 안녕하세요 / 12×34 / 날씨",
          "안녕하세요" in bench7.GOALS[0]["목표"] and "12×34" in bench7.GOALS[1]["목표"]
          and "날씨" in bench7.GOALS[2]["목표"], str([g["목표"] for g in bench7.GOALS]))
    secs7 = {"메모장": 1.5, "계산기": 2.0, "엣지날씨": 6.0}

    def runner7(goal, tag):
        return {"초": secs7[goal["이름"]], "rc": 0, "성공": goal["이름"] != "엣지날씨", "단계수": 4}

    out7 = tmp7 / "bench_결과.json"
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        res7 = bench7.run_bench(runner=runner7, out_path=out7)
    finally:
        sys.stdout = old
    printed7 = buf.getvalue()
    check("bench: 결과 json 파일 생성", out7.is_file())
    saved7 = json.loads(out7.read_text(encoding="utf-8")) if out7.is_file() else {}
    check("bench: 결과들 3개·중앙값 2.0·성공수 2/3",
          len(saved7.get("결과들", [])) == 3 and abs(float(saved7.get("중앙값_초", 0)) - 2.0) < 1e-9
          and saved7.get("성공수") == 2 and saved7.get("총개수") == 3,
          f"{saved7.get('중앙값_초')} {saved7.get('성공수')}/{saved7.get('총개수')}")
    check("bench: 결과 항목에 이름·목표·초·성공·단계수",
          all(all(k in x for k in ("이름", "목표", "초", "성공", "단계수")) for x in saved7.get("결과들", []))
          and saved7["결과들"][0]["단계수"] == 4, str(saved7.get("결과들", [])[:1]))
    check("bench: 표 머리줄·행·중앙값 출력",
          "순서 | 이름 | 걸린시간(초) | 성공 | 단계수" in printed7 and "메모장 | 1.50 | O | 4" in printed7
          and "계산기 | 2.00 | O | 4" in printed7 and "엣지날씨 | 6.00 | X | 4" in printed7
          and "중앙값(초): 2.00" in printed7, printed7[-120:])
    out7b = tmp7 / "bench_main.json"
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        rc7 = bench7.main(["--출력", str(out7b)], runner=lambda goal, tag: {"초": 3.0, "rc": 1, "성공": False, "단계수": 1})
    finally:
        sys.stdout = old
    check("bench main --출력: rc 0·파일 생성·성공 0/3", rc7 == 0 and out7b.is_file()
          and json.loads(out7b.read_text(encoding="utf-8")).get("성공수") == 0
          and "중앙값(초): 3.00 / 성공 0/3" in buf.getvalue())
    check("bench _성공_판정: rc 0+완료 True → True / rc 1 → False / 완료 False → False",
          bench7._성공_판정({"rc": 0, "마지막": ['{"단계": 1}', '{"완료": true, "결과": "끝"}']}) is True
          and bench7._성공_판정({"rc": 1, "마지막": ['{"완료": true}']}) is False
          and bench7._성공_판정({"rc": 0, "마지막": ['{"완료": false}']}) is False)

    log7 = tmp7 / "fake_log.jsonl"
    log7.write_text("\n".join([
        json.dumps({"종류": "시작", "목표": "x"}, ensure_ascii=False),
        json.dumps({"종류": "단계시간", "단계": 1, "캡처_ms": 12, "ai_ms": 230, "행동_ms": 45, "대기_ms": 6, "합계_ms": 293}, ensure_ascii=False),
        "깨진 줄 {{{",
        json.dumps({"종류": "단계시간", "단계": 2, "캡처_ms": 10, "ai_ms": 210, "행동_ms": 40, "대기_ms": 0, "합계_ms": 300, "프리페치_대기_ms": 55}, ensure_ascii=False),
        json.dumps({"종류": "종료", "총_ms": 999}, ensure_ascii=False),
    ]), encoding="utf-8")
    recs7 = replay7.load_step_records([log7])
    check("replay: 단계시간 2줄만 읽음(깨진 줄·다른 종류 무시)", len(recs7) == 2, str(len(recs7)))
    rows7 = replay7.build_rows(recs7)
    check("replay: 행 열 이름(캡처_ms·ai_ms·행동_ms·대기_ms·합계_ms·프리페치_대기_ms)",
          all(all(k in r for k in ("단계", "캡처_ms", "ai_ms", "행동_ms", "대기_ms", "합계_ms", "프리페치_대기_ms"))
              for r in rows7)
          and rows7[0]["캡처_ms"] == 12 and rows7[0]["ai_ms"] == 230 and rows7[0]["합계_ms"] == 293
          and rows7[1]["프리페치_대기_ms"] == 55 and rows7[0]["프리페치_대기_ms"] == 0, str(rows7))
    table7 = replay7.format_table(rows7)
    check("replay: 표 머리줄(6구간 열)", "단계  캡처_ms  ai_ms  행동_ms  대기_ms  합계_ms  프리페치_대기_ms" in table7,
          table7.splitlines()[0])
    check("replay: 표에 값·요약줄", "230" in table7 and "293" in table7 and "55" in table7
          and "단계 2개" in table7 and "중앙값" in table7, table7.splitlines()[-1])
    sum7 = replay7.summarize(rows7)
    check("replay summarize: 개수 2·합 593·최대 300", sum7.get("개수") == 2 and sum7.get("합계_ms_합") == 593
          and sum7.get("합계_ms_최대") == 300, str(sum7))
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        rc_r7 = replay7.main(["--파일", str(log7)])
    finally:
        sys.stdout = old
    check("replay main --파일: rc 0·머리줄·2단계 출력", rc_r7 == 0 and "캡처_ms" in buf.getvalue()
          and "230" in buf.getvalue() and "210" in buf.getvalue(), buf.getvalue()[-80:])
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        rc_r7b = replay7.main(["--파일", str(log7), "--최근", "1"])
    finally:
        sys.stdout = old
    check("replay main --최근 1: 마지막 1단계만", rc_r7b == 0 and "210" in buf.getvalue()
          and "230" not in buf.getvalue(), buf.getvalue()[-80:])
    empty7 = tmp7 / "empty.jsonl"
    empty7.write_text("", encoding="utf-8")
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        rc_r7c = replay7.main(["--파일", str(empty7)])
    finally:
        sys.stdout = old
    check("replay main 기록 없음 → '기록 없음'·rc 0", rc_r7c == 0 and "기록 없음" in buf.getvalue(), buf.getvalue())

    print("== 35. 7차: MCP 서버(mcp_빠름.py, 모의) ==")
    mcp7 = _load7("mcp_빠름_t", "mcp_빠름.py")
    tool_names7 = [t.get("name") for t in mcp7.TOOLS]
    check("MCP TOOLS: run_goal·instant·status", tool_names7 == ["run_goal", "instant", "status"], str(tool_names7))
    rg_schema7 = mcp7.TOOLS[0]["inputSchema"]
    check("MCP run_goal 스키마: goal 필수·모드 enum 4종",
          rg_schema7.get("required") == ["goal"]
          and rg_schema7["properties"]["모드"].get("enum") == ["drive", "dry", "background", "guide"], str(rg_schema7))
    check("MCP instant 스키마: 명령 필수", mcp7.TOOLS[1]["inputSchema"].get("required") == ["명령"])

    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    check("MCP initialize: protocolVersion 메아리·capabilities.tools·serverInfo",
          r7 and r7.get("id") == 1 and r7["result"]["protocolVersion"] == "2025-03-26"
          and "tools" in r7["result"]["capabilities"] and r7["result"]["serverInfo"].get("name"), str(r7)[:120])
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {}})
    check("MCP initialize params 없음 → 기본 2024-11-05", r7 and r7["result"]["protocolVersion"] == "2024-11-05", str(r7)[:100])
    check("MCP notifications/initialized → 응답 없음(None)",
          mcp7.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None)
    check("MCP id 없는 알림 → None", mcp7.handle_message({"jsonrpc": "2.0", "method": "notifications/x"}) is None)
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    check("MCP tools/list → 툴 3개", r7 and len(r7["result"]["tools"]) == 3
          and [t["name"] for t in r7["result"]["tools"]] == ["run_goal", "instant", "status"], str(r7)[:100])

    mcp_calls7 = []

    def mcp_runner7(args):
        mcp_calls7.append(list(args))
        if args and args[0] == "--명령":
            return 0, '로그\n{"완료": true, "결과": "다음 탭", "즉시": true}\n', ""
        return 0, '진행\n{"완료": true, "결과": "끝", "즉시": true}\n', ""

    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"name": "run_goal", "arguments": {"goal": "메모장 켜기", "모드": "dry"}}},
                             runner=mcp_runner7)
    check("MCP tools/call run_goal{goal,모드} → 명령줄 [--모드 dry goal]·결과 텍스트·isError False",
          mcp_calls7[-1] == ["--모드", "dry", "메모장 켜기"] and r7["result"]["isError"] is False
          and '"완료": true' in r7["result"]["content"][0]["text"], f"{mcp_calls7} {str(r7)[:120]}")
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                              "params": {"name": "run_goal", "arguments": {"goal": "계산기"}}}, runner=mcp_runner7)
    check("MCP tools/call run_goal 모드 없음 → [goal]", mcp_calls7[-1] == ["계산기"], str(mcp_calls7[-1]))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                              "params": {"name": "instant", "arguments": {"명령": "다음 탭"}}}, runner=mcp_runner7)
    check("MCP tools/call instant{명령} → [--명령 다음 탭]·즉시 JSON",
          mcp_calls7[-1] == ["--명령", "다음 탭"] and r7["result"]["isError"] is False
          and "다음 탭" in r7["result"]["content"][0]["text"], f"{mcp_calls7[-1]} {str(r7)[:120]}")
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                              "params": {"name": "run_goal", "arguments": {}}}, runner=mcp_runner7)
    check("MCP run_goal 인자 없음 → isError True", r7["result"]["isError"] is True, str(r7["result"]))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                              "params": {"name": "run_goal", "arguments": {"goal": "x"}}},
                             runner=lambda args: (0, '{"완료": false, "이유": "실패"}\n', ""))
    check("MCP 완료 False → isError True", r7["result"]["isError"] is True, str(r7["result"]))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                              "params": {"name": "instant", "arguments": {"명령": "x"}}},
                             runner=lambda args: (1, "엉뚱한 출력", "err"))
    check("MCP rc!=0 → isError True·출력 텍스트 반환", r7["result"]["isError"] is True
          and "엉뚱한 출력" in r7["result"]["content"][0]["text"], str(r7["result"]))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 10, "method": "tools/call",
                              "params": {"name": "nope", "arguments": {}}}, runner=mcp_runner7)
    check("MCP 모르는 툴 → isError True", r7["result"]["isError"] is True and "nope" in r7["result"]["content"][0]["text"])

    logs7 = tmp7 / "mcp_logs"
    logs7.mkdir()
    (logs7 / "old.jsonl").write_text('{"줄": "옛것"}\n', encoding="utf-8")
    (logs7 / "new.jsonl").write_text('{"줄": "처음"}\n{"줄": "최신 로그"}\n\n', encoding="utf-8")
    os.utime(logs7 / "old.jsonl", (1000000, 1000000))
    os.utime(logs7 / "new.jsonl", (2000000, 2000000))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                              "params": {"name": "status", "arguments": {}}}, logs_dir=logs7)
    check("MCP status → 최신 로그 파일의 마지막 줄", r7["result"]["isError"] is False
          and '"최신 로그"' in r7["result"]["content"][0]["text"], str(r7["result"]))
    empty_logs7 = tmp7 / "mcp_logs_empty"
    empty_logs7.mkdir()
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 12, "method": "tools/call",
                              "params": {"name": "status", "arguments": {}}}, logs_dir=empty_logs7)
    check("MCP status 로그 없음 → '로그 없음'·isError False", r7["result"]["isError"] is False
          and "로그 없음" in r7["result"]["content"][0]["text"], str(r7["result"]))
    r7 = mcp7.handle_message({"jsonrpc": "2.0", "id": 13, "method": "nope/method"})
    check("MCP 모르는 method → -32601·id 유지", r7.get("error", {}).get("code") == -32601 and r7.get("id") == 13, str(r7))
    r7 = mcp7.handle_message({"id": 14})
    check("MCP method 없는 요청 → -32600", r7.get("error", {}).get("code") == -32600 and r7.get("id") == 14, str(r7))
    r7 = mcp7.handle_message("그냥 글자")
    check("MCP 비객체 메시지 → -32600·id None", r7.get("error", {}).get("code") == -32600 and r7.get("id") is None, str(r7))

    inp7 = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        "{깨진 줄",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
    ]) + "\n"
    pr7 = subprocess.run([sys.executable, str(HERE / "mcp_빠름.py")], input=inp7, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", cwd=str(HERE), timeout=30)
    out_lines7 = [json.loads(x) for x in pr7.stdout.splitlines() if x.strip()]
    check("MCP stdio 실행: 응답 3줄(init/list/parse error)·알림 무응답·rc 0",
          pr7.returncode == 0 and len(out_lines7) == 3 and out_lines7[0].get("id") == 1
          and len(out_lines7[1].get("result", {}).get("tools", [])) == 3
          and out_lines7[2].get("error", {}).get("code") == -32700, f"rc={pr7.returncode} {pr7.stdout[:160]}")
finally:
    shutil.rmtree(tmp7, ignore_errors=True)

print("== 36. 7차: 음성(Windows SAPI — 모의, 실제 소리 없음) ==")
spoken33 = []


def _fake_voice_ok(script, env):
    spoken33.append((script, dict(env)))
    return (0, "다음 탭", "")


check("speak_text 성공 → True·System.Speech.Synthesis·BISEO_SAY 전달",
      B.speak_text("안녕하세요", runner=_fake_voice_ok) is True
      and "System.Speech.Synthesis" in spoken33[0][0] and spoken33[0][1].get("BISEO_SAY") == "안녕하세요",
      str(spoken33[:1])[:120])
check("speak_text rc!=0 → False", B.speak_text("x", runner=lambda s, e: (1, "", "err")) is False)
check("speak_text 빈 글 → False(호출 안 함)",
      B.speak_text("  ", runner=lambda s, e: (_ for _ in ()).throw(AssertionError())) is False)
check("speak_text 예외 → False", B.speak_text("x", runner=lambda s, e: 1 / 0) is False)
wav7 = HERE / "시험결과" / "_자체시험_모의.wav"
wav7.write_bytes(b"RIFF....WAVE")
try:
    rw7 = []
    txt7, msg7 = B.recognize_wav(str(wav7), runner=lambda s, e: rw7.append((s, dict(e))) or (0, "다음 탭\n", ""))
    check("recognize_wav 성공 → 문장·System.Speech.Recognition·BISEO_WAV",
          txt7 == "다음 탭" and "System.Speech.Recognition" in rw7[0][0]
          and str(rw7[0][1].get("BISEO_WAV", "")).endswith("_자체시험_모의.wav"), f"{txt7} {msg7}")
    txt7b, msg7b = B.recognize_wav(str(wav7), runner=lambda s, e: (1, "", "No recognizer installed"))
    check("recognize_wav 실패 → (None, 안내문)", txt7b is None and "음성 인식" in msg7b and "No recognizer" in msg7b, msg7b)
    txt7c, msg7c = B.recognize_wav(str(tmp7 / "없는파일.wav"))
    check("recognize_wav 파일 없음 → (None, 안내문)", txt7c is None and "음성 파일이 없습니다" in msg7c, msg7c)
finally:
    try:
        wav7.unlink()
    except OSError:
        pass

old_rec33 = B.recognize_wav
try:
    B.recognize_wav = lambda p: ("엔터", "음성 인식 성공")
    rc_v, outs_v, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--voice-file", "가짜.wav"])
    check("main --voice-file → 인식 문장이 목표(즉시명령 '엔터')로 실행",
          rc_v == 0 and len(outs_v) == 1 and outs_v[0].get("즉시") is True and outs_v[0].get("명령") == "엔터",
          f"rc={rc_v} {outs_v}")
    B.recognize_wav = lambda p: (None, "음성 인식을 못 했습니다(한국어 음성팩 ko-KR 이 없을 수 있습니다)")
    rc_v, outs_v, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--voice-file", "가짜.wav"])
    check("main --voice-file 인식 실패 → 정상 종료(rc 2·이유 JSON, 예외 없음)",
          rc_v == 2 and outs_v and outs_v[-1].get("완료") is False and "음성 인식" in outs_v[-1].get("이유", ""),
          f"rc={rc_v} {outs_v}")
finally:
    B.recognize_wav = old_rec33
    B.CFG["mode"] = "drive"

print("== 37. 8차: 계속 듣기(--듣기 / --listen) — 모의(마이크·PowerShell 실호출 없음) ==")
cli_l1 = B.parse_cli(["--듣기"])
check("parse_cli --듣기 → listen True·목표 없음", cli_l1["listen"] is True and cli_l1["goal"] == "", str(cli_l1))
cli_l2 = B.parse_cli(["--listen"])
check("parse_cli --listen → listen True", cli_l2["listen"] is True, str(cli_l2))
cli_l3 = B.parse_cli(["--듣기", "on", "--말하기", "on"])
check("parse_cli --듣기 on · --말하기 on", cli_l3["listen"] is True and cli_l3["say"] is True, str(cli_l3))
cli_l4 = B.parse_cli(["--듣기", "off"])
check("parse_cli --듣기 off → listen False", cli_l4["listen"] is False, str(cli_l4))
cli_l5 = B.parse_cli(["--듣기", "메모장 열어"])
check("parse_cli --듣기 다음 토큰이 on/off 아니면 목표로",
      cli_l5["listen"] is True and cli_l5["goal"] == "메모장 열어", str(cli_l5))
cli_l6 = B.parse_cli(["--listen=on", "--모드", "dry"])
check("parse_cli --listen=on · --모드 dry", cli_l6["listen"] is True and cli_l6["mode"] == "dry", str(cli_l6))
for w in ("그만", "그만.", " 정지! ", "stop", "Stop.", "그만해", "멈춰"):
    check(f"is_stop_phrase {w!r} → True", B.is_stop_phrase(w) is True)
for w in ("그만큼", "정지해", "메모장 열어", ""):
    check(f"is_stop_phrase {w!r} → False", B.is_stop_phrase(w) is False)
for token in ("SpeechRecognitionEngine", "InstalledRecognizers", "SetInputToDefaultAudioDevice", "LoadGrammar",
              "DictationGrammar", "ko-KR", "en-US", "@@READY", "@@NONE", "Recognize()"):
    check(f"LISTEN_PS 에 {token}", token in B.LISTEN_PS)


class FakeProc37:
    def __init__(self, lines, rc=None, stderr=()):
        self.stdout = list(lines)
        self.stderr = list(stderr)
        self.rc = rc
        self.terminated = 0
        self.killed = 0

    def poll(self):
        return self.rc

    def terminate(self):
        self.terminated += 1
        self.rc = 0

    def kill(self):
        self.killed += 1
        self.rc = -9

    def wait(self, timeout=None):
        return self.rc


ps37 = []
p_ko = FakeProc37(["@@READY ko-KR fallback=false\n", "메모장 열어\n", "계산기 열어\n", "그만\n"])
lst_ko = B.vh_듣기(popen=lambda s: ps37.append(s) or p_ko, ready_timeout=2.0)
ok_ko, info_ko = lst_ko.wait_ready(2.0)
check("vh_듣기: ko-KR @@READY → 준비됨·culture ko-KR·폴백 아님",
      ok_ko is True and lst_ko.culture == "ko-KR" and lst_ko.fallback is False, f"{ok_ko} {info_ko} {lst_ko.culture}")
got_ko = list(lst_ko.lines())
check("vh_듣기: 인식 문장을 한 줄씩 받는다(@@ 줄 제외)",
      got_ko == ["메모장 열어", "계산기 열어", "그만"], str(got_ko))
lst_ko.close()
check("vh_듣기: close → 프로세스 terminate", p_ko.terminated == 1, str(p_ko.terminated))
check("vh_듣기: PowerShell 스크립트에 SetInputToDefaultAudioDevice·DictationGrammar·SpeechRecognitionEngine",
      bool(ps37) and all(t in ps37[0] for t in ("SetInputToDefaultAudioDevice", "DictationGrammar",
                                                "SpeechRecognitionEngine", "InstalledRecognizers", "ko-KR", "en-US")))
p_en = FakeProc37(["@@READY en-US fallback=true\n", "open notepad\n"])
lst_en = B.vh_듣기(popen=lambda s: p_en, ready_timeout=2.0)
ok_en, info_en = lst_en.wait_ready(2.0)
check("vh_듣기: ko-KR 없으면 en-US 폴백 정보(fallback=True)",
      ok_en is True and lst_en.culture == "en-US" and lst_en.fallback is True,
      f"{ok_en} {lst_en.culture} {lst_en.fallback}")
check("vh_듣기: en-US 폴백도 문장은 받는다", list(lst_en.lines()) == ["open notepad"])
lst_en.close()
p_none = FakeProc37(["@@NONE Windows 음성 인식기(ko-KR/en-US)가 설치되어 있지 않습니다\n"], rc=2)
lst_none = B.vh_듣기(popen=lambda s: p_none, ready_timeout=2.0)
ok_none, info_none = lst_none.wait_ready(2.0)
check("vh_듣기: @@NONE → (False, 안내문)", ok_none is False and "음성 인식기" in info_none, info_none)
lst_none.close()
p_dead = FakeProc37([], rc=1, stderr=["LISTEN_ERR=boom\n"])
lst_dead = B.vh_듣기(popen=lambda s: p_dead, ready_timeout=2.0)
ok_dead, info_dead = lst_dead.wait_ready(2.0)
check("vh_듣기: 준비 신호 없이 종료 → (False, rc 안내문)", ok_dead is False and "rc=1" in info_dead, info_dead)
lst_err = B.vh_듣기(popen=lambda s: (_ for _ in ()).throw(FileNotFoundError("powershell 없음")), ready_timeout=2.0)
ok_err, info_err = lst_err.wait_ready(2.0)
check("vh_듣기: 프로세스 실행 예외 → (False, 안내문)", ok_err is False and "실행 실패" in info_err, info_err)


class FakeListener37:
    def __init__(self, lines, ok=True, culture="ko-KR", fallback=False, error="", interrupt_after=None):
        self._lines = list(lines)
        self.ok = ok
        self.culture = culture
        self.fallback = fallback
        self.error = error
        self.interrupt_after = interrupt_after
        self.closed = 0

    def wait_ready(self, timeout=None):
        return self.ok, (self.error or "음성 인식기 준비됨")

    def lines(self):
        for i, ln in enumerate(self._lines):
            if self.interrupt_after is not None and i == self.interrupt_after:
                raise KeyboardInterrupt
            yield ln

    def close(self):
        self.closed += 1


runs37, emits37, spoken37 = [], [], []


def _runner37(goal):
    runs37.append(goal)
    return {"완료": True, "결과": f"했음: {goal}"}


fl1 = FakeListener37(["메모장 열어", "계산기 열어", "그만", "실행되면안됨"])
rc_l1 = B.run_listen(listener=fl1, runner=_runner37, emit_line=emits37.append, speak_fn=spoken37.append, say=False)
check("run_listen: 문장 2개 → runner 2번 실행('그만'에서 끝)",
      rc_l1 == 0 and runs37 == ["메모장 열어", "계산기 열어"], f"rc={rc_l1} runs={runs37}")
check("run_listen: 결과 한 줄 JSON 2개 emit",
      len(emits37) == 2 and emits37[0].get("결과") == "했음: 메모장 열어"
      and emits37[1].get("결과") == "했음: 계산기 열어", str(emits37))
check("run_listen: say=False 면 말하지 않음", spoken37 == [], str(spoken37))
check("run_listen: 끝나면 listener.close()", fl1.closed == 1, str(fl1.closed))

runs37.clear(); emits37.clear(); spoken37.clear()
fl2 = FakeListener37(["다음 탭", "정지"])
rc_l2 = B.run_listen(listener=fl2, runner=_runner37, emit_line=emits37.append, speak_fn=spoken37.append, say=True)
check("run_listen: '정지'도 끝내는 말(실행 안 함)", rc_l2 == 0 and runs37 == ["다음 탭"], str(runs37))
check("run_listen: say=True → 결과를 speak_fn 으로 읽는다", spoken37 == ["했음: 다음 탭"], str(spoken37))

runs37.clear(); emits37.clear()
fl3 = FakeListener37(["Stop.", "이후"])
rc_l3 = B.run_listen(listener=fl3, runner=_runner37, emit_line=emits37.append, speak_fn=lambda t: None, say=False)
check("run_listen: 'stop' → 실행 0번·rc 0·close",
      rc_l3 == 0 and runs37 == [] and emits37 == [] and fl3.closed == 1, f"rc={rc_l3} runs={runs37}")

runs37.clear(); emits37.clear(); spoken37.clear()


def _runner_fail37(goal):
    runs37.append(goal)
    return {"완료": False, "이유": f"못 했음: {goal}"}


fl4 = FakeListener37(["그거 해줘", "그만"])
rc_l4 = B.run_listen(listener=fl4, runner=_runner_fail37, emit_line=emits37.append, speak_fn=spoken37.append, say=True)
check("run_listen: 실패 결과는 이유를 말한다", rc_l4 == 0 and spoken37 == ["못 했음: 그거 해줘"], str(spoken37))

runs37.clear(); emits37.clear()


def _runner_boom37(goal):
    runs37.append(goal)
    if goal == "터져":
        raise RuntimeError("모의 오류")
    return {"완료": True, "결과": "괜찮음"}


fl5 = FakeListener37(["터져", "계속", "그만"])
rc_l5 = B.run_listen(listener=fl5, runner=_runner_boom37, emit_line=emits37.append, speak_fn=lambda t: None, say=False)
check("run_listen: runner 예외 → 실패 JSON 내고 계속 듣는다",
      rc_l5 == 0 and runs37 == ["터져", "계속"] and len(emits37) == 2
      and emits37[0].get("완료") is False and "모의 오류" in emits37[0].get("이유", "")
      and emits37[1].get("완료") is True, str(emits37))

runs37.clear(); emits37.clear()
fl6 = FakeListener37(["첫째", "둘째"], interrupt_after=1)
rc_l6 = B.run_listen(listener=fl6, runner=_runner37, emit_line=emits37.append, speak_fn=lambda t: None, say=False)
check("run_listen: Ctrl+C(KeyboardInterrupt) → rc 0·close·첫 문장 결과는 남음",
      rc_l6 == 0 and runs37 == ["첫째"] and fl6.closed == 1 and len(emits37) == 1, f"rc={rc_l6} runs={runs37}")

runs37.clear(); emits37.clear()
fl7 = FakeListener37([], ok=False, error="Windows 음성 인식기가 없습니다")
rc_l7 = B.run_listen(listener=fl7, runner=_runner37, emit_line=emits37.append, speak_fn=lambda t: None, say=False)
check("run_listen: 인식기 없음 → 안내·종료코드 2·--voice-file 안내",
      rc_l7 == 2 and runs37 == [] and len(emits37) == 1
      and emits37[0].get("완료") is False and "음성 인식기" in emits37[0].get("이유", "")
      and "--voice-file" in emits37[0].get("이유", ""), f"rc={rc_l7} {emits37}")
check("run_listen: 인식기 없음도 listener.close()", fl7.closed == 1, str(fl7.closed))

spoken37b = []
fl7b = FakeListener37([], ok=False, error="인식기 없음")
rc_l7b = B.run_listen(listener=fl7b, runner=_runner37, emit_line=emits37.append, speak_fn=spoken37b.append, say=True)
check("run_listen: 인식기 없음 + 말하기 on → 안내문을 읽어 준다",
      rc_l7b == 2 and len(spoken37b) == 1 and "인식기 없음" in spoken37b[0] and "--voice-file" in spoken37b[0],
      f"rc={rc_l7b} {spoken37b}")

runs37.clear(); emits37.clear()
fl8 = FakeListener37(["open notepad", "stop"], ok=True, culture="en-US", fallback=True)
rc_l8 = B.run_listen(listener=fl8, runner=_runner37, emit_line=emits37.append, speak_fn=lambda t: None, say=False)
check("run_listen: en-US 폴백이어도 계속 듣고 실행",
      rc_l8 == 0 and runs37 == ["open notepad"] and len(emits37) == 1, f"rc={rc_l8} runs={runs37}")

old_vh37 = B.vh_듣기
old_run37 = B._listen_default_runner
try:
    B.vh_듣기 = lambda *a, **k: FakeListener37([], ok=False, error="Windows 음성 인식기가 설치되어 있지 않습니다")
    rc_m37, outs_m37, _ = _main_capture(["화면조작_빠름.py", "--듣기"])
    check("main --듣기: 인식기 없음 → rc 2·이유 JSON",
          rc_m37 == 2 and bool(outs_m37) and outs_m37[-1].get("완료") is False
          and "음성 인식기" in outs_m37[-1].get("이유", ""), f"rc={rc_m37} {outs_m37}")

    calls37 = []

    def _mock_run37(goal, mode=None):
        calls37.append((goal, mode))
        return {"완료": True, "결과": f"완료: {goal}"}

    B.vh_듣기 = lambda *a, **k: FakeListener37(["메모장 열어", "계산기 열어", "그만"])
    B._listen_default_runner = _mock_run37
    rc_m37b, outs_m37b, spoken_m37b = _main_capture(
        ["화면조작_빠름.py", "--모드", "dry", "--듣기", "--말하기", "on"], speak=True)
    check("main --듣기: 문장 2개 → 기본 runner 2번(모드 dry 전달)·'그만'에서 끝",
          rc_m37b == 0 and calls37 == [("메모장 열어", "dry"), ("계산기 열어", "dry")], f"rc={rc_m37b} {calls37}")
    check("main --듣기: 결과 JSON 2줄 emit",
          len(outs_m37b) == 2 and outs_m37b[0].get("결과") == "완료: 메모장 열어"
          and outs_m37b[1].get("결과") == "완료: 계산기 열어", str(outs_m37b))
    check("main --듣기 --말하기 on: 결과 2개를 SAPI 로 읽는다",
          spoken_m37b == ["완료: 메모장 열어", "완료: 계산기 열어"], str(spoken_m37b))

    B._listen_default_runner = old_run37
    B.vh_듣기 = lambda *a, **k: FakeListener37(["엔터", "그만"])
    rc_m37c, outs_m37c, spoken_m37c = _main_capture(
        ["화면조작_빠름.py", "--모드", "dry", "--듣기", "--말하기", "on"], speak=True)
    check("main --듣기 기본 runner: '엔터' → 즉시명령 실행 결과 한 줄 JSON·말하기",
          rc_m37c == 0 and len(outs_m37c) == 1 and outs_m37c[0].get("즉시") is True
          and outs_m37c[0].get("명령") == "엔터" and outs_m37c[0].get("완료") is True
          and len(spoken_m37c) == 1 and "입력 생략" in spoken_m37c[0],
          f"rc={rc_m37c} {outs_m37c} spoken={spoken_m37c}")
finally:
    B.vh_듣기 = old_vh37
    B._listen_default_runner = old_run37
    B.CFG["mode"] = "drive"

print("== 38. 8차: 커서 표시(cursor_mark) — 모의(실제 창 없음) ==")


class _Log38:
    def __init__(self):
        self.recs = []

    def write(self, rec):
        self.recs.append(dict(rec))


old_cm38 = B.CFG.get("cursor_mark")
old_cmms38 = B.CFG.get("cursor_mark_ms")
try:
    B.CFG["cursor_mark"] = True
    B.CFG["cursor_mark_ms"] = 400
    draw38 = []
    log38 = _Log38()
    r38a = B.mark_cursor(123, 456, "확인 버튼", drawer=lambda x, y, ms: draw38.append((x, y, ms)) or True, logger=log38)
    check("mark_cursor: cursor_mark=true → 표시 함수가 (x,y,400)로 불린다",
          r38a is True and draw38 == [(123, 456, 400)], str(draw38))
    check("mark_cursor: 로그(종류 커서표시·좌표·ms·대상) 남김",
          len(log38.recs) == 1 and log38.recs[0].get("종류") == "커서표시" and log38.recs[0].get("x") == 123
          and log38.recs[0].get("y") == 456 and log38.recs[0].get("ms") == 400
          and log38.recs[0].get("표시") is True and log38.recs[0].get("대상") == "확인 버튼", str(log38.recs))

    B.CFG["cursor_mark"] = False
    draw38b = []
    log38b = _Log38()
    r38b = B.mark_cursor(10.4, 20.6, "x", drawer=lambda x, y, ms: draw38b.append((x, y, ms)) or True, logger=log38b)
    check("mark_cursor: cursor_mark=false → 표시 안 함·로그만(표시 False)",
          r38b is False and draw38b == [] and len(log38b.recs) == 1 and log38b.recs[0].get("표시") is False,
          str(log38b.recs))
    check("mark_cursor: 좌표 반올림", log38b.recs[0].get("x") == 10 and log38b.recs[0].get("y") == 21,
          str(log38b.recs))

    B.CFG["cursor_mark"] = True
    B.CFG["cursor_mark_ms"] = 250
    draw38c = []
    r38c = B.mark_cursor(5, 6, "ms", drawer=lambda x, y, ms: draw38c.append(ms) or True, logger=_Log38())
    check("mark_cursor: ms 기본값은 cursor_mark_ms(250)", draw38c == [250] and r38c is True, str(draw38c))
    r38d = B.mark_cursor(5, 6, "err", drawer=lambda x, y, ms: 1 / 0, logger=_Log38())
    check("mark_cursor: 표시 함수 예외 → False(조용히)", r38d is False)
    r38e = B.mark_cursor(5, 6, "none", drawer=lambda x, y, ms: False, logger=_Log38())
    check("mark_cursor: 표시 실패(False) → False", r38e is False)
    r38f = B.mark_cursor("x", 6, "bad", drawer=lambda x, y, ms: True, logger=_Log38())
    check("mark_cursor: 좌표 이상 → False", r38f is False)
    B.CFG["cursor_mark_ms"] = 400
finally:
    B.CFG["cursor_mark"] = old_cm38
    B.CFG["cursor_mark_ms"] = old_cmms38


class _Obj38:
    class _R:
        left, top, right, bottom = 10, 20, 50, 80
    BoundingRectangle = _R()


check("_control_center: 사각형 중심 (30,50)", B._control_center(_Obj38()) == (30, 50), str(B._control_center(_Obj38())))
check("_control_center: 이상한 객체 → None", B._control_center(object()) is None)

old_mc38 = B.mark_cursor
old_mouse38 = B.mouse_click
old_bgclick38 = B.background_click
old_ts38 = B.B.to_screen
old_abd38 = B.CFG.get("ask_before_danger")
old_pc38 = B.CFG.get("pause_click")
old_pdc38 = B.CFG.get("pause_double_click")
old_seq38 = B.CFG.get("pause_sequence")
try:
    ev38 = []

    def _rec_mark38(x, y, label="", **kw):
        ev38.append(("mark", int(x), int(y), label))
        return True

    def _rec_mouse38(x, y, button="left", double=False):
        ev38.append(("click", int(round(x)), int(round(y)), "double" if double else "single"))

    B.mark_cursor = _rec_mark38
    B.mouse_click = _rec_mouse38
    B.B.to_screen = lambda x, y: (int(x) + 7, int(y) + 9)       # 화면 좌표 환산 모의
    B.set_shown_frame(None)
    B.CFG["ask_before_danger"] = False
    B.CFG["pause_click"] = 0
    B.CFG["pause_double_click"] = 0
    B.CFG["pause_sequence"] = 0
    B.CFG["mode"] = "drive"
    ev38.clear()
    ok38, how38, _, _ = B.run_action({"행동": "click_xy", "x": 100, "y": 50}, None, prefetch=True)
    check("run_action click_xy(drive): 클릭 직전 mark_cursor(대상 좌표) 호출",
          ok38 is True and len(ev38) == 2 and ev38[0][0] == "mark" and ev38[0][1:3] == (107, 59)
          and ev38[1][0] == "click" and ev38[1][1:3] == (107, 59), str(ev38))
    ev38.clear()
    ok38b, _, _, _ = B.run_action({"행동": "double_click_xy", "x": 10, "y": 20}, None, prefetch=True)
    check("run_action double_click_xy: mark 1회·더블클릭",
          ok38b is True and len(ev38) == 2 and ev38[0][0] == "mark" and ev38[0][1:3] == (17, 29)
          and ev38[1] == ("click", 17, 29, "double"), str(ev38))
    B.CFG["mode"] = "dry"
    ev38.clear()
    ok38d, _, _, _ = B.run_action({"행동": "click_xy", "x": 1, "y": 2}, None, prefetch=True)
    check("run_action click_xy(dry): mark_cursor 호출 안 함", ok38d is True and ev38 == [], str(ev38))
    B.CFG["mode"] = "background"
    B.background_click = lambda sx, sy, double=False, u32=None, hwnd=None: (True, f"배경 클릭({sx},{sy})")
    ev38.clear()
    ok38g, _, _, _ = B.run_action({"행동": "click_xy", "x": 3, "y": 4}, None, prefetch=True)
    check("run_action click_xy(background): 배경 클릭 직전에도 mark_cursor",
          ok38g is True and len(ev38) == 1 and ev38[0][0] == "mark" and ev38[0][1:3] == (10, 13), str(ev38))

    B.CFG["mode"] = "drive"

    class _Ctrl38:
        class _R:
            left, top, right, bottom = 300, 200, 400, 240
        BoundingRectangle = _R()

        def __init__(self):
            self.clicked = 0

        def Click(self, simulateMove=False):
            self.clicked += 1

        def DoubleClick(self, simulateMove=False):
            self.clicked += 2

    ctrl38 = _Ctrl38()
    old_wt38 = B.B.window_title
    old_fc38 = B.B.find_control
    try:
        B.B.window_title = lambda: ""
        B.B.find_control = lambda name, kind="": ctrl38
        ev38.clear()
        ok38u, _, _, _ = B.run_action({"행동": "click", "이름": "확인"}, None, prefetch=True)
        check("run_action click(UIA): 컨트롤 중심(350,220)에 mark_cursor 호출 후 클릭",
              ok38u is True and ctrl38.clicked == 1 and len(ev38) == 1 and ev38[0][0] == "mark"
              and ev38[0][1:3] == (350, 220) and "확인" in ev38[0][3], f"{ev38} clicked={ctrl38.clicked}")
        B.B.find_control = lambda name, kind="": None
        ev38.clear()
        ok38f, _, _, _ = B.run_action({"행동": "click", "이름": "저장", "x": 20, "y": 30}, None, prefetch=True)
        check("run_action click 좌표 폴백: mark_cursor(27,39) 후 클릭",
              ok38f is True and len(ev38) == 2 and ev38[0][0] == "mark" and ev38[0][1:3] == (27, 39)
              and ev38[1][0] == "click" and ev38[1][1:3] == (27, 39), str(ev38))
    finally:
        B.B.window_title = old_wt38
        B.B.find_control = old_fc38

    old_pw38 = B.B.focused_is_password
    old_fe38 = B.B.focus_editable
    old_ftt38 = B.fast_type_text
    old_edc38 = B._editable_center
    old_pt38 = B.CFG.get("pause_type")
    old_btt38 = B.background_type_text
    try:
        B.B.focused_is_password = lambda: False
        B.B.focus_editable = lambda: True
        B.fast_type_text = lambda text, **kw: "붙여넣기로 입력"
        B.background_type_text = lambda text: "붙여넣기로 입력"
        B._editable_center = lambda: (640, 360)
        B.CFG["pause_type"] = 0
        ev38.clear()
        ok38t, _, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
        check("run_action type(drive): 입력 직전 입력칸 중심(640,360)에 mark_cursor",
              ok38t is True and len(ev38) == 1 and ev38[0][0] == "mark" and ev38[0][1:3] == (640, 360)
              and "입력" in ev38[0][3], str(ev38))
        B.CFG["mode"] = "background"
        ev38.clear()
        ok38bt, _, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
        check("run_action type(background): 입력 직전 mark_cursor",
              ok38bt is True and len(ev38) == 1 and ev38[0][0] == "mark" and ev38[0][1:3] == (640, 360), str(ev38))
    finally:
        B.B.focused_is_password = old_pw38
        B.B.focus_editable = old_fe38
        B.fast_type_text = old_ftt38
        B._editable_center = old_edc38
        B.CFG["pause_type"] = old_pt38
        B.background_type_text = old_btt38

    B.CFG["mode"] = "drive"
    ev38.clear()
    ok38s, _, _, _ = B.run_action({"행동": "연속", "동작": [
        {"행동": "click_xy", "x": 1, "y": 1}, {"행동": "click_xy", "x": 2, "y": 2}]}, None, prefetch=True)
    marks38 = [e for e in ev38 if e[0] == "mark"]
    check("run_action 연속: 클릭 2번 모두 mark_cursor(8,10)·(9,11)",
          ok38s is True and len(marks38) == 2 and marks38[0][1:3] == (8, 10) and marks38[1][1:3] == (9, 11),
          str(ev38))
finally:
    B.mark_cursor = old_mc38
    B.mouse_click = old_mouse38
    B.background_click = old_bgclick38
    B.B.to_screen = old_ts38
    B.CFG["ask_before_danger"] = old_abd38
    B.CFG["pause_click"] = old_pc38
    B.CFG["pause_double_click"] = old_pdc38
    B.CFG["pause_sequence"] = old_seq38
    B.CFG["mode"] = "drive"
    B.set_shown_frame(None)

# cursor_mark 켜면 run_action 이 실제 표시 함수(_cursor_mark_window)를 부르는지(모의 주입)
old_draw38 = B._cursor_mark_window
old_mc38b = B.mark_cursor
old_mouse38b = B.mouse_click
old_ts38b = B.B.to_screen
old_cm38b = B.CFG.get("cursor_mark")
try:
    drew38 = []
    B._cursor_mark_window = lambda x, y, ms: drew38.append((x, y, ms)) or True
    B.mouse_click = lambda x, y, button="left", double=False: None
    B.B.to_screen = lambda x, y: (int(x), int(y))
    B.CFG["ask_before_danger"] = False
    B.CFG["pause_click"] = 0
    B.CFG["mode"] = "drive"
    B.CFG["cursor_mark"] = True          # 9차: config 에서 cursor_mark 를 꺼 둔 경우에도 시험되게 여기서 켠다
    B.run_action({"행동": "click_xy", "x": 210, "y": 120}, None, prefetch=True)
    check("cursor_mark 를 켜면 표시 함수(_cursor_mark_window)가 클릭 좌표(210,120,400)로 불린다",
          drew38 == [(210, 120, 400)], str(drew38))
finally:
    B._cursor_mark_window = old_draw38
    B.mark_cursor = old_mc38b
    B.mouse_click = old_mouse38b
    B.B.to_screen = old_ts38b
    B.CFG["ask_before_danger"] = old_abd38
    B.CFG["pause_click"] = old_pc38
    B.CFG["cursor_mark"] = old_cm38b
    B.CFG["mode"] = "drive"
    B.set_shown_frame(None)

print("== 39. 9차: 마이크 녹음(무음 감지) + 로컬 Whisper STT(--듣기-한번) — 모의(실제 마이크·모델 호출 없음) ==")
import wave as _wave39
import numpy as _np39

# ── 설정·경로
check("config whisper_model=small", str(B.CFG.get("whisper_model")) == "small", str(B.CFG.get("whisper_model")))
check("config whisper_dir=models", str(B.CFG.get("whisper_dir")) == "models", str(B.CFG.get("whisper_dir")))
check("config whisper_language=ko", str(B.CFG.get("whisper_language")) == "ko", str(B.CFG.get("whisper_language")))
check("config listen_max_sec=10", float(B.CFG.get("listen_max_sec")) == 10.0, str(B.CFG.get("listen_max_sec")))
check("config listen_silence_sec=1.2", float(B.CFG.get("listen_silence_sec")) == 1.2, str(B.CFG.get("listen_silence_sec")))
check("config listen_threshold=0.025", float(B.CFG.get("listen_threshold")) == 0.025, str(B.CFG.get("listen_threshold")))
check("whisper_model_dir → 빠른판\\models", Path(B.whisper_model_dir()).resolve() == (HERE / "models").resolve(),
      str(B.whisper_model_dir()))
check("whisper_model_name() = small", B.whisper_model_name() == "small", B.whisper_model_name())
check("whisper 모델 파일 있음(빠른판\\models\\small\\model.bin)",
      (Path(B.whisper_model_dir()) / "small" / "model.bin").is_file(),
      str(Path(B.whisper_model_dir()) / "small" / "model.bin"))
try:
    import faster_whisper as _fw39i                                  # noqa: F401
    _fw_ok39 = True
except Exception as _e39i:                                           # noqa: BLE001
    _fw_ok39 = False
check("faster-whisper 설치됨(.venv)", _fw_ok39 is True)
try:
    import sounddevice as _sd39i                                     # noqa: F401
    _sd_ok39 = True
except Exception as _e39i:                                           # noqa: BLE001
    _sd_ok39 = False
check("sounddevice 설치됨(.venv)", _sd_ok39 is True)

# ── CLI: --듣기-한번 / --listen-once
cli_o1 = B.parse_cli(["--듣기-한번"])
check("parse_cli --듣기-한번 → listen True·listen_once True·목표 없음",
      cli_o1["listen"] is True and cli_o1["listen_once"] is True and cli_o1["goal"] == "", str(cli_o1))
cli_o2 = B.parse_cli(["--listen-once", "--말하기", "on"])
check("parse_cli --listen-once --말하기 on",
      cli_o2["listen"] is True and cli_o2["listen_once"] is True and cli_o2["say"] is True, str(cli_o2))
cli_o3 = B.parse_cli(["--듣기-한번", "off"])
check("parse_cli --듣기-한번 off → listen_once False·listen False",
      cli_o3["listen_once"] is False and cli_o3["listen"] is False, str(cli_o3))
cli_o4 = B.parse_cli(["--듣기", "--듣기-한번=on"])
check("parse_cli --듣기 + --듣기-한번=on → 둘 다 True",
      cli_o4["listen"] is True and cli_o4["listen_once"] is True, str(cli_o4))
cli_o5 = B.parse_cli(["--듣기-한번=off", "--listen"])
check("parse_cli --듣기-한번=off --listen → listen True·listen_once False",
      cli_o5["listen"] is True and cli_o5["listen_once"] is False, str(cli_o5))
cli_o6 = B.parse_cli(["--듣기"])
check("parse_cli --듣기 → listen_once False(기본은 계속 듣기)",
      cli_o6["listen"] is True and cli_o6["listen_once"] is False, str(cli_o6))

# ── 리샘플·WAV 저장
_sr39 = 48000
_t39 = _np39.arange(_sr39 // 2, dtype=_np39.float32) / _sr39
_tone48 = (1200.0 * _np39.sin(2 * _np39.pi * 440.0 * _t39)).astype(_np39.int16)
rs48 = B.resample_int16(_tone48, 48000, 16000)
check("resample_int16 48k→16k: 길이 /3·int16",
      rs48.dtype == _np39.int16 and abs(rs48.size - 8000) <= 1, f"{rs48.dtype} {rs48.size}")
check("resample_int16 48k→16k: 440Hz 파형 유지(피크 ≈ 1200)",
      900 <= int(_np39.abs(rs48[100:-100]).max()) <= 1300, str(int(_np39.abs(rs48).max())))
rs_id = B.resample_int16(_tone48[:1600], 16000, 16000)
check("resample_int16 16k→16k: 그대로 돌려준다", rs_id.size == 1600 and bool((rs_id == _tone48[:1600]).all()))
rs44 = B.resample_int16(_np39.zeros(44100, dtype=_np39.int16), 44100, 16000)
check("resample_int16 44.1k→16k: 길이 비율(16000±1)", abs(rs44.size - 16000) <= 1, str(rs44.size))
rs_emp = B.resample_int16(_np39.zeros(0, dtype=_np39.int16), 48000, 16000)
check("resample_int16 빈 배열 → 빈 배열", rs_emp.size == 0)

_tmp39 = Path(tempfile.mkdtemp(prefix="biseo_시험39_"))
try:
    _p39 = _tmp39 / "a.wav"
    B.write_wav_pcm16(_p39, _np39.arange(-100, 100, dtype=_np39.int16), 16000)
    with _wave39.open(str(_p39), "rb") as _w39:
        check("write_wav_pcm16 → 16kHz 16-bit mono WAV",
              _w39.getframerate() == 16000 and _w39.getsampwidth() == 2 and _w39.getnchannels() == 1
              and _w39.getnframes() == 200,
              f"{_w39.getframerate()} {_w39.getsampwidth()} {_w39.getnchannels()} {_w39.getnframes()}")

    # ── 무음 감지(detect_speech) — 16kHz, 50ms(800샘플) 덩어리
    SR39 = 16000
    BLK39 = 800
    _sil_b = _np39.zeros(BLK39, dtype=_np39.int16)
    _sp_b = _np39.full(BLK39, 2500, dtype=_np39.int16)              # 2500/32768≈0.076 > 0.025

    def _reader39(blocks):
        _it = iter(blocks)
        _calls = []

        def read_block():
            v = next(_it, None)
            _calls.append(v is not None)
            return v
        read_block.calls = _calls
        return read_block

    _rb39 = _reader39([_sil_b] * 10 + [_sp_b] * 10 + [_sil_b] * 40 + [_sp_b] * 5)
    pcm39, reason39 = B.detect_speech(_rb39, SR39, max_sec=10.0, silence_sec=1.2, threshold=0.025,
                                      pre_roll_sec=0.3)
    check("detect_speech: 말 전 pre-roll(0.3초) 포함·1.2초 무음에서 끝(뒤 블록은 안 읽음)",
          abs(pcm39.size - 40 * BLK39) <= BLK39 and reason39 == "무음 1.2초" and sum(_rb39.calls) == 44,
          f"size={pcm39.size} reason={reason39} reads={sum(_rb39.calls)}")
    check("detect_speech: pre-roll 구간은 조용, 말 구간은 2500",
          int(_np39.abs(pcm39[:6 * BLK39]).max()) == 0 and int(_np39.abs(pcm39[6 * BLK39:16 * BLK39]).min()) == 2500,
          f"{int(_np39.abs(pcm39[:6 * BLK39]).max())} {int(_np39.abs(pcm39[6 * BLK39:16 * BLK39]).min())}")

    _rb39b = _reader39([_sp_b] * 300)
    pcm39b, reason39b = B.detect_speech(_rb39b, SR39, max_sec=10.0, silence_sec=1.2, threshold=0.025,
                                        pre_roll_sec=0.3)
    check("detect_speech: 계속 말하면 최대 10초에서 끊는다(160000 샘플·200블록)",
          reason39b == "최대 10초" and pcm39b.size == 160000 and sum(_rb39b.calls) == 200,
          f"{reason39b} {pcm39b.size} {sum(_rb39b.calls)}")
    pcm39c, reason39c = B.detect_speech(_reader39([_sil_b] * 5), SR39)
    check("detect_speech: 소리 없음 → 빈 배열·'소리 없음'",
          pcm39c.size == 0 and reason39c == "소리 없음", f"{pcm39c.size} {reason39c}")
    _weak = _np39.full(BLK39, 500, dtype=_np39.int16)               # 0.015 < 0.025
    pcm39d, reason39d = B.detect_speech(_reader39([_weak] * 20), SR39)
    check("detect_speech: threshold 미만 소리는 시작 안 함",
          pcm39d.size == 0 and reason39d == "소리 없음", f"{pcm39d.size} {reason39d}")
    pcm39e, reason39e = B.detect_speech(_reader39([_sil_b] * 3 + [_sp_b] * 2 + [_sil_b] * 30), SR39,
                                        max_sec=10.0, silence_sec=1.2, threshold=0.025, pre_roll_sec=0.3)
    check("detect_speech: 잠깐 말해도(pre-roll 3블록+말 2+무음 24=29블록) 1.2초 무음이면 끝",
          reason39e == "무음 1.2초" and abs(pcm39e.size - 29 * BLK39) <= BLK39,
          f"{reason39e} {pcm39e.size}")

    # ── record_wav_from_blocks (모의 블록 → WAV)
    def _fake_blocks39(seq):
        _it = iter(seq)
        return lambda: next(_it, None)

    _p39b = _tmp39 / "rec16.wav"
    r39 = B.record_wav_from_blocks(_fake_blocks39([_sil_b] * 5 + [_sp_b] * 8 + [_sil_b] * 30), 16000,
                                   out_path=str(_p39b), max_sec=10.0, silence_sec=1.2, threshold=0.025,
                                   pre_roll_sec=0.3)
    with _wave39.open(str(_p39b), "rb") as _w39:
        fr39, nc39, sw39, nf39 = _w39.getframerate(), _w39.getnchannels(), _w39.getsampwidth(), _w39.getnframes()
    check("record_wav_from_blocks: 16k 입력 → 16kHz 16-bit mono WAV 저장·ok",
          r39.get("ok") is True and r39.get("sr") == 16000 and fr39 == 16000 and nc39 == 1 and sw39 == 2
          and r39.get("reason") == "무음 1.2초" and r39.get("engine") == "sounddevice" and r39.get("temp") is False,
          str(r39))
    check("record_wav_from_blocks: 길이·피크 기록(5 pre-roll+8 말+24 무음=37블록=1.85초)",
          nf39 == 37 * BLK39 and abs(r39.get("sec", 0) - 1.85) < 0.02
          and abs(r39.get("peak", 0) - 2500 / 32768.0) < 0.001, f"{nf39} {r39.get('sec')} {r39.get('peak')}")

    _sil48 = _np39.zeros(2400, dtype=_np39.int16)
    _sp48 = _np39.full(2400, 3000, dtype=_np39.int16)
    _p39c = _tmp39 / "rec48.wav"
    r39c = B.record_wav_from_blocks(_fake_blocks39([_sil48] * 5 + [_sp48] * 10 + [_sil48] * 40), 48000,
                                    out_path=str(_p39c), max_sec=10.0, silence_sec=1.2, threshold=0.025,
                                    pre_roll_sec=0.3)
    with _wave39.open(str(_p39c), "rb") as _w39:
        fr39c, nc39c, sw39c, nf39c = _w39.getframerate(), _w39.getnchannels(), _w39.getsampwidth(), _w39.getnframes()
    check("record_wav_from_blocks: 48k 입력 → 16kHz 16-bit mono 로 바꿔 저장",
          r39c.get("ok") is True and fr39c == 16000 and nc39c == 1 and sw39c == 2
          and abs(nf39c / 16000.0 - r39c.get("sec", -1)) < 0.02
          and nf39c == int(round((5 + 10 + 24) * 2400 * 16000 / 48000)),
          f"{r39c} {fr39c} {nf39c}")

    r39t = B.record_wav_from_blocks(_fake_blocks39([_sil_b] * 3 + [_sp_b] * 3 + [_sil_b] * 30), 16000,
                                    out_path=None, max_sec=10.0, silence_sec=1.2, threshold=0.025, pre_roll_sec=0.3)
    check("record_wav_from_blocks: out_path 없으면 임시 WAV(temp=True)·실제 파일 존재",
          r39t.get("ok") is True and r39t.get("temp") is True and Path(r39t.get("path", "")).is_file(), str(r39t))
    try:
        Path(r39t.get("path", "")).unlink()
    except Exception:                                                # noqa: BLE001
        pass
    r39n = B.record_wav_from_blocks(_reader39([_sil_b] * 5), 16000, out_path=str(_tmp39 / "none.wav"))
    check("record_wav_from_blocks: 소리 없음 → ok False·fatal True",
          r39n.get("ok") is False and r39n.get("fatal") is True, str(r39n))

    # ── record_utterance 대체 경로(sounddevice → MCI → 오류)
    _old_sd39 = B._record_sounddevice
    _old_mci39 = B._record_mci
    try:
        B._record_sounddevice = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sd 없음"))
        B._record_mci = lambda *a, **k: {"ok": True, "path": "mci.wav", "engine": "mci", "sec": 1.0}
        rr39 = B.record_utterance()
        check("record_utterance: sounddevice 실패 → MCI 로 대체",
              rr39.get("ok") is True and rr39.get("engine") == "mci", str(rr39))
        B._record_mci = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("mci 없음"))
        rr39b = B.record_utterance()
        check("record_utterance: 둘 다 실패 → ok False·fatal·두 오류 안내",
              rr39b.get("ok") is False and rr39b.get("fatal") is True
              and "sounddevice" in rr39b.get("error", "") and "MCI" in rr39b.get("error", ""), str(rr39b))
        B._record_sounddevice = lambda *a, **k: {"ok": True, "path": "sd.wav", "engine": "sounddevice"}
        B._record_mci = lambda *a, **k: (_ for _ in ()).throw(AssertionError("MCI 를 부르면 안 됨"))
        rr39c = B.record_utterance()
        check("record_utterance: sounddevice 성공 → 그것을 쓴다",
              rr39c.get("ok") is True and rr39c.get("engine") == "sounddevice", str(rr39c))
    finally:
        B._record_sounddevice = _old_sd39
        B._record_mci = _old_mci39

    # ── Whisper(faster-whisper) 인식 — 모의 모델
    class _Seg39:
        def __init__(self, text):
            self.text = text

    class _FakeWhisperModel39:
        def __init__(self, segs=None, boom=None):
            self.segs = segs
            self.boom = boom
            self.calls = []

        def transcribe(self, path, **kw):
            self.calls.append((path, dict(kw)))
            if self.boom:
                raise self.boom
            return iter([_Seg39(t) for t in (self.segs or [])]), {"language": "ko"}

    _p39w = _tmp39 / "말.wav"
    B.write_wav_pcm16(_p39w, _np39.zeros(1600, dtype=_np39.int16), 16000)
    fm39 = _FakeWhisperModel39([" 메모장 열어 ", "안녕"])
    t39w, m39w = B.whisper_transcribe(str(_p39w), model_obj=fm39)
    check("whisper_transcribe: 조각 이어 붙여 문장·한국어(ko)·vad_filter=False 로 요청",
          t39w == "메모장 열어 안녕" and m39w == "Whisper 음성 인식 성공" and len(fm39.calls) == 1
          and fm39.calls[0][1].get("language") == "ko" and fm39.calls[0][1].get("vad_filter") is False,
          f"{t39w!r} {m39w} {fm39.calls}")
    t39e, m39e = B.whisper_transcribe(str(_p39w), model_obj=_FakeWhisperModel39([]))
    check("whisper_transcribe: 빈 결과 → (None, 알아듣지 못함 안내)",
          t39e is None and "알아듣지 못했습니다" in m39e, m39e)
    t39f, m39f = B.whisper_transcribe(str(_p39w), model_obj=_FakeWhisperModel39(boom=RuntimeError("모의 고장")))
    check("whisper_transcribe: 예외 → (None, 실패 안내, 예외 없음)",
          t39f is None and "Whisper 음성 인식 실패" in m39f and "모의 고장" in m39f, m39f)
    t39g, m39g = B.whisper_transcribe(str(_tmp39 / "없다.wav"), model_obj=fm39)
    check("whisper_transcribe: 파일 없음 → (None, 안내문)",
          t39g is None and "음성 파일이 없습니다" in m39g, m39g)

    # ── get_whisper_model: 로컬 폴더 우선 / 없으면 download_model / 캐시
    import faster_whisper as _fw39
    import faster_whisper.utils as _fwu39
    _real_wm39 = _fw39.WhisperModel
    _old_dl39 = _fwu39.download_model
    _old_cache39 = dict(B._WHISPER_MODELS)
    _made39 = []

    class _StubModel39:
        def __init__(self, model_path, **kw):
            _made39.append((model_path, dict(kw)))

    try:
        _fw39.WhisperModel = _StubModel39
        B._WHISPER_MODELS.clear()
        _local39 = _tmp39 / "models" / "small"
        _local39.mkdir(parents=True, exist_ok=True)
        (_local39 / "model.bin").write_bytes(b"stub")
        _m39a = B.get_whisper_model("small", model_dir=str(_tmp39 / "models"))
        _m39b = B.get_whisper_model("small", model_dir=str(_tmp39 / "models"))
        check("get_whisper_model: 로컬 models\\small\\model.bin 있으면 그 폴더 그대로 로드·캐시 재사용",
              _m39a is _m39b and len(_made39) == 1
              and Path(_made39[0][0]).resolve() == _local39.resolve(), str(_made39))
        _made39.clear()
        B._WHISPER_MODELS.clear()

        def _fake_dl39(name, output_dir=None, **kw):
            od = Path(output_dir)
            od.mkdir(parents=True, exist_ok=True)
            (od / "model.bin").write_bytes(b"x")
            return str(od)

        _fwu39.download_model = _fake_dl39
        _m39c = B.get_whisper_model("base", model_dir=str(_tmp39 / "models"))
        check("get_whisper_model: 로컬에 없으면 download_model 로 빠른판\\models\\<이름> 에 내려받는다",
              len(_made39) == 1
              and Path(_made39[0][0]).resolve() == (_tmp39 / "models" / "base").resolve(), str(_made39))
    finally:
        _fw39.WhisperModel = _real_wm39
        _fwu39.download_model = _old_dl39
        B._WHISPER_MODELS.clear()
        B._WHISPER_MODELS.update(_old_cache39)

    # ── WhisperListener: 준비·녹음→인식 반복·빈 결과 건너뛰기·임시파일 삭제·오류
    wl39 = B.vh_듣기_whisper(loader=lambda: _FakeWhisperModel39(["메모장 열어"]))
    ok_wl39, info_wl39 = wl39.wait_ready()
    check("WhisperListener: wait_ready → 준비됨·culture whisper-small·engine whisper·fallback False",
          ok_wl39 is True and wl39.ok is True and wl39.culture == "whisper-small" and wl39.engine == "whisper"
          and wl39.fallback is False, f"{ok_wl39} {info_wl39} {wl39.culture}")
    wl39f = B.vh_듣기_whisper(loader=lambda: (_ for _ in ()).throw(RuntimeError("모델 없음")))
    ok_wl39f, info_wl39f = wl39f.wait_ready()
    check("WhisperListener: 모델 준비 실패 → (False, Whisper 안내문)",
          ok_wl39f is False and "Whisper" in info_wl39f and "모델 없음" in info_wl39f, info_wl39f)

    _w39a, _w39b, _w39c = _tmp39 / "w1.wav", _tmp39 / "w2.wav", _tmp39 / "w3.wav"
    for _wx in (_w39a, _w39b, _w39c):
        B.write_wav_pcm16(_wx, _np39.zeros(160, dtype=_np39.int16), 16000)
    _seq39 = iter([
        {"ok": True, "path": str(_w39a), "sec": 0.8, "reason": "무음 1.2초", "temp": True},
        {"ok": True, "path": str(_w39b), "sec": 0.6, "reason": "무음 1.2초", "temp": True},
        {"ok": True, "path": str(_w39c), "sec": 0.7, "reason": "최대 10초", "temp": False},
        None,
    ])

    def _trans39(path):
        if str(path) == str(_w39a):
            return "메모장 열어", "Whisper 음성 인식 성공"
        if str(path) == str(_w39b):
            return "", "알아듣지 못함"
        return "계산기 열어", "Whisper 음성 인식 성공"

    wl39b = B.vh_듣기_whisper(recorder=lambda: next(_seq39, None), transcriber=_trans39)
    _got39 = list(wl39b.lines())
    check("WhisperListener.lines: 녹음→인식을 반복하고 빈 인식은 건너뛴다",
          _got39 == ["메모장 열어", "계산기 열어"], str(_got39))
    check("WhisperListener.lines: temp WAV 는 인식 뒤 지우고 temp=False 파일은 남긴다",
          (not _w39a.exists()) and (not _w39b.exists()) and _w39c.exists(),
          f"{_w39a.exists()} {_w39b.exists()} {_w39c.exists()}")
    wl39c = B.vh_듣기_whisper(recorder=lambda: {"ok": False, "fatal": True, "error": "마이크 없음"})
    check("WhisperListener.lines: 녹음 fatal 실패 → 멈추고 error 기록",
          list(wl39c.lines()) == [] and "마이크 없음" in wl39c.error, wl39c.error)
    _seq39e = iter([{"ok": True, "path": str(_w39c)}, {"ok": True, "path": str(_w39c)}, {"ok": True, "path": str(_w39c)}, None])
    _cnt39e = []

    def _trans39e(path):
        _cnt39e.append(1)
        if len(_cnt39e) == 1:
            raise RuntimeError("인식 고장")
        return "다음 탭", "Whisper 음성 인식 성공"

    wl39d = B.vh_듣기_whisper(recorder=lambda: next(_seq39e, None), transcriber=_trans39e)
    check("WhisperListener.lines: 인식 예외 → 건너뛰고 다시 듣는다",
          list(wl39d.lines()) == ["다음 탭", "다음 탭"], str(_cnt39e))
    wl39e = B.vh_듣기_whisper(recorder=lambda: None)
    wl39e.close()
    check("WhisperListener.close → _stop 설정", wl39e._stop.is_set() is True)
    # 기본 transcriber(whisper_transcribe + 모델) 경로: 실제 wav + 모의 모델
    _seq39f = iter([{"ok": True, "path": str(_w39c), "temp": False}, None])
    wl39f2 = B.vh_듣기_whisper(recorder=lambda: next(_seq39f, None), loader=lambda: _FakeWhisperModel39(["저장해"]))
    wl39f2.wait_ready()
    check("WhisperListener.lines: 기본 transcriber → 모델 transcribe 로 문장",
          list(wl39f2.lines()) == ["저장해"], "ok")

    # ── AutoListener: Whisper 우선 → Windows 폴백 → 둘 다 없으면 안내
    class _FakeLis39:
        def __init__(self, ok=True, info="준비됨", culture="whisper-small", fallback=False, lines=(), engine="whisper"):
            self._ok = ok
            self._info = info
            self.culture = culture
            self.fallback = fallback
            self._lines = list(lines)
            self.engine = engine
            self.closed = 0

        def wait_ready(self, timeout=None):
            return self._ok, self._info

        def lines(self):
            yield from self._lines

        def close(self):
            self.closed += 1

    _wh_calls39, _win_calls39 = [], []

    def _wf_ok39():
        _wh_calls39.append(1)
        return _FakeLis39(True, "로컬 Whisper 준비됨", "whisper-small", False, ["메모장 열어"], engine="whisper")

    def _winf39():
        _win_calls39.append(1)
        return _FakeLis39(True, "Windows 준비됨", "ko-KR", False, ["계산기 열어"], engine="windows")

    al39 = B.AutoListener(whisper_factory=_wf_ok39, windows_factory=_winf39)
    ok_a39, info_a39 = al39.wait_ready()
    check("AutoListener: Whisper 되면 Whisper 를 쓴다(Windows 인식기 안 띄움)",
          ok_a39 is True and al39.engine == "whisper" and al39.culture == "whisper-small"
          and list(al39.lines()) == ["메모장 열어"] and len(_wh_calls39) == 1 and _win_calls39 == [],
          f"{ok_a39} {al39.engine} {_win_calls39}")
    al39.close()
    check("AutoListener.close → 안쪽 listener.close", al39.inner.closed == 1, str(al39.inner.closed))
    _wh_fail39 = _FakeLis39(False, "로컬 Whisper(prep) 준비 실패: 모델 없음", "", False, [], engine="whisper")
    al39b = B.AutoListener(whisper_factory=lambda: _wh_fail39, windows_factory=_winf39)
    ok_b39, info_b39 = al39b.wait_ready()
    check("AutoListener: Whisper 실패 → Windows 인식기로 폴백(engine=windows·culture ko-KR·실패한 Whisper 닫음)",
          ok_b39 is True and al39b.engine == "windows" and al39b.culture == "ko-KR" and _wh_fail39.closed == 1
          and list(al39b.lines()) == ["계산기 열어"] and "모델 없음" in al39b.whisper_error,
          f"{ok_b39} {al39b.engine} {info_b39}")
    al39b.close()
    al39c = B.AutoListener(whisper_factory=lambda: _FakeLis39(False, "Whisper 준비 실패: 모델 없음", "", False, []),
                           windows_factory=lambda: _FakeLis39(False, "Windows 음성 인식기 없음", "", False, [], engine="windows"))
    ok_c39, info_c39 = al39c.wait_ready()
    check("AutoListener: 둘 다 실패 → (False, 두 이유 안내)",
          ok_c39 is False and "Whisper" in info_c39 and "모델 없음" in info_c39
          and "음성 인식기" in info_c39 and "Windows 음성 인식기 없음" in info_c39, info_c39)
    check("AutoListener: 실패해도 ok False·error=안내문", al39c.ok is False and al39c.error == info_c39, al39c.error)
    al39d = B.AutoListener(whisper_factory=lambda: (_ for _ in ()).throw(FileNotFoundError("faster-whisper 없음")),
                           windows_factory=lambda: _FakeLis39(False, "Windows 음성 인식기 없음", "", False, [], engine="windows"))
    ok_d39, info_d39 = al39d.wait_ready()
    check("AutoListener: Whisper 공장이 예외를 내도 Windows 폴백 시도·둘 다 없으면 안내",
          ok_d39 is False and "faster-whisper 없음" in info_d39 and "음성 인식기" in info_d39, info_d39)
    check("vh_듣기(): popen 없이 → AutoListener(로컬 Whisper 우선)",
          isinstance(B.vh_듣기(), B.AutoListener), type(B.vh_듣기()).__name__)

    # ── run_listen: once(--듣기-한번)·Whisper 안내
    class _Fl39:
        def __init__(self, lines, ok=True, error="", engine="whisper", culture="whisper-small"):
            self._lines = list(lines)
            self.ok = ok
            self.error = error
            self.engine = engine
            self.culture = culture
            self.fallback = False
            self.closed = 0

        def wait_ready(self, timeout=None):
            return self.ok, (self.error or "준비됨")

        def lines(self):
            yield from self._lines

        def close(self):
            self.closed += 1

    _runs39, _emits39, _spoken39 = [], [], []

    def _r39(goal):
        _runs39.append(goal)
        return {"완료": True, "결과": f"했음: {goal}"}

    _fl39 = _Fl39(["메모장 열어", "계산기 열어", "그만"])
    _rc39 = B.run_listen(listener=_fl39, runner=_r39, emit_line=_emits39.append,
                         speak_fn=_spoken39.append, say=False, once=True)
    check("run_listen once=True: 첫 문장만 실행하고 끝·listener.close",
          _rc39 == 0 and _runs39 == ["메모장 열어"] and len(_emits39) == 1 and _fl39.closed == 1,
          f"rc={_rc39} runs={_runs39} emits={_emits39}")
    _runs39.clear()
    _emits39.clear()
    _fl39b = _Fl39(["그만", "실행되면안됨"])
    _rc39b = B.run_listen(listener=_fl39b, runner=_r39, emit_line=_emits39.append, speak_fn=lambda t: None,
                          say=False, once=True)
    check("run_listen once=True: 첫 문장이 '그만'이면 실행 0번·rc 0·close",
          _rc39b == 0 and _runs39 == [] and _emits39 == [] and _fl39b.closed == 1, f"{_rc39b} {_runs39}")
    _runs39.clear()
    _emits39.clear()
    _fl39c = _Fl39(["메모장 열어", "계산기 열어", "그만"])
    _rc39c = B.run_listen(listener=_fl39c, runner=_r39, emit_line=_emits39.append, speak_fn=lambda t: None, say=False)
    check("run_listen once=False(기본): 예전처럼 '그만'까지 계속 듣는다",
          _rc39c == 0 and _runs39 == ["메모장 열어", "계산기 열어"], str(_runs39))

    # ── main --듣기-한번 (모의 listener) + WhisperListener 실제 파이프(모의 녹음·인식)
    _old_vh39 = B.vh_듣기
    _old_run39 = B._listen_default_runner
    try:
        _calls39m = []

        def _mock_run39(goal, mode=None):
            _calls39m.append((goal, mode))
            return {"완료": True, "결과": f"완료: {goal}"}

        B._listen_default_runner = _mock_run39
        B.vh_듣기 = lambda *a, **k: _Fl39(["다음 탭", "계산기 열어", "그만"])
        _rc_m39, _outs_m39, _spoken_m39 = _main_capture(
            ["화면조작_빠름.py", "--모드", "dry", "--듣기-한번", "--말하기", "on"], speak=True)
        check("main --듣기-한번: 한 문장만 runner(모드 dry)·결과 JSON 1줄·말하기 1회",
              _rc_m39 == 0 and _calls39m == [("다음 탭", "dry")] and len(_outs_m39) == 1
              and _outs_m39[0].get("결과") == "완료: 다음 탭" and _spoken_m39 == ["완료: 다음 탭"],
              f"rc={_rc_m39} calls={_calls39m} outs={_outs_m39} spoken={_spoken_m39}")
        B._listen_default_runner = _old_run39
        _w39d = _tmp39 / "pipe.wav"
        B.write_wav_pcm16(_w39d, _np39.zeros(1600, dtype=_np39.int16), 16000)
        _rec_seq39 = iter([{"ok": True, "path": str(_w39d), "sec": 0.5, "reason": "무음 1.2초", "temp": False}, None])
        B.vh_듣기 = lambda *a, **k: B.vh_듣기_whisper(recorder=lambda: next(_rec_seq39, None),
                                                      transcriber=lambda p: ("엔터", "Whisper 음성 인식 성공"))
        _rc_m39b, _outs_m39b, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--듣기-한번"], speak=False)
        check("main --듣기-한번 + WhisperListener(모의): 녹음→Whisper 인식→'엔터' 즉시명령 실행→1회 후 종료",
              _rc_m39b == 0 and len(_outs_m39b) == 1 and _outs_m39b[0].get("즉시") is True
              and _outs_m39b[0].get("명령") == "엔터" and _outs_m39b[0].get("완료") is True,
              f"rc={_rc_m39b} {_outs_m39b}")
        B.vh_듣기 = lambda *a, **k: _Fl39([], ok=False, error="로컬 Whisper 를 쓸 수 없고(A), Windows 음성 인식기도 없습니다(B)")
        _rc_m39c, _outs_m39c, _ = _main_capture(["화면조작_빠름.py", "--듣기"], speak=False)
        check("main --듣기: Whisper·Windows 둘 다 없음 → 안내·rc 2·--voice-file 안내",
              _rc_m39c == 2 and _outs_m39c and _outs_m39c[-1].get("완료") is False
              and "음성 인식기" in _outs_m39c[-1].get("이유", "") and "--voice-file" in _outs_m39c[-1].get("이유", ""),
              f"rc={_rc_m39c} {_outs_m39c}")
    finally:
        B.vh_듣기 = _old_vh39
        B._listen_default_runner = _old_run39
        B.CFG["mode"] = "drive"

    # ── --voice-file: Whisper 먼저 → Windows 폴백
    _calls39w = []

    def _whisper_ok39(p):
        _calls39w.append("w")
        return "메모장 열어", "Whisper 음성 인식 성공"

    def _win_ok39(p):
        _calls39w.append("win")
        return "계산기 열어", "음성 인식 성공"

    _t_any, _m_any = B.recognize_any_wav("가짜.wav", whisper_fn=_whisper_ok39, windows_fn=_win_ok39)
    check("recognize_any_wav: Whisper 성공 → Whisper 문장·Windows 안 부름",
          _t_any == "메모장 열어" and _calls39w == ["w"] and "Whisper" in _m_any, f"{_t_any} {_calls39w} {_m_any}")
    _calls39w.clear()
    _t_any2, _m_any2 = B.recognize_any_wav("가짜.wav", whisper_fn=lambda p: (None, "Whisper 실패: 모델 없음"),
                                           windows_fn=_win_ok39)
    check("recognize_any_wav: Whisper 실패 → Windows 인식기로 폴백",
          _t_any2 == "계산기 열어" and _calls39w == ["win"] and "Whisper 실패" in _m_any2,
          f"{_t_any2} {_calls39w} {_m_any2}")
    _t_any3, _m_any3 = B.recognize_any_wav("가짜.wav", whisper_fn=lambda p: (None, "Whisper 실패: A"),
                                           windows_fn=lambda p: (None, "Windows 실패: B"))
    check("recognize_any_wav: 둘 다 실패 → (None, 두 안내)",
          _t_any3 is None and "Whisper 실패: A" in _m_any3 and "Windows 실패: B" in _m_any3, _m_any3)
    _old_wt39 = B.whisper_transcribe
    _old_rw39 = B.recognize_wav
    try:
        B.whisper_transcribe = lambda p, **k: ("엔터", "Whisper 음성 인식 성공")
        B.recognize_wav = lambda p: (_ for _ in ()).throw(AssertionError("Windows 인식기를 부르면 안 됨"))
        _rc_v39, _outs_v39, _ = _main_capture(["화면조작_빠름.py", "--모드", "dry", "--voice-file", "가짜.wav"])
        check("main --voice-file: Whisper 로 먼저 인식(Windows 안 부름) → 즉시명령 실행",
              _rc_v39 == 0 and len(_outs_v39) == 1 and _outs_v39[0].get("즉시") is True
              and _outs_v39[0].get("명령") == "엔터", f"rc={_rc_v39} {_outs_v39}")
    finally:
        B.whisper_transcribe = _old_wt39
        B.recognize_wav = _old_rw39
finally:
    shutil.rmtree(_tmp39, ignore_errors=True)

print("== 40. 10차(Freefall 이식) ① 변화 게이트 + 하트비트 ==")
_im_a40 = Image.new("RGB", (320, 180), (10, 20, 30))
_im_b40 = Image.new("RGB", (320, 180), (250, 240, 230))


class _Clock40:
    """시계를 손으로 돌리는 시험용 시계(하트비트·게이트를 결정적으로 확인)."""

    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


ring40 = B.FrameRing(8)
ck40 = _Clock40()
_q40 = [(_im_a40, _im_a40, _im_a40, _im_a40)][0]
_i40 = [0]


def _grab_same40():
    im = _q40[_i40[0]]
    _i40[0] += 1
    return im


cap40 = B.StreamCapturer(ring40, fps=8, grabber=_grab_same40, clock=ck40, gate=(True, 0.6, 1.0))
pushed40 = []
for _ in range(4):
    ck40.t += 0.05
    pushed40.append(cap40.capture_once())
check("게이트: 같은 화면 4장 중 1장만 링에", sum(pushed40) == 1 and cap40.frames == 1, f"{pushed40} frames={cap40.frames}")
check("게이트: 나머지는 버림으로 세고 캡처 자체는 4회", cap40.dropped == 3 and cap40.captured == 4,
      f"버림 {cap40.dropped} 캡처 {cap40.captured}")
check("게이트: 변화로 등록한 수는 1(changes)", cap40.changes == 1, str(cap40.changes))
check("게이트: 링에는 등록된 것만 들어감", len(ring40) == 1, str(len(ring40)))

ring40b = B.FrameRing(8)
ck40b = _Clock40()
_alt40 = [_im_a40, _im_b40, _im_a40, _im_b40]
_j40 = [0]


def _grab_alt40():
    im = _alt40[_j40[0] % 4]
    _j40[0] += 1
    return im


cap40b = B.StreamCapturer(ring40b, fps=8, grabber=_grab_alt40, clock=ck40b, gate=(True, 0.6, 5.0))
okb40 = []
for _ in range(4):
    ck40b.t += 0.05
    okb40.append(cap40b.capture_once())
check("게이트: 화면이 바뀌면 하트비트 전에도 전부 등록", all(okb40) and cap40b.frames == 4 and cap40b.dropped == 0,
      f"{okb40} frames={cap40b.frames}")
check("게이트: 바뀐 프레임은 changes 에 전부 세짐", cap40b.changes == 4, str(cap40b.changes))

ring40c = B.FrameRing(8)
cap40c = B.StreamCapturer(ring40c, fps=8, grabber=lambda: _im_a40, clock=_Clock40(), gate=(False, 0.6, 10.0))
okc40 = [cap40c.capture_once() for _ in range(4)]
check("게이트 끄면(gate=false) 같은 화면도 전부 등록(5차 흐름)", all(okc40) and cap40c.frames == 4 and cap40c.dropped == 0,
      f"frames={cap40c.frames}")

ring40d = B.FrameRing(8)
ck40d = _Clock40()
cap40d = B.StreamCapturer(ring40d, fps=8, grabber=lambda: _im_a40, clock=ck40d, gate=(True, 0.6, 1.0))
hb40 = []
for _ in range(4):
    ck40d.t += 1.0            # 매번 1초씩 지남 → 하트비트로 전부 등록
    hb40.append(cap40d.capture_once())
check("하트비트: 안 바뀌어도 heartbeat_s 마다 1장 등록", all(hb40) and cap40d.frames == 4, f"{cap40d.frames}")
check("하트비트 등록은 changes 에 세지 않음(첫 장만 변화)", cap40d.changes == 1, str(cap40d.changes))

g40 = B.StreamCapturer(B.FrameRing(4), fps=8, grabber=lambda: _im_a40, clock=_Clock40(), gate=(True, 0.6, 1.0))
th_a40 = B.make_thumb(_im_a40)
th_b40 = B.make_thumb(_im_b40)
check("gate_keep: 첫 프레임은 무조건 등록", g40.gate_keep(th_a40, 10.0) is True)
g40.last_pushed_thumb = th_a40
g40.last_pushed_t = 10.0
check("gate_keep: 같은 화면 + 하트비트 전 → 버림", g40.gate_keep(th_a40, 10.5) is False)
check("gate_keep: 화면이 바뀌면 등록", g40.gate_keep(th_b40, 10.5) is True)
check("gate_keep: 하트비트가 지나면 같은 화면도 등록", g40.gate_keep(th_a40, 11.2) is True)
g40.note_frame(th_b40)
check("note_frame: 밖에서 넣은 프레임도 게이트 기준에 반영",
      g40.last_pushed_thumb == th_b40 and g40.last_pushed_t == g40.clock(), str(g40.last_pushed_t))
check("changed_vs_last: 기준과 같으면 False", g40.changed_vs_last(th_b40) is False and g40.changed_vs_last(th_a40) is True)
check("CONFIG 기본값: 게이트 켜짐·250ms", B.CONFIG_DEFAULTS["stream_change_gate"] is True
      and int(B.CONFIG_DEFAULTS["stream_heartbeat_ms"]) == 250
      and float(B.CONFIG_DEFAULTS["stream_change_threshold"]) == 0.6,
      f"{B.CONFIG_DEFAULTS['stream_change_gate']}/{B.CONFIG_DEFAULTS['stream_heartbeat_ms']}")
check("config 파일에도 10차 키가 들어 있음",
      all(k in B.CFG for k in ("stream_change_gate", "stream_change_threshold", "stream_heartbeat_ms",
                               "element_recheck", "element_stale_px", "inspect_target", "inspect_max_scale",
                               "instant_repeat_window_s", "instant_page_fraction")), "")

print("== 40-2. 10차(Freefall 여섯 시계) 관찰 시계·사진 나이 ==")
ring41 = B.FrameRing(4)
_now41 = time.time()
ring41.push("AAA", b"x" * 2304, 640, 400, ts=_now41 - 0.4)
ring41.push("BBB", b"y" * 2304, 640, 400, ts=_now41 - 0.1)
ctx41 = {"ring": ring41, "capturer": None, "interval": 0.125, "fps": 8, "max_frames": 4}
imgs41, _cm41, _tm41, sz41, _sq41 = B.take_step_frames(ctx41)
check("take_step_frames: 사진 2장 + 마지막 크기 유지", len(imgs41) == 2 and sz41 == (640, 400), f"{len(imgs41)} {sz41}")
check("관찰 시계: ages(초) 계산", len(B._FRAME_AGES.get("ages") or []) == 2, str(B._FRAME_AGES.get("ages")))
check("관찰 시계: 마지막 사진 나이 ms", 0 < int(B._FRAME_AGES.get("age_ms") or 0) < 1000, str(B._FRAME_AGES.get("age_ms")))
rec41 = B.log_step_timing(1, 10, 20, 5, 5, extra={"테스트": 1})
check("단계시간 로그에 관찰_ms 기록", int(rec41.get("관찰_ms", -1)) >= 0, str(rec41.get("관찰_ms")))
_old_ages41 = dict(B._FRAME_AGES)
B._FRAME_AGES["ages"] = None
B._FRAME_AGES["age_ms"] = None
check("나이 없으면 관찰_ms 없음", "관찰_ms" not in B.log_step_timing(2, 10, 20, 5, 5))
B._FRAME_AGES.update(_old_ages41)
f42 = B.frame_order_note(4)
check("frame_order_note(4장)는 예전 문구 그대로", f42.startswith("사진 순서:") and "3프레임 전 화면" in f42
      and "4)은 지금 화면(마지막)" in f42 and "좌표는 **마지막 사진** 기준." in f42, f42)
f42b = B.frame_order_note(5, inspect=True)
check("frame_order_note(확대 포함): 1) 은 확대 그림·마지막은 5)", "1) 방금 요청한 부분 확대 그림" in f42b
      and "2) 3프레임 전 화면" in f42b and "5)은 지금 화면(마지막)" in f42b, f42b)
f42c = B.frame_order_note(3, ages=[1.2, 0.5, 0.1])
check("frame_order_note(나이): '1.2초 전 화면'", "1) 1.2초 전 화면" in f42c and "3)은 0.1초 전 화면(마지막)" in f42c, f42c)
check("frame_order_note: 나이 개수 다르면 예전 문구", "2프레임 전 화면" in B.frame_order_note(3, ages=[1.2, 0.5]))
fa42 = B.frame_age_note(3, [1.2, 0.5, 0.1])
check("frame_age_note 문구", "사진 나이" in fa42 and "1=1.2초 전" in fa42 and "3=0.1초 전" in fa42, fa42)
check("frame_age_note: 1장이면 빈 문구", B.frame_age_note(1, [0.1]) == "" and B.frame_age_note(3, None) == "")
_old_ub42 = B.CFG.get("uia_buttons")
B.CFG["uia_buttons"] = False
try:
    p42 = B.build_user_prompt("목표", 1, "직전", size=(640, 360), frames=4, ages=[1.2, 0.5, 0.1],
                              inspect_note="맨 앞 사진은 방금 요청한 부분 확대 그림입니다")
    check("user 글에 사진 나이 줄", "사진 나이" in p42 and "1.2초 전" in p42)
    check("user 글에 확대 안내 + 번호 밀림", "맨 앞 사진은 방금 요청한 부분 확대 그림입니다" in p42
          and "2) 1.2초 전 화면" in p42, p42[:200])
    p42n = B.build_user_prompt("목표", 1, "직전", size=(640, 360), frames=3, ages=[1.2, 0.5, 0.1], inspect_note="")
    check("user 글: 확대 안내 없으면 1) 부터", "1) 1.2초 전 화면" in p42n and "부분 확대" not in p42n, p42n[:200])
finally:
    B.CFG["uia_buttons"] = _old_ub42

print("== 40-3. 10차(Freefall 요소 번호) 표·번호 지정·실행 전 재확인 ==")


class _G43:
    def __init__(self):
        self.calls = []

    def hotkey(self, *k):
        self.calls.append(("hotkey", k))

    def press(self, k):
        self.calls.append(("press", k))

    def write(self, t, **k):
        self.calls.append(("write", t))

    def scroll(self, n):
        self.calls.append(("scroll", n))


virt43 = (0, 0, 2560, 1440)
real_virt43 = B.B._virt
B.B._virt = lambda: virt43
items43 = [
    {"name": "저장", "role": "버튼", "type": "ButtonControl", "sx": 1280, "sy": 720,
     "rx": 1200, "ry": 690, "rw": 160, "rh": 60},
    {"name": "검색", "role": "입력칸", "type": "EditControl", "sx": 300, "sy": 60,
     "rx": 100, "ry": 40, "rw": 400, "rh": 40},
]
try:
    check("screen_to_photo_pt: 화면 2560 → 사진 640", B.screen_to_photo_pt(1280, 720, (640, 360)) == (320, 180),
          str(B.screen_to_photo_pt(1280, 720, (640, 360))))
    check("screen_to_photo_pt: 사진 2560 이면 그대로", B.screen_to_photo_pt(1280, 720, (2560, 1440)) == (1280, 720))
    check("_role_of: Button→버튼 / Edit→입력칸", B._role_of("ButtonControl") == "버튼"
          and B._role_of("EditControl") == "입력칸" and B._role_of("Whatever") == "요소")
    rd43 = B.read_controls(maxn=40, walk_fn=lambda: list(items43))
    check("read_controls(주입): 2개 그대로", len(rd43) == 2 and rd43[0]["name"] == "저장", str(rd43)[:60])
    check("read_controls: maxn 제한", len(B.read_controls(maxn=1, walk_fn=lambda: list(items43))) == 1)
    tbl43 = B.element_table_text(rd43, (640, 360))
    check("요소 표: 번호 + 사진 픽셀 좌표", tbl43.startswith("#1 버튼 '저장'(320,180)")
          and "#2 입력칸 '검색'(75,15)" in tbl43, tbl43)
    check("요소 표: 빈 목록이면 빈 문자열", B.element_table_text([], (640, 360)) == "")
    real_rc43 = B.read_controls
    def _rc43(maxn=40, walk_fn=None):
        src = walk_fn() if walk_fn is not None else items43
        return [dict(x) for x in src][:maxn]
    B.read_controls = _rc43
    try:
        hint43 = B.buttons_hint(photo_size=(640, 360))
        check("buttons_hint: '#N 종류 이름(사진x,사진y)' 형식", "조작 가능한 요소" in hint43
              and "#1 버튼 '저장'(320,180)" in hint43, hint43[:100])
        check("buttons_hint: ELEMENTS 에 번호로 기억", B.ELEMENTS.get(1, {}).get("name") == "저장"
              and B.ELEMENTS.get(2, {}).get("sx") == 300, str(sorted(B.ELEMENTS)))
        ok_t43, info43, _w43 = B.element_target(1)
        bad_t43, none43, why43 = B.element_target(9)
        check("element_target: 1번 찾음 / 없는 번호는 안내", ok_t43 and info43["name"] == "저장"
              and bad_t43 is False and none43 is None and "#9" in why43, why43)
        check("element_target: 번호 형식 오류 안내", B.element_target("abc")[0] is False)
        check("재확인: 그대로면 통과", B.element_still_valid(items43[0], walk_fn=lambda: list(items43))[0] is True)
        moved43 = [dict(items43[0], sx=1280, sy=880), dict(items43[1])]
        mv_ok43, mv_why43 = B.element_still_valid(items43[0], walk_fn=lambda: moved43)
        check("재확인: 160px 움직이면 거부", mv_ok43 is False and "위치가 바뀜" in mv_why43, mv_why43)
        gone_ok43, gone_why43 = B.element_still_valid(items43[0], walk_fn=lambda: [dict(items43[1])])
        check("재확인: 사라지면 거부", gone_ok43 is False and "더 이상 찾을 수 없음" in gone_why43, gone_why43)
        tol43 = [dict(items43[0], sx=1282, sy=722), dict(items43[1])]
        check("재확인: 허용 오차(4px) 안은 통과", B.element_still_valid(items43[0], walk_fn=lambda: tol43)[0] is True)
        check("재확인: 다시 읽을 수 없으면 막지 않음", B.element_still_valid(items43[0], walk_fn=lambda: [])[0] is True)
        _old_er43 = B.CFG.get("element_recheck")
        B.CFG["element_recheck"] = False
        check("element_recheck:false 면 확인 생략",
              B.element_still_valid(items43[0], walk_fn=lambda: [dict(items43[1])])[0] is True)
        B.CFG["element_recheck"] = _old_er43
        _old_mode43 = B.CFG.get("mode")
        B.CFG["mode"] = "dry"
        ok_d43, how_d43, _a43, _w43 = B.run_action({"행동": "click", "번호": 1})
        check("dry: 번호 클릭은 입력 생략으로 안내", ok_d43 is True and "#1" in how_d43
              and "dry(입력 생략)" in how_d43, how_d43)
        ok_nx43, how_nx43, _, _ = B.run_action({"행동": "click", "번호": 77})
        check("dry: 없는 번호는 실패", ok_nx43 is False and "#77" in how_nx43, how_nx43)
        ok_dt43, how_dt43, _, _ = B.run_action({"행동": "type", "번호": 2, "텍스트": "안녕"})
        check("dry: 번호 입력칸에 글자", ok_dt43 is True and "입력 #2" in how_dt43, how_dt43)
        _old_el43 = dict(B.ELEMENTS)
        B.set_elements([dict(items43[0], name="비밀번호", role="입력칸", type="EditControl")])
        ok_pw43, how_pw43, _, _ = B.run_action({"행동": "type", "번호": 1, "텍스트": "1234"})
        check("번호 입력: 비밀번호칸은 거부", ok_pw43 is False and "비밀번호" in how_pw43, how_pw43)
        B.set_elements(items43)
        calls_mc43 = []
        real_mc43 = B.mouse_click
        real_mk43 = B.mark_cursor
        real_pg43 = B.B._pyautogui
        real_cc43 = B._clip_copy
        g43 = _G43()
        B.mouse_click = lambda *a, **k: calls_mc43.append(a)
        B.mark_cursor = lambda *a, **k: None
        B.B._pyautogui = lambda: g43
        B._clip_copy = lambda t: None
        B.CFG["mode"] = "drive"
        try:
            ok_v43, how_v43, _, _ = B.run_action({"행동": "click", "번호": 1}, prefetch=True)
            check("drive: 번호 클릭이 화면 좌표(1280,720)로 실행", ok_v43 is True and calls_mc43
                  and calls_mc43[0][:2] == (1280, 720) and "번호 지정" in how_v43, f"{calls_mc43} {how_v43}")
            calls_mc43.clear()
            real_esv43 = B.element_still_valid
            B.element_still_valid = lambda info, walk_fn=None: (False, "'저장' 위치가 바뀜(1,1px 어긋남)")
            try:
                ok_st43, how_st43, _, _ = B.run_action({"행동": "click", "번호": 1}, prefetch=True)
                check("drive: 재확인 실패면 클릭하지 않음", ok_st43 is False and "위치가 바뀜" in how_st43
                      and not calls_mc43, f"{ok_st43} {calls_mc43}")
            finally:
                B.element_still_valid = real_esv43
            calls_mc43.clear()
            ok_ty43, how_ty43, _, _ = B.run_action({"행동": "type", "번호": 2, "텍스트": "abc"}, prefetch=True)
            check("drive: 번호 입력은 그 칸을 누르고 붙여넣기", ok_ty43 is True and calls_mc43
                  and calls_mc43[0][:2] == (300, 60) and "#2" in how_ty43 and "붙여넣기" in how_ty43,
                  f"{calls_mc43[:1]} {how_ty43}")
            check("drive: 붙여넣기 키조합이 모의 pyautogui 로 들어감",
                  ("hotkey", ("ctrl", "v")) in g43.calls, str(g43.calls[:3]))
        finally:
            B.mouse_click = real_mc43
            B.mark_cursor = real_mk43
            B.B._pyautogui = real_pg43
            B._clip_copy = real_cc43
            B.CFG["mode"] = _old_mode43
            B.ELEMENTS.clear()
            B.ELEMENTS.update(_old_el43)
        _old_ub43 = B.CFG.get("uia_buttons")
        B.CFG["uia_buttons"] = True
        try:
            p43 = B.build_user_prompt("목표", 1, "직전", size=(640, 360), frames=1, inspect_note="")
            check("user 글: 요소 표가 사진 픽셀로 들어감", "#1 버튼 '저장'(320,180)" in p43
                  and "조작 가능한 요소" in p43, p43[-220:])
            p43b = B.build_user_prompt("목표", 1, "직전", size=(2560, 1440), frames=1, inspect_note="")
            check("user 글: 사진이 원본 크기면 표 좌표도 원본 기준", "#1 버튼 '저장'(1280,720)" in p43b, p43b[-220:])
        finally:
            B.CFG["uia_buttons"] = _old_ub43
    finally:
        B.read_controls = real_rc43
finally:
    B.B._virt = real_virt43

print("== 40-4. 10차(Freefall inspect) 부분 확대 ==")
im44 = Image.new("RGB", (2560, 1440), (20, 20, 20))
real_virt44 = B.B._virt
B.B._virt = lambda: (0, 0, 2560, 1440)
B.INSPECT.update({"b64": None, "w": 0, "h": 0, "box": None, "note": ""})
try:
    c44 = B.crop_inspect_image(im44, 100, 100, 50, 25, photo_size=(640, 360))
    check("crop_inspect: 사진 좌표 → 원본 사각형 (400,400,200x100)",
          c44 is not None and c44["box"] == (400, 400, 200, 100), str(c44 and c44["box"]))
    check("crop_inspect: 긴 변을 목표(640)까지 확대", c44 is not None and (c44["w"], c44["h"]) == (640, 320),
          str(c44 and (c44["w"], c44["h"])))
    check("crop_inspect: b64 는 JPEG", c44 is not None and base64.b64decode(c44["b64"])[:2] == b"\xff\xd8")
    check("crop_inspect: 최대 배율(4배)을 넘기지 않음",
          (lambda cc: cc is not None and cc["w"] == 40 and cc["h"] == 20)(
              B.crop_inspect_image(im44, 0, 0, 10, 5, photo_size=(2560, 1440), target=640, max_scale=4.0)))
    check("crop_inspect: w·h 가 0 이하 → None",
          B.crop_inspect_image(im44, 10, 10, 0, 5, photo_size=(640, 360)) is None)
    check("crop_inspect: 화면 밖 → None", B.crop_inspect_image(im44, 5000, 5000, 50, 50, photo_size=(640, 360)) is None)
    check("crop_inspect: 숫자가 아니면 → None", B.crop_inspect_image(im44, "가", 1, 10, 10, photo_size=(640, 360)) is None)
    ok_i44, how_i44 = B.request_inspect(100, 100, 50, 25, photo_size=(640, 360), grabber=lambda: im44)
    check("request_inspect: 성공하면 INSPECT 에 그림", ok_i44 is True and B.INSPECT["b64"]
          and B.INSPECT["box"] == (400, 400, 200, 100), how_i44)
    pend44 = B.INSPECT["b64"]
    imgs44, note44 = B.attach_inspect(["SCREEN1", "SCREEN2"])
    check("attach_inspect: 확대 그림을 맨 앞에 붙임", imgs44[0] == pend44 and imgs44[1:] == ["SCREEN1", "SCREEN2"],
          str(len(imgs44)))
    check("attach_inspect: 안내 문구", "부분 확대" in note44 and "좌표를 고를 때는 쓰지 마라" in note44, note44[:70])
    check("attach_inspect: 붙인 뒤 대기 해제", B.INSPECT["b64"] is None)
    imgs44b, note44b = B.attach_inspect(["ONLY"])
    check("attach_inspect: 대기 없으면 그대로·안내 비움", imgs44b == ["ONLY"] and note44b == ""
          and B.INSPECT["note"] == "")
    B.INSPECT.update({"b64": "INSP", "w": 640, "h": 320, "box": (1, 2, 3, 4), "note": ""})
    ring44 = B.FrameRing(4)
    ring44.push("F1", b"z" * 2304, 640, 360)
    ring44.push("F2", b"z" * 2304, 640, 360)
    ctx44 = {"ring": ring44, "capturer": None, "interval": 0.125, "fps": 8, "max_frames": 2}
    im44s, _c44, _t44, sz44, _s44 = B.take_step_frames(ctx44)
    check("take_step_frames: 확대가 맨 앞·마지막은 화면 프레임(크기 유지)",
          im44s == ["INSP", "F1", "F2"] and sz44 == (640, 360), str(im44s))
    B.INSPECT["note"] = ""
    real_grab44 = B.grab_image
    _old_mode44 = B.CFG.get("mode")
    B.CFG["mode"] = "dry"
    try:
        B.grab_image = lambda: im44
        ok_x44, how_x44, _, _ = B.run_action({"행동": "확대", "x": 100, "y": 100, "w": 50, "h": 25})
        check("dry 모드에서도 확대는 실제로 동작(읽기 전용)", ok_x44 is True and bool(B.INSPECT["b64"]), how_x44)
        B.INSPECT.update({"b64": None, "w": 0, "h": 0, "box": None})
        ok_x44b, how_x44b, _, _ = B.run_action({"행동": "inspect", "x": 100, "y": 100, "w": 0, "h": 25})
        check("확대: w 가 0 이하면 실패", ok_x44b is False and "양수" in how_x44b, how_x44b)
        ok_x44c, how_x44c, _, _ = B.run_action({"행동": "확대", "x": "가", "y": 1, "w": 10, "h": 10})
        check("확대: 영역 형식 오류 안내", ok_x44c is False and "형식" in how_x44c, how_x44c)
        B.grab_image = lambda: None
        ok_x44d, how_x44d, _, _ = B.run_action({"행동": "확대", "x": 1, "y": 1, "w": 10, "h": 10})
        check("확대: 캡처 실패 안내", ok_x44d is False and "캡처" in how_x44d, how_x44d)
    finally:
        B.grab_image = real_grab44
        B.CFG["mode"] = _old_mode44
        B.INSPECT.update({"b64": None, "w": 0, "h": 0, "box": None, "note": ""})
finally:
    B.B._virt = real_virt44

print("== 40-5. 10차(Freefall instant) 즉시 명령 문법 보강 ==")
real_virt45 = B.B._virt
B.B._virt = lambda: (0, 0, 2560, 1440)
_old_il45 = dict(B.INSTANT_LAST)
_old_mode45 = B.CFG.get("mode")
try:
    check("page_notches: 1페이지 = 화면 세로의 85% / 120px", B.page_notches(1.0, 1440) == 10, str(B.page_notches(1.0, 1440)))
    check("page_notches: 반 페이지는 절반", B.page_notches(0.5, 1440) == 5, str(B.page_notches(0.5, 1440)))
    check("page_notches: 상한 30눈금", B.page_notches(99.0, 1440) == 30, str(B.page_notches(99.0, 1440)))
    pg1 = B.parse_instant("한 페이지 아래")
    check("즉시: '한 페이지 아래' → 스크롤 아래 10눈금", pg1 and pg1["행동"] == "스크롤"
          and pg1["방향"] == "아래" and pg1["양"] == 10, str(pg1))
    check("즉시: 'page down' 도 같고 'page up' 은 위", B.parse_instant("page down")["양"] == 10
          and B.parse_instant("page up")["방향"] == "위", str(B.parse_instant("page up")))
    check("즉시: '반 페이지 위' 는 절반·위", B.parse_instant("반 페이지 위")["양"] == 5
          and B.parse_instant("반 페이지 위")["방향"] == "위")
    check("즉시: '두 페이지 아래' 는 두 배", B.parse_instant("두 페이지 아래")["양"] == 20,
          str(B.parse_instant("두 페이지 아래")))
    check("즉시: '스크롤 한 화면 아래' 도 페이지 스크롤", B.parse_instant("스크롤 한 화면 아래")["양"] == 10,
          str(B.parse_instant("스크롤 한 화면 아래")))
    check("즉시: '스크롤 아래 5' → 5눈금", B.parse_instant("스크롤 아래 5")["양"] == 5, str(B.parse_instant("스크롤 아래 5")))
    check("즉시: 'scroll down 3' → 3눈금", B.parse_instant("scroll down 3")["양"] == 3)
    check("즉시: '아래 4칸' → 4눈금", B.parse_instant("아래 4칸")["양"] == 4, str(B.parse_instant("아래 4칸")))
    check("즉시: '스크롤 아래' 는 예전 그대로 3눈금", B.parse_instant("스크롤 아래")["양"] == 3)
    check("즉시: '스크롤 아래 조금 더' 는 예전 그대로 6눈금", B.parse_instant("스크롤 아래 조금 더")["양"] == 6)
    check("즉시: 우클릭", B.parse_instant("우클릭") == {"행동": "클릭", "단추": "오른쪽", "말": "우클릭"},
          str(B.parse_instant("우클릭")))
    check("즉시: '오른쪽 클릭' 도 우클릭", B.parse_instant("오른쪽 클릭")["단추"] == "오른쪽")
    check("즉시: '더블 클릭' 은 더블", B.parse_instant("더블 클릭")["더블"] is True)
    check("즉시: '클릭' 은 예전 그대로(단추 없음)", B.parse_instant("클릭") == {"행동": "클릭", "말": "클릭"})
    check("즉시: '키 ctrl+t'", B.parse_instant("키 ctrl+t")["키"] == ["ctrl", "t"], str(B.parse_instant("키 ctrl+t")))
    check("즉시: 'press ctrl+t'", B.parse_instant("press ctrl+t")["키"] == ["ctrl", "t"])
    check("즉시: 'ctrl+s 누르기'", B.parse_instant("ctrl+s 누르기")["키"] == ["ctrl", "s"],
          str(B.parse_instant("ctrl+s 누르기")))
    check("즉시: '단축키 ctrl+s'", B.parse_instant("단축키 ctrl+s")["키"] == ["ctrl", "s"])
    check("즉시: 'ctrl+t' 맨 그대로도 예전대로", B.parse_instant("ctrl+t")["키"] == ["ctrl", "t"])
    check("즉시: 되돌리기 → ctrl+z", B.parse_instant("되돌리기")["키"] == ["ctrl", "z"])
    check("즉시: undo 도 되돌리기", B.parse_instant("undo")["키"] == ["ctrl", "z"])
    check("즉시: 찾기 → ctrl+f", B.parse_instant("찾기")["키"] == ["ctrl", "f"])
    check("즉시: 새로고침 → ctrl+r", B.parse_instant("새로고침")["키"] == ["ctrl", "r"]
          and B.parse_instant("reload")["키"] == ["ctrl", "r"])
    check("즉시: '제발 다음 탭 해주세요' → 다음 탭", B.parse_instant("제발 다음 탭 해주세요")["키"] == ["ctrl", "tab"],
          str(B.parse_instant("제발 다음 탭 해주세요")))
    check("즉시: '비서야 스크롤 아래 해줘' → 스크롤 아래", B.parse_instant("비서야 스크롤 아래 해줘")["행동"] == "스크롤",
          str(B.parse_instant("비서야 스크롤 아래 해줘")))
    check("strip_polite: 앞뒤 정중한 말만 걷어냄", B.strip_polite("제발 붙여넣기 해주세요") == "붙여넣기"
          and B.strip_polite("타입 안녕하세요") == "타입 안녕하세요", B.strip_polite("제발 붙여넣기 해주세요"))
    check("즉시: '열기 github.com' → https 붙여 실행", B.parse_instant("열기 github.com")["명령"] == "https://github.com",
          str(B.parse_instant("열기 github.com")))
    check("즉시: 말투 마침표('Amazon.com.')는 걷어내고 https", B.parse_instant("open Amazon.com.")["명령"] == "https://Amazon.com",
          str(B.parse_instant("open Amazon.com.")))
    check("즉시: '열기 https://a.b/c' 는 그대로", B.parse_instant("열기 https://a.b/c")["명령"] == "https://a.b/c")
    check("즉시: instant_url 은 앱 이름이면 None", B.instant_url("메모장") is None
          and B.instant_url("mailto:a@b.com") == "mailto:a@b.com")
    check("즉시: '열기 메모장' 은 예전대로 notepad", B.parse_instant("열기 메모장")["명령"] == "notepad")
    check("즉시: '그냥 문장' 은 여전히 문법 아님", B.parse_instant("그냥 문장") is None)
    check("즉시: '메모장 열고 저장해' 같은 긴 문장은 모델로", B.parse_instant("메모장 열고 저장해") is None)
    B.INSTANT_LAST.update({"text": "스크롤 아래", "t": time.time()})
    rd45 = B.parse_instant("조금 더")
    check("즉시: 15초 안 '조금 더' → 직전 스크롤 2배", rd45 and rd45["양"] == 6 and rd45.get("반복") is True, str(rd45))
    check("즉시: 15초 안 '다시' 도 반복", B.parse_instant("다시")["양"] == 6)
    B.INSTANT_LAST.update({"text": "스크롤 아래", "t": time.time() - 99})
    check("즉시: 15초 지난 '다시' 는 문법 아님(보통 흐름으로)", B.parse_instant("다시") is None)
    B.INSTANT_LAST.update({"text": "스크롤 아래", "t": 0.0})
    check("즉시: 기준 시각이 없으면 방금 명령으로 본다", B.parse_instant("다시")["양"] == 6)
    B.INSTANT_LAST.update({"text": None, "t": 0.0})
    check("즉시: 직전 명령이 없으면 '다시' 는 None", B.parse_instant("다시") is None)
    B.CFG["mode"] = "dry"
    B.INSTANT_LAST.update({"text": None, "t": 0.0})
    r45 = B.run_instant("한 페이지 아래", mode="dry")
    check("run_instant('한 페이지 아래') dry → 완료", r45.get("완료") is True and r45.get("즉시") is True
          and r45.get("행동") == "스크롤", str(r45)[:120])
    check("run_instant: 직전 문장·시각을 기억('다시'용)", B.INSTANT_LAST["text"] == "한 페이지 아래"
          and float(B.INSTANT_LAST["t"]) > 0, str(B.INSTANT_LAST))
    r45b = B.run_instant("제발 다음 탭 해주세요", mode="dry")
    check("run_instant: 정중한 말도 즉시 실행", r45b.get("완료") is True and r45b.get("행동") == "hotkey",
          str(r45b)[:120])
    check("run_instant: 기억하는 문장은 정중한 말을 걷어낸 것", B.INSTANT_LAST["text"] == "다음 탭",
          str(B.INSTANT_LAST["text"]))
    r45c = B.run_instant("우클릭", mode="dry")
    check("run_instant('우클릭') dry → 완료", r45c.get("완료") is True and "우클릭" in str(r45c), str(r45c)[:120])
    r45d = B.run_instant("우클릭", mode="background")
    check("background 모드 우클릭은 이유를 대고 실패", r45d.get("완료") is False
          and "background" in str(r45d.get("이유")), str(r45d)[:150])
    check("SYSTEM 에 번호 클릭·입력 안내", '"번호":3' in B.SYSTEM and "조작 가능한 요소" in B.SYSTEM)
    check("SYSTEM 에 확대 행동 안내", '"확대"' in B.SYSTEM and "읽기 전용" in B.SYSTEM)
    check("머리말 문서에 10차 설명", "10차(오픈소스 Freefall" in open(B.__file__, encoding="utf-8").read())
    _src_mcp45 = open(str(B.HERE / "mcp_빠름.py"), encoding="utf-8").read()
    check("mcp_빠름.py 서버 버전 10.0", '"version": "10.0"' in _src_mcp45 and '"9.0"' not in _src_mcp45)
    _src_rp45 = open(str(B.HERE / "replay_빠름.py"), encoding="utf-8").read()
    check("replay_빠름.py 에 관찰_ms 열", '"관찰_ms"' in _src_rp45 and "프리페치_대기_ms  관찰_ms" in _src_rp45)
finally:
    B.INSTANT_LAST.update(_old_il45)
    B.CFG["mode"] = _old_mode45
    B.B._virt = real_virt45
    B.INSPECT.update({"b64": None, "w": 0, "h": 0, "box": None, "note": ""})
    B._FRAME_AGES["ages"] = None
    B._FRAME_AGES["age_ms"] = None

# ────────────────────────────── 41. 11차 회귀 — 포커스 확인·반영 확인·반복 가드 ──────────────────────────────
print("== 41. 11차 회귀: ensure_foreground(포커스 확인) ==")

_act41 = []
_slp41 = []


def _fg_seq41(vals):
    it = iter(vals)
    return lambda: next(it)


def _fg_const41(v):
    return lambda: v


def _title_map41(m):
    return lambda h: m.get(int(h or 0), "")


def _act_raise41(h):
    raise RuntimeError("활성화 실패")


_r41a = B.ensure_foreground(0, fg=_fg_const41(888), activate=lambda h: _act41.append(h) or (True, False),
                            title_of=_title_map41({888: "가"}), sleeper=_slp41.append)
check("41A① expect 0 → (True, '')·activate 안 부름", _r41a == (True, "") and _act41 == [], f"{_r41a} {_act41}")
_r41a2 = B.ensure_foreground(None, fg=_fg_const41(888), activate=lambda h: _act41.append(h) or (True, False),
                             title_of=_title_map41({}), sleeper=_slp41.append)
check("41A② expect None → (True, '')", _r41a2 == (True, ""), str(_r41a2))
_act41.clear()
_slp41.clear()
_r41b = B.ensure_foreground(777, fg=_fg_const41(777), activate=lambda h: _act41.append(h) or (True, False),
                            title_of=_title_map41({777: "나"}), sleeper=_slp41.append)
check("41A③ 이미 맨 앞 → (True, '')·activate·대기 없음",
      _r41b == (True, "") and _act41 == [] and _slp41 == [], f"{_r41b} {_act41} {_slp41}")
_act41.clear()
_slp41.clear()
_r41c = B.ensure_foreground(777, fg=_fg_seq41([888, 777]),
                            activate=lambda h: _act41.append(h) or (True, False),
                            title_of=_title_map41({888: "가", 777: "나"}), sleeper=_slp41.append)
check("41A④ 다른 창 → 되찾음: (True, '포커스 되찾음(다른 창 '가' → '나')')·activate(777)·대기 1회",
      _r41c == (True, "포커스 되찾음(다른 창 '가' → '나')") and _act41 == [777] and len(_slp41) == 1
      and abs(_slp41[0] - B.focus_wait_sec()) < 1e-9,
      f"{_r41c} {_act41} {_slp41}")
_slp41.clear()
_r41d = B.ensure_foreground(777, fg=_fg_seq41([888, 777]), activate=lambda h: (True, False),
                            title_of=_title_map41({888: "가", 777: "나"}), sleeper=_slp41.append, wait_s=0.05)
check("41A⑤ 되찾음·wait_s=0.05 주입 → 대기 0.05초", _r41d[0] is True and _slp41 == [0.05], f"{_r41d} {_slp41}")
_r41e = B.ensure_foreground(777, fg=_fg_const41(888), activate=lambda h: _act41.append(h) or (True, False),
                            title_of=_title_map41({888: "가", 777: "나"}), sleeper=_slp41.append)
check("41A⑥ 못 되찾음 → (False, '포커스가 다른 창 '가' 에 있음(되찾기 실패)')",
      _r41e == (False, "포커스가 다른 창 '가' 에 있음(되찾기 실패)"), str(_r41e))
_r41f = B.ensure_foreground(777, fg=_fg_const41(888), activate=lambda h: (False, False),
                            title_of=_title_map41({888: "가"}), sleeper=_slp41.append)
_r41g = B.ensure_foreground(777, fg=_fg_const41(888), activate=_act_raise41,
                            title_of=_title_map41({888: "가"}), sleeper=_slp41.append)
check("41A⑦ activate 실패·예외 → 둘 다 (False, …되찾기 실패)",
      _r41f[0] is False and "되찾기 실패" in _r41f[1] and _r41g[0] is False and "되찾기 실패" in _r41g[1],
      f"{_r41f} / {_r41g}")
_r41h = B.ensure_foreground(777, fg=_act_raise41, activate=lambda h: (True, False),
                            title_of=_title_map41({0: "없음"}), sleeper=_slp41.append)
check("41A⑧ fg 예외 → (False, '포커스가 다른 창 '없음' 에 있음(되찾기 실패)')",
      _r41h == (False, "포커스가 다른 창 '없음' 에 있음(되찾기 실패)"), str(_r41h))

print("== 41b. 11차 단계 포커스 기억(_FOCUS_AT_STEP·type_expect_hwnd) ==")
_old_fs41 = dict(B._FOCUS_AT_STEP)
_old_fh41 = B.foreground_hwnd
_old_ft41 = B.foreground_title
_old_to41 = B.B._title_of
try:
    B.foreground_hwnd = lambda: 123
    B.foreground_title = lambda: "메모장 - 메모장"
    _t41 = B._remember_step_focus()
    check("41B① _remember_step_focus → 제목 돌려줌·_FOCUS_AT_STEP 채움",
          _t41 == "메모장 - 메모장" and B._FOCUS_AT_STEP["hwnd"] == 123
          and B._FOCUS_AT_STEP["title"] == "메모장 - 메모장", f"{_t41} {B._FOCUS_AT_STEP}")
    B.foreground_hwnd = lambda: 456
    check("41B② type_expect_hwnd: 단독=기억한 창(123)·연속=0(검토 지적 ③: 연속은 포커스 확인 건너뜀)·기본=단독",
          B.type_expect_hwnd(False) == 123 and B.type_expect_hwnd(True) == 0 and B.type_expect_hwnd() == 123,
          f"{B.type_expect_hwnd(False)} {B.type_expect_hwnd(True)}")
    B._FOCUS_AT_STEP["hwnd"] = 0
    check("41B③ 기억한 창이 0 → type_expect_hwnd(단독)도 0(확인 건너뜀 기준)",
          B.type_expect_hwnd(False) == 0, str(B.type_expect_hwnd(False)))
    B.B._title_of = lambda h: f"창{h}"
    check("41B④ _hwnd_title: 0 → ''·그 외는 제목",
          B._hwnd_title(0) == "" and B._hwnd_title(9) == "창9",
          f"{B._hwnd_title(0)!r} {B._hwnd_title(9)!r}")
finally:
    B._FOCUS_AT_STEP["hwnd"] = _old_fs41.get("hwnd", 0)
    B._FOCUS_AT_STEP["title"] = _old_fs41.get("title", "")
    B.foreground_hwnd = _old_fh41
    B.foreground_title = _old_ft41
    B.B._title_of = _old_to41

print("== 41c. 11차 fast_type_text 가드 ==")
_ev41 = []


class _G41:
    def hotkey(self, *k):
        _ev41.append(("hotkey",) + k)

    def write(self, text, interval=0):
        _ev41.append(("write", text, interval))


def _slp41c(s):
    _ev41.append(("sleep", round(s, 4)))


_h41a = B.fast_type_text("안녕", g=_G41(), copy=lambda t: _ev41.append(("copy", t)), sleeper=_slp41c,
                         guard=lambda: (False, "딴 창에 포커스"))
check("41C① 가드 실패 → '입력 건너뜀 — …'·copy·hotkey 안 부름",
      _h41a == "입력 건너뜀 — 딴 창에 포커스" and _ev41 == [], f"{_h41a!r} {_ev41}")
_ev41.clear()
_h41b = B.fast_type_text("안녕", g=_G41(), copy=lambda t: _ev41.append(("copy", t)), sleeper=_slp41c,
                         guard=lambda: (True, "포커스 되찾음(다른 창 '가' → '나')"))
check("41C② 가드 성공+설명 → '붙여넣기로 입력(포커스 되찾음…)'·이벤트 순서 그대로",
      _h41b == "붙여넣기로 입력(포커스 되찾음(다른 창 '가' → '나'))"
      and _ev41 == [("copy", "안녕"), ("sleep", 0.03), ("hotkey", "ctrl", "v"), ("sleep", 0.06)],
      f"{_h41b!r} {_ev41}")
_ev41.clear()
_h41c = B.fast_type_text("안녕", g=_G41(), copy=lambda t: None, sleeper=_slp41c, guard=lambda: (True, ""))
check("41C③ 가드 성공+빈 설명 → 정확히 '붙여넣기로 입력'", _h41c == "붙여넣기로 입력", repr(_h41c))
_ev41.clear()
_h41d = B.fast_type_text("안녕", g=_G41(), copy=lambda t: None, sleeper=_slp41c)
check("41C④ 가드 없으면 예전 그대로 '붙여넣기로 입력'(708줄 계약 보호)",
      _h41d == "붙여넣기로 입력", repr(_h41d))
_ev41.clear()


def _guard_raise41():
    raise RuntimeError("가드 실패")


_h41e = B.fast_type_text("안녕", g=_G41(), copy=lambda t: None, sleeper=_slp41c, guard=_guard_raise41)
check("41C⑤ 가드 예외 → 타이핑 폴백", _h41e == "타이핑으로 입력" and _ev41 == [("write", "안녕", 0.03)],
      f"{_h41e!r} {_ev41}")
check("41C⑥ TYPE_SKIP='입력 건너뜀'·가드 실패 반환은 그 앞머리",
      B.TYPE_SKIP == "입력 건너뜀" and _h41a.startswith(B.TYPE_SKIP))

print("== 41d. 11차 반영 확인(_focused_text_value·paste_landed) ==")


class _Pat41:
    def __init__(self, v):
        self.Value = v


class _Edit41:
    ControlTypeName = "Edit"

    def __init__(self, v):
        self._v = v

    def GetValuePattern(self):
        return _Pat41(self._v)


class _Pane41:
    ControlTypeName = "PaneControl"

    def GetValuePattern(self):
        return _Pat41("글자")


class _Doc41:
    ControlTypeName = "Document"

    def GetValuePattern(self):
        raise RuntimeError("값 패턴 없음")

    def GetTextPattern(self):
        class _R:
            def GetText(self, n):
                return "문서값"

        class _P:
            DocumentRange = _R()

        return _P()


check("41D① Edit 컨트롤 → GetValuePattern().Value",
      B._focused_text_value(focused=lambda: _Edit41("글자")) == "글자")
check("41D② Edit/Document 아닌 컨트롤(Pane) → None(모르면 통과)",
      B._focused_text_value(focused=lambda: _Pane41()) is None)
check("41D③ Document+값 패턴 실패 → GetTextPattern 폴백",
      B._focused_text_value(focused=lambda: _Doc41()) == "문서값")
_old_fu41 = B._focused_uia_control
try:
    B._focused_uia_control = lambda: _Edit41("포커스값")
    check("41D④ focused 생략 → _focused_uia_control 로 읽음", B._focused_text_value() == "포커스값")
    B._focused_uia_control = lambda: None
    check("41D⑤ 포커스 컨트롤 없음 → None", B._focused_text_value() is None)
finally:
    B._focused_uia_control = _old_fu41
_r41a = B.paste_landed("안녕", None)
check("41D⑥ 전값 못 읽음(None) → (True, '') 성공으로 간과", _r41a == (True, ""), str(_r41a))
_r41b = B.paste_landed("안녕", "이전값", focused=lambda: _Edit41("이전값안녕"))
check("41D⑦ 뒤 값에 글자 포함 → (True, '')", _r41b == (True, ""), str(_r41b))
_r41c = B.paste_landed("안녕", "이전값", focused=lambda: _Edit41("다른값"))
check("41D⑧ 뒤 값이 전값과 다름 → (True, '')", _r41c == (True, ""), str(_r41c))
_slp41d = []
_r41d = B.paste_landed("안녕", "이전값", focused=lambda: _Edit41("이전값"), sleeper=_slp41d.append, wait=0.04, retries=2)
check("41D⑨ 값 그대로 → (False, '입력칸 값이 그대로…')·재시도 대기 2번",
      _r41d[0] is False and _r41d[1].startswith("입력칸 값이 그대로('이전값')") and _slp41d == [0.04, 0.04],
      f"{_r41d} {_slp41d}")
_slp41e = []
_r41e = B.paste_landed("안녕", "이전값", focused=lambda: _Edit41("이전값"), sleeper=_slp41e.append, retries=0)
check("41D⑩ retries=0 → 대기 없이 바로 실패", _r41e[0] is False and _slp41e == [], f"{_r41e} {_slp41e}")
_r41f = B.paste_landed("안녕", "이전값", focused=lambda: _Edit41(None))
check("41D⑪ 뒤 값도 못 읽음(None) → (True, '')", _r41f == (True, ""), str(_r41f))
_r41g = B.paste_landed("", "이전값", focused=lambda: _Edit41("이전값"))
check("41D⑫ 빈 글자 → (True, '')", _r41g == (True, ""), str(_r41g))

print("== 41e. 11차 재질문 힌트·확인 질문·SYSTEM·설정 기본값 ==")
_h41 = B.repeat_typed_hint("안녕하세요")
check("41E① repeat_typed_hint: 같은 글자 금지·글자·done·다른 방법",
      "같은 글자를 다시 입력하지 마라" in _h41 and "'안녕하세요'" in _h41 and "done" in _h41
      and "다른 위치·다른 방법" in _h41, _h41[:60])
check("41E② repeat_typed_hint: 빈 글자도 문구 붙음", "다시 입력하지 마라" in B.repeat_typed_hint(""))
check("41E③ REPEAT_CONFIRM_HINT: '3번 반복'·done 안내",
      "같은 동작을 3번 반복했다" in B.REPEAT_CONFIRM_HINT and "done" in B.REPEAT_CONFIRM_HINT)
check("41E④ repeat_confirm_prompt: user 글 맨 뒤에 힌트(빈 글·None 도)",
      B.repeat_confirm_prompt("user 글") == "user 글" + B.REPEAT_CONFIRM_HINT
      and B.repeat_confirm_prompt("") == B.REPEAT_CONFIRM_HINT
      and B.repeat_confirm_prompt(None) == B.REPEAT_CONFIRM_HINT)
check("41E⑤ SYSTEM 에 '화면에 찾는 결과'·'같은 입력·같은 클릭을 두 번' 규칙",
      "화면에 찾는 결과" in B.SYSTEM and "같은 입력·같은 클릭을 두 번" in B.SYSTEM
      and "화면에 찾는 결과" in B.system_prompt("drive")
      and "같은 입력·같은 클릭을 두 번" in B.system_prompt("drive"))
check("41E⑥ CONFIG_DEFAULTS: type_verify·repeat_confirm 둘 다 True",
      B.CONFIG_DEFAULTS.get("type_verify") is True and B.CONFIG_DEFAULTS.get("repeat_confirm") is True,
      f"{B.CONFIG_DEFAULTS.get('type_verify')} {B.CONFIG_DEFAULTS.get('repeat_confirm')}")
check("41E⑦ 실효 CFG 도 둘 다 참(반영 확인·확인 질문 기본 켜짐)",
      B.CFG.get("type_verify", True) is True and B.CFG.get("repeat_confirm", True) is True)

print("== 41f. 11차 run_action type 통합(모의 포커스) ==")
_ev41f = []
_real41 = {
    "pg": B.B._pyautogui, "pw": B.B.focused_is_password, "fe": B.B.focus_editable,
    "to": B.B._title_of, "cc": B._clip_copy, "edc": B._editable_center, "mc": B.mark_cursor,
    "ftv": B._focused_text_value, "fh": B.foreground_hwnd, "af": B.activate_foreground,
    "mode": B.CFG.get("mode"), "fs": dict(B._FOCUS_AT_STEP),
}
_act41f = []


class _G41f:
    def hotkey(self, *k):
        _ev41f.append(("hotkey",) + k)

    def write(self, text, interval=0):
        _ev41f.append(("write", text, interval))


try:
    B.B._pyautogui = lambda: _G41f()
    setattr(B.B, "focused_is_password", lambda: False)
    B.B.focus_editable = lambda: True
    B.B._title_of = lambda h: "가짜제목"
    B._clip_copy = lambda t: _ev41f.append(("copy", t))
    B._editable_center = lambda: (640, 360)
    B.mark_cursor = lambda *a, **k: _ev41f.append(("mark",) + a[:2]) or True
    B.foreground_hwnd = _fg_const41(888)
    B.activate_foreground = lambda h: _act41f.append(h) or (True, False)
    B._FOCUS_AT_STEP["hwnd"] = 777
    B._FOCUS_AT_STEP["title"] = "기억한 창"
    B.CFG["mode"] = "drive"
    ok41a, how41a, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
    check("41F① 포커스 못 되찾음 → ok False·how 에 '입력 전'·'되찾기 실패'·activate(777) 호출",
          ok41a is False and "입력 전" in how41a and "되찾기 실패" in how41a
          and _act41f == [777] and not any(e[0] == "hotkey" for e in _ev41f),
          f"{ok41a} {how41a} {_act41f}")
    _ev41f.clear()
    _act41f.clear()
    B.foreground_hwnd = _fg_seq41([777, 888, 888])
    ok41b, how41b, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
    check("41F② 첫 확인은 통과·붙여넣기 직전 가드에서 실패 → ok False·'입력 건너뜀'·붙여넣기 안 함",
          ok41b is False and "입력 건너뜀" in how41b and "되찾기 실패" in how41b
          and not any(e[0] in ("copy", "hotkey") for e in _ev41f),
          f"{ok41b} {how41b} {_ev41f}")
    _ev41f.clear()
    _act41f.clear()
    B.foreground_hwnd = _fg_const41(777)
    _vals41 = ["이전값", "이전값", "이전값", "이전값"]
    B._focused_text_value = lambda focused=None: _vals41.pop(0) if _vals41 else "이전값"
    ok41c, how41c, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
    check("41F③ 붙여넣기 뒤 값 그대로 → ok False·'반영 확인 실패'·'입력칸 값이 그대로'",
          ok41c is False and "반영 확인 실패" in how41c and "입력칸 값이 그대로" in how41c
          and any(e[0] == "hotkey" for e in _ev41f),
          f"{ok41c} {how41c}")
    _ev41f.clear()
    _act41f.clear()
    B.foreground_hwnd = _fg_const41(777)
    _vals41b = ["이전값", "이전값안녕"]
    B._focused_text_value = lambda focused=None: _vals41b.pop(0) if _vals41b else "이전값안녕"
    ok41d, how41d, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
    check("41F④ 정상 → ok True·\"'안녕' 붙여넣기로 입력\"·가드 설명 없으면 괄호 없음",
          ok41d is True and how41d == "'안녕' 붙여넣기로 입력"
          and [e[0] for e in _ev41f] == ["mark", "copy", "hotkey"],
          f"{ok41d} {how41d} {_ev41f}")
finally:
    B.B._pyautogui = _real41["pg"]
    setattr(B.B, "focused_is_password", _real41["pw"])
    B.B.focus_editable = _real41["fe"]
    B.B._title_of = _real41["to"]
    B._clip_copy = _real41["cc"]
    B._editable_center = _real41["edc"]
    B.mark_cursor = _real41["mc"]
    B._focused_text_value = _real41["ftv"]
    B.foreground_hwnd = _real41["fh"]
    B.activate_foreground = _real41["af"]
    B.CFG["mode"] = _real41["mode"]
    B._FOCUS_AT_STEP["hwnd"] = _real41["fs"].get("hwnd", 0)
    B._FOCUS_AT_STEP["title"] = _real41["fs"].get("title", "")

print("== 41g. 10차 '연속' 반복 판정 회귀(모의 main) ==")
_seqA41 = '{"행동":"연속","동작":[{"행동":"click_xy","x":1,"y":1}]}'
_seqB41 = '{"행동":"연속","동작":[{"행동":"click_xy","x":2,"y":2}]}'
_click41 = '{"행동":"click_xy","x":10,"y":20}'
_screens41 = [("I%d" % i, 5, T0) for i in range(1, 10)]

rc41a, outs41a, calls41a, _o41a, acts41a, _t41a, _w41a, _p41a = run_mock_main(
    [(_seqA41, 5), (_seqA41, 5), (_seqA41, 5), ('{"행동":"click_xy","x":9,"y":9}', 5),
     ('{"행동":"done","요약":"날씨 확인"}', 5)],
    _screens41[:9], prefetch_flag=True, cfg={"prefetch_require_change": False})
check("41G① 12차: 연속 3회 → 확인 질문의 답(click_xy 9,9)을 실행하고 계속 → done rc0"
      "(11차는 답을 버리고 rc1 이었다)",
      rc41a == 0 and outs41a[-1].get("완료") is True and outs41a[-1].get("결과") == "날씨 확인"
      and acts41a == [("연속", True)] * 3 + [("click_xy", True), ("done", True)]
      and len(calls41a) == 5,
      f"rc={rc41a} acts={acts41a} 요청 {len(calls41a)}번 {outs41a[-1] if outs41a else None}")
check("41G② 연속 3개 실행·확인 질문까지 ask 4번·질문 글에 '3번 반복' 힌트",
      acts41a[:3] == [("연속", True)] * 3 and len(calls41a) == 5
      and "같은 동작을 3번 반복했다" in calls41a[3][0],
      f"acts={acts41a[:3]} 요청 {len(calls41a)}번")
check("41G③ main 끝에서 _FOCUS_AT_STEP 비움(다음 실행에 안 남음)",
      B._FOCUS_AT_STEP["hwnd"] == 0 and B._FOCUS_AT_STEP["title"] == "", str(B._FOCUS_AT_STEP))

rc41b, outs41b, calls41b, _o41b, acts41b, _t41b, _w41b, _p41b = run_mock_main(
    [(_seqA41, 5), (_seqA41, 5), (_seqA41, 5), ('{"행동":"done","요약":"날씨 확인"}', 5)],
    _screens41[:6], prefetch_flag=True, cfg={"prefetch_require_change": False})
check("41G④ 확인 질문 답 done → rc0·완료·결과 '날씨 확인'(ask 4번)",
      rc41b == 0 and outs41b[-1].get("완료") is True and outs41b[-1].get("결과") == "날씨 확인"
      and len(calls41b) == 4,
      f"rc={rc41b} {outs41b[-1] if outs41b else None} 요청 {len(calls41b)}번")

rc41c, outs41c, calls41c, _o41c, acts41c, _t41c, _w41c, _p41c = run_mock_main(
    [(_seqA41, 5), (_seqA41, 5), (_seqA41, 5)],
    _screens41[:5], prefetch_flag=True,
    cfg={"prefetch_require_change": False, "repeat_confirm": False})
check("41G⑤ repeat_confirm=False → 확인 질문 없이 ask 3번에 rc1",
      rc41c == 1 and len(calls41c) == 3 and acts41c == [("연속", True)] * 3
      and "같은 행동 3회 반복" in outs41c[-1].get("이유", "")
      and all("같은 동작을 3번 반복했다" not in c[0] for c in calls41c),
      f"rc={rc41c} 요청 {len(calls41c)}번")

rc41d, outs41d, calls41d, _o41d, acts41d, _t41d, _w41d, _p41d = run_mock_main(
    [(_seqA41, 5), (_seqB41, 5), (_seqA41, 5), (_seqA41, 5), ('{"행동":"done","요약":"네이버 날씨"}', 5)],
    _screens41[:9], prefetch_flag=True, cfg={"prefetch_require_change": False})
check("41G⑥ 연속A·연속B·연속A·연속A(내용 다름) → 중간에 안 끊기고 done까지 rc0",
      rc41d == 0 and acts41d == [("연속", True)] * 4 + [("done", True)]
      and outs41d[-1].get("완료") is True and outs41d[-1].get("결과") == "네이버 날씨",
      f"rc={rc41d} acts={acts41d}")

rc41e, outs41e, calls41e, _o41e, acts41e, _t41e, _w41e, _p41e = run_mock_main(
    [(_click41, 5), (_click41, 5), (_click41, 5), ('{"행동":"click_xy","x":9,"y":9}', 5),
     ('{"행동":"done","요약":"단일 반복 구제"}', 5)],
    _screens41[:9], prefetch_flag=True, cfg={"prefetch_require_change": False})
check("41G⑦ 단일 행동 3회 → 확인 질문 답을 실행하고 계속 → done rc0(12차)",
      rc41e == 0 and acts41e == [("click_xy", True)] * 4 + [("done", True)]
      and outs41e[-1].get("결과") == "단일 반복 구제",
      f"rc={rc41e} {outs41e[-1] if outs41e else None} acts={acts41e}")

print("== 41h. 11차 같은글자 재질문 힌트(모의 main) ==")
rc41h, outs41h, calls41h, _o41h, acts41h, _t41h, waits41h, _p41h = run_mock_main(
    [('{"행동":"type","텍스트":"안녕하세요"}', 5),
     ('{"행동":"연속","동작":[{"행동":"type","텍스트":" 안녕하세요"},{"행동":"key","키":"enter"}]}', 5),
     ('{"행동":"done","요약":"힌트 확인"}', 5)],
    [("H1", 5, T0), ("H2", 6, T0), ("H3", 7, T0), ("H4", 8, T_CHANGED)],
    prefetch_flag=True, cfg={"prefetch_require_change": False})
check("41H① 재질문 ask 의 user 글에 '같은 글자를 다시 입력하지 마라'·'방금'·글자·다른 방법",
      len(calls41h) == 3 and "같은 글자를 다시 입력하지 마라" in calls41h[2][0]
      and "방금 '안녕하세요'" in calls41h[2][0] and "다른 위치·다른 방법" in calls41h[2][0],
      str(calls41h[2][0][-90:]) if len(calls41h) > 2 else "")
check("41H② 재질문은 새 캡처(H4)로·결과 채택·기다림 기록",
      calls41h[2][1] == "H4" and outs41h[-1].get("결과") == "힌트 확인"
      and waits41h == [(T0, 0.0, 0.8)],
      f"{[c[1] for c in calls41h]} {outs41h[-1] if outs41h else None}")

print("== 41i. 검토 지적 반영(배경 모드·연속 안 type·반복확인 로그) ==")
_real41i = {"pg": B.B._pyautogui, "pw": B.B.focused_is_password, "fe": B.B.focus_editable,
            "btt": B.background_type_text, "fh": B.foreground_hwnd, "af": B.activate_foreground,
            "mode": B.CFG.get("mode"), "fs": dict(B._FOCUS_AT_STEP)}
_act41i = []
try:
    B._FOCUS_AT_STEP["hwnd"] = 777
    B.foreground_hwnd = _fg_const41(888)
    B.activate_foreground = lambda h: _act41i.append(h) or (True, False)
    B.B.focused_is_password = lambda: False
    B.background_type_text = lambda t: "UIA 값 입력"
    B.CFG["mode"] = "background"
    ok41i, how41i, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, prefetch=True)
    check("41I① 배경 모드 type → 창을 맨 앞으로 가져오지 않음(activate 안 부름·ok True)",
          ok41i is True and _act41i == [] and "UIA 값 입력" in how41i, f"{ok41i} {how41i} {_act41i}")
finally:
    B.B._pyautogui = _real41i["pg"]
    setattr(B.B, "focused_is_password", _real41i["pw"])
    B.B.focus_editable = _real41i["fe"]
    B.background_type_text = _real41i["btt"]
    B.foreground_hwnd = _real41i["fh"]
    B.activate_foreground = _real41i["af"]
    B.CFG["mode"] = _real41i["mode"]
    B._FOCUS_AT_STEP["hwnd"] = _real41i["fs"].get("hwnd", 0)
    B._FOCUS_AT_STEP["title"] = _real41i["fs"].get("title", "")

_ev41i = []
_real41j = {"pg": B.B._pyautogui, "pw": B.B.focused_is_password, "fe": B.B.focus_editable,
            "cc": B._clip_copy, "edc": B._editable_center, "mc": B.mark_cursor,
            "ftv": B._focused_text_value, "fh": B.foreground_hwnd, "af": B.activate_foreground,
            "mode": B.CFG.get("mode"), "fs": dict(B._FOCUS_AT_STEP)}
_act41j = []


class _G41i:
    def hotkey(self, *k):
        _ev41i.append(("hotkey",) + k)

    def write(self, text, interval=0):
        _ev41i.append(("write", text, interval))


try:
    B.B._pyautogui = lambda: _G41i()
    B.B.focused_is_password = lambda: False
    B.B.focus_editable = lambda: True
    B._clip_copy = lambda t: _ev41i.append(("copy", t))
    B._editable_center = lambda: (640, 360)
    B.mark_cursor = lambda *a, **k: None
    B._focused_text_value = lambda focused=None: "이전값안녕"
    B.foreground_hwnd = _fg_const41(888)          # 기억한 창(777)과 다른 창이 맨 앞
    B.activate_foreground = lambda h: _act41j.append(h) or (True, False)
    B._FOCUS_AT_STEP["hwnd"] = 777
    B.CFG["mode"] = "drive"
    ok41j, how41j, _, _ = B.run_action({"행동": "type", "텍스트": "안녕"}, None, fast=True, prefetch=True)
    check("41I② 연속 안 type(fast=True) → 포커스 확인 건너뜀(activate 안 부름·붙여넣기는 함)",
          ok41j is True and _act41j == [] and any(e[0] == "hotkey" for e in _ev41i),
          f"{ok41j} {how41j} {_act41j} {_ev41i}")
finally:
    B.B._pyautogui = _real41j["pg"]
    setattr(B.B, "focused_is_password", _real41j["pw"])
    B.B.focus_editable = _real41j["fe"]
    B._clip_copy = _real41j["cc"]
    B._editable_center = _real41j["edc"]
    B.mark_cursor = _real41j["mc"]
    B._focused_text_value = _real41j["ftv"]
    B.foreground_hwnd = _real41j["fh"]
    B.activate_foreground = _real41j["af"]
    B.CFG["mode"] = _real41j["mode"]
    B._FOCUS_AT_STEP["hwnd"] = _real41j["fs"].get("hwnd", 0)
    B._FOCUS_AT_STEP["title"] = _real41j["fs"].get("title", "")

_log41i = [json.loads(x) for x in log_lines() if "반복확인" in x]
check("41I③ 반복확인 로그가 답과 함께 항상 남는다(완료 여부·답 필드)",
      bool(_log41i) and any(r.get("완료") is False for r in _log41i)
      and any(r.get("완료") is True for r in _log41i) and any("답" in r for r in _log41i),
      str(_log41i[-2:])[:200])
check("41I④ 반복확인 힌트: 12차는 '그 행동을 실행하고 계속한다'(아직이면 다음 행동 하나를 답하라)",
      "그 행동을 실행하고 계속한다" in B.REPEAT_CONFIRM_HINT and "같은 동작을 3번 반복했다" in B.REPEAT_CONFIRM_HINT
      and '(또는 같은 행동이 3번 실패했다)' in B.REPEAT_CONFIRM_HINT,
      B.REPEAT_CONFIRM_HINT[-70:])

# 42 테스트 목록
_screens42 = [("J%d" % i, 5, T0) for i in range(1, 24)]

print("== 42a. 12차 반복 가드 확인답: 실행하고 계속 / 한도 / 끄기(모의 main) ==")

_n42a = len(log_lines())
rc42a, outs42a, calls42a, _o42a, acts42a, t42a, _w42a, _p42a = run_mock_main(
    [(_seqA41, 5), (_seqA41, 5), (_seqA41, 5),
     ('{"행동":"연속","동작":[{"행동":"click_xy","x":5,"y":6},{"행동":"type","텍스트":"오늘 날씨"},{"행동":"key","키":"enter"}]}', 5),
     ('{"행동":"done","요약":"네이버 날씨 확인"}', 5)],
    _screens42[:10], prefetch_flag=True, cfg={"prefetch_require_change": False})
check("42A① 반복 가드 → 확인답(연속)을 실행하고 계속 → done rc0·결과 '네이버 날씨 확인'",
      rc42a == 0 and outs42a[-1].get("완료") is True and outs42a[-1].get("결과") == "네이버 날씨 확인"
      and len(acts42a) == 5 and acts42a[3] == ("연속", True) and acts42a[4] == ("done", True),
      f"rc={rc42a} acts={acts42a} {outs42a[-1] if outs42a else None}")
_log42a = [json.loads(x) for x in log_lines()[_n42a:] if "반복확인" in x or "확인답" in x]
_rr42a = [r for r in _log42a if r.get("종류") == "반복확인"]
_ex42a = [r for r in _log42a if r.get("종류") == "행동" and r.get("확인답") is True]
_res42a = [r for r in _log42a if r.get("종류") == "결과" and r.get("확인답") is True]
check("42A② 로그: 반복확인{가드:반복, 완료:false, 답:연속, 실행:true} · 행동/결과 에 확인답:true",
      any(r.get("가드") == "반복" and r.get("완료") is False and r.get("답") == "연속" and r.get("실행") is True
          for r in _rr42a) and bool(_ex42a) and bool(_res42a),
      f"{_rr42a[-1] if _rr42a else None} / {bool(_ex42a)} {bool(_res42a)}")
check("42A③ 확인답 실행 뒤에도 응답이 계속 이어진다(ask 5번·확인답 ask 4번째)",
      len(calls42a) == 5 and "같은 동작을 3번 반복했다" in calls42a[3][0],
      f"요청 {len(calls42a)}번")

rc42b, outs42b, calls42b, _o42b, acts42b, _t42b, _w42b, _p42b = run_mock_main(
    [(_seqA41, 5), (_seqA41, 5), (_seqA41, 5), ('{"행동":"click_xy","x":9,"y":9}', 5)],
    _screens42[:10], prefetch_flag=True,
    cfg={"prefetch_require_change": False, "repeat_confirm_exec": False})
check("42B repeat_confirm_exec=False → 11차처럼 답을 버리고 rc1('같은 행동 3회 반복')",
      rc42b == 1 and outs42b[-1].get("완료") is False
      and "같은 행동 3회 반복" in outs42b[-1].get("이유", "") and len(acts42b) == 3,
      f"rc={rc42b} acts={acts42b} {outs42b[-1] if outs42b else None}")

rc42c, outs42c, calls42c, _o42c, acts42c, _t42c, _w42c, _p42c = run_mock_main(
    [(_seqA41, 5)] * 7, _screens42[:20], prefetch_flag=True,
    cfg={"prefetch_require_change": False, "repeat_rescue_max": 1})
check("42C repeat_rescue_max=1 → 한 번 되살린 뒤 또 3회 반복이면 확인 질문 후 rc1(무한 반복 방지)",
      rc42c == 1 and "같은 행동 3회 반복" in outs42c[-1].get("이유", "")
      and len(acts42c) == 6,
      f"rc={rc42c} acts={acts42c} {outs42c[-1] if outs42c else None}")

print("== 42b. 12차 3번 실패 가드 확인 질문(모의 main·실패 run_action) ==")
_acts42f = []


def _fail42(a, prev_thumb=None, fast=False, prefetch=False):
    """모든 비-done 행동이 '반영 확인 실패'로 실패하는 가짜 run_action."""
    _acts42f.append((a.get("행동"), prefetch))
    if a.get("행동") == "done":
        return True, (a.get("요약") or "완료"), 2, 0
    return False, "반영 확인 실패 — 입력칸 값이 그대로('https://www.naver.co')", 2, 0


_script42 = ['{"행동":"click_xy","x":10,"y":30}', '{"행동":"click_xy","x":10,"y":20}',
             '{"행동":"click_xy","x":10,"y":30}', '{"행동":"click_xy","x":10,"y":20}',
             '{"행동":"click_xy","x":10,"y":30}',
             '{"행동":"done","요약":"실패 가드에서 살아남"}']
_n42d = len(log_lines())
rc42d, outs42d, calls42d, _o42d, _a42d, _t42d, _w42d, _p42d = run_mock_main(
    [(_s, 5) for _s in _script42], _screens42[:20], prefetch_flag=True,
    cfg={"prefetch_require_change": False}, run_fn=_fail42)
check("42D 3번 실패 가드에도 확인 질문 → 답 done 이면 rc0·'실패 가드에서 살아남'",
      rc42d == 0 and outs42d[-1].get("완료") is True and outs42d[-1].get("결과") == "실패 가드에서 살아남"
      and len(calls42d) == 6 and "같은 동작을 3번 반복했다" in calls42d[5][0],
      f"rc={rc42d} 요청 {len(calls42d)}번 {outs42d[-1] if outs42d else None}")
_log42d = [json.loads(x) for x in log_lines()[_n42d:] if "반복확인" in x]
check("42D② 실패 가드 로그: 반복확인{가드:실패}",
      any(r.get("가드") == "실패" for r in _log42d), str(_log42d[-2:])[:200])

rc42e, outs42e, calls42e, _o42e, _a42e, _t42e, _w42e, _p42e = run_mock_main(
    [(_s, 5) for _s in _script42[:5]] + [('{"행동":"done","요약":"안 살림"}', 5)],
    _screens42[:20], prefetch_flag=True,
    cfg={"prefetch_require_change": False, "fail_confirm": False}, run_fn=_fail42)
check("42E fail_confirm=False → 확인 질문 없이 3번 실패 rc1('3번 실패')",
      rc42e == 1 and "3번 실패" in outs42e[-1].get("이유", "") and len(calls42e) == 5,
      f"rc={rc42e} 요청 {len(calls42e)}번 {outs42e[-1] if outs42e else None}")

print("== 42c. 12차 click 전 포커스 확인·run 새 창 대기·type 재시도·연속 확대 ==")
check("42F① action_target: click_xy → 'x,y'·연속 → 'N개'·type → 텍스트",
      B.action_target({"행동": "click_xy", "x": 300, "y": 10}) == "300,10"
      and B.action_target({"행동": "연속", "동작": [{"행동": "key", "키": "enter"}]}) == "1개"
      and B.action_target({"행동": "type", "텍스트": "안녕"}) == "안녕")
check("42F② action_history_key: 연속은 동작 내용 포함·단일은 '행동 대상'",
      B.action_history_key({"행동": "click_xy", "x": 10, "y": 20}) == "click_xy 10,20"
      and "click_xy" in B.action_history_key({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1}]})
      and '"y": 1' in B.action_history_key({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1}]}),
      B.action_history_key({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 1}]}))

# 42G: click_xy 누르기 전에 다른 창이 맨 앞이면 되찾는다(ensure_foreground 호출)
_ev42g = []
_act42g = []
_real42g = {"pg": B.B._pyautogui, "mc": B.mouse_click, "mk": B.mark_cursor, "fh": B.foreground_hwnd,
            "af": B.activate_foreground, "to": B.B._title_of, "mode": B.CFG.get("mode"),
            "fs": dict(B._FOCUS_AT_STEP), "bc": B.background_click}
try:
    B.B._pyautogui = lambda: None
    B.mouse_click = lambda x, y, button="left", double=False: _ev42g.append((x, y, double))
    B.mark_cursor = lambda *a, **k: None
    B.background_click = lambda x, y, double=False: (True, "배경 클릭")
    B.B._title_of = lambda h: {777: "엣지", 888: "메모장"}.get(int(h or 0), "")
    B.foreground_hwnd = _fg_seq41([888, 777])
    B.activate_foreground = lambda h: _act42g.append(h) or (True, False)
    B._FOCUS_AT_STEP["hwnd"] = 777
    B._FOCUS_AT_STEP["title"] = "엣지"
    B.CFG["mode"] = "drive"
    ok42g, how42g, _, _ = B.run_action({"행동": "click_xy", "x": 300, "y": 10}, None, prefetch=True)
    check("42G① 다른 창이 맨 앞 → 되찾고 누른다·설명에 '포커스 되찾음'",
          ok42g is True and _act42g == [777] and len(_ev42g) == 1
          and "포커스 되찾음" in how42g and "좌표 클릭(300,10)" in how42g,
          f"{ok42g} {how42g} {_act42g} {_ev42g}")
    _ev42g.clear()
    _act42g.clear()
    B.foreground_hwnd = _fg_const41(777)          # 이미 맨 앞
    ok42g2, how42g2, _, _ = B.run_action({"행동": "click_xy", "x": 300, "y": 10}, None, prefetch=True)
    check("42G② 이미 맨 앞 → activate 안 부름·설명에 '포커스' 없음",
          ok42g2 is True and _act42g == [] and "포커스" not in how42g2 and len(_ev42g) == 1,
          f"{ok42g2} {how42g2} {_act42g}")
    _ev42g.clear()
    _act42g.clear()
    B.foreground_hwnd = _fg_const41(888)
    ok42g3, how42g3, _, _ = B.run_action({"행동": "click_xy", "x": 300, "y": 10}, None, fast=True)
    check("42G③ 연속 안(fast=True) click_xy → 기준 창 없음(activate 안 부름·그대로 누름)",
          ok42g3 is True and _act42g == [] and len(_ev42g) == 1, f"{ok42g3} {how42g3} {_act42g}")
    _ev42g.clear()
    _act42g.clear()
    B.CFG["mode"] = "background"
    ok42g4, how42g4, _, _ = B.run_action({"행동": "click_xy", "x": 300, "y": 10}, None, prefetch=True)
    check("42G④ 배경 모드 click_xy → 창을 맨 앞으로 가져오지 않음(activate 안 부름)", _act42g == [],
          f"{ok42g4} {how42g4} {_act42g}")
finally:
    B.B._pyautogui = _real42g["pg"]
    B.mouse_click = _real42g["mc"]
    B.mark_cursor = _real42g["mk"]
    B.background_click = _real42g["bc"]
    B.foreground_hwnd = _real42g["fh"]
    B.activate_foreground = _real42g["af"]
    B.B._title_of = _real42g["to"]
    B.CFG["mode"] = _real42g["mode"]
    B._FOCUS_AT_STEP["hwnd"] = _real42g["fs"].get("hwnd", 0)
    B._FOCUS_AT_STEP["title"] = _real42g["fs"].get("title", "")

# 42H: wait_new_foreground — 새 창이 늦게 떠도 기다렸다가, 뜨면 곧바로 빠져나온다
_slp42h = []
_tfg42h = iter([111, 111, 222, 222, 222])
_t42h = B.wait_new_foreground(111, 0.0, 500, fg=lambda: next(_tfg42h, 222), sleeper=_slp42h.append, step=0.01)
check("42H① 새 창이 맨 앞으로 오면 그때 멈춘다(대기 2번)",
      len(_slp42h) == 2 and _t42h < 0.5, f"{len(_slp42h)}회 {_t42h:.3f}s")
_slp42h.clear()
_t42h2 = B.wait_new_foreground(111, 0.0, 60, fg=_fg_const41(111), sleeper=_slp42h.append, step=0.01)
check("42H② 끝내 안 바뀌면 max_ms(60ms)까지만 기다린다", 0.03 <= _t42h2 < 0.5 and len(_slp42h) >= 1,
      f"{len(_slp42h)}회 {_t42h2:.3f}s")
_slp42h.clear()
_t42h3 = B.wait_new_foreground(0, 0.0, 500, fg=_fg_const41(111), sleeper=_slp42h.append)
check("42H③ before_hwnd=0(못 읽음) → 확인 안 하고 0초", _slp42h == [] and _t42h3 < 0.05, f"{_slp42h} {_t42h3:.3f}")

# 42I: type_verify_or_retry — 안 들어갔으면 한 번 더 붙여넣고 다시 본다
_call42i = []


def _paste42i():
    _call42i.append("paste")


_real42i = B.paste_landed
try:
    B.paste_landed = lambda t, before, focused=None: (True, "")
    ok42i, why42i, again42i = B.type_verify_or_retry("안녕", "전값", _paste42i)
    check("42I① 첫 확인 통과 → 재시도 없음(again False·paste_fn 안 부름)",
          ok42i is True and again42i is False and _call42i == [], f"{ok42i} {again42i} {_call42i}")
    _st42i = {"n": 0}

    def _pl42i_ok2(t, before, focused=None):
        _st42i["n"] += 1
        if _st42i["n"] == 1:
            return False, "입력칸 값이 그대로('전값')"
        return True, ""

    B.paste_landed = _pl42i_ok2
    _call42i.clear()
    ok42i2, why42i2, again42i2 = B.type_verify_or_retry("안녕", "전값", _paste42i)
    check("42I② 첫 확인 실패 → 한 번 더 붙여넣고 다시 확인 → 통과(again True)",
          ok42i2 is True and again42i2 is True and _call42i == ["paste"],
          f"{ok42i2} {why42i2} {again42i2} {_call42i}")
    _call42i.clear()
    B.paste_landed = lambda t, before, focused=None: (False, "입력칸 값이 그대로('전값')")
    ok42i3, why42i3, again42i3 = B.type_verify_or_retry("안녕", "전값", _paste42i)
    check("42I③ 재시도도 실패 → (False, '입력칸 값이 그대로…')(again True)",
          ok42i3 is False and again42i3 is True and "입력칸 값이 그대로" in why42i3 and _call42i == ["paste"],
          f"{ok42i3} {why42i3} {again42i3}")
    _call42i.clear()
    B.CFG["type_retry"] = False
    ok42i4, why42i4, again42i4 = B.type_verify_or_retry("안녕", "전값", _paste42i)
    B.CFG.pop("type_retry", None)
    check("42I④ type_retry=False → 재시도 없이 바로 실패(again False)",
          ok42i4 is False and again42i4 is False and _call42i == [], f"{ok42i4} {again42i4} {_call42i}")
finally:
    B.paste_landed = _real42i

# 42J: 연속 안 '확대' 허용 · SYSTEM 규칙
_seq42j = {"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 2}, {"행동": "확대", "x": 1, "y": 1, "w": 10, "h": 10}]}
check("42J① validate_sequence: 연속 안 '확대'·'wait' 허용",
      B.validate_sequence(_seq42j)[1] is None and "확대" in B.SEQ_ALLOWED and "wait" in B.SEQ_ALLOWED
      and B.validate_sequence({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 2},
                                                    {"행동": "wait", "초": 1}]})[1] is None,
      str(B.validate_sequence(_seq42j)[1]))
check("42J② validate_sequence: 연속 안 'run' 은 여전히 불가",
      B.validate_sequence({"행동": "연속", "동작": [{"행동": "run", "명령": "calc"}]})[1] is not None)
check("42J③ SYSTEM: 주소창은 hotkey ctrl+L → type → key enter 규칙이 있다",
      "ctrl+L" in B.SYSTEM and '["ctrl","l"]' in B.SYSTEM and "주소창" in B.SYSTEM)
check("42J④ SYSTEM 연속 규칙에 확대·wait 포함·기존 '연속' 안내 유지",
      "key·hotkey·type·확대·wait 만 넣는다" in B.SYSTEM and "예측 가능한 여러 클릭" in B.SYSTEM)
_t42k = time.perf_counter()
_ok42k, _how42k, _a42k, _w42k = B.run_action({"행동": "wait", "초": 0.05}, None, fast=True)
_d42k = time.perf_counter() - _t42k
check("42K 연속 안 wait(fast=True) → 실제로 그만큼 쉰다(0.05초)·ok True",
      _ok42k is True and _d42k >= 0.045 and _w42k >= 40 and "대기" in _how42k,
      f"{_ok42k} {_how42k} {_d42k:.3f}s waits={_w42k}")
check("42J⑤ CONFIG_DEFAULTS 12차 키: repeat_confirm_exec·fail_confirm·type_retry True · run_wait_ms 1200 · repeat_rescue_max 2",
      B.CONFIG_DEFAULTS.get("repeat_confirm_exec") is True and B.CONFIG_DEFAULTS.get("fail_confirm") is True
      and B.CONFIG_DEFAULTS.get("type_retry") is True and int(B.CONFIG_DEFAULTS.get("run_wait_ms") or 0) == 1200
      and int(B.CONFIG_DEFAULTS.get("repeat_rescue_max") or 0) == 2,
      str({k: B.CONFIG_DEFAULTS.get(k) for k in ("repeat_confirm_exec", "fail_confirm", "type_retry",
                                                 "run_wait_ms", "repeat_rescue_max")}))

print("== 43. 13차: 연속 감시 모드(화면이 바뀌면 모델을 깨워 바로 반응) ==")
print("== 43A. 설정 기본값·config 키 ==")
check("43A① CONFIG_DEFAULTS 감시 키 기본값(꺼짐·600ms·0.6·2000ms·120초·max_steps 따름)",
      B.CONFIG_DEFAULTS.get("watch_mode") is False
      and int(B.CONFIG_DEFAULTS.get("watch_min_interval_ms") or 0) == 600
      and abs(float(B.CONFIG_DEFAULTS.get("watch_change_threshold") or 0) - 0.6) < 1e-9
      and int(B.CONFIG_DEFAULTS.get("watch_quiet_ms") or 0) == 2000
      and int(B.CONFIG_DEFAULTS.get("watch_timeout") or 0) == 120
      and int(B.CONFIG_DEFAULTS.get("watch_max_steps") or 0) == 0
      and int(B.CONFIG_DEFAULTS.get("watch_poll_ms") or 0) == 20,
      str({k: B.CONFIG_DEFAULTS.get(k) for k in ("watch_mode", "watch_min_interval_ms", "watch_change_threshold",
                                                 "watch_quiet_ms", "watch_timeout", "watch_max_steps", "watch_poll_ms")}))
check("43A② config_빠름.json 에 감시 키가 들어 있고 기본은 꺼짐(false)·기존 키 값 유지",
      B.CFG.get("watch_mode") is False and abs(float(B.CFG.get("watch_min_interval_ms") or 0) - 600) < 1e-9
      and abs(float(B.CFG.get("watch_change_threshold") or 0) - 0.6) < 1e-9
      and int(B.CFG.get("watch_quiet_ms") or 0) == 2000 and int(B.CFG.get("watch_timeout") or 0) == 120
      and B.CFG.get("watch_max_steps") == 0 and int(B.CFG.get("watch_poll_ms") or 0) == 20
      and int(B.CFG.get("stream_fps") or 0) == 8
      and int(B.CFG.get("stream_frames") or 0) == 4 and B.CFG.get("stream_change_gate") is True
      and abs(float(B.CFG.get("stream_change_threshold") or 0) - 0.6) < 1e-9
      and int(B.CFG.get("stream_heartbeat_ms") or 0) == 250 and int(B.CFG.get("max_steps") or 0) == 25,
      str({k: B.CFG.get(k) for k in ("watch_mode", "watch_quiet_ms", "stream_fps", "stream_frames", "max_steps")}))

print("== 43B. CLI --감시 ==")
_c43a = B.parse_cli(["--감시", "네이버 날씨 검색"])
check("43B① --감시 → watch True, 나머지는 목표",
      _c43a["watch"] is True and _c43a["goal"] == "네이버 날씨 검색", str(_c43a))
_c43b = B.parse_cli(["--감시", "off", "목표"])
check("43B② --감시 off → watch False", _c43b["watch"] is False and _c43b["goal"] == "목표", str(_c43b))
_c43c = B.parse_cli(["목표만"])
check("43B③ --감시 없으면 watch None(설정 watch_mode 를 따른다)",
      _c43c["watch"] is None and _c43c["goal"] == "목표만", str(_c43c))
check("43B④ --watch=on 별칭", B.parse_cli(["--watch=on", "x"])["watch"] is True
      and B.parse_cli(["--watch", "켬", "x"])["watch"] is True)
_c43e = B.parse_cli(["--감시", "메모장 열어"])
check("43B⑤ --감시 다음 토큰이 on/off 아니면 목표로", _c43e["watch"] is True and _c43e["goal"] == "메모장 열어",
      str(_c43e))

print("== 43C. WatchGate 단위(깨우는 조건·같은 화면·조용 확인·정지) ==")
T_NEAR = bytes([1]) * 400 + bytes(N_TH - 400)            # T0 과 차이 ≈ 0.17 (< 0.6)
g43 = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=2000)
_w1 = g43.should_wake(T0, 100.0)
check("43C① 첫 프레임은 기준만 세운다(깨우지 않음)",
      _w1[0] is False and g43.base_thumb == T0 and g43.wakes == 0, str(_w1))
g43.note_call(T0, 100.0)
_w2 = g43.should_wake(T0, 100.9)
check("43C② 같은 화면 → 안 깨움", _w2[0] is False and g43.wakes == 0, str(_w2))
_w3 = g43.should_wake(T_CHANGED, 100.3)
check("43C③ 바뀜(차이 2.0)이지만 최소 간격 전(300ms<600ms) → 보류('간격')",
      _w3[0] is False and _w3[1] == "간격" and abs(_w3[2] - 2.0) < 0.01
      and g43.skipped_interval == 1 and g43.wakes == 0, str(_w3))
_w4 = g43.should_wake(T_CHANGED, 100.7)
check("43C④ 최소 간격(700ms) 지나면 깨운다 → wakes=1·기준 갱신",
      _w4[0] is True and _w4[1] == "변화" and abs(_w4[2] - 2.0) < 0.01
      and g43.wakes == 1 and g43.base_thumb == T_CHANGED, str(_w4))
_w5 = g43.should_wake(T_CHANGED, 101.0)
check("43C⑤ 같은 화면으로 두 번 안 깨운다", _w5[0] is False and g43.wakes == 1, str(_w5))
g43.note_call(T0, 101.0)
_w6 = g43.should_wake(T_NEAR, 101.0)
check("43C⑥ 기준과 차이 0.17(< 0.6) → 안 깨움", _w6[0] is False and _w6[2] < 0.6 and g43.wakes == 1, str(_w6))
g43.note_call(T_CHANGED, 110.0)
check("43C⑦ 조용 확인: quiet_ms 전 False · 지나면 True(한 번만)",
      g43.should_confirm(111.9) is False and g43.should_confirm(112.0) is True
      and g43.confirms == 1 and g43.confirm_asked is True,
      f"confirms={g43.confirms} asked={g43.confirm_asked}")
check("43C⑧ 조용 확인은 한 번만", g43.should_confirm(113.0) is False and g43.confirms == 1)
g43.note_call(T_CHANGED, 113.0)
check("43C⑨ 정지 신호: 확인 질문 뒤 quiet_ms 전 False · 지나면 True",
      g43.should_stop_quiet(114.9) is False and g43.should_stop_quiet(115.0) is True)
_w8 = g43.should_wake(T0, 115.0)
check("43C⑩ 새 화면 변화로 다시 깨우면 confirm_asked 풀림(wakes=2)",
      _w8[0] is True and g43.confirm_asked is False and g43.wakes == 2, str(_w8))
check("43C⑪ 새 변화 뒤에는 조용 확인을 다시 할 수 있다",
      g43.should_confirm(115.5) is False and g43.should_confirm(117.0) is True and g43.confirms == 2,
      f"confirms={g43.confirms}")


class _WClock43:
    """13차 시험용 손 시계 — sleep 하면 시간이 그만큼 흐른다."""

    def __init__(self, t=1000.0):
        self.t = float(t)
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += float(s)


print("== 43D. watch_wait 단위(변화·조용·정지·중단·시간초과) ==")
_ck43 = _WClock43(1000.0)
_g43d = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=1000)
_g43d.note_call(T0, 1000.0)
_fr0_43 = {"thumb": T0, "ts": 1000.0, "seq": 1}
_r43d1 = B.watch_wait(_g43d, None, clock=_ck43, sleeper=_ck43.sleep, poll=0.1, get_frame=lambda: _fr0_43)
check("43D① 화면 그대로 → quiet_ms 뒤 '조용'(확인 질문 차례)",
      _r43d1["이유"] == "조용" and 1000 <= _r43d1["기다림_ms"] <= 1200 and _r43d1["깨움"] == 0
      and _g43d.confirms == 1, f"{_r43d1['이유']} 기다림={_r43d1['기다림_ms']}ms 깨움={_r43d1['깨움']}")

_ck43b = _WClock43(1000.0)
_g43d2 = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=5000)
_g43d2.note_call(T0, 1000.0)
_st43b = {"fr": {"thumb": T0, "ts": 1000.0, "seq": 1}}


def _slp43b(s):
    _ck43b.t += float(s)
    if _ck43b.t >= 1000.3:
        _st43b["fr"] = {"thumb": T_CHANGED, "ts": 1000.3, "seq": 2}


_r43d2 = B.watch_wait(_g43d2, None, clock=_ck43b, sleeper=_slp43b, poll=0.05, get_frame=lambda: _st43b["fr"])
check("43D② 300ms에 화면이 바뀌어도 최소 간격 600ms까지 기다렸다 깨운다",
      _r43d2["이유"] == "변화" and 600 <= _r43d2["기다림_ms"] <= 700 and _r43d2["깨움"] == 1
      and abs(_r43d2["차이"] - 2.0) < 0.01 and _g43d2.skipped_interval >= 1,
      f"{_r43d2['이유']} 기다림={_r43d2['기다림_ms']}ms 차이={_r43d2['차이']:.2f} 보류={_g43d2.skipped_interval}")

_ck43c = _WClock43(1000.0)
_g43d3 = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=5000)
_g43d3.note_call(T0, 1000.0)
_r43d3 = B.watch_wait(_g43d3, None, clock=_ck43c, sleeper=_ck43c.sleep, poll=0.1,
                      get_frame=lambda: {"thumb": T0, "ts": 1000.0}, should_stop=lambda: _ck43c.t >= 1000.25)
check("43D③ Esc(중단) → '중단'", _r43d3["이유"] == "중단" and 200 <= _r43d3["기다림_ms"] <= 400,
      f"{_r43d3['이유']} 기다림={_r43d3['기다림_ms']}ms")

_ck43d = _WClock43(1000.0)
_g43d4 = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=5000)
_g43d4.note_call(T0, 1000.0)
_r43d4 = B.watch_wait(_g43d4, None, clock=_ck43d, sleeper=_ck43d.sleep, poll=0.1,
                      get_frame=lambda: {"thumb": T0, "ts": 1000.0}, deadline=1000.3)
check("43D④ 제한 시간(deadline) → '시간초과'", _r43d4["이유"] == "시간초과" and _r43d4["기다림_ms"] >= 300,
      f"{_r43d4['이유']} 기다림={_r43d4['기다림_ms']}ms")

_ck43e = _WClock43(1000.0)
_g43d5 = B.WatchGate(min_interval_ms=600, threshold=0.6, quiet_ms=300)
_g43d5.note_call(T0, 1000.0)
_r43e1 = B.watch_wait(_g43d5, None, clock=_ck43e, sleeper=_ck43e.sleep, poll=0.1,
                      get_frame=lambda: {"thumb": T0, "ts": 1000.0})
_g43d5.note_call(T0, _ck43e.t)
_r43e2 = B.watch_wait(_g43d5, None, clock=_ck43e, sleeper=_ck43e.sleep, poll=0.1,
                      get_frame=lambda: {"thumb": T0, "ts": 1000.0})
check("43D⑤ 조용 확인 뒤에도 그대로면 '정지'(확인 질문은 한 번만)",
      _r43e1["이유"] == "조용" and _r43e2["이유"] == "정지" and _g43d5.confirms == 1,
      f"{_r43e1['이유']} → {_r43e2['이유']} 확인={_g43d5.confirms}")
_hint43 = B.watch_quiet_hint()
check("43D⑥ 조용 확인 힌트 문구(done·다음 행동·감시)", "done" in _hint43 and "다음 행동" in _hint43
      and "감시" in _hint43 and _hint43.strip().startswith("[감시]"), _hint43.strip()[:40])


class _SchedRing43(B.FrameRing):
    """13차 시험용 링: latest() 를 부를 때 시간이 지난 예약 프레임을 링에 넣는다(캡처 스레드 대신)."""

    def __init__(self, schedule):
        super().__init__(8)
        self.schedule = list(schedule)
        self.t0 = time.time()

    def latest(self):
        el = time.time() - self.t0
        while self.schedule and self.schedule[0][0] <= el:
            _d, b64, th = self.schedule.pop(0)
            self.push(b64, th, 640, 360)
        return super().latest()


def run_mock_main_watch(script, schedule, cfg=None, argv=None):
    """13차: 감시 모드 모의 main — 예약 프레임 링 + 가짜 캡처 + 모의 두뇌·행동으로 B.main() 을 돌린다."""
    order, prompts, acts = [], [], []
    overrides = {"watch_mode": True, "watch_min_interval_ms": 80, "watch_change_threshold": 0.6,
                 "watch_quiet_ms": 150, "watch_timeout": 5, "watch_max_steps": 0, "watch_poll_ms": 10,
                 "prefetch": True}
    overrides.update(dict(cfg or {}))
    old_cfg = {k: B.CFG.get(k) for k in overrides}
    ring = _SchedRing43(schedule)

    class FakeCap43:
        def __init__(self):
            self.frames = 0
            self.errors = 0
            self.enc_ms_max = 1.0
            self.period_ms_max = 2.0
            self.started = 0
            self.stopped = 0

        def start(self):
            self.started += 1
            return self

        def stop(self, timeout=1.5):
            self.stopped += 1

        def is_alive(self):
            return False

        def avg_encode_ms(self):
            return 1.0

    ctx = {"ring": ring, "capturer": FakeCap43(), "interval": 0.125, "fps": 8.0, "max_frames": 4}

    class MockBrain43:
        def __init__(self):
            self.model = "mock43"
            self.base = "http://mock43"
            self.lock = threading.Lock()
            self.calls = []
            self.replies = list(script)

        def ask(self, system, user_text, image_b64=None, frames=1, step=0, **kw):
            with self.lock:
                self.calls.append({"user": user_text, "images": image_b64, "frames": frames,
                                   "step": step, "t": time.time()})
                order.append(("ask", step))
                r = self.replies.pop(0) if self.replies else "__없음__"
            if r == "__없음__":
                raise AssertionError("ask 호출 과다")
            if isinstance(r, Exception):
                raise r
            if isinstance(r, str):          # 문자열만 준 경우 (글, ms) 로 돌려준다(Brain.ask 계약)
                return r, 5
            return r

    holder = {}

    def make_brain():
        holder["brain"] = MockBrain43()
        return holder["brain"]

    def fake_run(a, prev_thumb=None, fast=False, prefetch=False):
        acts.append({"행동": a.get("행동"), "prefetch": prefetch, "t": time.time()})
        order.append(("act", a.get("행동")))
        res = a.get("요약") if a.get("행동") == "done" else f"{a.get('행동')} 완료"
        return True, res, 2, 0

    names = ("Brain", "run_action", "build_user_prompt", "screen_size", "foreground_title",
             "make_stream_context")
    old = {k: getattr(B, k) for k in names}
    old_sew = B.B.start_esc_watcher
    old_sf = B.CFG.get("save_frames")
    old_timing = B.log_step_timing
    old_argv = sys.argv
    outp = io.StringIO()
    old_stdout = sys.stdout
    n0 = len(log_lines())
    t0 = time.time()
    try:
        B.CFG["save_frames"] = False
        for k, v in overrides.items():
            B.CFG[k] = v
        B.make_stream_context = lambda: ctx
        B.Brain = make_brain
        B.run_action = fake_run

        def bub43(goal, step, last, hist=None, size=None, fg_title="", frames=1, ages=None, inspect_note=None):
            prompts.append((step, frames, size))
            return f"step={step} last={last}"

        B.build_user_prompt = bub43
        B.screen_size = lambda: (1280, 720)
        B.foreground_title = lambda: ""
        B.B.start_esc_watcher = lambda: None
        B.log_step_timing = lambda *a, **k: {}
        sys.argv = list(argv) if argv else ["화면조작_빠름.py", "감시 목표"]
        sys.stdout = outp
        B.B.STOP.clear()
        rc = B.main()
    finally:
        wall = time.time() - t0
        sys.stdout = old_stdout
        sys.argv = old_argv
        for k, v in old.items():
            setattr(B, k, v)
        B.B.start_esc_watcher = old_sew
        B.CFG["save_frames"] = old_sf
        for k, v in old_cfg.items():
            if v is None:
                B.CFG.pop(k, None)
            else:
                B.CFG[k] = v
        B.log_step_timing = old_timing
        B.B.STOP.clear()
    outs = [json.loads(x) for x in outp.getvalue().splitlines() if x.strip()]
    recs = log_recs(n0)
    return {"rc": rc, "outs": outs, "calls": holder["brain"].calls, "acts": acts, "order": order,
            "recs": recs, "wall": wall, "cap": ctx["capturer"], "prompts": prompts}


print("== 43E. main: 감시 꺼짐 = 기존과 동일 ==")
_n043e = len(log_lines())
_rc43e, _outs43e, _calls43e, _order43e, _acts43e, _tim43e, _waits43e, _p43e = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"감시꺼짐 끝"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0)], prefetch_flag=True,
    cfg={"prefetch_require_change": False, "watch_mode": False})
_recs43e = log_recs(_n043e)
check("43E① 감시 꺼짐 → 기존 흐름 그대로(rc0·대장 요청 2번·프리페치 True)",
      _rc43e == 0 and len(_calls43e) == 2 and _acts43e == [("click_xy", True), ("done", True)]
      and _outs43e[-1].get("결과") == "감시꺼짐 끝",
      f"rc={_rc43e} 요청 {len(_calls43e)}번 acts={_acts43e}")
check("43E② 감시 꺼짐 → 감시깨움·감시요약 로그 없음·시작 로그 watch_mode False",
      not any(r.get("종류") in ("감시깨움", "감시요약", "감시종료") for r in _recs43e)
      and any(r.get("종류") == "시작" and r.get("watch_mode") is False for r in _recs43e),
      str([r.get("종류") for r in _recs43e][:8]))

print("== 43F. main: 변화 없으면 안 깨움 → 조용 확인 질문 → done rc0 ==")
_res43f = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}', '{"행동":"done","요약":"조용 확인 완료"}'],
    [(0.0, "P0", T0)], cfg={"watch_quiet_ms": 150, "watch_min_interval_ms": 50})
_rf_calls = _res43f["calls"]
_rf_wake = [r for r in _res43f["recs"] if r.get("종류") == "감시깨움"]
_rf_sum = [r for r in _res43f["recs"] if r.get("종류") == "감시요약"]
_rf_end = [r for r in _res43f["recs"] if r.get("종류") == "종료"]
check("43F① 화면 그대로 → 변화로 안 깨우고 조용 확인 질문 1번 뒤 done rc0",
      _res43f["rc"] == 0 and len(_rf_calls) == 2 and _res43f["outs"][-1].get("완료") is True
      and _res43f["outs"][-1].get("결과") == "조용 확인 완료",
      f"rc={_res43f['rc']} 요청 {len(_rf_calls)}번 {_res43f['outs'][-1] if _res43f['outs'] else None}")
check("43F② 확인 질문 user 글에 조용 힌트가 붙는다",
      len(_rf_calls) == 2 and "화면이 한참 그대로" in _rf_calls[1]["user"], _rf_calls[1]["user"][:120] if len(_rf_calls) > 1 else "")
check("43F③ 감시깨움 로그: 이유 '조용'·깨움 0·기다림_ms≥150·반응_ms 있음",
      len(_rf_wake) == 1 and _rf_wake[0].get("이유") == "조용" and _rf_wake[0].get("깨움") == 0
      and int(_rf_wake[0].get("기다림_ms") or 0) >= 140 and "반응_ms" in _rf_wake[0],
      str(_rf_wake[:1]))
check("43F④ 실제로 quiet_ms 만큼 기다렸다(벽시계 ≥ 0.13초)",
      _res43f["wall"] >= 0.13, f"{_res43f['wall']:.3f}s")
check("43F⑤ 감시요약: 깨운수 0·확인질문 1·평균반응_ms·단계수 / 종료 감시_깨움수 0",
      len(_rf_sum) == 1 and _rf_sum[0].get("깨운수") == 0 and _rf_sum[0].get("확인질문") == 1
      and "평균반응_ms" in _rf_sum[0] and int(_rf_sum[0].get("단계수") or 0) == 2
      and len(_rf_end) == 1 and _rf_end[0].get("감시_깨움수") == 0,
      str(_rf_sum[:1]))

print("== 43G. main: 화면이 바뀌면 깨움 + 최소 간격 지킴 + done rc0 ==")
_res43g = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}', '{"행동":"done","요약":"변화 감지 완료"}'],
    [(0.0, "P0", T0), (0.05, "P1", T_CHANGED)],
    cfg={"watch_min_interval_ms": 250, "watch_quiet_ms": 4000, "watch_timeout": 5})
_rg_calls = _res43g["calls"]
_rg_wake = [r for r in _res43g["recs"] if r.get("종류") == "감시깨움"]
_rg_sum = [r for r in _res43g["recs"] if r.get("종류") == "감시요약"]
_rg_start = [r for r in _res43g["recs"] if r.get("종류") == "시작"]
check("43G① 화면이 바뀌면 깨워 다음 행동 → done rc0(대장 요청 2번)",
      _res43g["rc"] == 0 and len(_rg_calls) == 2
      and [a["행동"] for a in _res43g["acts"]] == ["click_xy", "done"]
      and _res43g["outs"][-1].get("결과") == "변화 감지 완료",
      f"rc={_res43g['rc']} 요청 {len(_rg_calls)}번 acts={[a['행동'] for a in _res43g['acts']]}")
check("43G② 감시깨움 로그: 이유 '변화'·깨움 1·화면차이 2.0·기다림_ms≥150·반응_ms 있음",
      len(_rg_wake) == 1 and _rg_wake[0].get("이유") == "변화" and _rg_wake[0].get("깨움") == 1
      and abs(float(_rg_wake[0].get("화면차이") or 0) - 2.0) < 0.01
      and int(_rg_wake[0].get("기다림_ms") or 0) >= 150 and int(_rg_wake[0].get("반응_ms") or -1) >= 0,
      str(_rg_wake[:1]))
check("43G③ 최소 간격(250ms) 지킴: 두 번째 요청은 첫 요청 뒤 ≥ 0.22초",
      len(_rg_calls) == 2 and (_rg_calls[1]["t"] - _rg_calls[0]["t"]) >= 0.22,
      f"{( _rg_calls[1]['t'] - _rg_calls[0]['t']):.3f}s" if len(_rg_calls) == 2 else "")
check("43G④ 감시 중에는 프리페치를 끈다(모든 행동 prefetch=False, 설정 prefetch=True 인데도)",
      bool(_res43g["acts"]) and all(a["prefetch"] is False for a in _res43g["acts"]),
      str([a["prefetch"] for a in _res43g["acts"]]))
check("43G⑤ 감시요약: 깨운수 1·평균반응_ms 있음 / 시작 로그에 watch_mode True·기준값",
      len(_rg_sum) == 1 and _rg_sum[0].get("깨운수") == 1 and "평균반응_ms" in _rg_sum[0]
      and len(_rg_start) == 1 and _rg_start[0].get("watch_mode") is True
      and int(_rg_start[0].get("watch_max_steps") or 0) == 25,
      str(_rg_sum[:1]) + str(_rg_start[:1])[:160])
check("43G⑥ 감시 대기 중에는 깨우기 전에 모델을 부르지 않는다(요청 시각이 깨움 뒤)",
      len(_rg_calls) == 2 and _rg_wake and int(_rg_wake[0].get("반응_ms") or 0) >= 0
      and (_rg_calls[1]["t"] - _rg_calls[0]["t"]) >= 0.22, "")

print("== 43H. main: 최대 단계 초과 → rc1 ==")
_res43h = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}', '{"행동":"click_xy","x":11,"y":21}'],
    [(0.0, "P0", T0), (0.06, "P1", T_CHANGED)],
    cfg={"watch_max_steps": 2, "watch_min_interval_ms": 100, "watch_quiet_ms": 4000, "watch_timeout": 5})
_rh_wake = [r for r in _res43h["recs"] if r.get("종류") == "감시깨움"]
check("43H① watch_max_steps=2 → 2단계에서 rc1('2단계 안에…')·대장 요청 정확히 2번",
      _res43h["rc"] == 1 and len(_res43h["calls"]) == 2
      and "2단계 안에" in str(_res43h["outs"][-1].get("이유") or "")
      and _res43h["outs"][-1].get("완료") is False,
      f"rc={_res43h['rc']} {_res43h['outs'][-1] if _res43h['outs'] else None}")
check("43H② 2단계는 변화 깨움으로 시작(깨움 1)", len(_rh_wake) == 1 and _rh_wake[0].get("이유") == "변화"
      and _rh_wake[0].get("깨움") == 1, str(_rh_wake[:1]))

print("== 43I. main: 감시 제한 시간 초과 → rc1 ==")
_res43i = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}'], [(0.0, "P0", T0)],
    cfg={"watch_timeout": 0.25, "watch_quiet_ms": 5000, "watch_min_interval_ms": 50})
_ri_stop = [r for r in _res43i["recs"] if r.get("종류") == "감시종료"]
check("43I① watch_timeout=0.25초 → 화면 그대로면 rc1 '감시 제한 시간…'",
      _res43i["rc"] == 1 and "감시 제한 시간" in str(_res43i["outs"][-1].get("이유") or "")
      and len(_res43i["calls"]) == 1 and 0.2 <= _res43i["wall"] <= 1.5,
      f"rc={_res43i['rc']} 벽시계 {_res43i['wall']:.2f}s {_res43i['outs'][-1] if _res43i['outs'] else None}")
check("43I② 감시종료 로그(이유 시간초과·제한_s)",
      len(_ri_stop) == 1 and _ri_stop[0].get("이유") == "시간초과"
      and abs(float(_ri_stop[0].get("제한_s") or 0) - 0.25) < 0.01, str(_ri_stop[:1]))

print("== 43J. main: 조용 확인 뒤에도 그대로면 정지 rc1 ==")
_res43j = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}', '{"행동":"wait","초":0.05}'],
    [(0.0, "P0", T0)], cfg={"watch_quiet_ms": 120, "watch_min_interval_ms": 50, "watch_timeout": 5})
_rj_calls = _res43j["calls"]
_rj_wake = [r for r in _res43j["recs"] if r.get("종류") == "감시깨움"]
_rj_stop = [r for r in _res43j["recs"] if r.get("종류") == "감시종료"]
check("43J① 조용 확인 답이 wait(화면 그대로) → 한 번 더 기다렸다 '화면 변화가 없어 감시를 멈췄습니다' rc1",
      _res43j["rc"] == 1 and len(_rj_calls) == 2
      and "화면 변화가 없어 감시를 멈췄습니다" in str(_res43j["outs"][-1].get("이유") or "")
      and len(_rj_wake) == 1 and _rj_wake[0].get("이유") == "조용",
      f"rc={_res43j['rc']} 요청 {len(_rj_calls)}번 {_res43j['outs'][-1] if _res43j['outs'] else None}")
check("43J② 감시종료 로그(이유 조용·조용_ms)",
      len(_rj_stop) == 1 and _rj_stop[0].get("이유") == "조용" and int(_rj_stop[0].get("조용_ms") or 0) == 120,
      str(_rj_stop[:1]))

print("== 43K. main: 스트림 꺼짐이면 감시 꺼짐 · CLI --감시 동작 · 로그 형식 ==")
_n043k = len(log_lines())
_rc43k, _outs43k, _calls43k, _order43k, _acts43k, _tim43k, _waits43k, _p43k = run_mock_main(
    [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"스트림 꺼짐"}', 5)],
    [("IMG1", 5, T0), ("IMG2", 6, T0), ("IMG3", 7, T0)], prefetch_flag=False,
    cfg={"watch_mode": True, "stream_mode": False})
_recs43k = log_recs(_n043k)
check("43K① watch_mode True 라도 stream_mode False → 감시 안 켜지고 보통 흐름(rc0·감시 로그 없음)",
      _rc43k == 0 and len(_calls43k) == 2
      and not any(r.get("종류") in ("감시깨움", "감시요약", "감시종료") for r in _recs43k)
      and any(r.get("종류") == "시작" and r.get("watch_mode") is False for r in _recs43k),
      f"rc={_rc43k} 요청 {len(_calls43k)}번")
_res43l = run_mock_main_watch(
    ['{"행동":"click_xy","x":10,"y":20}', '{"행동":"done","요약":"CLI 감시 완료"}'],
    [(0.0, "P0", T0)], cfg={"watch_mode": False, "watch_quiet_ms": 120, "watch_min_interval_ms": 50},
    argv=["화면조작_빠름.py", "--감시", "감시 목표"])
check("43K② 설정 watch_mode=False 여도 CLI --감시 면 감시 모드가 켜진다(감시요약 로그 있음·rc0)",
      _res43l["rc"] == 0 and any(r.get("종류") == "감시요약" for r in _res43l["recs"])
      and _res43l["outs"][-1].get("결과") == "CLI 감시 완료",
      f"rc={_res43l['rc']} 종류={[r.get('종류') for r in _res43l['recs'] if str(r.get('종류', '')).startswith('감시')]}")
_keys43 = set(_rg_wake[0].keys()) if _rg_wake else set()
check("43K③ 감시깨움 로그 필드(종류·단계·깨움·이유·기다림_ms·화면차이·반응_ms)",
      {"종류", "단계", "깨움", "이유", "기다림_ms", "화면차이", "반응_ms"} <= _keys43, str(sorted(_keys43)))
_sumkeys43 = set(_rg_sum[0].keys()) if _rg_sum else set()
check("43K④ 감시요약 로그 필드(깨운수·확인질문·평균반응_ms·평균기다림_ms·최대기다림_ms·단계수)",
      {"종류", "깨운수", "확인질문", "평균반응_ms", "평균기다림_ms", "최대기다림_ms", "단계수"} <= _sumkeys43,
      str(sorted(_sumkeys43)))
check("43K⑤ 감시 켜짐: 링 프레임 여러 장(최근 2장)을 사진으로 보낸다(frames≥2)",
      len(_rg_calls) == 2 and _rg_calls[1]["frames"] >= 2, str([c["frames"] for c in _rg_calls]))
check("43K⑥ 감시 캡처 종료: capturer start 1·stop 1",
      _res43g["cap"].started == 1 and _res43g["cap"].stopped == 1,
      f"start={_res43g['cap'].started} stop={_res43g['cap'].stopped}")

print("== 44A. 14차: 닫기·종료·발송·결제·삭제 — 항상 확인 (낱말·키조합) ==")
_acts14a = [
    ({"행동": "click", "이름": "닫기"}, True),
    ({"행동": "click_xy", "x": 1, "y": 2, "말": "창을 닫는다"}, True),
    ({"행동": "key", "키": "enter"}, False),
    ({"행동": "type", "텍스트": "삭제"}, True),
    ({"행동": "hotkey", "키": ["alt", "f4"]}, True),
    ({"행동": "hotkey", "키": ["ctrl", "w"]}, True),
    ({"행동": "hotkey", "키": ["ctrl", "c"]}, False),
    ({"행동": "연속", "동작": [{"행동": "click_xy", "x": 1, "y": 2},
                             {"행동": "hotkey", "키": ["alt", "f4"]}]}, True),
    ({"행동": "click", "이름": "발송"}, True),
    ({"행동": "click", "이름": "결제"}, True),
    ({"행동": "click", "이름": "close"}, True),
    ({"행동": "click", "이름": "종료"}, True),
]
for _a14w in _acts14a:
    _r14 = B.always_confirm_reason(_a14w[0])
    check(f"44A always_confirm_reason {str(_a14w[0])[:40]}", bool(_r14) == _a14w[1], repr(_r14))
check("44A① is_close_reason: 닫기·종료·alt+f4 → True / 삭제·결제·발송 → False",
      B.is_close_reason("닫기") and B.is_close_reason("종료") and B.is_close_reason("alt+f4")
      and not B.is_close_reason("삭제") and not B.is_close_reason("결제") and not B.is_close_reason("발송"))
check("44A② need_always_confirm: 닫기+자기PID 창 → 안 묻는다(False)",
      B.need_always_confirm({"행동": "hotkey", "키": ["alt", "f4"]}, "", fg_is_self=True) is False)
check("44A③ need_always_confirm: 닫기+남의 창 → 묻는다(True)",
      B.need_always_confirm({"행동": "hotkey", "키": ["alt", "f4"]}, "", fg_is_self=False) is True)
check("44A④ need_always_confirm: 삭제·결제·발송은 자기PID 창이어도 묻는다",
      B.need_always_confirm({"행동": "type", "텍스트": "삭제"}, "", fg_is_self=True) is True
      and B.need_always_confirm({"행동": "click", "이름": "결제"}, "", fg_is_self=True) is True
      and B.need_always_confirm({"행동": "click", "이름": "발송"}, "", fg_is_self=True) is True)
check("44A⑤ need_always_confirm: 안전한 행동(click_xy) → False",
      B.need_always_confirm({"행동": "click_xy", "x": 1, "y": 2}, "", fg_is_self=False) is False)

print("== 44B. 14차: 자기 PID(SELF_PIDS) 등록 — 이번 작업이 직접 연 창만 ==")
_old_wp14 = B._window_pid
_old_fg14 = B.foreground_hwnd
B.SELF_PIDS.clear()
B._window_pid = lambda h: 4321 if int(h or 0) == 777 else 111
check("44B① register_self_pid(4321) → SELF_PIDS 에 들어감", B.register_self_pid(4321) is True and 4321 in B.SELF_PIDS)
check("44B② own_window_is_self(hwnd): 자기 PID(4321) 창 → True", B.own_window_is_self(777) is True)
check("44B③ own_window_is_self(hwnd): 남의 창(111) → False", B.own_window_is_self(888) is False)
B.SELF_PIDS.clear()
B.foreground_hwnd = lambda: 777
check("44B④ register_foreground_self: 맨 앞 창 PID 를 자기 것으로 등록 → 4321",
      B.register_foreground_self() == 4321 and 4321 in B.SELF_PIDS)
B.SELF_PIDS.clear()
B._window_pid = _old_wp14
B.foreground_hwnd = _old_fg14

print("== 44C. 14차: main — ask_before_danger=false 여도 닫기(alt+f4)는 확인받는다 ==")
_old_ac14 = B.B.ask_confirm
_asks14c = []
def _ask14c(q):
    _asks14c.append(q)
    B.emit({"확인필요": q})
    return True

_n14c = len(log_lines())
try:
    B.B.ask_confirm = _ask14c
    rc14c, outs14c, calls14c, order14c, acts14c, tim14c, waits14c, pr14c = run_mock_main(
        [('{"행동":"hotkey","키":["alt","f4"]}', 5), ('{"행동":"done","요약":"닫기 확인 완료"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"ask_before_danger": False, "pause_on_human_input": False})
finally:
    B.B.ask_confirm = _old_ac14
_recs14c = log_recs(_n14c)
check("44C① ask_before_danger=false 여도 확인 질문 1번(질문에 [alt+f4])·실행됨",
      len(_asks14c) == 1 and "[alt+f4]" in _asks14c[0] and ("hotkey", False) in acts14c
      and rc14c == 0, f"asks={_asks14c} acts={acts14c} rc={rc14c}")
check("44C② 출력에 확인필요 · 로그에 종류=항상확인·낱말=alt+f4",
      any("확인필요" in o for o in outs14c)
      and any(r.get("종류") == "항상확인" and r.get("낱말") == "alt+f4" for r in _recs14c),
      str([r.get("낱말") for r in _recs14c if r.get("종류") == "항상확인"]))
_asks14d = []
_n14d = len(log_lines())
try:
    B.B.ask_confirm = lambda q: _asks14d.append(q) or False
    rc14d, outs14d, calls14d, order14d, acts14d, tim14d, waits14d, pr14d = run_mock_main(
        [('{"행동":"hotkey","키":["alt","f4"]}', 5), ('{"행동":"done","요약":"거부 뒤 완료"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"ask_before_danger": False, "pause_on_human_input": False})
finally:
    B.B.ask_confirm = _old_ac14
check("44C③ 확인 거부 → 그 행동을 실행하지 않고 다음 단계로(acts=[done])",
      len(_asks14d) == 1 and acts14d == [("done", False)]
      and any(o.get("하는일") == "사용자 거부" for o in outs14d) and rc14d == 0,
      f"asks={len(_asks14d)} acts={acts14d}")
_old_ows14 = B.own_window_is_self
_asks14e = []
try:
    B.own_window_is_self = lambda hwnd=None: True          # 지금 맨 앞 창이 우리가 연 창이라고 가정
    B.B.ask_confirm = lambda q: _asks14e.append(q) or True
    rc14e, outs14e, calls14e, order14e, acts14e, tim14e, waits14e, pr14e = run_mock_main(
        [('{"행동":"hotkey","키":["alt","f4"]}', 5), ('{"행동":"done","요약":"자기 창 닫기"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"ask_before_danger": False, "pause_on_human_input": False})
finally:
    B.own_window_is_self = _old_ows14
    B.B.ask_confirm = _old_ac14
check("44C④ 자기 PID 창 닫기(alt+f4) → 확인 없이 바로 실행(질문 0번)",
      _asks14e == [] and ("hotkey", False) in acts14e and rc14e == 0, f"asks={_asks14e} acts={acts14e}")

print("== 44D. 14차: 사람 입력 감지 — 합성 입력과 구분 ==")
_now14 = 10000.0
check("44D① 합성 입력 없음 + idle 0.05초 → 사람 True",
      B.human_input_active(now=_now14, idle=0.05, idle_ms=400, residual_ms=400, last_synth=0.0) is True)
check("44D② idle 0.5초(≥400ms) → 사람 아님(False)",
      B.human_input_active(now=_now14, idle=0.5, idle_ms=400, residual_ms=400, last_synth=0.0) is False)
check("44D③ 자기가 보낸 입력 0.1초 뒤 + idle 0.05초 → 사람 아님(잔여 ≤0.4초)",
      B.human_input_active(now=_now14, idle=0.05, idle_ms=400, residual_ms=400,
                           last_synth=_now14 - 0.1) is False)
check("44D④ 자기가 보낸 입력 0.45초 뒤 + idle 0.05초 → 사람 True(잔여 지남)",
      B.human_input_active(now=_now14, idle=0.05, idle_ms=400, residual_ms=400,
                           last_synth=_now14 - 0.45) is True)
B.mark_synth_input()
check("44D⑤ mark_synth_input 직후 idle=0.01 → 사람 아님(자기 입력 오인 없음)",
      B.human_input_active(idle=0.01) is False)
_old_sm14 = B.smooth_move
_old_cur14 = B._get_cursor
_old_ucp14 = B._u32
class _U32_SP14:
    def SetCursorPos(self, x, y):
        return 1
    def GetCursorPos(self, p):
        p.x, p.y = 10, 10
        return 1
try:
    B._u32 = lambda: _U32_SP14()
    B._LAST_SYNTH["t"] = 0.0
    B.smooth_move(50, 60, ms=0, setpos=lambda x, y: None, getpos=lambda: (10, 10))
finally:
    B._u32 = _old_ucp14
check("44D⑥ smooth_move(합성 커서 이동) → 합성 입력 시각 기록(사람 입력으로 안 센다)",
      B._LAST_SYNTH["t"] > 0 and B.human_input_active(idle=0.01) is False, str(B._LAST_SYNTH["t"]))
check("44D⑦ 설정값: pause_on_human_input True · idle 400 · residual 400 · esc_esc_stop True · window 1500",
      B.CFG.get("pause_on_human_input") is True and int(B.CFG.get("human_input_idle_ms")) == 400
      and int(B.CFG.get("human_input_residual_ms")) == 400 and B.CFG.get("esc_esc_stop") is True
      and int(B.CFG.get("esc_esc_window_ms")) == 1500
      and B.CONFIG_DEFAULTS.get("pause_on_human_input") is True
      and int(B.CONFIG_DEFAULTS.get("human_input_idle_ms")) == 400
      and B.CONFIG_DEFAULTS.get("esc_esc_stop") is True)


def _quiet14(fn):
    """44: 표준출력 잡고 함수 실행 → (결과, 나온 JSON 목록)."""
    old_s = sys.stdout
    buf = io.StringIO()
    sys.stdout = buf
    try:
        r = fn()
    finally:
        sys.stdout = old_s
    js = []
    for x in buf.getvalue().splitlines():
        try:
            js.append(json.loads(x))
        except Exception:  # noqa: BLE001
            pass
    return r, js


print("== 44E. 14차: human_pause_check — 계속·중지·Esc·꺼짐 ==")
_old_idle14e = B.idle_seconds
_old_ls14e = B._LAST_SYNTH["t"]
try:
    B.idle_seconds = lambda: 0.05
    B._LAST_SYNTH["t"] = 0.0
    _n14e = len(log_lines())
    _r14e1, _j14e = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=lambda: "y\n"))
    _recs14e = log_recs(_n14e)
    check("44E① 사람 입력 → '계속' · 출력 {\"일시정지\": true, \"계속할까요\": ...}",
          _r14e1 == "계속" and any(o.get("일시정지") is True and "계속할까요" in o for o in _j14e),
          str(_j14e[:1]))
    check("44E② 로그 종류=일시정지(곳=단위시험) · 일시정지끝 결과=계속",
          any(r.get("종류") == "일시정지" and r.get("곳") == "단위시험" for r in _recs14e)
          and any(r.get("종류") == "일시정지끝" and r.get("결과") == "계속" for r in _recs14e),
          str([r.get("종류") for r in _recs14e]))
    B._LAST_SYNTH["t"] = 0.0
    _r14e2, _j14e2 = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=lambda: "아니요\n"))
    check("44E③ 답 '아니요' → '중지'", _r14e2 == "중지" and any(o.get("일시정지") for o in _j14e2), str(_r14e2))
    B._LAST_SYNTH["t"] = 0.0
    _r14e3, _ = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=lambda: ""))
    check("44E④ 빈 줄(EOF·파이프에 답 없음) → '계속'(멈추지 않는다)", _r14e3 == "계속", str(_r14e3))
    B._LAST_SYNTH["t"] = 0.0
    B.CFG["pause_on_human_input"] = False
    _r14e4, _ = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=lambda: "y\n"))
    B.CFG["pause_on_human_input"] = True
    check("44E⑤ pause_on_human_input=false → None(안 묻는다)", _r14e4 is None, str(_r14e4))
    B.idle_seconds = lambda: 5.0
    B._LAST_SYNTH["t"] = 0.0
    _r14e5, _ = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=lambda: "y\n"))
    check("44E⑥ 사람 입력 없음(idle 5초) → None", _r14e5 is None, str(_r14e5))
    B.idle_seconds = lambda: 0.05
    B._LAST_SYNTH["t"] = 0.0

    def _stop_reader14():
        B.B.STOP.set()
        time.sleep(0.3)
        return "y\n"

    B.B.STOP.clear()
    _r14e6, _ = _quiet14(lambda: B.human_pause_check(3, "단위시험", reader=_stop_reader14))
    B.B.STOP.clear()
    check("44E⑦ 기다리는 중 Esc 두 번(STOP) → '중지'", _r14e6 == "중지", str(_r14e6))
finally:
    B.idle_seconds = _old_idle14e
    B._LAST_SYNTH["t"] = _old_ls14e
    B.CFG["pause_on_human_input"] = True
    B.B.STOP.clear()

print("== 44F. 14차: Esc 두 번 = 완전 중지 ==")
B.B.STOP.clear()
_w14 = B.EscTwiceWatcher(window_s=1.5, stop_evt=B.B.STOP)
_p14a = _w14.press(now=100.0)
_p14b = _w14.press(now=100.4)
check("44F① 1.5초 안 Esc 두 번 → STOP·stops 1", _p14a is False and _p14b is True
      and B.B.STOP.is_set() and _w14.stops == 1, f"{_p14a} {_p14b} stops={_w14.stops}")
B.B.STOP.clear()
_w14b = B.EscTwiceWatcher(window_s=1.0, stop_evt=B.B.STOP)
_w14b.press(now=200.0)
_w14b.press(now=201.5)
check("44F② 1초 넘게 떨어진 두 번 → 안 멈춤", (not B.B.STOP.is_set()) and _w14b.stops == 0)
_p14c = _w14b.press(now=201.7)
check("44F③ 그 뒤 1초 안에 또 누르면 두 번째로 세어 STOP", _p14c is True and B.B.STOP.is_set() and _w14b.stops == 1)
B.B.STOP.clear()
_w14c = B.EscTwiceWatcher(window_s=5.0, stop_evt=B.B.STOP)
B.mark_synth_input()
_p14d = _w14c.press()
check("44F④ 우리가 보낸 합성 Esc(50ms 안)는 세지 않는다", _p14d is False and _w14c.stops == 0
      and (not B.B.STOP.is_set()), str(_w14c.times))
B.B.STOP.clear()
_old_e2_14 = B._ESC2_STARTED
B._ESC2_STARTED = False
B.CFG["esc_esc_stop"] = False
_r14f = B.start_esc_twice_watcher()
B.CFG["esc_esc_stop"] = True
B._ESC2_STARTED = _old_e2_14
check("44F⑤ esc_esc_stop=false → 감시 안 띄운다(False)", _r14f is False)
check("44F⑥ start_esc_twice_watcher: 이미 시작됨(_ESC2_STARTED True) → True(중복 시작 안 함) · pynput 없으면 조용히",
      B.start_esc_twice_watcher() is True)

print("== 44G. 14차: main — 사람 입력이면 일시정지 → 계속할까요? (y → rc0 · n → rc3 중지) ==")
_old_idle14g = B.idle_seconds
_old_hr14g = B._HUMAN_LINE_READER
_old_ls14g = B._LAST_SYNTH["t"]
try:
    B.idle_seconds = lambda: 0.05
    B._LAST_SYNTH["t"] = 0.0
    B._HUMAN_LINE_READER = lambda: "y\n"
    _n14g = len(log_lines())
    rc14g, outs14g, calls14g, order14g, acts14g, tim14g, waits14g, pr14g = run_mock_main(
        [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"일시정지 뒤 완료"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"pause_on_human_input": True})
    _recs14g = log_recs(_n14g)
finally:
    B.idle_seconds = _old_idle14g
    B._HUMAN_LINE_READER = _old_hr14g
    B._LAST_SYNTH["t"] = _old_ls14g
check("44G① 사람 입력 → 일시정지 JSON {'일시정지':true,'계속할까요':...} 나오고 답 y 면 계속 → 완료 rc0",
      rc14g == 0 and any(o.get("일시정지") is True and "계속할까요" in o for o in outs14g)
      and outs14g[-1].get("완료") is True and outs14g[-1].get("결과") == "일시정지 뒤 완료"
      and ("done", False) in acts14g, f"rc={rc14g} acts={acts14g}")
check("44G② 로그에 종류=일시정지·곳=단계시작 / 일시정지끝 계속",
      any(r.get("종류") == "일시정지" and r.get("곳") == "단계시작" for r in _recs14g)
      and any(r.get("종류") == "일시정지끝" and r.get("결과") == "계속" for r in _recs14g),
      str([(r.get("종류"), r.get("곳"), r.get("결과")) for r in _recs14g if "일시정지" in str(r.get("종류"))][:4]))
try:
    B.idle_seconds = lambda: 0.05
    B._LAST_SYNTH["t"] = 0.0
    B._HUMAN_LINE_READER = lambda: "n\n"
    _n14h = len(log_lines())
    rc14h, outs14h, calls14h, order14h, acts14h, tim14h, waits14h, pr14h = run_mock_main(
        [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"중지됨"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"pause_on_human_input": True})
    _recs14h = log_recs(_n14h)
finally:
    B.idle_seconds = _old_idle14g
    B._HUMAN_LINE_READER = _old_hr14g
    B._LAST_SYNTH["t"] = _old_ls14g
check("44G③ 답 n → '중지' rc3 · 이유 '사용자가 일시정지에서 멈췄습니다' · 행동 0건",
      rc14h == 3 and outs14h[-1].get("완료") is False
      and "일시정지에서 멈췄습니다" in str(outs14h[-1].get("이유") or "") and acts14h == [],
      f"rc={rc14h} 이유={outs14h[-1].get('이유') if outs14h else None} acts={acts14h}")
try:
    B._HUMAN_LINE_READER = lambda: "y\n"
    rc14i, outs14i, calls14i, order14i, acts14i, tim14i, waits14i, pr14i = run_mock_main(
        [('{"행동":"click_xy","x":10,"y":20}', 5), ('{"행동":"done","요약":"사람 없음"}', 5)],
        [("IMG1", 5, T0), ("IMG2", 6, T0)], prefetch_flag=False,
        cfg={"pause_on_human_input": True})
finally:
    B._HUMAN_LINE_READER = _old_hr14g
check("44G④ 사람 입력 없음(전역 idle 99999) → 일시정지 없음(기존 흐름 그대로 rc0)",
      rc14i == 0 and not any(o.get("일시정지") for o in outs14i) and acts14i == [("click_xy", False), ("done", False)],
      f"rc={rc14i} acts={acts14i}")

print("== 44H. 14차: 비교 러너 — 남의 창 안 닫음 · Default\\Sessions 안 지움 · 시험 프로필 ==")
_spec14h = iu.spec_from_file_location("비교러너14", HERE / "작업기록" / "비교_러너_1217.py")
R14 = iu.module_from_spec(_spec14h)
_spec14h.loader.exec_module(R14)
_src14h = (HERE / "작업기록" / "비교_러너_1217.py").read_text(encoding="utf-8")
check("44H① 러너 소스: 기본 프로필 User Data Sessions 삭제 없음 · Chrome_WidgetWin_1 전부 닫기 없음",
      '"User Data"' not in _src14h and "bow = [w for w in C.enum_windows" not in _src14h
      and "브라우저세션파일삭제" not in _src14h)
_old_r14 = {k: getattr(R14, k) for k in ("launch_test_browser", "close_own_test_browsers",
                                         "make_browser_shim", "OUTDIR", "SHIM_DIR", "PROFILE_ROOT")}
_old_enum14 = R14.C.enum_windows
_old_pc14 = R14.C.post_close
_calls14h = []
_pc14 = []
_tmp14h = Path(tempfile.mkdtemp(prefix="biseo_러너시험14_"))
_notes14h = {}
try:
    R14.OUTDIR = _tmp14h
    R14.close_own_test_browsers = lambda notes=None, keep=0: (_calls14h.append("close") or 0)
    R14.make_browser_shim = lambda: (_calls14h.append("shim") or R14.SHIM_DIR)
    R14.launch_test_browser = lambda num, notes: (_calls14h.append(("launch", num)) or 0)
    R14.C.enum_windows = lambda **kw: [
        {"hwnd": 111, "title": "블로그", "cls": "Chrome_WidgetWin_1", "pid": 999},
        {"hwnd": 222, "title": "엣지", "cls": "Chrome_WidgetWin_1", "pid": 888}]
    R14.C.post_close = lambda h: _pc14.append(h)
    R14.reset_for_goal(3, _notes14h)
finally:
    R14.C.enum_windows = _old_enum14
    R14.C.post_close = _old_pc14
    for k, v in _old_r14.items():
        setattr(R14, k, v)
check("44H② reset_for_goal(3): 남의 크롬 창(111·222)을 닫지 않는다(post_close 0회)", _pc14 == [], str(_pc14))
check("44H③ reset_for_goal(3): 우리 시험 브라우저만 닫기 → shim → 시험 프로필로 띄우기 순서",
      _calls14h == ["close", "shim", ("launch", 3)], str(_calls14h))
check("44H④ reset_for_goal(3) 노트에 '브라우저세션파일삭제' 없음(Default\\Sessions 안 지움)",
      "브라우저세션파일삭제" not in _notes14h, str(list(_notes14h)))
_old_sh14 = R14.SHIM_DIR
_old_pr14 = R14.PROFILE_ROOT
_tmp14s = Path(tempfile.mkdtemp(prefix="biseo_shim시험14_"))
try:
    R14.SHIM_DIR = _tmp14s / "shim"
    R14.PROFILE_ROOT = _tmp14s / "프로필"
    _sd14 = R14.make_browser_shim()
    _t14e = (_sd14 / "msedge.cmd").read_text(encoding="utf-8")
    _t14c = (_sd14 / "chrome.cmd").read_text(encoding="utf-8")
finally:
    R14.SHIM_DIR = _old_sh14
    R14.PROFILE_ROOT = _old_pr14
check("44H⑤ shim msedge.cmd·chrome.cmd: --user-data-dir(시험 프로필) + %* 인자 넘김",
      "--user-data-dir=" in _t14e and "엣지_3" in _t14e and "%*" in _t14e
      and "--user-data-dir=" in _t14c and "크롬_4" in _t14c and "%*" in _t14c, _t14e.strip()[:90])
_lp14 = Path(tempfile.mkdtemp(prefix="biseo_엔진로그14_")) / "e.log"
_lp14.write_text('{"확인필요":"닫을까요?"}\n{"일시정지":true,"계속할까요":"?"}\n{"완료":true,"결과":"끝"}\n',
                 encoding="utf-8")
_c14h = R14.count_engine_asks(_lp14)
check("44H⑥ count_engine_asks: 확인질문 1 · 일시정지 1",
      _c14h == {"확인질문수": 1, "일시정지수": 1}, str(_c14h))
shutil.rmtree(_lp14.parent, ignore_errors=True)

shutil.rmtree(_tmp14h, ignore_errors=True)
shutil.rmtree(_tmp14s, ignore_errors=True)



print(f"\n결과: {ok} OK / {fail} FAIL")
sys.exit(0 if fail == 0 else 1)
