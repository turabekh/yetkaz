export const serviceWorkerBypass: readonly RegExp[] = [/^\/api(\/|$)/, /^\/telegram(\/|$)/, /^\/manifest\.json$/]

export function bypassServerRoutes(options: { navigateFallbackDenylist?: RegExp[] | undefined; globIgnores?: string[] | undefined }): void {
  options.globIgnores = [...(options.globIgnores ?? []), '**/manifest.json']
  options.navigateFallbackDenylist = [...(options.navigateFallbackDenylist ?? []), ...serviceWorkerBypass]
}
