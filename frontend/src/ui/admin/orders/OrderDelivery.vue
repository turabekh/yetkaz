<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { problemReasons, type CourierOption, type ProblemReason } from '../../../core/api/courier'
import { canAssign, cashDifference, collectsCash, deliveryLook, isActiveDelivery, parseCash, problemNoteMax } from '../../../core/domain/courier'
import { formatOrderDate } from '../../../core/domain/orders'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'
import AppCard from '../../base/AppCard.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import SelfDeliverButton from '../../staff/courier/SelfDeliverButton.vue'
import YandexAssign from './YandexAssign.vue'
import YandexDelivery from './YandexDelivery.vue'

const { t, locale } = useI18n()
const store = useAdminOrderStore()
const chosen = ref('')
const order = computed(() => store.order)
const delivery = computed(() => order.value?.delivery ?? null)
const assignable = computed(() => (order.value ? canAssign(order.value.status) : false))
const look = computed(() => (delivery.value ? deliveryLook(delivery.value.status) : null))
const active = computed(() => (delivery.value ? isActiveDelivery(delivery.value) : false))
const sheet = ref<'deliver' | 'problem' | null>(null)
const cashText = ref('')
const reason = ref<ProblemReason | ''>('')
const note = ref('')

function openSheet(kind: 'deliver' | 'problem') {
  sheet.value = kind
  cashText.value = String(delivery.value?.amount_to_collect ?? '')
  reason.value = ''
  note.value = ''
}

async function pickedUp() {
  if (delivery.value) await store.pickedUpOnBehalf(delivery.value.id)
}

async function confirmDelivered() {
  if (delivery.value && (await store.deliveredOnBehalf(delivery.value, cashText.value))) sheet.value = null
}

async function confirmProblem() {
  if (delivery.value && reason.value && (await store.problemOnBehalf(delivery.value.id, reason.value, note.value))) sheet.value = null
}

function optionText(courier: CourierOption): string {
  const params = { name: courier.name ?? t('adminOrders.delivery.noName'), n: courier.active_deliveries }
  const text = courier.telegram_linked ? t('adminOrders.delivery.optionTelegram', params) : t('adminOrders.delivery.option', params)
  if (typeof courier.on_shift !== 'boolean') return text
  return t('dispatch.courierOption', { text, state: courier.on_shift ? t('dispatch.courierOnShift') : t('dispatch.courierOffShift') })
}
const selected = computed(() => store.couriers.find((courier) => courier.id === chosen.value) ?? null)

async function assign() {
  if (await store.assign(chosen.value)) chosen.value = ''
}

watch(assignable, (value) => {
  if (value) void store.loadCouriers()
}, { immediate: true })
</script>

