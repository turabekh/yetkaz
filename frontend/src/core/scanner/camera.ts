export type CameraErrorKind = 'denied' | 'no_camera' | 'unsupported'
export type ReaderKind = 'native' | 'zxing' | 'none'

export class CameraError extends Error {
  constructor(readonly kind: CameraErrorKind) {
    super(kind)
  }
}

export interface BarcodeReader {
  readonly kind: ReaderKind
  start: (video: HTMLVideoElement, onCode: (code: string) => void) => Promise<void>
  stop: () => void
}

interface DetectedBarcode {
  rawValue: string
}

export interface NativeDetector {
  detect: (source: HTMLVideoElement) => Promise<DetectedBarcode[]>
}

export type NativeDetectorClass = new (options?: { formats?: string[] }) => NativeDetector

interface ZxingControls {
  stop: () => void
}

export interface ZxingReader {
  decodeFromConstraints: (
    constraints: MediaStreamConstraints,
    video: HTMLVideoElement,
    callback: (result: { getText: () => string } | undefined) => void
  ) => Promise<ZxingControls>
}

export interface CameraEnv {
  detector: NativeDetectorClass | undefined
  mediaDevices: Pick<MediaDevices, 'getUserMedia'> | undefined
  loadZxing: () => Promise<ZxingReader>
  nextFrame: (callback: () => void) => void
}

const constraints: MediaStreamConstraints = { video: { facingMode: 'environment' }, audio: false }

export function cameraErrorKind(error: unknown): CameraErrorKind {
  if (error instanceof CameraError) return error.kind
  const name = typeof error === 'object' && error !== null && 'name' in error ? String((error as { name: unknown }).name) : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'denied'
  if (name === 'NotFoundError' || name === 'OverconstrainedError' || name === 'NotReadableError') return 'no_camera'
  return 'unsupported'
}

export function readerKind(env: Pick<CameraEnv, 'detector' | 'mediaDevices'>): ReaderKind {
  if (!env.mediaDevices?.getUserMedia) return 'none'
  return env.detector ? 'native' : 'zxing'
}

function stopTracks(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop())
}

export function nativeReader(env: CameraEnv): BarcodeReader {
  let stream: MediaStream | null = null
  let running = false
  let stopped = false
  return {
    kind: 'native',
    async start(video, onCode) {
      if (!env.detector || !env.mediaDevices) throw new CameraError('unsupported')
      stopped = false
      const detector = new env.detector()
      let opened: MediaStream
      try {
        opened = await env.mediaDevices.getUserMedia(constraints)
      } catch (error) {
        throw new CameraError(cameraErrorKind(error))
      }
      if (stopped) {
        stopTracks(opened)
        return
      }
      stream = opened
      video.srcObject = opened
      await video.play()
      if (stopped) {
        stopTracks(opened)
        return
      }
      running = true
      const tick = () => {
        if (!running) return
        detector
          .detect(video)
          .then((found) => {
            const code = found[0]?.rawValue
            if (running && code) onCode(code)
          })
          .catch(() => undefined)
          .finally(() => env.nextFrame(tick))
      }
      env.nextFrame(tick)
    },
    stop() {
      stopped = true
      running = false
      stopTracks(stream)
      stream = null
    }
  }
}

export function zxingReader(env: CameraEnv): BarcodeReader {
  let controls: ZxingControls | null = null
  let stopped = false
  return {
    kind: 'zxing',
    async start(video, onCode) {
      stopped = false
      const reader = await env.loadZxing().catch(() => {
        throw new CameraError('unsupported')
      })
      if (stopped) return
      let opened: ZxingControls
      try {
        opened = await reader.decodeFromConstraints(constraints, video, (result) => {
          const code = result?.getText()
          if (code && !stopped) onCode(code)
        })
      } catch (error) {
        throw new CameraError(cameraErrorKind(error))
      }
      if (stopped) {
        opened.stop()
        return
      }
      controls = opened
    },
    stop() {
      stopped = true
      controls?.stop()
      controls = null
    }
  }
}

export function createReader(env: CameraEnv): BarcodeReader | null {
  const kind = readerKind(env)
  if (kind === 'native') return nativeReader(env)
  if (kind === 'zxing') return zxingReader(env)
  return null
}

export function browserCameraEnv(): CameraEnv {
  const scope = globalThis as { BarcodeDetector?: NativeDetectorClass; navigator?: Navigator; requestAnimationFrame?: (cb: () => void) => number }
  return {
    detector: scope.BarcodeDetector,
    mediaDevices: scope.navigator?.mediaDevices,
    loadZxing: async () => {
      const { BrowserMultiFormatReader } = await import('@zxing/browser')
      return new BrowserMultiFormatReader() as unknown as ZxingReader
    },
    nextFrame: (callback) => {
      if (scope.requestAnimationFrame) scope.requestAnimationFrame(callback)
      else setTimeout(callback, 100)
    }
  }
}
