<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { useRouter } from 'vue-router'
import { useChatStore } from '../stores/chat'
import { useSession } from '../stores/session'

withDefaults(
  defineProps<{
    title?: string
    lede?: string
    bare?: boolean
  }>(),
  {
    title: '',
    lede: '',
    bare: false,
  },
)

const session = useSession()
const chat = useChatStore()
const { pending } = storeToRefs(chat)
const router = useRouter()

function logout() {
  session.logout()
  void router.push('/login')
}

function openChat() {
  if (chat.stream?.conversationId) {
    void router.push(`/chat/${chat.stream.conversationId}`)
    return
  }
  void router.push('/chat')
}
</script>

<template>
  <div class="shell" :class="{ 'shell-bare': bare }">
    <aside class="sidebar">
      <router-link class="brand" to="/">
        <span class="mark" aria-hidden="true"></span>
        <span>
          <strong>知页</strong>
          <small>本地知识库</small>
        </span>
      </router-link>
      <nav>
        <router-link to="/">总览</router-link>
        <router-link to="/libraries">知识库</router-link>
        <a
          class="nav-chat"
          :class="{ active: $route.path.startsWith('/chat'), generating: pending }"
          href="/chat"
          @click.prevent="openChat"
        >
          问答
          <span v-if="pending" class="nav-pulse" aria-label="正在生成">生成中</span>
        </a>
        <router-link to="/settings">模型配置</router-link>
        <router-link v-if="session.user?.role === 'admin'" to="/users">用户</router-link>
      </nav>
      <div v-if="$slots.sidebar" class="sidebar-panel">
        <slot name="sidebar" />
      </div>
      <button class="user" type="button" @click="logout">
        <span>{{ session.user?.displayName ?? '用户' }}</span>
        <small>退出</small>
      </button>
    </aside>
    <main class="canvas" :class="{ 'canvas-bare': bare }">
      <header v-if="!bare" class="page-head">
        <div>
          <p class="eyebrow">RAG Knowledge Base</p>
          <h1>{{ title }}</h1>
          <p v-if="lede" class="lede">{{ lede }}</p>
        </div>
        <div class="page-actions">
          <slot name="actions" />
        </div>
      </header>
      <slot />
    </main>
  </div>
</template>
