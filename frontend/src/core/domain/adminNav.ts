import type { Role } from '../api/types'

export type AdminNavGroup = 'sales' | 'catalog' | 'stock' | 'system'

export interface AdminNavItem {
  name: string
  to: string
  labelKey: string
  icon: string
  roles: readonly Role[]
  group: AdminNavGroup
  devOnly?: boolean
}

export interface AdminNavSection {
  group: AdminNavGroup
  labelKey: string
  items: AdminNavItem[]
}

const adminRoles: readonly Role[] = ['owner', 'admin']

export const adminNavGroups: readonly AdminNavGroup[] = ['sales', 'catalog', 'stock', 'system']

export const adminNav: readonly AdminNavItem[] = [
  { name: 'admin-home', to: '/admin', labelKey: 'adminNav.home', icon: 'o_home', roles: adminRoles, group: 'sales' },
  { name: 'admin-orders', to: '/admin/orders', labelKey: 'adminNav.orders', icon: 'o_receipt_long', roles: adminRoles, group: 'sales' },
  { name: 'admin-payments', to: '/admin/payments', labelKey: 'adminNav.payments', icon: 'o_payments', roles: adminRoles, group: 'sales' },
  { name: 'admin-products', to: '/admin/products', labelKey: 'adminNav.products', icon: 'o_inventory_2', roles: adminRoles, group: 'catalog' },
  { name: 'admin-product-import', to: '/admin/products/import', labelKey: 'adminNav.productImport', icon: 'o_upload_file', roles: adminRoles, group: 'catalog' },
  { name: 'admin-scan', to: '/admin/scan', labelKey: 'adminNav.scan', icon: 'o_qr_code_scanner', roles: adminRoles, group: 'catalog' },
  { name: 'admin-suppliers', to: '/admin/suppliers', labelKey: 'adminNav.suppliers', icon: 'o_local_shipping', roles: adminRoles, group: 'stock' },
  { name: 'admin-stock', to: '/admin/stock', labelKey: 'adminNav.stock', icon: 'o_warehouse', roles: adminRoles, group: 'stock' },
  { name: 'admin-receipts', to: '/admin/receipts', labelKey: 'adminNav.receipts', icon: 'o_move_to_inbox', roles: adminRoles, group: 'stock' },
  { name: 'admin-stock-adjust', to: '/admin/stock/adjust', labelKey: 'adminNav.stockAdjust', icon: 'o_remove_shopping_cart', roles: adminRoles, group: 'stock' },
  { name: 'admin-stocktakes', to: '/admin/stocktakes', labelKey: 'adminNav.stocktakes', icon: 'o_fact_check', roles: adminRoles, group: 'stock' },
  { name: 'admin-reports', to: '/admin/reports', labelKey: 'adminNav.reports', icon: 'o_bar_chart', roles: adminRoles, group: 'sales' },
  { name: 'admin-share', to: '/admin/share', labelKey: 'adminNav.share', icon: 'o_qr_code_2', roles: adminRoles, group: 'sales' },
  { name: 'admin-categories', to: '/admin/categories', labelKey: 'adminNav.categories', icon: 'o_category', roles: adminRoles, group: 'catalog' },
  { name: 'admin-delivery-zones', to: '/admin/delivery-zones', labelKey: 'adminNav.deliveryZones', icon: 'o_map', roles: adminRoles, group: 'system' },
  { name: 'admin-branding', to: '/admin/branding', labelKey: 'adminNav.branding', icon: 'o_palette', roles: adminRoles, group: 'system' },
  { name: 'admin-staff', to: '/admin/staff', labelKey: 'adminNav.staff', icon: 'o_group', roles: adminRoles, group: 'system' },
  { name: 'admin-aliases', to: '/admin/aliases', labelKey: 'adminNav.aliases', icon: 'o_spellcheck', roles: adminRoles, group: 'catalog' },
  { name: 'admin-audit', to: '/admin/audit', labelKey: 'adminNav.audit', icon: 'o_history', roles: adminRoles, group: 'system' },
  { name: 'admin-settings', to: '/admin/settings', labelKey: 'adminNav.settings', icon: 'o_settings', roles: adminRoles, group: 'system' },
  { name: 'admin-connections', to: '/admin/connections', labelKey: 'adminNav.connections', icon: 'o_link', roles: adminRoles, group: 'system' },
  { name: 'admin-flags', to: '/admin/flags', labelKey: 'adminNav.flags', icon: 'o_toggle_on', roles: adminRoles, group: 'system' },
  { name: 'admin-dev', to: '/admin/dev', labelKey: 'adminNav.dev', icon: 'o_construction', roles: adminRoles, group: 'system', devOnly: true },
  {
    name: 'admin-dev-components',
    to: '/admin/dev/components',
    labelKey: 'adminNav.components',
    icon: 'o_widgets',
    roles: adminRoles,
    group: 'system'
  }
]

export function visibleNav(
  userRoles: readonly string[] | null,
  items: readonly AdminNavItem[] = adminNav,
  devAvailable = false
): AdminNavItem[] {
  if (!userRoles) return []
  return items.filter(
    (item) => (devAvailable || !item.devOnly) && item.roles.some((role) => userRoles.includes(role))
  )
}

export function navSections(items: readonly AdminNavItem[]): AdminNavSection[] {
  return adminNavGroups
    .map((group) => ({ group, labelKey: `adminNav.groups.${group}`, items: items.filter((item) => item.group === group) }))
    .filter((section) => section.items.length > 0)
}
