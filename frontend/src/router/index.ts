import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WaitlistView from '@/views/WaitlistView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/migration_waitlist', name: 'migration_waitlist', component: WaitlistView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
