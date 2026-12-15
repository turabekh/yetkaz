<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { BoardCard } from '../../../core/api/operations'
import { telLink } from '../../../core/domain/adminOrders'
import { canAssignFromBoard, canMarkTransfer, flagLook, transferRowFor } from '../../../core/domain/operations'
import { formatMoney, formatMoneyAmount } from '../../../core/domain/money'
import { formatElapsed } from '../../../core/domain/elapsed'
import { translateErrorCode } from '../../../core/i18n/errors'
import { usePaymentsStore } from '../../../core/stores/payments'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import YandexAssign from '../../admin/orders/YandexAssign.vue'
import PickEntryLink from '../picking/PickEntryLink.vue'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'

const props = defineProps<{ card: BoardCard; fresh: boolean; drawerOpen?: boolean }>()
const emit = defineEmits<{ open: [id: string]; changed: [] }>()
const { t } = useI18n()
const payments = usePaymentsStore()
const adminOrder = useAdminOrderStore()
const yandexOpen = ref(false)
const yandexState = computed(() => (adminOrder.orderId === props.card.id ? adminOrder.state : 'error'))
const isYandex = computed(() => props.card.delivery_provider === 'yandex')
const transferOpen = ref(false)
const amountText = ref('')
const noteText = ref('')
const dueChanged = computed(() => (payments.dueChanged?.id === props.card.id ? payments.dueChanged.amount : null))
const errorText = computed(() => (payments.actionErrorCode ? translateErrorCode(t, payments.actionErrorCode) : t('operations.transferError')))
watch(() => props.drawerOpen, (drawer) => {
  if (drawer) yandexOpen.value = false
})
watch(dueChanged, (amount) => {
  if (amount !== null) amountText.value = String(amount)
})
const name = computed(() => props.card.customer.first_name ?? t('operations.customerUnknown'))
const ageText = computed(() => formatElapsed(t, props.card.age_minutes))
const shownFlags = computed(() => (props.card.flags.includes('late') ? props.card.flags.filter((flag) => flag !== 'stuck') : props.card.flags))
const transferResult = computed(() => {
  if (payments.doneId === props.card.id) return 'done'
  if (payments.dueChanged?.id === props.card.id) return 'changed'
  if (payments.actionErrorId === props.card.id) return 'error'
  return null
})

function openFromCard(event: MouseEvent) {
  const target = event.target as Element | null
  if (target?.closest('a, button, input, textarea, label, .ops-card__panel')) return
  emit('open', props.card.id)
}

function openTransfer() {
  payments.clearActionError()
  amountText.value = String(props.card.amount_due)
  noteText.value = ''
  transferOpen.value = true
}

function openYandex() {
  yandexOpen.value = true
  void adminOrder.load(props.card.id)
}

function yandexDone() {
  yandexOpen.value = false
  emit('changed')
}

async function confirmTransfer() {
  const row = transferRowFor(props.card)
  const due = dueChanged.value
  if (await payments.markReceived(due === null ? row : { ...row, amount_due: due }, amountText.value, noteText.value)) {
    transferOpen.value = false
    emit('changed')
  } else if (dueChanged.value !== null) emit('changed')
}
</script>

