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
  }
}

export default en
