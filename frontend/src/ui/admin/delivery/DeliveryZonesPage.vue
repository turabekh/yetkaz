<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DeliveryZone } from '../../../core/api/delivery'
import type { FieldErrors } from '../../../core/api/types'
import { draftOf, emptyDraft, validateZone, withCoordinate, type ZoneDraft } from '../../../core/domain/delivery'
import { formatMoney } from '../../../core/domain/money'
import { translateErrorCode, translateFieldErrors } from '../../../core/i18n/errors'
import { useMapsConfigStore } from '../../../core/stores/mapsConfig'
import { useDeliveryZonesStore } from '../../../core/stores/deliveryZones'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'
import ZoneMap from './ZoneMap.vue'

type Panel = { kind: 'edit'; zone: DeliveryZone | null } | { kind: 'delete'; zone: DeliveryZone }

const { t } = useI18n()
const zones = useDeliveryZonesStore()
const maps = useMapsConfigStore()
const panel = ref<Panel | null>(null)
const draft = ref<ZoneDraft>(emptyDraft())
const localFields = ref<FieldErrors>({})
const heading = ref<HTMLElement | null>(null)

const editingId = computed(() => (panel.value?.kind === 'edit' ? panel.value.zone?.id ?? null : null))
const radiusNumber = computed(() => {
  const value = Number(draft.value.radiusKm.replace(',', '.'))
  return Number.isFinite(value) && value > 0 ? value : null
})
const fieldErrors = computed(() => translateFieldErrors(t, { ...(zones.actionError?.fields ?? {}), ...localFields.value }))
const actionError = computed(() => (zones.actionError ? translateErrorCode(t, zones.actionError.code) : ''))
const listError = computed(() => (zones.errorCode ? translateErrorCode(t, zones.errorCode) : ''))
const panelTitle = computed(() => {
  const current = panel.value
  if (!current) return ''
  if (current.kind === 'delete') return t('deliveryZones.deleteTitle', { name: current.zone.name })
  return current.zone ? t('deliveryZones.editTitle', { name: current.zone.name }) : t('deliveryZones.addTitle')
})
const latText = computed({ get: () => draft.value.centre?.lat.toFixed(6) ?? '', set: (text: string) => { draft.value.centre = withCoordinate(draft.value.centre, 'lat', text) } })
const lngText = computed({ get: () => draft.value.centre?.lng.toFixed(6) ?? '', set: (text: string) => { draft.value.centre = withCoordinate(draft.value.centre, 'lng', text) } })
const centreText = computed(() =>
  draft.value.centre ? t('deliveryZones.centreSet', { lat: draft.value.centre.lat.toFixed(5), lng: draft.value.centre.lng.toFixed(5) }) : t('deliveryZones.centreNone')
)

function money(amount: number): string {
  return formatMoney(amount, t('money.unit'))
}

function freeFromText(zone: DeliveryZone): string {
  return zone.free_from === null ? t('deliveryZones.freeFromGlobal') : zone.free_from === 0 ? t('delivery.free') : money(zone.free_from)
}

function open(next: Panel) {
  zones.setActionError(null)
  localFields.value = {}
  draft.value = next.kind === 'edit' && next.zone ? draftOf(next.zone) : emptyDraft()
  panel.value = next
  void nextTick(() => heading.value?.focus())
}

function close() {
  zones.setActionError(null)
  localFields.value = {}
  panel.value = null
}

async function submit() {
  const current = panel.value
  if (!current) return
  if (current.kind === 'delete') {
    if (await zones.remove(current.zone.id)) panel.value = null
    return
  }
  const { input, fields } = validateZone(draft.value)
  localFields.value = fields
  zones.setActionError(null)
  if (!input) return
  if (await zones.save(current.zone?.id ?? null, input)) panel.value = null
}

onMounted(() => {
  void zones.load()
  void maps.load()
})
</script>

