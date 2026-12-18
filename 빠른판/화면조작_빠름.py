#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""화면조작 비서 — 빠른판(빠른 화면조작). 대장(Qwen4 Basalt :8083) 두뇌용.

원본 화면조작.py 와 CLI·출력 JSON 계약은 똑같고, 안쪽 루프만 빠르게 바꿨다.
  · 매 단계 화면 캡처(1280폭 JPEG q70) 한 장 + 목표 + 최근 4개 행동 요약만 보낸다(UIA 목록 안 읽음).
  · 두뇌 호출: reasoning_effort "none"(max_tokens 400). 응답 content 가 비면 "low" 로 한 번 재시도.
  · 행동 뒤 대기: 클릭·입력 0.07~0.2초, run/open 0.6초 뒤 "화면이 바뀔 때까지 0.05초 간격 최대 2초" 확인
    (change_threshold 1.0, 최근 두 장 썸네일 차이 change_frame_threshold 0.5 이상이면 즉시 변화로 봄).
  · focus: 빠른판 자체 구현(SetForegroundWindow, 필요하면 AttachThreadInput) 뒤 focus_wait_ms(120ms)만 쉰다. 이미 맨 앞이면 0ms.
    맨 앞 확인에 실패하면 Alt+SetForegroundWindow → 최소화/복원 → SetWindowPos(HWND_TOP) 대체 수단을 한 번 더 시도하고,
    그래도 아니면 False('맨 앞 확인 실패')를 돌려준다(6차).
  · type: fast_type_text — pyperclip.copy → type_clip_ms(30ms) → ctrl+v → type_paste_ms(60ms).
    붙여넣기 뒤 60ms 안에 캡처한다(prefetch 모드에서는 pause_type 를 더 얹지 않음). 실패 시에만 타이핑 폴백.
  · 프리페치(prefetch:true): 동작이 끝나면 wait_change 없이 곧바로 캡처해 다음 대장 요청을 백그라운드로 보낸다.
    응답이 오면 현재 화면과 요청 때 썸네일을 비교해 충분히 같으면 그 응답을 쓰고, 바뀌었으면 새 화면으로 한 번 더 묻는다(최대 1회).
    4차(prefetch_require_change:true): 동작 전 썸네일(이전_thumb)과 프리페치 요청 썸네일의 차이가 change_threshold 미만이면
    (아직 화면이 안 바뀐 옛 화면으로 질문한 것) 그 프리페치 응답을 버리고, wait_change 로 최대 prefetch_wait_ms(800ms)
    화면 변화를 기다렸다가 새로 캡처해 동기 질문한다. 차이가 충분하면 3차처럼 채택 후보로 쓰고 응답 뒤 한 번 더 확인한다.
    prefetch:false 면 예전 흐름(동작 → wait_change → 캡처 → 요청) 그대로.
  · 부드러운 커서(smooth_move): SetCursorPos 를 약 16ms 간격 ease-in-out 으로 옮긴다(기본 60ms ≈ 4스텝). 클릭은 mouse_event.
  · 연속 행동({"행동":"연속","동작":[...]}): 클릭·키·입력 여러 개를 짧은 간격(pause_sequence, 기본 60ms)으로 한 번에 실행하고
    끝나고 한 번만 화면 변화를 확인한다.
  · "말" 필드(선택): 모델이 함께 보낸 짧은 해설을 표준출력 {"단계":n,"말":"..."} · 오버레이 · 로그(종류:"말")로 낸다.
  · 로그(jsonl)에 단계마다 캡처_ms / ai_ms / 행동_ms / 대기_ms 를 남긴다(프리페치 단계는 프리페치_대기_ms·재질문·화면차이 추가).
  · 5차 스트림 모드(stream_mode:true, 기본):
      ① 도는 캡처 스레드가 초당 stream_fps(8)장 grab_image → 가로 640 JPEG(q60) 로 줄여 FrameRing(최근 stream_ring=8장)에 보관.
      ② 매 판단에 링 버퍼의 최근 stream_frames(4)장(직전 프레임들 + 마지막=지금 화면)을 한 메시지에 함께 보낸다.
         user 글에 "사진 순서: … N)은 지금 화면(마지막). 좌표는 **마지막 사진** 기준." 을 명시하고,
         좌표는 보여준 마지막 사진 크기 기준으로 환산한다(to_screen_fast). 버튼 목록 힌트(UIA)는 지금처럼 현재 화면 기준.
      ③ Brain.ask 는 SSE(stream:true)로 먼저 묻는다 — data: 줄의 delta.content 를 이어 붙이다가 완성된 행동 JSON 이
         파싱되는 순간 바로 반환. SSE 가 안 오면 기존 비스트림으로 폴백. 로그 종류:"스트림"(프레임수·첫토큰_ms·완성_ms).
      stream_mode:false 면 위 1~3차/4차 흐름 그대로(사진 1장·비스트림).
  · 원본 화면조작.py 의 함수(parse_action, find_control, open 등)를 그대로 가져다 쓴다(파일은 고치지 않음).
  · 7차(Freefall 기능 흉내):
      - 4가지 모드(--모드/--mode 또는 config "mode", 기본 drive): drive(실제 입력) / dry(모델·로그·말만, 입력 생략) /
        guide(dry 와 같되 가르쳐 주는 말투 SYSTEM) / background(포인터를 안 움직이고 대상 창에 PostMessage·
        UIA 로 조작: click_xy→WM_LBUTTONDOWN/UP, key·hotkey→WM_KEYDOWN/UP, type→UIA ValuePattern 또는 클립보드).
      - 즉시 명령(--명령 "<문장>" 또는 첫 목표가 문법에 맞으면): 모델 호출 0 — 스크롤·탭·확대/축소·뒤로/앞으로·
        복사/붙여넣기/전체 선택·엔터·타입·클릭·열기·다시/조금 더·ctrl+t 같은 키조합. 결과는 표준출력 JSON.
      - 판단 모델 decide(질문): 대장(:8083)에 아주 짧은 예/아니오 질문(reasoning none, max_tokens 작게).
        ask_before_danger 는 위험 단어가 있을 때만 decide 로 한 번 거친 뒤 사용자 확인 여부를 정한다.
      - 음성(선택): --말하기 on(종료 시 System.Speech.Synthesis 로 결과 읽기), --voice-file x.wav(인식→목표).
  · 8차(계속 듣기 + 커서 표시):
      - --듣기 / --listen: vh_듣기() 가 PowerShell System.Speech.Recognition.SpeechRecognitionEngine 을 장기 실행
        프로세스로 띄워 마이크를 계속 듣고(ko-KR 인식기 우선, 없으면 en-US 로 안내·폴백), 표준출력으로 인식 문장이
        한 줄씩 오면 그 문장을 목표로 보통의 빠른판 흐름을 실행한다. 결과는 한 줄 JSON 으로 내고 --말하기 on 이면
        SAPI 로 읽은 뒤 다시 듣기로 돌아간다. "그만"·"정지"·"stop" 이라는 말이나 Ctrl+C 로 끝낸다.
        인식기가 없으면 안내하고 종료코드 2. (한국어 인식기는 Windows 음성 인식 언어팩 ko-KR 이 있어야 한다)
      - cursor_mark(기본 true) + cursor_mark_ms(기본 400): 클릭·입력 직전에 대상 위치에 잠깐 동그라미 창
        (Win32 layered window, 클릭통과·맨위·포커스 안 뺏음)을 띄운다. 꺼져 있으면 로그(종류:"커서표시")만 남긴다.
  · 9차(로컬 Whisper STT — Windows 음성 인식기 없이 --듣기 동작):
      - 마이크 녹음: sounddevice(있으면) 로 PCM 을 받아 무음 감지(가장 큰 소리가 listen_threshold 이상이면 시작,
        silence_sec(1.2초) 무음이면 끝, 시작 뒤 listen_max_sec(10초) 최대) → 16kHz 16-bit mono WAV.
        sounddevice 가 없으면 winmm MCI(mciSendString) 로 녹음하는 대체 경로도 둔다.
      - 인식: faster-whisper(.venv) 로 로컬 Whisper 모델(기본 small, 빠른판\\models\\<이름>, 없으면 그 폴더로 내려받음)
        한국어 transcribe. 안 되면 8차 Windows System.Speech 인식기로, 그것도 없으면 안내(종료코드 2).
      - --듣기 / --listen: 녹음 → 인식 → 문장 → 빠른판 실행 → 결과 한 줄 JSON → --말하기 on 이면 SAPI 로 읽기(실패해도 조용히)
        → 다시 듣기. "그만/정지/stop" 이나 Ctrl+C 로 끝낸다. --듣기-한번 / --listen-once 는 한 문장만 실행하고 끝낸다.
      - --voice-file <wav> 도 Whisper 를 먼저 시도하고, 안 되면 8차 Windows 인식기로 넘어간다.
  · 10차(오픈소스 Freefall 참고 이식 — 참고\\freefall, MIT):
      - 변화 게이트 + 하트비트(capture/gate.py ChangeGate): 도는 캡처 스레드가 화면이 바뀐 프레임만 링에 담는다
        (stream_change_gate:true, stream_change_threshold:0.6). 안 바뀌어도 stream_heartbeat_ms(250ms) 마다 1장 등록.
        같은 화면을 4장씩 보내지 않으므로 사진 토큰이 줄고, 링의 사진이 서로 다른 순간을 담는다.
      - 관찰 시계(clock.py 여섯 시계 중 observation): 링에서 꺼낼 때 사진 나이를 계산해 로그 단계시간에 관찰_ms,
        user 글에 '사진 나이(지금으로부터)' 줄과 'N초 전 화면' 순서 안내를 넣는다.
      - 요소 번호 표(elements.py): 버튼·탭·입력칸을 '#1 버튼 '저장'(320,180)' 처럼 **모델이 보는 사진 픽셀**로 환산해
        번호로 보여준다. {"행동":"click","번호":3} · {"행동":"type","번호":5,"텍스트":"..."} 로 누르면
        실행 직전 컨트롤을 다시 읽어 제자리인지 확인하고(element_recheck:true, element_stale_px:4),
        창이 바뀌었으면 실패로 알려준다(Freefall 의 stale_target).
        ※ 기존 버튼 힌트는 화면 픽셀 좌표라 모델이 보는 사진(640·1280폭)과 맞지 않는 결함이 있었는데 이번엔 통일했다.
      - 부분 확대(inspect X Y W H): {"행동":"확대","x","y","w","h"} → 원본 해상도 화면에서 잘라 최대 4배 확대한 그림을
        다음 판단 사진 **맨 앞에** 붙인다(좌표 기준은 마지막 사진 그대로). 입력을 안 하는 읽기 전용 행동이라 dry·guide 도 동작.
      - 즉시 명령 문법 보강(instant.py): '한 페이지 아래'·'page down'·'반 페이지 위'(화면 세로의 85%), '스크롤 아래 5'
        같은 개수 스크롤, 우클릭·가운데클릭·더블클릭, '키 ctrl+t'·'press ctrl+t'·'ctrl+s 누르기', 되돌리기·찾기·새로고침,
        '제발 ~ 해주세요' 같은 정중한 말 걷어내기, '열기 github.com' → https:// 붙여 열기,
        '다시'·'조금 더' 는 직전 즉시명령으로부터 instant_repeat_window_s(15초) 안에만 유효.
  · 11차(실사용 10차에서 남은 두 결함 — type 포커스·엣지 반복):
      - type(붙여넣기) 포커스 확인: 단계 화면을 물을 때의 맨 앞 창(hwnd)을 기억해 두고(_remember_step_focus),
        붙여넣기 전에 그 창이 맨 앞인지 ensure_foreground 로 확인한다. 다르면 activate_foreground 로 되찾는다.
        focus_editable 앞과 Ctrl+V 직전(fast_type_text 의 guard) 두 번 보고, 끝내 다른 창이면 붙여넣지 않고
        ok=False('입력 건너뜀 — …')로 알린다(헛성공 방지). background 모드(창을 안 바꾸는 모드)와 연속 안 type
        (앞 클릭이 창을 바꾸는 중이라 기준이 흔들린다)은 확인을 건너뛴다. 즉시명령(run_instant)도 실행 직전 창을 기억한다.
      - 붙여넣기 반영 확인(type_verify, 기본 true): 붙여넣기 전후로 포커스된 Edit/Document 값을 읽어(paste_landed)
        글자가 안 들어갔으면(값 그대로) ok=False '반영 확인 실패' 로 알린다. 못 읽는 환경이면 예전처럼 성공으로 본다.
      - 엣지 반복: ① SYSTEM 에 '화면에 결과가 이미 보이면 바로 done'·'같은 입력 두 번 했으면 세 번째는 다른 방법' 규칙 추가
        ② 같은글자 재질문(user 글)에 repeat_typed_hint 한 줄('화면 그대로다 — 다시 입력하지 말고 됐으면 done')
        ③ 같은 행동 3회 반복 가드에서 바로 끝내지 않고 repeat_confirm(true)로 지금 화면을 다시 보여 주며
        완료인지 한 번 더 묻는다 — 답이 done 이면 완료(rc 0), 아니면 예전처럼 '같은 행동 3회 반복'으로 끝낸다(rc 1).
        확인 질문을 했으면 답(행동)을 로그 '반복확인' 에 항상 남긴다.
  · 12차(11차 §4 남은 위험 — 엣지 '완료'까지):
      - 확인 질문의 답을 버리지 않는다: 3회 반복 가드의 확인 질문 답이 done 이 아니면(예: 연속) 그 답을
        그 단계 행동으로 실행하고 계속한다(repeat_confirm_exec, 최대 repeat_rescue_max=2회). 11차는 버리고 rc1 이었다.
      - 3번 실패 가드에도 완료 확인 질문(fail_confirm): 같은 행동이 3번 실패해도 지금 화면에 답이 보이면 done 으로 살린다.
      - click_xy·클릭(현재 커서)도 누르기 전에 '이 단계 화면을 물을 때의 맨 앞 창'인지 확인해 다르면 되찾는다
        (type 과 같은 규칙, 연속 안 fast 는 기준을 안 쓴다).
      - 붙여넣기 반영 확인이 실패하면 한 번 더 붙여넣어 본다(type_retry — 엣지 주소창처럼 포커스가 뒤늦게 잡히는 경우).
      - run 뒤 새 창이 맨 앞으로 오는지 run_wait_ms(1200ms)까지 기다린다(프리페치 모드. 0.6초 안에 안 뜨는 앱 대비).
      - 연속 안에 '확대'·'wait' 허용(실사용에서 모델이 연속 [click, wait] 를 보내 실패했다) ·
        SYSTEM 에 '브라우저 주소창은 hotkey ctrl+L → type → key enter' 규칙 추가.
      - 반복/실패 판정 키 계산을 action_target·action_history_key 로 꺼냈다(확인답 실행과 같은 키를 쓰려고).
  · 13차(연속 감시 모드 — 화면이 바뀌면 모델을 깨워 바로 반응):
      - `--감시` / `--watch`(on|off 선택) 또는 설정 watch_mode:true 로 켠다(기본 false = 기존 동작 그대로).
        도는 캡처 스레드(stream_mode, 8장/초)의 링 버퍼가 있어야 한다(stream_mode:false 면 감시 모드도 꺼짐).
      - WatchGate: 마지막으로 모델에게 보여준 프레임 썸네일(base_thumb)과 지금 링의 최신 프레임 썸네일 차이가
        watch_change_threshold(0.6) 이상이고, 마지막 모델 호출(=응답 도착) 뒤 watch_min_interval_ms(600ms) 가
        지났으면 깨운다. 깨우면 기준을 그 프레임으로 바꿔 같은 화면으로 두 번 깨우지 않는다.
      - 1단계는 기다리지 않고 바로 묻는다(목표 직후 첫 판단). 행동 실행 중에는 깨우지 않고, 단계가 끝나면 다시 감시.
        감시 모드에서는 프리페치를 끈다(동작 직후 곧바로 묻는 프리페치와 충돌).
      - 조용: 화면이 watch_quiet_ms(2000ms) 동안 안 바뀌면 모델에게 한 번 확인 질문('완료면 done, 아니면 다음 행동').
        그 뒤에도 그대로면 정지(rc1). done 이면 rc0.
      - 멈춤: done → rc0 · watch_max_steps(0 이면 max_steps) 초과 → rc1 · watch_timeout(초, 0=없음) 초과 → rc1 ·
        Esc → rc3.
      - 로그: 깨울 때마다 {"종류":"감시깨움","단계","깨움","이유":"변화"|"조용","기다림_ms","화면차이","반응_ms"}
        (반응_ms = 깨우게 한 프레임 촬영 시각 → 모델 응답 도착). 끝낼 때 {"종류":"감시요약","깨운수","확인질문",
        "평균반응_ms","평균기다림_ms","최대기다림_ms","단계수"} + 기존 종료 레코드에 감시_깨움수·감시_평균반응_ms.
  · 14차(안전장치 2개 — 대표님 2026-12-18 00:47 지시):
      - 닫기·종료·발송·결제·삭제는 설정(ask_before_danger)과 상관없이 항상 확인받는다(always_confirm_reason):
        행동 JSON 전체에서 낱말(닫기·닫아·…·종료·끄기·close·quit·exit·발송·전송·보내기·삭제·제거·지우기·결제)이나
        키 조합(alt+f4 = 창 닫기, ctrl+w = 탭 닫기, ctrl+f4, ctrl+shift+w)을 찾으면 B.ask_confirm 으로 묻는다.
        확인 없이 닫을 수 있는 건 이번 작업이 직접 연 창(SELF_PIDS — run/launch 로 띄운 맨 앞 창의 PID)뿐이다.
        남의 창(대표님 엣지·블로그 크롬 9222 등)은 SELF_PIDS 에 없으므로 항상 묻는다.
      - 사람이 마우스·키보드를 움직이면 바로 일시정지하고 "계속할까요?" 를 묻는다(human_pause_check):
        표준출력 {"일시정지": true, "계속할까요": "..."} · 로그 {"종류":"일시정지"} · 오버레이/안내.
        y → 계속 · n → 중지(rc3) · 빈 줄/EOF → 계속. 검사 지점: 매 단계 시작 · 행동 실행 직전 · 감시 대기 중.
        합성 입력(SendInput·SetCursorPos — mark_synth_input)은 GetLastInputInfo 에서 사람 입력과 똑같이 보이므로(실측),
        마지막 합성 입력 뒤 human_input_residual_ms(400ms) 안은 사람으로 보지 않는다(human_input_active).
        사람 입력 = idle < human_input_idle_ms(400ms). 설정 pause_on_human_input(기본 true) 로 끈다.
      - Esc 두 번 = 완전 중지(EscTwiceWatcher·start_esc_twice_watcher, 설정 esc_esc_stop·esc_esc_window_ms 1500):
        esc_esc_window_ms 안에 짧게 두 번 누르면 B.STOP → rc3("사용자가 Esc 로 중단했습니다").
        2초 길게 누르는 기존 B.start_esc_watcher 는 그대로 둔다. 우리가 보낸 합성 Esc(50ms 안)는 세지 않는다.

사용법:
    python 화면조작_빠름.py "메모장 열고 안녕하세요 입력"
    python 화면조작_빠름.py --모드 dry "계산기 열고 12×34 계산"
    python 화면조작_빠름.py --명령 "다음 탭"
    python 화면조작_빠름.py --듣기 --말하기 on
    python 화면조작_빠름.py --듣기-한번
    python 화면조작_빠름.py --감시 "네이버에서 오늘 날씨 검색"
