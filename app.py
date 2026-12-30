#!/usr/bin/env python3
"""드래그 앤 드롭 웹 화면 — 파일을 올리면 extract_keywords.py 로 분석해서 저장

실행:
    python app.py        →  브라우저에서 http://127.0.0.1:5000

- 올린 파일은 uploads/ 폴더에 저장
- 분석 결과는 activities.json 에 저장 (터미널 버전과 같은 기록을 같이 씀)
- 기록은 프로그램 진행 날짜순 타임라인(세로선 + 동그라미)으로 '프로그램 이름 - 날짜' 상자를 보여 주고,
  누르면 등록한 파일이 든 상자가 펼쳐지면서 동그라미가 커짐
- 펼치면 활동 유형 · 직업기초능력 · 내용도 나오고, 파일마다 '읽기' 로 새 탭에서 열어 보거나
  '저장' 으로 올린 원본을 내려받을 수 있음
- 줄 오른쪽의 '삭제' 로 기록과 올린 파일을 함께 지움
- 삭제 옆 '☆ 관심' 으로 관심 활동을 표시하고(activities.json 의 fav), 홈 타임라인의 '관심만 보기' 로 관심 활동만 봄
- 관심 활동은 신청 시작 · 신청 마감 · 프로그램 시작 일주일 전 · 하루 전 · 12시간 전에 알림 (서버가 1분마다 확인,
  맥은 알림 센터 + 열린 화면, 다른 운영체제는 열린 화면 + 브라우저 알림). 보낸 알림은 alerts.json 에 남음
- 활동 타임라인 카드의 [목록 | 달력] 으로 달력 보기: 활동의 진행 기간 · 신청 시작 · 신청 마감을 달마다 보고,
  일정을 직접 추가 · 수정 · 삭제 (schedules.json). '관심만 보기' 는 목록 · 달력에 함께 적용
- 상세검색: 기간(언제부터 ~ 언제까지), 활동 유형, 직업기초능력을 골라 맞는 기록만 볼 수 있음
- 이미지는 글자를 읽지 않고(OCR 안 함) 파일만 저장한다. 이미지만 올리면 제목은 파일 이름이 되고,
  문서와 함께 묶으면 문서에서 뽑은 기록에 딸려 저장됨. 기록을 펼치면 사진이 미리보기로 나옴
- 화면 맨 아래로 마우스를 가져가면 강원대학교 주소 · 연락처 · 관련 사이트 링크가 담긴 푸터가 올라옴
- '타임라인 이미지로 저장' 으로 지금 보이는 타임라인을 PNG 그림 파일로 내려받을 수 있음
- 파일을 올리면 '올릴 파일' 목록에 모이고, '등록' 을 눌러야 분석·저장한다
- 등록할 때 메모를 함께 적을 수 있다. 메모는 분석에 쓰지 않고 기록의 memo 에 그대로 남는다
- 등록한 뒤에도 기록을 펼쳐 '메모 수정'(없으면 '메모 쓰기')으로 메모를 고치거나 지울 수 있다
- 여러 파일을 한 번에 올리면 고른 방식대로 기록: '같은 활동끼리 묶기'(기본, 문서마다 뽑은 프로그램 이름의
  임베딩 유사도 · 진행 기간으로 같은 활동끼리만 기록 1건으로 묶고 다른 활동은 따로. QWEN_CLASSIFY=on 이면 Qwen 판단도 더함) · '전부 한 묶음' · '파일마다 따로'
- 등록한 뒤에도 기록을 펼쳐 '＋ 파일 추가'(또는 펼친 상자에 끌어다 놓기)로 그 기록에 파일을 더 넣을 수 있다.
  문서를 더 넣으면 전체 파일로 다시 분류하고, 제목 · 이미 찾은 날짜 · 메모 · 관심은 그대로 둔다
- 기록을 펼치면 문서에 적힌 '목적' 을 보여 주고(규칙으로 찾음), 'AI 요약' 을 누른 기록만 Qwen 으로 요약한다
- 기록을 펼쳐 '분류 직접 고르기' 로 활동 유형 · 직업기초능력을 고칠 수 있다. 고친 기록에는
  checked 와 AI 가 처음 고른 분류(ai_classes)가 남고, 다시 등록하거나 --reclassify 해도 바뀌지 않는다
- 등록할 때 문서에서 신청(모집·접수) 기간도 찾아 apply_start · apply_end 로 남긴다. 화면은 아직 오지 않은
  신청 시작 · 신청 마감 · 프로그램 시작 날짜를 '다가오는 일정' 카드, 종 모양 버튼, 타임라인 딱지,
  등록 직후의 안내 줄로 알려 준다

묶음 기록은 activities.json 에 이렇게 남는다 (file 은 기록을 구분하는 이름, files 는 실제 파일 목록):
    {"file": "공고문.pdf + 포스터.jpg", "files": ["공고문.pdf", "포스터.jpg"], "title": ..., ...}
"""
from __future__ import annotations

import json
import queue
import os
import re
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import date, datetime, time, timedelta
from time import monotonic
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

import extract_keywords as ek

