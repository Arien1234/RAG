import { defineStore } from 'pinia'
import { api, type UserProfile } from '../api'

export const useSession = defineStore('session', {
  state: () => ({
    token: localStorage.getItem('rag.token') ?? '',
    user: null as UserProfile | null,
  }),
  actions: {
    async login(username: string, password: string) {
      const result = await api<{ accessToken: string; user: UserProfile }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      })
      this.token = result.accessToken
      this.user = result.user
      localStorage.setItem('rag.token', result.accessToken)
    },
    async loadProfile() {
      if (!this.token) return
      this.user = await api<UserProfile>('/api/auth/me')
    },
    logout() {
      this.token = ''
      this.user = null
      localStorage.removeItem('rag.token')
    },
  },
})
