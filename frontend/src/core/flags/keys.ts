export const flagKeys = [
  'admin.dev_page',
  'auth.sms_otp',
  'pay.click',
  'pay.payme',
  'delivery.yandex_api',
  'voice.auto_propose',
  'voice.app_mic',
  'voice.orders',
  'pos.enabled',
  'orders.enabled'
] as const

export type FlagKey = (typeof flagKeys)[number]

export function isFlagKey(key: string): key is FlagKey {
  return (flagKeys as readonly string[]).includes(key)
}
