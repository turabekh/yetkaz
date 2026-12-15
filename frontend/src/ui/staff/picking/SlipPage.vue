<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { usePackingStore } from '../../../core/stores/packing'
import { formatQty } from '../../../core/domain/quantity'
import { formatOrderDate } from '../../../core/domain/orders'
import { telLink } from '../../../core/domain/adminOrders'
import { formatMoney } from '../../../core/domain/money'
import { isPrepaid, slipBackTarget, subtotalChanged } from '../../../core/domain/packing'
import { translateErrorCode } from '../../../core/i18n/errors'
import type { SlipChange, SlipLine } from '../../../core/api/picking'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import SendPanel from './SendPanel.vue'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const printClass = 'slip-print'
const store = usePackingStore()
const orderId = computed(() => String(route.params.id ?? ''))
const slip = computed(() => (store.slip?.id === orderId.value ? store.slip : null))
const paid = computed(() => (slip.value ? isPrepaid(slip.value) : false))
const ru = computed(() => locale.value === 'ru')
const itemsOpen = ref(false)
let openedForPrint = false

function unit(value: string) {
  return t(`cart.units.${value}`)
}
function lineName(line: SlipLine) {
  return ru.value ? line.name_ru || line.name_uz : line.name_uz
}
function lineQty(line: SlipLine) {
  return t('picking.slip.lineQty', { qty: formatQty(line.final_qty, unit(line.unit)), price: formatMoney(line.unit_price, t('money.unit')) })
}
function substituteFor(line: SlipLine) {
  return ru.value ? line.substitute_for_name_ru || line.substitute_for_name : line.substitute_for_name
}
function changeText(change: SlipChange) {
  const name = ru.value ? change.name_ru || change.name : change.name
  if (change.kind === 'out') return t('picking.slip.changeOut', { name })
  if (change.kind === 'substituted') return t('picking.slip.changeSub', { name, substitute: (ru.value ? change.substitute_name_ru || change.substitute_name : change.substitute_name) ?? '' })
  if (change.kind === 'short') return t('picking.slip.changeShort', { name, from: formatQty(change.from_qty ?? '0', unit(change.unit)), to: formatQty(change.to_qty ?? '0', unit(change.unit)) })
  return t('picking.slip.changeWeight', { name, from: formatQty(change.from_qty ?? '0', unit(change.unit)), to: formatQty(change.to_qty ?? '0', unit(change.unit)) })
}
function load() {
  if (orderId.value) void store.loadSlip(orderId.value)
}
function back() {
  const previous = router.options.history.state.back
  if (typeof previous === 'string' && !previous.startsWith('/staff/picking')) return router.back()
  void router.push(slipBackTarget(route.query.from, orderId.value))
}
function onItemsToggle(event: Event) {
  itemsOpen.value = (event.target as HTMLDetailsElement).open
}
function openForPrint() {
  if (itemsOpen.value) return
  itemsOpen.value = true
  openedForPrint = true
}
function closeAfterPrint() {
  if (openedForPrint) itemsOpen.value = false
  openedForPrint = false
}
async function print() {
  openForPrint()
  await nextTick()
  window.print()
}
watch(orderId, load, { immediate: true })
onMounted(() => {
  document.body.classList.add(printClass)
  window.addEventListener('beforeprint', openForPrint)
  window.addEventListener('afterprint', closeAfterPrint)
})
onBeforeUnmount(() => {
  document.body.classList.remove(printClass)
  window.removeEventListener('beforeprint', openForPrint)
  window.removeEventListener('afterprint', closeAfterPrint)
})
</script>

