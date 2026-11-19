<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { countdownParts, secondsLeft } from '../../core/domain/countdown'

const props = defineProps<{ expiresAt: string; textKey: string }>()
const { t } = useI18n()
const now = ref(Date.now())
const timer = setInterval(() => {
  now.value = Date.now()
}, 1000)
const text = computed(() => t(props.textKey, { ...countdownParts(secondsLeft(props.expiresAt, now.value)) }))
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <span class="countdown" data-test="countdown">{{ text }}</span>
</template>

<style scoped>
.countdown { font-variant-numeric: tabular-nums; font-weight: 700; }
</style>
