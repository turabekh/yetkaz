<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { problemReasons, type Delivery, type ProblemReason } from '../../../core/api/courier'
import { deliveryLook, isActiveDelivery, problemNoteMax } from '../../../core/domain/courier'
import { formatOrderDate } from '../../../core/domain/orders'
import { yandexStage, yandexStageLook } from '../../../core/domain/yandex'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ delivery: Delivery }>()
const { t, locale } = useI18n()
const store = useAdminOrderStore()
const look = computed(() => deliveryLook(props.delivery.status))
const viaApi = computed(() => props.delivery.booking === 'api')
const stage = computed(() => (viaApi.value ? yandexStage(props.delivery.external_status) : null))
const stageLook = computed(() => (stage.value ? yandexStageLook(stage.value) : null))
const manualSteps = computed(() => active.value && !viaApi.value)
const active = computed(() => isActiveDelivery(props.delivery))
const failing = ref(false)
const reason = ref<ProblemReason | ''>('')
const note = ref('')
const stepError = computed(() => {
  const code = store.actionErrorCode
  return code && code !== 'delivery.tracking_invalid' && code !== 'delivery.prepayment_required' ? translateErrorCode(t, code) : null
})

function openFail() {
  failing.value = true
  reason.value = ''
  note.value = ''
}

async function confirmFail() {
  if (reason.value && (await store.yandexFailed(reason.value, note.value))) failing.value = false
}
</script>

<template>
  <div class="yandex-delivery" data-test="yandex-delivery">
    <div class="yandex-delivery__head">
      <q-icon name="o_local_shipping" size="22px" />
      <strong>{{ t('yandex.title') }}</strong>
    </div>
    <StatusPill :tone="look.tone" :icon="look.icon" :label="t(`adminOrders.delivery.status.${delivery.status}`)" data-test="yandex-status" />
    <StatusPill v-if="delivery.auto" tone="info" icon="o_bolt" :label="t('dispatch.auto')" data-test="yandex-dispatch-auto" />
    <StatusPill v-if="stage && stageLook" :tone="stageLook.tone" :icon="stageLook.icon" :label="t(`yandex.stage.${stage}`)" data-test="yandex-stage" />
    <p v-if="viaApi" class="yandex-delivery__muted" data-test="yandex-auto">{{ t('yandex.api.auto') }}</p>
    <a v-if="delivery.tracking_url" :href="delivery.tracking_url" target="_blank" rel="noopener noreferrer" class="yandex-delivery__link" data-test="yandex-link">
      <q-icon name="o_open_in_new" size="20px" />
      <span>{{ t('yandex.open') }}</span>
    </a>
    <p v-if="delivery.external_id" class="yandex-delivery__muted" data-test="yandex-ref-text">{{ t('yandex.ref', { ref: delivery.external_id }) }}</p>
    <p v-if="delivery.fee !== null && delivery.fee !== undefined" class="yandex-delivery__muted" data-test="yandex-cost">
      <span>{{ t('yandex.cost') }}</span>
      <MoneyText :amount="delivery.fee" />
    </p>
    <p v-if="delivery.assigned_at" class="yandex-delivery__muted">{{ t('adminOrders.delivery.assignedAt', { time: formatOrderDate(delivery.assigned_at, locale) }) }}</p>
    <p v-if="delivery.picked_up_at" class="yandex-delivery__muted">{{ t('adminOrders.delivery.pickedUpAt', { time: formatOrderDate(delivery.picked_up_at, locale) }) }}</p>
    <p v-if="delivery.delivered_at" class="yandex-delivery__muted">{{ t('adminOrders.delivery.deliveredAt', { time: formatOrderDate(delivery.delivered_at, locale) }) }}</p>
    <p v-if="delivery.problem" class="yandex-delivery__danger" data-test="yandex-problem">
      <q-icon name="o_report" size="20px" />
      <span>{{ t('adminOrders.delivery.problem', { reason: t(`adminOrders.delivery.reasons.${delivery.problem.reason}`) }) }}</span>
    </p>
    <p v-if="stepError" class="yandex-delivery__danger" role="alert" data-test="yandex-step-error">{{ stepError }}</p>
    <div v-if="manualSteps && failing" class="yandex-delivery__sheet" data-test="yandex-fail-sheet">
      <fieldset class="yandex-delivery__reasons">
        <legend>{{ t('yandex.failedTitle') }}</legend>
        <label v-for="item in problemReasons" :key="item" class="yandex-delivery__reason">
          <input v-model="reason" type="radio" name="yandex-reason" :value="item" :data-test="`yandex-reason-${item}`">
          <span>{{ t(`adminOrders.delivery.reasons.${item}`) }}</span>
        </label>
      </fieldset>
      <label class="yandex-delivery__field">
        <span>{{ t('yandex.noteLabel') }}</span>
        <textarea v-model="note" rows="2" :maxlength="problemNoteMax" data-test="yandex-fail-note" />
      </label>
      <div class="yandex-delivery__buttons">
        <AppButton type="button" variant="quiet" :label="t('yandex.cancel')" :disabled="store.pending" @click="failing = false" />
        <AppButton type="button" variant="danger" :label="t('yandex.send')" :disabled="store.pending || !reason" :loading="store.pendingAction === 'yandex_failed'" data-test="yandex-fail-confirm" @click="confirmFail()" />
      </div>
    </div>
    <div v-else-if="manualSteps" class="yandex-delivery__buttons">
      <AppButton v-if="delivery.status === 'assigned'" type="button" :label="t('yandex.pickedUp')" :disabled="store.pending" :loading="store.pendingAction === 'yandex_picked_up'" data-test="yandex-picked-up" @click="store.yandexPickedUp()" />
      <AppButton v-else type="button" :label="t('yandex.delivered')" :disabled="store.pending" :loading="store.pendingAction === 'yandex_delivered'" data-test="yandex-delivered" @click="store.yandexDelivered()" />
      <AppButton v-if="delivery.status === 'picked_up'" type="button" variant="danger" :label="t('yandex.failed')" :disabled="store.pending" data-test="yandex-failed" @click="openFail()" />
    </div>
  </div>
</template>

<style scoped>
.yandex-delivery, .yandex-delivery__sheet { display: flex; flex-direction: column; gap: var(--space-2); }
.yandex-delivery__head { display: flex; align-items: center; gap: var(--space-2); }
.yandex-delivery__link { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; word-break: break-all; }
.yandex-delivery__muted, .yandex-delivery__danger { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.yandex-delivery__muted { color: var(--ink-2); font-size: var(--text-sm); }
.yandex-delivery__danger { color: var(--danger); }
.yandex-delivery__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.yandex-delivery__reasons { display: flex; flex-direction: column; gap: var(--space-1); border: 0; margin: 0; padding: 0; }
.yandex-delivery__reason { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.yandex-delivery__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.yandex-delivery__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
</style>
