export interface ShareContent {
  url: string
  title: string
  text: string
}

export interface ShareEnv {
  share?: (data: { url: string; title: string; text: string }) => Promise<void>
  writeText?: (text: string) => Promise<void>
}

export type ShareOutcome = 'shared' | 'copied' | 'cancelled' | 'failed'

export function shopUrl(origin: string): string {
  return `${origin.replace(/\/+$/, '')}/`
}

export function shownUrl(url: string): string {
  return url.replace(/^https?:[/]{2}/, '').replace(/\/+$/, '')
}

export function botUrl(username: string | null | undefined): string | null {
  const name = (username ?? '').trim().replace(/^@/, '')
  return /^[A-Za-z0-9_]{3,64}$/.test(name) ? `https://t.me/${name}` : null
}

export function telegramShareUrl(content: Pick<ShareContent, 'url' | 'text'>): string {
  return `https://t.me/share/url?url=${encodeURIComponent(content.url)}&text=${encodeURIComponent(content.text)}`
}

export function browserShareEnv(): ShareEnv {
  const nav = typeof navigator === 'undefined' ? undefined : navigator
  const env: ShareEnv = {}
  if (nav && typeof nav.share === 'function') env.share = (data) => nav.share(data)
  if (nav?.clipboard && typeof nav.clipboard.writeText === 'function') env.writeText = (text) => nav.clipboard.writeText(text)
  return env
}

export async function copyText(text: string, env: ShareEnv = browserShareEnv()): Promise<boolean> {
  if (!env.writeText) return false
  try {
    await env.writeText(text)
    return true
  } catch {
    return false
  }
}

export async function shareContent(content: ShareContent, env: ShareEnv = browserShareEnv()): Promise<ShareOutcome> {
  if (env.share) {
    try {
      await env.share({ url: content.url, title: content.title, text: content.text })
      return 'shared'
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') return 'cancelled'
    }
  }
  return (await copyText(content.url, env)) ? 'copied' : 'failed'
}
