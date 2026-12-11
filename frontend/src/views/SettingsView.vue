<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import AppShell from '../layouts/AppShell.vue'

interface RuntimeSettings {
  chat_model: string
  embed_model: string
  temperature: number
  num_ctx: number
  keep_alive: string
  chunk_size: number
  chunk_overlap: number
  retrieval_top_k: number
  rerank_top_k: number
}

interface ModelInfo {
  name: string
  size?: number
  modified_at?: string
  roles?: string[]
}

interface RoleStatus {
  role?: string
  wanted: string
  matched?: string | null
  available: boolean
  enabled?: boolean
  message: string
  candidates?: string[]
}

interface VisionStatus extends RoleStatus {
  model: string
}

interface DetectionRoster {
  chat: RoleStatus
  embed: RoleStatus
  vision: VisionStatus
  ollama_reachable: boolean
  installed_count: number
  ollama_error?: string | null
}

interface ModelsResponse {
  models: ModelInfo[]
  current: RuntimeSettings
  vision?: VisionStatus
  detection?: DetectionRoster
}

const loading = ref(true)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const models = ref<ModelInfo[]>([])
const vision = ref<VisionStatus | null>(null)
const detection = ref<DetectionRoster | null>(null)
const form = reactive({
  chatModel: 'qwen3.5:9b',
  temperature: 0.1,
  numCtx: 4096,
  keepAlive: '30m',
  chunkSize: 900,
  chunkOverlap: 120,
  retrievalTopK: 6,
  rerankTopK: 3,
  embedModel: 'bge-m3',
})

const roleLabel: Record<string, string> = {
  chat: '聊天',
  embed: '向量',
  vision: '看图',
  'vision-candidate': '看图候选',
  'embed-candidate': '向量候选',
}

const missingCritical = computed(() => {
  const items: string[] = []
  if (detection.value && !detection.value.ollama_reachable) {
    items.push('无法连接本机 Ollama')
  }
  if (detection.value?.chat && !detection.value.chat.available) {
    items.push(`缺少聊天模型 ${detection.value.chat.wanted}`)
  }
  if (detection.value?.embed && !detection.value.embed.available) {
    items.push(`缺少向量模型 ${detection.value.embed.wanted}`)
  }
  return items
})

function applySettings(settings: RuntimeSettings) {
  form.chatModel = settings.chat_model
  form.temperature = settings.temperature
  form.numCtx = settings.num_ctx
  form.keepAlive = settings.keep_alive
  form.chunkSize = settings.chunk_size
  form.chunkOverlap = settings.chunk_overlap
  form.retrievalTopK = settings.retrieval_top_k
  form.rerankTopK = settings.rerank_top_k
  form.embedModel = settings.embed_model
}

