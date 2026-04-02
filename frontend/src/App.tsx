import { useCallback, useEffect, useMemo, useState } from 'react'
import './App.css'
import {
  type LlmProvider,
  downloadTwinExcelFile,
  getExamQuestions,
  getGeneratorResult,
  listExams,
  streamGenerate,
  uploadQuestions,
  verifyLlmConnection,
} from './api'
import type { QuestionRow, SsePayload } from './types'

const GRADE_OPTIONS = [
  { value: '중1', label: '중1' },
  { value: '중2', label: '중2' },
  { value: '중3', label: '중3' },
  { value: '고1', label: '고1' },
  { value: '고2', label: '고2' },
  { value: '고3', label: '고3' },
] as const

const LS_LLM_PROVIDER = 'twin_llm_provider'
const LS_KEY_ANTHROPIC = 'twin_key_anthropic'
const LS_KEY_OPENAI = 'twin_key_openai'
const LS_MODEL_ANTHROPIC = 'twin_model_anthropic'
const LS_MODEL_OPENAI = 'twin_model_openai'
const LS_ANTHROPIC_BASE = 'twin_anthropic_base_url'
const LS_OPENAI_BASE = 'twin_openai_base_url'
const LS_OPENAI_ORG = 'twin_openai_organization'
const LS_OPENAI_PROJECT = 'twin_openai_project'

type PairRow = { index: number; original: QuestionRow; twins: QuestionRow[] }

function buildPairs(
  originals: QuestionRow[],
  twins: QuestionRow[],
  numPerItem: number
): PairRow[] {
  const sortedO = [...originals].sort((a, b) => a.order_index - b.order_index)
  const sortedT = [...twins].sort((a, b) => a.order_index - b.order_index)
  const byOrig = new Map<number, QuestionRow[]>()
  for (const t of sortedT) {
    const oid = t.original_question_id
    if (oid != null) {
      const list = byOrig.get(oid) ?? []
      list.push(t)
      byOrig.set(oid, list)
    }
  }
  return sortedO.map((original, i) => {
    let ts = byOrig.get(original.id)
    if (!ts?.length) {
      ts = sortedT.filter(
        (t) =>
          t.order_index >= i * numPerItem &&
          t.order_index < (i + 1) * numPerItem
      )
    } else {
      ts = [...ts].sort((a, b) => a.order_index - b.order_index)
    }
    return { index: i + 1, original, twins: ts }
  })
}

function QuestionColumn({
  title,
  q,
  badge,
}: {
  title: string
  q: QuestionRow
  badge?: string
}) {
  const choices = [1, 2, 3, 4, 5].map((n) => ({
    n,
    text: q[`choice_${n}` as keyof QuestionRow] as string | null,
  }))
  return (
    <div className="qcol">
      <div className="qcol__head">
        <h3>{title}</h3>
        {badge ? <span className="badge">{badge}</span> : null}
      </div>
      <div className="qblock">
        <p className="label">지시문</p>
        <p className="body">{q.instruction || '—'}</p>
        <p className="label">문제</p>
        <p className="body">{q.question_text || '—'}</p>
        <ul className="choices">
          {choices.map(
            ({ n, text }) =>
              text && (
                <li key={n}>
                  <span className="choice-num">{n}</span>
                  <span>{text}</span>
                </li>
              )
          )}
        </ul>
        <p className="answer">
          정답: <strong>{q.answer ?? '—'}</strong>
        </p>
      </div>
    </div>
  )
}

