// @vitest-environment happy-dom
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { Quasar, QIcon, QSpinner } from 'quasar'
import ComponentGalleryPage from '../src/ui/admin/dev/ComponentGalleryPage.vue'
import { routes } from '../src/router/routes'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'

function filesUnder(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? filesUnder(path) : [path]
  })
}

describe('theme', () => {
  const appScss = readFileSync('src/css/app.scss', 'utf8')

  it('maps the Quasar brand variables to the design tokens', () => {
    expect(appScss).toContain("@import './tokens.css'")
    for (const [quasarVar, token] of [
      ['--q-primary', '--primary'],
      ['--q-negative', '--danger'],
      ['--q-warning', '--attention'],
      ['--q-info', '--info']
    ]) {
      expect(appScss).toContain(`${quasarVar}: var(${token})`)
    }
  })

  it('bundles Manrope Latin and Cyrillic from npm', () => {
    const fonts = readFileSync('src/css/fonts.scss', 'utf8')
    expect(fonts).toContain('node_modules/@fontsource-variable/manrope/files')
    expect(fonts).toContain("manrope('latin'")
    expect(fonts).toContain("manrope('cyrillic'")
    expect(appScss).toContain("@import './fonts.scss'")
  })

  it('loads nothing from a font CDN', () => {
    const sources = ['index.html', 'quasar.config.ts', ...filesUnder('src')]
    for (const file of sources) {
      expect(readFileSync(file, 'utf8'), file).not.toMatch(/fonts\.googleapis|fonts\.gstatic|cdn\.jsdelivr|unpkg\.com|fonts\.bunny/)
    }
  })

  it('shows a focus ring and respects reduced motion', () => {
    expect(appScss).toContain(':focus-visible')
    expect(appScss).toContain('prefers-reduced-motion: reduce')
  })
})

describe('component gallery', () => {
  it('is routed at /admin/dev/components', () => {
    const admin = routes.find((route) => route.path === '/admin')
    expect(admin?.children?.some((child) => child.path === 'dev/components')).toBe(true)
  })

  it('shows every base component', () => {
    const wrapper = mount(ComponentGalleryPage, {
      global: {
        plugins: [createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }), [Quasar, {}]],
        components: { QIcon, QSpinner },
        stubs: { 'q-page': { template: '<main><slot /></main>' } }
      }
    })
    for (const section of ['buttons', 'cards', 'stepper', 'pills', 'money', 'empty', 'mic']) {
      expect(wrapper.find(`[data-test="gallery-${section}"]`).exists(), section).toBe(true)
    }
    expect(wrapper.findAll('.app-button').length).toBeGreaterThanOrEqual(12)
    expect(wrapper.findAll('.qty-stepper')).toHaveLength(6)
    expect(wrapper.find('[data-test="stepper-at-min"] [data-test="decrease"]').classes()).toContain('qty-stepper__btn--remove')
    expect(wrapper.find('[data-test="stepper-at-max"] [data-test="increase"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="card-with-actions"] .app-card__header').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-plain"] .app-card__header').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="gallery-pills"] .status-pill')).toHaveLength(5)
    expect(wrapper.findAll('[data-test="gallery-product-card"] [data-test="product-card"]')).toHaveLength(3)
    expect(wrapper.findAll('.mic')).toHaveLength(4)
    expect(wrapper.text()).toContain('12 000 soʻm')
  })
})
