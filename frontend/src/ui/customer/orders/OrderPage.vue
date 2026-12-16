<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import type { OrderItem } from '../../../core/api/orders'
import { localName } from '../../../core/domain/catalog'
import { formatMoney } from '../../../core/domain/money'
import { formatQty } from '../../../core/domain/quantity'
import { unitKey } from '../../../core/domain/cart'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCheckoutStore } from '../../../core/stores/checkout'
import { useClickPayStore } from '../../../core/stores/clickPay'
import { usePaymePayStore } from '../../../core/stores/paymePay'
import { useOrdersStore } from '../../../core/stores/orders'
import { createVisiblePoller, isTerminal, pollIntervalMs, type VisiblePoller } from '../../../core/domain/orderTracking'
import OrderTracking from './OrderTracking.vue'
import ReorderAction from '../buyAgain/ReorderAction.vue'
import CountdownText from '../../base/CountdownText.vue'
import { groupSubstitutes } from '../../../core/domain/substitution'
import { cancelReasonMax, cancelReasonValid, customerCanCancel } from '../../../core/domain/orderCancel'
import { telLink } from '../../../core/domain/adminOrders'
import { useSessionStore } from '../../../core/stores/session'
import ChatThread from '../../chat/ChatThread.vue'
import { useFriendlyDate } from '../../base/friendlyDate'

const { t, locale } = useI18n()
const route = useRoute()
const orders = useOrdersStore()
const checkout = useCheckoutStore()
const session = useSessionStore()
const id = computed(() => String(route.params.id ?? ''))
const order = computed(() => (orders.current?.id === id.value ? orders.current : null))
const approvals = computed(() => (order.value?.status === 'awaiting_customer' ? order.value.items : []).filter((item) => item.weight_approval === 'pending' && item.request && item.request.kind !== 'substitute'))
const substituteAsks = computed(() => (order.value?.items ?? []).filter((item) => item.status === 'pending' && item.request?.kind === 'substitute' && item.request.substitute))
const grouped = computed(() => groupSubstitutes(order.value?.items ?? []))
const friendly = useFriendlyDate()
const finished = computed(() => order.value !== null && isTerminal(order.value.status))
const summary = computed(() => (order.value ? t('orders.summaryLine', { date: friendly(order.value.placed_at), items: t('orders.itemCount', { n: grouped.value.length }), total: formatMoney(order.value.total, t('money.unit')) }) : ''))
function subName(item: OrderItem): string {
  const sub = item.request?.substitute
  if (!sub) return ''
  return locale.value === 'ru' ? sub.name_ru : sub.name_uz
}
function subLine(item: OrderItem): string {
  const sub = item.request?.substitute
  if (!sub) return ''
  return t('orders.substitute.qtyPrice', { qty: formatQty(sub.qty, t(unitKey(sub.unit))), price: formatMoney(sub.price, t('money.unit')) })
}
function unitOf(item: OrderItem): string {
  return t(unitKey(item.unit))
}
const transferCard = computed(() => checkout.options?.transfer_card ?? null)
const clickPay = useClickPayStore()
const clickErrorText = computed(() => (clickPay.errorCode === 'payment.click_unavailable' || clickPay.errorCode === 'impersonation.blocked' ? translateErrorCode(t, clickPay.errorCode) : t('click.openError')))
const clickDue = computed(() => (order.value && order.value.payment_method === 'click' && order.value.status !== 'cancelled' && (order.value.amount_due ?? 0) > 0 ? order.value.amount_due ?? 0 : 0))
const paymePay = usePaymePayStore()
const paymeErrorText = computed(() => (paymePay.errorCode === 'payment.payme_unavailable' || paymePay.errorCode === 'impersonation.blocked' ? translateErrorCode(t, paymePay.errorCode) : t('payme.openError')))
const paymeDue = computed(() => (order.value && order.value.payment_method === 'payme' && order.value.status !== 'cancelled' && (order.value.amount_due ?? 0) > 0 ? order.value.amount_due ?? 0 : 0))

function itemLine(item: OrderItem): string {
  return t('orders.qtyPrice', { qty: formatQty(item.picked_qty ?? item.requested_qty, t(unitKey(item.unit))), price: formatMoney(item.unit_price, t('money.unit')) })
}