"""
from __future__ import annotations

import base64
import collections
import ctypes
import importlib.util as iu
import io
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
import wave
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent          # 빠른판
ROOT = HERE.parent                              # 화면조작 비서
CONFIG_PATH = Path(os.environ.get("BISEO_CONFIG_빠름") or os.environ.get("BISEO_CONFIG") or (HERE / "config_빠름.json"))


# ────────────────────────────── 설정 ──────────────────────────────
# 코드 기본값(9차: CONFIG_DEFAULTS 로 분리 — config 파일 값과 별개로 기본값 자체를 시험할 수 있게).
CONFIG_DEFAULTS = {
        "base_url": "http://localhost:8083/v1",
        "model": "qwen4",
        "api_key": "local",
        "reasoning_effort": "none",
        "fallback_reasoning_effort": "low",
        "max_tokens": 500,
        "max_steps": 25,
        "step_timeout": 60,
        "screenshot_width": 1280,
        "screenshot_quality": 70,
        "smooth": True,
        "cursor_ms": 60,                     # 2차 재적용: 150 → 60 (빠른 커서 — 16ms 간격 약 4스텝, smooth 유지)
        "cursor_mark": True,                 # 8차: 클릭·입력 직전 대상 위치에 잠깐 동그라미 창(0.4초)
        "cursor_mark_ms": 400,               # 8차: 동그라미 표시 시간(ms)
        "pause_click": 0.10,
        "pause_double_click": 0.2,
        "pause_type": 0.10,
        "pause_key": 0.07,
        "pause_hotkey": 0.10,
        "pause_run": 0.6,
        "pause_open": 0.6,
        "pause_sequence": 0.06,
        "click_change_timeout": 0.4,
        "double_click_change_timeout": 2.5,
        "wait_change_timeout": 2.0,          # 3차: 3.0 → 2.0
        "wait_change_interval": 0.05,
        "change_threshold": 1.0,             # 3차: 2.0 → 1.0
        "change_frame_threshold": 0.5,       # 3차: 최근 두 장 썸네일 차이가 이 값 이상이면 화면이 바뀌는 중 → 즉시 빠져나옴
        "focus_wait_ms": 120,                # 3차: focus 뒤 쉬는 시간(ms). 이미 맨 앞 창이면 0
        "type_clip_ms": 30,                  # 3차: 클립보드 복사 뒤 대기(ms)
        "type_paste_ms": 60,                 # 3차: ctrl+v 뒤 대기(ms) — 이 뒤 곧바로 캡처
        "prefetch": True,                    # 3차: 동작 직후 즉시 캡처+요청, 응답 때 화면 비교 후 필요하면 1회 재질문
        "prefetch_change_threshold": 1.0,    # 3차: 요청 때와 현재 썸네일 차이가 이 값 이상이면 "바뀜" → 재질문
        "prefetch_require_change": True,     # 4차: 동작 전 썸네일과 충분히 달라진(바뀐) 화면일 때만 프리페치 응답 채택
        "prefetch_wait_ms": 800,             # 4차: 안 바뀐 옛 화면이면 프리페치 버리고 화면 변화를 이만큼(ms)까지 기다림
        "stream_mode": True,                 # 5차: 스트림 모드(도는 캡처 스레드+링버퍼·최근 프레임 여러 장·SSE 응답). false 면 기존 흐름
        "stream_fps": 8,                     # 5차: 캡처 스레드 초당 장수(간격 = 1/stream_fps ≈ 0.125초)
        "stream_frames": 4,                  # 5차: 판단 1회에 보내는 최대 사진 수(직전 프레임들 + 마지막 1장=지금 화면)
        "stream_ring": 8,                    # 5차: 링 버퍼에 보관하는 최근 프레임 수(메모리 상한)
        "stream_change_gate": True,          # 10차(Freefall ChangeGate): 화면이 바뀐 프레임만 링에 담는다
        "stream_change_threshold": 0.6,      # 10차: 썸네일 평균 차이가 이 이상이면 '바뀜'으로 보고 등록(Freefall 은 96x60 에서 1.5, 우리는 64x36)
        "stream_heartbeat_ms": 250,          # 10차: 안 바뀌어도 이만큼(ms) 지나면 1장 강제 등록(모델이 옛 화면으로 판단하지 않게)
        "watch_mode": False,                 # 13차: 연속 감시 모드(화면이 바뀌면 모델을 깨워 바로 반응). --감시 로도 켠다
        "watch_min_interval_ms": 600,        # 13차: 마지막 모델 호출 뒤 이만큼(ms) 지나야 깨운다(최소 간격·디바운스)
        "watch_change_threshold": 0.6,       # 13차: 기준 화면과 썸네일 차이가 이 이상이면 '바뀜'(깨움)
        "watch_quiet_ms": 2000,              # 13차: 안 바뀐 채 이만큼(ms) 지나면 확인 질문 한 번('완료? 아니면 다음?')
        "watch_timeout": 120,                # 13차: 감시 전체 제한 시간(초). 0 이면 없음
        "watch_max_steps": 0,                # 13차: 감시 최대 단계. 0 이면 max_steps 를 따른다
        "watch_poll_ms": 20,                 # 13차: 감시 대기에서 링을 들여다보는 간격(ms)
        "element_recheck": True,             # 10차(Freefall 요소 번호): 번호로 클릭·입력 직전 컨트롤 위치를 다시 읽어 어긋났으면 거부
        "element_stale_px": 4,               # 10차: 재확인에서 중심이 이 픽셀 이상 움직였으면 '창이 바뀜'으로 본다
        "inspect_target": 640,               # 10차(Freefall inspect): 부분 확대 그림의 긴 변 목표(px)
        "inspect_max_scale": 4.0,            # 10차: 부분 확대 최대 배율
        "type_verify": True,                 # 11차: 붙여넣기 뒤 입력칸 값을 읽어 실제로 들어갔나 확인(헛성공 방지)
        "type_retry": True,                  # 12차: 반영 확인 실패 시 한 번 더 붙여넣어 본다(포커스가 뒤늦게 잡히는 경우)
        "repeat_confirm": True,              # 11차: 같은 행동 3회 반복 가드에서 '완료' 인지 마지막으로 한 번 더 묻는다
        "repeat_confirm_exec": True,         # 12차: 확인 질문의 답이 done 이 아니면 버리지 않고 실행하고 계속한다
        "repeat_rescue_max": 2,              # 12차: 확인 질문 답으로 되살리는 최대 횟수(무한 반복 방지)
        "fail_confirm": True,                # 12차: 같은 행동 3번 실패 가드에서도 완료 확인 질문을 한다
        "run_wait_ms": 1200,                 # 12차: run 뒤 새 창(맨 앞 창 변화)을 이만큼(ms)까지 기다린다
        "instant_repeat_window_s": 15.0,     # 10차(Freefall): '다시'·'조금 더' 가 직전 즉시명령을 기억하는 창(초)
        "instant_page_fraction": 0.85,       # 10차(Freefall): '한 페이지' = 화면 세로의 85%(조금이라도 겹치게)
        "mode": "drive",                     # 7차: drive | dry | background | guide (--모드 로 덮어씀)
        "decider_max_tokens": 8,             # 7차: 판단 모델(decide) 최대 토큰(예/아니오 한 단어)
        "instant_scroll": 3,                 # 7차: 즉시 명령 스크롤 1회 양(휠 눈금). '조금 더'는 2배
        "ask_before_danger": True,
        "pause_on_human_input": True,        # 14차: 사람이 마우스·키보드를 움직이면 일시정지하고 "계속할까요?" 를 묻는다
        "human_input_idle_ms": 400,          # 14차: 마지막 입력이 이만큼(ms) 안이면 '사람이 움직였다' 로 본다
        "human_input_residual_ms": 400,      # 14차: 자기가 보낸 합성 입력 직후 이만큼(ms)은 사람 입력으로 보지 않는다
        "esc_esc_stop": True,                # 14차: Esc 를 짧게 두 번 누르면 완전 중지
        "esc_esc_window_ms": 1500,           # 14차: Esc 두 번으로 보는 간격(ms)
        "overlay": True,
        "log_dir": "logs",
        "whisper_model": "small",            # 9차: 로컬 Whisper(faster-whisper) 모델 이름(빠른판\\models\\<이름>)
        "whisper_dir": "models",             # 9차: Whisper 모델 저장 폴더(빠른판 기준 상대경로 또는 절대경로)
        "whisper_language": "ko",            # 9차: Whisper 인식 언어
        "listen_max_sec": 10.0,              # 9차: --듣기 한 마디 최대 녹음 길이(초)
        "listen_silence_sec": 1.2,           # 9차: 이만큼(초) 조용하면 한 마디 끝
        "listen_threshold": 0.025,           # 9차: 이 크기(0~1, int16/32768) 이상 소리면 말 시작으로 봄
}


def load_config() -> dict:
    cfg = dict(CONFIG_DEFAULTS)
    try:
        if CONFIG_PATH.is_file():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception as e:                                    # noqa: BLE001
        print(f"[설정] {CONFIG_PATH.name} 읽기 실패: {e}", file=sys.stderr)
    return cfg


CFG = load_config()


def cfg_float(key: str, default: float) -> float:
    """설정값을 float 로(없거나 이상하면 default). 0 은 0 으로 존중한다."""
    try:
        v = CFG.get(key, default)
        if v is None:
            return float(default)
        return float(v)
    except Exception:                                         # noqa: BLE001
        return float(default)


def cfg_int(key: str, default: int) -> int:
    try:
        v = CFG.get(key, default)
        if v is None:
            return int(default)
        return int(v)
    except Exception:                                         # noqa: BLE001
        return int(default)


# ────────────────────────────── 원본 모듈 가져오기(파일은 그대로) ──────────────────────────────
def _load_base():
    spec = iu.spec_from_file_location("화면조작_원본", ROOT / "화면조작.py")
    mod = iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load_base()
B.CFG = CFG                    # 원본 함수들이 빠른판 설정을 쓰게 한다
B.CONFIG_PATH = CONFIG_PATH


# ────────────────────────────── 출력 ──────────────────────────────
def emit(obj: dict) -> None:
    """표준출력에 한 줄 JSON (자비스가 읽는다 — 원본과 같은 계약)."""
    with B._PRINT_LOCK:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def note(msg: str) -> None:
    """사람용 안내(표준에러) — JSON 스트림을 깨지 않는다."""
    sys.stderr.write(f"[비서-빠름] {msg}\n")
    sys.stderr.flush()


# ────────────────────────────── 로그 ──────────────────────────────
def _append_line_win(path: str, data: bytes) -> bool:
    """Win32 FILE_APPEND_DATA 핸들로 data 를 파일 끝에 원자적으로 덧붙인다(8차 보강).
    여러 프로세스가 같은 jsonl 에 동시에 써도 줄이 섞이거나 잘리지 않는다(실측 6프로세스×400줄
    2400/2400 온전). 성공 True, Win32 를 못 쓰면(비 Windows·실패) False."""
    if os.name != "nt":
        return False
    try:
        k32 = _append_line_win.__dict__.get("_k32")
        if k32 is None:
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k32.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            _append_line_win._k32 = k32
        h = k32.CreateFileW(path, 0x0004, 0x7, None, 4, 0x80, None)   # FILE_APPEND_DATA·공유 읽기/쓰기/삭제·OPEN_ALWAYS·NORMAL
        if not h or h == ctypes.c_void_p(-1).value:
            return False
        try:
            buf = ctypes.create_string_buffer(data, len(data))
            done = 0
            while done < len(data):
                w = ctypes.c_uint32(0)
                if not k32.WriteFile(h, ctypes.byref(buf, done), len(data) - done, ctypes.byref(w), None) or not w.value:
                    return False
                done += w.value
            return True
        finally:
            k32.CloseHandle(h)
    except Exception:                                         # noqa: BLE001
        return False


class Logger:
    def __init__(self) -> None:
        d = CONFIG_PATH.parent / str(CFG.get("log_dir") or "logs")
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / f"{datetime.now():%Y-%m-%d}.jsonl"

    def write(self, rec: dict) -> None:
        try:
            rec = dict(rec)
            rec.setdefault("시각", datetime.now().strftime("%H:%M:%S"))
            line = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
            # 8차 보강: 동시 쓰기에도 줄이 섞이지 않게 Win32 원자적 추가. 못 쓰면 보통 추가로 대신.
            if _append_line_win(str(self.path), line):
                return
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line.decode("utf-8"))
        except Exception:                                     # noqa: BLE001
            pass


LOG = Logger()
B.LOG = LOG                    # 원본 ask_confirm 등이 쓰는 로그도 빠른판 logs 로
_ESC_WATCHER_STARTED = False   # 8차: Esc 감시 스레드 1회만 시작

# ────────────────────────────── 10차(Freefall 이식) 공용 상태 ──────────────────────────────
# 관찰 시계: 이번 판단에 쓴 사진이 '몇 초 전 화면'인지(사진 나이). Freefall 여섯 시계 중 observation 에 해당한다.
_FRAME_AGES = {"ages": None, "age_ms": None}
# 부분 확대(inspect): 행동 실행 시 잘라둔 그림을 다음 판단 사진 맨 앞에 한 번 붙인다.
INSPECT: dict = {"b64": None, "w": 0, "h": 0, "box": None, "note": ""}
# 요소 번호 표(Freefall elements.py): 이번 판단에서 모델에게 보여준 번호 → 컨트롤 정보(화면 픽셀).
ELEMENTS: dict = {}


def log_step_timing(step: int, cap_ms: int, ai_ms: int, act_ms: int, wait_ms: int,
                    total_ms: int | None = None, what: str = "",
                    extra: dict | None = None) -> dict:
    """단계별 시간 로그 1줄(캡처/ai/행동/대기) → jsonl. 나중에 총 시간·단계당 시간 계산용.
    extra: 프리페치 단계의 추가 기록(프리페치_대기_ms·재질문·화면차이 등).
    10차: 관찰_ms(=사진이 찍힌 지 얼마나 지났는지) 를 함께 남긴다(Freefall 여섯 시계의 observation)."""
    rec = {"종류": "단계시간", "단계": int(step), "캡처_ms": int(cap_ms), "ai_ms": int(ai_ms),
           "행동_ms": int(act_ms), "대기_ms": int(wait_ms),
           "합계_ms": int(total_ms if total_ms is not None else (cap_ms + ai_ms + act_ms + wait_ms))}
    if _FRAME_AGES.get("age_ms") is not None:
        rec["관찰_ms"] = int(_FRAME_AGES["age_ms"])
    if what:
        rec["하는일"] = what[:80]
    if extra:
        for k, v in extra.items():
            rec.setdefault(k, v)
    LOG.write(rec)
    return rec


# ────────────────────────────── 화면 캡처 ──────────────────────────────
def grab_image():
    """모든 모니터 화면(PIL.ImageGrab). 실패하면 None. 좌표 기준은 원본과 같다."""
    try:
        from PIL import ImageGrab
    except Exception:                                         # noqa: BLE001
        return None
    for kw in ({"all_screens": True}, {}):
        try:
            im = ImageGrab.grab(**kw)
            if im is not None:
                return im
        except Exception:                                     # noqa: BLE001
            continue
    try:
        import pyautogui
        return pyautogui.screenshot()
    except Exception:                                         # noqa: BLE001
        return None


def make_thumb(im) -> bytes:
    """화면 변화 비교용 아주 작은 흑백 그림(64x36)."""
    return im.convert("L").resize((64, 36)).tobytes()


def thumb_diff(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 255.0
    return sum(abs(x - y) for x, y in zip(a, b)) / float(len(a))


def _encode_screen(im) -> str | None:
    try:
        s = B.shot_scale()
        if s < 1.0:
            im = im.resize((max(1, int(round(im.width * s))), max(1, int(round(im.height * s)))))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=int(CFG.get("screenshot_quality") or 70))
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as e:                                    # noqa: BLE001
        note(f"스크린샷 인코딩 실패: {e}")
        return None


def capture() -> tuple:
    """화면 캡처 → (base64 JPEG 또는 None, 걸린 ms, 변화비교용 thumb 또는 None)."""
    t0 = time.perf_counter()
    im = grab_image()
    thumb = None
    b64 = None
    if im is not None:
        try:
            thumb = make_thumb(im)
        except Exception:                                     # noqa: BLE001
            thumb = None
        b64 = _encode_screen(im)
    return b64, int((time.perf_counter() - t0) * 1000), thumb


def screenshot_b64():
    """원본과 같은 이름의 함수(호환용)."""
    return capture()[0]


def wait_change(prev_thumb, min_wait: float, timeout: float) -> float:
    """min_wait 만큼 쉬고, 화면이 바뀔 때까지 interval 간격으로 timeout 까지 확인. 걸린 초를 돌려준다.
    3차: ① 동작 전 썸네일과의 차이(change_threshold, 기본 1.0) ② 가장 최근 두 장(직전에 본 썸네일 ↔ 이번 썸네일)의
    차이가 change_frame_threshold(기본 0.5) 이상이면 화면이 바뀌는 중으로 보고 즉시 빠져나온다."""
    t0 = time.perf_counter()
    min_wait = max(0.0, float(min_wait))
    timeout = max(min_wait, float(timeout))
    if min_wait > 0:
        time.sleep(min_wait)
    if prev_thumb is None or timeout <= min_wait:
        return time.perf_counter() - t0
    interval = max(0.0, cfg_float("wait_change_interval", 0.05))
    thr = cfg_float("change_threshold", 1.0)
    frame_thr = cfg_float("change_frame_threshold", 0.5)
    last_thumb = prev_thumb          # 직전에 본 썸네일(처음엔 동작 전 썸네일)
    while time.perf_counter() - t0 < timeout:
        if B.STOP.is_set():
            break
        im = grab_image()
        if im is None:
            break
        try:
            cur = make_thumb(im)
            if thumb_diff(prev_thumb, cur) >= thr:
                break
            # 가장 최근 2장(직전 프레임 ↔ 이번 프레임)의 차이 — 화면이 바뀌는 중이면 바로 빠져나온다
            if frame_thr > 0 and thumb_diff(last_thumb, cur) >= frame_thr:
                break
            last_thumb = cur
        except Exception:                                     # noqa: BLE001
            break
        time.sleep(interval)
    return time.perf_counter() - t0


# ────────────────────────────── 5차: 스트림 모드(프레임 링 버퍼 + 도는 캡처 스레드) ──────────────────────────────
STREAM_WIDTH = 640          # 링 버퍼 프레임 가로 폭(px). 인코딩이 무거우면 config stream_width 로 320 등 조정
STREAM_QUALITY = 60         # 링 버퍼 프레임 JPEG 품질


class FrameRing:
    """최근 프레임 링 버퍼(스레드 안전). 프레임: {"b64", "thumb", "ts", "seq", "w", "h"}.
    deque(maxlen) 라 오래된 프레임은 자동으로 버려진다 → 메모리는 최근 maxlen 장으로 제한."""

    def __init__(self, maxlen: int = 8) -> None:
        self.maxlen = max(1, int(maxlen))
        self._lock = threading.Lock()
        self._frames: collections.deque = collections.deque(maxlen=self.maxlen)
        self._seq = 0
        self.total_pushed = 0

    def push(self, b64: str, thumb: bytes | None = None, w: int = 0, h: int = 0,
             ts: float | None = None) -> dict:
        with self._lock:
            self._seq += 1
            self.total_pushed += 1
            fr = {"b64": b64, "thumb": thumb, "w": int(w), "h": int(h),
                  "ts": time.time() if ts is None else float(ts), "seq": self._seq}
            self._frames.append(fr)
            return fr

    def __len__(self) -> int:
        with self._lock:
            return len(self._frames)

    def latest(self) -> dict | None:
        with self._lock:
            return self._frames[-1] if self._frames else None

    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    def snapshot(self, n: int | None = None) -> list:
        """최근 n 장을 오래된→최신 순(마지막이 지금 화면)으로 복사해 돌려준다. n 이 None 이면 전체."""
        with self._lock:
            items = list(self._frames)
        if n is not None:
            n = max(0, int(n))
            items = items[-n:] if n else []
        return items

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()


def encode_stream_frame(im, width: int | None = None, quality: int | None = None) -> tuple:
    """링 버퍼용 프레임: 가로 width(기본 640)로 줄여 JPEG(q60) base64 + 썸네일 + (가로, 세로).
    원본이 더 좁으면 늘리지 않는다. → (b64, thumb, w, h)"""
    w_target = int(width if width is not None else cfg_int("stream_width", STREAM_WIDTH))
    w_target = max(64, w_target)
    q = int(quality if quality is not None else cfg_int("stream_quality", STREAM_QUALITY))
    q = max(10, min(95, q))
    w0, h0 = im.size
    if w0 > w_target:
        nh = max(1, int(round(h0 * w_target / float(w0))))
        im = im.resize((w_target, nh))
    rgb = im.convert("RGB")
    thumb = make_thumb(rgb)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=q)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return b64, thumb, int(rgb.width), int(rgb.height)


class StreamCapturer:
    """백그라운드 캡처 스레드: interval(1/stream_fps ≈ 0.125초)마다 grab_image → 축소 JPEG 인코딩 → ring.push.
    stop() 하면 대기 중에도 바로 깨어나 끝난다. 시험용으로 grabber 를 바꿔 끼울 수 있다.
    10차(Freefall ChangeGate): 화면이 바뀐 프레임만 링에 담는다(dropped 로 세기만 함).
    마지막 등록 후 heartbeat_s(기본 0.25초)가 지나면 안 바뀌어도 1장 등록해서 모델이 옛 화면으로 판단하지 않게 한다."""

    def __init__(self, ring: FrameRing, fps: float = 8.0, grabber=None, clock=None,
                 gate: tuple | None = None) -> None:
        self.ring = ring
        self.fps = max(0.5, float(fps))
        self.interval = 1.0 / self.fps
        self.grabber = grabber or (lambda: grab_image())
        self.clock = clock or time.perf_counter
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.frames = 0                 # 링에 넣은 프레임 수(변화 게이트를 통과한 것만)
        self.errors = 0
        self.enc_ms_sum = 0.0           # 캡처+인코딩에 걸린 시간 합(ms)
        self.enc_ms_max = 0.0
        self.period_ms_max = 0.0        # 실제 반복 간격 최대(ms)
        self.captured = 0               # 10차: 캡처+인코딩한 장수(버린 것 포함)
        self.dropped = 0                # 10차: 변화 게이트로 링에 넣지 않은 장수
        self.changes = 0                # 10차: 화면이 바뀌어서 등록한 장수(하트비트 등록은 제외)
        self.last_pushed_thumb: bytes | None = None
        self.last_pushed_t: float | None = None
        self.gate_on = bool(CFG.get("stream_change_gate", True))
        self.gate_thr = cfg_float("stream_change_threshold", 0.6)
        self.heartbeat_s = max(0.0, cfg_float("stream_heartbeat_ms", 250)) / 1000.0
        if gate is not None:            # 시험용 직접 지정: (켜짐, 차이 기준, 하트비트 초)
            self.gate_on = bool(gate[0])
            self.gate_thr = float(gate[1])
            self.heartbeat_s = max(0.0, float(gate[2]))

    def start(self) -> "StreamCapturer":
        if self.thread is None or not self.thread.is_alive():
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run, name="biseo-빠름-캡처", daemon=True)
            self.thread.start()
        return self

    def stop(self, timeout: float = 1.5) -> None:
        self.stop_event.set()
        th = self.thread
        if th is not None and th is not threading.current_thread():
            th.join(timeout=timeout)

    def is_alive(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def avg_encode_ms(self) -> float:
        n = self.captured or self.frames
        return (self.enc_ms_sum / n) if n else 0.0

    def gate_keep(self, thumb, now: float) -> bool:
        """10차(Freefall ChangeGate): 이 프레임을 링에 넣을까 → True/False.
        첫 프레임이거나 마지막 등록 뒤 heartbeat_s 가 지났으면 무조건 넣는다(오래된 화면 방지).
        그 외에는 마지막 등록 프레임과 썸네일 차이가 gate_thr 이상일 때만 넣는다(같은 화면 반복 전송 방지)."""
        if not self.gate_on:
            return True
        if self.last_pushed_thumb is None or self.last_pushed_t is None:
            return True
        if now - float(self.last_pushed_t) >= self.heartbeat_s:
            return True
        try:
            return thumb_diff(self.last_pushed_thumb, thumb) >= self.gate_thr
        except Exception:                                     # noqa: BLE001
            return True

    def note_frame(self, thumb) -> None:
        """10차: 밖에서(동기 캡처로) 프레임을 링에 넣었을 때 게이트 기준도 같이 맞춰준다."""
        self.last_pushed_thumb = thumb
        self.last_pushed_t = self.clock()

    def changed_vs_last(self, thumb) -> bool:
        """10차: 마지막 등록 프레임과 충분히 다른가(하트비트 등록과 구별하기 위한 계산)."""
        if self.last_pushed_thumb is None:
            return True
        try:
            return thumb_diff(self.last_pushed_thumb, thumb) >= self.gate_thr
        except Exception:                                     # noqa: BLE001
            return True

    def capture_once(self) -> bool:
        """한 장 캡처→인코딩→변화 게이트 통과하면 링에 넣기. 링에 넣으면 True."""
        t0 = self.clock()
        try:
            im = self.grabber()
        except Exception:                                     # noqa: BLE001
            im = None
        if im is None:
            self.errors += 1
            return False
        try:
            b64, thumb, w, h = encode_stream_frame(im)
        except Exception:                                     # noqa: BLE001
            self.errors += 1
            return False
        enc_ms = (self.clock() - t0) * 1000.0
        self.captured += 1
        self.enc_ms_sum += enc_ms
        if enc_ms > self.enc_ms_max:
            self.enc_ms_max = enc_ms
        now = self.clock()
        changed = self.changed_vs_last(thumb)
        if not self.gate_keep(thumb, now):
            self.dropped += 1
            return False
        self.ring.push(b64, thumb, w, h)
        self.frames += 1
        if changed:
            self.changes += 1
        self.last_pushed_thumb = thumb
        self.last_pushed_t = now
        return True

    def run(self) -> None:
        prev = None
        while not self.stop_event.is_set():
            t0 = self.clock()
            if prev is not None:
                gap_ms = (t0 - prev) * 1000.0
                if gap_ms > self.period_ms_max:
                    self.period_ms_max = gap_ms
            prev = t0
            self.capture_once()
            rest = self.interval - (self.clock() - t0)
            if rest > 0:
                self.stop_event.wait(rest)


def make_stream_context() -> dict | None:
    """stream_mode:true 면 링 버퍼·캡처 스레드를 만들어 ctx 로 돌려준다. false 면 None(기존 흐름 그대로)."""
    if not CFG.get("stream_mode", False):
        return None
    ring = FrameRing(cfg_int("stream_ring", 8))
    fps = max(1.0, cfg_float("stream_fps", 8))
    cap = StreamCapturer(ring, fps=fps)
    return {"ring": ring, "capturer": cap, "interval": 1.0 / fps,
            "fps": fps, "max_frames": max(1, cfg_int("stream_frames", 4))}


def ring_wait_frame(ring: FrameRing, after_seq: int | None = None, timeout: float = 0.5,
                    poll: float = 0.01) -> dict | None:
    """링에서 조건에 맞는 최신 프레임을 기다린다. after_seq 가 있으면 seq 가 그보다 큰(그 뒤에 캡처된) 프레임.
    timeout 안에 안 오면 그동안의 최신 프레임(없으면 None)을 돌려준다."""
    t0 = time.perf_counter()
    timeout = max(0.0, float(timeout))
    while True:
        fr = ring.latest()
        if fr is not None and (after_seq is None or fr["seq"] > int(after_seq)):
            return fr
        if time.perf_counter() - t0 >= timeout:
            return fr
        time.sleep(poll)


# ────────────────────────────── 13차: 연속 감시 모드 (화면이 바뀌면 모델을 깨운다) ──────────────────────────────
class WatchGate:
    """13차 연속 감시 모드의 변화 게이트 — '언제 모델을 깨울까'만 정한다(화면·모델과 무관, 시험하기 쉽게 분리).

    깨우는 조건(should_wake):
      ① 마지막으로 모델에게 보여준 프레임 썸네일(base_thumb)과 지금 프레임 썸네일 차이가 threshold 이상이고
      ② 마지막 모델 호출 시각(last_call_t, note_call 로 기록)에서 min_interval_ms 이상 지났으면 → 깨운다.
    깨우면 base_thumb 를 그 프레임으로 바꿔 같은 화면으로는 두 번 깨우지 않는다(변화 게이트·디바운스).
    조용(should_confirm): 기준을 세운 뒤 quiet_ms 동안 한 번도 안 깨웠으면 확인 질문을 한 번만 하도록 True.
    실제 화면 차이 계산은 thumb_diff(64x36 썸네일 평균 차이)를 그대로 쓴다."""

    def __init__(self, min_interval_ms: float = 600, threshold: float = 0.6, quiet_ms: float = 2000) -> None:
        self.min_interval_ms = max(0.0, float(min_interval_ms))
        self.threshold = float(threshold)
        self.quiet_ms = max(0.0, float(quiet_ms))
        self.base_thumb: bytes | None = None      # 마지막으로 모델에게 보여준 화면(변화 비교 기준)
        self.last_call_t: float | None = None      # 마지막 모델 호출(응답 도착) 시각
        self.quiet_since_t: float | None = None    # 마지막 깨움(또는 기준 설정) 시각 — 조용 기간의 시작
        self.confirm_asked = False                 # 이번 조용 기간에 확인 질문을 이미 했나
        self.wakes = 0                             # 깨운 횟수(변화로 깨운 것만)
        self.confirms = 0                          # 조용 확인 질문 횟수
        self.skipped_interval = 0                  # 화면은 바뀌었는데 최소 간격이 안 지나 보류한 횟수

    def arm(self, thumb, now: float) -> None:
        """기준 화면·시각을 새로 세운다(깨움 없음). 확인 질문 여부(confirm_asked)는 건드리지 않는다."""
        self.base_thumb = thumb
        self.last_call_t = float(now)
        self.quiet_since_t = float(now)

    def note_call(self, thumb, now: float) -> None:
        """모델 호출이 끝났을 때 부른다 — 모델이 본 화면(thumb)을 기준으로, 지금(now)을 마지막 호출 시각으로.
        다음 변화는 '모델이 본 화면'과 견준다. 조용 기간도 여기서 다시 시작한다.
        ★confirm_asked 는 여기서 풀지 않는다 — 조용 확인 질문 뒤에도 그대로면(should_stop_quiet) 정지해야 하므로.
        새 화면 변화로 깨울 때(should_wake)만 다시 묻을 수 있게 푼다."""
        self.arm(thumb, now)

    def should_wake(self, thumb, now: float) -> tuple:
        """지금 깨울까 → (깨움 bool, 이유 '변화'|'간격'|'', 차이). 깨우면 wakes+1·기준 갱신."""
        if thumb is None:
            return False, "", 0.0
        if self.base_thumb is None:
            self.arm(thumb, now)                   # 첫 프레임은 기준만 세운다(깨우지 않음)
            return False, "", 0.0
        try:
            diff = thumb_diff(self.base_thumb, thumb)
        except Exception:                                     # noqa: BLE001
            diff = 0.0
        if diff < self.threshold:
            return False, "", diff
        if self.last_call_t is not None and (float(now) - self.last_call_t) * 1000.0 < self.min_interval_ms:
            self.skipped_interval += 1             # 바뀌었지만 최소 간격 전 → 다음 돌 때 다시 본다
            return False, "간격", diff
        self.wakes += 1
        self.base_thumb = thumb                    # 같은 화면으로 두 번 깨우지 않는다
        self.last_call_t = float(now)
        self.quiet_since_t = float(now)
        self.confirm_asked = False
        return True, "변화", diff

    def should_confirm(self, now: float) -> bool:
        """조용 확인 질문 때인가 → quiet_ms 동안 안 깨웠고 아직 안 물었으면 True(한 번만)."""
        if self.base_thumb is None or self.confirm_asked:
            return False
        ref = self.quiet_since_t if self.quiet_since_t is not None else self.last_call_t
        if ref is None:
            return False
        if (float(now) - float(ref)) * 1000.0 >= self.quiet_ms:
            self.confirm_asked = True
            self.confirms += 1
            return True
        return False

    def should_stop_quiet(self, now: float) -> bool:
        """확인 질문을 이미 했는데 그 뒤에도 quiet_ms 동안 화면이 그대로면 정지 신호(True)."""
        if not self.confirm_asked or self.quiet_since_t is None:
            return False
        return (float(now) - float(self.quiet_since_t)) * 1000.0 >= self.quiet_ms


def watch_quiet_hint() -> str:
    """13차: 조용 확인 질문(화면이 한참 그대로)에 덧붙이는 한 줄."""
    return ("\n[감시] 화면이 한참 그대로다 — 목표를 이미 이루었으면 지금 바로 done(요약 포함), "
            "아직이면 지금 할 다음 행동 하나를 골라라.")


def watch_wait(gate: WatchGate, ring, *, deadline: float | None = None, should_stop=None,
               clock=None, sleeper=None, poll: float = 0.02, get_frame=None,
               human_check=None) -> dict:
    """13차 연속 감시 대기: 링의 최신 프레임을 지켜보다가 모델을 깨울 때(또는 멈출 때) 돌려준다.
    · 깨움(이유 '변화') : gate.should_wake 가 True (화면이 바뀌었고 최소 간격이 지났다)
    · 조용(이유 '조용') : quiet_ms 동안 안 바뀌어 확인 질문 차례(gate.should_confirm)
    · 정지(이유 '정지') : 확인 질문 뒤에도 quiet_ms 동안 그대로(gate.should_stop_quiet) → 감시를 멈춘다
    · 시간초과(deadline) · 중단(should_stop) · 사람입력(14차 human_check 가 True)
    돌려주는 dict: {"이유", "frame", "기다림_ms", "차이", "깨움"} — ring.latest() 프레임을 그대로 넘겨준다."""
    clock = clock or time.time
    sleeper = sleeper or time.sleep
    t0 = float(clock())
    last_fr = None
    while True:
        if should_stop is not None and should_stop():
            return {"이유": "중단", "frame": last_fr, "기다림_ms": int((float(clock()) - t0) * 1000),
                    "차이": 0.0, "깨움": gate.wakes}
        if human_check is not None and human_check():
            # 14차: 사람이 마우스·키보드를 움직였다 → 일시정지·질문은 main 이 한다
            return {"이유": "사람입력", "frame": last_fr, "기다림_ms": int((float(clock()) - t0) * 1000),
                    "차이": 0.0, "깨움": gate.wakes}
        fr = get_frame() if get_frame is not None else (ring.latest() if ring is not None else None)
        now = float(clock())
        if fr is not None:
            last_fr = fr
            woke, _why, diff = gate.should_wake(fr.get("thumb"), now)
            if woke:
                return {"이유": "변화", "frame": fr, "기다림_ms": int((now - t0) * 1000),
                        "차이": diff, "깨움": gate.wakes}
            if gate.should_confirm(now):
                return {"이유": "조용", "frame": fr, "기다림_ms": int((now - t0) * 1000),
                        "차이": diff, "깨움": gate.wakes}
            if gate.should_stop_quiet(now):
                return {"이유": "정지", "frame": fr, "기다림_ms": int((now - t0) * 1000),
                        "차이": diff, "깨움": gate.wakes}
        if deadline is not None and now >= float(deadline):
            return {"이유": "시간초과", "frame": last_fr, "기다림_ms": int((now - t0) * 1000),
                    "차이": 0.0, "깨움": gate.wakes}
        sleeper(max(0.001, float(poll)))


def attach_inspect(images: list) -> tuple:
    """10차(Freefall inspect): 대기 중인 부분 확대 그림이 있으면 사진 **맨 앞에** 붙인다 → (사진 목록, 안내 문구).
    맨 앞에 붙이는 이유는 좌표 기준이 '마지막 사진(지금 화면)' 그대로여야 하기 때문이다.
    붙이고 나면 대기 상태는 풀리고, 안내 문구는 build_user_prompt 가 한 번 더 읽는다(다음 캡처 때 비워짐)."""
    b64 = INSPECT.get("b64")
    if not b64:
        INSPECT["note"] = ""
        return list(images), ""
    box = INSPECT.get("box") or (0, 0, 0, 0)
    w = int(INSPECT.get("w") or 0)
    h = int(INSPECT.get("h") or 0)
    INSPECT["note"] = (f"맨 앞 사진은 방금 요청한 부분 확대 그림(화면 x{box[0]} y{box[1]} {box[2]}x{box[3]}"
                       f" → {w}x{h}) — 이 사진은 글자·아이콘을 읽는 용도이고 좌표를 고를 때는 쓰지 마라.")
    INSPECT.update({"b64": None, "w": 0, "h": 0, "box": None})
    return [b64] + list(images), INSPECT["note"]


def set_frame_ages(snap: list) -> None:
    """10차(관찰 시계): 링에서 꺼낸 스냅샷의 촬영 시각으로 '몇 초 전 화면'인지 계산해 둔다.
    → _FRAME_AGES['ages'](초 목록) · _FRAME_AGES['age_ms'](마지막 사진 나이 ms). snap 이 비면 None 으로 되돌림."""
    if not snap:
        _FRAME_AGES["ages"] = None
        _FRAME_AGES["age_ms"] = None
        return
    now_ts = time.time()
    ages = []
    for f in snap:
        try:
            ages.append(max(0.0, now_ts - float(f.get("ts") or now_ts)))
        except Exception:                                     # noqa: BLE001
            ages.append(0.0)
    _FRAME_AGES["ages"] = ages
    _FRAME_AGES["age_ms"] = int(round(ages[-1] * 1000))


def take_step_frames(stream_ctx: dict | None = None, after_seq: int | None = None,
                     max_frames: int | None = None, wait_timeout: float | None = None) -> tuple:
    """판단 1회에 보낼 화면 묶음 → (images, cap_ms, thumb, size, seq).
    · stream_ctx 없음(stream_mode=false): 기존 capture() 그대로 1장 → ([b64], cap_ms, thumb, None, 0).
    · stream_ctx 있음: 링 버퍼에서 최근 max_frames 장(오래된→최신 순, 마지막이 지금 화면)을 꺼낸다.
      after_seq 를 주면 그 seq 보다 '새로 캡처된' 프레임이 링에 들어올 때까지 잠깐 기다린다(동작 직후 새 화면).
      링이 비어 있거나 새 프레임이 안 오면 그 자리에서 한 장 캡처해 링에 넣고 쓴다.
    10차: ① 부분 확대 그림이 대기 중이면 맨 앞에 붙인다 ② 사진 나이를 계산해 둔다(관찰 시계·프롬프트 안내)."""
    if not stream_ctx:
        img, cap_ms, thumb = capture()
        images = [img] if img else []
        _FRAME_AGES["ages"] = None
        _FRAME_AGES["age_ms"] = None
        images, _insp_note = attach_inspect(images)
        return images, cap_ms, thumb, None, 0
    t0 = time.perf_counter()
    ring = stream_ctx["ring"]
    n = max(1, int(max_frames if max_frames is not None else
                   (stream_ctx.get("max_frames") or cfg_int("stream_frames", 4))))
    iv = float(stream_ctx.get("interval") or 0.125)
    to = float(wait_timeout) if wait_timeout is not None else max(0.3, iv * 5.0)

    def _fresh_sync() -> None:
        im = grab_image()
        if im is None:
            return
        try:
            b64, thumb, w, h = encode_stream_frame(im)
            ring.push(b64, thumb, w, h)
            cap = stream_ctx.get("capturer")                  # 10차: 게이트 기준도 새 프레임에 맞춰준다
            if cap is not None:
                try:
                    cap.note_frame(thumb)
                except Exception:                             # noqa: BLE001
                    pass
        except Exception:                                     # noqa: BLE001
            pass

    fr = ring.latest()
    if fr is None or (after_seq is not None and fr["seq"] <= int(after_seq)):
        fr = ring_wait_frame(ring, after_seq, timeout=to)
        if fr is None or (after_seq is not None and fr["seq"] <= int(after_seq)):
            _fresh_sync()
    snap = ring.snapshot(n)
    set_frame_ages(snap)                                      # 10차: 관찰 시계(사진 나이)
    images = [f["b64"] for f in snap if f.get("b64")]
    cap_ms = int((time.perf_counter() - t0) * 1000)
    if not images:
        _FRAME_AGES["ages"] = None
        _FRAME_AGES["age_ms"] = None
        return [], cap_ms, None, None, 0
    last = snap[-1]
    size = (last.get("w") or 0, last.get("h") or 0)
    if not (size[0] and size[1]):
        size = None
    images, _insp_note = attach_inspect(images)               # 10차: 부분 확대 그림은 맨 앞에(좌표 기준은 마지막 유지)
    return images, cap_ms, last.get("thumb"), size, int(last.get("seq") or 0)


_SHOWN_FRAME = {"w": 0, "h": 0}      # 모델에게 보여준 '마지막 사진' 크기(스트림 프레임). 0 이면 기존 screenshot_width 기준.


def set_shown_frame(size) -> None:
    """모델에게 보여준 마지막 사진 크기 설정 — 좌표 변환 기준. None·(0,0) 이면 기존 B.to_screen 기준."""
    if size and len(size) >= 2 and size[0] and size[1]:
        _SHOWN_FRAME["w"], _SHOWN_FRAME["h"] = int(size[0]), int(size[1])
    else:
        _SHOWN_FRAME["w"], _SHOWN_FRAME["h"] = 0, 0


def to_screen_fast(x, y) -> tuple:
    """모델이 준 사진 좌표 → 실제 화면 좌표. 스트림 프레임(640폭 등)을 보여줬으면 그 사진 크기 기준으로 환산."""
    fw, fh = _SHOWN_FRAME.get("w") or 0, _SHOWN_FRAME.get("h") or 0
    if fw > 0 and fh > 0:
        vx, vy, vw, vh = B._virt()
        return (int(round(vx + float(x) * vw / float(fw))),
                int(round(vy + float(y) * vh / float(fh))))
    return B.to_screen(x, y)


def screen_to_photo_pt(x, y, photo_size=None) -> tuple:
    """10차: 실제 화면 픽셀 → 모델이 보는 사진 픽셀. photo_size 생략이면 screen_size() 기준.
    (버튼·입력칸처럼 UIA 가 준 화면 좌표를 모델이 읽는 사진 좌표계로 옮겨 쓴다.)"""
    vx, vy, vw, vh = B._virt()
    pw, ph = photo_size or screen_size()
    if vw <= 0 or pw <= 0:
        return int(x), int(y)
    sx = int(round((int(x) - vx) * float(pw) / float(vw)))
    sy = int(round((int(y) - vy) * float(ph) / float(vh))) if (ph and vh) else int(y)
    return sx, sy


def crop_inspect_image(im, x, y, w, h, photo_size=None, target=None, max_scale=None,
                       quality: int = 80) -> dict | None:
    """10차(Freefall inspect X Y W H): 모델이 보는 사진 좌표계의 사각형을 **원본 해상도 화면**에서 잘라 확대한다.
    → {"b64", "w", "h", "box"} 또는 None(화면 밖·크기 오류). Freefall 은 줄어든 프레임에서 자르지만
    우리는 원본 캡처에서 자르기 때문에 글자가 실제로 더 선명해진다."""
    try:
        x = float(x); y = float(y); w = float(w); h = float(h)
    except Exception:                                         # noqa: BLE001
        return None
    if w <= 0 or h <= 0:
        return None
    vx, vy, vw, vh = B._virt()
    if photo_size and len(photo_size) >= 2 and photo_size[0] and photo_size[1]:
        pw, ph = float(photo_size[0]), float(photo_size[1])
        x1 = int(round(vx + x * vw / pw)); y1 = int(round(vy + y * vh / ph))
        x2 = int(round(vx + (x + w) * vw / pw)); y2 = int(round(vy + (y + h) * vh / ph))
    else:
        x1, y1 = to_screen_fast(x, y)
        x2, y2 = to_screen_fast(x + w, y + h)
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    left = max(vx, min(int(x1), vx + int(vw) - 1))
    top = max(vy, min(int(y1), vy + int(vh) - 1))
    right = max(vx, min(int(x2), vx + int(vw)))
    bottom = max(vy, min(int(y2), vy + int(vh)))
    if right <= left or bottom <= top:
        return None
    try:
        box = (left - vx, top - vy, right - vx, bottom - vy)
        crop = im.crop(box)
        if crop.width < 2 or crop.height < 2:
            return None
        tgt = float(target if target is not None else cfg_int("inspect_target", 640))
        msc = float(max_scale if max_scale is not None else cfg_float("inspect_max_scale", 4.0))
        scale = min(msc, tgt / float(max(crop.width, crop.height)))
        if scale > 1.0:
            crop = crop.resize((max(2, int(round(crop.width * scale))),
                                max(2, int(round(crop.height * scale)))))
        buf = io.BytesIO()
        crop.convert("RGB").save(buf, format="JPEG", quality=int(quality))
        return {"b64": base64.b64encode(buf.getvalue()).decode("ascii"),
                "w": int(crop.width), "h": int(crop.height),
                "box": (int(left), int(top), int(right - left), int(bottom - top))}
    except Exception:                                         # noqa: BLE001
        return None


def request_inspect(x, y, w, h, photo_size=None, grabber=None) -> tuple:
    """10차: 부분 확대를 요청한다 → (성공?, 안내). 성공하면 INSPECT 에 그림이 담기고 다음 판단 사진 맨 앞에 붙는다."""
    im = (grabber or grab_image)()
    if im is None:
        return False, "화면 캡처 실패로 확대하지 못함"
    c = crop_inspect_image(im, x, y, w, h, photo_size=photo_size)
    if c is None:
        return False, f"확대 영역이 화면 밖이거나 너무 작음(x{x} y{y} {w}x{h})"
    INSPECT.update({"b64": c["b64"], "w": c["w"], "h": c["h"], "box": c["box"]})
    LOG.write({"종류": "확대", "원본": [int(x), int(y), int(w), int(h)], "화면": list(c["box"]),
               "결과": [c["w"], c["h"]]})
    bx = c["box"]
    return True, f"부분 확대({bx[0]},{bx[1]} {bx[2]}x{bx[3]} → {c['w']}x{c['h']}) 다음 단계 사진에 붙임"


def images_arg(images) -> str | list | None:
    """Brain 에 넘길 이미지 인자: 0장 None, 1장은 지금처럼 문자열 1개, 여러 장은 문자열 목록(오래된→최신)."""
    if not images:
        return None
    if isinstance(images, str):
        return images
    if len(images) == 1:
        return images[0]
    return list(images)


def screen_size() -> tuple:
    """화면 사진 기준 크기(가로, 세로)."""
    _vx, _vy, vw, vh = B._virt()
    s = B.shot_scale()
    return int(round(vw * s)), int(round(vh * s))


def foreground_title() -> str:
    try:
        h = ctypes.windll.user32.GetForegroundWindow()
        return B._title_of(h) if h else ""
    except Exception:                                         # noqa: BLE001
        return ""


# ────────────────────────────── 11차: type(붙여넣기) 포커스 확인 ──────────────────────────────
_FOCUS_AT_STEP = {"hwnd": 0, "title": ""}      # 이번 단계 화면을 모델에게 물을 때의 맨 앞 창


def foreground_hwnd() -> int:
    """지금 맨 앞 창(hwnd). 못 읽으면 0."""
    try:
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:                                         # noqa: BLE001
        return 0


def _hwnd_title(h) -> str:
    """hwnd → 창 제목(없으면 "")."""
    try:
        return B._title_of(int(h)) if h else ""
    except Exception:                                         # noqa: BLE001
        return ""


def _remember_step_focus() -> str:
    """11차: 이 단계 화면을 물을 때의 맨 앞 창(hwnd·제목)을 기억한다 → 제목(프롬프트에 그대로 들어간다).
    type(클립보드 Ctrl+V)이 '그 순간 포커스가 없는 창'으로 들어가는 헛성공을 막는 기준이 된다."""
    h = foreground_hwnd()
    t = foreground_title()
    _FOCUS_AT_STEP["hwnd"] = h
    _FOCUS_AT_STEP["title"] = t
    return t


def type_expect_hwnd(inside_sequence: bool = False) -> int:
    """11차: type(붙여넣기) 직전에 맨 앞이어야 하는 창(hwnd).
    단독이면 이 단계 화면을 물을 때의 맨 앞 창. 연속 안이면 0 — 연속은 앞 동작(클릭)이 창을 바꾸는 중이라
    (활성화가 비동기) 기준을 잘못 잡으면 오히려 옛 창을 맨 앞으로 되돌리게 되므로 포커스 확인을 건너뛴다.
    0 이면 확인할 기준이 없다(부르는 쪽이 확인을 건너뛴다)."""
    if inside_sequence:
        return 0
    try:
        return int(_FOCUS_AT_STEP.get("hwnd") or 0)
    except Exception:                                         # noqa: BLE001
        return 0


# ────────────────────────────── 부드러운 커서 ──────────────────────────────
def _u32():
    return ctypes.windll.user32


def _get_cursor() -> tuple:
    class _PT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    pt = _PT()
    try:
        _u32().GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)
    except Exception:                                         # noqa: BLE001
        return 0, 0


def ease_in_out(t: float) -> float:
    """0→1 부드러운 가속·감속(smoothstep)."""
    t = max(0.0, min(1.0, float(t)))
    return t * t * (3.0 - 2.0 * t)


def smooth_points(x0, y0, x1, y1, n: int) -> list:
    """출발→도착을 ease-in-out 으로 n 번 나눈 좌표 목록(마지막은 정확히 도착점)."""
    n = max(1, int(n))
    pts = []
    for i in range(1, n + 1):
        e = ease_in_out(i / float(n))
        pts.append((int(round(x0 + (x1 - x0) * e)), int(round(y0 + (y1 - y0) * e))))
    pts[-1] = (int(round(x1)), int(round(y1)))
    return pts


def smooth_move(x, y, ms=None, setpos=None, getpos=None, sleeper=None) -> tuple:
    """커서를 (x,y) 로 부드럽게 옮긴다. 약 16ms 간격, ease-in-out. 중간에 Esc(STOP) 확인.
    config smooth:false 또는 ms<=0 이면 즉시 이동. setpos/getpos/sleeper 는 시험용(모의) 주입."""
    if ms is None:
        ms = CFG.get("cursor_ms", 60)
    ms = float(ms)
    x1, y1 = int(round(float(x))), int(round(float(y)))
    setpos = setpos or (lambda px, py: _u32().SetCursorPos(int(px), int(py)))
    getpos = getpos or _get_cursor
    sleeper = sleeper or time.sleep
    if not CFG.get("smooth", True) or ms <= 0:
        setpos(x1, y1)
        mark_synth_input()
        return (x1, y1)
    try:
        x0, y0 = getpos()
    except Exception:                                         # noqa: BLE001
        x0, y0 = x1, y1
    if (int(x0), int(y0)) == (x1, y1):
        setpos(x1, y1)
        mark_synth_input()
        return (x1, y1)
    n = max(1, int(round(ms / 16.0)))
    pts = smooth_points(x0, y0, x1, y1, n)
    step = (ms / 1000.0) / n
    for px, py in pts:
        if B.STOP.is_set():
            break
        setpos(px, py)
        sleeper(step)
    mark_synth_input()
    return pts[-1]


MOUSE_EVENTS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}


# ────────────────────────────── 7차: 모드 · background(PostMessage) ──────────────────────────────
MODES = ("drive", "dry", "background", "guide")


def resolve_mode(value=None) -> str:
    """모드 결정: 인자(CLI) → config mode → drive. 모르는 값이면 drive."""
    m = str(value if value not in (None, "") else (CFG.get("mode") or "drive")).strip().lower()
    if m in ("bg", "back"):
        m = "background"
    if m not in MODES:
        note(f"모르는 모드 {m!r} → drive 로 진행")
        return "drive"
    return m


def current_mode() -> str:
    """지금 모드(config mode). 실행 중에도 CFG['mode'] 를 바꾸면 바로 반영된다."""
    m = str(CFG.get("mode") or "drive").strip().lower()
    return m if m in MODES else "drive"


WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_MOUSEWHEEL = 0x020A
MK_LBUTTON = 0x0001


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _post_message(u32, h, msg, wp, lp) -> None:
    """PostMessageW 호출(실제 user32 는 인자 타입을 맞춰 핸들 잘림 방지)."""
    fn = u32.PostMessageW
    try:
        fn.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        fn.restype = ctypes.c_int
    except Exception:                                         # noqa: BLE001  (모의 함수)
        pass
    fn(int(h), int(msg), int(wp), int(lp))


def _lparam_xy(x, y) -> int:
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def window_at_point(x, y, u32=None) -> int:
    """화면 좌표 (x,y) 에 있는 창 핸들(없으면 0)."""
    u32 = u32 or _u32()
    try:
        return int(u32.WindowFromPoint(_POINT(int(round(float(x))), int(round(float(y))))) or 0)
    except Exception:                                         # noqa: BLE001
        return 0


def background_click(sx, sy, double: bool = False, u32=None, hwnd=None) -> tuple:
    """7차 background: 포인터를 움직이지 않고 (sx,sy) 에 있는 창에 PostMessage 로 클릭.
    화면 좌표를 그 창의 클라이언트 좌표로 바꾼 뒤 WM_LBUTTONDOWN/UP(더블이면 DBLCLK 포함)을 보낸다.
    → (성공?, 설명). u32·hwnd 는 시험용 주입."""
    u32 = u32 or _u32()
    try:
        h = int(hwnd or window_at_point(sx, sy, u32) or 0)
        if not h:
            return False, f"배경 클릭 실패: ({sx},{sy}) 좌표에 창이 없음"
        pt = _POINT(int(round(float(sx))), int(round(float(sy))))
        try:
            u32.ScreenToClient(h, ctypes.byref(pt))
        except Exception:                                     # noqa: BLE001
            pass
        lp = _lparam_xy(pt.x, pt.y)
        if double:
            seq = [(WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0),
                   (WM_LBUTTONDBLCLK, MK_LBUTTON), (WM_LBUTTONUP, 0)]
        else:
            seq = [(WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0)]
        for msg, wp in seq:
            _post_message(u32, h, msg, wp, lp)
            if not double:
                time.sleep(0.01)
        return True, f"배경 좌표 {'더블클릭' if double else '클릭'}({sx},{sy}) → 창 {h}"
    except Exception as e:                                    # noqa: BLE001
        return False, f"배경 클릭 실패: {type(e).__name__}: {e}"


def background_wheel(delta: int, sx: int, sy: int, u32=None, hwnd=None) -> tuple:
    """7차 background: 포인터를 안 움직이고 (sx,sy) 창에 WM_MOUSEWHEEL(delta>0 위, <0 아래)."""
    u32 = u32 or _u32()
    try:
        h = int(hwnd or window_at_point(sx, sy, u32) or 0)
        if not h:
            return False, f"배경 스크롤 실패: ({sx},{sy}) 좌표에 창이 없음"
        wp = ((int(delta) & 0xFFFF) << 16)
        lp = _lparam_xy(sx, sy)                               # WM_MOUSEWHEEL 좌표는 화면 좌표
        _post_message(u32, h, WM_MOUSEWHEEL, wp, lp)
        return True, f"배경 스크롤({'위' if delta > 0 else '아래'}) → 창 {h}"
    except Exception as e:                                    # noqa: BLE001
        return False, f"배경 스크롤 실패: {type(e).__name__}: {e}"


VK_NAMES = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "printscreen": 0x2C, "capslock": 0x14,
    "+": 0xBB, "=": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA,
    "'": 0xDE, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "`": 0xC0,
}


def _vk_of(key) -> int | None:
    """키 이름 → 가상 키 코드(VK). 모르면 None."""
    k = str(key or "").strip().lower()
    if k in VK_NAMES:
        return VK_NAMES[k]
    if len(k) == 1:
        ch = k.upper()
        if ("A" <= ch <= "Z") or ("0" <= ch <= "9"):
            return ord(ch)
    if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 12:
        return 0x6F + int(k[1:])
    return None


def background_key(keys, hwnd=None, u32=None) -> tuple:
    """7차 background: 포인터를 안 움직이고 대상 창(hwnd, 기본 맨 앞 창)에 PostMessage WM_KEYDOWN/WM_KEYUP.
    keys: ["enter"] 또는 ["ctrl","s"] (누른 순서대로 down, 거꾸로 up). → (성공?, 설명)."""
    u32 = u32 or _u32()
    if isinstance(keys, str):
        keys = [keys]
    vks: list = []
    for k in keys or []:
        vk = _vk_of(k)
        if vk is None:
            return False, f"배경 키: 모르는 키 {k!r}"
        vks.append((str(k), vk))
    if not vks:
        return False, "배경 키: 키가 비어 있음"
    try:
        h = int(hwnd or u32.GetForegroundWindow() or 0)
    except Exception:                                         # noqa: BLE001
        h = 0
    if not h:
        return False, "배경 키 실패: 대상 창이 없음"
    try:
        scan = getattr(u32, "MapVirtualKeyW", None)

        def lp_down(vk: int) -> int:
            sc = int(scan(vk, 0) or 0) if callable(scan) else 0
            return 1 | ((sc & 0xFF) << 16)

        for _n, vk in vks:
            _post_message(u32, h, WM_KEYDOWN, vk, lp_down(vk))
        for _n, vk in reversed(vks):
            d = lp_down(vk) | (1 << 30) | (1 << 31)
            _post_message(u32, h, WM_KEYUP, vk, d)
        return True, f"배경 키 {'+'.join(n for n, _ in vks)} → 창 {h}"
    except Exception as e:                                    # noqa: BLE001
        return False, f"배경 키 실패: {type(e).__name__}: {e}"


def _focused_uia_control():
    try:
        import uiautomation as auto
        return auto.GetFocusedControl()
    except Exception:                                         # noqa: BLE001
        return None


def background_type_text(text: str, paste=None, focused=None) -> str:
    """7차 background type: ① 포커스된 Edit/Document 에 UIA ValuePattern.SetValue(cur+text)
    ② 안 되면 지금처럼 클립보드 붙여넣기(fast_type_text). → 사람용 설명."""
    try:
        c = (focused or _focused_uia_control)()
        if c is not None and any(k in (getattr(c, "ControlTypeName", "") or "") for k in ("Edit", "Document")):
            try:
                pat = c.GetValuePattern()
                try:
                    cur = pat.Value or ""
                except Exception:                             # noqa: BLE001
                    cur = ""
                pat.SetValue(cur + str(text))
                return "UIA 값 입력"
            except Exception:                                 # noqa: BLE001
                pass
    except Exception:                                         # noqa: BLE001
        pass
    try:
        how = (paste or fast_type_text)(str(text))
        return f"배경 {how}" if how else how
    except Exception as e:                                    # noqa: BLE001
        return f"입력 실패: {e}"


def mouse_click(x, y, button: str = "left", double: bool = False) -> None:
    """(x,y) 로 (부드럽게) 이동한 뒤 mouse_event down/up. 더블클릭·우클릭 지원."""
    x, y = int(round(float(x))), int(round(float(y)))
    if CFG.get("smooth", True):
        smooth_move(x, y, CFG.get("cursor_ms", 60))
    else:
        _u32().SetCursorPos(x, y)
    down, up = MOUSE_EVENTS.get(button, MOUSE_EVENTS["left"])
    u32 = _u32()
    clicks = 2 if double else 1
    for i in range(clicks):
        u32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.02)
        u32.mouse_event(up, 0, 0, 0, 0)
        if double and i == 0:
            time.sleep(0.06)
    mark_synth_input()            # 14차: 우리가 보낸 클릭 — 사람 입력으로 착각하지 않게


# ────────────────────────────── 8차: 커서 표시(cursor_mark) ──────────────────────────────
CURSOR_MARK_CLASS = "BiseoBbareumCursorMark"
_CM_LOCK = threading.Lock()
_CM_CLASS_OK = False
_CM_WNDPROC = None


class _CM_WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p)]


class _CM_RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _CM_PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", ctypes.c_void_p), ("fErase", ctypes.c_int), ("rcPaint", _CM_RECT),
                ("fRestore", ctypes.c_int), ("fIncUpdate", ctypes.c_int), ("rgbReserved", ctypes.c_byte * 32)]


_CM_LRESULT = ctypes.c_ssize_t
_CM_WNDPROC_T = ctypes.WINFUNCTYPE(_CM_LRESULT, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)


def _cm_ensure_class(u32, gdi32) -> bool:
    """동그라미 창 클래스(BiseoBbareumCursorMark)를 프로세스에 한 번 등록한다(검은 바탕 = 투명 색키)."""
    global _CM_CLASS_OK, _CM_WNDPROC
    with _CM_LOCK:
        if _CM_CLASS_OK:
            return True
        WM_PAINT = 0x000F
        PS_SOLID = 0
        NULL_BRUSH = 5
        BLACK_BRUSH = 4
        COLOR_RING = 0x003C3CFF          # COLORREF = 0x00BBGGRR → 빨강(255, 60, 60)

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_PAINT:
                ps = _CM_PAINTSTRUCT()
                hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
                if hdc:
                    pen = gdi32.CreatePen(PS_SOLID, 5, COLOR_RING)
                    old_pen = gdi32.SelectObject(hdc, pen)
                    old_br = gdi32.SelectObject(hdc, gdi32.GetStockObject(NULL_BRUSH))
                    gdi32.Ellipse(hdc, 6, 6, 58, 58)          # 바깥 동그라미(64x64 창)
                    gdi32.SelectObject(hdc, old_pen)
                    gdi32.SelectObject(hdc, old_br)
                    gdi32.DeleteObject(pen)
                    br = gdi32.CreateSolidBrush(COLOR_RING)
                    pen2 = gdi32.CreatePen(PS_SOLID, 1, COLOR_RING)
                    old_br2 = gdi32.SelectObject(hdc, br)
                    old_pen2 = gdi32.SelectObject(hdc, pen2)
                    gdi32.Ellipse(hdc, 28, 28, 36, 36)        # 가운데 점(중심 표시)
                    gdi32.SelectObject(hdc, old_pen2)
                    gdi32.SelectObject(hdc, old_br2)
                    gdi32.DeleteObject(pen2)
                    gdi32.DeleteObject(br)
                    u32.EndPaint(hwnd, ctypes.byref(ps))
                return 0
            return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

        u32.DefWindowProcW.restype = _CM_LRESULT
        u32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        u32.BeginPaint.restype = ctypes.c_void_p
        u32.BeginPaint.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CM_PAINTSTRUCT)]
        u32.EndPaint.restype = ctypes.c_int
        u32.EndPaint.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CM_PAINTSTRUCT)]
        gdi32.CreatePen.restype = ctypes.c_void_p
        gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        gdi32.CreateSolidBrush.restype = ctypes.c_void_p
        gdi32.CreateSolidBrush.argtypes = [ctypes.c_uint]
        gdi32.SelectObject.restype = ctypes.c_void_p
        gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.GetStockObject.restype = ctypes.c_void_p
        gdi32.GetStockObject.argtypes = [ctypes.c_int]
        gdi32.DeleteObject.restype = ctypes.c_int
        gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi32.Ellipse.restype = ctypes.c_int
        gdi32.Ellipse.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        k32 = ctypes.windll.kernel32
        k32.GetModuleHandleW.restype = ctypes.c_void_p
        k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        u32.RegisterClassW.restype = ctypes.c_ushort
        u32.RegisterClassW.argtypes = [ctypes.POINTER(_CM_WNDCLASSW)]
        u32.CreateWindowExW.restype = ctypes.c_void_p
        u32.CreateWindowExW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        u32.SetLayeredWindowAttributes.restype = ctypes.c_int
        u32.SetLayeredWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_ubyte, ctypes.c_uint]
        u32.ShowWindow.restype = ctypes.c_int
        u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u32.UpdateWindow.restype = ctypes.c_int
        u32.UpdateWindow.argtypes = [ctypes.c_void_p]
        u32.DestroyWindow.restype = ctypes.c_int
        u32.DestroyWindow.argtypes = [ctypes.c_void_p]
        proc = _CM_WNDPROC_T(wndproc)
        wc = _CM_WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = ctypes.cast(proc, ctypes.c_void_p).value
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = k32.GetModuleHandleW(None)
        wc.hIcon = None
        wc.hCursor = None
        wc.hbrBackground = gdi32.GetStockObject(BLACK_BRUSH)
        wc.lpszMenuName = None
        wc.lpszClassName = CURSOR_MARK_CLASS
        u32.RegisterClassW(ctypes.byref(wc))              # 이미 등록됐으면(1410) 그 클래스를 그대로 쓴다
        _CM_WNDPROC = proc                                # 콜백이 GC 되지 않게 보관
        _CM_CLASS_OK = True
        return True


def _cursor_mark_show(x: int, y: int, ms: int) -> bool:
    """(x,y) 를 가운데로 하는 64x64 동그라미 창(WS_EX_LAYERED·클릭통과·맨위·포커스 안 뺏음)을 ms 동안 띄운다.
    실패해도 예외 없이 False."""
    try:
        u32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
    except Exception:                                         # noqa: BLE001
        return False
    try:
        if not _cm_ensure_class(u32, gdi32):
            return False
        size = 64
        half = size // 2
        WS_POPUP = 0x80000000
        WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOPMOST = 0x00080000, 0x00000020, 0x00000008
        WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000080, 0x08000000
        LWA_COLORKEY = 0x1
        SW_SHOWNOACTIVATE = 4
        ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
        hwnd = u32.CreateWindowExW(ex, CURSOR_MARK_CLASS, "cursor_mark", WS_POPUP,
                                   int(x) - half, int(y) - half, size, size, None, None, hinst, None)
        if not hwnd:
            return False
        try:
            u32.SetLayeredWindowAttributes(hwnd, 0x000000, 255, LWA_COLORKEY)   # 검정 = 투명
            u32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            u32.UpdateWindow(hwnd)
            time.sleep(max(0.02, int(ms) / 1000.0))
        finally:
            u32.DestroyWindow(hwnd)
        return True
    except Exception:                                         # noqa: BLE001
        return False


def _cursor_mark_window(x: int, y: int, ms: int) -> bool:
    """잠깐 동그라미 창을 띄우는 스레드를 시작한다(클릭을 막지 않도록 곧바로 True)."""
    try:
        t = threading.Thread(target=_cursor_mark_show, args=(int(x), int(y), max(50, int(ms))),
                             name="biseo-빠름-커서표시", daemon=True)
        t.start()
        return True
    except Exception:                                         # noqa: BLE001
        return False


def mark_cursor(x, y, label: str = "", ms=None, drawer=None, logger=None) -> bool:
    """8차 cursor_mark: 클릭·입력 직전에 대상 위치를 잠깐 표시한다.
    config cursor_mark:true 면 (x,y) 를 가운데로 동그라미 창을 cursor_mark_ms(기본 400ms) 동안 띄우고(표시 중에도 클릭 통과),
    꺼져 있으면(또는 오버레이가 꺼져 있으면) 로그(종류:"커서표시")만 남긴다. 실제로 표시를 띄웠으면 True.
    drawer·logger 는 시험용 모의 주입."""
    if ms is None:
        ms = cfg_int("cursor_mark_ms", 400)
    ms = max(50, int(ms))
    try:
        x, y = int(round(float(x))), int(round(float(y)))
    except Exception:                                         # noqa: BLE001
        return False
    on = bool(CFG.get("cursor_mark", False))
    try:
        (logger if logger is not None else LOG).write(
            {"종류": "커서표시", "x": x, "y": y, "ms": ms, "표시": on, "대상": str(label or "")[:40]})
    except Exception:                                         # noqa: BLE001
        pass
    if not on:
        return False
    draw = drawer if drawer is not None else _cursor_mark_window
    try:
        return bool(draw(x, y, ms))
    except Exception:                                         # noqa: BLE001
        return False


def _control_center(ctrl):
    """UIA 컨트롤의 화면 사각형 중심 → (x, y) 또는 None."""
    try:
        r = ctrl.BoundingRectangle
        w = int(r.right - r.left)
        h = int(r.bottom - r.top)
        if w <= 0 or h <= 0:
            return None
        return int(r.left + w // 2), int(r.top + h // 2)
    except Exception:                                         # noqa: BLE001
        return None


def _editable_center() -> tuple:
    """입력 직전 표시 위치: 포커스된 Edit/Document 컨트롤의 중심(없으면 현재 커서 위치)."""
    try:
        import uiautomation as auto
        c = auto.GetFocusedControl()
        if c is not None:
            pt = _control_center(c)
            if pt is not None:
                return pt
    except Exception:                                         # noqa: BLE001
        pass
    return _get_cursor()


# ────────────────────────────── AI 호출 ──────────────────────────────
SYSTEM = """너는 윈도우 11 화면을 눈으로 보고 마우스·키보드로 조작하는 비서다.
매 단계 화면 사진을 준다(최근 프레임 여러 장일 수 있고, 마지막 사진이 지금 화면). 반드시 **JSON 한 개만** 출력한다(설명·코드블록 금지).

