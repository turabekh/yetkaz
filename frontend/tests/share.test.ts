// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import AdminSharePage from '../src/ui/admin/share/SharePage.vue'
import CustomerSharePage from '../src/ui/customer/share/SharePage.vue'
import SharePanel from '../src/ui/share/SharePanel.vue'
import { messages } from '../src/core/i18n'
import { adminNav } from '../src/core/domain/adminNav'
import { qrDrawing, qrMatrix } from '../src/core/share/qr'
import { botUrl, copyText, shareContent, shopUrl, shownUrl, telegramShareUrl } from '../src/core/share/share'
import { routes } from '../src/router/routes'

const content = { url: 'https://demo.savatchi.com/', title: 'Demo', text: 'Demo: buyurtma' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function options(locale = 'uz') {
  return {
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale, fallbackLocale: 'uz', messages }), [Quasar, {}] as [typeof Quasar, object]],
      stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } }
    }
  }
}

function stubClipboard(writeText: (text: string) => Promise<void>, share?: (data: unknown) => Promise<void>) {
  vi.stubGlobal('navigator', { clipboard: { writeText }, ...(share ? { share } : {}) })
}

afterEach(() => vi.unstubAllGlobals())

describe('qr code', () => {
  it('encodes a link into a square matrix with the three finder patterns', async () => {
    const matrix = await qrMatrix('https://demo.savatchi.com/')
    const size = matrix.length
    expect(size).toBeGreaterThanOrEqual(21)
    expect(matrix.every((row) => row.length === size)).toBe(true)
    for (const [x, y] of [[0, 0], [size - 7, 0], [0, size - 7]] as const) {
      expect(matrix[y]!.slice(x, x + 7).every(Boolean)).toBe(true)
      expect(matrix[y + 1]!.slice(x + 1, x + 6).some(Boolean)).toBe(false)
      expect(matrix[y + 3]![x + 3]).toBe(true)
    }
    expect(await qrMatrix('https://demo.savatchi.com/')).toEqual(matrix)
    expect(await qrMatrix('https://other.savatchi.com/')).not.toEqual(matrix)
  })

  it('draws dark runs as one rectangle each inside a quiet zone', () => {
    const drawing = qrDrawing([[true, true, false], [false, false, true], [false, false, false]], 4)
    expect(drawing.size).toBe(11)
    expect(drawing.path).toBe('M4 4h2v1h-2zM6 5h1v1h-1z')
    expect(qrDrawing([[true]], 0)).toEqual({ size: 1, path: 'M0 0h1v1h-1z' })
  })
})

describe('share helpers', () => {
  it('builds the shop link, the shown form, the bot link and the Telegram share link', () => {
    expect(shopUrl('https://demo.savatchi.com')).toBe('https://demo.savatchi.com/')
    expect(shopUrl('https://demo.savatchi.com//')).toBe('https://demo.savatchi.com/')
    expect(shownUrl('https://demo.savatchi.com/')).toBe('demo.savatchi.com')
    expect(shownUrl('https://t.me/demo_bot')).toBe('t.me/demo_bot')
    expect(botUrl('@demo_bot')).toBe('https://t.me/demo_bot')
    expect(botUrl('bad name')).toBeNull()
    expect(botUrl(null)).toBeNull()
    expect(telegramShareUrl(content)).toBe('https://t.me/share/url?url=https%3A%2F%2Fdemo.savatchi.com%2F&text=Demo%3A%20buyurtma')
  })

  it('uses the share sheet when there is one and copies the link when there is not', async () => {
    const share = vi.fn(async () => undefined)
    const writeText = vi.fn(async () => undefined)
    expect(await shareContent(content, { share, writeText })).toBe('shared')
    expect(share).toHaveBeenCalledWith(content)
    expect(writeText).not.toHaveBeenCalled()
    expect(await shareContent(content, { writeText })).toBe('copied')
    expect(writeText).toHaveBeenCalledWith(content.url)
    expect(await shareContent(content, {})).toBe('failed')
  })

  it('stays quiet when the customer closes the share sheet and falls back when sharing breaks', async () => {
    const writeText = vi.fn(async () => undefined)
    const closed = vi.fn(async () => {
      throw new DOMException('closed', 'AbortError')
    })
    expect(await shareContent(content, { share: closed, writeText })).toBe('cancelled')
    expect(writeText).not.toHaveBeenCalled()
    const broken = vi.fn(async () => {
      throw new Error('no')
    })
    expect(await shareContent(content, { share: broken, writeText })).toBe('copied')
    expect(await copyText('x', { writeText: async () => Promise.reject(new Error('denied')) })).toBe(false)
  })
})

