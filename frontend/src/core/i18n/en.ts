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
