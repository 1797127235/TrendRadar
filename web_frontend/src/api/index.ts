import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 请求拦截：带 token
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('trendradar_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截：401 跳登录
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const detail = error.response?.data?.detail || error.message
    if (status === 401) {
      localStorage.removeItem('trendradar_token')
      ElMessage.error('登录已过期，请重新登录')
      router.push('/login')
    } else if (status === 503) {
      ElMessage.error(detail || '服务未就绪')
    } else {
      ElMessage.error(typeof detail === 'string' ? detail : '请求失败')
    }
    return Promise.reject(error)
  }
)

export default api
