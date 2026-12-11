<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { api, formatSize, formatWhen, type DocumentPreview, type KnowledgeBaseDetail } from '../api'
import OutlineTree from '../components/OutlineTree.vue'
import StatusPill from '../components/StatusPill.vue'
import AppShell from '../layouts/AppShell.vue'

const route = useRoute()
const library = ref<KnowledgeBaseDetail | null>(null)
const error = ref('')
const openId = ref('')
const preview = ref<DocumentPreview | null>(null)
const previewError = ref('')
const url = ref('')
const dragging = ref(false)
let timer = 0

const busy = computed(() => library.value?.documents.some((item) => item.status === 'pending' || item.status === 'processing') ?? false)

async function load() {
  library.value = await api<KnowledgeBaseDetail>(`/api/knowledge-bases/${route.params.id as string}`)
}

function watchProgress() {
  window.clearInterval(timer)
  timer = window.setInterval(() => {
    if (!busy.value) {
      window.clearInterval(timer)
      return
    }
    void load()
  }, 2000)
}

async function upload(file: File) {
  error.value = ''
  const body = new FormData()
  body.set('file', file)
  try {
    await api(`/api/knowledge-bases/${route.params.id as string}/documents`, { method: 'POST', body })
    await load()
    watchProgress()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '上传失败'
  }
}

async function onFiles(files: FileList | null) {
  const file = files?.item(0)
  if (file) await upload(file)
}

async function addUrl() {
  error.value = ''
  try {
    await api(`/api/knowledge-bases/${route.params.id as string}/urls`, {
      method: 'POST',
      body: JSON.stringify({ url: url.value }),
    })
    url.value = ''
    await load()
    watchProgress()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '网页没有提交成功'
  }
}

async function loadSample() {
  const response = await fetch('/samples/rag-intro.md')
  const blob = await response.blob()
  await upload(new File([blob], 'rag-intro.md', { type: 'text/markdown' }))
}

const kindLabel: Record<string, string> = {
  paragraph: '段落',
  list: '列表',
  table: '表格',
  code: '代码',
}

async function togglePreview(id: string) {
  if (openId.value === id) {
    openId.value = ''
    preview.value = null
    return
  }
  previewError.value = ''
  openId.value = id
  preview.value = null
  try {
    preview.value = await api<DocumentPreview>(`/api/documents/${id}/preview`)
  } catch (cause) {
    previewError.value = cause instanceof Error ? cause.message : '切分内容加载失败'
  }
}

async function rechunk(id: string) {
  error.value = ''
  if (openId.value === id) {
    openId.value = ''
    preview.value = null
  }
  try {
    await api(`/api/documents/${id}/rechunk`, { method: 'POST' })
    await load()
    watchProgress()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '重新切分失败'
  }
}

async function rechunkAll() {
  if (!library.value) return
  const count = library.value.documents.filter((item) => item.status !== 'pending' && item.status !== 'processing').length
  if (!count || !window.confirm(`重新切分这 ${count} 份资料？会按当前规则覆盖旧片段。`)) return
  error.value = ''
  openId.value = ''
  preview.value = null
  try {
    await api(`/api/knowledge-bases/${library.value.id}/rechunk`, { method: 'POST' })
    await load()
    watchProgress()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '重新切分失败'
  }
}

async function removeDocument(id: string) {
  if (!window.confirm('删除这份资料和它的向量？')) return
  await api(`/api/documents/${id}`, { method: 'DELETE' })
  await load()
}

async function removeLibrary() {
  if (!library.value || !window.confirm(`删除知识库「${library.value.name}」？其中的文件和对话也会删除。`)) return
  await api(`/api/knowledge-bases/${library.value.id}`, { method: 'DELETE' })
  location.assign('/libraries')
}

onMounted(async () => {
  try {
    await load()
    if (busy.value) watchProgress()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '知识库加载失败'
  }
})

onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <AppShell v-if="library" :title="library.name" :lede="library.description || '上传文档后，等状态变成已完成再提问。'">
    <template #actions>
      <RouterLink class="btn quiet" :to="`/chat?library=${library.id}`">去提问</RouterLink>
      <button class="btn danger" type="button" @click="removeLibrary">删除</button>
    </template>
    <p v-if="error" class="form-error">{{ error }}</p>
    <section class="ingest">
      <label
        class="drop"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave="dragging = false"
        @drop.prevent="dragging = false; onFiles($event.dataTransfer?.files ?? null)"
      >
        <input type="file" hidden accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.txt,.md,.markdown,.html,.htm,.csv" @change="onFiles(($event.target as HTMLInputElement).files)" />
        <strong>把文件放到这里</strong>
        <span>PDF、Word、TXT、Markdown、CSV、HTML</span>
      </label>
      <form class="url-box" @submit.prevent="addUrl">
        <label>
          或采集一个网页
          <input v-model="url" type="url" placeholder="https://example.com/docs/guide" required />
        </label>
        <ul class="url-tips">
          <li>适合：公开可访问的文章、博客、技术文档、说明页</li>
          <li>要求：http/https，无需登录，页面有可读正文。按标题切分，长章节再按段落和句子切开</li>
          <li>同一网址内容没有变化时不会重复入库</li>
          <li>不适合：Boss 直聘等招聘站、需登录页面、验证码/反爬站点、纯动态列表页、PDF 下载链接</li>
        </ul>
        <button class="btn" type="submit">采集</button>
      </form>
    </section>
    <div class="toolbar">
      <div class="doc-actions">
        <button class="text-button" type="button" @click="loadSample">载入一份示例说明</button>
        <button class="text-button" type="button" :disabled="busy || library.documents.length === 0" @click="rechunkAll">全部重新切分</button>
      </div>
      <span>{{ library.documentCount }} 个文件 · {{ library.chunkCount }} 个片段</span>
    </div>
    <section class="panel">
      <div v-for="item in library.documents" :key="item.id" class="doc-block">
        <div class="doc-row">
          <div>
            <strong>{{ item.name }}</strong>
            <small>
              {{ formatSize(item.size) }} · {{ formatWhen(item.createdAt) }} · {{ item.chunkCount }} 个片段
              <template v-if="item.error"> · {{ item.error }}</template>
            </small>
          </div>
          <div class="doc-actions">
            <button v-if="item.status !== 'pending' && item.status !== 'processing'" class="text-button" type="button" @click="rechunk(item.id)">重新切分</button>
            <button v-if="item.status === 'completed'" class="text-button" type="button" @click="togglePreview(item.id)">
              {{ openId === item.id ? '收起切分' : '查看切分' }}
            </button>
            <StatusPill :status="item.status" />
            <button class="text-button" type="button" @click="removeDocument(item.id)">删除</button>
          </div>
        </div>
        <div v-if="openId === item.id" class="preview">
          <p v-if="previewError" class="form-error">{{ previewError }}</p>
          <p v-else-if="!preview" class="empty">正在读取结构…</p>
          <template v-else>
            <div v-if="preview.web" class="web-meta">
              <strong>{{ preview.web.title || '网页' }}</strong>
              <a :href="preview.web.url" target="_blank" rel="noreferrer">{{ preview.web.url }}</a>
              <small>内容版本 {{ preview.web.contentHash.slice(0, 12) }} · {{ preview.web.crawledAt }}</small>
            </div>
            <div class="preview-stats">
              <span>{{ preview.counts.heading }} 个标题</span>
              <span>{{ preview.counts.paragraph }} 个段落</span>
              <span>{{ preview.counts.table }} 个表格</span>
              <span>{{ preview.counts.page }} 页</span>
              <span>{{ preview.chunks.length }} 个片段</span>
            </div>
            <div class="preview-grid">
              <div>
                <p class="preview-label">结构</p>
                <OutlineTree v-if="preview.outline.length" :nodes="preview.outline" />
                <p v-else class="empty">没有识别出标题，正文按段落切分。</p>
              </div>
              <div>
                <p class="preview-label">切分内容</p>
                <article v-for="chunk in preview.chunks" :key="chunk.index" class="chunk">
                  <small>{{ chunk.section || '无标题' }} · {{ kindLabel[chunk.kind] || '片段' }}<template v-if="chunk.page"> · 第 {{ chunk.page }} 页</template></small>
                  <p>{{ chunk.content }}</p>
                  <p v-if="chunk.links?.length" class="chunk-links">
                    <a v-for="link in chunk.links" :key="link.href" :href="link.href" target="_blank" rel="noreferrer">{{ link.text }}</a>
                  </p>
                </article>
              </div>
            </div>
          </template>
        </div>
      </div>
      <p v-if="library.documents.length === 0" class="empty">这个知识库还是空的。</p>
    </section>
  </AppShell>
</template>
