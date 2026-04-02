import type { GeneratorResult, UploadResponse, SsePayload } from './types'

/** API 베이스 URL. 끝 슬래시 제거 — `//api` 로 인한 프록시/라우팅 오류 방지 */
const base = () => {
  const raw = (import.meta.env.VITE_API_BASE as string | undefined)?.trim() ?? ''
  if (!raw) return ''
  return raw.replace(/\/+$/, '')
}

export type ExamListItem = {
  id: number
  name: string
  description: string | null
  grade_level: string | null
  grammar_focus: string | null
  is_twin_exam: boolean
  original_exam_id: number | null
  question_count?: number
  created_at: string
}

export async function listExams(): Promise<ExamListItem[]> {
  const res = await fetch(`${base()}/api/exams/`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function uploadQuestions(
  file: File,
  examName: string,
  gradeLevel: string,
  grammarFocus: string
): Promise<UploadResponse> {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('exam_name', examName)
  fd.append('grade_level', gradeLevel)
  fd.append('grammar_focus', grammarFocus)

  const res = await fetch(`${base()}/api/upload/questions`, {
    method: 'POST',
    body: fd,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error((err as { detail?: string }).detail || res.statusText)
  }
  return res.json()
}

export type LlmProvider = 'anthropic' | 'openai'

/** Anthropic/OpenAI 엔드포인트·조직 (선택). 회사 프록시·team 키 등에 사용 */
export type LlmEndpointOptions = {
  anthropic_base_url: string
  openai_base_url: string
  openai_organization: string
  /** OpenAI Project ID (proj_...). 게이트웨이/조직 정책에 따라 필요 */
  openai_project: string
}

export async function verifyLlmConnection(
  body: {
    llm_provider: LlmProvider
    api_key: string
    llm_model: string
  } & LlmEndpointOptions
): Promise<{ ok: boolean; message: string }> {
  const res = await fetch(`${base()}/api/generator/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({
      llm_provider: body.llm_provider,
      api_key: body.api_key || null,
      llm_model: body.llm_model?.trim() || null,
      anthropic_base_url: body.anthropic_base_url?.trim() || null,
      openai_base_url: body.openai_base_url?.trim() || null,
      openai_organization: body.openai_organization?.trim() || null,
      openai_project: body.openai_project?.trim() || null,
    }),
  })
  const data = (await res.json().catch(() => ({}))) as {
    ok?: boolean
    message?: string
    detail?: unknown
  }
  if (!res.ok) {
    const d = data.detail
    const msg =
      typeof d === 'string'
        ? d
        : Array.isArray(d) && d[0]?.msg
          ? String(d[0].msg)
          : res.statusText
    throw new Error(msg)
  }
  return { ok: Boolean(data.ok), message: data.message ?? '' }
}

export type GenerateBody = {
  exam_id: number
  grade_level: string
  grammar_focus?: string | null
  num_questions_per_item: number
  llm_provider: LlmProvider
  /** 선택한 제공자용 키. 비우면 서버 환경 변수 사용 */
  api_key: string
  /** 해당 제공자용 모델 ID. 비우면 서버 ANTHROPIC_MODEL/OPENAI_MODEL 또는 기본값 */
  llm_model: string
} & LlmEndpointOptions

export function streamGenerate(
  body: GenerateBody,
  onPayload: (p: SsePayload) => void
): Promise<void> {
  return new Promise((resolve, reject) => {
    void (async () => {
      try {
        const res = await fetch(`${base()}/api/generator/generate`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
          body: JSON.stringify({
            exam_id: body.exam_id,
            grade_level: body.grade_level,
            grammar_focus: body.grammar_focus || null,
            num_questions_per_item: body.num_questions_per_item,
            llm_provider: body.llm_provider,
            api_key: body.api_key || null,
            llm_model: body.llm_model?.trim() || null,
            anthropic_base_url: body.anthropic_base_url?.trim() || null,
            openai_base_url: body.openai_base_url?.trim() || null,
            openai_organization: body.openai_organization?.trim() || null,
            openai_project: body.openai_project?.trim() || null,
          }),
        })
        if (!res.ok || !res.body) {
          const t = await res.text()
          reject(new Error(t || res.statusText))
          return
        }
        const reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        while (true) {
          const { done, value } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const chunks = buffer.split('\n\n')
          buffer = chunks.pop() ?? ''
          for (const chunk of chunks) {
            const line = chunk.trim()
            if (!line.startsWith('data:')) continue
            const json = line.replace(/^data:\s*/, '')
            try {
              const payload = JSON.parse(json) as SsePayload
              onPayload(payload)
              if (payload.event === 'error') {
                reject(new Error(payload.message || '생성 오류'))
                return
              }
            } catch {
              /* skip malformed */
            }
          }
        }
        resolve()
      } catch (e) {
        reject(e instanceof Error ? e : new Error(String(e)))
      }
    })()
  })
}

export async function getGeneratorResult(examId: number): Promise<GeneratorResult> {
  const res = await fetch(`${base()}/api/generator/result/${examId}`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function getExamQuestions(examId: number) {
  const res = await fetch(`${base()}/api/exams/${examId}/questions`)
  if (!res.ok) throw new Error(await res.text())
  return res.json() as Promise<
    {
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
      question_type: string
      is_twin?: boolean
      original_question_id?: number | null
    }[]
  >
}

/** 브라우저 저장용 URL — 로컬 개발 시에는 반드시 같은 출처(`/api/...`)로 두어 Vite 프록시를 탄다. */
export function downloadTwinExcelUrl(twinExamId: number): string {
  return `${base()}/api/upload/download/${twinExamId}`
}

function filenameFromContentDisposition(header: string | null): string | null {
  if (!header) return null
  const extStar = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;\r\n]+)/i.exec(header)
  if (extStar?.[1]) {
    try {
      return decodeURIComponent(extStar[1].trim())
    } catch {
      /* */
    }
  }
  const quoted = /filename\s*=\s*"((?:[^"\\]|\\.)*)"/i.exec(header)
  if (quoted?.[1]) {
    return quoted[1].replace(/\\"/g, '"')
  }
  return null
}

function parseFastApiErrorDetail(text: string): string {
  const t = text.trim()
  if (!t) return '서버 오류'
  try {
    const j = JSON.parse(t) as { detail?: unknown }
    const d = j.detail
    if (typeof d === 'string') return d
    if (Array.isArray(d) && d[0] && typeof d[0] === 'object' && d[0] !== null && 'msg' in d[0]) {
      return String((d[0] as { msg?: string }).msg ?? t.slice(0, 800))
    }
  } catch {
    /* */
  }
  return t.slice(0, 800)
}

/**
 * 엑셀 다운로드: 같은 출처 `base()`가 비어 있으면 `/api/...` → Vite가 8000으로 프록시(크로스 오리진 fetch 회피).
 * blob + a.download 로 파일명까지 지정해 저장.
 */
export async function downloadTwinExcelFile(twinExamId: number): Promise<void> {
  const url = downloadTwinExcelUrl(twinExamId)
  const res = await fetch(url, {
    method: 'GET',
    credentials: 'omit',
    cache: 'no-store',
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(parseFastApiErrorDetail(text) || `HTTP ${res.status}`)
  }
  const ct = (res.headers.get('Content-Type') ?? '').toLowerCase()
  if (ct.includes('application/json') || ct.includes('text/html')) {
    const text = await res.text()
    throw new Error(parseFastApiErrorDetail(text))
  }
  const blob = await res.blob()
  if (blob.size === 0) {
    throw new Error('빈 파일이 내려왔습니다. 백엔드가 실행 중인지 확인하세요.')
  }
  const name =
    filenameFromContentDisposition(res.headers.get('Content-Disposition')) ??
    `twin_${twinExamId}.xlsx`
  const blobUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = blobUrl
  a.download = name
  a.rel = 'noopener noreferrer'
  a.style.display = 'none'
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 30_000)
}
