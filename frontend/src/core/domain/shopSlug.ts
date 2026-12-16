export const shopSlugMaxLength = 32
export const ownerPasswordLength = 14
export const ownerPasswordAlphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'

const cyrillic: Record<string, string> = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'yo', ж: 'j', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm',
  н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'x', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'sh', ъ: '',
  ы: 'i', ь: '', э: 'e', ю: 'yu', я: 'ya', ў: 'o', ғ: 'g', қ: 'q', ҳ: 'h', '№': ' '
}

const apostrophes = /[ʻʼ‘’'`´]/g

export function suggestShopSlug(name: string): string {
  const latin = Array.from(name.toLowerCase().replace(apostrophes, ''))
    .map((char) => cyrillic[char] ?? char)
    .join('')
  return latin
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, shopSlugMaxLength)
    .replace(/-+$/g, '')
}

export type RandomIndex = (limit: number) => number

function cryptoIndex(limit: number): number {
  const ceiling = Math.floor(0x100000000 / limit) * limit
  const buffer = new Uint32Array(1)
  let value = ceiling
  while (value >= ceiling) {
    globalThis.crypto.getRandomValues(buffer)
    value = buffer[0] ?? ceiling
  }
  return value % limit
}

export function generateOwnerPassword(randomIndex: RandomIndex = cryptoIndex): string {
  let password = ''
  for (let index = 0; index < ownerPasswordLength; index += 1)
    password += ownerPasswordAlphabet.charAt(randomIndex(ownerPasswordAlphabet.length))
  return password
}

export interface SlugHost {
  slug: string
  default_host: string | null
}

export function shopHostSuffix(shops: readonly SlugHost[]): string | null {
  for (const shop of shops) {
    const prefix = `${shop.slug}.`
    if (shop.default_host && shop.default_host.startsWith(prefix) && shop.default_host.length > prefix.length)
      return shop.default_host.slice(shop.slug.length)
  }
  return null
}

export function shopAddressPreview(slug: string, shops: readonly SlugHost[]): string {
  const suffix = shopHostSuffix(shops)
  return suffix && slug ? `${slug}${suffix}` : slug
}

export function shopUrl(host: string): string {
  return `https://${host}/`
}

export function platformConflictField(code: string | null): 'slug' | 'domains' | null {
  if (code === 'platform.slug_taken') return 'slug'
  if (code === 'platform.host_taken') return 'domains'
  return null
}
