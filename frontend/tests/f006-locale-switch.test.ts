// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar, QIcon, QSpinner } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { Component } from 'vue'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import AdminLayout from '../src/ui/admin/AdminLayout.vue'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'

const passthrough = { template: '<div><slot /></div>' }

function mountLayout(layout: Component) {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: passthrough }] })
  return mount(layout, {
    global: {
      plugins: [
        createPinia(),
        createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }),
        [Quasar, {}],
        router
      ],
      components: { QIcon, QSpinner },
      stubs: {
        'q-layout': passthrough,
        'q-header': passthrough,
        'q-toolbar': passthrough,
        'q-toolbar-title': passthrough,
        'q-page-container': passthrough,
        'router-view': true
      }
    }
  })
}

function optionCodes(wrapper: ReturnType<typeof mountLayout>): string[] {
  return wrapper.findAll('[data-locale]').map((button) => button.attributes('data-locale') ?? '')
}

describe('locale switch in layouts', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ available: false }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('customer layout starts in Uzbek and switching changes visible text and survives a fresh mount', async () => {
    const wrapper = mountLayout(CustomerLayout)
    expect(wrapper.text()).toContain(messages.uz.customer.title)
    expect(optionCodes(wrapper)).toEqual(['uz', 'ru'])
    expect(wrapper.get('[data-locale="uz"]').attributes('aria-pressed')).toBe('true')

    await wrapper.get('[data-locale="ru"]').trigger('click')

    expect(wrapper.text()).toContain(messages.ru.customer.title)
    expect(wrapper.text()).not.toContain(messages.uz.customer.title)
    expect(document.documentElement.lang).toBe('ru')
    expect(wrapper.get('[data-locale="ru"]').attributes('aria-pressed')).toBe('true')
    wrapper.unmount()

    const fresh = mountLayout(CustomerLayout)
    expect(fresh.text()).toContain(messages.ru.customer.title)
  })

  it('staff layout offers uz and ru, defaulting to uz', () => {
    const wrapper = mountLayout(StaffLayout)
    expect(optionCodes(wrapper)).toEqual(['uz', 'ru'])
    expect(wrapper.text()).toContain(messages.uz.staff.title)
  })

  it('admin layout defaults to English and offers all three', async () => {
    const wrapper = mountLayout(AdminLayout)
    expect(wrapper.text()).toContain(messages.en.admin.title)
    expect(optionCodes(wrapper)).toEqual(['uz', 'ru', 'en'])
    const signOut = wrapper.get('button[data-test="sign-out"]')
    expect(signOut.classes()).toContain('app-button')
    expect(signOut.text()).toContain(messages.en.auth.signOut)
    expect(signOut.find('.q-icon').exists()).toBe(true)

    await wrapper.get('[data-locale="uz"]').trigger('click')
    expect(wrapper.text()).toContain(messages.uz.admin.title)
  })

  it('labels each option with the language name for screen readers', () => {
    const wrapper = mountLayout(AdminLayout)
    expect(wrapper.get('[role="group"]').attributes('aria-label')).toBe(messages.en.locale.label)
    expect(wrapper.get('[data-locale="ru"]').attributes('aria-label')).toBe(messages.en.locale.names.ru)
  })
})