describe('share panel', () => {
  it('shows the QR code, the link and a Telegram button, and confirms a copy', async () => {
    const writeText = vi.fn(async () => undefined)
    stubClipboard(writeText)
    const wrapper = mount(SharePanel, { props: content, ...options() })
    await flushPromises()
    await vi.dynamicImportSettled()
    await flushPromises()
    expect(wrapper.get('[data-test="qr-code"]').attributes('data-state')).toBe('ready')
    expect(wrapper.get('[data-test="qr-code"] svg').attributes('aria-label')).toBe('demo.savatchi.com uchun QR kod')
    expect(wrapper.get('[data-test="share-url"]').text()).toBe('demo.savatchi.com')
    expect(wrapper.get('[data-test="share-telegram"]').attributes('href')).toBe(telegramShareUrl(content))
    expect(wrapper.find('[data-test="share-note"]').exists()).toBe(false)
    await wrapper.get('[data-test="share-copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith(content.url)
    expect(wrapper.get('[data-test="share-note"]').text()).toBe('Havola nusxalandi')
  })

  it('opens the share sheet from the main button and says so when nothing works', async () => {
    const share = vi.fn(async () => undefined)
    stubClipboard(async () => undefined, share)
    const wrapper = mount(SharePanel, { props: content, ...options() })
    await wrapper.get('[data-test="share-send"]').trigger('click')
    await flushPromises()
    expect(share).toHaveBeenCalledWith(content)
    expect(wrapper.find('[data-test="share-note"]').exists()).toBe(false)
    vi.stubGlobal('navigator', {})
    await wrapper.get('[data-test="share-send"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="share-note"]').text()).toContain('Nusxa olib boʻlmadi')
  })
})

describe('share pages', () => {
  it('customer page shares the address the shop is opened on', async () => {
    stubClipboard(async () => undefined)
    const wrapper = mount(CustomerSharePage, options())
    await flushPromises()
    expect(wrapper.text()).toContain('Doʻkonni ulashing')
    expect(wrapper.get('[data-test="share-url"]').text()).toBe(shownUrl(shopUrl(window.location.origin)))
  })

  it('admin page prints a poster in Uzbek and Russian and can point the QR code at the bot', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/admin/telegram/status' ? json({ token_set: true, source: 'shop', bot_username: 'demo_bot', webhook: 'ok', webhook_url: null, last_error: null, checked_at: null }) : json({}, 404))))
    const print = vi.fn()
    vi.stubGlobal('print', print)
    const wrapper = mount(AdminSharePage, options('en'))
    await flushPromises()
    expect(document.body.classList.contains('share-print')).toBe(true)
    const poster = wrapper.get('[data-test="share-poster"]')
    expect(poster.text()).toContain('Onlayn buyurtma bering')
    expect(poster.text()).toContain('Заказывайте онлайн')
    expect(poster.text()).toContain('saytni oching')
    expect(wrapper.get('[data-test="poster-url"]').text()).toBe(shownUrl(shopUrl(window.location.origin)))
    await wrapper.get('[data-test="share-target-bot"]').trigger('click')
    expect(wrapper.get('[data-test="poster-url"]').text()).toBe('t.me/demo_bot')
    expect(wrapper.get('[data-test="share-url"]').text()).toBe('t.me/demo_bot')
    expect(poster.text()).toContain('Telegram botni oching')
    await wrapper.get('[data-test="share-print"]').trigger('click')
    expect(print).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    expect(document.body.classList.contains('share-print')).toBe(false)
  })

  it('admin page offers only the site when the shop has no bot', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ token_set: false, source: 'none', bot_username: null, webhook: 'not_configured', webhook_url: null, last_error: null, checked_at: null })))
    const wrapper = mount(AdminSharePage, options())
    await flushPromises()
    expect(wrapper.find('[data-test="share-target-bot"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="share-target-site"]').exists()).toBe(false)
  })

  it('is reachable from the admin menu and as a public customer route', () => {
    const entry = adminNav.find((item) => item.name === 'admin-share')
    expect(entry?.to).toBe('/admin/share')
    expect(messages.uz.adminNav.share).toBe('Ulashish va QR kod')
    const customer = routes.find((route) => route.path === '/')?.children?.find((child) => child.name === 'customer-share')
    expect(customer?.path).toBe('share')
    expect(customer?.meta?.area).toBeUndefined()
  })
})
