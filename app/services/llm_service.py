"""
Claude Sonnet 기반 쌍둥이 문항 생성 서비스
핵심 설계 원칙:
1. 정답 위치를 강제하지 않고 LLM이 자유롭게 생성 → 사후 분포 검증
2. 규칙 최소화: 핵심만 남기고 나머지는 LLM의 판단에 위임
3. 문법 포인트와 소재를 분리하여 소재를 자유롭게 변형
4. 문항 유형별 few-shot 예시 제공
"""
import os
import json
import re
import asyncio
from pathlib import Path
from urllib.parse import urlparse
from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from typing import Optional

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-5"
DEFAULT_OPENAI_MODEL = "gpt-4o"

# 학년별 문법·난이도 기준 데이터 로드
_GRADE_DATA: dict = {}
try:
    _json_path = Path(__file__).parent / "grade_grammar_data.json"
    with open(_json_path, encoding="utf-8") as _f:
        _raw = json.load(_f)
    for _g in _raw.get("grades", []):
        _GRADE_DATA[_g["grade"]] = _g
except Exception:
    pass


def _get_grade_context(grade_level: str) -> str:
    """학년별 문법·난이도 기준 요약 (프롬프트 주입용). 데이터 없으면 빈 문자열 반환."""
    grade_data = _GRADE_DATA.get(grade_level)
    if not grade_data:
        return ""
    overview = (grade_data.get("overview") or "")[:120]
    topics = grade_data.get("topics", [])
    lines = [f"【{grade_level} 문법·난이도 기준표】"]
    lines.append(f"개요: {overview}")
    lines.append("핵심 구문 및 난이도 시그널:")
    for t in topics:
        name = t.get("topic", "")
        scope = (t.get("scope") or "")[:60]
        signals_raw = t.get("signals") or ""
        # "시그널:" 뒤 첫 문장만 추출
        if "시그널:" in signals_raw:
            signal = signals_raw.split("시그널:")[-1].strip().split("\n")[0][:80]
        else:
            signal = signals_raw[:80]
        lines.append(f"  · {name} ({scope}) → {signal}")
    return "\n".join(lines)


