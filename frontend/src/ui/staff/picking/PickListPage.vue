<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { usePickListStore, usePickQueueStore } from '../../../core/stores/picking'
import { useSessionStore } from '../../../core/stores/session'
import { formatPlacedTime, groupByZone, isShortPick } from '../../../core/domain/picking'
import { telLink } from '../../../core/domain/adminOrders'
import { formatQty } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import { hasAnyRole } from '../../../core/auth/access'
import type { PickLine } from '../../../core/api/picking'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import WeighPad from './WeighPad.vue'
import ProblemSheet from './ProblemSheet.vue'
import CountdownText from '../../base/CountdownText.vue'
import { isClosedLine } from '../../../core/domain/substitution'
import { canPack, nothingToPack } from '../../../core/domain/packing'
import { usePackingStore } from '../../../core/stores/packing'
import BagSheet from './BagSheet.vue'
import OrderChatButton from '../../chat/OrderChatButton.vue'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const packing = usePackingStore()
const bagSheetOpen = ref(false)
const store = usePickListStore()
const session = useSessionStore()
const cameraOpen = ref(false)
const notFoundId = ref<string | null>(null)
const notFoundLine = computed(() => (notFoundId.value ? store.lines.find((line) => line.id === notFoundId.value) ?? null : null))
const productIds = computed(() => store.lines.map((line) => line.product_id))
function subName(line: PickLine) {
  const sub = line.request?.substitute
  if (!sub) return null
  return locale.value === 'ru' ? sub.name_ru : sub.name_uz
}
function originalName(line: PickLine) {
  const original = line.substitute_for ? store.lines.find((item) => item.id === line.substitute_for) : undefined
  return original ? nameOf(original) : null
}
function markOut() {
  if (notFoundId.value) store.markOut(notFoundId.value)
  notFoundId.value = null
}
function pickLess(qty: string) {
  if (notFoundId.value) store.pickShort(notFoundId.value, qty)
  notFoundId.value = null
}
const paymentMethods = ['cash', 'transfer', 'click', 'payme']
const paymentKey = computed(() => {
  const method = store.list?.payment_method
  return method && paymentMethods.includes(method) ? `picking.slip.paymentMethods.${method}` : null
})
function offer(productId: string, qty: string) {
  if (notFoundId.value) store.substitute(notFoundId.value, productId, qty)
  notFoundId.value = null
}
const weighingLine = computed(() => (store.weighingId ? store.lines.find((line) => line.id === store.weighingId) ?? null : null))
const online = ref(globalThis.navigator?.onLine !== false)
const orderId = computed(() => String(route.params.id ?? ''))
const groups = computed(() => groupByZone(store.lines))
const policyKey = computed(() => {
  const policy = store.list?.substitution_policy
  return policy === 'call_me' || policy === 'best_match' || policy === 'no_substitute' ? `picking.policy.${policy}` : null
})