const sheetOpen = ref(false)
const cancelReason = ref('')
const cancelDone = ref(false)
const reasonInput = ref<HTMLTextAreaElement | null>(null)
const cancelTrigger = ref<{ $el?: HTMLElement } | null>(null)
const canCancel = computed(() => order.value !== null && session.impersonator === null && customerCanCancel(order.value.status))
const storePhone = computed(() => checkout.options?.store_phone ?? null)
const sheet = ref<HTMLElement | null>(null)
const resultMessage = ref<HTMLElement | null>(null)

function trapFocus(event: KeyboardEvent) {
  const root = sheet.value
  if (!root || event.key !== 'Tab') return
  const focusables = Array.from(root.querySelectorAll<HTMLElement>('textarea, button:not([disabled]), [href], input')).filter((element) => !element.hasAttribute('disabled'))
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  if (!first || !last) return
  const active = document.activeElement
  if (event.shiftKey && (active === first || !root.contains(active))) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (active === last || !root.contains(active))) {
    event.preventDefault()
    first.focus()
  }
}
const reasonOk = computed(() => cancelReasonValid(cancelReason.value))
const chatOpen = ref(false)
const chatTrigger = ref<HTMLElement | null>(null)
const chatClose = ref<{ $el?: HTMLElement } | null>(null)
const unread = computed(() => (chatOpen.value ? 0 : order.value?.unread_messages ?? 0))

async function openChat() {
  chatOpen.value = true
  orders.markMessagesRead(id.value)
  await nextTick()
  chatClose.value?.$el?.focus()
}

async function closeChat() {
  chatOpen.value = false
  await nextTick()
  chatTrigger.value?.focus()
}

async function openSheet() {
  orders.clearCancelError()
  cancelDone.value = false
  cancelReason.value = ''
  sheetOpen.value = true
  await nextTick()
  reasonInput.value?.focus()
}

async function closeSheet() {
  if (orders.cancelling) return
  sheetOpen.value = false
  await nextTick()
  cancelTrigger.value?.$el?.focus()
}

async function confirmCancel() {
  if (!reasonOk.value || orders.cancelling) return
  const ok = await orders.cancel(cancelReason.value)
  sheetOpen.value = false
  cancelDone.value = ok
  await nextTick()
  resultMessage.value?.focus()
}

let poller: VisiblePoller | null = null

function startTracking(orderId: string) {
  poller?.stop()
  poller = createVisiblePoller({ intervalMs: pollIntervalMs, tick: () => orders.checkStatus(orderId), source: document })
  poller.start()
}

watch(id, (value) => {
  chatOpen.value = false
  void orders.loadOne(value)
  if (poller) startTracking(value)
}, { immediate: true })
function reloadWhenVisible() {
  if (document.visibilityState === 'visible' && orders.currentState === 'ready') void orders.loadOne(id.value)
}

onMounted(() => {
  startTracking(id.value)
  document.addEventListener('visibilitychange', reloadWhenVisible)
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', reloadWhenVisible)
  poller?.stop()
  poller = null
})
watch(order, (value) => {
  if (value && checkout.state === 'idle') void checkout.load()
}, { immediate: true })
watch(() => orders.cancelError, (code) => {
  if (code && checkout.state === 'idle') void checkout.load()
})
</script>

