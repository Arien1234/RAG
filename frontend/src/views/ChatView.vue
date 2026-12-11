<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import type { ChatMessage } from '../api'
import AppShell from '../layouts/AppShell.vue'
import { renderMarkdown } from '../markdown'
import { useChatStore } from '../stores/chat'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()
const {
  libraries,
  librariesLoaded,
  libraryId,
  conversations,
  conversationId,
  draft,
  managing,
  selectedIds,
  confirmDelete,
  deleting,
  pending,
  displayMessages,
  displayLive,
  displayError,
  activeLibrary,
  stream,
} = storeToRefs(chat)

const thread = ref<HTMLElement | null>(null)
const stickToBottom = ref(true)
const activeId = computed(() => conversationId.value)

function stepsFor(message: ChatMessage) {
  const names = [...new Set(message.sources.map((item) => item.sourceName).filter(Boolean))]
  const found = names.length === 0 ? ['没有搜到相关资料'] : [`搜到 ${names.length} 份`, ...names]
  return ['理解问题', '检索知识库', ...found, '已生成回答']
}

function renderAnswer(content: string) {
  return renderMarkdown(content)
}

function isNearBottom(el: HTMLElement, threshold = 96) {
  return el.scrollHeight - el.scrollTop - el.clientHeight <= threshold
}

function onThreadScroll() {
  const el = thread.value
  if (!el) return
  stickToBottom.value = isNearBottom(el)
}

async function scrollThread(force = false) {
  await nextTick()
  const el = thread.value
  if (!el) return
  if (!force && !stickToBottom.value) return
  el.scrollTo({ top: el.scrollHeight, behavior: force ? 'smooth' : 'auto' })
}

async function newConversation() {
  chat.clearView()
  await router.push(libraryId.value ? `/chat?library=${libraryId.value}` : '/chat')
}

async function selectConversation(id: string) {
  stickToBottom.value = true
  await chat.openConversation(id)
  await router.push(`/chat/${id}`)
  await scrollThread(true)
}

async function send() {
  stickToBottom.value = true
  await chat.send()
  if (chat.conversationId && route.params.id !== chat.conversationId) {
    await router.replace(`/chat/${chat.conversationId}`)
  }
  const box = document.querySelector('.composer textarea') as HTMLTextAreaElement | null
  if (box) box.style.height = 'auto'
  await scrollThread(true)
}

function toggleManage() {
  chat.managing = !chat.managing
  chat.selectedIds = []
  chat.confirmDelete = false
}

function toggleSelected(id: string) {
  chat.selectedIds = chat.selectedIds.includes(id)
    ? chat.selectedIds.filter((item) => item !== id)
    : [...chat.selectedIds, id]
  chat.confirmDelete = false
}

function toggleAll() {
  chat.selectedIds =
    chat.selectedIds.length === conversations.value.length
      ? []
      : conversations.value.map((item) => item.id)
  chat.confirmDelete = false
}

async function removeSelected() {
  const before = conversationId.value
  await chat.removeSelected()
  if (!chat.conversationId && before) {
    await router.replace(libraryId.value ? `/chat?library=${libraryId.value}` : '/chat')
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    if (pending.value) return
    void send()
  }
  if (event.key === 'Escape' && pending.value) {
    event.preventDefault()
    chat.stop()
  }
}

function autoResize(event: Event) {
  const target = event.target as HTMLTextAreaElement
  target.style.height = 'auto'
  target.style.height = `${Math.min(target.scrollHeight, 160)}px`
}

function onLibraryChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  chat.setLibraryId(value)
  void router.replace(value ? `/chat?library=${value}` : '/chat')
}

onMounted(async () => {
  try {
    const queryLibrary = typeof route.query.library === 'string' ? route.query.library : ''
    await chat.loadLibraries(queryLibrary)
    await chat.loadConversations()
    const initial = typeof route.params.id === 'string' ? route.params.id : ''
    if (initial) {
      await chat.openConversation(initial)
    } else if (chat.stream && chat.stream.conversationId) {
      await chat.openConversation(chat.stream.conversationId)
      await router.replace(`/chat/${chat.stream.conversationId}`)
    }
    stickToBottom.value = true
    await scrollThread(true)
  } catch (cause) {
    chat.error = cause instanceof Error ? cause.message : '问答页加载失败'
  }
})

