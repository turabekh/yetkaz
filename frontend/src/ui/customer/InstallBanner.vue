<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../base/AppButton.vue'
import { currentInstallEnvironment, useInstallStore } from '../../core/stores/install'

const { t } = useI18n()
const store = useInstallStore()
const environment = currentInstallEnvironment()
const offer = computed(() => store.offer(environment))
</script>

<template>
  <section v-if="offer !== 'none'" class="install-banner" data-test="install-banner" :data-offer="offer" :aria-label="t('install.title')">
    <q-icon class="install-banner__icon" :name="offer === 'ios' ? 'ios_share' : 'install_mobile'" size="24px" />
    <div class="install-banner__body">
      <p class="install-banner__title">{{ t('install.title') }}</p>
      <p class="install-banner__text" data-test="install-text">{{ offer === 'ios' ? t('install.iosHint') : t('install.text') }}</p>
    </div>
    <AppButton v-if="offer === 'prompt'" :label="t('install.action')" :loading="store.pending" data-test="install-action" @click="store.install()" />
    <button type="button" class="install-banner__close" data-test="install-dismiss" :aria-label="t('install.dismiss')" @click="store.dismiss()">
      <q-icon name="close" size="20px" />
    </button>
  </section>
</template>

<style scoped>
.install-banner {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin: var(--space-3);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
}
.install-banner__icon { flex: none; color: var(--primary); }
.install-banner__body { flex: 1; min-width: 0; }
.install-banner__title { margin: 0; font-weight: 600; }
.install-banner__text { margin: 0; color: var(--ink-2); }
.install-banner__close {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: var(--touch);
  height: var(--touch);
  padding: 0;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}
.install-banner__close:focus-visible { outline: 2px solid var(--primary); }
</style>
