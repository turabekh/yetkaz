// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import DevPage from '../src/ui/admin/dev/DevPage.vue'
import { messages } from '../src/core/i18n'
import { makeHealth, makeSummary } from './devFixtures'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const passthrough = { template: '<div><slot /></div>' }

function stubApi(handler: (url: string) => Response) {
  const fetchFn = vi.fn(async (url: string) => handler(url))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const healthy = (url: string) => json(url.endsWith('/summary') ? makeSummary() : makeHealth())

async function mountPage(path = '/admin/dev') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/dev', name: 'admin-dev', component: DevPage },
      { path: '/admin/dev/components', name: 'admin-dev-components', component: passthrough }
    ]
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(DevPage, {
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}], router],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': passthrough }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('dev page', () => {
  it('shows the Click simulator only on the health tab in dev or test', async () => {
    stubApi(healthy)
    const progress = await mountPage()
    expect(progress.wrapper.find('[data-test="dev-click"]').exists()).toBe(false)
    progress.wrapper.unmount()
    const health = await mountPage('/admin/dev?tab=health')
    expect(health.wrapper.find('[data-test="dev-click"]').exists()).toBe(true)
    health.wrapper.unmount()
    stubApi((url: string) => json(url.endsWith('/summary') ? makeSummary() : makeHealth({ app_env: 'test' })))
    const testEnv = await mountPage('/admin/dev?tab=health')
    expect(testEnv.wrapper.find('[data-test="dev-click"]').exists()).toBe(true)
    testEnv.wrapper.unmount()
    stubApi((url: string) => json(url.endsWith('/summary') ? makeSummary() : makeHealth({ app_env: 'prod' })))
    const prod = await mountPage('/admin/dev?tab=health')
    expect(prod.wrapper.find('[data-test="dev-health"], [data-test="env-badge"]').exists()).toBe(true)
    expect(prod.wrapper.find('[data-test="dev-click"]').exists()).toBe(false)
    prod.wrapper.unmount()
  })

  it('renders the progress tab from the summary', async () => {
    stubApi(healthy)
    const { wrapper } = await mountPage()
    expect(wrapper.findAll('[data-test="phase-row"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="phase-row"]').text()).toContain('12 / 16 · 1 in progress · 1 blocked')
    expect(wrapper.get('[data-test="dev-current"]').text()).toContain('F-013 Dev page')
    expect(wrapper.get('[data-test="dev-current"]').text()).toContain('Build the frontend')
    expect(wrapper.findAll('[data-test="acceptance-line"]')).toHaveLength(2)
    const blocked = wrapper.get('[data-test="blocked-feature"]').text()
    expect(blocked).toContain(messages.en.dev.seeNeedsYou)
    expect(blocked).not.toContain('Create missing categories?')
    const question = wrapper.get('[data-test="inbox-question"]').text()
    expect(question).toContain('Q-1')
    expect(question).toContain('Create missing categories?')
    expect(wrapper.get('[data-test="unblock-command"]').text()).toBe('python3 scripts/kit.py unblock F-105 "your answer"')
    expect(wrapper.get('[data-test="parked-ago"]').text()).toMatch(/^Parked \d+ (s|min|h|d) ago$/)
    const running = wrapper.get('[data-test="dev-running"]').text()
    expect(running).toContain('frontend-builder')
    expect(wrapper.get('[data-test="running-elapsed"]').text()).toBe('6:12')
    expect(running).toContain('of 15:00')
    expect(wrapper.get('[data-test="running-meta"]').text()).toContain('74 tool calls')
    expect(wrapper.get('[data-test="recent-runs"]').findAll('[data-test="data-row"]')).toHaveLength(4)
    expect(wrapper.get('[data-test="env-badge"]').text()).toBe('dev')
    const history = wrapper.get('[data-test="history-table"]').text()
    expect(history).toContain('18/11/2026, 09:30')
    expect(history).toContain('1:30:00')
    expect(history).toContain('fa80319')
    expect(wrapper.get('[data-test="verify-pill"]').text()).toBe('verify green · 4 min ago')
    wrapper.unmount()
  })

  it('renders the agents tab with outcome pills and totals', async () => {
    stubApi(healthy)
    const { wrapper } = await mountPage('/admin/dev?tab=agents')
    expect(wrapper.findAll('[data-test="data-row"]')).toHaveLength(5)
    expect(wrapper.get('[data-test="outcome-cut_off"]').text()).toBe('Cut off')
    expect(wrapper.get('[data-test="outcome-cut_off"]').classes()).toContain('status-pill--attention')
    expect(wrapper.get('[data-test="outcome-lost"]').classes()).toContain('status-pill--danger')
    expect(wrapper.get('[data-test="outcome-running"]').classes()).toContain('status-pill--info')
    expect(wrapper.get('[data-test="outcome-stopped"]').classes()).toContain('status-pill--done')
    expect(wrapper.get('[data-test="totals-table"]').text()).toContain('backend-builder')
    wrapper.unmount()
  })

  it('renders the health tab tiles, adapters and secret names', async () => {
    stubApi(healthy)
    const { wrapper } = await mountPage('/admin/dev?tab=health')
    expect(wrapper.get('[data-test="tile-database"]').text()).toContain('OK · 2 ms')
    expect(wrapper.get('[data-test="tile-worker"]').text()).toContain('Absent')
    expect(wrapper.get('[data-test="adapters-table"]').text()).toContain('SystemClock')
    const secrets = wrapper.findAll('[data-test="secret-row"]').map((row) => row.text())
    expect(secrets[0]).toContain('TELEGRAM_BOT_TOKEN')
    expect(secrets[0]).toContain('Set but invalid')
    expect(secrets[0]).not.toContain('Not set')
    expect(secrets[1]).toContain('Set')
    wrapper.unmount()
  })

  it('renders the kit tab read-only with problems as a notice', async () => {
    stubApi((url) => json(url.endsWith('/summary') ? makeSummary({ problems: ['docs/features.json: missing'] }) : makeHealth()))
    const { wrapper } = await mountPage('/admin/dev?tab=kit')
    expect(wrapper.get('[data-test="kit-problems"]').text()).toContain('docs/features.json: missing')
    expect(wrapper.get('[data-test="kit-config"]').text()).toContain('.env, scripts/kit.py')
    expect(wrapper.find('[data-test="kit-config"] input').exists()).toBe(false)
    expect(wrapper.get('[data-test="kit-agent"]').text()).toBe('reviewer')
    expect(wrapper.get('[data-test="kit-skill"]').text()).toBe('frontend')
    expect(wrapper.get('[data-test="kit-learning"]').text()).toContain('Bind 0.0.0.0')
    expect(wrapper.get('[data-test="kit-changelog"]').text()).toContain('Added the dev page')
    wrapper.unmount()
  })

  it('keeps the tab in the query string and links Components to the gallery', async () => {
    stubApi(healthy)
    const { wrapper, router } = await mountPage()
    await wrapper.get('[data-test="tab-kit"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.tab).toBe('kit')
    expect(wrapper.find('[data-test="dev-kit"]').exists()).toBe(true)
    await wrapper.get('[data-test="tab-components"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/dev/components')
    wrapper.unmount()
  })

  it('polls summary and health every 10 s and stops after unmount', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi(healthy)
    const { wrapper } = await mountPage()
    expect(fetchFn).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fetchFn).toHaveBeenCalledTimes(4)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(fetchFn).toHaveBeenCalledTimes(4)
  })

  it('keeps the old data and shows a notice when a poll fails', async () => {
    vi.useFakeTimers()
    let fail = false
    stubApi((url) => (fail ? json({ code: 'internal' }, 500) : healthy(url)))
    const { wrapper } = await mountPage()
    fail = true
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.get('[data-test="dev-poll-error"]').text()).toContain(messages.en.errors.internal)
    expect(wrapper.get('[data-test="dev-current"]').text()).toContain('F-013')
    wrapper.unmount()
  })

  it('shows the not-available state on dev.unavailable', async () => {
    stubApi(() => json({ code: 'dev.unavailable' }, 404))
    const { wrapper } = await mountPage()
    expect(wrapper.get('[data-test="dev-unavailable"]').text()).toContain(messages.en.dev.unavailable)
    expect(wrapper.find('[data-test="dev-progress"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
