# -*- coding: utf-8 -*-
"""빠른 화면조작 7차 — 벤치마크 실행기.

정해진 목표 3종(메모장/계산기/엣지날씨)을 시험실행_빠름.py 로 차례로 돌려
걸린시간·성공·단계수를 표 + 중앙값으로 출력하고 빠른판\시험결과\bench_결과.json 에 저장한다.
실제 GUI 호출은 기본 실행기(서브프로세스) 안에만 있고, 이 파일 자체는 표준 라이브러리만 쓴다.
"""
import argparse
import json
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent   # 빠른판
ROOT = HERE.parent                        # 화면조작 비서

GOALS = [
    {"이름": "메모장", "목표": "메모장 열고 안녕하세요 입력", "태그": "bench_메모장"},
    {"이름": "계산기", "목표": "계산기 열고 12×34 계산", "태그": "bench_계산기"},
    {"이름": "엣지날씨", "목표": "엣지 열고 날씨 검색", "태그": "bench_엣지날씨"},
]


def _요약경로(tag):
    return HERE / "시험결과" / f"비서_{tag}.요약.json"


def _줄기경로(tag):
    return HERE / "시험결과" / f"비서_{tag}.jsonl"


def _읽기경로경로(path):
    """요약/줄기 파일 읽기 (없으면 None)."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _단계수_세기(tag):
    """비서_<tag>.jsonl 에서 '단계'+'하는일' 키가 있는 줄들의 서로 다른 '단계' 개수."""
    text = _읽기경로경로(_줄기경로(tag))
    if text is None:
        return 0
    단계들 = set()
    for 줄 in text.splitlines():
        줄 = 줄.strip()
        if not 줄:
            continue
        try:
            obj = json.loads(줄)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, dict) and "단계" in obj and "하는일" in obj:
            단계들.add(obj["단계"])
    return len(단계들)


def _성공_판정(요약):
    """rc==0 이고 마지막 줄들 중 완료 True 가 있으면 성공."""
    if 요약.get("rc") != 0:
        return False
    마지막 = 요약.get("마지막") or []
    if isinstance(마지막, str):
        마지막 = [마지막]
    for 항목 in 마지막:
        if isinstance(항목, dict):
            후보 = 항목
        else:
            try:
                후보 = json.loads(항목)
            except (ValueError, TypeError):
                continue
        if isinstance(후보, dict) and 후보.get("완료") is True:
            return True
    return False


def _python_exe():
    """시험실행_빠름.py 를 돌릴 파이썬: .venv 파이썬이 있으면 그것(검증의 uiautomation 포함), 없으면 sys.executable."""
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    return venv_py if venv_py.exists() else Path(sys.executable)


def default_runner(goal, tag):
    """시험실행_빠름.py 를 서브프로세스로 돌려 결과를 dict 로 반환."""
    실패 = {"초": 0.0, "rc": -1, "성공": False, "단계수": 0}
    try:
        proc = subprocess.run(
            [str(_python_exe()), str(HERE / "시험실행_빠름.py"), goal["목표"] if isinstance(goal, dict) else str(goal), tag],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=450,
        )
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return 실패
    요약 = {}
    text = _읽기경로경로(_요약경로(tag))
    if text is not None:
        try:
            parsed = json.loads(text)
            요약 = parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            요약 = {}
    단계수 = _단계수_세기(tag)
    초 = 요약.get("초", 0.0)
    try:
        초 = float(초)
    except (ValueError, TypeError):
        초 = 0.0
    rc = 요약.get("rc", -1)
    return {"초": 초, "rc": rc, "성공": _성공_판정(요약), "단계수": 단계수}


def run_bench(runner=None, out_path=None, goals=None):
    """목표들을 돌려 결과를 모으고 표를 찍은 뒤 json 으로 저장한다."""
    runner = runner or default_runner
    goals = goals if goals is not None else GOALS
    결과들 = []
    for 순서, goal in enumerate(goals, start=1):
        태그 = goal["태그"]
        결과 = runner(goal, 태그) or {}
        초 = float(결과.get("초", 0.0))
        항목 = {
            "이름": goal["이름"],
            "목표": goal["목표"],
            "초": 초,
            "성공": bool(결과.get("성공", False)),
            "단계수": int(결과.get("단계수", 0)),
        }
        결과들.append(항목)
        print(f"[{순서}/{len(goals)}] {항목['이름']} — {초:.1f}초 성공={항목['성공']} 단계수={항목['단계수']}")

    초목록 = [항목["초"] for 항목 in 결과들]
    중앙값 = statistics.median(초목록) if 초목록 else 0.0
    성공수 = sum(1 for 항목 in 결과들 if 항목["성공"])

    결과 = {
        "날짜": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "결과들": 결과들,
        "중앙값_초": 중앙값,
        "성공수": 성공수,
        "총개수": len(결과들),
    }

    out_path = Path(out_path) if out_path is not None else HERE / "시험결과" / "bench_결과.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(결과, indent=2, ensure_ascii=False), encoding="utf-8")

    # 표 출력
    print("순서 | 이름 | 걸린시간(초) | 성공 | 단계수")
    for 순서, 항목 in enumerate(결과들, start=1):
        print(f"{순서} | {항목['이름']} | {항목['초']:.2f} | {'O' if 항목['성공'] else 'X'} | {항목['단계수']}")
    print(f"중앙값(초): {중앙값:.2f} / 성공 {성공수}/{len(결과들)}")
    return 결과


def main(argv=None, runner=None):
    parser = argparse.ArgumentParser(description="빠른 화면조작 벤치마크")
    parser.add_argument("--출력", default=None, help="결과 json 경로(기본: 빠른판\\시험결과\\bench_결과.json)")
    parser.add_argument("--태그접두", default="", help="태그 앞에 붙일 접두")
    args = parser.parse_args(argv)

    goals = GOALS
    if args.태그접두:
        goals = [dict(g, 태그=args.태그접두 + g["태그"]) for g in GOALS]

    run_bench(runner=runner, out_path=args.출력, goals=goals)
    return 0


if __name__ == "__main__":
    sys.exit(main())
