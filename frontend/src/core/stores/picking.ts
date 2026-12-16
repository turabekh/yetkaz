import { defineStore } from 'pinia'
import { pickingApi, type PickingApi, type PickLine, type PickList, type PickQueueItem } from '../api/picking'
import { ApiError } from '../api/errors'
import { errorCodeOf } from '../i18n/errors'
import { browserStorage, type KeyValueStorage } from '../storage'
import { isShortQty, progressOf, sortQueue } from '../domain/picking'
import { isOverweight, weighedLineTotal } from '../domain/weighing'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export interface PickAction {
  id: string
  kind: 'pick' | 'unpick' | 'scan' | 'out' | 'sub'
  itemId: string
  code: string | null
  qty?: string | null
  productId?: string
  productName?: { uz: string; ru: string }
}

export const pickRequestTimeoutMs = 15000
export const maxBackoffMs = 30000
const conflictStatuses = new Set([403, 404, 409, 422])

export function queueKey(userId: string, orderId: string): string {
  return `yetkaz.picking.queue.${userId}.${orderId}`
}

export function listKey(userId: string, orderId: string): string {
  return `yetkaz.picking.list.${userId}.${orderId}`
}

function isAction(value: unknown): value is PickAction {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return typeof record.id === 'string' && typeof record.itemId === 'string' && ['pick', 'unpick', 'scan', 'out', 'sub'].includes(String(record.kind))
}

function isPickList(value: unknown): value is PickList {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return typeof record.id === 'string' && Array.isArray(record.lines)
}

export function readQueue(storage: KeyValueStorage, key: string): PickAction[] {
  try {
    const parsed: unknown = JSON.parse(storage.read(key) ?? '[]')
    return Array.isArray(parsed) ? parsed.filter(isAction) : []
  } catch {
    return []
  }
}

export function readList(storage: KeyValueStorage, key: string): PickList | null {
  try {
    const parsed: unknown = JSON.parse(storage.read(key) ?? 'null')
    return isPickList(parsed) ? parsed : null
  } catch {
    return null
  }
}

function cloneList(list: PickList): PickList {
  return {
    ...list,
    picker: list.picker ? { ...list.picker } : null,
    progress: { ...list.progress },
    lines: list.lines.map((line) => ({ ...line, barcodes: [...line.barcodes] }))
  }
}

let fallbackCounter = 0

