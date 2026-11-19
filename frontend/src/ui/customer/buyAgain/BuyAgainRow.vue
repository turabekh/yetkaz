<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import ProductPrice from '../../base/ProductPrice.vue'
import CartControl from '../cart/CartControl.vue'
import { ordersListPath } from '../../../core/auth/access'
import { availabilityView, localName } from '../../../core/domain/catalog'
import { oneTapQty } from '../../../core/domain/buyAgain'
import { useBuyAgainStore } from '../../../core/stores/buyAgain'

const { t, locale } = useI18n()
const buyAgain = useBuyAgainStore()
const outView = availabilityView('out')

onMounted(() => void buyAgain.refresh())
</script>

<template>
  <section v-if="buyAgain.state !== 'error' && buyAgain.items.length > 0" class="buy-again" data-test="buy-again">
    <div class="buy-again__head">
      <h2 class="buy-again__title">{{ t('catalog.buyAgain') }}</h2>
      <router-link :to="ordersListPath" class="buy-again__all" data-test="buy-again-all">{{ t('buyAgain.all') }}</router-link>
    </div>
    <ul class="buy-again__list">
      <li v-for="item in buyAgain.items" :key="item.id" class="buy-again__card" data-test="buy-again-card">
        <router-link :to="{ name: 'customer-product', params: { id: item.id } }" class="buy-again__link">
          <img v-if="item.photo" :src="item.photo.thumb_url" alt="" class="buy-again__photo" loading="lazy">
          <span v-else class="buy-again__photo buy-again__photo--empty"><q-icon name="o_image" size="20px" /></span>
          <span class="buy-again__name" data-test="buy-again-name">{{ localName(item, locale) }}</span>
        </router-link>
        <p v-if="item.availability === 'out'" class="buy-again__out" data-test="buy-again-out">
          <q-icon :name="outView.icon" size="16px" />
          <span>{{ t(outView.labelKey) }}</span>
        </p>
        <div class="buy-again__foot">
          <ProductPrice :price="item.price" :unit="item.unit" size="sm" />
          <CartControl :product="item" compact :add-qty="oneTapQty(item.last_qty, item.step)" />
        </div>
      </li>
    </ul>
  </section>
</template>
<style scoped>
.buy-again { display: flex; flex-direction: column; gap: var(--space-3); }
.buy-again__head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-3); }
.buy-again__title { margin: 0; font-size: var(--text-lg); font-weight: 700; line-height: 24px; }
.buy-again__all { display: inline-flex; align-items: center; min-height: var(--touch); font-size: var(--text-sm); font-weight: 600; color: var(--primary); text-decoration: none; }
.buy-again__all:focus-visible { outline: 2px solid var(--primary); }
.buy-again__list { display: grid; grid-auto-flow: column; grid-auto-columns: calc((100% - 2 * var(--space-3)) / 3); gap: var(--space-3); margin: 0; padding: 0; list-style: none; overflow-x: auto; scroll-snap-type: x proximity; }
.buy-again__card { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-2); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); scroll-snap-align: start; min-width: 0; }
.buy-again__link { display: flex; flex-direction: column; gap: var(--space-2); color: var(--ink); text-decoration: none; }
.buy-again__photo { width: 100%; height: 64px; border-radius: var(--radius-md); background: var(--surface-2); object-fit: cover; }
.buy-again__photo--empty { display: flex; align-items: center; justify-content: center; color: var(--ink-2); }
.buy-again__name { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: var(--text-sm); font-weight: 600; line-height: 17px; }
.buy-again__foot { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; justify-content: space-between; gap: var(--space-1); margin-top: auto; }
.buy-again__out { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); font-weight: 600; color: var(--danger); }
</style>