<template>
  <q-page class="order">
    <p v-if="orders.currentState === 'loading' || orders.currentState === 'idle'" class="order__status" role="status" data-test="order-loading">
      <q-spinner size="20px" />
      <span>{{ t('orders.loading') }}</span>
    </p>
    <div v-else-if="orders.currentState === 'error' || !order" class="order__status order__status--error" role="alert" data-test="order-error">
      <span>{{ translateErrorCode(t, orders.currentError ?? 'unknown') }}</span>
      <AppButton variant="secondary" :label="t('orders.retry')" data-test="order-retry" @click="orders.loadOne(id)" />
    </div>
    <template v-else>
      <header class="order__head">
        <div class="order__head-text">
          <h1 class="order__title" data-test="order-number">{{ t('orders.number', { number: order.number }) }}</h1>
          <p class="order__summary" data-test="order-summary">{{ summary }}</p>
        </div>
        <a v-if="storePhone" class="order__icon-btn" :href="telLink(storePhone)" :aria-label="t('chat.call')" data-test="order-call">
          <q-icon name="o_call" size="24px" />
        </a>
      </header>
      <OrderTracking :order="order" />
      <div v-if="finished" class="order__again" data-test="order-reorder-primary">
        <ReorderAction :order-id="order.id" block variant="primary" />
      </div>
      <section v-for="item in approvals" :key="item.request?.id" class="order__approval" role="region" :aria-label="t('orders.approval.title')" data-test="order-approval">
        <h2 class="order__approval-title"><q-icon name="o_scale" size="22px" />{{ t('orders.approval.title') }}</h2>
        <span class="order__name">{{ localName(item, locale) }}</span>
        <span data-test="approval-requested">{{ t('orders.approval.requested', { qty: formatQty(item.requested_qty, unitOf(item)) }) }}</span>
        <span class="order__approval-proposed" data-test="approval-proposed">{{ t('orders.approval.proposed', { qty: formatQty(item.request?.proposed_qty ?? item.requested_qty, unitOf(item)) }) }}</span>
        <div class="order__line" data-test="approval-price"><span>{{ t('orders.approval.newPrice') }}</span><MoneyText :amount="item.request?.proposed_line_total ?? item.line_total" size="md" /></div>
        <div class="order__approval-actions">
          <AppButton variant="secondary" size="lg" :disabled="orders.answeringId !== null" :label="t('orders.approval.reject')" data-test="approval-reject" @click="item.request && orders.answer(item.request.id, 'reject')" />
          <AppButton size="lg" block :disabled="orders.answeringId !== null" :label="orders.answeringId === item.request?.id ? t('orders.approval.sending') : t('orders.approval.approve')" data-test="approval-approve" @click="item.request && orders.answer(item.request.id, 'approve')" />
        </div>
      </section>
      <section v-for="item in substituteAsks" :key="item.request?.id" class="order__approval" role="region" :aria-label="t('orders.substitute.title')" data-test="order-substitute">
        <h2 class="order__approval-title"><q-icon name="o_swap_horiz" size="22px" />{{ t('orders.substitute.title') }}</h2>
        <span data-test="substitute-original">{{ t('orders.substitute.original', { name: localName(item, locale) }) }}</span>
        <span class="order__approval-proposed" data-test="substitute-offer">{{ t('orders.substitute.offer', { name: subName(item) }) }}</span>
        <span data-test="substitute-qty">{{ subLine(item) }}</span>
        <div class="order__line" data-test="substitute-price"><span>{{ t('orders.approval.newPrice') }}</span><MoneyText :amount="item.request?.proposed_line_total ?? 0" size="md" /></div>
        <CountdownText v-if="item.request?.expires_at" :expires-at="item.request.expires_at" text-key="orders.substitute.timeLeft" />
        <div class="order__approval-actions">
          <AppButton variant="secondary" size="lg" :disabled="orders.answeringId !== null" :label="t('orders.substitute.reject')" data-test="substitute-reject" @click="item.request && orders.answer(item.request.id, 'reject')" />
          <AppButton size="lg" block :disabled="orders.answeringId !== null" :label="orders.answeringId === item.request?.id ? t('orders.approval.sending') : t('orders.substitute.approve')" data-test="substitute-approve" @click="item.request && orders.answer(item.request.id, 'approve')" />
        </div>
      </section>
      <p v-if="orders.answerError" class="order__status order__status--error" role="alert" data-test="approval-error">{{ translateErrorCode(t, orders.answerError) }}</p>
      <a v-if="order.delivery_provider === 'yandex' && order.tracking_url" :href="order.tracking_url" target="_blank" rel="noopener noreferrer" class="order__track" data-test="order-yandex-track">
        <q-icon name="o_location_on" size="22px" />
        <span class="order__track-text">
          <span class="order__track-title">{{ t('yandex.track') }}</span>
          <span class="order__track-hint">{{ t('yandex.trackHint') }}</span>
        </span>
        <q-icon name="o_open_in_new" size="20px" />
      </a>
      <ul class="order__items" data-test="order-items">
        <li v-for="entry in grouped" :key="entry.item.product_id" class="order__item" data-test="order-item" :data-status="entry.item.status">
          <span class="order__name">{{ localName(entry.item, locale) }}</span>
          <span v-if="entry.item.status === 'out'" class="order__flag" data-test="item-out"><q-icon name="o_remove_shopping_cart" size="16px" />{{ t('orders.substitute.out') }}</span>
          <span v-else-if="entry.item.status === 'substituted'" class="order__flag" data-test="item-substituted"><q-icon name="o_swap_horiz" size="16px" />{{ t('orders.substitute.substituted') }}</span>
          <span v-else class="order__meta">{{ itemLine(entry.item) }}</span>
          <MoneyText :amount="entry.item.line_total" size="sm" />
          <div v-if="entry.substitute" class="order__sub" data-test="item-substitute">
            <span class="order__meta">{{ t('orders.substitute.insteadOf') }}</span>
            <span class="order__name">{{ localName(entry.substitute, locale) }}</span>
            <span class="order__meta">{{ itemLine(entry.substitute) }}</span>
            <MoneyText :amount="entry.substitute.line_total" size="sm" />
          </div>
        </li>
      </ul>
      <section class="order__totals">
        <div v-if="order.original_subtotal !== undefined && order.original_subtotal !== order.subtotal" class="order__line order__line--muted" data-test="order-original"><span>{{ t('orders.originalSubtotal') }}</span><MoneyText :amount="order.original_subtotal" size="md" /></div>
        <div class="order__line" data-test="order-subtotal"><span>{{ t('orders.subtotal') }}</span><MoneyText :amount="order.subtotal" size="md" /></div>
        <div class="order__line" data-test="order-fee"><span>{{ t('orders.fee') }}</span><MoneyText :amount="order.delivery_fee" size="md" /></div>
        <div class="order__line order__line--total" data-test="order-total"><span>{{ t('orders.total') }}</span><MoneyText :amount="order.total" size="lg" /></div>
      </section>
      <section class="order__row" data-test="order-address">
        <q-icon name="o_place" size="22px" class="order__row-icon" />
        <span class="order__sr">{{ t('orders.address') }}</span>
        <span class="order__row-text">{{ t('checkout.addressLine', { landmark: order.address.landmark, phone: order.address.phone }) }}</span>
      </section>
      <section class="order__block" data-test="order-payment">
        <div class="order__row">
          <q-icon name="o_payments" size="22px" class="order__row-icon" />
          <span class="order__sr">{{ t('orders.payment') }}</span>
          <span class="order__row-text" data-test="order-payment-method">{{ t(`checkout.method.${order.payment_method}`) }}</span>
        </div>
        <template v-if="clickDue > 0">
          <span data-test="order-click-due">{{ t('click.due', { amount: formatMoney(clickDue, t('money.unit')) }) }}</span>
          <AppButton size="lg" block icon="o_payments" :loading="clickPay.pendingId === order.id" :disabled="clickPay.pendingId !== null" :label="clickPay.pendingId === order.id ? t('click.opening') : t('click.pay')" data-test="order-click-pay" @click="clickPay.pay(order.id)" />
          <p v-if="clickPay.errorCode" class="order__status order__status--error" role="alert" data-test="order-click-error"><q-icon name="o_error" size="20px" /><span>{{ clickErrorText }}</span></p>
        </template>
        <template v-if="paymeDue > 0">
          <span data-test="order-payme-due">{{ t('payme.due', { amount: formatMoney(paymeDue, t('money.unit')) }) }}</span>
          <AppButton size="lg" block icon="o_payments" :loading="paymePay.pendingId === order.id" :disabled="paymePay.pendingId !== null" :label="paymePay.pendingId === order.id ? t('payme.opening') : t('payme.pay')" data-test="order-payme-pay" @click="paymePay.pay(order.id)" />
          <p v-if="paymePay.errorCode" class="order__status order__status--error" role="alert" data-test="order-payme-error"><q-icon name="o_error" size="20px" /><span>{{ paymeErrorText }}</span></p>
        </template>
        <span v-if="order.payment_method === 'transfer' && transferCard" class="order__transfer" data-test="order-transfer">{{ t('orders.transferInfo', { card: transferCard }) }}</span>
      </section>
      <p v-if="cancelDone && order.status === 'cancelled'" ref="resultMessage" tabindex="-1" class="order__status order__status--ok" role="status" data-test="cancel-done"><q-icon name="o_check_circle" size="20px" /><span>{{ t('orders.cancel.done') }}</span></p>
      <div v-if="orders.cancelError" ref="resultMessage" tabindex="-1" class="order__status order__status--error" role="alert" data-test="cancel-error">
        <q-icon name="o_error" size="20px" />
        <span data-test="cancel-error-text">{{ translateErrorCode(t, orders.cancelError) }}</span>
        <a v-if="storePhone && orders.cancelError === 'order.cannot_cancel'" class="order__call" :href="telLink(storePhone)" data-test="cancel-call">{{ t('orders.cancel.call', { phone: storePhone }) }}</a>
      </div>
      <footer v-if="!finished" class="order__footer" data-test="order-footer">
        <ReorderAction :order-id="order.id" variant="quiet" />
        <AppButton v-if="canCancel" ref="cancelTrigger" class="order__cancel" variant="quiet" icon="o_cancel" :label="t('orders.cancel.open')" :disabled="orders.cancelling" data-test="cancel-open" @click="openSheet()" />
      </footer>
      <button ref="chatTrigger" type="button" class="order__fab" :aria-label="t('chat.open')" data-test="order-chat-open" @click="openChat()">
        <q-icon name="o_chat" size="24px" />
        <span v-if="unread > 0" class="order__badge" :aria-label="t('chat.unread', { n: unread })" data-test="order-chat-unread">{{ unread }}</span>
      </button>
      <div v-if="sheetOpen" class="order__scrim" data-test="cancel-scrim" @click.self="closeSheet()">
        <div ref="sheet" class="order__sheet" role="dialog" aria-modal="true" aria-labelledby="cancel-title" aria-describedby="cancel-hint" data-test="cancel-sheet" @keydown.esc="closeSheet()" @keydown="trapFocus">
          <h2 id="cancel-title" class="order__sheet-title">{{ t('orders.cancel.title') }}</h2>
          <p id="cancel-hint" class="order__meta">{{ t('orders.cancel.hint') }}</p>
          <label class="order__field">
            <span>{{ t('orders.cancel.reasonLabel') }}</span>
            <textarea ref="reasonInput" v-model="cancelReason" rows="3" :aria-invalid="!reasonOk" data-test="cancel-reason" @keydown.enter.ctrl.prevent="confirmCancel()" />
            <small :class="['order__count', { 'order__count--over': !reasonOk }]" data-test="cancel-count">{{ t('orders.cancel.reasonCount', { n: cancelReason.trim().length, max: cancelReasonMax }) }}</small>
            <small v-if="!reasonOk" class="order__status--error" role="alert" data-test="cancel-reason-error">{{ t('errors.order.reason_invalid') }}</small>
          </label>
          <div class="order__approval-actions">
            <AppButton variant="secondary" size="lg" :disabled="orders.cancelling" :label="t('orders.cancel.no')" data-test="cancel-no" @click="closeSheet()" />
            <AppButton variant="danger" size="lg" block :disabled="!reasonOk || orders.cancelling" :label="orders.cancelling ? t('orders.cancel.sending') : t('orders.cancel.yes')" data-test="cancel-yes" @click="confirmCancel()" />
          </div>
        </div>
      </div>
      <div v-if="chatOpen" class="order__chat" role="dialog" aria-modal="true" aria-labelledby="chat-title" data-test="order-chat" @keydown.esc="closeChat()">
        <header class="order__chat-head">
          <h2 id="chat-title" class="order__sheet-title">{{ t('chat.title') }}</h2>
          <AppButton ref="chatClose" variant="secondary" size="lg" icon="o_close" :label="t('chat.close')" data-test="order-chat-close" @click="closeChat()" />
        </header>
        <ChatThread :order-id="order.id" side="customer" />
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.order__track { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); text-decoration: none; }
.order__track-text { display: flex; flex-direction: column; flex: 1; min-width: 0; }
.order__track-title { font-weight: 700; }
.order__track-hint { font-size: var(--text-sm); color: var(--ink-2); }
.order { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4) var(--space-4) calc(var(--touch-lg) + var(--space-8)); }
.order__head { display: flex; align-items: flex-start; gap: var(--space-3); }
.order__head-text { display: flex; flex-direction: column; gap: var(--space-1); flex: 1; min-width: 0; }
.order__summary { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.order__icon-btn { display: inline-flex; align-items: center; justify-content: center; flex: none; width: var(--touch); height: var(--touch); border-radius: var(--radius-pill); background: var(--primary-tint); color: var(--primary); text-decoration: none; }
.order__icon-btn:focus-visible, .order__fab:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.order__row { display: flex; align-items: flex-start; gap: var(--space-3); }
.order__row-icon { flex: none; color: var(--ink-2); }
.order__row-text { min-width: 0; overflow-wrap: anywhere; }
.order__sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.order__footer { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); margin-top: var(--space-2); padding-top: var(--space-2); border-top: 1px solid var(--line); }
.order__footer :deep(.app-button) { justify-content: flex-start; padding: 0; font-size: var(--text-md); font-weight: 600; }
.order__footer .order__cancel:not(:disabled) { color: var(--danger); }
.order__fab { position: fixed; right: calc(var(--space-4) + env(safe-area-inset-right, 0px)); bottom: calc(var(--bottom-nav-offset, 0px) + var(--space-4)); z-index: 10; display: inline-flex; align-items: center; justify-content: center; width: var(--touch-lg); height: var(--touch-lg); padding: 0; border: 0; border-radius: var(--radius-pill); background: var(--primary); color: var(--ink-inverse); box-shadow: var(--shadow-2); cursor: pointer; }
.order__fab:active { background: var(--primary-press); }
.order__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.order__status--error { color: var(--danger); }
.order__title { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 32px; }
.order__items { display: flex; flex-direction: column; margin: 0; padding: 0 var(--space-3); list-style: none; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.order__item { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); padding: var(--space-2) 0; border-bottom: 1px solid var(--line); }
.order__item:last-child { border-bottom: 0; }
.order__name { font-weight: 600; }
.order__meta { grid-column: 1; font-size: var(--text-sm); color: var(--ink-2); }
.order__totals { display: flex; flex-direction: column; gap: var(--space-2); }
.order__line { display: flex; align-items: center; justify-content: space-between; font-weight: 600; }
.order__line--total { font-weight: 700; }
.order__block { display: flex; flex-direction: column; gap: var(--space-1); }
.order__approval { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); background: var(--attention-tint); border: 1px solid var(--attention); border-radius: var(--radius-lg); }
.order__approval-title { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-lg); font-weight: 700; }
.order__approval-proposed { font-weight: 700; }
.order__approval-actions { display: flex; gap: var(--space-3); }
.order__flag { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); }
.order__sub { display: flex; flex-direction: column; gap: var(--space-1); padding-left: var(--space-3); border-left: 2px solid var(--line-strong); }
.order__line--muted { color: var(--ink-2); }
.order__transfer { font-weight: 600; }
.order__status--ok { color: var(--primary); }
.order__call { display: inline-flex; align-items: center; min-height: var(--touch); font-weight: 700; color: var(--primary); }
.order__scrim { position: fixed; inset: 0; z-index: 2000; display: flex; align-items: flex-end; background: color-mix(in srgb, var(--ink) 40%, transparent); }
.order__sheet { display: flex; flex-direction: column; gap: var(--space-3); width: 100%; padding: var(--space-4); background: var(--surface); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.order__sheet-title { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.order__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order__count { color: var(--ink-2); font-weight: 400; }
.order__badge { position: absolute; top: -6px; right: -6px; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box; min-width: 24px; height: 24px; padding: 0 var(--space-1); border: 2px solid var(--surface); border-radius: var(--radius-pill); background: var(--attention); color: var(--ink-inverse); font-size: var(--text-sm); font-weight: 800; }
.order__chat { position: fixed; inset: 0; z-index: 2000; display: flex; flex-direction: column; background: var(--surface); }
.order__chat-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--line); }
.order__count--over { color: var(--danger); }
@media (max-width: 599px) {
  .order { gap: var(--space-2); padding: var(--space-3) var(--space-4) calc(var(--touch-lg) + var(--space-8)); }
  .order__title { font-size: var(--text-xl); line-height: 28px; }
}
</style>
