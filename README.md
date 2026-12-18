# hipc-screen-agent — 빠른 화면조작 비서 (Fast Windows GUI Agent)

**English intro** — A fast, local-first GUI agent for Windows. It streams screen frames (8 fps,
change-gated) to an OpenAI-compatible **local** vision-language model, gets the next action back as
JSON over SSE as early as possible, and drives the mouse/keyboard to finish a one-line goal given in
Korean (e.g. "메모장 열고 안녕하세요 입력"). Extras: prefetching the next decision, batched
multi-actions, an instant-command fast path with zero model calls, a continuous watch mode
(`--감시`), local Whisper voice input (`--듣기`), and safety guards (confirm before closing/sending/
deleting, pause when a human touches the mouse or keyboard, double-Esc to stop). Windows 10/11,
Python 3.10+. MIT licensed; ideas inspired by Freefall.

---

## 무엇인가요

명령 한 줄(한국어)을 주면, **화면을 캡처해서 로컬 비전-언어 모델(OpenAI 호환 API)에게 보여 주고**,
모델이 돌려준 다음 행동(클릭·입력·키·스크롤·실행…)을 마우스·키보드로 실제로 수행하는
Windows용 GUI 에이전트입니다. 원본 `화면조작.py`(기본판)와 CLI·출력 JSON 계약은 같고,
안쪽 루프를 빠르게 바꾼 것이 이 저장소의 **빠른판**(`빠른판/화면조작_빠름.py`)입니다.

- 원본 `화면조작.py` — 공통 함수(응답 해석, 컨트롤 찾기, 실행, 로그, Esc 감시 등)를 담은 기본 모듈.
  빠른판이 실행될 때 `화면조작.py`를 그대로 불러다 씁니다(**둘이 같은 폴더 구조로 함께 있어야 합니다**).
- `빠른판/` — 빠른 루프 본체와 시험·벤치·리플레이·MCP 서버.

## 주요 특징

| 기능 | 설명 |
|---|---|
| 화면 캡처 스트림 | 도는 스레드가 초당 8장(`stream_fps`) 캡처해 최근 8장 링 버퍼에 보관, 매 판단에 최근 4장을 한 메시지로 보냅니다(좌표 기준은 마지막 사진). |
| 변화 게이트 + 하트비트 | 직전 프레임과 다른 화면만 담습니다(`stream_change_gate`, `stream_change_threshold` 0.6). 안 바뀌어도 250ms마다 1장 담아 정지 화면도 관찰됩니다. |
| SSE 조기 반환 | 스트리밍(SSE) 응답을 받다가 **완성된 행동 JSON이 파싱되는 순간** 바로 반환합니다. SSE가 없으면 일반 응답으로 폴백합니다. |
| 프리페치 | 동작이 끝나면 기다리지 않고 곧바로 캡처해 **다음 판단을 백그라운드로** 질문해 둡니다. 응답이 올 때 화면이 그대로면 채택, 바뀌었으면 새 화면으로 다시 묻습니다(최대 1회). |
| 연속 동작 | `{"행동":"연속","동작":[…]}`로 클릭·키·입력 여러 개를 짧은 간격(`pause_sequence` 60ms)으로 한 번에 실행합니다. |
| 즉시 명령 | 스크롤·탭·확대/축소·뒤로/앞으로·복사/붙여넣기·전체 선택·엔터·타입·클릭·열기·`ctrl+t` 같은 키 조합은 **모델을 부르지 않고** 바로 실행합니다(`--명령`). |
| 연속 감시 모드 | `--감시` / `--watch`: 화면이 바뀌면 모델을 깨워 바로 반응하고, 2초쯤 조용하면 완료인지 한 번 물어봅니다. |
| 로컬 Whisper 음성 | `--듣기`: 마이크에 말하면(faster-whisper 로컬 인식) 그 문장을 목표로 실행하고 다시 듣습니다. |
| 숫자 요소 표 + 재확인 | 버튼·탭·입력칸을 `#1 버튼 '저장' (320,180)`처럼 **모델이 보는 사진 좌표**로 보여 주고, 실행 직전 컨트롤을 다시 읽어 제자리인지 확인합니다(stale target 방지). |
| 부분 확대 | `{"행동":"확대","x":…,"y":…,"w":…,"h":…}` → 원본 해상도 화면에서 잘라 최대 4배 확대한 그림을 다음 판단 사진 맨 앞에 붙여 작은 글씨를 읽게 합니다. |
| 4가지 모드 | `drive`(실제 입력, 기본) · `dry`(모델·로그만, 입력 안 함) · `guide`(설명 위주) · `background`(포인터를 안 움직이고 창 메시지/UIA 로 조작). |
| 안전장치 | 닫기·종료·발송·결제·삭제는 **설정과 상관없이 항상 확인**합니다. 이번 작업이 직접 띄운 창(자기 PID)만 확인 없이 닫습니다. 사람이 마우스·키보드를 움직이면 일시정지하고 "계속할까요?"를 묻습니다. Esc 두 번 = 즉시 중지, Esc 2초 = 기존 중지도 유지. 비밀번호·카드 입력칸에는 입력하지 않습니다. |
| 출력 계약 | 표준출력(stdout)에 **한 줄 JSON**, 사람용 안내는 표준에러(stderr). 다른 프로그램(자비스 등)이 그대로 읽어 쓸 수 있습니다. |

