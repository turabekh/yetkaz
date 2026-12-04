<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { distanceKm, etaMinutes, externalIdMax, trackingUrlMax } from '../../../core/domain/yandex'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'
import { formatMoney } from '../../../core/domain/money'
import { translateErrorCode } from '../../../core/i18n/errors'
import MoneyText from '../../base/MoneyText.vue'

const props = defineProps<{ update?: boolean; autoOpen?: boolean }>()
const emit = defineEmits<{ done: []; cancel: [] }>()
const { t } = useI18n()
const store = useAdminOrderStore()
const open = ref(false)
const trackingUrl = ref('')
const externalId = ref('')
const feeText = ref('')
const urlError = computed(() => {
  if (store.actionErrorCode !== 'delivery.tracking_invalid') return null
  const problem = store.actionFields?.tracking_url
  return problem ? t(`yandex.urlErrors.${problem}`) : null
})
const feeError = computed(() => (store.actionErrorCode === 'delivery.tracking_invalid' && store.actionFields?.fee ? t('yandex.feeInvalid') : null))
const refError = computed(() => (store.actionErrorCode === 'delivery.tracking_invalid' && store.actionFields?.external_id ? t('yandex.externalIdLength') : null))
const prepayment = computed(() => store.actionErrorCode === 'delivery.prepayment_required')
const amountDue = computed(() => Number(store.actionFields?.amount_due ?? store.order?.amount_due ?? 0))
const apiMode = computed(() => store.yandexMode === 'api')
const probing = computed(() => store.yandexMode === 'unknown')
const estimateError = computed(() => {
  const code = store.estimateErrorCode
  if (!code) return null
  if (code === 'delivery.yandex_rejected') return t('yandex.rejected', { code: store.estimateFields?.yandex_code ?? '-' })
  return translateErrorCode(t, code)
})
const rejectedCode = computed(() => (store.actionErrorCode === 'delivery.yandex_rejected' ? store.actionFields?.yandex_code ?? '-' : null))
const eta = computed(() => etaMinutes(store.estimate?.eta_minutes ?? null))
const km = computed(() => distanceKm(store.estimate?.distance_meters ?? null))
const otherError = computed(() => (store.actionErrorCode && store.actionErrorCode !== 'delivery.tracking_invalid' && !prepayment.value && store.pendingAction === null && open.value ? store.actionErrorCode : null))

function show() {
  open.value = true
  trackingUrl.value = ''
  externalId.value = ''
  feeText.value = ''
  store.actionErrorCode = null
  store.actionFields = null
  if (store.yandexMode !== 'manual') void store.estimateYandex()
}

async function callYandex() {
  if (await store.callYandex()) {
    open.value = false
    emit('done')
  }
}

async function submit() {
  if (await store.assignYandex(trackingUrl.value, externalId.value, feeText.value)) {
    open.value = false
    emit('done')
  }
}

function cancel() {
  open.value = false
  emit('cancel')
}

if (props.autoOpen) show()
</script>

