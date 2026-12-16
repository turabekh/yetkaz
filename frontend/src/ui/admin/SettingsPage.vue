<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from './AdminPageHeader.vue'
import { hasMessage } from '../../core/i18n/keys'
import en from '../../core/i18n/en'
import { translateErrorCode } from '../../core/i18n/errors'
import { useSettingsStore } from '../../core/stores/settings'
import AppButton from '../base/AppButton.vue'
import EmptyState from '../base/EmptyState.vue'
import SettingRow from './SettingRow.vue'

const { t } = useI18n()
const settings = useSettingsStore()

const errorText = computed(() => (settings.errorCode ? translateErrorCode(t, settings.errorCode) : ''))

function groupTitle(group: string): string {
  const key = `settings.group.${group}`
  return hasMessage(en, key) ? t(key) : group
}

function onSearch(event: Event) {
  settings.setQuery((event.target as HTMLInputElement).value)
}

onMounted(() => {
  void settings.load()
})
</script>

<template>
  <q-page class="settings-page">
    <AdminPageHeader :title="t('settings.title')" />

    <label class="settings-page__search">
      <span class="settings-page__search-label">{{ t('settings.search') }}</span>
      <input
        type="search"
        :value="settings.query"
        :placeholder="t('settings.searchPlaceholder')"
        data-test="settings-search"
        @input="onSearch"
      >
    </label>

    <router-link to="/admin/connections" class="settings-page__link" data-test="settings-connections-link">
      <q-icon name="o_link" size="24px" />
      <span class="settings-page__link-text">
        <strong>{{ t('settings.connectionsTitle') }}</strong>
        <span>{{ t('settings.connectionsText') }}</span>
      </span>
      <q-icon name="o_chevron_right" size="24px" />
    </router-link>

    <div v-if="settings.state === 'loading' || settings.state === 'idle'" class="settings-page__status" data-test="settings-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="settings.state === 'error'" class="settings-page__error" role="alert" data-test="settings-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ errorText }}</span>
      <AppButton variant="secondary" :label="t('settings.retry')" @click="settings.load()" />
    </div>
    <EmptyState v-else-if="settings.sections.length === 0" :text="t('settings.empty')" icon="o_search_off" data-test="settings-empty" />
    <template v-else>
      <section
        v-for="section in settings.sections"
        :key="section.group"
        class="settings-group"
        :data-group="section.group"
        data-test="settings-group"
      >
        <h2 class="settings-group__title">{{ groupTitle(section.group) }}</h2>
        <SettingRow
          v-for="item in section.items"
          :key="item.key"
          :setting="item"
          :draft="settings.drafts[item.key] ?? ''"
          :can-save="settings.canSave(item.key)"
          :pending="settings.pending[item.key] === true"
          :saved="settings.savedKey === item.key"
          :local-error="settings.localError(item.key)"
          :row-error="settings.rowErrors[item.key] ?? null"
          @update="settings.setDraft(item.key, $event)"
          @save="settings.save(item.key)"
          @reset="settings.reset(item.key)"
        />
      </section>
    </template>
  </q-page>
</template>

<style scoped>
.settings-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.settings-page__search { display: flex; flex-direction: column; gap: var(--space-1); max-width: 480px; }
.settings-page__search-label { font-size: var(--text-xs); color: var(--ink-2); }
.settings-page__search input {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}
.settings-page__link {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: var(--touch);
  padding: var(--space-3) var(--space-4);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  color: var(--ink);
  text-decoration: none;
}
.settings-page__link-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.settings-page__link-text span { color: var(--ink-2); }
.settings-page__status, .settings-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.settings-page__status { color: var(--ink-2); }
.settings-page__error { color: var(--danger); flex-wrap: wrap; }
.settings-group { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); overflow: hidden; }
.settings-group__title { margin: 0; padding: var(--space-3) var(--space-4); font-size: var(--text-md); font-weight: 600; }
</style>