def resolve_llm_api_key(provider: str, api_key: str | None) -> str:
    """요청 본문 키 우선, 없으면 환경 변수."""
    k = (api_key or "").strip()
    if k:
        return k
    if provider == "anthropic":
        return (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if provider == "openai":
        return (os.getenv("OPENAI_API_KEY") or "").strip()
    return ""


def missing_api_key_user_message(provider: str) -> str:
    """프론트·환경 변수 모두 없을 때 안내 문구."""
    if provider == "openai":
        return (
            "OpenAI API 키가 없습니다. 화면의 「OpenAI API Key」칸에 "
            "team-sk-... 또는 sk-... 키를 붙여 넣으세요. "
            "또는 uvicorn을 실행하는 PC의 .env에 OPENAI_API_KEY를 넣으면 입력란은 비워도 됩니다."
        )
    return (
        "Anthropic API 키가 없습니다. 「Anthropic API Key」에 입력하거나 "
        "환경 변수 ANTHROPIC_API_KEY를 설정하세요."
    )


def resolve_llm_model(provider: str, llm_model: str | None) -> str:
    """요청 모델명 우선, 없으면 환경 변수, 없으면 내장 기본값."""
    m = (llm_model or "").strip()
    if m:
        return m
    if provider == "anthropic":
        return (os.getenv("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL).strip()
    if provider == "openai":
        return (os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip()
    return DEFAULT_ANTHROPIC_MODEL


def resolve_anthropic_base_url(request_url: str | None) -> str | None:
    u = (request_url or "").strip()
    if u:
        return u.rstrip("/")
    env = (os.getenv("ANTHROPIC_BASE_URL") or "").strip()
    return env.rstrip("/") or None


def _normalize_openai_base_url(url: str) -> str:
    """path가 없으면 /v1 추가 (OpenAI Python SDK 관례). 게이트웨이 전용 path가 있으면 그대로 둠."""
    u = url.strip().rstrip("/")
    if not u:
        return u
    parsed = urlparse(u)
    path = parsed.path or ""
    if path in ("", "/"):
        return f"{u}/v1"
    return u


def resolve_openai_base_url(request_url: str | None) -> str | None:
    u = (request_url or "").strip()
    if u:
        return _normalize_openai_base_url(u)
    env = (os.getenv("OPENAI_BASE_URL") or "").strip()
    if env:
        return _normalize_openai_base_url(env)
    return None


def resolve_openai_organization(request_org: str | None) -> str | None:
    o = (request_org or "").strip()
    if o:
        return o
    env = (
        os.getenv("OPENAI_ORGANIZATION")
        or os.getenv("OPENAI_ORG_ID")
        or ""
    ).strip()
    return env or None


def resolve_openai_project(request_proj: str | None) -> str | None:
    p = (request_proj or "").strip()
    if p:
        return p
    return (
        os.getenv("OPENAI_PROJECT")
        or os.getenv("OPENAI_PROJECT_ID")
        or ""
    ).strip() or None


async def _complete_chat(
    *,
    provider: str,
    api_key: str,
    model: str,
    system: str,
    user_message: str,
    max_tokens: int,
    temperature: float,
    anthropic_base_url: str | None = None,
    openai_base_url: str | None = None,
    openai_organization: str | None = None,
    openai_project: str | None = None,
) -> str:
    if provider == "anthropic":
        kwargs: dict = {"api_key": api_key}
        base = resolve_anthropic_base_url(anthropic_base_url)
        if base:
            kwargs["base_url"] = base
        client = AsyncAnthropic(**kwargs)
        response = await client.messages.create(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text.strip()

    if provider == "openai":
        kwargs = {"api_key": api_key}
        base = resolve_openai_base_url(openai_base_url)
        if base:
            kwargs["base_url"] = base
        org = resolve_openai_organization(openai_organization)
        if org:
            kwargs["organization"] = org
        proj = resolve_openai_project(openai_project)
        if proj:
            kwargs["project"] = proj
        client = AsyncOpenAI(**kwargs)
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return (response.choices[0].message.content or "").strip()

    raise ValueError(f"unsupported llm provider: {provider}")


async def verify_llm_connection(
    llm_provider: str,
    api_key: str | None,
    llm_model: str | None,
    anthropic_base_url: str | None = None,
    openai_base_url: str | None = None,
    openai_organization: str | None = None,
    openai_project: str | None = None,
) -> tuple[bool, str]:
    """최소 호출로 키·모델·네트워크 연결 확인. (성공 여부, 메시지)"""
    key = resolve_llm_api_key(llm_provider, api_key)
    if not key:
        return False, missing_api_key_user_message(llm_provider)
    model = resolve_llm_model(llm_provider, llm_model)
    try:
        await _complete_chat(
            provider=llm_provider,
            api_key=key,
            model=model,
            system="Reply with exactly one word: OK",
            user_message="ping",
            max_tokens=16,
            temperature=0,
            anthropic_base_url=anthropic_base_url,
            openai_base_url=openai_base_url,
            openai_organization=openai_organization,
            openai_project=openai_project,
        )
        return True, f"연결 성공 (모델: {model})"
    except Exception as e:
        err = str(e)
        if len(err) > 500:
            err = err[:500] + "…"
        return False, err


SYSTEM_PROMPT = """당신은 영어 문법 시험 문항을 전문적으로 설계하는 출제 전문가입니다.

## 역할
원본 문항의 문법 포인트·지시문 유형을 유지하면서, 소재와 표현을 완전히 교체한 "쌍둥이 문항"을 생성합니다.

## 쌍둥이 문항의 정의
- **같아야 하는 것**: 지시문(문구·형식), **문법 포인트**, 문항 유형(빈칸/어법/배열 등), 선지 개수
- **달라야 하는 것**: 문장의 소재·주어·동사·목적어·배경 상황 (최소 어휘 60% 교체)

## 출제 난이도 (사용자가 지정한 학년)
- 사용자 메시지에 적힌 **난이도(학년)** 는 원본 시험지가 아니라 **이번 쌍둥이 문항의 출제 기준**이다.
- 원본 문항의 어휘 난이도·문장 길이·구문 복잡도를 맞출 필요가 **없다**. 지정 학년에 맞출 것.
- 사용자 메시지에 포함된 **학년별 문법·난이도 기준표**를 참고하여 어휘 수준·문장 길이·구문 복잡도를 결정할 것. (기준표가 없는 학년은 일반적인 중·고교 영어 수준으로 판단)

## 영어 문장 품질 기준 (가장 중요)
생성하는 모든 영어 문장은 아래 기준을 반드시 충족해야 합니다.
1. **원어민이 실제로 쓰는 자연스러운 문장**이어야 함 — 문법적으로 가능하더라도 어색하면 금지
2. **동사의 의미·용법을 정확히** 사용할 것 (예: "have"를 '주다'로 쓰는 것은 틀림 → "give/bring/send" 사용)
3. **의미론적으로 완전**해야 함 — 누가·무엇을·어떻게 했는지 문맥이 자연스럽게 완성될 것
4. **교과서 예문 수준의 명확하고 교육적인 문장**을 목표로 할 것
5. 정답이 명확히 1개여야 함
6. 오답 선지가 그럴듯하게 틀려야 함 (완전히 엉터리 선지 금지)
7. 소재는 일상적이고 다양하게 (카페, 여행, 스포츠, SNS, 음식, 음악, 쇼핑, 학교, 환경, 기술 등 매 문항 다른 소재)

## 어법 오류 찾기 유형 전용 규칙 (지시문에 "틀린", "옳지 않은" 포함 시 반드시 적용)
- 선지 중 **정확히 1개만** 명확한 문법 오류를 포함한다 (이것이 정답)
- 나머지 모든 선지는 **문법적으로 완전히 올바른** 자연스러운 문장이어야 한다
- 전체 선지가 다 옳거나, 오류가 2개 이상이면 **절대 무효** — 반드시 재생성
- 오류는 해당 문법 포인트(수일치, 시제, 준동사, 관계사 등)와 연관된 명확한 오류일 것
- 정답 선지의 오류는 한 단어 또는 한 표현의 명확한 문법 위반이어야 함 (해석 여지 없이 틀린 것)

## 절대 금지 사항
- JSON 외 다른 텍스트 출력 금지
- instruction과 question_text 혼합 금지
- 원본과 단어 1~2개만 다른 문항 생성 금지
- 없는 선지(원본에 선지4·5 없으면)는 반드시 null
- 의미가 어색하거나 비자연스러운 영어 문장 생성 금지
- **모든 선지는 서로 달라야 함** — 동일한 내용의 선지가 2개 이상 나오는 것은 절대 금지 (오답 선지를 정답 선지로 채우는 것 포함)
- **문장 변환형(수동태·능동태 등) 주관식**: answer 필드는 반드시 생성한 question_text 문장을 직접 변환한 결과여야 함 — question_text와 answer의 동사·구조가 일치하지 않는 것 절대 금지
  - 사역동사 수동태 변환 규칙: make+O+V → be made to V / have+O+V → be had to V / let+O+V → be allowed to V"""


# [버그 #4 수정] 데드코드(choices 리스트 생성 블록) 제거
def _build_choices_info(question: dict) -> str:
    """선지 정보 문자열 생성"""
    lines = []
    for i in range(1, 6):
        val = question.get(f"choice_{i}")
        if val:
            nums = ["①", "②", "③", "④", "⑤"]
            lines.append(f"  {nums[i-1]} {val}")

    return "[선지]\n" + "\n".join(lines) if lines else "[선지] 없음 (주관식)"


def _count_choices(question: dict) -> int:
    count = 0
    for i in range(1, 6):
        if question.get(f"choice_{i}"):
            count += 1
    return count


def _build_few_shot_for_type(question: dict) -> str:
    """문항 유형에 따른 few-shot 예시 선택"""
    instruction = (question.get("instruction") or "").strip()
    q_text = (question.get("question_text") or "").strip()
    choices = [question.get(f"choice_{i}") for i in range(1, 6) if question.get(f"choice_{i}")]

    has_choices = len(choices) > 0

    # 대화형 감지
    is_dialogue = bool(re.search(r'\b[AB]:', q_text or ""))

    # 어법 오류 감지
    is_error_find = any(kw in instruction for kw in ["어법상 틀린", "어법상 옳지 않은", "틀린 것", "옳지 않은"])

    # 짝지어진(쌍 선지) 감지
    is_paired = any(kw in instruction for kw in ["짝지어진", "짝지어", "바르게 짝지"])

    # 문장 변환형 감지 (수동태·능동태·문장 전환)
    is_transform = any(kw in instruction for kw in [
        "수동태", "능동태", "바꾸어 쓰시오", "바꿔 쓰시오", "전환하시오", "고쳐 쓰시오"
    ])

    # 빈칸 완성 감지
    is_blank = "_____" in (q_text or "") or "빈칸" in instruction

    # 배열 감지
    is_order = "배열" in instruction or "순서" in instruction

    if is_transform:
        return """
=== 예시: 문장 변환형 (수동태) ===
[원본]
지시문: 다음 문장을 수동태 문장으로 바꾸어 쓰시오.
문제: The coach will make the players run ten laps.
→ The players __________ by the coach.
정답: will be made to run

[쌍둥이 A — make 사역문]
지시문: 다음 문장을 수동태 문장으로 바꾸어 쓰시오.
문제: The director will make the actors rehearse the scene.
→ The actors __________ by the director.
정답: will be made to rehearse
← question_text에 make가 있으므로 정답은 반드시 be made to V 형태.

[쌍둥이 B — have 사역문]
지시문: 다음 문장을 수동태 문장으로 바꾸어 쓰시오.
문제: Anna will have Paul clean the room.
→ Paul __________ by Anna.
정답: will be had to clean
← question_text에 have가 있으므로 정답은 반드시 be had to V 형태. be made to V로 바꾸면 절대 안 됨.

[쌍둥이 C — let 사역문]
지시문: 다음 문장을 수동태 문장으로 바꾸어 쓰시오.
문제: The manager will let the staff leave early.
→ The staff __________ by the manager.
정답: will be allowed to leave
← question_text에 let이 있으므로 정답은 반드시 be allowed to V 형태.

⚠️ 핵심 제약:
1. question_text에 사용된 사역동사(make/have/let)를 확인한 뒤 해당 수동태 형태로만 answer를 작성할 것.
2. question_text의 동사와 answer의 동사가 반드시 대응해야 함 — 불일치 절대 금지."""

    elif is_paired:
        return """
=== 예시: 빈칸 짝지어진 것 고르기 ===
[원본]
지시문: 다음 빈칸에 알맞은 말이 바르게 짝지어진 것을 고르시오.
문제: She was praised __________ her teacher. The letter was sent __________ express mail.
선지: ① by - by  ② by - with  ③ with - by  ④ for - by  ⑤ by - for
정답: ①
← 각 선지는 반드시 서로 다른 전치사 조합이어야 함.
  정답 선지(①)와 동일한 조합("by - by")을 다른 번호에 중복 사용하면 절대 안 됨.

[쌍둥이]
지시문: 다음 빈칸에 알맞은 말이 바르게 짝지어진 것을 고르시오.
문제: The book was written __________ a famous author. It is read __________ students worldwide.
선지: ① by - by  ② by - from  ③ with - by  ④ for - with  ⑤ by - for
정답: ①
← ①만 정답(둘 다 수동태 행위자 by). ②③④⑤는 각기 다른 조합으로 오답을 구성.

⚠️ 핵심 제약: 5개 선지 모두 내용이 달라야 함. 정답 선지와 동일한 조합을 다른 번호에 쓰는 것은 절대 금지."""

    elif is_dialogue:
        return """
=== 예시: 대화형 빈칸 ===
[원본]
지시문: 다음 대화의 빈칸에 알맞은 것을 고르시오.
문제: A: _____ you finished your homework yet?
B: No, I haven't. I'm still working on it.
선지: ① Did ② Have ③ Are ④ Do ⑤ Were
정답: ②

[쌍둥이]
지시문: 다음 대화의 빈칸에 알맞은 것을 고르시오.
문제: A: _____ your sister ever traveled abroad?
B: Yes, she has. She visited Japan last summer.
선지: ① Did ② Has ③ Is ④ Does ⑤ Was
정답: ②"""

    elif is_error_find:
        return """
=== 예시: 어법 오류 찾기 ===
[원본]
지시문: 다음 중 어법상 틀린 것을 고르시오.
문제: (없음)
선지: ① She has lived here since 2010. ② He don't know the answer. ③ We went to the park yesterday. ④ They are playing soccer now. ⑤ I will call you tomorrow.
정답: ②
← ②만 오류("don't"→"doesn't", 수일치). ①③④⑤는 모두 문법적으로 완전히 올바름.

[쌍둥이]
지시문: 다음 중 어법상 틀린 것을 고르시오.
문제: (없음)
선지: ① The children have already eaten lunch. ② My brother work at a hospital. ③ She was reading a book when I arrived. ④ We will leave for Paris next Monday. ⑤ He has never seen such a beautiful sunset.
정답: ②
← ②만 오류("work"→"works", 수일치). ①③④⑤는 모두 문법적으로 완전히 올바름.

⚠️ 핵심 제약: 반드시 오류 선지 정확히 1개, 나머지 전부 문법적으로 옳은 완전한 문장. 전체가 다 옳으면 무효."""

    elif is_blank and has_choices:
        return """
=== 예시: 빈칸 완성 (문법형) ===
[원본]
지시문: 다음 문장의 빈칸에 알맞은 것을 고르시오.
문제: My father bought a new car last week.
선지: ① buy ② buys ③ bought ④ buying ⑤ has bought
정답: ③

[쌍둥이]
지시문: 다음 문장의 빈칸에 알맞은 것을 고르시오.
문제: The chef prepared a delicious meal for the guests last night.
선지: ① prepare ② prepares ③ prepared ④ preparing ⑤ has prepared
정답: ③"""

    else:
        return """
=== 예시: 일반 문법 문항 ===
[원본]
지시문: 다음 문장의 밑줄 친 부분과 쓰임이 같은 것을 고르시오.
문제: I was surprised to hear the news.
선지: ① She went to the store to buy milk. ② He seemed to be tired. ③ To swim in the ocean is dangerous. ④ I have a lot of work to do. ⑤ She is old enough to drive.
정답: ②

[쌍둥이]
지시문: 다음 문장의 밑줄 친 부분과 쓰임이 같은 것을 고르시오.
문제: He was delighted to receive the award.
선지: ① They ran to catch the last bus. ② She appeared to be nervous. ③ To speak in public takes courage. ④ I need something to eat. ⑤ He is smart enough to solve the problem.
정답: ②"""


def _build_user_prompt(
    question: dict,
    grade_level: str,
    grammar_focus: str,
    used_topics: list[str],
    num_to_generate: int,
    batch_index: int = 0
) -> str:
    instruction = question.get("instruction") or ""
    q_text = question.get("question_text") or ""
    answer = question.get("answer") or ""
    choice_count = _count_choices(question)
    choices_info = _build_choices_info(question)
    few_shot = _build_few_shot_for_type(question)
    is_error_find = any(kw in instruction for kw in ["어법상 틀린", "어법상 옳지 않은", "틀린 것", "옳지 않은"])
    is_transform = any(kw in instruction for kw in [
        "수동태", "능동태", "바꾸어 쓰시오", "바꿔 쓰시오", "전환하시오", "고쳐 쓰시오"
    ])
    grade_context = _get_grade_context(grade_level)

    is_instruction_empty = not instruction.strip()
    is_question_empty = not q_text.strip()

    instruction_display = "(없음 - 쌍둥이도 반드시 빈 문자열)" if is_instruction_empty else instruction
    question_display = "(없음 - 쌍둥이도 반드시 빈 문자열)" if is_question_empty else q_text

    used_topics_str = ""
    if used_topics:
        used_topics_str = f"\n⚠️ 이미 사용된 소재 (절대 중복 사용 금지): {', '.join(used_topics)}"

    is_subjective = choice_count == 0
    answer_rule = (
        "주관식 문항이므로 모범 답안을 answer 필드에 작성"
        if is_subjective
        else f"선지 수: 정확히 {choice_count}개 / 정답 번호는 자유롭게 설정 (단 정답이 반드시 1개여야 함)"
    )

    retry_notice = (
        f"\n🔄 재시도 {batch_index + 1}회차: 이전 시도와 완전히 다른 소재·상황·인물을 사용하세요."
        if batch_index > 0 else ""
    )

    error_find_rule = (
        "\n5. ❗ 어법 오류 찾기 유형 필수: 선지 중 정답 번호 1개에만 명확한 문법 오류를 넣고,"
        " 나머지 모든 선지는 반드시 문법적으로 완전히 올바른 자연스러운 문장일 것."
        " 전체가 다 옳거나 오류가 2개 이상이면 무효이므로 출력 전 반드시 재점검."
    ) if is_error_find else ""

    transform_rule = (
        "\n5. ❗ 문장 변환형 주관식 필수: answer는 반드시 생성한 question_text 문장을 직접 변환한 결과여야 함."
        " question_text에 사용된 사역동사를 확인하고 해당 수동태 형태로만 answer를 작성할 것"
        " (make → be made to V / have → be had to V / let → be allowed to V)."
        " question_text의 동사와 answer의 동사가 불일치하면 절대 무효."
    ) if is_transform else ""

    grade_context_block = f"\n{grade_context}\n" if grade_context else ""

    prompt = f"""■ 출제 난이도(사용자 지정): {grade_level}
  → 지문·선지 전체를 이 학년 수준에 맞출 것 (어휘·문장 길이·구문 복잡도). 원본 문항의 난이도와 달라도 됨.{grade_context_block}
■ 문법 포인트 (원본과 동일하게 유지): {grammar_focus}
{used_topics_str}{retry_notice}

{few_shot}

=== 원본 문항 (참고: 유형·문법만 동일하게 맞출 것) ===
[지시문] {instruction_display}
[문제] {question_display}
{choices_info}
[정답] {answer}

=== 생성 규칙 ===
1. {answer_rule}
2. 문법 포인트는 위 값과 동일하게 유지 (원본 문항과 같은 문법 이슈를 다룰 것)
3. 위의 "이미 사용된 소재" 목록과 겹치지 않는 새로운 소재 선택
4. 출력 전 자가검토: 생성한 각 영어 문장이 해당 학년 교과서에 실릴 만한 자연스러운 문장인지 확인할 것{error_find_rule}{transform_rule}

=== 출력 형식 (JSON 배열, {num_to_generate}개) ===
[
  {{
    "instruction": "원본 지시문 그대로 또는 빈 문자열",
    "question_text": "새로 생성한 문제 문장",
    "choice_1": "선지1 또는 null",
    "choice_2": "선지2 또는 null",
    "choice_3": "선지3 또는 null",
    "choice_4": "선지4 또는 null",
    "choice_5": "선지5 또는 null",
    "answer": "정답 번호 (1~5 중 하나)"
  }}
]"""
    return prompt


def _normalize_answer(val) -> Optional[str]:
    """정수·원문자·한글 번호를 '1'~'5' 문자열로 정규화"""
    if val is None:
        return None
    s = str(val).strip()
    if s.isdigit() and 1 <= int(s) <= 5:
        return s
    circled = {"①": "1", "②": "2", "③": "3", "④": "4", "⑤": "5"}
    if s in circled:
        return circled[s]
    korean = {"일": "1", "이": "2", "삼": "3", "사": "4", "오": "5"}
    if s in korean:
        return korean[s]
    return s


def _postprocess(raw: dict, original: dict) -> dict:
    """후처리: 이상한 라벨 제거, 아포스트로피 공백 제거, 빈 필드 보호"""
    def clean(text: Optional[str], original_val: Optional[str] = None) -> Optional[str]:
        if not text:
            return original_val if original_val else text

        text = text.strip().replace('\\n', '\n')

        # 무효값 처리
        invalid = ["(없음)", "없음", "(none)", "none", "(비어있음)"]
        for inv in invalid:
            if text.lower() == inv.lower():
                return original_val or ""

        # 라벨 제거
        for prefix in ["지시문:", "문제:", "Question:", "Instruction:", "질문:"]:
            if text.startswith(prefix):
                text = text[len(prefix):].strip()

        # 태그 정리
        text = re.sub(r'<\s+', '<', text)
        text = re.sub(r'\s+>', '>', text)
        # 이상한 태그 제거 (br, u, b, i, 조건 태그만 허용)
        text = re.sub(r'<\s*(?!/?(?:br|u|b|i|조건)(?:\s|>|/))[^>]+>', '', text, flags=re.IGNORECASE)
        # 아포스트로피 공백 제거
        text = re.sub(r"([A-Za-z])'\s+([A-Za-z])", r"\1'\2", text)

        return text or (original_val or "")

    is_instruction_empty = not (original.get("instruction") or "").strip()
    is_question_empty = not (original.get("question_text") or "").strip()

    result = {
        "instruction": "" if is_instruction_empty else clean(raw.get("instruction"), original.get("instruction")),
        # fallback을 원본으로 두지 않음 → 빈 값 반환 시 루프에서 배치 재시도
        "question_text": "" if is_question_empty else (clean(raw.get("question_text")) or ""),
        "answer": _normalize_answer(raw.get("answer")) or _normalize_answer(original.get("answer")),
    }

    original_choice_count = _count_choices(original)
    for i in range(1, 6):
        key = f"choice_{i}"
        if i <= original_choice_count:
            result[key] = clean(raw.get(key))
        else:
            result[key] = None

    return result


def _word_set_for_similarity(text: str) -> set[str]:
    """유사도 비교용: HTML 제거 후 단어 집합 (긴 지문·<br> 다량 문항에서 과대겹침 방지)"""
    if not text:
        return set()
    plain = re.sub(r"<[^>]+>", " ", text.lower())
    words = re.findall(r"\w+", plain, flags=re.UNICODE)
    return {w for w in words if len(w) > 1}


def _compute_jaccard(generated: dict, original: dict) -> float:
    """question_text 기준 Jaccard 유사도 (0.0 ~ 1.0). 비교 불가 시 0.0 반환."""
    orig_set = _word_set_for_similarity(original.get("question_text") or "")
    gen_set = _word_set_for_similarity(generated.get("question_text") or "")
    if not orig_set or not gen_set:
        return 0.0
    inter = len(orig_set & gen_set)
    union = len(orig_set | gen_set)
    return inter / union if union > 0 else 0.0


def _is_too_similar(generated: dict, original: dict) -> bool:
    return _compute_jaccard(generated, original) > 0.60


async def generate_twin_questions(
    question: dict,
    grade_level: str,
    grammar_focus: str,
    num_questions: int = 1,
    used_topics: list[str] = None,
    *,
    llm_provider: str = "anthropic",
    api_key: str | None = None,
    llm_model: str | None = None,
    anthropic_base_url: str | None = None,
    openai_base_url: str | None = None,
    openai_organization: str | None = None,
    openai_project: str | None = None,
) -> list[dict]:
    """
    쌍둥이 문항 생성 메인 함수

    Args:
        question: 원본 문항 dict
        grade_level: 학년 수준 (예: 고1, 고2)
        grammar_focus: 문법 포인트 (예: 현재완료, 관계사)
        num_questions: 생성할 쌍둥이 수
        used_topics: 이미 사용된 소재 목록
        llm_provider: anthropic | openai
        api_key: 비우면 환경 변수 사용
        llm_model: 비우면 ANTHROPIC_MODEL/OPENAI_MODEL 환경 변수 또는 기본 모델 ID
    """
    if used_topics is None:
        used_topics = []

    resolved_key = resolve_llm_api_key(llm_provider, api_key)
    if not resolved_key:
        raise ValueError(missing_api_key_user_message(llm_provider))

    model_id = resolve_llm_model(llm_provider, llm_model)

    max_retries = 3
    results = []
    best_candidate: dict | None = None  # 유사도 탈락해도 보관할 최선 후보
    best_jaccard: float = 1.0

    for attempt in range(max_retries):
        user_prompt = _build_user_prompt(
            question=question,
            grade_level=grade_level,
            grammar_focus=grammar_focus,
            used_topics=used_topics,
            num_to_generate=num_questions,
            batch_index=attempt,
        )
        try:
            raw_text = await _complete_chat(
                provider=llm_provider,
                api_key=resolved_key,
                model=model_id,
                system=SYSTEM_PROMPT,
                user_message=user_prompt,
                max_tokens=4096,
                temperature=1.0,
                anthropic_base_url=anthropic_base_url,
                openai_base_url=openai_base_url,
                openai_organization=openai_organization,
                openai_project=openai_project,
            )

            # JSON 파싱
            json_match = re.search(r'\[.*\]', raw_text, re.DOTALL)
            if not json_match:
                # 단일 객체인 경우
                json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
                if json_match:
                    parsed = [json.loads(json_match.group())]
                else:
                    continue
            else:
                parsed = json.loads(json_match.group())

            if not isinstance(parsed, list):
                parsed = [parsed]

            orig_q_text = (question.get("question_text") or "").strip()
            valid = []
            for item in parsed:
                processed = _postprocess(item, question)
                # LLM이 question_text를 비워 반환한 경우 → 원본 재사용 방지, 배치 재시도
                if orig_q_text and not (processed.get("question_text") or "").strip():
                    valid = []
                    break
                # 중복 선지 검사: 실제 값이 있는 선지 중 중복이 2개 이상이면 재시도
                choice_vals = [
                    (processed.get(f"choice_{i}") or "").strip()
                    for i in range(1, 6)
                    if (processed.get(f"choice_{i}") or "").strip()
                ]
                if len(choice_vals) != len(set(choice_vals)):
                    # 중복 있음 → 최선 후보로는 보관하되 valid에서 제외하고 재시도
                    if not best_candidate:
                        best_candidate = processed
                    valid = []
                    break
                jac = _compute_jaccard(processed, question)
                # 유사도와 무관하게 최선 후보 갱신 (최후 fallback용)
                if jac < best_jaccard:
                    best_jaccard = jac
                    best_candidate = processed
                if jac > 0.60:
                    valid = []
                    break
                valid.append(processed)

            results.extend(valid)

            if len(results) >= num_questions:
                break

        except (json.JSONDecodeError, Exception) as e:
            if attempt == max_retries - 1:
                raise e
            await asyncio.sleep(1)

    # 3회 모두 유사도 탈락 → 최선 후보라도 반환 (빈 결과 방지)
    if not results and best_candidate is not None:
        results.append(best_candidate)

    return results[:num_questions]


async def analyze_grammar_focus(
    questions: list[dict],
    *,
    llm_provider: str = "anthropic",
    api_key: str | None = None,
    llm_model: str | None = None,
    anthropic_base_url: str | None = None,
    openai_base_url: str | None = None,
    openai_organization: str | None = None,
    openai_project: str | None = None,
) -> str:
    """문항 목록에서 주요 문법 포인트를 자동 추출"""
    if not questions:
        return "일반 문법"

    resolved_key = resolve_llm_api_key(llm_provider, api_key)
    if not resolved_key:
        raise ValueError(missing_api_key_user_message(llm_provider))

    model_id = resolve_llm_model(llm_provider, llm_model)

    sample = questions[:5]
    sample_text = "\n".join([
        f"- 지시문: {q.get('instruction', '')} | 문제: {q.get('question_text', '')[:80]}"
        for q in sample
    ])

    user_msg = f"""다음 영어 문항들의 주요 문법 포인트를 한 줄로 요약해주세요 (예: 시제, 관계사, 분사, 가정법 등).

{sample_text}

형식: "문법 포인트1, 문법 포인트2, ..." 만 출력"""

    raw = await _complete_chat(
        provider=llm_provider,
        api_key=resolved_key,
        model=model_id,
        system="간결하게 문법 용어만 나열하는 한국어 도우미.",
        user_message=user_msg,
        max_tokens=200,
        temperature=0.3,
        anthropic_base_url=anthropic_base_url,
        openai_base_url=openai_base_url,
        openai_organization=openai_organization,
        openai_project=openai_project,
    )
    return raw.strip()
