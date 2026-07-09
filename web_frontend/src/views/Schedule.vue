<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import api from '@/api'
import { ElMessage } from 'element-plus'

const loading = ref(false)
const saving = ref(false)
const triggering = ref(false)
const triggerMode = ref('none')

const report = reactive<any>({})
const schedule = reactive<any>({})
const filter = reactive<any>({})
const display = reactive<any>({ region_order: [], regions: {}, standalone: {} })

const REPORT_MODES = [
  { value: 'current', label: '当前榜单（持续在榜的每次都出现）' },
  { value: 'daily', label: '当日汇总（含已推过的）' },
  { value: 'incremental', label: '增量监控（只推新增，零重复）' },
]

const DISPLAY_MODES = [
  { value: 'keyword', label: '按关键词分组' },
  { value: 'platform', label: '按平台分组' },
]

const PRESETS = [
  { value: 'always_on', label: '全天候（有新增即推）' },
  { value: 'morning_evening', label: '全天推送 + 晚间汇总（推荐）' },
  { value: 'office_hours', label: '工作日三段式（到岗/午间/收工）' },
  { value: 'night_owl', label: '午后速览 + 深夜汇总' },
  { value: 'custom', label: '完全自定义（见 timeline.yaml）' },
]

const REGION_LABELS: Record<string, string> = {
  hotlist: '热榜区域',
  new_items: '新增热点区域',
  rss: 'RSS 订阅区域',
  standalone: '独立展示区',
  ai_analysis: 'AI 分析区域',
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/schedule')
    Object.assign(report, data.report)
    Object.assign(schedule, data.schedule)
    Object.assign(filter, data.filter)
    display.region_order = data.display.region_order || []
    display.regions = data.display.regions || {}
    display.standalone = data.display.standalone || {}

    const { data: tm } = await api.get('/system/trigger-mode')
    triggerMode.value = tm.mode
  } finally {
    loading.value = false
  }
}

async function saveReport() {
  saving.value = true
  try {
    await api.put('/schedule/report', report)
    ElMessage.success('报告配置已保存')
  } finally {
    saving.value = false
  }
}

async function saveSchedule() {
  saving.value = true
  try {
    await api.put('/schedule/schedule', schedule)
    ElMessage.success('调度配置已保存')
  } finally {
    saving.value = false
  }
}

async function saveFilter() {
  saving.value = true
  try {
    await api.put('/schedule/filter', filter)
    ElMessage.success('筛选方式已保存')
  } finally {
    saving.value = false
  }
}

async function saveDisplay() {
  saving.value = true
  try {
    await api.put('/schedule/display', display)
    ElMessage.success('显示配置已保存')
  } finally {
    saving.value = false
  }
}

// 显示区域排序：上移/下移
function moveRegion(idx: number, delta: number) {
  const target = idx + delta
  if (target < 0 || target >= display.region_order.length) return
  const arr = display.region_order
  ;[arr[idx], arr[target]] = [arr[target], arr[idx]]
}

async function triggerRun() {
  triggering.value = true
  try {
    const { data } = await api.post('/system/trigger')
    ElMessage.success(data.message || '已触发')
  } finally {
    triggering.value = false
  }
}

// standalone 列表：逗号分隔字符串 <-> 数组
const standalonePlatformsStr = computed({
  get: () => (display.standalone.platforms || []).join(', '),
  set: (v: string) => { display.standalone.platforms = v.split(',').map((s) => s.trim()).filter(Boolean) },
})
const standaloneRssStr = computed({
  get: () => (display.standalone.rss_feeds || []).join(', '),
  set: (v: string) => { display.standalone.rss_feeds = v.split(',').map((s) => s.trim()).filter(Boolean) },
})

onMounted(load)
</script>

