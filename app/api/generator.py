"""
쌍둥이 문항 생성 API
- SSE(Server-Sent Events)로 실시간 진행 상황 스트리밍
- 정답 분포 사후 검증 및 재조정
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from collections import Counter
import json
from ..database import get_db, SessionLocal
from ..models import Exam, Question
from ..schemas import GenerateRequest, VerifyRequest
from ..services.llm_service import (
    generate_twin_questions,
    analyze_grammar_focus,
    missing_api_key_user_message,
    resolve_llm_api_key,
    verify_llm_connection,
)

router = APIRouter(prefix="/api/generator", tags=["generator"])


def _check_answer_distribution(questions: list[dict], threshold: float = 0.4) -> bool:
    """특정 번호가 전체의 threshold 초과 시 True 반환 (재조정 필요)"""
    answers = [q.get("answer") for q in questions if q.get("answer")]
    if not answers:
        return False
    dist = Counter(answers)
    max_count = max(dist.values())
    return max_count / len(answers) > threshold


# [버그 #3 수정] db 파라미터 제거 → 내부에서 독립 세션 생성
async def _generate_stream(
    exam_id: int,
    grade_level: str,
    grammar_focus: str | None,
    num_per_item: int,
    llm_provider: str,
    api_key: str | None,
    llm_model: str | None,
    anthropic_base_url: str | None,
    openai_base_url: str | None,
    openai_organization: str | None,
    openai_project: str | None,
):
    """SSE 스트림 제너레이터"""

    def send(event: str, data: dict) -> str:
        return f"data: {json.dumps({'event': event, **data}, ensure_ascii=False)}\n\n"

    db = SessionLocal()
    try:
        if not resolve_llm_api_key(llm_provider, api_key):
            yield send(
                "error",
                {"message": missing_api_key_user_message(llm_provider)},
            )
            return

        # 1. 원본 문항 로드
        exam = db.query(Exam).filter(Exam.id == exam_id).first()
        if not exam:
            yield send("error", {"message": "시험지를 찾을 수 없습니다."})
            return

        questions = db.query(Question).filter(
            Question.exam_id == exam_id
        ).order_by(Question.order_index).all()

        if not questions:
            yield send("error", {"message": "문항이 없습니다."})
            return

        total = len(questions)
        yield send("start", {"total": total, "message": f"총 {total}개 문항 처리 시작"})

        # 2. 문법 포인트 자동 감지
        q_dicts = [
            {
                "instruction": q.instruction,
                "question_text": q.question_text,
                **{f"choice_{i}": getattr(q, f"choice_{i}") for i in range(1, 6)},
                "answer": q.answer,
            }
            for q in questions
        ]

        if not grammar_focus:
            yield send("progress", {"message": "문법 포인트 자동 분석 중...", "completed": 0})
            grammar_focus = await analyze_grammar_focus(
                q_dicts,
                llm_provider=llm_provider,
                api_key=api_key,
                llm_model=llm_model,
                anthropic_base_url=anthropic_base_url,
                openai_base_url=openai_base_url,
                openai_organization=openai_organization,
                openai_project=openai_project,
            )
            yield send("progress", {"message": f"문법 포인트: {grammar_focus}", "completed": 0})

        # 3. 쌍둥이 시험지 생성
        twin_exam = Exam(
            name=f"{exam.name} - 쌍둥이",
            description=f"원본: {exam.name} | 난이도: {grade_level} | 문법: {grammar_focus}",
            grade_level=grade_level,
            grammar_focus=grammar_focus,
            is_twin_exam=True,
            original_exam_id=exam.id
        )
        db.add(twin_exam)
        db.commit()
        db.refresh(twin_exam)

        generated_all: list[dict] = []
        used_topics: list[str] = []
        errors: list[str] = []

        for idx, (q, q_dict) in enumerate(zip(questions, q_dicts)):
            yield send("progress", {
                "message": f"문항 {idx + 1}/{total} 생성 중...",
                "completed": idx,
                "total": total,
                "percent": int(idx / total * 100)
            })

            try:
                twins = await generate_twin_questions(
                    question=q_dict,
                    grade_level=grade_level,
                    grammar_focus=grammar_focus,
                    num_questions=num_per_item,
                    used_topics=used_topics,
                    llm_provider=llm_provider,
                    api_key=api_key,
                    llm_model=llm_model,
                    anthropic_base_url=anthropic_base_url,
                    openai_base_url=openai_base_url,
                    openai_organization=openai_organization,
                    openai_project=openai_project,
                )

                if not twins:
                    errors.append(
                        f"문항 {idx + 1}: 쌍둥이 0개 "
                        "(유사도 검사 탈락·JSON 추출 실패·빈 배열 등으로 "
                        "재시도 후에도 결과 없음)"
                    )
                    yield send(
                        "warning",
                        {
                            "message": errors[-1][:200],
                        },
                    )

                for twin_idx, twin in enumerate(twins):
                    twin_q = Question(
                        exam_id=twin_exam.id,
                        instruction=twin.get("instruction"),
                        question_text=twin.get("question_text"),
                        choice_1=twin.get("choice_1"),
                        choice_2=twin.get("choice_2"),
                        choice_3=twin.get("choice_3"),
                        choice_4=twin.get("choice_4"),
                        choice_5=twin.get("choice_5"),
                        answer=twin.get("answer"),
                        question_type=q.question_type,
                        is_twin=True,
                        original_question_id=q.id,
                        order_index=idx * num_per_item + twin_idx,
                    )
                    db.add(twin_q)
                    generated_all.append(twin)

                    # 소재 추적 (question_text + 선지에서 주요 단어 추출)
                    track_text = " ".join(filter(None, [
                        twin.get("question_text") or "",
                        twin.get("choice_1") or "",
                        twin.get("choice_2") or "",
                        twin.get("choice_3") or "",
                    ]))
                    words = [w.lower() for w in track_text.split() if len(w) > 3 and w.isalpha()]
                    if words:
                        used_topics.extend(words[:3])

                db.commit()

            except Exception as e:
                error_msg = f"문항 {idx + 1} 생성 실패: {str(e)[:100]}"
                errors.append(error_msg)
                yield send("warning", {"message": error_msg})

        # 4. 정답 분포 검증
        answer_dist = Counter(q.get("answer") for q in generated_all if q.get("answer"))
        dist_summary = {f"answer_{k}": v for k, v in answer_dist.items()}

        needs_rebalance = _check_answer_distribution(generated_all)

        yield send("done", {
            "message": "생성 완료",
            "result_exam_id": twin_exam.id,
            "total_generated": len(generated_all),
            "answer_distribution": dist_summary,
            "needs_rebalance_warning": needs_rebalance,
            "errors": errors,
            "grammar_focus": grammar_focus,
        })

    finally:
        db.close()


@router.post("/verify")
async def verify_llm(req: VerifyRequest):
    """선택한 제공자·키·모델로 최소 API 호출 1회 (연결 확인)"""
    ok, message = await verify_llm_connection(
        req.llm_provider,
        req.api_key,
        req.llm_model,
        req.anthropic_base_url,
        req.openai_base_url,
        req.openai_organization,
        req.openai_project,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message}


# [버그 #3 수정] Depends(get_db) 제거
@router.post("/generate")
async def generate_twins(req: GenerateRequest):
    """쌍둥이 문항 생성 - SSE 스트리밍"""
    return StreamingResponse(
        _generate_stream(
            exam_id=req.exam_id,
            grade_level=req.grade_level,
            grammar_focus=req.grammar_focus,
            num_per_item=req.num_questions_per_item,
            llm_provider=req.llm_provider,
            api_key=req.api_key,
            llm_model=req.llm_model,
            anthropic_base_url=req.anthropic_base_url,
            openai_base_url=req.openai_base_url,
            openai_organization=req.openai_organization,
            openai_project=req.openai_project,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


@router.get("/result/{exam_id}")
def get_result(exam_id: int, db: Session = Depends(get_db)):
    """생성 결과 조회"""
    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="찾을 수 없습니다.")

    questions = db.query(Question).filter(
        Question.exam_id == exam_id
    ).order_by(Question.order_index).all()

    answer_dist = Counter(q.answer for q in questions if q.answer)

    return {
        "exam": {
            "id": exam.id,
            "name": exam.name,
            "grade_level": exam.grade_level,
            "grammar_focus": exam.grammar_focus,
            "is_twin_exam": exam.is_twin_exam,
            "original_exam_id": exam.original_exam_id,
        },
        "questions": [
            {
                "id": q.id,
                "order_index": q.order_index,
                "instruction": q.instruction,
                "question_text": q.question_text,
                **{f"choice_{i}": getattr(q, f"choice_{i}") for i in range(1, 6)},
                "answer": q.answer,
                "question_type": q.question_type,
                "is_twin": q.is_twin,
                "original_question_id": q.original_question_id,
            }
            for q in questions
        ],
        "answer_distribution": dict(answer_dist),
        "total": len(questions),
    }
