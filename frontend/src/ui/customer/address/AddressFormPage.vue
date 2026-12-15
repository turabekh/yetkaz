<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import PhoneField from '../account/PhoneField.vue'
import MapPicker from './MapPicker.vue'
import { addressLabels, labelOf, pinOf, toInput, validateAddress, type AddressDraft, type AddressFormErrors, type AddressLabel } from '../../../core/domain/address'
import { formatNational } from '../../../core/domain/phone'
import { errorKey, translateErrorCode } from '../../../core/i18n/errors'
import { useSessionStore } from '../../../core/stores/session'
import * as telegram from '../../../core/telegram'
import { useAddressOwner } from './useAddressOwner'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const { addresses } = useAddressOwner()
const id = computed(() => (typeof route.params.id === 'string' ? route.params.id : null))
const draft = reactive<AddressDraft>({ pin: null, landmark: '', phone: formatNational(session.me?.phone ?? ''), street: '', house: '', label: null })
const errors = ref<AddressFormErrors>({})
const filledFrom = ref<string | null>(null)
const useMainButton = telegram.hasMainButton()
const missing = computed(() => id.value !== null && addresses.state === 'ready' && addresses.byId(id.value) === null)
const serverError = computed(() => (addresses.errorCode ? translateErrorCode(t, addresses.errorCode) : ''))
const saving = computed(() => addresses.pending === 'save')
let lease: telegram.MainButtonLease | null = null

function labelText(label: AddressLabel): string {
  return t(`address.labels.${label}`)
}

watch(
  () => (id.value ? addresses.byId(id.value) : null),
  (item) => {
    if (!item || filledFrom.value === item.id) return
    filledFrom.value = item.id
    draft.pin = pinOf(item)
    draft.landmark = item.landmark
    draft.phone = formatNational(item.phone)
    draft.street = item.street ?? ''
    draft.house = item.house ?? ''
    draft.label = labelOf(item.label)
  },
  { immediate: true }
)

watch(
  () => session.me?.phone,
  (phone) => {
    if (!id.value && !draft.phone && phone) draft.phone = formatNational(phone)
  }
)

async function save() {
  if (saving.value) return
  errors.value = validateAddress(draft)
  if (Object.keys(errors.value).length > 0) return
  const input = toInput(draft)
  if (!input) return
  const saved = await addresses.save(id.value, input)
  if (saved) await router.push({ name: route.query.next === 'cart' ? 'customer-cart' : 'customer-addresses' })
}

const mainButton = computed<telegram.MainButtonState & { visible: boolean }>(() => ({ text: t('address.save'), enabled: !saving.value, progress: saving.value, visible: !missing.value }))

function syncMainButton(state: telegram.MainButtonState & { visible: boolean }) {
  if (!useMainButton) return
  if (!state.visible) {
    lease?.release()
    lease = null
    return
  }
  if (lease) lease.update(state)
  else lease = telegram.showMainButton(state, () => void save())
}

onMounted(() => {
  void addresses.loadMaps()
  addresses.clearError()
  watch(mainButton, syncMainButton, { immediate: true })
})

onBeforeUnmount(() => {
  lease?.release()
  lease = null
})
</script>

<template>
  <q-page class="address-form">
    <h1 class="address-form__title">{{ id ? t('address.editTitle') : t('address.newTitle') }}</h1>
    <p v-if="missing" class="address-form__error" role="alert" data-test="address-missing">{{ t('address.notFound') }}</p>
    <form v-else class="address-form__fields" novalidate data-test="address-form" @submit.prevent="save">
      <MapPicker v-if="addresses.maps" v-model="draft.pin" :config="addresses.maps" :invalid="Boolean(errors.pin)" />
      <p v-else-if="addresses.mapsState === 'error'" class="address-form__error" role="alert" data-test="maps-error">
        <span>{{ t('address.mapError') }}</span>
        <AppButton variant="secondary" :label="t('address.retry')" data-test="maps-retry" @click="addresses.loadMaps()" />
      </p>
      <p v-else class="address-form__status" role="status" data-test="maps-loading">{{ t('address.mapLoading') }}</p>
      <p v-if="errors.pin" class="address-form__error" role="alert" data-test="pin-error">{{ t(errorKey(errors.pin)) }}</p>

      <label class="address-form__field">
        <span class="address-form__label">{{ t('address.landmark') }}</span>
        <textarea v-model="draft.landmark" class="address-form__input" name="landmark" rows="2" maxlength="200" :placeholder="t('address.landmarkHint')" :aria-invalid="Boolean(errors.landmark)" required data-test="landmark" />
        <span v-if="errors.landmark" class="address-form__error" role="alert" data-test="landmark-error">{{ t(errorKey(errors.landmark)) }}</span>
      </label>

      <PhoneField v-model="draft.phone" />
      <p v-if="errors.phone" class="address-form__error" role="alert" data-test="phone-required-error">{{ t(errorKey(errors.phone)) }}</p>

      <div class="address-form__row" data-test="street-house-row">
        <label class="address-form__field">
          <span class="address-form__label">{{ t('address.street') }}</span>
          <input v-model="draft.street" class="address-form__input" name="street" maxlength="200" autocomplete="address-line1" data-test="street">
        </label>
        <label class="address-form__field">
          <span class="address-form__label">{{ t('address.house') }}</span>
          <input v-model="draft.house" class="address-form__input" name="house" maxlength="40" data-test="house">
        </label>
      </div>

      <div class="address-form__field" role="group" :aria-label="t('address.label')">
        <span class="address-form__label">{{ t('address.label') }}</span>
        <div class="address-form__chips">
          <button
            v-for="label in addressLabels"
            :key="label"
            type="button"
            class="address-form__chip"
            :class="{ 'address-form__chip--on': draft.label === label }"
            :aria-pressed="draft.label === label"
            :data-test="`label-${label}`"
            @click="draft.label = draft.label === label ? null : label"
          >
            <q-icon v-if="draft.label === label" name="o_check" size="18px" />
            <span>{{ labelText(label) }}</span>
          </button>
        </div>
      </div>

      <p v-if="serverError" class="address-form__error" role="alert" data-test="address-error">{{ serverError }}</p>
      <AppButton v-if="!useMainButton" class="address-form__save" type="submit" size="lg" block icon="o_save" :label="t('address.save')" :loading="saving" data-test="address-save" />
    </form>
  </q-page>
</template>

<style scoped>
.address-form { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4); }
.address-form__title { margin: 0; font-size: var(--text-xl); font-weight: 800; }
.address-form__fields { display: flex; flex-direction: column; gap: var(--space-4); }
.address-form__field { display: flex; flex-direction: column; gap: var(--space-1); }
.address-form__row { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: var(--space-3); }
.address-form__row .address-form__input { width: 100%; min-width: 0; }
.address-form__label { font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
.address-form__input { min-height: var(--touch); box-sizing: border-box; padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-lg); }
.address-form__input:focus-visible { outline: 2px solid var(--primary); }
.address-form__input[aria-invalid='true'] { border-color: var(--danger); }
.address-form__status { margin: 0; color: var(--ink-2); }
.address-form__error { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); margin: 0; font-size: var(--text-md); color: var(--danger); }
.address-form__chips { display: flex; gap: var(--space-2); }
.address-form__chip { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); padding: 0 var(--space-4); border: 1px solid var(--line-strong); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-md); }
.address-form__chip--on { border-color: var(--primary); background: var(--primary); color: var(--ink-inverse); }
.address-form__chip:focus-visible { outline: 2px solid var(--primary); }
.address-form__save { position: sticky; bottom: var(--space-4); }
</style>
