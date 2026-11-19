<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import type { AwaitingTransfer, CourierCash } from '../../../core/api/payments'
import { telLink } from '../../../core/domain/adminOrders'
import { parseCash } from '../../../core/domain/courier'
import { formatMoneyAmount } from '../../../core/domain/money'
import { formatOrderDate } from '../../../core/domain/orders'
import { ageOf, differenceLook, noteValid, paymentNoteMax, storeDay, transferAmountReady } from '../../../core/domain/payments'
import { errorKey } from '../../../core/i18n/errors'
import { usePaymentsStore } from '../../../core/stores/payments'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import AppCard from '../../base/AppCard.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t, locale } = useI18n()
const store = usePaymentsStore()
type Tab = 'transfers' | 'cash'
const route = useRoute()
const router = useRouter()
const tab = computed<Tab>(() => (route.query.tab === 'cash' ? 'cash' : 'transfers'))
const openId = ref<string | null>(null)
const amountText = ref('')
const note = ref('')
const today = ref(storeDay(new Date()))
const day = ref(today.value)

function refreshToday() {
  today.value = storeDay(new Date())
}

function ageText(row: AwaitingTransfer): string {
  const age = ageOf(row.age_seconds)
  return t(`payments.age.${age.unit}`, { n: age.n })
}

function openTransfer(row: AwaitingTransfer) {
  openId.value = row.order_id
  amountText.value = String(row.amount_due)
  note.value = ''
}

function openHandover(line: CourierCash) {
  openId.value = line.courier.id
  amountText.value = String(line.handover?.received ?? line.collected)
  note.value = line.handover?.note ?? ''
}

const amountValue = computed(() => parseCash(amountText.value))

function transferReady(row: AwaitingTransfer): boolean {
  return transferAmountReady(amountValue.value, row.amount_due, note.value)
}

async function confirmTransfer(row: AwaitingTransfer) {
  if (await store.markReceived(row, amountText.value, note.value)) openId.value = null
  else if (store.dueChanged?.id === row.order_id) amountText.value = String(store.dueChanged.amount)
}

async function confirmHandover(line: CourierCash) {
  if (await store.confirmHandover(line.courier.id, amountText.value, note.value)) openId.value = null
}

function pickDay() {
  openId.value = null
  if (day.value) void store.loadReport(day.value)
}

const handoverNoteOk = computed(() => !note.value.trim() || noteValid(note.value))

function canHandover(line: CourierCash): boolean {
  return !line.handover || day.value >= today.value
}

function loadTab(next: Tab) {
  if (next === 'cash') void store.loadReport(day.value)
  else void store.loadTransfers()
}

function showTab(next: Tab) {
  openId.value = null
  store.clearActionError()
  if (next !== tab.value) void router.replace({ query: { ...route.query, tab: next } })
  loadTab(next)
}

function onVisible() {
  if (document.visibilityState === 'visible') refreshToday()
}

onMounted(() => {
  window.addEventListener('focus', refreshToday)
  document.addEventListener('visibilitychange', onVisible)
  loadTab(tab.value)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', refreshToday)
  document.removeEventListener('visibilitychange', onVisible)
})
</script>