### 출력 JSON 예시 (stdout)

```json
{"단계":3,"하는일":"메모장 클릭","상태":"진행"}
{"확인필요":"파일 3개를 휴지통으로 보낼까요? (y/n)"}
{"일시정지":true,"계속할까요":"사람이 마우스·키보드를 움직였습니다 — 계속할까요? (y=계속, n=멈춤)"}
{"완료":true,"결과":"메모장에 '안녕하세요'를 입력했습니다"}
{"완료":false,"이유":"..."}
```

`확인필요`·`일시정지` 줄이 나오면 표준입력에 `y` 또는 `n` 을 한 줄 보내면 됩니다.

## 요구사항

- **Windows 10 / 11** (활성 데스크톱 세션에서만 화면 캡처·입력이 됩니다. 잠금 화면에서는 동작하지 않습니다)
- **Python 3.10+**
- **OpenAI 호환 로컬 서버** — `POST {base_url}/chat/completions` (이미지 입력 `image_url` 지원).
  예: llama.cpp server, SGLang, vLLM 등에 비전-언어 모델(예: Qwen 계열 VL)을 올린 서버.
  스트리밍(SSE, `stream:true`)을 지원하면 더 빠릅니다. 없어도 일반 응답으로 동작합니다.
- 파이썬 패키지

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install pyautogui pywinauto uiautomation pillow requests pyperclip pynput
```

음성(`--듣기`)까지 쓰려면 추가로:

```bat
.venv\Scripts\python.exe -m pip install faster-whisper numpy sounddevice
```

> 첫 사용 시 Whisper 모델(기본 `small`, 약 460MB)을 `빠른판\models\` 폴더로 내려받습니다.
> `sounddevice` 가 없으면 Windows `winmm` 녹음으로 대체하고, Whisper 가 없으면 Windows 음성
> 인식기(System.Speech)로 넘어갑니다. 둘 다 없으면 안내 후 종료코드 2.
> `--감시` 모드의 Esc 두 번 감지는 `pynput` 이 필요합니다.

## 빠른 시작

```bat
cd hipc-screen-agent
python -m venv .venv
.venv\Scripts\python.exe -m pip install pyautogui pywinauto uiautomation pillow requests pyperclip pynput

rem 1) 설정 파일 만들기 (예시를 복사한 뒤 자기 서버 주소·모델 이름으로 고칩니다)
copy 빠른판\config.example.json 빠른판\config_빠름.json

rem 2) 실행 (폴더 구조를 그대로 두세요: 루트의 화면조작.py + 빠른판\)
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py "메모장 열고 안녕하세요 입력"
```

`빠른판\config_빠름.json` 은 저장소에 들어 있는 예시 설정을 그대로 쓰면 됩니다
(`base_url` 은 `http://localhost:8083/v1`, `model` 은 `qwen4`, `api_key` 는 로컬 서버라 아무 값이나
`local-no-auth`). 자기 서버에 맞게 `base_url`·`model` 만 바꾸면 됩니다.

