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
  auth: {
    title: 'Staff sign-in',
    username: 'Username',
    password: 'Password',
    submit: 'Sign in',
    signOut: 'Sign out',
    signedInAs: 'Signed in as {username}',
    forbiddenTitle: 'No access to this section',
    forbiddenText: 'Your account has no role for this section. Sign in with another account.',
    goHome: 'Go to home page'
  },
  errors: {
    auth: {
      invalid_credentials: 'Wrong username or password.',
      not_signed_in: 'Sign in to continue.',
      session_expired: 'Your session has ended. Please sign in again.',
      forbidden_role: 'You are not allowed to do this.',
      password_too_short: 'Password must be at least 12 characters.',
      too_many_attempts: 'Too many attempts. Try again in 15 minutes.',
      store_not_configured: 'The store is not set up yet. Contact the administrator.'
    },
    unknown: 'Something went wrong. Please try again.',
    network: 'No internet connection. Check it and try again.',
    internal: 'Server error. Please try again in a moment.',
    not_found: 'Not found.',
    conflict: 'The data has changed. Refresh and try again.',
    forbidden: 'You are not allowed to do this.',
    unauthorized: 'Sign in to continue.',
    validation: { failed: 'Please check the fields.' },
    audit: {
      invalid_cursor: 'The list has changed. Load it again.',
      invalid_date_range: 'The start date is after the end date.'
    },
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
  adminNav: { label: 'Admin menu', home: 'Home', audit: 'Audit log', components: 'Components (dev)' },
  audit: {
    title: 'Audit log',
    filters: 'Filters',
    actor: 'Actor',
    action: 'Action',
    entity: 'Entity',
    dateFrom: 'From',
    dateTo: 'To',
    any: 'Any',
    apply: 'Apply',
    reset: 'Reset',
    time: 'Time',
    impersonator: 'Impersonator',
    summaryColumn: 'Summary',
    system: 'System',
    none: '—',
    empty: 'No entries match these filters.',
    retry: 'Try again',
    loadMore: 'Load more',
    diffTitle: 'Before and after',
    field: 'Field',
    before: 'Before',
    after: 'After',
    noChanges: 'This entry has no before or after data.',
    close: 'Close',
    facetsError: 'Filter choices could not be loaded.',
    kind: { added: 'Added', removed: 'Removed', changed: 'Changed', unchanged: 'Same' },
    summary: {
      login: '{username} signed in',
      logout: 'Signed out',
      loginFailed: {
        unknown_user: 'Failed sign-in: unknown user {username}',
        wrong_password: 'Failed sign-in for {username}: wrong password',
        inactive: 'Failed sign-in for {username}: account disabled',
        other: 'Failed sign-in for {username}'
      },
      subject: '{name}',
      entityId: 'ID {id}'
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
