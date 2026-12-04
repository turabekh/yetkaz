<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { ageParts, canSimulatePayments, devTabFrom, devTabs, type DevTab } from '../../../core/domain/dev'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useDevStore } from '../../../core/stores/dev'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'
import DevProgressTab from './DevProgressTab.vue'
import DevAgentsTab from './DevAgentsTab.vue'
import DevHealthTab from './DevHealthTab.vue'
import DevKitTab from './DevKitTab.vue'
import DevClickSimulate from './DevClickSimulate.vue'
import DevPaymeSimulate from './DevPaymeSimulate.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const dev = useDevStore()

const tab = computed(() => devTabFrom(route.query.tab))
const errorText = computed(() => (dev.errorCode ? translateErrorCode(t, dev.errorCode) : ''))

const verifyPill = computed(() => {
  const verify = dev.summary?.verify
  if (!verify) return { tone: 'neutral' as const, icon: 'o_help', label: t('dev.verifyNone') }
  const word = verify.ok ? t('dev.verifyGreen') : t('dev.verifyRed')
  const age = verify.age_secs === null ? '' : ageParts(verify.age_secs)
  const label = age ? `${word} · ${t(age.key, { count: age.count })}` : word
  return verify.ok
    ? { tone: 'done' as const, icon: 'o_check_circle', label }
    : { tone: 'danger' as const, icon: 'o_cancel', label }
})

function select(next: DevTab) {
  if (next === 'components') {
    void router.push('/admin/dev/components')
    return
  }
  void router.replace({ query: { ...route.query, tab: next } })
}

onMounted(() => dev.startPolling())
onUnmounted(() => dev.stopPolling())
</script>

<template>
  <q-page class="dev-page">
    <AdminPageHeader :title="t('dev.title')" :intro="t('dev.refreshes')">
      <template v-if="dev.summary || dev.health" #action>
        <span class="dev-page__badges">
          <span v-if="dev.summary" data-test="verify-pill"><StatusPill :tone="verifyPill.tone" :icon="verifyPill.icon" :label="verifyPill.label" /></span>
          <span v-if="dev.health" class="dev-page__env" data-test="env-badge" :aria-label="t('dev.env', { env: dev.health.app_env })">{{ dev.health.app_env }}</span>
        </span>
      </template>
    </AdminPageHeader>

    <div v-if="dev.state === 'unavailable'" data-test="dev-unavailable">
      <EmptyState :text="t('dev.unavailable')" icon="o_block" />
      <p class="dev-page__note">{{ t('dev.unavailableHint') }}</p>
    </div>
    <div v-else-if="dev.state === 'loading' || dev.state === 'idle'" class="dev-page__status" data-test="dev-loading">
      <q-spinner size="24px" />
      <span>{{ t('dev.loading') }}</span>
    </div>
    <div v-else-if="dev.state === 'error'" class="dev-page__error" role="alert" data-test="dev-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('dev.loadError', { error: errorText }) }}</span>
      <AppButton variant="secondary" :label="t('dev.retry')" @click="dev.refresh()" />
    </div>
    <template v-else>
      <p v-if="dev.errorCode" class="dev-page__notice" role="alert" data-test="dev-poll-error">
        <q-icon name="o_warning" size="20px" />
        <span>{{ t('dev.pollError', { error: errorText }) }}</span>
      </p>
      <div class="dev-tabs" role="tablist" :aria-label="t('dev.tabsLabel')">
        <button
          v-for="name in devTabs"
          :key="name"
          type="button"
          role="tab"
          class="dev-tabs__tab"
          :class="{ 'dev-tabs__tab--active': name === tab }"
          :aria-selected="name === tab"
          :data-test="`tab-${name}`"
          @click="select(name)"
        >
          {{ t(`dev.tabs.${name}`) }}
        </button>
      </div>
      <DevProgressTab v-if="tab === 'progress' && dev.summary" :summary="dev.summary" />
      <DevAgentsTab v-else-if="tab === 'agents' && dev.summary" :summary="dev.summary" />
      <DevHealthTab v-else-if="tab === 'health' && dev.health" :health="dev.health" />
      <DevKitTab v-else-if="tab === 'kit' && dev.summary" :summary="dev.summary" />
      <DevClickSimulate v-if="tab === 'health' && canSimulatePayments(dev.health?.app_env)" />
      <DevPaymeSimulate v-if="tab === 'health' && canSimulatePayments(dev.health?.app_env)" />
    </template>
  </q-page>
</template>

<style scoped>
.dev-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.dev-page__status, .dev-page__error, .dev-page__notice { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.dev-page__status { color: var(--ink-2); }
.dev-page__error { color: var(--danger); flex-wrap: wrap; }
.dev-page__notice {
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--attention-tint);
  color: var(--attention);
  font-size: var(--text-sm);
}
.dev-page__badges { display: inline-flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.dev-page__env {
  display: inline-flex;
  align-items: center;
  min-height: 28px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: var(--surface);
  color: var(--ink-2);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: var(--text-sm);
  font-weight: 700;
}
.dev-page__note { margin: var(--space-2) 0 0; text-align: center; color: var(--ink-2); font-size: var(--text-sm); }
.dev-tabs { display: flex; flex-wrap: wrap; gap: var(--space-1); border-bottom: 1px solid var(--line); }
.dev-tabs__tab {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--ink-2);
  font: inherit;
  font-size: var(--text-sm);
  cursor: pointer;
}
.dev-tabs__tab--active { color: var(--primary); border-bottom-color: var(--primary); font-weight: 600; }
</style>