<template>
  <q-page class="zones-page">
    <AdminPageHeader :title="t('deliveryZones.title')" :intro="t('deliveryZones.intro')">
      <template #action>
        <AppButton icon="o_add" :label="t('deliveryZones.add')" data-test="zone-add" @click="open({ kind: 'edit', zone: null })" />
      </template>
    </AdminPageHeader>
    <router-link class="zones-page__link" :to="{ name: 'admin-settings' }" data-test="zone-settings-link">
      <q-icon name="o_settings" size="20px" />
      <span>{{ t('deliveryZones.globalFreeFrom') }}</span>
    </router-link>

    <form v-if="panel" class="zone-panel" :aria-label="panelTitle" novalidate data-test="zone-panel" @submit.prevent="submit">
      <h2 ref="heading" class="zone-panel__title" tabindex="-1" data-test="zone-panel-title">{{ panelTitle }}</h2>
      <template v-if="panel.kind === 'edit'">
        <label class="zone-field">
          <span>{{ t('deliveryZones.name') }}</span>
          <input v-model="draft.name" maxlength="80" :aria-invalid="fieldErrors.name ? true : undefined" data-test="zone-name">
          <small v-if="fieldErrors.name" class="zone-field__error" data-test="zone-name-error">{{ fieldErrors.name }}</small>
        </label>
        <div class="zone-field">
          <span>{{ t('deliveryZones.centre') }}</span>
          <ZoneMap v-if="maps.config" :key="editingId ?? 'new'" v-model="draft.centre" :config="maps.config" :zones="zones.items" :editing-id="editingId" :radius-km="radiusNumber" />
          <p v-else-if="maps.state === 'error'" class="zone-field__error" role="alert" data-test="zone-map-config-error">{{ t('deliveryZones.mapError') }}</p>
          <p class="zone-field__hint" role="status" aria-live="polite" data-test="zone-centre">
            <q-icon :name="draft.centre ? 'o_where_to_vote' : 'o_location_off'" size="20px" />
            <span>{{ centreText }}</span>
          </p>
          <small v-if="fieldErrors.centre" class="zone-field__error" data-test="zone-centre-error">{{ fieldErrors.centre }}</small>
          <div class="zone-coords">
            <label class="zone-field"><span>{{ t('deliveryZones.lat') }}</span><input v-model.lazy="latText" inputmode="decimal" data-test="zone-lat"></label>
            <label class="zone-field"><span>{{ t('deliveryZones.lng') }}</span><input v-model.lazy="lngText" inputmode="decimal" data-test="zone-lng"></label>
          </div>
        </div>
        <label class="zone-field">
          <span>{{ t('deliveryZones.radius') }}</span>
          <input v-model="draft.radiusKm" inputmode="decimal" :aria-invalid="fieldErrors.radius_km ? true : undefined" data-test="zone-radius">
          <small v-if="fieldErrors.radius_km" class="zone-field__error" data-test="zone-radius-error">{{ fieldErrors.radius_km }}</small>
        </label>
        <label class="zone-field">
          <span>{{ t('deliveryZones.fee') }}</span>
          <input v-model="draft.fee" inputmode="numeric" :aria-invalid="fieldErrors.fee ? true : undefined" data-test="zone-fee">
          <small v-if="fieldErrors.fee" class="zone-field__error" data-test="zone-fee-error">{{ fieldErrors.fee }}</small>
        </label>
        <label class="zone-field">
          <span>{{ t('deliveryZones.freeFrom') }}</span>
          <input v-model="draft.freeFrom" inputmode="numeric" :placeholder="t('deliveryZones.freeFromGlobal')" :aria-invalid="fieldErrors.free_from ? true : undefined" data-test="zone-free-from">
          <small class="zone-field__hint">{{ t('deliveryZones.freeFromHint') }}</small>
          <small v-if="fieldErrors.free_from" class="zone-field__error" data-test="zone-free-from-error">{{ fieldErrors.free_from }}</small>
        </label>
        <label class="zone-check">
          <input v-model="draft.active" type="checkbox" data-test="zone-active">
          <span>{{ t('deliveryZones.active') }}</span>
        </label>
        <label class="zone-check">
          <input v-model="draft.yandexOnly" type="checkbox" data-test="zone-yandex-only">
          <span>{{ t('yandex.zoneOnly') }}</span>
        </label>
        <small class="zone-field__hint" data-test="zone-yandex-hint">{{ t('yandex.zoneOnlyHint') }}</small>
      </template>
      <p v-else class="zone-panel__text">{{ t('deliveryZones.deleteText') }}</p>
      <p v-if="actionError" class="zone-panel__error" role="alert" data-test="zone-action-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ actionError }}</span>
      </p>
      <div class="zone-panel__actions">
        <AppButton variant="quiet" :label="t('deliveryZones.cancel')" data-test="zone-cancel" @click="close" />
        <AppButton
          type="submit"
          :variant="panel.kind === 'delete' ? 'danger' : 'primary'"
          :label="panel.kind === 'delete' ? t('deliveryZones.delete') : t('deliveryZones.save')"
          :loading="zones.pending"
          data-test="zone-submit"
        />
      </div>
    </form>

    <div v-if="zones.state === 'loading' || zones.state === 'idle'" class="zones-page__status" role="status" data-test="zone-loading">
      <q-spinner size="20px" />
      <span>{{ t('deliveryZones.loading') }}</span>
    </div>
    <div v-else-if="zones.state === 'error'" class="zones-page__error" role="alert" data-test="zone-error">
      <span>{{ listError }}</span>
      <AppButton variant="secondary" :label="t('deliveryZones.retry')" data-test="zone-retry" @click="zones.load()" />
    </div>
    <EmptyState v-else-if="zones.items.length === 0" icon="o_map" :text="t('deliveryZones.empty')" data-test="zone-empty" />
    <div v-else class="zones-table">
      <table>
        <thead>
          <tr>
            <th>{{ t('deliveryZones.name') }}</th>
            <th>{{ t('deliveryZones.radius') }}</th>
            <th>{{ t('deliveryZones.fee') }}</th>
            <th>{{ t('deliveryZones.freeFrom') }}</th>
            <th>{{ t('deliveryZones.status') }}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          <tr v-for="zone in zones.items" :key="zone.id" data-test="zone-row">
            <td data-test="zone-row-name">{{ zone.name }}</td>
            <td data-test="zone-row-radius">{{ t('deliveryZones.km', { km: Number(zone.radius_km) }) }}</td>
            <td data-test="zone-row-fee">{{ money(zone.fee) }}</td>
            <td data-test="zone-row-free-from">{{ freeFromText(zone) }}</td>
            <td>
              <StatusPill
                :tone="zone.active ? 'done' : 'neutral'"
                :icon="zone.active ? 'o_check_circle' : 'o_pause_circle'"
                :label="zone.active ? t('deliveryZones.on') : t('deliveryZones.off')"
                data-test="zone-row-status"
              />
              <small v-if="zone.yandex_only" class="zone-field__hint" data-test="zone-row-yandex">{{ t('yandex.zoneTag') }}</small>
            </td>
            <td class="zones-table__actions">
              <AppButton variant="secondary" icon="o_edit" :label="t('deliveryZones.edit')" :aria-label="t('deliveryZones.editTitle', { name: zone.name })" data-test="zone-edit" @click="open({ kind: 'edit', zone })" />
              <AppButton variant="quiet" icon="o_delete" :label="t('deliveryZones.delete')" :aria-label="t('deliveryZones.deleteTitle', { name: zone.name })" data-test="zone-delete" @click="open({ kind: 'delete', zone })" />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </q-page>