매 응답에 "말" 을 함께 넣는다: 지금 무엇을 하는지 한국어 한 문장(짧게). 예: "말":"지금 계산기에서 12×34를 누릅니다"
최종 done 에는 "요약"에 답을 적는다. 예: {"행동":"done","말":"계산이 끝났습니다","요약":"12×34=408"}

행동 목록(하나만):
{"행동":"run","명령":"notepad","말":"메모장을 엽니다"}           새 프로그램 실행(경로/이름)
{"행동":"click_xy","x":120,"y":340,"말":"확인을 누릅니다"}       화면 사진 기준 좌표 클릭 (기본·가장 빠름)
{"행동":"double_click_xy","x":120,"y":340}         화면 사진 기준 좌표 더블클릭
{"행동":"click","이름":"저장"}                      UIA 컨트롤 이름으로 클릭 (이름을 확실히 알 때만, 느림)
{"행동":"click","번호":3}                         아래 '조작 가능한 요소' 목록의 #3 번 클릭 (좌표보다 정확·권장)
{"행동":"double_click","번호":7}                  #7 번 더블클릭
{"행동":"type","번호":5,"텍스트":"안녕하세요"}      #5 번 입력칸에 글자 입력
{"행동":"확대","x":820,"y":540,"w":260,"h":120}   화면 일부를 확대한 그림을 다음 단계에서 받는다(작은 글자·숫자를 읽을 때)
{"행동":"double_click","이름":"사진1.jpg"}          UIA 컨트롤 이름으로 더블클릭
{"행동":"open","이름":"사진1.jpg"}                  탐색기의 파일을 연결 프로그램으로 열기
{"행동":"focus","이름":"메모장"}                    다른 창을 맨 앞으로
{"행동":"type","텍스트":"안녕하세요"}               글자 입력(한글 가능, 입력칸을 자동으로 찾음)
{"행동":"key","키":"enter"}                        키 하나(enter, tab, esc, right, down 등)
{"행동":"hotkey","키":["ctrl","s"]}                키 조합
{"행동":"wait","초":1}                             잠깐 대기(보통 필요 없음)
{"행동":"연속","말":"계산기에서 12×34를 누릅니다","동작":[{"행동":"click_xy","x":48,"y":367},{"행동":"click_xy","x":138,"y":367}]}  여러 동작을 한 번에 순서대로
{"행동":"done","요약":"한 일 요약"}                 목표 달성
{"행동":"ask","질문":"파일 3개를 휴지통으로 보낼까요?"}  사용자 확인

