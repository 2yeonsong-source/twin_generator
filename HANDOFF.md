# 핸드오프 문서 — 쌍둥이 문항 생성기 v2.0

> 이 문서를 새 채팅에서 먼저 읽힌 뒤 작업을 이어받으세요.
> 시작 멘트 예시: "HANDOFF.md와 프로젝트 파일들을 읽고 현재 상태를 파악한 뒤, 버그 수정부터 시작해줘."

---

## 프로젝트 한 줄 요약

FastAPI + Claude Sonnet 기반 영어 문법 쌍둥이 문항 자동 생성 백엔드.
Excel 업로드 → LLM으로 쌍둥이 문항 생성(SSE 스트리밍) → Excel 다운로드.

---

## 현재 상태

| 항목 | 상태 |
|------|------|
| 백엔드 코드 작성 | ✅ 완료 (1,171줄) |
| 프론트엔드 | ❌ 미착수 |
| 버그 수정 | ❌ 미완료 (5건 존재) |
| 테스트 | ❌ 미착수 |
| .env.example | ❌ 미생성 |

**지금 당장 서버 실행 불가** — 버그 #1(패키지 구조) 때문.

---

## 파일 구조 (현재 실제 상태)

프로젝트 파일은 모두 **flat(루트에 일렬 나열)** 상태이나,
코드 내부에는 `from .database`, `from ..models` 같은 **패키지 구조용 상대 import**가 이미 작성되어 있음.
README에 명시된 목표 구조대로 폴더를 만들어야 실행 가능.

### 목표 구조 (README 기준)
```
twin_generator/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── api/
│   │   ├── __init__.py
│   │   ├── exams.py
│   │   ├── upload.py
│   │   └── generator.py
│   └── services/
│       ├── __init__.py
│       ├── llm_service.py
│       └── excel_service.py
├── requirements.txt
├── .env.example
└── README.md
```

### 현재 실제 구조
```
(프로젝트 루트)/
├── main.py
├── database.py
├── models.py
├── schemas.py
├── exams.py        ← api/ 하위로 이동 필요
├── upload.py       ← api/ 하위로 이동 필요
├── generator.py    ← api/ 하위로 이동 필요
├── llm_service.py  ← services/ 하위로 이동 필요
├── excel_service.py← services/ 하위로 이동 필요
├── requirements.txt
└── README.md
```

---

## 버그 목록 (5건)

### 🔴 버그 #1 — 패키지 구조 불일치 (실행 불가)
- **파일**: 전체
- **현상**: `uvicorn app.main:app` 실행 시 `ModuleNotFoundError` 발생
- **원인**: 파일이 flat 구조인데 코드에는 `from .database`, `from ..models` 등 패키지 상대 import 사용 중
- **수정**: 아래 디렉터리 생성 + 파일 이동 + `__init__.py` 추가
  ```bash
  mkdir -p app/api app/services
  touch app/__init__.py app/api/__init__.py app/services/__init__.py
  mv main.py database.py models.py schemas.py app/
  mv exams.py upload.py generator.py app/api/
  mv llm_service.py excel_service.py app/services/
  ```

---

### 🔴 버그 #2 — `continue`가 retry loop을 재시도하지 않음
- **파일**: `llm_service.py` → `generate_twin_questions()` 함수
- **현상**: 유사도 초과 문항이 필터링되지 않고 그대로 results에 추가됨
- **원인**: `continue`가 `for item in parsed:` 내부 루프를 건너뛸 뿐, 외부 `for attempt in range(max_retries):` 루프를 재시도하지 않음
- **현재 코드**:
  ```python
  for item in parsed:
      processed = _postprocess(item, question)
      if _is_too_similar(processed, question) and attempt < max_retries - 1:
          continue          # ← 내부 for만 건너뜀, retry 안 됨
      results.append(processed)
  ```
- **수정 방향**:
  ```python
  valid = []
  for item in parsed:
      processed = _postprocess(item, question)
      if _is_too_similar(processed, question):
          valid = []   # 이번 attempt 결과 전체 버림
          break
      valid.append(processed)
  results.extend(valid)
  if len(results) >= num_questions:
      break
  ```

---

### 🟠 버그 #3 — StreamingResponse에 동기 DB 세션 전달
- **파일**: `generator.py` → `generate_twins()` 엔드포인트
- **현상**: 스트리밍 도중 `DetachedInstanceError` 또는 `Session is closed` 발생 가능
- **원인**: FastAPI `Depends(get_db)`로 받은 sync Session을 async generator에 직접 넘김
- **수정 방향**: `_generate_stream` 내부에서 독립적으로 세션을 열고 닫기:
  ```python
  async def _generate_stream(...):  # db 파라미터 제거
      db = SessionLocal()
      try:
          ...
      finally:
          db.close()

  async def generate_twins(req):    # Depends(get_db) 제거
      return StreamingResponse(_generate_stream(...), ...)
  ```

---

### 🟡 버그 #4 — `_build_choices_info()` 데드코드 + off-by-one
- **파일**: `llm_service.py` → `_build_choices_info()` 함수
- **원인**: `choices` 리스트를 만든 뒤 전혀 사용하지 않음. `"①②③④⑤"[i]`는 `i=1`일 때 `②`를 반환하는 off-by-one 포함
- **수정**: `choices` 리스트 생성 블록 4줄 전체 삭제

---

### 🟡 버그 #5 — 유사도 임계값 README와 불일치
- **파일**: `llm_service.py` → `_is_too_similar()` 함수
- **현상**: README "60% 초과 시 재시도"인데 실제는 75% 초과만 필터링
- **수정**: `return similarity > 0.75` → `return similarity > 0.60`

---

## 수정 우선순위

```
1순위: 버그 #1 (패키지 구조) — 이것 없이는 서버 자체가 안 뜸
2순위: 버그 #3 (DB 세션)    — 스트리밍 중 크래시 유발
3순위: 버그 #2 (retry 로직) — 품질 문제
4순위: 버그 #4, #5          — 마무리 정리
```

---

## 다음 할 일 (백엔드 버그 수정 후)

- [ ] `.env.example` 파일 생성 (`ANTHROPIC_API_KEY=`, `DATABASE_URL=` 포함)
- [ ] 로컬에서 `uvicorn app.main:app --reload` 실행 확인
- [ ] `/docs`에서 API 수동 테스트 (업로드 → 생성 → 다운로드 전체 플로우)
- [ ] 프론트엔드 개발 착수 (React or Vue, Vite 기반 권장)
  - 파일 업로드 UI
  - SSE 수신하여 실시간 진행바 표시
  - 결과 Excel 다운로드 버튼

---

## 주요 설계 결정 사항 (변경 금지)

- LLM이 정답 위치를 자유 설정 → 사후 분포 검증 방식 (정답 강제 금지)
- SSE로 실시간 스트리밍 (WebSocket 아님)
- DB: SQLite (개발), 환경변수로 PostgreSQL 전환 가능
- 모델: `claude-sonnet-4-5`, temperature `1.0` (다양성 최대)
- 유사도 알고리즘: Jaccard (단어 집합 기반), 임계값 0.60

---

## 참고: 서버 실행 명령어 (버그 #1 수정 후)

```bash
pip install -r requirements.txt
cp .env.example .env   # API 키 입력
uvicorn app.main:app --reload --port 8000
# 확인: http://localhost:8000/docs
```
