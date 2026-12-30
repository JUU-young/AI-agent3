#!/usr/bin/env python3
"""문서·이미지 → 프로그램 이름 / 날짜 / 분야 키워드 / 활동 유형 3개 / 직업기초능력 3개 / 내용 을 뽑아 자동 기록
(무료, 전부 내 컴퓨터에서 실행. 단서 단어 사전 + 문장의 뜻을 숫자로 바꾸는 임베딩 모델로 분류하고 검색합니다)

1) 저장할 때(색인): 활동의 제목·내용을 임베딩 모델(multilingual-e5-small)로 숫자 벡터로 바꿔 activities.json 에
   같이 저장한다. 활동 유형·직업기초능력은 '단어 사전 점수 50% + 분류 설명 문장과의 의미 유사도 50%' 로 상위 3개.
2) 문항으로 찾을 때(--ask): 문항도 벡터로 바꿔 활동들과 비교한다. 연관성 = 의미 유사도 75% + 키워드 일치(BM25) 25%.
3) 판단 루프: 연관성 50% 이상인 활동이 2건 미만이면 스스로 다음 단계를 밟는다
   (문항에서 직업기초능력 뽑기 → 비슷한 말로 넓히기 → 그래도 없으면 '관련 활동이 부족해요').

설치:
    pip install -r requirements.txt   (AI 는 Ollama 가 맡는다:  ollama pull qwen3.5:4b  ·  ollama pull qwen3-embedding:0.6b)
    (임베딩 모델은 처음 쓸 때 한 번, 약 500MB 를 자동으로 내려받습니다. 없어도 단어 사전·키워드만으로 동작합니다)

사용법:
    python extract_keywords.py 파일1 [파일2 ...]       읽어서 activities.json 에 자동 저장 → 전체 출력
    python extract_keywords.py --ask "문항"            자기소개서 문항과 연관성 높은 활동 상위 5개 찾기
    python extract_keywords.py                         저장된 전체를 날짜별로 출력
    python extract_keywords.py --by grade              학년·학기별로 묶어 출력 (입학 연도 필요)
    python extract_keywords.py --by type               활동 유형별로 묶어 출력
    python extract_keywords.py --by ncs                직업기초능력별로 묶어 출력
    python extract_keywords.py --admission 2023        입학 연도 저장 (한 번만 하면 기억)
    python extract_keywords.py -k AI                   'AI' 가 들어간 것만 출력
    python extract_keywords.py --remove 파일이름        기록에서 빼기
    python extract_keywords.py --clear                 기록 전부 지우기
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import sys
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

# 기록을 저장하는 폴더. 기본은 이 파일이 있는 폴더, 설치형(launcher.py)은 사용자 폴더(ACTIVITY_DATA_DIR)를 쓴다
DATA_DIR = Path(os.getenv("ACTIVITY_DATA_DIR") or Path(__file__).parent)
DB = DATA_DIR / "activities.json"
SETTINGS = DATA_DIR / "settings.json"    # 입학 연도 저장

OCR_LANGS = [s.strip() for s in os.getenv("OCR_LANGS", "ko,en").split(",") if s.strip()]
OCR_MIN_CONFIDENCE = float(os.getenv("OCR_MIN_CONFIDENCE", "0.3"))
OCR_GPU = os.getenv("OCR_GPU", "off").lower() in ("on", "1", "true", "yes")

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
TEXT_EXT = {".txt", ".md", ".csv"}

# 'OO: ...' 형태라 제목·내용·키워드에서 빼는 줄
LABEL_LINE = re.compile(r"^[\W_]*([가-힣]{1,4}\s*)?(일시|장소|기간|일자|문의|대상|주최|주관|접수|연락처|담당|신청\s*방법|발표자|작성자|제출자|성명|이름|학번|소속|학과|지도\s*교수)\s*[:：]")

# 검색 키워드로 쓸모없는 흔한 명사들 (결과가 아쉬우면 여기에 추가)
STOPWORDS = {
    "참가", "참가자", "참여", "모집", "신청", "안내", "진행", "예정", "관련", "대상", "내용", "기간", "일시",
    "장소", "문의", "방법", "경우", "이상", "이하", "포함", "가능", "기타", "사항", "다음", "확인",
    "학생", "학년", "학기", "명", "개", "회", "시간", "오전", "오후", "년", "월", "일", "제출",
    "본인", "우리", "저희", "이번", "당일", "교내", "전체", "활동", "프로그램", "때", "것", "수", "등", "및",
}

# ───────── 분류 사전 (단어가 글에 나올 때마다 1점, 제목에 나오면 2점 더. 자유롭게 고치세요) ─────────
ACTIVITY_TYPES = {
    "전공 및 학업": ["전공", "수업", "강의", "과목", "과제", "학점", "성적", "시험", "중간고사", "기말", "교수", "튜터링", "복수전공", "부전공"],
    "프로젝트 및 캡스톤디자인": ["프로젝트", "캡스톤", "졸업작품", "팀프로젝트", "설계", "구현", "시제품", "프로토타입", "개발 과제"],
    "연구 및 학부연구생": ["연구", "학부연구생", "연구실", "랩실", "논문", "학회 발표", "실험", "연구원", "학술"],
    "공모전 및 대외활동": ["공모전", "해커톤", "경진대회", "대회", "챌린지", "서포터즈", "기자단", "홍보대사", "대외활동", "앰배서더", "아이디어톤"],
    "인턴 및 현장실습": ["인턴", "현장실습", "실습생", "체험형", "채용연계", "기업", "회사", "출근", "직무체험"],
    "아르바이트": ["아르바이트", "알바", "시급", "매장", "파트타임", "근로장학", "카페", "편의점"],
    "동아리 및 학생회": ["동아리", "학생회", "학회", "소모임", "스터디", "총학", "과대", "집행부", "운영진", "부원"],
    "봉사활동": ["봉사", "자원봉사", "멘티", "교육봉사", "재능기부", "기부", "나눔", "복지관"],
    "자격증 및 교육": ["자격증", "기사", "산업기사", "토익", "토플", "오픽", "어학", "부트캠프", "교육과정", "수료", "연수", "특강", "취득", "합격"],
    "AI 활용 및 개발 활동": ["ai", "인공지능", "머신러닝", "딥러닝", "챗gpt", "chatgpt", "gpt", "llm", "생성형", "파이썬", "python", "코딩", "개발", "앱", "웹", "서버", "데이터"],
}
OTHER_TYPE = "기타"                                       # 위 어디에도 단서가 없을 때

# ───────── 분류 설명 문장 (활동의 '뜻' 이 이 문장과 얼마나 비슷한지가 분류 점수의 절반. 자유롭게 고치세요) ─────────
# 단어 사전에 없는 표현도 잡으려는 것: '봉사' 라는 말이 없어도 "아이들에게 무료로 공부를 가르쳤다" 면 봉사활동과 뜻이 가깝다
TYPE_HINTS = {
    "전공 및 학업": "전공 수업을 듣고 과제와 시험을 준비하며 학점을 관리한 학업 활동",
    "프로젝트 및 캡스톤디자인": "팀을 이루어 주제를 정하고 설계부터 구현까지 결과물을 만들어 낸 프로젝트나 캡스톤디자인, 졸업작품",
    "연구 및 학부연구생": "연구실에서 학부연구생으로 실험을 하고 논문을 읽거나 쓰며 연구에 참여한 활동",
    "공모전 및 대외활동": "공모전·경진대회·해커톤에 참가하거나 서포터즈·기자단 같은 학교 밖 대외활동을 한 경험",
    "인턴 및 현장실습": "기업이나 기관에 출근해 인턴이나 현장실습으로 실제 업무를 경험한 활동",
    "아르바이트": "매장이나 카페 등에서 시급을 받고 일한 아르바이트나 근로장학 경험",
    "동아리 및 학생회": "동아리나 학생회, 학회, 스터디 모임에서 부원이나 운영진으로 활동한 경험",
    "봉사활동": "대가 없이 다른 사람을 돕는 봉사활동이나 교육봉사, 재능기부, 나눔 활동",
    "자격증 및 교육": "자격증이나 어학 점수를 취득하고, 교육 과정·연수·특강을 듣고 수료한 활동",
    "AI 활용 및 개발 활동": "인공지능이나 생성형 AI를 활용하거나, 코딩으로 프로그램·앱·웹 서비스를 개발한 활동",
}
# ───────── 직업기초능력 (NCS 10개 영역 · 34개 하위능력). 분류는 하위능력으로 붙이고, 영역은 묶어 볼 때 쓴다 ─────────
NCS_AREAS = {
    "의사소통능력": ["문서이해능력", "문서작성능력", "경청능력", "의사표현능력", "기초외국어능력"],
    "수리능력": ["기초연산능력", "기초통계능력", "도표분석능력", "도표작성능력"],
    "문제해결능력": ["사고력", "문제처리능력"],
    "자기개발능력": ["자아인식능력", "자기관리능력", "경력개발능력"],
    "자원관리능력": ["시간관리능력", "예산관리능력", "물적자원관리능력", "인적자원관리능력"],
    "대인관계능력": ["팀웍능력", "리더십능력", "갈등관리능력", "협상능력", "고객서비스능력"],
    "정보능력": ["컴퓨터활용능력", "정보처리능력"],
    "기술능력": ["기술이해능력", "기술선택능력", "기술적용능력"],
    "조직이해능력": ["국제감각", "조직체제이해능력", "경영이해능력", "업무이해능력"],
    "직업윤리": ["근로윤리", "공동체윤리"],
}
NCS_SKILLS = {
    "문서이해능력": ["문서", "공문", "매뉴얼", "설명서", "독해", "문헌", "자료 조사", "읽기"],
    "문서작성능력": ["보고서", "기획서", "제안서", "글쓰기", "작성", "논문", "자기소개서", "기사", "감상문", "포트폴리오"],
    "경청능력": ["경청", "상담", "인터뷰", "의견 수렴", "공감", "멘토링", "질의응답"],
    "의사표현능력": ["발표", "프레젠테이션", "토론", "스피치", "설득", "피칭", "말하기"],
    "기초외국어능력": ["영어", "외국어", "토익", "토플", "오픽", "어학", "번역", "통역", "한국어"],
    "기초연산능력": ["계산", "연산", "수학", "산술", "단가"],
    "기초통계능력": ["통계", "평균", "확률", "분포", "설문", "spss", "회귀"],
    "도표분석능력": ["도표", "그래프", "차트", "지표", "추이", "수치"],
    "도표작성능력": ["시각화", "그래프", "차트", "엑셀", "대시보드", "인포그래픽", "도식"],
    "사고력": ["아이디어", "창의", "논리", "비판적", "사고", "발상", "브레인스토밍", "디자인씽킹", "융합"],
    "문제처리능력": ["문제", "해결", "원인", "개선", "오류", "대안", "해결책", "트러블슈팅"],
    "자아인식능력": ["자기이해", "적성", "흥미", "강점", "성찰", "회고", "진로 탐색"],
    "자기관리능력": ["자기관리", "자기계발", "습관", "루틴", "꾸준", "목표 설정", "스트레스"],
    "경력개발능력": ["진로", "취업", "경력", "커리어", "채용", "직무", "이력서", "역량 강화"],
    "시간관리능력": ["일정", "기한", "마감", "시간 관리", "스케줄", "병행", "계획"],
    "예산관리능력": ["예산", "비용", "지원금", "회계", "정산", "경비", "재정", "활동비"],
    "물적자원관리능력": ["장비", "물품", "재고", "자재", "시설", "기자재", "부품", "재료"],
    "인적자원관리능력": ["인력", "역할 분담", "배치", "인원", "섭외", "구성원"],
    "팀웍능력": ["팀", "협업", "협력", "팀원", "공동", "함께", "팀프로젝트"],
    "리더십능력": ["팀장", "리더", "회장", "대표", "총괄", "주도", "이끌", "운영진"],
    "갈등관리능력": ["갈등", "의견 차이", "중재", "조율", "충돌"],
    "협상능력": ["협상", "합의", "계약", "제휴", "후원", "거래"],
    "고객서비스능력": ["고객", "서비스", "응대", "민원", "만족도", "손님", "이용자", "안내"],
    "컴퓨터활용능력": ["컴퓨터", "엑셀", "파워포인트", "ppt", "오피스", "소프트웨어", "코딩", "프로그래밍", "ai", "툴"],
    "정보처리능력": ["정보", "데이터", "검색", "수집", "데이터베이스", "sql", "크롤링", "분석"],
    "기술이해능력": ["기술", "원리", "공학", "이론", "아두이노", "회로", "알고리즘", "센서"],
    "기술선택능력": ["기술 선택", "도구", "선정", "검토", "장단점", "비교 분석"],
    "기술적용능력": ["적용", "구현", "개발", "제작", "실습", "시제품", "프로토타입", "메이킹"],
    "국제감각": ["국제", "해외", "글로벌", "외국인", "교환학생", "유학생", "다문화", "문화 교류"],
    "조직체제이해능력": ["조직", "부서", "체계", "규정", "기관", "직급", "행정"],
    "경영이해능력": ["경영", "사업", "전략", "마케팅", "창업", "비즈니스", "수익", "시장"],
    "업무이해능력": ["업무", "실무", "현장실습", "인턴", "프로세스", "절차", "직무체험"],
    "근로윤리": ["성실", "책임", "근면", "정직", "윤리", "출석", "준수", "보안"],
    "공동체윤리": ["봉사", "나눔", "배려", "공동체", "기부", "예절", "존중", "사회공헌", "서포터즈"],
}
NCS_HINTS = {
    "문서이해능력": "업무 문서나 자료, 공문, 설명서를 읽고 핵심 내용을 정확히 파악한 경험",
    "문서작성능력": "보고서나 기획서, 감상문 같은 글을 목적에 맞게 짜임새 있게 작성한 경험",
    "경청능력": "상대의 말을 끝까지 주의 깊게 듣고 의견을 이해하며 공감한 경험",
    "의사표현능력": "자기 생각을 발표나 토론에서 말로 분명하게 전달하고 설득한 경험",
    "기초외국어능력": "영어 같은 외국어로 읽고 말하며 소통하거나, 외국인과 언어로 교류한 경험",
    "기초연산능력": "업무에 필요한 계산을 정확하게 해서 값을 구한 경험",
    "기초통계능력": "평균이나 비율 같은 통계로 자료의 특성과 경향을 파악한 경험",
    "도표분석능력": "그래프나 도표에 담긴 수치를 읽고 의미를 해석한 경험",
    "도표작성능력": "자료를 그래프나 표, 차트로 알기 쉽게 시각화해서 만든 경험",
    "사고력": "창의적이고 논리적으로 생각해 새로운 아이디어를 내거나 비판적으로 따져 본 경험",
    "문제처리능력": "문제의 원인을 찾아 해결 방법을 세우고 실행해 상황을 개선한 경험",
    "자아인식능력": "자신의 흥미와 적성, 강점과 약점을 돌아보고 이해한 경험",
    "자기관리능력": "스스로 목표를 세우고 생활과 감정을 관리하며 꾸준히 자기계발을 한 경험",
    "경력개발능력": "진로와 직무를 탐색하고 취업과 경력에 필요한 역량을 계획적으로 쌓은 경험",
    "시간관리능력": "일정을 계획하고 마감 기한을 지키며 시간을 효율적으로 쓴 경험",
    "예산관리능력": "주어진 예산과 비용을 계획하고 아껴 쓰며 정산까지 관리한 경험",
    "물적자원관리능력": "장비와 재료, 물품, 시설을 필요한 만큼 확보하고 효율적으로 관리한 경험",
    "인적자원관리능력": "사람들의 역할을 나누어 맡기고 적절한 사람을 섭외하거나 배치한 경험",
    "팀웍능력": "팀원들과 협력하며 각자의 역할을 다해 공동의 목표를 이룬 경험",
    "리더십능력": "팀을 이끌고 구성원에게 동기를 주며 방향을 정해 일을 주도한 경험",
    "갈등관리능력": "구성원 사이의 의견 차이나 갈등을 조율하고 원만하게 풀어 낸 경험",
    "협상능력": "서로 다른 이해관계를 가진 상대와 대화로 합의점을 찾아 협상한 경험",
    "고객서비스능력": "고객이나 이용자의 요구를 파악하고 친절하게 응대해 만족을 높인 경험",
    "컴퓨터활용능력": "컴퓨터와 소프트웨어, 인공지능 도구를 활용해 일을 처리한 경험",
    "정보처리능력": "필요한 정보와 데이터를 찾아 모으고 분석하고 정리해 활용한 경험",
    "기술이해능력": "기술과 장비가 작동하는 원리와 공학 지식을 이해한 경험",
    "기술선택능력": "여러 기술이나 도구의 장단점을 비교해 목적에 맞는 것을 고른 경험",
    "기술적용능력": "배운 기술을 실제로 적용해 무언가를 직접 만들고 구현한 경험",
    "국제감각": "다른 나라의 문화와 국제적인 흐름을 이해하고 외국인과 교류한 경험",
    "조직체제이해능력": "기관이나 조직의 구조와 규정, 일이 돌아가는 체계를 이해한 경험",
    "경영이해능력": "조직의 경영 전략과 사업, 마케팅이 어떻게 이루어지는지 이해한 경험",
    "업무이해능력": "현장에서 맡은 업무의 절차와 내용을 파악하고 실무를 경험한 활동",
    "근로윤리": "맡은 일을 성실하고 정직하게 하며 책임을 다하고 규칙을 지킨 경험",
    "공동체윤리": "봉사하고 남을 배려하며 공동체의 일원으로서 책임과 예절을 지킨 경험",
}
assert list(NCS_SKILLS) == [s for subs in NCS_AREAS.values() for s in subs] == list(NCS_HINTS)

CLUE_WEIGHT = 0.5                                         # 분류 점수 = 단어 사전 50% + 의미 유사도 50%

# ───────── Qwen (문서를 읽고 키워드 · 분류를 직접 고름. 못 쓰면 위의 단어 사전 + 의미 유사도 방식으로 돌아감) ─────────
QWEN = os.getenv("QWEN", "on").lower() not in ("off", "0", "false", "no")   # QWEN=off 면 Qwen 을 쓰지 않음
# 등록(파일 분석)할 때도 Qwen 을 쓸지. 기본은 끔: 사양이 낮은 컴퓨터에서는 등록이 수십 초씩 걸려서,
# 등록은 단어 사전 + 임베딩으로 빠르게 하고 Qwen 은 AI 검색(--ask, 웹의 AI 기반 검색)과 --reclassify 에만 쓴다.
# QWEN_CLASSIFY=on 이면 예전처럼 등록할 때 Qwen 이 이름 · 요약 · 분류 · 묶기 · 이미지 글자 읽기를 맡는다
QWEN_CLASSIFY = QWEN and os.getenv("QWEN_CLASSIFY", "off").lower() in ("on", "1", "true", "yes")
QWEN_BASE_URL = os.getenv("QWEN_BASE_URL", "http://localhost:11434/v1").rstrip("/")   # OpenAI 호환 주소
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen3.5:4b")
QWEN_API_KEY = os.getenv("QWEN_API_KEY", "ollama")
QWEN_TIMEOUT = float(os.getenv("QWEN_TIMEOUT", "180"))  # 초. 처음 한 번은 모델을 메모리에 올리느라 오래 걸릴 수 있음
QWEN_TEXT_MAX = 6000                                      # Qwen 에 보내는 문서 글자 수 (앞부분부터)
# 최종 분류 점수 = Qwen 이 쓴 '활동 요약' 을 단어 사전 + 의미 유사도로 잰 점수 55% + Qwen 이 고른 순위 점수 45%.
# 작은 모델은 요약은 잘 쓰지만 목록에서 고르는 것은 덜 정확해서, 두 가지를 합쳐 서로 보완하게 한다
QWEN_RANK = [100, 80, 60]                                 # Qwen 이 1 · 2 · 3번째로 고른 분류의 순위 점수
QWEN_WEIGHT = 0.45                                        # 순위 점수의 비중 (나머지는 요약 점수)
QWEN_KEEP = 40                                            # 합친 점수가 이 값 이상인 분류만 (최대 3개)

# ───────── 임베딩 모델 (문장 → 뜻을 담은 숫자 벡터) ─────────
# 기본은 Ollama 의 qwen3-embedding:0.6b (한국어 지원, PyTorch 없이 Ollama 하나로 동작).
# 'intfloat/multilingual-e5-small' 처럼 Ollama 에 없는 이름을 주면 sentence-transformers 로 돌린다 (설치했을 때만)
EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b")
# qwen3-embedding 은 찾는 쪽(문항 · 분류 설명) 글 앞에 무엇을 찾는지 한 줄 적어 주면 더 잘 맞춘다
EMBED_INSTRUCT = "Instruct: Given a description, retrieve the university student activity record that matches it\nQuery: "

# ───────── 문항 검색(--ask) 설정 ─────────
MEANING_WEIGHT = 0.75                                     # 연관성 = 의미 유사도 75% + 키워드 일치(BM25) 25%
# 임베딩 모델마다 유사도가 나오는 범위가 다르다 (e5 는 상관없는 글끼리도 0.75, qwen3-embedding 은 0.25 안팎).
# 그 범위를 0~100% 로 펴서 쓴다. 결과의 %가 전체적으로 너무 낮게(높게) 나오면 두 값을 조금 내리면(올리면) 된다
SIM_RANGE = {"qwen3-embedding": (0.25, 0.45), "multilingual-e5": (0.75, 0.90)}
SIM_LOW, SIM_HIGH = next((r for k, r in SIM_RANGE.items() if k in EMBED_MODEL), (0.25, 0.45))
RELEVANT = 50                                             # 연관성이 이 값(%) 이상이면 '관련 있는 활동' 으로 센다
ENOUGH = 2                                                # 관련 있는 활동이 이만큼 있으면 충분하다고 판단한다
TOP_N = 5                                                 # 보여 줄 활동 수
TAG_BONUS = 15                                            # 문항이 묻는 직업기초능력이 활동에 붙어 있으면 더하는 점수(%p)
# 문항에 늘 나오는 말이라 키워드 비교에서 빼는 낱말
ASK_STOPWORDS = {"경험", "사례", "서술", "설명", "작성", "구체", "구체적", "본인", "자신", "무엇", "이유"}
# 문항의 낱말 → 비슷한 말 (3단계에서 검색을 넓힐 때 쓴다. 자유롭게 추가하세요)
SYNONYMS = {
    "팀워크": ["협업", "협력", "팀", "공동"],
    "협업": ["협력", "팀워크", "팀", "공동", "함께"],
    "협력": ["협업", "팀워크", "팀", "공동"],
    "갈등": ["조율", "의견", "소통", "중재"],
    "소통": ["의사소통", "발표", "회의", "토론", "공유"],
    "리더": ["팀장", "주도", "총괄", "대표", "운영진"],
    "주도": ["기획", "리더", "자기주도", "팀장"],
    "문제": ["해결", "개선", "원인", "오류"],
    "해결": ["개선", "극복", "대안", "문제"],
    "도전": ["시도", "극복", "목표", "챌린지", "새로운"],
    "실패": ["극복", "어려움", "재도전"],
    "어려움": ["극복", "문제", "한계", "끈기"],
    "창의": ["아이디어", "독창", "참신", "기획"],
    "아이디어": ["창의", "기획", "제안", "독창"],
    "성실": ["꾸준", "책임", "지속", "완수"],
    "책임": ["성실", "완수", "꾸준"],
    "전공": ["직무", "전문", "기술", "지식"],
    "직무": ["전공", "실무", "전문", "현장"],
    "성장": ["학습", "향상", "역량", "교육"],
    "배운": ["학습", "교육", "연수", "수료"],
    "봉사": ["자원봉사", "나눔", "재능기부", "멘토링"],
    "데이터": ["분석", "통계", "시각화"],
    "ai": ["인공지능", "생성형", "챗gpt", "머신러닝"],
    "인공지능": ["ai", "생성형", "머신러닝", "딥러닝"],
    "프로젝트": ["캡스톤", "설계", "구현", "제작"],
    "대회": ["공모전", "경진대회", "챌린지", "해커톤"],
    "공모전": ["대회", "경진대회", "챌린지", "해커톤"],
    "인턴": ["현장실습", "실습", "직무체험", "체험"],
    "글로벌": ["외국어", "어학", "해외", "국제", "한국어"],
}

# 학기 경계: 3/1~6/21 1학기, 6/22~8/31 여름방학, 9/1~12/21 2학기, 12/22~2월 말 겨울방학
TERM_NAMES = ["1학기", "여름방학", "2학기", "겨울방학"]


# ───────── 1) 글자 추출 ─────────
_reader = None


def ocr_image(path_or_bytes) -> str:
    """이미지 속 글자를 읽는다. QWEN_CLASSIFY=on 이면 Qwen(이미지를 읽을 수 있는 모델) 먼저, 아니면 EasyOCR 먼저"""
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else Path(path_or_bytes).read_bytes()
    if not QWEN_CLASSIFY:   # 빠르게: EasyOCR 먼저, 설치돼 있지 않을 때만 Qwen
        try:
            return easyocr_image(data)
        except RuntimeError:
            text = qwen_ocr(data)
            if text is not None:
                return text
            raise
    text = qwen_ocr(data)
    if text is not None:
        return text
    return easyocr_image(data)


def qwen_ocr(data: bytes) -> str | None:
    """Qwen 에 이미지를 보여 주고 적힌 글자를 그대로 받아 적게 한다. 쓸 수 없으면 None"""
    if not QWEN:
        return None
    import base64
    from PIL import Image
    try:   # 너무 큰 사진은 줄여서 보낸다 (긴 변 1600px). 글자를 읽기에는 충분하고 훨씬 빠르다
        img = Image.open(io.BytesIO(data))
        img.thumbnail((1600, 1600))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=90)
        data = buf.getvalue()
    except Exception:
        pass
    url = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    body = {"model": QWEN_MODEL, "temperature": 0, "reasoning_effort": "none", "messages": [{"role": "user", "content": [
        {"type": "text", "text": "이 이미지에 적힌 글자를 위에서 아래로, 보이는 그대로 받아 적어 줘. 설명이나 요약은 하지 말고 "
                                 "글자만 적어. 표는 칸을 ' | ' 로 구분해. 글자가 없으면 아무것도 쓰지 마."},
        {"type": "image_url", "image_url": {"url": url}}]}]}
    try:
        req = urllib.request.Request(f"{QWEN_BASE_URL}/chat/completions", json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {QWEN_API_KEY}"})
        with urllib.request.urlopen(req, timeout=QWEN_TIMEOUT) as res:
            return (json.load(res)["choices"][0]["message"]["content"] or "").strip()
    except Exception as e:
        print(f"[알림] Qwen({QWEN_MODEL})으로 이미지 글자를 읽지 못했습니다: {e}", file=sys.stderr)
        return None


def easyocr_image(data: bytes) -> str:
    global _reader
    if _reader is None:
        import warnings
        warnings.filterwarnings("ignore")
        try:
            import easyocr
        except ImportError:
            raise RuntimeError("이미지 글자를 읽으려면 Ollama 에서 Qwen 이 켜져 있어야 합니다 (또는  pip install easyocr)")
        print(f"  EasyOCR 모델 로드 중 ({','.join(OCR_LANGS)}) ... 처음 한 번은 다운로드로 오래 걸립니다",
              file=sys.stderr)
        _reader = easyocr.Reader(OCR_LANGS, gpu=OCR_GPU, verbose=False)
    results = _reader.readtext(data, detail=1, paragraph=False)
    return "\n".join(text for _box, text, conf in results if conf >= OCR_MIN_CONFIDENCE)


def extract_pdf(path: Path, ocr: bool = True) -> str:
    """PDF 의 글자. 글자 층이 없는 스캔 PDF 는 쪽마다 그림으로 바꿔 읽는다 (ocr=False 면 읽지 않고 빈 글자)"""
    from pypdf import PdfReader
    text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages).strip()
    if text or not ocr:
        return text
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise RuntimeError("스캔 PDF 입니다. 읽으려면  pip install pypdfium2")
    pdf = pdfium.PdfDocument(str(path))
    texts = []
    for i in range(min(len(pdf), 10)):
        buf = io.BytesIO()
        pdf[i].render(scale=2).to_pil().save(buf, format="PNG")
        texts.append(ocr_image(buf.getvalue()))
    return "\n".join(t for t in texts if t)


def extract_docx(path: Path) -> str:
    import docx
    doc = docx.Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts).strip()


PPTX_OCR_MAX = 10  # 글자 없는 발표 자료에서 Qwen 으로 읽을 그림 수 상한 (시간이 오래 걸려서)


def extract_pptx(path: Path, ocr: bool = True) -> str:
    """PPTX: 슬라이드마다 글상자·표·발표자 노트 글자를 순서대로 모은다.

    글자가 거의 없는(그림으로만 만든) 자료면 슬라이드 속 그림을 Qwen 으로 읽는다.
    """
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(str(path))
    parts, pictures = [], []

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                walk(sh.shapes)
                continue
            if sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    parts.append(t)
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells))
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append(sh)

    for slide in prs.slides:
        walk(slide.shapes)
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if note:
                parts.append(note)

    text = "\n".join(parts).strip()
    if ocr and len(text) < 50 and pictures:
        read = []
        for sh in pictures[:PPTX_OCR_MAX]:
            try:
                read.append(ocr_image(sh.image.blob))
            except Exception:
                continue
        text = "\n".join([text, *read]).strip()
    return text


HWP_EXT = {".hwp", ".hwpx"}
HWP_OCR_MAX = 10   # 글자 없는 한글 문서에서 Qwen 으로 읽을 그림 수 상한
HWP_PARA_TEXT = 67  # HWP 5.0 문단 글자 기록 번호 (HWPTAG_BEGIN 16 + 51)
# 문단 글자 속 제어 문자: 이 번호들은 뒤의 7칸과 함께 8칸(16바이트)을 차지한다 (표·그림·각주 같은 개체 자리)
HWP_PUA = re.compile("[\ue000-\uf8ff\U000f0000-\U0010ffff\ufffd]")   # 한컴 전용 기호 · 깨진 글자
HWP_WIDE_CTRL = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


def _hwp_para(data: bytes) -> str:
    """HWP 문단 글자 기록(UTF-16) 에서 제어 문자를 걸러 낸 글자"""
    out, i, n = bytearray(), 0, len(data) // 2
    while i < n:
        c = data[2 * i] | data[2 * i + 1] << 8
        if c >= 32:
            out += data[2 * i:2 * i + 2]; i += 1
        elif c in HWP_WIDE_CTRL:
            if c == 9:
                out += b"\t\x00"
            i += 8
        else:
            if c in (10, 13):
                out += b"\n\x00"
            i += 1
    # 두 칸짜리 글자(이모지 등)는 합쳐서 읽고, 한컴 전용 기호(사용자 정의 영역)는 뺀다
    return HWP_PUA.sub("", out.decode("utf-16-le", "replace"))


def _hwp_records(data: bytes):
    """HWP 본문 기록을 (번호, 내용) 으로 하나씩 꺼낸다. 머리 4바이트: 번호 10비트 · 깊이 10비트 · 길이 12비트"""
    pos, end = 0, len(data)
    while pos + 4 <= end:
        head = int.from_bytes(data[pos:pos + 4], "little")
        tag, size = head & 0x3FF, head >> 20
        pos += 4
        if size == 0xFFF:   # 4095 바이트 넘는 기록은 길이를 뒤 4바이트에 따로 적는다
            size = int.from_bytes(data[pos:pos + 4], "little")
            pos += 4
        yield tag, data[pos:pos + size]
        pos += size


def extract_hwp(path: Path, ocr: bool = True) -> str:
    """HWP(한글 97 이후 5.0 형식): 한컴오피스 없이 본문 글자를 직접 읽는다 (표 안 글자 포함).

    배포용(읽기 전용) 문서처럼 본문이 잠겨 있으면 미리 보기 글자라도 쓴다.
    글자가 거의 없으면(그림으로 만든 문서) 문서 속 그림을 Qwen 으로 읽는다.
    """
    import olefile
    import zlib

    if not olefile.isOleFile(str(path)):
        raise ValueError("한글 5.0 형식(.hwp)이 아닙니다. 아주 오래된 한글 문서면 한글에서 .hwpx 로 다시 저장해 주세요")
    with olefile.OleFileIO(str(path)) as ole:
        head = ole.openstream("FileHeader").read()
        flags = int.from_bytes(head[36:40], "little") if len(head) >= 40 else 0
        if flags & 2:
            raise ValueError("암호가 걸린 한글 문서는 읽을 수 없습니다. 암호를 풀고 다시 저장해 주세요")
        packed = bool(flags & 1)

        def stream(name):
            data = ole.openstream(name).read()
            if packed:
                try:
                    return zlib.decompress(data, -15)
                except zlib.error:
                    pass
            return data

        def numbered(prefix):
            names = ["/".join(e) for e in ole.listdir() if len(e) == 2 and e[0] == prefix]
            return sorted(names, key=lambda s: int(re.sub(r"\D", "", s.split("/")[1]) or 0))

        parts = []
        if not flags & 4:   # 배포용 문서는 BodyText 대신 잠긴 ViewText 만 있다
            for name in numbered("BodyText"):
                for tag, rec in _hwp_records(stream(name)):
                    if tag == HWP_PARA_TEXT:
                        line = _hwp_para(rec).strip()
                        if line:
                            parts.append(line)
        text = "\n".join(parts).strip()
        if not text and ole.exists("PrvText"):   # 미리 보기 글자 (앞부분 일부만 들어 있다)
            text = ole.openstream("PrvText").read().decode("utf-16-le", "ignore").replace("\r", "").strip()
        if ocr and len(text) < 50:
            read = []
            for name in numbered("BinData")[:HWP_OCR_MAX]:
                if Path(name).suffix.lower() not in IMAGE_EXT | {".gif"}:
                    continue
                try:
                    read.append(ocr_image(stream(name)))
                except Exception:
                    continue
            text = "\n".join([text, *read]).strip()
    return text


def extract_hwpx(path: Path, ocr: bool = True) -> str:
    """HWPX(한글 2014 이후 기본 형식): 압축 파일 안 Contents/section*.xml 의 글자를 문단마다 모은다"""
    import zipfile
    import xml.etree.ElementTree as ET

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        sections = sorted((n for n in names if re.fullmatch(r"Contents/section\d+\.xml", n)),
                          key=lambda n: int(re.sub(r"\D", "", n)))
        if not sections:
            raise ValueError("HWPX 본문을 찾지 못했습니다. 한글에서 다시 저장해 주세요")
        lines = []
        for name in sections:
            buf = []
            for el in ET.fromstring(z.read(name)).iter():
                kind = local(el.tag)
                if kind == "p" and buf:            # 새 문단이 시작되면 앞 문단을 한 줄로
                    lines.append("".join(buf)); buf = []
                elif kind == "t":                  # 글자. 안쪽 <tab/> 같은 표시는 칸 띄우기로
                    buf.append(el.text or "")
                    for child in el:
                        buf.append(("\t" if local(child.tag) == "tab" else "") + (child.tail or ""))
            if buf:
                lines.append("".join(buf))
        text = HWP_PUA.sub("", "\n".join(l.strip() for l in lines if l.strip()))
        if not text and "Preview/PrvText.txt" in names:
            text = z.read("Preview/PrvText.txt").decode("utf-8", "ignore").strip()
        if ocr and len(text) < 50:
            read = []
            pics = [n for n in names if n.startswith("BinData/") and Path(n).suffix.lower() in IMAGE_EXT | {".gif"}]
            for name in pics[:HWP_OCR_MAX]:
                try:
                    read.append(ocr_image(z.read(name)))
                except Exception:
                    continue
            text = "\n".join([text, *read]).strip()
    return text


def extract_text(path: Path, ocr: bool = True) -> str:
    """파일의 글자. ocr=False 면 그림 속 글자를 읽는(오래 걸리는) 단계를 건너뛴다 — 스캔 PDF · 그림만 있는 PPTX·한글 문서는 빈 글자"""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(path, ocr)
    if ext == ".docx":
        return extract_docx(path)
    if ext == ".pptx":
        return extract_pptx(path, ocr)
    if ext == ".hwp":
        return extract_hwp(path, ocr)
    if ext == ".hwpx":
        return extract_hwpx(path, ocr)
    if ext in IMAGE_EXT:
        return ocr_image(str(path))
    if ext in TEXT_EXT:
        data = path.read_bytes()
        for enc in ("utf-8-sig", "cp949"):
            try:
                return data.decode(enc).strip()
            except UnicodeDecodeError:
                continue
    raise ValueError(f"지원하지 않는 형식입니다: {ext} (PDF, DOCX, PPTX, HWP, HWPX, TXT, 이미지만 가능)")


# ───────── 2) 정리 (형태소 분석 + 정규식 + 단서 사전) ─────────
_kiwi = None


def nouns(text: str) -> list[str]:
    global _kiwi
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        words = re.findall(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9+#.]{1,}", text)
        josa = r"(으로|에서|에게|까지|부터|이며|이다|입니다|은|는|이|가|을|를|의|에|와|과|도|로)$"
        return [re.sub(josa, "", w) if re.match("[가-힣]", w) else w for w in words]
    if _kiwi is None:
        _kiwi = Kiwi()
    out, run, last_end = [], [], -1
    for t in _kiwi.tokenize(text):
        is_noun = t.tag in ("NNG", "NNP") or (t.tag == "SL" and len(t.form) >= 2)
        if is_noun and run and t.start == last_end:
            run.append(t.form)
        else:
            if run:
                out.append("".join(run))
            run = [t.form] if is_noun else []
        last_end = t.start + t.len
    if run:
        out.append("".join(run))
    return out


def find_keywords(text: str, n: int = 3) -> list[str]:
    lines = [l for l in text.splitlines() if l.strip() and not LABEL_LINE.match(l)]
    title = " ".join(lines[:2])
    counts, first_pos = Counter(), {}
    for weight, part in ((2, title), (1, "\n".join(lines))):
        for i, w in enumerate(nouns(part)):
            if len(w) < 2 or w in STOPWORDS or w.isdigit():
                continue
            counts[w] += weight
            first_pos.setdefault(w, i)
    picked: list[str] = []
    for w in sorted(counts, key=lambda w: (-counts[w], first_pos[w])):
        if any(w in p or p in w for p in picked):
            continue
        picked.append(w)
        if len(picked) == n:
            break
    return picked


DATE_FULL = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?")
DATE_RANGE_TAIL = re.compile(
    r"\.?[^\S\n]*(?:\([월화수목금토일](?:요일)?\))?[^\S\n]*(?:\d{1,2}\s*(?::\s*\d{2}|시(?:\s*\d{1,2}\s*분)?))?"
    r"(?:\s*[~∼]|[^\S\n]*[\-–])\s*(?:(\d{1,2})\s*[.\-/월]\s*)?(\d{1,2})(?!\s*[:시\d])\s*일?")

PROGRAM_LABEL = re.compile(
    r"(운영|연수|활동|교육|행사|진행|프로그램|사업|근무|실습|캠프|대회|개최|체험|봉사|수업|강의|탐방|파견|참여|참가|훈련|실시|시행)"
    r"\s*(기간|일시|일자)"
    r"|^[\W_]*(일시|기간|일자|날짜)\s*(?:[:：)\]】>]|$|(?=20\d{2}))")
RECRUIT_WORD = re.compile(r"모집|접수|신청|발표|공고|마감|선발|면접|서류|등록|지원서|지원\s*기간")


def find_dates(text: str) -> tuple[str | None, str | None]:
    lines = text.split("\n")
    dated: dict[int, list[str]] = {}
    for m in DATE_FULL.finditer(text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        found = dated.setdefault(text.count("\n", 0, m.start()), [])
        found.append(f"{y:04d}-{mo:02d}-{d:02d}")
        tail = DATE_RANGE_TAIL.match(text, m.end())
        if tail:
            mo2 = int(tail.group(1)) if tail.group(1) else mo
            d2 = int(tail.group(2))
            y2 = y + 1 if mo2 < mo else y
            if 1 <= mo2 <= 12 and 1 <= d2 <= 31 and (y2, mo2, d2) >= (y, mo, d):
                found.append(f"{y2:04d}-{mo2:02d}-{d2:02d}")

    program: list[str] = []
    for i, line in enumerate(lines):
        if not PROGRAM_LABEL.search(line):
            continue
        if i in dated:
            program += dated[i]
        elif len(line.strip()) <= 20:
            for j in range(i + 1, min(i + 4, len(lines))):
                if RECRUIT_WORD.search(lines[j]):
                    break
                if j in dated:
                    while j in dated and not RECRUIT_WORD.search(lines[j]):
                        program += dated[j]
                        j += 1
                    break
    if not program:
        program = [d for i, ds in dated.items() if not RECRUIT_WORD.search(lines[i]) for d in ds]
    if not program:
        program = [d for ds in dated.values() for d in ds]
    if not program:
        return None, None
    return min(program), max(program)


LEADING_DATE = re.compile(r"^\s*20\d{2}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}\s*일?"
                          r"(\s*[~∼\-]\s*(\d{1,2}\s*[.\-/월]\s*)?\d{1,2}\s*일?)?\s*")


# 제목 줄 앞뒤에 붙는, 프로그램 이름이 아닌 말: '(붙임1)', '참가자 모집 안내', '선발공고문', '참여 감상문' 같은 것
TITLE_HEAD = re.compile(r"^\s*[\[(（【<]\s*(?:붙임|별첨|첨부)\s*\d*\s*[\])）】>]\s*")
TITLE_TAIL = re.compile(
    r"[\s\-–:·,]*(?:(?:참가자|참여자|수강생|교육생|대상자|학생|팀)\s*)?"
    r"(?:(?:추가\s*|재\s*)?(?:모집|선발|신청|참가|참여|접수|운영)\s*)?"
    r"(?:안내문?|공고문?|요강|알림|계획서?|신청서|지원서|감상문|소감문|후기|결과\s*보고서|보고서)\s*$")
TITLE_TAIL_RECRUIT = re.compile(r"[\s\-–:·,]*(?:(?:참가자|참여자|수강생|교육생|대상자)\s*)?(?:추가\s*|재\s*)?(?:모집|선발)\s*$")
CONTACT_LINE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|https?://|www\.|\b\d{2,4}[-.)\s]\d{3,4}[-.\s]\d{4}\b")
NOTICE_NO = re.compile(r"공고\s*(?:제\s*)?\d{2,4}\s*[-–]\s*\d+\s*호")   # '강원특별자치도 공고 제2026-1785호'


def program_name(title: str) -> str:
    """제목 줄에서 프로그램(활동) 이름만 남긴다: '창의.융합 G-bridge 교육 참가자 모집 안내' → '창의.융합 G-bridge 교육'"""
    name = TITLE_HEAD.sub("", title).strip()
    short = TITLE_TAIL_RECRUIT.sub("", TITLE_TAIL.sub("", name)).strip(" -–:·,")
    return short if len(short) >= 4 else name


def find_title(text: str) -> str:
    for line in text.splitlines():
        line = LEADING_DATE.sub("", re.sub(r"\s+", " ", line).strip())
        if len(line) < 4 or re.fullmatch(r"[\d\s.:~\-/()년월일]+", line) or LABEL_LINE.match(line):
            continue
        if NOTICE_NO.search(line) and len(line) <= 30:   # 공고 번호만 적힌 줄은 제목이 아니다
            continue
        if CONTACT_LINE.search(line):   # 이메일 · 웹 주소 · 전화번호 줄도 제목이 아니다
            continue
        return program_name(line)[:40]
    return "(제목 없음)"


def find_summary(text: str, keywords: list[str], n: int = 3) -> str:
    sents = [re.sub(r"\s+", " ", s).strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", text)]
    sents = [s for s in sents if len(s) >= 8 and not re.fullmatch(r"[\d\s.:~\-/()]+", s)
             and not LABEL_LINE.match(s)]
    if not sents:
        return text.strip()[:150]
    scored = [(sum(s.count(k) for k in keywords) - i * 0.01, i) for i, s in enumerate(sents)]
    top = sorted(scored, reverse=True)[:n]
    return " ".join(sents[i] for _, i in sorted(top, key=lambda x: x[1]))[:400]


# 활동의 목적 찾기: '□ (목적) …' · '목적 : …' 은 그 줄에서, '1 운영 목적' 처럼 제목만 있으면 바로 아래 줄에서 읽는다
PURPOSE_LABEL = re.compile(r"^[^가-힣A-Za-z]*(?:[가-힣]\s*\.\s*)?(?:[가-힣]{2,6}\s*){0,2}(?:목\s*적|취\s*지)\s*(?:[)\]】〉>:：]+\s*(.*)|)$")
PURPOSE_SENT = re.compile(r"(.{8,}?)(?:하고자|하기\s*위해서?|하기\s*위하여|을\s*위해서?|를\s*위해서?|을\s*위하여|를\s*위하여)\s.*"
                          r"(?:공고|모집|개최|안내|선발|운영|실시|추진)\s*(?:합니다|하오니|한다|함)")
BULLET = re.compile(r"^\s*(?:[^\w\s\"'“‘「『(\[]+|[ㅇㅁoO]\s)\s*")       # 줄 앞의 글머리 기호 (□ ❍ - ※ ㅇ)
HEADING = re.compile(r"^\s*(?:\d{1,2}|[Ⅰ-Ⅻ]|[가-하])\s*(?:[.)]|\s|$)")    # '2 운영 개요' · 'Ⅱ' · '나.' 같은 다음 제목
PURPOSE_MAX = 160


def find_purpose(text: str) -> str:
    """문서에서 활동의 목적을 한두 문장으로 찾는다 (AI 없이 규칙만). 적혀 있지 않으면 빈 글자"""
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    tidy = lambda s: BULLET.sub("", s).strip(" ·,:")
    cut = lambda s: s if len(s) <= PURPOSE_MAX else s[:PURPOSE_MAX].rstrip() + "…"
    for i, line in enumerate(lines):
        m = PURPOSE_LABEL.match(line)
        if not m:
            continue
        found = [tidy(m.group(1))] if m.group(1) and len(tidy(m.group(1))) >= 4 else []
        inline = bool(found)
        for nxt in lines[i + 1:i + 4]:
            bullet = bool(BULLET.match(nxt))
            if HEADING.match(nxt) or LABEL_LINE.match(nxt) or (inline and bullet) or len(found) >= 3:
                break
            if found and not bullet:
                # 글머리 없는 줄은 앞줄이 길어서 넘어온 경우만 이어 붙인다
                if len(found[-1]) < 25 or found[-1].endswith((".", "다", "함")):
                    break
                found[-1] += " " + nxt
            elif len(tidy(nxt)) >= 8:
                found.append(tidy(nxt))
        if found:
            return cut(" · ".join(found))
    for line in lines:   # 이름표가 없으면 '…하고자 다음과 같이 공고합니다' 문장의 앞부분
        m = PURPOSE_SENT.search(line)
        if m:
            body = re.sub(r"^.*(?:에|의거하여)\s*(?:따라|의거)\s*", "", m.group(1))
            if len(tidy(body)) >= 8:
                return cut(tidy(body))
    return ""


def count_clue(text: str, clue: str) -> int:
    """단서 단어가 나온 횟수. 영문 단서(ai, sql 등)는 다른 영단어 안에 섞인 것은 세지 않음."""
    clue = clue.lower()
    if clue.isascii():
        return len(re.findall(rf"(?<![a-z]){re.escape(clue)}(?![a-z])", text))
    return text.count(clue)


def score_categories(text: str, title: str, table: dict[str, list[str]]) -> dict[str, int]:
    low, low_title = text.lower(), title.lower()
    scores = {}
    for name, clues in table.items():
        s = sum(count_clue(low, c) + 2 * count_clue(low_title, c) for c in clues)
        if s:
            scores[name] = s
    return scores


def top3(scores: dict[str, float], floor: float = 1 / 3) -> list[str]:
    """점수 상위 3개. 1등 점수의 floor 배(기본 1/3)가 안 되는 약한 분류는 뺌."""
    if not scores:
        return []
    best = max(scores.values())
    if best <= 0:
        return []
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    return [name for name, sc in ranked[:3] if sc >= best * floor]


# ───────── 2-1) 의미 벡터 (임베딩) ─────────
_embedder = None
_embed_failed = False                         # 한 번 실패하면(패키지 없음, 모델을 못 받음) 이번 실행에서는 다시 시도하지 않음
_hint_vectors: dict[str, list[float]] = {}    # 분류 설명 문장의 벡터 (한 번 만들면 다시 씀)


def embed(texts: list[str], kind: str) -> list[list[float]] | None:
    """문장들을 뜻을 담은 숫자 벡터로 바꾼다. kind 는 'query'(문항 · 설명 문장) 또는 'passage'(활동 내용).

    기본은 Ollama 의 임베딩 모델 (PyTorch 가 필요 없다). 찾는 쪽(query) 글 앞에는 무엇을 찾는지 한 줄을 붙인다.
    EMBED_MODEL 이 Ollama 에 없는 이름이면 sentence-transformers 로 돌린다 (e5 는 'query: ' · 'passage: ' 를 붙임).
    벡터는 길이를 1 로 맞춰서 돌려주므로, 두 벡터의 내적(dot)이 곧 코사인 유사도다.
    모델을 쓸 수 없으면 한 번 알리고 None 을 돌려준다 (그러면 단어 사전 · 키워드만으로 동작).
    """
    global _embed_failed
    if _embed_failed or not texts:
        return None
    try:
        if "/" in EMBED_MODEL:   # 'intfloat/...' 처럼 Hugging Face 이름이면 sentence-transformers
            vectors = _embed_local(texts, kind)
        else:
            prefix = EMBED_INSTRUCT if kind == "query" else ""
            body = {"model": EMBED_MODEL, "input": [prefix + t for t in texts]}
            req = urllib.request.Request(f"{QWEN_BASE_URL}/embeddings", json.dumps(body).encode("utf-8"),
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {QWEN_API_KEY}"})
            with urllib.request.urlopen(req, timeout=QWEN_TIMEOUT) as res:
                vectors = [d["embedding"] for d in sorted(json.load(res)["data"], key=lambda d: d["index"])]
        out = []
        for v in vectors:
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([round(float(x) / norm, 5) for x in v])
        return out
    except Exception as e:
        _embed_failed = True
        print(f"[알림] 임베딩 모델({EMBED_MODEL})을 쓸 수 없어 단어 사전 · 키워드만으로 진행합니다: {e}\n"
              f"       설치:  ollama pull {EMBED_MODEL}", file=sys.stderr)
        return None


def _embed_local(texts: list[str], kind: str) -> list[list[float]]:
    """sentence-transformers 로 임베딩 (EMBED_MODEL 을 Hugging Face 모델 이름으로 준 경우만)"""
    global _embedder
    if _embedder is None:
        # 발표 화면이 지저분해지지 않게 라이브러리의 경고 · 진행 막대를 끈다
        for key, value in {"TRANSFORMERS_VERBOSITY": "error", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
                           "HF_HUB_DISABLE_PROGRESS_BARS": "1", "HF_HUB_VERBOSITY": "error",
                           "TQDM_DISABLE": "1"}.items():
            os.environ.setdefault(key, value)
        from sentence_transformers import SentenceTransformer
        print(f"  임베딩 모델 로드 중 ({EMBED_MODEL}) ... 처음 한 번은 다운로드로 오래 걸립니다", file=sys.stderr)
        _embedder = SentenceTransformer(EMBED_MODEL)
    return [list(v) for v in _embedder.encode([f"{kind}: {t}" for t in texts], normalize_embeddings=True,
                                              show_progress_bar=False)]


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def index_text(it: dict) -> str:
    """활동을 벡터로 바꿀 때 쓰는 글: 제목 + 내용 + 메모 (웹 화면에서 적은 메모도 뜻에 들어간다)"""
    parts = [it.get("title") or "", it.get("program") or "", it.get("memo") or ""]
    return "\n".join(p for p in parts if p).strip()[:1500]


def index_key(it: dict) -> str:
    """벡터가 어떤 글 · 어떤 모델로 만들어졌는지 나타내는 짧은 표식. 글(메모 등)이나 모델이 바뀌면 달라진다"""
    return hashlib.sha1(f"{EMBED_MODEL}\n{index_text(it)}".encode("utf-8")).hexdigest()[:12]


def ensure_vectors(items: list[dict]) -> bool:
    """벡터가 없거나 낡은(메모를 고쳤거나 모델을 바꾼) 기록에 벡터를 새로 붙인다. 하나라도 바뀌었으면 True"""
    stale = [it for it in items if not it.get("vector") or it.get("vector_of") != index_key(it)]
    if not stale:
        return False
    vectors = embed([index_text(it) for it in stale], "passage")
    if vectors is None:
        return False
    for it, v in zip(stale, vectors):
        it["vector"], it["vector_of"] = v, index_key(it)
    return True


# 분류 설명 문장의 벡터는 미리 계산해 파일로 넣어 둔다 (44개를 새로 만들면 느린 컴퓨터에서 30초쯤 걸린다).
# 설명을 고치거나 EMBED_MODEL 을 바꾸면 파일에 없는 것만 새로 계산해 기록 폴더에 저장한다.
# 함께 배포하는 파일을 새로 만들려면: python extract_keywords.py --build-hints
HINT_FILE = Path(__file__).parent / "static" / "hint_vectors.json"
HINT_CACHE = DATA_DIR / "hint_vectors.json"
_hints_loaded = False


def hint_key(text: str) -> str:
    """벡터를 만든 모델과 글의 표식. 둘 중 하나라도 바뀌면 달라져서 낡은 벡터를 쓰지 않는다"""
    return hashlib.sha1(f"{EMBED_MODEL}\n{EMBED_INSTRUCT}{text}".encode("utf-8")).hexdigest()[:16]


def load_hints() -> None:
    """저장해 둔 분류 설명 벡터를 한 번만 읽는다. 파일이 없거나 깨졌으면 넘어간다 (필요할 때 새로 계산)"""
    global _hints_loaded
    if _hints_loaded:
        return
    for path in (HINT_FILE, HINT_CACHE):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            _hint_vectors.update({k: v for k, v in data.items() if isinstance(v, list) and v})
        except (OSError, ValueError, AttributeError):
            pass
    _hints_loaded = True


def save_hints(path: Path) -> None:
    """지금 가진 분류 설명 벡터를 파일로 남긴다. 못 써도 분류에는 지장이 없으므로 넘어간다"""
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(_hint_vectors, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def build_hints() -> int:
    """함께 배포할 분류 설명 벡터 파일(static/hint_vectors.json)을 처음부터 새로 만든다"""
    texts = [f"{name}: {hints.get(name, name)}" for table, hints in
             ((ACTIVITY_TYPES, TYPE_HINTS), (NCS_SKILLS, NCS_HINTS)) for name in table]
    vectors = embed(texts, "query")
    if vectors is None:
        return 1
    _hint_vectors.clear()
    _hint_vectors.update((hint_key(t), v) for t, v in zip(texts, vectors))
    save_hints(HINT_FILE)
    print(f"분류 설명 {len(texts)}개의 벡터를 {HINT_FILE} 에 저장했습니다")
    return 0


def hint_similarities(vector: list[float] | None, table: dict[str, list[str]],
                      hints: dict[str, str]) -> dict[str, float] | None:
    """벡터 하나(활동이나 문항)와 각 분류 설명 문장의 의미 유사도. 모델을 쓸 수 없으면 None"""
    if vector is None:
        return None
    texts = {name: f"{name}: {hints.get(name, name)}" for name in table}
    load_hints()
    keys = {name: hint_key(t) for name, t in texts.items()}
    missing = [t for name, t in texts.items() if keys[name] not in _hint_vectors]
    if missing:
        vectors = embed(missing, "query")
        if vectors is None:
            return None
        _hint_vectors.update((hint_key(t), v) for t, v in zip(missing, vectors))
        save_hints(HINT_CACHE)
    return {name: dot(vector, _hint_vectors[k]) for name, k in keys.items()}


def blend_scores(clue_scores: dict[str, int], vector: list[float] | None,
                 table: dict[str, list[str]], hints: dict[str, str]) -> dict[str, float]:
    """분류 점수(0~100) = 단어 사전 점수 50% + 의미 유사도 50%.

    두 점수를 먼저 0~1 로 맞춘다. 단어 사전은 가장 높은 분류를 1 로 한 비율이고, 의미 유사도는 분류들 가운데
    가장 먼 것을 0 · 가장 가까운 것을 1 로 편 값이다. 모델을 쓸 수 없으면 단어 사전 점수만 쓴다.
    """
    best = max(clue_scores.values(), default=0)
    clue = {name: (clue_scores.get(name, 0) / best if best else 0.0) for name in table}
    sims = hint_similarities(vector, table, hints)
    if sims is None:
        return {name: round(100 * v, 1) for name, v in clue.items() if v > 0}
    low, high = min(sims.values()), max(sims.values())
    spread = high - low
    scores = {}
    for name in table:
        meaning = (sims[name] - low) / spread if spread > 1e-9 else 0.0
        scores[name] = round(100 * (CLUE_WEIGHT * clue[name] + (1 - CLUE_WEIGHT) * meaning), 1)
    return scores


def ncs_text(names: list[str]) -> list[str]:
    """하위능력들을 영역별로 묶은 글: ['의사소통능력 (문서작성능력, 경청능력)', ...]"""
    groups = {area: [n for n in subs if n in names] for area, subs in NCS_AREAS.items()}
    rest = [n for n in names if not any(n in subs for subs in NCS_AREAS.values())]
    out = [f"{area} ({', '.join(subs)})" for area, subs in groups.items() if subs]
    return out + ([f"기타 ({', '.join(rest)})"] if rest else [])


KEEP_ALIVE = os.getenv("KEEP_ALIVE", "30m")   # 마지막으로 쓴 뒤 Ollama 가 모델을 메모리에 붙들어 둘 시간


def keep_warm() -> None:
    """Qwen · 임베딩 모델을 미리 메모리에 올려 두고, KEEP_ALIVE 동안 내려가지 않게 한다.

    모델이 내려가 있으면 다음 분석 때 불러오는 데 수 초(느린 노트북은 10초 넘게) 걸린다. 이미 올라가 있으면
    머무는 시간만 다시 늘린다. Ollama(…/v1 주소)를 쓸 때만 하고, 다른 서버를 쓰거나 실패하면 그냥 넘어간다.
    """
    if not QWEN or not QWEN_BASE_URL.endswith("/v1"):
        return
    base = QWEN_BASE_URL[:-3]
    calls = [("/api/generate", {"model": QWEN_MODEL, "keep_alive": KEEP_ALIVE})]   # 글 없이 부르면 불러오기만 한다
    if "/" not in EMBED_MODEL:
        calls.append(("/api/embed", {"model": EMBED_MODEL, "input": "준비", "keep_alive": KEEP_ALIVE}))
    for path, body in calls:
        try:
            req = urllib.request.Request(base + path, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=QWEN_TIMEOUT) as res:
                res.read()
        except Exception:
            pass


def qwen_json(prompt: str, schema: dict, fallback: str) -> dict | None:
    """Qwen 에 묻고 JSON 스키마에 맞춘 답을 받는다. 쓸 수 없으면 알리고 None (fallback: 대신 무엇을 하는지)"""
    if not QWEN:
        return None
    body = {"model": QWEN_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "reasoning_effort": "none",   # qwen3.5 의 '생각하기' 를 꺼서 빠르게
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}}
    try:
        req = urllib.request.Request(f"{QWEN_BASE_URL}/chat/completions", json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {QWEN_API_KEY}"})
        with urllib.request.urlopen(req, timeout=QWEN_TIMEOUT) as res:
            answer = json.load(res)["choices"][0]["message"]["content"]
        data = json.loads(answer)
        return data if isinstance(data, dict) else None
    except Exception as e:
        print(f"[알림] Qwen({QWEN_MODEL})을 쓸 수 없어 {fallback}: {e}", file=sys.stderr)
        return None


def clean(values, allowed=None, n: int = 3) -> list[str]:
    """Qwen 이 준 목록 다듬기: 글자로 바꾸고, 빈 값 · 중복 · 허용 목록 밖의 이름 · 너무 긴 말은 빼고 n 개까지"""
    out: list[str] = []
    for v in values if isinstance(values, list) else []:
        v = str(v).strip()
        if v and v not in out and (allowed is None or v in allowed) and len(v) <= 30:
            out.append(v)
    return out[:n]


def qwen_classify(text: str, title: str) -> dict | None:
    """Qwen 이 문서를 읽고 분야 키워드 3개와 활동 유형 · 직업기초능력을 고른다.

    어떤 종류의 문서(공고문 · 안내문 · 감상문 · 보고서 · 수료증 · 포스터 OCR 등)든 '학생의 활동' 을 파악하게 한다.
    분류는 JSON 스키마의 enum 으로 묶어, 사전에 있는 이름만 나오게 한다 (지어낸 분류가 섞이지 않음).
    Qwen 을 쓸 수 없거나 답이 이상하면 None → 부르는 쪽이 단어 사전 + 의미 유사도 방식을 쓴다.
    """
    if not QWEN or not text.strip():
        return None
    types = list(ACTIVITY_TYPES) + [OTHER_TYPE]
    lines = ["[활동 유형]"] + [f"- {n}: {TYPE_HINTS.get(n, n)}" for n in ACTIVITY_TYPES]
    lines += [f"- {OTHER_TYPE}: 위 어디에도 맞지 않을 때만"]
    lines += ["", "[직업기초능력 하위능력] (괄호 안은 영역)"]
    lines += [f"- {n} ({area}): {NCS_HINTS[n]}" for area, subs in NCS_AREAS.items() for n in subs]
    prompt = (
        "너는 대학생의 활동 기록을 정리하는 도우미야. 아래 문서는 공고문 · 안내문 · 감상문 · 보고서 · 수료증 · "
        "포스터 글자 인식 결과 등 어떤 종류든 될 수 있고, 글자가 깨져 있을 수도 있어. "
        "문서가 말하는 '학생이 참여하는(또는 참여한) 활동' 이 무엇인지 먼저 파악한 뒤 다음을 골라 줘.\n"
        "0) activity: 학생이 무엇을 하는(한) 활동인지, 어떤 역할로 무엇을 어떻게 하는지 한두 문장 요약. "
        "아래 고르기는 이 요약을 바탕으로 한다\n"
        "name: 이 활동(프로그램 · 행사 · 대회 · 교육 · 봉사)의 이름. 문서에 적힌 정식 이름을 쓰되 '참가자 모집 안내' "
        "'선발 공고' '공고 제OOO호' '신청서' '감상문' 같은 문서 종류를 나타내는 말은 빼고 활동 이름만, 40자 이내로. "
        "예: '2026 동계 단기 한국어연수과정 서포터즈 선발공고문' → '2026 동계 단기 한국어연수과정 서포터즈'\n"
        "1) keywords: 활동의 분야 · 주제를 나타내는 짧은 명사 3개. 기관 · 학교 이름, 날짜, "
        "'안내' '모집' '교육' '프로그램' 같은 일반적인 말은 빼고, 문서 내용에 근거한 말로.\n"
        "2) types: [활동 유형] 에서 1~3개\n"
        "3) ncs: 이 활동으로 기르거나 보여 줄 수 있는 [직업기초능력 하위능력] 1~3개\n"
        "관련이 분명한 것만, 관련이 큰 순서로 고르고, 목록의 이름을 그대로 써.\n\n"
        + "\n".join(lines)
        + f"\n\n문서 제목(추정): {title}\n문서:\n{text[:QWEN_TEXT_MAX]}"
    )
    pick = lambda names: {"type": "array", "items": {"type": "string", "enum": names}, "minItems": 1, "maxItems": 3}
    schema = {"type": "object", "required": ["activity", "name", "keywords", "types", "ncs"], "properties": {
        "activity": {"type": "string"},   # 먼저 요약하게 하면 작은 모델도 분류를 더 잘 고른다
        "name": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3},
        "types": pick(types), "ncs": pick(list(NCS_SKILLS))}}
    data = qwen_json(prompt, schema, "단어 사전 방식으로 분류합니다")
    if data is None:
        return None
    name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip(" \"'「」『』")
    picked = {"activity": str(data.get("activity") or "").strip()[:300],
              "name": program_name(name)[:40] if 2 <= len(name) <= 60 else "",
              "keywords": clean(data.get("keywords")), "types": clean(data.get("types"), types),
              "ncs": clean(data.get("ncs"), NCS_SKILLS)}
    if len(picked["types"]) > 1 and OTHER_TYPE in picked["types"]:   # '기타' 는 다른 유형이 없을 때만
        picked["types"].remove(OTHER_TYPE)
    return picked if picked["types"] else None


GROUP_EXCERPT = 700                                       # 묶기 판단에 Qwen 에 보내는 문서마다의 글자 수
# 두 문서의 프로그램 이름(제목) 임베딩 유사도가 이 값 이상이면 같은 활동으로 묶는다.
# 실제 문서로 재 보니 같은 활동은 1.00, 서로 다른 활동은 많아야 0.55 였다 (qwen3-embedding 기준).
# 문서 전체 글로 재면 같은 활동 0.68 · 다른 활동 0.61 로 차이가 작아서, 전체 글 대신 이름으로 비교한다
GROUP_SIM = float(os.getenv("GROUP_SIM", "0.8"))


def _same_name(a: str, b: str) -> bool:
    """Qwen 이 쓴 활동 이름 둘이 같은 활동인지: 띄어쓰기 · 기호를 빼고 같거나, 3글자 이상이 한쪽에 통째로 들어 있으면"""
    a, b = (re.sub(r"[\W_]+", "", s).lower() for s in (a, b))
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    return a == b or (len(short) >= 3 and short in long_)


def group_documents(docs: list[tuple[str, str]]) -> list[list[int]]:
    """한 번에 올린 문서들(파일 이름, 글자)을 '같은 활동' 끼리 묶는다 → 묶음마다 문서 번호 목록 (올린 순서).

    1) 진행 기간(시작 · 끝 날짜)이 둘 다 같은 문서는 같은 활동으로 본다.
    2) 문서마다 프로그램 이름(제목)을 뽑아 임베딩하고, 이름끼리의 유사도가 GROUP_SIM 이상이면 같은 활동으로 본다
       (공고문 + 감상문 + 수료증처럼 종류가 달라도 같은 활동 이름이 적혀 있는 경우).
    3) QWEN_CLASSIFY=on 이면 Qwen 이 문서마다 다루는 활동 이름을 쓰고, 이름이 같아도 한 묶음.
    문서 전체 글의 벡터는 쓰지 않는다: 공고문끼리는 형식이 비슷해 서로 다른 활동도 유사도가 높게 나온다.
    """
    n = len(docs)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(i: int, j: int) -> None:
        parent[find(j)] = find(i)

    if n > 1:
        periods = [find_dates(text) for _, text in docs]
        for i in range(n):
            for j in range(i + 1, n):
                if periods[i][0] and periods[i] == periods[j]:
                    join(i, j)
        titles = [find_title(text) for _, text in docs]
        known = [i for i, t in enumerate(titles) if t != "(제목 없음)"]
        vectors = embed([titles[i] for i in known], "passage") if len(known) > 1 else None
        if vectors:
            for a in range(len(known)):
                for b in range(a + 1, len(known)):
                    if dot(vectors[a], vectors[b]) >= GROUP_SIM:
                        join(known[a], known[b])
    if n > 1 and QWEN_CLASSIFY:
        shown = "\n\n".join(f"[문서 {i + 1}] 파일 이름: {name}\n{' '.join(text.split())[:GROUP_EXCERPT]}"
                            for i, (name, text) in enumerate(docs))
        prompt = ("아래 문서들은 대학생이 한 번에 올린 파일이야. 문서마다 그 문서가 다루는 활동(프로그램 · 행사 · 대회 · "
                  "교육 · 봉사 등)의 이름을 짧게 써 줘. 공고문 · 감상문 · 수료증 · 보고서처럼 종류가 달라도 같은 활동에 관한 "
                  "문서면 반드시 똑같은 이름을 쓰고, 다른 활동이면 다른 이름을 써.\n\n" + shown)
        schema = {"type": "object", "required": ["docs"], "properties": {"docs": {
            "type": "array", "items": {"type": "object", "required": ["n", "activity"], "properties": {
                "n": {"type": "integer"}, "activity": {"type": "string"}}}}}}
        data = qwen_json(prompt, schema, "진행 기간 · 프로그램 이름이 같은 문서만 묶습니다") or {}
        names: dict[int, str] = {}
        for d in data.get("docs") or []:
            if isinstance(d, dict) and isinstance(d.get("n"), int) and 1 <= d["n"] <= n:
                names[d["n"] - 1] = str(d.get("activity") or "")
        for i in names:
            for j in names:
                if i < j and _same_name(names[i], names[j]):
                    join(i, j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: g[0])


SUMMARY_HEAD, SUMMARY_MID = 1200, 600   # 요약할 때 Qwen 에 보내는 글자 수: 앞부분 + 가운데 (짧을수록 빠르다)


def qwen_summary(text: str, title: str) -> str | None:
    """활동을 한 문장으로 요약한다 (웹의 'AI 요약' 버튼). 분류는 하지 않아 qwen_classify 보다 빠르다. 못 쓰면 None"""
    text = re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", "\n", text)).strip()
    if len(text) > SUMMARY_HEAD + SUMMARY_MID:
        mid = max(SUMMARY_HEAD, len(text) // 2)
        text = text[:SUMMARY_HEAD] + "\n…\n" + text[mid:mid + SUMMARY_MID]
    prompt = (
        "아래는 대학생의 활동과 관련된 문서(공고문 · 감상문 · 보고서 · 발표 자료 등)야. 글자가 깨져 있을 수도 있어.\n"
        "학생이 무엇을 하는(또는 한) 활동인지, 무엇을 어떻게 하는지 한국어 한 문장(80자 이내)으로 요약해 줘. "
        "문서에 적힌 사실만 쓰고, 날짜 · 연락처 · 신청 방법은 빼.\n\n"
        f"제목(추정): {title}\n문서:\n{text}")
    data = qwen_json(prompt, {"type": "object", "required": ["summary"], "properties": {"summary": {"type": "string"}}},
                     "요약하지 못했습니다")
    return re.sub(r"\s+", " ", str((data or {}).get("summary") or "")).strip()[:300] or None


def merge_with_qwen(scores: dict[str, float], chosen: list[str]) -> list[str]:
    """요약 점수(0~100)와 Qwen 순위 점수를 합쳐 상위 3개 (QWEN_KEEP 미만은 뺌, 하나도 없으면 Qwen 의 1순위)"""
    total = {name: (1 - QWEN_WEIGHT) * sc for name, sc in scores.items()}
    for rank, name in enumerate(chosen[:len(QWEN_RANK)]):
        total[name] = total.get(name, 0) + QWEN_WEIGHT * QWEN_RANK[rank]
    ranked = sorted(total.items(), key=lambda x: -x[1])
    return [name for name, sc in ranked[:3] if sc >= QWEN_KEEP] or chosen[:1]


def apply_qwen(item: dict, picked: dict | None) -> None:
    """Qwen 이 고른 키워드 · 분류를 기록에 반영한다. picked 가 없으면(Qwen 을 못 씀) 그대로 둔다"""
    if not picked:
        return
    # Qwen 이 쓴 활동 요약을 단어 사전 + 의미 유사도로 다시 잰다 (원문보다 군더더기가 없어 더 정확함)
    summary = picked.get("activity") or ""
    vectors = embed([summary], "query") if summary else None
    tables = {"types": (ACTIVITY_TYPES, TYPE_HINTS), "ncs": (NCS_SKILLS, NCS_HINTS)}
    scores = {key: blend_scores(score_categories(summary, "", table), vectors[0] if vectors else None, table, hints)
              for key, (table, hints) in tables.items()} if summary else item.get("scores") or {}
    if picked["keywords"]:
        item["keywords"] = picked["keywords"]
    if picked.get("activity"):
        item["activity"] = picked["activity"]
    if picked.get("name") and not item.get("renamed"):   # 사람이 직접 바꾼 이름은 그대로 둔다
        item["title"] = picked["name"]
    item.pop("skills", None)   # 핵심 역량은 더 이상 쓰지 않는다 (예전 기록에 남은 것도 지운다)
    if isinstance(item.get("scores"), dict):
        item["scores"].pop("skills", None)
    for key in ("types", "ncs"):
        if picked[key]:
            item[key] = merge_with_qwen(scores.get(key) or {}, picked[key])
    if OTHER_TYPE in item["types"] and len(item["types"]) > 1:
        item["types"].remove(OTHER_TYPE)
    item["classified_by"] = QWEN_MODEL


def classify_ncs(text: str, title: str, vector: list[float] | None) -> tuple[list[str], dict[str, float]]:
    """직업기초능력 하위능력 상위 3개와 점수. 활동 유형과 같은 방법(단어 사전 50% + 의미 유사도 50%)"""
    scores = blend_scores(score_categories(text, title, NCS_SKILLS), vector, NCS_SKILLS, NCS_HINTS)
    return top3(scores, 1 / 3 if vector is None else 0.5), scores


def analyze(path: Path) -> dict:
    text = extract_text(path)
    if not text.strip():
        raise ValueError("읽을 수 있는 글자가 없습니다")
    title = find_title(text)
    keywords = find_keywords(text)
    start, end = find_dates(text)
    body = "\n".join(l for l in text.splitlines() if title not in l) or text
    item = {"file": path.name, "title": title, "start": start, "end": end, "keywords": keywords,
            "types": [], "scores": {}, "program": find_summary(body, keywords)}
    # 색인: 제목 · 내용을 뜻을 담은 숫자 벡터로 바꾼다 (모델을 쓸 수 없으면 벡터 없이 진행)
    vectors = embed([index_text(item)], "passage")
    vector = vectors[0] if vectors else None
    # 분류: 단어 사전 점수 50% + 분류 설명 문장과의 의미 유사도 50% → 상위 3개
    type_scores = blend_scores(score_categories(text, title, ACTIVITY_TYPES), vector, ACTIVITY_TYPES, TYPE_HINTS)
    floor = 1 / 3 if vector is None else 0.5   # 의미 점수가 섞이면 모든 분류에 점수가 붙으므로 기준을 높인다
    ncs, ncs_scores = classify_ncs(text, title, vector)
    item.update(types=top3(type_scores, floor) or [OTHER_TYPE], ncs=ncs,
                scores={"types": type_scores, "ncs": ncs_scores}, classified_by="사전")
    key = index_key(item)   # 벡터를 만든 글의 표식 (아래에서 Qwen 이 제목을 바꾸면 다음 검색 때 벡터를 새로 만든다)
    # QWEN_CLASSIFY=on 이면 Qwen 이 문서를 직접 읽고 고른 프로그램 이름 · 키워드 · 분류를 중심으로 다시 정한다
    if QWEN_CLASSIFY:
        apply_qwen(item, qwen_classify(text, title))
    if vector is not None:
        item["vector"], item["vector_of"] = vector, key
    return item


# ───────── 3) 학년·학기 ─────────
def term_of(day: str) -> tuple[int, int]:
    """'2024-07-10' → (학년도, 학기 번호). 1~2월은 전 학년도의 겨울방학."""
    y, m, d = map(int, day.split("-"))
    md = (m, d)
    if md < (3, 1):
        return y - 1, 3
    if md < (6, 22):
        return y, 0
    if md < (9, 1):
        return y, 1
    if md < (12, 22):
        return y, 2
    return y, 3


def grade_label(day: str | None, admission: int | None) -> tuple[tuple, str]:
    if not day:
        return (9999, 9), "날짜 없음"
    year, term = term_of(day)
    if not admission:
        return (year, term), f"{year}년 {TERM_NAMES[term]}"
    grade = year - admission + 1
    if grade < 1:
        return (year, term), f"입학 전 {TERM_NAMES[term]} ({year})"
    return (year, term), f"{grade}학년 {TERM_NAMES[term]} ({year})"


def status_of(it: dict) -> str:
    end = it.get("end") or it.get("start")
    if not end:
        return ""
    return "완료" if end < date.today().isoformat() else "진행 중·예정"


# ───────── 4) 저장 · 출력 ─────────
def load() -> list[dict]:
    return json.loads(DB.read_text(encoding="utf-8")) if DB.exists() else []


def save(items: list[dict]) -> None:
    text = json.dumps(items, ensure_ascii=False, indent=2)
    # 벡터는 숫자가 수백 개라, 한 줄로 접어서 파일이 지나치게 길어지지 않게 한다
    text = re.sub(r'"vector": \[[^\]]*\]', lambda m: '"vector": ' + re.sub(r"\s+", "", m.group(0)[10:]), text)
    DB.write_text(text, encoding="utf-8")


def load_admission() -> int | None:
    if SETTINGS.exists():
        return json.loads(SETTINGS.read_text(encoding="utf-8")).get("admission_year")
    return None


def save_admission(year: int) -> None:
    SETTINGS.write_text(json.dumps({"admission_year": year}, ensure_ascii=False), encoding="utf-8")


def add_files(files: list[str], show_text: bool) -> int:
    items = {it["file"]: it for it in load()}
    failed = 0
    for f in files:
        path = Path(f)
        if not path.is_file():
            print(f"[오류] 파일이 없습니다: {f}", file=sys.stderr)
            failed += 1
            continue
        print(f"▶ {path.name} 읽는 중...", file=sys.stderr)
        try:
            if show_text:
                print(f"----- 추출한 텍스트 -----\n{extract_text(path)}\n------------------------")
            item = analyze(path)
        except Exception as e:
            print(f"[오류] {path.name}: {e}", file=sys.stderr)
            failed += 1
            continue
        items[item["file"]] = item
        print(f"  기록: {item['start'] or '날짜 없음'} | {item['title']}", file=sys.stderr)
    save(list(items.values()))
    print(f"저장됨: {DB.name} (총 {len(items)}건)\n", file=sys.stderr)
    return failed


def print_item(it: dict, admission: int | None) -> None:
    period = f"{it['start']} ~ {it['end']}" if it.get("end") and it["end"] != it["start"] else (it.get("start") or "날짜 없음")
    status = status_of(it)
    print(f"  ● {it['title']}")
    print(f"    기간: {period}  [{grade_label(it.get('start'), admission)[1]}]" + (f"  {status}" if status else ""))
    print(f"    활동 유형: {', '.join(it.get('types', [])) or '(없음)'}")
    print(f"    직업기초능력: {', '.join(ncs_text(it.get('ncs', []))) or '(단서 부족)'}")
    print(f"    내용: {it.get('program') or '(없음)'}")
    print(f"    파일: {it['file']}")


def position(seq: list[str], name: str) -> int:
    return seq.index(name) if name in seq else 98


def show(keyword: str | None, by: str, admission: int | None) -> None:
    items = load()
    if keyword:
        k = keyword.lower()
        items = [it for it in items
                 if any(k in w.lower() for w in it.get("keywords", []) + it.get("types", []) + it.get("ncs", []))
                 or k in it["title"].lower() or k in it.get("program", "").lower()]
    if not items:
        print("표시할 기록이 없습니다." + ("" if keyword else "  예: python extract_keywords.py 안내문.pdf"))
        return
    if any("types" not in it for it in items):
        print("※ 예전 기록은 활동 유형·직업기초능력이 비어 있습니다. 파일을 다시 넣으면 채워집니다.\n")

    groups: dict[str, list[dict]] = {}
    order: dict[str, tuple] = {}
    for it in sorted(items, key=lambda it: (it.get("start") is None, it.get("start") or "", it["title"])):
        if by == "grade":
            key, label = grade_label(it.get("start"), admission)
            names = [(key, label)]
        elif by == "type":
            names = [(position(list(ACTIVITY_TYPES) + [OTHER_TYPE], t), t) for t in it.get("types") or [OTHER_TYPE]]
        elif by == "ncs":
            names = [(position(list(NCS_SKILLS), s), s) for s in it.get("ncs") or []] or [(99, "(직업기초능력 단서 부족)")]
        else:
            names = [((it.get("start") is None, it.get("start") or ""), it.get("start") or "날짜 없음")]
        for key, label in names:
            groups.setdefault(label, []).append(it)
            order[label] = key

    title = {"grade": "학년·학기별", "type": "활동 유형별", "ncs": "직업기초능력별"}.get(by, "날짜별")
    if by == "grade" and not admission:
        print("※ 입학 연도가 없어 연도로 묶었습니다.  예: python extract_keywords.py --admission 2023\n")
    print("=" * 60)
    print(f"{f'{keyword} 검색 결과 · ' if keyword else ''}{title} ({len(items)}건)")
    print("=" * 60)
    for label in sorted(groups, key=lambda l: order[l]):
        print(f"\n[{label}] {len(groups[label])}건")
        for it in groups[label]:
            print_item(it, admission)
    print()


# ───────── 5) 문항으로 활동 찾기 (--ask) ─────────
def search_terms(text: str, skip: set[str] = frozenset()) -> list[str]:
    """키워드 비교에 쓸 낱말들 (명사, 영문은 소문자). 숫자와 흔한 말은 뺀다"""
    return [w.lower() for w in nouns(text) if not w.isdigit() and w not in STOPWORDS and w.lower() not in skip]


def match_text(it: dict) -> str:
    """키워드 비교에 쓰는 활동의 글: 제목 · 내용 · 메모 · 분야 · 활동 유형 · 직업기초능력"""
    parts = [it.get("title") or "", it.get("program") or "", it.get("memo") or ""]
    return "\n".join(parts + (it.get("keywords") or []) + (it.get("types") or []) + (it.get("ncs") or []))


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """문항의 낱말이 활동마다 얼마나 들어 있는지 (BM25). 0 = 하나도 없음, 1 = 문항의 낱말이 모두 한 번 이상 나옴.

    여러 활동에 다 나오는 흔한 낱말보다 드문 낱말이 맞았을 때 점수가 크다(idf).
    '행정' 과 '행정체험연수' 처럼 한쪽이 다른 쪽에 들어 있는 낱말도 맞은 것으로 센다.
    """
    terms = list(dict.fromkeys(query))
    if not terms or not docs:
        return [0.0] * len(docs)

    def same(term: str, word: str) -> bool:
        return term == word or (len(term) >= 2 and len(word) >= 2 and (term in word or word in term))

    counts = [{t: sum(n for w, n in Counter(d).items() if same(t, w)) for t in terms} for d in docs]
    average = sum(len(d) for d in docs) / len(docs) or 1.0
    idf = {}
    for t in terms:
        found = sum(1 for c in counts if c[t])
        idf[t] = math.log(1 + (len(docs) - found + 0.5) / (found + 0.5))
    full = sum(idf.values())   # 모든 낱말이 보통 길이의 글에 한 번씩 나왔을 때의 점수
    scores = []
    for d, c in zip(docs, counts):
        length = k1 * (1 - b + b * len(d) / average)
        score = sum(idf[t] * c[t] * (k1 + 1) / (c[t] + length) for t in terms if c[t])
        scores.append(min(1.0, score / full) if full else 0.0)
    return scores


def rate(question: str, items: list[dict]) -> list[dict]:
    """문항과 활동마다의 연관성 (items 와 같은 순서).

    base(0~100) = 의미 유사도 75% + 키워드 일치(BM25) 25%. 벡터가 없는 활동은 키워드 점수만 쓴다.
    """
    qv = embed([question], "query")
    keyword = bm25(search_terms(question, ASK_STOPWORDS), [search_terms(match_text(it)) for it in items])
    rows = []
    for it, kw in zip(items, keyword):
        vector = it.get("vector")
        if qv and vector and len(vector) == len(qv[0]):
            # 유사도(SIM_LOW ~ SIM_HIGH)를 0~1 로 편다
            meaning = min(1.0, max(0.0, (dot(qv[0], vector) - SIM_LOW) / (SIM_HIGH - SIM_LOW)))
            base = MEANING_WEIGHT * meaning + (1 - MEANING_WEIGHT) * kw
        else:
            meaning, base = None, kw
        rows.append({"base": 100 * base, "bonus": 0, "meaning": meaning, "keyword": kw, "why": []})
    return rows


def question_ncs(question: str) -> list[str]:
    """문항이 묻는 직업기초능력 하위능력 (많아야 2개). 활동을 분류할 때와 같은 방법(단어 사전 + 의미 유사도)으로 고른다"""
    qv = embed([question], "query")
    scores = blend_scores(score_categories(question, "", NCS_SKILLS), qv[0] if qv else None,
                          NCS_SKILLS, NCS_HINTS)
    return top3(scores, 0.7)[:2]


def wider_words(question: str, tags: list[str]) -> list[str]:
    """문항의 낱말과 비슷한 말들: 동의어 사전 + 뽑힌 직업기초능력의 단서 단어. 문항에 이미 있는 말은 뺀다"""
    low = question.lower()
    words: list[str] = []
    for word, similar in SYNONYMS.items():
        if word in low:
            words += similar
    for tag in tags:
        words += NCS_SKILLS.get(tag, [])
    return [w for w in dict.fromkeys(words) if w.lower() not in low]


def judge(question: str, items: list[dict], top: int = TOP_N) -> dict:
    """판단 루프: 문항과 연관성 높은 활동을 찾고, 충분하지 않으면 스스로 단계를 밟아 더 찾아본다.

    화면에 바로 찍지 않고 결과를 돌려준다 (명령 줄의 --ask 와 웹 화면의 AI 분류기가 함께 쓴다).
      steps   : 단계마다 한 줄씩 [{"stage": "1단계", "text": "..."}]
      enough  : 연관성 RELEVANT% 이상인 활동을 ENOUGH 건 이상 찾았는지
      results : 연관성 높은 순 TOP_N 건 [{"index": items 안의 위치, "score", "meaning", "keyword", "why", "below"}]
    items 에 벡터가 없거나 낡은 기록이 있으면 여기서 채운다 (저장은 부른 쪽에서 한다: "changed" 가 True 일 때).
    """
    question = " ".join(question.split())
    changed = ensure_vectors(items)
    steps: list[dict] = []

    def say(stage: str, text: str) -> None:
        steps.append({"stage": stage, "text": text})

    def score(row: dict) -> float:
        return min(100.0, row["base"] + row["bonus"])

    def count(rows: list[dict]) -> int:
        return sum(1 for r in rows if score(r) >= RELEVANT)

    # 1단계: 의미 + 키워드로 전체 활동과 비교
    rows = rate(question, items)
    with_meaning = any(r["meaning"] is not None for r in rows)
    how = "의미 75% + 키워드 25%" if with_meaning else "키워드만 (임베딩 모델 없음)"
    say("1단계", f"{how} 로 활동 {len(items)}건과 비교 → 연관성 {RELEVANT}% 이상 {count(rows)}건")
    stage, tags = 1, []

    # 2단계: 문항이 묻는 직업기초능력을 뽑아, 그 능력이 붙은 활동을 다시 평가
    if count(rows) < ENOUGH:
        stage, tags = 2, question_ncs(question)
        if tags:
            tagged = 0
            for it, row in zip(items, rows):
                hit = [t for t in tags if t in (it.get("ncs") or [])]
                if hit:
                    tagged += 1
                    row["bonus"] = TAG_BONUS * len(hit)
                    row["why"].append(f"직업기초능력 일치({', '.join(hit)}) +{row['bonus']}%p")
            say("2단계", f"{ENOUGH}건 미만 → 문항에서 직업기초능력을 뽑음: {', '.join(tags)} "
                        f"→ 이 능력이 붙은 활동 {tagged}건을 다시 평가 → {RELEVANT}% 이상 {count(rows)}건")
        else:
            say("2단계", f"{ENOUGH}건 미만 → 문항에서 뽑을 직업기초능력을 찾지 못해 건너뜀")

    # 3단계: 비슷한 말(동의어)로 문항을 넓혀 다시 비교
    if count(rows) < ENOUGH:
        stage, extra = 3, wider_words(question, tags)
        if extra:
            for row, wide in zip(rows, rate(question + " " + " ".join(extra), items)):
                if wide["base"] > row["base"]:
                    row.update(base=wide["base"], meaning=wide["meaning"], keyword=wide["keyword"])
                    row["why"].append("비슷한 말로 넓혀 찾음")
            shown = ", ".join(extra[:8]) + (" ..." if len(extra) > 8 else "")
            say("3단계", f"아직 {ENOUGH}건 미만 → 비슷한 말로 넓혀 다시 찾음: {shown} → {RELEVANT}% 이상 {count(rows)}건")
        else:
            say("3단계", f"아직 {ENOUGH}건 미만 → 넓힐 비슷한 말이 없어 건너뜀")

    # 4단계: 그래도 부족하면 부족하다고 알리고 되묻는다
    enough = count(rows) >= ENOUGH
    if enough:
        say("판단", f"관련 활동을 충분히 찾았습니다 ({stage}단계에서 멈춤)")
    else:
        say("4단계", f"그래도 연관성 {RELEVANT}% 이상인 활동이 {ENOUGH}건 미만입니다")
        say("판단", "관련 활동이 부족해요. 이 문항에 쓸 만한 다른 활동이 있나요? "
                   "있다면 파일을 넣거나 메모에 경험을 적어 주세요. 아래는 그나마 가까운 활동입니다 (참고용).")

    order = sorted(range(len(items)), key=lambda i: -score(rows[i]))[:top]
    results = []
    for i in order:
        row = rows[i]
        results.append({"index": i, "score": round(score(row)), "below": score(row) < RELEVANT,
                        "meaning": None if row["meaning"] is None else round(row["meaning"] * 100),
                        "keyword": round(row["keyword"] * 100), "why": row["why"]})
    return {"question": question, "steps": steps, "enough": enough, "results": results, "changed": changed}


# ───────── RAG + LLM: 검색(judge)으로 고른 후보 활동을 Qwen 이 읽고, 문항이 묻는 분류와 활동별 적합도를 판단 ─────────
RAG_POOL = 8                                              # Qwen 에 넘길 후보 활동 수 (검색 점수 높은 순)
FIT_SCORE = {"높음": 95, "보통": 65, "낮음": 30, "무관": 0}   # Qwen 이 고른 적합도 → 점수
LLM_WEIGHT = 0.6                                          # 최종 연관성 = 검색 점수 40% + Qwen 적합도 60%


def activity_card(it: dict, n: int) -> str:
    """Qwen 에 보여 줄 활동 한 건 (RAG 로 찾은 문맥)"""
    period = f"{it.get('start') or '날짜 없음'}" + (f" ~ {it['end']}" if it.get("end") and it.get("end") != it.get("start") else "")
    lines = [f"[{n}] {it.get('title') or it['file']} ({period})"]
    if it.get("activity"):
        lines.append(f"활동 요약: {it['activity']}")
    if it.get("program"):
        lines.append(f"내용: {it['program'][:350]}")
    if it.get("memo"):
        lines.append(f"메모(학생이 직접 적음): {it['memo'][:350]}")
    tags = [("활동 유형", it.get("types")), ("직업기초능력", it.get("ncs")), ("분야", it.get("keywords"))]
    lines += [f"{name}: {', '.join(v)}" for name, v in tags if v]
    return "\n".join(lines)


def rag_judge(question: str, items: list[dict]) -> dict:
    """1) RAG: judge(의미 + 키워드 검색, 부족하면 스스로 넓혀 찾기)로 후보 RAG_POOL 건을 고른다
    2) LLM: Qwen 이 문항과 후보들의 내용을 읽고 ① 문항이 묻는 직업기초능력 · 활동 유형을 고르고
       ② 후보마다 적합도(높음 · 보통 · 낮음 · 무관)와 이유, 그 활동이 보여 주는 직업기초능력을 답한다
    3) 최종 연관성 = 검색 점수 40% + Qwen 적합도 60% 로 다시 줄 세워 상위 TOP_N 건
    Qwen 을 쓸 수 없으면 검색 결과만 돌려준다 (예전과 같음)."""
    result = judge(question, items, top=RAG_POOL)
    question = result["question"]
    cands = result["results"]
    result["needs"], result["llm"] = None, None
    retrieval = [s for s in result["steps"] if s["stage"] not in ("판단", "4단계")]
    if not cands:
        result["results"] = []
        return result

    types = list(ACTIVITY_TYPES) + [OTHER_TYPE]
    names = list(NCS_SKILLS)
    ids = [str(k) for k in range(1, len(cands) + 1)]
    prompt = (
        "너는 대학생의 자기소개서 · 면접 · 지원서 준비를 돕는 도우미야. 아래 [요청] 에 쓸 활동을 학생의 기록에서 고르려고 해. "
        "[후보 활동] 은 학생의 기록에서 검색(RAG)으로 찾아온 것이야.\n"
        "1) needs: [요청] 이 묻는(보여 줘야 하는) 것을 목록에서 골라.\n"
        "   - ncs: 직업기초능력 하위능력 1~3개 / types: 요청이 특정 활동 종류를 말할 때만 활동 유형 0~2개\n"
        "2) activities: 후보마다 하나씩 (id 는 후보 번호)\n"
        "   - fit: 이 활동이 [요청] 에 얼마나 맞는지 (높음 · 보통 · 낮음 · 무관)\n"
        "   - reason: 왜 그런지 한 문장. 후보에 적힌 사실만 근거로 쓰고 지어내지 마\n"
        "   - shows: 이 활동이 실제로 보여 주는 직업기초능력 가운데 needs 에 든 것 (없으면 빈 목록)\n\n"
        f"[직업기초능력 하위능력 목록] {', '.join(f'{n}({a})' for a, subs in NCS_AREAS.items() for n in subs)}\n"
        f"[활동 유형 목록] {', '.join(types)}\n\n"
        f"[요청]\n{question}\n\n[후보 활동]\n"
        + "\n\n".join(activity_card(items[c["index"]], k) for k, c in enumerate(cands, 1))
    )
    pick = lambda allowed, lo, hi: {"type": "array", "items": {"type": "string", "enum": allowed},
                                    "minItems": lo, "maxItems": hi}
    schema = {"type": "object", "required": ["needs", "activities"], "properties": {
        "needs": {"type": "object", "required": ["ncs", "types"], "properties": {
            "ncs": pick(list(NCS_SKILLS), 1, 3), "types": pick(types, 0, 2)}},
        "activities": {"type": "array", "minItems": len(cands), "maxItems": len(cands), "items": {
            "type": "object", "required": ["id", "fit", "reason", "shows"], "properties": {
                "id": {"type": "string", "enum": ids}, "fit": {"type": "string", "enum": list(FIT_SCORE)},
                "reason": {"type": "string"}, "shows": pick(names, 0, 4)}}}}}
    data = qwen_json(prompt, schema, "검색 결과만 보여 줍니다")
    needs = data.get("needs") if data else None
    if not isinstance(needs, dict):
        result["results"] = cands[:TOP_N]
        result["steps"] = retrieval + [{"stage": "LLM", "text": f"Qwen({QWEN_MODEL})을 쓸 수 없어 검색 결과만 보여 줍니다"}] \
            + [s for s in result["steps"] if s["stage"] in ("4단계", "판단")]
        return result

    needs = {"ncs": clean(needs.get("ncs"), NCS_SKILLS),
             "types": clean(needs.get("types"), types, 2)}
    answers = {}
    for a in data.get("activities") or []:
        if isinstance(a, dict) and str(a.get("id")) in ids and str(a.get("id")) not in answers:
            answers[str(a["id"])] = a
    for k, c in enumerate(cands, 1):
        a = answers.get(str(k))
        c["rag"] = c["score"]
        if a and a.get("fit") in FIT_SCORE:
            c["fit"] = a["fit"]
            c["reason"] = str(a.get("reason") or "").strip()[:300]
            c["shows"] = clean(a.get("shows"), names, 4)
            c["score"] = round((1 - LLM_WEIGHT) * c["rag"] + LLM_WEIGHT * FIT_SCORE[a["fit"]])
        c["below"] = c["score"] < RELEVANT
    cands.sort(key=lambda c: -c["score"])
    good = sum(1 for c in cands if not c["below"])
    enough = good >= ENOUGH

    need_text = ", ".join(ncs_text(needs["ncs"])) or "(고르지 못함)"
    if needs["types"]:
        need_text += " / 활동 유형: " + ", ".join(needs["types"])
    fits = Counter(c.get("fit", "판단 못 함") for c in cands)
    steps = retrieval + [
        {"stage": "RAG", "text": f"검색 점수 높은 후보 {len(cands)}건의 내용(AI 요약 · 내용 · 메모 · 분류)을 문맥으로 모아 Qwen 에 전달"},
        {"stage": "LLM", "text": f"Qwen({QWEN_MODEL})이 요청을 읽고 필요한 분류를 고름 → 직업기초능력: {need_text}"},
        {"stage": "LLM", "text": "후보마다 적합도 판단 → " + " · ".join(f"{k} {fits[k]}건" for k in [*FIT_SCORE, "판단 못 함"] if fits[k])
                                 + f" → 최종 연관성 = 검색 {round((1 - LLM_WEIGHT) * 100)}% + Qwen {round(LLM_WEIGHT * 100)}%"},
        {"stage": "판단", "text": f"요청에 맞는 활동 {good}건을 찾았습니다" if enough else
            "관련 활동이 부족해요. 이 요청에 쓸 만한 다른 활동이 있나요? 있다면 파일을 넣거나 메모에 경험을 적어 주세요. "
            "아래는 그나마 가까운 활동입니다 (참고용)."},
    ]
    result.update(steps=steps, enough=enough, results=cands[:TOP_N], needs=needs, llm=QWEN_MODEL)
    return result


def ask(question: str) -> int:
    """--ask: 판단 루프(judge)를 돌리고 그 과정과 결과를 한 줄씩 출력한다."""
    question = " ".join(question.split())
    items = load()
    if not question:
        print("문항이 비어 있습니다.  예: python extract_keywords.py --ask \"팀으로 협업한 경험을 서술하시오\"")
        return 1
    if not items:
        print("저장된 활동이 없습니다. 먼저 파일을 넣어 주세요.  예: python extract_keywords.py 안내문.pdf")
        return 1
    result = rag_judge(question, items)
    if result["changed"]:   # 벡터가 없거나 낡은(메모를 고친) 기록은 지금 채운 것을 저장해 둔다
        save(items)

    print("=" * 60)
    print(f"문항: {question}")
    print("=" * 60)
    for step in result["steps"]:
        print(f"[{step['stage']}] {step['text']}")

    found = result["results"]
    print(f"\n연관성 높은 순 (상위 {len(found)}건)" + ("" if result["enough"] else " · 참고용"))
    for rank, r in enumerate(found, 1):
        it = items[r["index"]]
        print(f"{rank:>2}. {r['score']:3d}%  {it['title']}" + ("  (기준 미만)" if r["below"] else ""))
        print(f"      직업기초능력: {', '.join(ncs_text(it.get('ncs') or [])) or '(단서 부족)'}")
        if r.get("fit"):
            print(f"      Qwen: 적합도 {r['fit']} · {r.get('reason') or ''}")
            if r.get("shows"):
                print(f"      보여 주는 능력: {', '.join(r['shows'])}")
        detail = ([f"검색 {r['rag']}%"] if "rag" in r else []) + [f"키워드 {r['keyword']}%"] + r["why"]
        if r["meaning"] is not None:
            detail.insert(0, f"의미 {r['meaning']}%")
        print(f"      근거: {' · '.join(detail)}")
        print(f"      파일: {it['file']}")
    print()
    return 0


def reclassify() -> None:
    """저장된 기록마다 uploads/ 의 원본을 다시 읽어 키워드 · 활동 유형 · 직업기초능력을 새로 고른다.
    원본이 없으면 제목 · 내용 · 메모로 고른다. Qwen 이 답하지 못한 기록은 그대로 둔다."""
    uploads = DATA_DIR / "uploads"
    items = load()
    for it in items:
        if it.get("checked"):
            print(f"  그대로 둠 (직접 고친 분류): {it.get('title')}", file=sys.stderr)
            continue
        names = it.get("files") if isinstance(it.get("files"), list) and it.get("files") else [it["file"]]
        texts = []
        for name in names:
            path = uploads / Path(str(name)).name
            if path.is_file():
                try:
                    texts.append(extract_text(path))
                except Exception as e:
                    print(f"  {name}: 읽지 못함 ({e})", file=sys.stderr)
        texts += [it.get("program") or "", it.get("memo") or ""]
        picked = qwen_classify("\n".join(t for t in texts if t), it.get("title") or "")
        if not picked:
            print(f"  그대로 둠: {it.get('title')}", file=sys.stderr)
            continue
        apply_qwen(it, picked)
        print(f"  다시 분류: {it.get('title')}", file=sys.stderr)
    save(items)
    print(file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description="문서·이미지에서 프로그램 정보·활동 유형·직업기초능력을 뽑아 자동 기록하고 묶어서 출력")
    ap.add_argument("files", nargs="*", help="PDF, DOCX, PPTX, HWP, HWPX, TXT, 이미지 파일. 없으면 저장된 기록만 출력")
    ap.add_argument("--by", choices=["date", "grade", "type", "ncs"], default="date",
                    help="묶는 기준: date(날짜) grade(학년·학기) type(활동 유형) ncs(직업기초능력)")
    ap.add_argument("--admission", type=int, metavar="연도", help="입학 연도 (예: 2023). 한 번 넣으면 기억합니다")
    ap.add_argument("-k", "--keyword", help="이 단어가 들어간 기록만 보기 (활동 유형·직업기초능력 이름도 검색)")
    ap.add_argument("--ask", metavar="문항", help="자기소개서 문항과 연관성 높은 활동 찾기 (의미 + 키워드, 부족하면 스스로 더 찾아봄)")
    ap.add_argument("--show-text", action="store_true", help="추출한 원문 텍스트도 출력")
    ap.add_argument("--remove", nargs="+", metavar="파일이름", help="기록에서 빼기")
    ap.add_argument("--clear", action="store_true", help="기록 전부 지우기")
    ap.add_argument("--reclassify", action="store_true",
                    help="저장된 기록을 uploads 폴더의 원본으로 다시 읽어 Qwen 으로 키워드 · 분류를 새로 고르기")
    ap.add_argument("--build-hints", action="store_true",
                    help="함께 배포할 분류 설명 벡터(static/hint_vectors.json)를 새로 만들기 (분류 설명을 고쳤을 때)")
    args = ap.parse_args()
    if args.build_hints:
        return build_hints()

    if args.admission:
        save_admission(args.admission)
        print(f"입학 연도 {args.admission}년으로 저장했습니다.\n")
    if args.clear:
        save([])
        print("기록을 전부 지웠습니다.")
        return 0
    if args.remove:
        names = {Path(f).name for f in args.remove}
        items = load()
        save([it for it in items if it["file"] not in names])
        print(f"{len(items) - len(load())}건 삭제\n")
    if args.reclassify:
        reclassify()
    failed = add_files(args.files, args.show_text) if args.files else 0
    if args.ask is not None:
        return ask(args.ask) or (1 if failed else 0)
    show(args.keyword, args.by, load_admission())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())