<template>
  <q-page class="slip">
    <header class="slip__header no-print">
      <button type="button" class="slip__back" :aria-label="t('picking.slip.back')" data-test="slip-back" @click="back"><q-icon name="arrow_back" size="24px" /></button>
      <AppButton variant="quiet" icon="print" :label="t('picking.slip.print')" data-test="slip-print" @click="print" />
    </header>

    <p v-if="store.slipState === 'loading' && !slip" class="slip__state" data-test="slip-loading">{{ t('picking.slip.loading') }}</p>
    <div v-else-if="store.slipState === 'error' && !slip" class="slip__state" role="alert" data-test="slip-error">
      <p>{{ store.slipError ? translateErrorCode(t, store.slipError) : t('picking.slip.loadError') }}</p>
      <AppButton variant="secondary" :label="t('picking.slip.retry')" @click="load" />
    </div>
    <SendPanel v-if="slip" class="no-print" :order-id="slip.id" :order-number="slip.number" :slip-status="slip.status" />
    <article v-if="slip" class="slip__sheet" data-test="slip">
      <h1 class="slip__title" data-test="slip-title">{{ t('picking.slip.title', { number: slip.number }) }}</h1>
      <p v-if="slip.bag_count" class="slip__bags" data-test="slip-bags"><q-icon name="shopping_bag" size="22px" />{{ t('picking.slip.bags', { n: slip.bag_count }) }}</p>

      <section class="slip__section" data-test="slip-customer">
        <p class="slip__strong">{{ slip.customer.first_name ?? t('picking.slip.customerUnknown') }}</p>
        <a v-if="slip.customer.phone" class="slip__link" :href="telLink(slip.customer.phone)" data-test="slip-phone"><q-icon class="no-print" name="o_call" size="20px" /><span>{{ slip.customer.phone }}</span></a>
      </section>

      <section class="slip__section" data-test="slip-address">
        <h2 class="slip__h">{{ t('picking.slip.address') }}</h2>
        <p v-if="slip.address.landmark" class="slip__strong" data-test="slip-landmark">{{ t('picking.slip.landmark', { landmark: slip.address.landmark }) }}</p>
        <p v-if="slip.address.street || slip.address.house" data-test="slip-street">{{ t('picking.slip.addressLine', { street: slip.address.street ?? '', house: slip.address.house ?? '' }) }}</p>
        <p v-if="slip.note" data-test="slip-note">{{ t('picking.slip.note', { note: slip.note }) }}</p>
      </section>

      <details class="slip__items" :open="itemsOpen" data-test="slip-items" @toggle="onItemsToggle">
        <summary class="slip__summary" data-test="slip-items-summary"><q-icon name="o_shopping_basket" size="20px" /><span>{{ t('picking.slip.itemsCount', { n: slip.lines.length }) }}</span><q-icon class="slip__summary-chevron" name="o_expand_more" size="24px" /></summary>
        <ul class="slip__lines">
          <li v-for="line in slip.lines" :key="line.id" class="slip__line" :data-status="line.status" data-test="slip-line">
            <div class="slip__line-text">
              <span class="slip__strong">{{ lineName(line) }}</span>
              <span v-if="line.status === 'out'" class="slip__muted" data-test="slip-line-out">{{ t('picking.slip.outLine') }}</span>
              <span v-else-if="line.status === 'substituted'" class="slip__muted" data-test="slip-line-replaced">{{ t('picking.sub.substituted') }}</span>
              <span v-else class="slip__muted" data-test="slip-line-qty">{{ lineQty(line) }}</span>
              <span v-if="substituteFor(line)" class="slip__muted" data-test="slip-line-sub">{{ t('picking.slip.substituteFor', { name: substituteFor(line) }) }}</span>
            </div>
            <MoneyText :amount="line.line_total" size="md" />
          </li>
        </ul>
      </details>

      <section v-if="slip.changes.length > 0" class="slip__section" data-test="slip-changes">
        <h2 class="slip__h">{{ t('picking.slip.changes') }}</h2>
        <ul class="slip__changes">
          <li v-for="change in slip.changes" :key="`${change.kind}-${change.item_id}`" :data-kind="change.kind" data-test="slip-change">
            <q-icon :name="change.kind === 'out' ? 'remove_shopping_cart' : change.kind === 'substituted' ? 'swap_horiz' : change.kind === 'short' ? 'remove_circle_outline' : 'scale'" size="18px" />{{ changeText(change) }}
          </li>
        </ul>
      </section>

      <dl class="slip__totals">
        <template v-if="slip.original_subtotal !== null && subtotalChanged(slip)">
          <dt>{{ t('picking.slip.originalSubtotal') }}</dt><dd data-test="slip-original"><s><MoneyText :amount="slip.original_subtotal" size="md" /></s></dd>
        </template>
        <dt>{{ t('picking.slip.subtotal') }}</dt><dd data-test="slip-subtotal"><MoneyText :amount="slip.subtotal" size="md" /></dd>
        <dt>{{ t('picking.slip.deliveryFee') }}</dt><dd data-test="slip-fee"><MoneyText :amount="slip.delivery_fee" size="md" /></dd>
        <dt class="slip__strong">{{ t('picking.slip.total') }}</dt><dd data-test="slip-total"><MoneyText :amount="slip.total" size="lg" /></dd>
      </dl>

      <div class="slip__collect" data-test="slip-collect">
        <template v-if="paid"><q-icon name="check_circle" size="28px" /><span data-test="slip-paid">{{ t('picking.slip.paid') }}</span></template>
        <template v-else><span>{{ t('picking.slip.collect') }}</span><MoneyText :amount="slip.amount_to_collect" size="xl" data-test="slip-collect-amount" /></template>
      </div>
      <p class="slip__strong" data-test="slip-payment">{{ t('picking.slip.payment', { method: t(`picking.slip.paymentMethods.${slip.payment_method}`) }) }}</p>
      <p v-if="slip.packed_at" class="slip__muted" data-test="slip-packed">
        {{ slip.packer_name ? t('picking.slip.packedBy', { name: slip.packer_name, time: formatOrderDate(slip.packed_at, locale) }) : t('picking.slip.packedAt', { time: formatOrderDate(slip.packed_at, locale) }) }}
      </p>
    </article>
  </q-page>