export default function App() {
  const [examName, setExamName] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [uploadGrade, setUploadGrade] = useState('고2')
  const [uploadGrammar, setUploadGrammar] = useState('')

  const [sourceExamId, setSourceExamId] = useState<number | null>(null)
  const [uploadedCount, setUploadedCount] = useState(0)

  const [genGrade, setGenGrade] = useState('고2')
  const [genGrammar, setGenGrammar] = useState('')
  const [numPerItem, setNumPerItem] = useState(1)

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [statusMsg, setStatusMsg] = useState('')
  const [progressPct, setProgressPct] = useState(0)

  const [twinExamId, setTwinExamId] = useState<number | null>(null)
  const [pairs, setPairs] = useState<PairRow[]>([])
  const [doneMeta, setDoneMeta] = useState<SsePayload | null>(null)

  const [originalExams, setOriginalExams] = useState<
    Awaited<ReturnType<typeof listExams>>
  >([])
  const [listLoading, setListLoading] = useState(false)

  const [llmProvider, setLlmProvider] = useState<LlmProvider>('anthropic')
  const [keyAnthropic, setKeyAnthropic] = useState('')
  const [keyOpenai, setKeyOpenai] = useState('')
  const [modelAnthropic, setModelAnthropic] = useState('')
  const [modelOpenai, setModelOpenai] = useState('')
  const [anthropicBaseUrl, setAnthropicBaseUrl] = useState('')
  const [openaiBaseUrl, setOpenaiBaseUrl] = useState('')
  const [openaiOrganization, setOpenaiOrganization] = useState('')
  const [openaiProject, setOpenaiProject] = useState('')

  const [verifyBusy, setVerifyBusy] = useState(false)
  const [verifyHint, setVerifyHint] = useState<{
    ok: boolean
    text: string
  } | null>(null)

  const loadExamList = useCallback(async () => {
    setListLoading(true)
    try {
      const all = await listExams()
      setOriginalExams(all.filter((e) => !e.is_twin_exam))
    } catch (e) {
      setError(e instanceof Error ? e.message : '시험지 목록을 불러오지 못했습니다.')
    } finally {
      setListLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadExamList()
  }, [loadExamList])

  useEffect(() => {
    try {
      const p = localStorage.getItem(LS_LLM_PROVIDER)
      if (p === 'anthropic' || p === 'openai') setLlmProvider(p)
      setKeyAnthropic(localStorage.getItem(LS_KEY_ANTHROPIC) ?? '')
      setKeyOpenai(localStorage.getItem(LS_KEY_OPENAI) ?? '')
      setModelAnthropic(localStorage.getItem(LS_MODEL_ANTHROPIC) ?? '')
      setModelOpenai(localStorage.getItem(LS_MODEL_OPENAI) ?? '')
      setAnthropicBaseUrl(localStorage.getItem(LS_ANTHROPIC_BASE) ?? '')
      setOpenaiBaseUrl(localStorage.getItem(LS_OPENAI_BASE) ?? '')
      setOpenaiOrganization(localStorage.getItem(LS_OPENAI_ORG) ?? '')
      setOpenaiProject(localStorage.getItem(LS_OPENAI_PROJECT) ?? '')
    } catch {
      /* private mode 등 */
    }
  }, [])

  useEffect(() => {
    try {
      localStorage.setItem(LS_LLM_PROVIDER, llmProvider)
    } catch {
      /* */
    }
  }, [llmProvider])

  useEffect(() => {
    try {
      localStorage.setItem(LS_KEY_ANTHROPIC, keyAnthropic)
    } catch {
      /* */
    }
  }, [keyAnthropic])

  useEffect(() => {
    try {
      localStorage.setItem(LS_KEY_OPENAI, keyOpenai)
    } catch {
      /* */
    }
  }, [keyOpenai])

  useEffect(() => {
    try {
      localStorage.setItem(LS_MODEL_ANTHROPIC, modelAnthropic)
    } catch {
      /* */
    }
  }, [modelAnthropic])

  useEffect(() => {
    try {
      localStorage.setItem(LS_MODEL_OPENAI, modelOpenai)
    } catch {
      /* */
    }
  }, [modelOpenai])

  useEffect(() => {
    try {
      localStorage.setItem(LS_ANTHROPIC_BASE, anthropicBaseUrl)
    } catch {
      /* */
    }
  }, [anthropicBaseUrl])

  useEffect(() => {
    try {
      localStorage.setItem(LS_OPENAI_BASE, openaiBaseUrl)
    } catch {
      /* */
    }
  }, [openaiBaseUrl])

  useEffect(() => {
    try {
      localStorage.setItem(LS_OPENAI_ORG, openaiOrganization)
    } catch {
      /* */
    }
  }, [openaiOrganization])

  useEffect(() => {
    try {
      localStorage.setItem(LS_OPENAI_PROJECT, openaiProject)
    } catch {
      /* */
    }
  }, [openaiProject])

  const canUpload = file && examName.trim().length > 0 && !busy
  const canGenerate = sourceExamId != null && !busy

  const gradeButtons = useMemo(
    () =>
      GRADE_OPTIONS.map((o) => (
        <button
          key={o.value}
          type="button"
          className={`pill ${genGrade === o.value ? 'pill--on' : ''}`}
          onClick={() => setGenGrade(o.value)}
        >
          {o.label}
        </button>
      )),
    [genGrade]
  )

  const onUpload = useCallback(async () => {
    if (!file || !examName.trim()) return
    setError(null)
    setBusy(true)
    setStatusMsg('')
    try {
      const r = await uploadQuestions(
        file,
        examName.trim(),
        uploadGrade,
        uploadGrammar.trim()
      )
      setSourceExamId(r.exam_id)
      setUploadedCount(r.question_count)
      setGenGrade(uploadGrade)
      setStatusMsg(r.message)
      setPairs([])
      setTwinExamId(null)
      setDoneMeta(null)
      await loadExamList()
    } catch (e) {
      setError(e instanceof Error ? e.message : '업로드 실패')
    } finally {
      setBusy(false)
    }
  }, [file, examName, uploadGrade, uploadGrammar, loadExamList])

  const loadCompare = useCallback(
    async (resultExamId: number, originalId: number, perItem: number) => {
      const [origQs, twinRes] = await Promise.all([
        getExamQuestions(originalId),
        getGeneratorResult(resultExamId),
      ])
      setPairs(buildPairs(origQs, twinRes.questions, perItem))
    },
    []
  )

  const runGenerate = useCallback(async () => {
    if (sourceExamId == null) return
    setError(null)
    setBusy(true)
    setProgressPct(0)
    setStatusMsg('생성 준비 중…')
    setDoneMeta(null)
    setPairs([])
    let resultId: number | undefined
    try {
      await streamGenerate(
        {
          exam_id: sourceExamId,
          grade_level: genGrade,
          grammar_focus: genGrammar.trim() || null,
          num_questions_per_item: numPerItem,
          llm_provider: llmProvider,
          api_key:
            llmProvider === 'anthropic' ? keyAnthropic : keyOpenai,
          llm_model:
            llmProvider === 'anthropic' ? modelAnthropic : modelOpenai,
          anthropic_base_url: anthropicBaseUrl,
          openai_base_url: openaiBaseUrl,
          openai_organization: openaiOrganization,
          openai_project: openaiProject,
        },
        (p) => {
          if (p.message) setStatusMsg(p.message)
          if (typeof p.percent === 'number') setProgressPct(p.percent)
          if (p.event === 'done') {
            setDoneMeta(p)
            resultId = p.result_exam_id
            setProgressPct(100)
          }
        }
      )
      if (resultId != null) {
        setTwinExamId(resultId)
        await loadCompare(resultId, sourceExamId, numPerItem)
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : '생성 실패')
    } finally {
      setBusy(false)
    }
  }, [
    sourceExamId,
    genGrade,
    genGrammar,
    numPerItem,
    loadCompare,
    llmProvider,
    keyAnthropic,
    keyOpenai,
    modelAnthropic,
    modelOpenai,
    anthropicBaseUrl,
    openaiBaseUrl,
    openaiOrganization,
    openaiProject,
  ])

  const llmPills = useMemo(
    () => (
      <div className="pill-row">
        <button
          type="button"
          className={`pill ${llmProvider === 'anthropic' ? 'pill--on' : ''}`}
          onClick={() => setLlmProvider('anthropic')}
        >
          Anthropic (Claude)
        </button>
        <button
          type="button"
          className={`pill ${llmProvider === 'openai' ? 'pill--on' : ''}`}
          onClick={() => setLlmProvider('openai')}
        >
          OpenAI
        </button>
      </div>
    ),
    [llmProvider]
  )

  return (
    <div className="app">
      <header className="header">
        <div>
          <h1>쌍둥이 문항 생성기</h1>
          <p className="sub">
            엑셀 업로드 → 생성 → 원본과 쌍둥이를 나란히 확인 → 엑셀(2시트) 다운로드
          </p>
        </div>
      </header>

      {error ? (
        <div className="alert alert--err" role="alert">
          {error}
        </div>
      ) : null}

      <section className="card">
        <h2>LLM / API 키</h2>
        <div className="field">
          <span className="field-label">제공자</span>
          {llmPills}
        </div>
        <div className="grid2">
          <label className="field">
            Anthropic API Key
            <input
              type="password"
              autoComplete="off"
              value={keyAnthropic}
              onChange={(e) => setKeyAnthropic(e.target.value)}
              placeholder="sk-ant-..."
            />
          </label>
          <label className="field">
            OpenAI API Key
            <input
              type="password"
              autoComplete="off"
              value={keyOpenai}
              onChange={(e) => setKeyOpenai(e.target.value)}
              placeholder="sk-... 또는 team-sk-..."
            />
          </label>
          <label className="field">
            Anthropic 모델 ID
            <input
              type="text"
              autoComplete="off"
              spellCheck={false}
              value={modelAnthropic}
              onChange={(e) => setModelAnthropic(e.target.value)}
              placeholder="예: claude-sonnet-4-5"
            />
          </label>
          <label className="field">
            OpenAI 모델 ID
            <input
              type="text"
              autoComplete="off"
              spellCheck={false}
              value={modelOpenai}
              onChange={(e) => setModelOpenai(e.target.value)}
              placeholder="예: gpt-4o, gpt-4o-mini, o1"
            />
          </label>
          <label className="field">
            Anthropic Base URL (선택)
            <input
              type="url"
              autoComplete="off"
              spellCheck={false}
              value={anthropicBaseUrl}
              onChange={(e) => setAnthropicBaseUrl(e.target.value)}
              placeholder="비우면 기본 https://api.anthropic.com"
            />
          </label>
          <label className="field">
            OpenAI Base URL (선택)
            <input
              type="url"
              autoComplete="off"
              spellCheck={false}
              value={openaiBaseUrl}
              onChange={(e) => setOpenaiBaseUrl(e.target.value)}
              placeholder="비우면 기본 https://api.openai.com/v1"
            />
          </label>
          <label className="field">
            OpenAI Organization ID (선택)
            <input
              type="text"
              autoComplete="off"
              spellCheck={false}
              value={openaiOrganization}
              onChange={(e) => setOpenaiOrganization(e.target.value)}
              placeholder="org-... (팀/조직 키일 때 필요할 수 있음)"
            />
          </label>
          <label className="field">
            OpenAI Project ID (선택)
            <input
              type="text"
              autoComplete="off"
              spellCheck={false}
              value={openaiProject}
              onChange={(e) => setOpenaiProject(e.target.value)}
              placeholder="proj_... (프로젝트 범위 키·게이트웨이에 따라 필요)"
            />
          </label>
        </div>
        <div className="row verify-row">
          <button
            type="button"
            className="btn secondary"
            disabled={verifyBusy}
            onClick={() => {
              setVerifyHint(null)
              setVerifyBusy(true)
              void verifyLlmConnection({
                llm_provider: llmProvider,
                api_key:
                  llmProvider === 'anthropic' ? keyAnthropic : keyOpenai,
                llm_model:
                  llmProvider === 'anthropic' ? modelAnthropic : modelOpenai,
                anthropic_base_url: anthropicBaseUrl,
                openai_base_url: openaiBaseUrl,
                openai_organization: openaiOrganization,
                openai_project: openaiProject,
              })
                .then((r) =>
                  setVerifyHint({ ok: true, text: r.message })
                )
                .catch((e: unknown) =>
                  setVerifyHint({
                    ok: false,
                    text: e instanceof Error ? e.message : String(e),
                  })
                )
                .finally(() => setVerifyBusy(false))
            }}
          >
            {verifyBusy ? '연결 확인 중…' : 'API 연결 확인'}
          </button>
          <span className="hint verify-hint-inline">
            현재 선택한 제공자·키·모델로 최소 호출 1회를 시도합니다.
          </span>
        </div>
        {verifyHint ? (
          <div
            className={`alert ${verifyHint.ok ? 'alert--ok' : 'alert--err'}`}
            role="status"
          >
            {verifyHint.text}
          </div>
        ) : null}
      </section>

      <section className="card">
        <h2>1. 원본 시험지</h2>
        <div className="field">
          <span className="field-label">저장된 원본 시험지에서 선택</span>
          <div className="row row--stretch">
            <select
              className="select-wide"
              value={sourceExamId ?? ''}
              onChange={(e) => {
                const v = e.target.value
                if (!v) {
                  setSourceExamId(null)
                  setUploadedCount(0)
                  return
                }
                const id = Number(v)
                const ex = originalExams.find((x) => x.id === id)
                setSourceExamId(id)
                setUploadedCount(ex?.question_count ?? 0)
                setPairs([])
                setTwinExamId(null)
                setDoneMeta(null)
              }}
            >
              <option value="">목록에서 선택…</option>
              {originalExams.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.name} (문항 {ex.question_count ?? 0}개 · ID {ex.id})
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn secondary"
              disabled={listLoading || busy}
              onClick={() => void loadExamList()}
            >
              {listLoading ? '불러오는 중…' : '목록 새로고침'}
            </button>
          </div>
        </div>
        <p className="hint hint--sep">또는 아래에서 엑셀을 새로 업로드하세요.</p>
        <h3 className="h3-card">엑셀 업로드</h3>
        <p className="hint">
          시트 1행: 지시문, 문제, 선지1~5, 정답 형식을 권장합니다.
        </p>
        <div className="grid2">
          <label className="field">
            시험지 이름
            <input
              value={examName}
              onChange={(e) => setExamName(e.target.value)}
              placeholder="예: 3월 모의고사 문법"
            />
          </label>
          <label className="field">
            파일 (.xlsx)
            <input
              type="file"
              accept=".xlsx,.xls"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <label className="field">
            업로드 시 학년 참고 (선택)
            <select
              value={uploadGrade}
              onChange={(e) => setUploadGrade(e.target.value)}
            >
              {GRADE_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            문법 포인트 (선택)
            <input
              value={uploadGrammar}
              onChange={(e) => setUploadGrammar(e.target.value)}
              placeholder="비우면 생성 시 자동 분석"
            />
          </label>
        </div>
        <div className="row">
          <button
            type="button"
            className="btn primary"
            disabled={!canUpload}
            onClick={() => void onUpload()}
          >
            업로드
          </button>
          {sourceExamId != null ? (
            <span className="ok">
              시험지 ID {sourceExamId} · 문항 {uploadedCount}개
            </span>
          ) : null}
        </div>
      </section>

      <section className="card">
        <h2>2. 난이도 및 생성</h2>
        <p className="hint">
          선택한 학년이 쌍둥이 문항의 출제 난이도로 쓰입니다 (원본 파일 난이도와 무관). 문법 포인트만 원본과
          맞춥니다.
        </p>
        <div className="field">
          <span className="field-label">난이도(학년)</span>
          <div className="pill-row">{gradeButtons}</div>
        </div>
        <div className="grid2">
          <label className="field">
            문법 포인트 (비우면 자동)
            <input
              value={genGrammar}
              onChange={(e) => setGenGrammar(e.target.value)}
              placeholder="예: 관계사, 도치"
            />
          </label>
          <label className="field">
            문항당 쌍둥이 수
            <input
              type="number"
              min={1}
              max={5}
              value={numPerItem}
              onChange={(e) =>
                setNumPerItem(Math.max(1, Math.min(5, Number(e.target.value) || 1)))
              }
            />
          </label>
        </div>
        {busy && (
          <div className="progress">
            <div
              className="progress__bar"
              style={{ width: `${Math.min(100, progressPct)}%` }}
            />
          </div>
        )}
        <p className="status">{statusMsg}</p>
        <div className="row">
          <button
            type="button"
            className="btn primary"
            disabled={!canGenerate}
            onClick={() => void runGenerate()}
          >
            생성
          </button>
        </div>
        {doneMeta?.needs_rebalance_warning ? (
          <p className="alert alert--warn">
            정답 번호가 한쪽으로 치우쳤을 수 있습니다. 분포를 확인해 보세요.
          </p>
        ) : null}
        {doneMeta?.errors?.length ? (
          <ul className="warn-list">
            {doneMeta.errors.map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        ) : null}
      </section>

      {pairs.length > 0 && twinExamId != null ? (
        <section className="card">
          <div className="compare-toolbar">
            <h2>3. 비교 보기</h2>
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                setError(null)
                downloadTwinExcelFile(twinExamId).catch((e) =>
                  setError(e instanceof Error ? e.message : '다운로드 실패')
                )
              }}
            >
              엑셀 다운로드 (원본·쌍둥이 2시트)
            </button>
          </div>
          <p className="hint">
            다운로드 파일 열 구성: 번호, 지시문, 문제, 선지1~5, 정답 (시트 &apos;원본
            문항&apos; / &apos;쌍둥이 문항&apos;).
          </p>
          <div className="compare-list">
            {pairs.map((row) => (
              <article key={row.index} className="compare-row">
                <div className="compare-row__title">문항 {row.index}</div>
                <div className="compare-panes">
                  <QuestionColumn title="원본" q={row.original} badge="원본" />
                  <div className="compare-divider" />
                  <div className="twin-stack">
                    {row.twins.length ? (
                      row.twins.map((tq, ti) => (
                        <QuestionColumn
                          key={tq.id}
                          title={`쌍둥이${row.twins.length > 1 ? ` ${ti + 1}` : ''}`}
                          q={tq}
                          badge="쌍둥이"
                        />
                      ))
                    ) : (
                      <div className="qcol qcol--empty">쌍둥이 문항 없음</div>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      <footer className="footer">
        API: <code>/docs</code> · 프론트 프록시: <code>/api</code> →{' '}
        <code>127.0.0.1:8000</code>
      </footer>
    </div>
  )
}
