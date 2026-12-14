export function startVisiblePolling(run: () => void, everyMs: number): () => void {
  const doc = globalThis.document
  const visible = () => doc?.visibilityState !== 'hidden'
  const tick = () => {
    if (visible()) run()
  }
  const timer = setInterval(tick, everyMs)
  doc?.addEventListener('visibilitychange', tick)
  return () => {
    clearInterval(timer)
    doc?.removeEventListener('visibilitychange', tick)
  }
}