</template>

<style scoped>
.zones-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.zones-page__link { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); color: var(--primary); font-weight: 600; }
.zones-page__status, .zones-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.zones-page__status { color: var(--ink-2); }
.zones-page__error { color: var(--danger); }
.zone-panel { display: flex; flex-direction: column; gap: var(--space-3); max-width: 640px; padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.zone-panel__title { margin: 0; font-size: var(--text-lg); line-height: 1.3; }
.zone-panel__text { margin: 0; }
.zone-panel__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
.zone-panel__actions { display: flex; justify-content: flex-end; gap: var(--space-2); flex-wrap: wrap; }
.zone-field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.zone-field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.zone-field__hint { display: flex; align-items: center; gap: var(--space-1); margin: 0; color: var(--ink-2); }
.zone-field__error { color: var(--danger); margin: 0; }
.zone-check { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.zone-check input { width: 24px; height: 24px; }
.zones-table { overflow-x: auto; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.zones-table table { width: 100%; border-collapse: collapse; }
.zones-table th, .zones-table td { padding: var(--space-2) var(--space-3); text-align: left; border-bottom: 1px solid var(--line); white-space: nowrap; }
.zones-table th { font-size: var(--text-sm); color: var(--ink-2); }
.zones-table__actions { display: flex; gap: var(--space-2); justify-content: flex-end; }
.zone-coords { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
</style>
