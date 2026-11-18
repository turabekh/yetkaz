import { afterEach, describe, expect, it, vi } from 'vitest'
import { createKeyboardWedge } from '../src/core/scanner/keyboardWedge'
import { CameraError, cameraErrorKind, createReader, nativeReader, readerKind, zxingReader, type CameraEnv, type NativeDetectorClass, type ZxingReader } from '../src/core/scanner/camera'
import { barcodePath } from '../src/core/api/barcodes'
import { addBarcode, cleanBarcode, prefilledProductForm, productErrorField, removeBarcode } from '../src/core/domain/productForm'

afterEach(() => {
  vi.useRealTimers()
})

function typeKeys(wedge: ReturnType<typeof createKeyboardWedge>, keys: string[], gapMs: number, target: EventTarget | null = null) {
  for (const key of keys) {
    wedge.handle({ key, target, preventDefault: () => undefined })
    vi.advanceTimersByTime(gapMs)
  }
}

describe('keyboard wedge', () => {
  it('emits a code typed fast and ending in Enter', () => {
    vi.useFakeTimers()
    const onScan = vi.fn()
    const wedge = createKeyboardWedge({ onScan })
    typeKeys(wedge, [...'4780000000017', 'Enter'], 10)
    expect(onScan).toHaveBeenCalledWith('4780000000017')
  })

  it('ignores slow human typing', () => {
    vi.useFakeTimers()
    const onScan = vi.fn()
    const wedge = createKeyboardWedge({ onScan })
    typeKeys(wedge, [...'4780', 'Enter'], 200)
    expect(onScan).not.toHaveBeenCalled()
  })

  it('ignores codes shorter than four characters', () => {
    vi.useFakeTimers()
    const onScan = vi.fn()
    const wedge = createKeyboardWedge({ onScan })
    typeKeys(wedge, [...'123', 'Enter'], 5)
    expect(onScan).not.toHaveBeenCalled()
  })

  it('does not hijack typing inside inputs', () => {
    vi.useFakeTimers()
    const onScan = vi.fn()
    const prevent = vi.fn()
    const wedge = createKeyboardWedge({ onScan })
    const input = { tagName: 'INPUT' } as unknown as EventTarget
    for (const key of [...'4780000000017', 'Enter']) {
      expect(wedge.handle({ key, target: input, preventDefault: prevent })).toBe(false)
      vi.advanceTimersByTime(5)
    }
    expect(onScan).not.toHaveBeenCalled()
    expect(prevent).not.toHaveBeenCalled()
  })

  it('starts over after a long pause', () => {
    vi.useFakeTimers()
    const onScan = vi.fn()
    const wedge = createKeyboardWedge({ onScan })
    typeKeys(wedge, [...'99'], 10)
    vi.advanceTimersByTime(500)
    typeKeys(wedge, [...'12345', 'Enter'], 10)
    expect(onScan).toHaveBeenCalledWith('12345')
  })
})

function env(overrides: Partial<CameraEnv> = {}): CameraEnv {
  return {
    detector: undefined,
    mediaDevices: { getUserMedia: vi.fn() },
    loadZxing: vi.fn(),
    nextFrame: () => undefined,
    ...overrides
  }
}

describe('camera reader selection', () => {
  it('uses the native detector when present', () => {
    const detector = class {} as unknown as NativeDetectorClass
    expect(readerKind(env({ detector }))).toBe('native')
    expect(createReader(env({ detector }))?.kind).toBe('native')
  })

  it('falls back to zxing without a native detector', () => {
    const e = env()
    expect(createReader(e)?.kind).toBe('zxing')
    expect(e.loadZxing).not.toHaveBeenCalled()
  })

  it('has no reader without camera access', () => {
    expect(createReader(env({ mediaDevices: undefined }))).toBeNull()
  })

  it('maps browser errors to camera error kinds', () => {
    expect(cameraErrorKind({ name: 'NotAllowedError' })).toBe('denied')
    expect(cameraErrorKind({ name: 'NotFoundError' })).toBe('no_camera')
    expect(cameraErrorKind(new CameraError('unsupported'))).toBe('unsupported')
  })

  it('reports denied when the native camera is refused', async () => {
    const detector = class { detect = vi.fn() } as unknown as NativeDetectorClass
    const getUserMedia = vi.fn().mockRejectedValue({ name: 'NotAllowedError' })
    const reader = createReader(env({ detector, mediaDevices: { getUserMedia } }))
    await expect(reader?.start({} as HTMLVideoElement, () => undefined)).rejects.toMatchObject({ kind: 'denied' })
  })
})

