import type { Order, OrderStatus } from '../api/orders'

export type StepState = 'done' | 'current' | 'upcoming'

export interface TrackingStep {
  status: OrderStatus
  state: StepState
  at: string | null
}

export interface SpecialState {
  status: 'cancelled' | 'delivery_failed' | 'awaiting_customer'
  tone: 'neutral' | 'danger' | 'attention'
  icon: string
  reason: string | null
}

export interface Tracking {
  steps: TrackingStep[]
  special: SpecialState | null
}

export const trackingSteps: readonly OrderStatus[] = ['confirmed', 'picking', 'packed', 'out_for_delivery', 'delivered']

export const terminalStatuses: readonly OrderStatus[] = ['delivered', 'cancelled']

export const pollIntervalMs = 10_000

export function isTerminal(status: OrderStatus): boolean {
  return terminalStatuses.includes(status)
}

const stepIndexOf: Partial<Record<OrderStatus, number>> = {
  draft: -1,
  confirmed: 0,
  picking: 1,
  awaiting_customer: 1,
  packed: 2,
  out_for_delivery: 3,
  delivery_failed: 3,
  delivered: 4
}

function lastAt(order: Order, status: OrderStatus): string | null {
  const entries = (order.timeline ?? []).filter((entry) => entry.status === status)
  const last = entries[entries.length - 1]
  if (last) return last.at
  return status === 'confirmed' ? order.placed_at : null
}

function reachedIndex(order: Order): number {
  const reached = (order.timeline ?? []).map((entry) => stepIndexOf[entry.status] ?? -1)
  return Math.max(order.placed_at ? 0 : -1, ...reached)
}

function specialOf(order: Order): SpecialState | null {
  if (order.status === 'cancelled') {
    const entries = (order.timeline ?? []).filter((entry) => entry.status === 'cancelled')
    return { status: 'cancelled', tone: 'neutral', icon: 'o_block', reason: entries[entries.length - 1]?.reason ?? null }
  }
  if (order.status === 'delivery_failed') return { status: 'delivery_failed', tone: 'danger', icon: 'o_error_outline', reason: null }
  if (order.status === 'awaiting_customer') return { status: 'awaiting_customer', tone: 'attention', icon: 'o_call', reason: null }
  return null
}

export function trackingOf(order: Order): Tracking {
  const cancelled = order.status === 'cancelled'
  const current = cancelled ? reachedIndex(order) : (stepIndexOf[order.status] ?? -1)
  const steps = trackingSteps.map((status, index): TrackingStep => {
    let state: StepState = 'upcoming'
    if (index < current || (index === current && (cancelled || order.status === 'delivered'))) state = 'done'
    else if (index === current) state = 'current'
    return { status, state, at: state === 'upcoming' ? null : lastAt(order, status) }
  })
  return { steps, special: specialOf(order) }
}

const statusIcons: Partial<Record<OrderStatus, string>> = {
  confirmed: 'o_task_alt',
  picking: 'o_shopping_basket',
  packed: 'o_inventory_2',
  out_for_delivery: 'o_local_shipping',
  delivered: 'o_check_circle'
}

const sentenceKeys: Partial<Record<OrderStatus, string>> = {
  confirmed: 'orders.tracking.now.confirmed',
  picking: 'orders.tracking.now.picking',
  awaiting_customer: 'orders.tracking.now.awaiting_customer',
  packed: 'orders.tracking.now.packed',
  out_for_delivery: 'orders.tracking.now.out_for_delivery',
  delivered: 'orders.tracking.now.delivered',
  cancelled: 'orders.tracking.hint.cancelled',
  delivery_failed: 'orders.tracking.hint.delivery_failed'
}

export function statusIconOf(status: OrderStatus): string {
  return statusIcons[status] ?? 'o_receipt_long'
}

export function statusSentenceKey(status: OrderStatus): string | null {
  return sentenceKeys[status] ?? null
}

export interface VisibilitySource {
  readonly visibilityState: DocumentVisibilityState
  addEventListener(type: 'visibilitychange', listener: () => void): void
  removeEventListener(type: 'visibilitychange', listener: () => void): void
}

export interface VisiblePoller {
  start(): void
  stop(): void
}

export function createVisiblePoller(options: { intervalMs: number; tick: () => Promise<boolean>; source: VisibilitySource }): VisiblePoller {
  let timer: ReturnType<typeof setTimeout> | null = null
  let running = false
  let active = false
  let inFlight = false

  const clear = () => {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }
  const schedule = () => {
    clear()
    if (active && options.source.visibilityState === 'visible') timer = setTimeout(() => void run(), options.intervalMs)
  }
  const run = async () => {
    timer = null
    if (!active || inFlight) return
    inFlight = true
    const keepGoing = await options.tick().catch(() => true)
    inFlight = false
    if (!active) return
    if (!keepGoing) {
      stop()
      return
    }
    schedule()
  }
  const onVisibility = () => {
    if (!active) return
    if (options.source.visibilityState === 'visible') {
      if (timer === null && !inFlight) void run()
    } else {
      clear()
    }
  }
  function stop() {
    active = false
    clear()
    if (running) options.source.removeEventListener('visibilitychange', onVisibility)
    running = false
  }
  return {
    start() {
      if (active) return
      active = true
      running = true
      options.source.addEventListener('visibilitychange', onVisibility)
      schedule()
    },
    stop
  }
}
