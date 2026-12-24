"""활동 기록 실행기 — 아이콘을 더블클릭하면 이 파일이 돈다 (설치형 프로그램의 시작점).

  1) 기록은 사용자 폴더에 저장한다 (프로그램을 지우거나 새로 깔아도 기록은 남는다)
       윈도우: %APPDATA%\\ActivityRecord      맥: ~/Library/Application Support/ActivityRecord
  2) 이미 켜져 있으면 새로 켜지 않고 브라우저만 다시 연다
  3) 서버를 켜고, AI 준비가 안 됐으면 처음 실행 마법사(/setup)를, 됐으면 활동 기록 화면을 연다
  4) 작업 표시줄(맥은 메뉴 막대)에 아이콘을 두고 '열기' · '종료' 를 고를 수 있게 한다

개발할 때는  python launcher.py  로도 실행할 수 있다.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "ActivityRecord"
PORTS = range(8765, 8775)          # 이 가운데 비어 있는 번호를 쓴다


def data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.getenv("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


# 기록 폴더. ACTIVITY_DATA_DIR 를 주면 그곳을 쓴다 (시험할 때). extract_keywords · app 을 불러오기 전에 정해 둔다
DATA = Path(os.environ.setdefault("ACTIVITY_DATA_DIR", str(data_dir())))
DATA.mkdir(parents=True, exist_ok=True)
STATE = DATA / "server.json"                            # 켜져 있는 서버의 번호 (두 번 켜지 않게)

# 창 없이 실행되면(--noconsole) print 할 곳이 없으므로 기록 파일로 보낸다
if sys.stdout is None or sys.stderr is None:
    log = open(DATA / "log.txt", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def running_port() -> int | None:
    """이미 켜져 있는 활동 기록 서버의 번호. 없으면 None"""
    try:
        port = int(json.loads(STATE.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/setup/status", timeout=2):
            return port
    except Exception:
        return None


def free_port() -> int:
    for port in PORTS:
        with socket.socket() as s:
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tray(url: str, stop) -> bool:
    """작업 표시줄 아이콘 (pystray 가 있을 때만). 종료를 고를 때까지 여기서 기다린다. 아이콘을 못 만들면 False"""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        return False
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((6, 4, 58, 60), radius=12, fill=(78, 115, 223))
    for y in (20, 32, 44):
        d.rounded_rectangle((18, y - 3, 46 if y < 44 else 36, y + 3), radius=3, fill="white")
    icon = pystray.Icon(APP_NAME, img, "활동 기록", menu=pystray.Menu(
        pystray.MenuItem("열기", lambda: webbrowser.open(url), default=True),
        pystray.MenuItem("종료", lambda: (icon.stop(), stop()))))
    icon.run()
    return True


def main() -> int:
    port = running_port()
    if port:   # 이미 켜져 있다: 화면만 다시 연다
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return 0

    import app as web
    import setup_wizard
    from werkzeug.serving import make_server

    setup_wizard.register(web.app)
    web.startup()
    threading.Thread(target=setup_wizard.start_ollama, daemon=True).start()   # 설치돼 있는데 꺼져 있으면 켠다

    port = free_port()
    server = make_server("0.0.0.0", port, web.app, threaded=True)   # 다른 컴퓨터는 '같은 네트워크에 공개' 를 켰을 때만 (share.py)
    STATE.write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    home = f"http://127.0.0.1:{port}/"
    webbrowser.open(home if setup_wizard.is_ready() else home + "setup")
    print(f"활동 기록이 켜졌습니다: {home}  (끄려면 작업 표시줄 아이콘의 '종료', 또는 이 창에서 Ctrl+C)")

    done = threading.Event()
    try:
        if not tray(home, done.set):
            while not done.wait(1):   # 아이콘을 못 만들면 Ctrl+C 로 끌 때까지 기다린다 (1초씩 끊어야 Ctrl+C 가 먹는다)
                pass
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        STATE.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
