import type { RouteRecordRaw } from 'vue-router'

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: () => import('../ui/customer/CustomerLayout.vue'),
    children: [{ path: '', name: 'customer-home', component: () => import('../ui/customer/HomePage.vue') }]
  },
  {
    path: '/staff',
    component: () => import('../ui/staff/StaffLayout.vue'),
    children: [{ path: '', name: 'staff-home', component: () => import('../ui/staff/StaffHomePage.vue') }]
  },
  {
    path: '/admin',
    component: () => import('../ui/admin/AdminLayout.vue'),
    children: [
      { path: '', name: 'admin-home', component: () => import('../ui/admin/AdminHomePage.vue') },
      { path: 'dev/components', name: 'admin-dev-components', component: () => import('../ui/admin/dev/ComponentGalleryPage.vue') }
    ]
  },
  { path: '/:catchAll(.*)*', redirect: '/' }
]
