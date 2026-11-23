import { api, type ApiClient } from './client'
import type { Availability, ProductCardData } from './catalog'
import type { ProductUnit } from './products'

export type VoiceKind = 'voice' | 'text'
export type VoiceLineStatus = 'sure' | 'choice' | 'unknown'
export type DismissReason = 'spam' | 'duplicate' | 'unclear' | 'called_customer'

export interface VoiceCustomer {
  first_name: string | null
  phone: string | null
}

export type VoiceChannel = 'telegram' | 'app'

export interface VoiceQueueItem {
  id: string
  customer: VoiceCustomer
  new_customer: boolean
  kind: VoiceKind
  channel?: VoiceChannel
  duration_seconds: number | null
  reason: string | null
  unknown_count: number
  line_count: number
  created_at: string
  claimed_by: string | null
}

export interface VoiceConsoleConfig {
  sound: boolean
  attention_minutes: number
  claim_minutes: number
}

export interface VoiceQueue {
  items: VoiceQueueItem[]
  count: number
  version: string
  server_now: string
  config: VoiceConsoleConfig
}

export interface VoiceCandidate {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  price: number
  is_weighed?: boolean
  availability?: Availability
}

export interface VoiceMatchLine {
  item: { phrase: string }
  status: VoiceLineStatus
  chosen: string | null
  qty: string | null
  candidates: VoiceCandidate[]
}

export interface OperatorLine {
  phrase: string | null
  product_id: string
  qty: string
}

export interface SavedOperatorLine extends OperatorLine {
  name_uz: string | null
  name_ru: string | null
  unit: ProductUnit | null
  step: string | null
  is_weighed: boolean | null
  price: number | null
  availability: Availability
}

export interface VoiceRequestDetail {
  id: string
  status: string
  kind: VoiceKind
  channel?: VoiceChannel
  duration_seconds: number | null
  created_at: string
  transcript: string | null
  language: string | null
  transcript_confidence: string | null
  reason: string | null
  lines: VoiceMatchLine[]
  operator_lines: SavedOperatorLine[] | null
  audio_url: string | null
  audio_deleted_at: string | null
  customer: VoiceCustomer
  new_customer: boolean
  claimed_by: string | null
  claimed_by_me: boolean
  claimed_at: string | null
  server_now: string
}

export interface VoiceSendResult {
  proposal_id: string | null
  already_sent: boolean
  status: 'proposed' | 'already_sent'
}

export function voiceApi(client: ApiClient = api) {
  const base = '/staff/voice'
  const path = (id: string) => `${base}/requests/${encodeURIComponent(id)}`
  const json = (method: string, body: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  return {
    queue: () => client.request<VoiceQueue>(`${base}/queue`),
    version: () => client.request<{ version: string; count: number }>(`${base}/queue/version`),
    detail: (id: string) => client.request<VoiceRequestDetail>(path(id)),
    claim: (id: string, takeover = false) => client.request<VoiceRequestDetail>(`${path(id)}/claim`, json('POST', { takeover })),
    saveLines: (id: string, lines: OperatorLine[], signal?: AbortSignal) => client.request<VoiceRequestDetail>(`${path(id)}/lines`, { ...json('PUT', { lines }), ...(signal ? { signal } : {}) }),
    send: (id: string, lines: OperatorLine[]) => client.request<VoiceSendResult>(`${path(id)}/send`, json('POST', { lines })),
    release: (id: string) => client.request<VoiceRequestDetail>(`${path(id)}/release`, { method: 'POST' }),
    dismiss: (id: string, reason: DismissReason) => client.request<VoiceRequestDetail>(`${path(id)}/dismiss`, json('POST', { reason })),
    reply: (id: string, text: string) => client.request<VoiceRequestDetail>(`${path(id)}/reply`, json('POST', { text })),
    search: (q: string, limit = 10) => client.request<{ items: ProductCardData[]; query: string }>(`${base}/products?${new URLSearchParams({ q, limit: String(limit) }).toString()}`)
  }
}

export type VoiceApi = ReturnType<typeof voiceApi>
