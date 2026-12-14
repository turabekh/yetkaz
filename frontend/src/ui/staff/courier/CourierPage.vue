<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { problemReasons, type Delivery, type ProblemReason } from '../../../core/api/courier'
import { telLink } from '../../../core/domain/adminOrders'
import { collectsCash, courierPollMs, deliveryLook, deliveryMapLink, parseCash, problemNoteMax } from '../../../core/domain/courier'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCourierStore } from '../../../core/stores/courier'
import { useSessionStore } from '../../../core/stores/session'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import OrderChatButton from '../../chat/OrderChatButton.vue'

type Sheet = { kind: 'deliver'; id: string } | { kind: 'problem'; id: string } | null

const { t } = useI18n()
const store = useCourierStore()
const session = useSessionStore()
const isCourier = computed(() => session.me?.roles.includes('courier') ?? false)

async function toggleShift(event: Event) {
  const input = event.target as HTMLInputElement
  await store.setShift(input.checked)
  input.checked = store.onShift
}
const sheet = ref<Sheet>(null)
const cashText = ref('')
const reason = ref<ProblemReason | ''>('')
const note = ref('')
let timer: ReturnType<typeof setInterval> | null = null

function visible(): boolean {
  return globalThis.document?.visibilityState !== 'hidden'
}
function tick() {
  if (visible() && !store.pendingId) void store.load()
}
function onVisible() {
  if (visible()) void store.load()
}

function openDeliver(delivery: Delivery) {
  sheet.value = { kind: 'deliver', id: delivery.id }
  cashText.value = String(delivery.amount_to_collect)
}
function openProblem(delivery: Delivery) {
  sheet.value = { kind: 'problem', id: delivery.id }
  reason.value = ''
  note.value = ''
}
function closeSheet() {
  sheet.value = null
}
async function confirmDeliver(delivery: Delivery) {
  if (await store.delivered(delivery, cashText.value)) closeSheet()
}
async function confirmProblem(delivery: Delivery) {
  if (!reason.value) return
  if (await store.problem(delivery.id, reason.value, note.value)) closeSheet()
}

onMounted(() => {
  void store.load()
  timer = setInterval(tick, courierPollMs)
  globalThis.document?.addEventListener('visibilitychange', onVisible)
  globalThis.window?.addEventListener('focus', onVisible)
})
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
  timer = null
  globalThis.document?.removeEventListener('visibilitychange', onVisible)
  globalThis.window?.removeEventListener('focus', onVisible)
})
</script>

