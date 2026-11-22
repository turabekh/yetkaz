export type RecorderErrorCode = 'not_allowed' | 'no_microphone' | 'insecure' | 'unsupported' | 'too_short' | 'failed'

export class RecorderError extends Error {
  constructor(readonly code: RecorderErrorCode) {
    super(code)
    this.name = 'RecorderError'
  }
}

export interface Recording {
  blob: Blob
  mime: string
  durationMs: number
}

export interface MediaRecorderLike {
  state: string
  ondataavailable: ((event: { data: Blob }) => void) | null
  onstop: (() => void) | null
  start(timeslice?: number): void
  mimeType?: string
  stop(): void
}

export interface MediaRecorderCtor {
  new (stream: MediaStream, options?: { mimeType?: string }): MediaRecorderLike
  isTypeSupported?(mime: string): boolean
}

export interface RecorderEnv {
  isSecureContext: boolean
  getUserMedia?: ((constraints: MediaStreamConstraints) => Promise<MediaStream>) | undefined
  MediaRecorder?: MediaRecorderCtor | undefined
  now: () => number
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

export const preferredMimes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/ogg']
export const minRecordingMs = 500
export const defaultMaxSeconds = 120

export function chooseMime(isTypeSupported: ((mime: string) => boolean) | undefined): string | null {
  if (!isTypeSupported) return null
  return preferredMimes.find((mime) => isTypeSupported(mime)) ?? null
}

export function baseMime(mime: string): string {
  return mime.split(';')[0]?.trim() || 'audio/webm'
}

export function mediaErrorCode(error: unknown): RecorderErrorCode {
  const name = typeof error === 'object' && error !== null && 'name' in error ? String((error as { name: unknown }).name) : ''
  if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'PermissionDeniedError') return 'not_allowed'
  if (name === 'NotFoundError' || name === 'OverconstrainedError' || name === 'DevicesNotFoundError' || name === 'NotReadableError') return 'no_microphone'
  return 'failed'
}

export function browserRecorderEnv(): RecorderEnv {
  const nav = typeof navigator === 'undefined' ? undefined : navigator
  const media = nav?.mediaDevices
  return {
    isSecureContext: typeof window === 'undefined' ? false : window.isSecureContext,
    getUserMedia: media && typeof media.getUserMedia === 'function' ? (c) => media.getUserMedia(c) : undefined,
    MediaRecorder: typeof MediaRecorder === 'undefined' ? undefined : (MediaRecorder as unknown as MediaRecorderCtor),
    now: () => Date.now(),
    setTimer: (fn, ms) => setTimeout(fn, ms),
    clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
  }
}

export interface RecorderOptions {
  maxSeconds?: number
  minMs?: number
  onLimit?: (result: Promise<Recording>) => void
}

export function supportProblem(env: RecorderEnv): RecorderErrorCode | null {
  if (!env.isSecureContext) return 'insecure'
  if (!env.MediaRecorder) return 'unsupported'
  if (!env.getUserMedia) return 'unsupported'
  return null
}

export function createRecorder(env: RecorderEnv, options: RecorderOptions = {}) {
  const maxMs = (options.maxSeconds ?? defaultMaxSeconds) * 1000
  const minMs = options.minMs ?? minRecordingMs
  let stream: MediaStream | null = null
  let recorder: MediaRecorderLike | null = null
  let chunks: Blob[] = []
  let mime = ''
  let startedAt = 0
  let limitTimer: unknown = null
  let stopped = true
  let finishing: Promise<Recording> | null = null

  function release() {
    if (limitTimer !== null) env.clearTimer(limitTimer)
    limitTimer = null
    stream?.getTracks().forEach((track) => track.stop())
    stream = null
  }

  async function start(): Promise<void> {
    const problem = supportProblem(env)
    if (problem) throw new RecorderError(problem)
    stopped = false
    finishing = null
    chunks = []
    let acquired: MediaStream
    try {
      acquired = await env.getUserMedia!({ audio: true })
    } catch (error) {
      stopped = true
      throw new RecorderError(mediaErrorCode(error))
    }
    if (stopped) {
      acquired.getTracks().forEach((track) => track.stop())
      return
    }
    stream = acquired
    const Ctor = env.MediaRecorder!
    const chosen = chooseMime(Ctor.isTypeSupported?.bind(Ctor))
    try {
      recorder = chosen ? new Ctor(acquired, { mimeType: chosen }) : new Ctor(acquired)
    } catch {
      release()
      stopped = true
      throw new RecorderError('unsupported')
    }
    mime = baseMime(recorder.mimeType || chosen || 'audio/webm')
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data)
    }
    recorder.start()
    startedAt = env.now()
    limitTimer = env.setTimer(() => {
      limitTimer = null
      options.onLimit?.(stop())
    }, maxMs)
  }

  function stop(): Promise<Recording> {
    if (finishing) return finishing
    const active = recorder
    stopped = true
    if (!active) {
      release()
      return Promise.reject(new RecorderError('too_short'))
    }
    const durationMs = Math.min(env.now() - startedAt, maxMs)
    recorder = null
    finishing = new Promise<Recording>((resolve, reject) => {
      active.onstop = () => {
        release()
        if (durationMs < minMs) return reject(new RecorderError('too_short'))
        const blob = new Blob(chunks, { type: mime })
        if (blob.size === 0) return reject(new RecorderError('failed'))
        resolve({ blob, mime, durationMs })
      }
      if (active.state === 'inactive') active.onstop()
      else active.stop()
    })
    return finishing
  }

  function cancel() {
    stopped = true
    const active = recorder
    recorder = null
    if (active) {
      active.onstop = null
      active.ondataavailable = null
      if (active.state !== 'inactive') active.stop()
    }
    release()
  }

  return { start, stop, cancel, isRecording: () => recorder !== null, startedAt: () => startedAt }
}

export type Recorder = ReturnType<typeof createRecorder>
