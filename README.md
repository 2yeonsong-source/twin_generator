# 쌍둥이 문항 생성기 v2.0

Claude Sonnet 기반 영어 문법 쌍둥이 문항 자동 생성 시스템입니다.

## 프로젝트 구조

```
twin_generator/
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI 앱 엔트리포인트
│   ├── database.py       # SQLAlchemy DB 연결
│   ├── models.py         # ORM 모델 (Exam, Question)
│   ├── schemas.py        # Pydantic 스키마
│   ├── api/
│   │   ├── __init__.py
│   │   ├── exams.py      # 시험지 CRUD API
│   │   ├── upload.py     # Excel 업로드/다운로드 API
│   │   └── generator.py  # 쌍둥이 문항 생성 API (SSE)
│   └── services/
│       ├── __init__.py
│       ├── llm_service.py    # Claude Sonnet 생성 서비스 (핵심)
│       └── excel_service.py  # Excel 읽기/쓰기 서비스
├── requirements.txt
├── .env.example
└── README.md
```

## 설치 및 실행

### 1. 환경 변수 설정

```bash
cp .env.example .env
# .env 파일을 열어 ANTHROPIC_API_KEY를 입력하세요
```

### 2. 패키지 설치

```bash
pip install -r requirements.txt
```

### 3. 서버 실행

```bash
uvicorn app.main:app --reload --port 8000
```

### 4. API 문서 확인

브라우저에서 `http://localhost:8000/docs` 접속

---

## 주요 API

| 메서드 | 경로 | 설명 |
|--------|------|------|
| `POST` | `/api/upload/questions` | Excel 문항 파일 업로드 |
| `GET` | `/api/exams/` | 시험지 목록 조회 |
| `GET` | `/api/exams/{id}/questions` | 시험지 문항 조회 |
| `DELETE` | `/api/exams/{id}` | 시험지 삭제 |
| `POST` | `/api/generator/generate` | 쌍둥이 문항 생성 (SSE) |
| `GET` | `/api/generator/result/{id}` | 생성 결과 조회 |
| `GET` | `/api/upload/download/{id}` | Excel 다운로드 |

## Excel 업로드 형식

| 지시문 | 문제 | 선지1 | 선지2 | 선지3 | 선지4 | 선지5 | 정답 |
|--------|------|-------|-------|-------|-------|-------|------|
| 다음 중 어법상 틀린 것을 고르시오. | (없음) | She has lived... | He don't know... | ... | ... | ... | 2 |

## 쌍둥이 문항 생성 흐름

1. Excel 업로드 → `exam_id` 반환
2. `POST /api/generator/generate` 호출 (SSE 스트리밍)
   - `grade_level`: 학년 (고1, 고2, 중3 등)
   - `grammar_focus`: 문법 포인트 (없으면 자동 감지)
3. SSE 이벤트로 실시간 진행 상황 수신
4. 완료 후 `result_exam_id`로 결과 조회 또는 Excel 다운로드

## LLM 서비스 설계 원칙

- **정답 위치 강제 금지**: LLM이 정답을 자유롭게 설정 → 사후 분포 검증
- **소재 중복 방지**: 생성된 쌍둥이 간 `used_topics` 추적
- **문항 유형별 few-shot**: 어법 오류 / 빈칸 완성 / 대화형 / 배열 / 밑줄 유형별 예시
- **유사도 체크**: 원본과 단어 자카드 유사도 60% 초과 시 자동 재시도 (최대 3회)
- **규칙 최소화**: 핵심 원칙만 전달, 나머지는 Claude 판단에 위임