<template>
  <q-page class="courier">
    <h1 class="courier__title">{{ t('courier.title') }}</h1>
    <div v-if="isCourier" class="courier__shift" data-test="shift">
      <label class="courier__switch">
        <input type="checkbox" role="switch" :checked="store.onShift" :disabled="store.shiftPending || store.state !== 'ready'" data-test="shift-toggle" @change="toggleShift($event)">
        <StatusPill :tone="store.onShift ? 'done' : 'neutral'" :icon="store.onShift ? 'o_directions_bike' : 'o_bedtime'" :label="store.onShift ? t('dispatch.onShift') : t('dispatch.offShift')" data-test="shift-state" />
      </label>
      <p class="courier__muted">{{ t('dispatch.shiftHint') }}</p>
      <p v-if="store.shiftErrorCode" class="courier__error" role="alert" data-test="shift-error">{{ t('dispatch.shiftError') }}</p>
    </div>
    <p v-if="store.state === 'loading' || store.state === 'idle'" class="courier__muted" data-test="courier-loading">{{ t('courier.loading') }}</p>
    <div v-else-if="store.state === 'error'" class="courier__error" role="alert" data-test="courier-error">
      <span>{{ t('courier.loadError') }}</span>
      <AppButton variant="secondary" :label="t('courier.retry')" @click="store.load()" />
    </div>
    <template v-else>
      <h2 class="courier__h2">{{ t('courier.active') }}</h2>
      <p v-if="store.active.length === 0" class="courier__muted" data-test="courier-empty">{{ t('courier.empty') }}</p>
      <article v-for="delivery in store.active" :key="delivery.id" class="courier__card" data-test="courier-card">
        <header class="courier__head">
          <strong data-test="card-number">{{ t('courier.orderNumber', { number: delivery.order_number }) }}</strong>
          <StatusPill :tone="deliveryLook(delivery.status).tone" :icon="deliveryLook(delivery.status).icon" :label="t(`courier.status.${delivery.status}`)" />
        </header>
        <p class="courier__strong" data-test="card-name">{{ delivery.customer_first_name ?? t('courier.customerUnknown') }}</p>
        <a v-if="delivery.customer_phone" class="courier__link" :href="telLink(delivery.customer_phone)" data-test="card-phone">
          <q-icon name="o_call" size="20px" />
          <span>{{ delivery.customer_phone }}</span>
        </a>
        <OrderChatButton block :order-id="delivery.order_id" :order-number="delivery.order_number" :customer-name="delivery.customer_first_name" />
        <p v-if="delivery.address.landmark" class="courier__line" data-test="card-landmark">{{ t('courier.landmark', { landmark: delivery.address.landmark }) }}</p>
        <p v-if="delivery.address.street || delivery.address.house" class="courier__line" data-test="card-street">{{ t('courier.addressLine', { street: delivery.address.street ?? '', house: delivery.address.house ?? '' }) }}</p>
        <a v-if="deliveryMapLink(delivery.address)" class="courier__link" :href="deliveryMapLink(delivery.address) ?? undefined" target="_blank" rel="noopener" data-test="card-map">
          <q-icon name="o_map" size="20px" />
          <span>{{ t('courier.openMap') }}</span>
        </a>
        <p v-if="delivery.bag_count" class="courier__line" data-test="card-bags">{{ t('courier.bags', { n: delivery.bag_count }) }}</p>
        <p class="courier__amount" data-test="card-amount">
          <template v-if="collectsCash(delivery)">
            <span>{{ t('courier.collect') }}</span>
            <MoneyText :amount="delivery.amount_to_collect" size="lg" />
          </template>
          <span v-else class="courier__paid" data-test="card-paid"><q-icon name="o_check_circle" size="20px" />{{ t('courier.paid') }}</span>
        </p>

        <p v-if="store.actionErrorId === delivery.id && store.actionErrorCode" class="courier__error" role="alert" data-test="card-error">{{ translateErrorCode(t, store.actionErrorCode) }}</p>

        <div v-if="sheet?.id === delivery.id && sheet.kind === 'deliver'" class="courier__sheet" data-test="deliver-sheet">
          <label v-if="collectsCash(delivery)" class="courier__field">
            <span>{{ t('courier.cashLabel') }}</span>
            <input v-model="cashText" type="text" inputmode="numeric" autocomplete="off" data-test="cash-input" @keydown.enter.prevent="confirmDeliver(delivery)">
            <small v-if="parseCash(cashText) === null" class="courier__error" data-test="cash-invalid">{{ t('courier.cashInvalid') }}</small>
          </label>
          <div class="courier__buttons">
            <AppButton variant="quiet" :label="t('courier.cancel')" :disabled="store.pendingId === delivery.id" @click="closeSheet()" />
            <AppButton type="button" :label="t('courier.confirm')" :disabled="collectsCash(delivery) && parseCash(cashText) === null" :loading="store.pendingId === delivery.id" data-test="deliver-confirm" @click="confirmDeliver(delivery)" />
          </div>
        </div>
        <div v-else-if="sheet?.id === delivery.id && sheet.kind === 'problem'" class="courier__sheet" data-test="problem-sheet">
          <fieldset class="courier__reasons">
            <legend>{{ t('courier.problemTitle') }}</legend>
            <label v-for="item in problemReasons" :key="item" class="courier__reason">
              <input v-model="reason" type="radio" name="problem-reason" :value="item" :data-test="`reason-${item}`">
              <span>{{ t(`courier.reasons.${item}`) }}</span>
            </label>
          </fieldset>
          <label class="courier__field">
            <span>{{ t('courier.note') }}</span>
            <textarea v-model="note" rows="2" :maxlength="problemNoteMax" data-test="problem-note" />
          </label>
          <div class="courier__buttons">
            <AppButton variant="quiet" :label="t('courier.cancel')" :disabled="store.pendingId === delivery.id" @click="closeSheet()" />
            <AppButton type="button" variant="danger" :label="t('courier.send')" :disabled="!reason" :loading="store.pendingId === delivery.id" data-test="problem-confirm" @click="confirmProblem(delivery)" />
          </div>
        </div>
        <div v-else class="courier__buttons">
          <AppButton v-if="delivery.status === 'assigned'" :label="t('courier.pickedUp')" :disabled="store.pendingId !== null" :loading="store.pendingId === delivery.id" data-test="action-picked-up" @click="store.pickedUp(delivery.id)" />
          <template v-else>
            <AppButton variant="secondary" :label="t('courier.problem')" :disabled="store.pendingId !== null" data-test="action-problem" @click="openProblem(delivery)" />
            <AppButton :label="t('courier.delivered')" :disabled="store.pendingId !== null" data-test="action-delivered" @click="openDeliver(delivery)" />
          </template>
        </div>
      </article>

      <h2 class="courier__h2">{{ t('courier.doneToday') }}</h2>
      <p v-if="store.done.length === 0" class="courier__muted" data-test="done-empty">{{ t('courier.doneEmpty') }}</p>
      <ul v-else class="courier__done">
        <li v-for="delivery in store.done" :key="delivery.id" class="courier__done-row" data-test="done-row">
          <span>{{ t('courier.orderNumber', { number: delivery.order_number }) }}</span>
          <StatusPill :tone="deliveryLook(delivery.status).tone" :icon="deliveryLook(delivery.status).icon" :label="t(`courier.status.${delivery.status}`)" />
          <MoneyText v-if="delivery.cash_collected !== null" :amount="delivery.cash_collected" size="sm" />
        </li>
      </ul>
      <p class="courier__total" data-test="cash-total">
        <span>{{ t('courier.cashTotal') }}</span>
        <MoneyText :amount="store.cashTotal" size="lg" />
      </p>
    </template>
  </q-page>
