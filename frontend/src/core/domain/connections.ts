import type { Setting, TelegramStatus } from '../api/types'

export type ConnectionCardId = 'telegram' | 'click' | 'payme' | 'yandex'

export interface ConnectionField {
  key: string
  label: string
  secret: boolean
  required: boolean
}

export interface ConnectionCard {
  id: ConnectionCardId
  icon: string
  flagNote: boolean
  fields: readonly ConnectionField[]
}

export const telegramTokenKey = 'telegram.bot_token'

export const connectionCards: readonly ConnectionCard[] = [
  {
    id: 'telegram',
    icon: 'o_send',
    flagNote: false,
    fields: [{ key: telegramTokenKey, label: 'botToken', secret: true, required: true }]
  },
  {
    id: 'click',
    icon: 'o_credit_card',
    flagNote: true,
    fields: [
      { key: 'payments.click_service_id', label: 'serviceId', secret: false, required: true },
      { key: 'payments.click_merchant_id', label: 'merchantId', secret: false, required: true },
      { key: 'payments.click_merchant_user_id', label: 'merchantUserId', secret: false, required: false },
      { key: 'payments.click_secret_key', label: 'secretKey', secret: true, required: true }
    ]
  },
  {
    id: 'payme',
    icon: 'o_account_balance_wallet',
    flagNote: true,
    fields: [
      { key: 'payments.payme_merchant_id', label: 'merchantId', secret: false, required: true },
      { key: 'payments.payme_login', label: 'login', secret: false, required: false },
      { key: 'payments.payme_secret_key', label: 'secretKey', secret: true, required: true }
    ]
  },
  {
    id: 'yandex',
    icon: 'o_local_shipping',
    flagNote: true,
    fields: [{ key: 'delivery.yandex_token', label: 'token', secret: true, required: true }]
  }
]

export const connectionKeys: readonly string[] = [
  'telegram.bot_token',
  'telegram.bot_username',
  'delivery.yandex_token',
  'payments.click_secret_key',
  'payments.click_service_id',
  'payments.click_merchant_id',
  'payments.click_merchant_user_id',
  'payments.payme_secret_key',
  'payments.payme_merchant_id',
  'payments.payme_login'
]

export function isConnectionKey(key: string): boolean {
  return connectionKeys.includes(key)
}

export function cardOf(id: ConnectionCardId): ConnectionCard {
  return connectionCards.find((card) => card.id === id) ?? connectionCards[0]!
}

export function plainBaseline(setting: Setting | undefined): string {
  if (!setting || setting.secret || setting.value === null || setting.value === undefined) return ''
  return String(setting.value)
}

export function isFieldChanged(field: ConnectionField, setting: Setting | undefined, draft: string): boolean {
  const text = draft.trim()
  if (field.secret) return text !== ''
  return text !== plainBaseline(setting)
}

export function isCardConfigured(card: ConnectionCard, items: readonly Setting[]): boolean {
  return card.fields
    .filter((field) => field.required)
    .every((field) => items.find((item) => item.key === field.key)?.is_set === true)
}

export function cardUsesPlatform(card: ConnectionCard, items: readonly Setting[]): boolean {
  return card.fields.some((field) => items.find((item) => item.key === field.key)?.source === 'environment')
}

export function cardHasShopValues(card: ConnectionCard, items: readonly Setting[]): boolean {
  return card.fields.some((field) => items.find((item) => item.key === field.key)?.source === 'shop')
}

export type TelegramDisplayState = 'ok' | 'pending' | 'error' | 'not_configured'

export function telegramDisplayState(status: TelegramStatus | null, checksLeft: number): TelegramDisplayState | null {
  if (!status) return null
  if (status.webhook === 'not_configured' && checksLeft > 0) return 'pending'
  return status.webhook
}
