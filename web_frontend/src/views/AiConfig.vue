<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import api from '@/api'
import { ElMessage } from 'element-plus'

const loading = ref(false)
const saving = ref(false)

// AI 模型
const ai = reactive<Record<string, any>>({})
// AI 分析
const analysis = reactive<Record<string, any>>({})
// AI 翻译
const translation = reactive<Record<string, any>>({})
// AI 筛选
const aiFilter = reactive<Record<string, any>>({})
// 兴趣描述
const interestsContent = ref('')

const MODEL_OPTIONS = [
  'deepseek/deepseek-v4-flash',
  'deepseek/deepseek-v4-pro',
  'openai/gpt-4o',
  'openai/gpt-4o-mini',
  'gemini/gemini-2.5-flash',
  'anthropic/claude-sonnet-4-20250514',
  'ollama/llama3',
]

const ANALYSIS_MODES = [
  { value: 'follow_report', label: '跟随报告模式' },
  { value: 'daily', label: '当日汇总' },
  { value: 'current', label: '当前榜单' },
  { value: 'incremental', label: '增量监控' },
]

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/ai')
    // 扁平化：每个字段提取 value/source
    for (const [k, v] of Object.entries(data.ai)) ai[k] = v
    for (const [k, v] of Object.entries(data.ai_analysis)) analysis[k] = v
    for (const [k, v] of Object.entries(data.ai_translation)) translation[k] = v
    Object.assign(aiFilter, data.ai_filter)

    const { data: idata } = await api.get('/ai/interests')
    interestsContent.value = idata.content || ''
  } finally {
    loading.value = false
  }
}

async function saveModel() {
  saving.value = true
  try {
    const body: Record<string, any> = {}
    for (const k of ['model', 'api_key', 'api_base', 'timeout', 'temperature', 'max_tokens', 'num_retries', 'fallback_models']) {
      if (ai[k]?.value !== undefined) body[k] = ai[k].value
    }
    await api.put('/ai/model', body)
    ElMessage.success('AI 模型配置已保存')
    await load()
  } finally {
    saving.value = false
  }
}

async function saveAnalysis() {
  saving.value = true
  try {
    const body: Record<string, any> = {}
    for (const k of ['enabled', 'language', 'prompt_file', 'mode', 'max_news_for_analysis', 'include_rss', 'include_standalone', 'include_rank_timeline']) {
      if (analysis[k]?.value !== undefined) body[k] = analysis[k].value
    }
    await api.put('/ai/analysis', body)
    ElMessage.success('AI 分析配置已保存')
    await load()
  } finally {
    saving.value = false
  }
}

async function saveTranslation() {
  saving.value = true
  try {
    const body: Record<string, any> = {}
    for (const k of ['enabled', 'language', 'prompt_file', 'batch_size', 'batch_interval']) {
      if (translation[k]?.value !== undefined) body[k] = translation[k].value
    }
    body.scope = {
      hotlist: translation.scope?.hotlist,
      rss: translation.scope?.rss,
      standalone: translation.scope?.standalone,
    }
    await api.put('/ai/translation', body)
    ElMessage.success('AI 翻译配置已保存')
    await load()
  } finally {
    saving.value = false
  }
}

async function saveFilter() {
  saving.value = true
  try {
    await api.put('/ai/filter', { ...aiFilter })
    ElMessage.success('AI 筛选配置已保存')
  } finally {
    saving.value = false
  }
}

