<script setup lang="ts">
import { RouterView, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ElMessageBox } from 'element-plus'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const menuItems = [
  { index: '/', label: '概览', icon: '📊' },
  { index: '/feeds', label: 'RSS 订阅', icon: '📰' },
  { index: '/platforms', label: '热榜平台', icon: '🔥' },
  { index: '/keywords', label: '关键词', icon: '🔑' },
  { index: '/notification', label: '推送渠道', icon: '🔔' },
  { index: '/ai', label: 'AI 配置', icon: '🤖' },
  { index: '/schedule', label: '报告与调度', icon: '⏰' },
]

async function handleLogout() {
  try {
    await ElMessageBox.confirm('确定要退出登录吗？', '提示', { type: 'warning' })
    auth.logout()
    router.push('/login')
  } catch {
    /* 取消 */
  }
}
</script>

<template>
  <el-container style="height: 100vh">
    <el-aside width="200px" style="background: #304156">
      <div class="aside-header">
        <span class="aside-logo">📡</span>
        <span class="aside-title">TrendRadar</span>
      </div>
      <el-menu
        :default-active="route.path"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409eff"
        router
      >
        <el-menu-item v-for="item in menuItems" :key="item.index" :index="item.index">
          <span>{{ item.icon }}</span>
          <template #title>{{ item.label }}</template>
        </el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header style="background: #fff; border-bottom: 1px solid #e6e6e6; display: flex; align-items: center; justify-content: flex-end">
        <el-button text @click="handleLogout">退出登录</el-button>
      </el-header>
      <el-main style="background: #f5f7fa">
        <RouterView />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.aside-header {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 18px;
  font-weight: 600;
  gap: 8px;
}
.aside-logo {
  font-size: 24px;
}
</style>
