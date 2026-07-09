<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance } from 'element-plus'

interface Feed {
  id: string
  name: string
  url: string
  enabled: boolean
  max_age_days: number | null
}

const feeds = ref<Feed[]>([])
const settings = ref({ enabled: true, freshness_filter: { enabled: true, max_age_days: 3 } })
const loading = ref(false)
const dialogVisible = ref(false)
const editing = ref<Feed | null>(null)
const formRef = ref<FormInstance>()
const form = ref<Feed>({ id: '', name: '', url: '', enabled: true, max_age_days: null })

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/feeds')
    feeds.value = data.feeds
    settings.value.enabled = data.enabled
    settings.value.freshness_filter = data.freshness_filter
  } finally {
    loading.value = false
  }
}

function openAdd() {
  editing.value = null
  form.value = { id: '', name: '', url: '', enabled: true, max_age_days: null }
  dialogVisible.value = true
}

function openEdit(feed: Feed) {
  editing.value = feed
  form.value = { ...feed }
  dialogVisible.value = true
}

async function save() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    try {
      if (editing.value) {
        await api.put(`/feeds/${form.value.id}`, form.value)
        ElMessage.success('已更新')
      } else {
        await api.post('/feeds', form.value)
        ElMessage.success('已添加')
      }
      dialogVisible.value = false
      await load()
    } catch {
      /* 拦截器已提示 */
    }
  })
}

async function remove(feed: Feed) {
  try {
    await ElMessageBox.confirm(`确定删除订阅源「${feed.name}」？`, '提示', { type: 'warning' })
    await api.delete(`/feeds/${feed.id}`)
    ElMessage.success('已删除')
    await load()
  } catch {
    /* 取消 */
  }
}

async function toggleEnabled(feed: Feed) {
  try {
    await api.put(`/feeds/${feed.id}`, { ...feed, enabled: feed.enabled })
  } catch {
    await load()
  }
}

const testing = ref<Record<string, boolean>>({})
async function testFeed(feed: Feed) {
  testing.value[feed.id] = true
  try {
    const { data } = await api.post(`/feeds/${feed.id}/test`)
    if (data.ok) {
      ElMessage.success(`可达 (HTTP ${data.status_code}，${data.length} 字节)`)
    } else {
      ElMessage.error(`不可达：${data.error || `HTTP ${data.status_code}`}`)
    }
  } catch {
    /* 拦截器已提示 */
  } finally {
    testing.value[feed.id] = false
  }
}

async function moveItem(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= feeds.value.length) return
  const ids = feeds.value.map((f) => f.id)
  ;[ids[index], ids[target]] = [ids[target], ids[index]]
  await api.post('/feeds/reorder', { ids })
  await load()
}

async function saveSettings() {
  try {
    await api.put('/feeds/settings', settings.value)
    ElMessage.success('设置已保存')
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container">
    <h2 class="page-title">📰 RSS 订阅源</h2>

    <el-card style="margin-bottom: 16px">
      <template #header><span>RSS 全局设置</span></template>
      <el-form inline>
        <el-form-item label="启用 RSS">
          <el-switch v-model="settings.enabled" />
        </el-form-item>
        <el-form-item label="新鲜度过滤">
          <el-switch v-model="settings.freshness_filter.enabled" />
        </el-form-item>
        <el-form-item label="最大天数">
          <el-input-number v-model="settings.freshness_filter.max_age_days" :min="0" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveSettings">保存设置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-loading="loading">
      <template #header>
        <div class="card-header">
          <span>订阅源列表 ({{ feeds.length }})</span>
          <el-button type="primary" @click="openAdd">+ 添加订阅源</el-button>
        </div>
      </template>

      <el-table :data="feeds" row-key="id">
        <el-table-column label="" width="60">
          <template #default="{ $index }">
            <el-button-group size="small">
              <el-button :icon="'ArrowUp'" :disabled="$index === 0" @click="moveItem($index, -1)" />
              <el-button :icon="'ArrowDown'" :disabled="$index === feeds.length - 1" @click="moveItem($index, 1)" />
            </el-button-group>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="id" label="ID" width="140" />
        <el-table-column prop="url" label="地址" min-width="260" show-overflow-tooltip />
        <el-table-column label="新鲜度" width="90">
          <template #default="{ row }">
            {{ row.max_age_days === null || row.max_age_days === undefined ? '默认' : row.max_age_days + '天' }}
          </template>
        </el-table-column>
        <el-table-column label="启用" width="80">
          <template #default="{ row }">
            <el-switch v-model="row.enabled" @change="toggleEnabled(row)" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="testFeed(row)" :loading="testing[row.id]">测试</el-button>
            <el-button size="small" type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 添加/编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="editing ? '编辑订阅源' : '添加订阅源'"
      width="520px"
    >
      <el-form ref="formRef" :model="form" label-width="100px">
        <el-form-item label="ID" required>
          <el-input v-model="form.id" :disabled="!!editing" placeholder="唯一标识，如 hacker-news" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="显示名称" />
        </el-form-item>
        <el-form-item label="订阅地址" required>
          <el-input v-model="form.url" placeholder="https://example.com/feed.xml" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <el-form-item label="新鲜度天数">
          <el-input-number v-model="form.max_age_days" :min="0" placeholder="留空继承全局" />
          <span style="margin-left: 8px; color: #909399; font-size: 12px">0=不过滤</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>
