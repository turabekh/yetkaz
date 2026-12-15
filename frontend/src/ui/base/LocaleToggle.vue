<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useLocaleStore } from '../../core/stores/locale'

const { t } = useI18n()
const store = useLocaleStore()
const next = computed(() => {
  const choices = store.choices
  const index = choices.indexOf(store.locale)
  return choices[(index + 1) % choices.length] ?? store.locale
})
</script>

<template>
  <button
    v-if="next !== store.locale"
    type="button"
    class="locale-toggle"
    data-test="locale-toggle"
    :data-locale="next"
    :lang="next"
    :aria-label="t('locale.switchTo', { name: t(`locale.names.${next}`) })"
    :title="t('locale.switchTo', { name: t(`locale.names.${next}`) })"
    @click="store.choose(next)"
  >
    <span class="locale-toggle__code">{{ t(`locale.short.${next}`) }}</span>
  </button>
</template>

<style scoped>
.locale-toggle {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  min-width: var(--touch);
  min-height: var(--touch);
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--ink-inverse);
  font: inherit;
  cursor: pointer;
}
.locale-toggle__code {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 38px;
  min-height: 32px;
  padding: 0 var(--space-2);
  border-radius: var(--radius-pill);
  background: var(--primary-press);
  font-size: var(--text-sm);
  font-weight: 700;
}
.locale-toggle:focus-visible { outline: 2px solid var(--ink-inverse); }
</style>
