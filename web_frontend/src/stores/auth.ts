import { defineStore } from 'pinia'
import { ref } from 'vue'
import api from '@/api'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem('trendradar_token'))

  async function login(password: string): Promise<boolean> {
    try {
      const { data } = await api.post('/auth/login', { password })
      token.value = data.token
      localStorage.setItem('trendradar_token', data.token)
      return true
    } catch {
      return false
    }
  }

  function logout() {
    token.value = null
    localStorage.removeItem('trendradar_token')
  }

  return { token, login, logout }
})