UPLOADS = ek.DATA_DIR / "uploads"
ALLOWED = {".pdf", ".docx", ".pptx"} | ek.HWP_EXT | ek.IMAGE_EXT | ek.TEXT_EXT
MAX_MB = 50
MEMO_MAX = 2000  # 기록에 남기는 메모의 최대 글자 수
# 상세검색에 체크박스로 보여 줄 분류 이름들 (extract_keywords.py 의 사전 순서 그대로).
# 사전이 없는 예전 버전이면 비워 두고, 화면이 기록에 나온 값만으로 체크박스를 만든다
FILTER_OPTIONS = {
    "types": list(getattr(ek, "ACTIVITY_TYPES", {})) + ([ek.OTHER_TYPE] if hasattr(ek, "OTHER_TYPE") else []),
    "ncs": list(getattr(ek, "NCS_SKILLS", {})),
    "ncsAreas": getattr(ek, "NCS_AREAS", {}),   # 직업기초능력 영역 → 하위능력 (상세검색 · 막대 카드에서 영역별로 묶을 때 씀)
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
    warm_soon()   # 화면을 열면 등록하기 전에 모델을 미리 올려 둔다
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
        data = [public(it) for it in ek.load()]
    # 프로그램 진행 날짜(start)가 빠른 순, 날짜를 못 찾은 기록은 맨 뒤
    data.sort(key=lambda it: (it["start"] is None, it["start"] or "", it["title"]))
    for it in data:
        # 화면의 '읽기' 버튼용: uploads/ 에 실제로 있는 파일만 알려 준다 (activities.json 에는 저장하지 않는 값)
        it["readable"] = [f for f in record_files(it) if safe_name(f) == f and (UPLOADS / f).is_file()]
    return jsonify(data)


@app.get("/files/<name>")
def read_file(name: str):
    """'읽기' 버튼: uploads/ 에 저장된 파일을 브라우저에서 보여 준다.

    주소 뒤에 ?download=1 을 붙이면('저장' 버튼) 보여 주는 대신 올린 원본 그대로 내려받게 한다.
    """
    ext = Path(name).suffix.lower()
    if safe_name(name) != name or ext not in ALLOWED or not (UPLOADS / name).is_file():
        return Response("파일을 찾을 수 없습니다", status=404, mimetype="text/plain")
    if request.args.get("download"):
        # 저장: 형식에 상관없이 원본 파일을 같은 이름으로 내려받는다 (DOCX 도 글자가 아니라 DOCX 그대로)
        resp = send_from_directory(UPLOADS, name, as_attachment=True, download_name=name)
    elif ext in (".docx", ".pptx") or ext in ek.HWP_EXT or ext in ek.TEXT_EXT:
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


def public(it: dict) -> dict:
    """화면에 보낼 기록. 문항 검색용 임베딩 벡터(숫자 수백 개)처럼 화면이 쓰지 않는 값은 뺀다"""
    # 핵심 역량(skills)은 더 이상 쓰지 않으므로, 예전 기록에 남아 있어도 화면에는 보내지 않는다
    return {k: v for k, v in it.items() if k not in ("vector", "vector_of", "skills")}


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


TITLE_MAX = 100   # 기록 이름 최대 글자 수


@app.post("/api/title")
def set_title():
    """이미 등록한 기록의 이름(제목)을 바꾼다. 바꾼 이름은 AI 분류가 끝나거나 다시 등록해도 그대로 남는다."""
    data = request.get_json(silent=True)
    name = data.get("file") if isinstance(data, dict) else None
    title = data.get("title") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name or not isinstance(title, str):
        return jsonify(error="이름을 바꿀 기록을 알 수 없습니다"), 400
    title = " ".join(title.split())[:TITLE_MAX]
    if not title:
        return jsonify(error="이름을 비워 둘 수 없습니다"), 400
    with db_lock:
        records = ek.load()
        target = next((it for it in records if it["file"] == name), None)
        if target is None:
            return jsonify(error="이미 지워진 기록입니다"), 404
        target["title"] = title
        target["renamed"] = True
        ek.save(records)
    return jsonify(ok=True, title=title)


@app.post("/api/fav")
def set_fav():
    """기록에 '관심' 표시를 하거나 뗀다. 관심 기록만 타임라인에 볼 수 있다."""
    data = request.get_json(silent=True)
    name = data.get("file") if isinstance(data, dict) else None
    on = data.get("fav") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name or not isinstance(on, bool):
        return jsonify(error="관심 표시할 기록을 알 수 없습니다"), 400
    with db_lock:
        records = ek.load()
        target = next((it for it in records if it["file"] == name), None)
        if target is None:
            return jsonify(error="이미 지워진 기록입니다"), 404
        if on:
            target["fav"] = True
        else:
            target.pop("fav", None)
        ek.save(records)
    return jsonify(ok=True, fav=on)


@app.post("/api/classify")
def set_classes():
    """기록의 분류(활동 유형 · 직업기초능력)를 사람이 직접 고른 것으로 바꾼다.

    고친 기록에는 checked=True 를 남긴다. 나중에 '사람이 확인한 분류' 를 예시로 쓸 수 있게 하려는 것.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("file"), str):
        return jsonify(error="고칠 기록을 알 수 없습니다"), 400
    chosen = {}
    for key in ("types", "ncs"):
        values = data.get(key)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            return jsonify(error="분류 목록이 올바르지 않습니다"), 400
        allowed = FILTER_OPTIONS[key]
        bad = [v for v in values if v not in allowed]
        if allowed and bad:
            return jsonify(error=f"없는 분류입니다: {', '.join(bad)}"), 400
        chosen[key] = list(dict.fromkeys(values))   # 중복은 빼고 고른 순서대로
    if not chosen["types"] and hasattr(ek, "OTHER_TYPE"):
        chosen["types"] = [ek.OTHER_TYPE]   # 활동 유형은 하나는 있어야 한다
    with db_lock:
        records = ek.load()
        target = next((it for it in records if it["file"] == data["file"]), None)
        if target is None:
            return jsonify(error="이미 지워진 기록입니다"), 404
        if not target.get("checked"):
            # 처음 고칠 때 AI 가 골랐던 분류를 남겨 둔다 (AI 가 얼마나 맞혔는지 나중에 비교할 수 있게)
            target["ai_classes"] = {k: target.get(k) or [] for k in ("types", "ncs")}
        target.update(chosen)
        target.pop("skills", None)
        target["checked"] = True
        ek.save(records)
    return jsonify(ok=True, item=public(target))


# ───────── 달력에 직접 적는 일정 (schedules.json) ─────────
SCHEDULES = ek.DATA_DIR / "schedules.json"
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME = re.compile(r"^\d{2}:\d{2}$")


def load_schedules() -> list[dict]:
    try:
        data = json.loads(SCHEDULES.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_schedules(items: list[dict]) -> None:
    tmp = SCHEDULES.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SCHEDULES)   # 쓰다가 꺼져도 원래 파일이 깨지지 않게


@app.get("/api/schedules")
def schedules():
    with db_lock:
        return jsonify(load_schedules())


@app.post("/api/schedules")
def save_schedule():
    """일정 하나를 새로 넣거나(id 없음) 고친다(id 있음). 제목 · 날짜는 꼭 있어야 한다."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="일정을 읽지 못했습니다"), 400
    text = lambda key, n: (data.get(key) if isinstance(data.get(key), str) else "").strip()[:n]
    item = {"title": text("title", 100), "date": text("date", 10), "end": text("end", 10),
            "time": text("time", 5), "memo": text("memo", MEMO_MAX)}
    if not item["title"]:
        return jsonify(error="일정 제목을 적어 주세요"), 400
    if not DAY.match(item["date"]):
        return jsonify(error="날짜를 골라 주세요"), 400
    if item["end"] and (not DAY.match(item["end"]) or item["end"] < item["date"]):
        return jsonify(error="끝 날짜는 시작 날짜와 같거나 그 뒤여야 합니다"), 400
    if item["time"] and not TIME.match(item["time"]):
        return jsonify(error="시간 모양이 맞지 않습니다"), 400
    if item["end"] == item["date"]:
        item["end"] = ""
    item = {k: v for k, v in item.items() if v}
    with db_lock:
        items = load_schedules()
        sid = data.get("id")
        if isinstance(sid, str) and sid:
            old = next((x for x in items if x.get("id") == sid), None)
            if old is None:
                return jsonify(error="이미 지워진 일정입니다"), 404
            old.clear()
            old.update(id=sid, **item)
            item = old
        else:
            item = {"id": uuid.uuid4().hex[:10], **item}
            items.append(item)
        save_schedules(items)
    return jsonify(ok=True, item=item)


@app.post("/api/schedules/delete")
def delete_schedule():
    data = request.get_json(silent=True)
    sid = data.get("id") if isinstance(data, dict) else None
    with db_lock:
        items = load_schedules()
        kept = [x for x in items if x.get("id") != sid]
        if len(kept) == len(items):
            return jsonify(error="이미 지워진 일정입니다"), 404
        save_schedules(kept)
    return jsonify(ok=True)


ASK_MAX = 500   # AI 분류기에 넣을 수 있는 프롬프트(문항) 최대 글자 수
ask_lock = threading.Lock()   # AI 분류는 한 번에 하나씩 (모델을 두 번 불러오지 않게)


@app.post("/api/ask")
def ask():
    """AI 분류기: 프롬프트(자기소개서 문항 등)와 연관성 높은 기록을 판단 루프로 찾는다 (extract_keywords --ask 와 같은 방법).

    모델을 처음 불러오는 동안 다른 요청이 멈추지 않도록, 계산은 잠금 밖에서 하고
    새로 만든 벡터만 잠금 안에서 저장한다 (그 사이 메모가 바뀐 기록은 건드리지 않는다).
    """
    data = request.get_json(silent=True)
    question = data.get("question") if isinstance(data, dict) else None
    if not isinstance(question, str) or not question.strip():
        return jsonify(error="프롬프트를 적어 주세요"), 400
    question = question.strip()[:ASK_MAX]
    with db_lock:
        records = ek.load()
    if not records:
        return jsonify(error="저장된 기록이 없습니다. 먼저 파일을 등록해 주세요"), 400
    with ask_lock:
        # RAG(의미 + 키워드 검색) → Qwen 이 문항이 묻는 분류와 후보 활동별 적합도를 판단 (Qwen 이 없으면 검색만)
        result = ek.rag_judge(question, records) if hasattr(ek, "rag_judge") else ek.judge(question, records)
    if result["changed"]:
        fresh = {it["file"]: it for it in records if it.get("vector")}
        with db_lock:
            latest = ek.load()
            for it in latest:
                new = fresh.get(it["file"])
                if new and new.get("vector_of") == ek.index_key(it):
                    it["vector"], it["vector_of"] = new["vector"], new["vector_of"]
            ek.save(latest)
    found = []
    for r in result["results"]:
        it = records[r["index"]]
        found.append({"file": it["file"], "title": it.get("title") or it["file"], "start": it.get("start"),
                      "end": it.get("end"), "types": it.get("types") or [],
                      "ncs": it.get("ncs") or [],
                      "score": r["score"], "below": r["below"], "meaning": r["meaning"],
                      "keyword": r["keyword"], "why": r["why"],
                      "rag": r.get("rag"), "fit": r.get("fit"), "reason": r.get("reason"), "shows": r.get("shows") or []})
    return jsonify(question=result["question"], steps=result["steps"], enough=result["enough"],
                   results=found, relevant=ek.RELEVANT, needs=result.get("needs"), llm=result.get("llm"))


def read_upload(f, name: str) -> tuple[Path | None, str]:
    """올라온 파일 하나를 uploads/ 에 임시 이름으로 받아 글자를 (그림 속 글자는 빼고) 빠르게 추출한다.

    이미지는 글자를 읽지 않고(OCR 을 돌리지 않고) 파일만 받는다. 이때 추출한 글자는 빈 문자열.
    성공하면 (임시 경로, 추출한 글자), 실패하면 (None, 오류 메시지).
    임시 이름으로 받는 이유: 기록까지 성공했을 때만 제자리에 두어, 실패한 파일이 기존 파일을 덮지 않게.
    """
    if not name:
        return None, "파일 이름을 알 수 없습니다"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        return None, f"지원하지 않는 형식입니다: {ext or name} (PDF, DOCX, PPTX, HWP, HWPX, TXT, 이미지만 가능)"
    fd, tmp_path = tempfile.mkstemp(dir=UPLOADS, prefix=".tmp-", suffix=ext)
    os.close(fd)
    tmp = Path(tmp_path)
    text, error = "", None
    try:
        f.save(tmp)
        if ext not in ek.IMAGE_EXT:  # 이미지는 읽지 않고 저장만 한다
            # 글자 층만 빠르게 읽는다. 스캔 PDF · 그림만 있는 PPTX 처럼 그림 속 글자를 읽어야 하는 것은
            # 빈 글자로 두고, 뒤에서 분류할 때(classify_job) 읽는다
            text = ek.extract_text(tmp, ocr=False)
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
    if hasattr(ek, "OTHER_TYPE"):  # 활동 유형·직업기초능력을 쓰는 버전이면 그 칸도 채워 둔다
        item.update(types=[ek.OTHER_TYPE], ncs=[])
    item["program"] = ""
    return item


# ── 신청(모집·접수) 기간 찾기 ──
# 날짜 모양은 extract_keywords.py 의 것과 같다. 그 파일을 통째로 바꿔도 되도록 여기에 따로 둔다
DATE_FULL = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?")
# '2026. 12. 9.(수) ~ 12. 21.(월)' 의 뒤쪽 날짜. 요일과 시각(09:00, 18시)이 끼어 있어도 된다
DATE_RANGE_TAIL = re.compile(
    r"\.?[^\S\n]*(?:\([월화수목금토일](?:요일)?\))?[^\S\n]*(?:\d{1,2}\s*(?::\s*\d{2}|시(?:\s*\d{1,2}\s*분)?))?"
    r"(?:\s*[~∼]|[^\S\n]*[\-–])\s*(?:(\d{1,2})\s*[.\-/월]\s*)?(\d{1,2})(?!\s*[:시\d])\s*일?")
# 신청 기간을 알리는 이름표: 신청기간 · 모집 일정 · 접수 마감 · 지원서 접수 ...
APPLY_LABEL = re.compile(
    r"(모집|접수|신청서?|지원서?|원서)\s*(접수\s*)?(기간|일정|일시|일자|마감|기한)"
    r"|(지원서|신청서|원서|서류)\s*접수")
DEADLINE_WORD = re.compile(r"까지|마감|기한")


def dates_by_line(text: str) -> dict[int, list[str]]:
    """줄 번호 → 그 줄에서 찾은 날짜들('YYYY-MM-DD'). '~' 로 이어진 범위면 뒤쪽 날짜도 넣는다"""
    found: dict[int, list[str]] = {}
    for m in DATE_FULL.finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        days = found.setdefault(text.count("\n", 0, m.start()), [])
        days.append(f"{y:04d}-{mo:02d}-{d:02d}")
        tail = DATE_RANGE_TAIL.match(text, m.end())
        if tail:
            mo2 = int(tail.group(1)) if tail.group(1) else mo
            d2 = int(tail.group(2))
            y2 = y + 1 if mo2 < mo else y  # '12. 22 ~ 1. 4' 처럼 해가 넘어가는 경우
            if 1 <= mo2 <= 12 and 1 <= d2 <= 31 and (y2, mo2, d2) >= (y, mo, d):
                days.append(f"{y2:04d}-{mo2:02d}-{d2:02d}")
    return found


def find_apply(text: str) -> tuple[str | None, str | None]:
    """신청(모집·접수) 기간을 찾는다: (시작, 마감). 마감 날짜만 적힌 문서면 (None, 마감), 못 찾으면 (None, None).

    '신청기간 : 2026. 12. 1.(화) ~ 12. 14.(월)' 처럼 이름표와 날짜가 한 줄에 있으면 그 날짜를 쓰고,
    포스터처럼 '모집 일정' 만 따로 한 줄이면 바로 아래 세 줄 안에서 처음 나오는 날짜를 쓴다.
    """
    lines = text.split("\n")
    dated = dates_by_line(text)
    found: list[str] = []
    only_deadline = True  # 날짜가 하나뿐이고 '까지 · 마감' 이라고 적혀 있으면 마감 날짜로 본다
    for i, line in enumerate(lines):
        if not APPLY_LABEL.search(line):
            continue
        at = i if i in dated else None
        if at is None and len(line.strip()) <= 20:
            at = next((j for j in range(i + 1, min(i + 4, len(lines))) if j in dated), None)
        if at is None:
            continue
        found += dated[at]
        if len(dated[at]) > 1 or not DEADLINE_WORD.search(line + lines[at]):
            only_deadline = False
    if not found:
        return None, None
    first, last = min(found), max(found)
    return (None, last) if first == last and only_deadline else (first, last)


def text_layer(path: Path) -> str:
    """원본 파일의 글자를 가볍게 읽는다 (예전 기록의 신청 기간을 채울 때 씀).

    글자가 들어 있는 PDF · DOCX · PPTX · 한글(HWP·HWPX) · 글 파일만 읽는다. 스캔 PDF 와 이미지는 OCR 이 오래 걸려서 읽지 않는다.
    """
    ext = path.suffix.lower()
    if ext in ek.IMAGE_EXT:
        return ""
    if ext == ".pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    if ext == ".pptx":
        return ek.extract_pptx(path, ocr=False)
    if ext in ek.HWP_EXT:
        return ek.extract_text(path, ocr=False)
    return ek.extract_text(path)


def backfill_ncs() -> None:
    """직업기초능력 분류를 넣기 전에 등록한 기록을 한 번 채운다 (서버를 켤 때 실행).

    uploads/ 에 남은 원본 글자 + 제목 · 내용 · 메모로 분류한다. 저장된 의미 벡터가 있으면 그대로 쓴다.
    단서가 없어 빈 목록이 나와도 넣어 두어, 다음에 켤 때 다시 하지 않게 한다.
    """
    if not hasattr(ek, "classify_ncs"):
        return
    with db_lock:
        records = ek.load()
        changed = False
        for it in records:
            if "ncs" in it:
                continue
            texts = [it.get("title") or "", it.get("program") or "", it.get("memo") or ""]
            for name in record_files(it):
                path = UPLOADS / name
                if safe_name(name) != name or not path.is_file():
                    continue
                try:
                    texts.append(text_layer(path))
                except Exception:
                    pass  # 읽지 못한 파일은 건너뛴다
            fresh = it.get("vector") and it.get("vector_of") == ek.index_key(it)
            vector = it["vector"] if fresh else (ek.embed([ek.index_text(it)], "passage") or [None])[0]
            it["ncs"], scores = ek.classify_ncs("\n".join(t for t in texts if t), it.get("title") or "", vector)
            if isinstance(it.get("scores"), dict):
                it["scores"]["ncs"] = scores
            changed = True
        if changed:
            ek.save(records)


def backfill_apply() -> None:
    """신청 기간을 찾기 전에 등록한 기록을 한 번 채운다 (서버를 켤 때 실행).

    uploads/ 에 남아 있는 원본을 다시 읽어 apply_start · apply_end 를 넣는다. 못 찾은 기록에도 빈 값(None)을
    넣어 두어, 다음에 켤 때 같은 파일을 또 읽지 않게 한다.
    """
    with db_lock:
        records = ek.load()
        changed = False
        for it in records:
            if "apply_start" in it or "apply_end" in it:
                continue
            texts = []
            for name in record_files(it):
                path = UPLOADS / name
                if safe_name(name) != name or not path.is_file():
                    continue
                try:
                    texts.append(text_layer(path))
                except Exception:
                    pass  # 읽지 못한 파일은 건너뛴다
            it["apply_start"], it["apply_end"] = find_apply("\n".join(texts))
            changed = True
        if changed:
            ek.save(records)


def backfill_purpose() -> None:
    """목적을 찾기 전에 등록한 기록을 한 번 채운다 (서버를 켤 때 실행). 못 찾아도 빈 값을 넣어 다시 읽지 않게 한다"""
    with db_lock:
        records = ek.load()
        todo = [it for it in records if "purpose" not in it]
        for it in todo:
            it["purpose"] = ek.find_purpose("\n".join(record_texts(it)))
        if todo:
            ek.save(records)


def record_texts(it: dict, ocr: bool = False) -> list[str]:
    """기록에 딸린 문서들의 글자 (이미지 · 읽지 못한 파일은 뺀다). ocr 이면 스캔 PDF 의 그림 속 글자도 읽는다"""
    texts = []
    for name in record_files(it):
        path = UPLOADS / name
        if safe_name(name) != name or not path.is_file() or path.suffix.lower() in ek.IMAGE_EXT:
            continue
        try:
            text = text_layer(path)
            texts.append(text if text.strip() or not ocr else ek.extract_text(path))
        except Exception:
            pass
    return [t for t in texts if t.strip()]


summarizing: set[str] = set()   # 지금 요약하고 있는 기록들 (같은 기록을 두 번 돌리지 않게)


@app.post("/api/summarize")
def summarize():
    """'AI 요약' 버튼: 이 기록 하나만 Qwen 으로 요약해 activity 에 남긴다. 등록할 때는 돌리지 않는다"""
    data = request.get_json(silent=True)
    key = data.get("file") if isinstance(data, dict) else None
    if not isinstance(key, str) or not key:
        return jsonify(error="요약할 기록을 알 수 없습니다"), 400
    with db_lock:
        target = next((it for it in ek.load() if it["file"] == key), None)
        if target is None:
            return jsonify(error="이미 지워진 기록입니다"), 404
        if target.get("pending"):
            return jsonify(error="AI가 분류하는 중입니다. 끝난 뒤에 눌러 주세요"), 409
        if key in summarizing:
            return jsonify(error="이미 요약하고 있습니다. 잠시만 기다려 주세요"), 409
        summarizing.add(key)
    try:
        text = "\n".join(record_texts(target, ocr=True)) or target.get("program") or ""
        if not text.strip():
            return jsonify(error="요약할 글이 없습니다 (사진만 있는 기록은 요약할 수 없습니다)"), 422
        summary = ek.qwen_summary(text, target.get("title") or "")
        if not summary:
            return jsonify(error="AI를 쓸 수 없습니다. Ollama 가 켜져 있는지 확인해 주세요"), 503
        with db_lock:   # 요약하는 사이에 바뀐 내용(메모 등)을 덮지 않게 다시 읽어 이 칸만 고친다
            records = ek.load()
            target = next((it for it in records if it["file"] == key), None)
            if target is None or target.get("pending"):
                return jsonify(error="요약하는 사이에 기록이 바뀌었습니다. 다시 눌러 주세요"), 409
            target["activity"] = summary
            ek.save(records)
    finally:
        summarizing.discard(key)
    return jsonify(ok=True, activity=summary)


def plan_groups(ready: list[tuple[str, Path, str]], mode: str) -> list[list[tuple[str, Path, str]]]:
    """올라온 파일들을 기록 단위로 나눈다. mode: one(전부 한 기록) · auto(같은 활동끼리만 묶음)

    auto 에서 글자가 있는 문서는 extract_keywords.group_documents 로 묶고, 글자가 없는 이미지는
    문서 묶음이 하나뿐이면 거기에 붙이고(포스터 · 사진 첨부), 여럿이면 어디 붙일지 알 수 없어 따로 기록한다.
    """
    if mode != "auto" or len(ready) < 2:
        return [ready]
    texts = [r for r in ready if r[2].strip()]
    images = [r for r in ready if not r[2].strip()]
    groups = [[texts[i] for i in g] for g in ek.group_documents([(n, t) for n, _, t in texts])] if texts else []
    if len(groups) == 1:
        groups[0] += images
    elif not groups:
        groups = [images]   # 이미지만 올렸으면 한 기록
    else:
        groups += [[r] for r in images]
    return groups


def build_record(group: list[tuple[str, Path, str]]) -> dict:
    """파일 묶음 하나 → 기록 1건 (아직 저장하지 않음)"""
    names = [n for n, _, _ in group]
    text = "\n".join(t for _, _, t in group)
    if not text.strip() and any(Path(n).suffix.lower() in ek.IMAGE_EXT for n in names):
        # 이미지만 올린 경우(이미지는 글자를 읽지 않음): 분석할 글이 없으니 파일 이름을 제목으로 해서 저장한다
        item = photo_record(Path(names[0]).stem)
    else:
        item = analyze_joined(text)
    # 신청(모집·접수) 기간. 화면이 '신청 마감 D-3' 처럼 다가오는 날짜를 알려 주는 데 쓴다
    item["apply_start"], item["apply_end"] = find_apply(text)
    item["purpose"] = ek.find_purpose(text)   # 화면에 보여 줄 활동 목적 (program 은 검색 · 분류에만 쓴다)
    if len(names) == 1:
        return {"file": names[0], **item}
    # 묶음: file 은 기록을 구분하는 이름(터미널 버전도 이걸로 봄), files 는 실제 파일 목록(올린 순서)
    return {"file": " + ".join(sorted(names)), "files": names, **item}


# ───────── 등록: 바로 저장하고, AI 분류는 뒤에서 ─────────
# 올리면 파일을 저장하고 '분류 중' 기록(제목 · 날짜만 규칙으로 찾은 것)을 바로 만들어 돌려준다.
# Qwen 이 읽고 분류하는 오래 걸리는 일은 일꾼 스레드가 하나씩 처리하고, 끝나면 그 기록을 바꿔 끼운다.
# 기록의 pending 칸 = 작업 번호 (화면은 이 칸이 있으면 'AI 분류 중' 으로 보이고, 없어질 때까지 다시 불러온다)
jobs: "queue.Queue[dict]" = queue.Queue()
worker_lock = threading.Lock()
worker_started = False
WARM_EVERY = 300           # 초. 화면을 열 때 모델을 미리 올려 두되, 이 간격보다 자주 하지는 않는다
last_warm = -WARM_EVERY


def warm_soon() -> None:
    """모델을 미리 메모리에 올려 둔다 (뒤에서). 처음 올릴 때 모델을 불러오느라 기다리지 않게"""
    global last_warm
    if monotonic() - last_warm < WARM_EVERY:
        return
    last_warm = monotonic()
    threading.Thread(target=ek.keep_warm, daemon=True).start()


def start_worker() -> None:
    global worker_started
    with worker_lock:
        if not worker_started:
            worker_started = True
            threading.Thread(target=job_loop, daemon=True).start()


def job_loop() -> None:
    while True:
        job = jobs.get()
        try:
            classify_job(job)
        except Exception as e:   # 일꾼이 멈추면 다음 작업도 못 하므로, 무슨 일이 있어도 다음으로 넘어간다
            print(f"뒤에서 분류하다 실패했습니다: {e}", file=sys.stderr)
            settle_failed(job["id"], str(e) or type(e).__name__)
        finally:
            ek.keep_warm()   # Ollama 는 요청마다 머무는 시간을 기본값(5분)으로 되돌리므로 다시 늘려 둔다


def quick_record(names: list[str], text: str) -> dict:
    """AI 없이 금방 만드는 임시 기록: 제목 · 진행 날짜 · 신청 기간만 규칙으로 찾는다 (분류는 비워 둠)"""
    item = {"title": Path(names[0]).stem, "start": None, "end": None, "keywords": [], "program": ""}
    if text.strip():
        try:
            item["title"] = ek.find_title(text) or item["title"]
            item["start"], item["end"] = ek.find_dates(text)
        except Exception:
            pass
    item["apply_start"], item["apply_end"] = find_apply(text)
    item.update(types=[], ncs=[])
    if len(names) > 1:
        return {"file": " + ".join(sorted(names)), "files": names, **item}
    return {"file": names[0], **item}


KEEP_FIELDS = ("types", "ncs", "checked", "ai_classes")   # 사람이 직접 고른 분류


def carry_over(item: dict, olds: list[dict | None], memo: str = "") -> None:
    """다시 등록하거나 분류가 끝나 기록을 바꿔 끼울 때, 사람이 남긴 것(메모 · 관심 · 바꾼 이름 · 직접 고른 분류)은 이어 받는다"""
    olds = [o for o in olds if o]
    if memo:
        item["memo"] = memo
    else:
        old_memo = next((o["memo"] for o in olds if o.get("memo")), None)
        if old_memo:
            item["memo"] = old_memo  # 메모 없이 다시 등록해도 전에 적어 둔 메모는 남긴다
    if any(o.get("fav") for o in olds):
        item["fav"] = True
    renamed = next((o for o in olds if o.get("renamed") and o.get("title")), None)
    if renamed:
        item["title"], item["renamed"] = renamed["title"], True   # 사람이 바꾼 이름은 AI 가 정한 이름보다 앞선다
    checked = next((o for o in olds if o.get("checked")), None)
    if checked:
        item.update({k: checked[k] for k in KEEP_FIELDS if k in checked})


def keep_basics(item: dict, old: dict) -> None:
    """등록해 둔 기록에 파일을 더 넣었을 때: 제목과 이미 찾은 날짜는 그대로 두고, 비어 있던 날짜만 새로 채운다"""
    item["title"] = old.get("title") or item["title"]
    for pair in (("start", "end"), ("apply_start", "apply_end")):
        if any(old.get(k) for k in pair):
            item.update({k: old.get(k) for k in pair})


def classify_job(job: dict) -> None:
    """작업 하나: (필요하면 그림 속 글자를 읽고) 같은 활동끼리 묶은 뒤, 묶음마다 분석해 임시 기록을 바꿔 끼운다
    (기본은 단어 사전 + 임베딩. QWEN_CLASSIFY=on 이면 Qwen 도 쓴다)"""
    ready: list[tuple[str, Path, str]] = []
    problems: dict[str, str] = {}
    for name in job["names"]:
        path = UPLOADS / name
        text = job["texts"].get(name) or ""
        if not text.strip() and Path(name).suffix.lower() not in ek.IMAGE_EXT and path.is_file():
            try:
                with analyze_lock:
                    text = ek.extract_text(path)   # 스캔 PDF · 그림만 있는 PPTX: 이제 그림 속 글자를 읽는다
            except Exception as e:
                problems[name] = str(e) or type(e).__name__
        ready.append((name, path, text))
    results: list[tuple[list[str], dict | None, str | None]] = []   # (파일들, 새 기록, 실패 이유)
    for group in plan_groups(ready, job["mode"]):
        names = [n for n, _, _ in group]
        try:
            results.append((names, build_record(group), None))
        except Exception as e:
            reason = next((problems[n] for n in names if n in problems), None) or str(e) or type(e).__name__
            results.append((names, None, reason))
    with db_lock:
        records = ek.load()
        holders = {it["file"]: it for it in records if it.get("pending") == job["id"]}
        if not holders:
            return   # 분류하는 사이에 임시 기록을 모두 지웠다: 다시 넣지 않는다
        by_key = {it["file"]: it for it in records if it.get("pending") != job["id"]}
        for names, item, reason in results:
            olds = [holders.get(" + ".join(sorted(names)) if len(names) > 1 else names[0]),
                    *(holders.get(n) for n in names)]
            if not any(olds):
                continue   # 이 묶음의 임시 기록은 분류하는 사이에 지웠다
            if item is None:
                # 분석 실패: 임시 기록을 그대로 두되 '분류 중' 표시를 거두고 이유를 남긴다
                for old in {id(o): o for o in olds if o}.values():
                    old.pop("pending", None)
                    old["types"] = old.get("types") or [ek.OTHER_TYPE]
                    old["ai_error"] = reason
                    by_key[old["file"]] = old
                continue
            carry_over(item, [*olds, by_key.get(item["file"])])
            if job["mode"] == "add" and olds[0]:
                keep_basics(item, olds[0])
            by_key[item["file"]] = item
        ek.save(list(by_key.values()))


def settle_failed(job_id: str, reason: str) -> None:
    """작업이 통째로 실패했을 때: 그 작업의 임시 기록들에서 '분류 중' 표시를 거둔다"""
    with db_lock:
        records = ek.load()
        for it in records:
            if it.get("pending") == job_id:
                it.pop("pending", None)
                it["types"] = it.get("types") or [ek.OTHER_TYPE]
                it["ai_error"] = reason
        ek.save(records)


def resume_jobs() -> None:
    """지난번에 분류를 마치기 전에 꺼졌으면, 남은 '분류 중' 기록을 다시 분류한다 (서버를 켤 때)"""
    with db_lock:
        pending = [it for it in ek.load() if it.get("pending")]
    by_job: dict[str, list[dict]] = {}
    for it in pending:
        by_job.setdefault(str(it["pending"]), []).append(it)
    for job_id, holders in by_job.items():
        names = [n for it in holders for n in record_files(it)]
        mode = holders[0].get("pending_mode") or ("auto" if len(holders) > 1 else "one")
        jobs.put({"id": job_id, "names": names, "texts": {}, "mode": mode})
    if by_job:
        start_worker()


@app.post("/api/upload")
def upload():
    """올라온 파일들을 저장하고 '분류 중' 기록을 바로 돌려준다. AI 분류는 뒤에서 한다 (classify_job).

    form 의 group: one(기본) = 전부 이어 붙여 기록 1건, auto = 내용을 보고 같은 활동끼리만 묶어 묶음마다 기록 1건.
    auto 는 어떻게 묶일지 분류가 끝나야 알 수 있으므로, 그때까지는 파일마다 임시 기록을 하나씩 보여 준다.
    """
    uploaded = [f for f in request.files.getlist("file") if f.filename]
    if not uploaded:
        return jsonify(error="파일이 없습니다"), 400
    # 등록할 때 함께 적은 메모 (분석에는 쓰지 않고 기록에 그대로 남긴다)
    memo = clean_memo(request.form.get("memo") or "")
    mode = request.form.get("group") or "one"

    UPLOADS.mkdir(exist_ok=True)
    ready: list[tuple[str, Path, str]] = []  # (파일 이름, 임시 경로, 추출한 글자)
    skipped: list[dict] = []                 # 읽지 못해 빠진 파일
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
    if not ready:
        return jsonify(error=skipped[0]["error"] if len(skipped) == 1 else "읽을 수 있는 파일이 없습니다",
                       skipped=skipped), 422

    mode = "auto" if mode == "auto" and len(ready) > 1 else "one"
    job_id = uuid.uuid4().hex[:12]
    shells = ([quick_record([n], t) for n, _, t in ready] if mode == "auto"
              else [quick_record([n for n, _, _ in ready], "\n".join(t for _, _, t in ready))])
    try:
        with db_lock:
            for name, tmp, _ in ready:
                os.replace(tmp, UPLOADS / name)
            records = {it["file"]: it for it in ek.load()}
            for shell in shells:
                carry_over(shell, [records.get(shell["file"])], memo)
                shell["pending"], shell["pending_mode"] = job_id, mode
                records[shell["file"]] = shell  # 같은 파일(같은 묶음)을 다시 올리면 기록을 새로 덮어씀
            ek.save(list(records.values()))
    except Exception as e:
        for _, tmp, _ in ready:
            discard(tmp)
        return jsonify(error=str(e) or type(e).__name__, skipped=skipped), 500
    jobs.put({"id": job_id, "names": [n for n, _, _ in ready], "texts": {n: t for n, _, t in ready},
              "mode": mode})
    start_worker()
    saved = [public(s) for s in shells]
    return jsonify(item=saved[0], items=saved, skipped=skipped, failed=[], pending=True)


def free_name(name: str, taken: set[str]) -> str:
    """다른 기록이 쓰는 파일 이름이면 '이름 (2).pdf' 처럼 바꾼다 (그 기록의 원본을 덮어쓰지 않게). taken 은 casefold 한 이름들"""
    path, n, out = Path(name), 2, name
    while out.casefold() in taken:
        out = f"{path.stem} ({n}){path.suffix}"
        n += 1
    return out


@app.post("/api/add-files")
def add_files():
    """이미 등록한 기록(form 의 to)에 파일을 더 넣는다. 이 기록에 있는 이름의 파일을 또 올리면 새 파일로 바꾼다.

    문서를 넣으면 기록의 모든 파일을 이어 붙여 뒤에서 다시 분류한다. 이미지만 넣으면 분석할 글이 없으니 파일만 붙인다.
    """
    key = request.form.get("to")
    uploaded = [f for f in request.files.getlist("file") if f.filename]
    if not key:
        return jsonify(error="파일을 추가할 기록을 알 수 없습니다"), 400
    if not uploaded:
        return jsonify(error="파일이 없습니다"), 400
    UPLOADS.mkdir(exist_ok=True)
    ready: list[tuple[str, Path, str]] = []
    skipped: list[dict] = []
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
    if not ready:
        return jsonify(error=skipped[0]["error"] if len(skipped) == 1 else "읽을 수 있는 파일이 없습니다",
                       skipped=skipped), 422

    is_image = lambda n: Path(n).suffix.lower() in ek.IMAGE_EXT
    job = None
    try:
        with db_lock:
            records = ek.load()
            target = next((it for it in records if it["file"] == key), None)
            if target is None:
                return jsonify(error="이미 지워진 기록입니다"), 404
            if target.get("pending"):
                return jsonify(error="AI가 분류하는 중입니다. 끝난 뒤에 추가해 주세요"), 409
            old_files = record_files(target)
            others = {f.casefold() for it in records if it is not target for f in record_files(it)}
            names, texts = list(old_files), {}
            for name, tmp, text in ready:
                if name not in old_files:
                    name = free_name(name, others | {n.casefold() for n in names})
                    names.append(name)
                os.replace(tmp, UPLOADS / name)
                texts[name] = text
            target["file"] = " + ".join(sorted(names)) if len(names) > 1 else names[0]
            if len(names) > 1:
                target["files"] = names
            if not all(is_image(n) for n in texts):
                for n in old_files:   # 원본이 없는 기록(터미널로 등록)은 남아 있는 내용이라도 분류에 쓴다
                    if n not in texts and not (UPLOADS / n).is_file():
                        texts[n] = target.get("program") or ""
                # 사진만 있던 기록은 제목이 파일 이름뿐이므로, 제목 · 날짜도 문서에서 새로 찾는다 (one)
                mode = "one" if all(is_image(n) for n in old_files) else "add"
                job = {"id": uuid.uuid4().hex[:12], "names": names, "texts": texts, "mode": mode}
                target["pending"], target["pending_mode"] = job["id"], mode
                target.pop("ai_error", None)
            ek.save(records)
    except Exception as e:
        return jsonify(error=str(e) or type(e).__name__, skipped=skipped), 500
    finally:
        for _, tmp, _ in ready:
            discard(tmp)   # 옮기지 못하고 남은 임시 파일만 지워진다
    if target["file"] != key:
        move_alerts(key, target["file"])
    if job:
        jobs.put(job)
        start_worker()
    return jsonify(item=public(target), skipped=skipped, pending=bool(job))


# ───────── 관심 프로그램 알림 (일주일 전 · 하루 전 · 12시간 전) ─────────
ALERTS = ek.DATA_DIR / "alerts.json"   # 보낸 알림 기록 (같은 알림을 두 번 보내지 않게)
ALERT_BEFORE = [("일주일 전", timedelta(days=7)), ("하루 전", timedelta(days=1)), ("12시간 전", timedelta(hours=12))]
# 문서에는 시각이 없으므로 시작은 그날 오전 9시, 마감은 그날 밤 23:59 로 본다
ALERT_EVENTS = [("apply_start", "신청 시작", time(9, 0)), ("apply_end", "신청 마감", time(23, 59)),
                ("start", "프로그램 시작", time(9, 0))]
ALERT_EVERY = 60          # 초. 이 간격으로 보낼 알림이 있는지 확인한다
ALERT_KEEP = 200          # alerts.json 에 남길 최근 알림 수
alert_lock = threading.Lock()


def load_alerts() -> dict:
    try:
        data = json.loads(ALERTS.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("sent"), list) and isinstance(data.get("log"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"sent": [], "log": []}


def save_alerts(data: dict) -> None:
    data["sent"] = data["sent"][-ALERT_KEEP * 3:]
    data["log"] = data["log"][-ALERT_KEEP:]
    tmp = ALERTS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ALERTS)


def move_alerts(old: str, new: str) -> None:
    """파일을 더 넣어 기록의 구분 이름이 바뀌면 보낸 알림 기록도 옮긴다 (같은 알림이 다시 오지 않게)"""
    with alert_lock:
        data = load_alerts()
        sent = [new + k[len(old):] if k.startswith(old + "|") else k for k in data["sent"]]
        moved = [a for a in data["log"] if a.get("file") == old]
        if sent == data["sent"] and not moved:
            return
        data["sent"] = sent
        for a in moved:
            a["file"] = new
        save_alerts(data)


def left_text(delta: timedelta) -> str:
    """남은 시간을 글로: '7일', '1일 3시간', '11시간', '40분'"""
    minutes = max(0, int(delta.total_seconds() // 60))
    days, hours = minutes // 1440, minutes % 1440 // 60
    if days:
        return f"{days}일" + (f" {hours}시간" if hours and days < 2 else "")
    return f"{hours}시간" if hours else f"{minutes}분"


def due_alerts(records: list[dict], sent: set[str], now: datetime) -> list[tuple[list[str], dict]]:
    """지금 보내야 할 알림들 → [(이번에 '보냄' 으로 적을 키들, 알림)].

    관심 기록의 날짜마다, 알림 시각(일주일 전 · 하루 전 · 12시간 전)이 지났고 아직 보내지 않은 것 가운데
    가장 늦은 하나만 보낸다. 서버가 꺼져 있었거나 관심 표시를 늦게 해서 여러 개가 한꺼번에 밀렸을 때
    '일주일 전' 알림을 하루 남기고 보내지 않게, 앞선 것들은 보낸 것으로만 적어 둔다.
    """
    out = []
    for it in records:
        if not it.get("fav"):
            continue
        for key, kind, at in ALERT_EVENTS:
            day = it.get(key)
            if not isinstance(day, str) or not DAY.match(day):
                continue
            try:
                when = datetime.combine(date.fromisoformat(day), at)
            except ValueError:
                continue
            if when <= now:
                continue
            keys = [f"{it['file']}|{key}|{day}|{label}" for label, _ in ALERT_BEFORE]
            passed = [i for i, (_, before) in enumerate(ALERT_BEFORE) if when - before <= now]
            if not passed or keys[passed[-1]] in sent:
                continue
            # 제목은 실제 남은 시간으로 쓴다 (늦게 보내더라도 '일주일 전' 이라고 틀리게 말하지 않게)
            alert = {"id": uuid.uuid4().hex[:10], "at": now.isoformat(timespec="seconds"), "file": it["file"],
                     "title": f"[관심] {kind}까지 {left_text(when - now)}",
                     "body": f"{it.get('title') or it['file']} — {kind} {day} {at.strftime('%H:%M')}"}
            out.append(([keys[i] for i in passed], alert))
    return out


def notify_desktop(title: str, body: str) -> None:
    """맥이면 알림 센터에 띄운다 (다른 운영체제는 웹 화면이 브라우저 알림으로 띄운다)"""
    if sys.platform != "darwin":
        return
    quote = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    try:
        subprocess.run(["osascript", "-e", f"display notification {quote(body)} with title {quote(title)} "
                        f"subtitle \"활동 기록\" sound name \"Glass\""], timeout=10, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def check_alerts(now: datetime | None = None) -> list[dict]:
    """보낼 알림이 있으면 보내고 alerts.json 에 남긴다. 보낸 알림들을 돌려준다"""
    now = now or datetime.now()
    with db_lock:
        records = ek.load()
    with alert_lock:
        data = load_alerts()
        found = due_alerts(records, set(data["sent"]), now)
        for keys, alert in found:
            data["sent"] += keys
            data["log"].append(alert)
        if found:
            save_alerts(data)
    for _, alert in found:
        notify_desktop(alert["title"], alert["body"])
    return [alert for _, alert in found]


def alert_loop() -> None:
    while True:
        try:
            check_alerts()
        except Exception as e:
            print(f"알림을 확인하지 못했습니다: {e}", file=sys.stderr)
        threading.Event().wait(ALERT_EVERY)


@app.get("/api/alerts")
def alerts():
    """최근에 보낸 관심 알림들 (화면이 아직 못 본 것을 띄운다)"""
    with alert_lock:
        log = load_alerts()["log"]
    return jsonify(alerts=log[-30:], native=sys.platform == "darwin")


@app.errorhandler(413)
def too_large(_e):
    return jsonify(error=f"파일이 너무 큽니다 (한 번에 최대 {MAX_MB}MB)"), 413


PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>활동 기록 대시보드</title>
<!-- 글꼴: 서울남산체 ExtraBold (서울서체 2018). static/fonts 에 있는 파일을 쓴다 (못 읽으면 맑은 고딕으로 보인다) -->
<link rel="preload" href="/static/fonts/SeoulNamsanEB.otf" as="font" type="font/otf" crossorigin>
<style>
  /* 색과 모양은 파란 왼쪽 메뉴 · 흰 카드 · 연한 회색 바탕의 대시보드를 따른다 */
  :root {
    color-scheme: light;
    --primary: #4e73df; --primary-dark: #2e59d9;
    --ink: #3f414c; --text: #50525f; --muted: #686a78;   /* 글씨: 제목 · 본문 · 보조 (예전보다 한 단계 진하게) */
    --line: #e3e6f0; --line-strong: #d1d3e2; --edge: #9aa0b8; --frame: #4a5170; --title-bg: #b0e0e6; --title-edge: #004a85; --navy: #1f2f6b; --soft: #eaecf4; --page: #f8f9fc; --tint: #4e73df12;
    --ok: #13855c; --bad: #c8372a;
    --shadow: 0 .15rem 1.75rem 0 rgba(58, 59, 69, .15);
    /* 그래프 색: 값이 한 가지면 파랑 하나, 도넛은 색을 잘 구별하지 못해도 헷갈리지 않는 세 가지 + 회색 */
    --series-1: #257de0; --series-2: #f47230; --series-3: #00b894; --series-none: #b7b9cc; --series-track: #cce3fd;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }   /* 화면 읽기 프로그램에만 */
  html { scroll-behavior: smooth; font-size: 110%; }
  body { margin: 0; display: flex; min-height: 100vh; background: #fff; color: var(--text);
         font-family: "Site", "Apple SD Gothic Neo", "Malgun Gothic", -apple-system, "Segoe UI", sans-serif;
         font-size: 1rem; line-height: 1.5; font-weight: 800; }
  /* 사이트 전체 글꼴: 서울남산체 ExtraBold 하나로 통일. 굵기 범위를 100~900 으로 적어 두어서
     어느 굵기를 쓰든 이 파일 그대로 그린다 (브라우저가 굵기를 흉내 내 더 두껍게 그리지 않게).
     글꼴을 바꾸려면 아래 src 만 다른 파일로 바꾸면 된다 */
  @font-face { font-family: "Site"; src: url("/static/fonts/SeoulNamsanEB.otf") format("opentype");
               font-weight: 100 900; font-display: swap; }
  button, input, textarea, select { font: inherit; }
  #view-home { zoom: 1.1; }   /* 대시보드는 글씨를 조금 더 크게 (화면 전체를 같은 비율로 키운다) */
  :focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
  input[type=checkbox] { accent-color: var(--primary); }
  /* 선으로 그린 아이콘. 크기는 글자 크기를 따른다 */
  .i { flex: none; width: 1em; height: 1em; fill: none; stroke: currentColor; stroke-width: 2;
       stroke-linecap: round; stroke-linejoin: round; }

  /* ── 왼쪽 메뉴 ──
     처음에는 화면 왼쪽 밖에 숨어 있다가(margin-left 를 자기 너비만큼 음수로), 위쪽 줄의 메뉴 버튼을 누르면
     미끄러져 들어오고 본문이 그만큼 옆으로 밀린다. 숨어 있는 동안에는 탭 키가 가지 않게 visibility 도 끈다 */
  /* 메뉴: 위쪽 줄의 메뉴 버튼을 누르면 위쪽 줄 바로 아래에서 아래로 펼쳐진다 (본문 위에 떠 있고, 본문을 밀지 않는다) */
  #side { position: fixed; z-index: 30; top: 4.375rem; left: 1rem; width: 15rem;
          max-height: calc(100vh - 5.5rem); overflow-y: auto; color: var(--ink); visibility: hidden;
          background: #fff; border: 1px solid var(--line); border-top: 3px solid var(--primary);
          border-radius: 0 0 .6rem .6rem; box-shadow: 0 .8rem 2rem rgba(58, 59, 69, .16);
          clip-path: inset(0 0 100% 0); transform: translateY(-.75rem);
          transition: clip-path .4s cubic-bezier(.22, .61, .36, 1), transform .4s cubic-bezier(.22, .61, .36, 1),
                      visibility 0s .4s; }
  body.menu #side { visibility: visible; clip-path: inset(0 0 0 0); transform: none;
                    transition: clip-path .4s cubic-bezier(.22, .61, .36, 1), transform .4s cubic-bezier(.22, .61, .36, 1),
                                visibility 0s; }
  #side :focus-visible { outline-color: var(--primary); outline-offset: -2px; }
  .side-in { position: sticky; top: 0; padding: 0 .5rem 1rem; }
  .brand { display: flex; align-items: center; justify-content: center; gap: .6rem; height: 4.375rem; padding: 0 1rem;
           color: var(--primary); text-decoration: none; font-size: 1.3rem; font-weight: 800; letter-spacing: .05rem; }
  .brand .i { font-size: 2rem; transform: rotate(-12deg); }
  #side hr { margin: 0 1rem 1rem; border: 0; border-top: 1px solid var(--line); }
  #side hr.tight { margin-bottom: 0; }
  .side-head { padding: 0 1rem; margin-bottom: .15rem; font-size: .82rem; font-weight: 800; color: var(--muted); }
  .nav-link { display: flex; align-items: center; gap: .6rem; width: 100%; padding: .75rem 1rem; cursor: pointer;
              color: var(--text); font-size: 1rem; text-align: left; text-decoration: none;
              background: none; border: 0; border-radius: .4rem; }
  .nav-link .i { font-size: 1.2rem; color: #9aa6d6; }
  .nav-link:hover:not(:disabled), .nav-link.on { color: var(--primary); background: var(--tint); }
  .nav-link:hover:not(:disabled) .i, .nav-link.on .i { color: var(--primary); }
  .nav-link.on { font-weight: 700; }
  /* 상세 AI 검색: 누르면 아래로 하위 메뉴(AI 기반 검색 · 키워드 기반 검색)가 펼쳐진다 */
  .nav-parent { font: inherit; text-align: left; background: none; border: 0; }
  .nav-parent .caret { margin-left: auto; transition: transform .2s ease; }
  .nav-parent[aria-expanded="true"] .caret { transform: rotate(180deg); }
  .nav-sub .nav-link { padding: .55rem 1rem .55rem 2.8rem; font-size: .92em; }
  .nav-sub .nav-link::before { content: ''; width: .35rem; height: .35rem; margin-right: .2rem; border-radius: 50%;
                               background: currentColor; opacity: .6; }
  .nav-link:disabled { opacity: .5; cursor: default; }
  .side-foot { display: flex; justify-content: center; }
  #side-toggle { display: grid; place-items: center; width: 2.5rem; height: 2.5rem; cursor: pointer;
                 color: var(--primary); background: var(--tint); border: 0; border-radius: 50%; }
  #side-toggle:hover { background: #4e73df26; }
  @media (max-width: 575px) { #side { left: .5rem; right: .5rem; width: auto; } }

  /* ── 위쪽 줄과 본문 틀 ── */
  #main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  /* 위쪽 줄(메뉴 버튼 · 검색창 · 알림 · 날짜)은 화면을 아래로 내려도 맨 위에 붙어 있다 */
  .topbar { position: sticky; top: 0; z-index: 10; display: flex; align-items: center; gap: 1rem; height: 4.375rem;
            padding: 0 1.5rem; margin-bottom: 1.5rem; background: #fff; box-shadow: var(--shadow); }
  /* 왼쪽 위의 메뉴 버튼: 누르면 왼쪽 메뉴가 나오고, 다시 누르면 들어간다 */
  #menu-btn { flex: none; display: grid; place-items: center; width: 2.5rem; height: 2.5rem; cursor: pointer;
              font-size: 1.25rem; color: var(--primary); background: none; border: 0; border-radius: 50%;
              transition: background-color .15s ease; }
  #menu-btn:hover, body.menu #menu-btn { background: var(--soft); }
  /* 왼쪽 위 강원대학교 로고 (누르면 홈 화면) */
  .knu-logo { flex: none; display: flex; align-items: center; }
  .knu-logo img { display: block; height: 2.3rem; width: auto; }
  .q { display: flex; flex: 1; max-width: 26rem; }
  .q input { flex: 1; min-width: 0; height: 2.4rem; padding: .375rem .75rem; font-size: .85rem; color: var(--text);
             background: var(--page); border: 0; border-radius: .35rem 0 0 .35rem; }
  .q input::placeholder { color: var(--muted); }
  .q input:focus { outline: none; box-shadow: 0 0 0 .2rem rgba(78, 115, 223, .25); }
  .q button { display: grid; place-items: center; width: 2.4rem; height: 2.4rem; cursor: pointer; color: #fff;
              background: var(--primary); border: 0; border-radius: 0 .35rem .35rem 0; }
  .q button:hover { background: var(--primary-dark); }
  .top-right { font-size: .85rem; white-space: nowrap; }
  /* 종 모양 알림 버튼: 7일 안으로 다가온 일정 수를 빨간 딱지로 보여 준다. 누르면 '다가오는 일정' 카드로 간다 */
  #bell { position: relative; flex: none; display: grid; place-items: center; width: 2.5rem; height: 2.5rem;
          margin-left: auto; cursor: pointer; font-size: 1.2rem; color: var(--muted); background: none; border: 0;
          border-radius: 50%; transition: background-color .15s ease; }
  #bell:hover { color: var(--text); background: var(--soft); }
  #bell-count { position: absolute; top: .1rem; right: 0; min-width: 1.15rem; padding: 0 .25rem; font-size: .65rem;
                font-weight: 800; line-height: 1.15rem; text-align: center; color: #fff; background: var(--bad);
                border-radius: 99px; }
  .page { flex: 1; padding: 0 1.5rem; }
  .head-acts { display: flex; flex-wrap: wrap; gap: .5rem; }
  .head-acts [hidden] { display: none; }
  .page-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .75rem;
               margin-bottom: 1.5rem; }
  h1 { margin: 0; font-size: 1.75rem; font-weight: 400; line-height: 1.2; color: var(--ink); }
  .foot { position: fixed; left: 0; right: 0; bottom: 0; z-index: 40; display: grid; justify-items: center; gap: .55rem;
          padding: 1.4rem 1rem 1.5rem; text-align: center; font-size: .9rem; color: var(--text); background: #fff;
          border-top: 3px solid var(--primary); box-shadow: 0 -.4rem 1.5rem rgba(58, 59, 69, .12); transform: translateY(100%); visibility: hidden;
          transition: transform .45s cubic-bezier(.22, .61, .36, 1), visibility 0s .45s; }
  .foot.show, .foot:focus-within { transform: none; visibility: visible; transition-delay: 0s; }
  .foot p { margin: 0; }
  .foot-name { font-size: 1.05rem; }
  .foot-links { display: flex; flex-wrap: wrap; justify-content: center; gap: .4rem 1.4rem; margin: .2rem 0; font-size: 1.05rem; }
  .foot-links a { color: var(--primary); text-decoration: none; border-bottom: 1px dotted var(--primary); }
  .foot-links a:hover, .foot-links a:focus-visible { border-bottom-style: solid; }
  /* 마우스가 없는 화면(휴대폰 · 태블릿): 숨기지 않고 페이지 맨 아래에 둔다 */
  @media (hover: none) { .foot { position: static; transform: none; visibility: visible; margin-top: 1.5rem; } }
  @media (prefers-reduced-motion: reduce) { .foot { transition: none; } }

  .btn { display: inline-flex; align-items: center; gap: .4rem; padding: .375rem .75rem; cursor: pointer;
         font-size: .875rem; color: #fff; white-space: nowrap; background: var(--primary);
         border: 1px solid var(--primary); border-radius: .35rem; box-shadow: 0 .125rem .25rem 0 rgba(58, 59, 69, .2); }
  .btn:hover:not(:disabled) { background: var(--primary-dark); border-color: var(--primary-dark); }
  .btn .i { color: rgba(255, 255, 255, .6); }
  .plain { display: inline-block; padding: .2rem .6rem; cursor: pointer; font-size: .8rem; line-height: 1.5;
           color: var(--text); white-space: nowrap; text-decoration: none; background: #fff;
           border: 1px solid var(--line-strong); border-radius: .35rem; }
  .plain:hover:not(:disabled), a.plain:focus-visible { color: var(--primary); border-color: var(--primary); }
  .btn:disabled, .plain:disabled { opacity: .5; cursor: default; }

  /* 카드를 놓는 12칸 격자 */
  .grid { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 1.5rem; margin-bottom: 1.5rem; }
  .c3 { grid-column: span 3; }
  .c4 { grid-column: span 4; }
  .c6 { grid-column: span 6; }
  .c8 { grid-column: span 8; }
  .c12 { grid-column: span 12; }
  .stack { display: flex; flex-direction: column; gap: 1.5rem; min-width: 0; }
  .stack > .card { flex: 1; }
  @media (max-width: 1199px) {
    .c3 { grid-column: span 6; }
    .c4, .c8 { grid-column: span 12; }
  }
  @media (max-width: 991px) { .c6 { grid-column: span 12; } }
  /* 홈 둘째 줄(활동 유형 · 최근 AI 검색): 좁으면 한 줄에 하나 (.c6 규칙을 따른다) */
  /* 최근 AI 검색: 마지막으로 물어본 질문과 AI가 고른 활동 */
  .la-q { margin: 0 0 .35rem; font-size: 1.02rem; font-weight: 800; color: var(--ink); word-break: keep-all; }
  .la-when { margin: 0 0 .8rem; font-size: .8rem; color: var(--muted); }
  .la-demo { display: inline-block; margin-left: .35rem; padding: 0 .45rem; font-size: .72rem; color: #8a5a00;
             background: #fff4d6; border-radius: 99px; }
  .la-list { margin: .6rem 0 .9rem; padding: 0; list-style: none; }
  .la-list li { display: grid; grid-template-columns: 3.2rem 1fr; gap: .1rem .6rem; padding: .55rem 0;
                border-top: 1px solid var(--line); }
  .la-list b { grid-row: span 2; align-self: center; font-size: 1.05rem; color: var(--primary); }
  .la-list .t { font-weight: 800; word-break: keep-all; }
  .la-list .r { font-size: .82rem; color: var(--text); word-break: keep-all; }
  .la-empty { margin: 0 0 1rem; color: var(--text); word-break: keep-all; }
  #card-last-ask.coached { outline: 3px solid #4e73df80; outline-offset: 3px; }
  @media (max-width: 575px) {
    .c3 { grid-column: span 12; }
    .page, .topbar { padding-left: 1rem; padding-right: 1rem; }
    .top-right { display: none; }
    .knu-logo img { height: 1.6rem; }
  }

  /* ── 카드 ── */
  .card { display: flex; flex-direction: column; min-width: 0; background: #fff; border: 1px solid var(--line);
          border-radius: .35rem; box-shadow: var(--shadow);
          scroll-margin-top: 5.4rem; }   /* 메뉴로 건너올 때 붙어 있는 위쪽 줄에 가리지 않게 */
  .card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem .75rem;
               padding: .75rem 1.25rem; background: var(--page); border-bottom: 1px solid var(--line);
               border-radius: calc(.35rem - 1px) calc(.35rem - 1px) 0 0; }
  .card-head h2 { margin: 0; font-size: 1rem; font-weight: 700; color: var(--primary); }
  .card-head h2 span { font-size: .8rem; font-weight: 400; color: var(--text); }
  .card-body { flex: 1; min-width: 0; padding: 1.25rem; }
  .card-body.flush { padding: 0; }
  .sub { margin: 0 0 .9rem; font-size: .8rem; }
  .more { margin: .9rem 0 0; font-size: .8rem; }
  .more:empty { display: none; }
  .empty { margin: 0; font-size: .9rem; }

  /* 숫자 카드: 왼쪽에 색 띠, 작은 이름표와 큰 숫자, 오른쪽에 흐린 아이콘 */
  .stat { flex-direction: row; align-items: center; gap: .75rem; padding: 1.1rem 1.25rem;
          border-left: .25rem solid var(--tone); }
  .stat-main { flex: 1; min-width: 0; }
  .stat-label { margin-bottom: .25rem; font-size: .75rem; font-weight: 800; color: var(--tone-text); }
  .stat-value { font-size: 1.25rem; font-weight: 700; line-height: 1.2; color: var(--ink); }
  .stat-line { display: flex; align-items: center; gap: .75rem; }
  .stat-bar { flex: 1; height: .5rem; overflow: hidden; border-radius: 99px; background: var(--tone-track); }
  .stat-bar i { display: block; width: 0; height: 100%; border-radius: 99px; background: var(--tone);
                transition: width .4s ease; }
  .stat-note { margin-top: .25rem; font-size: .75rem; overflow-wrap: anywhere; }
  .stat > .i { font-size: 2rem; color: #dddfeb; stroke-width: 1.75; }
  .t-primary { --tone: #4e73df; --tone-text: #2e59d9; }
  .t-success { --tone: #1cc88a; --tone-text: #13855c; }
  .t-info { --tone: #36b9cc; --tone-text: #1f7785; --tone-track: #d7f1f5; }
  .t-warning { --tone: #f6c23e; --tone-text: #9a6b00; }

  /* ── 그래프 ── */
  .viz { position: relative; }
  .viz svg { display: block; width: 100%; overflow: visible; }
  .viz svg:focus-visible { outline: 2px solid var(--primary); outline-offset: 4px; border-radius: 4px; }
  .viz text { font-size: 13px; fill: var(--text); }
  .viz .val { font-weight: 700; fill: var(--ink); }
  .viz .gl { stroke: var(--soft); stroke-width: 1; shape-rendering: crispEdges; }
  .viz .axis { stroke: var(--line-strong); stroke-width: 1; shape-rendering: crispEdges; }
  .viz .area { fill: var(--series-1); fill-opacity: .1; stroke: none; }
  .viz .line { fill: none; stroke: var(--series-1); stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
  .viz .pt { fill: var(--series-1); stroke: #fff; stroke-width: 2; }
  .viz .cross { stroke: var(--muted); stroke-width: 1; shape-rendering: crispEdges; }
  .viz .ring { fill: none; stroke: var(--soft); stroke-width: 22; }
  .viz .arc { fill: none; stroke-width: 22; transition: stroke-width .15s ease; }
  .viz .arc:hover, .viz .arc:focus-visible { stroke-width: 28; outline: none; }
  .viz .donut-total { font-size: 33px; font-weight: 700; fill: var(--ink); }
  /* 그래프 위에 뜨는 설명 상자 */
  .tip { position: absolute; z-index: 5; top: 0; left: 0; max-width: 16rem; padding: .5rem .7rem; pointer-events: none;
         font-size: .8rem; line-height: 1.45; background: #fff; border: 1px solid var(--line-strong);
         border-radius: .35rem; box-shadow: 0 .25rem .75rem rgba(58, 59, 69, .18); }
  .tip b { display: block; font-size: .95rem; color: var(--ink); }
  .tip span { display: block; overflow-wrap: anywhere; }
  .viz-table { width: 100%; border-collapse: collapse; font-size: .85rem; }
  .viz-table th, .viz-table td { padding: .4rem .5rem; text-align: left; vertical-align: top;
                                 border-bottom: 1px solid var(--line); }
  .viz-table th { font-weight: 700; color: var(--ink); white-space: nowrap; }
  .viz-table .num { font-variant-numeric: tabular-nums; white-space: nowrap; }
  .donut-wrap { display: flex; flex-direction: column; align-items: center; gap: 1rem; }
  #donut { max-width: 13rem; }
  .legend { display: flex; flex-wrap: wrap; justify-content: center; gap: .35rem 1rem; margin: 0; padding: 0;
            list-style: none; font-size: .8rem; }
  .legend li { display: flex; align-items: center; gap: .35rem; white-space: nowrap; }
  .legend i { width: .65rem; height: .65rem; border-radius: 50%; }
  .legend b { font-weight: 700; color: var(--ink); }
  /* 분류별 막대: 이름과 건수, 그 아래에 가는 막대. 누르면 타임라인에서 그 분류만 본다 */
  .meters { margin: 0; padding: 0; list-style: none; }
  .meters li + li { margin-top: .9rem; }
  .meter { display: block; width: 100%; padding: 0; cursor: pointer; color: inherit; text-align: left;
           background: none; border: 0; border-radius: .2rem; }
  .meter-top { display: flex; justify-content: space-between; align-items: baseline; gap: .75rem; margin-bottom: .3rem;
               font-size: .8rem; font-weight: 700; }
  .meter-top span:first-child { min-width: 0; overflow-wrap: anywhere; }
  .meter-top span:last-child { color: var(--ink); white-space: nowrap; }
  .meter:hover .meter-top span:first-child { color: var(--primary); }
  .meter-bar { display: block; height: .5rem; overflow: hidden; border-radius: 99px; background: var(--series-track); }
  .meter-bar i { display: block; height: 100%; border-radius: 99px; background: var(--series-1); }

  /* 다가오는 일정: 왼쪽에 남은 날 수(D-3), 오른쪽에 무슨 날인지와 프로그램 이름. 누르면 타임라인의 그 기록으로 간다 */
  .soon { margin: 0; padding: 0; list-style: none; }
  .soon li + li { border-top: 1px solid var(--line); }
  .soon-row { display: flex; align-items: center; gap: .75rem; width: 100%; padding: .6rem 0; cursor: pointer;
              color: inherit; text-align: left; background: none; border: 0; border-radius: .2rem; }
  .soon-main { display: block; min-width: 0; }
  .soon-what { display: block; font-size: .8rem; font-weight: 700; color: var(--ink); }
  .soon-title { display: block; font-size: .85rem; overflow-wrap: anywhere; }
  .soon-row:hover .soon-title { color: var(--primary); }
  /* 남은 날 수 딱지. 7일 안이면(near) 빨갛게 */
  .dday, .due { font-weight: 800; white-space: nowrap; color: var(--primary-dark); background: #4e73df1f; }
  .dday.near, .due.near { color: #fff; background: var(--bad); }
  .dday { flex: none; min-width: 3.4rem; padding: .15rem .4rem; font-size: .8rem; text-align: center;
          border-radius: .35rem; }
  .due { display: inline-block; margin-left: .5rem; padding: 0 .55rem; font-size: .75rem; border-radius: 99px; }
  /* AI 가 뒤에서 분류하는 중인 기록 */
  /* 포트폴리오 검색: AI 기반 · 키워드 기반 중 고른 것만 보여 준다 */
  #view-search[data-mode="ai"] .kw-part, #view-search[data-mode="kw"] .ai-part { display: none; }
  .busy { display: inline-flex; align-items: center; gap: .35rem; margin-left: .5rem; padding: 0 .55rem; font-size: .75rem;
          font-weight: 800; white-space: nowrap; color: #8a5a00; background: #fff4d6; border-radius: 99px; }
  .busy::before { content: ''; width: .6rem; height: .6rem; border: 2px solid currentColor; border-right-color: transparent;
                  border-radius: 50%; animation: spin .8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .ai-err { color: var(--bad); }

  /* ── 파일 등록 ── */
  #drop { display: block; padding: 2rem 1.25rem; text-align: center; cursor: pointer; background: var(--page);
          border: 2px dashed var(--line-strong); border-radius: .35rem;
          transition: border-color .15s ease, background-color .15s ease; }
  #drop * { pointer-events: none; }
  #drop .i { display: block; margin: 0 auto .35rem; font-size: 2rem; color: #b7b9cc; }
  #drop strong { display: block; font-size: 1rem; color: var(--ink); }
  #drop span { font-size: .85rem; }
  #drop.over, #drop:hover, #drop:focus-within { border-color: var(--primary); background: #4e73df14; }
  #view-upload .grid { align-items: start; }   /* 파일 등록 화면: 등록 카드와 타임라인이 서로 높이를 맞추지 않게 */
  @media (min-width: 1200px) { #card-upload { position: sticky; top: 5.5rem; } }   /* 넓은 화면에서는 등록 카드가 따라 내려온다 */
  /* 새 기록이 들어올 때: 아래 기록들이 한 칸씩 내려가 자리를 비우면(JS), 그 자리에 오른쪽에서 왼쪽으로 미끄러져 들어온다 */
  .tl > .arrive { animation: rec-arrive .5s cubic-bezier(.15, .7, .3, 1) .22s both; }
  @keyframes rec-arrive { from { opacity: 0; transform: translateX(90px); } to { opacity: 1; transform: none; } }
  .rec.fresh .row { border-color: var(--primary); box-shadow: 0 0 0 3px #4e73df26; }   /* 방금 등록한 기록 */
  #card-upload { --ink: #5a5c69; --text: #6e707e; --muted: #858796; color: var(--text); }   /* 파일 등록 카드만 예전 글씨 색 */
  #pick { position: absolute; opacity: 0; width: 1px; height: 1px; }

  #pending { list-style: none; margin: 12px 0 0; padding: 0; font-size: .9rem; }
  #pending li { display: flex; justify-content: space-between; align-items: center; gap: 12px;
                padding: 6px 10px; margin-bottom: 6px; border: 1px solid var(--line); border-radius: .35rem; }
  #pending span { overflow-wrap: anywhere; }
  #note { display: none; }   /* 안내 글은 화면에서 뺐다 */
  .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; margin-top: 12px; }
  .memo { display: block; margin-top: 12px; font-size: .9rem; }
  .memo span { display: block; margin-bottom: 4px; font-weight: 700; color: var(--ink); }
  .memo i { font-style: normal; font-weight: 400; color: var(--text); }
  .memo textarea, .memo-box textarea, .period input {
    color: var(--text); background: #fff; border: 1px solid var(--line-strong); border-radius: .35rem; }
  .memo textarea, .memo-box textarea { display: block; width: 100%; padding: 8px 10px; line-height: 1.5; resize: vertical; }
  #register { padding: .45rem 1.5rem; font-weight: 700; }

  #log { list-style: none; margin: 12px 0 0; padding: 0; font-size: .9rem; }
  #log li { padding: 3px 0; overflow-wrap: anywhere; }
  #log .ok { color: var(--ok); }
  #log .err { color: var(--bad); }
  #log .soon-note { color: var(--primary-dark); }   /* 등록 직후 알려 주는 다가오는 날짜 */
  #log .deep { padding-left: 1.2em; }   /* 여러 건으로 나눴을 때 기록마다의 날짜 줄 */
  #log li:not(.err) { display: none; }   /* 등록 진행 · 완료 글은 빼고, 실패했을 때만 알린다 */

  /* ── 상세검색: 왼쪽에 항목 이름, 오른쪽에 날짜 칸이나 체크박스들 ── */
  .srow { display: flex; border-bottom: 1px solid var(--line); }
  .shead { flex: none; width: 7.5rem; padding: .75rem 1.25rem; font-size: .85rem; font-weight: 700; color: var(--ink);
           background: var(--page); }
  .sbody { flex: 1; min-width: 0; padding: .65rem 1.25rem; font-size: .85rem; }
  .period { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .period input { padding: 4px 8px; }
  .checks { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px 12px; }
  .checks label { display: flex; align-items: center; gap: 6px; min-width: 0; cursor: pointer; }
  /* 직업기초능력: 영역(폴더)을 펼치면 하위능력이 들여 써서 나온다 */
  .tree { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); grid-auto-flow: row dense;   /* 펼친 영역 앞에 생기는 빈칸을 뒤의 영역으로 채운다 */
    gap: 4px 12px; align-items: start; }
  .tree-area.open { grid-column: 1 / -1; }   /* 펼친 영역은 한 줄을 다 쓰고, 그 아래에 하위능력이 나온다 */
  .tree-head { display: flex; align-items: center; gap: 2px; }
  .tree-head label { display: flex; align-items: center; gap: 6px; cursor: pointer; white-space: nowrap; }
  .tree-head b { font-weight: 700; color: var(--ink); }
  .caret { display: grid; place-items: center; width: 1.6rem; height: 1.6rem; padding: 0; border: 0; border-radius: .3rem;
    background: none; color: var(--muted); cursor: pointer; }
  .caret:hover { background: var(--soft); }
  .caret::before { content: ''; border: 5px solid transparent; border-left: 6px solid currentColor; border-right: 0;
    transition: transform .15s; }
  .tree-area.open .caret::before { transform: rotate(90deg); }
  .tree-kids[hidden] { display: none; }
  .tree-kids { margin: 2px 0 8px calc(.8rem - 1px); padding-left: 1.4rem; border-left: 1px solid var(--line-strong); }
  .meter-sub { display: block; margin: -.1rem 0 .35rem; font-size: .75rem; color: var(--muted); }
  .search i { font-style: normal; }
  .sfoot { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 12px;
           padding: .6rem 1.25rem; font-size: .8rem; }
  .sfoot-btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; }
  #s-dirty { color: var(--primary-dark); font-weight: 700; }   /* 조건을 바꿨지만 아직 검색을 누르지 않았을 때 */
  #run-search { padding: .4rem 1.4rem; font-weight: 700; }

  /* 검색 결과 바꾸기: 위에서부터 차례로 오른쪽으로 미끄러지며 사라지고, 다 사라지면 새 결과가 왼쪽에서 차례로 들어온다 */
  .rec.leave { animation: rec-out .32s cubic-bezier(.55, 0, .9, .45) both; pointer-events: none; }
  .tl > .enter { animation: rec-in .42s cubic-bezier(.15, .7, .3, 1) both; }
  @keyframes rec-out { from { opacity: 1; transform: none; } to { opacity: 0; transform: translateX(60px); } }
  @keyframes rec-in { from { opacity: 0; transform: translateX(-60px); } to { opacity: 1; transform: none; } }
  .tl::before, .tl::after { transition: opacity .3s ease; }
  .tl.swapping::before, .tl.swapping::after { opacity: 0; }   /* 바뀌는 동안 세로선도 잠깐 감춘다 */
  @media (max-width: 575px) {
    .srow { display: block; }
    .shead { width: auto; padding: .5rem 1.25rem; }
  }

  /* ── 저장된 기록: 왼쪽 세로선(타임라인)에 기록마다 동그라미, 그 오른쪽에 '프로그램 이름 - 날짜' 상자.
     상자를 누르면 아래에 내용 상자가 오른쪽으로 어긋나게 펼쳐지고, 동그라미도 함께 커진다 ── */
  .tl.timeline { position: relative; padding: 0 0 36px 34px; }
  .tl.timeline::before { content: ''; position: absolute; left: 11px; top: 28px; bottom: 5px; width: 2px;
                           background: var(--line-strong); }
  .tl.timeline::after { content: ''; position: absolute; left: 7px; bottom: 0; width: 10px; height: 10px;
                          border-radius: 50%; background: #b7b9cc; }
  .rec { position: relative; margin-bottom: 14px; }
  .dot { position: absolute; left: -29px; top: 21px; width: 14px; height: 14px; border-radius: 50%;
         background: var(--primary); box-shadow: 0 0 0 3px #fff;
         transition: transform .4s cubic-bezier(.3, 1.5, .5, 1), box-shadow .3s ease; }  /* 살짝 튀듯이 커진다 */
  .rec.open .dot { transform: scale(1.5); box-shadow: 0 0 0 2px #fff, 0 0 0 4px var(--primary); }
  .row { position: relative; z-index: 1; display: flex; align-items: center; gap: 6px; margin-right: 44px;
         background: var(--title-bg); border: 2px solid var(--title-edge); border-radius: .35rem; transition: border-color .3s ease; }
  .row:hover, .row:focus-within, .rec.open .row { border-color: #002f57; }
  /* 제목 칸: Powder blue 바탕에 짙은 남색 글씨. 안의 딱지 · 버튼은 흰 바탕으로 두어 파란 바탕 위에서도 읽히게 한다 */
  .row .toggle :is(.name, .ico) { color: #0b2545; }
  .row .toggle .when { color: #1d3f66; }
  .row .toggle:focus-visible { outline: 2px solid #0b2545; outline-offset: -4px; }
  .row .due:not(.near), .row .busy { color: var(--title-edge); background: #fff; }
  .row .plain:not(.on), .row .del:hover:not(:disabled), .row .del:focus-visible { background: #fff; }
  .ren-form { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 6px 10px; }
  .ren-form input { flex: 1; min-width: 0; padding: 8px 10px; font: inherit; font-size: 1.05rem;
    border: 1px solid var(--line, #d0d5dd); border-radius: .35rem; }
  .ren-form input:focus { outline: 2px solid #4f6bed; outline-offset: 0; }
  .toggle { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; padding: 8px 10px;
            color: var(--ink); text-align: left; cursor: pointer;
            background: none; border: 0; border-radius: .35rem; }
  .toggle .ico { flex: none; display: inline-flex; color: var(--muted); }
  /* 한 줄 상자: 프로그램 이름은 굵게, 그 아래에 진행 날짜를 옅게 */
  .toggle .label { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
  .toggle .name { font-size: 1rem; font-weight: 800; color: var(--ink); }
  .toggle .sub-line { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 0; }
  .toggle .when { font-size: .8rem; color: var(--muted); }
  .del { margin-right: 8px; color: var(--bad); }
  /* 관심 버튼 (삭제 옆) · 관심만 보기 버튼 */
  .fav { color: var(--muted); white-space: nowrap; }
  .fav.on, .fav-only.on { color: #b7791f; border-color: #f6c343; background: #fff8e1; }
  .fav:hover:not(:disabled), .fav:focus-visible { color: #b7791f; border-color: #f6c343; }
  .head-acts { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; }

  /* 달력: 주마다 7칸 격자. 1줄은 날짜, 그 아래 줄들은 여러 날에 걸친 막대(활동 · 내 일정), 맨 아래는 그날의 일정 */
  /* 목록 / 달력 전환 버튼 */
  .seg { display: inline-flex; border: 1px solid var(--line-strong); border-radius: .35rem; overflow: hidden; }
  .seg button { padding: .2rem .75rem; border: 0; background: #fff; font-size: .8rem; line-height: 1.5; color: var(--text);
    cursor: pointer; }
  .seg button + button { border-left: 1px solid var(--line-strong); }
  .seg button[aria-pressed="true"] { background: var(--primary); color: #fff; font-weight: 700; }
  .cal-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem 1rem;
    margin-bottom: .75rem; }
  .cal-nav { display: flex; align-items: center; gap: .4rem; }
  .cal-nav h3 { min-width: 7.5rem; margin: 0; font-size: 1.05rem; text-align: center; color: var(--ink); }
  .cal-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin: 0; font-size: .8rem; color: var(--muted); }
  .cal-legend i { display: inline-block; width: .8rem; height: .8rem; margin-right: 5px; vertical-align: -1px; border-radius: 3px; }
  .cal { border: 1px solid var(--line); border-radius: .35rem; overflow: hidden; }
  .cal-dow, .cal-week { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
  .cal-dow { background: var(--page); border-bottom: 1px solid var(--line); }
  .cal-dow span { padding: .4rem; font-size: .8rem; font-weight: 700; text-align: center; color: var(--ink); }
  .cal-dow span:first-child, .cal-day.sun .num { color: var(--bad); }
  .cal-dow span:last-child, .cal-day.sat .num { color: var(--primary); }
  .cal-week { min-height: 7rem; row-gap: 2px;
    border-bottom: 1px solid var(--line); }
  .cal-week:last-child { border-bottom: 0; }
  .cal-day { grid-row: 1 / -1; border-right: 1px solid var(--line); cursor: pointer; }
  .cal-day:nth-child(7) { border-right: 0; }
  .cal-day:hover { background: #f4f6fd; }
  .cal-day.out { background: #fafbfd; }
  .cal-day.out .num { opacity: .45; }
  .cal-day .num { margin: 4px 0 0 4px; padding: 0 .35rem; min-width: 1.6rem; height: 1.5rem; border: 0; border-radius: 99px;
    background: none; font-size: .8rem; font-weight: 700; color: var(--ink); cursor: pointer; }
  .cal-day.today .num { background: var(--primary); color: #fff !important; }
  .cal-bar, .cal-chip { position: relative; z-index: 1; display: block; min-width: 0; overflow: hidden; padding: 0 6px;
    border: 0; font: inherit; font-size: .75rem; line-height: 1.5rem; text-align: left; white-space: nowrap;
    text-overflow: ellipsis; cursor: pointer; }
  .cal-bar { margin: 0 3px; border-radius: 4px; color: #fff; background: var(--series-1); }
  .cal-bar.fav { background: #e0a800; }
  .cal-bar.mine, .cal-chip.mine { background: var(--series-3); color: #fff; }
  .cal-bar.cont-l { margin-left: 0; border-top-left-radius: 0; border-bottom-left-radius: 0; }
  .cal-bar.cont-r { margin-right: 0; border-top-right-radius: 0; border-bottom-right-radius: 0; }
  .cal-bar:hover, .cal-chip:hover { filter: brightness(.92); }
  .cal-chips { position: relative; z-index: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 0 3px;
    pointer-events: none; }
  .cal-chips > * { pointer-events: auto; }
  .cal-chip { border-radius: 4px; line-height: 1.35rem; background: var(--soft); color: var(--ink); }
  .cal-chip.due { background: #fdecea; color: var(--bad); }
  .cal-chip.open { background: #e8f0fe; color: var(--primary-dark); }
  .cal-more { padding: 0 6px; font-size: .72rem; color: var(--muted); }
  @media (max-width: 700px) { .cal-bar, .cal-chip { font-size: .68rem; padding: 0 3px; } }
  #sched-dlg { width: min(28rem, calc(100vw - 2rem)); padding: 0; border: 0; border-radius: .5rem; box-shadow: var(--shadow); }
  #sched-dlg::backdrop { background: rgba(40, 42, 54, .35); }
  #sched-form { display: grid; gap: .7rem; padding: 1.25rem; }
  #sched-form h2 { margin: 0 0 .25rem; font-size: 1.05rem; color: var(--primary); }
  #sched-form label { display: grid; gap: 4px; font-size: .85rem; font-weight: 700; color: var(--ink); }
  #sched-form input, #sched-form textarea { padding: .45rem .6rem; border: 1px solid var(--line-strong); border-radius: .35rem;
    font-weight: 400; color: var(--text); }
  #sched-form .two { display: grid; grid-template-columns: 1fr 1fr; gap: .7rem; }
  #sched-form .acts { display: flex; align-items: center; gap: .5rem; margin-top: .25rem; }
  #sched-form .acts .gap { flex: 1; }
  #cls-dlg { width: min(46rem, calc(100vw - 2rem)); max-height: 88vh; padding: 0; border: 0; border-radius: .5rem;
    box-shadow: var(--shadow); }
  #cls-dlg::backdrop { background: rgba(40, 42, 54, .35); }
  #cls-form { display: grid; gap: .8rem; padding: 1.25rem; }
  #cls-form h2 { margin: 0; font-size: 1.05rem; color: var(--primary); }
  #cls-form fieldset { margin: 0; padding: .6rem .75rem .75rem; border: 1px solid var(--line); border-radius: .4rem; }
  #cls-form legend { padding: 0 .3rem; font-size: .85rem; font-weight: 700; color: var(--ink); }
  #cls-form .acts { display: flex; align-items: center; gap: .5rem; }
  #cls-form .acts .gap { flex: 1; }
  .cls-for { margin: -.4rem 0 0; font-size: .85rem; color: var(--muted); }
  .cls-legend { margin: 0; font-size: .78rem; color: var(--muted); }
  .cls-opts { display: flex; flex-wrap: wrap; gap: 6px; }
  .cls-area { display: grid; grid-template-columns: 8.5rem 1fr; gap: 6px; align-items: start; padding: 5px 0;
    border-top: 1px dashed var(--line); }
  .cls-area:first-child { border-top: 0; }
  .cls-area > b { padding-top: 4px; font-size: .8rem; color: var(--ink); }
  @media (max-width: 575px) { .cls-area { grid-template-columns: 1fr; } }
  .chip-check { position: relative; display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px;
    border: 1px solid var(--line-strong); border-radius: 999px; font-size: .8rem; cursor: pointer; background: #fff;
    user-select: none; }
  .chip-check input { position: absolute; opacity: 0; pointer-events: none; }
  .chip-check:has(input:checked) { background: var(--primary); border-color: var(--primary); color: #fff; }
  .chip-check:has(input:focus-visible) { outline: 2px solid var(--primary); outline-offset: 2px; }
  .ai-mark, .chip-check.ai::after { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: #f6c23e; }
  .chip-check.ai::after { content: ''; }
  #cls-err { margin: 0; min-height: 1.2em; font-size: .8rem; color: var(--bad); }
  .cls-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 6px 0 4px; }
  .cls-row .checked { font-size: .78rem; color: var(--ok); }
  /* ── 시작 화면 ── */
  #intro { position: fixed; inset: 0; z-index: 90; display: flex; flex-direction: column; background: #fff;
           transition: opacity .45s ease, transform .45s ease; }
  #intro.leave { opacity: 0; transform: translateY(-2rem); pointer-events: none; }
  .intro-top { display: flex; align-items: center; height: 4.375rem; padding: 0 2rem; border-bottom: 1px solid var(--line); }
  .intro-top img { height: 2.3rem; width: auto; }
  /* 시작 화면 오른쪽 위: 사용법 안내를 처음부터 다시 본다 */
  .tour-btn { display: flex; align-items: center; gap: .4rem; margin-left: auto; padding: .55rem 1rem; font: inherit;
              font-size: .95rem; color: var(--primary); background: #fff; border: 2px solid var(--primary);
              border-radius: 99px; cursor: pointer; transition: background-color .15s ease, color .15s ease; }
  .tour-btn:hover, .tour-btn:focus-visible { color: #fff; background: var(--primary); }
  .tour-btn .i { width: 1.2rem; height: 1.2rem; fill: none; stroke: currentColor; stroke-width: 2;
                 stroke-linecap: round; stroke-linejoin: round; }
  .intro-main { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
                gap: 1.6rem; padding: 2rem 1.25rem 6rem; text-align: center; }
  .intro-main h1 { margin: 0; font-size: clamp(2rem, 5.2vw, 4.2rem); line-height: 1.3; color: #1f2233;
                   letter-spacing: -.02em; animation: intro-up .7s ease both; }
  .intro-main h1, .intro-main p { word-break: keep-all; }
  .intro-main p { margin: 0; font-size: clamp(1rem, 1.7vw, 1.35rem); color: var(--text); animation: intro-up .7s .12s ease both; }
  .intro-acts { display: flex; flex-wrap: wrap; justify-content: center; gap: .9rem; margin-top: 1.2rem;
                animation: intro-up .7s .24s ease both; }
  .intro-acts button { min-width: 13rem; padding: 1rem 2rem; font: inherit; font-size: 1.1rem; border-radius: .6rem;
                       cursor: pointer; transition: background-color .15s ease, transform .15s ease; }
  .intro-acts button:hover { transform: translateY(-2px); }
  .intro-go { color: #fff; background: var(--primary); border: 2px solid var(--primary); }
  .intro-go:hover { background: var(--primary-dark); border-color: var(--primary-dark); }
  #intro [hidden] { display: none; }
  /* 처음 쓰는 사람에게 보여 주는 사용법 안내: 누를 버튼에 퍼지는 테두리 + 아래 말풍선 */
  .intro-acts { position: relative; flex-direction: column; align-items: center; }
  .intro-go.coached, .pick.coached { position: relative; animation: coach-ring 1.8s ease-out infinite; }
  .pick.coached { border-color: var(--primary); background: #4e73df12; }
  /* 고르는 창: 말풍선 줄을 카드 세 칸과 똑같이 나눠, 가리키는 카드 바로 아래에 말풍선을 둔다 */
  .coach-row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1.1rem; width: min(60rem, 100%);
               padding: 0 calc(1.6rem + 3px); margin-top: -.4rem; }
  .coach-row:not(:has(.coach:not([hidden]))) { display: none; }
  .coach-row .coach { max-width: none; margin-top: 0; }
  #coach-pick { grid-column: 2; }
  #coach-flow { grid-column: 1; }
  #coach-find { grid-column: 3; }
  .coach-row.two { grid-template-columns: repeat(2, minmax(0, 1fr)); width: min(48rem, 100%); }
  #coach-ai { grid-column: 1; }
  @media (max-width: 720px) { .coach-row { grid-template-columns: 1fr; padding: 0; }
                              .coach-row.two { grid-template-columns: 1fr; }
                              #coach-pick, #coach-find, #coach-ai, #coach-flow { grid-column: 1; } .coach-row .coach::before { display: none; } }
  /* 파일 등록 화면: 끌어다 놓는 칸에 퍼지는 테두리, 바로 아래 말풍선 (3단계 → 기다리기 → 끝) */
  #drop.coached { border-color: var(--primary); background: #4e73df14; animation: coach-ring 1.8s ease-out infinite; }
  .coach-up { max-width: none; margin: 1rem 0 .4rem; }
  .coach-reg { max-width: none; margin: 1rem 0 0; }
  #coach-reg::before { left: 3.6rem; }   /* 왼쪽의 등록 버튼을 가리킨다 */
  #register.coached { position: relative; animation: coach-ring 1.8s ease-out infinite; }
  /* AI 기반 검색 화면: 프롬프트 칸에 퍼지는 테두리, '분류하기' 아래 말풍선 · 결과를 가리키는 말풍선 */
  #ai-q.coached { border-color: var(--primary); animation: coach-ring 1.8s ease-out infinite; }
  #to-search-kw.coached { position: relative; animation: coach-ring 1.8s ease-out infinite; }
  #card-search.coached { outline: 3px solid #4e73df80; outline-offset: 3px; }
  #coach-ask { max-width: 40rem; margin: 1rem 0 0; }
  #coach-ask::before { left: 3.6rem; }
  #coach-ask.wait::after { content: ''; position: absolute; top: 1.05rem; right: 1.1rem; width: .8rem; height: .8rem;
                           border: 2px solid #a9b8ef; border-right-color: transparent; border-radius: 50%;
                           animation: spin .8s linear infinite; }
  /* 7단계: 결과를 가리지 않게 화면 오른쪽에서 미끄러져 나오는 말풍선. 그동안 본문은 오른쪽을 비워 둔다 */
  #coach-res { position: fixed; top: 6rem; right: 1.5rem; z-index: 30; width: min(19rem, calc(100vw - 3rem));
               max-width: none; max-height: calc(100vh - 11rem); margin: 0; overflow: auto;
               animation: coach-side .45s cubic-bezier(.22, 1, .36, 1) both; }
  #coach-res::before { top: 2.2rem; left: -.5rem; }   /* 왼쪽(결과 쪽)을 가리킨다 */
  @keyframes coach-side { from { opacity: 0; transform: translateX(3rem); } to { opacity: 1; transform: none; } }
  .page { transition: padding-right .45s cubic-bezier(.22, 1, .36, 1); }
  body.coach-side .page { padding-right: 22rem; }
  @media (max-width: 900px) {   /* 좁은 화면: 오른쪽에 둘 자리가 없으니 결과 위에 둔다 */
    #coach-res { position: static; width: auto; max-height: none; margin: 1rem 0 1.2rem; overflow: visible; }
    #coach-res::before { top: auto; bottom: -.5rem; left: 3.6rem; }
    body.coach-side .page { padding-right: 1rem; }
  }
  @media (prefers-reduced-motion: reduce) { #coach-res { animation: none; } .page { transition: none; } }
  .coach ul { margin: .45rem 0 0; padding-left: 1.1rem; font-size: .9rem; line-height: 1.6; }
  .coach-up.wait::after { content: ''; position: absolute; top: 1.05rem; right: 1.1rem; width: .8rem; height: .8rem;
                          border: 2px solid #a9b8ef; border-right-color: transparent; border-radius: 50%;
                          animation: spin .8s linear infinite; }
  .coach-next { display: inline-block; margin-top: .7rem; padding: .55rem 1rem; font: inherit; font-size: .95rem;
                color: #1f2233; background: #fff; border: 0; border-radius: .5rem; cursor: pointer; }
  .coach-next:hover { background: #dfe6fb; }
  @media (prefers-reduced-motion: reduce) { #drop.coached, #register.coached, #ai-q.coached { animation: none; } }
  @keyframes coach-ring { 0% { box-shadow: 0 0 0 0 rgba(78, 115, 223, .55); }
                          70%, 100% { box-shadow: 0 0 0 1.1rem rgba(78, 115, 223, 0); } }
  .coach { position: relative; max-width: 22rem; margin-top: 1.1rem; padding: 1rem 1.2rem .8rem; text-align: left;
           color: #fff; background: #1f2233; border-radius: .8rem; box-shadow: 0 .6rem 1.6rem rgba(0, 0, 0, .18);
           animation: intro-up .5s .5s ease both; word-break: keep-all; }
  .coach::before { content: ''; position: absolute; top: -.5rem; left: 50%; width: 1rem; height: 1rem;
                   background: #1f2233; transform: translateX(-50%) rotate(45deg); }
  .coach-step { display: block; margin-bottom: .3rem; font-size: .78rem; color: #a9b8ef; }
  .coach b { display: block; margin-bottom: .25rem; font-size: 1.1rem; }
  .coach span:not(.coach-step) { display: block; font-size: .93rem; line-height: 1.55; }
  .coach .coach-skip { min-width: 0; display: block; margin: .5rem 0 0 auto; padding: .2rem .4rem; font: inherit; font-size: .8rem;
                color: #c5cbe0; background: none; border: 0; text-decoration: underline; cursor: pointer; }
  .coach .coach-skip:hover { color: #fff; transform: none; }
  @media (prefers-reduced-motion: reduce) { .intro-go.coached, .pick.coached { animation: none; outline: 3px solid #4e73df80; outline-offset: 4px; } }
  #intro-pick h2 { margin: 0; font-size: clamp(1.6rem, 3.4vw, 2.6rem); color: #1f2233; animation: intro-up .5s ease both; }
  .pick-box { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1.1rem; width: min(60rem, 100%);
              padding: 1.6rem; border: 3px solid #1f2233; border-radius: .9rem; background: #fff;
              animation: intro-up .5s .08s ease both; }
  .pick { display: flex; flex-direction: column; align-items: center; gap: .7rem; padding: 2.2rem 1rem; font: inherit;
          color: #1f2233; background: #f6f8fd; border: 2px solid var(--line); border-radius: .7rem; cursor: pointer;
          word-break: keep-all; transition: border-color .15s ease, background-color .15s ease, transform .15s ease; }
  .pick:hover, .pick:focus-visible { border-color: var(--primary); background: #4e73df12; transform: translateY(-3px); }
  .pick .i { width: 2.8rem; height: 2.8rem; color: var(--primary); }
  .pick strong { font-size: 1.45rem; }
  .pick span { font-size: .95rem; color: var(--text); }
  .pick-back { font: inherit; font-size: .95rem; color: var(--text); background: none; border: 0; cursor: pointer; padding: .4rem .8rem; }
  .pick-back:hover { color: var(--primary); }
  .pick-box.two { grid-template-columns: repeat(2, minmax(0, 1fr)); width: min(48rem, 100%); }
  #intro-find h2 { margin: 0; font-size: clamp(1.6rem, 3.4vw, 2.6rem); color: #1f2233; animation: intro-up .5s ease both; }
  @media (max-width: 720px) { .pick-box, .pick-box.two { grid-template-columns: 1fr; } .pick { padding: 1.3rem 1rem; } }
  @keyframes intro-up { from { opacity: 0; transform: translateY(1rem); } to { opacity: 1; transform: none; } }
  @media (prefers-reduced-motion: reduce) { #intro, .intro-main, .intro-main * { animation: none; transition: none; } }
  /* 관심 프로그램 알림: 오른쪽 위에 쌓인다 */
  #toasts { position: fixed; top: 5rem; right: 1rem; z-index: 60; display: grid; gap: .5rem; width: min(22rem, calc(100vw - 2rem)); }
  .toast { display: grid; grid-template-columns: 1fr auto; gap: .2rem .5rem; padding: .75rem .9rem; background: #fff;
    border: 1px solid var(--line); border-left: 4px solid #f6c23e; border-radius: .4rem; box-shadow: var(--shadow);
    animation: toast-in .3s ease both; }
  .toast b { font-size: .85rem; color: var(--ink); }
  .toast span { grid-column: 1 / -1; font-size: .8rem; cursor: pointer; }
  .toast span:hover { color: var(--primary); }
  .toast button { padding: 0 .3rem; font-size: 1rem; line-height: 1; color: var(--muted); background: none; border: 0; cursor: pointer; }
  @keyframes toast-in { from { opacity: 0; transform: translateX(1rem); } to { opacity: 1; transform: none; } }
  #sched-err { margin: 0; min-height: 1.2em; font-size: .8rem; color: var(--bad); }
  .del:hover:not(:disabled), .del:focus-visible { color: var(--bad); border-color: var(--bad); background: #e74a3b14; }
  /* 내용 상자를 부드럽게 펼치는 틀: 높이를 0 에서 내용 높이까지(grid 의 0fr → 1fr) 늘리면서 서서히 나타낸다.
     접혀 있을 때는 안쪽을 숨겨서(visibility) 보이지 않는 '읽기' 링크에 탭 키가 가지 않게 한다 */
  .fold { display: grid; grid-template-rows: 0fr; margin: 0 72px 0 44px; opacity: 0;
          transition: grid-template-rows .35s ease, margin-top .35s ease, opacity .3s ease; }
  .rec.open .fold { grid-template-rows: 1fr; margin-top: -10px; opacity: 1; }
  .clip { min-height: 0; overflow: hidden; visibility: hidden; transition: visibility 0s .35s; }
  .rec.open .clip { visibility: visible; transition-delay: 0s; }
  .kids { padding: 22px 14px 12px; background: #fff; border: 2px solid var(--frame); border-radius: .35rem; }
  @media (max-width: 575px) {
    .row { margin-right: 20px; }
    .fold { margin-left: 20px; margin-right: 32px; }
  }
  /* 컴퓨터에서 '애니메이션 줄이기' 를 켜 둔 경우: 튀는 효과 없이 짧게만 움직인다 */
  @media (prefers-reduced-motion: reduce) {
    html { scroll-behavior: auto; }
    #side, body.menu #side { transition: none; }
    .dot, .row, .fold, .stat-bar i, .viz .arc { transition-duration: .15s; transition-timing-function: ease; }
    .clip { transition-delay: .15s; }
  }
  /* 등록한 파일 목록: 파일마다 위아래로 선을 그어 서로 다른 파일이 확실히 나뉘어 보이게 하고,
     목록 아래에도 굵은 선을 그어 그 아래 메모 · 분류와도 구분한다 */
  .kids > ul { list-style: none; margin: 0 0 12px; padding: 0;
               border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
  .kids > ul > li { display: flex; justify-content: space-between; align-items: center; gap: 12px;
                    padding: 9px 8px 9px 10px; font-size: .95rem; border-left: 3px solid var(--primary); }
  .kids > ul > li + li { border-top: 1px solid var(--line); }
  .kids > ul > li:nth-child(even) { background: var(--page); }
  .kids li { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  /* 펼친 기록과 그 아래 기록 사이도 선으로 나눈다 */
  .rec.open { padding-bottom: 20px; margin-bottom: 22px; border-bottom: 2px solid var(--edge); }
  .kids li span { min-width: 0; overflow-wrap: anywhere; }
  .file-acts { flex: none; display: flex; gap: 6px; }   /* 파일 이름 오른쪽의 '읽기' · '저장' 버튼 */
  .kids i { font-style: normal; font-size: .85rem; }
  .thumbs { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 4px; }
  .thumbs img { display: block; height: 110px; max-width: 100%; object-fit: cover;
                border: 1px solid var(--line); border-radius: .35rem; }
  .kids p { margin: 8px 0 0; font-size: .85rem; overflow-wrap: anywhere; }
  .kids .memo-text { padding: 8px 10px; border-radius: .35rem; background: var(--page); }
  .memo-box { margin-top: 8px; }
  /* 맨 아래 줄: 왼쪽에 AI 요약(요약 글은 한 줄을 다 쓴다), 오른쪽에 분류 직접 고르기 */
  .kids-foot { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; margin-top: 8px; }
  .kids-foot .cls-row { margin: 0 0 0 auto; }
  .ai-sum { display: contents; }
  .ai-sum .tags { flex: 1 0 100%; margin: 0; }
  .ai-btn { padding: .45rem 1.05rem; font: inherit; font-size: .95rem; color: #fff; background: var(--navy);
            border: 0; border-radius: .5rem; box-shadow: 0 2px 6px #1f2f6b40; cursor: pointer; transition: background-color .15s ease; }
  .ai-btn:hover:not(:disabled) { background: #141f4d; }
  .ai-btn:focus-visible { outline: 3px solid #1f2f6b80; outline-offset: 2px; }
  .ai-btn:disabled { opacity: .65; cursor: default; }
  .ai-hint { display: inline-block; font-size: .85rem; color: var(--muted); word-break: keep-all; }
  /* 펼친 안쪽을 파일 | 메모 | 신청 기간 · 목적 | 분류 · AI 요약 으로 옅은 선을 그어 나눈다 */
  .kids > .memo-box, .kids > .memo-box + *, .kids > .sec { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--line); }
  .kids.over { border-color: var(--primary); background: var(--tint); }   /* 파일을 끌어 올렸을 때 */
  .memo-box .memo-text { margin: 0 0 6px; }
  .memo-box textarea { font-size: .85rem; }
  .memo-bar { display: flex; gap: 8px; margin-top: 6px; }
  .memo-text b { display: block; margin-bottom: 2px; color: var(--ink); }
  .memo-text span { white-space: pre-wrap; }
  .tags b { display: inline-block; min-width: 4.5em; margin-right: 8px; font-weight: 700; color: var(--ink); }
  .tags span { display: inline-block; margin: 0 6px 4px 0; padding: 1px 10px; border-radius: 99px;
               background: #4e73df1f; color: var(--primary-dark); font-size: .85rem; }

  /* ── 화면 두 개: 홈(대시보드 · 타임라인)과 상세검색. 바뀔 때 살짝 떠오르며 나타난다 ── */
  .view:not([hidden]) { animation: view-in .5s cubic-bezier(.22, 1, .36, 1) both; }
  .view { padding-bottom: 6rem; }   /* 양쪽 아래 이동 버튼에 내용이 가리지 않게 */
  /* 양쪽 이동 버튼으로 넘어갈 때: 지금 화면이 반대쪽으로 살며시 빠지고, 새 화면이 그쪽 방향에서 감속하며 들어온다 */
  body[data-slide="next"] .view:not([hidden]) { animation: view-next .55s cubic-bezier(.22, 1, .36, 1) both; }
  body[data-slide="prev"] .view:not([hidden]) { animation: view-prev .55s cubic-bezier(.22, 1, .36, 1) both; }
  .view.leave-next { animation: leave-next .2s cubic-bezier(.55, 0, .75, .4) both !important; pointer-events: none; }
  .view.leave-prev { animation: leave-prev .2s cubic-bezier(.55, 0, .75, .4) both !important; pointer-events: none; }
  @keyframes view-next { from { opacity: 0; transform: translateX(2.5rem); } to { opacity: 1; transform: none; } }
  @keyframes view-prev { from { opacity: 0; transform: translateX(-2.5rem); } to { opacity: 1; transform: none; } }
  @keyframes leave-next { to { opacity: 0; transform: translateX(-1.5rem); } }
  @keyframes leave-prev { to { opacity: 0; transform: translateX(1.5rem); } }
  @media (prefers-reduced-motion: reduce) { .view, .view[class*="leave"] { animation: none !important; } }
  /* 화면 이동 버튼: 평소에는 화살표 · 아이콘만 있는 작은 단추, 마우스를 올리면 커지며 화면 이름이 펼쳐진다 */
  .flip { position: fixed; bottom: 2.5rem; z-index: 35; display: flex; align-items: center; gap: .35rem;
          padding: .45rem .6rem; font: inherit; color: #1f2233; background: #fff; border: 2px solid #1f2233;
          border-radius: .8rem; box-shadow: 0 .3rem .9rem rgba(0, 0, 0, .1); cursor: pointer; opacity: .85;
          transition: padding .25s ease, gap .25s ease, opacity .2s ease, border-color .2s ease, color .2s ease,
                      box-shadow .25s ease; }
  .flip.prev { left: 1.5rem; text-align: left; }
  .flip.next { right: 1.5rem; text-align: right; }
  .flip .arr { font-size: 1rem; color: var(--primary); transition: font-size .25s ease; }
  .flip-ico svg { display: block; width: 1.3rem; height: 1.3rem; fill: none; stroke: var(--primary); stroke-width: 2;
                  stroke-linecap: round; stroke-linejoin: round; transition: width .25s ease, height .25s ease; }
  .flip-txt { max-width: 0; overflow: hidden; opacity: 0; transition: max-width .3s ease, opacity .2s ease; }
  .flip small { display: block; font-size: .72rem; color: var(--text); white-space: nowrap; }
  .flip b { font-size: 1.05rem; white-space: nowrap; }
  .flip:hover, .flip:focus-visible { gap: .7rem; padding: .85rem 1.15rem; opacity: 1; color: var(--primary);
                                     border-color: var(--primary); box-shadow: 0 .5rem 1.4rem rgba(0, 0, 0, .16); }
  .flip:hover .arr, .flip:focus-visible .arr { font-size: 1.2rem; }
  .flip:hover .flip-ico svg, .flip:focus-visible .flip-ico svg { width: 1.7rem; height: 1.7rem; }
  .flip:hover .flip-txt, .flip:focus-visible .flip-txt { max-width: 12rem; opacity: 1; }
  @media (max-width: 575px) { .flip { bottom: 1rem; } }
  @media (prefers-reduced-motion: reduce) { .flip, .flip * { transition: none; } }
  /* 등록 뒤 'AI 기반 포트폴리오 분류 중' 안내 */
  .ai-status { display: flex; align-items: center; gap: .55rem; margin: .9rem 0 0; padding: .7rem .9rem; font-size: .92rem;
               font-weight: 800; border-radius: .6rem; animation: intro-up .35s ease both; }
  .ai-status[hidden] { display: none; }
  .ai-status.run { color: #8a5a00; background: #fff4d6; }
  .ai-status.run::before { content: ''; flex: none; width: .8rem; height: .8rem; border: 2px solid currentColor;
                           border-right-color: transparent; border-radius: 50%; animation: spin .8s linear infinite; }
  .ai-status.done { color: var(--ok); background: #e7f7ef; }
  .ai-status span { word-break: keep-all; }
  .ai-status b { display: block; }
  .ai-status small { display: block; margin-top: .15rem; font-size: .8rem; font-weight: 700; opacity: .85; }
  @keyframes view-in { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }

  /* ── AI 분류기: 프롬프트 칸, 판단 과정(단계마다 한 줄), 연관성 높은 활동 ── */
  #ai-q { display: block; width: 100%; padding: 10px 12px; font: inherit; font-size: .95rem; line-height: 1.5;
          resize: vertical; color: var(--text); background: #fff; border: 1px solid var(--line-strong); border-radius: .35rem; }
  #ai-q:focus { outline: 2px solid #4e73df40; border-color: var(--primary); }
  .examples { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; font-size: .8rem; }
  #ai-state { font-size: .85rem; }
  .ai-head { margin: 18px 0 0; font-size: .85rem; font-weight: 700; color: var(--ink); }
  /* Qwen 이 고른 '요청이 묻는 분류' 와 활동마다의 판단 */
  .ai-needs { margin: 14px 0 0; padding: 10px 14px; border: 1px solid #f6c343; border-radius: .35rem; background: #fffbea; }
  .ai-needs h3 { margin: 0 0 6px; font-size: .85rem; color: #8a5a00; }
  .ai-needs .tags { margin: 4px 0 0; }
  .fit { display: inline-block; margin-right: 6px; padding: 0 8px; border-radius: 99px; font-size: .75rem; font-weight: 700; }
  .fit-높음 { background: #e3f6ee; color: var(--ok); }
  .fit-보통 { background: #e8f0fe; color: var(--primary-dark); }
  .fit-낮음, .fit-무관 { background: var(--soft); color: var(--muted); }
  .ai-reason { display: block; margin-top: 4px; font-size: .85rem; color: var(--ink); }
  .ai-results { list-style: none; margin: 6px 0 0; padding: 0; }
  .ai-results li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr) auto; align-items: center; gap: 4px 16px;
                   padding: 12px 0; border-top: 1px solid var(--line); }
  .ai-results li.below { opacity: .6; }
  .ai-acts { display: grid; gap: 6px; justify-items: stretch; }
  .pull-btn { justify-content: center; }
  .pull-btn.coached { animation: coach-ring 1.8s ease-out infinite; }
  .pull { grid-column: 1 / -1; margin-top: 6px; padding: 12px 14px; border: 1px solid var(--line-strong); border-left: 4px solid var(--primary);
          border-radius: .4rem; background: var(--page); animation: pull-in .35s ease both; }
  .pull b { display: block; margin-bottom: 6px; color: var(--primary); }
  .pull pre { margin: 0 0 8px; font: inherit; font-size: .88rem; line-height: 1.6; white-space: pre-wrap; word-break: keep-all; color: var(--ink); }
  @keyframes pull-in { from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: none; } }
  @media (prefers-reduced-motion: reduce) { .pull, .pull-btn.coached { animation: none; } }
  .ai-score b { display: block; font-size: 1.15rem; font-weight: 800; color: var(--ink); }
  .ai-score .meter-bar { margin-top: 4px; }
  .ai-main .name { display: block; font-weight: 800; color: var(--ink); overflow-wrap: anywhere; }
  .ai-main .when, .ai-main .why { display: block; font-size: .8rem; color: var(--muted); }
  .ai-main .why { margin-top: 4px; color: var(--text); overflow-wrap: anywhere; }
  .ai-main p { margin: 6px 0 0; font-size: .85rem; }
  @media (max-width: 575px) {
    .ai-results li { grid-template-columns: 4rem minmax(0, 1fr); }
    .ai-results li > button { grid-column: 2; justify-self: start; }
  }
  @media (prefers-reduced-motion: reduce) {
    .view:not([hidden]) { animation-duration: .01s; }
  }

  /* 파일을 등록(업로드·분석)하는 동안 화면 아래를 걸어가는 곰돌이들 */
  #bear-walk { position: fixed; z-index: 30; left: 0; right: 0; bottom: 0; height: 152px;
    overflow: hidden; pointer-events: none; opacity: 0; transition: opacity .4s; }
  #bear-walk.on { opacity: 1; }
  #bear-walk img { position: absolute; bottom: 0; left: 0; width: 289px; height: 152px;
    transform: translateX(-289px); will-change: transform; }   /* 위치는 등록 진행에 맞춰 JS 가 옮긴다 */
  @media (prefers-reduced-motion: reduce) {   /* 애니메이션 줄이기: 걸어가지 않고 오른쪽 아래에 서 있기 */
    #bear-walk img { left: auto; right: 1rem; transform: none; }
  }
</style>
</head>
<body>
<nav id="side" aria-label="주 메뉴">
  <div class="side-in">
    <a class="brand" id="brand" href="#page-top" aria-label="활동 기록 워크플로우 화면으로">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/></svg>
      <span class="brand-text">활동 기록</span>
    </a>
    <hr class="tight">
    <a class="nav-link on" id="go-home" href="#page-top" aria-current="page">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>
      <span>워크플로우</span>
    </a>
    <hr>
    <div class="side-head">기록</div>
    <a class="nav-link" id="nav-upload" href="#upload">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V5M7 10l5-5 5 5M5 19h14"/></svg>
      <span>파일 등록</span>
    </a>
    <button type="button" class="nav-link nav-parent" id="nav-search" aria-expanded="false" aria-controls="nav-search-sub">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg>
      <span>상세 AI 검색</span>
      <svg class="i caret" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10l5 5 5-5"/></svg>
    </button>
    <div class="nav-sub" id="nav-search-sub" hidden>
      <a class="nav-link" id="nav-search-ai" href="#search-ai"><span>AI 기반 검색</span></a>
      <a class="nav-link" id="nav-search-kw" href="#search-kw"><span>키워드 기반 검색</span></a>
    </div>
    <a class="nav-link" href="#card-timeline">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3v18M11 7h9M11 16h9"/><circle cx="6" cy="7" r="2" fill="currentColor"/><circle cx="6" cy="16" r="2" fill="currentColor"/></svg>
      <span>활동 타임라인 · 달력</span>
    </a>
    <hr>
    <div class="side-head">내보내기</div>
    <button type="button" class="nav-link" id="side-save" disabled>
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7 11l5 5 5-5M5 20h14"/></svg>
      <span>이미지로 저장</span>
    </button>
    <hr>
    <div class="side-foot">
      <button type="button" id="side-toggle" aria-label="메뉴 닫기">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 14l5-5 5 5"/></svg>
      </button>
    </div>
  </div>
</nav>

<div id="main">
  <header class="topbar" id="page-top">
    <button type="button" id="menu-btn" aria-label="메뉴 열기" aria-expanded="false" aria-controls="side">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
    </button>
    <a class="knu-logo" href="#" aria-label="강원대학교 · 메인 화면으로">
      <img src="/static/knu-logo.png" alt="강원대학교 KANGWON NATIONAL UNIVERSITY" width="277" height="58">
    </a>
    <button type="button" id="bell" aria-label="다가오는 일정 보기">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 17V11a6 6 0 0 1 12 0v6l2 2H4z"/><path d="M10 22h4"/></svg>
      <span id="bell-count" hidden></span>
    </button>
    <div class="top-right" id="today"></div>
    <form class="q" id="q-form" role="search">
      <input type="search" id="q" autocomplete="off" aria-label="기록 검색"
             placeholder="기록 검색 (제목 · 분류 · 메모 · 파일 이름)">
      <button type="submit" aria-label="검색 결과를 타임라인에서 보기">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>
      </button>
    </form>
  </header>

  <main class="page">
   <div class="view" id="view-home">
    <h1 class="sr-only">대시보드</h1>

    <!-- 숫자 카드 4개 -->
    <section class="grid" aria-label="요약">
      <div class="card stat t-primary c3">
        <div class="stat-main">
          <div class="stat-label">전체 기록</div>
          <div class="stat-value" id="s-total">–</div>
          <div class="stat-note" id="s-total-note"></div>
        </div>
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>
      </div>
      <div class="card stat t-success c3">
        <div class="stat-main">
          <div class="stat-label">진행 중 · 예정</div>
          <div class="stat-value" id="s-active">–</div>
          <div class="stat-note" id="s-active-note"></div>
        </div>
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>
      </div>
      <div class="card stat t-info c3">
        <div class="stat-main">
          <div class="stat-label">완료율</div>
          <div class="stat-line">
            <div class="stat-value" id="s-done">–</div>
            <div class="stat-bar" aria-hidden="true"><i id="s-done-bar"></i></div>
          </div>
          <div class="stat-note" id="s-done-note"></div>
        </div>
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7l2 2 3-4M4 16l2 2 3-4M13 7h7M13 16h7"/></svg>
      </div>
      <div class="card stat t-warning c3">
        <div class="stat-main">
          <div class="stat-label">등록한 파일</div>
          <div class="stat-value" id="s-files">–</div>
          <div class="stat-note" id="s-files-note"></div>
        </div>
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/></svg>
      </div>
    </section>

    <!-- 활동 유형 · 최근 AI 검색: 처음 보이는 화면에 -->
    <div class="grid">
      <section class="card c6" aria-labelledby="h-m-types">
        <div class="card-head"><h2 id="h-m-types">활동 유형</h2></div>
        <div class="card-body">
          <p class="sub">전체 기록 가운데 그 유형이 붙은 기록 수 (한 기록에 여러 유형이 붙을 수 있습니다)</p>
          <ul class="meters" id="m-types"></ul>
          <p class="more" id="m-types-more"></p>
        </div>
      </section>
      <section class="card c6 last-ask" id="card-last-ask" aria-labelledby="h-last-ask">
        <div class="card-head"><h2 id="h-last-ask">최근 AI 검색</h2></div>
        <div class="card-body" id="last-ask"></div>
      </section>
    </div>

    <!-- 그래프 두 개: 아래로 내리면 보인다 -->
    <div class="grid">
      <section class="card c8" aria-labelledby="h-trend">
        <div class="card-head">
          <h2 id="h-trend">월별 활동</h2>
          <button type="button" id="trend-view" class="plain">표로 보기</button>
        </div>
        <div class="card-body">
          <p class="sub" id="trend-sub"></p>
          <div class="viz" id="trend-box">
            <div id="trend-chart"><svg id="trend" tabindex="0" role="img" aria-label="월별 활동 그래프"></svg></div>
            <div class="tip" id="trend-tip" aria-live="polite" hidden></div>
            <div id="trend-table" hidden></div>
          </div>
        </div>
      </section>
      <section class="card c4" aria-labelledby="h-donut">
        <div class="card-head"><h2 id="h-donut">진행 상태</h2></div>
        <div class="card-body">
          <p class="sub">오늘 날짜를 기준으로 나눈 전체 기록</p>
          <div class="viz donut-wrap" id="donut-box">
            <svg id="donut" viewBox="0 0 200 200" role="group" aria-label="진행 상태 도넛 그래프"></svg>
            <div class="tip" id="donut-tip" hidden></div>
            <ul class="legend" id="donut-legend" aria-label="진행 상태별 기록 수"></ul>
          </div>
        </div>
      </section>
    </div>

    <!-- 직업기초능력과 다가오는 일정 -->
    <div class="grid">
      <div class="stack c6">
        <section class="card" aria-labelledby="h-m-ncs">
          <div class="card-head"><h2 id="h-m-ncs">직업기초능력</h2></div>
          <div class="card-body">
            <p class="sub">전체 기록 가운데 그 영역의 능력이 붙은 기록 수 · 아래 작은 글씨는 하위능력별 기록 수</p>
            <ul class="meters" id="m-ncs"></ul>
            <p class="more" id="m-ncs-more"></p>
          </div>
        </section>
      </div>
      <div class="stack c6">
      <section class="card" id="card-soon" aria-labelledby="h-soon">
        <div class="card-head"><h2 id="h-soon">다가오는 일정 <span id="soon-count"></span></h2></div>
        <div class="card-body">
          <p class="sub">아직 오지 않은 신청 시작 · 신청 마감 · 프로그램 시작 날짜 (가까운 순, 전체 기록 기준)</p>
          <ul class="soon" id="soon"></ul>
          <p class="more" id="soon-more"></p>
        </div>
      </section>
      </div>
    </div>

    <div class="grid">
      <section class="card c12" id="card-timeline" aria-labelledby="h-timeline">
        <div class="card-head">
          <h2 id="h-timeline">활동 타임라인 <span id="count"></span></h2>
          <div class="head-acts">
            <div class="seg" role="group" aria-label="보기 방식">
              <button type="button" id="tl-mode-list" aria-pressed="true">목록</button>
              <button type="button" id="tl-mode-cal" aria-pressed="false">달력</button>
            </div>
            <button type="button" id="fav-only" class="plain fav-only" aria-pressed="false">★ 관심만 보기</button>
            <button type="button" id="save-image-2" class="plain" disabled>이미지로 저장</button>
            <button type="button" class="btn" id="cal-add" hidden>+ 일정 추가</button>
          </div>
        </div>
        <div class="card-body">
          <div class="tl" id="list"></div>
          <!-- 달력: 활동의 진행 기간 · 신청 날짜와 직접 적은 일정을 한 달 단위로 본다 -->
          <div id="tl-cal" hidden>
            <div class="cal-top">
              <div class="cal-nav">
                <button type="button" class="plain" id="cal-prev" aria-label="이전 달">‹</button>
                <h3 id="cal-title" aria-live="polite"></h3>
                <button type="button" class="plain" id="cal-next" aria-label="다음 달">›</button>
                <button type="button" class="plain" id="cal-today">오늘</button>
              </div>
              <p class="cal-legend">
                <span><i style="background:var(--series-1)"></i>활동 진행 기간</span>
                <span><i style="background:#e0a800"></i>관심 활동</span>
                <span><i style="background:var(--series-3)"></i>내 일정</span>
                <span><i style="background:#fdecea;border:1px solid var(--bad)"></i>신청 마감</span>
                <span><i style="background:#e8f0fe;border:1px solid var(--primary)"></i>신청 시작</span>
                <span>· 빈 칸을 누르면 그날에 일정을 추가합니다</span>
              </p>
            </div>
            <div class="cal" id="cal"></div>
          </div>
        </div>
      </section>
    </div>
   </div>

   <!-- 파일 등록 화면: 왼쪽에 등록 카드, 오른쪽에 활동 타임라인 (등록하면 바로 보인다) -->
   <div class="view" id="view-upload" hidden>
    <div class="page-head">
      <h1>파일 등록</h1>
      <button type="button" class="btn back-home">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/><path d="M10 20v-6h4v6"/></svg>
        홈 화면으로
      </button>
    </div>
    <div class="grid">
      <section class="card c4" id="card-upload" aria-labelledby="h-upload">
        <div class="card-head"><h2 id="h-upload">파일 등록</h2></div>
        <div class="card-body">
          <label id="drop">
            <input type="file" id="pick" multiple accept=".pdf,.docx,.pptx,.hwp,.hwpx,.txt,.md,.csv,image/*">
            <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V5M7 10l5-5 5 5M5 19h14"/></svg>
            <strong>여기에 파일을 끌어다 놓으세요</strong>
          </label>
          <div class="coach coach-up" id="coach-up" role="note" aria-live="polite" hidden></div>

          <ul id="pending" aria-label="올릴 파일"></ul>
          <p id="note"></p>
          <label class="memo">
            <span>메모 <i>(선택)</i></span>
            <textarea id="memo" rows="3" maxlength="__MEMO_MAX__"
                      placeholder="이 기록에 남길 메모를 적어 두세요. 예: 내가 맡은 역할, 배운 점, 나중에 자기소개서에 쓸 내용"></textarea>
          </label>
          <div class="actions">
            <button type="button" id="register" class="btn" disabled>등록</button>
            <button type="button" id="clear" class="plain" disabled>모두 빼기</button>
          </div>
          <div class="coach coach-reg" id="coach-reg" role="note" aria-live="polite" hidden>
            <span class="coach-step">사용법 안내 · 3단계</span>
            <b>이제 '등록'을 눌러 보세요</b>
            <span id="coach-reg-text"></span>
            <button type="button" class="coach-skip">안내 건너뛰기</button>
          </div>
          <p id="ai-status" class="ai-status" role="status" hidden></p>
          <ul id="log"></ul>
        </div>
      </section>
      <section class="card c8" id="card-u-timeline" aria-labelledby="h-u-timeline">
        <div class="card-head">
          <h2 id="h-u-timeline">활동 타임라인 <span id="u-count"></span></h2>
          <button type="button" id="save-image-4" class="plain" disabled>이미지로 저장</button>
        </div>
        <div class="card-body">
          <div class="tl" id="u-list"></div>
        </div>
      </section>
    </div>
   </div>

   <!-- 상세검색 화면: AI 분류기 + 조건으로 고르기 + 검색 결과 -->
   <div class="view" id="view-search" hidden>
    <div class="page-head">
      <h1 id="search-title">상세검색</h1>
      <div class="head-acts">
        <button type="button" class="btn" id="to-search-kw" hidden>
          <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg>
          키워드 기반 검색
        </button>
        <button type="button" class="btn" id="to-search-ai" hidden>
          <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.8 4.6L18.5 9l-4.7 1.6L12 15l-1.8-4.4L5.5 9l4.7-1.4z"/></svg>
          AI 기반 검색
        </button>
      <button type="button" class="btn back-home">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/><path d="M10 20v-6h4v6"/></svg>
        홈 화면으로
      </button>
      </div>
    </div>

    <div class="grid ai-part">
      <section class="card c12" id="card-ai" aria-labelledby="h-ai">
        <div class="card-head">
          <h2 id="h-ai">AI 분류기 <span>AI가 질문을 이해하고, 필요한 활동 기록만 골라 줍니다</span></h2>
        </div>
        <div class="card-body">
          <form id="ai-form">
            <textarea id="ai-q" rows="3" maxlength="__ASK_MAX__" aria-label="AI 분류기 프롬프트"
                      placeholder="예: 팀원과 협업하여 문제를 해결한 경험을 서술하시오"></textarea>
            <div class="examples">
              <i>예시</i>
              <button type="button" class="plain example">팀원과 협업하여 문제를 해결한 경험</button>
              <button type="button" class="plain example">창의적인 아이디어로 결과물을 만든 경험</button>
              <button type="button" class="plain example">리더십을 발휘한 경험</button>
            </div>
            <div class="actions">
              <button type="submit" id="ai-run" class="btn">분류하기</button>
              <span id="ai-state" role="status"></span>
            </div>
          </form>
          <div class="coach" id="coach-ask" role="note" aria-live="polite" hidden></div>
          <div class="coach" id="coach-res" role="note" aria-live="polite" hidden></div>
          <div class="ai-needs" id="ai-needs" hidden></div>
          <p class="ai-head" id="ai-head" hidden></p>
          <ol class="ai-results" id="ai-results" hidden></ol>
        </div>
      </section>
    </div>

    <!-- 상세검색: 아래 '검색 결과' 에 보일 기록을 고른다 -->
    <div class="grid kw-part">
      <section class="card c12" id="card-search" aria-labelledby="h-search">
        <div class="card-head"><h2 id="h-search">상세검색</h2></div>
        <div class="card-body flush search">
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
            <div class="shead" id="h-ncs">직업기초능력</div>
            <div class="sbody tree" id="f-ncs" role="group" aria-labelledby="h-ncs"></div>
          </div>
          <div class="sfoot">
            <i>같은 줄에서는 하나라도 맞으면, 줄끼리는 모두 맞아야 보입니다 · 위쪽 검색창의 낱말도 함께 적용됩니다</i>
            <div class="sfoot-btns">
              <span id="s-dirty" role="status"></span>
              <button type="button" id="reset" class="plain" disabled>검색 조건 지우기</button>
              <button type="button" id="run-search" class="btn">
                <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>
                검색
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>

    <div class="grid kw-part">
      <section class="card c12" id="card-results" aria-labelledby="h-results">
        <div class="card-head">
          <h2 id="h-results">검색 결과 <span id="s-count"></span></h2>
          <button type="button" id="save-image-3" class="plain" disabled>이미지로 저장</button>
        </div>
        <div class="card-body">
          <div class="tl" id="s-list"></div>
        </div>
      </section>
    </div>
   </div>
  </main>

  <dialog id="sched-dlg" aria-labelledby="sched-head">
    <form id="sched-form" novalidate>
      <h2 id="sched-head">일정 추가</h2>
      <label>제목 <input type="text" id="sched-title" maxlength="100" required></label>
      <div class="two">
        <label>날짜 <input type="date" id="sched-date" required></label>
        <label>끝 날짜 (여러 날이면) <input type="date" id="sched-end"></label>
      </div>
      <label>시간 (선택) <input type="time" id="sched-time"></label>
      <label>메모 (선택) <textarea id="sched-memo" rows="3" maxlength="__MEMO_MAX__"></textarea></label>
      <p id="sched-err" role="alert"></p>
      <div class="acts">
        <button type="button" class="plain del" id="sched-del">삭제</button>
        <span class="gap"></span>
        <button type="button" class="plain" id="sched-cancel">취소</button>
        <button type="submit" class="btn">저장</button>
      </div>
    </form>
  </dialog>

  <dialog id="cls-dlg" aria-labelledby="cls-head">
    <form id="cls-form" novalidate>
      <h2 id="cls-head">분류 직접 고르기</h2>
      <p class="cls-for" id="cls-for"></p>
      <p class="cls-legend"><span class="ai-mark" aria-hidden="true"></span> 점이 찍힌 것은 AI가 처음에 고른 분류입니다. 눌러서 켜고 끌 수 있습니다.</p>
      <fieldset><legend>활동 유형</legend><div class="cls-opts" id="cls-types"></div></fieldset>
      <fieldset><legend>직업기초능력</legend><div id="cls-ncs"></div></fieldset>
      <p id="cls-err" role="alert"></p>
      <div class="acts">
        <button type="button" class="plain" id="cls-reset">AI 분류로 되돌리기</button>
        <span class="gap"></span>
        <button type="button" class="plain" id="cls-cancel">취소</button>
        <button type="submit" class="btn">저장</button>
      </div>
    </form>
  </dialog>

  <!-- 하단 푸터: 마우스를 화면 맨 아래로 가져가면 부드럽게 올라온다 (터치 화면은 페이지 맨 아래에 그대로 보인다) -->
  <footer class="foot" id="site-foot">
    <strong class="foot-name">강원대학교 춘천캠퍼스</strong>
    <nav class="foot-links" aria-label="강원대학교 관련 사이트">
      <a href="https://www.kangwon.ac.kr" target="_blank" rel="noopener">학교 홈페이지</a>
      <a href="https://kcloud.kangwon.ac.kr/login" target="_blank" rel="noopener">K-Cloud</a>
      <a href="https://sugang.kangwon.ac.kr" target="_blank" rel="noopener">수강신청</a>
      <a href="https://admission.kangwon.ac.kr" target="_blank" rel="noopener">입학안내</a>
    </nav>
    <p>(24341) 강원특별자치도 춘천시 강원대학길 1</p>
    <p>대표전화 033-250-6114 | 학사 문의 033-250-6012~7</p>
    <p>입학 문의 033-250-8828 | IT 문의 033-250-7119</p>
  </footer>
</div>
<!-- 시작 화면: 앱을 열면 먼저 보이고, '바로 시작하기' 를 누르면 대시보드로 들어간다 -->
<section id="intro" aria-labelledby="intro-title" hidden>
  <header class="intro-top">
    <img src="/static/knu-logo.png" alt="강원대학교 KANGWON NATIONAL UNIVERSITY" width="277" height="58">
    <button type="button" class="tour-btn" id="tour-btn">
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17.2v.1"/></svg>
      사용법 안내
    </button>
  </header>
  <div class="intro-main" id="intro-hero">
    <h1 id="intro-title">흩어진 활동 기록,<br>AI가 한눈에 정리해요</h1>
    <p>공고문, 감상문, 보고서를 올리기만 하면 분류부터 일정 알림까지 알아서 챙겨 드려요</p>
    <div class="intro-acts">
      <button type="button" class="intro-go" id="intro-start">시작하기</button>
      <div class="coach" id="coach-start" role="note" aria-live="polite" hidden>
        <span class="coach-step">사용법 안내 · 1단계</span>
        <b>여기서 시작해요</b>
        <span>'시작하기' 버튼을 눌러 보세요. 무엇을 할지 고르는 창이 열려요.</span>
        <button type="button" class="coach-skip">안내 건너뛰기</button>
      </div>
    </div>
  </div>
  <div class="intro-main" id="intro-pick" hidden>
    <h2 id="pick-title">무엇을 할까요?</h2>
    <div class="pick-box" role="group" aria-labelledby="pick-title">
      <button type="button" class="pick" data-go="home">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>
        <strong>워크플로우</strong>
        <span>전체 일정과 활동을 한눈에 봐요</span>
      </button>
      <button type="button" class="pick" data-go="upload">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V5M7 10l5-5 5 5M5 19h14"/></svg>
        <strong>AI 분류</strong>
        <span>파일을 올리면 AI가 알아서 분류해요</span>
      </button>
      <button type="button" class="pick" data-next="intro-find">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>
        <strong>포트폴리오 검색</strong>
        <span>AI나 키워드로 활동 기록을 찾아요</span>
      </button>
    </div>
    <div class="coach-row">
      <div class="coach" id="coach-flow" role="note" aria-live="polite" hidden>
        <span class="coach-step">사용법 안내 · 마지막</span>
        <b>'워크플로우'를 눌러 보세요</b>
        <span>전체 일정과 활동을 한눈에 보는 화면이에요. 누르면 안내가 끝나요.</span>
        <button type="button" class="coach-skip">안내 건너뛰기</button>
      </div>
      <div class="coach" id="coach-pick" role="note" aria-live="polite" hidden>
        <span class="coach-step">사용법 안내 · 2단계</span>
        <b>먼저 활동 자료를 올려 봐요</b>
        <span>'AI 분류'를 눌러 보세요. 공고문이나 보고서를 올리면 AI가 활동 유형과 직업기초능력, 일정을 알아서 정리해요.</span>
        <button type="button" class="coach-skip">안내 건너뛰기</button>
      </div>
      <div class="coach" id="coach-find" role="note" aria-live="polite" hidden>
        <span class="coach-step">사용법 안내 · 4단계</span>
        <b>정리한 활동을 찾아봐요</b>
        <span>'포트폴리오 검색'을 눌러 보세요. AI에게 물어보거나 키워드로 방금 정리한 활동을 찾을 수 있어요.</span>
        <button type="button" class="coach-skip">안내 건너뛰기</button>
      </div>
    </div>
    <button type="button" class="pick-back" data-back="intro-hero">← 처음으로</button>
  </div>
  <div class="intro-main" id="intro-find" hidden>
    <h2 id="find-title">어떻게 찾을까요?</h2>
    <div class="pick-box two" role="group" aria-labelledby="find-title">
      <button type="button" class="pick" data-go="search-ai">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.8 4.6L18.5 9l-4.7 1.6L12 15l-1.8-4.4L5.5 9l4.7-1.4z"/><path d="M18 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/></svg>
        <strong>AI 기반 검색</strong>
        <span>"리더십을 보여 준 경험" 처럼 질문하면 AI가 맞는 기록을 골라 줘요</span>
      </button>
      <button type="button" class="pick" data-go="search-kw">
        <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg>
        <strong>키워드 기반 검색</strong>
        <span>단어 · 날짜 · 분류를 골라 딱 맞는 기록만 찾아요</span>
      </button>
    </div>
    <div class="coach-row two">
      <div class="coach" id="coach-ai" role="note" aria-live="polite" hidden>
        <span class="coach-step">사용법 안내 · 5단계</span>
        <b>'AI 기반 검색'을 눌러 보세요</b>
        <span>자기소개서 문항처럼 물어보면 AI가 내 기록 가운데 맞는 활동을 골라 줘요. 다음 화면에서 쓰는 법을 알려 드릴게요.</span>
        <button type="button" class="coach-skip">안내 건너뛰기</button>
      </div>
    </div>
    <button type="button" class="pick-back" data-back="intro-pick">← 이전으로</button>
  </div>
</section>
<!-- 화면 양쪽 아래: 지금 화면의 앞뒤 화면으로 넘어가는 버튼 (워크플로우 · AI 분류 · 포트폴리오 검색 을 돌아가며) -->
<nav id="flip" aria-label="다른 화면으로 이동">
  <button type="button" class="flip prev" id="flip-prev">
    <span class="arr" aria-hidden="true">←</span><span class="flip-ico" aria-hidden="true"></span>
    <span class="flip-txt"><small>이전 화면</small><b></b></span>
  </button>
  <button type="button" class="flip next" id="flip-next">
    <span class="flip-txt"><small>다음 화면</small><b></b></span>
    <span class="flip-ico" aria-hidden="true"></span><span class="arr" aria-hidden="true">→</span>
  </button>
</nav>
<div id="toasts" role="status" aria-live="polite"></div>
<div id="bear-walk" aria-hidden="true"><img src="/static/bear-walk.webp" alt=""></div>

<script>
const MAX_MB = __MAX_MB__;
const MEMO_MAX = __MEMO_MAX__;   // 메모 최대 글자 수
const $ = id => document.getElementById(id);
const drop = $('drop'), pick = $('pick'), log = $('log'), list = $('list');
// 타임라인 그림 저장 버튼들: 제목 옆 · 타임라인 카드 · 파일 등록 화면의 타임라인 · 왼쪽 메뉴
const SAVE_BUTTONS = ['save-image-2', 'save-image-4', 'side-save'];
const calm = window.matchMedia('(prefers-reduced-motion: reduce)');   // '애니메이션 줄이기' 를 켰는지
const goTo = id => $(id).scrollIntoView({ behavior: calm.matches ? 'auto' : 'smooth', block: 'start' });

// 놓는 곳이 빗나가도 브라우저가 파일을 열어 버리지 않게
['dragover', 'drop'].forEach(ev => window.addEventListener(ev, e => e.preventDefault()));
drop.addEventListener('dragover', () => drop.classList.add('over'));
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', e => { drop.classList.remove('over'); stage([...e.dataTransfer.files]); });
pick.addEventListener('change', () => { stage([...pick.files]); pick.value = ''; });
$('register').addEventListener('click', register);
$('clear').addEventListener('click', () => { pending = []; renderPending(); });
// 여러 파일은 언제나 AI가 내용을 보고 같은 활동끼리 묶는다 (공고문 + 감상문은 한 기록, 다른 활동은 따로)
const BUNDLE = 'auto';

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
  const n = pending.length, mode = BUNDLE;
  $('register').disabled = busy || !n;
  $('register').textContent = busy ? '등록 중…' : n ? `등록 (${n}개)` : '등록';
  $('clear').disabled = !n;
  $('note').textContent =
    !n ? (busy ? '' : '파일을 올리면 여기에 모입니다. 다 모은 뒤 등록을 누르세요.')
    : n === 1 ? '등록을 누르면 저장됩니다. 파일을 더 올려서 묶을 수도 있습니다.'
    : mode === 'one' ? `등록을 누르면 파일 ${n}개가 기록 1건으로 저장됩니다. 제목은 맨 위 파일에서 가져옵니다.`
    : mode === 'auto' ? `등록을 누르면 AI가 파일 ${n}개를 읽고, 같은 활동(예: 공고문 + 감상문)끼리는 묶고 다른 활동은 따로 기록합니다.`
    : `등록을 누르면 파일 ${n}개가 각각 따로 기록됩니다.`;
  if (tourReady) renderTour();   // 사용법 안내: 파일을 올려 두면 '등록' 버튼을 가리킨다
}

// 등록 진행을 보여 주는 곰돌이. 보낸 요청 수만큼 화면을 나눠 앞으로 가고,
// 요청 하나가 오래 걸리면 다음 칸 앞에서 점점 느려지며 기다린다. 다 끝나면 빠르게 화면 밖으로 나간다
const bear = {
  W: 289,   // 곰돌이 그림 너비(px)
  x: 0, done: 0, total: 1, stepAt: 0, last: 0, leaving: false, raf: 0,
  get box() { return $('bear-walk'); },
  start(total) {
    Object.assign(this, { total: Math.max(1, total), done: 0, leaving: false, x: -this.W });
    this.box.classList.add('on');
    if (calm.matches) return;   // 애니메이션 줄이기: 오른쪽 아래에 서 있기만
    this.stepAt = this.last = performance.now();
    this.place();
    cancelAnimationFrame(this.raf);
    this.raf = requestAnimationFrame(t => this.tick(t));
  },
  step(done) { this.done = done; this.stepAt = performance.now(); },
  finish() {
    if (calm.matches) { this.box.classList.remove('on'); return; }
    this.leaving = true;
  },
  place() { this.box.firstElementChild.style.transform = `translateX(${this.x}px)`; },
  tick(now) {
    const dt = Math.min(64, now - this.last);
    this.last = now;
    const end = innerWidth - this.W;   // 진행 100% 면 곰돌이들이 오른쪽 끝에 닿는다
    if (this.leaving) {
      this.x += dt * 2.2;   // 초당 약 2200px 로 달려 나감
      if (this.x >= innerWidth) {
        this.box.classList.remove('on');
        this.place();
        return;
      }
    } else {
      // 지금 요청 안에서의 진행: 처음엔 빠르게, 오래 걸리면 다음 칸의 90% 앞에서 기다림
      const part = 0.9 * (1 - Math.exp(-(now - this.stepAt) / 1500));
      const target = -this.W * 0.4 + (end + this.W * 0.4) * (this.done + part) / this.total;
      this.x += (target - this.x) * Math.min(1, dt / 120);   // 목표 자리로 빠르게 따라감
    }
    this.place();
    this.raf = requestAnimationFrame(t => this.tick(t));
  },
};

// 등록 버튼: 모아 둔 파일을 서버로 보낸다. 서버는 요청 하나를 기록 1건으로 저장하므로
// 묶음이면 전부 한 요청으로, 아니면 파일마다 따로 보낸다
async function register() {
  if (busy || !pending.length) return;
  if (tour === 'upload') return demoRegister();   // 사용법 안내 중에는 실제로 저장하지 않고 예시로 보여 준다
  const files = pending;
  pending = [];
  busy = true;
  renderPending();
  // auto · one 은 전부 한 요청으로 보낸다 (auto 는 서버가 내용을 보고 기록 여러 건으로 나눈다)
  const mode = BUNDLE;
  const groups = mode !== 'each' && files.length > 1 ? [files] : files.map(f => [f]);
  const memo = $('memo').value.trim();   // 따로 기록할 때는 같은 메모가 기록마다 들어간다
  const failed = [];
  bear.start(groups.length);   // 등록하는 동안 곰돌이가 진행에 맞춰 화면 아래를 걸어간다
  for (const [i, group] of groups.entries()) {
    bear.step(i);
    if (!(await send(group, memo, mode))) failed.push(...group);
  }
  busy = false;
  bear.finish();   // 끝나면 오른쪽으로 달려 나간다
  // 실패한 파일은 목록으로 되돌려, 문제 파일을 빼고 다시 등록할 수 있게 한다
  pending = [...failed.filter(f => !pending.some(p => p.name === f.name)), ...pending];
  // 전부 등록됐으면 메모 칸을 비운다 (실패가 있으면 다시 등록할 때 쓰도록 남겨 둔다)
  if (!failed.length && $('memo').value.trim() === memo) $('memo').value = '';
  renderPending();
}

// 파일 묶음 하나를 메모와 함께 보낸다. 서버가 기록 1건(mode=one) 또는 같은 활동끼리 나눈 여러 건(mode=auto)으로
// 저장한다. 하나라도 저장되면 true (저장되지 못한 파일은 아래 줄에 이유와 함께 알린다)
async function send(group, memo, mode) {
  const many = group.length > 1;
  const label = many ? `${group[0].name} 외 ${group.length - 1}개` + (mode === 'auto' ? '' : ' (묶음)') : group[0].name;
  const li = document.createElement('li');
  li.textContent = `${label} — ${many && mode === 'auto' ? '같은 활동끼리 나누고 분석하는 중…' : '분석 중…'}`;
  log.prepend(li);
  const note = (text, cls) => {   // li 바로 아래에 붙는 줄 (붙인 순서대로 아래로 쌓인다)
    const sub = document.createElement('li');
    sub.textContent = text;
    sub.className = cls;
    let at = li;
    while (at.nextElementSibling && at.nextElementSibling.dataset.of === label) at = at.nextElementSibling;
    sub.dataset.of = label;
    at.after(sub);
  };
  try {
    const size = group.reduce((sum, f) => sum + f.size, 0);
    if (size > MAX_MB * 1024 * 1024) throw new Error(`파일이 너무 큽니다 (한 번에 최대 ${MAX_MB}MB)`);
    const body = new FormData();
    group.forEach(f => body.append('file', f));
    if (memo) body.append('memo', memo);
    if (many) body.append('group', mode === 'auto' ? 'auto' : 'one');
    const res = await fetch('/api/upload', { method: 'POST', body });
    const data = await res.json();
    if (!res.ok) {
      for (const s of data.skipped || []) note(`└ ${s.file} — 빠짐: ${s.error}`, 'err');
      throw new Error(data.error);
    }
    const items = data.items || [data.item];
    if (tour === 'upload') setTour(data.pending ? 'wait' : 'found');   // 사용법 안내 3단계 → 정리 기다리기
    if (data.pending) {
      // 파일은 바로 저장됐고, AI 분류는 뒤에서 한다. 끝나면 알림(toast)으로 알려 준다
      li.textContent = `${label} — 등록했습니다. AI가 분류하는 중…`;
      li.className = 'ok';
      watchJob(items[0].pending, items.flatMap(filesOf));
    } else li.textContent = items.length > 1 ? `${label} — 서로 다른 활동 ${items.length}건으로 나눠 등록했습니다`
                                      : `${label} — 등록 완료: ${items[0].title}`;
    li.className = 'ok';
    const today = todayText();
    for (const item of items) {
      if (items.length > 1) {
        const files = Array.isArray(item.files) && item.files.length ? item.files : [item.file];
        note(`└ ${item.title} ← ${files.join(', ')}`, 'ok');
      }
      // 아직 오지 않은 날짜(신청 시작 · 신청 마감 · 프로그램 시작)를 알려 준다
      for (const e of upcomingOf(item, today)) note(`└ ${e.kind} ${e.day} (${dday(e.left)})`, items.length > 1 ? 'soon-note deep' : 'soon-note');
      fresh.add(item.file);
    }
    for (const s of data.skipped || []) note(`└ ${s.file} — 빠짐: ${s.error}`, 'err');
    for (const f of data.failed || []) note(`└ ${f.files.join(', ')} — 실패: ${f.error}`, 'err');
    const before = positions($('u-list'));   // 다시 그리기 전 기록들의 자리
    const beforeHeight = $('u-list').offsetHeight;   // 다시 그리기 전 타임라인 높이 (세로선 길이)
    await refresh();
    playInsert($('u-list'), before, items[0].file, beforeHeight);
    showFresh(items[0].file);
    return true;
  } catch (e) {
    li.textContent = `${label} — 실패: ${e.message}`;
    li.className = 'err';
    return false;
  }
}

// ── 사용법 안내용 예시 등록: 파일을 서버에 보내지 않고, 미리 준비한 분류 결과로 등록 · AI 분류 과정을 보여 준다.
//    예시 기록은 화면에만 있고, 안내가 끝나면(또는 건너뛰면) 지워진다 ──
const DEMO_FILE = '[예시] 2027 여름방학 해외 교육봉사단 모집 공고.pdf';
let demoRec = null;
function renderAllRecords() {
  renderDashboard();
  renderFilters();
  renderList();
  renderCalendar();
}
function demoStage() {
  stage([new File(['사용법 안내용 예시 파일'], DEMO_FILE, { type: 'application/pdf' })]);
}
async function demoRegister() {
  const files = pending;
  pending = [];
  busy = true;
  renderPending();
  const li = document.createElement('li');
  li.className = 'ok';
  li.textContent = `${files[0].name}${files.length > 1 ? ` 외 ${files.length - 1}개` : ''} — 등록했습니다. AI가 분류하는 중… `
                 + '(사용법 안내용 예시라 실제로 저장하지는 않아요)';
  log.prepend(li);
  demoRec = { file: '__demo__', demo: true, pending: 'demo', title: '[예시] 2027 여름방학 해외 교육봉사단',
              start: null, end: null, apply_start: null, apply_end: null, types: [], ncs: [], keywords: [] };
  records = [...records.filter(r => !r.demo), demoRec];
  fresh.add('__demo__');
  setTour('wait');
  renderAllRecords();
  checkJobs();   // 'AI 기반 포트폴리오 분류 중' 안내
  bear.start(1);
  await new Promise(done => setTimeout(done, calm.matches ? 500 : 3000));
  delete demoRec.pending;
  Object.assign(demoRec, {
    start: '2027-07-05', end: '2027-07-16', apply_start: '2027-01-04', apply_end: '2027-01-22',
    types: ['봉사활동', '공모전 및 대외활동'],
    ncs: ['의사표현능력', '팀웍능력', '국제감각'], keywords: ['해외봉사', '교육봉사', '글로벌'],
  });
  busy = false;
  bear.finish();
  li.textContent = `${files[0].name} — 등록 완료: ${demoRec.title} (예시)`;
  renderPending();
  renderAllRecords();
  checkJobs();   // 'AI 분류가 끝났어요' 알림, 사용법 안내 → 정리 끝
}
function clearDemoRec() {
  if (!demoRec) return;
  demoRec = null;
  records = records.filter(r => !r.demo);
  fresh.delete('__demo__');
  renderAllRecords();
}

// 기록에 딸린 파일 이름들 (묶음 기록이면 여러 개)
const filesOf = it => (Array.isArray(it.files) && it.files.length ? it.files : [it.file]);

async function remove(it) {
  if (it.demo) return clearDemoRec();   // 사용법 안내용 예시 기록은 화면에서만 지운다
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

// 이미 등록한 기록에 파일 더 넣기: 파일 목록 아래 버튼, 또는 펼친 상자에 끌어다 놓기
const adding = new Set();   // 지금 파일을 보내고 있는 기록들 (목록을 다시 그려도 두 번 누르지 못하게)
function addFilesButton(kids, it) {
  if (it.demo) return;   // 사용법 안내용 예시 기록은 서버에 없다
  const btn = add(kids, 'button');
  btn.type = 'button';
  btn.className = 'plain add-file';
  btn.setAttribute('aria-label', `${it.title} 기록에 파일 추가`);
  const paint = () => {
    btn.disabled = adding.has(it.file) || !!it.pending;
    btn.textContent = adding.has(it.file) ? '추가하는 중…' : '＋ 파일 추가';
    btn.title = it.pending ? 'AI 분류가 끝나면 추가할 수 있어요' : '이 상자에 파일을 끌어다 놓아도 됩니다';
  };
  paint();
  const input = document.createElement('input');
  input.type = 'file';
  input.multiple = true;
  input.accept = pick.accept;
  const send = async files => {
    if (btn.disabled || !files.length) return;
    adding.add(it.file);
    paint();
    try {
      if (files.reduce((sum, f) => sum + f.size, 0) > MAX_MB * 1024 * 1024) {
        throw new Error(`파일이 너무 큽니다 (한 번에 최대 ${MAX_MB}MB)`);
      }
      const body = new FormData();
      body.append('to', it.file);
      files.forEach(f => body.append('file', f));
      const res = await fetch('/api/add-files', { method: 'POST', body });
      const data = await res.json();
      const why = (data.skipped || []).map(s => `${s.file}: ${s.error}`).join('\\n');
      if (!res.ok) throw new Error(data.error + (why ? '\\n' + why : ''));
      opened.delete(it.file);
      opened.add(data.item.file);   // 파일이 늘면 기록의 구분 이름이 바뀐다. 펼친 상태는 그대로 둔다
      if (data.pending) watchJob(data.item.pending, filesOf(data.item));
      if (why) alert(`추가하지 못한 파일이 있습니다.\\n${why}`);
      adding.delete(it.file);
      await refresh();
    } catch (e) {
      alert(`파일을 추가하지 못했습니다: ${e.message}`);
    } finally {
      adding.delete(it.file);
      paint();
    }
  };
  btn.addEventListener('click', () => input.click());
  input.addEventListener('change', () => { const files = [...input.files]; input.value = ''; send(files); });
  const canDrop = e => !btn.disabled && e.dataTransfer.types.includes('Files');
  kids.addEventListener('dragover', e => { if (canDrop(e)) kids.classList.add('over'); });
  kids.addEventListener('dragleave', e => { if (!kids.contains(e.relatedTarget)) kids.classList.remove('over'); });
  kids.addEventListener('drop', e => { kids.classList.remove('over'); if (canDrop(e)) send([...e.dataTransfer.files]); });
}

// AI 요약: 등록할 때는 돌리지 않고, 버튼을 누른 기록만 요약한다. 오래 걸리는 동안 메모 쓰기 등이
// 지워지지 않게, 끝나면 목록 전체가 아니라 이 칸만 다시 그린다
const summarizing = new Set();
function paintSummary(box, it) {
  box.replaceChildren();
  if (it.activity) {
    const p = add(box, 'p');
    p.className = 'tags';
    add(p, 'b', 'AI 요약');
    add(p, 'i', it.activity);
  }
  if (it.demo) return;
  const on = summarizing.has(it.file);
  const btn = add(box, 'button', on ? '요약하는 중…' : it.activity ? '✦ 다시 요약하기' : '✦ AI 요약');
  btn.type = 'button';
  // 아직 요약이 없으면 눈에 띄는 남색 버튼 + 설명, 이미 있으면 작은 '다시 요약하기'
  btn.className = it.activity && !on ? 'plain' : 'ai-btn';
  btn.disabled = on || !!it.pending;
  if (btn.className === 'ai-btn') {
    add(box, 'span', on ? '문서를 읽고 있어요. 그동안 다른 일을 해도 돼요'
                        : 'AI가 문서를 읽고 어떤 활동인지 한 문장으로 정리해 줘요 (30초쯤 걸려요)').className = 'ai-hint';
  }
  btn.title = it.pending ? 'AI 분류가 끝나면 요약할 수 있어요' : '문서를 읽고 한 문장으로 요약합니다. 시간이 조금 걸려요';
  btn.setAttribute('aria-label', `${it.title} ${btn.textContent}`);
  btn.addEventListener('click', () => summarize(it.file));
}
async function summarize(key) {
  const repaint = () => {
    const it = records.find(r => r.file === key);
    if (it) document.querySelectorAll('.ai-sum').forEach(box => { if (box.dataset.key === key) paintSummary(box, it); });
  };
  if (summarizing.has(key)) return;
  summarizing.add(key);
  repaint();
  try {
    const res = await fetch('/api/summarize', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                body: JSON.stringify({ file: key }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    const it = records.find(r => r.file === key);
    if (it) it.activity = data.activity;
  } catch (e) {
    alert(`요약하지 못했습니다: ${e.message}`);
  } finally {
    summarizing.delete(key);
    repaint();
  }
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

// 기록 이름 바꾸기: 줄의 제목 자리에 입력 칸을 띄운다. Enter 로 저장, Esc 로 취소
function renameForm(it, row, toggle, ren) {
  if (row.querySelector('.ren-form')) return;
  const form = document.createElement('form');
  form.className = 'ren-form';
  const input = add(form, 'input');
  input.type = 'text';
  input.maxLength = 100;
  input.value = it.title;
  input.required = true;
  input.setAttribute('aria-label', '새 기록 이름');
  const save = add(form, 'button', '저장');
  save.type = 'submit';
  save.className = 'plain';
  const cancel = add(form, 'button', '취소');
  cancel.type = 'button';
  cancel.className = 'plain';
  toggle.hidden = ren.hidden = true;
  toggle.after(form);
  const close = () => { form.remove(); toggle.hidden = ren.hidden = false; ren.focus(); };
  cancel.addEventListener('click', close);
  input.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const title = input.value.trim().split(' ').filter(Boolean).join(' ');
    if (!title) return input.focus();
    if (title === it.title) return close();
    if (it.demo) { it.title = title; renderAllRecords(); return; }   // 예시 기록: 화면에서만
    save.disabled = cancel.disabled = input.disabled = true;
    try {
      const res = await fetch('/api/title', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                              body: JSON.stringify({ file: it.file, title }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      it.title = data.title;
      it.renamed = true;
      renderAllRecords();   // 홈 · 달력 · 일정 등 이름이 보이는 곳을 모두 새로 그린다
    } catch (err) {
      alert(`이름을 바꾸지 못했습니다: ${err.message}`);
      save.disabled = cancel.disabled = input.disabled = false;
    }
  });
  input.focus();
  input.select();
}

// 기록 줄 앞에 붙는 아이콘 (고정된 그림이라 innerHTML 로 넣어도 안전)
const ICON = '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5" '
  + 'stroke-linecap="round" aria-hidden="true"><path d="M6 3.5h8M4.5 6.5h11"/><rect x="3.5" y="9.5" width="13" height="7" rx="2"/></svg>';
const opened = new Set();   // 펼쳐 둔 기록. 목록을 다시 그려도 펼친 상태를 유지한다
const fresh = new Set();    // 이번에 등록한 기록 (파일 등록 화면의 타임라인에서 표시한다)

// 파일 등록 화면에서 방금 등록한 기록이 보이는 곳으로 내려간다
function showFresh(file) {
  const rec = [...$('u-list').children].find(el => el.dataset.key === file);
  if (!rec || $('view-upload').hidden) return;
  rec.scrollIntoView({ behavior: calm.matches ? 'auto' : 'smooth', block: 'nearest' });
}

// 타임라인(box) 안 기록마다 세로 자리 (box 위쪽에서 얼마나 아래인지). 기록 이름으로 찾는다
function positions(box) {
  const top = box.getBoundingClientRect().top;
  const at = new Map();
  for (const el of box.children) if (el.dataset.key) at.set(el.dataset.key, el.getBoundingClientRect().top - top);
  return at;
}

// 새 기록이 날짜순 자리에 끼어드는 움직임.
// 다시 그린 뒤, 원래 있던 기록은 예전 자리에서 새 자리로 부드럽게 내려가고(한 칸씩 밀림),
// 새 기록은 비워진 자리에 오른쪽에서 왼쪽으로 미끄러져 들어온다
function playInsert(box, before, newKey, beforeHeight) {
  if (calm.matches || box.offsetParent === null) return;   // 애니메이션 줄이기를 켰거나 화면에 안 보이면 그냥 둔다
  const now = positions(box);
  // 세로선은 타임라인 상자 높이를 따라 그려지므로, 상자 높이를 예전 높이에서 새 높이로 늘려 선도 함께 늘어나게 한다
  const height = box.offsetHeight;
  if (beforeHeight && Math.abs(height - beforeHeight) >= 1) {
    box.style.transition = 'none';
    box.style.height = `${beforeHeight}px`;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      box.style.transition = 'height .45s cubic-bezier(.2, .7, .3, 1)';   // 기록들이 내려가는 움직임과 같은 속도
      box.style.height = `${height}px`;
      setTimeout(() => { box.style.height = ''; box.style.transition = ''; }, 500);
    }));
  }
  for (const el of box.children) {
    const key = el.dataset.key;
    if (!key) continue;
    if (key === newKey || !before.has(key)) {
      el.classList.add('arrive');
      el.addEventListener('animationend', () => el.classList.remove('arrive'), { once: true });
      continue;
    }
    const dy = before.get(key) - now.get(key);
    if (Math.abs(dy) < 1) continue;
    el.style.transition = 'none';
    el.style.transform = `translateY(${dy}px)`;   // 일단 예전 자리에 그려 두고
    requestAnimationFrame(() => requestAnimationFrame(() => {
      el.style.transition = 'transform .45s cubic-bezier(.2, .7, .3, 1)';
      el.style.transform = '';                     // 새 자리로 미끄러져 내려간다
      setTimeout(() => { el.style.transition = ''; }, 500);
    }));
  }
}

// 브라우저가 바로 그릴 수 있는 사진 파일인지 (미리보기에 씀)
const PHOTO_EXT = new Set(['jpg', 'jpeg', 'png', 'bmp', 'webp']);
const isPhoto = name => PHOTO_EXT.has(name.split('.').pop().toLowerCase());

// ── 검색: 위쪽 검색창(낱말) + 상세검색(기간 · 활동 유형 · 직업기초능력). 타임라인에 보일 기록을 고른다 ──
const OPTIONS = __OPTIONS__;   // 체크박스로 보여 줄 분류 이름 (extract_keywords.py 의 사전)
const FACETS = ['types', 'ncs'];   // 체크박스 줄: 활동 유형, 직업기초능력
let records = [];              // 서버에서 받은 전체 기록 (진행 날짜순)
const picked = { types: new Set(), ncs: new Set() };   // 체크해 둔 분류

const valuesOf = (it, key) => (Array.isArray(it[key]) ? it[key] : []);

// 직업기초능력: 하위능력 → 영역. 표에 없는 이름(예전 기록 등)은 '기타' 영역으로 모은다
const NCS_AREAS = OPTIONS.ncsAreas || {};
const AREA_OF = new Map(Object.entries(NCS_AREAS).flatMap(([area, subs]) => subs.map(s => [s, area])));
const areaOf = name => AREA_OF.get(name) || '기타';
// 하위능력 목록을 영역별로 묶는다 → [[영역, [하위능력…]], …] (영역 순서는 표 순서)
function ncsGroups(values) {
  const order = [...Object.keys(NCS_AREAS), '기타'];
  const groups = new Map();
  for (const v of values || []) {
    const area = areaOf(v);
    if (!groups.has(area)) groups.set(area, []);
    groups.get(area).push(v);
  }
  return [...groups].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
}
// 화면에 쓰는 글: '의사소통능력 (문서작성능력, 경청능력)'
const ncsText = values => ncsGroups(values).map(([area, subs]) => `${area} (${subs.join(', ')})`);
const openAreas = new Set();   // 상세검색에서 펼쳐 둔 직업기초능력 영역

// 지금 칸에 적혀 있거나 체크된 조건 (아직 적용 전일 수 있다)
function conditionsNow() {
  return {
    words: $('q').value.toLowerCase().split(' ').filter(Boolean),   // 띄어 쓴 낱말이 모두 들어 있는 기록을 찾는다
    from: $('from').value,
    to: $('to').value,
    types: [...picked.types].sort(),
    ncs: [...picked.ncs].sort(),
  };
}
const hasAny = c => !!(c.words.length || c.from || c.to || c.types.length || c.ncs.length);
let applied = conditionsNow();   // '검색' 을 눌러 실제로 적용한 조건. 검색 결과는 이것으로 고른다
const searching = () => hasAny(applied);

// 조건을 바꾸면 '검색을 눌러 주세요' 를 띄운다 (결과는 아직 그대로)
function markDirty() {
  const now = conditionsNow();
  const dirty = JSON.stringify(now) !== JSON.stringify(applied);
  $('s-dirty').textContent = dirty ? '조건이 바뀌었습니다. 검색을 눌러 주세요' : '';
  $('reset').disabled = !hasAny(now) && !hasAny(applied);
}

// 지금 조건을 적용하고, 검색 결과를 미끄러지듯 바꾼다
function runSearch() {
  applied = conditionsNow();
  markDirty();
  swapResults();
}

$('run-search').addEventListener('click', runSearch);
$('q').addEventListener('input', markDirty);
$('q-form').addEventListener('submit', e => {
  e.preventDefault();
  setView('search-kw');
  goTo('card-results');
  runSearch();
});
$('from').addEventListener('change', markDirty);
$('to').addEventListener('change', markDirty);
// 날짜 칸에서 Enter 를 누르면 바로 검색한다
for (const id of ['from', 'to']) {
  $(id).addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); runSearch(); } });
}
$('reset').addEventListener('click', () => {
  $('q').value = '';
  $('from').value = '';
  $('to').value = '';
  FACETS.forEach(key => picked[key].clear());
  renderFilters();
  runSearch();
});

// ── 검색 결과 바꾸기 ──
// 1) 지금 결과를 위에서부터 차례로 오른쪽으로 밀어 내보내고  2) 다 사라지면 새 결과를 그려
// 3) 위에서부터 차례로 왼쪽에서 미끄러져 들어오게 한다. '애니메이션 줄이기' 를 켰으면 바로 바꾼다
const STAGGER = 70;   // 줄마다 늦추는 시간(ms)
const STAGGER_MAX = 8;   // 이 줄 수까지만 늦춘다 (기록이 많아도 너무 오래 걸리지 않게)
let swapToken = 0;    // 바꾸는 도중에 또 누르면 앞의 것은 그만둔다
const wait = ms => new Promise(done => setTimeout(done, ms));

async function swapResults() {
  const box = $('s-list');
  const token = ++swapToken;
  const old = [...box.children];
  if (!calm.matches && old.length && !$('view-search').hidden) {
    box.classList.add('swapping');
    old.forEach((el, i) => {
      el.style.animationDelay = `${Math.min(i, STAGGER_MAX) * STAGGER}ms`;
      el.classList.remove('enter');
      el.classList.add('leave');
    });
    await wait(320 + Math.min(old.length - 1, STAGGER_MAX) * STAGGER + 60);
    if (token !== swapToken) return;
  }
  renderList();
  box.classList.remove('swapping');
  if (calm.matches) return;
  [...box.children].forEach((el, i) => {
    el.style.animationDelay = `${Math.min(i, STAGGER_MAX) * STAGGER}ms`;
    el.classList.add('enter');
    el.addEventListener('animationend', () => {   // 끝나면 움직임 표시를 지운다 (펼치기 등에 방해되지 않게)
      el.classList.remove('enter');
      el.style.animationDelay = '';
    }, { once: true });
  });
}

// 직업기초능력 체크박스: 영역마다 접고 펴는 줄 하나 + 그 아래 하위능력들.
// 영역 체크는 하위능력 전부를 한꺼번에 체크하고, 일부만 체크돼 있으면 '-' 로 보인다
function renderNcsTree(box, names, count) {
  for (const [area, subs] of ncsGroups(names)) {
    const wrap = add(box, 'div');
    wrap.className = 'tree-area';
    const head = add(wrap, 'div');
    head.className = 'tree-head';
    const caret = add(head, 'button');
    caret.type = 'button';
    caret.className = 'caret';
    caret.setAttribute('aria-label', `${area} 하위능력 펼치기`);
    const label = add(head, 'label');
    const all = add(label, 'input');
    all.type = 'checkbox';
    add(label, 'b', area);
    const n = records.filter(it => valuesOf(it, 'ncs').some(v => subs.includes(v))).length;
    add(label, 'i', `(${n})`);
    const kids = add(wrap, 'div');
    kids.className = 'checks tree-kids';
    const sync = () => {
      const k = subs.filter(s => picked.ncs.has(s)).length;
      all.checked = k === subs.length;
      all.indeterminate = k > 0 && k < subs.length;
    };
    const boxes = subs.map(name => {
      const l = add(kids, 'label');
      const check = add(l, 'input');
      check.type = 'checkbox';
      check.checked = picked.ncs.has(name);
      check.addEventListener('change', () => {
        if (check.checked) picked.ncs.add(name); else picked.ncs.delete(name);
        sync();
        markDirty();
      });
      add(l, 'span', name);
      add(l, 'i', `(${count.get(name) || 0})`);
      return check;
    });
    all.addEventListener('change', () => {
      for (const s of subs) if (all.checked) picked.ncs.add(s); else picked.ncs.delete(s);
      boxes.forEach(b => { b.checked = all.checked; });
      sync();
      markDirty();
    });
    sync();
    const open = on => {
      wrap.classList.toggle('open', on);
      kids.hidden = !on;
      caret.setAttribute('aria-expanded', String(on));
      if (on) openAreas.add(area); else openAreas.delete(area);
    };
    caret.addEventListener('click', () => open(kids.hidden));
    open(openAreas.has(area) || subs.some(s => picked.ncs.has(s)));   // 체크한 하위능력이 있으면 펼쳐 둔다
  }
}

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
    if (key === 'ncs') { renderNcsTree(box, names, count); continue; }
    for (const name of names) {
      const label = add(box, 'label');
      const check = add(label, 'input');
      check.type = 'checkbox';
      check.checked = picked[key].has(name);
      check.addEventListener('change', () => {
        if (check.checked) picked[key].add(name); else picked[key].delete(name);
        markDirty();
      });
      add(label, 'span', name);
      add(label, 'i', `(${count.get(name) || 0})`);
    }
  }
}

// 검색 조건에 맞는 기록인지. 같은 줄의 체크는 하나라도 맞으면 되고, 줄끼리는 모두 맞아야 한다
function matches(it) {
  const words = applied.words;
  if (words.length) {
    // 제목 · 내용 · 메모 · 파일 이름 · 분야(화면에는 안 보이는 키워드) · 활동 유형 · 직업기초능력 어디에든 낱말이 모두 들어 있어야 한다
    const hay = [it.title, it.program, it.memo, ...filesOf(it),
                 ...valuesOf(it, 'keywords'), ...valuesOf(it, 'types'), ...valuesOf(it, 'ncs'),
                 ...valuesOf(it, 'ncs').map(areaOf)]
      .filter(Boolean).join(' ').toLowerCase();
    if (!words.every(w => hay.includes(w))) return false;
  }
  const { from, to } = applied;
  if (from || to) {
    // 진행 기간이 검색 기간과 하루라도 겹치면 맞는 것으로 본다. 날짜를 못 찾은 기록은 뺀다
    if (!it.start) return false;
    if (from && (it.end || it.start) < from) return false;
    if (to && it.start > to) return false;
  }
  return FACETS.every(key => !applied[key].length || valuesOf(it, key).some(v => applied[key].includes(v)));
}

let shownJson = '';   // 마지막으로 그린 기록 (바뀐 게 없으면 다시 그리지 않아, 펼쳐 둔 기록이 접히지 않게)
async function refresh(force = true) {
  const text = await (await fetch('/api/items')).text();
  if (force || text !== shownJson) {
    shownJson = text;
    records = JSON.parse(text);
    if (demoRec) records.push(demoRec);   // 사용법 안내용 예시 기록은 서버에 없으니 화면에만 붙여 둔다
    renderDashboard();
    renderFilters();
    renderList();
    renderCalendar();
  }
  checkJobs();
}

// 파일 등록 칸 아래 안내: 분류하는 동안 'AI 기반 포트폴리오 분류 중', 끝나면 잠깐 '마쳤어요'
let aiStatusTimer = null;
function showAiStatus(n) {
  const box = $('ai-status');
  if (n) {
    clearTimeout(aiStatusTimer);
    box.hidden = false;
    box.className = 'ai-status run';
    box.replaceChildren();
    const txt = add(box, 'span');
    add(txt, 'b', `AI 기반 포트폴리오 분류 중… (${n}건)`);
    add(txt, 'small', '끝나면 알려 드릴게요. 그동안 다른 화면을 봐도 돼요');
  } else if (!box.hidden && box.classList.contains('run')) {
    box.className = 'ai-status done';
    box.textContent = '✓ AI 기반 포트폴리오 분류를 마쳤어요';
    aiStatusTimer = setTimeout(() => { box.hidden = true; }, 5000);
  }
}

// ── 뒤에서 하는 AI 분류: 끝날 때까지 몇 초마다 다시 불러오고, 끝나면 알려 준다 ──
const JOB_POLL_MS = 3000;
const jobs = new Map();   // 작업 번호 → 올린 파일 이름들
let jobTimer = null;
function watchJob(id, names) {
  if (id) jobs.set(id, names);
}
function checkJobs() {
  for (const r of records) {   // 새로 고침해서 들어와도, 분류 중인 기록이 끝나면 알려 준다
    if (r.pending) jobs.set(r.pending, [...new Set([...(jobs.get(r.pending) || []), ...filesOf(r)])]);
  }
  for (const [id, names] of jobs) {
    if (records.some(r => r.pending === id)) continue;
    jobs.delete(id);
    const done = records.filter(r => filesOf(r).some(n => names.includes(n)));
    done.forEach(r => fresh.add(r.file));
    const failed = done.filter(r => r.ai_error);
    if (!done.length) continue;
    toast({
      title: failed.length ? 'AI 분류를 하지 못한 기록이 있어요' : 'AI 분류가 끝났어요',
      body: done.length > 1 ? `서로 다른 활동 ${done.length}건으로 정리했어요: ${done.map(r => r.title).join(', ')}`
                            : `${done[0].title} — ${(done[0].types || []).join(', ') || '분류 없음'}`,
      file: done[0].file,
    });
  }
  showAiStatus(records.filter(r => r.pending).length);
  if (tour === 'wait' && !records.some(r => r.pending)) setTour('found');   // 사용법 안내: 정리가 끝났다
  clearTimeout(jobTimer);
  if (records.some(r => r.pending)) jobTimer = setTimeout(() => refresh(false).catch(() => {}), JOB_POLL_MS);
}

// ── 관심 활동 ──
let favOnly = localStorage.getItem('favOnly') === '1';   // 홈 화면 타임라인에 관심 활동만 보일지 (다음에 열어도 기억)
$('fav-only').addEventListener('click', () => {
  favOnly = !favOnly;
  localStorage.setItem('favOnly', favOnly ? '1' : '0');
  renderList();
  renderCalendar();
});

async function toggleFav(it, btn) {
  if (it.demo) { it.fav = !it.fav; renderList(); return; }   // 예시 기록: 화면에서만
  const on = !it.fav;
  // 맥이 아니면 알림을 브라우저가 띄우므로, 처음 관심 표시할 때 알림 허락을 받는다
  if (on && !nativeAlerts && 'Notification' in window && Notification.permission === 'default') Notification.requestPermission();
  btn.disabled = true;
  try {
    const res = await fetch('/api/fav', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                          body: JSON.stringify({ file: it.file, fav: on }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    if (on) it.fav = true; else delete it.fav;
    renderList();
    renderCalendar();
  } catch (e) {
    alert(`관심 표시를 바꾸지 못했습니다: ${e.message}`);
    btn.disabled = false;
  }
}

// ── 하단 푸터: 마우스가 화면 맨 아래(FOOT_ZONE px 안)에 오면 올라오고, 푸터에서 벗어나면 내려간다 ──
const FOOT_ZONE = 28;
const foot = $('site-foot');
document.addEventListener('mousemove', e => {
  const near = e.clientY >= window.innerHeight - FOOT_ZONE;
  if (near) foot.classList.add('show');
  else if (foot.classList.contains('show') && !foot.contains(e.target)) foot.classList.remove('show');
});
document.documentElement.addEventListener('mouseleave', e => {   // 창 위쪽 · 옆으로 나가면 내린다 (아래로 나가면 그대로)
  if (e.clientY < window.innerHeight - FOOT_ZONE) foot.classList.remove('show');
});

// ── 관심 프로그램 알림: 서버가 일주일 전 · 하루 전 · 12시간 전에 보낸 알림을 화면에도 띄운다 ──
// 맥에서는 서버가 알림 센터에 직접 띄우므로 화면 안에만 보여 주고, 다른 운영체제에서는 브라우저 알림도 띄운다
const ALERT_SHOW_MS = 15000;   // 화면 알림이 떠 있는 시간
let alertSeen = new Set(JSON.parse(localStorage.getItem('alertSeen') || 'null') || []);
let alertFirst = localStorage.getItem('alertSeen') === null;   // 처음 열었으면 지난 알림은 띄우지 않는다
let nativeAlerts = true;
function toast(a) {
  const box = add($('toasts'), 'div');
  box.className = 'toast';
  add(box, 'b', a.title);
  const close = add(box, 'button', '×');
  close.type = 'button';
  close.setAttribute('aria-label', '알림 닫기');
  close.addEventListener('click', () => box.remove());
  const body = add(box, 'span', a.body);
  body.addEventListener('click', () => {
    const it = records.find(r => r.file === a.file);
    if (it) showRecord(it);
    box.remove();
  });
  setTimeout(() => box.remove(), ALERT_SHOW_MS);
}
async function pollAlerts() {
  try {
    const data = await (await fetch('/api/alerts')).json();
    nativeAlerts = data.native;
    for (const a of data.alerts) {
      if (alertSeen.has(a.id)) continue;
      alertSeen.add(a.id);
      if (alertFirst && Date.now() - new Date(a.at).getTime() > 3600 * 1000) continue;   // 한 시간보다 오래된 건 건너뜀
      toast(a);
      if (!nativeAlerts && 'Notification' in window && Notification.permission === 'granted') {
        new Notification(a.title, { body: a.body });
      }
    }
    alertFirst = false;
    localStorage.setItem('alertSeen', JSON.stringify([...alertSeen].slice(-100)));
  } catch {
    // 서버가 잠깐 꺼져 있어도 다음 확인 때 다시 시도한다
  }
}
pollAlerts();
setInterval(pollAlerts, 60 * 1000);

// ── 달력 ──
let schedules = [];   // 직접 적은 일정 (schedules.json)
const pad2 = n => String(n).padStart(2, '0');
const ymd = d => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
let calMonth = (() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); })();   // 보고 있는 달의 1일
const CAL_LANES = 4;   // 한 주에 보여 줄 막대 줄 수. 넘치면 날짜 칸에 '+n개' 로 알린다

async function loadSchedules() {
  try {
    schedules = await (await fetch('/api/schedules')).json();
  } catch {
    schedules = [];
  }
  renderCalendar();
}

$('cal-prev').addEventListener('click', () => { calMonth = new Date(calMonth.getFullYear(), calMonth.getMonth() - 1, 1); renderCalendar(); });
$('cal-next').addEventListener('click', () => { calMonth = new Date(calMonth.getFullYear(), calMonth.getMonth() + 1, 1); renderCalendar(); });
$('cal-today').addEventListener('click', () => { const d = new Date(); calMonth = new Date(d.getFullYear(), d.getMonth(), 1); renderCalendar(); });

// 타임라인 카드의 보기 방식: 목록(세로 타임라인) 또는 달력. 다음에 열어도 기억한다
let tlMode = localStorage.getItem('tlMode') === 'cal' ? 'cal' : 'list';
let tlSlide = null;   // 지금 움직이는 중인 넘김. 빠르게 또 누르면 바로 끝내고(stop) 새로 시작
function setTlMode(mode, animate = false) {
  const before = tlMode;
  tlMode = mode;
  localStorage.setItem('tlMode', mode);
  const cal = mode === 'cal';
  if (tlSlide) tlSlide.stop();
  const from = cal ? $('list') : $('tl-cal'), to = cal ? $('tl-cal') : $('list');
  if (cal) renderCalendar();   // 넘기기 전에 달력을 그려 두어야 높이를 잴 수 있다
  if (animate && before !== mode && !calm.matches && !from.hidden) {
    slidePane(from, to, cal ? 1 : -1);
  } else {
    from.hidden = true;
    to.hidden = false;
  }
  $('save-image-2').hidden = cal;   // 이미지로 저장은 목록 보기에서만
  $('cal-add').hidden = !cal;
  $('tl-mode-list').setAttribute('aria-pressed', String(!cal));
  $('tl-mode-cal').setAttribute('aria-pressed', String(cal));
}

// 목록 ↔ 달력 넘기기. dir 1: 새 화면이 오른쪽에서 들어오고 옛 화면은 왼쪽으로 나간다 (-1 이면 반대).
// 옛 화면은 잠시 겹쳐 띄워 두고, 카드 높이도 두 화면 사이에서 부드럽게 바뀐다
function slidePane(from, to, dir) {
  const body = from.parentElement;
  const h0 = body.offsetHeight;
  const box = { top: from.offsetTop, left: from.offsetLeft, width: from.offsetWidth };
  Object.assign(from.style, { position: 'absolute', top: `${box.top}px`, left: `${box.left}px`, width: `${box.width}px` });
  to.hidden = false;
  const h1 = body.offsetHeight;
  body.style.position = 'relative';
  body.style.overflow = 'hidden';
  const opts = { duration: 420, easing: 'cubic-bezier(.22, .61, .36, 1)' };
  const anims = [
    from.animate([{ transform: 'translateX(0)', opacity: 1 }, { transform: `translateX(${-dir * 100}%)`, opacity: 0 }], opts),
    to.animate([{ transform: `translateX(${dir * 100}%)`, opacity: 0 }, { transform: 'translateX(0)', opacity: 1 }], opts),
    body.animate([{ height: `${h0}px` }, { height: `${h1}px` }], opts),
  ];
  // 끝나거나 중간에 멈출 때: 옛 화면을 숨기고 잠시 붙였던 모양을 뗀다
  const state = {
    stop() {
      if (tlSlide !== state) return;
      tlSlide = null;
      anims.forEach(a => a.cancel());
      from.hidden = true;
      from.style.cssText = '';
      body.style.position = body.style.overflow = '';
    },
  };
  tlSlide = state;
  anims[0].onfinish = () => state.stop();
  setTimeout(() => state.stop(), opts.duration + 150);   // 탭이 뒤로 가 애니메이션이 멈춰도 반드시 정리한다
}
$('tl-mode-list').addEventListener('click', () => setTlMode('list', true));
$('tl-mode-cal').addEventListener('click', () => setTlMode('cal', true));
$('cal-add').addEventListener('click', () => openSchedule(null, todayText()));

function renderCalendar() {
  const box = $('cal');
  if (!box) return;
  box.replaceChildren();
  const y = calMonth.getFullYear(), m = calMonth.getMonth();
  $('cal-title').textContent = `${y}년 ${m + 1}월`;
  const today = todayText();
  const acts = favOnly ? records.filter(it => it.fav) : records;   // '관심만 보기' 를 목록과 함께 쓴다

  // 여러 날에 걸치는 막대: 활동의 진행 기간, 끝 날짜가 있는 내 일정
  const spans = [
    ...acts.filter(it => it.start).map(it => ({ kind: it.fav ? 'act fav' : 'act', title: it.title,
      from: it.start, to: it.end && it.end > it.start ? it.end : it.start, go: () => showRecord(it) })),
    ...schedules.filter(s => s.end).map(s => ({ kind: 'mine', title: (s.time ? s.time + ' ' : '') + s.title,
      from: s.date, to: s.end, go: () => openSchedule(s) })),
  ].sort((a, b) => a.from.localeCompare(b.from) || b.to.localeCompare(a.to));
  // 하루짜리: 신청 시작 · 신청 마감, 끝 날짜가 없는 내 일정
  const chips = new Map();
  const chip = (day, item) => { if (!chips.has(day)) chips.set(day, []); chips.get(day).push(item); };
  for (const it of acts) {
    if (it.apply_start) chip(it.apply_start, { kind: 'open', title: `신청 시작 · ${it.title}`, go: () => showRecord(it) });
    if (it.apply_end) chip(it.apply_end, { kind: 'due', title: `신청 마감 · ${it.title}`, go: () => showRecord(it) });
  }
  for (const s of schedules.filter(s => !s.end).sort((a, b) => (a.time || '').localeCompare(b.time || ''))) {
    chip(s.date, { kind: 'mine', title: (s.time ? s.time + ' ' : '') + s.title, go: () => openSchedule(s) });
  }

  const dow = add(box, 'div');
  dow.className = 'cal-dow';
  for (const d of '일월화수목금토') add(dow, 'span', d);
  const first = new Date(y, m, 1);
  const weeks = Math.ceil((first.getDay() + new Date(y, m + 1, 0).getDate()) / 7);
  for (let w = 0; w < weeks; w++) {
    const days = Array.from({ length: 7 }, (_, i) => new Date(y, m, 1 - first.getDay() + w * 7 + i));
    const keys = days.map(ymd), ws = keys[0], we = keys[6];
    const week = add(box, 'div');
    week.className = 'cal-week';
    // 이 주에 걸치는 막대를 겹치지 않게 줄(lane)에 나눠 놓는다
    const lanes = [], more = Array(7).fill(0), bars = [];
    for (const sp of spans) {
      if (sp.to < ws || sp.from > we) continue;
      const c1 = keys.findIndex(k => k >= sp.from), c2 = 6 - [...keys].reverse().findIndex(k => k <= sp.to);
      let lane = lanes.findIndex(end => end < c1);
      if (lane < 0) { lane = lanes.length; lanes.push(-1); }
      lanes[lane] = c2;
      if (lane >= CAL_LANES) { for (let c = c1; c <= c2; c++) more[c]++; continue; }
      bars.push({ sp, c1, c2, lane });
    }
    const used = Math.min(lanes.length, CAL_LANES);
    // 줄을 정해 두어야 날짜 칸(배경)이 '1 / -1' 로 맨 위부터 맨 아래까지 닿는다
    week.style.gridTemplateRows = `1.9rem ${'1.5rem '.repeat(used)}minmax(1.5rem, 1fr)`;
    days.forEach((d, i) => {
      const cell = add(week, 'div');
      cell.className = 'cal-day' + (d.getMonth() !== m ? ' out' : '') + (keys[i] === today ? ' today' : '')
        + (i === 0 ? ' sun' : i === 6 ? ' sat' : '');
      cell.style.gridColumn = String(i + 1);
      const num = add(cell, 'button', String(d.getDate()));
      num.type = 'button';
      num.className = 'num';
      num.setAttribute('aria-label', `${d.getMonth() + 1}월 ${d.getDate()}일에 일정 추가`);
      cell.addEventListener('click', e => { if (e.target === cell || e.target === num) openSchedule(null, keys[i]); });
    });
    for (const { sp, c1, c2, lane } of bars) {
      const bar = add(week, 'button', sp.title);
      bar.type = 'button';
      bar.className = `cal-bar ${sp.kind}` + (sp.from < ws ? ' cont-l' : '') + (sp.to > we ? ' cont-r' : '');
      bar.style.gridRow = String(lane + 2);
      bar.style.gridColumn = `${c1 + 1} / ${c2 + 2}`;
      bar.title = `${sp.title} (${sp.from}${sp.to !== sp.from ? ' ~ ' + sp.to : ''})`;
      bar.addEventListener('click', sp.go);
    }
    keys.forEach((k, i) => {
      const list = chips.get(k) || [];
      if (!list.length && !more[i]) return;
      const col = add(week, 'div');
      col.className = 'cal-chips';
      col.style.gridRow = String(used + 2);
      col.style.gridColumn = String(i + 1);
      for (const c of list) {
        const b = add(col, 'button', c.title);
        b.type = 'button';
        b.className = `cal-chip ${c.kind}`;
        b.title = c.title;
        b.addEventListener('click', c.go);
      }
      if (more[i]) add(col, 'span', `+${more[i]}개 더`).className = 'cal-more';
    });
  }
}

// ── 분류 직접 고르기 창 ──
let classing = null;   // 고치는 중인 기록
function chipCheck(parent, key, name, on, ai) {
  const label = add(parent, 'label');
  label.className = 'chip-check' + (ai ? ' ai' : '');
  const box = add(label, 'input');
  box.type = 'checkbox';
  box.name = key;
  box.value = name;
  box.checked = on;
  add(label, 'span', name);
  if (ai) label.title = 'AI가 고른 분류';
}
function fillClasses(chosen, ai) {
  for (const key of ['types']) {
    const box = $('cls-' + key);
    box.replaceChildren();
    const names = [...new Set([...(OPTIONS[key] || []), ...(chosen[key] || [])])];
    for (const name of names) chipCheck(box, key, name, (chosen[key] || []).includes(name), (ai[key] || []).includes(name));
  }
  const ncs = $('cls-ncs');
  ncs.replaceChildren();
  const extra = (chosen.ncs || []).filter(n => !AREA_OF.has(n));
  for (const [area, subs] of [...Object.entries(NCS_AREAS), ...(extra.length ? [['기타', extra]] : [])]) {
    const row = add(ncs, 'div');
    row.className = 'cls-area';
    add(row, 'b', area);
    const opts = add(row, 'div');
    opts.className = 'cls-opts';
    for (const name of subs) chipCheck(opts, 'ncs', name, (chosen.ncs || []).includes(name), (ai.ncs || []).includes(name));
  }
}
function openClasses(it) {
  classing = it;
  const ai = it.ai_classes || { types: it.types, ncs: it.ncs };
  $('cls-for').textContent = it.title;
  $('cls-err').textContent = '';
  $('cls-reset').hidden = !it.checked;
  fillClasses({ types: it.types || [], ncs: it.ncs || [] }, ai);
  $('cls-dlg').showModal();
}
$('cls-cancel').addEventListener('click', () => $('cls-dlg').close());
$('cls-reset').addEventListener('click', () => {
  if (classing && classing.ai_classes) fillClasses(classing.ai_classes, classing.ai_classes);
});
$('cls-form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!classing) return;
  const body = { file: classing.file };
  for (const key of FACETS) body[key] = [...$('cls-form').querySelectorAll(`input[name="${key}"]:checked`)].map(x => x.value);
  try {
    const res = await fetch('/api/classify', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                               body: JSON.stringify(body) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    $('cls-dlg').close();
    opened.add(classing.file);   // 고친 기록은 펼친 채로 두어 바뀐 분류가 바로 보이게
    await refresh();
  } catch (err) {
    $('cls-err').textContent = `저장하지 못했습니다: ${err.message}`;
  }
});

// 일정 창: s 가 있으면 고치기, 없으면 date 날짜에 새로 추가
let editing = null;
function openSchedule(s, date) {
  editing = s;
  $('sched-head').textContent = s ? '일정 고치기' : '일정 추가';
  $('sched-title').value = s ? s.title : '';
  $('sched-date').value = s ? s.date : date || todayText();
  $('sched-end').value = s && s.end ? s.end : '';
  $('sched-time').value = s && s.time ? s.time : '';
  $('sched-memo').value = s && s.memo ? s.memo : '';
  $('sched-err').textContent = '';
  $('sched-del').hidden = !s;
  $('sched-dlg').showModal();
  $('sched-title').focus();
}
$('sched-cancel').addEventListener('click', () => $('sched-dlg').close());
$('sched-form').addEventListener('submit', async e => {
  e.preventDefault();
  const body = { title: $('sched-title').value, date: $('sched-date').value, end: $('sched-end').value,
                 time: $('sched-time').value, memo: $('sched-memo').value };
  if (editing) body.id = editing.id;
  try {
    const res = await fetch('/api/schedules', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                body: JSON.stringify(body) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    schedules = schedules.filter(x => x.id !== data.item.id).concat(data.item);
    $('sched-dlg').close();
    renderCalendar();
  } catch (err) {
    $('sched-err').textContent = err.message;
  }
});
$('sched-del').addEventListener('click', async () => {
  if (!editing || !confirm(`"${editing.title}" 일정을 삭제할까요?`)) return;
  try {
    const res = await fetch('/api/schedules/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                       body: JSON.stringify({ id: editing.id }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    schedules = schedules.filter(x => x.id !== editing.id);
    $('sched-dlg').close();
    renderCalendar();
  } catch (err) {
    $('sched-err').textContent = err.message;
  }
});

// 홈 화면의 타임라인에는 전체 기록을, 상세검색 화면의 '검색 결과' 에는 조건에 맞는 기록만 그린다
function renderList() {
  const found = records.filter(matches);
  markDirty();
  for (const id of SAVE_BUTTONS) $(id).disabled = !records.length;
  $('save-image-3').disabled = !found.length;
  $('u-count').textContent = `(${records.length}건 · 프로그램 진행 날짜순)`;
  const shown = favOnly ? records.filter(it => it.fav) : records;   // 홈 화면 타임라인: '관심만 보기' 면 관심 활동만
  $('count').textContent = favOnly ? `(관심 ${shown.length}건 · 전체 ${records.length}건 · 프로그램 진행 날짜순)` : $('u-count').textContent;
  $('fav-only').classList.toggle('on', favOnly);
  $('fav-only').setAttribute('aria-pressed', String(favOnly));
  $('s-count').textContent = searching()
    ? `(전체 ${records.length}건 중 ${found.length}건 · 프로그램 진행 날짜순)`
    : `(조건 없음 · 전체 ${records.length}건)`;
  drawRecords(list, shown, !records.length ? '아직 기록이 없습니다.'
    : '관심 표시한 활동이 없습니다. 기록 오른쪽의 ☆ 관심 을 눌러 보세요.');
  drawRecords($('u-list'), records, '아직 기록이 없습니다. 왼쪽에서 파일을 등록해 보세요.');
  drawRecords($('s-list'), found, records.length ? '검색 조건에 맞는 기록이 없습니다.' : '아직 기록이 없습니다.');
}

// 기록들을 세로 타임라인으로 그린다 (box: 그릴 자리)
function drawRecords(box, items, emptyText) {
  box.replaceChildren();
  box.classList.toggle('timeline', items.length > 0);   // 보여 줄 기록이 있을 때만 세로선을 그린다
  if (!items.length) { add(box, 'p', emptyText).className = 'empty'; return; }
  const today = todayText();
  for (const it of items) {
    const rec = add(box, 'div');
    rec.className = 'rec';
    rec.dataset.key = it.file;   // '다가오는 일정' 에서 이 기록을 찾아올 때 쓴다
    if (box.id === 'u-list' && fresh.has(it.file)) rec.classList.add('fresh');
    add(rec, 'span').className = 'dot';   // 세로선 위의 동그라미. 펼치면 커진다
    const row = add(rec, 'div');
    row.className = 'row';

    // 상자: 굵은 프로그램 이름, 그 아래에 옅은 진행 날짜. 누르면 아래에 등록한 파일이 펼쳐진다
    const toggle = add(row, 'button');
    toggle.type = 'button';
    toggle.className = 'toggle';
    const ico = add(toggle, 'span');
    ico.className = 'ico';
    ico.innerHTML = ICON;
    const label = add(toggle, 'span');
    label.className = 'label';
    add(label, 'span', it.title).className = 'name';
    const line = add(label, 'span');
    line.className = 'sub-line';
    const period = it.end && it.end !== it.start ? ` ~ ${it.end}` : '';
    add(line, 'span', (it.start || '날짜 없음') + period).className = 'when';
    // 아직 오지 않은 날짜가 있으면 가장 가까운 것 하나를 딱지로 붙인다: '신청 마감 D-3', '프로그램 시작 D-21'
    if (it.pending) add(line, 'span', 'AI 분류 중').className = 'busy';
    const next = upcomingOf(it, today).sort((a, b) => a.left - b.left)[0];
    if (next) {
      add(line, 'span', `${next.kind} ${dday(next.left)}`).className = next.left <= NEAR_DAYS ? 'due near' : 'due';
    }

    const ren = add(row, 'button', '✎ 이름');
    ren.type = 'button';
    ren.className = 'plain ren';
    ren.setAttribute('aria-label', `${it.title} 이름 바꾸기`);
    ren.addEventListener('click', () => renameForm(it, row, toggle, ren));

    const fav = add(row, 'button', it.fav ? '★ 관심' : '☆ 관심');
    fav.type = 'button';
    fav.className = 'plain fav' + (it.fav ? ' on' : '');
    fav.setAttribute('aria-pressed', String(!!it.fav));
    fav.setAttribute('aria-label', `${it.title} 관심 활동으로 표시`);
    fav.addEventListener('click', () => toggleFav(it, fav));

    const del = add(row, 'button', '삭제');
    del.type = 'button';
    del.className = 'plain del';
    del.setAttribute('aria-label', `${it.title} 기록 삭제`);
    del.addEventListener('click', () => remove(it));

    // 펼친 내용: 등록한 파일 목록(파일마다 '읽기'), 그 아래에 활동 유형 · 직업기초능력 · 내용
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
        const acts = add(li, 'div');
        acts.className = 'file-acts';
        // 읽기: 새 탭에서 연다 (PDF·이미지는 원본, DOCX·글 파일은 추출한 글자)
        const read = add(acts, 'a', '읽기');
        read.className = 'plain';
        read.href = '/files/' + encodeURIComponent(name);
        read.target = '_blank';
        read.rel = 'noopener';
        read.setAttribute('aria-label', `${name} 읽기 (새 탭)`);
        // 저장: 올린 원본 파일을 같은 이름으로 내 컴퓨터에 내려받는다
        const keep = add(acts, 'a', '저장');
        keep.className = 'plain';
        keep.href = '/files/' + encodeURIComponent(name) + '?download=1';
        keep.download = name;
        keep.setAttribute('aria-label', `${name} 저장 (내려받기)`);
      } else {
        add(li, 'i', '원본 없음');   // 터미널로 넣은 기록처럼 uploads 폴더에 파일이 없는 경우
      }
    });
    addFilesButton(kids, it);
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
    // 신청 기간: 문서에서 찾았을 때만 보여 준다
    if (it.apply_start || it.apply_end) {
      const p = add(kids, 'p');
      p.className = 'tags';
      add(p, 'b', '신청 기간');
      add(p, 'i', applyText(it));
    }
    // 목적: 문서에 적혀 있을 때만 (AI 없이 규칙으로 찾은 것)
    if (it.purpose) {
      const p = add(kids, 'p');
      p.className = 'tags';
      add(p, 'b', '목적');
      add(p, 'i', it.purpose);
    }
    if (it.ai_error) {
      const p = add(kids, 'p');
      p.className = 'tags ai-err';
      add(p, 'b', 'AI 분류 실패');
      add(p, 'i', it.ai_error);
    }
    const old = '예전 기록이라 비어 있습니다 (다시 등록하면 채워집니다)';
    const wait = 'AI가 분류하는 중…';
    tagRow(kids, '활동 유형', it.types, it.pending ? wait : it.types ? '없음' : old);
    kids.lastElementChild.classList.add('sec');   // 여기부터 분류 칸
    tagRow(kids, '직업기초능력', it.ncs && ncsText(it.ncs), it.pending ? wait : it.ncs ? '단서 부족' : old);
    const footer = add(kids, 'div');
    footer.className = 'kids-foot';
    const sum = add(footer, 'div');
    sum.className = 'ai-sum';
    sum.dataset.key = it.file;
    paintSummary(sum, it);
    const fix = add(footer, 'div');
    fix.className = 'cls-row';
    const edit = add(fix, 'button', '✎ 분류 직접 고르기');
    edit.type = 'button';
    edit.className = 'plain';
    edit.setAttribute('aria-label', `${it.title} 분류 직접 고르기`);
    edit.addEventListener('click', () => openClasses(it));
    if (it.checked) add(fix, 'span', '✓ 직접 고른 분류').className = 'checked';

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

// ── 대시보드: 숫자 카드와 그래프. 검색 조건과 상관없이 항상 전체 기록으로 그린다 ──
const SVG_NS = 'http://www.w3.org/2000/svg';
const METER_ROWS = 5;   // 분류별 막대 카드에 보여 줄 줄 수
const SOON_ROWS = 6;    // '다가오는 일정' 카드에 보여 줄 줄 수
const NEAR_DAYS = 7;    // 이 날 수 안으로 다가온 일정은 빨갛게 강조하고, 종 모양 버튼에 그 수를 띄운다
// 진행 상태. 색은 상태마다 정해 두어서 기록이 바뀌어도 같은 상태는 늘 같은 색이다
const STATES = [
  { key: 'done', name: '완료', color: 'var(--series-1)' },
  { key: 'now', name: '진행 중', color: 'var(--series-2)' },
  { key: 'soon', name: '예정', color: 'var(--series-3)' },
  { key: 'none', name: '날짜 없음', color: 'var(--series-none)' },
];
let trendTable = false;   // 월별 활동을 그래프 대신 표로 보고 있는지
let trendWidth = 0;       // 월별 활동 그래프를 마지막으로 그린 너비

$('trend-view').addEventListener('click', () => { trendTable = !trendTable; renderTrend(); });
// 위쪽 줄의 메뉴 버튼은 메뉴를 위에서 펼치고 접고, 메뉴 맨 아래의 둥근 버튼은 접는다
$('menu-btn').addEventListener('click', () => setMenu(!document.body.classList.contains('menu')));
$('side-toggle').addEventListener('click', () => {
  setMenu(false);
  $('menu-btn').focus();   // 닫히면서 사라지는 버튼 대신 메뉴 버튼으로 초점을 옮긴다
});
// '홈 화면'(과 메뉴 맨 위의 이름)을 누르면 처음 화면으로 돌아간다: 맨 위로 올라가고 왼쪽 메뉴는 다시 숨는다
for (const id of ['go-home', 'brand']) {
  $(id).addEventListener('click', e => {
    e.preventDefault();
    setMenu(false);
    setView('home');
    window.scrollTo({ top: 0, behavior: calm.matches ? 'auto' : 'smooth' });
    $('menu-btn').focus({ preventScroll: true });   // 초점을 옮기느라 화면이 덜컥 움직이지 않게
  });
}
// 펼친 메뉴는 메뉴 항목을 고르거나, 메뉴 밖을 누르거나, Esc 를 누르면 다시 위로 접힌다
$('side').addEventListener('click', e => { if (e.target.closest('.nav-link:not(.nav-parent)')) setMenu(false); });
$('nav-search').addEventListener('click', () => {
  const open = $('nav-search').getAttribute('aria-expanded') !== 'true';
  $('nav-search').setAttribute('aria-expanded', String(open));
  $('nav-search-sub').hidden = !open;
});
document.addEventListener('click', e => {
  if (document.body.classList.contains('menu') && !e.target.closest('#side, #menu-btn')) setMenu(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && document.body.classList.contains('menu')) { setMenu(false); $('menu-btn').focus(); }
});
// 그래프 상자의 너비가 바뀌면(창 크기 조절, 왼쪽 메뉴가 미끄러져 나오고 들어가는 동안) 그 너비에 맞춰 다시 그린다
new ResizeObserver(() => {
  const w = $('trend-box').clientWidth;
  if (w && w !== trendWidth) renderTrend();
}).observe($('trend-box'));

// ── 화면 바꾸기: 주소 끝이 #upload 이면 파일 등록, #search 이면 상세검색, 아니면 홈 화면.
//    뒤로 가기 · 앞으로 가기도 따라간다 ──
$('to-search-kw').addEventListener('click', () => { setView('search-kw'); window.scrollTo(0, 0); });
$('to-search-ai').addEventListener('click', () => { setView('search-ai'); window.scrollTo(0, 0); $('ai-q').focus(); });
const VIEWS = { home: ['view-home', 'go-home'], upload: ['view-upload', 'nav-upload'], search: ['view-search', 'nav-search'] };
document.querySelector('.knu-logo').addEventListener('click', e => {   // 로고: 메인 화면(무엇을 할까요?)으로
  e.preventDefault();
  openIntro('intro-pick');
});
for (const btn of document.querySelectorAll('.back-home')) {
  btn.addEventListener('click', () => {
    setView('home');
    window.scrollTo({ top: 0, behavior: calm.matches ? 'auto' : 'smooth' });
  });
}
window.addEventListener('popstate', route);
window.addEventListener('hashchange', route);

// 상세검색 화면을 한 가지 검색만 보이게 여는 주소: #search-ai (AI 기반) · #search-kw (키워드 기반)
const SEARCH_MODES = { 'search-ai': ['ai', 'AI 기반 검색'], 'search-kw': ['kw', '키워드 기반 검색'] };

// 양쪽 아래 이동 버튼: 세 화면을 차례로 돌아가며, 지금 화면의 앞 화면은 왼쪽, 뒤 화면은 오른쪽에 둔다
const FLIP = [
  { key: 'home', label: '워크플로우',
    icon: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>' },
  { key: 'upload', label: 'AI 분류',
    icon: '<svg viewBox="0 0 24 24"><path d="M12 16V5M7 10l5-5 5 5M5 19h14"/></svg>' },
  { key: 'search', label: '포트폴리오 검색',
    icon: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>' },
];
let lastSearch = 'search-ai';   // 포트폴리오 검색으로 넘어갈 때 마지막으로 쓴 검색 방식으로 연다
function renderFlip(name) {
  const at = FLIP.findIndex(f => f.key === name);
  for (const [id, step] of [['flip-prev', FLIP.length - 1], ['flip-next', 1]]) {
    const f = FLIP[(at + step) % FLIP.length], btn = $(id);
    btn.dataset.go = f.key;
    btn.querySelector('b').textContent = f.label;
    btn.querySelector('.flip-ico').innerHTML = f.icon;
    btn.setAttribute('aria-label', `${f.label} 화면으로`);
  }
}
// 지금 화면을 잠깐 빼낸 뒤(.2초) 새 화면을 미끄러뜨려 넣는다. 빠르게 여러 번 눌러도 한 번씩만 넘어간다
let flipping = false;
const QUIET = matchMedia('(prefers-reduced-motion: reduce)');
for (const id of ['flip-prev', 'flip-next']) {
  $(id).addEventListener('click', () => {
    if (flipping) return;
    const go = $(id).dataset.go, dir = id === 'flip-next' ? 'next' : 'prev';
    const target = go === 'search' ? lastSearch : go;
    const now = document.querySelector('.view:not([hidden])');
    const enter = () => {
      if (now) now.classList.remove('leave-next', 'leave-prev');
      document.body.dataset.slide = dir;
      setView(target);
      window.scrollTo({ top: 0, behavior: 'instant' });
      setTimeout(() => { delete document.body.dataset.slide; flipping = false; }, 600);
    };
    if (!now || QUIET.matches) { enter(); return; }
    flipping = true;
    now.classList.add('leave-' + dir);
    setTimeout(enter, 200);
  });
}

// 화면만 바꾼다 (주소는 그대로)
function showView(name) {
  queueMicrotask(() => { if (tourReady) renderTour(); });   // 사용법 안내 말풍선을 지금 화면에 맞춘다
  const [mode, title] = SEARCH_MODES[name] || ['', '상세검색'];
  if (mode) { name = 'search'; lastSearch = 'search-' + mode; }
  renderFlip(VIEWS[name] ? name : 'home');
  $('view-search').dataset.mode = mode;
  $('search-title').textContent = title;
  $('to-search-kw').hidden = mode !== 'ai';   // AI 기반 검색 화면에서 키워드 기반 검색으로 (반대도)
  $('to-search-ai').hidden = mode !== 'kw';
  $('nav-search-ai').classList.toggle('on', mode === 'ai');
  $('nav-search-kw').classList.toggle('on', mode === 'kw');
  if (name === 'search') { $('nav-search').setAttribute('aria-expanded', 'true'); $('nav-search-sub').hidden = false; }
  for (const key in VIEWS) {
    const [view, link] = VIEWS[key], on = key === name;
    $(view).hidden = !on;
    $(link).classList.toggle('on', on);
    if (on) $(link).setAttribute('aria-current', 'page'); else $(link).removeAttribute('aria-current');
  }
}

// 화면을 바꾸고 주소도 맞춘다 (뒤로 가기를 누르면 앞 화면으로 돌아간다)
function setView(name) {
  const hash = name === 'home' ? '' : '#' + name;
  if (location.hash !== hash) history.pushState(null, '', hash || location.pathname + location.search);
  showView(name);
}

// 주소를 보고 화면을 고른다: #upload · #search, 또는 왼쪽 메뉴의 '#card-soon' 같은 카드 주소
function route() {
  let id = decodeURIComponent(location.hash.slice(1));
  if (id === 'calendar') { setTlMode('cal'); id = 'card-timeline'; }   // 예전 달력 주소는 타임라인 카드의 달력 보기로
  if (Object.prototype.hasOwnProperty.call(VIEWS, id) || Object.prototype.hasOwnProperty.call(SEARCH_MODES, id)) {
    showView(id); window.scrollTo(0, 0); return;
  }
  const target = id ? $(id) : null;
  const name = Object.keys(VIEWS).find(key => target && $(VIEWS[key][0]).contains(target)) || 'home';
  showView(name);
  if (target) goTo(id); else window.scrollTo(0, 0);
}

// 왼쪽 메뉴를 열거나 닫는다. 미끄러지는 움직임은 CSS 가 맡는다 (body 의 menu 클래스만 바꾼다)
function setMenu(on) {
  document.body.classList.toggle('menu', on);
  $('menu-btn').setAttribute('aria-expanded', String(on));
  $('menu-btn').setAttribute('aria-label', on ? '메뉴 닫기' : '메뉴 열기');
}

function svgAdd(parent, tag, attrs, text) {
  const el = parent.appendChild(document.createElementNS(SVG_NS, tag));
  for (const key in attrs) el.setAttribute(key, attrs[key]);
  if (text !== undefined) el.textContent = text;
  return el;
}

// 그래프 위에 뜨는 설명 상자: 값을 굵게 먼저, 그 아래에 이름과 딸린 줄들
function fillTip(tip, value, label, lines) {
  tip.replaceChildren();
  add(tip, 'b', value);
  add(tip, 'span', label);
  for (const line of lines || []) add(tip, 'span', line);
}

// 상자(box) 안의 (x, y) 지점 위쪽에 설명 상자를 놓는다. 오른쪽 자리가 모자라면 왼쪽에 놓는다
function placeTip(tip, box, x, y) {
  tip.hidden = false;
  tip.style.left = '0px';   // 너비를 제대로 재려고 먼저 왼쪽 끝에 둔다
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let left = x + 12;
  if (left + w > box.clientWidth) left = x - w - 12;
  tip.style.left = `${Math.max(0, left)}px`;
  tip.style.top = `${Math.max(0, y - h - 10)}px`;
}

// 오늘 날짜로 본 기록의 진행 상태
function stateOf(it, today) {
  if (!it.start) return 'none';
  if ((it.end || it.start) < today) return 'done';
  return it.start > today ? 'soon' : 'now';
}

// ── 다가오는 일정: 아직 오지 않은 신청 시작 · 신청 마감 · 프로그램 시작 날짜를 알려 준다 ──
$('bell').addEventListener('click', () => { setView('home'); goTo('card-soon'); });

// 'YYYY-MM-DD' 날짜가 오늘(today)부터 며칠 뒤인지. 오늘이면 0
function daysUntil(day, today) {
  const at = text => { const [y, m, d] = text.split('-').map(Number); return Date.UTC(y, m - 1, d); };
  return Math.round((at(day) - at(today)) / 86400000);
}

// 남은 날 수를 'D-3' 이나 '오늘' 로
function dday(left) {
  return left > 0 ? `D-${left}` : '오늘';
}

// 기록 하나에서 아직 오지 않은(오늘 포함) 날짜들을 날짜순으로
function upcomingOf(it, today) {
  const out = [];
  const push = (kind, day) => out.push({ kind, day, left: daysUntil(day, today), it });
  if (it.apply_start && it.apply_start >= today) push('신청 시작', it.apply_start);
  if (it.apply_end && it.apply_end >= today) push('신청 마감', it.apply_end);
  if (it.start && it.start >= today) push('프로그램 시작', it.start);
  return out.sort((a, b) => a.left - b.left);
}

// 신청 기간을 글로: '2026-12-01 ~ 2026-12-14'. 마감 날짜만 알면 '2026-12-11 까지'
function applyText(it) {
  if (it.apply_start && it.apply_end) {
    return it.apply_start === it.apply_end ? it.apply_start : `${it.apply_start} ~ ${it.apply_end}`;
  }
  return it.apply_end ? `${it.apply_end} 까지` : `${it.apply_start} 부터`;
}

// 타임라인에서 그 기록을 펼치고 그 자리로 내려간다 (검색 조건에 가려져 있으면 타임라인 카드까지만)
function showRecord(it) {
  if (favOnly && !it.fav) { favOnly = false; localStorage.setItem('favOnly', '0'); }
  if (tlMode !== 'list') setTlMode('list');
  opened.add(it.file);
  renderList();
  setView('home');
  const rec = [...list.children].find(el => el.dataset.key === it.file);
  (rec || $('card-timeline')).scrollIntoView({ behavior: calm.matches ? 'auto' : 'smooth', block: rec ? 'center' : 'start' });
}

// '다가오는 일정' 카드와 종 모양 버튼의 숫자를 채운다
function renderSoon() {
  const today = todayText();
  const events = records.flatMap(it => upcomingOf(it, today)).sort((a, b) => a.left - b.left);
  const near = events.filter(e => e.left <= NEAR_DAYS).length;
  $('bell-count').hidden = !near;
  $('bell-count').textContent = String(near);
  $('bell').setAttribute('aria-label',
    `다가오는 일정 ${events.length}건 보기` + (near ? ` (${NEAR_DAYS}일 안 ${near}건)` : ''));
  $('soon-count').textContent = events.length ? `(${events.length}건)` : '';
  $('soon-more').textContent = events.length > SOON_ROWS
    ? `그 뒤의 일정 ${events.length - SOON_ROWS}건은 타임라인의 딱지로 볼 수 있습니다.` : '';
  const ul = $('soon');
  ul.replaceChildren();
  if (!events.length) {
    add(ul, 'li', '다가오는 일정이 없습니다. 날짜가 아직 오지 않은 프로그램을 등록하면 여기에 알려 드립니다.').className = 'empty';
    return;
  }
  for (const e of events.slice(0, SOON_ROWS)) {
    const btn = add(add(ul, 'li'), 'button');
    btn.type = 'button';
    btn.className = 'soon-row';
    btn.title = '누르면 타임라인에서 이 기록을 펼쳐 봅니다';
    add(btn, 'span', dday(e.left)).className = e.left <= NEAR_DAYS ? 'dday near' : 'dday';
    const main = add(btn, 'span');
    main.className = 'soon-main';
    add(main, 'span', `${e.kind} · ${e.day}`).className = 'soon-what';
    add(main, 'span', e.it.title).className = 'soon-title';
    btn.addEventListener('click', () => showRecord(e.it));
  }
}

// 숫자 카드 4개를 채우고, 상태별 기록 수를 돌려준다
function renderStats() {
  const today = todayText();
  const tally = { done: 0, now: 0, soon: 0, none: 0 };
  for (const it of records) tally[stateOf(it, today)]++;
  const dated = records.length - tally.none;

  const starts = records.map(it => it.start).filter(Boolean).sort();
  const ends = records.map(it => it.end || it.start).filter(Boolean).sort();
  $('s-total').textContent = `${records.length}건`;
  $('s-total-note').textContent = !records.length ? '아직 기록이 없습니다'
    : !dated ? '날짜를 찾은 기록이 없습니다'
    : `${starts[0]} ~ ${ends[ends.length - 1]}`;

  $('s-active').textContent = `${tally.now + tally.soon}건`;
  $('s-active-note').textContent = `진행 중 ${tally.now}건 · 예정 ${tally.soon}건`;

  const rate = dated ? Math.round(tally.done / dated * 100) : 0;
  $('s-done').textContent = dated ? `${rate}%` : '–';
  $('s-done-bar').style.width = `${rate}%`;
  $('s-done-note').textContent = dated ? `날짜 있는 ${dated}건 중 ${tally.done}건 완료` : '날짜 있는 기록이 없습니다';

  let docs = 0, photos = 0;
  for (const it of records) {
    for (const name of filesOf(it)) { if (isPhoto(name)) photos++; else docs++; }
  }
  $('s-files').textContent = `${docs + photos}개`;
  $('s-files-note').textContent = `문서 ${docs}개 · 사진 ${photos}개`;
  return tally;
}

// 진행 상태 도넛: 전체 기록을 완료 · 진행 중 · 예정 · 날짜 없음으로 나눈다
function renderDonut(tally) {
  const box = $('donut-box'), svg = $('donut'), tip = $('donut-tip'), legend = $('donut-legend');
  svg.replaceChildren();
  legend.replaceChildren();
  tip.hidden = true;
  const total = records.length;
  const C = 100, R = 78;   // 중심, 고리 반지름
  if (!total) svgAdd(svg, 'circle', { class: 'ring', cx: C, cy: C, r: R });   // 기록이 없으면 빈 고리

  const parts = STATES.filter(s => tally[s.key] > 0);
  let angle = -Math.PI / 2;   // 12시 방향에서 시작해 시계 방향으로
  for (const s of parts) {
    const n = tally[s.key], share = n / total;
    const span = share * Math.PI * 2;
    const gap = parts.length > 1 ? Math.min(1 / R, span / 4) : 0;   // 조각 사이를 2px 쯤 띄운다
    const a0 = angle + gap, a1 = angle + span - gap;
    angle += span;
    let arc;
    if (parts.length === 1) {
      arc = svgAdd(svg, 'circle', { class: 'arc', cx: C, cy: C, r: R });
    } else {
      const x0 = (C + R * Math.cos(a0)).toFixed(2), y0 = (C + R * Math.sin(a0)).toFixed(2);
      const x1 = (C + R * Math.cos(a1)).toFixed(2), y1 = (C + R * Math.sin(a1)).toFixed(2);
      const big = a1 - a0 > Math.PI ? 1 : 0;
      arc = svgAdd(svg, 'path', { class: 'arc', d: `M${x0} ${y0}A${R} ${R} 0 ${big} 1 ${x1} ${y1}` });
    }
    arc.style.stroke = s.color;
    const figure = `${n}건 (${Math.round(share * 100)}%)`;
    arc.setAttribute('tabindex', '0');
    arc.setAttribute('role', 'img');
    arc.setAttribute('aria-label', `${s.name} ${figure}`);
    // 조각에 마우스를 올리거나 탭 키로 가면 이름과 값을 보여 준다
    const tell = (x, y) => { fillTip(tip, figure, s.name); placeTip(tip, box, x, y); };
    arc.addEventListener('pointermove', e => {
      const r = box.getBoundingClientRect();
      tell(e.clientX - r.left, e.clientY - r.top);
    });
    arc.addEventListener('pointerleave', () => { tip.hidden = true; });
    arc.addEventListener('focus', () => {
      const r = box.getBoundingClientRect(), a = arc.getBoundingClientRect();
      tell(a.left + a.width / 2 - r.left, a.top + a.height / 2 - r.top);
    });
    arc.addEventListener('blur', () => { tip.hidden = true; });
  }
  svgAdd(svg, 'text', { class: 'donut-total', x: C, y: C - 2, 'text-anchor': 'middle' }, String(total));
  svgAdd(svg, 'text', { x: C, y: C + 18, 'text-anchor': 'middle' }, '전체 기록(건)');

  // 범례: 상태 이름과 건수 (그림을 보지 않아도 값을 읽을 수 있다)
  for (const s of STATES) {
    if (s.key === 'none' && !tally.none) continue;
    const li = add(legend, 'li');
    add(li, 'i').style.background = s.color;
    add(li, 'span', s.name);
    add(li, 'b', `${tally[s.key]}건`);
  }
}

// 'YYYY-MM-DD' → 달 번호(연 × 12 + 월 - 1), 그리고 그 반대
const monthOf = text => { const [y, m] = String(text).split('-'); return Number(y) * 12 + Number(m) - 1; };
const monthName = n => `${Math.floor(n / 12)}년 ${n % 12 + 1}월`;

// 월별 활동 자료: 달마다 그 달에 하루라도 진행한 프로그램들. 적어도 6달, 많아도 가장 최근 12달
function trendData() {
  const spans = [];
  for (const it of records) {
    if (!it.start) continue;
    const a = monthOf(it.start), b = monthOf(it.end || it.start);
    if (!Number.isFinite(a)) continue;
    spans.push({ a, b: Number.isFinite(b) && b >= a ? b : a, title: it.title });
  }
  let first = monthOf(todayText()), last = first;
  for (const s of spans) { first = Math.min(first, s.a); last = Math.max(last, s.b); }
  first = Math.max(Math.min(first, last - 5), last - 11);
  const rows = [];
  for (let m = first; m <= last; m++) {
    rows.push({ month: m, titles: spans.filter(s => s.a <= m && s.b >= m).map(s => s.title) });
  }
  return { rows, dated: spans.length, older: spans.filter(s => s.b < first).length };
}

// 월별 활동: 꺾은선 그래프(또는 같은 내용의 표)
function renderTrend() {
  const box = $('trend-box'), svg = $('trend'), tip = $('trend-tip'), table = $('trend-table');
  const { rows, dated, older } = trendData();
  const n = rows.length, lastI = n - 1;
  $('trend-sub').textContent = !dated ? '날짜를 찾은 기록이 아직 없어서 그래프가 비어 있습니다.'
    : '달마다 진행한 프로그램 수 · 전체 기록 기준' + (older ? ` (그보다 앞선 기록 ${older}건은 그래프 밖)` : '');
  $('trend-view').textContent = trendTable ? '그래프로 보기' : '표로 보기';
  $('trend-chart').hidden = trendTable;
  table.hidden = !trendTable;
  tip.hidden = true;

  // 표: 그래프와 같은 내용을 글자로
  table.replaceChildren();
  const sheet = add(table, 'table');
  sheet.className = 'viz-table';
  const headRow = add(add(sheet, 'thead'), 'tr');
  for (const h of ['달', '프로그램 수', '프로그램']) add(headRow, 'th', h).scope = 'col';
  const tbody = add(sheet, 'tbody');
  for (const r of rows) {
    const tr = add(tbody, 'tr');
    add(tr, 'td', monthName(r.month)).className = 'num';
    add(tr, 'td', `${r.titles.length}건`).className = 'num';
    add(tr, 'td', r.titles.join(', ') || '–');
  }

  // 그래프: 화면 너비에 맞춰 그린다
  trendWidth = box.clientWidth;
  const W = Math.max(280, trendWidth || 600), H = 300;
  const L = 36, R = 20, T = 26, B = 30;   // 여백: 왼쪽(눈금 숫자), 오른쪽, 위(값 글자), 아래(달 이름)
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('height', H);

  const most = Math.max(1, ...rows.map(r => r.titles.length));
  const step = Math.max(1, Math.ceil(most / 4));
  const yMax = Math.ceil(most / step) * step;
  const gapX = (W - L - R) / Math.max(1, n - 1);
  const x = i => L + i * gapX;
  const y = v => T + (H - T - B) * (1 - v / yMax);

  // 가로 눈금선과 왼쪽 숫자
  for (let v = 0; v <= yMax; v += step) {
    svgAdd(svg, 'line', { class: v ? 'gl' : 'axis', x1: L, x2: W - R, y1: y(v), y2: y(v) });
    svgAdd(svg, 'text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end' }, String(v));
  }
  // 아래 달 이름. 좁으면 건너뛰며 적고, 처음 적는 달과 1월에는 연도를 붙인다
  const every = Math.max(1, Math.ceil(n / Math.max(1, Math.floor((W - L - R) / 60))));
  let named = false;
  rows.forEach((r, i) => {
    if ((lastI - i) % every) return;
    const m = r.month % 12 + 1;
    const name = !named || m === 1 ? `${String(Math.floor(r.month / 12)).slice(2)}년 ${m}월` : `${m}월`;
    named = true;
    svgAdd(svg, 'text', { x: x(i), y: H - 8, 'text-anchor': 'middle' }, name);
  });

  // 선과 그 아래 옅은 면. 점 사이를 부드럽게 잇되, 두 점의 값 범위를 벗어나지 않게 한다
  const pts = rows.map((r, i) => [x(i), y(r.titles.length)]);
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < lastI; i++) {
    const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(lastI, i + 2)];
    const lo = Math.min(p1[1], p2[1]), hi = Math.max(p1[1], p2[1]);
    const clamp = v => Math.min(hi, Math.max(lo, v));
    const c1x = p1[0] + (p2[0] - p0[0]) / 6, c1y = clamp(p1[1] + (p2[1] - p0[1]) / 6);
    const c2x = p2[0] - (p3[0] - p1[0]) / 6, c2y = clamp(p2[1] - (p3[1] - p1[1]) / 6);
    d += `C${c1x.toFixed(1)} ${c1y.toFixed(1)} ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  svgAdd(svg, 'path', { class: 'area', d: `${d}L${pts[lastI][0].toFixed(1)} ${y(0)}L${pts[0][0].toFixed(1)} ${y(0)}Z` });
  svgAdd(svg, 'path', { class: 'line', d });
  const cross = svgAdd(svg, 'line', { class: 'cross', y1: T, y2: H - B, visibility: 'hidden' });
  const dots = pts.map(p => svgAdd(svg, 'circle', { class: 'pt', cx: p[0], cy: p[1], r: 4 }));

  // 값 글자는 마지막 달과 가장 많은 달에만 적는다 (나머지는 눈금 · 설명 상자 · 표로 읽는다)
  let peak = 0;
  rows.forEach((r, i) => { if (r.titles.length > rows[peak].titles.length) peak = i; });
  svgAdd(svg, 'text', { class: 'val', x: pts[lastI][0] + 6, y: pts[lastI][1] - 10, 'text-anchor': 'end' },
    `${rows[lastI].titles.length}건`);
  if (peak !== lastI && rows[peak].titles.length && pts[lastI][0] - pts[peak][0] >= 48) {
    svgAdd(svg, 'text', { class: 'val', x: pts[peak][0], y: pts[peak][1] - 10, 'text-anchor': 'middle' },
      `${rows[peak].titles.length}건`);
  }
  svg.setAttribute('aria-label', `월별 활동 그래프. ${monthName(rows[0].month)}부터 ${monthName(rows[lastI].month)}까지. `
    + (rows[peak].titles.length
      ? `가장 많은 달은 ${monthName(rows[peak].month)} ${rows[peak].titles.length}건. `
      : '진행한 프로그램이 없습니다. ')
    + '좌우 화살표 키로 달마다 값을 볼 수 있습니다.');

  // 마우스를 올리면 가장 가까운 달에 세로선을 긋고 그 달의 값과 프로그램 이름을 보여 준다.
  // 그래프에 탭 키로 가서 좌우 화살표 키를 눌러도 똑같이 볼 수 있다
  let hot = -1;
  const aim = i => {
    hot = i;
    dots.forEach((dot, k) => dot.setAttribute('r', k === i ? 6 : 4));
    if (i < 0) { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; return; }
    cross.setAttribute('x1', pts[i][0]);
    cross.setAttribute('x2', pts[i][0]);
    cross.setAttribute('visibility', 'visible');
    const titles = rows[i].titles;
    const lines = titles.slice(0, 4).map(t => `· ${t}`);
    if (titles.length > 4) lines.push(`외 ${titles.length - 4}건`);
    fillTip(tip, `${titles.length}건`, monthName(rows[i].month), lines);
    const k = (svg.getBoundingClientRect().width || W) / W;
    placeTip(tip, box, pts[i][0] * k, pts[i][1] * k);
  };
  const near = i => Math.max(0, Math.min(lastI, i));
  svg.onpointermove = e => {
    const rect = svg.getBoundingClientRect();
    const px = (e.clientX - rect.left) * W / (rect.width || W);
    aim(near(Math.round((px - L) / gapX)));
  };
  svg.onpointerleave = () => aim(-1);
  svg.onfocus = () => { if (hot < 0) aim(lastI); };
  svg.onblur = () => aim(-1);
  svg.onkeydown = e => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    aim(near((hot < 0 ? lastI : hot) + (e.key === 'ArrowRight' ? 1 : -1)));
  };
}

// 활동 유형 · 직업기초능력(영역별) 카드: 기록이 많은 분류부터 막대로. 막대 길이는 전체 기록 가운데 차지하는 비율
function renderMeters() {
  for (const key of FACETS) {
    const ul = $('m-' + key);
    ul.replaceChildren();
    const count = new Map();
    // 직업기초능력은 영역별로 센다 (한 기록에 같은 영역의 하위능력이 여럿이어도 1건)
    const unitsOf = it => key === 'ncs' ? [...new Set(valuesOf(it, key).map(areaOf))] : valuesOf(it, key);
    for (const it of records) for (const v of unitsOf(it)) count.set(v, (count.get(v) || 0) + 1);
    const subCount = new Map();   // 직업기초능력 하위능력별 기록 수 (막대 아래 작은 글씨)
    if (key === 'ncs') for (const it of records) for (const v of valuesOf(it, key)) subCount.set(v, (subCount.get(v) || 0) + 1);
    const order = key === 'ncs' ? [...Object.keys(NCS_AREAS), '기타'] : OPTIONS[key] || [];
    // 건수가 같으면 사전에 적힌 순서대로
    const ranked = [...new Set([...order, ...count.keys()])]
      .filter(name => count.get(name))
      .sort((a, b) => count.get(b) - count.get(a));
    $('m-' + key + '-more').textContent = ranked.length > METER_ROWS
      ? `그 밖의 분류 ${ranked.length - METER_ROWS}개는 아래 상세검색에서 볼 수 있습니다.` : '';
    if (!ranked.length) { add(ul, 'li', '분류가 붙은 기록이 아직 없습니다.').className = 'empty'; continue; }
    for (const name of ranked.slice(0, METER_ROWS)) {
      const n = count.get(name), share = n / records.length * 100;
      const btn = add(add(ul, 'li'), 'button');
      btn.type = 'button';
      btn.className = 'meter';
      btn.title = `전체 ${records.length}건 중 ${n}건 (${Math.round(share)}%) · 누르면 상세검색에서 이 분류만 봅니다`;
      const line = add(btn, 'span');
      line.className = 'meter-top';
      add(line, 'span', name);
      add(line, 'span', `${n}건`);
      const members = key === 'ncs' ? (NCS_AREAS[name] || [...subCount.keys()].filter(v => areaOf(v) === name)) : [name];
      if (key === 'ncs') {
        const hit = members.filter(v => subCount.get(v));
        add(btn, 'span', hit.map(v => `${v} ${subCount.get(v)}`).join(' · ')).className = 'meter-sub';
      }
      const bar = add(btn, 'span');
      bar.className = 'meter-bar';
      add(bar, 'i').style.width = `${share}%`;
      // 누르면 상세검색 화면에서 이 분류만 체크하고 검색 결과로 내려간다
      btn.addEventListener('click', () => {
        FACETS.forEach(k => picked[k].clear());
        members.forEach(v => picked[key].add(v));   // 직업기초능력 영역이면 그 하위능력 전부
        renderFilters();
        setView('search-kw');
        goTo('card-results');
        runSearch();
      });
    }
  }
}

function renderDashboard() {
  renderDonut(renderStats());
  renderTrend();
  renderMeters();
  renderSoon();
}

// ── 타임라인을 PNG 그림으로 저장 ──
// 화면을 찍는 것이 아니라 기록을 캔버스에 다시 그려서 내려받는다 (홈 화면 버튼은 전체, '검색 결과' 의 버튼은 조건에 맞는 기록).
// 펼쳐 둔 기록은 그림에서도 분야·파일·내용까지 넣고 동그라미를 크게 그린다. 배경은 항상 흰색
SAVE_BUTTONS.forEach(id => $(id).addEventListener('click', () => {
  if (id === 'save-image-2' && favOnly) saveImage(records.filter(it => it.fav), ' (관심 활동만)');
  else saveImage(records, false);
}));
$('save-image-3').addEventListener('click', () => saveImage(records.filter(matches), searching()));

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

function saveImage(items, filtered) {
  if (!items.length) return;

  const W = 760, PAD = 32, HEAD = 92;   // 그림 너비, 바깥 여백, 머리글 높이
  const LX = 44;                        // 세로선의 가로 위치
  const BX = 78, BW = W - BX - PAD;     // 상자의 왼쪽 위치와 너비
  const TW = BW - 32, GAP = 14;         // 상자 안 글 너비, 상자 사이 간격
  const INK = '#3a3b45', SUB = '#6e707e', ACCENT = '#4e73df';
  const FONT = '"Site", "Apple SD Gothic Neo", "Malgun Gothic", system-ui, sans-serif';
  const font = (px, bold) => `${bold ? '700 ' : ''}${px}px ${FONT}`;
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
    extra('직업기초능력', it.ncs && ncsText(it.ncs));
    if (isOpen) {
      if (it.apply_start || it.apply_end) extra('신청 기간', [applyText(it)]);
      extra('파일', filesOf(it));
      if (it.memo) extra('메모', [it.memo]);
      if (it.purpose) extra('목적', [it.purpose]);
      if (it.activity) extra('AI 요약', [it.activity]);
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
  ctx.fillText(`${todayText()} 기준 · ${items.length}건${filtered ? (typeof filtered === 'string' ? filtered : ' (검색 조건에 맞는 기록만)') : ''}`, PAD, PAD + 36);

  // 4) 세로선: 첫 동그라미에서 마지막 상자 아래의 끝점까지
  const yEnd = H - PAD - 5;
  ctx.strokeStyle = '#d1d3e2';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(LX, HEAD + 26);
  ctx.lineTo(LX, yEnd);
  ctx.stroke();
  ctx.fillStyle = '#b7b9cc';
  disc(ctx, LX, yEnd, 5);
  ctx.fill();

  // 5) 기록마다 동그라미와 상자, 그 안의 글
  let y = HEAD;
  for (const c of cards) {
    roundBox(ctx, BX + 0.5, y + 0.5, BW - 1, c.h - 1, 6);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
    ctx.strokeStyle = c.isOpen ? ACCENT : '#e3e6f0';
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

// ── AI 분류기: 프롬프트와 연관성 높은 기록을 서버의 판단 루프(extract_keywords.judge)로 찾는다 ──
let aiBusy = false;
let aiFirst = true;   // 서버를 켠 뒤 처음 물어볼 때는 AI 모델을 불러오느라 오래 걸린다

$('ai-form').addEventListener('submit', e => { e.preventDefault(); runAi(); });
$('ai-q').addEventListener('keydown', e => {   // Ctrl + Enter 로도 분류한다
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runAi(); }
});
for (const chip of document.querySelectorAll('.example')) {
  chip.addEventListener('click', () => { $('ai-q').value = chip.textContent; runAi(); });
}

// ── 최근 AI 검색: 마지막으로 물어본 질문과 AI가 고른 활동을 홈(워크플로우) 화면 '활동 유형' 옆에 요약해 둔다.
//    진짜 검색은 이 컴퓨터에 기억하고(localStorage), 사용법 안내의 예시 결과는 안내가 끝나면 지운다 ──
let lastAskDemo = null;
function askSummary(data) {
  return {
    question: data.question, at: Date.now(),
    ncs: (data.needs && data.needs.ncs) || [],
    results: data.results.filter(r => !r.below).slice(0, 3)
      .map(r => ({ title: r.title, score: r.score, fit: r.fit || '', reason: (r.reason || '').trim(), file: r.file })),
  };
}
function saveLastAsk(data, demo) {
  const sum = askSummary(data);
  if (demo) lastAskDemo = sum; else localStorage.setItem('lastAsk', JSON.stringify(sum));
  renderLastAsk();
}
function renderLastAsk() {
  const box = $('last-ask');
  let a = lastAskDemo;
  if (!a) try { a = JSON.parse(localStorage.getItem('lastAsk') || 'null'); } catch { a = null; }
  box.replaceChildren();
  const again = text => {
    const b = add(box, 'button', text);
    b.type = 'button';
    b.className = 'plain';
    b.addEventListener('click', () => {
      setView('search-ai');
      window.scrollTo(0, 0);
      if (a) $('ai-q').value = a.question;
      $('ai-q').focus();
    });
  };
  if (!a) {
    add(box, 'p', '아직 AI에게 물어본 내용이 없어요. AI 기반 검색에서 자기소개서 문항처럼 물어보면, 질문과 AI가 고른 활동이 여기에 요약돼요.')
      .className = 'la-empty';
    again('AI 기반 검색으로');
    return;
  }
  add(box, 'p', `“${a.question}”`).className = 'la-q';
  const when = add(box, 'p', new Date(a.at).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }));
  when.className = 'la-when';
  if (a === lastAskDemo) add(when, 'span', '사용법 안내 예시').className = 'la-demo';
  if (a.ncs && a.ncs.length) {   // 예전에 저장된 요약에는 ncs 가 없다
    const tags = add(box, 'p');
    tags.className = 'tags';
    add(tags, 'b', '필요한 직업기초능력');
    for (const n of ncsText(a.ncs)) add(tags, 'span', n);
  }
  if (a.results.length) {
    const ul = add(box, 'ul');
    ul.className = 'la-list';
    for (const r of a.results) {
      const li = add(ul, 'li');
      add(li, 'b', `${r.score}%`);
      add(li, 'span', r.title).className = 't';
      add(li, 'span', r.reason || (r.fit ? `적합도 ${r.fit}` : '')).className = 'r';
    }
  } else add(box, 'p', '맞는 활동을 찾지 못했어요.').className = 'la-empty';
  again('AI 기반 검색에서 다시 보기');
}

// 사용법 안내 중에는 진짜 AI 대신 미리 준비한 예시 결과를 보여 준다 (기록이 없어도, AI 가 꺼져 있어도 따라 할 수 있게)
let aiDemo = false;
function demoAiData(question) {
  const r = (title, score, fit, reason, shows, start, end, skills, ncs, why, activity) =>
    ({ title, score, fit, reason, shows: ncs.slice(0, 2), start, end, ncs, rag: score - 4, meaning: score - 9, keyword: score - 20, why, file: '', activity });
  return {
    question, enough: true, relevant: 50, llm: '예시',
    needs: { ncs: ['팀웍능력', '갈등관리능력', '문제처리능력'], types: [] },
    results: [
      r('캡스톤디자인 · 스마트팜 자동 환기 시스템', 91, '높음',
        ' 팀원 4명과 역할을 나눠 센서 오작동 원인을 함께 찾아 고친 과정이 질문과 딱 맞아요.',
        ['협업능력', '문제해결능력'], '2025-09-01', '2025-12-12', ['협업능력', '문제해결능력', '직무 전문성'],
        ['팀웍능력', '문제처리능력'], ['팀 프로젝트', '문제 해결'],
        '온습도 센서로 비닐하우스 창을 자동으로 여닫는 장치를 만들고, 센서 오작동을 팀원과 함께 분석해 고친 프로젝트.'),
      r('교내 AI 해커톤 (팀장)', 78, '높음',
        ' 마감 직전 의견 충돌을 조율해 결과물을 완성한 경험이라 협업 근거로 쓸 수 있어요.',
        ['협업능력', '리더십'], '2025-07-18', '2025-07-19', ['리더십', '협업능력', '창의성'],
        ['갈등관리능력', '리더십능력'], ['해커톤', '팀장'],
        '무박 2일 해커톤에서 팀장을 맡아 역할을 나누고, 의견 충돌을 조율해 AI 학습 도우미 시제품을 완성한 활동.'),
      r('지역 아동센터 학습 멘토링 봉사', 54, '보통',
        ' 다른 멘토들과 수업 방식을 맞춘 경험이 있지만, 문제 해결 과정은 드러나지 않아요.',
        ['협업능력'], '2025-03-04', '2025-06-20', ['책임감 및 성실성', '의사소통능력'],
        ['팀웍능력', '경청능력'], ['봉사', '멘토링'],
        '지역 아동센터 초등학생에게 주 2회 수학을 가르치고, 다른 멘토들과 수업 방식을 맞춘 봉사 활동.'),
    ],
  };
}
async function demoAi(question) {
  aiBusy = true;
  setTour('asking');
  $('ai-run').disabled = true;
  $('ai-state').textContent = '분류하는 중... (사용법 안내용 예시)';
  await new Promise(done => setTimeout(done, calm.matches ? 300 : 1800));
  aiDemo = true;
  const demo = demoAiData(question);
  renderAi(demo);
  saveLastAsk(demo, true);   // 홈 화면 '최근 AI 검색'에도 (예시로) 올린다
  $('ai-head').textContent = '사용법 안내용 예시 결과예요 (내 기록이 아니에요) · ' + $('ai-head').textContent;
  $('ai-state').textContent = '예시 결과를 보여 드렸어요.';
  aiBusy = false;
  $('ai-run').disabled = false;
  setTour('result');
  // 결과(필요한 분류부터)가 화면 위쪽에 오게 내린다
  const top = $('ai-needs').getBoundingClientRect().top + window.scrollY - 90;
  window.scrollTo({ top, behavior: calm.matches ? 'auto' : 'smooth' });
}
function clearAiDemo() {   // 안내가 끝나면 예시 결과를 지우고, 이제 진짜로 물어볼 수 있게 한다
  if (!aiDemo) return;
  aiDemo = false;
  $('ai-results').replaceChildren();
  $('ai-results').hidden = $('ai-head').hidden = $('ai-needs').hidden = true;
  $('ai-state').textContent = '';
  $('ai-q').value = '';
  lastAskDemo = null;
  renderLastAsk();
}

async function runAi() {
  if (aiBusy) return;
  if (tour === 'ask' || tour === 'asking') {   // 사용법 안내: 칸이 비어 있으면 예시 질문으로 채운다
    if (!$('ai-q').value.trim()) $('ai-q').value = '팀원과 협업하여 문제를 해결한 경험을 서술하시오';
    return demoAi($('ai-q').value.trim());
  }
  const question = $('ai-q').value.trim();
  if (!question) { $('ai-state').textContent = '프롬프트를 적어 주세요.'; $('ai-q').focus(); return; }
  aiBusy = true;
  $('ai-run').disabled = true;
  $('ai-state').textContent = aiFirst
    ? '분류하는 중... (처음 한 번은 AI 모델을 불러오느라 1분쯤 걸릴 수 있어요)' : '분류하는 중...';
  try {
    const res = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `서버 오류 (${res.status})`);
    aiFirst = false;
    renderAi(data);
    saveLastAsk(data, false);   // 홈 화면 '최근 AI 검색'에 요약해 둔다
    $('ai-state').textContent = data.enough ? '연관성 높은 활동을 찾았습니다.' : '관련 활동이 부족합니다.';
  } catch (err) {
    $('ai-state').textContent = '분류하지 못했습니다: ' + err.message;
  } finally {
    aiBusy = false;
    $('ai-run').disabled = false;
  }
}

// 판단 과정을 한 줄씩 차례로 띄우고, 그 아래에 연관성 높은 순으로 활동을 보여 준다
function renderAi(data) {
  const out = $('ai-results'), head = $('ai-head');   // 판단 과정(단계별 줄)은 화면에 보여 주지 않는다

  // Qwen 이 고른 '이 요청이 묻는 분류'
  const needs = $('ai-needs');
  needs.replaceChildren();
  needs.hidden = !data.needs;
  if (data.needs) {
    add(needs, 'h3', 'AI가 고른 필요한 분류');
    tagRow(needs, '직업기초능력', ncsText(data.needs.ncs), '없음');
    if (data.needs.types.length) tagRow(needs, '활동 유형', data.needs.types, '없음');
  }

  out.replaceChildren();
  head.textContent = `연관성 높은 순 (상위 ${data.results.length}건${data.enough ? '' : ' · 참고용'})`
    + (data.needs ? ' · 연관성 = 검색 40% + AI 판단 60%' : '');
  head.hidden = out.hidden = !data.results.length;
  for (const r of data.results) {
    const li = add(out, 'li');
    if (r.below) li.className = 'below';
    const score = add(li, 'div');
    score.className = 'ai-score';
    add(score, 'b', `${r.score}%`);
    const bar = add(score, 'span');
    bar.className = 'meter-bar';
    add(bar, 'i').style.width = `${Math.max(0, Math.min(100, r.score))}%`;

    const main = add(li, 'div');
    main.className = 'ai-main';
    add(main, 'span', r.title).className = 'name';
    if (r.fit) {   // Qwen 의 판단: 적합도 딱지 + 이유 + 이 활동이 보여 주는 (요청에 필요한) 직업기초능력
      const reason = add(main, 'span');
      reason.className = 'ai-reason';
      add(reason, 'span', `적합도 ${r.fit}`).className = `fit fit-${r.fit}`;
      reason.append(r.reason || '');
    }
    if (r.shows && r.shows.length) {
      const tags = add(main, 'p');
      tags.className = 'tags';
      add(tags, 'b', '보여 주는 능력');
      for (const name of r.shows) add(tags, 'span', name);
    }
    const period = r.end && r.end !== r.start ? ` ~ ${r.end}` : '';
    add(main, 'span', (r.start || '날짜 없음') + period + (r.below ? ` · 기준(${data.relevant}%) 미만` : '')).className = 'when';
    if (r.ncs && r.ncs.length) {
      const tags = add(main, 'p');
      tags.className = 'tags';
      add(tags, 'b', '직업기초능력');
      for (const text of ncsText(r.ncs)) add(tags, 'span', text);
    }
    const why = (r.rag == null ? [] : [`검색 ${r.rag}%`]).concat(r.meaning === null ? [] : [`의미 ${r.meaning}%`],
                                                                 [`키워드 ${r.keyword}%`], r.why);
    add(main, 'span', '근거: ' + why.join(' · ')).className = 'why';

    const acts = add(li, 'div');
    acts.className = 'ai-acts';
    const it = records.find(x => x.file === r.file);
    // 꺼내 쓰기: 이 활동을 자기소개서에 바로 쓸 수 있게 정리해 보여 주고 복사한다
    const pull = add(acts, 'button', '✍ 꺼내 쓰기');
    pull.type = 'button';
    pull.className = 'btn pull-btn';
    pull.setAttribute('aria-expanded', 'false');
    pull.addEventListener('click', () => pullOut(li, pull, data.question, r, it));
    const go = add(acts, 'button', '타임라인에서 보기');
    go.type = 'button';
    go.className = 'plain';
    if (it) go.addEventListener('click', () => showRecord(it)); else go.disabled = true;
  }
  if (typeof renderTour === 'function' && tourReady) renderTour();   // 안내 중이면 첫 '꺼내 쓰기' 를 가리킨다
}

// ── 꺼내 쓰기: 고른 활동을 자기소개서에 붙여 넣을 재료로 정리한다 (문항 · 활동 · 직업기초능력 · 내용 · 이유 · 메모 + 쓰는 순서) ──
function pullText(question, r, it) {
  const period = r.start ? ` (${r.start}${r.end && r.end !== r.start ? ' ~ ' + r.end : ''})` : '';
  const what = r.activity || (it && it.activity) || '';
  const memo = it && it.memo;
  const lines = [];
  if (question) lines.push(`[자기소개서 문항] ${question}`);
  lines.push(`[활동] ${r.title}${period}`);
  if (r.shows && r.shows.length) lines.push(`[보여 줄 직업기초능력] ${r.shows.join(', ')}`);
  if (what) lines.push(`[활동 내용] ${what}`);
  if (r.reason) lines.push(`[이 활동을 고른 이유] ${r.reason.trim()}`);
  if (memo) lines.push(`[내 메모] ${memo}`);
  lines.push('', '[이렇게 써 보세요]',
    `1. 상황: ${r.title}${period}에서`,
    '2. 내 역할: 내가 맡은 일',
    `3. 행동: ${(r.shows && r.shows.length ? r.shows.join(' · ') : '능력')}을(를) 보여 준 구체적인 행동`,
    '4. 결과 · 배운 점: 숫자나 변화로 드러난 결과');
  return lines.join('\\n');
}
async function copyText(text) {
  try {   // 1.5초 안에 답이 없으면(창에 초점이 없을 때 등) 아래 방법으로
    const ok = await Promise.race([navigator.clipboard.writeText(text).then(() => true),
                                   new Promise(done => setTimeout(() => done(false), 1500))]);
    if (ok) return true;
  } catch (e) { /* http 로 다른 컴퓨터에서 열면 막힌다: 아래 방법으로 */ }
  const area = document.createElement('textarea');
  area.value = text;
  area.style.cssText = 'position:fixed;opacity:0';
  document.body.append(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  area.remove();
  return ok;
}
async function pullOut(li, btn, question, r, it) {
  let box = li.querySelector('.pull');
  if (box && btn.getAttribute('aria-expanded') === 'true') {   // 다시 누르면 접는다
    box.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    return;
  }
  const text = pullText(question, r, it);
  if (!box) {
    box = add(li, 'div');
    box.className = 'pull';
    add(box, 'b', '자기소개서 재료');
    add(box, 'pre', text);
    const again = add(box, 'button', '다시 복사');
    again.type = 'button';
    again.className = 'plain';
    again.addEventListener('click', async () => { again.textContent = (await copyText(text)) ? '✓ 복사했어요' : '복사하지 못했어요 (직접 골라 복사하세요)'; });
  }
  box.hidden = false;
  btn.setAttribute('aria-expanded', 'true');
  box.scrollIntoView({ behavior: calm.matches ? 'auto' : 'smooth', block: 'nearest' });
  const ok = await copyText(text);
  if (tour === 'pull') { setTour('pulled'); return; }   // 안내 중에는 오른쪽 말풍선이 대신 알려 준다
  toast({ title: ok ? '자기소개서 재료를 복사했어요' : '정리한 내용을 아래에 펼쳤어요',
          body: ok ? '자기소개서 칸에 붙여 넣기(Ctrl+V · ⌘V)만 하면 돼요.' : '글을 직접 골라 복사해 주세요.' });
}

// 위쪽 줄 오른쪽에 오늘 날짜를 적는다
function showToday() {
  const d = new Date();
  $('today').textContent = `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`;
}

showToday();
renderPending();
setTlMode(tlMode);
route();

var tourReady = false;   // 아래 사용법 안내 코드가 준비되기 전에 renderPending 이 먼저 불려도 괜찮게
// ── 사용법 안내 (처음 쓰는 사람에게 한 단계씩 누를 곳을 알려 준다) ──
// start: 시작하기 → pick: AI 분류 → upload: 파일 끌어다 놓기 → wait: AI 정리 기다리기
// → found: 정리 끝, 홈 화면으로 → search: 포트폴리오 검색 → find: AI 기반 검색 고르기
// → ask: 질문하기 → asking: AI 가 찾는 중 → result: 결과 읽는 법 → pull: '꺼내 쓰기' 누르기 → pulled: 복사됨
// → kw-go: 키워드 기반 검색 버튼
// → kw: 키워드로 골라 찾기 → home-go: 홈 화면 '워크플로우' → flow: 워크플로우 화면 설명 → done (끝 또는 건너뜀)
let tour = localStorage.getItem('tour') || 'start';
tourReady = true;
const aiPick = document.querySelector('#intro-pick .pick[data-go="upload"]');
const findPick = document.querySelector('#intro-pick .pick[data-next="intro-find"]');
const aiSearchPick = document.querySelector('#intro-find .pick[data-go="search-ai"]');
const flowPick = document.querySelector('#intro-pick .pick[data-go="home"]');
document.body.append($('coach-res'));   // 오른쪽 말풍선은 화면(움직이는 .view) 밖에 두어야 화면 오른쪽에 딱 붙는다
function coach(box, btn, on) {   // 말풍선을 켜거나 끄고, 가리키는 곳에 퍼지는 테두리를 단다
  $(box).hidden = !on;
  if (!btn) return;
  btn.classList.toggle('coached', on);
  if (on) btn.setAttribute('aria-describedby', box); else btn.removeAttribute('aria-describedby');
}
// 말풍선 내용 채우기: [단계, 제목, 설명, 목록?, 끝 버튼 글?]. 비어 있으면 숨긴다
function fillCoach(box, c, wait) {
  box.hidden = !c;
  box.classList.toggle('wait', !!wait);
  if (!c) return;
  box.replaceChildren();
  add(box, 'span', '사용법 안내 · ' + c[0]).className = 'coach-step';
  add(box, 'b', c[1]);
  add(box, 'span', c[2]);
  if (c[3]) { const ul = add(box, 'ul'); for (const t of c[3]) add(ul, 'li', t); }
  if (c[4]) {
    const end = add(box, 'button', c[4]);
    end.type = 'button';
    end.className = 'coach-next';
    end.addEventListener('click', c[5] || finishTour);
  }
  if (!wait) {
    const skip = add(box, 'button', '안내 건너뛰기');
    skip.type = 'button';
    skip.className = 'coach-skip';
    skip.addEventListener('click', () => setTour('done'));
  }
}
function finishTour() {
  setTour('done');
  toast({ title: '사용법 안내를 마쳤어요 🎉',
          body: "예시는 지웠어요. 이제 내 기록으로 써 보세요. 다시 보려면 처음 화면의 '사용법 안내'를 누르세요." });
}
function setTour(v) {
  if (v === 'done' || v === 'start') { clearAiDemo(); clearDemoRec(); }
  tour = v;
  localStorage.setItem('tour', v);
  renderTour();
}
function renderTour() {
  coach('coach-start', $('intro-start'), tour === 'start');
  coach('coach-pick', aiPick, tour === 'pick');
  coach('coach-find', findPick, tour === 'search');
  coach('coach-ai', aiSearchPick, tour === 'find');
  // 파일 등록 화면 말풍선
  const box = $('coach-up'), steps = {
    upload: ['3단계', '예시 파일로 등록해 봐요',
             "평소에는 공고문, 보고서, 감상문(PDF · 한글 · 워드 · 이미지)을 이 칸에 끌어다 놓고 '등록'을 누르면 AI가 정리해요. "
             + "지금은 아래 버튼으로 예시 파일을 올려 보세요. 사용법 안내 중에는 실제로 저장되지 않아요."],
    wait: ['3단계', 'AI가 정리하고 있어요…', '잠시만 기다리면 아래에 활동 유형 · 직업기초능력 · 일정이 정리된 기록이 나타나요.'],
    found: ['3단계 끝', '✓ 등록하고 정리까지 끝났어요',
            "오른쪽 타임라인의 예시 기록에서 AI가 정리한 활동 유형 · 직업기초능력 · 일정을 확인해 보세요 (예시 기록은 안내가 끝나면 지워져요). "
            + "이제 홈 화면으로 가서 '포트폴리오 검색'을 눌러 정리한 활동을 찾아봐요."],
  }[tour];
  // AI 기반 검색 화면: 6단계 질문하기 → (찾는 중) → 7단계 결과 읽기
  $('ai-q').classList.toggle('coached', tour === 'ask');
  fillCoach($('coach-ask'), {
    ask: ['6단계', "질문을 적고 '분류하기'를 눌러 보세요",
          '위 칸에 자기소개서 문항이나 찾고 싶은 경험을 적어요. 예시 버튼을 누르면 그 문장으로 바로 찾아요.',
          ['예: "팀원과 협업하여 문제를 해결한 경험을 서술하시오" (비워 두고 눌러도 이 질문으로 해 봐요)',
           'AI가 질문에 필요한 직업기초능력을 먼저 고르고, 내 기록 가운데 맞는 활동을 찾아요',
           '지금은 사용법 안내라서, 미리 준비한 예시 결과가 바로 나와요']],
    asking: ['6단계', 'AI가 내 기록을 살펴보고 있어요…', '질문을 이해하고 맞는 활동을 고르는 중이에요. 잠시만 기다려 주세요.'],
  }[tour], tour === 'asking');
  // 화면 오른쪽 말풍선 (결과를 가리지 않게): 지금 보고 있는 화면에 맞는 단계만 보여 준다
  const onSearch = !$('view-search').hidden && intro.hidden, mode = $('view-search').dataset.mode;
  const side = {
    result: onSearch && mode === 'ai' && ['7단계', 'AI가 찾은 결과 보는 법', '왼쪽 결과를 이렇게 읽어요.',
      ['노란 칸: 질문에 필요한 직업기초능력', '%: 질문과 맞는 정도 (높은 순)', '보여 주는 능력: 자기소개서 근거로 쓰기 좋아요'],
      '다음 →', () => setTour('pull')],
    pull: onSearch && mode === 'ai' && ['7단계', "'✍ 꺼내 쓰기'를 눌러 보세요",
      '고른 활동을 자기소개서에 바로 쓸 수 있게 정리해서 복사해 줘요.'],
    pulled: onSearch && mode === 'ai' && ['7단계', '✓ 바로 꺼내 썼어요',
      '정리한 활동이 자기소개서 재료로 복사됐어요. 자기소개서 칸에 붙여 넣기만 하면 돼요.',
      ['문항 · 활동 · 보여 줄 직업기초능력 · 고른 이유가 한 번에', '상황 → 역할 → 행동 → 결과 순서의 쓰는 틀까지'],
      '다음 →', () => setTour('kw-go')],
    'kw-go': onSearch && mode === 'ai' && ['8단계', "오른쪽 위 '키워드 기반 검색'을 눌러 보세요",
      'AI에게 묻는 대신, 내가 조건을 골라 찾는 방법이에요.'],
    kw: onSearch && mode === 'kw' && ['9단계', '키워드를 눌러 골라 찾아요',
      '왼쪽에서 조건을 직접 눌러 보세요. 고른 조건에 맞는 포트폴리오만 아래 검색 결과에 나와요.',
      ['기간별: 그 기간에 한 활동', '활동 유형 · 직업기초능력: 누른 분류가 붙은 활동'],
      '다 해 봤어요 →', () => setTour('home-go')],
    'home-go': intro.hidden && ['10단계', '준비가 됐으면 홈 화면으로',
      "홈 화면에서 '워크플로우'를 누르면 전체 일정과 활동을 한눈에 볼 수 있어요.",
      null, '홈 화면으로 가기 →', () => openIntro('intro-pick')],
    flow: intro.hidden && !$('view-home').hidden && ['마지막', '워크플로우: 한눈에 모아 봐요',
      '지금까지 올리고 물어본 내용을 이 화면에 모아 요약해 줘요.',
      ['숫자 카드: 전체 기록과 진행 상황', '활동 유형: 내 활동이 어디에 많은지',
       '최근 AI 검색: 방금 물어본 질문과 AI가 고른 활동'],
      '안내 마치기'],
  }[tour];
  document.body.classList.toggle('coach-side', !!side);
  $('card-last-ask').classList.toggle('coached', !!side && tour === 'flow');
  fillCoach($('coach-res'), side);
  $('to-search-kw').classList.toggle('coached', !!side && tour === 'kw-go');
  const firstPull = document.querySelector('#ai-results .pull-btn');
  if (firstPull) firstPull.classList.toggle('coached', !!side && tour === 'pull');
  $('card-search').classList.toggle('coached', !!side && tour === 'kw');
  coach('coach-flow', flowPick, tour === 'home-go');

  // 파일을 끌어다 놓아 모아 두면, 끌어다 놓는 칸 대신 '등록' 버튼을 가리킨다
  const staged = tour === 'upload' && pending.length > 0;
  $('drop').classList.toggle('coached', tour === 'upload' && !staged);
  coach('coach-reg', $('register'), staged);
  if (staged) $('coach-reg-text').textContent =
    `올린 파일 ${pending.length}개가 위에 모였어요. '등록 (${pending.length}개)'를 누르면 AI가 활동 유형 · 직업기초능력 · 일정을 정리해요. `
    + '(사용법 안내 중이라 실제로 저장되지는 않아요)';
  box.hidden = !steps || staged;
  box.classList.toggle('wait', tour === 'wait');
  if (!steps) return;
  box.replaceChildren();
  add(box, 'span', '사용법 안내 · ' + steps[0]).className = 'coach-step';
  add(box, 'b', steps[1]);
  add(box, 'span', steps[2]);
  if (tour === 'upload') {
    const demo = add(box, 'button', '예시 파일 올리기');
    demo.type = 'button';
    demo.className = 'coach-next';
    demo.addEventListener('click', demoStage);
  }
  if (tour === 'found') {
    const next = add(box, 'button', '홈 화면으로 가기 →');
    next.type = 'button';
    next.className = 'coach-next';
    next.addEventListener('click', () => { setTour('search'); openIntro('intro-pick'); });
  }
  const skip = add(box, 'button', '안내 건너뛰기');
  skip.type = 'button';
  skip.className = 'coach-skip';
  skip.addEventListener('click', () => setTour('done'));
}

// ── 메인 화면(시작 화면): 앱을 열면 먼저 '무엇을 할까요?' 고르는 창을 보여 준다.
//    처음 쓰는 사람에게만 그 앞의 '시작하기' 화면부터 보여 준다.
//    주소에 #… 가 붙어 바로 어떤 화면으로 가는 경우는 건너뛴다. 오른쪽 위 로고를 누르면 다시 연다
const intro = $('intro');
const INTRO_STEPS = ['intro-hero', 'intro-pick', 'intro-find'];
function introStep(id) {   // 시작하기 → 고르는 창 → (포트폴리오 검색) AI 기반 · 키워드 기반
  for (const s of INTRO_STEPS) $(s).hidden = s !== id;
  $('tour-btn').hidden = id !== 'intro-hero';   // '사용법 안내' 버튼은 시작 화면에서만
  ($(id).querySelector('.pick.coached') || $(id).querySelector('.pick') || $('intro-start')).focus();
}
function openIntro(id) {
  intro.classList.remove('leave');
  intro.hidden = false;
  renderTour();
  window.scrollTo(0, 0);
  introStep(id);
}
function leaveIntro(then) {
  intro.classList.add('leave');
  setTimeout(() => { intro.hidden = true; renderTour(); }, calm.matches ? 0 : 450);
  then();
}
$('intro-start').addEventListener('click', () => {
  if (tour === 'start') setTour('pick');
  introStep('intro-pick');
});
aiPick.addEventListener('click', () => { if (tour === 'pick') setTour('upload'); });
findPick.addEventListener('click', () => { if (tour === 'search') setTour('find'); });
flowPick.addEventListener('click', () => { if (tour === 'home-go') setTour('flow'); });   // 10단계: 워크플로우 → 마지막 설명
$('to-search-kw').addEventListener('click', () => { if (tour === 'kw-go') setTour('kw'); });
// 5단계: AI 기반 검색을 고르면 그 화면에서 쓰는 법을 이어서 안내한다 (키워드 기반 검색을 고르면 여기서 끝)
for (const b of document.querySelectorAll('#intro-find .pick[data-go]')) b.addEventListener('click', () => {
  if (tour !== 'find') return;
  if (b === aiSearchPick) setTour('ask'); else finishTour();
});
intro.querySelectorAll('.coach-skip').forEach(b => b.addEventListener('click', () => setTour('done')));
$('coach-reg').querySelector('.coach-skip').addEventListener('click', () => setTour('done'));
$('tour-btn').addEventListener('click', () => { setTour('start'); introStep('intro-hero'); });   // 사용법 안내 처음부터
intro.querySelectorAll('[data-next]').forEach(b => b.addEventListener('click', () => introStep(b.dataset.next)));
intro.querySelectorAll('[data-back]').forEach(b => b.addEventListener('click', () => introStep(b.dataset.back)));
intro.querySelectorAll('[data-go]').forEach(b => b.addEventListener('click', () => leaveIntro(() => {
  const go = b.dataset.go;
  setView(go);
  window.scrollTo(0, 0);
  const first = go === 'upload' && tour === 'upload' ? $('pick')
              : go === 'search-ai' ? $('ai-q') : go === 'search-kw' ? $('card-search').querySelector('input, select') : null;
  if (first) setTimeout(() => first.focus(), 50);
})));
renderTour();
renderLastAsk();
// 안내 중이면 그 단계 화면으로 연다
const tourAt = { start: 'intro-hero', pick: 'intro-pick', search: 'intro-pick', find: 'intro-find', 'home-go': 'intro-pick' }[tour];
if (['ask', 'asking', 'result', 'pull', 'pulled', 'kw-go', 'kw'].includes(tour)) {   // 검색 안내 중이면 그 화면으로
  if (['asking', 'result', 'pull', 'pulled'].includes(tour)) setTour('ask');   // 예시 결과는 새로 고치면 사라지니 다시 묻기부터
  if (!location.hash) showView(tour === 'kw' ? 'search-kw' : 'search-ai');
} else if (tour === 'flow') {
  if (location.hash) setView('home');   // 마지막 설명은 워크플로우 화면에서
} else if (!location.hash || tourAt) openIntro(tourAt || 'intro-pick');
refresh();
loadSchedules();
</script>
</body>
</html>
""".replace("__MAX_MB__", str(MAX_MB)).replace("__MEMO_MAX__", str(MEMO_MAX)).replace(
    "__ASK_MAX__", str(ASK_MAX)).replace("__RELEVANT__", str(getattr(ek, "RELEVANT", 50))).replace(
    # 스크립트 안에 그대로 넣으므로 '<' 는 풀어 써서 분류 이름이 태그로 읽히지 않게 한다
    "__OPTIONS__", json.dumps(FILTER_OPTIONS, ensure_ascii=False).replace("<", "\\u003c"))


def startup() -> None:
    """서버를 켜기 전에 한 번: 남은 임시 파일 정리, 예전 기록 채우기, 알림 확인 시작"""
    UPLOADS.mkdir(parents=True, exist_ok=True)
    for stale in UPLOADS.glob(".tmp-*"):  # 지난번에 분석 도중 꺼져서 남은 임시 파일 정리
        discard(stale)
    try:
        backfill_apply()  # 예전에 등록한 기록에 신청 기간 채우기
    except Exception as e:
        print(f"예전 기록의 신청 기간을 채우지 못했습니다 (건너뜀): {e}")
    try:
        backfill_purpose()  # 예전에 등록한 기록에 목적 채우기
    except Exception as e:
        print(f"예전 기록의 목적을 채우지 못했습니다 (건너뜀): {e}")
    try:
        backfill_ncs()  # 예전에 등록한 기록에 직업기초능력 채우기
    except Exception as e:
        print(f"예전 기록의 직업기초능력을 채우지 못했습니다 (건너뜀): {e}")
    threading.Thread(target=alert_loop, daemon=True).start()   # 관심 프로그램 알림 (1분마다 확인)
    resume_jobs()   # 지난번에 분류를 마치지 못한 기록이 있으면 이어서
    warm_soon()     # 모델을 미리 메모리에 올려 둔다


if __name__ == "__main__":
    startup()
    app.run(host="127.0.0.1", port=5000)   # 이 컴퓨터에서만 열린다
