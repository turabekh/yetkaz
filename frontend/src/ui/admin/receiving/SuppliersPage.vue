<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useSuppliersStore } from '../../../core/stores/receiving'
import type { Supplier } from '../../../core/api/receiving'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t } = useI18n()
const store = useSuppliersStore()
const editingId = ref<string | null>(null)
const panelOpen = ref(false)
const saved = ref(false)
const form = reactive({ name: '', phone: '', note: '' })
const search = ref('')
let timer: ReturnType<typeof setTimeout> | null = null

const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function open(supplier: Supplier | null) {
  editingId.value = supplier?.id ?? null
  form.name = supplier?.name ?? ''
  form.phone = supplier?.phone ?? ''
  form.note = supplier?.note ?? ''
  saved.value = false
  store.errorCode = null
  panelOpen.value = true
}

async function submit() {
  const ok = await store.save(editingId.value, { name: form.name.trim(), phone: form.phone.trim() || null, note: form.note.trim() || null })
  if (ok) {
    panelOpen.value = false
    saved.value = true
  }
}

function onSearch() {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => void store.load(search.value), 300)
}

onMounted(() => void store.load(''))
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <q-page class="suppliers-page">
    <AdminPageHeader :title="t('suppliersAdmin.title')" />
    <label class="suppliers-page__field">
      <span>{{ t('suppliersAdmin.search') }}</span>
      <input v-model="search" type="search" autocomplete="off" data-test="supplier-search" @input="onSearch">
    </label>
    <AppButton v-if="!panelOpen" icon="o_add" :label="t('suppliersAdmin.add')" data-test="supplier-add" @click="open(null)" />

    <form v-if="panelOpen" class="suppliers-page__panel" data-test="supplier-panel" @submit.prevent="submit">
      <h2 class="suppliers-page__panel-title">{{ editingId ? t('suppliersAdmin.editTitle') : t('suppliersAdmin.newTitle') }}</h2>
      <label class="suppliers-page__field">
        <span>{{ t('suppliersAdmin.name') }}</span>
        <input v-model="form.name" maxlength="200" required data-test="supplier-name">
      </label>
      <label class="suppliers-page__field">
        <span>{{ t('suppliersAdmin.phone') }}</span>
        <input v-model="form.phone" type="tel" inputmode="tel" data-test="supplier-phone">
      </label>
      <label class="suppliers-page__field">
        <span>{{ t('suppliersAdmin.note') }}</span>
        <input v-model="form.note" data-test="supplier-note">
      </label>
      <p v-if="errorText" class="suppliers-page__error" role="alert" data-test="supplier-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ errorText }}</span>
      </p>
      <div class="suppliers-page__actions">
        <AppButton variant="secondary" :label="t('suppliersAdmin.cancel')" data-test="supplier-cancel" @click="panelOpen = false" />
        <AppButton type="submit" :label="t('suppliersAdmin.save')" :loading="store.saving" data-test="supplier-save" />
      </div>
    </form>
    <p v-if="saved" class="suppliers-page__ok" role="status" data-test="supplier-saved">{{ t('suppliersAdmin.saved') }}</p>
    <p v-if="!panelOpen && errorText" class="suppliers-page__error" role="alert" data-test="supplier-list-error">{{ errorText }}</p>

    <p v-if="store.state === 'loading'" class="suppliers-page__status" data-test="suppliers-loading">
      <q-spinner size="20px" />
      <span>{{ t('base.loading') }}</span>
    </p>
    <p v-else-if="store.state === 'error'" class="suppliers-page__error" role="alert" data-test="suppliers-error">
      <span>{{ t('suppliersAdmin.error') }}</span>
      <AppButton variant="secondary" :label="t('suppliersAdmin.retry')" @click="store.load()" />
    </p>
    <EmptyState v-else-if="store.state === 'ready' && store.items.length === 0" :text="t('suppliersAdmin.empty')" data-test="suppliers-empty" />
    <ul v-else class="suppliers-page__list">
      <li v-for="item in store.items" :key="item.id" class="suppliers-page__row" data-test="supplier-row">
        <span class="suppliers-page__name">
          <strong>{{ item.name }}</strong>
          <span v-if="item.phone" class="suppliers-page__muted">{{ item.phone }}</span>
        </span>
        <StatusPill
          :tone="item.active ? 'done' : 'neutral'"
          :icon="item.active ? 'o_check_circle' : 'o_block'"
          :label="item.active ? t('suppliersAdmin.active') : t('suppliersAdmin.inactive')"
        />
        <AppButton variant="quiet" :label="t('suppliersAdmin.edit')" data-test="supplier-edit" @click="open(item)" />
        <AppButton
          variant="secondary"
          :label="item.active ? t('suppliersAdmin.deactivate') : t('suppliersAdmin.activate')"
          data-test="supplier-toggle"
          @click="store.setActive(item.id, !item.active)"
        />
      </li>
    </ul>
  </q-page>
</template>

<style scoped>
.suppliers-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); max-width: 720px; }
.suppliers-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.suppliers-page__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.suppliers-page__panel { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.suppliers-page__panel-title { margin: 0; font-size: var(--text-lg); }
.suppliers-page__actions { display: flex; gap: var(--space-2); justify-content: flex-end; }
.suppliers-page__status, .suppliers-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.suppliers-page__error { color: var(--danger); }
.suppliers-page__ok { margin: 0; color: var(--primary); font-size: var(--text-sm); }
.suppliers-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.suppliers-page__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.suppliers-page__row { display: flex; align-items: center; gap: var(--space-2); min-height: 56px; border-bottom: 1px solid var(--line); flex-wrap: wrap; }
.suppliers-page__name { display: flex; flex-direction: column; flex: 1; }
</style>
