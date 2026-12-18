# -*- coding: utf-8 -*-
"""빠른 화면조작 7차 — 단계시간 리플레이 표.

빠른판 logs(jsonl)의 {"종류":"단계시간", ...} 줄을 읽어
관찰→응답 구간(캡처/ai/행동/대기/합계/프리페치대기)을 흉내 내는 표로 보여준다.
10차: 관찰_ms 열 추가(Freefall 여섯 시계의 observation — 판단에 쓴 사진이 몇 ms 전 것인지).
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent   # 빠른판
기본로그폴더 = HERE / "logs"

열이름들 = ["단계", "캡처_ms", "ai_ms", "행동_ms", "대기_ms", "합계_ms", "프리페치_대기_ms", "관찰_ms"]


def load_step_records(paths):
    """각 경로의 줄을 JSON 으로 읽어 종류=='단계시간' 인 것만 순서대로 반환."""
    기록 = []
    for 경로 in paths:
        경로 = Path(경로)
        try:
            text = 경로.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for 줄 in text.splitlines():
            줄 = 줄.strip()
            if not 줄:
                continue
            try:
                rec = json.loads(줄)
            except (ValueError, TypeError):
                continue
            if isinstance(rec, dict) and rec.get("종류") == "단계시간":
                기록.append(rec)
    return 기록


def build_rows(recs):
    """각 단계시간 레코드 → 표 행 dict."""
    행들 = []
    for rec in recs:
        행들.append({
            "단계": int(rec.get("단계", 0)),
            "캡처_ms": int(rec.get("캡처_ms", 0)),
            "ai_ms": int(rec.get("ai_ms", 0)),
            "행동_ms": int(rec.get("행동_ms", 0)),
            "대기_ms": int(rec.get("대기_ms", 0)),
            "합계_ms": int(rec.get("합계_ms", 0)),
            "프리페치_대기_ms": int(rec.get("프리페치_대기_ms", 0)),
            "관찰_ms": int(rec.get("관찰_ms", 0)),      # 10차(Freefall 관찰 시계): 판단에 쓴 사진이 몇 ms 전 것인지
        })
    return 행들


def summarize(rows):
    """합계_ms 기준 요약."""
    합계들 = [행["합계_ms"] for 행 in rows]
    return {
        "개수": len(합계들),
        "합계_ms_합": sum(합계들),
        "합계_ms_중앙값": statistics.median(합계들) if 합계들 else 0.0,
        "합계_ms_최대": max(합계들) if 합계들 else 0,
    }


def format_table(rows):
    """머리줄 + 오른쪽 정렬 행들 + 요약줄 문자열."""
    요약 = summarize(rows)
    표 = []
    표.append("단계  캡처_ms  ai_ms  행동_ms  대기_ms  합계_ms  프리페치_대기_ms  관찰_ms")
    # 각 열의 폭 계산 (머리줄 기준, 값이 더 길면 값 기준)
    폭 = {}
    for 열 in 열이름들:
        폭[열] = len(열)
        for 행 in rows:
            값 = 행.get(열)
            폭[열] = max(폭[열], len("-" if 값 == 0 else str(값)))
    for 행 in rows:
        칸 = []
        for 열 in 열이름들:
            값 = 행.get(열)
            문자 = "-" if 값 == 0 else str(값)
            칸.append(문자.rjust(폭[열]))
        표.append("  ".join(칸))
    표.append(
        f"단계 {요약['개수']}개 · 합계_ms 합 {요약['합계_ms_합']} · 중앙값 {요약['합계_ms_중앙값']:.1f} · 최대 {요약['합계_ms_최대']}"
    )
    return "\n".join(표)


def _최근로그파일(폴더):
    """폴더에서 가장 최근 수정본 *.jsonl 하나."""
    후보 = sorted(
        (p for p in 폴더.glob("*.jsonl") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
    )
    return 후보[-1] if 후보 else None


def main(argv=None):
    parser = argparse.ArgumentParser(description="단계시간 리플레이 표")
    parser.add_argument("--파일", action="append", default=None, help="jsonl 로그 경로(여러 개 가능)")
    parser.add_argument("--최근", type=int, default=50, help="마지막 N개 단계만 표시(기본 50)")
    args = parser.parse_args(argv)

    경로들 = [Path(p) for p in args.파일] if args.파일 else []
    if not 경로들:
        최근 = _최근로그파일(기본로그폴더)
        if 최근 is None:
            print("기록 없음")
            return 0
        경로들 = [최근]

    recs = load_step_records(경로들)
    if not recs:
        print("기록 없음")
        return 0

    행들 = build_rows(recs)
    if args.최근 > 0:
        행들 = 행들[-args.최근:]
    print(format_table(행들))
    return 0


if __name__ == "__main__":
    sys.exit(main())
