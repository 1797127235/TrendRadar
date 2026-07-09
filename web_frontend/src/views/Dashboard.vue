<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '@/api'

const info = ref<any>({})
const stats = ref<any>({})
const envOverrides = ref<any[]>([])

onMounted(async () => {
  try {
    const [{ data: i }, { data: s }, { data: c }] = await Promise.all([
      api.get('/system/info'),
      api.get('/system/data-stats'),
      api.get('/config'),
    ])
    info.value = i
    stats.value = s
    envOverrides.value = c.env_overrides || []
  } catch {
    /* 错误已由拦截器提示 */
  }
})
</script>

<template>
  <div class="page-container">
    <h2 class="page-title">📊 概览</h2>

    <el-row :gutter="20">
      <el-col :span="8">
        <el-card>
          <template #header><span>版本信息</span></template>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="应用版本">{{ info.app_version }}</el-descriptions-item>
            <el-descriptions-item label="Web UI 版本">{{ info.web_ui_version }}</el-descriptions-item>
            <el-descriptions-item label="Python">{{ info.python_version }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card>
          <template #header><span>数据统计</span></template>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="热榜数据库">{{ stats.news_dbs ?? 0 }}</el-descriptions-item>
            <el-descriptions-item label="RSS 数据库">{{ stats.rss_dbs ?? 0 }}</el-descriptions-item>
            <el-descriptions-item label="HTML 报告">{{ stats.html_reports ?? 0 }}</el-descriptions-item>
            <el-descriptions-item label="TXT 快照">{{ stats.txt_snapshots ?? 0 }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card>
          <template #header><span>环境变量覆盖</span></template>
          <div v-if="envOverrides.length === 0" class="empty-tip">
            没有配置项被环境变量覆盖
          </div>
          <div v-else>
            <el-tag
              v-for="o in envOverrides"
              :key="o.field"
              type="warning"
              style="margin: 2px"
            >
              {{ o.env_var }}
            </el-tag>
            <p class="env-tip">
              这些字段由环境变量（docker/.env）控制，在 Web UI 修改不会生效。
            </p>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top: 20px">
      <template #header><span>快速入口</span></template>
      <el-space wrap>
        <el-button type="primary" @click="$router.push('/feeds')">📰 管理 RSS 订阅</el-button>
        <el-button type="primary" @click="$router.push('/platforms')">🔥 管理热榜平台</el-button>
        <el-button type="primary" @click="$router.push('/keywords')">🔑 管理关键词</el-button>
      </el-space>
    </el-card>
  </div>
</template>

<style scoped>
.empty-tip {
  color: #909399;
  text-align: center;
  padding: 20px 0;
}
.env-tip {
  margin: 12px 0 0 0;
  font-size: 12px;
  color: #909399;
}
</style>
