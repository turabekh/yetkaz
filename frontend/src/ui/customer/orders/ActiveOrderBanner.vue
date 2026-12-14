<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { isCustomer } from '../../../core/auth/access'
import { activeOrdersPollMs, useActiveOrdersStore } from '../../../core/stores/activeOrders'
import { useSessionStore } from '../../../core/stores/session'

const { t } = useI18n()
const route = useRoute()
const session = useSessionStore()
const active = useActiveOrdersStore()
const signedIn = computed(() => isCustomer(session.roles))
const hiddenRoutes = new Set(['customer-checkout', 'customer-sign-in', 'customer-register'])
const order = computed(() => active.current)
const show = computed(() => {
  if (!signedIn.value || !order.value || hiddenRoutes.has(String(route.name))) return false
  return !(route.name === 'customer-order' && route.params.id === order.value.id)
})
const label = computed(() => (order.value ? t('orders.tracking.active', { number: order.value.number, status: t(`orders.status.${order.value.status}`) }) : ''))
let timer: ReturnType<typeof setInterval> | undefined

function refresh() {
  if (signedIn.value && document.visibilityState === 'visible') void active.refresh()
}

watch(signedIn, (value) => (value ? refresh() : active.clear()), { immediate: true })
watch(() => route.fullPath, refresh)

onMounted(() => {
  timer = setInterval(refresh, activeOrdersPollMs)
  document.addEventListener('visibilitychange', refresh)
})

onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refresh)
})
</script>

<template>
  <router-link v-if="show && order" :to="{ name: 'customer-order', params: { id: order.id } }" class="active-order" :aria-label="`${label}. ${t('orders.tracking.activeOpen')}`" data-test="active-order">
    <span class="active-order__pulse" aria-hidden="true" />
    <span class="active-order__text" data-test="active-order-text">{{ label }}</span>
    <span v-if="active.others > 0" class="active-order__more" data-test="active-order-more">{{ t('orders.tracking.activeMore', { n: active.others }) }}</span>
    <q-icon name="o_chevron_right" size="20px" />
  </router-link>
</template>

<style scoped>
.active-order { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); margin: var(--space-2) var(--space-4) 0; padding: 0 var(--space-3); border: 1px solid var(--primary); border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); font-weight: 600; font-size: var(--text-sm); text-decoration: none; }
.active-order:focus-visible { outline: 2px solid var(--primary); }
.active-order__pulse { flex: 0 0 auto; width: var(--space-3); height: var(--space-3); border-radius: 50%; background: var(--primary); animation: active-order-pulse 1.6s ease-out infinite; }
.active-order__text { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.active-order__more { color: var(--ink-2); }
@keyframes active-order-pulse { 0% { box-shadow: 0 0 0 0 var(--primary); opacity: 1; } 70% { box-shadow: 0 0 0 var(--space-2) transparent; opacity: 0.7; } 100% { box-shadow: 0 0 0 0 transparent; opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .active-order__pulse { animation: none; } }
</style>
