export type Countdown = {
  minutes: string
  seconds: string
}

export function secondsLeft(expiresAt: string, now: number): number {
  const end = Date.parse(expiresAt)
  if (Number.isNaN(end)) return 0
  return Math.max(0, Math.ceil((end - now) / 1000))
}

export function countdownParts(totalSeconds: number): Countdown {
  const safe = Math.max(0, Math.floor(totalSeconds))
  return { minutes: String(Math.floor(safe / 60)), seconds: String(safe % 60).padStart(2, '0') }
}
