import { api, type ApiClient } from './client'
import { audioFilename } from './appVoice'

export type ChatSender = 'customer' | 'store'
export type ChatKind = 'text' | 'voice'
export type ChatClosedReason = 'disabled' | 'closed'

export interface ChatMessage {
  id: string
  sender: ChatSender
  kind: ChatKind
  text: string | null
  audio_url: string | null
  duration_ms: number | null
  created_at: string
  read: boolean
  mine: boolean
  client_id?: string | null
}

export interface ChatThread {
  messages: ChatMessage[]
  can_send: boolean
  closed_reason: ChatClosedReason | null
  store_phone: string | null
}

export interface ChatVoiceUpload {
  blob: Blob
  mime: string
  durationMs: number
  clientId: string
}

export const customerChatBase = '/orders'
export const staffChatBase = '/staff/orders'

export function chatAudioPath(audioUrl: string): string {
  return audioUrl.startsWith('/api/') ? audioUrl.slice(4) : audioUrl
}

export function orderChatApi(client: ApiClient = api, base: string = customerChatBase) {
  const path = (orderId: string) => `${base}/${encodeURIComponent(orderId)}/messages`
  return {
    thread: (orderId: string) => client.request<ChatThread>(path(orderId)),
    sendText: (orderId: string, text: string, clientId: string) =>
      client.request<ChatMessage>(path(orderId), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, client_id: clientId }) }),
    sendVoice: (orderId: string, input: ChatVoiceUpload) => {
      const form = new FormData()
      form.append('audio', new File([input.blob], audioFilename(input.mime), { type: input.mime }))
      form.append('duration_ms', String(Math.round(input.durationMs)))
      form.append('client_id', input.clientId)
      return client.request<ChatMessage>(`${path(orderId)}/voice`, { method: 'POST', body: form })
    },
    audio: async (audioUrl: string): Promise<Blob> => (await client.download(chatAudioPath(audioUrl), 'audio/*')).blob
  }
}

export type OrderChatApi = ReturnType<typeof orderChatApi>

export interface ChatUnreadOrder {
  order_id: string
  order_number: number
  customer_name: string | null
  unread: number
  last_text: string | null
  last_at: string
}

export interface ChatUnreadSummary {
  total: number
  orders: ChatUnreadOrder[]
}

export function staffChatUnreadApi(client: ApiClient = api) {
  return { unread: () => client.request<ChatUnreadSummary>('/staff/chat/unread') }
}

export type StaffChatUnreadApi = ReturnType<typeof staffChatUnreadApi>
