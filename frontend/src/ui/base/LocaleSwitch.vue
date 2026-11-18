<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useLocaleStore } from '../../core/stores/locale'

const { t } = useI18n()
const store = useLocaleStore()

const options = computed(() =>
  store.choices.map((code) => ({
    code,
    short: t(`locale.short.${code}`),
    name: t(`locale.names.${code}`),
    active: code === store.locale
  }))
)
</script>

<template>
  <div class="locale-switch" role="group" :aria-label="t('locale.label')">
    <button
      v-for="option in options"
      :key="option.code"
      type="button"
      class="locale-switch__option"
      :class="{ 'locale-switch__option--active': option.active }"
      :aria-pressed="option.active ? 'true' : 'false'"
      :aria-label="option.name"
      :lang="option.code"
      :data-locale="option.code"
      @click="store.choose(option.code)"
    >
      {{ option.short }}
    </button>
  </div>
</template>

<style scoped>
.locale-switch {
  display: inline-flex;
  gap: var(--space-1);
  padding: var(--space-1);
  border-radius: var(--radius-pill);
  background: var(--primary-press);
}
.locale-switch__option {
  min-width: var(--touch);
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--ink-inverse);
  font: inherit;
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
}
.locale-switch__option--active {
  background: var(--surface);
  color: var(--primary);
}
</style>
