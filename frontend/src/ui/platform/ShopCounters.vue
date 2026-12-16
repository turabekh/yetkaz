<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { PlatformShopCounts } from '../../core/api/platform'

defineProps<{ counts: PlatformShopCounts }>()
const { t } = useI18n()
</script>

<template>
  <dl class="platform-counters" data-test="shop-counters">
    <div class="platform-counter">
      <dt>{{ t('platform.shops.products') }}</dt>
      <dd data-test="count-products">{{ counts.products }}</dd>
    </div>
    <div class="platform-counter">
      <dt>{{ t('platform.shops.customers') }}</dt>
      <dd data-test="count-customers">{{ counts.customers }}</dd>
    </div>
    <div class="platform-counter">
      <dt>{{ t('platform.shops.orders30d') }}</dt>
      <dd data-test="count-orders">{{ counts.orders_30d }}</dd>
    </div>
  </dl>
</template>

<style scoped src="./platform.css"></style>
