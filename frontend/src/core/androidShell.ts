export const androidShellUserAgentMarker = 'YetkazAndroid'
export const androidShellHome = '/'
const customerRoutePrefix = 'customer-'

export function isAndroidShell(userAgent: string | undefined): boolean {
  return (userAgent ?? '').includes(androidShellUserAgentMarker)
}

export function currentUserAgent(): string {
  return globalThis.navigator?.userAgent ?? ''
}

export function androidShellAllowsRoute(name: unknown): boolean {
  return typeof name === 'string' && name.startsWith(customerRoutePrefix)
}
