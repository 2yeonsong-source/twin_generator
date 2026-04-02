from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from ..database import get_db
from ..models import Exam, Question
from ..schemas import ExamCreate, ExamResponse

router = APIRouter(prefix="/api/exams", tags=["exams"])


@router.get("/", response_model=List[ExamResponse])
def list_exams(db: Session = Depends(get_db)):
    exams = db.query(Exam).order_by(Exam.created_at.desc()).all()
    result = []
    for exam in exams:
        count = db.query(Question).filter(Question.exam_id == exam.id).count()
        r = ExamResponse.model_validate(exam)
        r.question_count = count
        result.append(r)
    return result


@router.get("/{exam_id}", response_model=ExamResponse)
def get_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="시험지를 찾을 수 없습니다.")
    count = db.query(Question).filter(Question.exam_id == exam_id).count()
    r = ExamResponse.model_validate(exam)
    r.question_count = count
    return r


@router.get("/{exam_id}/questions")
def get_exam_questions(exam_id: int, db: Session = Depends(get_db)):
    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="시험지를 찾을 수 없습니다.")
    questions = db.query(Question).filter(Question.exam_id == exam_id).order_by(Question.order_index).all()
    return [
        {
            "id": q.id,
            "instruction": q.instruction,
            "question_text": q.question_text,
            "choice_1": q.choice_1,
            "choice_2": q.choice_2,
            "choice_3": q.choice_3,
            "choice_4": q.choice_4,
            "choice_5": q.choice_5,
            "answer": q.answer,
            "question_type": q.question_type,
            "order_index": q.order_index,
            "is_twin": q.is_twin,
            "original_question_id": q.original_question_id,
        }
        for q in questions
    ]


@router.delete("/{exam_id}")
def delete_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        raise HTTPException(status_code=404, detail="시험지를 찾을 수 없습니다.")
    db.delete(exam)
    db.commit()
    return {"message": "삭제되었습니다."}
