import type { Setting } from '../src/core/api/types'

export function makeSetting(overrides: Partial<Setting> = {}): Setting {
  return {
    key: 'order.min_total',
    group: 'orders',
    type: 'int',
    label: 'Minimum order (UZS)',
    description: 'Smallest order total accepted',
    default: 0,
    value: 0,
    min: 0,
    max: 10000000,
    options: [],
    secret: false,
    env_var: null,
    read_only: false,
    is_set: true,
    overridden: false,
    scope: 'shop',
    source: 'none',
    hint: null,
    updated_by: null,
    updated_by_username: null,
    updated_at: null,
    ...overrides
  }
}