async function saveInterests() {
  saving.value = true
  try {
    await api.put('/ai/interests', { content: interestsContent.value })
    ElMessage.success('兴趣描述已保存（仅 filter.method=ai 时生效）')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container" v-loading="loading">
    <h2 class="page-title">🤖 AI 配置</h2>

    <el-alert type="info" :closable="false" style="margin-bottom: 16px">
      AI 模型配置被分析 / 翻译 / 筛选共享，只需配置一次。
      标「环境变量」的字段由 docker/.env 控制（如 AI_API_KEY），在此改不生效。
    </el-alert>

    <!-- AI 模型 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>🧠 AI 模型（共享）</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveModel">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="模型">
          <el-select v-model="ai.model.value" filterable allow-create default-first-option style="width: 360px">
            <el-option v-for="m in MODEL_OPTIONS" :key="m" :label="m" :value="m" />
          </el-select>
          <el-tag v-if="ai.model.source === 'env'" size="small" type="warning" style="margin-left: 8px">环境变量 AI_MODEL</el-tag>
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="ai.api_key.value" type="password" show-password placeholder="sk-..." style="width: 360px" />
          <el-tag v-if="ai.api_key.source === 'env'" size="small" type="warning" style="margin-left: 8px">环境变量 AI_API_KEY</el-tag>
        </el-form-item>
        <el-form-item label="自定义 API 地址">
          <el-input v-model="ai.api_base.value" placeholder="留空使用官方地址（中转站需填 + model 加 openai/ 前缀）" style="width: 480px" />
        </el-form-item>
        <el-form-item label="超时（秒）">
          <el-input-number v-model="ai.timeout.value" :min="10" :max="600" />
        </el-form-item>
        <el-form-item label="采样温度">
          <el-input-number v-model="ai.temperature.value" :min="0" :max="2" :step="0.1" />
        </el-form-item>
        <el-form-item label="最大 token">
          <el-input-number v-model="ai.max_tokens.value" :min="0" :max="32000" />
          <span style="margin-left:8px;font-size:12px;color:#909399">0=不发送此参数</span>
        </el-form-item>
        <el-form-item label="失败重试次数">
          <el-input-number v-model="ai.num_retries.value" :min="0" :max="10" />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- AI 分析 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>📊 AI 分析</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveAnalysis">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="启用 AI 分析">
          <el-switch v-model="analysis.enabled.value" />
          <el-tag v-if="analysis.enabled.source === 'env'" size="small" type="warning" style="margin-left: 8px">环境变量 AI_ANALYSIS_ENABLED</el-tag>
        </el-form-item>
        <el-form-item label="分析语言">
          <el-input v-model="analysis.language.value" placeholder="如 Chinese / English" style="width: 240px" />
        </el-form-item>
        <el-form-item label="分析模式">
          <el-select v-model="analysis.mode.value" style="width: 200px">
            <el-option v-for="m in ANALYSIS_MODES" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="参与分析上限">
          <el-input-number v-model="analysis.max_news_for_analysis.value" :min="1" :max="500" />
          <span style="margin-left:8px;font-size:12px;color:#909399">控制 token 成本的关键项</span>
        </el-form-item>
        <el-form-item label="包含 RSS">
          <el-switch v-model="analysis.include_rss.value" />
        </el-form-item>
        <el-form-item label="纳入独立展示区">
          <el-switch v-model="analysis.include_standalone.value" />
        </el-form-item>
        <el-form-item label="排名时间线详情">
          <el-switch v-model="analysis.include_rank_timeline.value" />
          <span style="margin-left:8px;font-size:12px;color:#909399">开启更准但更耗 token</span>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- AI 翻译 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>🌐 AI 翻译</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveTranslation">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="启用翻译">
          <el-switch v-model="translation.enabled.value" />
        </el-form-item>
        <el-form-item label="目标语言">
          <el-input v-model="translation.language.value" placeholder="如 中文 / English" style="width: 240px" />
        </el-form-item>
        <el-form-item label="翻译范围">
          <el-checkbox v-model="translation.scope.hotlist">热榜</el-checkbox>
          <el-checkbox v-model="translation.scope.rss">RSS</el-checkbox>
          <el-checkbox v-model="translation.scope.standalone">独立展示区</el-checkbox>
        </el-form-item>
        <el-form-item label="批量大小">
          <el-input-number v-model="translation.batch_size.value" :min="1" :max="500" />
        </el-form-item>
        <el-form-item label="批量间隔（秒）">
          <el-input-number v-model="translation.batch_interval.value" :min="0" :max="60" />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- AI 智能筛选 -->
    <el-card style="margin-bottom: 16px">
      <template #header>
        <div class="card-header">
          <span>🎯 AI 智能筛选（仅 filter.method=ai 时生效）</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveFilter">保存</el-button>
        </div>
      </template>
      <el-form label-width="140px">
        <el-form-item label="推送最低分数">
          <el-input-number v-model="aiFilter.min_score" :min="0" :max="1" :step="0.05" />
          <span style="margin-left:8px;font-size:12px;color:#909399">0.0~1.0，越高越严格</span>
        </el-form-item>
        <el-form-item label="重分类阈值">
          <el-input-number v-model="aiFilter.reclassify_threshold" :min="0" :max="1" :step="0.05" />
          <span style="margin-left:8px;font-size:12px;color:#909399">越低越准但越耗 token</span>
        </el-form-item>
        <el-form-item label="批量大小">
          <el-input-number v-model="aiFilter.batch_size" :min="1" :max="1000" />
        </el-form-item>
        <el-form-item label="批量间隔（秒）">
          <el-input-number v-model="aiFilter.batch_interval" :min="0" :max="60" />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 兴趣描述 -->
    <el-card>
      <template #header>
        <div class="card-header">
          <span>📝 AI 兴趣描述（ai_interests.txt）</span>
          <el-button type="primary" size="small" :loading="saving" @click="saveInterests">保存</el-button>
        </div>
      </template>
      <el-alert type="info" :closable="false" style="margin-bottom: 12px">
        用自然语言描述你关注的话题，AI 会自动提取标签并对新闻分类。仅当「报告与调度」页的筛选方式选为 ai 时生效。
      </el-alert>
      <el-input v-model="interestsContent" type="textarea" :rows="12" placeholder="用自然语言写下你关注的方向..." />
    </el-card>
  </div>
</template>