설정 파일 경로는 환경변수 `BISEO_CONFIG_빠름`(또는 `BISEO_CONFIG`)로 바꿀 수 있고,
없으면 `빠른판\config_빠름.json` 을 읽습니다. 키가 빠지면 코드 기본값(`CONFIG_DEFAULTS`)을 씁니다.

### 실행 예

```bat
rem 목표 한 줄 실행 (drive 모드)
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py "계산기 열고 12 곱하기 34 계산"

rem 실제 입력 없이 모델 판단만 보기
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --모드 dry "엣지 열고 날씨 검색"

rem 즉시 명령 (모델 호출 0회)
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --명령 "다음 탭"
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --명령 "한 페이지 아래"

rem 연속 감시 모드 — 화면이 바뀌면 깨워서 반응
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --감시 "네이버에서 오늘 날씨 검색"

rem 음성으로 목표 말하기 (로컬 Whisper)
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --듣기
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --듣기-한번 --말하기 on

rem wav 파일을 목표 문장으로
.venv\Scripts\python.exe 빠른판\화면조작_빠름.py --voice-file 질문.wav
```

종료코드: `0` 완료 · `1` 미완/제한 초과 · `2` 음성 인식기 없음 · `3` 사용자가 멈춤(Esc 두 번, 일시정지에서 n).

## 설정 (`빠른판\config.example.json`) 주요 키

| 키 | 기본값 | 뜻 |
|---|---|---|
| `base_url` | `http://localhost:8083/v1` | OpenAI 호환 로컬 서버 주소 (내 서버 주소로 바꾸세요) |
| `model` | `qwen4` | 서버에 올린 모델 이름 |
| `api_key` | `local-no-auth` | 서버가 검사하지 않으면 아무 값 |
| `reasoning_effort` | `none` | 빠른 응답용. `fallback_reasoning_effort`(low)는 응답이 비었을 때 1회 재시도 |
| `max_tokens` | `500` | 한 판단의 최대 토큰 |
| `max_steps` | `25` | 최대 단계 수 |
| `step_timeout` | `60` | 단계당 제한 시간(초) |
| `screenshot_width` · `screenshot_quality` | `1280` · `70` | 판단용 사진 크기(폭)와 JPEG 품질 |
| `stream_mode` · `stream_fps` · `stream_frames` · `stream_ring` | `true` · `8` · `4` · `8` | 캡처 스트림, 초당 장수, 한 번에 보여 줄 장수, 링 버퍼 크기 |
| `stream_change_gate` · `stream_change_threshold` · `stream_heartbeat_ms` | `true` · `0.6` · `250` | 바뀐 화면만 담기(변화 문턱, 안 바뀌어도 250ms마다 1장) |
| `prefetch` · `prefetch_require_change` · `prefetch_wait_ms` | `true` · `true` · `800` | 프리페치 사용, 동작 전후 화면이 같으면 응답 버리고 최대 800ms 대기 |
| `smooth` · `cursor_ms` | `true` · `60` | 커서를 부드럽게 옮기는 시간(ms) |
| `pause_click` · `pause_double_click` · `pause_type` · `pause_key` · `pause_hotkey` | `0.1` · `0.2` · `0.1` · `0.07` · `0.1` | 동작 뒤 쉬는 시간(초) |
| `pause_run` · `pause_open` · `pause_sequence` | `0.6` · `0.6` · `0.06` | 실행·열기 뒤 대기, 연속 동작 간격(초) |
| `click_change_timeout` · `wait_change_timeout` · `wait_change_interval` | `0.4` · `2.0` · `0.05` | 화면이 바뀔 때까지 기다리는 방식(초) |
| `focus_wait_ms` · `type_clip_ms` · `type_paste_ms` | `120` · `30` · `60` | 창 앞으로 가져오기·붙여넣기 대기(ms) |
| `element_recheck` · `element_stale_px` | `true` · `4` | 번호 요소 실행 직전 재확인(허용 어긋남 px) |
| `inspect_target` · `inspect_max_scale` | `640` · `4.0` | 부분 확대 목표 크기와 최대 배율 |
| `instant_repeat_window_s` · `instant_page_fraction` | `15.0` · `0.85` | '다시/조금 더' 유효 시간(초), 한 페이지 스크롤 비율 |
| `mode` | `drive` | `drive` · `dry` · `guide` · `background` |
| `ask_before_danger` | `true` | 위험 낱말(삭제·결제·전송 등)에서 한 번 판단 모델에게 확인 |
| `pause_on_human_input` · `human_input_idle_ms` · `human_input_residual_ms` | `true` · `400` · `400` | 사람이 입력하면 일시정지(사람 입력 판정·합성 입력 제외 시간, ms) |
| `esc_esc_stop` · `esc_esc_window_ms` | `true` · `1500` | Esc 두 번 완전 중지(창, ms) |
| `overlay` · `cursor_mark` · `cursor_mark_ms` | `false` · `false` · `400` | 화면 테두리 표시, 클릭 전 동그라미 표시 |
| `log_dir` · `save_frames` | `logs` · `true` | 로그 폴더, 판단에 쓴 사진 저장 여부 |
| `watch_mode` · `watch_min_interval_ms` · `watch_change_threshold` · `watch_quiet_ms` · `watch_timeout` · `watch_max_steps` | `false` · `600` · `0.6` · `2000` · `120` · `0` | 연속 감시 모드(깨우는 최소 간격, 변화 문턱, 조용 판정, 전체 제한 시간, 최대 단계) |
| `whisper_model` · `whisper_dir` · `whisper_language` | `small` · `models` · `ko` | 로컬 Whisper 모델과 언어 |
| `listen_max_sec` · `listen_silence_sec` · `listen_threshold` | `10.0` · `1.2` · `0.025` | 녹음 최대 길이, 무음 종료, 시작 음량 문턱 |

