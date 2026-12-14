// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { Quasar, QIcon, QSpinner } from 'quasar'
import type { Component } from 'vue'
import QtyStepper from '../src/ui/base/QtyStepper.vue'
import MoneyText from '../src/ui/base/MoneyText.vue'
import AppButton from '../src/ui/base/AppButton.vue'
import EmptyState from '../src/ui/base/EmptyState.vue'
import MicButton from '../src/ui/base/MicButton.vue'
import { defaultLocale, fallbackLocale, messages, type Locale } from '../src/core/i18n'

const uz = messages.uz

function mountWith(component: Component, props: Record<string, unknown>, locale: Locale = defaultLocale) {
  return mount(component, {
    props,
    global: {
      plugins: [createI18n({ legacy: false, locale, fallbackLocale, messages }), [Quasar, {}]],
      components: { QIcon, QSpinner }
    }
  })
}

function lastValue(wrapper: ReturnType<typeof mountWith>): unknown {
  const events = wrapper.emitted('update:modelValue') ?? []
  return events[events.length - 1]?.[0]
}

describe('QtyStepper', () => {
  afterEach(() => vi.useRealTimers())

  it('shows the value with its unit and steps by the product step', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 1.5, unitLabel: 'kg', step: 0.5 })
    expect(wrapper.get('output').text()).toBe('1,5 kg')

    await wrapper.get('[data-test="increase"]').trigger('click')
    expect(lastValue(wrapper)).toBe(2)

    await wrapper.get('[data-test="decrease"]').trigger('click')
    expect(lastValue(wrapper)).toBe(1)
  })

  it('labels the buttons for screen readers', () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 2, unitLabel: 'dona' })
    expect(wrapper.get('[data-test="increase"]').attributes('aria-label')).toBe(uz.base.qty.increase)
    expect(wrapper.get('[data-test="decrease"]').attributes('aria-label')).toBe(uz.base.qty.decrease)
  })

  it('turns minus into remove at the minimum', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 1, unitLabel: 'dona' })
    const minus = wrapper.get('[data-test="decrease"]')
    expect(minus.attributes('aria-label')).toBe(uz.base.qty.remove)

    await minus.trigger('click')
    expect(wrapper.emitted('remove')).toHaveLength(1)
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })

  it('steps down to the minimum and only then offers remove', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 0.7, unitLabel: 'kg', step: 0.5, min: 0.5 })
    await wrapper.get('[data-test="decrease"]').trigger('click')
    expect(wrapper.emitted('update:modelValue')?.map((event) => event[0])).toEqual([0.5])
    expect(wrapper.emitted('remove')).toBeUndefined()

    await wrapper.setProps({ modelValue: 0.5 })
    await wrapper.get('[data-test="decrease"]').trigger('click')
    expect(wrapper.emitted('remove')).toHaveLength(1)
    expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
  })

  it.each(['pointerleave', 'pointercancel'])('does not swallow the next click after a hold ends by %s', async (endEvent) => {
    vi.useFakeTimers()
    const wrapper = mountWith(QtyStepper, { modelValue: 1, unitLabel: 'dona' })
    const plus = wrapper.get('[data-test="increase"]')

    await plus.trigger('pointerdown')
    vi.advanceTimersByTime(450)
    await plus.trigger(endEvent)
    await wrapper.setProps({ modelValue: 2 })
    await plus.trigger('click')

    expect(wrapper.emitted('update:modelValue')?.map((event) => event[0])).toEqual([2, 3])
  })

  it('does not add an extra step when a touch hold ends with pointerup, pointerleave, click', async () => {
    vi.useFakeTimers()
    const wrapper = mountWith(QtyStepper, { modelValue: 1, unitLabel: 'dona' })
    const plus = wrapper.get('[data-test="increase"]')

    await plus.trigger('pointerdown')
    vi.advanceTimersByTime(450)
    await plus.trigger('pointerup')
    await plus.trigger('pointerleave')
    await plus.trigger('click')

    expect(wrapper.emitted('update:modelValue')?.map((event) => event[0])).toEqual([2])
  })

  it('blocks the long-press context menu on its buttons', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 2, unitLabel: 'dona' })
    for (const selector of ['[data-test="increase"]', '[data-test="decrease"]']) {
      const event = new Event('contextmenu', { bubbles: true, cancelable: true })
      wrapper.get(selector).element.dispatchEvent(event)
      expect(event.defaultPrevented).toBe(true)
    }
  })

  it('disables plus at the maximum', () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 5, unitLabel: 'dona', max: 5 })
    expect(wrapper.get('[data-test="increase"]').attributes('disabled')).toBeDefined()
  })

  it('lets the amount be typed: tap the value, type, leave the field', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 0.5, unitLabel: 'kg', step: 0.1, max: 20 })
    await wrapper.get('[data-test="qty-value"]').trigger('click')
    const input = wrapper.get('[data-test="qty-input"]')
    expect((input.element as HTMLInputElement).value).toBe('0,5')
    expect(input.attributes('inputmode')).toBe('decimal')
    await input.setValue('5')
    await input.trigger('blur')
    expect(wrapper.emitted('update:modelValue')).toEqual([[5]])
    expect(wrapper.find('[data-test="qty-input"]').exists()).toBe(false)
  })

  it('ignores a typed amount that is not a number, removes on zero and cancels on escape', async () => {
    const wrapper = mountWith(QtyStepper, { modelValue: 2, unitLabel: 'dona' })
    await wrapper.get('[data-test="qty-value"]').trigger('click')
    await wrapper.get('[data-test="qty-input"]').setValue('abc')
    await wrapper.get('[data-test="qty-input"]').trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    await wrapper.get('[data-test="qty-value"]').trigger('click')
    await wrapper.get('[data-test="qty-input"]').setValue('7')
    await wrapper.get('[data-test="qty-input"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    await wrapper.get('[data-test="qty-value"]').trigger('click')
    await wrapper.get('[data-test="qty-input"]').setValue('0')
    await wrapper.get('[data-test="qty-input"]').trigger('blur')
    expect(wrapper.emitted('remove')).toHaveLength(1)
    const locked = mountWith(QtyStepper, { modelValue: 2, unitLabel: 'dona', disabled: true })
    await locked.get('[data-test="qty-value"]').trigger('click')
    expect(locked.find('[data-test="qty-input"]').exists()).toBe(false)
  })

  it('repeats while held and ignores the click that ends the hold', async () => {
    vi.useFakeTimers()
    const wrapper = mountWith(QtyStepper, { modelValue: 1, unitLabel: 'dona' })
    const plus = wrapper.get('[data-test="increase"]')

    await plus.trigger('pointerdown')
    vi.advanceTimersByTime(449)
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    vi.advanceTimersByTime(1 + 120 * 2)
    await plus.trigger('pointerup')
    await plus.trigger('click')

    expect(wrapper.emitted('update:modelValue')?.map((event) => event[0])).toEqual([2, 3, 4])
  })

  it('stops repeating minus at the minimum without removing', async () => {
    vi.useFakeTimers()
    const wrapper = mountWith(QtyStepper, { modelValue: 2, unitLabel: 'dona' })
    const minus = wrapper.get('[data-test="decrease"]')

    await minus.trigger('pointerdown')
    vi.advanceTimersByTime(2000)
    await minus.trigger('pointerup')
    await minus.trigger('click')

    expect(wrapper.emitted('update:modelValue')?.map((event) => event[0])).toEqual([1])
    expect(wrapper.emitted('remove')).toBeUndefined()
  })
})

