<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { browserCameraEnv, cameraErrorKind, createReader, type BarcodeReader, type CameraErrorKind } from '../../core/scanner/camera'
import { listenForWedge } from '../../core/scanner/keyboardWedge'
import AppButton from './AppButton.vue'

type CameraState = 'idle' | 'starting' | 'on' | CameraErrorKind

const props = withDefaults(defineProps<{ readerFactory?: () => BarcodeReader | null; listenWedge?: boolean }>(), {
  readerFactory: () => createReader(browserCameraEnv()),
  listenWedge: true
})
const emit = defineEmits<{ scanned: [code: string] }>()
const { t } = useI18n()

const video = ref<HTMLVideoElement | null>(null)
const camera = ref<CameraState>('idle')
const manual = ref('')
let reader: BarcodeReader | null = null
let stopWedge: (() => void) | null = null

const cameraMessage = computed(() => {
  if (camera.value === 'denied') return t('scanner.denied')
  if (camera.value === 'no_camera') return t('scanner.noCamera')
  if (camera.value === 'unsupported') return t('scanner.unsupported')
  return ''
})

function emitCode(code: string) {
  const trimmed = code.trim()
  if (trimmed) emit('scanned', trimmed)
}

function stopCamera() {
  reader?.stop()
  reader = null
  if (camera.value === 'on' || camera.value === 'starting') camera.value = 'idle'
}

async function startCamera() {
  if (!video.value || camera.value === 'starting' || camera.value === 'on') return
  const next = props.readerFactory()
  if (!next) {
    camera.value = 'unsupported'
    return
  }
  reader = next
  camera.value = 'starting'
  try {
    await next.start(video.value, (code) => {
      stopCamera()
      emitCode(code)
    })
    if (reader === next) camera.value = 'on'
    else next.stop()
  } catch (error) {
    next.stop()
    if (reader !== next) return
    reader = null
    camera.value = cameraErrorKind(error)
  }
}

function submitManual() {
  emitCode(manual.value)
  manual.value = ''
}

onMounted(() => {
  if (props.listenWedge) stopWedge = listenForWedge(window, { onScan: emitCode })
})

onBeforeUnmount(() => {
  stopWedge?.()
  stopCamera()
})
</script>

<template>
  <div class="barcode-scanner" data-test="barcode-scanner">
    <div class="barcode-scanner__view" :class="{ 'barcode-scanner__view--on': camera === 'on' }">
      <video ref="video" class="barcode-scanner__video" muted playsinline :aria-label="t('scanner.viewfinder')" data-test="scanner-video" />
    </div>
    <p v-if="camera === 'starting'" class="barcode-scanner__status" role="status" data-test="scanner-starting">{{ t('scanner.starting') }}</p>
    <p v-if="cameraMessage" class="barcode-scanner__error" role="alert" data-test="scanner-camera-error">
      <q-icon name="o_no_photography" size="20px" />
      <span>{{ cameraMessage }}</span>
    </p>
    <AppButton
      v-if="camera === 'on' || camera === 'starting'"
      variant="secondary"
      icon="o_stop_circle"
      :label="t('scanner.stop')"
      block
      data-test="scanner-stop"
      @click="stopCamera"
    />
    <AppButton v-else variant="secondary" icon="o_photo_camera" :label="t('scanner.start')" block data-test="scanner-start" @click="startCamera" />
    <div class="barcode-scanner__manual">
      <label class="barcode-scanner__field">
        <span>{{ t('scanner.manualLabel') }}</span>
        <input v-model="manual" maxlength="64" autocomplete="off" :placeholder="t('scanner.manualPlaceholder')" data-test="scanner-manual" @keydown.enter.prevent="submitManual">
      </label>
      <AppButton icon="o_search" :label="t('scanner.manualSubmit')" data-test="scanner-manual-submit" @click="submitManual" />
    </div>
    <small v-if="listenWedge" class="barcode-scanner__hint">{{ t('scanner.wedgeHint') }}</small>
  </div>
</template>

<style scoped>
.barcode-scanner { display: flex; flex-direction: column; gap: var(--space-3); }
.barcode-scanner__view { display: none; border-radius: var(--radius-md); overflow: hidden; background: var(--ink); aspect-ratio: 4 / 3; }
.barcode-scanner__view--on { display: block; }
.barcode-scanner__video { width: 100%; height: 100%; object-fit: cover; }
.barcode-scanner__status { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.barcode-scanner__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); font-size: var(--text-sm); }
.barcode-scanner__manual { display: flex; align-items: flex-end; gap: var(--space-2); flex-wrap: wrap; }
.barcode-scanner__field { display: flex; flex-direction: column; gap: var(--space-1); flex: 1 1 160px; font-size: var(--text-sm); }
.barcode-scanner__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.barcode-scanner__hint { color: var(--ink-2); font-size: var(--text-sm); }
</style>