> 위 기본값은 로컬 GPU 서버(비전-언어 모델, 스트리밍)에서 실측하며 다듬은 값입니다.
> 서버가 느리면 `pause_*`·`max_tokens`·`stream_fps` 를 조금 늘리거나 줄여 맞추세요.
> 자체시험(`자체시험_빠름.py`)이 위 기본값 일부를 검사하므로, 시험을 돌릴 때는
> `config.example.json` 을 그대로 복사한 설정으로 실행하는 것이 좋습니다.

## 폴더 구성

```
hipc-screen-agent/
├─ 화면조작.py                  기본 모듈 — 빠른판이 실행 시 불러다 쓰는 공통 함수
├─ 빠른판/
│  ├─ 화면조작_빠름.py           빠른판 본체
│  ├─ config.example.json       설정 예시 (복사해서 config_빠름.json 으로)
│  ├─ config_빠름.json           예시와 같은 기본 설정
│  ├─ 자체시험_빠름.py           화면 없이 돌리는 자체 점검
│  ├─ 시험실행_빠름.py           목표 하나를 실제로 실행하고 결과(창·내용)를 검증
│  ├─ bench_빠름.py              정해진 목표 3종 벤치마크(걸린시간·단계수 표)
│  ├─ replay_빠름.py             로그의 단계시간을 표로 보여 주는 리플레이
│  ├─ mcp_빠름.py                JSON-RPC 2.0 stdio 최소 MCP 서버
│  └─ 작업기록/
│     ├─ 비교_러너_1217.py · 비교_공용_1217.py · 비교_검증_1217.py
│     │                          기본판 vs 빠른판 비교 시험 도구
├─ docs/CHANGELOG.md            14회차 개선 요약
├─ LICENSE (MIT) · NOTICE · .gitignore · README.md
```

> `작업기록\비교_러너_1217.py` 안에는 비교 시험용 목표 문장(예: 탐색기 목표)에 이 저장소를
> 만든 PC 의 경로(`C:\Users\...\Desktop` 등)가 예시로 들어 있습니다. 동작에는 영향이 없고,
> `자체시험_빠름.py` 가 이 파일을 읽어 러너의 규칙 몇 가지를 검사합니다.

