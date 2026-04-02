import logging
import re
import traceback
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Exam, Question
from ..services.excel_service import read_excel_questions, create_twin_excel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/upload", tags=["upload"])


def _content_disposition_attachment(filename: str) -> str:
    """헤더는 반드시 ASCII — 항상 RFC5987 filename*만 사용 (latin-1 인코딩 오류 방지)."""
    name = (filename or "twin_export").strip() or "twin_export"
    if not name.lower().endswith(".xlsx"):
        name = f"{name}.xlsx"
    # 파일명에 따옴표·제어문자 등이 있어도 안전하게 인코딩
    safe_name = re.sub(r'[\r\n"]+', "_", name)[:180]
    quoted = quote(safe_name, safe="")
    return f"attachment; filename*=utf-8''{quoted}"


@router.post("/questions")
async def upload_questions(
    file: UploadFile = File(...),
    exam_name: str = Form(...),
    grade_level: str = Form(default=""),
    grammar_focus: str = Form(default=""),
    db: Session = Depends(get_db)
):
    """Excel 문항 파일 업로드 → DB 저장"""
    if not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Excel 파일(.xlsx)만 업로드 가능합니다.")

    contents = await file.read()

    try:
        questions = read_excel_questions(contents)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"파일 파싱 오류: {str(e)}")

    if not questions:
        raise HTTPException(status_code=400, detail="문항을 찾을 수 없습니다. 파일 형식을 확인해주세요.")

    exam = Exam(
        name=exam_name,
        grade_level=grade_level or None,
        grammar_focus=grammar_focus or None,
        is_twin_exam=False
    )
    db.add(exam)
    db.commit()
    db.refresh(exam)

    for idx, q_data in enumerate(questions):
        has_choices = any(q_data.get(f"choice_{i}") for i in range(1, 6))
        q = Question(
            exam_id=exam.id,
            instruction=q_data.get("instruction"),
            question_text=q_data.get("question_text"),
            choice_1=q_data.get("choice_1"),
            choice_2=q_data.get("choice_2"),
            choice_3=q_data.get("choice_3"),
            choice_4=q_data.get("choice_4"),
            choice_5=q_data.get("choice_5"),
            answer=q_data.get("answer"),
            question_type="objective" if has_choices else "subjective",
            order_index=idx,
        )
        db.add(q)

    db.commit()

    return {
        "exam_id": exam.id,
        "exam_name": exam.name,
        "question_count": len(questions),
        "message": f"{len(questions)}개 문항이 업로드되었습니다."
    }


def _q_to_dict(q) -> dict:
    return {
        "instruction": q.instruction,
        "question_text": q.question_text,
        "choice_1": q.choice_1,
        "choice_2": q.choice_2,
        "choice_3": q.choice_3,
        "choice_4": q.choice_4,
        "choice_5": q.choice_5,
        "answer": q.answer,
    }


@router.get("/download/{exam_id}")
def download_twin_excel(exam_id: int, db: Session = Depends(get_db)):
    """쌍둥이 시험지 Excel 다운로드 (시트: 원본 문항 / 쌍둥이 문항)"""
    print(f"[DOWNLOAD] called exam_id={exam_id}", flush=True)
    try:
        exam = (
            db.query(Exam)
            .filter(Exam.id == exam_id, Exam.is_twin_exam == True)  # noqa: E712
            .first()
        )
        if not exam:
            raise HTTPException(status_code=404, detail="쌍둥이 시험지를 찾을 수 없습니다.")

        original_exam = None
        if exam.original_exam_id is not None:
            original_exam = db.query(Exam).filter(Exam.id == exam.original_exam_id).first()

        twin_questions = (
            db.query(Question)
            .filter(Question.exam_id == exam_id)
            .order_by(Question.order_index)
            .all()
        )

        original_questions = []
        if original_exam:
            original_questions = (
                db.query(Question)
                .filter(Question.exam_id == original_exam.id)
                .order_by(Question.order_index)
                .all()
            )

        excel_bytes = create_twin_excel(
            [_q_to_dict(q) for q in original_questions],
            [_q_to_dict(q) for q in twin_questions],
        )

        out_name = f"{exam.name}.xlsx" if exam.name else "twin_export.xlsx"
        if not out_name.lower().endswith(".xlsx"):
            out_name = f"{out_name}.xlsx"

        body = (
            bytes(excel_bytes)
            if isinstance(excel_bytes, (bytearray, memoryview))
            else excel_bytes
        )
        if not isinstance(body, bytes):
            body = bytes(body)

        return Response(
            content=body,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": _content_disposition_attachment(out_name)},
        )
    except HTTPException:
        raise
    except BaseException as exc:
        tb = traceback.format_exc()
        try:
            logger.error("엑셀 다운로드 처리 중 오류:\n%s", tb)
        except Exception:
            pass
        try:
            detail = f"엑셀 생성 실패: {type(exc).__name__}: {tb[:800]}"
        except Exception:
            detail = "엑셀 생성 실패: 알 수 없는 오류"
        raise HTTPException(status_code=500, detail=detail)
