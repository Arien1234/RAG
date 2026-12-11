import { createRouter, createWebHistory } from 'vue-router'
import { useSession } from './stores/session'
import ChatView from './views/ChatView.vue'
import DashboardView from './views/DashboardView.vue'
import LibraryDetailView from './views/LibraryDetailView.vue'
import LibraryView from './views/LibraryView.vue'
import LoginView from './views/LoginView.vue'
import SettingsView from './views/SettingsView.vue'
import UsersView from './views/UsersView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/', component: DashboardView },
    { path: '/libraries', component: LibraryView },
    { path: '/libraries/:id', component: LibraryDetailView },
    { path: '/chat', component: ChatView },
    { path: '/chat/:id', component: ChatView },
    { path: '/settings', component: SettingsView },
    { path: '/users', component: UsersView, meta: { admin: true } },
  ],
})

router.beforeEach(async (to) => {
  const session = useSession()
  if (to.meta.public) {
    if (session.token && to.path === '/login') return '/'
    return true
  }
  if (!session.token) return '/login'
  if (!session.user) {
    try {
      await session.loadProfile()
    } catch {
      session.logout()
      return '/login'
    }
  }
  if (to.meta.admin && session.user?.role !== 'admin') return '/'
  return true
})
