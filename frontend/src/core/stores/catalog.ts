import { defineStore } from 'pinia'
import { catalogApi, type CatalogApi, type CatalogCategory, type CatalogHome, type ProductCardData, type ProductDetail } from '../api/catalog'
import { errorCodeOf } from '../i18n/errors'

export type CatalogLoadState = 'idle' | 'loading' | 'ready' | 'error'

function apiClient(): CatalogApi {
  return catalogApi()
}

const notFoundCodes = new Set(['catalog.category_not_found', 'catalog.product_not_found'])

export function isNotFoundCode(code: string | null): boolean {
  return code !== null && notFoundCodes.has(code)
}

let categoryToken = 0
let productToken = 0

export const useCatalogStore = defineStore('catalog', {
  state: () => ({
    home: null as CatalogHome | null,
    homeState: 'idle' as CatalogLoadState,
    homeError: null as string | null,
    categoryId: null as string | null,
    category: null as CatalogCategory | null,
    categoryState: 'idle' as CatalogLoadState,
    categoryError: null as string | null,
    products: [] as ProductCardData[],
    nextCursor: null as string | null,
    moreState: 'idle' as CatalogLoadState,
    moreError: null as string | null,
    productId: null as string | null,
    product: null as ProductDetail | null,
    productState: 'idle' as CatalogLoadState,
    productError: null as string | null
  }),
  getters: {
    hasMore: (state) => state.nextCursor !== null
  },
  actions: {
    async loadHome() {
      this.homeState = 'loading'
      this.homeError = null
      try {
        this.home = await apiClient().home()
        this.homeState = 'ready'
      } catch (error) {
        this.home = null
        this.homeError = errorCodeOf(error)
        this.homeState = 'error'
      }
    },
    async loadCategory(id: string) {
      const token = ++categoryToken
      this.categoryId = id
      this.categoryState = 'loading'
      this.categoryError = null
      this.category = null
      this.products = []
      this.nextCursor = null
      this.moreState = 'idle'
      this.moreError = null
      try {
        const [category, page] = await Promise.all([apiClient().category(id), apiClient().products(id)])
        if (token !== categoryToken) return
        this.category = category
        this.products = page.items
        this.nextCursor = page.next_cursor
        this.categoryState = 'ready'
      } catch (error) {
        if (token !== categoryToken) return
        this.categoryError = errorCodeOf(error)
        this.categoryState = 'error'
      }
    },
    async loadMore(): Promise<boolean> {
      const id = this.categoryId
      const cursor = this.nextCursor
      if (!id || !cursor || this.moreState === 'loading') return false
      const token = categoryToken
      this.moreState = 'loading'
      this.moreError = null
      try {
        const page = await apiClient().products(id, cursor)
        if (token !== categoryToken) return false
        this.products = [...this.products, ...page.items]
        this.nextCursor = page.next_cursor
        this.moreState = 'ready'
        return true
      } catch (error) {
        if (token !== categoryToken) return false
        this.moreError = errorCodeOf(error)
        this.moreState = 'error'
        return false
      }
    },
    async loadProduct(id: string) {
      const token = ++productToken
      this.productId = id
      this.productState = 'loading'
      this.productError = null
      this.product = null
      try {
        const { product } = await apiClient().product(id)
        if (token !== productToken) return
        this.product = product
        this.productState = 'ready'
      } catch (error) {
        if (token !== productToken) return
        this.productError = errorCodeOf(error)
        this.productState = 'error'
      }
    }
  }
})