function nameOf(line: PickLine) {
  return locale.value === 'ru' ? line.name_ru : line.name_uz
}
function qtyOf(line: PickLine) {
  const unit = t(`cart.units.${line.unit}`)
  const text = formatQty(line.requested_qty, unit)
  if (line.is_weighed && line.status === 'picked' && line.picked_qty) return t('picking.weigh.weighedLine', { requested: text, picked: formatQty(line.picked_qty, unit) })
  if (isShortPick(line) && line.picked_qty) return t('picking.problem.shortLine', { requested: text, picked: formatQty(line.picked_qty, unit) })
  return line.is_weighed ? t('picking.weighed', { qty: text }) : text
}
const myId = computed(() => session.me?.id ?? null)
const lockedOut = computed(() => {
  const picker = store.list?.picker
  if (!picker || picker.id === myId.value) return false
  return !hasAnyRole(session.roles ?? null, ['operator', 'owner', 'admin'])
})
const checksDisabled = computed(() => !store.canPick || lockedOut.value)
function tap(line: PickLine) {
  if (line.is_weighed && line.status !== 'picked') {
    if (line.weight_approval !== 'pending') store.weighingId = line.id
    return
  }
  store.toggle(line.id)
}
function submitWeight(qty: string) {
  if (store.weighingId) store.weigh(store.weighingId, qty)
  store.weighingId = null
}
const queue = usePickQueueStore()
const needsStart = computed(() => store.list?.status === 'confirmed' && !store.list.picker)
async function start() {
  await queue.claim(orderId.value)
}
const packable = computed(() => !lockedOut.value && canPack(store.lines, store.pendingCount, store.list?.status))
const closeDoneMs = 1200
const closeStep = ref<'idle' | 'asking' | 'done'>('idle')
const closable = computed(() => closeStep.value === 'done' || (!lockedOut.value && nothingToPack(store.lines, store.pendingCount, store.list?.status)))
let leaveTimer: ReturnType<typeof setTimeout> | null = null
async function closeEmpty() {
  if (store.closing) return
  const ok = await store.closeEmpty()
  if (!ok) {
    closeStep.value = 'idle'
    load()
    return
  }
  closeStep.value = 'done'
  leaveTimer = setTimeout(() => void router.replace('/staff/picking'), closeDoneMs)
}
function openBags() {
  if (packable.value) bagSheetOpen.value = true
}
async function pack(bags: number) {
  const slip = await packing.pack(orderId.value, bags)
  if (slip) {
    bagSheetOpen.value = false
    await router.push({ name: 'staff-pick-slip', params: { id: slip.id } })
    return
  }
  bagSheetOpen.value = false
  load()
}
const percent = computed(() => (store.progress.total ? Math.round((store.progress.done * 100) / store.progress.total) : 0))
function load() {
  if (!myId.value || !orderId.value) return
  void store.open(orderId.value, myId.value)
}
function onOnline() {
  online.value = true
  void store.flush()
}
function onOffline() {
  online.value = false
}

onMounted(() => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
})
watch(orderId, () => packing.clearPack(), { immediate: true })
watch([myId, orderId], load, { immediate: true })
onBeforeUnmount(() => {
  if (leaveTimer) clearTimeout(leaveTimer)
  packing.clearPack()
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
})
</script>

