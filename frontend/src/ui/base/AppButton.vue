<script setup lang="ts">
import { useI18n } from 'vue-i18n'

export type ButtonVariant = 'primary' | 'secondary' | 'quiet' | 'danger'
export type ButtonSize = 'md' | 'lg'

const props = withDefaults(
  defineProps<{
    label: string
    variant?: ButtonVariant
    size?: ButtonSize
    icon?: string | undefined
    loading?: boolean
    disabled?: boolean
    block?: boolean
    iconOnly?: boolean
    type?: 'button' | 'submit'
  }>(),
  { variant: 'primary', size: 'md', icon: undefined, loading: false, disabled: false, block: false, iconOnly: false, type: 'button' }
)

const emit = defineEmits<{ click: [event: MouseEvent] }>()
const { t } = useI18n()

function onClick(event: MouseEvent) {
  if (props.loading || props.disabled) return
  emit('click', event)
}
</script>

<template>
  <button
    :type="type"
    class="app-button"
    :class="[`app-button--${variant}`, `app-button--${size}`, { 'app-button--block': block, 'app-button--icon': iconOnly, 'app-button--loading': loading }]"
    :disabled="disabled"
    :aria-label="iconOnly ? label : undefined"
    :aria-busy="loading ? 'true' : undefined"
    @click="onClick"
  >
    <span class="app-button__content" :aria-hidden="loading ? 'true' : undefined">
      <q-icon v-if="icon" :name="icon" size="20px" />
      <span v-if="!iconOnly">{{ label }}</span>
    </span>
    <span v-if="loading" class="app-button__spinner" role="progressbar" :aria-label="t('base.loading')">
      <q-spinner size="20px" />
    </span>
  </button>
</template>

<style scoped>
.app-button {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: var(--touch);
  min-width: var(--touch);
  padding: 0 var(--space-5);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  font: inherit;
  font-size: var(--text-lg);
  line-height: 24px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease;
}
.app-button--lg { min-height: var(--touch-lg); }
.app-button--block { display: flex; width: 100%; }
.app-button__content { display: inline-flex; align-items: center; gap: var(--space-2); }
.app-button--loading .app-button__content { visibility: hidden; }
.app-button__spinner { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
.app-button--primary { background: var(--primary); color: var(--ink-inverse); }
.app-button--primary:active { background: var(--primary-press); }
.app-button--secondary { background: var(--surface); color: var(--primary); border-color: var(--line-strong); }
.app-button--quiet { background: transparent; color: var(--primary); }
.app-button--quiet:active, .app-button--secondary:active { background: var(--primary-tint); }
.app-button--danger { background: var(--danger); color: var(--ink-inverse); }
.app-button:disabled { background: var(--surface-2); color: var(--ink-2); border-color: var(--line); cursor: not-allowed; }
.app-button--loading { cursor: progress; }
.app-button--icon { min-width: 0; min-height: 0; width: calc(var(--space-10) + var(--space-1)); height: calc(var(--space-10) + var(--space-1)); padding: 0; border-radius: var(--radius-sm); }
.app-button--icon.app-button--secondary { background: var(--primary-tint); border-color: transparent; }
@media (max-width: 599px) {
  .app-button { padding: 0 var(--space-4); font-size: var(--text-md); line-height: 22px; }
  .app-button--lg { font-size: var(--text-lg); }
  .app-button--icon { padding: 0; }
}
</style>
