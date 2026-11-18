<script setup lang="ts">
import { computed, ref, watch } from 'vue'

export type PhotoSize = 'thumb' | 'full'

interface PhotoUrls {
  thumb_url: string
  full_url: string
}

const props = withDefaults(defineProps<{ photo: PhotoUrls | null; alt: string; size?: PhotoSize }>(), { size: 'thumb' })

const failed = ref(false)
const src = computed(() => (props.photo ? (props.size === 'full' ? props.photo.full_url : props.photo.thumb_url) : null))

watch(src, () => {
  failed.value = false
})
</script>

<template>
  <div class="product-photo" :class="`product-photo--${size}`" data-test="product-photo">
    <img v-if="src && !failed" :src="src" :alt="alt" loading="lazy" decoding="async" class="product-photo__img" data-test="product-photo-img" @error="failed = true">
    <div v-else class="product-photo__placeholder" role="img" :aria-label="alt" data-test="product-photo-placeholder">
      <q-icon name="o_image" :size="size === 'full' ? '48px' : '24px'" />
    </div>
  </div>
</template>

<style scoped>
.product-photo { position: relative; aspect-ratio: 1 / 1; width: 100%; overflow: hidden; border-radius: var(--radius-md); background: var(--surface-2); }
.product-photo--thumb { border-radius: var(--radius-sm); }
.product-photo__img { display: block; width: 100%; height: 100%; object-fit: cover; }
.product-photo__placeholder { display: flex; align-items: center; justify-content: center; width: 100%; height: 100%; color: var(--ink-2); border: 1px solid var(--line); border-radius: inherit; box-sizing: border-box; }
</style>
