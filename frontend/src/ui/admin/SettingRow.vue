<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Setting } from '../../core/api/types'
import { formatAuditTime } from '../../core/domain/audit'
import { displayValue } from '../../core/domain/settings'
import { errorKey, fieldErrorKey } from '../../core/i18n/errors'
import type { RowError } from '../../core/stores/settings'
import AppButton from '../base/AppButton.vue'
import StatusPill from '../base/StatusPill.vue'

const props = defineProps<{
  setting: Setting
  draft: string
  canSave: boolean
  pending: boolean
  saved: boolean
  localError: string | null
  rowError: RowError | null
}>()

const emit = defineEmits<{ update: [draft: string]; save: []; reset: [] }>()

const { t, locale } = useI18n()

const inputId = computed(() => `setting-${props.setting.key}`)

const lastChange = computed(() => {
  if (!props.setting.updated_at) return t('settings.notChanged')
  return t('settings.changedBy', {
    who: props.setting.updated_by_username ?? t('settings.system'),
    when: formatAuditTime(props.setting.updated_at, locale.value)
  })
})

const defaultText = computed(() =>
  props.setting.type === 'bool'
    ? t('settings.default', { value: props.setting.default === true ? t('settings.on') : t('settings.off') })
    : t('settings.default', { value: displayValue(props.setting.default) })
)

const rangeText = computed(() =>
  props.setting.min !== null && props.setting.max !== null
    ? t('settings.range', { min: String(props.setting.min), max: String(props.setting.max) })
    : ''
)

const errorText = computed(() => {
  if (props.rowError) {
    return props.rowError.reason ? t(fieldErrorKey(props.rowError.reason)) : t(errorKey(props.rowError.code))
  }
  return props.localError && props.draft.trim() !== '' ? t(fieldErrorKey(props.localError)) : ''
})

function onInput(event: Event) {
  emit('update', (event.target as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement).value)
}

function onToggle(event: Event) {
  emit('update', (event.target as HTMLInputElement).checked ? 'true' : 'false')
}
</script>

<template>
  <article class="setting-row" :data-key="setting.key" data-test="setting-row">
    <div class="setting-row__text">
      <label class="setting-row__label" :for="setting.read_only ? undefined : inputId">{{ setting.label }}</label>
      <p class="setting-row__description">{{ setting.description }}</p>
      <p class="setting-row__meta">
        <code>{{ setting.key }}</code>
        <template v-if="!setting.read_only">
          <span> · {{ defaultText }}</span>
          <span v-if="rangeText"> · {{ rangeText }}</span>
          <span data-test="setting-last-change"> · {{ lastChange }}</span>
        </template>
      </p>
    </div>

    <div v-if="setting.read_only" class="setting-row__control" data-test="setting-readonly">
      <StatusPill
        :tone="setting.is_set ? 'done' : 'attention'"
        :icon="setting.is_set ? 'o_check_circle' : 'o_error_outline'"
        :label="setting.is_set ? t('settings.platformSet') : t('settings.notSet')"
        data-test="setting-set-state"
      />
      <span v-if="setting.env_var" class="setting-row__env">{{ t('settings.envVar', { name: setting.env_var }) }}</span>
    </div>

    <div v-else class="setting-row__control">
      <label v-if="setting.type === 'bool'" class="setting-row__toggle">
        <input :id="inputId" type="checkbox" :checked="draft === 'true'" data-test="setting-input" @change="onToggle">
        <span>{{ draft === 'true' ? t('settings.on') : t('settings.off') }}</span>
      </label>
      <select v-else-if="setting.type === 'enum'" :id="inputId" :value="draft" data-test="setting-input" @change="onInput">
        <option v-for="option in setting.options" :key="option" :value="option">{{ option }}</option>
      </select>
      <textarea
        v-else-if="setting.type === 'text' || setting.type === 'json'"
        :id="inputId"
        :value="draft"
        rows="4"
        spellcheck="false"
        :class="{ 'setting-row__mono': setting.type === 'json' }"
        data-test="setting-input"
        @input="onInput"
      />
      <input
        v-else
        :id="inputId"
        :value="draft"
        :inputmode="setting.type === 'int' ? 'numeric' : setting.type === 'decimal' ? 'decimal' : 'text'"
        type="text"
        data-test="setting-input"
        @input="onInput"
      >
      <p v-if="errorText" class="setting-row__error" role="alert" data-test="setting-error">
        <q-icon name="o_error" size="16px" />
        <span>{{ errorText }}</span>
      </p>
      <p v-else-if="saved" class="setting-row__saved" role="status" data-test="setting-saved">
        <q-icon name="o_check" size="16px" />
        <span>{{ t('settings.saved') }}</span>
      </p>
      <div class="setting-row__actions">
        <AppButton
          v-if="setting.overridden"
          variant="quiet"
          :label="t('settings.reset')"
          :disabled="pending"
          data-test="setting-reset"
          @click="emit('reset')"
        />
        <AppButton :label="t('settings.save')" :disabled="!canSave" :loading="pending" data-test="setting-save" @click="emit('save')" />
      </div>
    </div>
  </article>
</template>

<style scoped>
.setting-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3) var(--space-4);
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--line);
}
.setting-row__text { flex: 1 1 280px; min-width: 0; }
.setting-row__label { font-weight: 600; font-size: var(--text-sm); color: var(--ink); }
.setting-row__description { margin: var(--space-1) 0 0; font-size: var(--text-sm); color: var(--ink-2); }
.setting-row__meta { margin: var(--space-1) 0 0; font-size: var(--text-xs); color: var(--ink-2); }
.setting-row__control { flex: 1 1 260px; display: flex; flex-direction: column; gap: var(--space-2); align-items: stretch; }
.setting-row__control input[type='text'],
.setting-row__control select,
.setting-row__control textarea {
  min-height: var(--touch);
  padding: var(--space-2);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
}
.setting-row__mono { font-family: var(--font-mono); }
.setting-row__toggle { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.setting-row__toggle input { width: 24px; height: 24px; }
.setting-row__env { font-size: var(--text-xs); color: var(--ink-2); }
.setting-row__error, .setting-row__saved { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); }
.setting-row__error { color: var(--danger); }
.setting-row__saved { color: var(--primary); }
.setting-row__actions { display: flex; justify-content: flex-end; gap: var(--space-2); }
@media (max-width: 599px) {
  .setting-row { gap: var(--space-2); padding: var(--space-3); }
  .setting-row__text, .setting-row__control { flex: 1 1 100%; }
  .setting-row__control { flex-direction: row; flex-wrap: wrap; align-items: center; }
  .setting-row__control > input[type='text'], .setting-row__control > select, .setting-row__control > textarea { flex: 1 1 140px; min-width: 0; }
  .setting-row__error, .setting-row__saved, .setting-row__env { flex: 1 1 100%; }
  .setting-row__actions { flex: none; margin-left: auto; }
}
</style>
