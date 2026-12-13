<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { CategoryTile } from '../../../core/api/catalog'
import { localName } from '../../../core/domain/catalog'

defineProps<{ tiles: CategoryTile[] }>()
const { locale } = useI18n()
</script>

<template>
  <ul class="category-tiles">
    <li v-for="tile in tiles" :key="tile.id">
      <router-link :to="`/c/${tile.id}`" class="category-tile" data-test="category-tile">
        <span class="category-tile__name">{{ localName(tile, locale) }}</span>
        <q-icon name="o_chevron_right" size="16px" class="category-tile__chevron" data-test="category-tile-chevron" />
      </router-link>
    </li>
  </ul>
</template>

<style scoped>
.category-tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); margin: 0; padding: 0; list-style: none; }
.category-tile {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-height: 56px;
  box-sizing: border-box;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--ink);
  text-decoration: none;
}
.category-tile:focus-visible { outline: 2px solid var(--primary); }
.category-tile__name { min-width: 0; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; font-size: var(--text-sm); font-weight: 700; line-height: 18px; }
.category-tile__chevron { flex: 0 0 auto; color: var(--ink-2); }
</style>
