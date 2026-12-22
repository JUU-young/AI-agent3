#!/usr/bin/env python3
"""드래그 앤 드롭 웹 화면 — 파일을 올리면 extract_keywords.py 로 분석해서 저장

실행:
    python app.py        →  브라우저에서 http://127.0.0.1:5000

- 올린 파일은 uploads/ 폴더에 저장
- 분석 결과는 activities.json 에 저장 (터미널 버전과 같은 기록을 같이 씀)
- 기록은 프로그램 진행 날짜순 타임라인(세로선 + 동그라미)으로 '프로그램 이름 - 날짜' 상자를 보여 주고,
  누르면 등록한 파일이 든 상자가 펼쳐지면서 동그라미가 커짐
- 펼치면 활동 유형 · 핵심 역량 · 분야 · 내용도 나오고, 파일마다 '읽기' 로 새 탭에서 열어 볼 수 있음
- 줄 오른쪽의 '삭제' 로 기록과 올린 파일을 함께 지움
- 상세검색: 기간(언제부터 ~ 언제까지), 활동 유형, 핵심 역량을 골라 맞는 기록만 볼 수 있음
- 이미지는 글자를 읽지 않고(OCR 안 함) 파일만 저장한다. 이미지만 올리면 제목은 파일 이름이 되고,
  문서와 함께 묶으면 문서에서 뽑은 기록에 딸려 저장됨. 기록을 펼치면 사진이 미리보기로 나옴
- '타임라인 이미지로 저장' 으로 지금 보이는 타임라인을 PNG 그림 파일로 내려받을 수 있음
- 파일을 올리면 '올릴 파일' 목록에 모이고, '등록' 을 눌러야 분석·저장한다
- 등록할 때 메모를 함께 적을 수 있다. 메모는 분석에 쓰지 않고 기록의 memo 에 그대로 남는다
- 등록한 뒤에도 기록을 펼쳐 '메모 수정'(없으면 '메모 쓰기')으로 메모를 고치거나 지울 수 있다
- 모은 파일들은 한 묶음(기록 1건)으로 저장 — 화면의 체크를 끄면 파일마다 따로 기록

묶음 기록은 activities.json 에 이렇게 남는다 (file 은 기록을 구분하는 이름, files 는 실제 파일 목록):
    {"file": "공고문.pdf + 포스터.jpg", "files": ["공고문.pdf", "포스터.jpg"], "title": ..., ...}
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

import extract_keywords as ek

UPLOADS = Path(__file__).with_name("uploads")
ALLOWED = {".pdf", ".docx"} | ek.IMAGE_EXT | ek.TEXT_EXT
MAX_MB = 50
MEMO_MAX = 2000  # 기록에 남기는 메모의 최대 글자 수
# 상세검색에 체크박스로 보여 줄 분류 이름들 (extract_keywords.py 의 사전 순서 그대로).
# 사전이 없는 예전 버전이면 비워 두고, 화면이 기록에 나온 값만으로 체크박스를 만든다
FILTER_OPTIONS = {
    "types": list(getattr(ek, "ACTIVITY_TYPES", {})) + ([ek.OTHER_TYPE] if hasattr(ek, "OTHER_TYPE") else []),
    "skills": list(getattr(ek, "CORE_SKILLS", {})),
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024
analyze_lock = threading.Lock()  # OCR·형태소 분석은 한 번에 하나씩
db_lock = threading.Lock()       # activities.json 읽기·쓰기가 겹치지 않게


def safe_name(raw: str) -> str:
    """폴더 경로와 윈도우에서 못 쓰는 글자만 뺀 파일 이름 (한글은 그대로 둠)"""
    name = Path(raw.replace("\\", "/")).name
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")


@app.get("/")
def index():
    return PAGE


def discard(path: Path) -> None:
    """파일 지우기. 윈도우에서 아직 열려 있어 못 지우면 넘어감 (임시 파일은 다음 실행 때 정리)"""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@app.get("/api/items")
def items():
    with db_lock:
        data = ek.load()
    # 프로그램 진행 날짜(start)가 빠른 순, 날짜를 못 찾은 기록은 맨 뒤
    data.sort(key=lambda it: (it["start"] is None, it["start"] or "", it["title"]))
    for it in data:
        # 화면의 '읽기' 버튼용: uploads/ 에 실제로 있는 파일만 알려 준다 (activities.json 에는 저장하지 않는 값)
        it["readable"] = [f for f in record_files(it) if safe_name(f) == f and (UPLOADS / f).is_file()]
    return jsonify(data)


@app.get("/files/<name>")
def read_file(name: str):
    """'읽기' 버튼: uploads/ 에 저장된 파일을 브라우저에서 보여 준다."""
    ext = Path(name).suffix.lower()
    if safe_name(name) != name or ext not in ALLOWED or not (UPLOADS / name).is_file():
        return Response("파일을 찾을 수 없습니다", status=404, mimetype="text/plain")
    if ext == ".docx" or ext in ek.TEXT_EXT:
        # 브라우저가 바로 못 여는 DOCX 와, 인코딩이 제각각인 글 파일은 추출한 글자로 보여 준다
        try:
            text = ek.extract_text(UPLOADS / name)
        except Exception as e:
            return Response(f"파일을 읽지 못했습니다: {e}", status=422, mimetype="text/plain")
        resp = Response(text, mimetype="text/plain")
    else:
        resp = send_from_directory(UPLOADS, name)  # PDF·이미지는 원본 그대로
    resp.headers["X-Content-Type-Options"] = "nosniff"  # 내용을 보고 다른 형식으로 해석하지 않게
    return resp


def record_files(it: dict) -> list[str]:
    """기록에 딸린 파일 이름들 (묶음 기록이면 여러 개)"""
    files = it.get("files")
    if not isinstance(files, list) or not files:
        files = [it["file"]]
    return [f for f in files if isinstance(f, str)]


@app.post("/api/delete")
def delete():
    data = request.get_json(silent=True)
    name = data.get("file") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name:
        return jsonify(error="지울 기록을 알 수 없습니다"), 400
    with db_lock:
        records = ek.load()
        kept = [it for it in records if it["file"] != name]
        if len(kept) == len(records):
            return jsonify(error="이미 지워진 기록입니다"), 404
        ek.save(kept)
        in_use = {f for it in kept for f in record_files(it)}
        for it in records:
            if it["file"] != name:
                continue
            for f in record_files(it):
                # uploads/ 안의 파일이고, 남은 다른 기록이 쓰지 않을 때만 같이 지움
                if f not in in_use and safe_name(f) == f:
                    discard(UPLOADS / f)
    return jsonify(ok=True)


def clean_memo(raw: str) -> str:
    """메모를 저장할 모양으로 다듬는다: 줄바꿈을 \\n 으로 맞추고, 앞뒤 빈칸을 떼고, 너무 길면 자른다"""
    return raw.replace("\r\n", "\n").strip()[:MEMO_MAX]


@app.post("/api/memo")
def set_memo():
    """이미 등록한 기록의 메모를 고친다. 빈 메모를 보내면 메모를 지운다."""
    data = request.get_json(silent=True)
    name = data.get("file") if isinstance(data, dict) else None
    memo = data.get("memo") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name or not isinstance(memo, str):
        return jsonify(error="고칠 기록을 알 수 없습니다"), 400
    memo = clean_memo(memo)
    with db_lock:
        records = ek.load()
        target = next((it for it in records if it["file"] == name), None)
        if target is None:
            return jsonify(error="이미 지워진 기록입니다"), 404
        if memo:
            target["memo"] = memo
        else:
            target.pop("memo", None)
        ek.save(records)
    return jsonify(ok=True, memo=memo)


def read_upload(f, name: str) -> tuple[Path | None, str]:
    """올라온 파일 하나를 uploads/ 에 임시 이름으로 받아 글자를 추출한다.

    이미지는 글자를 읽지 않고(OCR 을 돌리지 않고) 파일만 받는다. 이때 추출한 글자는 빈 문자열.
    성공하면 (임시 경로, 추출한 글자), 실패하면 (None, 오류 메시지).
    임시 이름으로 받는 이유: 기록까지 성공했을 때만 제자리에 두어, 실패한 파일이 기존 파일을 덮지 않게.
    """
    if not name:
        return None, "파일 이름을 알 수 없습니다"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        return None, f"지원하지 않는 형식입니다: {ext or name} (PDF, DOCX, TXT, 이미지만 가능)"
    fd, tmp_path = tempfile.mkstemp(dir=UPLOADS, prefix=".tmp-", suffix=ext)
    os.close(fd)
    tmp = Path(tmp_path)
    text, error = "", None
    try:
        f.save(tmp)
        if ext not in ek.IMAGE_EXT:  # 이미지는 읽지 않고 저장만 한다
            with analyze_lock:
                text = ek.extract_text(tmp)
    except Exception as e:
        error = str(e) or type(e).__name__
    if error is not None:
        # except 밖에서 지운다: 예외가 살아 있는 동안은 분석기가 파일을 열고 있어 윈도우에서 삭제가 막힘
        discard(tmp)
        return None, error
    return tmp, text


def analyze_joined(text: str) -> dict:
    """이어 붙인 글자를 extract_keywords.analyze 로 분석한다.

    analyze 는 파일 경로를 받으므로 글자를 임시 .txt 로 써서 넘긴다.
    extract_keywords.py 를 통째로 바꿔도 analyze(경로) 만 있으면 그대로 동작하게 하려는 것.
    """
    fd, tmp_path = tempfile.mkstemp(dir=UPLOADS, prefix=".tmp-", suffix=".txt")
    tmp = Path(tmp_path)
    try:
        with os.fdopen(fd, "wb") as out:  # 바이트로 써서 줄바꿈이 \r\n 으로 바뀌지 않게
            out.write(text.encode("utf-8", "replace"))
        with analyze_lock:
            item = ek.analyze(tmp)
    finally:
        discard(tmp)
    item.pop("file", None)  # 임시 파일 이름이 들어 있으므로 뺌. 진짜 이름은 부르는 쪽에서 붙임
    return item


def photo_record(title: str) -> dict:
    """이미지만 올렸을 때의 기록. 제목만 있고 날짜·키워드·내용은 비어 있다."""
    item = {"title": title, "start": None, "end": None, "keywords": []}
    if hasattr(ek, "OTHER_TYPE"):  # 활동 유형·핵심 역량을 쓰는 버전이면 그 칸도 채워 둔다
        item.update(types=[ek.OTHER_TYPE], skills=[])
    item["program"] = ""
    return item


@app.post("/api/upload")
def upload():
    """요청 하나 = 기록 1건. 파일이 여러 개 오면 글자를 이어 붙여 한 묶음으로 기록한다."""
    uploaded = [f for f in request.files.getlist("file") if f.filename]
    if not uploaded:
        return jsonify(error="파일이 없습니다"), 400
    # 등록할 때 함께 적은 메모 (분석에는 쓰지 않고 기록에 그대로 남긴다)
    memo = clean_memo(request.form.get("memo") or "")

    UPLOADS.mkdir(exist_ok=True)
    ready: list[tuple[str, Path, str]] = []  # (파일 이름, 임시 경로, 추출한 글자)
    skipped: list[dict] = []                 # 읽지 못해 묶음에서 빠진 파일
    for f in uploaded:
        name = safe_name(f.filename)
        if any(name == n for n, _, _ in ready):
            tmp, text = None, "같은 이름의 파일이 한 번에 두 개 올라왔습니다"
        else:
            tmp, text = read_upload(f, name)
        if tmp is None:
            skipped.append({"file": name or f.filename, "error": text})
        else:
            ready.append((name, tmp, text))

    item, error = None, None
    try:
        if not ready:
            raise ValueError(skipped[0]["error"] if len(skipped) == 1 else "읽을 수 있는 파일이 없습니다")
        names = [n for n, _, _ in ready]
        text = "\n".join(t for _, _, t in ready)
        if not text.strip() and any(Path(n).suffix.lower() in ek.IMAGE_EXT for n in names):
            # 이미지만 올린 경우(이미지는 글자를 읽지 않음): 분석할 글이 없으니 파일 이름을 제목으로 해서 저장한다
            item = photo_record(Path(names[0]).stem)
        else:
            item = analyze_joined(text)
        if len(names) == 1:
            item = {"file": names[0], **item}
        else:
            # 묶음: file 은 기록을 구분하는 이름(터미널 버전도 이걸로 봄), files 는 실제 파일 목록(올린 순서)
            item = {"file": " + ".join(sorted(names)), "files": names, **item}
        with db_lock:
            for name, tmp, _ in ready:
                os.replace(tmp, UPLOADS / name)
            records = {it["file"]: it for it in ek.load()}
            old = records.get(item["file"])
            if memo:
                item["memo"] = memo
            elif old and old.get("memo"):
                item["memo"] = old["memo"]  # 메모 없이 다시 등록해도 전에 적어 둔 메모는 남긴다
            records[item["file"]] = item  # 같은 파일(같은 묶음)을 다시 올리면 기록을 새로 덮어씀
            ek.save(list(records.values()))
    except Exception as e:
        error = str(e) or type(e).__name__
    if error is not None:
        for _, tmp, _ in ready:
            discard(tmp)
        return jsonify(error=error, skipped=skipped), 422
    return jsonify(item=item, skipped=skipped)


@app.errorhandler(413)
def too_large(_e):
    return jsonify(error=f"파일이 너무 큽니다 (한 번에 최대 {MAX_MB}MB)"), 413


PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>문서 키워드 추출</title>
<style>
  :root { color-scheme: light dark; --line: #8884; --accent: #2f6fed; }
  * { box-sizing: border-box; }
  body { max-width: 720px; margin: 0 auto; padding: 32px 20px 64px; line-height: 1.6;
         background: Canvas; color: CanvasText;
         font-family: "Pretendard", "Malgun Gothic", system-ui, sans-serif; }
  h1 { font-size: 1.4rem; margin: 0 0 4px; }
  h2 { font-size: 1rem; margin: 36px 0 12px; }
  .listhead { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin: 36px 0 12px; }
  .listhead h2 { margin: 0; }
  .hint { margin: 0 0 20px; opacity: .7; font-size: .9rem; }

  #drop { display: block; padding: 44px 20px; text-align: center; cursor: pointer;
          border: 2px dashed var(--line); border-radius: 14px; transition: .15s; }
  #drop * { pointer-events: none; }
  #drop strong { display: block; font-size: 1.05rem; }
  #drop span { opacity: .7; font-size: .9rem; }
  #drop.over, #drop:hover, #drop:focus-within { border-color: var(--accent); background: #2f6fed14; }
  #pick { position: absolute; opacity: 0; width: 1px; height: 1px; }

  #pending { list-style: none; margin: 12px 0 0; padding: 0; font-size: .9rem; }
  #pending li { display: flex; justify-content: space-between; align-items: center; gap: 12px;
                padding: 6px 10px; margin-bottom: 6px; border: 1px solid var(--line); border-radius: 10px; }
  #pending span { overflow-wrap: anywhere; }
  #note { margin: 10px 0 0; font-size: .85rem; opacity: .7; }
  .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; margin-top: 10px; }
  .memo { display: block; margin-top: 12px; font-size: .9rem; }
  .memo span { display: block; margin-bottom: 4px; font-weight: 600; }
  .memo i { font-style: normal; font-weight: 400; opacity: .6; }
  .memo textarea, .memo-box textarea {
    display: block; width: 100%; padding: 8px 10px; font: inherit; line-height: 1.5; color: inherit;
    background: transparent; border: 1px solid var(--line); border-radius: 10px; resize: vertical; }
  .opt { display: inline-flex; align-items: center; gap: 6px; font-size: .9rem; cursor: pointer; }
  #register { font: inherit; font-weight: 600; padding: 8px 24px; cursor: pointer; color: #fff;
              background: var(--accent); border: 0; border-radius: 10px; }
  .plain { font: inherit; font-size: .8rem; padding: 2px 10px; cursor: pointer; color: inherit;
           background: none; border: 1px solid var(--line); border-radius: 8px; white-space: nowrap; }
  #register:disabled, .plain:disabled { opacity: .45; cursor: default; }

  #log { list-style: none; margin: 12px 0 0; padding: 0; font-size: .9rem; }
  #log li { padding: 3px 0; overflow-wrap: anywhere; }
  #log .ok { color: #1a8f4c; }
  #log .err { color: #d43d3d; }

  /* 상세검색: 왼쪽에 항목 이름, 오른쪽에 날짜 칸이나 체크박스들 */
  .search { margin-bottom: 14px; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
  .srow { display: flex; border-bottom: 1px solid var(--line); }
  .shead { flex: none; width: 104px; padding: 12px 14px; font-size: .9rem; font-weight: 600; background: #8881; }
  .sbody { flex: 1; min-width: 0; padding: 10px 14px; font-size: .9rem; }
  .period { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .period input { font: inherit; padding: 4px 8px; color: inherit; background: transparent;
                  border: 1px solid var(--line); border-radius: 8px; }
  .checks { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px 12px; }
  .checks label { display: flex; align-items: center; gap: 6px; min-width: 0; cursor: pointer; }
  .search i { font-style: normal; opacity: .6; }
  .sfoot { display: flex; justify-content: space-between; align-items: center; gap: 12px;
           padding: 8px 14px; font-size: .85rem; }
  @media (max-width: 520px) {
    .srow { display: block; }
    .shead { width: auto; padding: 8px 14px; }
  }

  /* 저장된 기록: 왼쪽 세로선(타임라인)에 기록마다 동그라미, 그 오른쪽에 '프로그램 이름 - 날짜' 상자.
     상자를 누르면 아래에 내용 상자가 오른쪽으로 어긋나게 펼쳐지고, 동그라미도 함께 커진다 */
  #list.timeline { position: relative; padding: 0 0 36px 34px; }
  #list.timeline::before { content: ''; position: absolute; left: 11px; top: 22px; bottom: 5px; width: 2px;
                           background: #8889; }
  #list.timeline::after { content: ''; position: absolute; left: 7px; bottom: 0; width: 10px; height: 10px;
                          border-radius: 50%; background: #888; }
  .rec { position: relative; margin-bottom: 14px; }
  .dot { position: absolute; left: -29px; top: 15px; width: 14px; height: 14px; border-radius: 50%;
         background: var(--accent); box-shadow: 0 0 0 3px Canvas;
         transition: transform .4s cubic-bezier(.3, 1.5, .5, 1), box-shadow .3s ease; }  /* 살짝 튀듯이 커진다 */
  .rec.open .dot { transform: scale(1.5); box-shadow: 0 0 0 2px Canvas, 0 0 0 4px var(--accent); }
  .row { position: relative; z-index: 1; display: flex; align-items: center; gap: 6px; margin-right: 44px;
         background: Canvas; border: 1px solid var(--line); border-radius: 12px; transition: border-color .3s ease; }
  .row:hover, .row:focus-within, .rec.open .row { border-color: var(--accent); }
  .toggle { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; padding: 8px 10px;
            font: inherit; color: inherit; text-align: left; cursor: pointer;
            background: none; border: 0; border-radius: 10px; }
  .toggle .ico { flex: none; display: inline-flex; opacity: .75; }
  .toggle .label { min-width: 0; overflow-wrap: anywhere; }
  .toggle .when { opacity: .6; }
  .del { margin-right: 8px; color: #d43d3d; }
  .del:hover, .del:focus-visible { border-color: #d43d3d; background: #d43d3d14; }
  /* 내용 상자를 부드럽게 펼치는 틀: 높이를 0 에서 내용 높이까지(grid 의 0fr → 1fr) 늘리면서 서서히 나타낸다.
     접혀 있을 때는 안쪽을 숨겨서(visibility) 보이지 않는 '읽기' 링크에 탭 키가 가지 않게 한다 */
  .fold { display: grid; grid-template-rows: 0fr; margin: 0 0 0 44px; opacity: 0;
          transition: grid-template-rows .35s ease, margin-top .35s ease, opacity .3s ease; }
  .rec.open .fold { grid-template-rows: 1fr; margin-top: -10px; opacity: 1; }
  .clip { min-height: 0; overflow: hidden; visibility: hidden; transition: visibility 0s .35s; }
  .rec.open .clip { visibility: visible; transition-delay: 0s; }
  .kids { padding: 22px 14px 12px; border: 1px solid var(--line); border-radius: 12px; }
  @media (max-width: 520px) {
    .row { margin-right: 20px; }
    .fold { margin-left: 20px; }
  }
  /* 컴퓨터에서 '애니메이션 줄이기' 를 켜 둔 경우: 튀는 효과 없이 짧게만 움직인다 */
  @media (prefers-reduced-motion: reduce) {
    .dot, .row, .fold { transition-duration: .15s; transition-timing-function: ease; }
    .clip { transition-delay: .15s; }
  }
  .kids ul { list-style: none; margin: 0 0 4px; padding: 0; }
  .kids li { display: flex; justify-content: space-between; align-items: center; gap: 12px;
             padding: 5px 8px 5px 0; font-size: .95rem; }
  .kids li span { min-width: 0; overflow-wrap: anywhere; }
  .kids i { font-style: normal; font-size: .85rem; opacity: .6; }
  .thumbs { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 4px; }
  .thumbs img { display: block; height: 110px; max-width: 100%; object-fit: cover;
                border: 1px solid var(--line); border-radius: 8px; }
  a.plain { display: inline-block; text-decoration: none; }
  a.plain:hover, a.plain:focus-visible { border-color: var(--accent); color: var(--accent); }
  .kids p { margin: 8px 0 0; font-size: .85rem; overflow-wrap: anywhere; }
  .kids .meta { opacity: .7; }
  .kids .memo-text { padding: 8px 10px; border-radius: 8px; background: #8881; }
  .memo-box { margin-top: 8px; }
  .memo-box .memo-text { margin: 0 0 6px; }
  .memo-box textarea { font-size: .85rem; }
  .memo-bar { display: flex; gap: 8px; margin-top: 6px; }
  .memo-text b { display: block; margin-bottom: 2px; }
  .memo-text span { white-space: pre-wrap; }
  .tags b { display: inline-block; min-width: 4.5em; margin-right: 8px; font-weight: 600; }
  .tags span { display: inline-block; margin: 0 6px 4px 0; padding: 1px 10px; border-radius: 99px;
               background: #2f6fed22; color: var(--accent); font-size: .85rem; }
  .empty { opacity: .6; }
</style>
</head>
<body>
  <h1>문서 · 이미지 키워드 추출</h1>
  <p class="hint">파일을 올리고 등록을 누르면 프로그램 이름 · 날짜 · 분야 키워드 · 내용을 뽑아서 저장합니다.</p>

  <label id="drop">
    <input type="file" id="pick" multiple accept=".pdf,.docx,.txt,.md,.csv,image/*">
    <strong>여기에 파일을 끌어다 놓으세요</strong>
    <span>또는 눌러서 선택 · PDF, DOCX, TXT는 분석, 이미지는 저장만 · 여러 번 나눠서 올려도 됩니다</span>
  </label>

  <ul id="pending" aria-label="올릴 파일"></ul>
  <p id="note"></p>
  <label class="memo">
    <span>메모 <i>(선택)</i></span>
    <textarea id="memo" rows="3" maxlength="__MEMO_MAX__"
              placeholder="이 기록에 남길 메모를 적어 두세요. 예: 내가 맡은 역할, 배운 점, 나중에 자기소개서에 쓸 내용"></textarea>
  </label>
  <div class="actions">
    <button type="button" id="register" disabled>등록</button>
    <button type="button" id="clear" class="plain" disabled>모두 빼기</button>
    <label class="opt"><input type="checkbox" id="bundle" checked> 한 묶음(기록 1건)으로 등록</label>
  </div>
  <ul id="log"></ul>

  <div class="listhead">
    <h2>저장된 기록 <span id="count"></span></h2>
    <button type="button" id="save-image" class="plain" disabled>타임라인 이미지로 저장</button>
  </div>

  <div class="search" role="group" aria-label="상세검색">
    <div class="srow">
      <div class="shead">기간별</div>
      <div class="sbody period">
        <input type="date" id="from" aria-label="기간 시작 날짜">
        <span>~</span>
        <input type="date" id="to" aria-label="기간 끝 날짜">
        <i>이 기간에 하루라도 진행한 프로그램</i>
      </div>
    </div>
    <div class="srow">
      <div class="shead" id="h-types">활동 유형</div>
      <div class="sbody checks" id="f-types" role="group" aria-labelledby="h-types"></div>
    </div>
    <div class="srow">
      <div class="shead" id="h-skills">핵심 역량</div>
      <div class="sbody checks" id="f-skills" role="group" aria-labelledby="h-skills"></div>
    </div>
    <div class="sfoot">
      <i>같은 줄에서는 하나라도 맞으면, 줄끼리는 모두 맞아야 보입니다</i>
      <button type="button" id="reset" class="plain" disabled>검색 조건 지우기</button>
    </div>
  </div>

  <div id="list"></div>

<script>
const MAX_MB = __MAX_MB__;
const MEMO_MAX = __MEMO_MAX__;   // 메모 최대 글자 수
const $ = id => document.getElementById(id);
const drop = $('drop'), pick = $('pick'), log = $('log'), list = $('list');

// 놓는 곳이 빗나가도 브라우저가 파일을 열어 버리지 않게
['dragover', 'drop'].forEach(ev => window.addEventListener(ev, e => e.preventDefault()));
drop.addEventListener('dragover', () => drop.classList.add('over'));
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', e => { drop.classList.remove('over'); stage([...e.dataTransfer.files]); });
pick.addEventListener('change', () => { stage([...pick.files]); pick.value = ''; });
$('register').addEventListener('click', register);
$('clear').addEventListener('click', () => { pending = []; renderPending(); });
$('bundle').addEventListener('change', renderPending);

let pending = [];   // 올렸지만 아직 등록을 누르지 않은 파일들
let busy = false;   // 등록(분석·저장)이 진행 중인지

// 올린 파일을 바로 보내지 않고 목록에 모아 둔다. 같은 이름을 또 올리면 새 파일로 바꿔 넣는다
function stage(files) {
  for (const f of files) {
    const i = pending.findIndex(p => p.name === f.name);
    if (i >= 0) pending[i] = f; else pending.push(f);
  }
  renderPending();
}

const sizeText = n => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))}KB` : `${(n / 1024 / 1024).toFixed(1)}MB`);

function renderPending() {
  const ul = $('pending');
  ul.replaceChildren();
  pending.forEach((f, i) => {
    const li = add(ul, 'li');
    add(li, 'span', `${f.name} (${sizeText(f.size)})`);
    const out = add(li, 'button', '빼기');
    out.type = 'button';
    out.className = 'plain';
    out.setAttribute('aria-label', `${f.name} 빼기`);
    out.addEventListener('click', () => { pending.splice(i, 1); renderPending(); });
  });
  const n = pending.length, together = $('bundle').checked;
  $('register').disabled = busy || !n;
  $('register').textContent = busy ? '등록 중…' : n ? `등록 (${n}개)` : '등록';
  $('clear').disabled = !n;
  $('note').textContent =
    !n ? (busy ? '' : '파일을 올리면 여기에 모입니다. 다 모은 뒤 등록을 누르세요.')
    : n === 1 ? '등록을 누르면 저장됩니다. 파일을 더 올려서 묶을 수도 있습니다.'
    : together ? `등록을 누르면 파일 ${n}개가 기록 1건으로 저장됩니다. 제목은 맨 위 파일에서 가져옵니다.`
    : `등록을 누르면 파일 ${n}개가 각각 따로 기록됩니다.`;
}

// 등록 버튼: 모아 둔 파일을 서버로 보낸다. 서버는 요청 하나를 기록 1건으로 저장하므로
// 묶음이면 전부 한 요청으로, 아니면 파일마다 따로 보낸다
async function register() {
  if (busy || !pending.length) return;
  const files = pending;
  pending = [];
  busy = true;
  renderPending();
  const groups = $('bundle').checked && files.length > 1 ? [files] : files.map(f => [f]);
  const memo = $('memo').value.trim();   // 따로 기록할 때는 같은 메모가 기록마다 들어간다
  const failed = [];
  for (const group of groups) {
    if (!(await send(group, memo))) failed.push(...group);
  }
  busy = false;
  // 실패한 파일은 목록으로 되돌려, 문제 파일을 빼고 다시 등록할 수 있게 한다
  pending = [...failed.filter(f => !pending.some(p => p.name === f.name)), ...pending];
  // 전부 등록됐으면 메모 칸을 비운다 (실패가 있으면 다시 등록할 때 쓰도록 남겨 둔다)
  if (!failed.length && $('memo').value.trim() === memo) $('memo').value = '';
  renderPending();
}

// 파일 묶음 하나를 메모와 함께 보내 기록 1건으로 저장. 성공하면 true
async function send(group, memo) {
  const label = group.length > 1 ? `${group[0].name} 외 ${group.length - 1}개 (묶음)` : group[0].name;
  const li = document.createElement('li');
  li.textContent = `${label} — 분석 중…`;
  log.prepend(li);
  try {
    const size = group.reduce((sum, f) => sum + f.size, 0);
    if (size > MAX_MB * 1024 * 1024) throw new Error(`파일이 너무 큽니다 (한 번에 최대 ${MAX_MB}MB)`);
    const body = new FormData();
    group.forEach(f => body.append('file', f));
    if (memo) body.append('memo', memo);
    const res = await fetch('/api/upload', { method: 'POST', body });
    const data = await res.json();
    if (group.length > 1) {
      // 묶음 가운데 읽지 못해 빠진 파일을 바로 아래 줄에 알려 준다
      for (const s of data.skipped || []) {
        const sub = document.createElement('li');
        sub.textContent = `└ ${s.file} — 묶음에서 빠짐: ${s.error}`;
        sub.className = 'err';
        li.after(sub);
      }
    }
    if (!res.ok) throw new Error(data.error);
    li.textContent = `${label} — 등록 완료: ${data.item.title}`;
    li.className = 'ok';
    await refresh();
    return true;
  } catch (e) {
    li.textContent = `${label} — 실패: ${e.message}`;
    li.className = 'err';
    return false;
  }
}

// 기록에 딸린 파일 이름들 (묶음 기록이면 여러 개)
const filesOf = it => (Array.isArray(it.files) && it.files.length ? it.files : [it.file]);

async function remove(it) {
  const names = filesOf(it);
  const what = names.length > 1 ? `파일 ${names.length}개` : `파일(${names[0]})`;
  if (!confirm(`"${it.title}" 기록을 삭제할까요?\\nuploads 폴더에 저장된 ${what}도 함께 지워집니다.`)) return;
  try {
    const res = await fetch('/api/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ file: it.file }),
    });
    if (!res.ok && res.status !== 404) throw new Error((await res.json()).error);
  } catch (e) {
    alert(`삭제하지 못했습니다: ${e.message}`);
  }
  await refresh();
}

function add(parent, tag, text) {
  const el = parent.appendChild(document.createElement(tag));
  if (text) el.textContent = text;
  return el;
}

// 펼친 내용의 한 줄: '활동 유형  [봉사활동] [자격증 및 교육]' 처럼 이름과 꼬리표들. 값이 없으면 안내 글
function tagRow(parent, title, values, emptyText) {
  const p = add(parent, 'p');
  p.className = 'tags';
  add(p, 'b', title);
  if (Array.isArray(values) && values.length) values.forEach(v => add(p, 'span', v));
  else add(p, 'i', emptyText);
}

// 펼친 내용 안의 메모 칸. '보기'(메모 + 수정 버튼)와 '고치기'(입력 칸 + 저장·취소)를 오간다
function memoBox(parent, it) {
  const box = add(parent, 'div');
  box.className = 'memo-box';

  // 보기: 메모가 있으면 보여 주고(줄바꿈은 적은 그대로), 아래에 '메모 수정' 또는 '메모 쓰기' 버튼
  const view = focus => {
    box.replaceChildren();
    if (it.memo) {
      const text = add(box, 'p');
      text.className = 'memo-text';
      add(text, 'b', '메모');
      add(text, 'span', it.memo);
    }
    const edit = add(box, 'button', it.memo ? '메모 수정' : '메모 쓰기');
    edit.type = 'button';
    edit.className = 'plain';
    edit.addEventListener('click', form);
    if (focus) edit.focus();
  };

  // 고치기: 입력 칸에 지금 메모를 넣어 두고, 저장하면 서버에 보낸다. 다 지우고 저장하면 메모가 지워진다
  const form = () => {
    box.replaceChildren();
    const area = add(box, 'textarea');
    area.rows = 3;
    area.maxLength = MEMO_MAX;
    area.value = it.memo || '';
    area.setAttribute('aria-label', `${it.title} 메모`);
    const bar = add(box, 'div');
    bar.className = 'memo-bar';
    const save = add(bar, 'button', '저장');
    save.type = 'button';
    save.className = 'plain';
    const cancel = add(bar, 'button', '취소');
    cancel.type = 'button';
    cancel.className = 'plain';
    cancel.addEventListener('click', () => view(true));
    save.addEventListener('click', async () => {
      save.disabled = cancel.disabled = true;
      try {
        const res = await fetch('/api/memo', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ file: it.file, memo: area.value }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error);
        it.memo = data.memo;   // 목록 전체를 다시 그리지 않고 이 기록의 메모만 바꾼다
        view(true);
      } catch (e) {
        alert(`메모를 저장하지 못했습니다: ${e.message}`);
        save.disabled = cancel.disabled = false;
      }
    });
    area.focus();
  };

  view(false);
}

// 기록 줄 앞에 붙는 아이콘 (고정된 그림이라 innerHTML 로 넣어도 안전)
const ICON = '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5" '
  + 'stroke-linecap="round" aria-hidden="true"><path d="M6 3.5h8M4.5 6.5h11"/><rect x="3.5" y="9.5" width="13" height="7" rx="2"/></svg>';
const opened = new Set();   // 펼쳐 둔 기록. 목록을 다시 그려도 펼친 상태를 유지한다

// 브라우저가 바로 그릴 수 있는 사진 파일인지 (미리보기에 씀)
const PHOTO_EXT = new Set(['jpg', 'jpeg', 'png', 'bmp', 'webp']);
const isPhoto = name => PHOTO_EXT.has(name.split('.').pop().toLowerCase());

// ── 상세검색 ──
const OPTIONS = __OPTIONS__;   // 체크박스로 보여 줄 분류 이름 (extract_keywords.py 의 사전)
const FACETS = ['types', 'skills'];   // 체크박스 줄: 활동 유형, 핵심 역량
let records = [];              // 서버에서 받은 전체 기록 (진행 날짜순)
const picked = { types: new Set(), skills: new Set() };   // 체크해 둔 분류

const valuesOf = (it, key) => (Array.isArray(it[key]) ? it[key] : []);
const searching = () => !!($('from').value || $('to').value || picked.types.size || picked.skills.size);

$('from').addEventListener('change', renderList);
$('to').addEventListener('change', renderList);
$('reset').addEventListener('click', () => {
  $('from').value = '';
  $('to').value = '';
  FACETS.forEach(key => picked[key].clear());
  renderFilters();
  renderList();
});

// 체크박스 줄을 그린다. 사전에 있는 분류에, 기록에만 남아 있는 분류를 더하고 옆에 해당 기록 수를 붙인다
function renderFilters() {
  for (const key of FACETS) {
    const box = $('f-' + key);
    box.replaceChildren();
    const count = new Map();
    for (const it of records) for (const v of valuesOf(it, key)) count.set(v, (count.get(v) || 0) + 1);
    const names = [...new Set([...(OPTIONS[key] || []), ...count.keys()])];
    for (const v of [...picked[key]]) if (!names.includes(v)) picked[key].delete(v);   // 없어진 분류의 체크는 푼다
    if (!names.length) { add(box, 'i', '분류가 붙은 기록이 아직 없습니다'); continue; }
    for (const name of names) {
      const label = add(box, 'label');
      const check = add(label, 'input');
      check.type = 'checkbox';
      check.checked = picked[key].has(name);
      check.addEventListener('change', () => {
        if (check.checked) picked[key].add(name); else picked[key].delete(name);
        renderList();
      });
      add(label, 'span', name);
      add(label, 'i', `(${count.get(name) || 0})`);
    }
  }
}

// 검색 조건에 맞는 기록인지. 같은 줄의 체크는 하나라도 맞으면 되고, 줄끼리는 모두 맞아야 한다
function matches(it) {
  const from = $('from').value, to = $('to').value;
  if (from || to) {
    // 진행 기간이 검색 기간과 하루라도 겹치면 맞는 것으로 본다. 날짜를 못 찾은 기록은 뺀다
    if (!it.start) return false;
    if (from && (it.end || it.start) < from) return false;
    if (to && it.start > to) return false;
  }
  return FACETS.every(key => !picked[key].size || valuesOf(it, key).some(v => picked[key].has(v)));
}

async function refresh() {
  records = await (await fetch('/api/items')).json();
  renderFilters();
  renderList();
}

function renderList() {
  const items = records.filter(matches);
  $('reset').disabled = !searching();
  $('save-image').disabled = !items.length;
  $('count').textContent = searching()
    ? `(전체 ${records.length}건 중 ${items.length}건 · 프로그램 진행 날짜순)`
    : `(${records.length}건 · 프로그램 진행 날짜순)`;
  list.replaceChildren();
  list.classList.toggle('timeline', items.length > 0);   // 보여 줄 기록이 있을 때만 세로선을 그린다
  if (!records.length) { add(list, 'p', '아직 기록이 없습니다.').className = 'empty'; return; }
  if (!items.length) { add(list, 'p', '검색 조건에 맞는 기록이 없습니다.').className = 'empty'; return; }
  for (const it of items) {
    const rec = add(list, 'div');
    rec.className = 'rec';
    add(rec, 'span').className = 'dot';   // 세로선 위의 동그라미. 펼치면 커진다
    const row = add(rec, 'div');
    row.className = 'row';

    // 한 줄: 프로그램 이름 - 날짜. 누르면 아래에 등록한 파일이 펼쳐진다
    const toggle = add(row, 'button');
    toggle.type = 'button';
    toggle.className = 'toggle';
    const ico = add(toggle, 'span');
    ico.className = 'ico';
    ico.innerHTML = ICON;
    const label = add(toggle, 'span');
    label.className = 'label';
    add(label, 'span', it.title);
    const period = it.end && it.end !== it.start ? ` ~ ${it.end}` : '';
    add(label, 'span', ` - ${(it.start || '날짜 없음') + period}`).className = 'when';

    const del = add(row, 'button', '삭제');
    del.type = 'button';
    del.className = 'plain del';
    del.setAttribute('aria-label', `${it.title} 기록 삭제`);
    del.addEventListener('click', () => remove(it));

    // 펼친 내용: 등록한 파일 목록(파일마다 '읽기'), 그 아래에 활동 유형 · 핵심 역량 · 분야 · 내용
    // (fold · clip 은 내용 상자를 부드럽게 펼치고 접기 위한 틀)
    const fold = add(rec, 'div');
    fold.className = 'fold';
    const clip = add(fold, 'div');
    clip.className = 'clip';
    const kids = add(clip, 'div');
    kids.className = 'kids';
    const files = add(kids, 'ul');
    files.setAttribute('aria-label', '등록한 파일');
    const readable = new Set(it.readable || []);
    filesOf(it).forEach(name => {
      const li = add(files, 'li');
      add(li, 'span', name);
      if (readable.has(name)) {
        // 새 탭에서 연다: PDF·이미지는 원본, DOCX·글 파일은 추출한 글자
        const read = add(li, 'a', '읽기');
        read.className = 'plain';
        read.href = '/files/' + encodeURIComponent(name);
        read.target = '_blank';
        read.rel = 'noopener';
        read.setAttribute('aria-label', `${name} 읽기 (새 탭)`);
      } else {
        add(li, 'i', '원본 없음');   // 터미널로 넣은 기록처럼 uploads 폴더에 파일이 없는 경우
      }
    });
    // 사진 미리보기: uploads 폴더에 있는 이미지 파일을 작게 보여 준다 (누르면 새 탭에서 크게)
    const photos = filesOf(it).filter(name => readable.has(name) && isPhoto(name));
    if (photos.length) {
      const thumbs = add(kids, 'div');
      thumbs.className = 'thumbs';
      for (const name of photos) {
        const link = add(thumbs, 'a');
        link.href = '/files/' + encodeURIComponent(name);
        link.target = '_blank';
        link.rel = 'noopener';
        const img = add(link, 'img');
        img.loading = 'lazy';   // 펼쳐서 화면에 보일 때 불러온다
        img.alt = name;
        img.src = link.href;
      }
    }
    // 메모: 적어 둔 메모를 보여 주고, 그 자리에서 고치거나 새로 쓸 수 있다
    memoBox(kids, it);
    const old = '예전 기록이라 비어 있습니다 (다시 등록하면 채워집니다)';
    tagRow(kids, '활동 유형', it.types, it.types ? '없음' : old);
    tagRow(kids, '핵심 역량', it.skills, it.skills ? '단서 부족' : old);
    tagRow(kids, '분야', it.keywords, '없음');
    if (it.program) add(kids, 'p', it.program).className = 'meta';

    // open 클래스만 바꾸면 CSS 가 내용 상자를 부드럽게 펼치고 동그라미를 키운다
    const show = on => {
      rec.classList.toggle('open', on);
      toggle.setAttribute('aria-expanded', String(on));
    };
    show(opened.has(it.file));
    toggle.addEventListener('click', () => {
      const on = !rec.classList.contains('open');
      if (on) opened.add(it.file); else opened.delete(it.file);
      show(on);
    });
  }
}

// ── 타임라인을 PNG 그림으로 저장 ──
// 화면을 찍는 것이 아니라, 지금 목록에 보이는 기록(검색 조건 적용)을 캔버스에 다시 그려서 내려받는다.
// 펼쳐 둔 기록은 그림에서도 분야·파일·내용까지 넣고 동그라미를 크게 그린다. 배경은 항상 흰색
$('save-image').addEventListener('click', saveImage);

// 글을 칸 너비에 맞춰 여러 줄로 나눈다. 한글은 띄어쓰기 없이도 줄이 바뀌어야 하므로 글자 단위로 자른다
function wrapLines(ctx, text, maxWidth) {
  const lines = [];
  let line = '';
  for (const ch of String(text)) {
    if (line && ctx.measureText(line + ch).width > maxWidth) {
      lines.push(line);
      line = ch.trim();   // 줄 첫머리의 빈칸은 버린다
    } else {
      line += ch;
    }
  }
  lines.push(line);
  return lines;
}

// 모서리가 둥근 상자 모양의 길을 만든다
function roundBox(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function disc(ctx, x, y, r) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
}

function todayText() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function saveImage() {
  const items = records.filter(matches);
  if (!items.length) return;

  const W = 760, PAD = 32, HEAD = 92;   // 그림 너비, 바깥 여백, 머리글 높이
  const LX = 44;                        // 세로선의 가로 위치
  const BX = 78, BW = W - BX - PAD;     // 상자의 왼쪽 위치와 너비
  const TW = BW - 32, GAP = 14;         // 상자 안 글 너비, 상자 사이 간격
  const INK = '#1d1d1f', SUB = '#6b6b73', ACCENT = '#2f6fed';
  const FONT = '"Pretendard", "Malgun Gothic", system-ui, sans-serif';
  const font = (px, bold) => `${bold ? '600 ' : ''}${px}px ${FONT}`;
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');

  // 1) 기록마다 넣을 글줄을 정하고, 줄바꿈해서 상자 높이를 잰다
  const cards = items.map(it => {
    const isOpen = opened.has(it.file);
    const period = it.end && it.end !== it.start ? ` ~ ${it.end}` : '';
    const parts = [
      { text: it.title, px: 17, bold: true, color: INK, lh: 25 },
      { text: (it.start || '날짜 없음') + period, px: 14, color: SUB, lh: 22 },
    ];
    const extra = (name, values) => {
      if (!Array.isArray(values) || !values.length) return;
      parts.push({ text: `${name}  ${values.join(' · ')}`, px: 14, color: INK, lh: 22, gap: parts.length === 2 ? 8 : 0 });
    };
    extra('활동 유형', it.types);
    extra('핵심 역량', it.skills);
    if (isOpen) {
      extra('분야', it.keywords);
      extra('파일', filesOf(it));
      if (it.memo) extra('메모', [it.memo]);
      if (it.program) parts.push({ text: it.program, px: 13, color: SUB, lh: 20, gap: 8 });
    }
    let h = 28;   // 상자 위아래 여백
    for (const p of parts) {
      ctx.font = font(p.px, p.bold);
      p.lines = wrapLines(ctx, p.text, TW);
      h += (p.gap || 0) + p.lines.length * p.lh;
    }
    return { parts, h, isOpen };
  });

  // 2) 전체 높이에 맞춰 캔버스를 만든다. 보통은 2배로 선명하게, 아주 길면 1배
  const H = HEAD + cards.reduce((sum, c) => sum + c.h + GAP, 0) + 30 + PAD;
  const scale = H * 2 > 30000 ? 1 : 2;
  canvas.width = W * scale;
  canvas.height = H * scale;
  ctx.scale(scale, scale);
  ctx.textBaseline = 'top';
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, W, H);

  // 3) 머리글
  ctx.fillStyle = INK;
  ctx.font = font(22, true);
  ctx.fillText('활동 타임라인', PAD, PAD);
  ctx.fillStyle = SUB;
  ctx.font = font(13);
  ctx.fillText(`${todayText()} 기준 · ${items.length}건${searching() ? ' (검색 조건에 맞는 기록만)' : ''}`, PAD, PAD + 36);

  // 4) 세로선: 첫 동그라미에서 마지막 상자 아래의 끝점까지
  const yEnd = H - PAD - 5;
  ctx.strokeStyle = '#c4c4cc';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(LX, HEAD + 26);
  ctx.lineTo(LX, yEnd);
  ctx.stroke();
  ctx.fillStyle = '#9a9aa2';
  disc(ctx, LX, yEnd, 5);
  ctx.fill();

  // 5) 기록마다 동그라미와 상자, 그 안의 글
  let y = HEAD;
  for (const c of cards) {
    roundBox(ctx, BX + 0.5, y + 0.5, BW - 1, c.h - 1, 12);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
    ctx.strokeStyle = c.isOpen ? ACCENT : '#d5d5dc';
    ctx.lineWidth = 1;
    ctx.stroke();

    const r = c.isOpen ? 10 : 7;   // 펼쳐 둔 기록은 동그라미를 크게, 바깥에 테를 두른다
    ctx.fillStyle = '#ffffff';
    disc(ctx, LX, y + 26, r + 3);
    ctx.fill();
    if (c.isOpen) {
      ctx.strokeStyle = ACCENT;
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    ctx.fillStyle = ACCENT;
    disc(ctx, LX, y + 26, r);
    ctx.fill();

    let ty = y + 14;
    for (const p of c.parts) {
      ty += p.gap || 0;
      ctx.font = font(p.px, p.bold);
      ctx.fillStyle = p.color;
      for (const line of p.lines) {
        ctx.fillText(line, BX + 16, ty + (p.lh - p.px) / 2);
        ty += p.lh;
      }
    }
    y += c.h + GAP;
  }

  // 6) PNG 로 내려받기
  canvas.toBlob(blob => {
    if (!blob) { alert('이미지를 만들지 못했습니다. 기록이 너무 많으면 상세검색으로 줄여서 다시 해 보세요.'); return; }
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `활동-타임라인-${todayText()}.png`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }, 'image/png');
}

renderPending();
refresh();
</script>
</body>
</html>
""".replace("__MAX_MB__", str(MAX_MB)).replace("__MEMO_MAX__", str(MEMO_MAX)).replace(
    # 스크립트 안에 그대로 넣으므로 '<' 는 풀어 써서 분류 이름이 태그로 읽히지 않게 한다
    "__OPTIONS__", json.dumps(FILTER_OPTIONS, ensure_ascii=False).replace("<", "\\u003c"))


if __name__ == "__main__":
    for stale in UPLOADS.glob(".tmp-*"):  # 지난번에 분석 도중 꺼져서 남은 임시 파일 정리
        discard(stale)
    app.run(host="127.0.0.1", port=5000)
