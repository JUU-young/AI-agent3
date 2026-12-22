"""처음 실행 마법사 — AI(Ollama · Qwen)를 쓸 준비를 브라우저 화면 하나로 끝낸다.

비전공자도 터미널 없이 쓸 수 있게:
  1) Ollama 가 있는지 확인하고, 없으면 설치한다
     - 윈도우: 공식 설치 파일(OllamaSetup.exe)을 받아 실행 (설치 창만 뜨고 물어보는 것 없이 진행)
     - 맥: 공식 다운로드 페이지를 열어 준다 (앱을 응용 프로그램 폴더로 옮기는 것까지 사람이 해야 함)
  2) Ollama 가 꺼져 있으면 켠다
  3) 필요한 모델 두 개(qwen3.5:4b, qwen3-embedding:0.6b)를 받으면서 진행 막대를 보여 준다
  4) 다 되면 '시작하기' 로 활동 기록 화면으로 간다

app.py 의 Flask 앱에 register(app) 로 붙인다. 화면은 /setup, 상태는 /api/setup/*.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from flask import Flask, jsonify

import extract_keywords as ek

OLLAMA_URL = ek.QWEN_BASE_URL.removesuffix("/v1")          # http://localhost:11434
MODELS = [  # (모델 이름, 화면에 보일 설명, 대략의 크기 GB)
    (ek.QWEN_MODEL, "문서 읽기 · 분류 · 이미지 글자 읽기", 4.0),
    (ek.EMBED_MODEL, "의미 검색", 0.64),
]
NEED_FREE_GB = 7                                          # 모델을 받으려면 이만큼은 비어 있어야 한다
OLLAMA_WIN_SETUP = "https://ollama.com/download/OllamaSetup.exe"
OLLAMA_DOWNLOAD_PAGE = "https://ollama.com/download"
WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WINDOWS else 0                  # 윈도우에서 검은 명령 창이 뜨지 않게

_lock = threading.Lock()
_job = {"step": "idle", "message": "", "error": "", "pulls": {}}   # 지금 하는 일 (화면이 1초마다 읽어 간다)


def _get(path: str, timeout: float = 3) -> dict | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}{path}", timeout=timeout) as res:
            return json.load(res)
    except Exception:
        return None


def ollama_running() -> bool:
    return _get("/api/version") is not None


def installed_models() -> set[str]:
    tags = _get("/api/tags") or {}
    names = set()
    for m in tags.get("models") or []:
        name = m.get("name") or ""
        names.add(name)
        if name.endswith(":latest"):
            names.add(name.removesuffix(":latest"))
    return names


def ollama_exe() -> str | None:
    """설치된 ollama 실행 파일 위치 (없으면 None)"""
    found = shutil.which("ollama")
    if found:
        return found
    candidates = []
    if WINDOWS:
        local = os.getenv("LOCALAPPDATA") or ""
        candidates += [Path(local) / "Programs" / "Ollama" / "ollama.exe"]
    else:
        candidates += [Path("/Applications/Ollama.app/Contents/Resources/ollama"), Path("/usr/local/bin/ollama"),
                       Path("/opt/homebrew/bin/ollama")]
    return next((str(p) for p in candidates if p.is_file()), None)


def start_ollama(wait: float = 20) -> bool:
    """Ollama 가 꺼져 있으면 뒤에서 켠다. 켜졌으면 True"""
    if ollama_running():
        return True
    exe = ollama_exe()
    if not exe:
        return False
    try:
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, start_new_session=not WINDOWS)
    except OSError:
        return False
    end = time.time() + wait
    while time.time() < end:
        if ollama_running():
            return True
        time.sleep(0.5)
    return False


def free_gb() -> float:
    return shutil.disk_usage(Path.home()).free / 1024 ** 3


def status() -> dict:
    running = ollama_running()
    have = installed_models() if running else set()
    models = [{"name": n, "what": w, "gb": gb, "ready": n in have} for n, w, gb in MODELS]
    with _lock:
        job = json.loads(json.dumps(_job))
    return {"installed": bool(ollama_exe()) or running, "running": running, "models": models,
            "ready": running and all(m["ready"] for m in models), "job": job, "windows": WINDOWS,
            "free_gb": round(free_gb(), 1), "need_gb": NEED_FREE_GB, "download_page": OLLAMA_DOWNLOAD_PAGE}


def is_ready() -> bool:
    return status()["ready"]


def _set(**kw) -> None:
    with _lock:
        _job.update(kw)


def _install_windows() -> None:
    """공식 설치 파일을 받아 조용히 설치하고 켠다"""
    try:
        _set(step="download-ollama", message="Ollama 설치 파일을 받는 중…", error="")
        target = Path(tempfile.gettempdir()) / "OllamaSetup.exe"
        with urllib.request.urlopen(OLLAMA_WIN_SETUP, timeout=60) as res, open(target, "wb") as out:
            total = int(res.headers.get("Content-Length") or 0)
            done = 0
            while chunk := res.read(1 << 20):
                out.write(chunk)
                done += len(chunk)
                if total:
                    _set(message=f"Ollama 설치 파일을 받는 중… {done * 100 // total}%")
        _set(step="install-ollama", message="Ollama 를 설치하는 중… (설치 창이 잠깐 뜰 수 있어요)")
        # Inno Setup 설치 파일: /SILENT 면 묻는 것 없이 진행 막대만 보이고 끝난다
        subprocess.run([str(target), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=False)
        _set(step="start-ollama", message="Ollama 를 켜는 중…")
        if not start_ollama(wait=60):
            raise RuntimeError("Ollama 를 설치했지만 켜지 않았어요. 컴퓨터를 다시 켠 뒤 프로그램을 다시 실행해 주세요.")
        _set(step="idle", message="Ollama 준비 완료")
    except Exception as e:
        _set(step="idle", message="", error=f"Ollama 설치에 실패했어요: {e}")


def _turn_on() -> None:
    """설치는 되어 있는데 꺼진 Ollama 를 켠다"""
    _set(step="start-ollama", message="Ollama 를 켜는 중…", error="")
    if start_ollama(wait=60):
        _set(step="idle", message="")
    else:
        _set(step="idle", message="", error="Ollama 를 켜지 못했어요. 컴퓨터를 다시 켠 뒤 다시 실행해 주세요.")


def _pull_all() -> None:
    """빠진 모델을 차례로 받는다. 진행률은 _job['pulls'][모델] = {done, total}"""
    try:
        if not start_ollama():
            raise RuntimeError("Ollama 가 켜져 있지 않아요")
        have = installed_models()
        for name, what, _gb in MODELS:
            if name in have:
                continue
            _set(step="pull", message=f"{what} 모델({name})을 받는 중…", error="")
            body = json.dumps({"model": name, "stream": True}).encode("utf-8")
            req = urllib.request.Request(f"{OLLAMA_URL}/api/pull", body, {"Content-Type": "application/json"})
            layers: dict[str, list[int]] = {}   # 모델은 여러 조각(layer)으로 나뉘어 받아진다
            with urllib.request.urlopen(req, timeout=3600) as res:
                for line in res:
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    if msg.get("error"):
                        raise RuntimeError(msg["error"])
                    if msg.get("digest") and msg.get("total"):
                        layers[msg["digest"]] = [msg.get("completed") or 0, msg["total"]]
                        done = sum(d for d, _ in layers.values())
                        total = sum(t for _, t in layers.values())
                        with _lock:
                            _job["pulls"][name] = {"done": done, "total": total}
            with _lock:
                _job["pulls"][name] = {"done": 1, "total": 1}
        _set(step="idle", message="모든 준비가 끝났어요")
    except Exception as e:
        _set(step="idle", message="", error=f"모델을 받지 못했어요: {e} (인터넷 연결을 확인하고 다시 눌러 주세요)")


def _start(target) -> bool:
    with _lock:
        if _job["step"] != "idle":
            return False
        _job["step"] = "starting"
    threading.Thread(target=target, daemon=True).start()
    return True


def register(app: Flask) -> None:
    @app.get("/setup")
    def setup_page():
        return PAGE

    @app.get("/api/setup/status")
    def setup_status():
        return jsonify(status())

    @app.post("/api/setup/install")
    def setup_install():
        if ollama_running() or ollama_exe():
            _start(_turn_on)
            return jsonify(ok=True, opened=None)
        if WINDOWS:
            _start(_install_windows)
            return jsonify(ok=True, opened=None)
        return jsonify(ok=True, opened=OLLAMA_DOWNLOAD_PAGE)   # 맥 · 리눅스: 다운로드 페이지를 연다

    @app.post("/api/setup/pull")
    def setup_pull():
        if free_gb() < NEED_FREE_GB:
            return jsonify(error=f"저장 공간이 부족해요. 최소 {NEED_FREE_GB}GB 가 비어 있어야 해요 "
                                 f"(지금 {free_gb():.1f}GB)."), 400
        _start(_pull_all)
        return jsonify(ok=True)


PAGE = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>활동 기록 · 처음 준비</title>
<style>
  @font-face { font-family: "Site"; src: url("/static/fonts/SeoulNamsanEB.otf") format("opentype");
               font-weight: 100 900; font-display: swap; }
  :root { --primary: #4e73df; --ink: #2e3142; --muted: #6e707e; --line: #e3e6f0; --ok: #1cc88a; --bad: #e74a3b; }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 2rem 1rem;
         font-family: "Site", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; color: var(--ink);
         background: linear-gradient(180deg, #4e73df 0%, #224abe 100%); }
  .box { width: min(36rem, 100%); padding: 2rem; background: #fff; border-radius: .8rem;
         box-shadow: 0 1rem 3rem rgba(0, 0, 0, .2); }
  h1 { margin: 0 0 .3rem; font-size: 1.5rem; color: var(--primary); }
  .lead { margin: 0 0 1.5rem; color: var(--muted); line-height: 1.6; }
  ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 1rem; }
  li { display: grid; grid-template-columns: 2.2rem 1fr; gap: .2rem .8rem; align-items: start; }
  .num { grid-row: span 2; display: grid; place-items: center; width: 2.2rem; height: 2.2rem; border-radius: 50%;
         font-weight: 800; color: #fff; background: #c5cbe0; }
  li.done .num { background: var(--ok); }
  li.now .num { background: var(--primary); }
  li b { font-size: 1.05rem; }
  li p { margin: 0; font-size: .9rem; color: var(--muted); line-height: 1.5; }
  .bar { height: .55rem; margin-top: .4rem; overflow: hidden; border-radius: 99px; background: #eaecf4; }
  .bar i { display: block; height: 100%; width: 0; border-radius: 99px; background: var(--primary); transition: width .4s; }
  .acts { display: flex; align-items: center; gap: .8rem; margin-top: 1.8rem; }
  button { padding: .75rem 1.4rem; font: inherit; font-size: 1rem; color: #fff; background: var(--primary);
           border: 0; border-radius: .45rem; cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
  #msg { font-size: .9rem; color: var(--muted); }
  #err { margin: 1rem 0 0; min-height: 1.2em; font-size: .9rem; color: var(--bad); }
</style>
</head>
<body>
<main class="box">
  <h1>활동 기록을 쓸 준비를 할게요</h1>
  <p class="lead">처음 한 번만 하면 돼요. AI가 이 컴퓨터 안에서만 돌아가서, 내 기록이 밖으로 나가지 않아요.
    모델을 받는 데 인터넷 속도에 따라 10~30분쯤 걸려요.</p>
  <ol>
    <li id="s1"><span class="num">1</span><b>AI 엔진(Ollama) 설치</b><p id="s1-text">확인하는 중…</p></li>
    <li id="s2"><span class="num">2</span><b>AI 모델 받기 (약 4.6GB)</b><p id="s2-text">엔진을 설치한 뒤에 받아요.</p></li>
    <li id="s3"><span class="num">3</span><b>시작하기</b><p>준비가 끝나면 바로 활동 기록 화면으로 넘어가요.</p></li>
  </ol>
  <p id="err" role="alert"></p>
  <div class="acts"><button id="go" type="button" disabled>확인하는 중…</button><span id="msg" aria-live="polite"></span></div>
</main>
<script>
const $ = id => document.getElementById(id);
let st = null;
const gb = n => (n / 1024 ** 3).toFixed(1);

function stepState(id, state) {
  $(id).className = state;
}
function render() {
  const busy = st.job.step !== 'idle';
  $('err').textContent = st.job.error || '';
  $('msg').textContent = st.job.message || '';
  // 1단계
  stepState('s1', st.running ? 'done' : 'now');
  $('s1-text').textContent = st.running ? '설치되어 있고 켜져 있어요.'
    : st.installed ? '설치되어 있지만 꺼져 있어요. 아래 버튼을 누르면 켜요.'
    : st.windows ? '아래 버튼을 누르면 자동으로 받아서 설치해요.'
    : '아래 버튼을 누르면 다운로드 페이지가 열려요. 설치한 뒤 Ollama 를 한 번 실행해 주세요.';
  // 2단계
  const s2 = $('s2-text');
  s2.replaceChildren();
  if (!st.running) {
    stepState('s2', '');
    s2.textContent = '엔진을 설치한 뒤에 받아요.';
  } else {
    stepState('s2', st.ready ? 'done' : 'now');
    for (const m of st.models) {
      const pull = st.job.pulls[m.name];
      const line = document.createElement('span');
      line.style.display = 'block';
      const pct = m.ready ? 100 : pull && pull.total ? Math.floor(pull.done * 100 / pull.total) : 0;
      line.textContent = `${m.what} (${m.gb}GB) — ` + (m.ready ? '받음' : pull ? `${pct}% (${gb(pull.done)} / ${gb(pull.total)}GB)` : '받아야 해요');
      s2.append(line);
      const bar = document.createElement('div');
      bar.className = 'bar';
      bar.innerHTML = '<i></i>';
      bar.firstChild.style.width = pct + '%';
      s2.append(bar);
    }
    if (!st.ready && st.free_gb < st.need_gb) {
      $('err').textContent = `저장 공간이 부족해요. 최소 ${st.need_gb}GB 가 비어 있어야 해요 (지금 ${st.free_gb}GB).`;
    }
  }
  stepState('s3', st.ready ? 'now' : '');
  // 버튼
  const go = $('go');
  go.disabled = busy;
  go.textContent = busy ? '진행 중…' : st.ready ? '시작하기' : !st.running ? (st.installed ? 'AI 엔진 켜기' : 'AI 엔진 설치하기')
                   : 'AI 모델 받기';
}
async function poll() {
  try {
    st = await (await fetch('/api/setup/status')).json();
    render();
  } catch {
    $('msg').textContent = '프로그램과 연결이 끊겼어요. 프로그램을 다시 실행해 주세요.';
  }
}
$('go').addEventListener('click', async () => {
  if (!st) return;
  if (st.ready) { location.href = '/?from-setup'; return; }
  const url = st.running ? '/api/setup/pull' : '/api/setup/install';
  $('go').disabled = true;
  const res = await fetch(url, { method: 'POST' });
  const data = await res.json();
  if (!res.ok) $('err').textContent = data.error;
  if (data.opened) window.open(data.opened, '_blank', 'noopener');
  poll();
});
poll();
setInterval(poll, 1000);
</script>
</body>
</html>
"""