<template>
  <q-page class="payments-page" data-test="payments-page">
    <AdminPageHeader :title="t('payments.title')" />
    <div class="payments-page__tabs" role="tablist">
      <AppButton type="button" role="tab" :aria-selected="tab === 'transfers'" :variant="tab === 'transfers' ? 'primary' : 'secondary'" :label="t('payments.tabs.transfers')" data-test="tab-transfers" @click="showTab('transfers')" />
      <AppButton type="button" role="tab" :aria-selected="tab === 'cash'" :variant="tab === 'cash' ? 'primary' : 'secondary'" :label="t('payments.tabs.cash')" data-test="tab-cash" @click="showTab('cash')" />
    </div>

    <p v-if="store.actionErrorCode" class="payments-page__error" role="alert" data-test="payments-action-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t(errorKey(store.actionErrorCode)) }}</span>
    </p>

    <section v-if="tab === 'transfers'" data-test="transfers-tab">
      <p v-if="store.transfersState === 'idle' || store.transfersState === 'loading'" class="payments-page__muted" data-test="transfers-loading">{{ t('payments.loading') }}</p>
      <p v-else-if="store.transfersState === 'error'" class="payments-page__error" role="alert" data-test="transfers-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('payments.loadError') }}</span>
        <AppButton variant="secondary" type="button" :label="t('payments.retry')" @click="store.loadTransfers()" />
      </p>
      <p v-else-if="store.transfers.length === 0" class="payments-page__muted" data-test="transfers-empty">{{ t('payments.transfers.empty') }}</p>
      <ul v-else class="payments-page__list">
        <li v-for="row in store.transfers" :key="row.order_id" :data-test="`transfer-${row.order_id}`">
          <AppCard>
            <div class="payments-page__row">
              <router-link :to="`/admin/orders/${row.order_id}`" class="payments-page__strong">{{ t('payments.transfers.number', { n: row.number }) }}</router-link>
              <MoneyText :amount="row.amount_due" data-test="transfer-due" />
            </div>
            <p v-if="row.amount_paid > 0" class="payments-page__muted" data-test="transfer-paid">{{ t('payments.transfers.partial', { total: formatMoneyAmount(row.total), paid: formatMoneyAmount(row.amount_paid) }) }}</p>
            <p class="payments-page__muted" data-test="transfer-age">{{ t('payments.transfers.placed', { time: formatOrderDate(row.placed_at, locale), age: ageText(row) }) }}</p>
            <p class="payments-page__muted">
              <span>{{ row.customer.name ?? t('payments.noName') }}</span>
              <a v-if="row.customer.phone" :href="telLink(row.customer.phone)" data-test="transfer-phone">{{ row.customer.phone }}</a>
            </p>
            <div v-if="openId === row.order_id" class="payments-page__panel" data-test="transfer-panel">
              <p class="payments-page__strong" data-test="transfer-confirm-text">{{ t('payments.transfers.confirmText') }}</p>
              <label class="payments-page__field">
                <span>{{ t('payments.transfers.amount') }}</span>
                <input v-model="amountText" type="text" inputmode="numeric" autocomplete="off" data-test="transfer-amount" @keydown.enter.prevent="confirmTransfer(row)">
              </label>
              <p v-if="amountValue !== null && amountValue !== row.amount_due" class="payments-page__attention" data-test="transfer-amount-changed">
                <q-icon name="o_warning" size="20px" />
                <span>{{ t('payments.transfers.amountChanged') }}</span>
              </p>
              <p v-if="store.dueChanged?.id === row.order_id" class="payments-page__attention" role="alert" data-test="transfer-due-changed">
                <q-icon name="o_warning" size="20px" />
                <span>{{ t('payments.transfers.dueChanged', { amount: formatMoneyAmount(store.dueChanged.amount) }) }}</span>
              </p>
              <label class="payments-page__field">
                <span>{{ t('payments.transfers.note') }}</span>
                <textarea v-model="note" rows="2" :maxlength="paymentNoteMax" data-test="transfer-note" />
              </label>
              <div class="payments-page__buttons">
                <AppButton variant="quiet" type="button" :label="t('payments.cancel')" :disabled="store.pendingId !== null" @click="openId = null" />
                <AppButton type="button" :label="t('payments.transfers.confirm')" :disabled="store.pendingId !== null || !transferReady(row)" :loading="store.pendingId === row.order_id" data-test="transfer-confirm" @click="confirmTransfer(row)" />
              </div>
            </div>
            <AppButton v-else type="button" :label="t('payments.transfers.received')" :disabled="store.pendingId !== null" :data-test="`transfer-open-${row.order_id}`" @click="openTransfer(row)" />
          </AppCard>
        </li>
      </ul>
    </section>

    <section v-else data-test="cash-tab">
      <label class="payments-page__field">
        <span>{{ t('payments.cash.day') }}</span>
        <input v-model="day" type="date" :max="today" data-test="cash-day" @change="pickDay()">
      </label>
      <p v-if="store.reportState === 'idle' || store.reportState === 'loading'" class="payments-page__muted" data-test="cash-loading">{{ t('payments.loading') }}</p>
      <p v-else-if="store.reportState === 'error'" class="payments-page__error" role="alert" data-test="cash-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t(store.reportErrorCode === 'cash.day_invalid' ? errorKey('cash.day_invalid') : 'payments.loadError') }}</span>
        <AppButton variant="secondary" type="button" :label="t('payments.retry')" @click="store.loadReport(day)" />
      </p>
      <p v-else-if="!store.report || store.report.items.length === 0" class="payments-page__muted" data-test="cash-empty">{{ t('payments.cash.empty') }}</p>
      <template v-else>
        <ul class="payments-page__list">
          <li v-for="line in store.report.items" :key="line.courier.id" :data-test="`cash-${line.courier.id}`">
            <AppCard :title="line.courier.name ?? t('payments.noName')">
              <dl class="payments-page__grid">
                <dt>{{ t('payments.cash.deliveries') }}</dt><dd data-test="cash-deliveries">{{ line.deliveries }}</dd>
                <dt>{{ t('payments.cash.expected') }}</dt><dd><MoneyText :amount="line.expected" /></dd>
                <dt>{{ t('payments.cash.collected') }}</dt><dd><MoneyText :amount="line.collected" data-test="cash-collected" /></dd>
                <dt>{{ t('payments.cash.difference') }}</dt>
                <dd><StatusPill :tone="differenceLook(line.difference).tone" :icon="differenceLook(line.difference).icon" :label="t(`payments.cash.diff.${differenceLook(line.difference).kind}`)" data-test="cash-difference-label" /> <MoneyText v-if="line.difference !== 0" :amount="line.difference" data-test="cash-difference" /></dd>
                <dt>{{ t('payments.cash.handedIn') }}</dt>
                <dd><MoneyText v-if="line.handover" :amount="line.handover.received" data-test="cash-handed" /><span v-else>{{ t('payments.none') }}</span></dd>
              </dl>
              <p v-if="line.handover" class="payments-page__muted" data-test="cash-confirmed">
                <StatusPill tone="done" icon="o_task_alt" :label="t('payments.cash.confirmed')" />
                <span>{{ t('payments.cash.confirmedBy', { name: line.handover.confirmed_by?.name ?? t('payments.noName'), time: formatOrderDate(line.handover.confirmed_at, locale) }) }}</span>
              </p>
              <p v-else class="payments-page__muted" data-test="cash-unconfirmed">
                <StatusPill tone="attention" icon="o_schedule" :label="t('payments.cash.notConfirmed')" />
              </p>
              <p v-if="line.handover && line.handover.difference !== 0" class="payments-page__attention" data-test="cash-handover-difference">
                <q-icon :name="differenceLook(line.handover.difference).icon" size="20px" />
                <span>{{ t(`payments.cash.handoverDiff.${differenceLook(line.handover.difference).kind}`) }}</span>
                <MoneyText :amount="line.handover.difference" />
              </p>
              <p v-if="line.handover?.stale" class="payments-page__attention" data-test="cash-stale">
                <q-icon name="o_update" size="20px" />
                <span>{{ t(line.collected > line.handover.collected_at_confirmation ? 'payments.cash.staleMore' : 'payments.cash.staleChanged', { amount: formatMoneyAmount(Math.abs(line.collected - line.handover.collected_at_confirmation)) }) }}</span>
              </p>
              <div v-if="openId === line.courier.id" class="payments-page__panel" data-test="handover-panel">
                <label class="payments-page__field">
                  <span>{{ t('payments.cash.received') }}</span>
                  <input v-model="amountText" type="text" inputmode="numeric" autocomplete="off" data-test="handover-received" @keydown.enter.prevent="confirmHandover(line)">
                </label>
                <label class="payments-page__field">
                  <span>{{ t('payments.cash.note') }}</span>
                  <textarea v-model="note" rows="2" :maxlength="paymentNoteMax" data-test="handover-note" />
                </label>
                <p class="payments-page__muted" :class="{ 'payments-page__error': !handoverNoteOk }" data-test="handover-note-hint">{{ t('payments.cash.noteHint') }}</p>
                <div class="payments-page__buttons">
                  <AppButton variant="quiet" type="button" :label="t('payments.cancel')" :disabled="store.pendingId !== null" @click="openId = null" />
                  <AppButton type="button" :label="t('payments.cash.confirm')" :disabled="store.pendingId !== null || amountValue === null || !handoverNoteOk" :loading="store.pendingId === line.courier.id" data-test="handover-confirm" @click="confirmHandover(line)" />
                </div>
              </div>
              <AppButton v-else-if="canHandover(line)" type="button" :label="t(line.handover ? 'payments.cash.reconfirm' : 'payments.cash.handover')" :disabled="store.pendingId !== null" :data-test="`handover-open-${line.courier.id}`" @click="openHandover(line)" />
            </AppCard>
          </li>
        </ul>
        <AppCard :title="t('payments.cash.totals')" data-test="cash-totals">
          <dl class="payments-page__grid">
            <dt>{{ t('payments.cash.deliveries') }}</dt><dd>{{ store.report.totals.deliveries }}</dd>
            <dt>{{ t('payments.cash.expected') }}</dt><dd><MoneyText :amount="store.report.totals.expected" /></dd>
            <dt>{{ t('payments.cash.collected') }}</dt><dd><MoneyText :amount="store.report.totals.collected" data-test="totals-collected" /></dd>
            <dt>{{ t('payments.cash.difference') }}</dt><dd><MoneyText :amount="store.report.totals.difference" /></dd>
            <dt>{{ t('payments.cash.handedIn') }}</dt><dd><MoneyText :amount="store.report.totals.received" data-test="totals-received" /></dd>
          </dl>
        </AppCard>
      </template>
    </section>
  </q-page>
</template>

<style scoped>
.payments-page { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); }
.payments-page__tabs, .payments-page__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.payments-page__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.payments-page__row { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.payments-page__panel { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-2); }
.payments-page__strong { font-weight: 700; margin: 0; }
.payments-page__muted, .payments-page__error, .payments-page__attention { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.payments-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.payments-page__error { color: var(--danger); }
.payments-page__attention { color: var(--attention); font-weight: 600; }
.payments-page__grid { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; }
.payments-page__grid dd { margin: 0; text-align: right; }
.payments-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.payments-page__field input, .payments-page__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
</style>
