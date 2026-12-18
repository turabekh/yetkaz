<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { copyText, shareContent, shownUrl, telegramShareUrl } from '../../core/share/share'
import AppButton from '../base/AppButton.vue'
import QrCode from '../base/QrCode.vue'

const props = defineProps<{ url: string; title: string; text: string }>()
const { t } = useI18n()
const note = ref<'copied' | 'failed' | null>(null)
const telegramHref = computed(() => telegramShareUrl({ url: props.url, text: props.text }))

watch(
  () => props.url,
  () => {
    note.value = null
  }
)

async function share() {
  const outcome = await shareContent({ url: props.url, title: props.title, text: props.text })
  note.value = outcome === 'copied' || outcome === 'failed' ? outcome : null
}

async function copy() {
  note.value = (await copyText(props.url)) ? 'copied' : 'failed'
}
</script>

<template>
  <section class="share-panel" data-test="share-panel">
    <div class="share-panel__qr">
      <QrCode :value="url" :label="t('share.qrLabel', { url: shownUrl(url) })" />
    </div>
    <p class="share-panel__hint">{{ t('share.scanHint') }}</p>
    <p class="share-panel__url" data-test="share-url">{{ shownUrl(url) }}</p>
    <div class="share-panel__actions">
      <AppButton size="lg" block icon="o_share" :label="t('share.send')" data-test="share-send" @click="share" />
      <a class="share-panel__telegram" :href="telegramHref" target="_blank" rel="noopener" data-test="share-telegram">
        <q-icon name="o_send" size="20px" />
        <span>{{ t('share.telegram') }}</span>
      </a>
      <AppButton variant="secondary" block icon="o_content_copy" :label="t('share.copy')" data-test="share-copy" @click="copy" />
    </div>
    <p v-if="note" class="share-panel__note" :class="{ 'share-panel__note--failed': note === 'failed' }" role="status" data-test="share-note">
      {{ note === 'copied' ? t('share.copied') : t('share.copyFailed') }}
    </p>
  </section>
</template>

<style scoped>
.share-panel { display: flex; flex-direction: column; align-items: stretch; gap: var(--space-3); width: 100%; max-width: 360px; margin: 0 auto; }
.share-panel__qr { width: 100%; max-width: 280px; margin: 0 auto; padding: var(--space-2); border: 1px solid var(--line); border-radius: var(--radius-lg); background: #ffffff; }
.share-panel__hint { margin: 0; text-align: center; font-size: var(--text-sm); color: var(--ink-2); }
.share-panel__url { margin: 0; text-align: center; font-size: var(--text-lg); font-weight: 700; overflow-wrap: anywhere; }
.share-panel__actions { display: flex; flex-direction: column; gap: var(--space-2); }
.share-panel__telegram {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  min-height: var(--touch);
  border: 1px solid var(--primary);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--primary);
  font-weight: 700;
  text-decoration: none;
}
.share-panel__telegram:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.share-panel__note { margin: 0; text-align: center; font-size: var(--text-sm); color: var(--primary); }
.share-panel__note--failed { color: var(--danger); }
</style>
