<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import AppCard from '../../base/AppCard.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import StatusPill from '../../base/StatusPill.vue'
import MoneyText from '../../base/MoneyText.vue'
import EmptyState from '../../base/EmptyState.vue'
import MicButton, { type MicState } from '../../base/MicButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import ProductPhoto from '../../base/ProductPhoto.vue'
import ProductCard from '../../base/ProductCard.vue'
import type { ProductCardData } from '../../../core/api/catalog'

const { t } = useI18n()

const pieces = ref(2)
const kilos = ref(1.5)
const litres = ref(0.3)
const atMin = ref(1)
const atMax = ref(5)
const lastEvent = ref('')
const micStates: MicState[] = ['idle', 'recording', 'sending', 'error']
const samplePhoto = { thumb_url: '/api/files/products/sample/thumb', full_url: '/api/files/products/sample/full' }
const sampleCards: ProductCardData[] = [
  { id: 'g1', name_uz: 'Patir non', name_ru: 'Лепёшка патир', unit: 'piece', step: '1.000', is_weighed: false, price: 4000, availability: 'in', photo: null },
  { id: 'g2', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, availability: 'low', photo: null },
  { id: 'g3', name_uz: 'Kungaboqar yogʻi', name_ru: 'Подсолнечное масло', unit: 'l', step: '1.000', is_weighed: false, price: 21000, availability: 'out', photo: null }
]
const variants = ['primary', 'secondary', 'quiet', 'danger'] as const

function record(event: string) {
  lastEvent.value = event
}
</script>

<template>
  <q-page class="gallery">
    <AdminPageHeader :title="t('gallery.title')" />
    <p class="gallery__event" role="status">{{ t('gallery.lastEvent', { event: lastEvent || t('gallery.none') }) }}</p>

    <AppCard :title="t('gallery.buttons')" data-test="gallery-buttons">
      <div class="gallery__row">
        <AppButton v-for="variant in variants" :key="variant" :variant="variant" :label="t(`gallery.${variant}`)" @click="record(variant)" />
      </div>
      <div class="gallery__row">
        <AppButton v-for="variant in variants" :key="variant" :variant="variant" size="lg" :label="t('gallery.large')" loading />
      </div>
      <div class="gallery__row">
        <AppButton v-for="variant in variants" :key="variant" :variant="variant" :label="t('gallery.disabled')" disabled />
        <AppButton icon="o_shopping_cart" :label="t('gallery.primary')" block size="lg" />
      </div>
    </AppCard>

    <AppCard :title="t('gallery.stepper')" data-test="gallery-stepper">
      <div class="gallery__row">
        <QtyStepper v-model="pieces" :unit-label="t('units.piece')" :max="5" @remove="record('remove')" />
        <QtyStepper v-model="kilos" :unit-label="t('units.kg')" :step="0.5" @remove="record('remove')" />
        <QtyStepper v-model="litres" :unit-label="t('units.litre')" :step="0.1" @remove="record('remove')" />
        <QtyStepper v-model="atMin" :unit-label="t('units.piece')" data-test="stepper-at-min" @remove="record('remove')" />
        <QtyStepper v-model="atMax" :unit-label="t('units.piece')" :max="5" data-test="stepper-at-max" @remove="record('remove')" />
        <QtyStepper :model-value="1" :unit-label="t('units.piece')" disabled />
      </div>
    </AppCard>

    <AppCard :title="t('gallery.scanner')" data-test="gallery-scanner">
      <BarcodeScanner :listen-wedge="false" @scanned="(code) => record(code)" />
    </AppCard>

    <AppCard :title="t('gallery.photo')" data-test="gallery-photo">
      <div class="gallery__row">
        <div class="gallery__photo"><ProductPhoto :photo="null" :alt="t('gallery.photoAlt')" /></div>
        <div class="gallery__photo"><ProductPhoto :photo="samplePhoto" :alt="t('gallery.photoAlt')" /></div>
        <div class="gallery__photo gallery__photo--full"><ProductPhoto :photo="null" size="full" :alt="t('gallery.photoAlt')" /></div>
      </div>
    </AppCard>

    <AppCard :title="t('gallery.productCard')" data-test="gallery-product-card">
      <div class="gallery__row">
        <div v-for="card in sampleCards" :key="card.id" class="gallery__card"><ProductCard :product="card" /></div>
      </div>
    </AppCard>

    <AppCard :title="t('gallery.cards')" data-test="gallery-cards">
      <div class="gallery__row">
        <AppCard :title="t('gallery.cardTitle')" data-test="card-with-actions">
          <template #actions><AppButton variant="quiet" :label="t('gallery.quiet')" @click="record('card')" /></template>
          {{ t('gallery.cardBody') }}
        </AppCard>
        <AppCard data-test="card-plain">{{ t('gallery.cardBody') }}</AppCard>
      </div>
    </AppCard>

    <AppCard :title="t('gallery.pills')" data-test="gallery-pills">
      <div class="gallery__row">
        <StatusPill tone="done" icon="o_check_circle" :label="t('gallery.pillDone')" />
        <StatusPill tone="attention" icon="o_warning" :label="t('gallery.pillAttention')" />
        <StatusPill tone="danger" icon="o_block" :label="t('gallery.pillDanger')" />
        <StatusPill tone="info" icon="o_sync" :label="t('gallery.pillInfo')" />
        <StatusPill tone="neutral" icon="o_fiber_new" :label="t('gallery.pillNeutral')" />
      </div>
    </AppCard>

    <AppCard :title="t('gallery.money')" data-test="gallery-money">
      <div class="gallery__row gallery__row--baseline">
        <MoneyText :amount="0" size="sm" />
        <MoneyText :amount="12000" />
        <MoneyText :amount="1250000" size="xl" />
        <MoneyText :amount="98765432" size="3xl" />
      </div>
    </AppCard>

    <AppCard :title="t('gallery.empty')" data-test="gallery-empty">
      <EmptyState icon="o_shopping_basket" :text="t('gallery.emptyText')" :action-label="t('gallery.emptyAction')" @action="record('action')" />
      <EmptyState :text="t('gallery.emptyText')" />
    </AppCard>

    <AppCard :title="t('gallery.mic')" data-test="gallery-mic">
      <div class="gallery__row">
        <MicButton
          v-for="state in micStates"
          :key="state"
          :state="state"
          :elapsed-seconds="7"
          @start="record('start')"
          @stop="record('stop')"
          @cancel="record('cancel')"
        />
      </div>
    </AppCard>
  </q-page>
</template>

<style scoped>
.gallery { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4); max-width: 960px; }
.gallery__event { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.gallery__row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); margin-bottom: var(--space-3); }
.gallery__row--baseline { align-items: baseline; }
.gallery__photo { width: 64px; }
.gallery__card { width: 160px; }
.gallery__photo--full { width: 200px; }
@media (min-width: 768px) { .gallery { padding: var(--space-6); } }
</style>
