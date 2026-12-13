<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Category } from '../../core/api/categories'
import { canBeParent, flattenTree, moveTargets, type CategoryRow } from '../../core/domain/categoryTree'
import { translateErrorCode, translateFieldErrors } from '../../core/i18n/errors'
import { useCategoriesStore } from '../../core/stores/categories'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import EmptyState from '../base/EmptyState.vue'

type Panel =
  | { kind: 'create' }
  | { kind: 'rename'; category: Category }
  | { kind: 'move'; category: Category }
  | { kind: 'delete'; category: Category }

const topLevel = ''

const { t } = useI18n()
const categories = useCategoriesStore()

const panel = ref<Panel | null>(null)
const nameUz = ref('')
const nameRu = ref('')
const parentId = ref<string>(topLevel)
const panelHeading = ref<HTMLElement | null>(null)

const rows = computed<CategoryRow[]>(() => flattenTree(categories.items))
const listError = computed(() => (categories.errorCode ? translateErrorCode(t, categories.errorCode) : ''))
const actionError = computed(() => (categories.actionError ? translateErrorCode(t, categories.actionError.code) : ''))
const fieldErrors = computed(() => translateFieldErrors(t, categories.actionError?.fields ?? null))

const parentOptions = computed<Category[]>(() => {
  const current = panel.value
  if (!current) return []
  if (current.kind === 'move') return moveTargets(categories.items, current.category.id)
  return rows.value.map((row) => row.category).filter((item) => canBeParent(categories.items, item.id))
})

const panelTitle = computed(() => {
  const current = panel.value
  if (!current) return ''
  if (current.kind === 'create') return t('categoriesAdmin.addTitle')
  const name = current.category.name_uz
  if (current.kind === 'rename') return t('categoriesAdmin.renameTitle', { name })
  if (current.kind === 'move') return t('categoriesAdmin.moveTitle', { name })
  return t('categoriesAdmin.deleteTitle', { name })
})

const submitLabel = computed(() => {
  const kind = panel.value?.kind
  if (kind === 'create') return t('categoriesAdmin.create')
  if (kind === 'delete') return t('categoriesAdmin.delete')
  return t('categoriesAdmin.save')
})

function open(next: Panel) {
  categories.clearActionError()
  nameUz.value = next.kind === 'rename' ? next.category.name_uz : ''
  nameRu.value = next.kind === 'rename' ? next.category.name_ru : ''
  parentId.value = next.kind === 'move' ? next.category.parent_id ?? topLevel : topLevel
  panel.value = next
  void nextTick(() => panelHeading.value?.focus())
}

function close() {
  categories.clearActionError()
  panel.value = null
}

function selectedParent(): string | null {
  return parentId.value === topLevel ? null : parentId.value
}

async function submit() {
  const current = panel.value
  if (!current) return
  let ok: boolean
  if (current.kind === 'create')
    ok = await categories.create({ name_uz: nameUz.value, name_ru: nameRu.value, parent_id: selectedParent() })
  else if (current.kind === 'rename') ok = await categories.rename(current.category.id, { name_uz: nameUz.value, name_ru: nameRu.value })
  else if (current.kind === 'move') ok = await categories.move(current.category.id, selectedParent())
  else ok = await categories.remove(current.category.id)
  if (ok) panel.value = null
}

function shift(row: CategoryRow, direction: -1 | 1) {
  void categories.shift(row.category.parent_id, row.siblingIds, row.index, direction)
}

onMounted(() => {
  void categories.load()
})
</script>