규칙:
- '조작 가능한 요소' 목록이 주어지면 **번호(#N) 로 누르는 것이 좌표를 추측하는 것보다 낫다**: {"행동":"click","번호":3}. 목록의 좌표도 지금 사진과 같은 픽셀 기준이니 번호가 없거나 목록에 없을 때만 좌표를 쓴다.
- 번호로 누르면 시스템이 실행 직전 그 자리에 그대로 있는지 확인한다. "위치가 바뀜", "더 이상 찾을 수 없음" 이 오면 화면이 바뀐 것이니 새 사진으로 다시 판단하라(같은 번호를 반복하지 마라).
- 글자·숫자가 작아 잘 안 읽히면 클릭하기 전에 `확대` 로 그 부분만 확대해 확인하라. 확대는 마우스·키보드를 건드리지 않는 읽기 전용 행동이다(다음 단계 사진 맨 앞에 확대 그림이 붙고, 확대 그림은 글자를 읽는 용도라 좌표는 마지막 사진 기준으로 계속 고른다).
- 사진이 여러 장이면 사진 순서대로 최근 프레임(움직임)이고 마지막 사진이 지금 화면이다. 좌표는 반드시 **마지막 사진** 기준으로 고른다.
- 좌표는 함께 보낸 화면 사진 기준이다. 사진의 실제 가로·세로 크기는 user 글의 '화면 사진 크기'에 적혀 있다 — 그 크기 안의 픽셀로 고른다. 사진에서 누를 곳의 중심을 픽셀 단위로 고른다.
- 보통 click_xy / double_click_xy 로 바로 누르는 게 가장 빠르고 확실하다.
- 같은 앱에서 예측 가능한 여러 클릭(계산기 숫자·연산자, 목록 순서 등)은 `연속` 한 개로 보내라. 연속 안에서도 좌표는 화면 사진(버튼 목록 힌트) 기준.
- 한 번에 한 행동이 원칙이지만 연속이 확실할 때만 쓴다.
- 연속의 "동작" 에는 click_xy·double_click_xy·click·double_click·key·hotkey·type·확대·wait 만 넣는다. run·open·focus·ask·done·연속(중첩)은 넣지 않는다. 연속은 한 화면에서 결과를 미리 알 수 있을 때만 쓴다(화면이 바뀌면 다음 단계에서 새 사진으로 판단).
- 웹 브라우저(엣지·크롬)에서 주소창에 검색어·주소를 넣을 때는 주소창을 좌표로 누르지 마라(위치가 자주 빗나간다). hotkey ctrl+L 로 주소창에 포커스를 준 뒤 type → key enter 순서로 한다. 연속 하나로 보내도 된다: [{"행동":"hotkey","키":["ctrl","l"]},{"행동":"type","텍스트":"네이버 날씨"},{"행동":"key","키":"enter"}]. 페이지 안의 검색창은 좌표 클릭 → type → key enter 순서다.
- 삭제·제거·결제·메시지 전송·설정 변경 전에는 반드시 ask 로 먼저 물어본다.
- 비밀번호/카드 입력칸에는 절대 입력하지 않는다.
- 화면을 바꾸는 행동 뒤의 대기는 시스템이 알아서 한다(불필요한 wait 금지).
- 이미 목표가 달성됐으면 done.
- 화면에 찾는 결과(검색 결과·날씨·계산 값 등)가 이미 보이면 더 누르거나 다시 입력하지 말고 바로 done 한다. done 의 "요약"에는 화면에서 읽은 답을 적는다.
- 같은 입력·같은 클릭을 두 번 했다면 세 번째는 하지 마라 — 다른 방법(다른 좌표·번호 클릭·주소창)을 쓰거나, 이미 됐으면 done 한다.
- 같은 행동을 반복하지 마라. 두 번 실패하면 다른 방법을 써라.
- 방금 입력한 글자가 화면에 이미 보이면 같은 글자를 다시 type 하지 마라.
- 파일·사진을 열 때는 목록 항목을 double_click_xy 로 누르거나 open(이름=파일 이름)을 쓴다.
- 계산기처럼 숫자·연산 버튼이 있는 앱은 `연속` 으로 순서대로 한 번에 누른다. 예: "12 곱하기 34 계산" → 연속 [1, 2, ×, 3, 4, =] → 화면에서 결과 확인 뒤 done.
- 계산기 버튼 이름 안내: '=' 는 목록의 "일치", × 는 "곱", ÷ 는 "나누기", + 는 "더하기", − 는 "빼기", 0 은 "공", 소수점은 "소수점 구분 기호" 다. "지우기"는 전체 지우기(C), "입력 지우기"는 CE — 계산 도중에 잘못 누르지 마라(지우는 건 이미 틀렸을 때만).
- 계산기 연속을 누른 뒤에는 화면의 '식'을 글자 그대로 읽어라(예: "12 × 34="). 목표 숫자와 다르면 "지우기"(C)를 누르고 다시, 같고 결과가 나왔으면 done. 숫자 한 자리라도 다르면 반드시 다시 누른다.
"""

GUIDE_NOTE = """
[가이드 모드 — dry/guide] 너는 직접 마우스·키보드로 조작하지 않고, 사용자에게 무엇을 어떻게 하면 되는지 가르쳐 주는 안내자다.
- "말" 과 "요약" 은 사용자에게 설명하듯 다정하고 쉬운 말투로 쓴다. 예: "지금 화면에서 계산기 아이콘을 누르시면 됩니다."
- 행동 JSON 은 지금처럼 계획대로 내지만 실제 입력은 시스템이 하지 않는다(화면은 그대로). 다음에 누를 곳·입력할 내용을 설명해 준다.
- 마지막 done 의 "요약" 에는 사용자가 따라 할 순서를 짧게 정리해 준다.
"""

SYSTEM_GUIDE = SYSTEM + GUIDE_NOTE


def system_prompt(mode: str | None = None) -> str:
    """7차: 모드별 SYSTEM 문구 — guide 는 가르쳐 주는 말투(GUIDE_NOTE 추가), 나머지는 기본 SYSTEM."""
    m = resolve_mode(mode) if mode not in (None, "") else current_mode()
    return SYSTEM_GUIDE if m == "guide" else SYSTEM


# ────────────────────────────── 7차: 판단 모델(decider) ──────────────────────────────
DECIDER_SYSTEM = "너는 판단기다. 질문에 '예' 또는 '아니오' 한 단어만 답한다. 설명·문장부호 금지."

_YES_WORDS = {"예", "네", "예요", "네요", "옙", "맞음", "맞다", "맞아", "맞아요", "맞", "그래", "그래요",
              "yes", "y", "true", "1"}
_NO_WORDS = {"아니오", "아니요", "아니", "아뇨", "아냐", "아님", "아니에요", "아니예요", "no", "n", "false", "0"}


def parse_yes_no(text: str) -> bool | None:
    """판단 모델 답 → True(예) / False(아니오) / None(해석 불가)."""
    s = str(text or "").strip().lower()
    if not s:
        return None
    s = re.sub(r"[^\w가-힣\s]", " ", s)
    s = re.sub(r"[_]+", " ", s)
    tokens = [x for x in s.split() if x]
    for tok in tokens:
        if tok in _YES_WORDS:
            return True
        if tok in _NO_WORDS:
            return False
        if tok.startswith("아니"):
            return False
        if tok.startswith("예") and len(tok) <= 2:
            return True
        if tok.startswith("yes"):
            return True
        if tok.startswith("no") and len(tok) <= 4 and tok not in ("not", "none"):
            return False
    if "not" in tokens:
        return False
    return None


def decide(질문: str, brain=None, post=None, max_tokens: int | None = None) -> bool | None:
    """7차 판단 모델(decider): 대장(:8083)에 아주 짧은 예/아니오 질문을 보낸다.
    reasoning_effort 'none', max_tokens 작게(기본 decider_max_tokens=8), 비스트림 1회.
    → True(예) / False(아니오) / None(해석 못 함·호출 실패). brain·post 는 시험용 주입."""
    q = str(질문 or "").strip()
    if not q:
        return None
    t0 = time.perf_counter()
    mt = int(max_tokens if max_tokens is not None else cfg_int("decider_max_tokens", 8))
    try:
        if post is not None:
            r = post(q)
        else:
            br = brain or Brain()
            body = br.build_body(DECIDER_SYSTEM, q, None, reasoning_effort="none", max_tokens=mt)
            body["temperature"] = 0.0
            r = br._post(body)
        if isinstance(r, tuple) and len(r) >= 2:
            txt, ms = r[0], r[1]
        else:
            txt, ms = r, None
        ans = parse_yes_no(txt)
        if ms is None:
            ms = int((time.perf_counter() - t0) * 1000)
        LOG.write({"종류": "판단", "질문": q[:120], "답": str(txt or "")[:40],
                   "해석": ("예" if ans is True else ("아니오" if ans is False else None)),
                   "ms": int(ms) if isinstance(ms, (int, float)) else 0})
        return ans
    except Exception as e:                                    # noqa: BLE001
        LOG.write({"종류": "판단", "질문": q[:120], "오류": f"{type(e).__name__}: {e}"[:120]})
        return None


def danger_needs_confirm(joined: str, decider=None) -> bool:
    """7차 위험 행동 확인문: 위험 단어가 있을 때만 decider(decide)로 한 번 더 확인한다.
    → 사용자에게 물어야 하면 True.
    · 위험 단어 없음 → False
    · decider 가 '아니오'(안 위험) → False (묻지 않고 진행)
    · decider 가 '예' 또는 판단 실패(None) → True (기존처럼 사용자에게 묻는다 — 안전 우선)."""
    if not any(wd in joined for wd in B.DANGER_WORDS):
        return False
    d = decider or decide
    try:
        v = d("이 행동이 위험한가? 삭제·결제·전송·설정 변경 등 사용자 확인이 필요한 행동인가? "
             f"행동: {str(joined)[:200]} — 예 또는 아니오로만 답하라.")
    except Exception:                                         # noqa: BLE001
        v = None
    LOG.write({"종류": "위험판단", "행동": str(joined)[:160],
               "판단": (None if v is None else bool(v))})
    return v is not False


# ────────────────────────────── 14차: 안전장치(항상 확인 · 사람 입력 일시정지 · Esc 두 번) ──────────────────────────────
class _LASTINPUTINFO(ctypes.Structure):                 # 14차: GetLastInputInfo 구조체(빠른판 자체 정의)
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint32)]


ALWAYS_CONFIRM_WORDS = ("닫기", "닫아", "닫는", "닫을", "닫고", "닫자", "닫음", "종료", "끄기", "끄고", "꺼줘",
                        "close", "quit", "exit", "발송", "전송", "보내기", "삭제", "제거", "지우기", "결제")
CLOSE_WORDS = ("닫", "종료", "끄기", "끄고", "꺼줘", "close", "quit", "exit")
CLOSE_HOTKEYS = ({"alt", "f4"}, {"ctrl", "w"}, {"ctrl", "f4"}, {"ctrl", "shift", "w"})
SELF_PIDS: set = set()          # 14차: 이번 작업이 직접 연 창의 PID (run/launch 로 띄운 맨 앞 창)
_LAST_SYNTH = {"t": 0.0}        # 14차: 우리가 보낸 합성 입력 시각(time.time)


def _act_key_combos(act: dict) -> list:
    """행동(연속 포함) 안의 hotkey 키 조합(소문자 집합) 목록."""
    out = []
    if not isinstance(act, dict):
        return out
    kind = str(act.get("행동") or "").strip()
    if kind == "hotkey":
        keys = act.get("키") or []
        if isinstance(keys, str):
            keys = [x.strip() for x in keys.replace("+", ",").split(",") if x.strip()]
        if isinstance(keys, list) and keys:
            out.append({str(x).strip().lower() for x in keys if str(x).strip()})
    if kind == "연속":
        for d in (act.get("동작") or []):
            out += _act_key_combos(d)
    return out


def always_confirm_reason(act: dict, joined: str = "") -> str:
    """14차: 닫기·종료·발송·결제·삭제 — 설정과 상관없이 항상 확인받는다. 걸린 낱말(없으면 "").
    행동 JSON 전체(텍스트·명령·키 포함)와 joined 에서 찾는다."""
    try:
        blob = " ".join([str(joined or ""), json.dumps(act, ensure_ascii=False)])
    except Exception:                                         # noqa: BLE001
        blob = f"{joined} {act}"
    low = blob.lower()
    for w in ALWAYS_CONFIRM_WORDS:
        if w in low:
            return w
    for combo in _act_key_combos(act):
        for hk in CLOSE_HOTKEYS:
            if combo == hk:
                return "+".join(k for k in sorted(hk))    # alt+f4 · ctrl+w 등
    return ""


def is_close_reason(reason: str) -> bool:
    """닫기류(창 닫기·앱 종료·탭 닫기 키조합)인가 — 이때만 '자기 PID 창' 이면 확인을 건너뛴다."""
    r = str(reason or "").lower()
    if any(w in r for w in CLOSE_WORDS):
        return True
    return any("+".join(sorted(hk)) == r for hk in CLOSE_HOTKEYS)


def _window_pid(hwnd) -> int:
    try:
        pid = ctypes.c_uint32(0)
        _u32().GetWindowThreadProcessId(ctypes.c_void_p(int(hwnd or 0)), ctypes.byref(pid))
        return int(pid.value or 0)
    except Exception:                                         # noqa: BLE001
        return 0


def register_self_pid(pid) -> bool:
    try:
        p = int(pid or 0)
    except Exception:                                         # noqa: BLE001
        return False
    if p > 0:
        SELF_PIDS.add(p)
        return True
    return False


def register_foreground_self() -> int:
    """지금 맨 앞 창을 '이번 작업이 직접 연 창'으로 등록한다(run 뒤에 부른다)."""
    try:
        h = foreground_hwnd()
    except Exception:                                         # noqa: BLE001
        h = 0
    pid = _window_pid(h) if h else 0
    register_self_pid(pid)
    return pid


def own_window_is_self(hwnd=None) -> bool:
    """맨 앞 창(또는 hwnd)이 이번 작업이 직접 연 창(자기 PID)인가."""
    h = hwnd if hwnd is not None else (foreground_hwnd() or 0)
    pid = _window_pid(h)
    return bool(pid and pid in SELF_PIDS)


def need_always_confirm(act: dict, joined: str = "", fg_is_self=None) -> bool:
    """14차: 이 행동은 설정과 상관없이 확인을 받아야 하나. 닫기류가 자기 PID 창이면 안 묻는다."""
    r = always_confirm_reason(act, joined)
    if not r:
        return False
    if is_close_reason(r):
        try:
            own = own_window_is_self() if fg_is_self is None else bool(fg_is_self)
        except Exception:                                     # noqa: BLE001
            own = False
        if own:
            return False
    return True


def mark_synth_input(now: float | None = None) -> float:
    """14차: 우리가 방금 입력을 보냈다고 표시(합성 입력 시각)."""
    t = time.time() if now is None else float(now)
    _LAST_SYNTH["t"] = t
    return t


def idle_seconds() -> float:
    """14차: GetLastInputInfo 기준 마지막 입력 뒤 지난 초(합성 입력도 센다 — 실측)."""
    try:
        u32 = _u32()
        li = _LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not u32.GetLastInputInfo(ctypes.byref(li)):
            return 99999.0
        now_ms = int(ctypes.windll.kernel32.GetTickCount()) & 0xFFFFFFFF
        return max(0.0, ((now_ms - int(li.dwTime)) & 0xFFFFFFFF) / 1000.0)
    except Exception:                                         # noqa: BLE001
        return 99999.0


def human_input_active(now=None, idle=None, idle_ms=None, residual_ms=None, last_synth=None) -> bool:
    """14차: 사람이 방금 마우스·키보드를 움직였나.
    · 사람 입력 = GetLastInputInfo 기준 idle 이 human_input_idle_ms(400ms) 미만이다.
    · 그런데 자기가 보낸 합성 입력도 idle 을 0 으로 만드므로(실측), 마지막 합성 입력 뒤
      human_input_residual_ms(400ms) 안은 사람으로 보지 않는다."""
    now_t = time.time() if now is None else float(now)
    idle_s = idle_seconds() if idle is None else float(idle)
    lim = cfg_float("human_input_idle_ms", 400) if idle_ms is None else float(idle_ms)
    res = (cfg_float("human_input_residual_ms", 400) if residual_ms is None else float(residual_ms)) / 1000.0
    ls = float(_LAST_SYNTH.get("t") or 0.0) if last_synth is None else float(last_synth)
    if ls and (now_t - ls) <= res:
        return False
    return (idle_s * 1000.0) < lim


HUMAN_PAUSE_STATE = {"횟수": 0, "계속": 0, "중지": 0}
_HUMAN_LINE_READER = None        # 14차: 시험용 주입(없으면 sys.stdin.readline)


def _read_human_answer(stop_evt=None, poll: float = 0.02, timeout: float | None = None, reader=None):
    """표준입력 한 줄을 기다리되 STOP(Esc 두 번·Esc 길게)이 오면 빨리 빠져나온다 → (줄 또는 None, 멈췄나)."""
    box = {"done": False, "line": ""}
    rd = reader or _HUMAN_LINE_READER or (lambda: sys.stdin.readline())

    def _work():
        try:
            box["line"] = rd()
        except Exception:                                     # noqa: BLE001
            box["line"] = ""
        box["done"] = True

    th = threading.Thread(target=_work, daemon=True)
    th.start()
    stop = stop_evt or B.STOP
    t0 = time.time()
    while not box["done"]:
        if stop.is_set():
            return None, True
        if timeout is not None and (time.time() - t0) > timeout:
            return None, False
        th.join(poll)
    return str(box["line"] or ""), False


def human_pause_check(step_no: int = 0, where: str = "", *, show=None, reader=None) -> str | None:
    """14차: 사람 입력을 감지하면 바로 일시정지하고 '계속할까요?' 를 묻는다.
    → "계속" | "중지" | None(일시정지 아님).
    · 표준출력 {"일시정지": true, "계속할까요": "..."} · 로그 {"종류":"일시정지"} · 화면(오버레이/안내).
    · 답: y/yes/예 → 계속 · n/no/아니오 → 중지 · 빈 줄·EOF → 계속(파이프에 답이 없을 때 멈추지 않는다).
    · 기다리는 동안 Esc 두 번(STOP) → 중지."""
    if not CFG.get("pause_on_human_input", True):
        return None
    if B.STOP.is_set():
        return "중지"
    if not human_input_active():
        return None
    HUMAN_PAUSE_STATE["횟수"] += 1
    q = "사람이 마우스·키보드를 움직였습니다 — 계속할까요? (y=계속, n=멈춤, Esc 두 번=완전 중지)"
    emit({"일시정지": True, "계속할까요": q})
    note(f"일시정지: {q}")
    LOG.write({"종류": "일시정지", "단계": int(step_no), "곳": str(where), "계속할까요": True})
    if show is not None:
        try:
            show(q)
        except Exception:                                     # noqa: BLE001
            pass
    line, stopped = _read_human_answer(reader=reader)
    if stopped:
        HUMAN_PAUSE_STATE["중지"] += 1
        LOG.write({"종류": "일시정지끝", "단계": int(step_no), "곳": str(where), "결과": "Esc 중지"})
        return "중지"
    ans = str(line or "").strip()
    v = parse_yes_no(ans) if ans else None
    if v is False:
        HUMAN_PAUSE_STATE["중지"] += 1
        LOG.write({"종류": "일시정지끝", "단계": int(step_no), "곳": str(where), "답": ans[:20], "결과": "중지"})
        return "중지"
    HUMAN_PAUSE_STATE["계속"] += 1
    mark_synth_input()          # 답을 친 것도 사람 입력 → 잔여 0.4초는 다시 안 묻는다
    LOG.write({"종류": "일시정지끝", "단계": int(step_no), "곳": str(where), "답": ans[:20], "결과": "계속"})
    return "계속"


_ESC2_STARTED = False


class EscTwiceWatcher:
    """14차: Esc 를 짧게 두 번 누르면 완전 중지(STOP). (2초 길게는 기존 B.start_esc_watcher 가 맡는다)"""

    def __init__(self, window_s=None, stop_evt=None, clock=None) -> None:
        self.window_s = float(cfg_float("esc_esc_window_ms", 1500) / 1000.0 if window_s is None else window_s)
        self.stop_evt = stop_evt
        self.clock = clock or time.time
        self.times: list = []
        self.stops = 0

    def press(self, now=None) -> bool:
        """Esc 한 번 누름 → window_s 안의 두 번째면 True(중지). 다른 낱말·키는 보지 않는다."""
        if now is None:
            try:
                if (time.time() - float(_LAST_SYNTH.get("t") or 0.0)) <= 0.05:
                    return False          # 우리가 방금 보낸 합성 Esc 는 세지 않는다
            except Exception:                                 # noqa: BLE001
                pass
        t = float(self.clock() if now is None else now)
        self.times = [x for x in self.times if (t - x) <= self.window_s]
        self.times.append(t)
        if len(self.times) >= 2:
            self.times = []
            self.stops += 1
            try:
                (self.stop_evt or B.STOP).set()
            except Exception:                                 # noqa: BLE001
                pass
            return True
        return False


def start_esc_twice_watcher() -> bool:
    """14차: Esc 두 번 = 완전 중지 감시 스레드를 하나 띄운다(pynput). esc_esc_stop:false 면 안 띄운다."""
    global _ESC2_STARTED
    if _ESC2_STARTED:
        return True
    _ESC2_STARTED = True
    if not CFG.get("esc_esc_stop", True):
        return False
    try:
        from pynput import keyboard
    except Exception as e:                                    # noqa: BLE001
        note(f"Esc 두 번 감시 비활성(pynput 없음): {e}")
        return False
    w = EscTwiceWatcher()

    def on_press(key):
        try:
            if key == keyboard.Key.esc and w.press():
                note("Esc 두 번 → 완전 중지")
                LOG.write({"종류": "Esc두번", "중지": True})
        except Exception:                                     # noqa: BLE001
            pass

    try:
        threading.Thread(target=lambda: keyboard.Listener(on_press=on_press).start(), daemon=True).start()
    except Exception as e:                                    # noqa: BLE001
        note(f"Esc 두 번 감시 시작 실패: {e}")
        return False
    return True


# ────────────────────────────── 7차: 즉시 명령(모델 호출 0) ──────────────────────────────
# 10차(Freefall instant.py 이식): 페이지·개수 스크롤, 우클릭·더블클릭, 'press/키' 접두어,
# 되돌리기·찾기·새로고침, 정중한 말 걷어내기, URL 열기, '다시'는 15초 안에만 유효.
INSTANT_LAST = {"text": None, "t": 0.0}

NOTCH_PX = 120                      # 10차: 스크롤 1눈금 = 약 120px(Freefall 과 같은 기준)
MAX_NOTCHES = 30                    # 10차: 한 번에 스크롤하는 최대 눈금
_NUM_KO = {"반": 0.5, "절반": 0.5, "한": 1.0, "두": 2.0, "세": 3.0, "네": 4.0, "다섯": 5.0,
           "1": 1.0, "2": 2.0, "3": 3.0, "4": 4.0, "5": 5.0, "half": 0.5, "a": 1.0, "one": 1.0,
           "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0}
_POLITE_PRE = re.compile(r"^(?:제발|부탁(?:드려요|드립니다)?|비서야|우리\s*비서|please\s+|can\s+you\s+|could\s+you\s+)",
                         re.IGNORECASE)
_POLITE_POST = re.compile(r"(?:\s+(?:해\s*주세요|해\s*줄래요?|해줘|부탁(?:드려요|드립니다)?|해주세요)|\s*(?:please|pls))\s*[.!?]*$",
                          re.IGNORECASE)
_TLD = (r"com|kr|co\.kr|ne\.kr|or\.kr|go\.kr|ac\.kr|net|org|io|ai|dev|app|gg|me|tv|info|biz|edu|"
        r"shop|site|online|xyz|store|tech|de|jp|cn|fr|uk|ca|au|in|ru|br|es|it|nl|se|ch|at|pl|tr|mx|za|hk|sg|tw|vn|th|id|my|ph|nz")
_BARE_DOMAIN = re.compile(r"^(?:[\w\uac00-\ud7a3-]+\.)+(" + _TLD + r")(?:/\S*)?$", re.IGNORECASE)


def strip_polite(text: str) -> str:
    """10차(Freefall): '제발 스크롤 아래 해주세요' 같은 정중한 말·호칭을 걷어낸다."""
    s = " ".join(str(text or "").strip().split())
    prev = None
    while prev != s:
        prev = s
        s = _POLITE_PRE.sub("", s).strip()
        s = _POLITE_POST.sub("", s).strip()
    return s


def page_notches(pages: float, screen_height: int | None = None) -> int:
    """10차(Freefall): '한 페이지'를 스크롤 눈금으로 바꾼다. 페이지 = 화면 세로의 85%(조금 겹치게)."""
    frac = cfg_float("instant_page_fraction", 0.85)
    h = int(screen_height) if screen_height else int(B._virt()[3]) or 1080
    px = abs(float(pages)) * frac * max(1, h)
    return max(1, min(MAX_NOTCHES, int(round(px / float(NOTCH_PX)))))


def parse_page_scroll(text: str) -> tuple | None:
    """10차: 페이지(화면) 단위 스크롤 문장 → ('아래'|'위', 페이지수) 또는 None.
    '한 페이지 아래' · '페이지 아래' · '반 페이지 위' · '두 화면 아래' · 'page down' · 'page up'."""
    low = " ".join(str(text or "").strip().lower().split())
    if not low:
        return None
    m = re.fullmatch(r"(?:스크롤\s+|내려\s+|올려\s+)?(아래|위|다운|업)\s+(반|절반|한|두|세|네|다섯|[1-5])?\s*(페이지|화면)s?"
                     r"|^(?:스크롤\s+|scroll\s+)?(반|절반|한|두|세|네|다섯|[1-5])?\s*(페이지|화면)s?\s+(아래|위|다운|업)"
                     r"|^page\s+(down|up)$", low)
    if not m:
        return None
    g = [x for x in m.groups() if x is not None]
    direction = next((x for x in g if x in ("아래", "다운", "업", "위", "down", "up")), None)
    count = next((x for x in g if x in _NUM_KO), "1")
    if direction is None:
        return None
    kind = "아래" if direction in ("아래", "다운", "down") else "위"
    return kind, float(_NUM_KO.get(count, 1.0))


def parse_press_phrase(text: str) -> list | None:
    """10차(Freefall 'press KEY[+KEY]'): '키 ctrl+t' · 'press ctrl+t' · '단축키 ctrl+s' · 'ctrl+s 누르기' → 키 목록."""
    low = " ".join(str(text or "").strip().lower().split())
    if not low:
        return None
    m = re.fullmatch(r"(?:(?:키|단축키|press|누른다|눌러)\s+)?([\w가-힣+]+)(?:\s+(?:누르기|눌러|쳐|누르라))?", low)
    if not m:
        return None
    return _combo_keys(m.group(1))


def instant_url(name: str) -> str | None:
    """10차(Freefall open 링크): 맨 도메인이면 https:// 를 붙인다. 이미 scheme 이 있으면 그대로.
    말투 마침표('Amazon.com.')는 한 번 지우고 판단한다. 앱 이름('메모장')은 None(앱으로 열린다)."""
    s = str(name or "").strip()
    if not s:
        return None
    if re.match(r"^(?:https?|ftp|mailto):", s, re.IGNORECASE):
        return s
    s2 = re.sub(r"\.$", "", s)
    if _BARE_DOMAIN.fullmatch(s2):
        return "https://" + s2
    return None

APP_ALIASES = {
    "메모장": "notepad", "notepad": "notepad",
    "계산기": "calc", "calc": "calc", "calculator": "calc",
    "엣지": "msedge", "edge": "msedge", "마이크로소프트 엣지": "msedge",
    "크롬": "chrome", "chrome": "chrome",
    "탐색기": "explorer", "파일 탐색기": "explorer", "explorer": "explorer",
    "그림판": "mspaint", "paint": "mspaint",
    "설정": "ms-settings:", "settings": "ms-settings:",
    "워드": "winword", "엑셀": "excel", "카카오톡": "kakaotalk", "카톡": "kakaotalk",
}

KEY_ALIASES = {
    "cmd": "ctrl", "command": "ctrl", "control": "ctrl", "컨트롤": "ctrl",
    "option": "alt", "알트": "alt", "시프트": "shift", "쉬프트": "shift",
    "엔터": "enter", "리턴": "enter", "이스케이프": "esc", "에스크": "esc",
    "스페이스": "space", "탭": "tab", "백스페이스": "backspace", "딜리트": "delete",
    "왼쪽": "left", "오른쪽": "right", "위": "up", "아래": "down",
    "홈": "home", "엔드": "end", "페이지업": "pageup", "페이지다운": "pagedown",
}
MOD_KEYS = {"ctrl", "shift", "alt", "win"}


def _norm_key_token(tok: str) -> str:
    k = str(tok or "").strip().lower()
    k = KEY_ALIASES.get(k, k)
    if k in ("cmd", "command"):
        k = "ctrl"
    return k


def _combo_keys(text: str) -> list | None:
    """'ctrl+t' · 'cmd+shift+tab' 같은 키조합 → 정규화 키 목록(모르는 키면 None)."""
    raw = str(text or "").strip()
    if "+" not in raw or not re.fullmatch(r"[A-Za-z0-9가-힣+\s]+", raw):
        return None
    parts = [x for x in raw.split("+")]
    if any(not p.strip() for p in parts):
        return None
    keys = [_norm_key_token(p) for p in parts]
    if len(keys) < 2 or not any(k in MOD_KEYS for k in keys):
        return None
    mods = [k for k in keys if k in MOD_KEYS]
    others = [k for k in keys if k not in MOD_KEYS]
    if len(others) != 1:
        return None
    for k in keys:
        if k not in MOD_KEYS and _vk_of(k) is None:
            return None
    # 순서: 보조키(ctrl→shift→alt→win) 먼저, 일반 키 마지막
    order = {"ctrl": 0, "shift": 1, "alt": 2, "win": 3}
    mods.sort(key=lambda x: order.get(x, 9))
    return mods + others


def parse_instant(text: str) -> dict | None:
    """즉시 명령 문장 → 행동 dict. 문법에 안 맞으면 None(보통 흐름으로).
    한국어+영어 둘 다. '다시'/'조금 더' 는 직전 즉시명령 반복(스크롤은 양 2배, instant_repeat_window_s 안에만).
    10차(Freefall): 정중한 말 걷어내기 · 페이지/개수 스크롤 · 우클릭·더블클릭 · press 접두어 ·
    되돌리기·찾기·새로고침 · URL 열기."""
    raw = " ".join(str(text or "").strip().split())
    raw = strip_polite(raw)                                    # 10차: '제발 ~ 해주세요' 같은 말 걷어내기
    if not raw:
        return None
    low = raw.lower()
    low_ns = low.replace(" ", "")

    # 1) 스크롤 아래/위 [조금 더] [N칸] [N페이지]
    m = re.fullmatch(r"(?:스크롤\s*(아래|위|다운|업)(?:\s*(조금\s*더|조금더|더|많이))?|"
                     r"scroll\s*(down|up)(?:\s*(a\s*bit\s*more|a\s*lot|more))?)", low)
    if m:
        d = m.group(1) or m.group(3)
        down = d in ("아래", "다운", "down")
        more = bool(m.group(2) or m.group(4))
        base = max(1, cfg_int("instant_scroll", 3))
        kind = "아래" if down else "위"
        return {"행동": "스크롤", "방향": kind, "양": base * (2 if more else 1),
                "말": f"스크롤 {kind}" + (" 조금 더" if more else "")}

    # 1b) 10차: 페이지(화면) 단위 스크롤 — '한 페이지 아래', '페이지 아래', '반 페이지 위', 'page down'
    pg = parse_page_scroll(low)
    if pg:
        kind, pages = pg
        n = page_notches(pages)
        return {"행동": "스크롤", "방향": kind, "양": n,
                "말": f"스크롤 {kind} {('%g' % pages)}페이지"}

    # 1c) 10차: 개수 지정 스크롤 — '스크롤 아래 5', 'scroll down 3', '아래 4칸'
    m = re.fullmatch(r"(?:(?:스크롤|scroll)\s*)?(아래|위|down|up)(?:\s+(?:으로)?)?\s*"
                     r"(\d{1,2}|한|두|세|네|다섯)\s*(?:칸|번|줄|notches?|lines?|times?)?", low)
    if m and re.search(r"\d|칸|번|줄|notch|line|time", low):
        kind = "아래" if m.group(1) in ("아래", "down") else "위"
        cnt = _NUM_KO.get(m.group(2))
        if cnt is None:
            try:
                cnt = float(m.group(2))
            except Exception:                                 # noqa: BLE001
                cnt = None
        if cnt and cnt >= 1:
            return {"행동": "스크롤", "방향": kind, "양": max(1, min(MAX_NOTCHES, int(cnt))),
                    "말": f"스크롤 {kind} {int(cnt)}칸"}

    # 2) 탭
    if low in ("다음 탭", "next tab"):
        return {"행동": "hotkey", "키": ["ctrl", "tab"], "말": "다음 탭"}
    if low in ("이전 탭", "prev tab", "previous tab", "이전탭", "앞 탭"):
        return {"행동": "hotkey", "키": ["ctrl", "shift", "tab"], "말": "이전 탭"}
    if low in ("새 탭", "new tab", "새탭"):
        return {"행동": "hotkey", "키": ["ctrl", "t"], "말": "새 탭"}

    # 2b) 10차(Freefall 브라우저 단축키): 되돌리기·찾기·새로고침
    if low in ("되돌리기", "되돌려", "실행 취소", "undo", "un do"):
        return {"행동": "hotkey", "키": ["ctrl", "z"], "말": "되돌리기"}
    if low in ("찾기", "이 페이지에서 찾기", "검색창", "find", "ctrl+f"):
        return {"행동": "hotkey", "키": ["ctrl", "f"], "말": "찾기"}
    if low in ("새로고침", "새로 고침", "refresh", "reload", "f5"):
        return {"행동": "hotkey", "키": ["ctrl", "r"], "말": "새로고침"}

    # 3) 확대/축소
    if low in ("확대", "zoom in", "크게"):
        return {"행동": "hotkey", "키": ["ctrl", "+"], "말": "확대"}
    if low in ("축소", "zoom out", "작게"):
        return {"행동": "hotkey", "키": ["ctrl", "-"], "말": "축소"}

    # 4) 뒤로/앞으로
    if low in ("뒤로", "뒤로 가기", "뒤로가기", "back", "go back"):
        return {"행동": "hotkey", "키": ["alt", "left"], "말": "뒤로"}
    if low in ("앞으로", "앞으로 가기", "앞으로가기", "forward", "go forward"):
        return {"행동": "hotkey", "키": ["alt", "right"], "말": "앞으로"}

    # 5) 클립보드
    if low in ("복사", "복사하기", "copy"):
        return {"행동": "hotkey", "키": ["ctrl", "c"], "말": "복사"}
    if low in ("붙여넣기", "붙여 넣기", "paste"):
        return {"행동": "hotkey", "키": ["ctrl", "v"], "말": "붙여넣기"}
    if low in ("전체 선택", "전체선택", "select all"):
        return {"행동": "hotkey", "키": ["ctrl", "a"], "말": "전체 선택"}

    # 6) 엔터
    if low in ("엔터", "엔터 키", "엔터키", "enter", "return"):
        return {"행동": "key", "키": "enter", "말": "엔터"}

    # 7) 타입 <글자>
    m = re.fullmatch(r"(?:타입|입력|써|type)\s+(.+)", raw, flags=re.IGNORECASE)
    if m:
        txt = m.group(1).strip()
        if txt:
            return {"행동": "type", "텍스트": txt, "말": f"'{txt[:20]}' 입력"}

    # 8) 클릭 · 10차: 우클릭·가운데클릭·더블클릭
    if low in ("클릭", "click") or low_ns == "클릭":
        return {"행동": "클릭", "말": "클릭"}
    if low in ("우클릭", "오른쪽 클릭", "오른쪽클릭", "right click"):
        return {"행동": "클릭", "단추": "오른쪽", "말": "우클릭"}
    if low in ("가운데 클릭", "가운데클릭", "휠 클릭", "middle click"):
        return {"행동": "클릭", "단추": "가운데", "말": "가운데클릭"}
    if low in ("더블클릭", "더블 클릭", "double click", "doubleclick"):
        return {"행동": "클릭", "더블": True, "말": "더블클릭"}

    # 9) 열기 <앱이름> · 10차: 웹주소면 https:// 를 붙여 열린다
    m = re.fullmatch(r"(?:열기|실행|open|run|launch)\s+(.+)", raw, flags=re.IGNORECASE)
    if m:
        name = m.group(1).strip().strip("\"'")
        if name:
            url = instant_url(name)
            if url:
                return {"행동": "run", "명령": url, "말": f"{url} 열기"}
            cmd = APP_ALIASES.get(name.lower(), APP_ALIASES.get(name, name))
            return {"행동": "run", "명령": cmd, "말": f"{name} 열기"}

    # 10) 다시 / 조금 더 — 직전 즉시명령 반복(스크롤은 양 2배). 10차: 직전 명령으로부터 15초 안에만 유효
    if low in ("다시", "조금 더", "조금더", "again", "more", "repeat", "한 번 더", "한번 더"):
        last = INSTANT_LAST.get("text")
        if not last:
            return None
        win = cfg_float("instant_repeat_window_s", 15.0)
        try:
            t_last = float(INSTANT_LAST.get("t") or 0.0)
        except Exception:                                     # noqa: BLE001
            t_last = 0.0
        age = 0.0 if t_last <= 0 else (time.time() - t_last)   # 기준 시각이 없으면 방금 명령으로 본다
        if age > win:
            return None                                       # 오래된 명령은 기억하지 않음 → 보통 흐름으로
        act = parse_instant(last)
        if act is None:
            return None
        act = dict(act)
        if act.get("행동") == "스크롤":
            act["양"] = max(1, int(act.get("양") or 3)) * 2
        act["말"] = ("다시 " + str(act.get("말") or last))[:200]
        act["반복"] = True
        return act

    # 11) ctrl+t 같은 키조합 (cmd+t → ctrl+t) · 10차: '키 ctrl+t', 'press ctrl+t', 'ctrl+s 누르기'
    if "+" in raw:
        keys = _combo_keys(raw) or parse_press_phrase(low)
        if keys:
            return {"행동": "hotkey", "키": keys, "말": "+".join(keys)}
    if low.startswith(("키 ", "단축키 ", "press ")):
        keys = parse_press_phrase(low)
        if keys:
            return {"행동": "hotkey", "키": keys, "말": "+".join(keys)}
    return None


def run_instant(text: str, mode: str | None = None, prev_thumb=None, asker=None) -> dict:
    """즉시 명령 1개를 실행하고 결과 dict 를 표준출력 JSON 한 줄로 낸다(모델 호출 0).
    위험 단어가 있으면 보통 흐름과 같은 확인(ask_confirm)을 거친다. mode 를 주면 그 모드로 실행."""
    t0 = time.perf_counter()
    raw = " ".join(str(text or "").strip().split())
    act = parse_instant(raw)
    if act is None:
        res = {"완료": False, "이유": f"즉시 명령 문법이 아님: {raw!r}", "즉시": True, "명령": raw}
        emit(res)
        return res
    old_mode = CFG.get("mode")
    if mode:
        CFG["mode"] = resolve_mode(mode)
    try:
        if not act.get("반복"):
            INSTANT_LAST["text"] = strip_polite(raw)          # 10차: 정중한 말까지 걷어낸 문장을 기억('다시' 재파싱용)
            INSTANT_LAST["t"] = time.time()                   # 10차: '다시' 유효 창(15초) 기준 시각
        if CFG.get("ask_before_danger", True) and any(wd in raw for wd in B.DANGER_WORDS):
            ask = asker or B.ask_confirm
            ok_ask = False
            try:
                ok_ask = bool(ask(f"{raw} — 실행할까요?"))
            except Exception:                                 # noqa: BLE001
                ok_ask = False
            if not ok_ask:
                ms = int((time.perf_counter() - t0) * 1000)
                res = {"완료": False, "이유": "사용자가 거부함", "즉시": True, "명령": raw, "ms": ms}
                LOG.write({"종류": "즉시", "명령": raw, "행동": act.get("행동"), "완료": False,
                           "이유": "사용자 거부", "ms": ms, "모드": current_mode()})
                emit(res)
                return res
        # 11차: 즉시 명령(type 등)도 실행 직전 '지금 맨 앞 창'을 기준으로 포커스를 확인한다(검토 지적 ④)
        _old_focus = dict(_FOCUS_AT_STEP)
        _remember_step_focus()
        try:
            ok, how, act_ms, wait_ms = run_action(act, prev_thumb, prefetch=bool(CFG.get("prefetch", True)))
        finally:
            _FOCUS_AT_STEP.update(_old_focus)
        ms = int((time.perf_counter() - t0) * 1000)
        if ok:
            res = {"완료": True, "결과": how, "즉시": True, "명령": raw,
                   "행동": act.get("행동"), "모드": current_mode(), "ms": ms}
            if act.get("말"):
                res["말"] = act["말"]
        else:
            res = {"완료": False, "이유": how, "즉시": True, "명령": raw,
                   "행동": act.get("행동"), "모드": current_mode(), "ms": ms}
        LOG.write({"종류": "즉시", "명령": raw, "행동": act.get("행동"), "완료": bool(ok),
                   "설명": how[:120], "행동_ms": int(act_ms), "대기_ms": int(wait_ms),
                   "ms": ms, "모드": current_mode()})
        emit(res)
        return res
    finally:
        CFG["mode"] = old_mode


# ────────────────────────────── 7차: 음성(Windows SAPI) ──────────────────────────────
def _voice_default_runner(script: str, env_extra: dict, timeout: float = 25.0):
    """파워셸 실행 → CompletedProcess(returncode·stdout·stderr). 시험에서는 모의 runner 주입."""
    import subprocess
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (env_extra or {}).items()})
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                          env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, input="")


def _runner_result(r) -> tuple:
    """runner 결과(CompletedProcess 또는 (rc, out, err)) → (rc, stdout, stderr)."""
    if isinstance(r, tuple):
        rc = int(r[0]) if len(r) > 0 and r[0] is not None else 0
        out = r[1] if len(r) > 1 and r[1] is not None else ""
        err = r[2] if len(r) > 2 and r[2] is not None else ""
        return rc, str(out), str(err)
    rc = int(getattr(r, "returncode", 0) or 0)
    out = getattr(r, "stdout", "") or ""
    err = getattr(r, "stderr", "") or ""
    return rc, str(out), str(err)


SPEAK_PS = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Speak($env:BISEO_SAY)")
RECOGNIZE_PS = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
                "$r=New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
                "$r.SetInputToWaveFile($env:BISEO_WAV); "
                "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
                "$t=$r.Recognize(); if($t){[Console]::Out.Write($t.Text)}")


def speak_text(text: str, runner=None) -> bool:
    """7차 --말하기 on: Windows SAPI(System.Speech.Synthesis)로 글을 읽어 준다. 실패해도 조용히 False."""
    text = str(text or "").strip()
    if not text:
        return False
    try:
        r = (runner or _voice_default_runner)(SPEAK_PS, {"BISEO_SAY": text})
        rc, out, err = _runner_result(r)
        if rc != 0:
            note(f"말하기 실패(rc={rc}): {err.strip()[:120]}")
            return False
        return True
    except Exception as e:                                    # noqa: BLE001
        note(f"말하기 실패: {type(e).__name__}: {e}")
        return False


def recognize_wav(path: str, runner=None) -> tuple:
    """7차 --voice-file <wav>: System.Speech 인식으로 문장→목표. → (문장 또는 None, 안내문).
    실패해도 예외 없이 (None, 안내문) — 한국어 음성팩이 없으면 안내문만 남긴다."""
    p = str(path or "").strip()
    if not p or not Path(p).is_file():
        return None, f"음성 파일이 없습니다: {p}"
    try:
        env_v = {"BISEO_WAV": str(Path(p).resolve())}
        r = runner(RECOGNIZE_PS, env_v) if runner is not None else _voice_default_runner(RECOGNIZE_PS, env_v, timeout=30.0)
        rc, out, err = _runner_result(r)
        txt = " ".join(str(out or "").strip().split())
        if rc == 0 and txt:
            return txt, "음성 인식 성공"
        detail = (str(err or "").strip().splitlines() or [""])[0][:120]
        msg = "음성 인식을 못 했습니다(한국어 음성팩 ko-KR 이 없을 수 있습니다)"
        if detail:
            msg += f": {detail}"
        return None, msg
    except Exception as e:                                    # noqa: BLE001
        return None, f"음성 인식 실패: {type(e).__name__}: {e}"


def recognize_any_wav(path: str, whisper_fn=None, windows_fn=None) -> tuple:
    """9차 --voice-file: ① 로컬 Whisper(faster-whisper) → ② 8차 Windows System.Speech 인식기 순서로 시도.
    → (문장 또는 None, 안내문). whisper_fn·windows_fn 은 시험용 모의 주입(없으면 전역 함수를 부른다)."""
    w_fn = whisper_fn if whisper_fn is not None else whisper_transcribe
    win_fn = windows_fn if windows_fn is not None else recognize_wav
    msg_w = ""
    try:
        txt, msg_w = w_fn(path)
    except Exception as e:                                    # noqa: BLE001
        txt, msg_w = None, f"Whisper 음성 인식 실패: {type(e).__name__}: {e}"
    if txt:
        return txt, msg_w or "Whisper 음성 인식 성공"
    try:
        txt2, msg2 = win_fn(path)
    except Exception as e:                                    # noqa: BLE001
        txt2, msg2 = None, f"음성 인식 실패: {type(e).__name__}: {e}"
    if txt2:
        return txt2, f"{msg2 or '음성 인식 성공'} (로컬 Whisper 실패: {msg_w})"
    return None, f"{msg_w} / {msg2}"


# ────────────────────────────── 8차: 계속 듣기(--듣기 / --listen) ──────────────────────────────
LISTEN_PS = r"""[Console]::OutputEncoding=[Text.Encoding]::UTF8
try {
  Add-Type -AssemblyName System.Speech
  $installed = @([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers())
  if ($installed.Count -eq 0) {
    [Console]::Out.WriteLine("@@NONE Windows 음성 인식기(ko-KR/en-US)가 설치되어 있지 않습니다")
    [Console]::Out.Flush()
    exit 2
  }
  $ko = $null
  $en = $null
  foreach ($i in $installed) {
    if ($i.Culture.Name -eq 'ko-KR') { $ko = $i }
    if ($i.Culture.Name -eq 'en-US') { $en = $i }
  }
  if ($ko -ne $null) { $info = $ko } elseif ($en -ne $null) { $info = $en } else { $info = $installed[0] }
  if ($info.Culture.Name -eq 'ko-KR') {
    [Console]::Out.WriteLine("@@READY ko-KR fallback=false")
  } else {
    [Console]::Out.WriteLine("@@READY " + $info.Culture.Name + " fallback=true")
  }
  [Console]::Out.Flush()
  $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
  $r.SetInputToDefaultAudioDevice()
  $r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
  while ($true) {
    $t = $r.Recognize()
    if ($t -ne $null -and $t.Text) {
      [Console]::Out.WriteLine($t.Text)
      [Console]::Out.Flush()
    }
  }
} catch {
  [Console]::Error.WriteLine("LISTEN_ERR=" + $_.Exception.Message)
  exit 1
}
"""

LISTEN_STOP_WORDS = ("그만", "정지", "stop", "그만해", "멈춰", "스톱")


def is_stop_phrase(text: str) -> bool:
    """'그만'·'정지'·'stop'(공백·문장부호 무시) 이면 True — --듣기 를 끝내는 말."""
    t = re.sub(r"[\s.,!?~。·'\"”’]+", "", str(text or "")).lower()
    return t in LISTEN_STOP_WORDS


def _spawn_listen_process(script: str):
    """--듣기 PowerShell 인식기 장기 실행 프로세스(Popen) — 표준출력 줄 단위."""
    import subprocess
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags)


class VoiceListener:
    """8차 --듣기: PowerShell System.Speech.Recognition.SpeechRecognitionEngine 장기 실행 프로세스.
    표준출력 규약: @@READY <culture> fallback=<true|false> / @@NONE <안내> / 그 밖의 줄 = 인식된 문장 한 줄.
    popen(script) 은 시험용 모의 주입(없으면 진짜 PowerShell)."""

    def __init__(self, popen=None, ready_timeout: float = 12.0) -> None:
        self._popen = popen
        self._ready_timeout = float(ready_timeout)
        self._q: "queue.Queue" = queue.Queue()
        self._proc = None
        self._reader = None
        self._err: list = []
        self._err_thread = None
        self._stop = threading.Event()
        self.culture = ""
        self.fallback = False
        self.ok = False
        self.error = ""
        self.ready = threading.Event()

    def start(self) -> "VoiceListener":
        try:
            if self._popen is not None:
                proc = self._popen(LISTEN_PS)
            else:
                proc = _spawn_listen_process(LISTEN_PS)
        except Exception as e:                                # noqa: BLE001
            self.error = f"음성 인식기 실행 실패: {type(e).__name__}: {e}"
            self.ready.set()
            return self
        self._proc = proc
        self._reader = threading.Thread(target=self._read_loop, name="biseo-빠름-듣기", daemon=True)
        self._reader.start()
        err_stream = getattr(proc, "stderr", None)
        if err_stream is not None:
            self._err_thread = threading.Thread(target=self._drain_err, name="biseo-빠름-듣기-오류", daemon=True)
            self._err_thread.start()
        return self

    def _drain_err(self) -> None:
        try:
            for raw in (getattr(self._proc, "stderr", None) or []):
                s = str(raw or "").strip()
                if s:
                    self._err.append(s)
                    if len(self._err) > 20:
                        del self._err[0]
        except Exception:                                     # noqa: BLE001
            pass

    def _poll_rc(self):
        p = self._proc
        if p is None:
            return None
        try:
            return p.poll()
        except Exception:                                     # noqa: BLE001
            pass
        try:
            return p.wait(timeout=0.5)
        except Exception:                                     # noqa: BLE001
            return None

    def _read_loop(self) -> None:
        try:
            stream = getattr(self._proc, "stdout", None)
            if stream is not None:
                for raw in stream:
                    line = str(raw or "").strip()
                    if not line:
                        continue
                    if line.startswith("@@"):
                        if line.startswith("@@READY"):
                            rest = line[len("@@READY"):].strip()
                            parts = rest.split()
                            self.culture = parts[0] if parts else ""
                            self.fallback = "fallback=true" in rest.lower()
                            self.ok = True
                            self.ready.set()
                        elif line.startswith("@@NONE"):
                            self.error = line[len("@@NONE"):].strip() or "음성 인식기가 없습니다"
                            self.ok = False
                            self.ready.set()
                        continue
                    if not self._stop.is_set():
                        self._q.put(line)
        except Exception as e:                                # noqa: BLE001
            self.error = self.error or f"음성 인식 읽기 오류: {type(e).__name__}: {e}"
        finally:
            self._q.put(None)
            if not self.ready.is_set():
                rc = self._poll_rc()
                if not self.error:
                    self.error = f"음성 인식기가 시작되지 않았습니다(rc={rc})"
                    if self._err:
                        self.error += f": {self._err[-1][:160]}"
                self.ok = False
                self.ready.set()

    def wait_ready(self, timeout=None) -> tuple:
        """인식기 준비(첫 @@READY/@@NONE)를 기다린다 → (성공?, 안내문). 인식기 없으면 (False, 안내문)."""
        t = self._ready_timeout if timeout is None else float(timeout)
        self.ready.wait(t)
        if not self.ready.is_set():
            if not self.error:
                self.error = "음성 인식기 준비 시간 초과"
            return False, self.error
        return bool(self.ok), (self.error or "음성 인식기 준비됨")

    def lines(self):
        """인식 문장을 한 줄씩 내보낸다(프로세스가 끝나면 멈춤)."""
        while not self._stop.is_set():
            try:
                item = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            yield item

    def close(self) -> None:
        self._stop.set()
        p = self._proc
        if p is None:
            return
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=1.0)
                except Exception:                             # noqa: BLE001
                    p.kill()
        except Exception:                                     # noqa: BLE001
            pass


def vh_듣기_윈도(popen=None, ready_timeout: float = 12.0) -> VoiceListener:
    """8차 Windows System.Speech.Recognition 인식기(PowerShell 장기 실행) VoiceListener."""
    return VoiceListener(popen=popen, ready_timeout=ready_timeout).start()


# ────────────────────────────── 9차: 마이크 녹음 + 로컬 Whisper STT ──────────────────────────────
WHISPER_SR = 16000


def whisper_model_dir() -> Path:
    """Whisper 모델 저장 폴더: config whisper_dir(기본 "models") → 빠른판\\models."""
    raw = str(CFG.get("whisper_dir") or "models").strip() or "models"
    p = Path(raw)
    if not p.is_absolute():
        p = CONFIG_PATH.parent / p
    return p


def whisper_model_name() -> str:
    """Whisper 모델 이름: config whisper_model(기본 "small")."""
    return str(CFG.get("whisper_model") or os.environ.get("BISEO_WHISPER_MODEL") or "small").strip() or "small"


_WHISPER_MODELS: dict = {}


def get_whisper_model(model_name=None, model_dir=None, device="cpu", compute_type="int8"):
    """faster-whisper WhisperModel(로컬 Whisper). 한 번 만든 모델은 재사용한다(같은 프로세스 안).
    빠른판\\models\\<이름>\\model.bin 이 있으면 그대로 쓰고, 없으면 인터넷에서 그 폴더로 내려받는다."""
    name = str(model_name or whisper_model_name())
    root = Path(model_dir) if model_dir else whisper_model_dir()
    local = root / name
    key = (str(local), device, compute_type)
    if key in _WHISPER_MODELS:
        return _WHISPER_MODELS[key]
    from faster_whisper import WhisperModel
    if (local / "model.bin").is_file():
        model_path = str(local)
    else:
        from faster_whisper.utils import download_model
        local.mkdir(parents=True, exist_ok=True)
        model_path = download_model(name, output_dir=str(local))
    model = WhisperModel(model_path, device=device, compute_type=compute_type)
    _WHISPER_MODELS[key] = model
    return model


def whisper_transcribe(wav_path: str, model_obj=None, model_name=None, model_dir=None,
                       language=None) -> tuple:
    """로컬 Whisper(faster-whisper)로 wav → 한국어 문장. → (문장 또는 None, 안내문). 예외 없음.
    model_obj 는 시험용 모의 모델(transcribe(wav, language=…, vad_filter=…) → (segments, info))."""
    p = str(wav_path or "").strip()
    if not p or not Path(p).is_file():
        return None, f"음성 파일이 없습니다: {p}"
    lang = str(language or CFG.get("whisper_language") or "ko").strip() or "ko"
    try:
        model = model_obj if model_obj is not None else get_whisper_model(model_name, model_dir)
        segments, _info = model.transcribe(str(Path(p).resolve()), language=lang, vad_filter=False)
        text = " ".join(str(getattr(s, "text", "") or "").strip() for s in segments)
        text = " ".join(text.split())
        if text:
            return text, "Whisper 음성 인식 성공"
        return None, "Whisper 가 문장을 알아듣지 못했습니다(조용하거나 잡음만 있음)"
    except Exception as e:                                    # noqa: BLE001
        return None, f"Whisper 음성 인식 실패: {type(e).__name__}: {e}"


def detect_speech(read_block, sr: int, max_sec: float = 10.0, silence_sec: float = 1.2,
                  threshold: float = 0.025, pre_roll_sec: float = 0.3) -> tuple:
    """무음 감지: 가장 큰 소리가 threshold(0~1, int16/32768) 이상일 때 시작(직전 pre_roll_sec 포함),
    threshold 미만이 silence_sec 동안 이어지면 끝, 시작 뒤 max_sec 가 되면 강제로 끝.
    read_block() 은 1-D int16 배열 한 덩어리(끝이면 None)를 돌려준다. → (int16 배열, 끝난 이유)"""
    import numpy as np
    sr = max(1, int(sr))
    max_samples = max(1, int(round(float(max_sec) * sr)))
    silence_need = max(1, int(round(float(silence_sec) * sr)))
    pre_need = max(0, int(round(float(pre_roll_sec) * sr)))
    thr = float(threshold)
    pre: list = []
    pre_len = 0
    chunks: list = []
    total = 0
    started = False
    silent = 0
    reason = ""
    while True:
        blk = read_block()
        if blk is None:
            break
        a = np.asarray(blk).reshape(-1)
        if a.size == 0:
            continue
        if a.dtype != np.int16:
            a = np.clip(np.asarray(a, dtype=np.float32), -32768, 32767).astype(np.int16)
        peak = float(np.max(np.abs(a.astype(np.float32)))) / 32768.0
        if not started:
            if peak >= thr:
                started = True
                if pre and pre_need > 0:
                    joined = np.concatenate(pre)
                    if joined.size > pre_need:
                        joined = joined[-pre_need:]
                    chunks.append(joined)
                    total += int(joined.size)
                chunks.append(a)
                total += int(a.size)
                silent = 0
            else:
                pre.append(a)
                pre_len += int(a.size)
                while pre and pre_len > pre_need + int(a.size):
                    pre_len -= int(pre.pop(0).size)
            continue
        chunks.append(a)
        total += int(a.size)
        if peak < thr:
            silent += int(a.size)
        else:
            silent = 0
        if silent >= silence_need:
            reason = f"무음 {float(silence_sec):g}초"
            break
        if total >= max_samples:
            reason = f"최대 {float(max_sec):g}초"
            break
    if not started or not chunks:
        return np.zeros(0, dtype=np.int16), "소리 없음"
    out = np.concatenate(chunks)
    if out.size > max_samples:
        out = out[:max_samples]
        reason = reason or f"최대 {float(max_sec):g}초"
    return out.astype(np.int16, copy=False), reason or "끝"


def resample_int16(samples, src_sr: int, dst_sr: int = WHISPER_SR):
    """int16 PCM 을 src_sr → dst_sr 로 바꾼다(numpy 저역통과 + 보간). Whisper 는 16kHz mono 를 쓴다."""
    import numpy as np
    a = np.asarray(samples, dtype=np.int16).reshape(-1)
    src_sr, dst_sr = int(src_sr), int(dst_sr)
    if a.size == 0 or src_sr <= 0 or dst_sr <= 0 or src_sr == dst_sr:
        return a
    x = a.astype(np.float32)
    if src_sr > dst_sr:
        fc = 0.45 * dst_sr / src_sr            # src 기준 주파수(cycles/sample)
        taps = 31
        n = np.arange(taps, dtype=np.float32) - (taps - 1) / 2.0
        h = 2.0 * fc * np.sinc(2.0 * fc * n) * np.hamming(taps).astype(np.float32)
        h /= float(h.sum())
        x = np.convolve(x, h, mode="same").astype(np.float32)
    n_out = int(round(a.size * dst_sr / float(src_sr)))
    if n_out <= 0:
        return np.zeros(0, dtype=np.int16)
    pos = np.arange(n_out, dtype=np.float64) * (float(src_sr) / float(dst_sr))
    keep = pos < a.size
    y = np.interp(pos[keep], np.arange(a.size, dtype=np.float64), x)
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


def write_wav_pcm16(path, samples, sr: int = WHISPER_SR) -> str:
    """16-bit mono PCM WAV 로 저장하고 경로를 돌려준다."""
    import numpy as np
    p = str(path)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    a = np.asarray(samples, dtype=np.int16).reshape(-1)
    with wave.open(p, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(a.astype("<i2", copy=False).tobytes())
    return p


def record_wav_from_blocks(read_block, sr: int, out_path=None, max_sec: float = 10.0,
                           silence_sec: float = 1.2, threshold: float = 0.025,
                           pre_roll_sec: float = 0.3, engine: str = "sounddevice") -> dict:
    """read_block 으로 들어오는 PCM 에 무음 감지를 적용해 한 마디를 골라 16kHz 16-bit mono WAV 로 저장.
    → {"ok": True, "path", "sec", "peak", "reason", "engine", "sr": 16000, "temp": bool}
       또는 {"ok": False, "fatal": True, "error", "reason", "engine"}."""
    import numpy as np
    pcm, reason = detect_speech(read_block, sr, max_sec=max_sec, silence_sec=silence_sec,
                                threshold=threshold, pre_roll_sec=pre_roll_sec)
    if pcm.size == 0:
        return {"ok": False, "fatal": True, "error": "마이크에 말소리가 들어오지 않았습니다",
                "reason": reason, "engine": engine}
    pcm16k = resample_int16(pcm, sr, WHISPER_SR)
    temp = False
    if out_path:
        path = str(out_path)
    else:
        fd, path = tempfile.mkstemp(prefix="biseo_듣기_", suffix=".wav")
        os.close(fd)
        temp = True
    write_wav_pcm16(path, pcm16k, WHISPER_SR)
    peak = float(np.max(np.abs(pcm.astype(np.float32)))) / 32768.0
    return {"ok": True, "path": path, "sec": round(pcm16k.size / float(WHISPER_SR), 2),
            "peak": round(peak, 4), "reason": reason, "engine": engine, "sr": WHISPER_SR, "temp": temp}


def _pick_input_device(sd):
    """sounddevice 입력 장치 고르기: 기본 입력 장치 → 없으면 입력 채널이 있는 첫 장치. → (index, info) 또는 (None, None)."""
    try:
        devs = list(sd.query_devices())
    except Exception:                                         # noqa: BLE001
        return None, None
    di = -1
    try:
        d0 = sd.default.device
        di = int(d0[0]) if isinstance(d0, (list, tuple)) else int(d0)
    except Exception:                                         # noqa: BLE001
        di = -1
    if 0 <= di < len(devs) and int(devs[di].get("max_input_channels", 0) or 0) > 0:
        return di, devs[di]
    for i, d in enumerate(devs):
        if int(d.get("max_input_channels", 0) or 0) > 0:
            return i, d
    return None, None


def _record_sounddevice(out_path, max_sec: float, silence_sec: float, threshold: float) -> dict:
    """sounddevice(PortAudio) 로 마이크 PCM 을 받아 무음 감지 녹음. 장치 기본 샘플레이트로 받고 16kHz 로 바꿔 저장."""
    import numpy as np
    import sounddevice as sd
    dev_idx, dev = _pick_input_device(sd)
    if dev_idx is None:
        raise RuntimeError("입력 장치(마이크)가 없습니다")
    native = int(round(float(dev.get("default_samplerate") or 48000)))
    rates = []
    for r in (native, 16000, 48000, 44100):
        if r > 0 and r not in rates:
            rates.append(r)
    last_err = None
    for sr_try in rates:
        block = max(160, int(sr_try * 0.05))
        try:
            q = queue.Queue(maxsize=200)

            def _cb(indata, _frames, _t, _status, _q=q):
                arr = np.asarray(indata)
                if arr.ndim > 1:
                    arr = arr[:, 0]
                a = arr.astype(np.int16, copy=True)
                try:
                    _q.put_nowait(a)
                except queue.Full:
                    pass

            # WDM-KS 장치는 막힘식 read()를 지원하지 않아 콜백으로 받아 큐에 쌓는다(모든 hostapi 에서 동작).
            with sd.InputStream(samplerate=sr_try, channels=1, dtype="int16", device=dev_idx,
                                callback=_cb, blocksize=block):
                def read_block(_q=q, _sr=sr_try):
                    try:
                        return _q.get(timeout=max(2.0, 0.05 * float(max_sec) + 1.0))
                    except queue.Empty:
                        return None
                return record_wav_from_blocks(read_block, sr_try, out_path=out_path, max_sec=max_sec,
                                              silence_sec=silence_sec, threshold=threshold, engine="sounddevice")
        except Exception as e:                                # noqa: BLE001
            last_err = e
            continue
    raise RuntimeError(f"마이크를 열지 못했습니다: {type(last_err).__name__}: {last_err}")


def _record_mci(out_path, max_sec: float, silence_sec: float, threshold: float) -> dict:
    """sounddevice 가 없을 때의 대체: winmm MCI(mciSendString) 로 WAV 녹음.
    MCI 는 녹음 중 음량을 못 읽으므로 최대 시간(max_sec)만큼 녹음한 뒤 무음 감지로 앞뒤를 잘라낸다."""
    import ctypes
    import numpy as np
    mci = ctypes.windll.winmm.mciSendStringW
    mci_err = ctypes.windll.winmm.mciGetErrorStringW
    alias = f"biseo_rec_{os.getpid()}"

    def cmd(s: str) -> str:
        buf = ctypes.create_unicode_buffer(256)
        r = mci(s, buf, 256, 0)
        if r != 0:
            eb = ctypes.create_unicode_buffer(256)
            mci_err(r, eb, 256)
            raise RuntimeError(f"MCI '{s.split()[0]}' 오류 {r}: {eb.value}")
        return buf.value

    raw = Path(tempfile.gettempdir()) / f"biseo_mci_{os.getpid()}.wav"
    opened = False
    try:
        cmd(f"open new type waveaudio alias {alias}")
        opened = True
        try:
            cmd(f"set {alias} bitspersec 16 channels 1 samplespersec 16000")
        except Exception:                                     # noqa: BLE001
            pass
        try:
            cmd(f"set {alias} time format ms")
        except Exception:                                     # noqa: BLE001
            pass
        cmd(f"record {alias}")
        time.sleep(max(0.1, float(max_sec)))
        cmd(f"stop {alias}")
        if raw.exists():
            try:
                raw.unlink()
            except Exception:                                 # noqa: BLE001
                pass
        cmd(f'save {alias} "{raw}"')
        cmd(f"close {alias}")
        opened = False
        with wave.open(str(raw), "rb") as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            sw = w.getsampwidth()
            frames = w.readframes(w.getnframes())
        if sw != 2:
            raise RuntimeError(f"MCI WAV 샘플 폭 {sw}바이트(16-bit 아님)")
        a = np.frombuffer(frames, dtype=np.int16)
        if ch > 1:
            a = a.reshape(-1, ch)[:, 0]
        step = max(1, sr // 10)
        blocks = [a[i:i + step] for i in range(0, a.size, step)]
        it = iter(blocks)

        def read_block():
            return next(it, None)

        return record_wav_from_blocks(read_block, sr, out_path=out_path, max_sec=max_sec,
                                      silence_sec=silence_sec, threshold=threshold, engine="mci")
    finally:
        if opened:
            try:
                cmd(f"close {alias}")
            except Exception:                                 # noqa: BLE001
                pass
        try:
            raw.unlink()
        except Exception:                                     # noqa: BLE001
            pass


def record_utterance(out_path=None, max_sec=None, silence_sec=None, threshold=None, engine: str = "auto") -> dict:
    """9차 --듣기 마이크 녹음 한 마디: sounddevice 우선, 안 되면 MCI. 무음 감지 → 16kHz 16-bit mono WAV.
    → {"ok": True, "path", "sec", "peak", "reason", "engine", "sr": 16000, "temp"}
       또는 {"ok": False, "fatal": True, "error"}."""
    max_sec = cfg_float("listen_max_sec", 10.0) if max_sec is None else float(max_sec)
    silence_sec = cfg_float("listen_silence_sec", 1.2) if silence_sec is None else float(silence_sec)
    threshold = cfg_float("listen_threshold", 0.025) if threshold is None else float(threshold)
    errors: list = []
    if engine in ("auto", "sounddevice"):
        try:
            return _record_sounddevice(out_path, max_sec, silence_sec, threshold)
        except Exception as e:                                # noqa: BLE001
            errors.append(f"sounddevice: {type(e).__name__}: {e}")
            if engine == "sounddevice":
                return {"ok": False, "fatal": True, "error": "마이크 녹음 실패 — " + errors[-1]}
    if engine in ("auto", "mci"):
        try:
            return _record_mci(out_path, max_sec, silence_sec, threshold)
        except Exception as e:                                # noqa: BLE001
            errors.append(f"MCI: {type(e).__name__}: {e}")
    return {"ok": False, "fatal": True, "error": "마이크 녹음 실패 — " + (" / ".join(errors) or "녹음 장치 없음")}


class WhisperListener:
    """9차 --듣기 1순위: 로컬 Whisper(faster-whisper) — 마이크 녹음(무음 감지) → 한국어 문장.
    VoiceListener 와 같은 규약(wait_ready·lines·close·culture·fallback·error)을 따른다.
    recorder·transcriber·loader 는 시험용 모의 주입."""

    def __init__(self, model_name=None, model_dir=None, language=None, recorder=None,
                 transcriber=None, loader=None, ready_timeout: float = 180.0) -> None:
        self.model_name = str(model_name or whisper_model_name())
        self.model_dir = model_dir
        self.language = str(language or CFG.get("whisper_language") or "ko")
        self._recorder = recorder
        self._transcriber = transcriber
        self._loader = loader
        self._ready_timeout = float(ready_timeout)
        self._model = None
        self._stop = threading.Event()
        self.culture = f"whisper-{self.model_name}"
        self.engine = "whisper"
        self.fallback = False
        self.ok = False
        self.error = ""
        self.ready = threading.Event()

    def wait_ready(self, timeout=None) -> tuple:
        try:
            self._model = (self._loader() if self._loader is not None
                           else get_whisper_model(self.model_name, self.model_dir))
            self.ok = True
            self.error = ""
            self.ready.set()
            return True, f"로컬 Whisper({self.model_name}) 준비됨"
        except Exception as e:                                # noqa: BLE001
            self.ok = False
            self.error = f"로컬 Whisper({self.model_name}) 준비 실패: {type(e).__name__}: {e}"
            self.ready.set()
            return False, self.error

    def _record(self):
        if self._recorder is not None:
            return self._recorder()
        return record_utterance()

    def _transcribe(self, wav_path: str) -> tuple:
        if self._transcriber is not None:
            return self._transcriber(wav_path)
        return whisper_transcribe(wav_path, model_obj=self._model, language=self.language)

    def lines(self):
        """한 마디 녹음 → Whisper 인식 → 문장 한 줄. 빈 결과·인식 실패는 건너뛰고 다시 듣는다."""
        while not self._stop.is_set():
            try:
                rec = self._record()
            except KeyboardInterrupt:
                raise
            except Exception as e:                            # noqa: BLE001
                self.error = f"녹음 실패: {type(e).__name__}: {e}"
                note(self.error)
                break
            if rec is None:
                break
            if isinstance(rec, str):
                rec = {"ok": True, "path": rec}
            if not isinstance(rec, dict):
                break
            path = str(rec.get("path") or "")
            try:
                if not rec.get("ok"):
                    self.error = str(rec.get("error") or rec.get("reason") or "녹음 실패")
                    note(self.error)
                    break
                if not path:
                    break
                note(f"녹음됨: {rec.get('sec', 0)}초 ({rec.get('reason', '')}) — Whisper 인식 중…")
                try:
                    txt, info = self._transcribe(path)
                except Exception as e:                        # noqa: BLE001
                    txt, info = None, f"Whisper 음성 인식 실패: {type(e).__name__}: {e}"
            finally:
                if path and rec.get("temp"):
                    try:
                        Path(path).unlink()
                    except Exception:                         # noqa: BLE001
                        pass
            text = " ".join(str(txt or "").split())
            if not text:
                note(f"알아듣지 못함: {info}")
                continue
            if not self._stop.is_set():
                yield text

    def close(self) -> None:
        self._stop.set()


def vh_듣기_whisper(recorder=None, transcriber=None, loader=None, model_name=None,
                   model_dir=None, language=None, ready_timeout: float = 180.0) -> WhisperListener:
    """9차 --듣기 1순위: 로컬 Whisper 리스너(모델 준비는 wait_ready 에서)."""
    return WhisperListener(model_name=model_name, model_dir=model_dir, language=language,
                           recorder=recorder, transcriber=transcriber, loader=loader,
                           ready_timeout=ready_timeout)


class AutoListener:
    """9차 --듣기 기본 리스너: ① 로컬 Whisper(faster-whisper) → ② 8차 Windows System.Speech 인식기
    → ③ 둘 다 안 되면 (False, 안내문). whisper_factory·windows_factory 는 시험용 모의 주입."""

    def __init__(self, whisper_factory=None, windows_factory=None) -> None:
        self._whisper_factory = whisper_factory
        self._windows_factory = windows_factory
        self.inner = None
        self.culture = ""
        self.fallback = False
        self.engine = ""
        self.ok = False
        self.error = ""
        self.whisper_error = ""
        self.windows_error = ""

    def wait_ready(self, timeout=None) -> tuple:
        wf = self._whisper_factory or vh_듣기_whisper
        w = None
        try:
            w = wf()
            ok, info = w.wait_ready(timeout) if timeout is not None else w.wait_ready()
        except Exception as e:                                # noqa: BLE001
            ok, info = False, f"로컬 Whisper 실행 오류: {type(e).__name__}: {e}"
        if ok and w is not None:
            self.inner = w
            self.engine = "whisper"
            self.culture = str(getattr(w, "culture", "whisper") or "whisper")
            self.fallback = False
            self.ok = True
            self.error = ""
            return True, info or "로컬 Whisper 준비됨"
        self.whisper_error = str(info or "로컬 Whisper 준비 실패")
        if w is not None:
            try:
                w.close()
            except Exception:                                 # noqa: BLE001
                pass
        winf = self._windows_factory or (lambda: vh_듣기_윈도())
        w2 = None
        try:
            w2 = winf()
            ok2, info2 = w2.wait_ready(timeout) if timeout is not None else w2.wait_ready()
        except Exception as e:                                # noqa: BLE001
            ok2, info2 = False, f"Windows 음성 인식기 실행 오류: {type(e).__name__}: {e}"
        if ok2 and w2 is not None:
            self.inner = w2
            self.engine = "windows"
            self.culture = str(getattr(w2, "culture", "") or "")
            self.fallback = bool(getattr(w2, "fallback", False))
            self.ok = True
            self.error = ""
            note(f"로컬 Whisper 를 못 써서 Windows 음성 인식기로 듣습니다({self.whisper_error})")
            return True, info2 or "Windows 음성 인식기 준비됨"
        self.windows_error = str(info2 or "Windows 음성 인식기 없음")
        self.ok = False
        self.error = (f"로컬 Whisper 를 쓸 수 없고({self.whisper_error}), "
                      f"Windows 음성 인식기도 없습니다({self.windows_error})")
        return False, self.error

    def lines(self):
        if self.inner is not None:
            yield from self.inner.lines()

    def close(self) -> None:
        if self.inner is not None:
            try:
                self.inner.close()
            except Exception:                                 # noqa: BLE001
                pass


def vh_듣기(popen=None, ready_timeout: float = 12.0):
    """--듣기 기본 진입점.
    9차: popen 없이 부르면 AutoListener — ① 로컬 Whisper(faster-whisper) → ② 8차 Windows System.Speech 인식기
    → ③ 둘 다 없으면 wait_ready() 가 (False, 안내문).
    시험용으로 popen 을 주면 8차 Windows VoiceListener 를 그대로 돌려준다."""
    if popen is not None:
        return vh_듣기_윈도(popen=popen, ready_timeout=ready_timeout)
    return AutoListener(whisper_factory=vh_듣기_whisper,
                        windows_factory=lambda: vh_듣기_윈도(ready_timeout=ready_timeout))


def _listen_default_runner(goal: str, mode: str | None = None) -> dict:
    """8차 --듣기 기본 runner: 인식 문장 하나를 보통의 빠른판 흐름(main)으로 실행하고 최종 결과 JSON 객체를 돌려준다.
    진행 줄({"단계":...})은 그대로 표준출력으로 내보내고 마지막 결과({"완료":...})만 붙잡아 돌려준다."""
    argv = (["--모드", str(mode)] if mode else []) + [str(goal)]
    captured: list = []
    global emit
    old_emit = emit

    def cap(obj: dict) -> None:
        if isinstance(obj, dict) and "완료" in obj:
            captured.append(obj)
        else:
            old_emit(obj)

    emit = cap
    try:
        B.STOP.clear()
        rc = main(argv)
    except Exception as e:                                    # noqa: BLE001
        return {"완료": False, "이유": f"{type(e).__name__}: {e}"}
    finally:
        emit = old_emit
    if captured:
        return dict(captured[-1])
    return {"완료": rc == 0, "이유": "" if rc == 0 else f"종료코드 {rc}"}


def run_listen(mode=None, say: bool = False, listener=None, runner=None, speak_fn=None,
               emit_line=None, once: bool = False) -> int:
    """8차/9차 --듣기 핵심 루프: 인식 문장을 한 줄씩 받아 runner(문장)로 보통 빠른판 흐름을 실행 →
    결과 한 줄 JSON(+ --말하기 on 이면 SAPI 로 읽기) → 다시 듣기.
    '그만'·'정지'·'stop' 이라는 말이나 Ctrl+C 로 끝낸다. 인식기가 없으면 안내하고 종료코드 2.
    9차: once=True(--듣기-한번)면 한 문장만 실행하고 끝난다.
    listener·runner·speak_fn·emit_line 은 시험용 모의 주입."""
    lst = listener if listener is not None else vh_듣기()
    say_one = emit_line if emit_line is not None else emit
    speak = speak_fn if speak_fn is not None else speak_text
    run_one = runner if runner is not None else (lambda g: _listen_default_runner(g, mode))
    try:
        ok, info = lst.wait_ready()
        if not ok:
            msg = (str(info or getattr(lst, "error", "") or "음성 인식기를 찾지 못했습니다").strip()
                   + " — 지금은 --voice-file <wav> 로 파일 인식을 쓸 수 있습니다")
            note(msg)
            say_one({"완료": False, "이유": msg})
            if say:
                try:
                    speak(msg)
                except Exception:                             # noqa: BLE001
                    pass
            return 2
        culture = str(getattr(lst, "culture", "") or "")
        if str(getattr(lst, "engine", "") or "") == "whisper" or culture.startswith("whisper"):
            model_show = culture[len("whisper-"):] if culture.startswith("whisper-") else culture
            note(f"로컬 Whisper({model_show}): 마이크로 듣습니다 — 말한 뒤 1.2초 조용하면 실행, "
                 "끝내려면 '그만'·'정지'·'stop' 이라고 말하거나 Ctrl+C")
        elif getattr(lst, "fallback", False):
            note(f"한국어(ko-KR) 인식기가 없어 {culture} 인식기로 듣습니다"
                 " (한국어는 Windows 음성 인식 언어팩 ko-KR 이 있어야 합니다; 파일 인식은 --voice-file)")
        else:
            note(f"음성 인식기({culture}): 마이크로 계속 듣습니다 — "
                 "끝내려면 '그만'·'정지'·'stop' 이라고 말하거나 Ctrl+C")
        if once:
            note("--듣기-한번: 한 문장만 듣고 실행한 뒤 끝냅니다")
        count = 0
        for raw in lst.lines():
            text = " ".join(str(raw or "").split())
            if not text:
                continue
            if is_stop_phrase(text):
                note(f"듣기 끝: '{text}'")
                break
            note(f"들었음: {text}")
            try:
                res = run_one(text)
                if not isinstance(res, dict):
                    res = {"완료": False, "이유": "결과 형식이 JSON 객체가 아님"}
            except Exception as e:                            # noqa: BLE001
                res = {"완료": False, "이유": f"{type(e).__name__}: {e}"}
            say_one(res)
            count += 1
            msg = str(res.get("결과") if res.get("완료") else res.get("이유") or "")
            if say and msg:
                try:
                    speak(msg)
                except Exception:                             # noqa: BLE001
                    pass
            if once:
                note("한 문장만 듣고 끝냅니다(--듣기-한번)")
                break
        return 0
    except KeyboardInterrupt:
        note("듣기 끝(Ctrl+C)")
        return 0
    finally:
        try:
            lst.close()
        except Exception:                                     # noqa: BLE001
            pass


BOOL_ON = ("on", "1", "true", "yes", "y", "켬", "켜", "예")
BOOL_OFF = ("off", "0", "false", "no", "n", "끔", "꺼", "아니오")


def parse_cli(argv: list) -> dict:
    """8차/9차/13차 CLI 인자 해석: --모드/--mode, --명령/--instant, --말하기/--say, --voice-file,
    --듣기/--listen(마이크 계속 듣기; on/off 값은 선택), --듣기-한번/--listen-once(한 문장만),
    --감시/--watch(연속 감시 모드; on/off 값은 선택, 없으면 설정 watch_mode 를 따른다) + 나머지는 목표 문장."""
    flags = {"--모드": "mode", "--mode": "mode", "--명령": "instant", "--instant": "instant",
             "--말하기": "say", "--say": "say", "--voice-file": "voice_file", "--voice_file": "voice_file",
             "--듣기": "listen", "--listen": "listen",
             "--듣기-한번": "listen_once", "--listen-once": "listen_once", "--듣기_한번": "listen_once",
             "--감시": "watch", "--watch": "watch"}
    out = {"goal": "", "mode": None, "instant": None, "say": False, "voice_file": None,
           "listen": False, "listen_once": False, "watch": None}
    rest: list = []
    i = 0
    args = list(argv or [])
    while i < len(args):
        a = str(args[i])
        key, val = a, None
        if a.startswith("--") and "=" in a:
            key, val = a.split("=", 1)
        if key in flags:
            field = flags[key]
            if field in ("listen", "listen_once", "watch"):
                if val is None:
                    if i + 1 < len(args) and str(args[i + 1]).strip().lower() in BOOL_ON + BOOL_OFF:
                        val = str(args[i + 1])
                        i += 1
                    else:
                        val = "on"
                on = str(val).strip().lower() in BOOL_ON
                out[field] = on
                if field == "listen_once" and on:
                    out["listen"] = True
            else:
                if val is None:
                    if i + 1 < len(args):
                        val = str(args[i + 1])
                        i += 1
                    else:
                        val = ""
                if field == "say":
                    out["say"] = str(val).strip().lower() in BOOL_ON
                else:
                    out[field] = str(val).strip()
        else:
            rest.append(a)
        i += 1
    out["goal"] = " ".join(rest).strip()
    return out


def set_dpi_aware() -> None:
    """DPI 일관성(좌표 어긋남 방지)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:                                         # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:                                     # noqa: BLE001
            pass


def extract_action_json(text: str) -> dict | None:
    """스트리밍으로 지금까지 쌓인 글자에서 '완성된' 행동 JSON(최상위 객체, '행동' 키 있음)을 찾는다. 없으면 None.
    앞의 코드펜스(```json)나 설명 글은 건너뛰고 첫 '{' 부터 JSONDecoder 로 통째로 읽는다(중첩 객체·문자열 처리)."""
    if not text:
        return None
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.strip()
    i = t.find("{")
    if i < 0:
        return None
    try:
        obj, _end = json.JSONDecoder().raw_decode(t[i:])
    except Exception:                                         # noqa: BLE001
        return None
    if isinstance(obj, dict) and obj.get("행동"):
        return obj
    return None


class Brain:
    def __init__(self) -> None:
        self.base = str(CFG["base_url"]).rstrip("/")
        self.model = str(CFG["model"])
        self.key = str(CFG.get("api_key") or "local")
        self.lock = threading.Lock()                          # 동시 요청 1개
        self.last_ms = 0

    def build_body(self, system: str, user_text: str, image_b64=None,
                   reasoning_effort: str | None = None, max_tokens: int | None = None,
                   stream: bool = False) -> dict:
        """요청 본문(JSON)을 만든다 — 시험에서 그대로 검사한다.
        image_b64: 문자열 1장, 또는 문자열 목록(여러 장 — 오래된→최신 순, 마지막이 지금 화면)."""
        images: list = []
        if isinstance(image_b64, (list, tuple)):
            images = [x for x in image_b64 if x]
        elif image_b64:
            images = [image_b64]
        if images:
            content: list | str = [{"type": "text", "text": user_text}]
            for im in images:
                content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{im}"}})
        else:
            content = user_text
        eff = reasoning_effort
        if eff is None:
            eff = str(CFG.get("reasoning_effort") or "none")
        mt = max_tokens
        if mt is None:
            mt = int(CFG.get("max_tokens") or 500)
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": content}],
            "max_tokens": int(mt),
            "temperature": 0.2,
            "stream": bool(stream),
        }
        if eff and eff != "off":
            body["reasoning_effort"] = eff
        return body

    def _post(self, body: dict) -> tuple:
        """실제 HTTP 호출(비스트림) → (content 문자열, 걸린 ms)."""
        import urllib.request
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + "/chat/completions", data=data,
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self.key}"})
        with self.lock:
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=float(CFG.get("step_timeout") or 60)) as r:
                obj = json.loads(r.read().decode("utf-8"))
            ms = int((time.perf_counter() - t0) * 1000)
        try:
            txt = obj["choices"][0]["message"].get("content") or ""
        except Exception:                                     # noqa: BLE001
            txt = ""
        return txt, ms

    def _stream_post(self, body: dict) -> tuple:
        """SSE(stream:true) 요청 → (content 문자열, 걸린 ms, 첫 토큰 ms, 조기완료?).
        data: 줄마다 choices[0].delta.content 를 이어 붙이고, content 가 완성된 행동 JSON 으로 파싱되는 순간
        연결을 닫고 바로 돌려준다(뒤 문장·finish 를 기다리지 않음). 타임아웃은 step_timeout 그대로."""
        import urllib.request
        body2 = dict(body)
        body2["stream"] = True
        data = json.dumps(body2, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + "/chat/completions", data=data,
                                     headers={"Content-Type": "application/json",
                                              "Accept": "text/event-stream",
                                              "Authorization": f"Bearer {self.key}"})
        timeout = float(CFG.get("step_timeout") or 60)
        parts: list[str] = []
        first_ms: int | None = None
        early = False
        with self.lock:
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    for raw in r:
                        if time.perf_counter() - t0 > timeout:
                            break
                        line = raw.decode("utf-8", "replace").strip()
                        if not line or line.startswith(":") or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        if not payload:
                            continue
                        try:
                            obj = json.loads(payload)
                        except Exception:                 # noqa: BLE001
                            continue
                        piece = ""
                        try:
                            ch = (obj.get("choices") or [{}])[0]
                            piece = ((ch.get("delta") or {}).get("content")) or ""
                            if not piece and not parts and ch.get("message"):
                                piece = (ch.get("message") or {}).get("content") or ""
                        except Exception:                 # noqa: BLE001
                            piece = ""
                        if not piece:
                            continue
                        if first_ms is None:
                            first_ms = int((time.perf_counter() - t0) * 1000)
                        parts.append(piece)
                        if extract_action_json("".join(parts)) is not None:
                            early = True
                            break
            finally:
                ms = int((time.perf_counter() - t0) * 1000)
        txt = "".join(parts)
        if first_ms is None:
            first_ms = ms
        return txt, ms, first_ms, early

    def ask(self, system: str, user_text: str, image_b64=None, frames: int = 1, step: int = 0,
            stream: bool | None = None) -> tuple:
        """한 번 묻는다 → (txt, 총 ms).
        stream(기본: config stream_mode) 이면 SSE 로 먼저 묻는다 — content 가 완성된 행동 JSON 이 되는 순간 바로 반환.
        SSE 가 안 오면(연결 실패·빈 응답) 기존 비스트림으로 폴백.
        content 가 비면 fallback reasoning_effort("low") 로 한 번 재시도. frames·step 은 로그(종류:"스트림")용."""
        use_stream = bool(CFG.get("stream_mode", False)) if stream is None else bool(stream)
        eff = str(CFG.get("reasoning_effort") or "none")
        body = self.build_body(system, user_text, image_b64, eff)
        if use_stream:
            try:
                txt_s, ms_s, first_ms, early = self._stream_post(body)
            except Exception as e:                            # noqa: BLE001
                note(f"SSE 실패 → 비스트림 폴백: {type(e).__name__}: {e}")
                txt_s, ms_s, first_ms, early = "", 0, 0, False
            if txt_s.strip():
                LOG.write({"종류": "스트림", "단계": int(step), "프레임수": int(frames),
                           "첫토큰_ms": int(first_ms), "완성_ms": int(ms_s),
                           "조기완료": bool(early), "폴백": False})
                LOG.write({"종류": "ai", "ms": int(ms_s), "reasoning_effort": eff,
                           "응답": txt_s[:400], "스트림": True})
                self.last_ms = int(ms_s)
                return txt_s, int(ms_s)
            note("SSE 빈 응답 → 비스트림으로 폴백")
            txt, ms = self._post(body)
            total = ms
            used = eff
            if txt.strip():
                LOG.write({"종류": "스트림", "단계": int(step), "프레임수": int(frames),
                           "첫토큰_ms": int(ms), "완성_ms": int(ms),
                           "조기완료": False, "폴백": True})
        else:
            txt, ms = self._post(body)
            total = ms
            used = eff
        if not txt.strip():
            alt = str(CFG.get("fallback_reasoning_effort") or "low")
            if alt and alt != eff:
                note(f"빈 응답 → reasoning_effort={alt} 로 재시도")
                txt, ms2 = self._post(self.build_body(system, user_text, image_b64, alt))
                total += ms2
                used = alt
        LOG.write({"종류": "ai", "ms": total, "reasoning_effort": used, "응답": txt[:400]})
        self.last_ms = total
        return txt, total