실행 기록은 `빠른판\logs\날짜.jsonl` 에 단계별로 남습니다(캡처·모델 응답·행동·대기 시간 포함).
판단에 쓴 사진은 `logs\frames\` 에 저장됩니다(`save_frames`).

## 시험 실행법

```bat
cd hipc-screen-agent
rem 화면 없이 로직 점검 — 마우스를 움직이지 않습니다
.venv\Scripts\python.exe 빠른판\자체시험_빠름.py
```

- 마지막 줄이 `결과: N OK / 0 FAIL` 이고 종료코드 0 이면 통과입니다.
- 설정 기본값(모델 이름·대기값·스트림·감시 키 등), 응답 JSON 해석, 위험 낱말 감지,
  즉시 명령 문법, 변화 게이트, 요소 표·재확인, 모의 서버(SSE) 흐름, 안전장치(닫기 확인·사람 입력
  일시정지) 등을 폭넓게 확인합니다. 실제 화면·마우스는 거의 건드리지 않습니다.
- 이 시험은 우리 환경(로컬 모델 서버 + `models\small` Whisper 모델 + `faster_whisper`·`sounddevice`
  설치 + 활성 화면)에서 **942 OK / 0 FAIL** 로 통과했습니다. 처음 클론한 환경에서는 아래가
  FAIL 로 보일 수 있습니다(고장이 아니라 준비물이 없어서입니다):
  · 8번 '모델 실호출 1회' 2개 — `base_url` 의 모델 서버가 켜져 있어야 통과
  · Whisper 모델 파일 확인 1개 — `빠른판\models\small\model.bin` 이 있어야 통과(첫 `--듣기` 때 내려받음)
  · `faster-whisper`·`sounddevice` 설치 확인 2개 — 음성용 선택 패키지
  · 붙여넣기 반영 확인(`type_verify`) 시험 몇 개 — 활성 화면에서 실행해야 통과(잠금·세션0 에서는 실패)
- 실제 실행 시험: `python 빠른판\시험실행_빠름.py "메모장 열고 안녕하세요 입력" 태그`
  → `빠른판\시험결과\비서_태그.요약.json` 에 rc·걸린시간·검증 결과를 남깁니다.
- 벤치마크: `python 빠른판\bench_빠름.py` (목표 3종을 차례로 실행, 중앙값 표).
- 리플레이: `python 빠른판\replay_빠름.py --최근 50` (최근 로그의 단계시간 표).

## MCP 서버로 쓰기

`빠른판\mcp_빠름.py` 는 표준입출력으로 JSON-RPC 2.0 을 주고받는 최소 MCP 서버입니다.
제공 도구: `run_goal`(목표 실행, 모드 선택) · `instant`(즉시 명령). MCP 클라이언트의 stdio
서버로 등록해 쓰면 됩니다.

## 안전과 한계

- 이 PC 안에서만 동작합니다. 네트워크로 명령을 받는 포트는 열지 않습니다(모델 서버로 나가는 요청만).
- 잠금 화면·다른 세션에서는 캡처와 입력이 안 됩니다. 화면을 켜 두세요.
- 관리자 권한으로 뜬 창은 같은 권한(상승)에서 실행해야 조작됩니다.
- 닫기·종료·발송·결제·삭제는 항상 확인하고, 이번 작업이 직접 띄운 창(자기 PID)만 확인 없이 닫습니다.
- 사람 입력 감지는 현재 세션의 마지막 입력 시각을 봅니다(다른 세션의 입력은 못 봄).
  합성 입력 직후 `human_input_residual_ms`(0.4초) 구간은 사람 입력으로 보지 않습니다.
- 비밀번호·카드 입력칸에는 입력하지 않습니다. 삭제는 휴지통으로만 합니다.

## 라이선스 · 참고

- 라이선스: **MIT** — `LICENSE` 참고. 저작권 2026 하이라이프PC / 신상범.
- Inspired by **Freefall** (MIT) — https://github.com/walidboulanouar/freefall
  (변화 게이트 스트림, 관찰 시계, 요소 번호 표와 stale-target 재확인, 부분 확대, 배경 모드,
  즉시 명령 아이디어를 참고해 파이썬으로 다시 구현했습니다. 자세한 목록은 `NOTICE`.)
- 그 밖의 파이썬 패키지는 각자의 라이선스를 따릅니다.
