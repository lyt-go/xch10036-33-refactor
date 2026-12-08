import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import DispositionView from '@/views/DispositionView.vue'
import SurveyView from '@/views/SurveyView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dispositions', name: 'dispositions', component: DispositionView },
    { path: '/surveys', name: 'surveys', component: SurveyView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
