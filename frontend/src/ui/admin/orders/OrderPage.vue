<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { QPage } from 'quasar'
import { adminOrderStatuses, type AdminOrderItem, type AdminOrderStatus, type OrderEventKind, type OrderTimelineEvent } from '../../../core/api/adminOrders'
import { eventLabelKey, hasAddress, hasMapPoint, mapLink, needsReason, notificationLook, overrideTargets, reasonMax, reasonMin, reasonValid, telLink } from '../../../core/domain/adminOrders'
import { formatOrderDate, orderStatusLook } from '../../../core/domain/orders'
import { qtyText, showsUnit } from '../../../core/domain/stockOverview'
import { errorKey } from '../../../core/i18n/errors'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import AppCard from '../../base/AppCard.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import OrderDelivery from './OrderDelivery.vue'
import OrderPayments from './OrderPayments.vue'
import { cancelledByOverride, hasReturned } from '../../../core/domain/orderCancel'
import OrderRefund from './OrderRefund.vue'
import OrderChatButton from '../../chat/OrderChatButton.vue'
import PickEntryLink from '../../staff/picking/PickEntryLink.vue'

type Panel = { kind: 'event'; event: OrderEventKind } | { kind: 'override' } | null

const { t, te, locale } = useI18n()
const props = defineProps<{ orderId?: string | undefined }>()
const route = useRoute()
const currentId = computed(() => props.orderId ?? (typeof route.params.id === 'string' ? route.params.id : null))
const store = useAdminOrderStore()
const panel = ref<Panel>(null)
const reason = ref('')
const target = ref<AdminOrderStatus | ''>('')

const order = computed(() => store.order)
const approvalNote = ref('')
const approvals = computed(() => (order.value?.items ?? []).filter((item) => item.weight_approval === 'pending' && item.request))
async function answerFor(requestId: string, decision: 'approve' | 'reject') {
  if (await store.answer(requestId, decision, approvalNote.value)) approvalNote.value = ''
}
const look = computed(() => (order.value ? orderStatusLook(order.value.status) : null))
const targets = computed(() => (order.value ? overrideTargets(adminOrderStatuses, order.value.status) : []))
const canConfirm = computed(() => {
  if (store.pending || !panel.value) return false
  if (panel.value.kind === 'override') return target.value !== '' && reasonValid(reason.value)
  return reasonValid(reason.value)
})

function itemName(item: AdminOrderItem): string {
  return locale.value === 'ru' ? item.name_ru || item.name_uz : item.name_uz
}

function qty(value: string | null, item: AdminOrderItem): string {
  if (value === null) return t('adminOrders.none')
  if (!showsUnit(value, item.unit)) return qtyText(value)
  return t('adminOrders.qty', { qty: qtyText(value), unit: t(`stockOverview.units.${item.unit}`) })
}

function itemStatus(status: string): string {
  const key = `adminOrders.itemStatuses.${status}`
  return te(key) ? t(key) : status
}

const lastEvent = computed(() => store.order?.events[0] ?? null)

function statusText(status: string): string {
  return t(`adminOrders.status.${status}`)
}

function moveText(event: OrderTimelineEvent): string {
  if (event.from === null) return t('adminOrders.created', { to: statusText(event.to) })
  return t('adminOrders.transition', { from: statusText(event.from), to: statusText(event.to) })
}

function closePanel() {
  panel.value = null
  reason.value = ''
  target.value = ''
}

async function onEvent(event: OrderEventKind) {
  if (needsReason(event)) {
    panel.value = { kind: 'event', event }
    reason.value = ''
    return
  }
  closePanel()
  await store.transition(event)
}

function openOverride() {
  panel.value = { kind: 'override' }
  reason.value = ''
  target.value = ''
}

async function confirmPanel() {
  const current = panel.value
  if (!current || !canConfirm.value) return
  const ok = current.kind === 'override' ? (target.value ? await store.override(target.value, reason.value) : false) : await store.transition(current.event, reason.value)
  if (ok) closePanel()
}

watch(
  () => currentId.value,
  (id) => {
    closePanel()
    if (id) void store.load(id)
  },
  { immediate: true }
)
</script>