</template>

<style scoped>
.courier { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); max-width: 640px; }
.courier__title { font-size: var(--text-2xl); margin: 0; }
.courier__shift { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.courier__switch { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch); font-weight: 600; }
.courier__switch input { width: 28px; height: 28px; }
.courier__h2 { font-size: var(--text-lg); margin: var(--space-2) 0 0; }
.courier__card { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.courier__head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); font-size: var(--text-lg); }
.courier__strong { font-weight: 700; margin: 0; }
.courier__line { margin: 0; }
.courier__link { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.courier__amount, .courier__total { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); margin: 0; font-weight: 600; }
.courier__paid { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--primary); }
.courier__buttons { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: var(--space-2); }
.courier__buttons :deep(button) { min-height: var(--touch); }
.courier__sheet { display: flex; flex-direction: column; gap: var(--space-3); padding-top: var(--space-2); border-top: 1px solid var(--line); }
.courier__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; }
.courier__field input, .courier__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-lg); }
.courier__reasons { display: flex; flex-direction: column; border: 0; padding: 0; margin: 0; gap: var(--space-1); }
.courier__reasons legend { font-weight: 600; margin-bottom: var(--space-2); }
.courier__reason { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch); }
.courier__reason input { width: 24px; height: 24px; }
.courier__muted { color: var(--ink-2); margin: 0; }
.courier__error { color: var(--danger); margin: 0; display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.courier__done { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.courier__done-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: var(--touch); border-bottom: 1px solid var(--line); }
</style>