<template>
  <AppCard v-if="delivery || assignable" :title="t('adminOrders.delivery.title')" data-test="order-delivery">
    <YandexDelivery v-if="delivery && delivery.provider === 'yandex'" :delivery="delivery" />
    <div v-else-if="delivery" class="order-delivery__card" data-test="delivery-card">
      <StatusPill v-if="look" :tone="look.tone" :icon="look.icon" :label="t(`adminOrders.delivery.status.${delivery.status}`)" data-test="delivery-status" />
      <StatusPill v-if="delivery.auto" tone="info" icon="o_bolt" :label="t('dispatch.auto')" data-test="delivery-auto" />
      <p class="order-delivery__strong" data-test="delivery-courier">{{ delivery.courier?.name ?? t('adminOrders.delivery.noName') }}</p>
      <p v-if="delivery.assigned_at" class="order-delivery__muted">{{ t('adminOrders.delivery.assignedAt', { time: formatOrderDate(delivery.assigned_at, locale) }) }}</p>
      <p v-if="delivery.picked_up_at" class="order-delivery__muted" data-test="delivery-picked-at">{{ t('adminOrders.delivery.pickedUpAt', { time: formatOrderDate(delivery.picked_up_at, locale) }) }}</p>
      <p v-if="delivery.delivered_at" class="order-delivery__muted" data-test="delivery-delivered-at">{{ t('adminOrders.delivery.deliveredAt', { time: formatOrderDate(delivery.delivered_at, locale) }) }}</p>
      <p v-if="delivery.failed_at" class="order-delivery__muted">{{ t('adminOrders.delivery.failedAt', { time: formatOrderDate(delivery.failed_at, locale) }) }}</p>
      <dl v-if="collectsCash(delivery) || delivery.cash_collected !== null" class="order-delivery__totals">
        <dt>{{ t('adminOrders.delivery.expected') }}</dt><dd><MoneyText :amount="delivery.cash_expected ?? delivery.amount_to_collect" data-test="delivery-expected" /></dd>
        <template v-if="delivery.cash_collected !== null">
          <dt>{{ t('adminOrders.delivery.collected') }}</dt><dd><MoneyText :amount="delivery.cash_collected" data-test="delivery-collected" /></dd>
          <template v-if="cashDifference(delivery) !== 0">
            <dt class="order-delivery__danger">{{ t('adminOrders.delivery.difference') }}</dt><dd><MoneyText :amount="cashDifference(delivery)" data-test="delivery-difference" /></dd>
          </template>
        </template>
      </dl>
      <p v-if="delivery.problem" class="order-delivery__danger" data-test="delivery-problem">
        <q-icon name="o_report" size="20px" />
        <span>{{ t('adminOrders.delivery.problem', { reason: t(`adminOrders.delivery.reasons.${delivery.problem.reason}`) }) }}</span>
      </p>
      <p v-if="delivery.problem?.note" class="order-delivery__muted" data-test="delivery-problem-note">{{ t('adminOrders.delivery.note', { note: delivery.problem.note }) }}</p>
      <p v-if="delivery.status === 'cancelled'" class="order-delivery__cancelled" role="status" data-test="delivery-cancelled">
        <q-icon name="o_block" size="20px" />
        <span>{{ t('adminOrders.delivery.cancelledNote') }}</span>
      </p>
      <div v-if="active" class="order-delivery__behalf" data-test="delivery-behalf">
        <h3 class="order-delivery__h3">{{ t('adminOrders.delivery.onBehalf') }}</h3>
        <div v-if="sheet === 'deliver'" class="order-delivery__card" data-test="behalf-deliver-sheet">
          <label v-if="collectsCash(delivery)" class="order-delivery__field">
            <span>{{ t('adminOrders.delivery.cashLabel') }}</span>
            <input v-model="cashText" type="text" inputmode="numeric" autocomplete="off" data-test="behalf-cash" @keydown.enter.prevent="confirmDelivered()">
            <small v-if="parseCash(cashText) === null" class="order-delivery__danger" data-test="behalf-cash-invalid">{{ t('adminOrders.delivery.cashInvalid') }}</small>
          </label>
          <div class="order-delivery__buttons">
            <AppButton variant="quiet" type="button" :label="t('adminOrders.delivery.cancel')" :disabled="store.pending" data-panel-dismiss @click="sheet = null" />
            <AppButton type="button" :label="t('adminOrders.delivery.confirmDelivered')" :disabled="store.pending || (collectsCash(delivery) && parseCash(cashText) === null)" :loading="store.pendingAction === 'delivered'" data-test="behalf-deliver-confirm" @click="confirmDelivered()" />
          </div>
        </div>
        <div v-else-if="sheet === 'problem'" class="order-delivery__card" data-test="behalf-problem-sheet">
          <fieldset class="order-delivery__reasons">
            <legend>{{ t('adminOrders.delivery.reasonLabel') }}</legend>
            <label v-for="item in problemReasons" :key="item" class="order-delivery__reason">
              <input v-model="reason" type="radio" name="behalf-reason" :value="item" :data-test="`behalf-reason-${item}`">
              <span>{{ t(`adminOrders.delivery.reasons.${item}`) }}</span>
            </label>
          </fieldset>
          <label class="order-delivery__field">
            <span>{{ t('adminOrders.delivery.noteLabel') }}</span>
            <textarea v-model="note" rows="2" :maxlength="problemNoteMax" data-test="behalf-note" />
          </label>
          <div class="order-delivery__buttons">
            <AppButton variant="quiet" type="button" :label="t('adminOrders.delivery.cancel')" :disabled="store.pending" data-panel-dismiss @click="sheet = null" />
            <AppButton type="button" variant="danger" :label="t('adminOrders.delivery.send')" :disabled="store.pending || !reason" :loading="store.pendingAction === 'problem'" data-test="behalf-problem-confirm" @click="confirmProblem()" />
          </div>
        </div>
        <div v-else class="order-delivery__buttons">
          <AppButton v-if="delivery.status === 'assigned'" type="button" :label="t('adminOrders.delivery.pickedUp')" :disabled="store.pending" :loading="store.pendingAction === 'picked_up'" data-test="behalf-picked-up" @click="pickedUp()" />
          <AppButton v-else type="button" :label="t('adminOrders.delivery.delivered')" :disabled="store.pending" data-test="behalf-delivered" @click="openSheet('deliver')" />
          <AppButton type="button" variant="danger" :label="t('adminOrders.delivery.problemAction')" :disabled="store.pending" data-test="behalf-problem" @click="openSheet('problem')" />
        </div>
      </div>
    </div>

    <div v-if="assignable" class="order-delivery__assign" data-test="assign-panel">
      <h3 class="order-delivery__h3">{{ delivery && delivery.status === 'assigned' ? t('adminOrders.delivery.reassignTitle') : t('adminOrders.delivery.assignTitle') }}</h3>
      <p v-if="store.couriersState === 'loading' || store.couriersState === 'idle'" class="order-delivery__muted" data-test="couriers-loading">{{ t('adminOrders.delivery.couriersLoading') }}</p>
      <p v-else-if="store.couriersState === 'error'" class="order-delivery__danger" role="alert" data-test="couriers-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('adminOrders.delivery.couriersError') }}</span>
        <AppButton variant="secondary" :label="t('adminOrders.retry')" @click="store.loadCouriers()" />
      </p>
      <p v-else-if="store.couriers.length === 0" class="order-delivery__muted" data-test="couriers-empty">{{ t('adminOrders.delivery.noCouriers') }}</p>
      <template v-else>
        <label class="order-delivery__field">
          <span>{{ t('adminOrders.delivery.courier') }}</span>
          <select v-model="chosen" data-test="assign-courier">
            <option value="">{{ t('adminOrders.delivery.choose') }}</option>
            <option v-for="courier in store.couriers" :key="courier.id" :value="courier.id">{{ optionText(courier) }}</option>
          </select>
        </label>
        <StatusPill v-if="selected && typeof selected.on_shift === 'boolean'" :tone="selected.on_shift ? 'done' : 'neutral'" :icon="selected.on_shift ? 'o_circle' : 'o_bedtime'" :label="selected.on_shift ? t('dispatch.courierOnShift') : t('dispatch.courierOffShift')" data-test="assign-shift" />
        <p v-if="selected" class="order-delivery__muted" data-test="assign-telegram">
          <q-icon :name="selected.telegram_linked ? 'o_send' : 'o_phonelink_off'" size="20px" />
          <span>{{ selected.telegram_linked ? t('adminOrders.delivery.telegram') : t('adminOrders.delivery.noTelegram') }}</span>
        </p>
        <AppButton type="button" :label="t('adminOrders.delivery.assign')" :disabled="!chosen || store.pending" :loading="store.pendingAction === 'assign'" data-test="assign-confirm" @click="assign()" />
      </template>
      <SelfDeliverButton v-if="order" :order-id="order.id" :disabled="store.pending" />
      <YandexAssign v-if="!(delivery?.provider === 'yandex' && delivery.booking === 'api' && delivery.status === 'assigned')" :update="delivery?.provider === 'yandex' && delivery.status === 'assigned'" />
    </div>
  </AppCard>
</template>

<style scoped>
.order-delivery__card, .order-delivery__assign { display: flex; flex-direction: column; gap: var(--space-2); }
.order-delivery__assign { margin-top: var(--space-3); }
.order-delivery__h3 { font-size: var(--text-md); margin: 0; }
.order-delivery__strong { font-weight: 700; margin: 0; }
.order-delivery__muted, .order-delivery__danger { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.order-delivery__muted { color: var(--ink-2); font-size: var(--text-sm); }
.order-delivery__danger { color: var(--danger); }
.order-delivery__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order-delivery__field select { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order-delivery__totals { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; }
.order-delivery__totals dd { margin: 0; text-align: right; }
.order-delivery__cancelled { display: flex; align-items: center; gap: var(--space-2); margin: 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--ink); font-weight: 600; }
.order-delivery__behalf { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-2); }
.order-delivery__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.order-delivery__reasons { display: flex; flex-direction: column; gap: var(--space-1); border: 0; margin: 0; padding: 0; }
.order-delivery__reason { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.order-delivery__field input, .order-delivery__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
</style>