<template>
  <article class="ops-card" :class="{ 'ops-card--fresh': fresh }" :data-test="`card-${card.id}`" @click="openFromCard">
    <header class="ops-card__head">
      <button type="button" class="ops-card__open" :title="t('operations.details')" data-test="card-details" @click="emit('open', card.id)">
        <span class="ops-card__number" data-test="card-number">{{ t('operations.number', { number: card.number }) }}</span>
        <span class="ops-card__name" data-test="card-customer">{{ name }}</span>
        <q-icon name="o_chevron_right" size="20px" class="ops-card__chevron" />
      </button>
      <StatusPill v-if="fresh" tone="info" icon="o_fiber_new" :label="t('operations.fresh')" data-test="card-fresh" />
      <a v-if="card.customer.phone" :href="telLink(card.customer.phone)" class="ops-card__call" :aria-label="t('operations.callLabel', { name })" :title="t('operations.callLabel', { name })" data-test="card-call">
        <q-icon name="o_call" size="22px" />
      </a>
    </header>
    <p v-if="card.landmark" class="ops-card__muted" data-test="card-landmark">{{ t('operations.landmark', { landmark: card.landmark }) }}</p>
    <p class="ops-card__ages">
      <span class="ops-card__age" :class="{ 'ops-card__strong': card.flags.includes('late') }" :aria-label="t('operations.ageLabel', { time: ageText })" data-test="card-age"><q-icon name="o_schedule" size="16px" /><span>{{ ageText }}</span></span>
      <span v-if="card.status_minutes !== card.age_minutes" class="ops-card__muted" data-test="card-status-age">{{ t('operations.statusAge', { time: formatElapsed(t, card.status_minutes) }) }}</span>
    </p>
    <ul v-if="shownFlags.length" class="ops-card__flags">
      <li v-for="flag in shownFlags" :key="flag">
        <StatusPill :tone="flagLook(flag).tone" :icon="flagLook(flag).icon" :label="t(`operations.flags.${flag}`)" :data-test="`flag-${flag}`" />
      </li>
    </ul>
    <p v-if="card.total === card.amount_due" class="ops-card__sum" data-test="card-total">{{ t('operations.totalMethod', { amount: formatMoney(card.total, t('money.unit')), method: t(`operations.method.${card.payment_method}`) }) }}</p>
    <template v-else>
      <dl class="ops-card__money">
        <dt>{{ t('operations.total') }}</dt><dd><MoneyText :amount="card.total" data-test="card-total" /></dd>
        <dt>{{ t('operations.due') }}</dt><dd><MoneyText :amount="card.amount_due" data-test="card-due" /></dd>
      </dl>
      <p class="ops-card__muted" data-test="card-method">{{ t(`operations.method.${card.payment_method}`) }}</p>
    </template>
    <p v-if="card.pending_requests > 0" class="ops-card__muted" data-test="card-requests">
      <q-icon name="o_pending_actions" size="20px" />
      <span>{{ t('operations.pendingRequests', { n: card.pending_requests }) }}</span>
    </p>
    <p v-if="card.picker" class="ops-card__muted" data-test="card-picker">{{ t('operations.picker', { name: card.picker.name ?? t('operations.noName') }) }}</p>
    <p v-if="card.courier" class="ops-card__muted" data-test="card-courier">{{ t('operations.courier', { name: card.courier.name ?? t('operations.noName') }) }}</p>
    <p v-if="card.delivery_auto" class="ops-card__yandex"><StatusPill tone="info" icon="o_bolt" :label="t('dispatch.auto')" data-test="card-auto" /></p>
    <p v-if="card.status === 'packed' && card.dispatch_hold && !card.courier && !card.delivery_provider" class="ops-card__muted" role="status" data-test="card-hold">
      <q-icon name="o_hourglass_empty" size="20px" />
      <span>{{ t(`dispatch.hold.${card.dispatch_hold}`) }}</span>
    </p>
    <p v-if="isYandex" class="ops-card__yandex" data-test="card-yandex">
      <StatusPill tone="info" icon="o_local_shipping" :label="t('yandex.badge')" data-test="card-yandex-badge" />
      <a v-if="card.tracking_url" :href="card.tracking_url" target="_blank" rel="noopener noreferrer" class="ops-card__link" data-test="card-yandex-link">
        <q-icon name="o_open_in_new" size="20px" />
        <span>{{ t('yandex.open') }}</span>
      </a>
    </p>
    <div v-if="yandexOpen && !drawerOpen" class="ops-card__panel" data-test="card-yandex-panel">
      <p v-if="yandexState === 'loading' || yandexState === 'idle'" class="ops-card__muted" role="status" data-test="card-yandex-loading">
        <q-spinner size="20px" />
        <span>{{ t('yandex.boardLoading') }}</span>
      </p>
      <p v-else-if="yandexState === 'error'" class="ops-card__danger" role="alert" data-test="card-yandex-load-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('yandex.boardLoadError') }}</span>
        <AppButton variant="quiet" type="button" :label="t('yandex.cancel')" @click="yandexOpen = false" />
      </p>
      <YandexAssign v-else auto-open :update="isYandex" @done="yandexDone()" @cancel="yandexOpen = false" />
    </div>

    <div v-if="transferOpen" class="ops-card__panel" data-test="card-transfer-panel">
      <label class="ops-card__field">
        <span>{{ t('operations.transferAmount') }}</span>
        <input v-model="amountText" type="text" inputmode="numeric" autocomplete="off" data-test="card-transfer-amount" @keydown.enter.prevent="confirmTransfer()">
      </label>
      <label class="ops-card__field">
        <span>{{ t('operations.transferNote') }}</span>
        <textarea v-model="noteText" rows="2" maxlength="500" data-test="card-transfer-note" />
        <span class="ops-card__hint">{{ t('operations.transferNoteHint') }}</span>
      </label>
      <div class="ops-card__buttons">
        <AppButton variant="quiet" type="button" :label="t('operations.cancel')" :disabled="payments.pendingId !== null" @click="transferOpen = false" />
        <AppButton type="button" :label="t('operations.transferConfirm')" :disabled="payments.pendingId !== null" :loading="payments.pendingId === card.id" data-test="card-transfer-confirm" @click="confirmTransfer()" />
      </div>
    </div>
    <p v-if="transferResult === 'error'" class="ops-card__danger" role="alert" data-test="card-transfer-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ errorText }}</span>
    </p>
    <p v-else-if="transferResult === 'changed' && dueChanged !== null" class="ops-card__danger" role="alert" data-test="card-transfer-changed">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('payments.transfers.dueChanged', { amount: formatMoneyAmount(dueChanged) }) }}</span>
    </p>
    <p v-else-if="transferResult === 'done'" class="ops-card__muted" role="status" data-test="card-transfer-done">
      <q-icon name="o_check_circle" size="20px" />
      <span>{{ t('operations.transferDone') }}</span>
    </p>

    <div class="ops-card__buttons">
      <PickEntryLink :order-id="card.id" :status="card.status" from="operations" compact />
      <AppButton v-if="canAssignFromBoard(card.status)" variant="secondary" type="button" :label="t('operations.assign')" data-test="card-assign" @click="emit('open', card.id)" />
      <AppButton v-if="canAssignFromBoard(card.status) && !yandexOpen && !drawerOpen" variant="secondary" type="button" icon="o_local_shipping" :label="t('yandex.boardAction')" data-test="card-yandex-open" @click="openYandex()" />
      <AppButton v-if="canMarkTransfer(card) && !transferOpen" variant="secondary" type="button" :label="t('operations.transfer')" :disabled="payments.pendingId !== null" data-test="card-transfer" @click="openTransfer()" />
    </div>
  </article>
