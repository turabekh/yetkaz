import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import { appVoiceApi, type AppPlacedOrder, type AppProposal, type AppVoiceApi, type AppVoiceRequest } from '../api/appVoice'
import { browserRecorderEnv, createRecorder, RecorderError, type Recorder, type RecorderEnv, type Recording } from '../voice/recorder'
import { useFlagsStore } from './flags'

function voiceOrdersOn(): boolean {
  return useFlagsStore().on('voice.orders')
}

export type VoicePhase = 'idle' | 'starting' | 'recording' | 'sending' | 'processing' | 'needs_operator' | 'proposal' | 'placed' | 'closed' | 'error'
export type VoiceAction = 'confirm' | 'cancel' | 'operator' | 'remove'

function actionCode(error: unknown): string {
  if (!(error instanceof ApiError)) return 'unknown'
  const reason = error.code === 'proposal.refused' ? error.fields?.reason : undefined
  return typeof reason === 'string' && reason ? reason : error.code
}
export type VoiceProblem =
  | 'not_allowed'
  | 'no_microphone'
  | 'insecure'
  | 'unsupported'
  | 'too_short'
  | 'not_heard'
  | 'failed'
  | 'upload_failed'
  | 'too_many'
  | 'too_long'
  | 'bad_format'
  | 'disabled'
  | 'poll_failed'

export const minVoiceOrderMs = 1000
export const pollProcessingMs = 2000
export const pollOperatorMs = 5000
export const pollMaxBackoffMs = 30000

interface Deps {
  client: AppVoiceApi
  env: RecorderEnv
  newKey: () => string
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

function defaultKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
}

let deps: Deps = {
  client: appVoiceApi(),
  env: browserRecorderEnv(),
  newKey: defaultKey,
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
}
let recorder: Recorder | null = null
let pollTimer: unknown = null

export function setVoiceOrderDeps(next: Partial<Deps>) {
  deps = { ...deps, ...next }
}

function uploadProblem(error: unknown): VoiceProblem {
  if (!(error instanceof ApiError)) return 'upload_failed'
  if (error.status === 429 || error.code === 'voice.too_many') return 'too_many'
  if (error.code === 'voice.too_short') return 'too_short'
  if (error.code === 'voice.too_long' || error.code === 'voice.too_large') return 'too_long'
  if (error.code === 'voice.bad_format' || error.code === 'voice.audio_invalid') return 'bad_format'
  if (error.code === 'voice.idempotency_invalid') return 'failed'
  if (error.code === 'voice.app_disabled') return 'disabled'
  return 'upload_failed'
}

function initial() {
  return {
    owner: null as string | null,
    phase: 'idle' as VoicePhase,
    problem: null as VoiceProblem | null,
    startedAt: 0,
    requestId: null as string | null,
    request: null as AppVoiceRequest | null,
    proposal: null as AppProposal | null,
    pending: null as (Recording & { key: string }) | null,
    locale: 'uz',
    maxSeconds: 120,
    seq: 0,
    pollSeq: 0,
    chooseSeq: 0,
    choosingLine: null as string | null,
    actionError: null as string | null,
    adding: false,
    action: null as VoiceAction | null,
    removingLine: null as string | null,
    placed: null as AppPlacedOrder | null,
    speechMissing: false,
    hidden: false,
    pollFailures: 0,
    permissionAsked: false
  }
}

