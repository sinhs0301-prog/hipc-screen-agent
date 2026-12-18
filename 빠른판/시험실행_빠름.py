"""화면조작 비서 빠른판 시험 실행기 — 원본 시험실행3.py 복사본(대상 스크립트만 화면조작_빠름.py).

사용: python 빠른판\\시험실행_빠름.py "<목표>" <태그>
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent          # 빠른판
ROOT = HERE.parent                               # 화면조작 비서
PY = ROOT / ".venv" / "Scripts" / "python.exe"
SCRIPT = HERE / "화면조작_빠름.py"
WORK = HERE / "시험결과"
WORK.mkdir(parents=True, exist_ok=True)

goal = sys.argv[1] if len(sys.argv) > 1 else "메모장 열고 안녕하세요 입력"
tag = sys.argv[2] if len(sys.argv) > 2 else "test"

out_path = WORK / f"비서_{tag}.jsonl"
err_path = WORK / f"비서_{tag}.err.txt"
ans_path = WORK / f"비서_{tag}.stdin.txt"
ans_path.write_text("y\n" * 50, encoding="utf-8")
env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

t0 = time.time()
with open(ans_path, "rb") as fin, open(out_path, "wb") as fout, open(err_path, "wb") as ferr:
    p = subprocess.Popen([str(PY), str(SCRIPT), goal], stdin=fin, stdout=fout, stderr=ferr,
                         cwd=str(ROOT), env=env)
    try:
        rc = p.wait(timeout=420)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = -9
dt = time.time() - t0


def read_text_of(win, limit=1500):
    """창 안의 Edit/Document 컨트롤 텍스트를 최대한 읽는다."""
    got = []

    def walk(c, depth=0):
        if depth > 12:
            return
        try:
            chs = c.GetChildren()
        except Exception:
            return
        for ch in chs:
            try:
                ct = ch.ControlTypeName
                if "Edit" in ct or "Document" in ct:
                    for getter in ("GetValuePattern", "GetTextPattern"):
                        try:
                            pat = getattr(ch, getter)()
                            v = (pat.Value if getter == "GetValuePattern"
                                 else pat.DocumentRange.GetText(limit))
                            if v:
                                got.append(v)
                                break
                        except Exception:
                            continue
                walk(ch, depth + 1)
            except Exception:
                continue

    walk(win)
    return got


def verify() -> dict:
    res = {}
    try:
        import uiautomation as auto
    except Exception as e:
        return {"검증오류": str(e)}
    try:
        tops = auto.GetRootControl().GetChildren()
    except Exception:
        tops = []

    def find(sub):
        for w in tops:
            try:
                if w.Name and sub.lower() in w.Name.lower():
                    return w
            except Exception:
                pass
        return None

    npw = find("메모장")
    res["메모장 창"] = npw.Name if npw else None
    if npw:
        res["메모장 내용"] = (read_text_of(npw) or [None])[0]

    calc = find("계산기")
    res["계산기 창"] = calc.Name if calc else None
    if calc:
        vals = read_text_of(calc, 200)
        res["계산기 표시"] = vals[:3] if vals else None
        if not vals:
            names = []
            def walkall(c, d=0):
                if d > 10:
                    return
                for ch in c.GetChildren():
                    try:
                        nm = (ch.Name or "").strip()
                        if nm and any(ch.isdigit() for ch in nm):
                            names.append(nm)
                    except Exception:
                        pass
                    walkall(ch, d + 1)
            walkall(calc)
            res["계산기 숫자"] = names[:6]

    edge = find("Edge") or find("네이버")
    res["엣지 창"] = edge.Name if edge else None
    if edge:
        hits = []
        def walk2(c, d=0):
            if d > 14:
                return
            for ch in c.GetChildren():
                try:
                    nm = (ch.Name or "").strip()
                    if nm and any(k in nm.lower() for k in ("naver", "네이버", "search", "검색")):
                        hits.append(nm)
                except Exception:
                    pass
                walk2(ch, d + 1)
        walk2(edge)
        res["엣지 관련"] = hits[:6]
    return res


ver = verify()
lines = out_path.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
summary = {"목표": goal, "rc": rc, "초": round(dt, 1), "줄수": len(lines),
           "마지막": lines[-3:], "검증": ver}
(WORK / f"비서_{tag}.요약.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))