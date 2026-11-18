<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AuditEntry } from '../../core/api/types'
import { diffSnapshots, formatDiffValue, type DiffKind } from '../../core/domain/diff'
import AppButton from '../base/AppButton.vue'
import StatusPill, { type StatusTone } from '../base/StatusPill.vue'

const props = defineProps<{ entry: AuditEntry }>()
defineEmits<{ close: [] }>()
const { t } = useI18n()

const rows = computed(() => diffSnapshots(props.entry.before, props.entry.after))

const kindLook: Record<DiffKind, { tone: StatusTone; icon: string }> = {
  added: { tone: 'done', icon: 'o_add_circle' },
  removed: { tone: 'danger', icon: 'o_remove_circle' },
  changed: { tone: 'attention', icon: 'o_change_circle' },
  unchanged: { tone: 'neutral', icon: 'o_check' }
}
</script>

<template>
  <aside class="diff-sheet" role="dialog" :aria-label="t('audit.diffTitle')" data-test="audit-diff">
    <header class="diff-sheet__head">
      <div>
        <h2 class="diff-sheet__title">{{ t('audit.diffTitle') }}</h2>
        <p class="diff-sheet__meta">{{ entry.action }} · {{ entry.entity }}<template v-if="entry.entity_id"> · {{ entry.entity_id }}</template></p>
      </div>
      <AppButton variant="quiet" icon="o_close" :label="t('audit.close')" data-test="diff-close" @click="$emit('close')" />
    </header>
    <p v-if="rows.length === 0" class="diff-sheet__empty" data-test="diff-empty">{{ t('audit.noChanges') }}</p>
    <div v-else class="diff-sheet__scroll">
      <table class="diff-sheet__table">
        <thead>
          <tr>
            <th scope="col">{{ t('audit.field') }}</th>
            <th scope="col">{{ t('audit.before') }}</th>
            <th scope="col">{{ t('audit.after') }}</th>
            <th scope="col" />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="row.path"
            :class="`diff-sheet__row--${row.kind}`"
            :data-kind="row.kind"
            :data-path="row.path"
            data-test="diff-row"
          >
            <td class="diff-sheet__path">{{ row.path }}</td>
            <td class="diff-sheet__value">{{ formatDiffValue(row.before) }}</td>
            <td class="diff-sheet__value">{{ formatDiffValue(row.after) }}</td>
            <td><StatusPill :tone="kindLook[row.kind].tone" :icon="kindLook[row.kind].icon" :label="t(`audit.kind.${row.kind}`)" /></td>
          </tr>
        </tbody>
      </table>
    </div>
  </aside>
</template>

<style scoped>
.diff-sheet {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  z-index: 3000;
  width: min(560px, 100vw);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-4);
  background: var(--surface);
  box-shadow: var(--shadow-2);
  overflow: auto;
}
.diff-sheet__head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); }
.diff-sheet__title { margin: 0; font-size: var(--text-lg); line-height: 1.3; }
.diff-sheet__meta { margin: var(--space-1) 0 0; color: var(--ink-2); font-size: var(--text-sm); font-family: var(--font-mono); }
.diff-sheet__empty { color: var(--ink-2); margin: 0; }
.diff-sheet__scroll { overflow-x: auto; }
.diff-sheet__table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.diff-sheet__table th { text-align: left; color: var(--ink-2); padding: var(--space-2); border-bottom: 1px solid var(--line-strong); }
.diff-sheet__table td { padding: var(--space-2); border-bottom: 1px solid var(--line); vertical-align: top; }
.diff-sheet__path, .diff-sheet__value { font-family: var(--font-mono); word-break: break-word; }
.diff-sheet__row--changed { background: var(--attention-tint); }
.diff-sheet__row--added { background: var(--primary-tint); }
.diff-sheet__row--removed { background: var(--danger-tint); }
.diff-sheet__row--unchanged { color: var(--ink-2); }
</style>
