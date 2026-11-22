import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import type { ProductCardData } from '../api/catalog'
import { voiceApi, type DismissReason, type VoiceApi, type VoiceQueue, type VoiceQueueItem, type VoiceRequestDetail, type VoiceSendResult } from '../api/voice'
import { clockOffsetMs } from '../domain/operations'
import { milliToText, stepDown, stepUp, toMilli } from '../domain/quantity'
import {
  ageMinutes, candidateFromProduct, canSend, draftFromDetail, draftSummary, lineErrorsByKey, needsAttention, newRequestIds, replyValid, sentKeys, stepOf, toOperatorLines,
  voiceSaveDebounceMs, voiceSaveTimeoutMs, type DraftLine, type DraftSummary
} from '../domain/voice'
import { errorCodeOf } from '../i18n/errors'
import { webAudioBeep, type SoundPlayer } from '../voiceSound'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'
export type PendingState = 'idle' | 'pending' | 'done' | 'error'

export interface LiveQueueItem extends VoiceQueueItem {
  age_minutes: number
  attention: boolean
}

let sound: SoundPlayer = webAudioBeep()
let client: VoiceApi = voiceApi()
let saveTimer: ReturnType<typeof setTimeout> | null = null
let saveRunning: Promise<void> | null = null
let saveGen = 0

export function setVoiceSound(player: SoundPlayer) {
  sound = player
}

export function setVoiceApi(next: VoiceApi) {
  client = next
}

function clearSaveTimer() {
  if (saveTimer !== null) clearTimeout(saveTimer)
  saveTimer = null
}

