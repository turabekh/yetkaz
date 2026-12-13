// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { alertsPreferenceKey, observeNewOrders, newOrdersLinkFor, readAlertsEnabled, writeAlertsEnabled, type AlertOrder, type PreferenceStorage } from '../src/core/domain/newOrderAlerts'
import { showBrowserNotification } from '../src/ui/staff/alerts/orderAlertSignals'

const order = (id: string, number: number): AlertOrder => ({ id, number })

function memoryStorage(): PreferenceStorage & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return { data, getItem: (key) => data.get(key) ?? null, setItem: (key, value) => void data.set(key, value) }
}

const brokenStorage: PreferenceStorage = {
  getItem: () => { throw new Error('denied') },
  setItem: () => { throw new Error('denied') }
}

function observer() {
  let seen: string[] | null = null
  return {
    get seeded() { return seen !== null },
    observe(orders: AlertOrder[]) {
      const observed = observeNewOrders(seen, orders)
      seen = observed.seen
      return observed.fresh
    }
  }
}

describe('observeNewOrders', () => {
  it('never alerts for the orders present on the first load', () => {
    const tracker = observer()
    expect(tracker.observe([order('a', 1), order('b', 2)])).toEqual([])
    expect(tracker.observe([order('a', 1), order('b', 2)])).toEqual([])
  })

  it('returns confirmed orders not seen before, once', () => {
    const tracker = observer()
    tracker.observe([order('a', 1)])
    expect(tracker.observe([order('a', 1), order('c', 3)]).map((item) => item.id)).toEqual(['c'])
    expect(tracker.observe([order('a', 1), order('c', 3)])).toEqual([])
  })


  it('does not re-alert an order that disappears and comes back', () => {
    const tracker = observer()
    tracker.observe([])
    expect(tracker.observe([order('n', 7)])).toHaveLength(1)
    expect(tracker.observe([])).toEqual([])
    expect(tracker.observe([order('n', 7)])).toEqual([])
  })

  it('treats an empty first load as the seed', () => {
    const tracker = observer()
    expect(tracker.seeded).toBe(false)
    tracker.observe([])
    expect(tracker.seeded).toBe(true)
    expect(tracker.observe([order('x', 9), order('y', 10)]).map((item) => item.number)).toEqual([9, 10])
  })
})

describe('alerts preference', () => {
  it('is off by default and remembers the choice', () => {
    const storage = memoryStorage()
    expect(readAlertsEnabled(storage)).toBe(false)
    writeAlertsEnabled(storage, true)
    expect(storage.data.get(alertsPreferenceKey)).toBe('on')
    expect(readAlertsEnabled(storage)).toBe(true)
    writeAlertsEnabled(storage, false)
    expect(readAlertsEnabled(storage)).toBe(false)
  })

  it('tolerates storage that throws or is missing', () => {
    expect(readAlertsEnabled(brokenStorage)).toBe(false)
    expect(() => writeAlertsEnabled(brokenStorage, true)).not.toThrow()
    expect(readAlertsEnabled(null)).toBe(false)
    expect(() => writeAlertsEnabled(null, true)).not.toThrow()
  })
})

describe('new orders badge link', () => {
  it('picks the target by role priority', () => {
    const cases: [string[] | null, string | null][] = [
      [['owner'], '/admin/orders'],
      [['admin', 'picker'], '/admin/orders'],
      [['operator', 'picker'], '/staff/operations'],
      [['picker'], '/staff/picking'],
      [['courier'], null],
      [null, null]
    ]
    for (const [roles, expected] of cases) expect(newOrdersLinkFor(roles)).toBe(expected)
  })
})

describe('browser notification fallback', () => {
  const realServiceWorker = Object.getOwnPropertyDescriptor(navigator, 'serviceWorker')

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    if (realServiceWorker) Object.defineProperty(navigator, 'serviceWorker', realServiceWorker)
    else Reflect.deleteProperty(navigator, 'serviceWorker')
  })

  function stubWorker(controller: unknown) {
    const showNotification = vi.fn(async () => undefined)
    Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: { controller, ready: Promise.resolve({ showNotification }) } })
    return showNotification
  }

  class IllegalNotification {
    static permission = 'granted'
    constructor() { throw new TypeError('Illegal constructor') }
  }

  it('uses the service worker registration when the constructor throws', async () => {
    vi.stubGlobal('Notification', IllegalNotification)
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const showNotification = stubWorker(null)
    showBrowserNotification('Yetkaz: new order', 'New order №5', 'yetkaz-new-order-o5')
    await flushPromises()
    expect(showNotification).toHaveBeenCalledWith('Yetkaz: new order', { body: 'New order №5', tag: 'yetkaz-new-order-o5' })
  })

  it('uses the service worker registration when a controller exists', async () => {
    const constructed = vi.fn()
    vi.stubGlobal('Notification', class { static permission = 'granted'; constructor() { constructed() } })
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    const showNotification = stubWorker({})
    showBrowserNotification('Yetkaz: new order', 'New order №6', 'yetkaz-new-order-o6')
    await flushPromises()
    expect(showNotification).toHaveBeenCalledTimes(1)
    expect(constructed).not.toHaveBeenCalled()
  })
})
