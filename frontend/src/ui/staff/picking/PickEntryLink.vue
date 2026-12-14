<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { hasAnyRole, pickRoles } from '../../../core/auth/access'
import { checklistEntry } from '../../../core/domain/packing'
import { useSessionStore } from '../../../core/stores/session'

const props = withDefaults(defineProps<{ orderId: string; status: string; from: 'admin' | 'operations'; compact?: boolean }>(), { compact: false })
const { t } = useI18n()
const session = useSessionStore()
const entry = computed(() => (hasAnyRole(session.roles ?? null, pickRoles) ? checklistEntry(props.status, props.orderId) : null))
const target = computed(() => (entry.value ? (entry.value.kind === 'send' ? { path: entry.value.path, query: { from: props.from } } : entry.value.path) : null))
</script>

<template>
  <router-link v-if="entry && target" :to="target" class="pick-entry" :class="{ 'pick-entry--compact': compact }" :data-test="entry.kind === 'send' ? 'open-send' : 'open-pick-list'">
    <q-icon :name="entry.kind === 'send' ? 'o_local_shipping' : 'o_checklist'" size="20px" />
    <span>{{ t(entry.labelKey) }}</span>
  </router-link>
</template>

<style scoped>
.pick-entry { display: inline-flex; align-items: center; justify-content: center; gap: var(--space-2); min-height: 56px; padding: 0 var(--space-5); border-radius: var(--radius-md); background: var(--primary); color: var(--ink-inverse); font-size: var(--text-lg); font-weight: 700; text-decoration: none; }
.pick-entry--compact { min-height: var(--touch); padding: 0 var(--space-3); font-size: var(--text-md); }
.pick-entry:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
</style>
