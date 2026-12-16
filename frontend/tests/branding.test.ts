// @vitest-environment happy-dom
import { readFileSync } from 'node:fs'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { messages } from '../src/core/i18n'
import type { AdminBrand, Brand } from '../src/core/api/brand'
import { brandCssVars, contrastWithWhite, normalizeHex, readableWithWhite, themeCssVars } from '../src/core/domain/brand'
import { brandPresets } from '../src/core/domain/brandPresets'
import { adminNav } from '../src/core/domain/adminNav'
import { brandStorageKey, useBrandStore } from '../src/core/stores/brand'
import { applyBrandToDocument } from '../src/boot/brandDom'
import { serviceWorkerBypass, bypassServerRoutes } from '../src-pwa/serviceWorkerBypass'
import { routes } from '../src/router/routes'
import BrandingPage from '../src/ui/admin/branding/BrandingPage.vue'
import ForbiddenPage from '../src/ui/staff/ForbiddenPage.vue'
import PlatformLoginPage from '../src/ui/platform/PlatformLoginPage.vue'

const colors = { primary: '#1D5FA8', primary_press: '#184F8C', primary_tint: '#E4EEF9', primary_dark: '#7FB2EE', primary_dark_press: '#6A9FDD', primary_dark_tint: '#16293F' }
const brand = (over: Partial<Brand> = {}): Brand => ({ name: 'Ali Market', short_name: 'Ali', tagline_uz: 'Har kuni yangi', tagline_ru: 'Свежее каждый день', colors, logo: null, version: 'v1', ...over })
const adminBrand = (over: Partial<AdminBrand> = {}): AdminBrand => ({ ...brand(), logo_uploaded: false, ...over })
const logo = { s64: '/media/logo-64.png', s192: '/media/logo-192.png', s512: '/media/logo-512.png' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial))
  return { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => void data.set(key, value), data }
}

function plugins() {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:all(.*)*', component: { template: '<div />' } }] })
  return [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'en', messages }), router]
}

const stubs = { 'q-page': { template: '<div><slot /></div>' }, 'q-icon': true, 'q-btn': { template: '<button><slot /></button>' }, AdminPageHeader: true, EmptyState: { template: '<div><slot /></div>' } }

