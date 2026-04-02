export type QuestionRow = {
  id: number
  order_index: number
  instruction: string | null
  question_text: string | null
  choice_1: string | null
  choice_2: string | null
  choice_3: string | null
  choice_4: string | null
  choice_5: string | null
  answer: string | null
  question_type?: string
  is_twin?: boolean
  original_question_id?: number | null
}

export type ExamSummary = {
  id: number
  name: string
  grade_level: string | null
  grammar_focus: string | null
  is_twin_exam: boolean
  original_exam_id: number | null
}

export type GeneratorResult = {
  exam: ExamSummary
  questions: QuestionRow[]
  answer_distribution: Record<string, number>
  total: number
}

export type UploadResponse = {
  exam_id: number
  exam_name: string
  question_count: number
  message: string
}

export type SsePayload = {
  event: string
  message?: string
  total?: number
  completed?: number
  percent?: number
  result_exam_id?: number
  answer_distribution?: Record<string, number>
  needs_rebalance_warning?: boolean
  errors?: string[]
  grammar_focus?: string
}
