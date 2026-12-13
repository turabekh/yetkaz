type AudioContextCtor = new () => AudioContext

let audio: AudioContext | null = null

function audioContextCtor(): AudioContextCtor | null {
  const scope = globalThis as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor }
  return scope.AudioContext ?? scope.webkitAudioContext ?? null
}

export function unlockAudio(): Promise<void> {
  try {
    if (audio === null) {
      const Ctor = audioContextCtor()
      if (Ctor === null) return Promise.resolve()
      audio = new Ctor()
    }
    if (audio.state !== 'suspended') return Promise.resolve()
    return audio.resume().catch(() => undefined)
  } catch {
    audio = null
    return Promise.resolve()
  }
}

function scheduleBeep(): void {
  if (audio === null) return
  try {
    const start = audio.currentTime
    const tones = [880, 1320]
    tones.forEach((frequency, index) => {
      if (audio === null) return
      const at = start + index * 0.18
      const oscillator = audio.createOscillator()
      const gain = audio.createGain()
      oscillator.type = 'sine'
      oscillator.frequency.value = frequency
      gain.gain.setValueAtTime(0.0001, at)
      gain.gain.exponentialRampToValueAtTime(0.3, at + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.16)
      oscillator.connect(gain)
      gain.connect(audio.destination)
      oscillator.start(at)
      oscillator.stop(at + 0.17)
    })
  } catch {
    return
  }
}

export function playBeep(): void {
  if (audio === null) return
  if (audio.state !== 'suspended') {
    scheduleBeep()
    return
  }
  try {
    audio.resume().then(scheduleBeep, () => undefined)
  } catch {
    return
  }
}

function notificationApi(): typeof Notification | null {
  return typeof globalThis.Notification === 'function' ? globalThis.Notification : null
}

export function requestNotificationPermission(): Promise<void> {
  const api = notificationApi()
  if (api === null || api.permission !== 'default') return Promise.resolve()
  try {
    return Promise.resolve(api.requestPermission()).then(() => undefined, () => undefined)
  } catch {
    return Promise.resolve()
  }
}

function serviceWorkerOf(): ServiceWorkerContainer | null {
  return typeof navigator !== 'undefined' && navigator.serviceWorker ? navigator.serviceWorker : null
}

function showThroughServiceWorker(worker: ServiceWorkerContainer, title: string, options: NotificationOptions): void {
  void worker.ready.then((registration) => registration.showNotification(title, options)).catch(() => undefined)
}

export function showBrowserNotification(title: string, body: string, tag: string): void {
  const api = notificationApi()
  if (api === null || api.permission !== 'granted') return
  if (typeof document === 'undefined' || document.visibilityState !== 'hidden') return
  const options: NotificationOptions = { body, tag }
  const worker = serviceWorkerOf()
  if (worker?.controller) {
    showThroughServiceWorker(worker, title, options)
    return
  }
  try {
    const notification = new api(title, options)
    notification.onclick = () => {
      window.focus()
      notification.close()
    }
  } catch {
    if (worker) showThroughServiceWorker(worker, title, options)
  }
}
