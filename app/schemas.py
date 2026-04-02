from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime


class QuestionBase(BaseModel):
    instruction: Optional[str] = None
    question_text: Optional[str] = None
    choice_1: Optional[str] = None
    choice_2: Optional[str] = None
    choice_3: Optional[str] = None
    choice_4: Optional[str] = None
    choice_5: Optional[str] = None
    answer: Optional[str] = None
    question_type: Optional[str] = "objective"
    order_index: Optional[int] = 0


class QuestionCreate(QuestionBase):
    exam_id: int


class QuestionResponse(QuestionBase):
    id: int
    exam_id: int
    is_twin: bool
    original_question_id: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class ExamBase(BaseModel):
    name: str
    description: Optional[str] = None
    grade_level: Optional[str] = None
    grammar_focus: Optional[str] = None


class ExamCreate(ExamBase):
    pass


class ExamResponse(ExamBase):
    id: int
    is_twin_exam: bool
    original_exam_id: Optional[int]
    created_at: datetime
    question_count: Optional[int] = 0

    class Config:
        from_attributes = True


# 생성 요청/응답
class GenerateRequest(BaseModel):
    exam_id: int
    grade_level: str           # 예: 고1, 고2, 중3
    grammar_focus: Optional[str] = None  # None이면 자동 감지
    num_questions_per_item: int = 1  # 문항당 쌍둥이 수 (기본 1)
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    api_key: Optional[str] = Field(
        default=None,
        description="프론트 등에서 전달. 비우면 ANTHROPIC_API_KEY / OPENAI_API_KEY 환경 변수 사용",
    )
    llm_model: Optional[str] = Field(
        default=None,
        description="각 제공자 API에 넘길 모델 ID. 비우면 ANTHROPIC_MODEL / OPENAI_MODEL 환경 변수 또는 서버 기본값",
    )
    anthropic_base_url: Optional[str] = Field(
        default=None,
        description="Anthropic API 베이스 URL (비우면 ANTHROPIC_BASE_URL 또는 기본 엔드포인트)",
    )
    openai_base_url: Optional[str] = Field(
        default=None,
        description="OpenAI 호환 API 베이스 URL (비우면 OPENAI_BASE_URL 또는 https://api.openai.com/v1)",
    )
    openai_organization: Optional[str] = Field(
        default=None,
        description="OpenAI Organization ID (org-...). 비우면 OPENAI_ORGANIZATION",
    )
    openai_project: Optional[str] = Field(
        default=None,
        description="OpenAI Project ID (proj_...). 프로젝트 범위 키일 때 필요. 비우면 OPENAI_PROJECT",
    )


class VerifyRequest(BaseModel):
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    api_key: Optional[str] = None
    llm_model: Optional[str] = None
    anthropic_base_url: Optional[str] = None
    openai_base_url: Optional[str] = None
    openai_organization: Optional[str] = None
    openai_project: Optional[str] = None


class GenerateStatus(BaseModel):
    status: str  # pending | running | done | error
    message: Optional[str] = None
    progress: Optional[int] = None   # 0~100
    total: Optional[int] = None
    completed: Optional[int] = None
    result_exam_id: Optional[int] = None


class AnswerDistribution(BaseModel):
    answer_1: int = 0
    answer_2: int = 0
    answer_3: int = 0
    answer_4: int = 0
    answer_5: int = 0
