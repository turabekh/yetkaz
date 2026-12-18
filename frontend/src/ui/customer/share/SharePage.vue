<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { shopUrl } from '../../../core/share/share'
import { useBrandName } from '../../base/useBrandName'
import SharePanel from '../../share/SharePanel.vue'

const { t } = useI18n()
const name = useBrandName()
const url = computed(() => shopUrl(window.location.origin))
</script>

<template>
  <q-page class="share-page">
    <h1 class="share-page__title">{{ t('share.customerTitle') }}</h1>
    <p class="share-page__intro">{{ t('share.customerIntro') }}</p>
    <SharePanel :url="url" :title="name" :text="t('share.message', { name })" />
  </q-page>
</template>

<style scoped>
.share-page { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); }
.share-page__title { margin: 0; font-size: var(--text-xl); line-height: 1.2; }
.share-page__intro { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
</style>
