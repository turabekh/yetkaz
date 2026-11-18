<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatMoney } from '../../core/domain/money'

const props = withDefaults(defineProps<{ amount: number | bigint; size?: 'sm' | 'md' | 'lg' | 'xl' | '3xl' }>(), { size: 'md' })
const { t } = useI18n()
const text = computed(() => formatMoney(props.amount, t('money.unit')))
</script>

<template>
  <span class="money-text" :class="`money-text--${size}`">{{ text }}</span>
</template>

<style scoped>
.money-text { font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }
.money-text--sm { font-size: var(--text-sm); }
.money-text--md { font-size: var(--text-md); }
.money-text--lg { font-size: var(--text-lg); }
.money-text--xl { font-size: var(--text-xl); font-weight: 700; }
.money-text--3xl { font-size: var(--text-3xl); font-weight: 800; line-height: 38px; }
</style>