</template>

<style scoped>
.ops-card { cursor: pointer; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.ops-card--fresh { animation: ops-pulse 1.2s ease-out 3; border-color: var(--info); }
@keyframes ops-pulse { 0% { box-shadow: 0 0 0 0 var(--info-tint); } 100% { box-shadow: 0 0 0 var(--space-3) transparent; } }
@media (prefers-reduced-motion: reduce) { .ops-card--fresh { animation: none; } }
.ops-card__head { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.ops-card__open { display: flex; align-items: center; gap: var(--space-2); flex: 1; min-width: 0; min-height: var(--touch); padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.ops-card__open:focus-visible { outline: 2px solid var(--primary); border-radius: var(--radius-md); }
.ops-card__chevron { margin-left: auto; color: var(--ink-2); }
.ops-card__panel { cursor: auto; }
.ops-card__number { font-weight: 700; font-size: var(--text-md); }
.ops-card__name { font-weight: 600; }
.ops-card__ages { display: flex; gap: var(--space-3); flex-wrap: wrap; margin: 0; }
.ops-card__strong { font-weight: 700; }
.ops-card__muted, .ops-card__danger { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-sm); }
.ops-card__muted { color: var(--ink-2); }
.ops-card__danger { color: var(--danger); }
.ops-card__flags { list-style: none; margin: 0; padding: 0; display: flex; gap: var(--space-1); flex-wrap: wrap; }
.ops-card__money { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; }
.ops-card__money dd { margin: 0; text-align: right; }
.ops-card__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.ops-card__panel { display: flex; flex-direction: column; gap: var(--space-2); }
.ops-card__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.ops-card__hint { font-weight: 400; color: var(--ink-2); }
.ops-card__field input, .ops-card__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.ops-card__call { flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); border-radius: var(--radius-pill); border: 1px solid var(--line); color: var(--primary); text-decoration: none; }
.ops-card__age { display: inline-flex; align-items: center; gap: var(--space-1); }
.ops-card__sum { margin: 0; font-weight: 700; }
.ops-card__yandex { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.ops-card__link { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.ops-card__link:focus-visible { outline: 2px solid var(--primary); }
.ops-card__call:focus-visible { outline: 2px solid var(--primary); }
</style>
