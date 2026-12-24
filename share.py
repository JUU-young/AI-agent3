"""같은 네트워크(와이파이)의 다른 사람에게 이 앱을 보여 주는 기능.

서버는 모든 네트워크에서 받을 수 있게 켜 두되(0.0.0.0), 이 컴퓨터가 아닌 곳에서 온 요청은
'공개' 를 켰을 때만 통과시킨다. 공개는 껐다 켤 수 있고, 다시 켜도 서버를 다시 켤 필요가 없다.

- 켜짐(기본, 지금은 시연용): 같은 네트워크의 누구나 주소로 들어와 파일 등록 · 검색까지 모두 쓸 수 있다
         ('수정 허용' 을 끄면 보기와 AI 검색만 된다)
- 꺼짐: 다른 컴퓨터는 들어올 수 없다
- 공개 설정 · 설치 마법사는 언제나 이 컴퓨터에서만 연다

app.py 가 register(app) 로 붙인다. 상태는 DATA_DIR/share.json 에 저장한다 (다음에 켜도 기억).
"""
import io
import json
import socket
import threading

from flask import Response, jsonify, request

import extract_keywords as ek

STATE = ek.DATA_DIR / "share.json"
LOCAL = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
OWNER_ONLY = ("/api/share", "/api/setup", "/setup")   # 다른 컴퓨터에서는 절대 열지 않는 곳
READ_POSTS = {"/api/ask"}                             # 보기 전용이어도 되는 POST (AI 검색)
DEFAULT = {"on": True, "edit": True}   # 지금은 시연용: 처음부터 다른 사람도 모두 쓸 수 있게. 막으려면 False 로
_lock = threading.Lock()


def load() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return {"on": bool(data.get("on", DEFAULT["on"])), "edit": bool(data.get("edit", DEFAULT["edit"]))}
    except Exception:
        return dict(DEFAULT)


def save(state: dict) -> None:
    with _lock:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state), encoding="utf-8")


def is_local() -> bool:
    return (request.remote_addr or "") in LOCAL


def lan_ips() -> list[str]:
    """이 컴퓨터의 같은 네트워크 주소들 (예: 192.168.0.12). 인터넷에 실제로 보내지는 않는다"""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))   # 길만 정해 보고 어느 주소로 나가는지 읽는다 (보내는 것은 없다)
            found.append(s.getsockname()[0])
    except OSError:
        pass
    if found:
        return [ip for ip in found if not ip.startswith(("127.", "169.254."))]
    try:   # 위 방법이 안 될 때만 (맥에서는 이름 찾기가 몇 초 걸릴 수 있어서)
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in found:
                found.append(ip)
    except OSError:
        pass
    return [ip for ip in found if not ip.startswith("127.") and not ip.startswith("169.254.")]


def qr_svg(text: str) -> str:
    """주소를 QR 코드(SVG)로. segno 가 없으면 빈 글자 (주소만 보여 준다)"""
    try:
        import segno
    except ImportError:
        return ""
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=5, border=2, xmldecl=False, svgns=True)
    return buf.getvalue().decode("utf-8")


def register(app) -> None:
    @app.before_request
    def gate():
        if is_local():
            return None
        path = request.path
        if path.startswith(OWNER_ONLY):
            return jsonify(error="이 컴퓨터에서만 열 수 있습니다"), 403
        state = load()
        if not state["on"]:
            return Response("<!doctype html><meta charset='utf-8'><title>공개 꺼짐</title>"
                            "<p style='font:18px sans-serif;margin:3rem;text-align:center'>"
                            "지금은 공개가 꺼져 있어요. 앱을 켠 사람에게 '같은 네트워크에 공개'를 켜 달라고 하세요.</p>",
                            status=403, mimetype="text/html")
        if request.method == "POST" and not state["edit"] and path not in READ_POSTS:
            return jsonify(error="보기 전용으로 공개돼 있어요 (보기와 AI 검색만 할 수 있어요)"), 403
        return None

    @app.get("/api/me")
    def me():
        """화면이 자기가 어디서 열렸는지 안다: 다른 컴퓨터면 공개 메뉴를 숨기고, 보기 전용이면 고치는 버튼을 숨긴다"""
        local = is_local()
        return jsonify(remote=not local, edit=local or load()["edit"])

    @app.get("/api/share")
    def share_get():
        state = load()
        port = request.host.rsplit(":", 1)[1] if ":" in request.host else "80"
        urls = [f"http://{ip}:{port}/" for ip in lan_ips()]
        return jsonify(**state, urls=urls, qr=qr_svg(urls[0]) if urls else "")

    @app.post("/api/share")
    def share_set():
        data = request.get_json(silent=True) or {}
        state = load()
        for key in ("on", "edit"):
            if isinstance(data.get(key), bool):
                state[key] = data[key]
        save(state)
        return share_get()