<template>
  <div class="yandex-assign" data-test="yandex-assign">
    <AppButton v-if="!open" type="button" variant="secondary" icon="o_local_shipping" :label="props.update ? t('yandex.update') : t('yandex.assignOpen')" :disabled="store.pending" data-test="yandex-open" @click="show()" />
    <div v-else class="yandex-assign__dialog" role="group" :aria-label="t('yandex.assignTitle')" data-test="yandex-dialog">
      <h3 class="yandex-assign__h3">{{ t('yandex.assignTitle') }}</h3>
      <p v-if="probing" class="yandex-assign__hint" role="status" data-test="yandex-probing">{{ t('yandex.api.checking') }}</p>
      <div v-else-if="apiMode" class="yandex-assign__api" data-test="yandex-api">
        <p class="yandex-assign__hint">{{ t('yandex.api.hint') }}</p>
        <p v-if="store.estimateState === 'loading'" class="yandex-assign__hint" role="status" data-test="yandex-estimate-loading">{{ t('yandex.api.estimating') }}</p>
        <dl v-else-if="store.estimate" class="yandex-assign__estimate" data-test="yandex-estimate">
          <div><dt>{{ t('yandex.api.price') }}</dt><dd data-test="yandex-estimate-price"><MoneyText :amount="store.estimate.price" /></dd></div>
          <div v-if="eta !== null"><dt>{{ t('yandex.api.eta') }}</dt><dd data-test="yandex-estimate-eta">{{ t('yandex.api.minutes', { n: eta }) }}</dd></div>
          <div v-if="km !== null"><dt>{{ t('yandex.api.distance') }}</dt><dd data-test="yandex-estimate-distance">{{ t('yandex.api.km', { km }) }}</dd></div>
        </dl>
        <p v-else-if="estimateError" class="yandex-assign__error" role="alert" data-test="yandex-estimate-error">{{ estimateError }}</p>
        <AppButton type="button" variant="secondary" icon="o_request_quote" :label="t('yandex.api.getPrice')" :disabled="store.pending || store.estimateState === 'loading'" data-test="yandex-estimate-button" @click="store.estimateYandex()" />
      </div>
      <template v-else>
        <label class="yandex-assign__field">
          <span>{{ t('yandex.trackingUrl') }}</span>
          <input v-model="trackingUrl" type="url" inputmode="url" autocomplete="off" :maxlength="trackingUrlMax" :aria-invalid="urlError ? true : undefined" data-test="yandex-url" @keydown.enter.prevent="submit()">
          <small class="yandex-assign__hint">{{ t('yandex.trackingHint') }}</small>
          <small v-if="urlError" class="yandex-assign__error" data-test="yandex-url-error">{{ urlError }}</small>
        </label>
        <label class="yandex-assign__field">
          <span>{{ t('yandex.externalId') }}</span>
          <input v-model="externalId" type="text" autocomplete="off" :maxlength="externalIdMax" data-test="yandex-ref" @keydown.enter.prevent="submit()">
          <small v-if="refError" class="yandex-assign__error" data-test="yandex-ref-error">{{ refError }}</small>
        </label>
        <label class="yandex-assign__field">
          <span>{{ t('yandex.fee') }}</span>
          <input v-model="feeText" type="text" inputmode="numeric" autocomplete="off" :aria-invalid="feeError ? true : undefined" data-test="yandex-fee" @keydown.enter.prevent="submit()">
          <small class="yandex-assign__hint" data-test="yandex-fee-hint">{{ t('yandex.feeHint') }}</small>
          <small v-if="feeError" class="yandex-assign__error" data-test="yandex-fee-error">{{ feeError }}</small>
        </label>
      </template>
      <div v-if="prepayment" class="yandex-assign__prepay" role="alert" data-test="yandex-prepayment">
        <q-icon name="o_payments" size="20px" />
        <span class="yandex-assign__prepay-text">
          <strong>{{ t('yandex.prepaymentTitle') }}</strong>
          <span data-test="yandex-amount-due">{{ t('yandex.prepaymentText', { amount: formatMoney(amountDue, t('money.unit')) }) }}</span>
          <span>{{ t('yandex.markTransfer') }}</span>
        </span>
      </div>
      <p v-else-if="rejectedCode" class="yandex-assign__error" role="alert" data-test="yandex-error">{{ t('yandex.rejected', { code: rejectedCode }) }}</p>
      <p v-else-if="otherError" class="yandex-assign__error" role="alert" data-test="yandex-error">{{ translateErrorCode(t, otherError) }}</p>
      <div class="yandex-assign__buttons">
        <AppButton type="button" variant="quiet" :label="t('yandex.cancel')" :disabled="store.pending" data-test="yandex-cancel" @click="cancel()" />
        <AppButton v-if="apiMode" type="button" icon="o_local_shipping" :label="t('yandex.api.call')" :disabled="store.pending" :loading="store.pendingAction === 'yandex_assign'" data-test="yandex-call" @click="callYandex()" />
        <AppButton v-else-if="!probing" type="button" :label="props.update ? t('yandex.update') : t('yandex.submit')" :disabled="store.pending || !trackingUrl.trim()" :loading="store.pendingAction === 'yandex_assign'" data-test="yandex-submit" @click="submit()" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.yandex-assign, .yandex-assign__dialog { display: flex; flex-direction: column; gap: var(--space-2); }
.yandex-assign__dialog { padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.yandex-assign__h3 { font-size: var(--text-md); margin: 0; }
.yandex-assign__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.yandex-assign__field input { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; min-width: 0; }
.yandex-assign__hint { color: var(--ink-2); font-weight: 400; }
.yandex-assign__error { color: var(--danger); margin: 0; font-weight: 400; }
.yandex-assign__prepay { display: flex; align-items: flex-start; gap: var(--space-2); padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--danger); }
.yandex-assign__prepay-text { display: flex; flex-direction: column; gap: var(--space-1); color: var(--ink); }
.yandex-assign__api { display: flex; flex-direction: column; gap: var(--space-2); }
.yandex-assign__estimate { display: flex; flex-direction: column; gap: var(--space-1); margin: 0; }
.yandex-assign__estimate div { display: flex; justify-content: space-between; gap: var(--space-2); }
.yandex-assign__estimate dt { color: var(--ink-2); }
.yandex-assign__estimate dd { margin: 0; font-weight: 600; }
.yandex-assign__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
</style>