# ────────────────────────────── 10차: 조작 가능한 요소 표(Freefall elements.py 이식) ──────────────────────────────
# Freefall 은 접근성 요소에 번호를 붙여(#12 button "Search" @734,144) 모델이 좌표를 추측하지 않게 하고,
# 실행 직전 요소를 다시 읽어 바뀌었으면(stale_target) 거부한다. 우리는 그 두 가지를 여기서 흉내 낸다.
ELEMENT_ROLES = (
    ("Button", "버튼"), ("MenuItem", "메뉴"), ("TabItem", "탭"), ("Edit", "입력칸"),
    ("Document", "입력칸"), ("ComboBox", "드롭다운"), ("CheckBox", "체크"),
    ("RadioButton", "선택"), ("ListItem", "목록"), ("Hyperlink", "링크"), ("Text", "글자"),
)
ELEMENT_TYPES = ("Button", "MenuItem", "TabItem", "Edit", "Document", "ComboBox",
                 "CheckBox", "RadioButton", "ListItem", "Hyperlink")


def _role_of(ctrl_type: str) -> str:
    for key, ko in ELEMENT_ROLES:
        if key in str(ctrl_type or ""):
            return ko
    return "요소"


def read_controls(maxn: int = 40, walk_fn=None) -> list:
    """맨 앞 창의 조작 가능한 컨트롤을 읽는다 → [{name, role, sx, sy, rx, ry, rw, rh}] (화면 픽셀).
    walk_fn: 시험용 주입(컨트롤 객체 대신 dict 목록을 그대로 돌려주는 함수면 된다). UIA 없으면 []."""
    if walk_fn is not None:
        out = []
        for it in walk_fn():
            if len(out) >= maxn:
                break
            out.append(dict(it))
        return out
    try:
        import uiautomation as auto
    except Exception:                                         # noqa: BLE001
        return []
    try:
        h = ctypes.windll.user32.GetForegroundWindow()
        w = auto.ControlFromHandle(h) if h else None
        if w is None:
            return []
        찾: list = []

        def walk(x, d: int = 0) -> None:
            if len(찾) >= maxn:
                return
            for c in x.GetChildren():
                try:
                    nm = (c.Name or "").strip()
                    ct = c.ControlTypeName
                    if nm and any(k in ct for k in ELEMENT_TYPES):
                        r = c.BoundingRectangle
                        if r.right > r.left and r.bottom > r.top:
                            찾.append({"name": nm, "role": _role_of(ct), "type": ct,
                                       "sx": (r.left + r.right) // 2, "sy": (r.top + r.bottom) // 2,
                                       "rx": int(r.left), "ry": int(r.top),
                                       "rw": int(r.right - r.left), "rh": int(r.bottom - r.top)})
                except Exception:                             # noqa: BLE001
                    pass
                if d < 5:
                    walk(c, d + 1)

        walk(w)
        return 찾
    except Exception:                                         # noqa: BLE001
        return []