describe('barcode helpers', () => {
  it('url-encodes codes in paths', () => {
    expect(barcodePath('a/b?c#d%')).toBe('a%2Fb%3Fc%23d%25')
  })

  it('cleans, adds without duplicates and removes', () => {
    expect(cleanBarcode(' 0042 ')).toBe('0042')
    expect(cleanBarcode('a b')).toBeNull()
    expect(addBarcode(['0042'], ' 0042 ')).toEqual(['0042'])
    expect(addBarcode(['0042'], '4780')).toEqual(['0042', '4780'])
    expect(removeBarcode(['0042', '4780'], '0042')).toEqual(['4780'])
    expect(productErrorField('product.barcode_taken')).toBe('barcodes')
  })

  it('prefills a new form from the barcode query', () => {
    expect(prefilledProductForm('0042').barcodes).toEqual(['0042'])
    expect(prefilledProductForm(undefined).barcodes).toEqual([])
  })
})

function deferred<T>() {
  let resolve: (value: T) => void = () => undefined
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

function fakeStream() {
  const track = { stop: vi.fn() }
  return { track, stream: { getTracks: () => [track] } as unknown as MediaStream }
}

function fakeVideo() {
  return { srcObject: null, play: vi.fn().mockResolvedValue(undefined) } as unknown as HTMLVideoElement
}

function detectorReturning(codes: string[]): NativeDetectorClass {
  return class {
    detect = vi.fn(async () => codes.map((rawValue) => ({ rawValue })))
  } as unknown as NativeDetectorClass
}

describe('native reader', () => {
  it('passes a detected code to onCode and stops the tracks on stop', async () => {
    const { track, stream } = fakeStream()
    const frames: (() => void)[] = []
    const reader = nativeReader(env({ detector: detectorReturning(['4780']), mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) }, nextFrame: (cb) => frames.push(cb) }))
    const onCode = vi.fn()
    await reader.start(fakeVideo(), onCode)
    frames.shift()?.()
    await new Promise((done) => setTimeout(done, 0))
    expect(onCode).toHaveBeenCalledWith('4780')
    reader.stop()
    expect(track.stop).toHaveBeenCalled()
  })

  it('stops the stream obtained after stop was called during a pending start', async () => {
    const { track, stream } = fakeStream()
    const pending = deferred<MediaStream>()
    const frames: (() => void)[] = []
    const reader = nativeReader(env({ detector: detectorReturning(['4780']), mediaDevices: { getUserMedia: vi.fn(() => pending.promise) }, nextFrame: (cb) => frames.push(cb) }))
    const onCode = vi.fn()
    const started = reader.start(fakeVideo(), onCode)
    reader.stop()
    pending.resolve(stream)
    await started
    expect(track.stop).toHaveBeenCalled()
    expect(frames).toHaveLength(0)
    expect(onCode).not.toHaveBeenCalled()
  })
})

describe('zxing reader', () => {
  function zxingEnv(decode: ZxingReader['decodeFromConstraints']) {
    return env({ loadZxing: vi.fn(async () => ({ decodeFromConstraints: decode })) })
  }

  it('loads zxing, passes decoded text to onCode and stops its controls', async () => {
    const controls = { stop: vi.fn() }
    const decode = vi.fn(async (_c: MediaStreamConstraints, _v: HTMLVideoElement, callback: (r: { getText: () => string } | undefined) => void) => {
      callback({ getText: () => '0042' })
      return controls
    })
    const e = zxingEnv(decode)
    const reader = zxingReader(e)
    const onCode = vi.fn()
    await reader.start(fakeVideo(), onCode)
    expect(e.loadZxing).toHaveBeenCalled()
    expect(decode).toHaveBeenCalled()
    expect(onCode).toHaveBeenCalledWith('0042')
    reader.stop()
    expect(controls.stop).toHaveBeenCalled()
  })

  it('stops controls obtained after stop was called during a pending start', async () => {
    const controls = { stop: vi.fn() }
    const pending = deferred<{ stop: () => void }>()
    const seen: { callback?: (r: { getText: () => string } | undefined) => void } = {}
    const reader = zxingReader(zxingEnv((_c, _v, cb) => {
      seen.callback = cb
      return pending.promise
    }))
    const onCode = vi.fn()
    const started = reader.start(fakeVideo(), onCode)
    await Promise.resolve()
    await Promise.resolve()
    reader.stop()
    pending.resolve(controls)
    await started
    seen.callback?.({ getText: () => '0042' })
    expect(controls.stop).toHaveBeenCalled()
    expect(onCode).not.toHaveBeenCalled()
  })

  it('does not decode when stopped while zxing is loading', async () => {
    const loading = deferred<ZxingReader>()
    const decode = vi.fn()
    const reader = zxingReader(env({ loadZxing: () => loading.promise }))
    const started = reader.start(fakeVideo(), vi.fn())
    reader.stop()
    loading.resolve({ decodeFromConstraints: decode })
    await started
    expect(decode).not.toHaveBeenCalled()
  })
})
