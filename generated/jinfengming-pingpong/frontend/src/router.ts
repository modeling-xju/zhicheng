import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { auth, fetchMe, toast } from './store'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { public: true, title: '登录' } },
  { path: '/', redirect: '/dashboard' },
  { path: '/dashboard', name: 'dashboard', component: () => import('./views/DashboardView.vue'), meta: { title: '工作台', public: true } },
  { path: '/colleges', name: 'colleges', component: () => import('./views/CollegesView.vue'), meta: { title: '高校信息', public: true } },
  { path: '/events', name: 'events', component: () => import('./views/EventsView.vue'), meta: { title: '赛事管理', public: true } },
  { path: '/events/:id/registrations', name: 'event-registrations', component: () => import('./views/RegistrationsView.vue'), meta: { title: '报名管理', public: true, event: true } },
  { path: '/registrations', name: 'registrations', component: () => import('./views/RegistrationsView.vue'), meta: { title: '报名管理', public: true } },
  { path: '/results', name: 'results', component: () => import('./views/ResultsView.vue'), meta: { title: '比赛成绩', public: true } },
  { path: '/rankings', name: 'rankings', component: () => import('./views/RankingsView.vue'), meta: { title: '积分排名', public: true } },
  { path: '/announcements', name: 'announcements', component: () => import('./views/AnnouncementsView.vue'), meta: { title: '赛事公告', public: true } },
  { path: '/statistics', name: 'statistics', component: () => import('./views/StatisticsView.vue'), meta: { title: '数据统计', public: true } },
  { path: '/users', name: 'users', component: () => import('./views/UsersView.vue'), meta: { title: '用户管理', requiresAuth: true, roles: ['admin'] } },
  { path: '/point-rules', name: 'point-rules', component: () => import('./views/PointRulesView.vue'), meta: { title: '积分规则', requiresAuth: true, roles: ['admin'] } },
  { path: '/audit-logs', name: 'audit-logs', component: () => import('./views/AuditLogsView.vue'), meta: { title: '审计日志', requiresAuth: true, roles: ['admin'] } },
  { path: '/profile', name: 'profile', component: () => import('./views/ProfileView.vue'), meta: { title: '个人中心', requiresAuth: true } },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  if (!auth.ready) await fetchMe()
  const meta = to.meta as any
  if (meta.requiresAuth && !auth.token) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (meta.roles && !meta.roles.includes(auth.user?.role)) {
    toast('当前账号没有访问该页面的权限', 'err')
    return { path: '/dashboard' }
  }
  return true
})

router.afterEach((to) => {
  const t = (to.meta as any).title
  document.title = t ? `${t} · 球弈` : '球弈 · 高校乒乓球赛事管理系统'
})

export default router
