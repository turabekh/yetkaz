import type { Brand } from '../core/api/brand'
import { brandCssVars } from '../core/domain/brand'

function setLink(doc: Document, rel: string, href: string, sizes: string) {
  let link = doc.head.querySelector<HTMLLinkElement>(`link[rel="${rel}"][data-brand]`)
  if (!link) {
    for (const old of doc.head.querySelectorAll(`link[rel="${rel}"]`)) old.remove()
    link = doc.createElement('link')
    link.rel = rel
    link.setAttribute('data-brand', '')
    doc.head.appendChild(link)
  }
  link.setAttribute('sizes', sizes)
  link.href = href
}

export function applyBrandToDocument(doc: Document, brand: Brand, dark = false): void {
  for (const [name, value] of brandCssVars(brand.colors)) doc.documentElement.style.setProperty(name, value)
  let meta = doc.head.querySelector<HTMLMetaElement>('meta[name="theme-color"]')
  if (!meta) {
    meta = doc.createElement('meta')
    meta.name = 'theme-color'
    doc.head.appendChild(meta)
  }
  meta.content = dark ? brand.colors.primary_dark : brand.colors.primary
  if (brand.name) doc.title = brand.name
  if (brand.logo) {
    setLink(doc, 'icon', brand.logo.s64, '64x64')
    setLink(doc, 'apple-touch-icon', brand.logo.s192, '192x192')
  }
}