<template>
  <div class="page-container" v-loading="loading">
    <h2 class="page-title">⏰ 报告与调度</h2>

    <!-- 手动触发 -->
    <el-card style="margin-bottom: 16px">
      <template #header><span>⚡ 手动操作</span></template>
      <el-button type="primary" :loading="triggering" :disabled="triggerMode === 'none'" @click="triggerRun">
        立即触发一次抓取
      </el-button>
      <span style="margin-left: 12px; font-size: 13px; color: #909399">
        <span v-if="triggerMode === 'docker'">将通过 docker exec 在 trendradar 容器内执行</span>
        <span v-else-if="triggerMode === 'local'">将本地执行 python -m trendradar</span>
        <span v-else>无可用的触发方式（未检测到 trendradar 容器，且不能本地执行）</span>
      </span>
    </el-card>

    <!-- 报告模式 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>📋 报告模式</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveReport">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="推送模式">
          <el-select v-model="report.mode" style="width: 420px">
            <el-option v-for="m in REPORT_MODES" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="分组维度">
          <el-select v-model="report.display_mode" style="width: 200px">
            <el-option v-for="m in DISPLAY_MODES" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="按定义顺序排序">
          <el-switch v-model="report.sort_by_position_first" />
          <span style="margin-left:8px;font-size:12px;color:#909399">仅关键词模式生效</span>
        </el-form-item>
        <el-form-item label="排名高亮阈值">
          <el-input-number v-model="report.rank_threshold" :min="0" />
        </el-form-item>
        <el-form-item label="每关键词上限">
          <el-input-number v-model="report.max_news_per_keyword" :min="0" />
          <span style="margin-left:8px;font-size:12px;color:#909399">0=不限制</span>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 筛选方式 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>🔍 筛选方式</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveFilter">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="筛选方式">
          <el-radio-group v-model="filter.method">
            <el-radio value="keyword">关键词匹配（不耗 token）</el-radio>
            <el-radio value="ai">AI 智能筛选（更灵活，耗 token）</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="按标签优先级排序" v-if="filter.method === 'ai'">
          <el-switch v-model="filter.priority_sort_enabled" />
        </el-form-item>
        <el-alert v-if="filter.method === 'ai'" type="info" :closable="false">
          已选 AI 筛选，请在「AI 配置」页填写兴趣描述并配置模型。
        </el-alert>
      </el-form>
    </el-card>

    <!-- 调度系统 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>⏰ 调度系统</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveSchedule">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="启用调度">
          <el-switch v-model="schedule.enabled" />
          <span style="margin-left:8px;font-size:12px;color:#909399">关闭则每次 cron 都按上面的报告模式推送</span>
        </el-form-item>
        <el-form-item label="预设模板">
          <el-select v-model="schedule.preset" style="width: 360px">
            <el-option v-for="p in PRESETS" :key="p.value" :label="p.label" :value="p.value" />
          </el-select>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 显示区域 -->
    <el-card>
      <template #header>
        <div class="card-header">
          <span>🖥️ 推送内容显示</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveDisplay">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="区域显示顺序">
          <div style="width: 100%">
            <div v-for="(r, idx) in display.region_order" :key="r" class="region-row">
              <el-button-group size="small">
                <el-button :disabled="idx === 0" @click="moveRegion(idx, -1)">↑</el-button>
                <el-button :disabled="idx === display.region_order.length - 1" @click="moveRegion(idx, 1)">↓</el-button>
              </el-button-group>
              <el-tag>{{ REGION_LABELS[r] || r }}</el-tag>
              <el-switch v-model="display.regions[r]" style="margin-left: auto" />
            </div>
          </div>
        </el-form-item>
        <el-form-item label="独立展示-平台">
          <el-input v-model="standalonePlatformsStr" placeholder='平台 ID，逗号分隔，如 zhihu, weibo' style="width: 360px" />
        </el-form-item>
        <el-form-item label="独立展示-RSS">
          <el-input v-model="standaloneRssStr" placeholder="RSS 源 ID，逗号分隔" style="width: 360px" />
        </el-form-item>
        <el-form-item label="每源最多展示">
          <el-input-number v-model="display.standalone.max_items" :min="0" />
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.region-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
</style>