<template>
  <component :is="props.orderId ? 'div' : QPage" class="order-page" :class="{ 'order-page--embedded': props.orderId }">
    <router-link v-if="!props.orderId" :to="{ name: 'admin-orders' }" class="order-page__back" data-test="order-back">{{ t('adminOrders.back') }}</router-link>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="order-page__muted" data-test="order-loading">
      <q-spinner size="20px" />
      <span>{{ t('adminOrders.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error' || !order" class="order-page__error" role="alert" data-test="order-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t(store.errorCode === 'order.not_found' ? 'errors.order.not_found' : 'adminOrders.loadOrderError') }}</span>
      <AppButton v-if="currentId" variant="secondary" :label="t('adminOrders.retry')" @click="store.load(currentId)" />
    </div>
    <template v-else>
      <AdminPageHeader :title="t('adminOrders.orderTitle', { number: order.number })" :intro="t('adminOrders.placedAt', { time: formatOrderDate(order.placed_at, locale) })">
        <template #action>
          <StatusPill v-if="look" :tone="look.tone" :icon="look.icon" :label="statusText(order.status)" live data-test="order-status" />
        </template>
      </AdminPageHeader>

      <section class="order-page__actions" data-test="order-actions">
        <PickEntryLink class="order-page__entry" :order-id="order.id" :status="order.status" :from="props.orderId ? 'operations' : 'admin'" />
        <h2 class="order-page__h2">{{ t('adminOrders.actions') }}</h2>
        <div class="order-page__buttons">
          <AppButton
            v-for="event in order.allowed_events"
            :key="event"
            :variant="event === 'cancel' ? 'danger' : 'secondary'"
            :label="t(eventLabelKey(event))"
            :disabled="store.pending && store.pendingAction !== event"
            :loading="store.pendingAction === event && panel === null"
            :data-test="`order-event-${event}`"
            @click="onEvent(event)"
          />
          <AppButton variant="quiet" icon="o_edit" :label="t('adminOrders.override')" :disabled="store.pending" data-test="order-override" @click="openOverride()" />
          <OrderChatButton :order-id="order.id" :order-number="order.number" :customer-name="order.customer.name" />
        </div>
        <p v-if="order.allowed_events.length === 0" class="order-page__muted" data-test="order-no-actions">{{ t('adminOrders.noActions') }}</p>

        <form v-if="panel" class="order-page__panel" data-test="order-panel" @submit.prevent="confirmPanel()">
          <h3 class="order-page__h3">{{ panel.kind === 'override' ? t('adminOrders.overridePanel') : t('adminOrders.cancelPanel') }}</h3>
          <p class="order-page__muted">{{ panel.kind === 'override' ? t('adminOrders.overrideHint') : t('adminOrders.cancelHint') }}</p>
          <label v-if="panel.kind === 'override'" class="order-page__field">
            <span>{{ t('adminOrders.newStatus') }}</span>
            <select v-model="target" data-test="override-status">
              <option value="">{{ t('adminOrders.choose') }}</option>
              <option v-for="status in targets" :key="status" :value="status">{{ statusText(status) }}</option>
            </select>
          </label>
          <label class="order-page__field">
            <span>{{ t('adminOrders.reason') }}</span>
            <textarea v-model="reason" rows="3" :maxlength="reasonMax" data-test="panel-reason" />
            <small class="order-page__muted">{{ t('adminOrders.reasonHint', { min: reasonMin, max: reasonMax }) }}</small>
          </label>
          <div class="order-page__buttons">
            <AppButton type="submit" :variant="panel.kind === 'override' ? 'primary' : 'danger'" :label="t('adminOrders.confirm')" :disabled="!canConfirm" :loading="store.pending" data-test="panel-confirm" />
            <AppButton variant="quiet" :label="t('adminOrders.close')" :disabled="store.pending" data-test="panel-close" data-panel-dismiss @click="closePanel()" />
          </div>
        </form>

        <p v-if="store.actionErrorCode" class="order-page__error" role="alert" data-test="order-action-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t(errorKey(store.actionErrorCode)) }}</span>
        </p>
        <p v-else-if="store.actionDone" class="order-page__ok" role="status" data-test="order-action-done">
          <q-icon name="o_check_circle" size="20px" />
          <span>{{ t('adminOrders.done') }}</span>
        </p>
      </section>

      <OrderRefund />

      <AppCard v-if="order.status === 'cancelled'" :title="t('adminOrders.cancelInfo.title')" data-test="order-cancel-info">
        <p v-if="order.cancelled_at" class="order-page__muted" data-test="order-cancelled-at">{{ t('adminOrders.cancelInfo.at', { time: formatOrderDate(order.cancelled_at, locale) }) }}</p>
        <p class="order-page__line" data-test="order-cancel-reason">{{ order.cancel_reason ? t('adminOrders.cancelInfo.reason', { reason: order.cancel_reason }) : cancelledByOverride(order) ? t('adminOrders.cancelInfo.overridden') : t('adminOrders.cancelInfo.noReason') }}</p>
      </AppCard>

      <div class="order-page__grid">
        <AppCard :title="t('adminOrders.customerCard')" data-test="order-customer">
          <p class="order-page__strong">{{ order.customer.name ?? t('adminOrders.noName') }}</p>
          <a v-if="order.customer.phone" class="order-page__link" :href="telLink(order.customer.phone)" data-test="order-phone">
            <q-icon name="o_call" size="20px" />
            <span>{{ t('adminOrders.call', { phone: order.customer.phone }) }}</span>
          </a>
        </AppCard>

        <AppCard :title="t('adminOrders.addressCard')" data-test="order-address">
          <template v-if="hasAddress(order.address)">
            <p v-if="order.address.landmark" class="order-page__strong">{{ order.address.landmark }}</p>
            <p v-if="order.address.street" class="order-page__line">{{ order.address.street }}</p>
            <p v-if="order.address.house" class="order-page__line">{{ order.address.house }}</p>
            <p v-if="order.delivery_zone_name" class="order-page__muted">{{ t('adminOrders.zone', { zone: order.delivery_zone_name }) }}</p>
            <a v-if="hasMapPoint(order.address)" class="order-page__link" :href="mapLink(order.address.lat, order.address.lng)" target="_blank" rel="noopener" data-test="order-map">
              <q-icon name="o_map" size="20px" />
              <span>{{ t('adminOrders.openMap') }}</span>
            </a>
          </template>
          <p v-else class="order-page__muted">{{ t('adminOrders.noAddress') }}</p>
        </AppCard>

        <AppCard :title="t('adminOrders.paymentCard')" data-test="order-payment">
          <p class="order-page__line">{{ t('adminOrders.payment', { method: t(`adminOrders.paymentMethods.${order.payment_method}`), status: t(`adminOrders.paymentStatuses.${order.payment_status}`) }) }}</p>
          <dl class="order-page__totals">
            <dt>{{ t('adminOrders.subtotal') }}</dt><dd><MoneyText :amount="order.subtotal" /></dd>
            <dt>{{ t('adminOrders.deliveryFee') }}</dt><dd><MoneyText :amount="order.delivery_fee" /></dd>
            <dt class="order-page__strong">{{ t('adminOrders.total') }}</dt><dd><MoneyText :amount="order.total" size="lg" data-test="order-total" /></dd>
          </dl>
        </AppCard>

        <AppCard v-if="order.packing" :title="t('adminOrders.packing.title')" data-test="order-packing">
          <p v-if="order.packing.bag_count" class="order-page__line" data-test="order-packing-bags">{{ t('adminOrders.packing.bags', { n: order.packing.bag_count }) }}</p>
          <p v-if="order.packing.packer_name" class="order-page__line" data-test="order-packing-by">{{ t('adminOrders.packing.packedBy', { name: order.packing.packer_name }) }}</p>
          <p v-if="order.packing.packed_at" class="order-page__muted" data-test="order-packing-at">{{ t('adminOrders.packing.packedAt', { time: formatOrderDate(order.packing.packed_at, locale) }) }}</p>
          <router-link class="order-page__link" :to="{ name: 'staff-pick-slip', params: { id: order.id }, query: { from: props.orderId ? 'operations' : 'admin' } }" data-test="order-packing-slip">{{ t('adminOrders.packing.slip') }}</router-link>
        </AppCard>

        <OrderDelivery :key="order.id" />
        <OrderPayments :key="`pay-${order.id}`" />
        <AppCard v-if="order.note" :title="t('adminOrders.noteCard')" data-test="order-note">
          <p class="order-page__line">{{ order.note }}</p>
        </AppCard>
      </div>

      <AppCard v-if="approvals.length > 0" :title="t('adminOrders.approvals.title')" data-test="order-approvals">
        <div v-for="item in approvals" :key="item.request?.id" class="order-page__approval" data-test="order-approval">
          <strong>{{ itemName(item) }}</strong>
          <span data-test="approval-line">{{ t('adminOrders.approvals.line', { requested: qty(item.requested_qty, item), proposed: qty(item.request?.proposed_qty ?? null, item) }) }}</span>
          <MoneyText :amount="item.request?.proposed_line_total ?? item.line_total" size="md" />
          <div class="order-page__buttons">
            <AppButton variant="secondary" :disabled="store.pending" :label="t('adminOrders.approvals.reject')" data-test="approval-reject" @click="item.request && answerFor(item.request.id, 'reject')" />
            <AppButton :disabled="store.pending" :label="t('adminOrders.approvals.approve')" data-test="approval-approve" @click="item.request && answerFor(item.request.id, 'approve')" />
          </div>
        </div>
        <label class="order-page__field">
          <span>{{ t('adminOrders.approvals.note') }}</span>
          <textarea v-model="approvalNote" rows="2" :maxlength="reasonMax" data-test="approval-note" />
        </label>
      </AppCard>

      <AppCard :title="t('adminOrders.itemsCard')">
        <div class="order-page__table-wrap">
          <table class="order-page__table">
            <thead>
              <tr>
                <th scope="col">{{ t('adminOrders.itemColumns.product') }}</th>
                <th scope="col" class="order-page__num">{{ t('adminOrders.itemColumns.qty') }}</th>
                <th scope="col" class="order-page__num">{{ t('adminOrders.itemColumns.picked') }}</th>
                <th scope="col" class="order-page__num">{{ t('adminOrders.itemColumns.price') }}</th>
                <th scope="col" class="order-page__num">{{ t('adminOrders.itemColumns.total') }}</th>
                <th scope="col">{{ t('adminOrders.itemColumns.status') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in order.items" :key="item.id" data-test="order-item">
                <td>{{ itemName(item) }}</td>
                <td class="order-page__num" :data-label="t('adminOrders.itemColumns.qty')" data-test="item-qty">{{ qty(item.requested_qty, item) }}</td>
                <td class="order-page__num" :data-label="t('adminOrders.itemColumns.picked')">{{ qty(item.picked_qty, item) }}</td>
                <td class="order-page__num" :data-label="t('adminOrders.itemColumns.price')"><MoneyText :amount="item.unit_price" size="sm" /></td>
                <td class="order-page__num" :data-label="t('adminOrders.itemColumns.total')"><MoneyText :amount="item.line_total" size="sm" /></td>
                <td :data-label="t('adminOrders.itemColumns.status')">
                  <span>{{ itemStatus(item.status) }}</span>
                  <span v-if="hasReturned(item.returned_qty)" class="order-page__returned" data-test="item-returned"><q-icon name="o_undo" size="16px" />{{ t('adminOrders.cancelInfo.returned', { qty: qty(item.returned_qty ?? null, item) }) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </AppCard>

      <details class="order-page__history" data-test="order-history">
        <summary class="order-page__history-head" data-test="order-history-toggle">
          <q-icon name="o_history" size="20px" />
          <span class="order-page__strong">{{ t('adminOrders.timelineCount', { n: order.events.length }) }}</span>
          <span v-if="lastEvent" class="order-page__muted order-page__history-last" data-test="order-history-last">{{ t(eventLabelKey(lastEvent.event)) }} · {{ formatOrderDate(lastEvent.at, locale) }}</span>
          <q-icon name="o_expand_more" size="20px" class="order-page__history-chevron" />
        </summary>
        <ol class="order-page__timeline" data-test="order-timeline">
          <li v-for="event in order.events" :key="event.id" class="order-page__event" data-test="timeline-event">
            <span class="order-page__muted">{{ formatOrderDate(event.at, locale) }}</span>
            <span class="order-page__strong" data-test="timeline-label">{{ t(eventLabelKey(event.event)) }}</span>
            <span data-test="timeline-move">{{ moveText(event) }}</span>
            <span class="order-page__muted" data-test="timeline-actor">{{ event.actor?.name ?? t('adminOrders.system') }}</span>
            <span v-if="event.note" class="order-page__note" data-test="timeline-note">{{ event.note }}</span>
            <span class="order-page__notify" data-test="timeline-notification" :data-status="event.notification?.status ?? 'pending'">
              <StatusPill :tone="notificationLook(event.notification).tone" :icon="notificationLook(event.notification).icon" :label="t(notificationLook(event.notification).key)" />
              <span v-if="notificationLook(event.notification).reasonKey" class="order-page__muted" data-test="timeline-notification-reason">{{ t(notificationLook(event.notification).reasonKey ?? '') }}</span>
              <span v-else-if="notificationLook(event.notification).rawReason" class="order-page__muted" data-test="timeline-notification-reason">{{ notificationLook(event.notification).rawReason }}</span>
            </span>
          </li>
        </ol>
      </details>
    </template>
  </component>
</template>

<style scoped>
.order-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); }
.order-page--embedded { padding: var(--space-2) 0; }
.order-page__back { color: var(--primary); font-weight: 600; text-decoration: none; min-height: var(--touch); display: inline-flex; align-items: center; }
.order-page__h2 { font-size: var(--text-lg); margin: 0; }
.order-page__h3 { font-size: var(--text-md); margin: 0; }
.order-page__actions { display: flex; flex-direction: column; gap: var(--space-3); }
.order-page__buttons { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.order-page__entry { align-self: flex-start; }
.order-page__panel { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line-strong); border-radius: var(--radius-lg); }
.order-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order-page__approval { display: flex; flex-direction: column; gap: var(--space-2); padding-bottom: var(--space-3); border-bottom: 1px solid var(--line); }
.order-page__field select, .order-page__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order-page__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: var(--space-3); }
.order-page__strong { font-weight: 700; margin: 0; }
.order-page__line { margin: 0; }
.order-page__link { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.order-page__muted, .order-page__error, .order-page__ok { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.order-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.order-page__error { color: var(--danger); }
.order-page__ok { color: var(--primary); }
.order-page__totals { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: var(--space-2) 0 0; }
.order-page__totals dd { margin: 0; text-align: right; }
.order-page__table-wrap { overflow-x: auto; }
.order-page__table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.order-page__table th { height: 44px; padding: 0 var(--space-3); background: var(--surface-2); color: var(--ink-2); font-weight: 600; text-align: left; white-space: nowrap; }
.order-page__table td { height: 48px; padding: 0 var(--space-3); border-bottom: 1px solid var(--line); }
.order-page__num { text-align: right; font-variant-numeric: tabular-nums; }
.order-page__history { border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.order-page__history-head { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: var(--space-2) var(--space-4); cursor: pointer; list-style: none; }
.order-page__history-head::-webkit-details-marker { display: none; }
.order-page__history-head:focus-visible { outline: 2px solid var(--primary); border-radius: var(--radius-lg); }
.order-page__history-last { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.order-page__history-chevron { margin-left: auto; color: var(--ink-2); }
.order-page__history[open] .order-page__history-chevron { transform: rotate(180deg); }
.order-page__history .order-page__timeline { padding: 0 var(--space-4) var(--space-4); }
.order-page__timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.order-page__notify { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); font-size: var(--text-xs); }
.order-page__event { display: flex; flex-direction: column; gap: var(--space-1); padding-left: var(--space-3); border-left: 2px solid var(--line-strong); }
.order-page__note { font-style: italic; }
.order-page__returned { display: flex; align-items: center; gap: var(--space-1); font-weight: 700; color: var(--ink-2); }
@media (max-width: 599px) {
  .order-page { padding: var(--space-2) var(--space-4) var(--space-4); gap: var(--space-3); }
  .order-page__back { min-height: 36px; }
  .order-page__buttons :deep(.app-button) { flex: 1 1 auto; }
  .order-page__table-wrap { overflow: visible; }
  .order-page__table, .order-page__table tbody { display: block; }
  .order-page__table thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .order-page__table tr { display: grid; grid-template-columns: minmax(0, 0.9fr) minmax(0, 0.7fr) minmax(0, 1.2fr) minmax(0, 1.2fr); gap: var(--space-1) var(--space-2); padding: var(--space-2) 0; border-bottom: 1px solid var(--line); }
  .order-page__table tr:last-child { border-bottom: 0; }
  .order-page__table td { display: block; height: auto; min-width: 0; padding: 0; border: 0; text-align: left; white-space: nowrap; font-size: var(--text-xs); }
  .order-page__table td :deep(.money-text) { font-size: var(--text-xs); }
  .order-page__table td:first-child { white-space: normal; font-size: var(--text-sm); }
  .order-page__table td::before { content: attr(data-label); display: block; font-size: var(--text-xs); color: var(--ink-2); }
  .order-page__table td:first-child { grid-column: 1 / 4; font-weight: 700; }
  .order-page__table td:last-child { grid-column: 4; grid-row: 1; text-align: right; font-size: var(--text-xs); color: var(--ink-2); }
  .order-page__table td:first-child::before, .order-page__table td:last-child::before { display: none; }
  .order-page--embedded { padding: 0; }
}
</style>