</template>

<style scoped>
.slip { display: flex; flex-direction: column; min-height: 100%; background: var(--ground); padding-bottom: var(--space-6); }
.slip__header { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); padding: var(--space-2) var(--space-4) var(--space-2) var(--space-2); background: var(--surface); border-bottom: 1px solid var(--line); }
.slip__back { border: 0; background: transparent; cursor: pointer; width: var(--touch); height: var(--touch); display: flex; align-items: center; justify-content: center; color: var(--ink); }
.slip__state { padding: var(--space-4); }
.slip__sheet { display: flex; flex-direction: column; gap: var(--space-3); margin: var(--space-3); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.slip__title { margin: 0; font-size: var(--text-xl); font-weight: 800; }
.slip__bags { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-lg); font-weight: 700; }
.slip__section { display: flex; flex-direction: column; gap: var(--space-1); }
.slip__section p { margin: 0; }
.slip__h { margin: 0; font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); }
.slip__strong { font-weight: 700; }
.slip__muted { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.slip__link { min-height: var(--touch); display: inline-flex; align-items: center; gap: var(--space-2); color: var(--primary); font-weight: 700; }
.slip__section[data-test="slip-customer"] { flex-direction: row; align-items: center; justify-content: space-between; gap: var(--space-3); }
.slip__items { border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.slip__summary { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); font-weight: 700; cursor: pointer; list-style: none; }
.slip__summary::-webkit-details-marker { display: none; }
.slip__summary-chevron { margin-left: auto; color: var(--ink-2); }
.slip__items[open] .slip__summary-chevron { transform: rotate(180deg); }
.slip__lines, .slip__changes { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.slip__line { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); padding-bottom: var(--space-2); border-bottom: 1px solid var(--line); }
.slip__line-text { display: flex; flex-direction: column; min-width: 0; }
.slip__changes li { display: flex; align-items: center; gap: var(--space-2); font-weight: 600; }
.slip__totals { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; }
.slip__totals dd { margin: 0; text-align: right; }
.slip__collect { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3); border-radius: var(--radius-md); background: var(--primary-tint); border: 2px solid var(--primary); font-size: var(--text-xl); font-weight: 800; }
@media print {
  .no-print { display: none !important; }
  .slip { background: white; color: black; padding: 0; }
  .slip__sheet { margin: 0; border: 0; background: white; color: black; }
  .slip__collect { background: white; border-color: black; color: black; }
  .slip__muted, .slip__h, .slip__link { color: black; }
  .slip__items { border: 0; }
  .slip__summary-chevron { display: none; }
  .slip__items::details-content { content-visibility: visible; display: block; }
}
</style>

<style>
@media print {
  body.slip-print .q-header { display: none !important; }
  body.slip-print .q-page-container { padding-top: 0 !important; }
}
</style>
