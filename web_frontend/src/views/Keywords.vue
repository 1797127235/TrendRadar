<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import api from '@/api'
import { ElMessage } from 'element-plus'

interface Word {
  type: string
  text: string
  is_regex: boolean
  display: string | null
}
interface Group {
  alias: string | null
  max_count: number
  leading_comments: string[]
  words: Word[]
}

const globalFilters = ref<string[]>([])
const groups = ref<Group[]>([])
const loading = ref(false)
const saving = ref(false)
const activeGroups = ref<number[]>([])

// 全局过滤词的输入态
const gfInputVisible = ref(false)
const gfInputValue = ref('')
const gfInputRef = ref<any>(null)

const WORD_TYPES = [
  { value: 'normal', label: '普通', tag: 'info' },
  { value: 'required', label: '必须 (+)', tag: 'warning' },
  { value: 'filter', label: '排除 (!)', tag: 'danger' },
]

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/keywords')
    globalFilters.value = data.global_filters || []
    groups.value = data.groups || []
    // 默认展开前 5 个
    activeGroups.value = groups.value.slice(0, 5).map((_, i) => i)
  } finally {
    loading.value = false
  }
}

function showGfInput() {
  gfInputVisible.value = true
  gfInputValue.value = ''
  nextTick(() => gfInputRef.value?.focus?.())
}

function confirmGfInput() {
  const v = gfInputValue.value.trim()
  if (v) {
    globalFilters.value.push(v)
  }
  gfInputVisible.value = false
  gfInputValue.value = ''
}

function newGroup() {
  groups.value.push({
    alias: '新词组',
    max_count: 0,
    leading_comments: [],
    words: [{ type: 'normal', text: '', is_regex: false, display: null }],
  })
  activeGroups.value.push(groups.value.length - 1)
}

function newWord(group: Group) {
  group.words.push({ type: 'normal', text: '', is_regex: false, display: null })
}

function removeWord(group: Group, idx: number) {
  group.words.splice(idx, 1)
}

function removeGroup(idx: number) {
  groups.value.splice(idx, 1)
}

async function save() {
  for (const g of groups.value) {
    for (const w of g.words) {
      if (!w.text.trim()) {
        ElMessage.warning('存在空的关键词，请填写或删除')
        return
      }
    }
  }
  saving.value = true
  try {
    await api.put('/keywords', {
      global_filters: globalFilters.value,
      groups: groups.value,
    })
    ElMessage.success('关键词已保存，下次定时任务自动生效')
    await load()
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container">
    <h2 class="page-title">🔑 关键词管理</h2>

    <el-alert type="info" :closable="false" style="margin-bottom: 16px">
      每个词组内的词是"或"关系；保存后下次定时抓取自动生效（无需重启容器）。
    </el-alert>

    <el-card style="margin-bottom: 16px" v-loading="loading">
      <template #header><span>🚫 全局过滤词（包含这些词的新闻会被排除）</span></template>
      <div>
        <el-tag
          v-for="(w, i) in globalFilters"
          :key="i"
          closable
          @close="globalFilters.splice(i, 1)"
          style="margin: 4px"
        >
          {{ w }}
        </el-tag>
        <el-input
          v-if="gfInputVisible"
          ref="gfInputRef"
          v-model="gfInputValue"
          size="small"
          style="width: 160px"
          @keyup.enter="confirmGfInput"
          @blur="confirmGfInput"
        />
        <el-button v-else size="small" @click="showGfInput">+ 添加</el-button>
      </div>
    </el-card>

    <el-card v-loading="loading" style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>词组列表 ({{ groups.length }})</span>
          <div>
            <el-button @click="newGroup">+ 新增词组</el-button>
            <el-button type="primary" :loading="saving" @click="save">💾 保存全部</el-button>
          </div>
        </div>
      </template>

      <el-collapse v-model="activeGroups">
        <el-collapse-item v-for="(g, gi) in groups" :key="gi" :name="gi">
          <template #title>
            <div class="group-title">
              <el-input
                v-model="g.alias"
                size="small"
                placeholder="词组名称"
                style="width: 200px"
                @click.stop
              />
              <el-tag size="small" style="margin-left: 8px">{{ g.words.length }} 词</el-tag>
              <el-button
                size="small"
                type="danger"
                link
                style="margin-left: 12px"
                @click.stop="removeGroup(gi)"
              >
                删除词组
              </el-button>
            </div>
          </template>

          <div class="word-list">
            <div v-for="(w, wi) in g.words" :key="wi" class="word-row">
              <el-select v-model="w.type" size="small" style="width: 110px">
                <el-option v-for="t in WORD_TYPES" :key="t.value" :label="t.label" :value="t.value" />
              </el-select>
              <el-input
                v-model="w.text"
                size="small"
                style="flex: 1"
                :placeholder="w.is_regex ? '正则表达式（不含两侧斜杠）' : '关键词'"
              />
              <el-checkbox v-model="w.is_regex">正则</el-checkbox>
              <el-input
                v-model="w.display"
                size="small"
                style="width: 140px"
                placeholder="显示别名（可选）"
              />
              <el-button size="small" type="danger" link @click="removeWord(g, wi)">✕</el-button>
            </div>
            <el-button size="small" @click="newWord(g)">+ 添加词</el-button>

            <div style="margin-top: 12px">
              <span style="font-size: 13px; color: #606266; margin-right: 8px">最多显示：</span>
              <el-input-number v-model="g.max_count" :min="0" size="small" />
              <span style="font-size: 12px; color: #909399; margin-left: 8px">0 = 不限制</span>
            </div>
          </div>
        </el-collapse-item>
      </el-collapse>
    </el-card>
  </div>
</template>

<style scoped>
.group-title {
  display: flex;
  align-items: center;
}
.word-list {
  padding: 12px 0;
}
.word-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
</style>
