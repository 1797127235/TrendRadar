<script setup lang="ts">
import { ref, onMounted } from 'vue'
import api from '@/api'
import { ElMessage, ElMessageBox } from 'element-plus'

interface Platform {
  id: string
  name: string
  expected_domain: string | null
  enabled: boolean
}

const platforms = ref<Platform[]>([])
const settings = ref({ enabled: true, api_url: '' })
const loading = ref(false)
const dialogVisible = ref(false)
const editing = ref<Platform | null>(null)
const form = ref<Platform>({ id: '', name: '', expected_domain: '', enabled: true })

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/platforms')
    platforms.value = data.sources
    settings.value.enabled = data.enabled
    settings.value.api_url = data.api_url
  } finally {
    loading.value = false
  }
}

function openAdd() {
  editing.value = null
  form.value = { id: '', name: '', expected_domain: '', enabled: true }
  dialogVisible.value = true
}

function openEdit(p: Platform) {
  editing.value = p
  form.value = { ...p }
  dialogVisible.value = true
}

async function save() {
  if (!form.value.id || !form.value.name) {
    ElMessage.warning('ID 和名称不能为空')
    return
  }
  try {
    if (editing.value) {
      await api.put(`/platforms/${form.value.id}`, form.value)
      ElMessage.success('已更新')
    } else {
      await api.post('/platforms', form.value)
      ElMessage.success('已添加')
    }
    dialogVisible.value = false
    await load()
  } catch {
    /* 拦截器已提示 */
  }
}

async function remove(p: Platform) {
  try {
    await ElMessageBox.confirm(`确定删除平台「${p.name}」？`, '提示', { type: 'warning' })
    await api.delete(`/platforms/${p.id}`)
    ElMessage.success('已删除')
    await load()
  } catch {
    /* 取消 */
  }
}

async function toggleEnabled(p: Platform) {
  try {
    await api.put(`/platforms/${p.id}`, { ...p, enabled: p.enabled })
  } catch {
    await load()
  }
}

async function moveItem(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= platforms.value.length) return
  const ids = platforms.value.map((p) => p.id)
  ;[ids[index], ids[target]] = [ids[target], ids[index]]
  await api.post('/platforms/reorder', { ids })
  await load()
}

async function saveSettings() {
  try {
    await api.put('/platforms/settings', settings.value)
    ElMessage.success('设置已保存')
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container">
    <h2 class="page-title">🔥 热榜平台</h2>

    <el-card style="margin-bottom: 16px">
      <template #header><span>平台全局设置</span></template>
      <el-form inline>
        <el-form-item label="启用热榜">
          <el-switch v-model="settings.enabled" />
        </el-form-item>
        <el-form-item label="API 地址">
          <el-input v-model="settings.api_url" placeholder="留空使用默认" style="width: 320px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="saveSettings">保存设置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-loading="loading">
      <template #header>
        <div class="card-header">
          <span>平台列表 ({{ platforms.length }})</span>
          <el-button type="primary" @click="openAdd">+ 添加平台</el-button>
        </div>
      </template>

      <el-table :data="platforms" row-key="id">
        <el-table-column label="" width="60">
          <template #default="{ $index }">
            <el-button-group size="small">
              <el-button :disabled="$index === 0" @click="moveItem($index, -1)">↑</el-button>
              <el-button :disabled="$index === platforms.length - 1" @click="moveItem($index, 1)">↓</el-button>
            </el-button-group>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="id" label="ID" width="180" />
        <el-table-column prop="expected_domain" label="安全域名" min-width="160">
          <template #default="{ row }">{{ row.expected_domain || '—' }}</template>
        </el-table-column>
        <el-table-column label="启用" width="80">
          <template #default="{ row }">
            <el-switch v-model="row.enabled" @change="toggleEnabled(row)" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑平台' : '添加平台'" width="520px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="ID" required>
          <el-input v-model="form.id" :disabled="!!editing" placeholder="来自 newsnow 的平台标识" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="显示名称" />
        </el-form-item>
        <el-form-item label="安全域名">
          <el-input v-model="form.expected_domain" placeholder="如 baidu.com（可选，防链接劫持）" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>
