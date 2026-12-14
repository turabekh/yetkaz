import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import { customerChatBase, orderChatApi, staffChatBase, type ChatClosedReason, type ChatKind, type ChatMessage, type OrderChatApi } from '../api/orderChat'
import { chatTextMax, chatVoiceMaxSeconds } from '../domain/orderChat'
import { browserRecorderEnv, createRecorder, RecorderError, type Recorder, type RecorderEnv, type RecorderErrorCode, type Recording } from '../voice/recorder'

export type ChatSide = 'customer' | 'staff'
export type ChatLoadState = 'idle' | 'loading' | 'ready' | 'error'
export type ChatRecordPhase = 'idle' | 'starting' | 'recording'

export interface OutgoingMessage {
  clientId: string
  kind: ChatKind
  text: string | null
  durationMs: number | null
  createdAt: string
  status: 'sending' | 'failed'
  errorCode: string | null
}

export const chatPollMs = 5000

interface Deps {
  clients: Record<ChatSide, OrderChatApi>
  env: RecorderEnv
  newKey: () => string
  now: () => number
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

function defaultKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
}

let deps: Deps = {
  clients: { customer: orderChatApi(undefined, customerChatBase), staff: orderChatApi(undefined, staffChatBase) },
  env: browserRecorderEnv(),
  newKey: defaultKey,
  now: () => Date.now(),
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
}
let recorder: Recorder | null = null
let pollTimer: unknown = null
let chain: Promise<void> = Promise.resolve()
const recordings = new Map<string, Recording>()

export function setOrderChatDeps(next: Partial<Deps>) {
  deps = { ...deps, ...next }
}

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

function initial() {
  return {
    side: 'customer' as ChatSide,
    orderId: null as string | null,
    state: 'idle' as ChatLoadState,
    errorCode: null as string | null,
    messages: [] as ChatMessage[],
    outbox: [] as OutgoingMessage[],
    canSend: false,
    closedReason: null as ChatClosedReason | null,
    storePhone: null as string | null,
    recordPhase: 'idle' as ChatRecordPhase,
    recordStartedAt: 0,
    voiceProblem: null as RecorderErrorCode | null,
    voicePreface: null as string | null,
    session: 0,
    loadSeq: 0,
    recordSeq: 0
  }
}

