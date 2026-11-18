export interface WedgeKeyEvent {
  key: string
  target: EventTarget | null
  ctrlKey?: boolean
  altKey?: boolean
  metaKey?: boolean
  preventDefault?: () => void
}

export interface WedgeOptions {
  onScan: (code: string) => void
  now?: () => number
  maxGapMs?: number
  minLength?: number
}

export interface KeyboardWedge {
  handle: (event: WedgeKeyEvent) => boolean
  reset: () => void
}

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || typeof target !== 'object') return false
  const element = target as { tagName?: string; isContentEditable?: boolean }
  const tag = element.tagName?.toUpperCase()
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || element.isContentEditable === true
}

export function createKeyboardWedge(options: WedgeOptions): KeyboardWedge {
  const now = options.now ?? (() => Date.now())
  const maxGap = options.maxGapMs ?? 50
  const minLength = options.minLength ?? 4
  let buffer = ''
  let last = 0

  function reset() {
    buffer = ''
    last = 0
  }

  function handle(event: WedgeKeyEvent): boolean {
    if (isEditableTarget(event.target) || event.ctrlKey || event.altKey || event.metaKey) {
      reset()
      return false
    }
    const at = now()
    const fast = buffer !== '' && at - last <= maxGap
    if (event.key === 'Enter') {
      const code = buffer
      const accepted = fast && code.length >= minLength
      reset()
      if (!accepted) return false
      event.preventDefault?.()
      options.onScan(code)
      return true
    }
    if (event.key.length !== 1) return false
    buffer = fast ? buffer + event.key : event.key
    last = at
    return false
  }

  return { handle, reset }
}

export function listenForWedge(target: Pick<EventTarget, 'addEventListener' | 'removeEventListener'>, options: WedgeOptions): () => void {
  const wedge = createKeyboardWedge(options)
  const listener = (event: Event) => {
    wedge.handle(event as KeyboardEvent)
  }
  target.addEventListener('keydown', listener)
  return () => target.removeEventListener('keydown', listener)
}