export function uuidV4FromBytes(bytes: Uint8Array): string {
  const b = Array.from(bytes.slice(0, 16))
  b[6] = ((b[6] ?? 0) & 0x0f) | 0x40
  b[8] = ((b[8] ?? 0) & 0x3f) | 0x80
  const hex = b.map((value) => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20, 32)}`
}

export function newActionId(cryptoImpl: Partial<Crypto> | undefined = globalThis.crypto): string {
  try {
    if (typeof cryptoImpl?.randomUUID === 'function') return cryptoImpl.randomUUID()
  } catch {
    fallbackCounter += 0
  }
  try {
    if (typeof cryptoImpl?.getRandomValues === 'function') return uuidV4FromBytes(cryptoImpl.getRandomValues(new Uint8Array(16)))
  } catch {
    fallbackCounter += 0
  }
  fallbackCounter += 1
  const tail = `${Date.now().toString(16)}${fallbackCounter.toString(16).padStart(4, '0')}`.slice(-12).padStart(12, '0')
  return `00000000-0000-4000-8000-${tail}`
}

function isOnline(): boolean {
  try {
    return globalThis.navigator?.onLine !== false
  } catch {
    return true
  }
}

export const usePickQueueStore = defineStore('pickQueue', {
  state: () => ({
    items: [] as PickQueueItem[],
    state: 'idle' as LoadState,
    claimingId: null as string | null,
    errorCode: null as string | null
  }),
  actions: {
    async load(myId: string | null, client: PickingApi = pickingApi()) {
      this.state = 'loading'
      try {
        this.items = sortQueue((await client.queue()).items, myId)
        this.state = 'ready'
      } catch {
        this.state = 'error'
      }
    },
    async refresh(myId: string | null, client: PickingApi = pickingApi()) {
      if (this.state !== 'ready') return this.load(myId, client)
      try {
        this.items = sortQueue((await client.queue()).items, myId)
      } catch {
        return
      }
    },
    async claim(id: string, client: PickingApi = pickingApi()): Promise<PickList | null> {
      if (this.claimingId) return null
      this.claimingId = id
      this.errorCode = null
      try {
        const list = await client.claim(id)
        usePickListStore().adopt(list)
        return list
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return null
      } finally {
        this.claimingId = null
      }
    }
  }
})

export const usePickListStore = defineStore('pickList', {
  state: () => ({
    list: null as PickList | null,
    base: null as PickList | null,
    orderId: null as string | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    pending: [] as PickAction[],
    syncing: false,
    retryInMs: 0,
    userId: null as string | null,
    epoch: 0,
    weighingId: null as string | null,
    closing: false,
    closeError: null as string | null
  }),
  getters: {
    lines: (state): PickLine[] => state.list?.lines ?? [],
    progress(): { done: number; total: number; left: number } {
      return progressOf(this.lines)
    },
    pendingCount: (state) => state.pending.length,
    canPick: (state) => state.list?.status === 'picking' || state.list?.status === 'awaiting_customer'
  },
  actions: {
    storage(): KeyValueStorage {
      return browserStorage()
    },
    write(key: string, value: unknown) {
      try {
        this.storage().write(key, JSON.stringify(value))
      } catch {
        return
      }
    },
    persist() {
      if (!this.userId || !this.orderId) return
      this.write(queueKey(this.userId, this.orderId), this.pending)
    },
    persistBase() {
      if (!this.userId || !this.base) return
      this.write(listKey(this.userId, this.base.id), this.base)
    },
    rebuild() {
      if (!this.base) return
      this.list = cloneList(this.base)
      for (const action of this.pending) this.applyOptimistic(action)
    },
    setBase(list: PickList) {
      this.base = cloneList(list)
      this.persistBase()
      this.rebuild()
      this.state = 'ready'
    },
    adopt(list: PickList) {
      if (this.orderId !== list.id) this.pending = []
      this.orderId = list.id
      this.setBase(list)
    },
    async open(orderId: string, userId: string, client: PickingApi = pickingApi()) {
      this.epoch += 1
      const epoch = this.epoch
      this.userId = userId
      this.syncing = false
      this.errorCode = null
      if (this.orderId !== orderId) this.closeError = null
      this.closing = false
      this.orderId = orderId
      this.pending = readQueue(this.storage(), queueKey(userId, orderId))
      if (this.base?.id === orderId) {
        this.rebuild()
      } else {
        this.base = null
        this.list = null
        this.state = 'loading'
      }
      try {
        const list = await client.get(orderId)
        if (epoch !== this.epoch) return
        this.setBase(list)
      } catch (error) {
        if (epoch !== this.epoch) return
        const stored = this.base ?? readList(this.storage(), listKey(userId, orderId))
        if (stored) {
          this.base = stored
          this.rebuild()
          this.state = 'ready'
        } else {
          this.errorCode = errorCodeOf(error)
          this.state = 'error'
        }
      }
      void this.flush(client)
    },
    lineById(id: string): PickLine | undefined {
      return this.lines.find((line) => line.id === id)
    },
    applyOptimistic(action: PickAction) {
      const line = this.lineById(action.itemId)
      if (!line) return
      if (action.kind === 'unpick') {
        line.status = 'pending'
        line.picked_qty = null
      } else if (action.kind === 'out') {
        line.status = 'out'
      } else if (action.kind === 'sub') {
        if (this.list?.substitution_policy === 'best_match') line.status = 'substituted'
        else line.request = { id: action.id, kind: 'substitute', proposed_qty: action.qty ?? '0', proposed_line_total: 0, expires_at: null, substitute: null }
      } else if (line.is_weighed && action.qty && this.list?.overweight_pct !== undefined && isOverweight(action.qty, line.requested_qty, this.list.overweight_pct)) {
        line.weight_approval = 'pending'
        line.request = { id: action.id, proposed_qty: action.qty, proposed_line_total: weighedLineTotal(action.qty, line.unit_price ?? 0) ?? 0 }
      } else {
        line.status = 'picked'
        line.picked_qty = action.qty ?? line.requested_qty
      }
    },
    enqueue(kind: PickAction['kind'], line: PickLine, code: string | null, client: PickingApi, qty: string | null = null) {
      const action: PickAction = qty === null ? { id: newActionId(), kind, itemId: line.id, code } : { id: newActionId(), kind, itemId: line.id, code, qty }
      this.pending.push(action)
      this.applyOptimistic(action)
      this.persist()
      void this.flush(client)
    },
    toggle(itemId: string, client: PickingApi = pickingApi()) {
      const line = this.lineById(itemId)
      if (!line || !this.canPick) return
      if (line.is_weighed && line.status !== 'picked') return
      this.errorCode = null
      this.enqueue(line.status === 'picked' ? 'unpick' : 'pick', line, null, client)
    },
    weigh(itemId: string, qty: string, client: PickingApi = pickingApi()) {
      const line = this.lineById(itemId)
      if (!line || !line.is_weighed || line.status === 'picked' || line.weight_approval === 'pending' || !this.canPick) return
      this.errorCode = null
      this.enqueue('pick', line, null, client, qty)
    },
    pickShort(itemId: string, qty: string, client: PickingApi = pickingApi()): boolean {
      const line = this.lineById(itemId)
      if (!line || line.is_weighed || line.status !== 'pending' || line.request || !this.canPick || !isShortQty(qty, line.requested_qty, line.step)) return false
      this.errorCode = null
      this.enqueue('pick', line, null, client, qty)
      return true
    },
    markOut(itemId: string, client: PickingApi = pickingApi()) {
      const line = this.lineById(itemId)
      if (!line || line.status !== 'pending' || line.request || !this.canPick) return
      this.errorCode = null
      this.enqueue('out', line, null, client)
    },
    substitute(itemId: string, productId: string, qty: string, client: PickingApi = pickingApi()) {
      const line = this.lineById(itemId)
      if (!line || line.status !== 'pending' || line.request || !this.canPick || this.list?.substitution_policy === 'no_substitute') return
      this.errorCode = null
      const action: PickAction = { id: newActionId(), kind: 'sub', itemId: line.id, code: null, qty, productId }
      this.pending.push(action)
      this.applyOptimistic(action)
      this.persist()
      void this.flush(client)
    },
    scan(code: string, client: PickingApi = pickingApi()) {
      const trimmed = code.trim()
      if (!trimmed || !this.canPick) return
      const line = this.lines.find((item) => item.status === 'pending' && item.barcodes.includes(trimmed))
      if (!line) {
        this.errorCode = this.lines.some((item) => item.barcodes.includes(trimmed)) ? 'picking.already_picked' : 'picking.barcode_not_in_order'
        return
      }
      if (line.weight_approval === 'pending') {
        this.errorCode = 'picking.awaiting_customer'
        return
      }
      this.errorCode = null
      if (line.is_weighed) {
        this.weighingId = line.id
        return
      }
      this.enqueue('scan', line, trimmed, client)
    },
    send(action: PickAction, orderId: string, client: PickingApi, signal: AbortSignal): Promise<PickLine> {
      if (action.kind === 'out') return client.out(orderId, action.itemId, action.id, signal)
      if (action.kind === 'sub') return client.substitute(orderId, action.itemId, action.productId ?? '', action.qty ?? '', action.id, signal)
      if (action.kind === 'scan') return client.scan(orderId, action.code ?? '', action.id, signal)
      if (action.kind === 'unpick') return client.unpick(orderId, action.itemId, action.id, signal)
      return client.pick(orderId, action.itemId, action.id, signal, action.qty ?? null)
    },
    drop(action: PickAction) {
      this.pending = this.pending.filter((item) => item.id !== action.id)
      this.persist()
    },
    settle(action: PickAction, line: PickLine) {
      this.drop(action)
      if (this.base) {
        this.base.lines = this.base.lines.map((item) => (item.id === line.id ? { ...item, ...line } : item))
        this.persistBase()
      }
      this.rebuild()
    },
    async resync(orderId: string, client: PickingApi, epoch: number) {
      try {
        const list = await client.get(orderId)
        if (epoch === this.epoch) this.setBase(list)
      } catch {
        if (epoch === this.epoch) this.rebuild()
      }
    },
    async flush(client: PickingApi = pickingApi()) {
      if (this.syncing || !this.orderId) return
      const epoch = this.epoch
      const orderId = this.orderId
      this.syncing = true
      try {
        while (epoch === this.epoch && this.pending.length > 0) {
          if (!isOnline()) return
          const action = this.pending[0]
          if (!action) return
          const controller = new AbortController()
          const timer = setTimeout(() => controller.abort(), pickRequestTimeoutMs)
          try {
            const line = await this.send(action, orderId, client, controller.signal)
            if (epoch !== this.epoch) return
            this.retryInMs = 0
            this.settle(action, line)
            if (action.kind === 'sub') await this.resync(orderId, client, epoch)
          } catch (error) {
            if (epoch !== this.epoch) return
            if (error instanceof ApiError && conflictStatuses.has(error.status)) {
              this.errorCode = error.code
              this.drop(action)
              await this.resync(orderId, client, epoch)
              continue
            }
            this.scheduleRetry(client)
            return
          } finally {
            clearTimeout(timer)
          }
        }
      } finally {
        if (epoch === this.epoch) this.syncing = false
      }
    },
    scheduleRetry(client: PickingApi) {
      this.retryInMs = Math.min(maxBackoffMs, this.retryInMs === 0 ? 1000 : this.retryInMs * 2)
      const epoch = this.epoch
      setTimeout(() => {
        if (epoch === this.epoch) void this.flush(client)
      }, this.retryInMs)
    },
    async closeEmpty(client: PickingApi = pickingApi()): Promise<boolean> {
      if (this.closing || !this.orderId) return false
      const epoch = this.epoch
      this.closing = true
      this.closeError = null
      try {
        const result = await client.closeEmpty(this.orderId)
        if (epoch !== this.epoch) return false
        if (this.base) {
          this.base.status = result.order_status
          this.persistBase()
          this.rebuild()
        }
        return true
      } catch (error) {
        if (epoch === this.epoch) this.closeError = errorCodeOf(error)
        return false
      } finally {
        if (epoch === this.epoch) this.closing = false
      }
    },
    resetForSession() {
      this.epoch += 1
      this.list = null
      this.base = null
      this.orderId = null
      this.state = 'idle'
      this.errorCode = null
      this.pending = []
      this.syncing = false
      this.retryInMs = 0
      this.userId = null
      this.weighingId = null
      this.closing = false
      this.closeError = null
    }
  }
})