beforeEach(() => {
  setActivePinia(createPinia())
  localStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('white text contrast', () => {
  it.each([
    ['#0B6E4F', true],
    ['#FFD400', false],
    ['#FFFFFF', false],
    ['#000000', true],
    ['#777777', false],
    ['#767676', true]
  ])('%s readable with white: %s', (hex, expected) => {
    expect(readableWithWhite(hex)).toBe(expected)
  })

  it('computes the ratio and rejects bad input', () => {
    expect(contrastWithWhite('#000000')).toBeCloseTo(21, 5)
    expect(contrastWithWhite('nope')).toBeNull()
    expect(normalizeHex('0b6e4f')).toBe('#0B6E4F')
  })

  it('offers ten presets that all pass', () => {
    expect(brandPresets).toHaveLength(10)
    for (const preset of brandPresets) expect(readableWithWhite(preset)).toBe(true)
  })
})

describe('brand css variables', () => {
  it('lists light and dark values', () => {
    expect(themeCssVars(colors, 'light')).toEqual([['--primary', '#1D5FA8'], ['--primary-press', '#184F8C'], ['--primary-tint', '#E4EEF9']])
    expect(themeCssVars(colors, 'dark')).toEqual([['--primary', '#7FB2EE'], ['--primary-press', '#6A9FDD'], ['--primary-tint', '#16293F']])
    expect(Object.fromEntries(brandCssVars(colors))).toEqual({
      '--brand-primary': '#1D5FA8', '--brand-primary-press': '#184F8C', '--brand-primary-tint': '#E4EEF9',
      '--brand-primary-dark': '#7FB2EE', '--brand-primary-dark-press': '#6A9FDD', '--brand-primary-dark-tint': '#16293F'
    })
  })

  it('tokens read the brand variables in both themes', () => {
    const tokens = readFileSync('src/css/tokens.css', 'utf8')
    for (const line of ['--primary: var(--brand-primary, #0B6E4F);', '--primary-press: var(--brand-primary-press, #095C42);', '--primary-tint: var(--brand-primary-tint, #E3F2EC);', '--primary: var(--brand-primary-dark, #43C295);', '--primary-press: var(--brand-primary-dark-press, #38AC83);', '--primary-tint: var(--brand-primary-dark-tint, #173A2E);'])
      expect(tokens).toContain(line)
  })

  it('applies colours, title, theme colour and icons to the document', () => {
    applyBrandToDocument(document, brand({ logo }))
    expect(document.documentElement.style.getPropertyValue('--brand-primary')).toBe('#1D5FA8')
    expect(document.documentElement.style.getPropertyValue('--brand-primary-dark')).toBe('#7FB2EE')
    expect(document.title).toBe('Ali Market')
    expect(document.head.querySelector('meta[name="theme-color"]')?.getAttribute('content')).toBe('#1D5FA8')
    expect(document.head.querySelector('link[rel="icon"]')?.getAttribute('href')).toBe('/media/logo-64.png')
    expect(document.head.querySelector('link[rel="apple-touch-icon"]')?.getAttribute('href')).toBe('/media/logo-192.png')
  })
})

describe('brand store', () => {
  it('shows the cached brand first, then the fetched one', async () => {
    const storage = memoryStorage({ [brandStorageKey]: JSON.stringify(brand({ name: 'Old Name' })) })
    const store = useBrandStore()
    let release: (value: Brand) => void = () => undefined
    const loading = store.load({ publicBrand: () => new Promise<Brand>((resolve) => (release = resolve)) }, storage)
    expect(store.name).toBe('Old Name')
    release(brand({ name: 'New Name', logo }))
    await loading
    expect(store.name).toBe('New Name')
    expect(store.logo).toEqual(logo)
    expect(store.tagline('ru')).toBe('Свежее каждый день')
    expect(store.tagline('uz')).toBe('Har kuni yangi')
    expect(JSON.parse(storage.data.get(brandStorageKey) ?? '{}')).toMatchObject({ name: 'New Name' })
  })

  it('keeps the cached brand when the fetch fails', async () => {
    const storage = memoryStorage({ [brandStorageKey]: JSON.stringify(brand({ name: 'Old Name' })) })
    const store = useBrandStore()
    await store.load({ publicBrand: () => Promise.reject(new Error('down')) }, storage)
    expect(store.name).toBe('Old Name')
    expect(store.state).toBe('error')
  })

  it('ignores a broken cache', async () => {
    const store = useBrandStore()
    await store.load({ publicBrand: () => Promise.reject(new Error('down')) }, memoryStorage({ [brandStorageKey]: '{oops' }))
    expect(store.brand).toBeNull()
  })
})

describe('brand name on pages', () => {
  it('shows the shop name on a staff page and falls back to the app name', async () => {
    const before = mount(ForbiddenPage, { global: { plugins: plugins(), stubs } })
    expect(before.text()).toContain('Yetkaz')
    before.unmount()
    useBrandStore().apply(brand())
    const after = mount(ForbiddenPage, { global: { plugins: plugins(), stubs } })
    expect(after.text()).toContain('Ali Market')
    expect(after.text()).not.toContain('Yetkaz')
  })

  it('keeps platform pages unbranded', () => {
    useBrandStore().apply(brand())
    const wrapper = mount(PlatformLoginPage, { global: { plugins: plugins(), stubs } })
    expect(wrapper.text()).not.toContain('Ali Market')
    for (const file of ['PlatformLoginPage.vue', 'ShopsPage.vue', 'ShopNewPage.vue', 'ShopPage.vue']) expect(readFileSync(`src/ui/platform/${file}`, 'utf8')).not.toMatch(/useBrand/)
  })
})

describe('navigation and service worker', () => {
  it('has the branding page for owner and admin', () => {
    const item = adminNav.find((entry) => entry.name === 'admin-branding')
    expect(item).toMatchObject({ to: '/admin/branding', icon: 'o_palette', roles: ['owner', 'admin'] })
    expect(messages.uz.adminNav.branding).toBe('Brend')
    expect(messages.ru.adminNav.branding).toBe('Бренд')
    expect(messages.en.adminNav.branding).toBe('Branding')
    const admin = routes.find((route) => route.path === '/admin')
    expect(admin?.children?.some((child) => child.name === 'admin-branding')).toBe(true)
  })

  it('keeps the worker away from the manifest', () => {
    expect(serviceWorkerBypass.some((pattern) => pattern.test('/manifest.json'))).toBe(true)
    const options: { navigateFallbackDenylist?: RegExp[]; exclude?: (string | RegExp)[] } = {}
    bypassServerRoutes(options)
    expect(options.exclude?.some((pattern) => pattern instanceof RegExp && pattern.test('manifest.json'))).toBe(true)
  })
})

describe('branding page', () => {
  async function open(initial: AdminBrand = adminBrand()) {
    const fetchMock = vi.fn<(input: string, init?: RequestInit) => Promise<Response>>().mockResolvedValueOnce(json(initial))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(BrandingPage, { global: { plugins: plugins(), stubs }, attachTo: document.body })
    await flushPromises()
    return { wrapper, fetchMock }
  }

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('updates the preview when a preset is clicked', async () => {
    const { wrapper } = await open()
    expect(wrapper.get('[data-test="brand-preview"]').attributes('style')).toContain('--primary: #1D5FA8')
    expect(wrapper.get('[data-test="brand-preview-name"]').text()).toBe('Ali Market')
    await wrapper.findAll('[data-test="brand-preset"]')[4]?.trigger('click')
    expect(wrapper.get('[data-test="brand-preview"]').attributes('style')).toContain(`--primary: ${brandPresets[4]}`)
    expect(wrapper.get('[data-test="brand-contrast-ok"]').text()).toBe('Oq matn yaxshi oʻqiladi')
    expect(wrapper.get('[data-test="brand-short-counter"]').text()).toBe('3/12')
    wrapper.unmount()
  })

  it('blocks saving a colour that is too light', async () => {
    const { wrapper, fetchMock } = await open()
    await wrapper.get('[data-test="brand-hex"]').setValue('#FFD400')
    expect(wrapper.get('[data-test="brand-contrast-bad"]').text()).toBe('Rang juda och — oq matn oʻqilmaydi')
    expect(wrapper.get('[data-test="brand-save"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="brand-save"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('saves, recolours the app and shows field errors from a 422', async () => {
    const { wrapper, fetchMock } = await open()
    fetchMock.mockResolvedValueOnce(json({ code: 'validation', message: 'validation', fields: { primary_color: 'too_light', name: 'invalid' } }, 422))
    await wrapper.get('[data-test="brand-save"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="brand-error-primary_color"]').text()).toBe('Rang juda och — oq matn oʻqilmaydi')
    expect(wrapper.find('[data-test="brand-error-name"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="brand-note"]').exists()).toBe(false)

    await wrapper.get('[data-test="brand-name"]').setValue('Zara Shop')
    await wrapper.findAll('[data-test="brand-preset"]')[0]?.trigger('click')
    fetchMock.mockResolvedValueOnce(json(adminBrand({ name: 'Zara Shop', colors: { ...colors, primary: '#0B6E4F' } })))
    await wrapper.get('[data-test="brand-save"]').trigger('click')
    await flushPromises()
    const [path, init] = fetchMock.mock.calls[2] ?? []
    expect(path).toContain('/admin/brand')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual({ name: 'Zara Shop', short_name: 'Ali', tagline_uz: 'Har kuni yangi', tagline_ru: 'Свежее каждый день', primary_color: '#0B6E4F' })
    expect(wrapper.get('[data-test="brand-note"]').text()).toBe('Saqlandi.')
    expect(useBrandStore().name).toBe('Zara Shop')
    expect(useBrandStore().colors?.primary).toBe('#0B6E4F')
    wrapper.unmount()
  })

  it('uploads a logo as multipart and shows it', async () => {
    const { wrapper, fetchMock } = await open()
    expect(wrapper.get('[data-test="brand-logo-placeholder"]').text()).toBe('A')
    fetchMock.mockResolvedValueOnce(json(adminBrand({ logo, logo_uploaded: true })))
    const input = wrapper.get('[data-test="brand-logo-input"]')
    expect(input.attributes('accept')).toBe('image/png,image/jpeg,image/webp')
    Object.defineProperty(input.element, 'files', { value: [new File(['x'], 'logo.png', { type: 'image/png' })], configurable: true })
    await input.trigger('change')
    await flushPromises()
    const [path, init] = fetchMock.mock.calls[1] ?? []
    expect(path).toContain('/admin/brand/logo')
    expect(init?.method).toBe('POST')
    expect(init?.body).toBeInstanceOf(FormData)
    expect((init?.body as FormData).get('file')).toBeInstanceOf(Blob)
    expect(wrapper.get('[data-test="brand-logo-preview"]').attributes('src')).toBe('/media/logo-192.png')
    expect(useBrandStore().logo).toEqual(logo)
    wrapper.unmount()
  })

  it('refuses a file over 2 MB without sending it', async () => {
    const { wrapper, fetchMock } = await open()
    const input = wrapper.get('[data-test="brand-logo-input"]')
    const big = new File(['x'], 'big.png', { type: 'image/png' })
    Object.defineProperty(big, 'size', { value: 2 * 1024 * 1024 + 1 })
    Object.defineProperty(input.element, 'files', { value: [big], configurable: true })
    await input.trigger('change')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-test="brand-logo-error"]').text()).toBe('Fayl 2 MB dan katta.')
    wrapper.unmount()
  })

  it('asks before removing the logo', async () => {
    const { wrapper, fetchMock } = await open(adminBrand({ logo, logo_uploaded: true }))
    await wrapper.get('[data-test="brand-logo-remove"]').trigger('click')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="brand-remove-confirm"]').exists()).toBe(true)
    fetchMock.mockResolvedValueOnce(json(adminBrand()))
    await wrapper.get('[data-test="brand-remove-yes"]').trigger('click')
    await flushPromises()
    expect(fetchMock.mock.calls[1]?.[1]?.method).toBe('DELETE')
    expect(wrapper.find('[data-test="brand-logo-preview"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="brand-logo-placeholder"]').exists()).toBe(true)
    wrapper.unmount()
  })
})
