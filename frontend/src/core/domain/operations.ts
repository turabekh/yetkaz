import type { AwaitingTransfer } from '../api/payments'
import type { BoardCard, BoardFlag, BoardStatus, BoardThresholds } from '../api/operations'
import { storeTimeZone } from './audit'

export const boardPollMs = 10000

const flagIcons: Record<BoardFlag, string> = {
  late: 'o_schedule',
  stuck: 'o_hourglass_bottom',
  transfer_unpaid: 'o_credit_card_off',
  click_unpaid: 'o_hourglass_empty',
  payme_unpaid: 'o_hourglass_empty',
  awaiting_customer: 'o_help_outline',
  delivery_failed: 'o_report'
}
const dangerFlags: readonly BoardFlag[] = ['late', 'delivery_failed']

export function flagLook(flag: BoardFlag): { icon: string; tone: 'danger' | 'attention' } {
  return { icon: flagIcons[flag], tone: dangerFlags.includes(flag) ? 'danger' : 'attention' }
}

export function canAssignFromBoard(status: BoardStatus): boolean {
  return status === 'packed' || status === 'delivery_failed'
}

export function canMarkTransfer(card: BoardCard): boolean {
  return card.payment_method === 'transfer' && card.amount_due > 0
}

export function transferRowFor(card: BoardCard): AwaitingTransfer {
  return {
    order_id: card.id,
    number: card.number,
    placed_at: card.placed_at,
    status: card.status,
    total: card.total,
    amount_paid: card.total - card.amount_due,
    amount_due: card.amount_due,
    customer: { id: '', name: card.customer.first_name, phone: card.customer.phone },
    age_seconds: card.age_minutes * 60
  }
}

export function firstBusyStatus(columns: readonly { status: BoardStatus; cards: readonly unknown[] }[], current: BoardStatus): BoardStatus {
  if (columns.some((column) => column.status === current && column.cards.length > 0)) return current
  return columns.find((column) => column.cards.length > 0)?.status ?? current
}

export function newConfirmedIds(previous: readonly string[] | null, current: readonly BoardCard[]): string[] {
  if (previous === null) return []
  return current.filter((card) => card.status === 'confirmed' && !previous.includes(card.id)).map((card) => card.id)
}

export interface PollTarget {
  hidden: () => boolean
  onVisibility: (listener: () => void) => () => void
}

export function documentTarget(): PollTarget {
  return {
    hidden: () => typeof document !== 'undefined' && document.visibilityState === 'hidden',
    onVisibility: (listener) => {
      document.addEventListener('visibilitychange', listener)
      return () => document.removeEventListener('visibilitychange', listener)
    }
  }
}

export function startPolling(tick: () => unknown, intervalMs: number = boardPollMs, target: PollTarget = documentTarget()): () => void {
  let timer: ReturnType<typeof setInterval> | null = null
  let stopped = false
  const arm = () => {
    if (timer === null && !stopped && !target.hidden()) timer = setInterval(() => void tick(), intervalMs)
  }
  const disarm = () => {
    if (timer !== null) clearInterval(timer)
    timer = null
  }
  const off = target.onVisibility(() => {
    if (stopped) return
    if (target.hidden()) disarm()
    else if (timer === null) {
      void tick()
      arm()
    }
  })
  arm()
  return () => {
    stopped = true
    disarm()
    off()
  }
}

export const clockTickMs = 30000
const stuckStatuses: readonly BoardStatus[] = ['confirmed', 'packed']
const timeFlags: readonly BoardFlag[] = ['late', 'stuck']

export function minutesBetween(startIso: string, nowMs: number): number {
  return Math.max(0, Math.floor((nowMs - Date.parse(startIso)) / 60000))
}

export function clockOffsetMs(generatedAt: string, localMs: number): number {
  const server = Date.parse(generatedAt)
  return Number.isNaN(server) ? 0 : server - localMs
}

export function liveCard(card: BoardCard, nowMs: number, thresholds: BoardThresholds): BoardCard {
  const age = minutesBetween(card.placed_at, nowMs)
  const inStatus = minutesBetween(card.status_since, nowMs)
  const flags: BoardFlag[] = []
  if (age > thresholds.late_minutes) flags.push('late')
  if (stuckStatuses.includes(card.status) && inStatus > thresholds.stuck_minutes) flags.push('stuck')
  flags.push(...card.flags.filter((flag) => !timeFlags.includes(flag)))
  return { ...card, age_minutes: age, status_minutes: inStatus, flags }
}

export function storeDate(nowMs: number): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: storeTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(nowMs))
}
