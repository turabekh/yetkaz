import type { Messages } from './index'

const en: Messages = {
  app: { name: 'Yetkaz' },
  customer: { title: 'Shop', placeholder: 'The catalogue will be here soon.' },
  staff: { title: 'Staff', placeholder: 'Picking, delivery and checkout will be here.' },
  admin: { title: 'Admin', placeholder: 'Stock, orders and settings will be here.' },
  health: {
    label: 'Server',
    idle: 'Not checked',
    loading: 'Checking',
    ok: 'Up',
    down: 'Down',
    retry: 'Check again',
    summary: '{label}: {state}',
    summaryWithVersion: '{label}: {state} · v{version}'
  },
  money: { unit: 'sum' },
  units: { piece: 'pcs', kg: 'kg', litre: 'l' },
  layout: { title: '{app} · {section}' },
  locale: {
    label: 'Language',
    short: { uz: 'UZ', ru: 'RU', en: 'EN' },
    names: { uz: 'Uzbek', ru: 'Russian', en: 'English' }
  },
  errors: {
    unknown: 'Something went wrong. Please try again.',
    network: 'No internet connection. Check it and try again.',
    internal: 'Server error. Please try again in a moment.',
    not_found: 'Not found.',
    conflict: 'The data has changed. Refresh and try again.',
    forbidden: 'You are not allowed to do this.',
    unauthorized: 'Sign in to continue.',
    validation: { failed: 'Please check the fields.' },
    domain: { error: 'This action could not be completed.' },
    field: {
      invalid: 'Invalid value',
      missing: 'Required',
      string_too_short: 'Too short',
      string_too_long: 'Too long',
      int_parsing: 'Enter a whole number',
      float_parsing: 'Enter a number'
    }
  },
  base: {
    loading: 'Loading',
    qty: { increase: 'Increase', decrease: 'Decrease', remove: 'Remove', value: 'Quantity' },
    mic: {
      idle: 'Hold and speak',
      recording: 'Release to send',
      sending: 'Sending',
      error: 'Could not hear you well. Say it again or type it.',
      cancelHint: 'Slide away to cancel',
      label: 'Voice order'
    }
  },
  gallery: {
    title: 'Components',
    buttons: 'Buttons',
    cards: 'Cards',
    stepper: 'Quantity stepper',
    pills: 'Status pills',
    money: 'Prices',
    empty: 'Empty state',
    mic: 'Microphone',
    primary: 'Primary',
    secondary: 'Secondary',
    quiet: 'Quiet',
    danger: 'Danger',
    large: 'Large',
    disabled: 'Disabled',
    cardTitle: 'Card title',
    cardBody: 'Card text goes here.',
    pillDone: 'In stock',
    pillAttention: 'Running low',
    pillDanger: 'Out of stock',
    pillInfo: 'Being picked',
    pillNeutral: 'New',
    emptyText: 'Your cart is empty for now',
    emptyAction: 'Go to catalogue',
    lastEvent: 'Last event: {event}',
    none: 'none'
  }
}

export default en
