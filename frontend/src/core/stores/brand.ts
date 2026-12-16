import { defineStore } from 'pinia'
import { brandApi, type Brand, type BrandApi } from '../api/brand'
import { isBrand } from '../domain/brand'

export const brandStorageKey = 'yetkaz.brand'

export type BrandLoadState = 'idle' | 'loading' | 'ready' | 'error'

type BrandStorage = Pick<Storage, 'getItem' | 'setItem'>

function defaultStorage(): BrandStorage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

export function readCachedBrand(storage: BrandStorage | null = defaultStorage()): Brand | null {
  try {
    const raw = storage?.getItem(brandStorageKey)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    return isBrand(parsed) ? parsed : null
  } catch {
    return null
  }
}

function publicPart(brand: Brand): Brand {
  const { name, short_name, tagline_uz, tagline_ru, colors, logo, version } = brand
  return { name, short_name, tagline_uz, tagline_ru, colors, logo, version }
}

export const useBrandStore = defineStore('brand', {
  state: () => ({
    brand: null as Brand | null,
    state: 'idle' as BrandLoadState,
    seq: 0
  }),
  getters: {
    name: (state) => state.brand?.name ?? '',
    shortName: (state) => state.brand?.short_name ?? '',
    logo: (state) => state.brand?.logo ?? null,
    colors: (state) => state.brand?.colors ?? null
  },
  actions: {
    tagline(locale: string): string {
      if (!this.brand) return ''
      return (locale === 'ru' ? this.brand.tagline_ru : this.brand.tagline_uz) || this.brand.tagline_uz || ''
    },
    restore(storage: BrandStorage | null = defaultStorage()) {
      const cached = readCachedBrand(storage)
      if (cached && !this.brand) this.brand = cached
    },
    apply(brand: Brand, storage: BrandStorage | null = defaultStorage()) {
      this.seq += 1
      this.brand = publicPart(brand)
      this.state = 'ready'
      try {
        storage?.setItem(brandStorageKey, JSON.stringify(this.brand))
      } catch {
        return
      }
    },
    async load(client: Pick<BrandApi, 'publicBrand'> = brandApi, storage: BrandStorage | null = defaultStorage()) {
      this.restore(storage)
      const seq = ++this.seq
      this.state = 'loading'
      try {
        const brand = await client.publicBrand()
        if (seq !== this.seq) return
        this.apply(brand, storage)
      } catch {
        if (seq === this.seq) this.state = 'error'
      }
    }
  }
})