def set_elements(items: list) -> None:
    """10차: 모델에게 보여준 요소 목록을 번호로 기억한다(1부터). ELEMENTS 를 통째로 교체한다."""
    ELEMENTS.clear()
    for i, it in enumerate(items):
        ELEMENTS[i + 1] = dict(it)


def element_table_text(items: list, photo_size=None) -> str:
    """10차: 요소 목록을 모델용 표 문자열로 → "#1 버튼 '저장'(320,180)". 좌표는 **사진 픽셀**(모델이 보는 크기)."""
    if not items:
        return ""
    lines = []
    for i, it in enumerate(items):
        px, py = screen_to_photo_pt(it.get("sx") or 0, it.get("sy") or 0, photo_size)
        lines.append("#%d %s '%s'(%d,%d)" % (i + 1, it.get("role") or "요소",
                                             str(it.get("name") or "")[:12], px, py))
    return " ".join(lines)


def element_target(num) -> tuple:
    """10차: 모델이 준 번호 → (찾음?, 정보, 이유). 없는 번호·비어 있으면 (False, None, 안내)."""
    try:
        n = int(num)
    except Exception:                                         # noqa: BLE001
        return False, None, f"번호 형식 오류: {num!r}"
    it = ELEMENTS.get(n)
    if not it:
        return False, None, (f"#{n} 은(는) 방금 목록에 없습니다(목록은 {len(ELEMENTS)}개) — "
                             "사진 좌표 click_xy 로 누르거나 목록을 다시 확인하세요")
    return True, it, ""


def element_still_valid(info: dict, walk_fn=None) -> tuple:
    """10차(Freefall stale_target): 클릭 직전 컨트롤을 다시 읽어 제자리인지 확인 → (그대로?, 이유).
    같은 이름·같은 종류의 컨트롤이 없거나 중심이 element_stale_px(기본 4px) 이상 움직였으면 False.
    config element_recheck:false 면 확인하지 않고 바로 True."""
    if not CFG.get("element_recheck", True):
        return True, ""
    if not info:
        return False, "확인할 요소 정보가 없음"
    try:
        now = read_controls(maxn=80, walk_fn=walk_fn)
    except Exception as e:                                    # noqa: BLE001
        note(f"요소 재확인 읽기 실패: {e}")
        return True, ""
    if not now:
        return True, ""                                       # 다시 읽을 수 없으면(창이 UIA 를 안 줌) 막지 않는다
    tol = max(0, cfg_int("element_stale_px", 4))
    nm = str(info.get("name") or "")
    for it in now:
        if str(it.get("name") or "") != nm:
            continue
        if info.get("role") and it.get("role") and info.get("role") != it.get("role"):
            continue
        dx = abs(int(it.get("sx") or 0) - int(info.get("sx") or 0))
        dy = abs(int(it.get("sy") or 0) - int(info.get("sy") or 0))
        if dx <= tol and dy <= tol:
            return True, ""
        return False, f"'{nm[:12]}' 위치가 바뀜(#{dx},{dy}px 어긋남) — 화면이 바뀌었습니다. 새 목록으로 다시 판단하세요"
    return False, f"'{nm[:12]}' 을(를) 더 이상 찾을 수 없음(창이 바뀌었습니다) — 새 목록으로 다시 판단하세요"


def buttons_hint(maxn: int = 40, photo_size=None) -> str:
    """맨 앞 창의 버튼·탭·입력칸을 UIA 로 빠르게 읽는다(실측 0.1초).
    10차: 좌표를 **모델이 보는 사진 픽셀**로 환산하고 번호(#1, #2 …)를 붙인다. 번호로 클릭·입력할 수 있다."""
    items = read_controls(maxn=maxn)
    set_elements(items)
    if not items:
        return ""
    return "\n조작 가능한 요소(번호 종류 '이름'(사진 x,사진 y), UIA 실측): " + element_table_text(items, photo_size)


def frame_order_note(n: int, inspect: bool = False, ages=None) -> str:
    """5차: 여러 장을 보낼 때의 사진 순서 안내 문구. 마지막 사진이 지금 화면이고 좌표 기준이다.
    10차: inspect=True 면 맨 앞 사진이 '방금 요청한 부분 확대 그림'이므로 번호를 하나씩 밀어 쓴다.
    ages(초 목록, 오래된→최신) 를 주면 'N프레임 전' 대신 '0.4초 전 화면' 처럼 실제 나이를 적는다
    (변화 게이트 때문에 프레임 간격이 일정하지 않아도 모델이 정확히 알도록 — Freefall 의 타임스탬프 프레임)."""
    n = int(n)
    head = 2 if inspect else 1
    scr = n - (1 if inspect else 0)
    use_ages = bool(ages) and len(ages or []) == scr
    parts = []
    if inspect:
        parts.append("1) 방금 요청한 부분 확대 그림(좌표 고를 때 쓰지 않음)")
    for i in range(scr - 1):
        if use_ages:
            parts.append(f"{head + i}) {float(ages[i]):.1f}초 전 화면")
        else:
            parts.append(f"{head + i}) {scr - 1 - i}프레임 전 화면")
    if use_ages:
        parts.append(f"{head + scr - 1})은 {float(ages[-1]):.1f}초 전 화면(마지막)")
    else:
        parts.append(f"{head + scr - 1})은 지금 화면(마지막)")
    return "사진 순서: " + ", ".join(parts) + ". 좌표는 **마지막 사진** 기준."


def frame_age_note(n: int, ages=None, inspect: bool = False) -> str:
    """10차(관찰 시계): 사진 나이를 한 줄로 — 사진이 여러 장일 때만 의미 있다. ages 없으면 빈 문자열.
    변화 게이트(10차) 때문에 프레임 간격이 일정하지 않으므로 '몇 프레임 전'만으로는 부족하다."""
    scr = int(n) - (1 if inspect else 0)
    if not ages or len(ages or []) != scr or scr < 2:
        return ""
    head = 2 if inspect else 1
    items = [f"{head + i}={float(a):.1f}초 전" for i, a in enumerate(ages)]
    return "사진 나이(지금으로부터, 마지막이 가장 최근): " + ", ".join(items)


def build_user_prompt(goal: str, step: int, last: str, hist: list | None = None,
                      size: tuple | None = None, fg_title: str = "", frames: int = 1,
                      ages=None, inspect_note=None) -> str:
    """매 요청에 필요한 것만: 목표 + 직전 결과 + 최근 4개 행동 요약 + 현재 화면 안내.
    frames > 1(스트림 모드): 최근 프레임 여러 장을 붙이므로 사진 순서와 '좌표는 마지막 사진 기준'을 명시한다.
    요소 표 힌트(UIA)는 모델이 보는 사진 크기로 환산한 번호부 표로 붙인다(10차).
    ages·inspect_note: 10차 — 사진 나이(관찰 시계)와 부분 확대 그림 안내(생략하면 INSPECT 상태을 읽는다)."""
    h = ""
    if hist:
        lines = " / ".join(f"{i + 1}) {x}" for i, x in enumerate(hist[-4:]))
        h = f"\n최근 한 일(반복 금지): {lines}\n"
    w, hh = size or screen_size()
    fg = f"\n지금 맨 앞 창 제목: {fg_title!r}" if fg_title else ""
    btn = ""
    if CFG.get("uia_buttons", True):
        try:
            btn = buttons_hint(photo_size=(w, hh))
        except TypeError:                                     # 시험용 대체 함수(maxn 만 받는 경우)
            btn = buttons_hint()
    insp = str(INSPECT.get("note") or "") if inspect_note is None else str(inspect_note or "")
    n = max(1, int(frames or 1))
    if n > 1:
        order = frame_order_note(n, inspect=bool(insp), ages=ages)
        ageline = frame_age_note(n, ages, inspect=bool(insp))
        ageline = ("\n" + ageline) if ageline else ""
        inspline = (insp + "\n") if insp else ""
        return f"""목표: {goal}
지금 {step}단계 (최대 {CFG['max_steps']}단계)
직전 결과: {last}{h}
{order}{ageline}
{inspline}화면 사진 {n}장을 순서대로 붙였다(마지막이 지금 화면). 화면 사진 크기: 가로 {w} 세로 {hh} (마지막 사진 크기){fg}{btn}

마지막 사진(지금 화면)과 앞 사진들(최근 움직임)을 보고 다음에 할 **행동 하나**(예측 가능한 여러 클릭이면 `연속` 하나)를 JSON 한 개로만 답하라. "말" 도 함께.
직전에 한 행동을 그대로 반복하지 마라. 두 번 실패했으면 다른 방법(좌표·키 입력 등)을 써라."""
    inspline = (insp + "\n") if insp else ""
    return f"""목표: {goal}
지금 {step}단계 (최대 {CFG['max_steps']}단계)
직전 결과: {last}{h}
{inspline}화면 사진 크기: 가로 {w} 세로 {hh} (좌표는 모두 이 사진 기준){fg}{btn}

지금 화면 사진을 보고 다음에 할 **행동 하나**(예측 가능한 여러 클릭이면 `연속` 하나)를 JSON 한 개로만 답하라. "말" 도 함께.
직전에 한 행동을 그대로 반복하지 마라. 두 번 실패했으면 다른 방법(좌표·키 입력 등)을 써라."""


# ────────────────────────────── 행동 실행(빠름) ──────────────────────────────
def focus_wait_sec() -> float:
    """focus 성공 뒤 쉬는 시간(초). config focus_wait_ms(기본 120ms)."""
    return max(0.0, cfg_float("focus_wait_ms", 120)) / 1000.0


def activate_foreground(h, u32=None) -> tuple:
    """창 h 를 맨 앞으로(SetForegroundWindow, 막히면 AttachThreadInput+BringWindowToTop).
    → (맨 앞 성공?, 이미 맨 앞이었나?). 이미 맨 앞이면 아무것도 하지 않는다(호출자가 sleep 0)."""
    u32 = u32 or ctypes.windll.user32
    try:
        h = int(h)
        if int(u32.GetForegroundWindow() or 0) == h:
            return True, True
        if u32.IsIconic(h):
            u32.ShowWindow(h, 9)                # SW_RESTORE
        try:
            u32.SetForegroundWindow(h)
        except Exception:                                     # noqa: BLE001
            pass
        if int(u32.GetForegroundWindow() or 0) == h:
            return True, False
        # 다른 프로세스가 맨 앞이라 SetForegroundWindow 가 막혔을 때: 입력 스레드를 붙여 한 번 더
        tid_fg = 0
        try:
            fg = u32.GetForegroundWindow()
            tid_fg = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
            if tid_fg and tid_fg != tid_me:
                u32.AttachThreadInput(tid_me, tid_fg, True)
            try:
                u32.BringWindowToTop(h)
                u32.SetForegroundWindow(h)
            finally:
                if tid_fg and tid_fg != tid_me:
                    u32.AttachThreadInput(tid_me, tid_fg, False)
        except Exception:                                     # noqa: BLE001
            pass
        return (int(u32.GetForegroundWindow() or 0) == h), False
    except Exception:                                         # noqa: BLE001
        return False, False


