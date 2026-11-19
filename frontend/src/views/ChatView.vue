<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, apiStream, readNdjson, type ChatMessage, type Conversation, type KnowledgeBase, type Source } from '../api'
import AppShell from '../layouts/AppShell.vue'

const route = useRoute()
const router = useRouter()
const libraries = ref<KnowledgeBase[]>([])
const libraryId = ref('')
const conversations = ref<Conversation[]>([])
const messages = ref<ChatMessage[]>([])
const draft = ref('')
const pending = ref(false)
const error = ref('')
const thread = ref<HTMLElement | null>(null)
const conversationId = ref('')
const managing = ref(false)
const selectedIds = ref<string[]>([])
const confirmDelete = ref(false)
const deleting = ref(false)
const live = ref<{ steps: { text: string; done: boolean }[]; sources: Source[] } | null>(null)

const activeId = computed(() => conversationId.value)
const activeLibrary = computed(() => libraries.value.find((item) => item.id === libraryId.value) ?? null)

async function loadLibraries() {
  libraries.value = await api<KnowledgeBase[]>('/api/knowledge-bases')
  const queryLibrary = typeof route.query.library === 'string' ? route.query.library : ''
  libraryId.value = queryLibrary || libraries.value[0]?.id || ''
}

async function loadConversations() {
  if (!libraryId.value) {
    conversations.value = []
    return
  }
  conversations.value = await api<Conversation[]>(`/api/conversations?knowledgeBaseId=${libraryId.value}`)
}

async function openConversation(id: string) {
  const conversation = await api<Conversation & { messages: ChatMessage[] }>(`/api/conversations/${id}`)
  messages.value = conversation.messages
  await nextTick()
  thread.value?.scrollTo({ top: thread.value.scrollHeight })
}

function newConversation() {
  conversationId.value = ''
  messages.value = []
  void router.push(libraryId.value ? `/chat?library=${libraryId.value}` : '/chat')
}

async function ensureConversation() {
  if (conversationId.value) return conversationId.value
  const created = await api<Conversation>('/api/conversations', {
    method: 'POST',
    body: JSON.stringify({ knowledgeBaseId: libraryId.value }),
  })
  conversationId.value = created.id
  await router.replace(`/chat/${created.id}`)
  return created.id
}

async function selectConversation(id: string) {
  conversationId.value = id
  await router.push(`/chat/${id}`)
  await openConversation(id)
}

function noteStep(text: string) {
  if (!live.value) live.value = { steps: [], sources: [] }
  const last = live.value.steps.at(-1)
  if (last?.text === text) return
  for (const step of live.value.steps) step.done = true
  live.value.steps.push({ text, done: false })
  void scrollThread()
}

function stepsFor(message: ChatMessage) {
  const names = [...new Set(message.sources.map((item) => item.sourceName).filter(Boolean))]
  const found = names.length === 0 ? ['没有搜到相关资料'] : [`搜到 ${names.length} 份`, ...names]
  return ['理解问题', '检索知识库', ...found, '已生成回答']
}

async function scrollThread() {
  await nextTick()
  thread.value?.scrollTo({ top: thread.value.scrollHeight, behavior: 'smooth' })
}