<template>
  <q-page class="pick">
    <header class="pick__header">
      <div class="pick__head-row">
        <router-link to="/staff/picking" class="pick__back" :aria-label="t('picking.back')" data-test="pick-back"><q-icon name="arrow_back" size="24px" /></router-link>
        <div v-if="store.list" class="pick__head-text">
          <h1 class="pick__title" data-test="pick-title">{{ t('staffOrders.orderNo', { number: store.list.number }) }}</h1>
          <span class="pick__sub" data-test="pick-customer">{{ t('picking.customerAt', { name: store.list.customer_first_name ?? t('picking.customerUnknown'), time: formatPlacedTime(store.list.placed_at, locale) }) }}</span>
        </div>
        <a v-if="store.list?.customer_phone" class="pick__call" :href="telLink(store.list.customer_phone)" :aria-label="t('picking.problem.call')" :title="t('picking.problem.call')" data-test="pick-call"><q-icon name="o_call" size="22px" /></a>
        <OrderChatButton v-if="store.list" class="pick__chat" icon-only :label="t('picking.problem.write')" :order-id="store.list.id" :order-number="store.list.number" :customer-name="store.list.customer_first_name" />
        <span v-if="store.list" class="pick__progress" data-test="pick-progress">{{ t('picking.progress', { done: store.progress.done, total: store.progress.total }) }}</span>
      </div>
      <div
        v-if="store.list"
        class="pick__bar"
        role="progressbar"
        :aria-label="t('picking.progressLabel')"
        aria-valuemin="0"
        :aria-valuemax="store.progress.total"
        :aria-valuenow="store.progress.done"
        data-test="pick-bar"
      >
        <div class="pick__bar-fill" :style="{ width: `${percent}%` }" />
      </div>
      <div v-if="store.list && (store.list.landmark || paymentKey || store.list.note)" class="pick__facts" data-test="pick-facts">
        <span v-if="store.list.landmark" class="pick__fact" data-test="pick-landmark"><q-icon name="o_place" size="18px" :title="t('picking.slip.address')" />{{ store.list.landmark }}</span>
        <span v-if="paymentKey" class="pick__fact" data-test="pick-payment"><q-icon name="o_payments" size="18px" />{{ t(paymentKey) }}</span>
        <span v-if="store.list.note" class="pick__fact pick__fact--note" data-test="pick-note"><q-icon name="o_sticky_note_2" size="18px" />{{ t('picking.slip.note', { note: store.list.note }) }}</span>
      </div>
    </header>

    <p v-if="needsStart" class="pick__banner" role="status" data-test="pick-start-hint"><q-icon name="info" size="18px" />{{ t('picking.startHint') }}</p>
    <p v-if="queue.errorCode && needsStart" class="pick__error" role="alert" data-test="pick-start-error">{{ translateErrorCode(t, queue.errorCode) }}</p>
    <p v-if="!online" class="pick__banner" role="status" data-test="pick-offline"><q-icon name="cloud_off" size="18px" />{{ t('picking.offline') }}</p>
    <p v-if="store.pendingCount > 0" class="pick__banner" role="status" data-test="pick-pending"><q-icon name="sync" size="18px" />{{ t('picking.pending', { n: store.pendingCount }) }}</p>
    <p v-if="store.errorCode && store.state === 'ready'" class="pick__error" role="alert" data-test="pick-error">{{ translateErrorCode(t, store.errorCode) }}</p>
    <p v-if="packing.packError" class="pick__error" role="alert" data-test="pack-error">{{ translateErrorCode(t, packing.packError) }}</p>

    <p v-if="store.closeError" class="pick__error" role="alert" data-test="pick-close-error">{{ translateErrorCode(t, store.closeError) }}</p>
    <div v-if="closable && closeStep !== 'done'" class="pick__notice" role="status" data-test="pick-nothing-left">
      <q-icon name="o_report_problem" size="22px" />
      <div class="pick__notice-text">
        <span class="pick__notice-title">{{ t('picking.closeEmpty.notice') }}</span>
        <span>{{ t('picking.closeEmpty.hint') }}</span>
      </div>
    </div>

    <p v-if="store.state === 'loading'" data-test="pick-loading">{{ t('picking.loading') }}</p>
    <div v-else-if="store.state === 'error'" data-test="pick-load-error">
      <p>{{ store.errorCode ? translateErrorCode(t, store.errorCode) : t('picking.loadListError') }}</p>
      <AppButton variant="secondary" :label="t('picking.retry')" @click="load" />
    </div>
    <p v-else-if="store.list && store.lines.length === 0" data-test="pick-empty">{{ t('picking.emptyList') }}</p>
    <div v-else-if="store.list" class="pick__lines">
      <section v-for="group in groups" :key="group.zone ?? '-'" class="pick__zone" data-test="pick-zone">
        <h2 class="pick__zone-title">{{ group.zone ? t('picking.zone', { zone: group.zone }) : t('picking.noZone') }}</h2>
        <div
          v-for="line in group.lines"
          :key="line.id"
          class="pick__row"
          :class="{ 'pick__row--done': line.status === 'picked', 'pick__row--closed': isClosedLine(line.status), 'pick__row--unresolved': packing.unresolved.includes(line.id) }"
          data-test="pick-line"
          :data-status="line.status"
        >
          <span class="pick__shelf">{{ line.shelf_location }}</span>
          <div class="pick__text">
            <span class="pick__name">{{ nameOf(line) }}</span>
            <span class="pick__qty" data-test="pick-qty">{{ qtyOf(line) }}</span>
            <span v-if="packing.unresolved.includes(line.id)" class="pick__await" data-test="pick-unresolved"><q-icon name="error_outline" size="16px" />{{ t('picking.pack.unresolved') }}</span>
            <span v-if="line.weight_approval === 'pending'" class="pick__await" data-test="pick-awaiting"><q-icon name="hourglass_empty" size="16px" />{{ t('picking.weigh.awaiting') }}</span>
            <span v-if="line.status === 'out'" class="pick__closed" data-test="pick-out"><q-icon name="remove_shopping_cart" size="16px" />{{ t('picking.sub.out') }}</span>
            <span v-else-if="line.status === 'substituted'" class="pick__closed" data-test="pick-substituted"><q-icon name="swap_horiz" size="16px" />{{ t('picking.sub.substituted') }}</span>
            <span v-if="originalName(line)" class="pick__qty" data-test="pick-substitute-of">{{ t('picking.sub.substituteOf', { name: originalName(line) }) }}</span>
            <span v-if="line.request?.kind === 'substitute'" class="pick__await" data-test="pick-sub-pending"><q-icon name="hourglass_empty" size="16px" />{{ subName(line) ? t('picking.sub.asked', { name: subName(line) }) : t('picking.sub.askedPending') }}<CountdownText v-if="line.request.expires_at" :expires-at="line.request.expires_at" text-key="picking.sub.countdown" /></span>
            <span v-else-if="line.weight_approval === 'rejected' && line.status !== 'picked'" class="pick__await" data-test="pick-rejected"><q-icon name="block" size="16px" />{{ t('picking.weigh.rejected') }}</span>
          </div>
          <button v-if="line.status === 'pending' && !line.request" type="button" class="pick__problem" :disabled="checksDisabled" :aria-label="t('picking.problem.button')" :title="t('picking.problem.button')" data-test="pick-not-found" @click="notFoundId = line.id"><q-icon name="o_report_problem" size="22px" /></button>
          <button
            v-if="!isClosedLine(line.status)"
            type="button"
            class="pick__check"
            :class="{ 'pick__check--on': line.status === 'picked' }"
            :aria-pressed="line.status === 'picked'"
            :aria-label="line.status === 'picked' ? t('picking.unpick', { name: nameOf(line) }) : line.is_weighed ? t('picking.weigh.open', { name: nameOf(line) }) : t('picking.pick', { name: nameOf(line) })"
            :disabled="checksDisabled || line.weight_approval === 'pending' || Boolean(line.request)"
            data-test="pick-check"
            @click="tap(line)"
          >
            <q-icon :name="line.status === 'picked' ? 'check' : line.is_weighed ? 'scale' : 'check'" size="26px" />
          </button>
        </div>
      </section>
      <p v-if="policyKey" class="pick__policy" data-test="pick-policy"><q-icon name="info" size="16px" />{{ t(policyKey) }}</p>
    </div>

    <BarcodeScanner v-if="cameraOpen" data-test="pick-camera" @scanned="store.scan($event)" />
    <BarcodeScanner v-if="!cameraOpen" class="pick__wedge" :reader-factory="() => null" @scanned="store.scan($event)" />

    <ProblemSheet
      v-if="notFoundLine && store.list"
      :key="notFoundLine.id"
      :line="notFoundLine"
      :name="nameOf(notFoundLine)"
      :policy="store.list.substitution_policy ?? null"
      :exclude-ids="productIds"
      :order-id="store.list.id"
      :order-number="store.list.number"
      :customer-name="store.list.customer_first_name"
      :customer-phone="store.list.customer_phone ?? null"
      :policy-text="policyKey ? t(policyKey) : null"
      @less="pickLess"
      @out="markOut"
      @substitute="offer"
      @cancel="notFoundId = null"
    />
    <BagSheet v-if="bagSheetOpen" :pending="packing.packing" @submit="pack" @cancel="bagSheetOpen = false" />
    <WeighPad v-if="weighingLine" :line="weighingLine" :name="nameOf(weighingLine)" :overweight-pct="store.list?.overweight_pct ?? null" @submit="submitWeight" @cancel="store.weighingId = null" />

    <footer v-if="closable" class="pick__footer">
      <p v-if="closeStep === 'done'" class="pick__closed-done" role="status" data-test="pick-close-done"><q-icon name="check_circle" size="22px" />{{ t('picking.closeEmpty.done') }}</p>
      <div v-else-if="closeStep === 'asking'" class="pick__done" role="alertdialog" :aria-label="t('picking.closeEmpty.ask')" data-test="pick-close-confirm">
        <span class="pick__ask">{{ t('picking.closeEmpty.ask') }}</span>
        <div class="pick__ask-actions">
          <AppButton variant="quiet" size="lg" :label="t('picking.closeEmpty.no')" :disabled="store.closing" data-test="pick-close-no" @click="closeStep = 'idle'" />
          <AppButton variant="danger" size="lg" :label="t('picking.closeEmpty.yes')" :loading="store.closing" :disabled="store.closing" data-test="pick-close-yes" @click="closeEmpty" />
        </div>
      </div>
      <div v-else class="pick__done">
        <AppButton variant="danger" size="lg" block icon="o_cancel" :label="t('picking.closeEmpty.button')" data-test="pick-close-empty" @click="closeStep = 'asking'" />
      </div>
    </footer>
    <footer v-else class="pick__footer">
      <button type="button" class="pick__scan" :aria-label="t('picking.scan')" :aria-pressed="cameraOpen" data-test="pick-scan" @click="cameraOpen = !cameraOpen"><q-icon name="qr_code_scanner" size="24px" /></button>
      <div class="pick__done">
        <AppButton v-if="needsStart" size="lg" block icon="play_arrow" :label="t('picking.start')" :loading="queue.claimingId !== null" :disabled="queue.claimingId !== null" data-test="pick-start" @click="start" />
        <AppButton
          v-else
          size="lg"
          block
          :disabled="!packable || packing.packing"
          :loading="packing.packing"
          :label="store.progress.left > 0 ? t('picking.doneLeft', { n: store.progress.left }) : t('picking.done')"
          data-test="pick-done"
          @click="openBags"
        />
      </div>
    </footer>
  </q-page>
