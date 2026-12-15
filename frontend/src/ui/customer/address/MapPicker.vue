<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Map as LeafletMap, Marker } from 'leaflet'
import type { MapsConfig } from '../../../core/api/addresses'
import { locate, plainTextHtml, type Pin } from '../../../core/domain/address'
import { errorKey } from '../../../core/i18n/errors'
import { loadLeaflet, type LeafletModule } from '../../base/map/leaflet'

const props = defineProps<{ config: MapsConfig; invalid?: boolean }>()
const pin = defineModel<Pin | null>({ required: true })
const { t } = useI18n()
const host = ref<HTMLElement | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
const locating = ref(false)
const geoError = ref<string | null>(null)
const pinText = computed(() =>
  pin.value ? t('address.pinSet', { lat: pin.value.lat.toFixed(5), lng: pin.value.lng.toFixed(5) }) : t('address.pinNone')
)
let leaflet: LeafletModule | null = null
let map: LeafletMap | null = null
let marker: Marker | null = null
let stopped = false
let centred = false

function setPin(value: Pin) {
  centred = true
  pin.value = value
}

function place(value: Pin) {
  if (!leaflet || !map) return
  if (marker) {
    marker.setLatLng([value.lat, value.lng])
    return
  }
  const icon = leaflet.divIcon({ className: 'map-picker__pin', iconSize: [28, 28], iconAnchor: [14, 28] })
  marker = leaflet.marker([value.lat, value.lng], { draggable: true, icon, keyboard: false }).addTo(map)
  marker.on('dragend', () => {
    const at = marker?.getLatLng()
    if (at) setPin({ lat: at.lat, lng: at.lng })
  })
}

onMounted(async () => {
  try {
    const module = await loadLeaflet()
    if (stopped || !host.value) return
    leaflet = module
    centred = pin.value !== null
    const centre = pin.value ?? { lat: Number(props.config.center_lat), lng: Number(props.config.center_lng) }
    map = module.map(host.value, { zoomControl: true }).setView([centre.lat, centre.lng], pin.value ? 17 : 14)
    module.tileLayer(props.config.tile_url, { attribution: plainTextHtml(props.config.attribution), maxZoom: 19 }).addTo(map)
    map.on('click', (event) => {
      const at = event.latlng.wrap()
      setPin({ lat: at.lat, lng: at.lng })
    })
    if (pin.value) place(pin.value)
    state.value = 'ready'
  } catch {
    map?.remove()
    map = null
    marker = null
    if (!stopped) state.value = 'error'
  }
})

watch(pin, (value) => {
  if (!value) return
  place(value)
  if (!centred && map) {
    centred = true
    map.setView([value.lat, value.lng], 17)
  }
})

function pinAtCentre() {
  const at = map?.getCenter().wrap()
  if (at) setPin({ lat: at.lat, lng: at.lng })
}

async function useMyLocation() {
  if (locating.value) return
  locating.value = true
  geoError.value = null
  try {
    const found = await locate(typeof navigator === 'undefined' ? null : navigator.geolocation)
    if (stopped) return
    setPin(found)
    map?.setView([found.lat, found.lng], 17)
  } catch (error) {
    if (!stopped) geoError.value = error instanceof Error ? error.message : 'address.geo_unavailable'
  } finally {
    if (!stopped) locating.value = false
  }
}

onBeforeUnmount(() => {
  stopped = true
  map?.remove()
  map = null
  marker = null
})
</script>

<template>
  <div class="map-picker" :class="{ 'map-picker--invalid': invalid }">
    <div class="map-picker__frame">
      <div ref="host" class="map-picker__map" role="application" :aria-label="t('address.map')" data-test="map" />
      <div class="map-picker__tools">
        <button type="button" class="map-picker__tool" :aria-label="t('address.pinAtCentre')" :title="t('address.pinAtCentre')" :disabled="state !== 'ready'" data-test="pin-centre" @click="pinAtCentre">
          <q-icon name="o_center_focus_strong" size="24px" />
        </button>
        <button type="button" class="map-picker__tool" :aria-label="locating ? t('address.locating') : t('address.locate')" :title="t('address.locate')" :aria-busy="locating" :disabled="locating" data-test="locate" @click="useMyLocation">
          <q-spinner v-if="locating" size="24px" />
          <q-icon v-else name="o_my_location" size="24px" />
        </button>
      </div>
    </div>
    <p v-if="state === 'loading'" class="map-picker__status" role="status" data-test="map-loading">{{ t('address.mapLoading') }}</p>
    <p v-else-if="state === 'error'" class="map-picker__status map-picker__status--error" role="alert" data-test="map-error">
      <q-icon name="o_error_outline" size="20px" />
      <span>{{ t('address.mapError') }}</span>
    </p>
    <p class="map-picker__pin-text" role="status" aria-live="polite" data-test="pin-state">
      <q-icon :name="pin ? 'o_where_to_vote' : 'o_location_off'" size="20px" />
      <span>{{ pinText }}</span>
    </p>
    <p v-if="locating" class="map-picker__status" role="status" data-test="locating">{{ t('address.locating') }}</p>
    <p v-if="geoError" class="map-picker__status map-picker__status--error" role="alert" data-test="geo-error">
      <q-icon name="o_error_outline" size="20px" />
      <span>{{ t(errorKey(geoError)) }}</span>
    </p>
  </div>
</template>

<style scoped>
.map-picker { display: flex; flex-direction: column; gap: var(--space-2); }
.map-picker__frame { position: relative; }
.map-picker__tools { position: absolute; right: var(--space-2); bottom: var(--space-8); z-index: 1; display: flex; flex-direction: column; gap: var(--space-2); }
.map-picker__tool { display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 1px solid var(--line-strong); border-radius: var(--radius-pill); background: var(--surface); color: var(--primary); box-shadow: var(--shadow-2); cursor: pointer; }
.map-picker__tool:disabled { color: var(--ink-2); cursor: default; }
.map-picker__tool:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.map-picker__map { isolation: isolate; height: 260px; border: 1px solid var(--line-strong); border-radius: var(--radius-md); overflow: hidden; background: var(--surface-2); }
.map-picker--invalid .map-picker__map { border-color: var(--danger); }
.map-picker__status, .map-picker__pin-text { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-md); color: var(--ink-2); }
.map-picker__status--error { color: var(--danger); }
.map-picker :deep(.map-picker__pin) { border-radius: 50% 50% 50% 0; background: var(--primary); border: 3px solid var(--surface); transform: rotate(-45deg); }
</style>
