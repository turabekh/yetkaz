import uz from './uz'
import ru from './ru'
import en from './en'

export type Messages = typeof uz

export const locales = ['uz', 'ru', 'en'] as const
export type Locale = (typeof locales)[number]

export const defaultLocale: Locale = 'uz'
export const fallbackLocale: Locale = 'ru'

export const messages: Record<Locale, Messages> = { uz, ru, en }