export const useVoiceOrderStore = defineStore('voiceOrder', {
  state: initial,
  getters: {
    sheetOpen: (state) =>
      voiceOrdersOn() && !state.hidden && (state.phase === 'processing' || state.phase === 'needs_operator' || state.phase === 'proposal' || state.phase === 'placed' || state.phase === 'closed'),
    busy: (state) => state.action !== null || state.adding || state.choosingLine !== null,
    banner: (state): 'ready' | 'waiting' | null => {
      if (!state.hidden) return null
      if (state.phase === 'proposal' && state.proposal) return 'ready'
      if (state.phase === 'processing' || state.phase === 'needs_operator') return 'waiting'
      return null
    },
    canRetry: (state) => state.pending !== null && (state.problem === 'upload_failed' || state.problem === 'too_many')
  },
  actions: {
    syncOwner(owner: string | null) {
      if (owner === this.owner) return
      this.reset()
      this.owner = owner
    },
    reset() {
      this.stopPolling()
      recorder?.cancel()
      recorder = null
      const owner = this.owner
      this.$patch(initial())
      this.owner = owner
      this.seq += 1
    },
    stopPolling() {
      if (pollTimer !== null) deps.clearTimer(pollTimer)
      pollTimer = null
      this.pollSeq += 1
    },
    pausePolling() {
      this.stopPolling()
    },
    async attach() {
      if (!voiceOrdersOn()) return
      if (this.requestId) {
        if (this.phase === 'processing' || this.phase === 'needs_operator') this.schedulePoll(0)
        return
      }
      if (this.owner === null || this.phase !== 'idle') return
      const seq = ++this.pollSeq
      const owner = this.owner
      let request: AppVoiceRequest | null
      try {
        request = await deps.client.current(this.locale)
      } catch {
        return
      }
      if (seq !== this.pollSeq || owner !== this.owner || this.phase !== 'idle' || this.requestId || !request) return
      this.requestId = request.id
      this.hidden = true
      this.applyRequest(request)
    },
    reopen() {
      this.hidden = false
    },
    setLocale(locale: string) {
      this.locale = locale
    },
    async startRecording() {
      if (!voiceOrdersOn()) return
      if (this.phase === 'starting' || this.phase === 'recording' || this.phase === 'sending') return
      this.stopPolling()
      this.problem = null
      this.pending = null
      this.hidden = false
      this.phase = 'starting'
      const seq = ++this.seq
      const current = createRecorder(deps.env, {
        maxSeconds: this.maxSeconds,
        minMs: minVoiceOrderMs,
        onLimit: (result) => {
          if (recorder === current) void this.finishWith(result)
        }
      })
      recorder = current
      try {
        await current.start()
      } catch (error) {
        if (seq !== this.seq) return
        recorder = null
        this.fail(error instanceof RecorderError ? error.code : 'failed')
        return
      }
      if (seq !== this.seq || recorder !== current) return
      this.startedAt = current.startedAt()
      this.permissionAsked = false
      this.phase = 'recording'
    },
    async stopRecording() {
      const current = recorder
      if (!current) return
      if (this.phase === 'starting') {
        current.cancel()
        recorder = null
        this.seq += 1
        this.permissionAsked = true
        this.fail('too_short')
        return
      }
      await this.finishWith(current.stop())
    },
    cancelRecording() {
      recorder?.cancel()
      recorder = null
      this.seq += 1
      if (this.phase === 'starting' || this.phase === 'recording') this.phase = 'idle'
    },
    async finishWith(result: Promise<Recording>) {
      recorder = null
      const seq = ++this.seq
      let recording: Recording
      try {
        recording = await result
      } catch (error) {
        if (seq !== this.seq) return
        this.fail(error instanceof RecorderError ? error.code : 'failed')
        return
      }
      if (seq !== this.seq) return
      this.pending = { ...recording, key: deps.newKey() }
      await this.upload()
    },
    async retry() {
      if (!this.pending) return
      await this.upload()
    },
    async upload() {
      const pending = this.pending
      if (!pending) return
      const seq = ++this.seq
      this.problem = null
      this.phase = 'sending'
      try {
        const created = await deps.client.upload({ blob: pending.blob, mime: pending.mime, durationMs: pending.durationMs, idempotencyKey: pending.key })
        if (seq !== this.seq) return
        this.pending = null
        this.requestId = created.id
        this.request = null
        this.proposal = null
        this.hidden = false
        this.pollFailures = 0
        this.phase = 'processing'
        this.schedulePoll(0)
      } catch (error) {
        if (seq !== this.seq) return
        const problem = uploadProblem(error)
        if (problem !== 'upload_failed' && problem !== 'too_many') this.pending = null
        this.fail(problem)
      }
    },
    fail(problem: VoiceProblem) {
      this.problem = problem
      this.phase = 'error'
    },
    dismissProblem() {
      this.problem = null
      this.pending = null
      this.permissionAsked = false
      if (this.phase === 'error') this.phase = 'idle'
    },
    schedulePoll(ms: number) {
      if (pollTimer !== null) deps.clearTimer(pollTimer)
      pollTimer = null
      const seq = ++this.pollSeq
      if (!voiceOrdersOn()) return
      pollTimer = deps.setTimer(() => {
        pollTimer = null
        if (seq === this.pollSeq) void this.poll(seq)
      }, ms)
    },
    async poll(seq: number) {
      const id = this.requestId
      if (!id || !voiceOrdersOn()) return
      try {
        const request = await deps.client.show(id, this.locale)
        if (seq !== this.pollSeq || id !== this.requestId) return
        this.pollFailures = 0
        this.applyRequest(request)
      } catch (error) {
        if (seq !== this.pollSeq || id !== this.requestId) return
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          this.clearRequest()
          this.fail('poll_failed')
          return
        }
        this.pollFailures += 1
        const base = this.phase === 'needs_operator' ? pollOperatorMs : pollProcessingMs
        this.schedulePoll(Math.min(base * 2 ** this.pollFailures, pollMaxBackoffMs))
      }
    },
    applyRequest(request: AppVoiceRequest) {
      this.request = request
      if (request.proposal && request.status === 'proposed') {
        this.proposal = request.proposal
        this.phase = 'proposal'
        return
      }
      if (request.status === 'needs_operator') {
        this.phase = 'needs_operator'
        this.schedulePoll(pollOperatorMs)
        return
      }
      if (request.status === 'discarded' && request.reason === 'not_heard') {
        this.clearRequest()
        this.fail('not_heard')
        return
      }
      if (request.status === 'confirmed' || request.status === 'discarded') {
        this.phase = 'closed'
        return
      }
      this.phase = 'processing'
      this.schedulePoll(pollProcessingMs)
    },
    async choose(lineId: string, productId: string) {
      const proposal = this.proposal
      if (!proposal || this.choosingLine) return
      const seq = ++this.chooseSeq
      this.choosingLine = lineId
      this.actionError = null
      try {
        const next = await deps.client.choose(proposal.id, lineId, productId, this.locale)
        if (seq !== this.chooseSeq || this.proposal?.id !== proposal.id) return
        this.proposal = next
      } catch (error) {
        if (seq !== this.chooseSeq) return
        this.actionError = error instanceof ApiError ? error.code : 'unknown'
      } finally {
        if (seq === this.chooseSeq) this.choosingLine = null
      }
    },
    async addToCart(): Promise<boolean> {
      const proposal = this.proposal
      if (!proposal || this.adding) return false
      const seq = ++this.chooseSeq
      this.adding = true
      this.actionError = null
      try {
        await deps.client.toCart(proposal.id)
        if (seq !== this.chooseSeq) return false
        this.clearRequest()
        return true
      } catch (error) {
        if (seq === this.chooseSeq) this.actionError = error instanceof ApiError ? error.code : 'unknown'
        return false
      } finally {
        this.adding = false
      }
    },
    async removeLine(lineId: string) {
      const proposal = this.proposal
      if (!proposal || this.action) return
      const seq = ++this.chooseSeq
      this.action = 'remove'
      this.removingLine = lineId
      this.actionError = null
      try {
        const next = await deps.client.remove(proposal.id, lineId, this.locale)
        if (seq === this.chooseSeq && this.proposal?.id === proposal.id) this.proposal = next
      } catch (error) {
        if (seq === this.chooseSeq) this.actionError = actionCode(error)
      } finally {
        this.action = null
        this.removingLine = null
      }
    },
    async confirm(): Promise<boolean> {
      const proposal = this.proposal
      if (!proposal || this.action || proposal.total === null) return false
      const seq = ++this.chooseSeq
      this.action = 'confirm'
      this.actionError = null
      try {
        const placed = await deps.client.confirm(proposal.id, proposal.total, proposal.revision ?? null)
        if (seq !== this.chooseSeq) return false
        this.stopPolling()
        this.placed = placed
        this.proposal = null
        this.hidden = false
        this.phase = 'placed'
        return true
      } catch (error) {
        if (seq !== this.chooseSeq) return false
        this.actionError = actionCode(error)
        if (error instanceof ApiError && (error.code === 'proposal.stale' || error.code === 'proposal.closed')) this.schedulePoll(0)
        return false
      } finally {
        this.action = null
      }
    },
    async cancelProposal() {
      const proposal = this.proposal
      if (!proposal || this.action) return
      this.action = 'cancel'
      this.actionError = null
      try {
        await deps.client.cancel(proposal.id)
        this.clearRequest()
      } catch (error) {
        if (error instanceof ApiError && error.code === 'proposal.closed') this.clearRequest()
        else this.actionError = actionCode(error)
      } finally {
        this.action = null
      }
    },
    async askOperator() {
      const proposal = this.proposal
      if (!proposal || this.action) return
      this.action = 'operator'
      this.actionError = null
      try {
        await deps.client.askOperator(proposal.id)
        this.proposal = null
        this.phase = 'needs_operator'
        this.schedulePoll(0)
      } catch (error) {
        this.actionError = actionCode(error)
      } finally {
        this.action = null
      }
    },
    async loadSpeech(): Promise<Blob | null> {
      const proposal = this.proposal
      if (!proposal || this.speechMissing) return null
      try {
        return await deps.client.speech(proposal.id, this.locale)
      } catch (error) {
        if (error instanceof ApiError && error.status === 503) this.speechMissing = true
        return null
      }
    },
    startOver() {
      this.clearRequest()
    },
    close() {
      if (this.phase === 'processing' || this.phase === 'needs_operator' || this.phase === 'proposal') {
        this.hidden = true
        return
      }
      this.clearRequest()
    },
    clearRequest() {
      this.stopPolling()
      this.hidden = false
      this.pollFailures = 0
      this.phase = 'idle'
      this.requestId = null
      this.request = null
      this.proposal = null
      this.placed = null
      this.choosingLine = null
      this.actionError = null
    }
  }
})
