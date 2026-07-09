import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/Login.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/views/Layout.vue'),
      children: [
        { path: '', name: 'dashboard', component: () => import('@/views/Dashboard.vue') },
        { path: 'feeds', name: 'feeds', component: () => import('@/views/RssFeeds.vue') },
        { path: 'platforms', name: 'platforms', component: () => import('@/views/Platforms.vue') },
        { path: 'keywords', name: 'keywords', component: () => import('@/views/Keywords.vue') },
        { path: 'notification', name: 'notification', component: () => import('@/views/Notification.vue') },
        { path: 'ai', name: 'ai', component: () => import('@/views/AiConfig.vue') },
        { path: 'schedule', name: 'schedule', component: () => import('@/views/Schedule.vue') },
      ],
    },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.token) {
    return { name: 'login' }
  }
  if (to.name === 'login' && auth.token) {
    return { name: 'dashboard' }
  }
})

export default router