<template>
  <q-page class="categories-page">
    <AdminPageHeader :title="t('categoriesAdmin.title')">
      <template #action>
        <AppButton icon="o_add" :label="t('categoriesAdmin.add')" data-test="category-add" @click="open({ kind: 'create' })" />
      </template>
    </AdminPageHeader>

    <form v-if="panel" class="category-panel" :aria-label="panelTitle" data-test="category-panel" @submit.prevent="submit">
      <h2 ref="panelHeading" class="category-panel__title" tabindex="-1" data-test="category-panel-title">{{ panelTitle }}</h2>

      <template v-if="panel.kind === 'create' || panel.kind === 'rename'">
        <label class="category-field">
          <span>{{ t('categoriesAdmin.nameUz') }}</span>
          <input v-model="nameUz" required maxlength="200" :aria-invalid="fieldErrors.name_uz ? true : undefined" data-test="category-name-uz">
          <small v-if="fieldErrors.name_uz" class="category-field__error" data-test="category-name-uz-error">{{ fieldErrors.name_uz }}</small>
        </label>
        <label class="category-field">
          <span>{{ t('categoriesAdmin.nameRu') }}</span>
          <input v-model="nameRu" required maxlength="200" :aria-invalid="fieldErrors.name_ru ? true : undefined" data-test="category-name-ru">
          <small v-if="fieldErrors.name_ru" class="category-field__error">{{ fieldErrors.name_ru }}</small>
        </label>
      </template>

      <label v-if="panel.kind === 'create' || panel.kind === 'move'" class="category-field">
        <span>{{ t('categoriesAdmin.parent') }}</span>
        <select v-model="parentId" data-test="category-parent">
          <option :value="topLevel">{{ t('categoriesAdmin.topLevel') }}</option>
          <option v-for="option in parentOptions" :key="option.id" :value="option.id" :data-test="`category-parent-${option.id}`">{{ option.name_uz }}</option>
        </select>
      </label>

      <p v-if="actionError" class="category-panel__error" role="alert" data-test="category-action-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ actionError }}</span>
      </p>

      <div class="category-panel__actions">
        <AppButton variant="quiet" :label="t('categoriesAdmin.cancel')" data-test="category-cancel" @click="close" />
        <AppButton
          type="submit"
          :variant="panel.kind === 'delete' ? 'danger' : 'primary'"
          :label="submitLabel"
          :loading="categories.pending"
          data-test="category-submit"
        />
      </div>
    </form>

    <p v-if="actionError && !panel" class="categories-page__error" role="alert" data-test="category-list-action-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ actionError }}</span>
    </p>

    <p class="categories-page__live" role="status" aria-live="polite">{{ categories.savedId ? t('categoriesAdmin.saved') : '' }}</p>

    <div v-if="categories.state === 'loading' || categories.state === 'idle'" class="categories-page__status" data-test="category-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="categories.state === 'error'" class="categories-page__error" role="alert" data-test="category-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ listError }}</span>
      <AppButton variant="secondary" :label="t('categoriesAdmin.retry')" @click="categories.load()" />
    </div>
    <EmptyState v-else-if="rows.length === 0" :text="t('categoriesAdmin.empty')" icon="o_category" data-test="category-empty" />
    <ul v-else class="category-tree" data-test="category-tree">
      <li
        v-for="row in rows"
        :key="row.category.id"
        class="category-row"
        :class="`category-row--depth-${row.depth}`"
        :data-test="`category-row-${row.category.id}`"
        :data-depth="row.depth"
      >
        <div class="category-row__names">
          <span class="category-row__name" data-test="category-name">{{ row.category.name_uz }}</span>
          <span class="category-row__sub">{{ row.category.name_ru }}</span>
        </div>
        <span class="category-row__count" data-test="category-count">{{ t('categoriesAdmin.products', { count: row.category.product_count }) }}</span>
        <span class="category-row__actions">
          <button
            type="button"
            class="category-row__shift"
            :aria-label="t('categoriesAdmin.up', { name: row.category.name_uz })"
            :disabled="row.index === 0 || categories.pending"
            data-test="category-up"
            @click="shift(row, -1)"
          >
            <q-icon name="o_arrow_upward" size="20px" />
          </button>
          <button
            type="button"
            class="category-row__shift"
            :aria-label="t('categoriesAdmin.down', { name: row.category.name_uz })"
            :disabled="row.index === row.siblingIds.length - 1 || categories.pending"
            data-test="category-down"
            @click="shift(row, 1)"
          >
            <q-icon name="o_arrow_downward" size="20px" />
          </button>
          <AppButton variant="quiet" icon="o_edit" :label="t('categoriesAdmin.rename')" data-test="category-rename" @click="open({ kind: 'rename', category: row.category })" />
          <AppButton variant="quiet" icon="o_drive_file_move" :label="t('categoriesAdmin.move')" data-test="category-move" @click="open({ kind: 'move', category: row.category })" />
          <AppButton variant="quiet" icon="o_delete" :label="t('categoriesAdmin.delete')" data-test="category-delete" @click="open({ kind: 'delete', category: row.category })" />
        </span>
      </li>
    </ul>
  </q-page>
</template>

<style scoped>
.categories-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.categories-page__status, .categories-page__error { display: flex; align-items: center; gap: var(--space-2); }
.categories-page__status { color: var(--ink-2); }
.categories-page__error { color: var(--danger); flex-wrap: wrap; margin: 0; }
.categories-page__live { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.category-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  max-width: 480px;
  padding: var(--space-4);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.category-panel__title { margin: 0; font-size: var(--text-lg); line-height: 1.3; }
.category-panel__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
.category-panel__actions { display: flex; justify-content: flex-end; gap: var(--space-2); flex-wrap: wrap; }
.category-field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.category-field input, .category-field select {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}
.category-field__error { color: var(--danger); }
.category-tree { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; border-top: 1px solid var(--line); }
.category-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  min-height: var(--touch);
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--line);
}
.category-row--depth-1 { padding-left: var(--space-6); }
.category-row--depth-2 { padding-left: calc(var(--space-6) * 2); }
.category-row__names { display: flex; flex-direction: column; flex: 1 1 160px; min-width: 0; }
.category-row__name { font-weight: 600; }
.category-row__sub, .category-row__count { color: var(--ink-2); font-size: var(--text-sm); }
.category-row__actions { display: inline-flex; flex-wrap: wrap; gap: var(--space-1); }
.category-row__shift {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--touch);
  height: var(--touch);
  border: 0;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--ink);
  cursor: pointer;
}
.category-row__shift:disabled { color: var(--ink-2); opacity: 0.5; cursor: default; }
@media (max-width: 599px) {
  .categories-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .category-row { flex-wrap: nowrap; gap: var(--space-1); padding: var(--space-1) 0; }
  .category-row--depth-1 { padding-left: var(--space-4); }
  .category-row--depth-2 { padding-left: var(--space-6); }
  .category-row__names { flex: 1 1 auto; }
  .category-row__name, .category-row__sub { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .category-row__count { flex: none; font-size: var(--text-xs); }
  .category-row__actions { flex: none; flex-wrap: nowrap; gap: 0; }
  .category-row__shift { width: 36px; height: 44px; }
  .category-row__actions :deep(.app-button) { min-width: 36px; min-height: 44px; padding: 0 var(--space-1); }
  .category-row__actions :deep(.app-button__content > span) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
}
</style>