function formatSize(size?: number) {
  if (!size) return ''
  return `${(size / 1024 / 1024 / 1024).toFixed(2)} GB`
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const payload = await api<ModelsResponse>('/api/settings/models')
    models.value = payload.models
    vision.value = payload.vision ?? payload.detection?.vision ?? null
    detection.value = payload.detection ?? null
    applySettings(payload.current)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '读取模型配置失败'
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const saved = await api<RuntimeSettings>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify({
        chatModel: form.chatModel,
        temperature: form.temperature,
        numCtx: form.numCtx,
        keepAlive: form.keepAlive,
        chunkSize: form.chunkSize,
        chunkOverlap: form.chunkOverlap,
        retrievalTopK: form.retrievalTopK,
        rerankTopK: form.rerankTopK,
      }),
    })
    applySettings(saved)
    notice.value = '已保存。新对话立即使用该聊天模型；切片参数在下次上传或重新切分后生效。'
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败'
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <AppShell title="模型与切片" lede="自动识别本机 Ollama 已装模型：聊天、向量、看图各司其职；缺模型会标明，不影响纯文字入库。">
    <template #actions>
      <button class="btn quiet" type="button" :disabled="loading || saving" @click="load">重新识别</button>
      <button class="btn" type="button" :disabled="loading || saving" @click="save">
        {{ saving ? '保存中…' : '保存配置' }}
      </button>
    </template>

    <p v-if="error" class="form-error">{{ error }}</p>
    <p v-if="notice" class="form-ok">{{ notice }}</p>
    <p v-if="loading" class="empty">正在识别本机 Ollama 模型…</p>

    <template v-else>
      <section v-if="missingCritical.length" class="form-warn">
        <strong>关键能力未就绪</strong>
        <ul>
          <li v-for="item in missingCritical" :key="item">{{ item }}</li>
        </ul>
        <p v-if="detection?.ollama_error" class="hint">{{ detection.ollama_error }}</p>
      </section>

      <section class="detect-grid">
        <article class="detect-card" :data-ok="detection?.chat?.available ? '1' : '0'">
          <header>
            <h2>聊天模型</h2>
            <span>{{ detection?.chat?.available ? '已识别' : '未识别' }}</span>
          </header>
          <p class="detect-name">{{ detection?.chat?.matched || detection?.chat?.wanted || form.chatModel }}</p>
          <p class="hint">{{ detection?.chat?.message || '等待识别结果' }}</p>
        </article>
        <article class="detect-card" :data-ok="detection?.embed?.available ? '1' : '0'">
          <header>
            <h2>向量模型</h2>
            <span>{{ detection?.embed?.available ? '已识别' : '未识别' }}</span>
          </header>
          <p class="detect-name">{{ detection?.embed?.matched || detection?.embed?.wanted || form.embedModel }}</p>
          <p class="hint">{{ detection?.embed?.message || '等待识别结果' }}</p>
        </article>
        <article class="detect-card" :data-ok="vision?.available ? '1' : vision?.enabled === false ? '2' : '0'">
          <header>
            <h2>图片理解</h2>
            <span>
              {{
                vision?.enabled === false
                  ? '已关闭'
                  : vision?.available
                    ? '已识别'
                    : '未识别（可跳过）'
              }}
            </span>
          </header>
          <p class="detect-name">{{ vision?.matched || vision?.model || 'qwen2.5vl:7b' }}</p>
          <p class="hint">{{ vision?.message || '等待识别结果' }}</p>
          <p v-if="vision?.candidates?.length" class="hint">
            视觉候选：{{ vision.candidates.join('、') }}
          </p>
        </article>
      </section>

      <section class="settings-grid">
        <div class="panel">
          <div class="panel-title">
            <h2>聊天参数</h2>
          </div>
          <label class="field">
            <span>当前模型</span>
            <input :value="form.chatModel" type="text" readonly />
          </label>
          <label class="field">
            <span>温度 {{ form.temperature }}</span>
            <input v-model.number="form.temperature" type="range" min="0" max="1.5" step="0.05" />
          </label>
          <label class="field">
            <span>上下文窗口 num_ctx</span>
            <input v-model.number="form.numCtx" type="number" min="2048" max="8192" step="1024" />
          </label>
          <label class="field">
            <span>常驻 keep_alive</span>
            <input v-model="form.keepAlive" type="text" placeholder="30m" />
          </label>
          <p class="hint">
            本机锐龙 5800H、约 14GB 内存。聊天固定 qwen3.5:9b；Ollama 桌面 Context 建议 8k。向量模型固定
            {{ form.embedModel }}，避免和已有索引维度不一致。
          </p>
        </div>

        <div class="panel">
          <div class="panel-title">
            <h2>文档切片</h2>
          </div>
          <label class="field">
            <span>目标块长 chunk_size</span>
            <input v-model.number="form.chunkSize" type="number" min="300" max="3000" step="50" />
          </label>
          <label class="field">
            <span>重叠 chunk_overlap</span>
            <input v-model.number="form.chunkOverlap" type="number" min="0" max="800" step="10" />
          </label>
          <label class="field">
            <span>检索 top_k</span>
            <input v-model.number="form.retrievalTopK" type="number" min="3" max="8" />
          </label>
          <label class="field">
            <span>送入模型条数 rerank_top_k</span>
            <input v-model.number="form.rerankTopK" type="number" min="1" max="3" />
          </label>
          <p class="hint">
            先结构分组，长正文可走语义切分，超长再递归字符兜底。改完后对旧资料点「重新切分」。
          </p>
        </div>

        <div class="panel models-panel">
          <div class="panel-title">
            <h2>本机已安装（{{ models.length }}）</h2>
          </div>
          <ul class="model-list">
            <li v-for="item in models" :key="item.name">
              <div>
                <strong>{{ item.name }}</strong>
                <div v-if="item.roles?.length" class="role-tags">
                  <span v-for="role in item.roles" :key="role" class="role-tag">{{ roleLabel[role] || role }}</span>
                </div>
              </div>
              <small v-if="item.size">{{ formatSize(item.size) }}</small>
            </li>
          </ul>
          <p v-if="models.length === 0" class="empty">
            没有读到模型。确认 Ollama 已启动，并执行
            <code>ollama pull qwen3.5:9b</code>、
            <code>ollama pull bge-m3</code>。
          </p>
        </div>
      </section>
    </template>
  </AppShell>
</template>

<style scoped>
.detect-grid {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-bottom: 16px;
}
.detect-card {
  padding: 16px 18px;
  border-radius: 18px;
  border: 1px solid var(--line);
  background: var(--card);
}
.detect-card[data-ok='1'] {
  border-color: #9fcfc9;
  background: #f3faf8;
}
.detect-card[data-ok='0'] {
  border-color: #f0d78c;
  background: #fff8e6;
}
.detect-card[data-ok='2'] {
  border-color: #d9d0c0;
}
.detect-card header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: baseline;
}
.detect-card h2 {
  margin: 0;
  font-size: 15px;
}
.detect-card header span {
  font-size: 12px;
  color: var(--muted);
}
.detect-name {
  margin: 10px 0 6px;
  font-size: 18px;
  font-weight: 600;
  word-break: break-all;
}
.settings-grid {
  display: grid;
  gap: 1.25rem;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
}
.field {
  display: grid;
  gap: 0.4rem;
  margin-top: 1rem;
}
.field span {
  color: #5b6b68;
  font-size: 0.92rem;
}
.hint {
  margin-top: 0.75rem;
  color: #6a7a76;
  font-size: 0.9rem;
  line-height: 1.5;
}
.form-ok {
  color: #0f6e67;
  margin-bottom: 1rem;
}
.form-warn {
  color: #9a6700;
  background: #fff8e6;
  border: 1px solid #f0d78c;
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 1rem;
  line-height: 1.5;
}
.form-warn ul {
  margin: 8px 0 0;
  padding-left: 18px;
}
.model-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.75rem;
}
.model-list li {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  padding-bottom: 0.65rem;
  border-bottom: 1px solid rgb(15 40 36 / 8%);
}
.role-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.role-tag {
  padding: 2px 8px;
  border-radius: 999px;
  background: #e8f3f1;
  color: #0f6e67;
  font-size: 11px;
}
.models-panel {
  grid-column: 1 / -1;
}
@media (max-width: 980px) {
  .detect-grid {
    grid-template-columns: 1fr;
  }
}
</style>