describe('MoneyText', () => {
  it.each([
    ['uz', '12 000 soʻm'],
    ['ru', '12 000 сум']
  ] as const)('renders %s as %s', (locale, text) => {
    const wrapper = mountWith(MoneyText, { amount: 12000 }, locale)
    expect(wrapper.text()).toBe(text)
  })
})

describe('AppButton', () => {
  it('emits click when ready', async () => {
    const wrapper = mountWith(AppButton, { label: 'Ali' })
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('click')).toHaveLength(1)
  })

  it('keeps the label in place and swallows clicks while loading', async () => {
    const wrapper = mountWith(AppButton, { label: 'Ali', loading: true })
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('click')).toBeUndefined()
    expect(wrapper.get('button').attributes('aria-busy')).toBe('true')
    expect(wrapper.text()).toContain('Ali')
    expect(wrapper.get('[role="progressbar"]').attributes('aria-label')).toBe(uz.base.loading)
  })
})

describe('EmptyState', () => {
  it('shows one line and one action', async () => {
    const wrapper = mountWith(EmptyState, { text: uz.gallery.emptyText, actionLabel: uz.gallery.emptyAction })
    expect(wrapper.text()).toContain(uz.gallery.emptyText)
    expect(wrapper.findAll('button')).toHaveLength(1)
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('action')).toHaveLength(1)
  })
})