</template>

<style scoped>
.pick__facts { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-4); margin-left: var(--space-2); }
.pick__fact { display: flex; align-items: flex-start; gap: var(--space-2); font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); overflow-wrap: anywhere; }
.pick__fact--note { color: var(--ink); }
.pick__call { flex: 0 0 auto; display: flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); border: 1px solid var(--primary); border-radius: var(--radius-md); background: var(--surface); color: var(--primary); text-decoration: none; }
.pick__chat { flex: 0 0 auto; margin-right: var(--space-2); }
.pick { display: flex; flex-direction: column; min-height: 100%; background: var(--ground); padding-bottom: calc(120px + env(safe-area-inset-bottom)); }
.pick__header { background: var(--surface); border-bottom: 1px solid var(--line); padding: var(--space-2) var(--space-4) var(--space-3) var(--space-2); display: flex; flex-direction: column; gap: var(--space-2); }
.pick__head-row { display: flex; align-items: center; gap: var(--space-1); }
.pick__back { text-decoration: none; width: var(--touch); height: var(--touch); display: flex; align-items: center; justify-content: center; color: var(--ink); }
.pick__head-text { display: flex; flex-direction: column; flex: 1 1 auto; }
.pick__title { font-size: var(--text-xl); font-weight: 800; margin: 0; line-height: 1.3; }
.pick__sub { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.pick__progress { white-space: nowrap; font-size: var(--text-xl); font-weight: 800; font-variant-numeric: tabular-nums; }
.pick__bar { height: 8px; border-radius: var(--radius-pill); background: var(--line); margin-left: var(--space-2); overflow: hidden; }
.pick__bar-fill { height: 8px; background: var(--primary); border-radius: var(--radius-pill); }
.pick__banner { display: flex; align-items: center; gap: var(--space-2); margin: var(--space-2) var(--space-3) 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); background: var(--attention-tint); font-size: var(--text-sm); font-weight: 600; }
.pick__error { margin: var(--space-2) var(--space-3) 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); background: var(--danger-tint); color: var(--danger); font-weight: 600; }
.pick__lines { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) var(--space-3) 0; }
.pick__zone { display: flex; flex-direction: column; gap: var(--space-2); }
.pick__zone-title { font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); margin: var(--space-1) var(--space-1) 0; }
.pick__row { display: flex; align-items: center; gap: var(--space-3); min-height: 64px; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-2) var(--space-2) var(--space-2) var(--space-3); }
.pick__row--done { background: var(--primary-tint); border-color: var(--primary); }
.pick__row--closed { background: var(--ground); }
.pick__row--unresolved { border: 2px solid var(--attention); }
.pick__closed { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); }
.pick__shelf { width: 50px; font-family: var(--font-mono); font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); }
.pick__text { flex: 1 1 auto; display: flex; flex-direction: column; min-width: 0; }
.pick__name { font-size: var(--text-lg); font-weight: 700; }
.pick__qty { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.pick__await { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-sm); font-weight: 700; color: var(--attention); }
.pick__problem { flex: 0 0 auto; display: flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--attention-tint); color: var(--ink); font: inherit; font-size: var(--text-sm); font-weight: 700; cursor: pointer; }
.pick__problem:disabled { opacity: 0.5; cursor: not-allowed; }
.pick__check { width: 52px; height: 52px; flex: 0 0 auto; border-radius: var(--radius-pill); border: 2px solid var(--primary); background: var(--surface); color: var(--primary); display: flex; align-items: center; justify-content: center; padding: 0; }
.pick__check--on { background: var(--primary); color: var(--ink-inverse); }
.pick__policy { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--space-1); font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); margin: 0; }
.pick__wedge { display: none; }
.pick__footer { position: fixed; left: 0; right: 0; bottom: 0; display: flex; gap: var(--space-3); padding: var(--space-3) var(--space-4) calc(var(--space-5) + env(safe-area-inset-bottom)); background: var(--surface); border-top: 1px solid var(--line); }
.pick__scan { width: var(--touch-lg); height: var(--touch-lg); flex: 0 0 auto; border-radius: var(--radius-md); border: 1px solid var(--line-strong); background: var(--surface); display: flex; align-items: center; justify-content: center; padding: 0; }
.pick__done { flex: 1 1 auto; display: flex; flex-direction: column; gap: var(--space-1); }
.pick__notice { display: flex; align-items: flex-start; gap: var(--space-2); margin: var(--space-2) var(--space-3) 0; padding: var(--space-3); border: 1px solid var(--attention); border-radius: var(--radius-md); background: var(--attention-tint); color: var(--ink); }
.pick__notice-text { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-md); font-weight: 600; }
.pick__notice-title { font-weight: 800; }
.pick__ask { font-size: var(--text-md); font-weight: 700; }
.pick__ask-actions { display: flex; gap: var(--space-2); }
.pick__ask-actions > :deep(.app-button) { flex: 1 1 0; }
.pick__closed-done { flex: 1 1 auto; display: flex; align-items: center; justify-content: center; gap: var(--space-2); min-height: var(--touch-lg); margin: 0; font-size: var(--text-lg); font-weight: 800; color: var(--primary); }
.pick__sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.pick__shelf:empty { display: none; }
@media (max-width: 599px) {
  .pick__row { gap: var(--space-2); min-height: 60px; }
  .pick__name { font-size: var(--text-md); line-height: 20px; }
  .pick__check { width: 48px; height: 48px; }
  .pick__title { font-size: var(--text-lg); }
}
</style>
