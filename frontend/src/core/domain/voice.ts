import type { ProductCardData } from '../api/catalog'
import type { OperatorLine, SavedOperatorLine, VoiceCandidate, VoiceLineStatus, VoiceMatchLine, VoiceQueueItem, VoiceRequestDetail } from '../api/voice'
import { documentTarget, type PollTarget } from './operations'
import { milliToText, toMilli } from './quantity'

export const voicePollMs = 10000
export const voiceHiddenPollMs = 30000
export const voiceClockMs = 30000
export const voiceSearchDebounceMs = 250
export const voiceSaveDebounceMs = 400
export const voiceSaveTimeoutMs = 15000

export interface DraftLine {
  key: number
  phrase: string | null
  origin: VoiceLineStatus
  picked: boolean
  candidates: VoiceCandidate[]
  product: VoiceCandidate | null
  qty: string
}

export type LineState = 'sure' | 'choice' | 'unknown'

export function ageMinutes(createdAt: string, nowMs: number): number {
  return Math.max(0, Math.floor((nowMs - Date.parse(createdAt)) / 60000))
}

export function needsAttention(createdAt: string, nowMs: number, attentionMinutes: number): boolean {
  return nowMs - Date.parse(createdAt) > attentionMinutes * 60000
}

export function newRequestIds(previous: readonly string[] | null, items: readonly VoiceQueueItem[]): string[] {
  if (previous === null) return []
  return items.filter((item) => !previous.includes(item.id)).map((item) => item.id)
}

export function formatDuration(seconds: number | null): string {
  const total = Math.max(0, Math.round(seconds ?? 0))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

export function candidateFromProduct(product: ProductCardData): VoiceCandidate {
  return { product_id: product.id, name_uz: product.name_uz, name_ru: product.name_ru, unit: product.unit, step: product.step, price: product.price, is_weighed: product.is_weighed, availability: product.availability }
}

function draftFromMatch(line: VoiceMatchLine, key: number): DraftLine {
  const chosen = line.chosen === null ? null : (line.candidates.find((c) => c.product_id === line.chosen) ?? null)
  const product = line.status === 'sure' ? chosen : null
  return { key, phrase: line.item.phrase, origin: line.status, picked: false, candidates: line.candidates, product, qty: line.qty ?? product?.step ?? '1' }
}

function savedProduct(line: SavedOperatorLine): VoiceCandidate | null {
  if (line.name_uz === null || line.name_ru === null || line.unit === null || line.step === null || line.price === null) return null
  return { product_id: line.product_id, name_uz: line.name_uz, name_ru: line.name_ru, unit: line.unit, step: line.step, price: line.price, is_weighed: line.is_weighed ?? false, availability: line.availability }
}

export function draftFromDetail(detail: VoiceRequestDetail): DraftLine[] {
  const operator = detail.operator_lines
  if (operator === null) return detail.lines.map((line, index) => draftFromMatch(line, index + 1))
  return operator.map((line, index) => {
    const match = line.phrase === null ? undefined : detail.lines.find((item) => item.item.phrase === line.phrase)
    const product = savedProduct(line)
    const candidates = match?.candidates ?? []
    const shown = product !== null && candidates.length > 0 && candidates.every((c) => c.product_id !== product.product_id) ? [...candidates, product] : candidates
    return { key: index + 1, phrase: line.phrase, origin: match?.status ?? 'sure', picked: true, candidates: shown, product, qty: line.qty }
  })
}

export function sentKeys(lines: readonly DraftLine[]): number[] {
  return lines.filter(isResolved).map((line) => line.key)
}

export function lineErrorsByKey(keys: readonly number[], fields: Record<string, string> | null | undefined): Record<number, string> {
  const out: Record<number, string> = {}
  for (const [field, code] of Object.entries(fields ?? {})) {
    const found = /^lines\.(\d+)/.exec(field)
    const key = found ? keys[Number(found[1])] : undefined
    if (key !== undefined) out[key] = code
  }
  return out
}

export function startVoicePolling(tick: () => unknown, target: PollTarget = documentTarget()): () => void {
  let timer: ReturnType<typeof setInterval> | null = null
  let stopped = false
  const arm = () => {
    if (timer !== null) clearInterval(timer)
    timer = stopped ? null : setInterval(() => void tick(), target.hidden() ? voiceHiddenPollMs : voicePollMs)
  }
  const off = target.onVisibility(() => {
    if (stopped) return
    if (!target.hidden()) void tick()
    arm()
  })
  arm()
  return () => {
    stopped = true
    if (timer !== null) clearInterval(timer)
    timer = null
    off()
  }
}

export function lineState(line: DraftLine): LineState {
  if (line.product !== null) return 'sure'
  return line.origin === 'choice' && line.candidates.length > 0 ? 'choice' : 'unknown'
}

export function isResolved(line: DraftLine): boolean {
  return line.product !== null && toMilli(line.qty) > 0
}

export function lineTotal(line: DraftLine): number {
  return line.product === null ? 0 : Math.round((line.product.price * toMilli(line.qty)) / 1000)
}

export interface DraftSummary {
  ready: number
  unresolved: number
  total: number
}

export function draftSummary(lines: readonly DraftLine[]): DraftSummary {
  const ready = lines.filter(isResolved)
  return { ready: ready.length, unresolved: lines.length - ready.length, total: ready.reduce((sum, line) => sum + lineTotal(line), 0) }
}

export function canSend(lines: readonly DraftLine[]): boolean {
  return lines.length > 0 && lines.every(isResolved)
}

export function toOperatorLines(lines: readonly DraftLine[]): OperatorLine[] {
  return lines.filter(isResolved).map((line) => ({ phrase: line.phrase, product_id: line.product?.product_id ?? '', qty: milliToText(toMilli(line.qty)) }))
}

export function stepOf(line: DraftLine): number {
  return line.product === null ? 1 : Number(line.product.step)
}

export const replyMaxChars = 1000

export type RequestSource = 'voice' | 'text' | 'chat'

export function requestSource(request: { kind: string; reason: string | null }): RequestSource {
  if (request.kind !== 'text') return 'voice'
  return request.reason === 'chat_message' ? 'chat' : 'text'
}

export function replyValid(text: string): boolean {
  const trimmed = text.trim()
  return trimmed.length >= 1 && text.length <= replyMaxChars
}