export const useOrderChatStore = defineStore('orderChat', {
  state: initial,
  getters: {
    isOpen: (state) => state.orderId !== null,
    pending: (state) => {
      const delivered = new Set(state.messages.map((message) => message.client_id).filter((id) => typeof id === 'string'))
      return state.outbox.filter((item) => !delivered.has(item.clientId))
    }
  },
  actions: {
    async open(orderId: string, side: ChatSide = 'customer') {
      this.close()
      this.orderId = orderId
      this.side = side
      this.state = 'loading'
      await this.refresh()
    },
    close() {
      if (pollTimer !== null) deps.clearTimer(pollTimer)
      pollTimer = null
      recorder?.cancel()
      recorder = null
      recordings.clear()
      const session = this.session + 1
      this.$patch(initial())
      this.session = session
    },
    async reload() {
      if (!this.orderId) return
      if (this.state !== 'ready') this.state = 'loading'
      await this.refresh()
    },
    async refresh() {
      const orderId = this.orderId
      if (!orderId) return
      if (pollTimer !== null) deps.clearTimer(pollTimer)
      pollTimer = null
      const session = this.session
      const seq = ++this.loadSeq
      try {
        const thread = await deps.clients[this.side].thread(orderId)
        if (session !== this.session || seq !== this.loadSeq) return
        this.messages = thread.messages
        this.canSend = thread.can_send
        this.closedReason = thread.closed_reason
        this.storePhone = thread.store_phone
        this.errorCode = null
        this.state = 'ready'
      } catch (error) {
        if (session !== this.session || seq !== this.loadSeq) return
        if (this.state !== 'ready') {
          this.state = 'error'
          this.errorCode = codeOf(error)
        }
      }
      this.schedulePoll()
    },
    schedulePoll() {
      if (pollTimer !== null) deps.clearTimer(pollTimer)
      const session = this.session
      pollTimer = deps.setTimer(() => {
        pollTimer = null
        if (session === this.session && this.orderId) void this.refresh()
      }, chatPollMs)
    },
    sendText(text: string): boolean {
      const trimmed = text.trim()
      if (!this.orderId || !this.canSend || trimmed.length === 0 || trimmed.length > chatTextMax) return false
      this.enqueue({ clientId: deps.newKey(), kind: 'text', text: trimmed, durationMs: null, createdAt: new Date(deps.now()).toISOString(), status: 'sending', errorCode: null })
      return true
    },
    enqueue(item: OutgoingMessage) {
      this.outbox.push(item)
      this.queue(item.clientId)
    },
    queue(clientId: string) {
      const session = this.session
      chain = chain.then(() => (session === this.session ? this.deliver(clientId) : undefined))
    },
    retry(clientId: string) {
      const item = this.outbox.find((entry) => entry.clientId === clientId)
      if (!item || item.status !== 'failed') return
      item.status = 'sending'
      item.errorCode = null
      this.queue(clientId)
    },
    discard(clientId: string) {
      const item = this.outbox.find((entry) => entry.clientId === clientId)
      if (!item || item.status !== 'failed') return
      this.outbox = this.outbox.filter((entry) => entry.clientId !== clientId)
      recordings.delete(clientId)
    },
    async deliver(clientId: string) {
      const orderId = this.orderId
      const item = this.outbox.find((entry) => entry.clientId === clientId)
      if (!orderId || !item) return
      const session = this.session
      const client = deps.clients[this.side]
      try {
        let message: ChatMessage
        if (item.kind === 'voice') {
          const recording = recordings.get(clientId)
          if (!recording) throw new Error('chat.audio_invalid')
          message = await client.sendVoice(orderId, { blob: recording.blob, mime: recording.mime, durationMs: recording.durationMs, clientId })
        } else {
          message = await client.sendText(orderId, item.text ?? '', clientId)
        }
        if (session !== this.session) return
        this.outbox = this.outbox.filter((entry) => entry.clientId !== clientId)
        recordings.delete(clientId)
        if (!this.messages.some((entry) => entry.id === message.id)) this.messages = [...this.messages, message]
      } catch (error) {
        if (session !== this.session) return
        const failed = this.outbox.find((entry) => entry.clientId === clientId)
        if (!failed) return
        const code = codeOf(error)
        failed.status = 'failed'
        failed.errorCode = code
        if (code === 'chat.closed' || code === 'chat.disabled') {
          this.canSend = false
          this.closedReason = code === 'chat.closed' ? 'closed' : 'disabled'
        }
      }
    },
    async startRecording() {
      if (!this.orderId || !this.canSend || this.recordPhase !== 'idle') return
      this.voiceProblem = null
      this.recordPhase = 'starting'
      const seq = ++this.recordSeq
      const current = createRecorder(deps.env, {
        maxSeconds: chatVoiceMaxSeconds,
        onLimit: (result) => {
          if (recorder === current) void this.finishWith(result)
        }
      })
      recorder = current
      try {
        await current.start()
      } catch (error) {
        if (seq !== this.recordSeq) return
        recorder = null
        this.recordPhase = 'idle'
        this.voiceProblem = error instanceof RecorderError ? error.code : 'failed'
        return
      }
      if (seq !== this.recordSeq || recorder !== current) return
      this.recordStartedAt = current.startedAt()
      this.recordPhase = 'recording'
    },
    async stopRecording() {
      const current = recorder
      if (!current) return
      if (this.recordPhase === 'starting') {
        current.cancel()
        recorder = null
        this.recordSeq += 1
        this.recordPhase = 'idle'
        this.voiceProblem = 'too_short'
        return
      }
      await this.finishWith(current.stop())
    },
    cancelRecording() {
      recorder?.cancel()
      recorder = null
      this.recordSeq += 1
      this.recordPhase = 'idle'
    },
    async finishWith(result: Promise<Recording>) {
      recorder = null
      const seq = ++this.recordSeq
      const session = this.session
      this.recordPhase = 'idle'
      let recording: Recording
      try {
        recording = await result
      } catch (error) {
        if (seq !== this.recordSeq || session !== this.session) return
        this.voiceProblem = error instanceof RecorderError ? error.code : 'failed'
        return
      }
      if (seq !== this.recordSeq || session !== this.session) return
      const preface = this.voicePreface
      if (preface && this.sendText(preface)) this.voicePreface = null
      const clientId = deps.newKey()
      recordings.set(clientId, recording)
      this.enqueue({ clientId, kind: 'voice', text: null, durationMs: recording.durationMs, createdAt: new Date(deps.now()).toISOString(), status: 'sending', errorCode: null })
    },
    setVoicePreface(text: string | null) {
      this.voicePreface = text
    },
    dismissVoiceProblem() {
      this.voiceProblem = null
    },
    async loadAudio(message: ChatMessage): Promise<Blob | null> {
      if (!message.audio_url) return null
      try {
        return await deps.clients[this.side].audio(message.audio_url)
      } catch {
        return null
      }
    }
  }
})
