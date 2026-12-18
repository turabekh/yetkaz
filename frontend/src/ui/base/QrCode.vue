<script setup lang="ts">
import { ref, watch } from 'vue'
import { qrDrawing, qrMatrix, type QrDrawing } from '../../core/share/qr'

const props = defineProps<{ value: string; label: string }>()
const drawing = ref<QrDrawing | null>(null)
const failed = ref(false)
let seq = 0

watch(
  () => props.value,
  async (value) => {
    const current = ++seq
    failed.value = false
    try {
      const matrix = await qrMatrix(value)
      if (current === seq) drawing.value = qrDrawing(matrix)
    } catch {
      if (current !== seq) return
      drawing.value = null
      failed.value = true
    }
  },
  { immediate: true }
)
</script>

<template>
  <span class="qr-code" :data-state="failed ? 'failed' : drawing ? 'ready' : 'loading'" data-test="qr-code">
    <svg v-if="drawing" class="qr-code__svg" :viewBox="`0 0 ${drawing.size} ${drawing.size}`" role="img" :aria-label="label" shape-rendering="crispEdges">
      <rect :width="drawing.size" :height="drawing.size" fill="#ffffff" />
      <path :d="drawing.path" fill="#000000" />
    </svg>
  </span>
</template>

<style scoped>
.qr-code { display: block; width: 100%; aspect-ratio: 1; background: #ffffff; border-radius: var(--radius-md); overflow: hidden; }
.qr-code__svg { display: block; width: 100%; height: 100%; }
</style>
