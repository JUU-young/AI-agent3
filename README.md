# 문서·이미지 → 키워드 추출 (터미널 버전)

파일을 넣으면 **분야 키워드 3개 / 날짜 / 프로그램 내용**을 터미널에 출력합니다.

- 문서(PDF, DOCX, PPTX, TXT): 파서로 글자 추출 (PPTX 는 슬라이드 글자·표·발표자 노트, 그림만 있으면 Qwen 이 그림 속 글자를 읽음)
- 이미지(JPG, PNG 등) · 스캔 PDF: Qwen 이 이미지를 보고 글자를 받아 적음 (EasyOCR 을 설치했으면 Qwen 이 안 될 때 대신 씀)
- 정리: Qwen (기본은 Ollama 로컬 `qwen3.5:4b`)이 문서를 읽고 활동을 한두 문장으로 요약한 뒤, 분야 키워드 3개와 활동 유형 · 핵심 역량 · 직업기초능력을 고릅니다.
  최종 분류는 'Qwen 요약을 단어 사전 + 의미 유사도로 잰 점수 55% + Qwen 이 고른 순위 45%' 로 정합니다.
  Ollama 가 꺼져 있으면 예전 방식(단어 사전 + 의미 유사도)으로 자동으로 돌아갑니다.

## 1. 설치 (한 번만)

```bash
# 파이썬 3.10 이상
python -m venv .venv
# Windows: .venv\Scripts\activate    Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt       # 가벼운 패키지만 (약 240MB). PyTorch 는 필요 없습니다

# AI 는 전부 Ollama 가 맡습니다 — https://ollama.com 에서 설치 후
ollama pull qwen3.5:4b                # 분류 · 요약 · 이미지 글자 읽기 (약 4GB)
ollama pull qwen3-embedding:0.6b      # 의미 검색 · 분류 점수 (약 640MB)
```

## 2. 실행

```bash
python extract_keywords.py 안내문.pdf
python extract_keywords.py 포스터.jpg 기록.docx 메모.txt   # 여러 개 한 번에
python extract_keywords.py 포스터.jpg --show-text          # OCR로 읽은 원문도 같이 보기
python extract_keywords.py 포스터.jpg --json               # JSON으로 출력
```

출력 예시:

```
============================================================
파일: 포스터.jpg
------------------------------------------------------------
분야: AI, 해커톤, 팀프로젝트
날짜: 2026-07-10 ~ 2026-07-11
프로그램 내용: 교내에서 열리는 1박 2일 AI 해커톤으로 ...
============================================================
```

이미지 한 장을 읽는 데 Qwen 으로 10~30초쯤 걸립니다.

## 3. 설정 (선택, 환경변수)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `QWEN_BASE_URL` | `http://localhost:11434/v1` | OpenAI 호환 주소 (Ollama, vLLM, DashScope 모두 가능) |
| `QWEN_MODEL` | `qwen3.5:4b` | 모델 이름 |
| `QWEN` | `on` | `off` 면 Qwen 없이 단어 사전 방식만 사용 |
| `QWEN_TIMEOUT` | `180` | Qwen 응답을 기다리는 최대 초 |
| `KEEP_ALIVE` | `30m` | 모델을 쓴 뒤 Ollama 가 메모리에 붙들어 두는 시간 (앱을 켜거나 화면을 열 때 미리 올려 둠) |
| `QWEN_API_KEY` | `ollama` | 클라우드 쓸 때만 실제 키 |
| `EMBED_MODEL` | `qwen3-embedding:0.6b` | 임베딩 모델. `intfloat/multilingual-e5-small` 처럼 주면 sentence-transformers 로 돌림 (따로 설치) |
| `OCR_LANGS` | `ko,en` | EasyOCR 언어 (EasyOCR 을 설치했을 때만) |
| `OCR_MIN_CONFIDENCE` | `0.3` | 이 값보다 신뢰도 낮은 OCR 줄은 버림 |
| `OCR_GPU` | `off` | NVIDIA GPU가 있으면 `on` |

예: `QWEN_MODEL=qwen3.5:9b python extract_keywords.py a.pdf` (PC가 넉넉하면 큰 모델이 분류를 더 잘합니다)

이미 저장된 기록을 Qwen 으로 다시 분류하려면: `python extract_keywords.py --reclassify` (웹 화면에서 '분류 직접 고르기' 로 고친 기록은 건드리지 않습니다)

웹 화면에서 여러 파일을 한 번에 등록하면, 기본값('같은 활동끼리 묶기')에서는 Qwen 이 문서마다 어떤 활동을 다루는지 보고 같은 활동(예: 공고문 + 감상문)끼리만 기록 1건으로 묶고, 다른 활동은 따로 기록합니다. 진행 기간이 똑같은 문서도 같은 활동으로 봅니다.

관심(☆) 표시한 활동은 신청 시작 · 신청 마감 · 프로그램 시작 **일주일 전 · 하루 전 · 12시간 전**에 알림이 옵니다. `python app.py` 가 켜져 있는 동안 1분마다 확인하며, 맥은 알림 센터에 띄우고 웹 화면을 열어 두었으면 화면 오른쪽 위에도 보여 줍니다 (다른 운영체제는 브라우저 알림). 문서에 시각이 없으므로 시작은 그날 오전 9시, 마감은 그날 밤 23:59 기준입니다. 보낸 알림은 `alerts.json` 에 남아 같은 알림이 두 번 오지 않습니다.

## 설치형 프로그램 (비전공자용 배포)

`launcher.py` 가 설치형 프로그램의 시작점입니다. 더블클릭하면 서버를 켜고 브라우저를 엽니다.

- **처음 실행 마법사(`/setup`)**: AI 엔진(Ollama)이 없으면 설치하고(윈도우는 자동, 맥은 다운로드 페이지 안내), 모델 두 개(약 4.6GB)를 진행 막대와 함께 받은 뒤 활동 기록 화면으로 넘어갑니다.
- **기록 저장 위치**: 윈도우 `%APPDATA%\ActivityRecord`, 맥 `~/Library/Application Support/ActivityRecord` (프로그램을 지우거나 새로 깔아도 남습니다).
- **작업 표시줄 아이콘**: '열기' · '종료'. 이미 켜져 있을 때 다시 실행하면 화면만 다시 엽니다.

### 윈도우 설치 파일 만들기

- 윈도우 PC에서: Python 3.11+ 와 [Inno Setup 6](https://jrsoftware.org/isinfo.php) 을 설치하고 `packaging\build_windows.bat` 실행 → `dist\활동기록-설치-0.1.0.exe`
- 맥에서: GitHub 에 올린 뒤 Actions 탭 → **Windows 설치 파일 만들기** → Run workflow → 끝나면 Artifacts 에서 받기

설치 파일은 관리자 권한 없이 내 사용자 폴더에 설치되고, 시작 메뉴 · 바탕화면 아이콘을 만듭니다.
설치 파일에는 글꼴(서울남산체)도 함께 들어갑니다. 빼려면 `EXCLUDE_FONTS=1` 로 빌드하세요.
