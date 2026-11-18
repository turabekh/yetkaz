<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { LayerGroup, Map as LeafletMap } from 'leaflet'
import type { MapsConfig } from '../../../core/api/addresses'
import type { DeliveryZone } from '../../../core/api/delivery'
import { plainTextHtml } from '../../../core/domain/address'
import { loadLeaflet, type LeafletModule } from '../../base/map/leaflet'
import AppButton from '../../base/AppButton.vue'

const props = defineProps<{ config: MapsConfig; zones: DeliveryZone[]; editingId: string | null; radiusKm: number | null }>()
const centre = defineModel<{ lat: number; lng: number } | null>({ required: true })
const { t } = useI18n()
const host = ref<HTMLElement | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
let leaflet: LeafletModule | null = null
let map: LeafletMap | null = null
let layer: LayerGroup | null = null
let stopped = false

function draw() {
  if (!leaflet || !map) return
  layer?.remove()
  layer = leaflet.layerGroup().addTo(map)
  for (const zone of props.zones) {
    if (zone.id === props.editingId) continue
    leaflet.circle([Number(zone.centre_lat), Number(zone.centre_lng)], { radius: Number(zone.radius_km) * 1000, className: 'zone-map__zone', weight: 1 }).addTo(layer)
  }
  if (centre.value) {
    const radius = (props.radiusKm && props.radiusKm > 0 ? props.radiusKm : 0.05) * 1000
    leaflet.circle([centre.value.lat, centre.value.lng], { radius, className: 'zone-map__editing', weight: 3 }).addTo(layer)
  }
}

onMounted(async () => {
  try {
    const module = await loadLeaflet()
    if (stopped || !host.value) return
    leaflet = module
    const start = centre.value ?? { lat: Number(props.config.center_lat), lng: Number(props.config.center_lng) }
    map = module.map(host.value, { zoomControl: true }).setView([start.lat, start.lng], 12)
    module.tileLayer(props.config.tile_url, { attribution: plainTextHtml(props.config.attribution), maxZoom: 19 }).addTo(map)
    map.on('click', (event) => {
      const at = event.latlng.wrap()
      centre.value = { lat: at.lat, lng: at.lng }
    })
    draw()
    state.value = 'ready'
  } catch {
    map?.remove()
    map = null
    if (!stopped) state.value = 'error'
  }
})

watch(() => [centre.value, props.zones, props.editingId, props.radiusKm], draw, { deep: true })

function centreAtMap() {
  const at = map?.getCenter().wrap()
  if (at) centre.value = { lat: at.lat, lng: at.lng }
}

onBeforeUnmount(() => {
  stopped = true
  map?.remove()
  map = null
  layer = null
})

</script>

<template>
  <div class="zone-map">
    <div ref="host" class="zone-map__map" :role="state === 'error' ? undefined : 'application'" :aria-label="t('deliveryZones.map')" data-test="zone-map" />
    <p v-if="state === 'loading'" class="zone-map__status" role="status" data-test="zone-map-loading">{{ t('deliveryZones.mapLoading') }}</p>
    <p v-else-if="state === 'error'" class="zone-map__status zone-map__status--error" role="alert" data-test="zone-map-error">
      <q-icon name="o_error_outline" size="20px" />
      <span>{{ t('deliveryZones.mapError') }}</span>
    </p>
    <AppButton variant="secondary" block icon="o_center_focus_strong" :label="t('deliveryZones.centreAtMap')" :disabled="state !== 'ready'" data-test="zone-centre-at-map" @click="centreAtMap" />
  </div>
</template>

<style scoped>
.zone-map { display: flex; flex-direction: column; gap: var(--space-2); }
.zone-map__map { height: 320px; border: 1px solid var(--line-strong); border-radius: var(--radius-md); overflow: hidden; background: var(--surface-2); }
.zone-map__status { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-md); color: var(--ink-2); }
.zone-map__status--error { color: var(--danger); }
.zone-map :deep(.zone-map__zone) { stroke: var(--ink-2); fill: var(--ink-2); fill-opacity: 0.1; }
.zone-map :deep(.zone-map__editing) { stroke: var(--primary); fill: var(--primary); fill-opacity: 0.2; }
</style>
