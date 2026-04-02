"""
Excel 파일 읽기/쓰기 서비스
"""
import io
import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side


def _safe_cell(val) -> object:
    """셀 값에서 openpyxl이 거부하는 제어 문자를 제거 (라이브러리와 동일 규칙)."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return val
    s = str(val)
    return ILLEGAL_CHARACTERS_RE.sub("", s)


# 쌍둥이 결과 다운로드용 (원본·쌍둥이 각 시트)
EXPORT_HEADER_COLS = [
    "번호", "지시문", "문제", "선지1", "선지2", "선지3", "선지4", "선지5", "정답",
]
COL_WIDTHS = {
    "번호": 6,
    "지시문": 38, "문제": 38,
    "선지1": 28, "선지2": 28, "선지3": 28, "선지4": 28, "선지5": 28,
    "정답": 8,
}
HEADER_FILL = PatternFill("solid", fgColor="4472C4")
HEADER_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=10)
BODY_FONT = Font(name="Arial", size=10)
THIN_BORDER = Border(
    left=Side(style="thin", color="BBBBBB"),
    right=Side(style="thin", color="BBBBBB"),
    top=Side(style="thin", color="BBBBBB"),
    bottom=Side(style="thin", color="BBBBBB"),
)


def _write_export_sheet(ws, questions: list[dict], title: str):
    """원본/쌍둥이 내보내기: 번호, 지시문, 문제, 선지1~5, 정답"""
    ws.title = title[:31]  # Excel 시트명 길이 제한
    ws.freeze_panes = "A2"

    for col_idx, col_name in enumerate(EXPORT_HEADER_COLS, 1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = COL_WIDTHS.get(col_name, 20)
    ws.row_dimensions[1].height = 22

    for row_idx, q in enumerate(questions, 2):
        num = row_idx - 1
        values = [
            num,
            q.get("instruction") or "",
            q.get("question_text") or "",
            q.get("choice_1") or "",
            q.get("choice_2") or "",
            q.get("choice_3") or "",
            q.get("choice_4") or "",
            q.get("choice_5") or "",
            q.get("answer") or "",
        ]
        for col_idx, val in enumerate(values, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=_safe_cell(val))
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(
                horizontal="center" if col_idx in (1, 9) else "left",
                vertical="top",
                wrap_text=True
            )
        ws.row_dimensions[row_idx].height = 80


def read_excel_questions(file_bytes: bytes) -> list[dict]:
    """Excel 파일에서 문항 읽기"""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active

    headers = []
    questions = []

    for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
        if row_idx == 0:
            headers = [str(cell).strip() if cell else "" for cell in row]
            continue

        if not any(row):
            continue

        row_dict = {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}

        # 컬럼 매핑 (다양한 헤더명 지원)
        def get(keys):
            for k in keys:
                v = row_dict.get(k)
                if v is not None:
                    return str(v).strip() if v else ""
            return ""

        q = {
            "instruction": get(["지시문", "instruction", "Instruction"]),
            "question_text": get(["문제", "문항", "question", "question_text", "Question"]),
            "choice_1": get(["선지1", "선지①", "choice_1", "보기1"]),
            "choice_2": get(["선지2", "선지②", "choice_2", "보기2"]),
            "choice_3": get(["선지3", "선지③", "choice_3", "보기3"]),
            "choice_4": get(["선지4", "선지④", "choice_4", "보기4"]),
            "choice_5": get(["선지5", "선지⑤", "choice_5", "보기5"]),
            "answer": get(["정답", "answer", "Answer"]),
        }

        # 빈 선지를 None으로
        for i in range(1, 6):
            if not q[f"choice_{i}"]:
                q[f"choice_{i}"] = None

        questions.append(q)

    return questions


def create_twin_excel(original_questions: list[dict], twin_questions: list[dict]) -> bytes:
    """원본 + 쌍둥이 문항을 2개 시트로 저장"""
    wb = openpyxl.Workbook()

    ws_orig = wb.active
    _write_export_sheet(ws_orig, original_questions, "원본 문항")

    # 시트 이름은 _write_export_sheet에서만 지정 (create_sheet 시점 중복 이름 회피)
    ws_twin = wb.create_sheet()
    _write_export_sheet(ws_twin, twin_questions, "쌍둥이 문항")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()
