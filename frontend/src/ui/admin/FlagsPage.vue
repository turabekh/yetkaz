<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { translateErrorCode } from '../../core/i18n/errors'
import { useAdminFlagsStore } from '../../core/stores/adminFlags'
import AppButton from '../base/AppButton.vue'
import EmptyState from '../base/EmptyState.vue'
import FlagRow from './FlagRow.vue'

const { t } = useI18n()
const flags = useAdminFlagsStore()

const errorText = computed(() => (flags.errorCode ? translateErrorCode(t, flags.errorCode) : ''))

onMounted(() => {
  void flags.load()
})
</script>

<template>
  <q-page class="flags-page">
    <h1 class="flags-page__title">{{ t('flags.title') }}</h1>
    <p class="flags-page__intro">{{ t('flags.intro') }}</p>

    <div v-if="flags.state === 'loading' || flags.state === 'idle'" class="flags-page__status" data-test="flags-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="flags.state === 'error'" class="flags-page__error" role="alert" data-test="flags-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ errorText }}</span>
      <AppButton variant="secondary" :label="t('flags.retry')" @click="flags.load()" />
    </div>
    <EmptyState v-else-if="flags.items.length === 0" :text="t('flags.empty')" icon="o_toggle_off" data-test="flags-empty" />
    <section v-else class="flags-list" data-test="flags-list">
      <FlagRow
        v-for="item in flags.items"
        :key="item.key"
        :flag="item"
        :pending="flags.pending[item.key] === true"
        :saved="flags.savedKey === item.key"
        :error-code="flags.rowErrors[item.key] ?? null"
        @toggle="flags.toggle(item.key, $event)"
        @reset="flags.reset(item.key)"
      />
    </section>
  </q-page>
</template>

<style scoped>
.flags-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.flags-page__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.flags-page__intro { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.flags-page__status, .flags-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.flags-page__status { color: var(--ink-2); }
.flags-page__error { color: var(--danger); flex-wrap: wrap; }
.flags-list { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); overflow: hidden; }
.flags-list > :first-child { border-top: none; }
</style>
