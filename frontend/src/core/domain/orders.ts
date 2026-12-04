import type { CheckoutOptions, Order, OrderStatus, PaymentMethod, PlaceOrderInput, SubstitutionPolicy } from '../api/orders'
import type { FieldErrors } from '../api/types'
import { storeTimeZone } from './audit'

export type StatusToneName = 'done' | 'info' | 'attention' | 'danger' | 'neutral'

export const substitutionPolicies: SubstitutionPolicy[] = ['call_me', 'best_match', 'no_substitute']

const statusLook: Record<OrderStatus, { tone: StatusToneName; icon: string }> = {
  draft: { tone: 'neutral', icon: 'o_edit_note' },
  confirmed: { tone: 'info', icon: 'o_check_circle' },
  picking: { tone: 'info', icon: 'o_shopping_basket' },
  awaiting_customer: { tone: 'attention', icon: 'o_call' },
  packed: { tone: 'info', icon: 'o_inventory_2' },
  out_for_delivery: { tone: 'info', icon: 'o_local_shipping' },
  delivery_failed: { tone: 'danger', icon: 'o_error_outline' },
  delivered: { tone: 'done', icon: 'o_task_alt' },
  cancelled: { tone: 'neutral', icon: 'o_block' }
}

export function orderStatusLook(status: OrderStatus): { tone: StatusToneName; icon: string; key: string } {
  return { ...(statusLook[status] ?? statusLook.draft), key: `orders.status.${status}` }
}

export function paymentMethodsOf(options: CheckoutOptions | null): PaymentMethod[] {
  if (!options) return ['cash']
  return options.payment_methods.filter((method) => method === 'cash' || (method === 'transfer' && !!options.transfer_card) || (method === 'click' && options.click_available === true) || (method === 'payme' && options.payme_available === true))
}

export interface CheckoutForm {
  addressId: string | null
  substitution: SubstitutionPolicy
  payment: PaymentMethod
  note: string
}

export function defaultForm(): CheckoutForm {
  return { addressId: null, substitution: 'call_me', payment: 'cash', note: '' }
}

export function placePayload(form: CheckoutForm, clientId: string, expectedTotal: number | null): PlaceOrderInput | null {
  if (!form.addressId) return null
  const note = form.note.trim()
  return {
    client_id: clientId,
    address_id: form.addressId,
    substitution_policy: form.substitution,
    payment_method: form.payment,
    ...(note ? { note } : {}),
    ...(expectedTotal === null ? {} : { expected_total: expectedTotal })
  }
}

export interface NewTotals {
  subtotal: number
  delivery_fee: number
  total: number
}

export function newTotalsOf(fields: FieldErrors | null): NewTotals | null {
  if (!fields) return null
  const subtotal = Number(fields.subtotal)
  const fee = Number(fields.delivery_fee)
  const total = Number(fields.total)
  if (![subtotal, fee, total].every(Number.isFinite)) return null
  return { subtotal, delivery_fee: fee, total }
}

export function problemLinesOf(fields: FieldErrors | null): string[] {
  if (!fields) return []
  return Object.entries(fields).filter(([, value]) => value === 'unavailable' || value === 'insufficient').map(([key]) => key)
}

export type CheckoutAction = 'cart' | 'address' | 'confirm_total' | 'none'

export function actionFor(code: string): CheckoutAction {
  if (code === 'order.lines_unavailable' || code === 'order.insufficient_stock' || code === 'order.cart_empty') return 'cart'
  if (code === 'order.outside_zones' || code === 'address.not_found') return 'address'
  if (code === 'order.total_changed') return 'confirm_total'
  return 'none'
}

const dateLocales: Record<string, string> = { uz: 'uz-Latn-UZ', ru: 'ru-RU', en: 'en-GB' }

export function formatOrderDate(iso: string, locale: string, timeZone: string = storeTimeZone): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat(dateLocales[locale] ?? 'en-GB', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false, timeZone }).format(date)
}

export function orderingEnabledOf(options: CheckoutOptions | null): boolean {
  return options?.ordering_enabled !== false
}

export function belowMinimum(subtotal: number, options: CheckoutOptions | null): boolean {
  return !!options && options.min_total > 0 && subtotal < options.min_total
}

function signatureOf(pairs: { id: string; qty: string }[]): string {
  return pairs.map(({ id, qty }) => `${id}=${Number(qty)}`).sort().join('|')
}

export function cartSignature(lines: { product_id: string; qty: string; flag?: string | null }[]): string {
  return signatureOf(lines.filter((line) => !line.flag).map((line) => ({ id: line.product_id, qty: line.qty })))
}

export function orderSignature(order: Order): string {
  return signatureOf(order.items.map((item) => ({ id: item.product_id, qty: item.requested_qty })))
}
