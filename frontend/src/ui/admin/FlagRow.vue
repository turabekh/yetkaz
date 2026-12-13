<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AdminFlag } from '../../core/api/types'
import { formatAuditTime } from '../../core/domain/audit'
import { errorKey } from '../../core/i18n/errors'
import AppButton from '../base/AppButton.vue'

const props = defineProps<{
  flag: AdminFlag
  pending: boolean
  saved: boolean
  errorCode: string | null
}>()

const emit = defineEmits<{ toggle: [enabled: boolean]; reset: [] }>()

const { t, locale } = useI18n()

const switchId = computed(() => `flag-${props.flag.key}`)
const descriptionId = computed(() => `flag-${props.flag.key}-description`)

const lastChange = computed(() => {
  if (!props.flag.updated_at) return t('flags.notChanged')
  return t('flags.changedBy', {
    who: props.flag.updated_by_username ?? t('flags.system'),
    when: formatAuditTime(props.flag.updated_at, locale.value)
  })
})

const input = ref<HTMLInputElement | null>(null)

watch(
  () => [props.pending, props.flag.enabled] as const,
  () => {
    if (input.value && !props.pending) input.value.checked = props.flag.enabled
  }
)

const defaultText = computed(() => t('flags.default', { value: props.flag.default ? t('flags.on') : t('flags.off') }))

function onChange(event: Event) {
  emit('toggle', (event.target as HTMLInputElement).checked)
}
</script>

<template>
  <article class="flag-row" :data-key="flag.key" data-test="flag-row">
    <div class="flag-row__text">
      <label class="flag-row__label" :for="switchId">{{ flag.label }}</label>
      <p :id="descriptionId" class="flag-row__description">{{ flag.description }}</p>
      <p class="flag-row__meta">
        <code>{{ flag.key }}</code>
        <span> · {{ defaultText }}</span>
        <span v-if="flag.overridden" data-test="flag-overridden"> · {{ t('flags.overridden') }}</span>
        <span data-test="flag-last-change"> · {{ lastChange }}</span>
      </p>
    </div>

    <div class="flag-row__control">
      <span class="flag-row__switch">
        <input
          :id="switchId"
          ref="input"
          type="checkbox"
          role="switch"
          :checked="flag.enabled"
          :aria-describedby="descriptionId"
          :disabled="pending"
          data-test="flag-switch"
          @change="onChange"
        >
        <q-icon :name="flag.enabled ? 'o_toggle_on' : 'o_toggle_off'" size="24px" />
        <span data-test="flag-state">{{ flag.enabled ? t('flags.on') : t('flags.off') }}</span>
      </span>
      <p v-if="errorCode" class="flag-row__error" role="alert" data-test="flag-error">
        <q-icon name="o_error" size="16px" />
        <span>{{ t(errorKey(errorCode)) }}</span>
      </p>
      <p v-else-if="saved" class="flag-row__saved" role="status" data-test="flag-saved">
        <q-icon name="o_check" size="16px" />
        <span>{{ t('flags.saved') }}</span>
      </p>
      <AppButton
        v-if="flag.overridden"
        variant="quiet"
        :label="t('flags.reset')"
        :disabled="pending"
        data-test="flag-reset"
        @click="emit('reset')"
      />
    </div>
  </article>
</template>

<style scoped>
.flag-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3) var(--space-4);
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--line);
}
.flag-row__text { flex: 1 1 280px; min-width: 0; }
.flag-row__label { font-weight: 600; font-size: var(--text-sm); color: var(--ink); }
.flag-row__description { margin: var(--space-1) 0 0; font-size: var(--text-sm); color: var(--ink-2); }
.flag-row__meta { margin: var(--space-1) 0 0; font-size: var(--text-xs); color: var(--ink-2); }
.flag-row__control { flex: 0 1 220px; display: flex; flex-direction: column; gap: var(--space-2); align-items: flex-start; }
.flag-row__switch { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); cursor: pointer; }
.flag-row__switch input { width: 24px; height: 24px; }
.flag-row__error, .flag-row__saved { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); }
.flag-row__error { color: var(--danger); }
.flag-row__saved { color: var(--primary); }
@media (max-width: 599px) {
  .flag-row { flex-wrap: nowrap; align-items: flex-start; gap: var(--space-3); padding: var(--space-3); }
  .flag-row__text { flex: 1 1 auto; }
  .flag-row__control { flex: none; align-items: flex-end; }
}
</style>