async function send() {
  const content = draft.value.trim()
  if (!content || pending.value || !libraryId.value) return
  error.value = ''
  pending.value = true
  draft.value = ''
  live.value = { steps: [{ text: '理解问题', done: false }], sources: [] }
  const tempId = `local-${crypto.randomUUID()}`
  messages.value.push({
    id: tempId,
    role: 'user',
    content,
    sources: [],
    createdAt: new Date().toISOString(),
  })
  await nextTick()
  const box = document.querySelector('.composer textarea') as HTMLTextAreaElement | null
  if (box) box.style.height = 'auto'
  await scrollThread()
  try {
    const id = await ensureConversation()
    const response = await apiStream(`/api/conversations/${id}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    })
    let assistant: ChatMessage | null = null
    let failed = ''
    await readNdjson<{ type: string; text?: string; sources?: Source[]; message?: ChatMessage }>(response, (event) => {
      if (event.type === 'step' && event.text) noteStep(event.text)
      if (event.type === 'sources' && live.value) live.value.sources = event.sources ?? []
      if (event.type === 'message' && event.message?.role === 'user') {
        const index = messages.value.findIndex((item) => item.id === tempId || item.id === event.message?.id)
        if (index >= 0 && event.message) messages.value.splice(index, 1, event.message)
      }
      if (event.type === 'done' && event.message) assistant = event.message
      if (event.type === 'error' && event.message && typeof event.message === 'string') failed = event.message
    })
    if (failed) throw new Error(failed)
    if (!assistant) throw new Error('回答没有生成')
    const finished: ChatMessage = assistant
    messages.value.push(finished)
    live.value = null
    await loadConversations()
    await scrollThread()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '回答没有生成'
    draft.value = content
    live.value = null
    messages.value = messages.value.filter((item) => item.id !== tempId)
  } finally {
    pending.value = false
  }
}

function toggleManage() {
  managing.value = !managing.value
  selectedIds.value = []
  confirmDelete.value = false
}

function toggleSelected(id: string) {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id]
  confirmDelete.value = false
}

function toggleAll() {
  selectedIds.value = selectedIds.value.length === conversations.value.length
    ? []
    : conversations.value.map((item) => item.id)
  confirmDelete.value = false
}

async function removeSelected() {
  if (selectedIds.value.length === 0 || deleting.value) return
  if (!confirmDelete.value) {
    confirmDelete.value = true
    return
  }
  deleting.value = true
  error.value = ''
  const ids = [...selectedIds.value]
  try {
    await api<{ deleted: number; ids: string[] }>('/api/conversations/batch-delete', {
      method: 'POST',
      body: JSON.stringify({ ids }),
    })
    const removedCurrent = ids.includes(conversationId.value)
    selectedIds.value = []
    confirmDelete.value = false
    managing.value = false
    await loadConversations()
    if (removedCurrent) newConversation()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '删除失败'
    confirmDelete.value = false
  } finally {
    deleting.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void send()
  }
}

function autoResize(event: Event) {
  const target = event.target as HTMLTextAreaElement
  target.style.height = 'auto'
  target.style.height = `${Math.min(target.scrollHeight, 160)}px`
}

onMounted(async () => {
  try {
    await loadLibraries()
    await loadConversations()
    const initial = typeof route.params.id === 'string' ? route.params.id : ''
    if (initial) await selectConversation(initial)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '问答页加载失败'
  }
})

watch(libraryId, async (id, previous) => {
  if (!previous || id === previous) {
    await loadConversations()
    return
  }
  conversationId.value = ''
  messages.value = []
  managing.value = false
  selectedIds.value = []
  confirmDelete.value = false
  await router.replace(id ? `/chat?library=${id}` : '/chat')
  await loadConversations()
})
</script>

<template>
  <AppShell bare>
    <template #sidebar>
      <label class="side-field">
        知识库
        <select v-model="libraryId">
          <option v-if="libraries.length === 0" value="">还没有知识库</option>
          <option v-for="item in libraries" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <button class="side-new" type="button" :disabled="!libraryId" @click="newConversation">新的对话</button>
      <div class="side-history">
        <div class="side-history-head">
          <p class="side-label">历史对话</p>
          <button v-if="conversations.length" class="side-manage" type="button" @click="toggleManage">
            {{ managing ? '完成' : '管理' }}
          </button>
        </div>
        <div class="side-history-list">
          <button
            v-for="item in conversations"
            :key="item.id"
            class="conversation"
            :class="{ active: !managing && item.id === activeId, picked: managing && selectedIds.includes(item.id) }"
            type="button"
            @click="managing ? toggleSelected(item.id) : selectConversation(item.id)"
          >
            <span v-if="managing" class="check" :class="{ on: selectedIds.includes(item.id) }" aria-hidden="true"></span>
            <span class="conversation-title">{{ item.title }}</span>
          </button>
          <p v-if="libraryId && conversations.length === 0" class="side-empty">还没有对话</p>
        </div>
        <div v-if="managing" class="side-batch">
          <button class="side-batch-all" type="button" @click="toggleAll">
            {{ selectedIds.length === conversations.length ? '取消全选' : '全选' }}
          </button>
          <button class="side-batch-delete" type="button" :disabled="selectedIds.length === 0 || deleting" @click="removeSelected">
            {{ confirmDelete ? `确认删除 ${selectedIds.length} 条` : `删除${selectedIds.length ? ` ${selectedIds.length}` : ''}` }}
          </button>
        </div>
      </div>
    </template>

    <section class="chat-stage">
      <header class="chat-head">
        <div>
          <p class="eyebrow">问答</p>
          <h1>{{ activeLibrary?.name || '选择知识库' }}</h1>
        </div>
      </header>
      <div class="chat chat-solo">
        <div ref="thread" class="thread">
          <article v-for="message in messages" :key="message.id" class="bubble" :data-role="message.role">
            <details v-if="message.role === 'assistant'" class="process">
              <summary>检索过程</summary>
              <ol>
                <li v-for="(step, index) in stepsFor(message)" :key="index">{{ step }}</li>
              </ol>
            </details>
            <p>{{ message.content }}</p>
          </article>
          <ol v-if="live" class="process-live">
            <li v-for="(step, index) in live.steps" :key="index" :class="{ done: step.done }">{{ step.text }}</li>
          </ol>
        </div>
        <div class="composer-wrap">
          <form class="composer" @submit.prevent="send">
            <textarea
              v-model="draft"
              rows="1"
              placeholder="有什么想问的？"
              @keydown="onKeydown"
              @input="autoResize"
            ></textarea>
            <button
              class="composer-send"
              type="submit"
              :disabled="pending || !libraryId || !draft.trim()"
              aria-label="发送"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M11 19V7.8l-3.6 3.6L6 10l6-6 6 6-1.4 1.4L13 7.8V19h-2z" />
              </svg>
            </button>
          </form>
          <p v-if="error" class="form-error composer-error">{{ error }}</p>
        </div>
      </div>
    </section>
  </AppShell>
</template>
