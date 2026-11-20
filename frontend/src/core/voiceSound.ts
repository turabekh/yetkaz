export interface SoundPlayer {
  unlock: () => void
  play: () => void
}

type AudioContextCtor = new () => AudioContext

function audioContextCtor(): AudioContextCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor }
  return w.AudioContext ?? w.webkitAudioContext ?? null
}

export function webAudioBeep(ctor: AudioContextCtor | null = audioContextCtor()): SoundPlayer {
  let context: AudioContext | null = null
  return {
    unlock() {
      if (ctor === null) return
      try {
        context ??= new ctor()
        if (context.state === 'suspended') void context.resume()
      } catch {
        context = null
      }
    },
    play() {
      if (context === null) return
      try {
        const oscillator = context.createOscillator()
        const gain = context.createGain()
        oscillator.type = 'sine'
        oscillator.frequency.value = 880
        gain.gain.setValueAtTime(0.0001, context.currentTime)
        gain.gain.exponentialRampToValueAtTime(0.3, context.currentTime + 0.02)
        gain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.35)
        oscillator.connect(gain)
        gain.connect(context.destination)
        oscillator.start()
        oscillator.stop(context.currentTime + 0.4)
      } catch {
        return
      }
    }
  }
}