watch(
  () => route.params.id,
  async (id) => {
    if (typeof id === 'string' && id && id !== conversationId.value) {
      stickToBottom.value = true
      await chat.openConversation(id)
      await scrollThread(true)
    }
  },
)

watch(
  () => [displayLive.value?.draft, displayMessages.value.length, pending.value] as const,
  () => {
    void scrollThread(false)
  },
)
</script>

<template>
  <AppShell bare>
    <template #sidebar>
      <label class="side-field">
        知识库
        <select :value="libraryId" @change="onLibraryChange">
          <option v-if="!librariesLoaded && libraries.length === 0" value="" disabled>加载中…</option>
          <option v-else-if="librariesLoaded && libraries.length === 0" value="">还没有知识库</option>
          <option v-for="item in libraries" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <button class="side-new" type="button" :disabled="!libraryId || pending" @click="newConversation">
        新的对话
      </button>
      <p v-if="stream && stream.conversationId !== conversationId" class="side-stream-hint">
        后台仍在生成上一则回答…
      </p>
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
            :class="{
              active: !managing && item.id === activeId,
              picked: managing && selectedIds.includes(item.id),
              streaming: stream?.conversationId === item.id,
            }"
            type="button"
            @click="managing ? toggleSelected(item.id) : selectConversation(item.id)"
          >
            <span v-if="managing" class="check" :class="{ on: selectedIds.includes(item.id) }" aria-hidden="true"></span>
            <span class="conversation-title">{{ item.title }}</span>
            <span v-if="stream?.conversationId === item.id" class="conversation-live">生成中</span>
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
        <p v-if="pending" class="chat-pending">生成中，可点停止；上滑可阅读上文，回到底部会继续跟随</p>
      </header>
      <div class="chat chat-solo">
        <div ref="thread" class="thread" @scroll.passive="onThreadScroll">
          <article v-for="message in displayMessages" :key="message.id" class="bubble" :data-role="message.role">
            <details v-if="message.role === 'assistant'" class="process">
              <summary>检索过程</summary>
              <ol>
                <li v-for="(step, index) in stepsFor(message)" :key="index">{{ step }}</li>
              </ol>
            </details>
            <div
              v-if="message.role === 'assistant'"
              class="answer-body"
              v-html="renderAnswer(message.content)"
            ></div>
            <p v-else>{{ message.content }}</p>
          </article>
          <template v-if="displayLive">
            <ol class="process-live">
              <li v-for="(step, index) in displayLive.steps" :key="index" :class="{ done: step.done }">{{ step.text }}</li>
            </ol>
            <article v-if="displayLive.draft" class="bubble" data-role="assistant" data-streaming="true">
              <div class="answer-body" v-html="renderAnswer(displayLive.draft)"></div>
            </article>
          </template>
        </div>
        <div class="composer-wrap">
          <form class="composer" @submit.prevent="pending ? chat.stop() : send()">
            <textarea
              v-model="draft"
              rows="1"
              placeholder="有什么想问的？"
              :disabled="pending"
              @keydown="onKeydown"
              @input="autoResize"
            ></textarea>
            <button
              v-if="pending"
              class="composer-send composer-stop"
              type="button"
              aria-label="停止生成"
              title="停止生成"
              @click.prevent="chat.stop()"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <rect x="7" y="7" width="10" height="10" rx="1.5" />
              </svg>
            </button>
            <button
              v-else
              class="composer-send"
              type="submit"
              :disabled="!libraryId || !draft.trim()"
              aria-label="发送"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M11 19V7.8l-3.6 3.6L6 10l6-6 6 6-1.4 1.4L13 7.8V19h-2z" />
              </svg>
            </button>
          </form>
          <p v-if="displayError" class="form-error composer-error">{{ displayError }}</p>
        </div>
      </div>
    </section>
  </AppShell>
</template>
