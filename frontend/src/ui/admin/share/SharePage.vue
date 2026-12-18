<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../../../core/api/client'
import { botUrl, shopUrl, shownUrl } from '../../../core/share/share'
import { useBrandStore } from '../../../core/stores/brand'
import AppButton from '../../base/AppButton.vue'
import QrCode from '../../base/QrCode.vue'
import { useBrandName } from '../../base/useBrandName'
import SharePanel from '../../share/SharePanel.vue'
import AdminPageHeader from '../AdminPageHeader.vue'

type Target = 'site' | 'bot'

const printClass = 'share-print'
const { t } = useI18n()
const brand = useBrandStore()
const name = useBrandName()
const target = ref<Target>('site')
const botLink = ref<string | null>(null)
const siteUrl = computed(() => shopUrl(window.location.origin))
const url = computed(() => (target.value === 'bot' && botLink.value ? botLink.value : siteUrl.value))
const targets = computed<Target[]>(() => (botLink.value ? ['site', 'bot'] : ['site']))
const posterLines = computed(() => [
  { locale: 'uz', title: t('share.poster.title', {}, { locale: 'uz' }), steps: t(`share.poster.${target.value}`, {}, { locale: 'uz' }) },
  { locale: 'ru', title: t('share.poster.title', {}, { locale: 'ru' }), steps: t(`share.poster.${target.value}`, {}, { locale: 'ru' }) }
])

function print() {
  window.print()
}

onMounted(async () => {
  document.body.classList.add(printClass)
  try {
    botLink.value = botUrl((await api.telegramStatus()).bot_username)
  } catch {
    botLink.value = null
  }
})

onBeforeUnmount(() => {
  document.body.classList.remove(printClass)
})
</script>

<template>
  <q-page class="share-admin">
    <AdminPageHeader class="no-print" :title="t('share.adminTitle')" :intro="t('share.adminIntro')">
      <template #action>
        <AppButton icon="o_print" :label="t('share.print')" data-test="share-print" @click="print" />
      </template>
    </AdminPageHeader>

    <div v-if="targets.length > 1" class="share-admin__targets no-print" role="group" :aria-label="t('share.targetLabel')">
      <button
        v-for="item in targets"
        :key="item"
        type="button"
        class="share-admin__target"
        :class="{ 'share-admin__target--on': target === item }"
        :aria-pressed="target === item ? 'true' : 'false'"
        :data-test="`share-target-${item}`"
        @click="target = item"
      >
        <q-icon :name="item === 'site' ? 'o_language' : 'o_send'" size="20px" />
        <span>{{ t(`share.target.${item}`) }}</span>
      </button>
    </div>

    <div class="share-admin__columns">
      <SharePanel class="no-print" :url="url" :title="name" :text="t('share.message', { name })" />

      <article class="poster" data-test="share-poster">
        <header class="poster__brand">
          <img v-if="brand.logo" :src="brand.logo.s192" alt="" class="poster__logo">
          <h2 class="poster__name">{{ name }}</h2>
        </header>
        <div class="poster__qr">
          <QrCode :value="url" :label="t('share.qrLabel', { url: shownUrl(url) })" />
        </div>
        <p class="poster__url" data-test="poster-url">{{ shownUrl(url) }}</p>
        <div v-for="line in posterLines" :key="line.locale" class="poster__text" :lang="line.locale">
          <p class="poster__title">{{ line.title }}</p>
          <p class="poster__steps">{{ line.steps }}</p>
        </div>
      </article>
    </div>
  </q-page>
</template>

<style scoped>
.share-admin { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4); }
.share-admin__targets { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.share-admin__target {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: var(--touch);
  padding: 0 var(--space-4);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.share-admin__target--on { border-color: var(--primary); background: var(--primary-tint); color: var(--primary); }
.share-admin__columns { display: flex; flex-wrap: wrap; align-items: flex-start; gap: var(--space-5); }
.share-admin__columns > * { flex: 1 1 300px; }
.poster {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  max-width: 420px;
  margin: 0 auto;
  padding: var(--space-5);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: #ffffff;
  color: #000000;
  text-align: center;
}
.poster__brand { display: flex; align-items: center; justify-content: center; gap: var(--space-3); }
.poster__logo { width: 56px; height: 56px; border-radius: var(--radius-md); object-fit: cover; }
.poster__name { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 1.15; overflow-wrap: anywhere; }
.poster__qr { width: 100%; max-width: 300px; }
.poster__url { margin: 0; font-size: var(--text-xl); font-weight: 800; overflow-wrap: anywhere; }
.poster__text { display: flex; flex-direction: column; gap: var(--space-1); }
.poster__title { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.poster__steps { margin: 0; font-size: var(--text-sm); }
@media print {
  .no-print { display: none !important; }
  .share-admin { padding: 0; background: #ffffff; }
  .share-admin__columns { display: block; }
  .poster { max-width: none; min-height: 90vh; justify-content: center; gap: 8mm; border: 0; padding: 10mm; }
  .poster__logo { width: 28mm; height: 28mm; }
  .poster__name { font-size: 44pt; }
  .poster__qr { max-width: 120mm; }
  .poster__url { font-size: 30pt; }
  .poster__title { font-size: 22pt; }
  .poster__steps { font-size: 14pt; }
}
</style>

<style>
@media print {
  body.share-print .q-header, body.share-print .admin-nav, body.share-print .admin-nav-backdrop { display: none !important; }
  body.share-print .q-page-container { padding: 0 !important; }
  body.share-print .admin-shell__content { padding: 0 !important; }
}
</style>
