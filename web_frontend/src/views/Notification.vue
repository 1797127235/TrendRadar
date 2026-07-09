<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import api from '@/api'
import { ElMessage } from 'element-plus'

// 每个渠道的字段元信息：label, placeholder, sensitive, multiline(可选)
const CHANNEL_META: Record<string, { label: string; fields: { key: string; label: string; placeholder?: string; sensitive?: boolean; multiline?: boolean }[] }> = {
  feishu: {
    label: '飞书',
    fields: [{ key: 'webhook_url', label: 'Webhook URL', sensitive: true, placeholder: 'https://open.feishu.cn/open-apis/bot/v2/hook/...' }],
  },
  dingtalk: {
    label: '钉钉',
    fields: [{ key: 'webhook_url', label: 'Webhook URL', sensitive: true, placeholder: 'https://oapi.dingtalk.com/robot/send?access_token=...' }],
  },
  wework: {
    label: '企业微信',
    fields: [
      { key: 'webhook_url', label: 'Webhook URL', sensitive: true, placeholder: 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...' },
      { key: 'msg_type', label: '消息类型', placeholder: 'markdown 或 text' },
    ],
  },
  telegram: {
    label: 'Telegram',
    fields: [
      { key: 'bot_token', label: 'Bot Token', sensitive: true, placeholder: '123456:ABC-DEF...' },
      { key: 'chat_id', label: 'Chat ID', placeholder: '你的 Chat ID' },
    ],
  },
  email: {
    label: '邮件',
    fields: [
      { key: 'from', label: '发件邮箱', sensitive: true, placeholder: 'sender@example.com' },
      { key: 'password', label: '密码/授权码', sensitive: true },
      { key: 'to', label: '收件人', placeholder: '多个用逗号分隔' },
      { key: 'smtp_server', label: 'SMTP 服务器', placeholder: '留空自动识别' },
      { key: 'smtp_port', label: 'SMTP 端口', placeholder: '留空自动识别' },
    ],
  },
  ntfy: {
    label: 'ntfy',
    fields: [
      { key: 'server_url', label: '服务器', placeholder: 'https://ntfy.sh' },
      { key: 'topic', label: '主题', placeholder: 'your-topic' },
      { key: 'token', label: '访问令牌', sensitive: true, placeholder: '可选，私有主题用' },
    ],
  },
  bark: {
    label: 'Bark',
    fields: [{ key: 'url', label: '推送 URL', sensitive: true, placeholder: 'https://api.day.app/your_device_key' }],
  },
  slack: {
    label: 'Slack',
    fields: [{ key: 'webhook_url', label: 'Webhook URL', sensitive: true, placeholder: 'https://hooks.slack.com/services/...' }],
  },
  generic_webhook: {
    label: '通用 Webhook',
    fields: [
      { key: 'webhook_url', label: 'Webhook URL', sensitive: true, placeholder: '支持 Discord/Matrix/IFTTT 等' },
      { key: 'payload_template', label: 'JSON 模板', multiline: true, placeholder: '{"content": "{content}"}' },
    ],
  },
}

const enabled = ref(true)
// 表单数据：扁平的 { channel: { field: value } }（值，可双向绑定）
const formValues = reactive<Record<string, Record<string, string>>>({})
// env 覆盖标记：{ channel: { field: { source, env_var } } }
const fieldMeta = reactive<Record<string, Record<string, { source: string; env_var: string | null; sensitive: boolean }>>>({})
const loading = ref(false)
const saving = ref(false)

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/notification')
    enabled.value = data.enabled
    // 清空再填
    for (const k of Object.keys(formValues)) delete formValues[k]
    for (const k of Object.keys(fieldMeta)) delete fieldMeta[k]
    for (const [chName, fields] of Object.entries(data.channels)) {
      formValues[chName] = {}
      fieldMeta[chName] = {}
      for (const [fkey, finfo] of Object.entries(fields as Record<string, any>)) {
        formValues[chName][fkey] = finfo.value ?? ''
        fieldMeta[chName][fkey] = { source: finfo.source, env_var: finfo.env_var, sensitive: finfo.sensitive }
      }
    }
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    await api.put('/notification', { enabled: enabled.value, channels: formValues })
    ElMessage.success('推送渠道配置已保存，下次定时任务生效')
    await load()
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container" v-loading="loading">
    <h2 class="page-title">🔔 推送渠道</h2>

    <el-alert type="warning" :closable="false" style="margin-bottom: 16px">
      标有「环境变量」徽标的字段由 docker/.env 控制，在此修改不会生效；
      敏感字段（token/webhook）回显已掩码，重新填入新值才会覆盖。
    </el-alert>

    <el-card style="margin-bottom: 16px">
      <el-form inline>
        <el-form-item label="启用推送（总开关）">
          <el-switch v-model="enabled" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="save">💾 保存全部渠道配置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-row :gutter="16">
      <el-col :xs="24" :sm="12" v-for="(meta, chName) in CHANNEL_META" :key="chName" style="margin-bottom: 16px">
        <el-card>
          <template #header>
            <span>{{ meta.label }}</span>
          </template>
          <el-form label-width="110px" label-position="left" size="small">
            <el-form-item v-for="f in meta.fields" :key="f.key" :label="f.label">
              <div style="width: 100%">
                <el-input
                  v-if="f.multiline"
                  v-model="formValues[chName][f.key]"
                  type="textarea"
                  :rows="2"
                  :placeholder="f.placeholder"
                />
                <el-input
                  v-else
                  v-model="formValues[chName][f.key]"
                  :placeholder="f.placeholder"
                  :type="f.sensitive ? 'password' : 'text'"
                  show-password
                />
                <div v-if="fieldMeta[chName]?.[f.key]?.source === 'env'" style="margin-top: 2px">
                  <el-tag size="small" type="warning">环境变量 {{ fieldMeta[chName][f.key].env_var }}</el-tag>
                </div>
              </div>
            </el-form-item>
          </el-form>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>