describe('MicButton', () => {
  it('shows a moving wave while recording and, when floating, a banner away from the thumb', async () => {
    const idle = mountWith(MicButton, { floating: true })
    expect(idle.find('[data-test="mic-wave"]').exists()).toBe(false)
    expect(document.body.querySelector('[data-test="mic-float"]')).toBeNull()
    const plain = mountWith(MicButton, { state: 'recording', elapsedSeconds: 5 })
    expect(plain.findAll('[data-test="mic-wave"] i')).toHaveLength(9)
    expect(document.body.querySelector('[data-test="mic-float"]')).toBeNull()
    const floating = mount(MicButton, { props: { state: 'recording', elapsedSeconds: 65, floating: true }, attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages }), [Quasar, {}]] } })
    const banner = document.body.querySelector('[data-test="mic-float"]')
    expect(banner?.textContent).toContain('1:05')
    expect(banner?.textContent).toContain('Yozilmoqda')
    await floating.setProps({ state: 'sending' })
    expect(document.body.querySelector('[data-test="mic-float"]')).toBeNull()
    floating.unmount()
  })

  it('emits start and stop on hold and release', async () => {
    const wrapper = mountWith(MicButton, {})
    const button = wrapper.get('button')
    await button.trigger('pointerdown', { clientX: 0, clientY: 0 })
    await button.trigger('pointerup')
    expect(Object.keys(wrapper.emitted())).toEqual(expect.arrayContaining(['start', 'stop']))
    expect(wrapper.emitted('cancel')).toBeUndefined()
  })

  it('cancels when the finger slides away', async () => {
    const wrapper = mountWith(MicButton, { state: 'recording' })
    const button = wrapper.get('button')
    await button.trigger('pointerdown', { clientX: 0, clientY: 0 })
    await button.trigger('pointermove', { clientX: 120, clientY: 0 })
    await button.trigger('pointerup')
    expect(wrapper.emitted('cancel')).toHaveLength(1)
    expect(wrapper.emitted('stop')).toBeUndefined()
  })

  it('captures the pointer and ends the hold when capture is lost after sliding out', async () => {
    const wrapper = mountWith(MicButton, { state: 'recording' })
    const button = wrapper.get('button')
    const capture = vi.fn()
    Object.defineProperty(button.element, 'setPointerCapture', { value: capture, configurable: true })

    await button.trigger('pointerdown', { clientX: 0, clientY: 0, pointerId: 7 })
    await button.trigger('pointerleave')
    await button.trigger('lostpointercapture')
    await button.trigger('pointerup')

    expect(capture).toHaveBeenCalledWith(7)
    expect(wrapper.emitted('stop')).toHaveLength(1)
    expect(wrapper.emitted('cancel')).toBeUndefined()
  })

  it('announces state changes but not every timer tick', () => {
    const wrapper = mountWith(MicButton, { state: 'recording', elapsedSeconds: 3 })
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
    expect(wrapper.get('[aria-live="polite"]').text()).toBe(uz.base.mic.recording)
    expect(wrapper.get('.mic__timer').attributes('aria-live')).toBeUndefined()
  })

  it('shows the timer and words for each state', () => {
    expect(mountWith(MicButton, { state: 'recording', elapsedSeconds: 75 }).text()).toContain('1:15')
    expect(mountWith(MicButton, { state: 'error' }).text()).toContain(uz.base.mic.error)
    expect(mountWith(MicButton, { state: 'sending' }).get('button').attributes('aria-busy')).toBe('true')
  })
})
