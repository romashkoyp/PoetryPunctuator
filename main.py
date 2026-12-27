'''PoetryPunctuator desktop application entrypoint.

Starts the local loopback FastAPI server in a background daemon thread,
waits deterministically for socket readiness, and opens the PyWebView
Edge WebView2 window with automatic browser fallback.
'''

from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from app.core.engine import PunctuationEngine
from app.server import app
from app.window_manager import WindowManager

if sys.platform == 'win32' and sys.stdout is not None:
    sys.stdout.reconfigure(encoding='utf-8')

SERVER_HOST = '127.0.0.1'
DEFAULT_PORT = 8766


def pick_free_port(host: str = SERVER_HOST, preferred: int = DEFAULT_PORT) -> int:
    '''Use preferred port if free, otherwise ask the OS for an ephemeral port.'''
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if sock.connect_ex((host, preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def wait_for_server_ready(host: str, port: int, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.05)
            if sock.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.015)
    return False


def run_self_check(output_json_path: str) -> int:
    '''Headless verification hook for testing frozen PyInstaller bundles.'''
    sample = 'Белая берёза\nПод моим окном\nПринакрылась снегом\nТочно серебром'
    engine = PunctuationEngine()
    res = engine.correct_text(sample, mode='full', capitalize_lines=False)
    import docx  # noqa: F401
    import fastapi  # noqa: F401
    import webview  # noqa: F401

    ok = res.words_ok and res.lines_ok and (',' in res.text) and ('.' in res.text)
    payload = {
        'status': 'ok' if ok else 'failed',
        'model_name': engine.model_name,
        'display_name': engine.display_name,
        'words_ok': res.words_ok,
        'lines_ok': res.lines_ok,
        'elapsed_ms': res.elapsed_ms,
        'output': res.text,
    }
    out_path = Path(output_json_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if ok else 1


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == '--self-check':
        raise SystemExit(run_self_check(sys.argv[2]))

    port = pick_free_port(SERVER_HOST, DEFAULT_PORT)

    def _run_server() -> None:
        config = uvicorn.Config(
            app,
            host=SERVER_HOST,
            port=port,
            log_level='warning',
            access_log=False,
        )
        server = uvicorn.Server(config)
        server.run()

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()
    wait_for_server_ready(SERVER_HOST, port)

    app_url = f'http://{SERVER_HOST}:{port}'
    try:
        wm = WindowManager(server_url=app_url)
        wm.create_main_window()
        wm.start()
    except Exception as exc:
        print(f'[Notice] Native window unavailable ({exc}); opening browser fallback at {app_url}')
        webbrowser.open(app_url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
