from sqlalchemy import (
    Column, Integer, String, Text, Boolean,
    DateTime, ForeignKey, func
)
from sqlalchemy.orm import relationship
from .database import Base


class Exam(Base):
    """시험지 (원본 또는 쌍둥이)"""
    __tablename__ = "exams"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    grade_level = Column(String(20), nullable=True)       # 예: 고1, 고2, 중3
    grammar_focus = Column(String(255), nullable=True)    # 예: 현재완료, 관계사

    is_twin_exam = Column(Boolean, default=False, nullable=False)
    original_exam_id = Column(Integer, ForeignKey("exams.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    questions = relationship(
        "Question",
        back_populates="exam",
        cascade="all, delete-orphan",
        order_by="Question.order_index",
    )
    original_exam = relationship(
        "Exam",
        remote_side=[id],
        back_populates="twin_exams",
    )
    twin_exams = relationship(
        "Exam",
        back_populates="original_exam",
        foreign_keys=[original_exam_id],
    )

    def __repr__(self):
        return f"<Exam id={self.id} name={self.name!r} is_twin={self.is_twin_exam}>"


class Question(Base):
    """문항 (원본 또는 쌍둥이)"""
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    exam_id = Column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)

    # 문항 내용
    instruction = Column(Text, nullable=True)      # 지시문
    question_text = Column(Text, nullable=True)    # 문제 본문
    choice_1 = Column(Text, nullable=True)
    choice_2 = Column(Text, nullable=True)
    choice_3 = Column(Text, nullable=True)
    choice_4 = Column(Text, nullable=True)
    choice_5 = Column(Text, nullable=True)
    answer = Column(String(10), nullable=True)      # "1" ~ "5" 또는 주관식 답안

    # 분류
    question_type = Column(String(20), default="objective")  # objective | subjective
    order_index = Column(Integer, default=0, nullable=False)

    # 쌍둥이 추적
    is_twin = Column(Boolean, default=False, nullable=False)
    original_question_id = Column(
        Integer, ForeignKey("questions.id", ondelete="SET NULL"), nullable=True
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    exam = relationship("Exam", back_populates="questions")
    original_question = relationship(
        "Question",
        remote_side=[id],
        back_populates="twin_questions",
    )
    twin_questions = relationship(
        "Question",
        back_populates="original_question",
        foreign_keys=[original_question_id],
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "exam_id": self.exam_id,
            "instruction": self.instruction,
            "question_text": self.question_text,
            "choice_1": self.choice_1,
            "choice_2": self.choice_2,
            "choice_3": self.choice_3,
            "choice_4": self.choice_4,
            "choice_5": self.choice_5,
            "answer": self.answer,
            "question_type": self.question_type,
            "order_index": self.order_index,
            "is_twin": self.is_twin,
            "original_question_id": self.original_question_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self):
        return f"<Question id={self.id} exam_id={self.exam_id} order={self.order_index}>"
