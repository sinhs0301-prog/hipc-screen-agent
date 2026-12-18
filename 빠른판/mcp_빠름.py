# -*- coding: utf-8 -*-
"""빠른 화면조작 7차 조각 B — JSON-RPC 2.0 stdio 최소 MCP 서버.

표준입력에서 한 줄에 JSON 하나씩 읽어 표준출력에 한 줄 JSON 으로 응답한다.
실제 GUI/마우스/네트워크 호출 없이 모의 runner 로만 검사한다.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # 빠른판
ROOT = HERE.parent
SCRIPT = HERE / "화면조작_빠름.py"

PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = Path(sys.executable)

TOOLS = [
    {
        "name": "run_goal",
        "description": "화면조작 빠른판으로 목표를 실행",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "모드": {"type": "string", "enum": ["drive", "dry", "background", "guide"]},
            },
            "required": ["goal"],
        },
    },
    {
        "name": "instant",
        "description": "즉시 명령(모델 호출 없음)",
        "inputSchema": {
            "type": "object",
            "properties": {"명령": {"type": "string"}},
            "required": ["명령"],
        },
    },
    {
        "name": "status",
        "description": "최근 로그 1줄",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def run_cli(args):
    """기본 runner: 화면조작_빠름.py 를 서브프로세스로 실행하고 (rc, stdout, stderr) 반환."""
    proc = subprocess.run(
        [str(PY), str(SCRIPT)] + args,
        input="y\n" * 50,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),
        timeout=450,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _last_json_line(stdout):
    """stdout 마지막 줄 중 '{' 로 시작하는 JSON 한 줄을 찾아 (문자열 또는 None) 반환."""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return line
    return None


def _result_text_from(stdout, rc):
    """마지막 JSON 줄을 찾아 (text, isError) 반환. 없으면 stdout 끝 500자."""
    line = _last_json_line(stdout)
    if line is not None:
        text = line
        try:
            data = json.loads(line)
            done = data.get("완료")
            is_error = (rc != 0) or (done is False)
        except Exception:
            is_error = rc != 0
        return text, is_error
    return stdout[-500:], rc != 0


def call_tool(name, args, runner=None, logs_dir=None):
    """툴 호출 결과를 MCP 형태 {"content": [...], "isError": bool} 로 반환."""
    if runner is None:
        runner = run_cli
    if logs_dir is None:
        logs_dir = HERE / "logs"
    args = args or {}

    if name == "run_goal":
        if "goal" not in args:
            return {"content": [{"type": "text", "text": "필수 인자 없음: goal"}], "isError": True}
        cmd = []
        if "모드" in args:
            cmd += ["--모드", str(args["모드"])]
        cmd += [str(args["goal"])]
        rc, out, _err = runner(cmd)
        text, is_error = _result_text_from(out, rc)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}

    if name == "instant":
        if "명령" not in args:
            return {"content": [{"type": "text", "text": "필수 인자 없음: 명령"}], "isError": True}
        rc, out, _err = runner(["--명령", str(args["명령"])])
        text, is_error = _result_text_from(out, rc)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}

    if name == "status":
        logs_dir = Path(logs_dir)
        files = sorted(logs_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        for f in files:
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except Exception:
                continue
            for line in reversed(lines):
                if line.strip():
                    return {"content": [{"type": "text", "text": line}], "isError": False}
        return {"content": [{"type": "text", "text": "로그 없음"}], "isError": False}

    return {"content": [{"type": "text", "text": "알 수 없는 툴: %s" % name}], "isError": True}


def handle_message(msg, runner=None, logs_dir=None):
    """JSON-RPC 2.0 메시지 처리. 알림이면 None, 그 외 결과 dict."""
    if not isinstance(msg, dict) or "method" not in msg:
        return {
            "jsonrpc": "2.0",
            "id": msg.get("id") if isinstance(msg, dict) else None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }

    method = msg["method"]
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    is_notification = "id" not in msg

    if is_notification:
        # 알림(notification): 응답 없음
        return None

    if method == "initialize":
        result = {
            "protocolVersion": params.get("protocolVersion") or "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "biseo-bbareum", "version": "10.0"},
        }
    elif method == "notifications/initialized":
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        result = call_tool(name, arguments, runner=runner, logs_dir=logs_dir)
    else:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": "Method not found: %s" % method},
        }

    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