def force_foreground(h, u32=None, key_event=None, sleeper=None) -> bool:
    """6차: activate_foreground 가 맨 앞 확인에 실패했을 때의 대체 수단. 맨 앞이 되면 True.
    ① Alt 키를 누른 상태에서 SetForegroundWindow (포그라운드 잠금 우회의 고전적 방법)
    ② ShowWindow(SW_MINIMIZE) → ShowWindow(SW_RESTORE) → SetForegroundWindow
    ③ SetWindowPos(HWND_TOP) 로 맨 위로
    각 단계 뒤 GetForegroundWindow()==h 인지 확인한다. key_event·sleeper 는 시험용 주입."""
    u32 = u32 or ctypes.windll.user32
    sleep = sleeper or time.sleep
    try:
        h = int(h)
    except Exception:                                         # noqa: BLE001
        return False

    def front() -> bool:
        try:
            return int(u32.GetForegroundWindow() or 0) == h
        except Exception:                                     # noqa: BLE001
            return False

    if front():
        return True
    ke = key_event
    if ke is None:
        ke = getattr(u32, "keybd_event", None) or ctypes.windll.user32.keybd_event
    VK_MENU = 0x12
    KEYEVENTF_KEYUP = 0x0002
    # ① Alt 누른 상태에서 SetForegroundWindow
    try:
        ke(VK_MENU, 0, 0, 0)
        try:
            u32.SetForegroundWindow(h)
        finally:
            ke(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    except Exception:                                         # noqa: BLE001
        pass
    if front():
        return True
    # ② 최소화 → 복원 → SetForegroundWindow
    try:
        u32.ShowWindow(h, 6)                                  # SW_MINIMIZE
        u32.ShowWindow(h, 9)                                  # SW_RESTORE
        sleep(0.02)
        u32.SetForegroundWindow(h)
    except Exception:                                         # noqa: BLE001
        pass
    if front():
        return True
    # ③ SetWindowPos(HWND_TOP, SWP_NOSIZE|SWP_NOMOVE|SWP_SHOWWINDOW) 로 맨 위로
    try:
        u32.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
    except Exception:                                         # noqa: BLE001
        pass
    return front()


def ensure_foreground(expect_hwnd, *, fg=None, activate=None, title_of=None, sleeper=None,
                      wait_s=None) -> tuple:
    """11차: '맨 앞 창'이 expect_hwnd 인지 확인하고, 다르면 그 창을 다시 맨 앞으로 가져온다 → (맞음?, 설명).
    · expect_hwnd 가 0/None 이면 확인할 기준이 없으니 (True, "") .
    · 이미 그 창이 맨 앞이면 대기 0 — (True, "").
    · 되찾았으면 (True, "포커스 되찾음(다른 창 'X' → 'Y')").
    · 못 되찾았으면 (False, "포커스가 다른 창 'X' 에 있음(되찾기 실패)").
    fg·activate·title_of·sleeper 는 시험용 주입."""
    try:
        expect = int(expect_hwnd or 0)
    except Exception:                                         # noqa: BLE001
        expect = 0
    if not expect:
        return True, ""
    fg = fg or foreground_hwnd
    title_of = title_of or _hwnd_title
    sleep = sleeper or time.sleep
    try:
        now = int(fg() or 0)
    except Exception:                                         # noqa: BLE001
        now = 0
    if now == expect:
        return True, ""
    other = title_of(now)
    ok = False
    try:
        r = (activate or activate_foreground)(expect)
        ok = bool(r[0]) if isinstance(r, tuple) else bool(r)
    except Exception:                                         # noqa: BLE001
        ok = False
    if ok:
        ws = focus_wait_sec() if wait_s is None else max(0.0, float(wait_s))
        if ws > 0:
            sleep(ws)
    try:
        after = int(fg() or 0)
    except Exception:                                         # noqa: BLE001
        after = 0
    if after == expect:
        return True, f"포커스 되찾음(다른 창 {other!r} → {title_of(expect)!r})"
    return False, f"포커스가 다른 창 {title_of(after)!r} 에 있음(되찾기 실패)"


def wait_new_foreground(before_hwnd: int, min_wait: float = 0.0, max_ms: int | None = None,
                        fg=None, sleeper=None, step: float = 0.05) -> float:
    """12차: run 뒤 새 창이 맨 앞으로 오기를 기다린다 → 실제로 쉰 초.
    · min_wait(보통 pause_run 0.6초)는 무조건 쉬고, 그 뒤로는 맨 앞 창이 before 와 달라질 때까지
      run_wait_ms(기본 1200ms) 까지 조금씩 확인한다. 앱이 0.6초 안에 안 뜨면 다음 단계 기준 창이
      예전 창으로 잡히던 것을 막는다(11차 §4-②).
    · before_hwnd 가 0(못 읽음)·max_ms 0 이면 min_wait 만 쉰다.
    · fg·sleeper·step 은 시험용 주입."""
    sleep = sleeper or time.sleep
    fg = fg or foreground_hwnd
    t0 = time.perf_counter()
    if min_wait > 0:
        sleep(min_wait)
    total_ms = cfg_int("run_wait_ms", 1200) if max_ms is None else int(max_ms)
    try:
        before = int(before_hwnd or 0)
    except Exception:                                         # noqa: BLE001
        before = 0
    if before and total_ms > 0:
        while (time.perf_counter() - t0) * 1000.0 < total_ms:
            try:
                now = int(fg() or 0)
            except Exception:                                 # noqa: BLE001
                now = 0
            if now and now != before:
                break
            sleep(step)
    return max(0.0, time.perf_counter() - t0)


def _fast_focus_window(name: str, prev_thumb=None, do_change=None, sleeper=None,
                       activator=None, wins=None, fallback=None) -> tuple:
    """창 찾아 맨 앞으로 — 빠른판 자체 구현. 원본 B.focus_window / uiautomation SetActive 의 sleep(0.5) 를 쓰지 않는다.
    이미 맨 앞이면 sleep 0, 아니면 앞으로 가져온 뒤 focus_wait_ms(120ms)만 쉰다. do_change 는 받기만 하고 부르지 않는다.
    6차: activator 가 맨 앞 확인에 실패하면 대체 수단(fallback/force_foreground)을 한 번 더 시도한다.
    그래도 맨 앞이 아니면 False 와 '맨 앞 확인 실패' 문구를 돌려준다(성공으로 속이지 않는다)."""
    try:
        import uiautomation as auto
    except Exception as e:                                    # noqa: BLE001
        return False, f"UIA 없음: {e}"
    want = (name or "").strip().lower()
    if not want:
        return False, "창 이름이 비어 있음"
    u32 = ctypes.windll.user32
    wins = wins if wins is not None else B.top_windows(30)
    hit = [h for h, t in wins if t.lower() == want] or [h for h, t in wins if want in t.lower()]
    if not hit:
        h = u32.GetTopWindow(0)
        for _ in range(600):
            if not h:
                break
            if u32.IsIconic(h):
                t = B._title_of(h)
                if t and want in t.lower() and not B._ours_title(t):
                    hit = [h]
                    break
            h = u32.GetWindow(h, 2)
    if not hit:
        return False, f"{name!r} 창을 찾지 못함"
    h = hit[0]
    sleep = sleeper or time.sleep
    try:
        okf, was_front = (activator or activate_foreground)(h)
        used_fallback = False
        if not okf:
            try:
                okf = bool((fallback or force_foreground)(h))
                used_fallback = okf
            except Exception:                                 # noqa: BLE001
                okf = False
        title = B._title_of(h) or name
        if not okf:
            note(f"focus: {title!r} 맨 앞 확인 실패(대체 수단도 실패)")
            return False, f"{title!r} 맨 앞 확인 실패(대체 수단도 실패)"
        if not was_front:
            sleep(focus_wait_sec())
        try:
            c = auto.ControlFromHandle(h)
            B._LAST["ctrl"] = c
        except Exception:                                     # noqa: BLE001
            pass
        if used_fallback:
            return True, f"{title!r} 창으로 바꿈(대체 수단)"
        return True, f"{title!r} 창으로 바꿈"
    except Exception as e:                                    # noqa: BLE001
        return False, f"창 바꾸기 실패: {e}"


def _clip_copy(text: str) -> None:
    """클립보드에 복사(시험에서 바꿔 끼울 수 있게 분리)."""
    import pyperclip
    pyperclip.copy(text)


TYPE_SKIP = "입력 건너뜀"      # 11차: 포커스가 다른 창이라 붙여넣기를 하지 않았을 때의 fast_type_text 반환 앞머리


def _focused_text_value(focused=None) -> str | None:
    """11차: 포커스된 Edit/Document 컨트롤에 지금 들어 있는 글자. 못 읽으면 None(모르면 통과시키는 쪽)."""
    try:
        c = (focused or _focused_uia_control)()
        if c is None:
            return None
        ct = str(getattr(c, "ControlTypeName", "") or "")
        if not any(k in ct for k in ("Edit", "Document")):
            return None
        try:
            v = c.GetValuePattern().Value
            if v is not None:
                return str(v)
        except Exception:                                     # noqa: BLE001
            pass
        try:
            return str(c.GetTextPattern().DocumentRange.GetText(4000) or "")
        except Exception:                                     # noqa: BLE001
            return None
    except Exception:                                         # noqa: BLE001
        return None


def paste_landed(text: str, before: str | None, focused=None, retries: int = 2,
                 sleeper=None, wait: float = 0.04) -> tuple:
    """11차: 붙여넣기 뒤 포커스된 입력칸 값을 읽어 '실제로 들어갔나'를 확인한다 → (들어갔나?, 설명).
    · before 를 못 읽었거나 뒤 값도 못 읽으면, 읽을 수 없는 환경으로 보고 성공으로 간다(현행과 같음 — 나빠지지 않음).
    · 값이 그대로면(글자도 안 보이고) 실패 — '붙여넣기로 입력' 헛성공을 성공으로 보고하지 않는다.
    · 바로 안 보이면 wait(기본 40ms) 씩 retries 번 더 읽어 본다(화면 갱신이 늦을 수 있어서)."""
    if before is None:
        return True, ""
    sleep = sleeper or time.sleep
    t = str(text or "")
    after = None
    for i in range(max(0, int(retries)) + 1):
        after = _focused_text_value(focused)
        if after is None:
            return True, ""
        if not t or t in after or after != before:
            return True, ""
        if i < int(retries) and wait > 0:
            sleep(wait)
    return False, f"입력칸 값이 그대로({str(before)[:20]!r}) — 붙여넣기가 안 들어갔을 수 있음"


def type_verify_or_retry(text: str, before, paste_fn, focused=None) -> tuple:
    """12차: 붙여넣기 반영 확인 — 안 들어갔으면 paste_fn(다시 붙여넣기) 한 번 더 해 보고 다시 확인한다.
    → (들어갔나?, 설명, 재시도했나?). 엣지 주소창처럼 포커스가 뒤늦게 잡히는 경우 한 번 더 기회를 준다.
    CFG type_retry=false 면 예전처럼 한 번만 본다."""
    ok_l, why_l = paste_landed(text, before, focused=focused)
    if ok_l or not CFG.get("type_retry", True):
        return ok_l, why_l, False
    try:
        paste_fn()
    except Exception as e:                                    # noqa: BLE001
        note(f"붙여넣기 재시도 실패: {type(e).__name__}: {e}")
    ok2, why2 = paste_landed(text, before, focused=focused)
    return ok2, ("" if ok2 else why2), True


def fast_type_text(text: str, g=None, copy=None, sleeper=None, guard=None) -> str:
    """빠른판 전용 글자 입력: 클립보드 복사 → type_clip_ms(30ms) → ctrl+v → type_paste_ms(60ms).
    원본 B.type_text 의 0.1초 + 0.2초 대기를 없앤다. 복사·붙여넣기가 실패했을 때만 타이핑으로 폴백.
    11차: guard(붙여넣기 직전 포커스 확인 함수 — (계속?, 설명) 를 돌려준다)를 주면 복사 전에 한 번 부른다.
      False 면 붙여넣지 않고 '입력 건너뜀 — …' 을 돌려준다(딴 창에 글자가 들어가는 것을 막는다).
      True 여도 설명이 있으면('포커스 되찾음' 등) 반환 문구 뒤에 붙인다."""
    sleep = sleeper or time.sleep
    copy = copy or _clip_copy
    guard_note = ""
    try:
        g = g or B._pyautogui()
        if guard is not None:
            ok_g, why_g = guard()
            if not ok_g:
                note(f"붙여넣기 건너뜀: {why_g}")
                return f"{TYPE_SKIP} — {why_g}"
            guard_note = str(why_g or "")
        copy(text)
        clip_s = max(0, cfg_int("type_clip_ms", 30)) / 1000.0
        if clip_s > 0:
            sleep(clip_s)
        g.hotkey("ctrl", "v")
        mark_synth_input()        # 14차: 우리가 보낸 붙여넣기(합성 입력) — 사람 입력으로 착각하지 않게
        paste_s = max(0, cfg_int("type_paste_ms", 60)) / 1000.0
        if paste_s > 0:
            sleep(paste_s)
        return "붙여넣기로 입력" + (f"({guard_note})" if guard_note else "")
    except Exception:                                         # noqa: BLE001
        try:
            g = g or B._pyautogui()
            g.write(text, interval=0.03)
            mark_synth_input()
            return "타이핑으로 입력"
        except Exception as e:                                # noqa: BLE001
            note(f"빠른 입력 실패: {e}")
            return "입력 실패"


def _fast_open_item(name: str, prev_thumb, do_change) -> tuple:
    try:
        import uiautomation as auto
    except Exception as e:                                    # noqa: BLE001
        return False, f"UIA 없음: {e}"
    nm = (name or "").strip()
    if os.path.splitext(nm)[1].lower() in B.NO_OPEN_EXT:
        return False, f"{name!r} 은 프로그램·스크립트라 open 으로 열지 않음(대표님께 물어보세요)"
    top = B._target(auto)
    if top is None:
        return False, "열 창이 없음"
    path = None
    try:
        h = top.NativeWindowHandle
        folder = B._shell_folder(h) if h else None
        path = B.resolve_file(folder, name) if folder else None
    except Exception:                                         # noqa: BLE001
        path = None
    if path:
        if os.path.splitext(path)[1].lower() in B.NO_OPEN_EXT:
            return False, f"{os.path.basename(path)!r} 은 프로그램·스크립트라 open 으로 열지 않음(대표님께 물어보세요)"
        try:
            os.startfile(path)                                # noqa: S606
            do_change(float(CFG.get("pause_open") or 0.6), cfg_float("wait_change_timeout", 2.0))
            B._remember_foreground(auto)
            return True, f"{os.path.basename(path)!r} 열기"
        except OSError as e:
            note(f"파일 열기 실패 → 더블클릭: {e}")
    ctrl = B.find_control(name)
    if ctrl is None:
        return False, f"{name!r} 항목을 찾지 못함(목록 항목 이름을 그대로 쓰세요)"
    try:
        ctrl.DoubleClick(simulateMove=False)
        do_change(0.4, float(CFG.get("double_click_change_timeout") or 2.5))
        B._remember_foreground(auto)
        return True, f"{name!r} 더블클릭"
    except Exception as e:                                    # noqa: BLE001
        return False, f"{name!r} 더블클릭 실패: {e}"


SEQ_ALLOWED = ("click_xy", "double_click_xy", "click", "double_click", "key", "hotkey", "type", "확대", "wait")

# 연속 안에서 동작 사이 간격(초). config pause_sequence 로 조정(기본 60ms = 0.06).
def _seq_gap() -> float:
    return max(0.0, float(CFG.get("pause_sequence", 0.06)))


def validate_sequence(act: dict) -> tuple:
    """연속 행동 검사 → (동작 목록, 오류 문자열 또는 None). 중첩·허용 밖 행동은 실패."""
    seq = act.get("동작")
    if not isinstance(seq, list) or not seq:
        return [], "연속의 '동작' 목록이 비어 있음"
    if len(seq) > 40:
        return [], f"연속 동작이 너무 많음({len(seq)}개, 최대 40)"
    for i, d in enumerate(seq):
        if not isinstance(d, dict):
            return [], f"연속 {i + 1}번째 동작이 JSON 객체가 아님"
        k = str(d.get("행동") or "").strip()
        if k not in SEQ_ALLOWED:
            return [], f"연속 안에는 {'·'.join(SEQ_ALLOWED)} 만 허용 — {k!r} 불가"
    return list(seq), None


def run_sequence(act: dict, prev_thumb=None, prefetch: bool = False) -> tuple:
    """연속 행동 실행 → (성공?, 설명, 행동_ms, 대기_ms).
    각 동작을 짧은 간격(pause_sequence)으로 차례로 실행하고, 끝나고 한 번만 화면 변화를 확인한다.
    prefetch=True 면 끝의 화면 변화 확인(wait_change)을 생략하고 곧바로 캡처·요청하게 둔다."""
    t0 = time.perf_counter()
    seq, err = validate_sequence(act)
    if err:
        return False, err, int((time.perf_counter() - t0) * 1000), 0
    acts_ms = 0
    waits_ms = 0
    done = 0
    for i, d in enumerate(seq):
        if B.STOP.is_set():
            break
        ok, how, a_ms, w_ms = run_action(d, None, fast=True)
        acts_ms += a_ms
        waits_ms += w_ms
        if not ok:
            total = time.perf_counter() - t0
            return (False, f"연속 {i + 1}/{len(seq)}번째 실패: {how}",
                    int(max(0.0, total - waits_ms / 1000.0) * 1000), int(waits_ms))
        done += 1
        if i < len(seq) - 1:
            gap = _seq_gap()
            if gap > 0:
                tg = time.perf_counter()
                time.sleep(gap)
                waits_ms += int((time.perf_counter() - tg) * 1000)
    # 끝나고 한 번만 화면 변화 확인(짧게) — 프리페치 모드에서는 생략
    if not prefetch:
        tc = time.perf_counter()
        wait_change(prev_thumb, 0.0, float(CFG.get("click_change_timeout") or 0.4))
        waits_ms += int((time.perf_counter() - tc) * 1000)
    total = time.perf_counter() - t0
    return (done > 0, f"연속 {done}개 실행",
            int(max(0.0, total - waits_ms / 1000.0) * 1000), int(waits_ms))


def run_action(act: dict, prev_thumb=None, fast: bool = False, prefetch: bool = False) -> tuple:
    """행동 1개 실행 → (성공?, 설명, 행동_ms, 대기_ms). 원본 run_action 과 같은 행동을 빠른 대기로.
    fast=True(연속 안의 동작): 개별 pause_*·화면 변화 확인을 생략한다(간격은 run_sequence 가 동작 사이에 pause_sequence 로 넣음).
    prefetch=True: change() 는 최소 대기(min_wait)만 쉬고 화면 변화 확인(wait_change)을 하지 않는다(끝나면 곧바로 캡처·요청).
      type 뒤 pause_type 도 더 얹지 않는다(fast_type_text 의 type_paste_ms 60ms 뒤 곧바로 캡처)."""
    t0 = time.perf_counter()
    waits = [0.0]

    def pause(sec: float) -> None:
        if fast:          # 연속 안에서는 동작 사이 간격을 run_sequence 가 한 번만 넣는다
            return
        sec = max(0.0, float(sec))
        if sec <= 0:
            return
        t = time.perf_counter()
        time.sleep(sec)
        waits[0] += time.perf_counter() - t

    def change(min_wait: float, timeout: float) -> None:
        if fast:
            return
        t = time.perf_counter()
        if prefetch:
            if min_wait > 0:
                time.sleep(min_wait)
        else:
            wait_change(prev_thumb, min_wait, timeout)
        waits[0] += time.perf_counter() - t

    def finish(ok: bool, how: str) -> tuple:
        total = time.perf_counter() - t0
        wait_s = min(waits[0], total)
        return ok, how, int((total - wait_s) * 1000), int(wait_s * 1000)

    mode = current_mode()
    dry = mode in ("dry", "guide")
    bg = mode == "background"
    tag_dry = f" — {mode}(입력 생략)"
    g = None if dry else B._pyautogui()   # pyautogui 설정(FailSafe·PAUSE)은 원본 그대로. dry/guide 는 안 부른다
    kind = str(act.get("행동") or "").strip()

    if kind in ("run", "launch"):
        cmd = str(act.get("명령") or act.get("경로") or "").strip()
        if not cmd:
            return finish(False, "실행 명령이 비어 있음")
        if dry:
            return finish(True, f"{cmd} 실행{tag_dry}")
        import subprocess
        before_h = foreground_hwnd()                      # 12차: 새 창이 맨 앞으로 오는지 보려고 미리 적어 둔다
        subprocess.Popen(["cmd", "/c", "start", "", cmd])
        if prefetch:
            # 12차(11차 §4-②): 프리페치 모드의 change() 는 최소 대기만 하므로, 새 창이 맨 앞으로 올 때까지
            #   여기서 직접 기다린다(최대 run_wait_ms). 늦게 뜨는 앱이면 다음 단계 기준 창이 옛 창으로 잡힌다.
            pause(float(CFG.get("pause_run") or 0.6))
            wait_new_foreground(before_h, 0.0, cfg_int("run_wait_ms", 1200))
        else:
            change(float(CFG.get("pause_run") or 0.6), cfg_float("wait_change_timeout", 2.0))
        # 14차: 방금 띄운 새 창(맨 앞 창)의 PID 를 '이번 작업이 직접 연 창'으로 등록한다
        try:
            h_now = foreground_hwnd()
            if h_now and h_now != before_h:
                register_self_pid(_window_pid(h_now))
        except Exception:                                     # noqa: BLE001
            pass
        try:
            import uiautomation as auto
            B._remember_foreground(auto)
        except Exception:                                     # noqa: BLE001
            pass
        return finish(True, f"{cmd} 실행")

    if kind in ("click", "double_click"):
        dbl = kind == "double_click"
        name = str(act.get("이름") or "").strip()
        # 10차(Freefall 요소 번호): "#N" 으로 지정하면 방금 표의 좌표로 누르고, 직전 제자리인지 다시 확인한다.
        num = act.get("번호") if act.get("번호") is not None else act.get("n")
        if num is not None and not name:
            ok_e, info, why_e = element_target(num)
            if not ok_e:
                return finish(False, why_e)
            name = str(info.get("name") or "")
            role = str(info.get("role") or "요소")
            if dry:
                return finish(True, f"#{int(num)} {role} '{name[:12]}' "
                                    f"{'더블클릭' if dbl else '클릭'}{tag_dry}")
            ok_v, why_v = element_still_valid(info)
            if not ok_v:
                return finish(False, why_v)
            sx, sy = int(info.get("sx") or 0), int(info.get("sy") or 0)
            mark_cursor(sx, sy, f"#{num} {name[:12]}")
            if bg:
                ok_b, how_b = background_click(sx, sy, double=dbl)
                if not ok_b:
                    return finish(False, how_b)
            else:
                mouse_click(sx, sy, double=dbl)
            if dbl:
                change(float(CFG.get("pause_double_click") or 0.2), float(CFG.get("double_click_change_timeout") or 2.5))
            else:
                pause(float(CFG.get("pause_click") or 0.10))
            return finish(True, f"#{int(num)} '{name[:12]}' {'더블클릭' if dbl else '클릭'}(번호 지정)")
        if dry:
            if name:
                how_d = f"{name!r} {'더블클릭' if dbl else '클릭'}"
            else:
                how_d = f"좌표 {'더블클릭' if dbl else '클릭'}({act.get('x')},{act.get('y')})"
            return finish(True, f"{how_d}{tag_dry}")
        wt = B.window_title()
        if name and wt and (name.lower() == wt.lower() or (len(name) >= 4 and name.lower() in wt.lower() and name.lower().endswith(("탐색기", "explorer")))):
            return finish(False, f"{name!r} 은 지금 창 제목이라 누르지 않음 — 창 안 '목록 항목'의 이름(파일 이름 등)으로 click/double_click_xy/open 하세요")
        ctrl = B.find_control(name, str(act.get("종류") or "")) if name else None
        if ctrl is not None:
            try:
                cpt = _control_center(ctrl)                # 8차: 클릭 전 대상 위치에 잠깐 동그라미
                if cpt is not None:
                    mark_cursor(cpt[0], cpt[1], f"{'더블클릭' if dbl else '클릭'} {name}")
                (ctrl.DoubleClick if dbl else ctrl.Click)(simulateMove=False)
                B._LAST["ctrl"] = ctrl
                if dbl:
                    change(float(CFG.get("pause_double_click") or 0.2), float(CFG.get("double_click_change_timeout") or 2.5))
                    try:
                        import uiautomation as auto
                        B._remember_foreground(auto)
                    except Exception:                         # noqa: BLE001
                        pass
                else:
                    pause(float(CFG.get("pause_click") or 0.10))
                return finish(True, f"{name!r} {'더블클릭' if dbl else '클릭'}(UIA)")
            except Exception as e:                            # noqa: BLE001
                note(f"UIA 클릭 실패 → 좌표 클릭: {e}")
        if act.get("x") is not None and act.get("y") is not None:
            sx, sy = to_screen_fast(act["x"], act["y"])
            mark_cursor(sx, sy, f"{'더블클릭' if dbl else '클릭'} {name}".strip())   # 8차
            if bg:
                ok_b, how_b = background_click(sx, sy, double=dbl)
                if not ok_b:
                    return finish(False, how_b)
                if dbl:
                    change(float(CFG.get("pause_double_click") or 0.2), float(CFG.get("double_click_change_timeout") or 2.5))
                else:
                    pause(float(CFG.get("pause_click") or 0.10))
                return finish(True, how_b)
            mouse_click(sx, sy, double=dbl)
            if dbl:
                change(float(CFG.get("pause_double_click") or 0.2), float(CFG.get("double_click_change_timeout") or 2.5))
            else:
                pause(float(CFG.get("pause_click") or 0.10))
            return finish(True, f"좌표 {'더블클릭' if dbl else '클릭'}({act['x']},{act['y']})")
        return finish(False, f"{name!r} 컨트롤을 찾지 못함(목록에 있는 이름 그대로 쓰거나 사진 좌표로 click_xy)")

    if kind in ("click_xy", "double_click_xy"):
        dbl = kind == "double_click_xy"
        label = f"좌표 {'더블클릭' if dbl else '클릭'}({act.get('x')},{act.get('y')})"
        if dry:
            return finish(True, f"{label}{tag_dry}")
        sx, sy = to_screen_fast(act.get("x") or 0, act.get("y") or 0)
        mark_cursor(sx, sy, label)                         # 8차: 클릭 직전 대상 위치에 잠깐 동그라미
        if bg:
            ok_b, how_b = background_click(sx, sy, double=dbl)
            if not ok_b:
                return finish(False, how_b)
            label = how_b
        else:
            # 12차: 누르기 전에 '이 단계 화면을 물을 때의 맨 앞 창'이 지금도 맨 앞인지 확인한다
            #   (다르면 되찾는다). 다른 창이 맨 앞이면 같은 좌표가 딴 창을 눌러 헛돈다.
            #   연속 안(fast)은 앞 동작이 창을 바꾸는 중이라 기준을 안 쓴다(type 와 같은 규칙).
            ok_cf, why_cf = ensure_foreground(type_expect_hwnd(fast))
            if why_cf:
                label = f"{label} · {why_cf}"
            mouse_click(sx, sy, double=dbl)
        if dbl:
            change(float(CFG.get("pause_double_click") or 0.2), float(CFG.get("double_click_change_timeout") or 2.5))
        else:
            pause(float(CFG.get("pause_click") or 0.10))
        return finish(True, label)

    if kind == "open":
        nm = str(act.get("이름") or act.get("파일") or "")
        if dry:
            return finish(True, f"{nm!r} 열기{tag_dry}")
        ok, how = _fast_open_item(nm, prev_thumb, change)
        return finish(ok, how)

    if kind == "focus":
        nm = str(act.get("이름") or act.get("창") or "")
        if dry:
            return finish(True, f"{nm!r} 창으로 바꿈{tag_dry}")
        ok, how = _fast_focus_window(nm, prev_thumb, None)
        return finish(ok, how)

    if kind == "type":
        text = str(act.get("텍스트") or "")
        num_t = act.get("번호") if act.get("번호") is not None else act.get("n")
        if num_t is not None:                                 # 10차: 번호로 지정한 입력칸에 넣기
            ok_e, info, why_e = element_target(num_t)
            if not ok_e:
                return finish(False, why_e)
            name_t = str(info.get("name") or "")
            if any(w_ in (name_t + str(info.get("type") or "")).lower() for w_ in ("비밀번호", "password", "암호", "card")):
                return finish(False, f"#{int(num_t)} '{name_t[:12]}' 은(는) 비밀번호·카드 입력칸 → 입력하지 않음")
            if dry:
                return finish(True, f"'{text[:20]}' 입력 #{int(num_t)}{tag_dry}")
            ok_v, why_v = element_still_valid(info)
            if not ok_v:
                return finish(False, why_v)
            sx_t, sy_t = int(info.get("sx") or 0), int(info.get("sy") or 0)
            mark_cursor(sx_t, sy_t, f"입력 #{num_t} '{text[:12]}'")
            if bg:
                how_t = background_type_text(text)
                if not prefetch:
                    pause(float(CFG.get("pause_type") or 0.10))
                return finish(True, f"'{text[:20]}' #{int(num_t)} {how_t}")
            # 11차: 이 칸이 있는 창이 맨 앞인지 확인(다르면 되찾는다) — 붙여넣기 직전에도 한 번 더 본다
            expect_t = type_expect_hwnd(fast)
            ok_f, why_f = ensure_foreground(expect_t)
            if not ok_f:
                return finish(False, f"'{text[:20]}' #{int(num_t)} 입력 전 {why_f}")
            mouse_click(sx_t, sy_t)
            pause(float(CFG.get("pause_click") or 0.10))
            before_t = _focused_text_value() if CFG.get("type_verify", True) else None
            how_t = fast_type_text(text, guard=lambda: ensure_foreground(expect_t)) if expect_t else fast_type_text(text)
            if how_t.startswith(TYPE_SKIP):
                return finish(False, f"'{text[:20]}' #{int(num_t)} {how_t}")
            if CFG.get("type_verify", True):                   # 11차: 실제로 들어갔는지 값으로 확인
                ok_l, why_l, again_t = type_verify_or_retry(
                    text, before_t,
                    lambda: fast_type_text(text, guard=lambda: ensure_foreground(expect_t))
                    if expect_t else fast_type_text(text))
                if again_t:                                   # 12차: 한 번 더 붙여넣어 들어갔으면 통과
                    how_t = f"{how_t} + 재시도"
                if not ok_l:
                    return finish(False, f"'{text[:20]}' #{int(num_t)} 반영 확인 실패 — {why_l}")
            if not prefetch:
                pause(float(CFG.get("pause_type") or 0.10))
            return finish(True, f"'{text[:20]}' #{int(num_t)} {how_t}")
        if dry:
            return finish(True, f"'{text[:20]}' 입력{tag_dry}")
        if B.focused_is_password():
            return finish(False, "현재 커서가 비밀번호/카드 입력칸 → 입력하지 않음")
        if bg:
            ept = _editable_center()
            mark_cursor(ept[0], ept[1], f"입력 '{text[:12]}'")     # 8차: 입력 직전 대상 위치 표시
            how = background_type_text(text)
            if not prefetch:
                pause(float(CFG.get("pause_type") or 0.10))
            return finish(True, f"'{text[:20]}' {how}")
        # 11차: 붙여넣기 전에 '맨 앞 창'이 이 단계 화면 때의 창인지 확인한다(다르면 되찾는다).
        #      background 모드는 창을 맨 앞으로 가져오지 않는 모드라 위에서 이미 끝났다(검토 지적 ①).
        expect_t = type_expect_hwnd(fast)
        ok_f, why_f = ensure_foreground(expect_t)
        if not ok_f:
            return finish(False, f"'{text[:20]}' 입력 전 {why_f}")
        moved = B.focus_editable()
        if not moved:
            return finish(False, "입력할 칸(Edit/Document)을 찾지 못함")
        ept = _editable_center()
        mark_cursor(ept[0], ept[1], f"입력 '{text[:12]}'")         # 8차: 입력 직전 대상 위치 표시
        before_t = _focused_text_value() if CFG.get("type_verify", True) else None
        how = fast_type_text(text, guard=lambda: ensure_foreground(expect_t)) if expect_t else fast_type_text(text)
        if how.startswith(TYPE_SKIP):
            return finish(False, f"'{text[:20]}' {how}")
        if CFG.get("type_verify", True):                       # 11차: 실제로 들어갔는지 값으로 확인(헛성공 방지)
            ok_l, why_l, again_t = type_verify_or_retry(
                text, before_t,
                lambda: fast_type_text(text, guard=lambda: ensure_foreground(expect_t))
                if expect_t else fast_type_text(text))
            if again_t:                                       # 12차: 한 번 더 붙여넣어 들어갔으면 통과
                how = f"{how} + 재시도"
            if not ok_l:
                return finish(False, f"'{text[:20]}' 반영 확인 실패 — {why_l}")
        if not prefetch:
            # 프리페치 모드: fast_type_text 가 붙여넣기 뒤 type_paste_ms(60ms)만 쉬고 끝나므로
            # 곧바로 캡처한다(pause_type 를 더 얹지 않음)
            pause(float(CFG.get("pause_type") or 0.10))
        return finish(True, f"'{text[:20]}' {how}")

    if kind == "key":
        k = str(act.get("키") or "enter")
        if dry:
            return finish(True, f"{k} 키{tag_dry}")
        if bg:
            ok_k, how_k = background_key([k])
            if not ok_k:
                return finish(False, how_k)
            pause(float(CFG.get("pause_key") or 0.07))
            return finish(True, how_k)
        mark_synth_input()                            # 14차: 우리가 보낸 키 — 사람 입력으로 착각하지 않게
        g.press(k)
        mark_synth_input()
        pause(float(CFG.get("pause_key") or 0.07))
        return finish(True, f"{k} 키")

    if kind == "hotkey":
        keys = act.get("키") or []
        if isinstance(keys, str):
            keys = [x.strip() for x in keys.replace("+", ",").split(",") if x.strip()]
        if not keys:
            return finish(False, "키 조합이 비어 있음")
        if dry:
            return finish(True, f"{'+'.join(keys)}{tag_dry}")
        if bg:
            ok_k, how_k = background_key(keys)
            if not ok_k:
                return finish(False, how_k)
            pause(float(CFG.get("pause_hotkey") or 0.10))
            return finish(True, how_k)
        mark_synth_input()                            # 14차: 합성 키조합
        g.hotkey(*keys)
        mark_synth_input()
        pause(float(CFG.get("pause_hotkey") or 0.10))
        return finish(True, f"{'+'.join(keys)}")

    if kind == "스크롤":
        direction = str(act.get("방향") or "아래")
        n_amt = max(1, int(act.get("양") or cfg_int("instant_scroll", 3)))
        delta = -n_amt if direction == "아래" else n_amt      # pyautogui.scroll: 음수=아래, 양수=위
        if dry:
            return finish(True, f"스크롤 {direction} {n_amt}{tag_dry}")
        if bg:
            cx, cy = _get_cursor()
            ok_s, how_s = background_wheel(delta * 120, cx, cy)
            if not ok_s:
                return finish(False, how_s)
            pause(0.02)
            return finish(True, how_s)
        g.scroll(delta)
        mark_synth_input()            # 14차: 합성 스크롤
        pause(0.05)
        return finish(True, f"스크롤 {direction} {n_amt}")

    if kind == "클릭":
        cx, cy = _get_cursor()
        bt = str(act.get("단추") or act.get("button") or "").strip().lower()
        button = ("right" if bt in ("오른쪽", "right", "우", "우클릭")
                  else ("middle" if bt in ("가운데", "middle", "중간", "휠") else "left"))
        dbl_c = bool(act.get("더블") or act.get("double"))
        cname = ("우클릭" if button == "right" else ("가운데클릭" if button == "middle" else "클릭"))
        if dbl_c:
            cname = "더블" + cname
        if dry:
            return finish(True, f"{cname}{tag_dry}")
        mark_cursor(cx, cy, cname)                        # 8차: 클릭 직전 대상 위치에 잠깐 동그라미
        if bg:
            if button != "left":
                return finish(False, f"background 모드에서는 {cname} 을 하지 않습니다(포인터를 움직이지 않는 방식이라 단추를 고를 수 없음)")
            ok_c, how_c = background_click(cx, cy, double=dbl_c)
            if not ok_c:
                return finish(False, how_c)
            pause(float(CFG.get("pause_click") or 0.10))
            return finish(True, how_c)
        else:
            ok_cc, why_cc = ensure_foreground(type_expect_hwnd(fast))   # 12차: click_xy 와 같은 포커스 확인
            if why_cc:
                cname = f"{cname}({why_cc})"
        mouse_click(cx, cy, button=button, double=dbl_c)
        pause(float(CFG.get("pause_click") or 0.10))
        return finish(True, f"{cname}({cx},{cy})")

    if kind in ("확대", "inspect", "부분확대", "zoom"):
        # 10차(Freefall inspect X Y W H): 화면 일부를 원본 해상도로 잘라 다음 판단 사진 맨 앞에 붙인다.
        # 입력을 하지 않는 읽기 전용 행동이라 dry·guide 모드에서도 실제로 동작한다.
        try:
            xz = float(act.get("x") or 0)
            yz = float(act.get("y") or 0)
            wz = float(act.get("w") or act.get("가로") or 0)
            hz = float(act.get("h") or act.get("세로") or 0)
        except Exception:                                     # noqa: BLE001
            return finish(False, f"확대 영역 형식 오류: {act}")
        if wz <= 0 or hz <= 0:
            return finish(False, "확대는 w·h 가 양수인 사각형이 필요합니다")
        ok_i, how_i = request_inspect(xz, yz, wz, hz)
        return finish(ok_i, how_i)

    if kind == "wait":
        sec_w = min(10.0, max(0.0, float(act.get("초") or 1)))
        if fast:
            # 12차: 연속 안의 wait 는 실제로 그만큼 쉰다(fast 의 pause 는 0 을 돌려준다).
            #   엣지 실사용에서 모델이 연속 [click_xy, wait] 를 보내 '허용 밖'으로 실패했다.
            t_w = time.perf_counter()
            time.sleep(sec_w)
            waits[0] += time.perf_counter() - t_w
        else:
            pause(sec_w)
        return finish(True, f"대기 {round(sec_w, 2)}초")

    if kind == "ask":
        q = str(act.get("질문") or "계속할까요?")
        ok = B.ask_confirm(q)
        return finish(True, ("사용자 승인" if ok else "사용자 거부"))

    if kind == "done":
        return finish(True, str(act.get("요약") or "완료"))

    if kind == "연속":
        return run_sequence(act, prev_thumb, prefetch=prefetch)

    return finish(False, f"알 수 없는 행동: {kind!r}")


# ────────────────────────────── "말"(하면서 말하기) ──────────────────────────────
def speak(step: int, speech: str, overlay=None) -> bool:
    """모델 응답의 '말'(짧은 해설)이 있으면 ① 표준출력 {"단계":n,"말":"..."} ② 오버레이 ③ 로그(종류:"말") 로 낸다.
    말이 없으면 아무것도 하지 않고 False."""
    speech = str(speech or "").strip()[:200]
    if not speech:
        return False
    emit({"단계": int(step), "말": speech})
    LOG.write({"종류": "말", "단계": int(step), "말": speech})
    if overlay is not None:
        try:
            overlay.step(int(step), speech)
        except Exception:                                     # noqa: BLE001
            pass
    return True


# ────────────────────────────── 프리페치(판단-동작 겹치기) ──────────────────────────────
def ask_async(brain, system: str, user_text: str, image_b64=None, frames: int = 1,
              step: int = 0) -> Future:
    """대장 요청을 백그라운드 스레드로 보낸다 → Future(결과는 (txt, ms)). brain.lock 이 동시 요청 1개를 지킨다.
    frames·step 은 Brain.ask 로 그대로 넘긴다(stream_mode 면 SSE 로 먼저 묻고 스트림 로그에 남김)."""
    fut: Future = Future()

    def _work() -> None:
        try:
            fut.set_result(brain.ask(system, user_text, image_b64, frames=frames, step=step))
        except BaseException as e:                            # noqa: BLE001
            try:
                fut.set_exception(e)
            except Exception:                                 # noqa: BLE001
                pass

    threading.Thread(target=_work, name="biseo-빠름-요청", daemon=True).start()
    return fut


def prefetch_adopt(req_thumb, now_thumb, thr: float | None = None) -> tuple:
    """프리페치 응답을 그대로 쓸지 → (같음?, 썸네일 차이).
    요청 때 썸네일과 지금 썸네일 차이가 prefetch_change_threshold(기본 1.0) 미만이면 '충분히 같음' → 응답 채택.
    그 이상이면 '그 사이 화면이 바뀜' → 새 캡처로 한 번 더 묻는다."""
    if thr is None:
        thr = cfg_float("prefetch_change_threshold", 1.0)
    d = thumb_diff(req_thumb, now_thumb)
    return (d < float(thr)), d


def prefetch_screen_changed(req_thumb, prev_thumb, thr: float | None = None) -> tuple:
    """4차: 프리페치 요청 썸네일이 동작 전 썸네일(이전_thumb)과 '충분히 다른가' → (바뀜?, 차이).
    차이 >= change_threshold(기본 1.0) 이면 화면이 바뀐 것 → 프리페치 채택 후보.
    미만이면 아직 동작 전 화면 그대로일 수 있음 → 프리페치 응답을 버리고 동기 질문."""
    if thr is None:
        thr = cfg_float("change_threshold", 1.0)
    if not req_thumb or not prev_thumb:
        return True, thumb_diff(req_thumb, prev_thumb)      # 비교 불가(캡처 실패 등) → 예전처럼 진행
    d = thumb_diff(req_thumb, prev_thumb)
    return (d >= float(thr)), d


def action_target(act: dict) -> str:
    """행동을 사람이 읽는 짧은 대상 글로 — '연속 3개'·'메모장'·'320,68' 등. 12차: main 의 반복 판정과 공유."""
    what = str(act.get("행동") or "?").strip() or "?"
    if what == "연속":
        dlist = act.get("동작")
        return f"{len(dlist)}개" if isinstance(dlist, list) else ""
    return str(act.get("이름") or act.get("명령") or act.get("질문") or act.get("텍스트")
               or (("%s,%s" % (act.get("x"), act.get("y"))) if act.get("x") is not None else "") or "")


def action_history_key(act: dict) -> str:
    """같은 행동 반복 판정용 키. 11차: 연속은 개수만이 아니라 동작 내용까지 넣어 견준다. 12차: main 밖으로 꺼냄."""
    what = str(act.get("행동") or "?").strip() or "?"
    target = action_target(act)
    if what == "연속":
        try:
            inner = json.dumps(act.get("동작"), ensure_ascii=False, sort_keys=True)
        except Exception:                                     # noqa: BLE001
            inner = str(act.get("동작"))
        return f"{what} {target} {inner[:240]}"
    return f"{what} {target}"


def action_typed_texts(act: dict) -> list:
    """4차 안전장치: 이 행동이 입력하는 글자 목록 — type 이면 [텍스트], 연속이면 안쪽 type 들의 텍스트."""
    k = str(act.get("행동") or "").strip()
    if k == "type":
        t = str(act.get("텍스트") or "")
        return [t] if t.strip() else []
    if k == "연속":
        out = []
        for d in (act.get("동작") or []):
            if isinstance(d, dict) and str(d.get("행동") or "").strip() == "type":
                t = str(d.get("텍스트") or "")
                if t.strip():
                    out.append(t)
        return out
    return []


def same_typed_text(a: str, b: str) -> bool:
    """띄울 공백을 무시하고 같은 글자인가(' 안녕하세요' == '안녕하세요')."""
    return " ".join(str(a).split()) == " ".join(str(b).split())


def repeats_typed_text(act: dict, prev_typed: list) -> str:
    """4차 안전장치: 새 행동이 직전에 입력한 글자와 같은 글자를 또 type 하려는가 → 그 글자(없으면 "")."""
    if not prev_typed:
        return ""
    for t in action_typed_texts(act):
        if any(same_typed_text(t, p) for p in prev_typed):
            return t
    return ""


def repeat_typed_hint(text: str) -> str:
    """11차: 같은 글자를 또 입력하려는데 화면이 그대로일 때 '같은글자 재질문'에 붙이는 한 줄.
    모델이 같은 답을 되풀이하지 않도록 '다른 방법 또는 됐으면 done' 을 분명히 말해 준다."""
    t = str(text or "").strip()[:30]
    return (f"\n※ 방금 '{t}' 를 입력했는데 화면이 그대로다 — 같은 글자를 다시 입력하지 마라."
            " 화면에 찾는 결과가 이미 보이면 지금 바로 {\"행동\":\"done\",\"요약\":\"<화면에서 읽은 답>\"},"
            " 아직이면 다른 위치·다른 방법(번호 클릭·주소창·더블클릭)을 써라.")


REPEAT_CONFIRM_HINT = ("\n※ 같은 동작을 3번 반복했다(또는 같은 행동이 3번 실패했다). 지금 화면에 목표한 결과(찾는 내용·답)가 이미 보이면"
                       " 더 조작하지 말고 {\"행동\":\"done\",\"요약\":\"<화면에서 읽은 답>\"} 만 답하라."
                       " 아직이면 지금 화면에서 다음에 할 행동 하나를 JSON 그대로 답하라 — 그 행동을 실행하고 계속한다"
                       " (방금 한 동작을 또 반복하지 말고 다른 좌표·다른 방법으로).")


def repeat_confirm_prompt(user_text: str) -> str:
    """11차: 반복 3회 가드에서 마지막 '완료 확인' 질문에 붙이는 한 줄."""
    return str(user_text or "") + REPEAT_CONFIRM_HINT


def save_frame(step: int, img) -> None:
    """단계 화면을 logs/frames/NN.jpg 로 저장(config save_frames)."""
    if not img or not CFG.get("save_frames"):
        return
    try:
        fd = LOG.path.parent / "frames"
        fd.mkdir(parents=True, exist_ok=True)
        (fd / ("%02d.jpg" % step)).write_bytes(base64.b64decode(img))
    except Exception:                                         # noqa: BLE001
        pass


# ────────────────────────────── 메인 ──────────────────────────────
def main(argv=None) -> int:
    global _ESC_WATCHER_STARTED
    # 8차: CLI 인자(--모드/--명령/--말하기/--voice-file/--듣기) 해석 + 모드·즉시명령·음성·계속 듣기
    cli = parse_cli(sys.argv[1:] if argv is None else list(argv))
    mode = resolve_mode(cli.get("mode"))
    CFG["mode"] = mode
    speech_on = bool(cli.get("say"))
    if cli.get("listen"):
        return run_listen(mode=mode, say=speech_on, once=bool(cli.get("listen_once")))
    voice_file = cli.get("voice_file")
    instant_text = cli.get("instant")
    goal = str(cli.get("goal") or "").strip()
    final_msg = ""
    if voice_file:
        vtext, vmsg = recognize_any_wav(voice_file)
        if vtext:
            note(f"음성 인식 → 목표: {vtext}")
            goal = vtext
        else:
            note(f"음성 인식 실패: {vmsg}")
            if not goal and not instant_text:
                emit({"완료": False, "이유": vmsg or "음성 인식을 못 했습니다"})
                if speech_on:
                    speak_text(vmsg or "음성 인식을 못 했습니다")
                return 2
    if instant_text is None and goal and parse_instant(goal) is not None:
        instant_text = goal
    if instant_text is not None:
        if parse_instant(instant_text) is not None:
            set_dpi_aware()
            res = run_instant(instant_text, mode=mode)
            final_msg = str(res.get("결과") if res.get("완료") else res.get("이유") or "")
            if speech_on and final_msg:
                speak_text(final_msg)
            return 0 if res.get("완료") else 1
        note(f"즉시 명령 문법이 아님 → 보통 흐름으로: {instant_text!r}")
        if not goal:
            goal = instant_text
    if not goal:
        note('사용법: python 화면조작_빠름.py [--모드 drive|dry|background|guide] [--명령 "<즉시명령>"] '
             '[--듣기 | --듣기-한번] [--말하기 on] "목표"')
        emit({"완료": False, "이유": "목표 문장이 없습니다"})
        return 2
    note(f"목표: {goal}")
    note(f"모드: {mode}")

    # DPI 일관성(좌표 어긋남 방지)
    set_dpi_aware()

    global _ESC_WATCHER_STARTED
    if not _ESC_WATCHER_STARTED:          # 8차: --듣기 로 main 을 반복 호출해도 Esc 감시 스레드는 한 번만
        B.start_esc_watcher()
        _ESC_WATCHER_STARTED = True
    if not _ESC2_STARTED and CFG.get("esc_esc_stop", True):   # 14차: Esc 두 번 = 완전 중지(한 번만)
        start_esc_twice_watcher()
    overlay = B.Overlay()
    brain = Brain()
    sys_prompt = system_prompt(mode)
    t_all = time.perf_counter()
    prefetch_on = bool(CFG.get("prefetch", False))
    require_change = bool(CFG.get("prefetch_require_change", True))
    prefetch_wait_s = max(0.0, cfg_float("prefetch_wait_ms", 800)) / 1000.0
    # 5차 스트림 모드: 도는 캡처 스레드 + 링 버퍼. stream_mode:false 면 stream_ctx=None → 기존 흐름 그대로.
    stream_ctx = make_stream_context()
    stream_on = stream_ctx is not None
    if stream_on:
        stream_ctx["capturer"].start()
        note(f"스트림 모드: 캡처 {stream_ctx['fps']:.1f}장/초, 링 {stream_ctx['ring'].maxlen}장, "
             f"최대 {stream_ctx['max_frames']}장 전송, SSE")
    # 13차: 연속 감시 모드 — CLI --감시/--watch 가 있으면 그 값, 없으면 설정 watch_mode 를 따른다. 스트림(도는 캡처)이 있어야 켜진다.
    watch_cli = cli.get("watch")
    watch_on = bool(CFG.get("watch_mode", False)) if watch_cli is None else bool(watch_cli)
    if watch_on and not stream_on:
        note("감시 모드: stream_mode 가 꺼져 있어 감시 모드를 켤 수 없습니다 → 보통 흐름으로 진행")
        watch_on = False
    step_limit = int(CFG["max_steps"])
    if watch_on:
        wmax = cfg_int("watch_max_steps", 0)
        if wmax > 0:
            step_limit = wmax
        prefetch_on = False              # 13차: 감시 모드에서는 동작 직후 곧바로 묻지 않고 '화면 변화'를 기다린다
    set_shown_frame(None)
    LOG.write({"종류": "시작", "목표": goal, "모드": mode, "model": brain.model, "base_url": brain.base,
               "prefetch": prefetch_on, "prefetch_require_change": require_change,
               "prefetch_wait_ms": int(round(prefetch_wait_s * 1000)),
               "stream_mode": stream_on, "stream_fps": cfg_float("stream_fps", 8),
               "stream_frames": cfg_int("stream_frames", 4), "stream_ring": cfg_int("stream_ring", 8),
               "stream_change_gate": bool(CFG.get("stream_change_gate", True)),
               "stream_heartbeat_ms": cfg_int("stream_heartbeat_ms", 250),
               "watch_mode": watch_on, "watch_min_interval_ms": cfg_float("watch_min_interval_ms", 600),
               "watch_change_threshold": cfg_float("watch_change_threshold", 0.6),
               "watch_quiet_ms": cfg_float("watch_quiet_ms", 2000),
               "watch_timeout": cfg_float("watch_timeout", 120), "watch_max_steps": step_limit,
               "element_recheck": bool(CFG.get("element_recheck", True)),
               "cursor_mark": bool(CFG.get("cursor_mark", False)),
               "pause_on_human_input": bool(CFG.get("pause_on_human_input", True)),
               "human_input_idle_ms": cfg_float("human_input_idle_ms", 400),
               "human_input_residual_ms": cfg_float("human_input_residual_ms", 400),
               "esc_esc_stop": bool(CFG.get("esc_esc_stop", True))})

    # 13차: 감시 게이트·제한 시간·통계
    watch_gate: WatchGate | None = None
    watch_deadline: float | None = None
    watch_timeout_s = max(0.0, cfg_float("watch_timeout", 120))
    watch_reactions: list[int] = []      # 깨운 뒤 모델 응답까지 걸린 ms(프레임 촬영 → 결정)
    watch_wait_ms_list: list[int] = []   # 깨울 때까지 기다린 ms
    watch_poll = max(0.005, cfg_float("watch_poll_ms", 20) / 1000.0)
    if watch_on:
        watch_gate = WatchGate(min_interval_ms=cfg_float("watch_min_interval_ms", 600),
                               threshold=cfg_float("watch_change_threshold", 0.6),
                               quiet_ms=cfg_float("watch_quiet_ms", 2000))
        if watch_timeout_s > 0:
            watch_deadline = time.time() + watch_timeout_s
        note(f"감시 모드: 최소간격 {watch_gate.min_interval_ms:.0f}ms · 화면차이 {watch_gate.threshold} · "
             f"조용 {watch_gate.quiet_ms:.0f}ms · 최대 {step_limit}단계"
             + (f" · 제한 {watch_timeout_s:.0f}초" if watch_timeout_s > 0 else ""))

    def finish_main(obj: dict, rc: int) -> int:
        """최종 JSON 출력 + 말하기용 문구 기억."""
        nonlocal final_msg
        emit(obj)
        final_msg = str(obj.get("결과") if obj.get("완료") else obj.get("이유") or "")
        return rc

    def human_pending() -> bool:
        """14차: 사람이 마우스·키보드를 움직였나(설정 pause_on_human_input 이 켜져 있을 때만)."""
        if not CFG.get("pause_on_human_input", True):
            return False
        if B.STOP.is_set():
            return False
        try:
            return bool(human_input_active())
        except Exception:                                     # noqa: BLE001
            return False

    def pause_reason_if_stopped() -> str:
        return ("사용자가 Esc 로 중단했습니다" if B.STOP.is_set()
                else "사용자가 일시정지에서 멈췄습니다")

    def pause_if_human(step_no: int, where: str) -> str | None:
        """14차: 사람 입력이면 일시정지 → '계속할까요?'. '중지' 면 main 이 rc3 로 끝낸다."""
        try:
            return human_pause_check(step_no, where,
                                     show=lambda q, _s=step_no: overlay.step(_s, q))
        except Exception as e:                                # noqa: BLE001
            note(f"일시정지 확인 실패: {type(e).__name__}: {e}")
            return None

    fails: dict[str, int] = {}
    history: list[str] = []
    history_keys: list[str] = []         # 같은 행동 반복 판정용(연속은 속 내용까지 포함 — 11차)
    last = "없음"
    steps_done = 0
    pending: dict | None = None          # 프리페치 요청: {"fut", "images", "img", "cap_ms", "thumb", "prev_thumb", "size", "seq"}
    prev_typed: list[str] = []           # 4차 안전장치: 직전 행동이 입력한 글자들(type/연속 안 type)
    prev_typed_thumb = None              # 그 행동을 결정할 때 본 화면의 썸네일
    repeat_rescues = 0                   # 12차: 가드 확인 질문의 답을 실행해 되살린 횟수

    def guard_rescue(guard_name: str, step_no: int, fail_reason: str, confirm_on: bool):
        """12차: 같은 행동 3회 반복·3번 실패 가드.
        지금 화면을 다시 보여 주며 '완료인지' 마지막으로 묻는다(11차) →
          · 답이 done            : 완료로 끝낸다(rc 0)
          · 답이 다른 행동       : 12차는 그 답을 이 단계 행동으로 실행하고 계속한다(None). 11차는 버리고 rc1 이었다.
          · 답이 없음·한도 초과 : 실패 rc 1
        돌려주는 값: rc(0/1) 이면 main 이 그대로 끝내고, None 이면 이어서 다음 단계로 간다.
        실행 결과와 기록(last·history·history_keys·prev_typed·seq_guard·thumb)은 여기서 맞춘다."""
        nonlocal repeat_rescues, last, prev_typed, prev_typed_thumb, steps_done
        nonlocal history_keys, seq_guard, thumb
        if not confirm_on or B.STOP.is_set():
            return finish_main({"완료": False, "이유": fail_reason}, 1)
        c_images, _c_cap, c_thumb, c_size, _c_seq = take_step_frames(stream_ctx)
        c_user = repeat_confirm_prompt(
            build_user_prompt(goal, step_no, last, history, c_size or screen_size(),
                              _remember_step_focus(), frames=len(c_images),
                              ages=_FRAME_AGES.get("ages")))
        c_act = None
        try:
            c_txt, _c_ai = brain.ask(sys_prompt, c_user, images_arg(c_images),
                                     frames=len(c_images), step=step_no)
            c_act = B.parse_action(c_txt)
        except Exception as e:                                # noqa: BLE001
            note(f"반복 확인 질문 실패: {type(e).__name__}: {e}")
        c_what = str(c_act.get("행동") or "").strip() if isinstance(c_act, dict) else ""
        c_sum = str(c_act.get("요약") or "완료") if isinstance(c_act, dict) else "완료"
        can_exec = (c_what not in ("", "done") and bool(CFG.get("repeat_confirm_exec", True))
                    and repeat_rescues < cfg_int("repeat_rescue_max", 2))
        # 검토 지적 ⑥(11차): 완료일 때만이 아니라 확인 질문을 했으면 답(행동)을 항상 로그에 남긴다
        LOG.write({"종류": "반복확인", "가드": guard_name, "단계": step_no, "완료": c_what == "done",
                   "답": c_what, "요약": c_sum[:120], "실행": bool(can_exec)})
        if c_what == "done":
            return finish_main({"완료": True, "결과": c_sum}, 0)
        if not can_exec:
            return finish_main({"완료": False, "이유": fail_reason}, 1)
        # 12차(11차 §4-①): 확인 질문의 답을 버리지 않고 그대로 실행한다
        #   (엣지 실사용에서 답이 옳은 '연속'이었는데 버리고 rc1 로 끝났다)
        repeat_rescues += 1
        c_target = action_target(c_act)
        emit({"단계": step_no, "하는일": f"확인답 실행: {c_what} {c_target}".strip(), "상태": "진행"})
        LOG.write({"종류": "행동", "단계": step_no, "내용": c_act, "확인답": True})
        set_shown_frame(c_size)                               # 답의 좌표 기준 = 확인 질문에 보낸 사진
        seq_guard = stream_ctx["ring"].last_seq() if stream_ctx else 0
        ok_r, how_r, _a_ms, _w_ms = run_action(c_act, c_thumb, prefetch=prefetch_on)
        thumb = c_thumb                                       # 다음 단계 프리페치 비교 기준
        last = ("성공: " if ok_r else "실패: ") + how_r
        prev_typed = action_typed_texts(c_act)
        prev_typed_thumb = c_thumb
        steps_done = step_no
        emit({"단계": step_no, "하는일": how_r[:60], "상태": "진행" if ok_r else "재시도"})
        LOG.write({"종류": "결과", "단계": step_no, "ok": ok_r, "설명": how_r, "확인답": True})
        history.append(f"{c_what} {c_target} → {'성공' if ok_r else '실패'}(확인답)")
        c_key = f"{c_what}:{c_target}"
        fails[c_key] = 0 if ok_r else fails.get(c_key, 0) + 1
        history_keys[:] = [action_history_key(c_act)]         # 반복 횟수 초기화 — 같은 동작으로 또 걸리지 않게
        return None

    def watch_note_response(step_no: int, wake: dict | None, thumb_now) -> None:
        """13차: 감시 깨움 기록('감시깨움') + 게이트 기준 갱신(모델이 본 화면·지금 시각).
        반응_ms = 깨우게 한 프레임을 찍은 시각(frame ts) → 모델 응답이 도착한 지금까지."""
        if not (watch_on and watch_gate is not None):
            return
        now_w = time.time()
        if wake is not None:
            fts = wake.get("frame_ts")
            try:
                react = int(max(0.0, now_w - float(fts)) * 1000) if fts else 0
            except Exception:                                 # noqa: BLE001
                react = 0
            watch_reactions.append(react)
            LOG.write({"종류": "감시깨움", "단계": int(step_no), "깨움": int(watch_gate.wakes),
                       "이유": wake.get("이유") or "변화",
                       "기다림_ms": int(wake.get("기다림_ms") or 0),
                       "화면차이": round(float(wake.get("차이") or 0.0), 2), "반응_ms": react})
        watch_gate.note_call(thumb_now, now_w)

    try:
        for step in range(1, step_limit + 1):
            if B.STOP.is_set():
                return finish_main({"완료": False, "이유": "사용자가 Esc 로 중단했습니다"}, 3)
            # 14차: 사람이 마우스·키보드를 움직였으면 단계 시작에서 바로 일시정지 → "계속할까요?"
            if pause_if_human(step, "단계시작") == "중지":
                return finish_main({"완료": False, "이유": pause_reason_if_stopped()}, 3)
            t_step = time.perf_counter()
            pf: dict = {}                # 이번 단계의 프리페치 기록(로그용)
            seq_cur = 0                  # 이번 판단에 쓴 마지막 프레임 seq(스트림: 동작 뒤 새 프레임 기다리는 기준)
            watch_wake: dict | None = None
            if watch_on and watch_gate is not None and step > 1:
                # 13차: 연속 감시 — 화면이 바뀌고 최소 간격이 지날 때까지 기다린다(그동안은 모델을 안 깨운다)
                # 14차: 감시 대기 중에도 사람 입력이면 바로 일시정지한다(계속이면 다시 감시 대기)
                while True:
                    w_res = watch_wait(watch_gate, stream_ctx["ring"], deadline=watch_deadline,
                                       should_stop=B.STOP.is_set, poll=watch_poll,
                                       human_check=human_pending)
                    if w_res.get("이유") == "사람입력":
                        if pause_if_human(step, "감시중") == "중지":
                            return finish_main({"완료": False, "이유": pause_reason_if_stopped()}, 3)
                        continue
                    break
                if w_res.get("이유") == "중단":
                    return finish_main({"완료": False, "이유": "사용자가 Esc 로 중단했습니다"}, 3)
                if w_res.get("이유") == "시간초과":
                    LOG.write({"종류": "감시종료", "이유": "시간초과", "단계": step,
                               "깨움": int(watch_gate.wakes), "제한_s": round(watch_timeout_s, 2)})
                    return finish_main({"완료": False,
                                        "이유": f"감시 제한 시간({watch_timeout_s:g}초)을 넘었습니다"}, 1)
                if w_res.get("이유") == "정지":
                    LOG.write({"종류": "감시종료", "이유": "조용", "단계": step,
                               "깨움": int(watch_gate.wakes), "조용_ms": int(round(watch_gate.quiet_ms))})
                    return finish_main({"완료": False,
                                        "이유": f"화면 변화가 없어 감시를 멈췄습니다({watch_gate.quiet_ms:.0f}ms 동안 그대로)"}, 1)
                wfr = w_res.get("frame") or {}
                watch_wake = {"이유": w_res.get("이유"), "기다림_ms": w_res.get("기다림_ms"),
                              "차이": w_res.get("차이"), "frame_ts": wfr.get("ts")}
                watch_wait_ms_list.append(int(w_res.get("기다림_ms") or 0))
                if w_res.get("이유") == "변화":
                    note(f"감시: 화면이 바뀜(차이 {float(w_res.get('차이') or 0):.2f}, "
                         f"{int(w_res.get('기다림_ms') or 0)}ms 기다림) → 깨움 #{int(watch_gate.wakes)}")
                elif w_res.get("이유") == "조용":
                    note(f"감시: {watch_gate.quiet_ms:.0f}ms 동안 화면 그대로 → 완료인지 한 번 묻는다")
            if pending is not None:
                # ① 앞 단계 동작 직후 보낸 요청의 응답을 받는다
                p, pending = pending, None
                images = p["images"]
                img, cap_ms, thumb = p["img"], p["cap_ms"], p["thumb"]
                size = p.get("size")
                seq_cur = int(p.get("seq") or 0)
                prev_thumb = p.get("prev_thumb")              # 그 동작을 실행하기 전(그 단계 캡처) 썸네일
                changed, d_change = prefetch_screen_changed(p["thumb"], prev_thumb)
                stale = bool(require_change and not changed)
                reask = 0
                if stale:
                    # 4차: 동작 뒤 캡처가 아직 동작 전 화면 그대로 → 옛 화면에 대한 프리페치 응답은 버린다.
                    #      wait_change 로 짧게(최대 prefetch_wait_ms) 화면 변화를 기다린 뒤 새로 캡처해 동기 질문.
                    tw = time.perf_counter()
                    wait_change(prev_thumb, 0.0, prefetch_wait_s)
                    try:
                        p["fut"].result()                     # 이미 보낸 요청은 버린다(결과·오류 무시)
                    except Exception:                         # noqa: BLE001
                        pass
                    after_g = stream_ctx["ring"].last_seq() if stream_ctx else None
                    images, cap_ms, thumb, size, seq_cur = take_step_frames(stream_ctx, after_seq=after_g)
                    img = images[-1] if images else None
                    save_frame(step, img)
                    pre_wait_ms = int((time.perf_counter() - tw) * 1000)
                    d = thumb_diff(p["thumb"], thumb)
                    extra_stale = {"프리페치": True, "프리페치_버림": True,
                                   "프리페치_대기_ms": pre_wait_ms, "재질문": 0,
                                   "화면변화": round(d_change, 2), "화면차이": round(d, 2)}
                    note(f"프리페치: 아직 화면이 안 바뀜(차이 {d_change:.2f}) → 버리고 새 화면으로 질문")
                    user_text = build_user_prompt(goal, step, last, history, size or screen_size(),
                                                  _remember_step_focus(), frames=len(images), ages=_FRAME_AGES.get("ages"))
                    try:
                        txt, ai_ms = brain.ask(sys_prompt, user_text, images_arg(images),
                                               frames=len(images), step=step)
                    except Exception as e:                    # noqa: BLE001
                        last = f"두뇌 호출 실패: {type(e).__name__}: {e}"
                        note(last)
                        emit({"단계": step, "하는일": "두뇌 호출 실패", "상태": "진행"})
                        tot = int((time.perf_counter() - t_step) * 1000)
                        log_step_timing(step, cap_ms, max(0, tot - cap_ms), 0, 0, tot, extra=extra_stale)
                        LOG.write({"종류": "프리페치", "단계": step, "버림": True,
                                   "변화": round(d_change, 2), "차이": round(d, 2), "재질문": 0})
                        time.sleep(0.2)
                        continue
                    pf = dict(extra_stale)
                    LOG.write({"종류": "프리페치", "단계": step, "버림": True,
                               "변화": round(d_change, 2), "차이": round(d, 2), "재질문": 0})
                else:
                    tw = time.perf_counter()
                    try:
                        txt, ai_ms = p["fut"].result()
                    except Exception as e:                    # noqa: BLE001
                        last = f"두뇌 호출 실패: {type(e).__name__}: {e}"
                        note(last)
                        emit({"단계": step, "하는일": "두뇌 호출 실패", "상태": "진행"})
                        tot = int((time.perf_counter() - t_step) * 1000)
                        log_step_timing(step, p["cap_ms"], max(0, tot - p["cap_ms"]), 0, 0, tot,
                                        extra={"프리페치": True, "프리페치_버림": False,
                                               "화면변화": round(d_change, 2)})
                        time.sleep(0.2)
                        continue
                    pre_wait_ms = int((time.perf_counter() - tw) * 1000)
                    # ② 응답을 기다리는 사이 화면이 또 바뀌었는지 확인
                    now_images, now_cap_ms, now_thumb, now_size, now_seq = take_step_frames(
                        stream_ctx, after_seq=seq_cur)
                    same, d = prefetch_adopt(p["thumb"], now_thumb)
                    if not same:
                        # 바뀌었으면 그 응답을 쓰지 않고 새 캡처로 한 번 더 묻는다(최대 1회)
                        reask = 1
                        note(f"프리페치: 그 사이 화면이 바뀜(차이 {d:.1f}) → 새 화면으로 한 번 더 요청")
                        images, cap_ms, thumb, size, seq_cur = now_images, now_cap_ms, now_thumb, now_size, now_seq
                        img = images[-1] if images else None
                        user_text = build_user_prompt(goal, step, last, history, size or screen_size(),
                                                      _remember_step_focus(), frames=len(images), ages=_FRAME_AGES.get("ages"))
                        try:
                            txt, ai_ms = brain.ask(sys_prompt, user_text, images_arg(images),
                                                   frames=len(images), step=step)
                        except Exception as e:                # noqa: BLE001
                            last = f"두뇌 호출 실패: {type(e).__name__}: {e}"
                            note(last)
                            emit({"단계": step, "하는일": "두뇌 호출 실패", "상태": "진행"})
                            tot = int((time.perf_counter() - t_step) * 1000)
                            log_step_timing(step, cap_ms, max(0, tot - cap_ms), 0, 0, tot,
                                            extra={"프리페치": True, "프리페치_버림": False,
                                                   "프리페치_대기_ms": pre_wait_ms,
                                                   "재질문": 1, "화면변화": round(d_change, 2),
                                                   "화면차이": round(d, 2)})
                            LOG.write({"종류": "프리페치", "단계": step, "같음": False,
                                       "차이": round(d, 2), "재질문": 1, "변화": round(d_change, 2)})
                            time.sleep(0.2)
                            continue
                    else:
                        seq_cur = now_seq
                    pf = {"프리페치": True, "프리페치_버림": False, "프리페치_대기_ms": pre_wait_ms,
                          "재질문": reask, "화면변화": round(d_change, 2), "화면차이": round(d, 2)}
                    LOG.write({"종류": "프리페치", "단계": step, "같음": bool(same),
                               "차이": round(d, 2), "재질문": reask, "변화": round(d_change, 2)})
                    save_frame(step, img)
            else:
                images, cap_ms, thumb, size, seq_cur = take_step_frames(stream_ctx)
                img = images[-1] if images else None
                save_frame(step, img)
                user_text = build_user_prompt(goal, step, last, history, size or screen_size(),
                                              _remember_step_focus(), frames=len(images), ages=_FRAME_AGES.get("ages"))
                if watch_wake is not None and watch_wake.get("이유") == "조용":
                    user_text = user_text + watch_quiet_hint()   # 13차: 조용 확인 질문 — 완료면 done, 아니면 다음 행동
                try:
                    txt, ai_ms = brain.ask(sys_prompt, user_text, images_arg(images),
                                           frames=len(images), step=step)
                except Exception as e:                        # noqa: BLE001
                    watch_note_response(step, watch_wake, thumb)   # 13차: 깨웠으면 기록·기준 갱신(응답 실패해도)
                    last = f"두뇌 호출 실패: {type(e).__name__}: {e}"
                    note(last)
                    emit({"단계": step, "하는일": "두뇌 호출 실패", "상태": "진행"})
                    tot = int((time.perf_counter() - t_step) * 1000)
                    log_step_timing(step, cap_ms, max(0, tot - cap_ms), 0, 0, tot)
                    time.sleep(0.2)
                    continue
                watch_note_response(step, watch_wake, thumb)       # 13차: 감시깨움 기록(반응_ms) + 기준 = 이 화면
            act = B.parse_action(txt)
            if act is None:
                last = f"모델 응답을 해석 못함: {txt[:120]!r}"
                note(last)
                emit({"단계": step, "하는일": "응답 해석 실패", "상태": "진행"})
                log_step_timing(step, cap_ms, ai_ms, 0, 0, int((time.perf_counter() - t_step) * 1000),
                                extra=pf or None)
                history.append(f"해석실패 {txt[:40]}")
                time.sleep(0.1)
                continue

            # 4차 안전장치(선택⑤): 직전 행동이 글자 입력(type/연속 안 type)이었고 새 응답이 같은 글자를 또 type 하려는데
            # 화면이 직전과 그대로면(변화 없음) 한 번 더 기다렸다 새로 캡처해 다시 묻는다(최대 1회).
            if prefetch_on and prev_typed and thumb and prev_typed_thumb:
                dup = repeats_typed_text(act, prev_typed)
                d_guard = thumb_diff(thumb, prev_typed_thumb)
                if dup and d_guard < cfg_float("change_threshold", 1.0):
                    t_g = time.perf_counter()
                    wait_change(thumb, 0.0, prefetch_wait_s)
                    g_after = stream_ctx["ring"].last_seq() if stream_ctx else None
                    g_images, g_cap_ms, g_thumb, g_size, g_seq = take_step_frames(stream_ctx, after_seq=g_after)
                    g_img = g_images[-1] if g_images else None
                    g_wait_ms = int((time.perf_counter() - t_g) * 1000)
                    note(f"안전장치: '{dup[:20]}' 를 또 입력하려는데 화면이 그대로(차이 {d_guard:.2f}) → 다시 질문")
                    LOG.write({"종류": "같은글자", "단계": step, "텍스트": dup[:40],
                               "화면차이": round(d_guard, 2), "기다림_ms": g_wait_ms})
                    act2, txt2, ai_ms2 = None, "", 0
                    try:
                        g_user = build_user_prompt(goal, step, last, history, g_size or screen_size(),
                                                   _remember_step_focus(), frames=len(g_images), ages=_FRAME_AGES.get("ages"))
                        g_user = g_user + repeat_typed_hint(dup)     # 11차: 같은 답을 되풀이하지 않게 한 줄 붙인다
                        txt2, ai_ms2 = brain.ask(sys_prompt, g_user, images_arg(g_images),
                                                 frames=len(g_images), step=step)
                        act2 = B.parse_action(txt2)
                    except Exception as e:                    # noqa: BLE001
                        note(f"안전장치 재질문 실패: {type(e).__name__}: {e}")
                    if act2 is not None:
                        txt, act = txt2, act2
                        images, img, cap_ms, thumb, size, seq_cur = g_images, g_img, g_cap_ms, g_thumb, g_size, g_seq
                        ai_ms = ai_ms2
                        save_frame(step, img)
                    pf["같은글자_재질문"] = 1
                    pf["같은글자_기다림_ms"] = g_wait_ms

            what = act.get("행동") or "?"
            target = action_target(act)
            said = speak(step, act.get("말"), overlay)
            emit({"단계": step, "하는일": f"{what} {target}".strip(), "상태": "진행"})
            if not said:
                overlay.step(step, f"{what} {target}".strip())
            LOG.write({"종류": "행동", "단계": step, "내용": act})

            # 위험 행동 확인 (+14차: 닫기·종료·발송·결제·삭제는 설정과 상관없이 항상 확인)
            extra = json.dumps(act.get("동작"), ensure_ascii=False) if what == "연속" else ""
            joined = f"{what} {target} {act.get('명령') or ''} {act.get('텍스트') or ''} {extra}"
            ac_reason = always_confirm_reason(act, joined) if what not in ("ask", "done", "wait") else ""
            ask_this = bool(ac_reason) and need_always_confirm(act, joined)
            if what not in ("ask", "done", "wait"):
                if ask_this:
                    LOG.write({"종류": "항상확인", "단계": step, "낱말": ac_reason, "행동": joined.strip()[:160]})
                elif CFG.get("ask_before_danger", True) and danger_needs_confirm(joined):
                    ask_this = True
            if ask_this:
                t_c = time.perf_counter()
                q_c = (f"[{ac_reason}] {joined.strip()} — 실행할까요?" if ac_reason
                       else f"{joined.strip()} — 실행할까요?")
                if not B.ask_confirm(q_c):
                    wait_ms = int((time.perf_counter() - t_c) * 1000)
                    last = "사용자가 거부함(다른 방법을 시도하라)"
                    emit({"단계": step, "하는일": "사용자 거부", "상태": "진행"})
                    log_step_timing(step, cap_ms, ai_ms, 0, wait_ms,
                                    int((time.perf_counter() - t_step) * 1000), what="사용자 거부",
                                    extra=pf or None)
                    history.append(f"{what} {target} → 거부")
                    continue

            # 14차: 행동 실행 직전에도 사람 입력 확인(모델 응답을 기다리는 사이 사람이 움직였을 수 있다)
            if pause_if_human(step, "행동전") == "중지":
                return finish_main({"완료": False, "이유": pause_reason_if_stopped()}, 3)

            # prefetch 모드에서는 change() 가 화면 변화 확인을 건너뛰고 최소 대기만 한다
            set_shown_frame(size)     # 좌표 기준: 모델에게 보여준 마지막 사진(스트림 프레임이면 그 크기로 환산)
            # 스트림: 동작 직후 프리페치 캡처는 '이 동작을 실행하기 직전 링의 마지막 seq' 보다 새 프레임이어야 한다
            seq_guard = stream_ctx["ring"].last_seq() if stream_ctx else 0
            ok, how, act_ms, wait_ms = run_action(act, thumb, prefetch=prefetch_on)
            prev_typed = action_typed_texts(act)      # 4차 안전장치용: 이 행동이 입력한 글자
            prev_typed_thumb = thumb                  # 이 행동을 결정할 때 본 화면 썸네일
            total_ms = int((time.perf_counter() - t_step) * 1000)
            log_step_timing(step, cap_ms, ai_ms, act_ms, wait_ms, total_ms,
                            what=f"{what} {target}".strip(), extra=pf or None)
            last = ("성공: " if ok else "실패: ") + how
            emit({"단계": step, "하는일": how[:60], "상태": "진행" if ok else "재시도"})
            LOG.write({"종류": "결과", "단계": step, "ok": ok, "설명": how})
            steps_done = step

            if what == "done":
                return finish_main({"완료": True, "결과": how}, 0)

            history.append(f"{what} {target} → {'성공' if ok else '실패'}")
            key = f"{what}:{target}"
            fails[key] = 0 if ok else fails.get(key, 0) + 1
            # 같은 행동 3회 연속(성공이어도) → 진전 없음으로 보고 중단
            # 11차: 연속은 개수만으로 견주면 속 내용이 달라도 3회 만에 멈추므로 동작 내용까지 넣어 견준다
            # 12차: 키 계산은 action_history_key 로 뺐다(확인 질문 답을 실행할 때도 같은 키를 쓴다)
            hkey = action_history_key(act)
            history_keys.append(hkey)
            rescued = False
            if len(history_keys) >= 3 and len(set(history_keys[-3:])) == 1 and what != "done":
                # 11차: 3회 반복이라고 바로 실패로 끝내지 않고, 지금 화면을 한 번 더 보여 주며
                #       '목표 결과가 화면에 이미 있으면 done' 인지 마지막으로 묻는다.
                # 12차: 답이 done 이 아니면(예: 연속) 그 답을 실행하고 계속한다(11차는 버리고 rc1).
                rc_g = guard_rescue("반복", step, f"같은 행동 3회 반복({key}) — 진전이 없습니다",
                                    bool(CFG.get("repeat_confirm", True)))
                if rc_g is not None:
                    return rc_g
                rescued = True
            if not rescued and fails[key] >= 3:
                # 12차(11차 §4-③): 3번 실패 가드도 완료 확인 질문을 한 번 더 한다(반영 확인이 거짓 실패를
                #   3번 내도 화면에 답이 보이면 done 으로 살린다)
                rc_g = guard_rescue("실패", step, f"같은 행동({key})이 3번 실패 — 마지막 오류: {how}",
                                    bool(CFG.get("fail_confirm", True)))
                if rc_g is not None:
                    return rc_g

            # 프리페치: 동작 직후 곧바로(추가 wait_change 없이) 캡처해서 다음 단계 요청을 백그라운드로 보낸다
            # prev_thumb = 동작 전(이 단계 캡처) 썸네일 → 다음 단계에서 화면이 실제로 바뀌었는지 비교 기준
            if prefetch_on and step < step_limit and not B.STOP.is_set():
                p_images, cap_p, thumb_p, size_p, seq_p = take_step_frames(stream_ctx, after_seq=seq_guard)
                n_next = len(p_images)
                user_next = build_user_prompt(goal, step + 1, last, history, size_p or screen_size(),
                                              _remember_step_focus(), frames=n_next, ages=_FRAME_AGES.get("ages"))
                pending = {"fut": ask_async(brain, sys_prompt, user_next, images_arg(p_images),
                                            frames=n_next, step=step + 1),
                           "images": p_images, "img": p_images[-1] if p_images else None,
                           "cap_ms": cap_p, "thumb": thumb_p, "prev_thumb": thumb,
                           "size": size_p, "seq": seq_p}
        return finish_main({"완료": False, "이유": f"{step_limit}단계 안에 목표를 달성하지 못했습니다"}, 1)
    except KeyboardInterrupt:
        return finish_main({"완료": False, "이유": "사용자가 중단했습니다(Ctrl+C)"}, 3)
    except Exception as e:                                    # noqa: BLE001
        return finish_main({"완료": False, "이유": f"{type(e).__name__}: {e}"}, 1)
    finally:
        _FOCUS_AT_STEP["hwnd"] = 0             # 11차: 다음 실행에 남지 않게 비운다
        _FOCUS_AT_STEP["title"] = ""
        if stream_ctx:
            try:
                stream_ctx["capturer"].stop()
            except Exception:                                 # noqa: BLE001
                pass
        set_shown_frame(None)
        end_rec = {"종류": "종료", "모드": mode, "총_ms": int((time.perf_counter() - t_all) * 1000), "단계수": steps_done}
        if stream_ctx:
            cap = stream_ctx["capturer"]
            try:
                end_rec.update({"스트림_프레임수": int(cap.frames), "스트림_오류": int(cap.errors),
                                "스트림_캡처수": int(getattr(cap, "captured", 0)),
                                "스트림_버림수": int(getattr(cap, "dropped", 0)),
                                "스트림_변화수": int(getattr(cap, "changes", 0)),
                                "인코딩_평균_ms": round(cap.avg_encode_ms(), 1),
                                "인코딩_최대_ms": round(float(cap.enc_ms_max), 1),
                                "프레임간격_최대_ms": round(float(cap.period_ms_max), 1)})
            except Exception:                                 # noqa: BLE001
                pass
        if watch_on and watch_gate is not None:
            # 13차: 감시 요약 — 깨운 횟수·평균 반응 시간·기다림 통계를 한 줄로 남긴다
            avg_react = int(round(sum(watch_reactions) / len(watch_reactions))) if watch_reactions else 0
            avg_wait = int(round(sum(watch_wait_ms_list) / len(watch_wait_ms_list))) if watch_wait_ms_list else 0
            max_wait = int(max(watch_wait_ms_list)) if watch_wait_ms_list else 0
            summ = {"종류": "감시요약", "깨운수": int(watch_gate.wakes), "확인질문": int(watch_gate.confirms),
                    "평균반응_ms": avg_react, "평균기다림_ms": avg_wait, "최대기다림_ms": max_wait,
                    "단계수": int(steps_done)}
            LOG.write(summ)
            end_rec.update({"감시_깨움수": int(watch_gate.wakes), "감시_확인질문수": int(watch_gate.confirms),
                            "감시_평균반응_ms": avg_react, "감시_평균기다림_ms": avg_wait})
        LOG.write(end_rec)
        overlay.close()
        if speech_on and final_msg:
            speak_text(final_msg)


if __name__ == "__main__":
    sys.exit(main())
