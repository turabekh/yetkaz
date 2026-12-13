export const serviceWorkerBypass: readonly RegExp[] = [/^\/api(\/|$)/, /^\/telegram(\/|$)/]

export function bypassServerRoutes(options: { navigateFallbackDenylist?: RegExp[] | undefined }): void {
  options.navigateFallbackDenylist = [...(options.navigateFallbackDenylist ?? []), ...serviceWorkerBypass]
}