export const useVoiceStore = defineStore('voice', {
  state: () => ({
    queue: null as VoiceQueue | null,
    queueState: 'idle' as LoadState,
    errorCode: null as string | null,
    refreshFailed: false,
    count: 0,
    seq: 0,
    versionSeq: 0,
    countSeq: 0,
    knownIds: null as string[] | null,
    freshIds: [] as string[],
    offsetMs: 0,
    nowMs: 0,
    audioUnlocked: false,
    openId: null as string | null,
    detail: null as VoiceRequestDetail | null,
    detailState: 'idle' as LoadState,
    detailError: null as string | null,
    detailSeq: 0,
    claimedBy: null as string | null,
    claimPending: false,
    lines: [] as DraftLine[],
    nextKey: 1,
    selectedKey: null as number | null,
    dirty: false,
    saveState: 'idle' as PendingState,
    saveError: null as string | null,
    lineErrors: {} as Record<number, string>,
    sendState: 'idle' as PendingState,
    sendError: null as string | null,
    sendResult: null as VoiceSendResult | null,
    dismissState: 'idle' as PendingState,
    dismissError: null as string | null,
    replyState: 'idle' as PendingState,
    replyKeptOpen: false,
    replyError: null as string | null,
    epoch: 0,
    searchQuery: '',
    searchResults: [] as ProductCardData[],
    searchState: 'idle' as LoadState,
    searchSeq: 0
  }),
  getters: {
    items(state): LiveQueueItem[] {
      const queue = state.queue
      if (queue === null) return []
      return queue.items.map((item) => ({ ...item, age_minutes: ageMinutes(item.created_at, state.nowMs), attention: needsAttention(item.created_at, state.nowMs, queue.config.attention_minutes) }))
    },
    summary(state): DraftSummary {
      return draftSummary(state.lines)
    },
    readOnly(state): boolean {
      return state.claimedBy !== null || state.sendState === 'pending' || state.replyState === 'pending' || (state.detail !== null && state.detail.status !== 'needs_operator')
    },
    sendable(state): boolean {
      return canSend(state.lines) && state.claimedBy === null && state.detail !== null && state.detail.status === 'needs_operator'
    }
  },
  actions: {
    resetForSession() {
      clearSaveTimer()
      const keep = { seq: this.seq + 1, versionSeq: this.versionSeq + 1, countSeq: this.countSeq + 1, searchSeq: this.searchSeq + 1, detailSeq: this.detailSeq + 1, epoch: this.epoch + 1 }
      this.$reset()
      this.$patch(keep)
    },
    unlockAudio() {
      if (this.audioUnlocked) return
      sound.unlock()
      this.audioUnlocked = true
    },
    tick() {
      if (this.queue === null) return
      this.nowMs = Date.now() + this.offsetMs
    },
    applyQueue(queue: VoiceQueue) {
      const fresh = newRequestIds(this.knownIds, queue.items)
      this.freshIds = fresh
      this.knownIds = queue.items.map((item) => item.id)
      this.offsetMs = clockOffsetMs(queue.server_now, Date.now())
      this.nowMs = Date.now() + this.offsetMs
      this.queue = queue
      this.count = queue.count
      if (fresh.length > 0 && queue.config.sound && this.audioUnlocked) sound.play()
    },
    async load() {
      const seq = this.seq + 1
      this.seq = seq
      if (this.queueState !== 'ready') this.queueState = 'loading'
      this.errorCode = null
      try {
        const queue = await client.queue()
        if (seq !== this.seq) return
        this.applyQueue(queue)
        this.queueState = 'ready'
        this.refreshFailed = false
      } catch (error) {
        if (seq !== this.seq) return
        this.errorCode = errorCodeOf(error)
        if (this.queueState === 'ready') this.refreshFailed = true
        else this.queueState = 'error'
      }
    },
    async checkVersion() {
      const seq = this.versionSeq + 1
      this.versionSeq = seq
      try {
        const { version, count } = await client.version()
        if (seq !== this.versionSeq) return
        this.count = count
        if (this.queue === null || version !== this.queue.version) await this.load()
      } catch {
        if (seq === this.versionSeq && this.queue !== null) this.refreshFailed = true
      }
    },
    async refreshCount() {
      const seq = this.countSeq + 1
      this.countSeq = seq
      try {
        const { count } = await client.version()
        if (seq === this.countSeq) this.count = count
      } catch {
        return
      }
    },
    applyDetail(detail: VoiceRequestDetail) {
      this.detail = detail
      this.lines = draftFromDetail(detail)
      this.nextKey = this.lines.length + 1
      this.selectedKey = this.lines.find((line) => line.product === null)?.key ?? null
      this.dirty = false
      this.lineErrors = {}
    },
    leave() {
      const id = this.openId
      if (id === null) return
      const owned = this.claimedBy === null && this.detail !== null && this.detail.status === 'needs_operator' && this.sendState !== 'done' && this.dismissState !== 'done' && this.replyState !== 'done'
      const payload = this.dirty || saveTimer !== null ? toOperatorLines(this.lines) : null
      clearSaveTimer()
      this.dirty = false
      saveGen += 1
      if (!owned) return
      const previous = saveRunning
      void (async () => {
        await previous
        try {
          if (payload !== null) await client.saveLines(id, payload)
        } catch {
          return
        }
        try {
          await client.release(id)
        } catch {
          return
        }
      })()
    },
    async open(id: string, takeover = false) {
      if (this.openId !== null && this.openId !== id) this.leave()
      const seq = this.detailSeq + 1
      this.detailSeq = seq
      if (this.openId !== id) {
        this.detail = null
        this.lines = []
        this.sendResult = null
        this.sendState = 'idle'
        this.sendError = null
        this.dismissState = 'idle'
        this.dismissError = null
        this.replyState = 'idle'
        this.replyError = null
        this.replyKeptOpen = false
        this.saveState = 'idle'
        this.saveError = null
        this.claimedBy = null
      }
      this.openId = id
      this.detailError = null
      this.claimPending = true
      if (this.detail === null) this.detailState = 'loading'
      try {
        const detail = await client.claim(id, takeover)
        if (seq !== this.detailSeq) return
        this.claimedBy = null
        this.applyDetail(detail)
        this.detailState = 'ready'
      } catch (error) {
        if (seq !== this.detailSeq) return
        const code = errorCodeOf(error)
        if (code === 'voice.claimed' || code === 'voice.not_waiting') {
          this.claimedBy = code === 'voice.claimed' ? ((error instanceof ApiError ? error.fields?.claimed_by : undefined) ?? '') : null
          try {
            const detail = await client.detail(id)
            if (seq !== this.detailSeq) return
            this.applyDetail(detail)
            this.detailState = 'ready'
          } catch (inner) {
            if (seq !== this.detailSeq) return
            this.detailError = errorCodeOf(inner)
            this.detailState = 'error'
          }
        } else {
          this.detailError = code
          this.detailState = 'error'
        }
      } finally {
        if (seq === this.detailSeq) this.claimPending = false
      }
    },
    close() {
      this.leave()
      this.detailSeq += 1
      this.openId = null
      this.detail = null
      this.lines = []
      this.claimedBy = null
      this.detailState = 'idle'
    },
    select(key: number | null) {
      this.selectedKey = key
    },
    changed() {
      this.dirty = true
      this.saveState = 'pending'
      clearSaveTimer()
      saveTimer = setTimeout(() => {
        saveTimer = null
        void this.flush()
      }, voiceSaveDebounceMs)
    },
    pickCandidate(key: number, productId: string) {
      const line = this.lines.find((item) => item.key === key)
      const candidate = line?.candidates.find((item) => item.product_id === productId)
      if (!line || !candidate || this.readOnly) return
      line.product = candidate
      line.picked = true
      if (toMilli(line.qty) <= 0) line.qty = candidate.step
      this.changed()
    },
    stepQty(key: number, direction: 1 | -1) {
      const line = this.lines.find((item) => item.key === key)
      if (!line || this.readOnly) return
      const step = stepOf(line)
      const next = direction === 1 ? stepUp(line.qty, { step, min: step }) : stepDown(line.qty, { step, min: step })
      line.qty = milliToText(toMilli(next))
      this.changed()
    },
    removeLine(key: number) {
      if (this.readOnly) return
      this.lines = this.lines.filter((item) => item.key !== key)
      if (this.selectedKey === key) this.selectedKey = null
      this.changed()
    },
    addProduct(product: ProductCardData) {
      if (this.readOnly) return
      const candidate = candidateFromProduct(product)
      const selected = this.lines.find((item) => item.key === this.selectedKey)
      const existing = this.lines.find((item) => item.product?.product_id === candidate.product_id && item !== selected)
      if (existing) {
        existing.qty = milliToText(toMilli(stepUp(existing.qty, { step: Number(candidate.step), min: Number(candidate.step) })))
        this.selectedKey = existing.key
      } else if (selected) {
        selected.product = candidate
        selected.picked = true
        if (selected.candidates.every((item) => item.product_id !== candidate.product_id)) selected.candidates = [...selected.candidates, candidate]
        if (toMilli(selected.qty) <= 0) selected.qty = candidate.step
        this.selectedKey = this.lines.find((item) => item.product === null)?.key ?? null
      } else {
        const key = this.nextKey
        this.nextKey += 1
        this.lines.push({ key, phrase: null, origin: 'sure', picked: true, candidates: [], product: candidate, qty: candidate.step })
      }
      this.changed()
    },
    async search(query: string) {
      const seq = this.searchSeq + 1
      this.searchSeq = seq
      this.searchQuery = query
      if (query.trim().length < 2) {
        this.searchResults = []
        this.searchState = 'idle'
        return
      }
      this.searchState = 'loading'
      try {
        const result = await client.search(query.trim())
        if (seq !== this.searchSeq) return
        this.searchResults = result.items
        this.searchState = 'ready'
      } catch {
        if (seq !== this.searchSeq) return
        this.searchState = 'error'
      }
    },
    async flush(): Promise<void> {
      clearSaveTimer()
      if (saveRunning !== null) {
        await saveRunning
        if (this.dirty) return this.flush()
        return
      }
      const id = this.openId
      if (id === null || !this.dirty) return
      const epoch = this.epoch
      const gen = saveGen
      const keys = sentKeys(this.lines)
      const payload = toOperatorLines(this.lines)
      this.dirty = false
      this.saveState = 'pending'
      const controller = new AbortController()
      const timer = setTimeout(() => controller.abort(), voiceSaveTimeoutMs)
      const stale = () => epoch !== this.epoch || gen !== saveGen || id !== this.openId
      const run = (async () => {
        try {
          const detail = await client.saveLines(id, payload, controller.signal)
          if (stale()) return
          this.detail = detail
          this.lineErrors = {}
          this.saveError = null
          if (!this.dirty) this.saveState = 'done'
        } catch (error) {
          if (stale()) return
          this.dirty = true
          this.saveError = errorCodeOf(error)
          this.lineErrors = lineErrorsByKey(keys, error instanceof ApiError ? error.fields : null)
          this.saveState = 'error'
          if (this.saveError === 'voice.claimed') this.claimedBy = (error instanceof ApiError ? error.fields?.claimed_by : undefined) ?? ''
        } finally {
          clearTimeout(timer)
        }
      })()
      saveRunning = run
      try {
        await run
      } finally {
        saveRunning = null
      }
      if (this.dirty && saveTimer === null && (this.saveState as PendingState) !== 'error') await this.flush()
    },
    async send() {
      const id = this.openId
      if (id === null || !this.sendable || this.sendState === 'pending') return
      this.sendState = 'pending'
      this.sendError = null
      const epoch = this.epoch
      const seq = this.detailSeq
      const unsaved = this.dirty || saveTimer !== null || saveRunning !== null || this.saveState === 'error'
      clearSaveTimer()
      saveGen += 1
      this.dirty = false
      this.saveState = 'idle'
      this.saveError = null
      const keys = sentKeys(this.lines)
      const payload = toOperatorLines(this.lines)
      try {
        const result = await client.send(id, payload)
        if (epoch !== this.epoch || seq !== this.detailSeq) return
        this.sendResult = result
        this.sendState = 'done'
        this.lineErrors = {}
        if (this.detail) this.detail = { ...this.detail, status: 'proposed' }
        void this.load()
      } catch (error) {
        if (epoch !== this.epoch || seq !== this.detailSeq) return
        if (unsaved) this.dirty = true
        this.sendError = errorCodeOf(error)
        this.lineErrors = lineErrorsByKey(keys, error instanceof ApiError ? error.fields : null)
        this.sendState = 'error'
        if (this.sendError === 'voice.claimed') this.claimedBy = (error instanceof ApiError ? error.fields?.claimed_by : undefined) ?? ''
      }
    },
    async dismiss(reason: DismissReason) {
      const id = this.openId
      if (id === null || this.dismissState === 'pending') return
      this.dismissState = 'pending'
      this.dismissError = null
      const seq = this.detailSeq
      clearSaveTimer()
      this.dirty = false
      try {
        const detail = await client.dismiss(id, reason)
        if (seq !== this.detailSeq) return
        this.detail = detail
        this.dismissState = 'done'
        void this.load()
      } catch (error) {
        if (seq !== this.detailSeq) return
        this.dismissError = errorCodeOf(error)
        this.dismissState = 'error'
      }
    },
    async reply(text: string) {
      const id = this.openId
      if (id === null || this.replyState === 'pending' || this.readOnly) return
      if (!replyValid(text)) {
        this.replyState = 'error'
        this.replyError = 'voice.reply_invalid'
        return
      }
      this.replyState = 'pending'
      this.replyError = null
      this.replyKeptOpen = false
      const seq = this.detailSeq
      const epoch = this.epoch
      clearSaveTimer()
      saveGen += 1
      this.dirty = false
      try {
        const detail = await client.reply(id, text)
        if (seq !== this.detailSeq || epoch !== this.epoch) return
        this.detail = detail
        if (detail.status === 'needs_operator') {
          this.replyState = 'idle'
          this.replyKeptOpen = true
          return
        }
        this.replyState = 'done'
        if (this.queue !== null) {
          const items = this.queue.items.filter((item) => item.id !== id)
          this.queue = { ...this.queue, items, count: Math.max(0, this.queue.count - (this.queue.items.length - items.length)) }
          this.knownIds = items.map((item) => item.id)
          this.count = this.queue.count
        }
        void this.load()
      } catch (error) {
        if (seq !== this.detailSeq || epoch !== this.epoch) return
        this.replyError = errorCodeOf(error)
        this.replyState = 'error'
        if (this.replyError === 'voice.claimed') this.claimedBy = (error instanceof ApiError ? error.fields?.claimed_by : undefined) ?? ''
      }
    }
  }
})
