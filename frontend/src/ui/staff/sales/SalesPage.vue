<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import type { Sale, SaleLine } from '../../../core/api/sales'
import { hasAnyRole, voidRoles } from '../../../core/auth/access'
import { formatQty } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useSalesStore } from '../../../core/stores/sales'
import { useSessionStore } from '../../../core/stores/session'

const { t, locale } = useI18n()
const store = useSalesStore()
const session = useSessionStore()
const reason = ref('')
const confirming = ref(false)
const notice = ref('')

const canVoid = computed(() => hasAnyRole(session.roles, voidRoles))
const sale = computed(() => store.selected)
const voidErrorText = computed(() => (store.voidError ? translateErrorCode(t, store.voidError) : ''))

function timeOf(value: string): string {
  return new Intl.DateTimeFormat(locale.value, { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Tashkent' }).format(new Date(value))
}
function lineName(line: SaleLine): string {
  return locale.value === 'ru' ? line.name_ru : line.name_uz
}
function lineQty(line: SaleLine): string {
  return formatQty(line.qty, t(`quickSell.units.${line.unit}`))
}
function open(item: Sale) {
  store.select(item.id)
  reason.value = ''
  confirming.value = false
  notice.value = ''
}
async function confirmVoid() {
  if (!sale.value) return
  const ok = await store.voidSale(sale.value.id, reason.value)
  confirming.value = false
  if (ok) notice.value = t('salesDay.voidedOk')
}

onMounted(() => void store.load())
</script>

<template>
  <q-page class="sales-day">
    <h1 class="sales-day__title">{{ t('salesDay.title') }}</h1>

    <section v-if="sale" class="sales-day__detail" data-test="sale-detail">
      <AppButton :label="t('salesDay.back')" variant="quiet" icon="arrow_back" data-test="sale-back" @click="store.select(null)" />
      <h2 class="sales-day__subtitle">{{ t('salesDay.number', { number: sale.number }) }}</h2>
      <StatusPill
        :tone="sale.status === 'voided' ? 'danger' : 'done'"
        :icon="sale.status === 'voided' ? 'block' : 'check_circle'"
        :label="t(`salesDay.${sale.status}`)"
        data-test="sale-status"
      />
      <p class="sales-day__meta">{{ t('salesDay.meta', { time: timeOf(sale.completed_at), cashier: sale.cashier?.username ?? t('salesDay.deletedUser') }) }}</p>
      <p v-if="sale.void_reason" class="sales-day__meta">{{ t('salesDay.voidReasonShown', { reason: sale.void_reason }) }}</p>
      <ul class="sales-day__lines">
        <li v-for="line in sale.lines" :key="line.product_id" class="sales-day__line">
          <span>{{ lineName(line) }}</span>
          <span class="sales-day__meta">{{ lineQty(line) }}</span>
          <MoneyText :amount="line.line_total" />
        </li>
      </ul>
      <div class="sales-day__row" data-test="sale-payment">
        <span>{{ t(`salesDay.${sale.payment_method}`) }}</span>
        <MoneyText :amount="sale.total" size="lg" />
      </div>
      <ul v-if="sale.payment_method === 'split' && sale.payments?.length" class="sales-day__lines" data-test="sale-split-parts">
        <li v-for="part in sale.payments" :key="part.method" class="sales-day__line" :data-test="`sale-part-${part.method}`">
          <span>{{ t(`salesDay.${part.method}`) }}</span>
          <MoneyText :amount="part.amount" />
        </li>
      </ul>
      <p v-if="notice" class="sales-day__notice" role="status" data-test="void-ok">{{ notice }}</p>
      <p v-if="voidErrorText" class="sales-day__error" role="alert" data-test="void-error">{{ voidErrorText }}</p>
      <form v-if="canVoid && sale.status === 'completed'" class="sales-day__void" data-test="void-form" @submit.prevent="confirming = true">
        <label class="sales-day__field">
          <span>{{ t('salesDay.reason') }}</span>
          <input v-model="reason" type="text" maxlength="500" class="sales-day__input" data-test="void-reason">
        </label>
        <template v-if="confirming">
          <p class="sales-day__error" data-test="void-confirm-text">{{ t('salesDay.confirm', { number: sale.number }) }}</p>
          <AppButton :label="t('salesDay.confirmYes')" variant="danger" size="lg" block :loading="store.voiding" data-test="void-confirm" @click="confirmVoid" />
          <AppButton :label="t('salesDay.cancel')" variant="quiet" block data-test="void-cancel" @click="confirming = false" />
        </template>
        <AppButton v-else type="submit" :label="t('salesDay.void')" variant="danger" block :disabled="reason.trim().length < 3" data-test="void-start" />
      </form>
    </section>

    <template v-else>
      <div v-if="store.state === 'loading'" class="sales-day__meta" data-test="sales-loading"><q-spinner size="24px" /></div>
      <div v-else-if="store.state === 'error'" class="sales-day__error" role="alert" data-test="sales-error">
        <span>{{ t('salesDay.loadError') }}</span>
        <AppButton :label="t('salesDay.retry')" variant="secondary" @click="store.load()" />
      </div>
      <template v-else-if="store.state === 'ready'">
        <div class="sales-day__totals" data-test="sales-totals">
          <div class="sales-day__total"><q-icon name="payments" size="20px" /><span>{{ t('salesDay.cash') }}</span><MoneyText :amount="store.totals.cash" data-test="total-cash" /></div>
          <div class="sales-day__total"><q-icon name="credit_card" size="20px" /><span>{{ t('salesDay.card') }}</span><MoneyText :amount="store.totals.card" data-test="total-card" /></div>
          <p class="sales-day__meta">{{ t('salesDay.count', { count: store.totals.count }) }}</p>
        </div>
        <EmptyState v-if="!store.items.length" :text="t('salesDay.empty')" data-test="sales-empty" />
        <ul v-else class="sales-day__lines">
          <li v-for="item in store.items" :key="item.id">
            <button type="button" class="sales-day__item" data-test="sale-row" @click="open(item)">
              <span class="sales-day__item-main">
                <span>{{ t('salesDay.number', { number: item.number }) }}</span>
                <span class="sales-day__meta">{{ t('salesDay.meta', { time: timeOf(item.completed_at), cashier: item.cashier?.username ?? t('salesDay.deletedUser') }) }}</span>
              </span>
              <StatusPill
                :tone="item.status === 'voided' ? 'danger' : 'done'"
                :icon="item.status === 'voided' ? 'block' : 'check_circle'"
                :label="t(`salesDay.${item.status}`)"
              />
              <MoneyText :amount="item.total" />
            </button>
          </li>
        </ul>
      </template>
    </template>
  </q-page>
</template>

<style scoped>
.sales-day { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); }
.sales-day__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.sales-day__subtitle { font-size: var(--text-xl); margin: 0; }
.sales-day__detail, .sales-day__void { display: flex; flex-direction: column; gap: var(--space-3); align-items: stretch; }
.sales-day__meta { color: var(--ink-2); font-size: var(--text-sm); margin: 0; }
.sales-day__error { color: var(--danger); margin: 0; display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.sales-day__notice { color: var(--ink); margin: 0; }
.sales-day__lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.sales-day__line, .sales-day__row { display: flex; justify-content: space-between; gap: var(--space-2); align-items: baseline; }
.sales-day__totals { display: flex; gap: var(--space-4); flex-wrap: wrap; align-items: center; }
.sales-day__total { display: flex; gap: var(--space-2); align-items: center; font-size: var(--text-md); }
.sales-day__item {
  width: 100%; min-height: var(--touch); display: flex; align-items: center; gap: var(--space-3); padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; text-align: left;
}
.sales-day__item-main { flex: 1; display: flex; flex-direction: column; }
.sales-day__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.sales-day__input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-md); color: var(--ink); background: var(--surface); }
</style>
