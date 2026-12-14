import { api, type ApiClient } from './client'

export type AppVoiceStatus = 'received' | 'transcribed' | 'proposed' | 'needs_operator' | 'confirmed' | 'discarded'
export type AppProposalLineStatus = 'sure' | 'choice' | 'unknown' | 'unavailable'

export interface AppProposalPhoto {
  thumb_url: string
}

export interface AppProposalChoice {
  product_id: string
  name: string
  price: number
  photo?: AppProposalPhoto | null
}

export interface AppProposalLine {
  line_id: string
  phrase: string
  status: AppProposalLineStatus
  product_id: string | null
  name: string | null
  qty: string | null
  qty_text: string | null
  unit: string | null
  line_total: number | null
  photo?: AppProposalPhoto | null
  choices: AppProposalChoice[]
}

export interface AppProposal {
  id: string
  status: string
  lines: AppProposalLine[]
  subtotal: number
  delivery_fee: number | null
  total: number | null
  address_needed: boolean
  can_add: boolean
  can_confirm?: boolean
  outside_zones?: boolean
  min_total?: number
  below_minimum?: boolean
  revision?: string
  unresolved: number
  unknown: number
  not_found?: string[]
}

export interface AppPlacedOrder {
  order_id: string
  order_number: number
  total: number
}

export interface AppVoiceRequest {
  id: string
  status: AppVoiceStatus
  reason?: string | null
  transcript: string | null
  created_at: string
  proposal: AppProposal | null
  operator_message?: AppOperatorMessage | null
}

export interface AppOperatorMessage {
  text: string
  at: string
}

export interface AppVoiceCreated {
  id: string
  status: AppVoiceStatus
}

export interface AppToCartResult {
  added: number
  skipped: number
}

export interface AppVoiceUpload {
  blob: Blob
  mime: string
  durationMs: number
  idempotencyKey: string
}

const extensions: Record<string, string> = { 'audio/webm': 'webm', 'audio/mp4': 'm4a', 'audio/ogg': 'ogg', 'audio/aac': 'aac', 'audio/mpeg': 'mp3' }

export function audioFilename(mime: string): string {
  return `voice.${extensions[mime] ?? 'webm'}`
}

export function appVoiceApi(client: ApiClient = api) {
  return {
    upload: (input: AppVoiceUpload) => {
      const form = new FormData()
      form.append('audio', new File([input.blob], audioFilename(input.mime), { type: input.mime }))
      form.append('duration_ms', String(Math.round(input.durationMs)))
      return client.request<AppVoiceCreated>('/voice/requests', { method: 'POST', body: form, headers: { 'Idempotency-Key': input.idempotencyKey } })
    },
    current: (locale: string) => client.request<AppVoiceRequest | null>(`/voice/requests/current?locale=${encodeURIComponent(locale)}`),
    show: (id: string, locale: string) => client.request<AppVoiceRequest>(`/voice/requests/${encodeURIComponent(id)}?locale=${encodeURIComponent(locale)}`),
    choose: (proposalId: string, lineId: string, productId: string, locale: string) =>
      client.request<AppProposal>(`/voice/proposals/${encodeURIComponent(proposalId)}/choose?locale=${encodeURIComponent(locale)}`, {
        method: 'POST',
        body: JSON.stringify({ line_id: lineId, product_id: productId }),
        headers: { 'Content-Type': 'application/json' }
      }),
    toCart: (proposalId: string) => client.request<AppToCartResult>(`/voice/proposals/${encodeURIComponent(proposalId)}/to-cart`, { method: 'POST' }),
    remove: (proposalId: string, lineId: string, locale: string) =>
      client.request<AppProposal>(`/voice/proposals/${encodeURIComponent(proposalId)}/remove?locale=${encodeURIComponent(locale)}`, {
        method: 'POST',
        body: JSON.stringify({ line_id: lineId }),
        headers: { 'Content-Type': 'application/json' }
      }),
    confirm: (proposalId: string, expectedTotal: number, revision: string | null) =>
      client.request<AppPlacedOrder>(`/voice/proposals/${encodeURIComponent(proposalId)}/confirm`, {
        method: 'POST',
        body: JSON.stringify({ expected_total: expectedTotal, revision }),
        headers: { 'Content-Type': 'application/json' }
      }),
    cancel: (proposalId: string) => client.request<void>(`/voice/proposals/${encodeURIComponent(proposalId)}/cancel`, { method: 'POST' }),
    askOperator: (proposalId: string) => client.request<void>(`/voice/proposals/${encodeURIComponent(proposalId)}/operator`, { method: 'POST' }),
    speech: async (proposalId: string, locale: string): Promise<Blob> =>
      (await client.download(`/voice/proposals/${encodeURIComponent(proposalId)}/speech?locale=${encodeURIComponent(locale)}`, 'audio/mpeg')).blob
  }
}

export type AppVoiceApi = ReturnType<typeof appVoiceApi>
