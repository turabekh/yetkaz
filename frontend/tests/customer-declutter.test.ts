// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import { messages } from '../src/core/i18n'
import { friendlyDate } from '../src/core/domain/friendlyDate'
import { useLocaleStore } from '../src/core/stores/locale'
import LocaleToggle from '../src/ui/base/LocaleToggle.vue'
import AccountLinks from '../src/ui/customer/account/AccountLinks.vue'
import { useFriendlyDate } from '../src/ui/base/friendlyDate'

function i18n(locale = 'uz') {
  return createI18n({ legacy: false, locale, fallbackLocale: 'uz', messages })
}

function router() {
  return createRouter({ history: createMemoryHistory(), routes: [{ path: '/:rest(.*)*', component: { template: '<div />' } }] })
}

beforeEach(() => setActivePinia(createPinia()))
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('friendlyDate', () => {
  const now = new Date('2026-12-15T07:00:00Z')
  const cases: [string, string, unknown][] = [
    ['same store day', '2026-12-15T05:17:00Z', { kind: 'today', time: '10:17' }],
    ['after local midnight but previous UTC day', '2026-12-14T19:30:00Z', { kind: 'today', time: '00:30' }],
    ['previous store day', '2026-12-14T10:17:00Z', { kind: 'yesterday', time: '15:17' }],
    ['earlier this year', '2026-12-01T10:17:00Z', { kind: 'date', day: 1, month: 12, time: '15:17' }],
    ['another year', '2025-03-09T04:05:00Z', { kind: 'dateYear', day: 9, month: 3, year: 2025, time: '09:05' }],
    ['not a date', 'nope', null]
  ]
  it.each(cases)('%s', (_name, iso, expected) => {
    expect(friendlyDate(iso, now, 'Asia/Tashkent')).toEqual(expected)
  })
})

describe('useFriendlyDate', () => {
  function textsIn(locale: string, isos: string[]) {
    let out: string[] = []
    const Probe = { template: '<i />', setup() { const f = useFriendlyDate(); out = isos.map(f) } }
    mount(Probe, { global: { plugins: [i18n(locale)] } })
    return out
  }
  const isos = ['2026-12-15T05:17:00Z', '2026-12-14T10:17:00Z', '2026-12-01T10:17:00Z', 'nope']

  it('words today, yesterday and older dates in each language', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-15T07:00:00Z'))
    expect(textsIn('uz', isos)).toEqual(['Bugun 10:17', 'Kecha 15:17', '1-dek, 15:17', 'nope'])
    expect(textsIn('ru', isos)).toEqual(['Сегодня 10:17', 'Вчера 15:17', '1 дек, 15:17', 'nope'])
    expect(textsIn('en', isos)).toEqual(['Today 10:17', 'Yesterday 15:17', '1 Dec, 15:17', 'nope'])
  })
})

describe('LocaleToggle', () => {
  it('shows only the other language code, names it for screen readers and switches on tap', async () => {
    const wrapper = mount(LocaleToggle, { global: { plugins: [i18n()] } })
    const store = useLocaleStore()
    store.choose('uz')
    await flushPromises()
    const buttons = wrapper.findAll('button')
    expect(buttons).toHaveLength(1)
    expect(buttons[0]?.text()).toBe('RU')
    expect(buttons[0]?.attributes('aria-label')).toBe('Tilni almashtirish: Ruscha')
    await buttons[0]?.trigger('click')
    await flushPromises()
    expect(store.locale).toBe('ru')
    expect(wrapper.get('[data-test="locale-toggle"]').text()).toBe('UZ')
    expect(wrapper.get('[data-test="locale-toggle"]').attributes('data-locale')).toBe('uz')
  })
})

describe('AccountLinks', () => {
  it('links to addresses, orders and staff sign-in with visible words', async () => {
    const wrapper = mount(AccountLinks, { global: { plugins: [i18n(), [Quasar, {}], router()] } })
    await flushPromises()
    expect(wrapper.get('[data-test="account-addresses-link"]').attributes('href')).toBe('/account/addresses')
    expect(wrapper.get('[data-test="account-addresses-link"]').text()).toContain('Manzillarim')
    expect(wrapper.get('[data-test="account-orders-link"]').attributes('href')).toBe('/orders')
    expect(wrapper.get('[data-test="account-orders-link"]').text()).toContain('Buyurtmalarim')
    expect(wrapper.get('[data-test="account-share-link"]').attributes('href')).toBe('/share')
    expect(wrapper.get('[data-test="account-share-link"]').text()).toContain('Doʻstlarga ulashish')
    const staff = wrapper.get('[data-test="staff-sign-in-link"]')
    expect(staff.attributes('href')).toBe('/login')
    expect(staff.text()).toContain('Xodimlar uchun kirish')
  })
})
