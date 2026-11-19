<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api, formatWhen, type DashboardData } from '../api'
import StatusPill from '../components/StatusPill.vue'
import AppShell from '../layouts/AppShell.vue'

const data = ref<DashboardData | null>(null)
const error = ref('')

onMounted(async () => {
  try {
    data.value = await api<DashboardData>('/api/dashboard')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '总览加载失败'
  }
})
</script>

<template>
  <AppShell title="今天先看哪些资料" lede="知识库、文件和片段都按当前登录用户隔离。">
    <template #actions>
      <RouterLink class="btn" to="/libraries">管理知识库</RouterLink>
    </template>
    <p v-if="error" class="form-error">{{ error }}</p>
    <section v-if="data" class="metrics">
      <article>
        <span>知识库</span>
        <strong>{{ data.knowledgeBaseCount }}</strong>
      </article>
      <article>
        <span>文档</span>
        <strong>{{ data.documentCount }}</strong>
      </article>
      <article>
        <span>文本片段</span>
        <strong>{{ data.chunkCount }}</strong>
      </article>
    </section>
    <section v-if="data" class="split">
      <div class="panel">
        <div class="panel-title">
          <h2>知识库</h2>
          <RouterLink to="/libraries">全部</RouterLink>
        </div>
        <RouterLink v-for="item in data.knowledgeBases" :key="item.id" class="row-link" :to="`/libraries/${item.id}`">
          <span>
            <strong>{{ item.name }}</strong>
            <small>{{ item.documentCount }} 个文件 · {{ item.chunkCount }} 个片段</small>
          </span>
        </RouterLink>
        <p v-if="data.knowledgeBases.length === 0" class="empty">还没有知识库。先建一个，再放入文档。</p>
      </div>
      <div class="panel">
        <div class="panel-title">
          <h2>最近文件</h2>
        </div>
        <div v-for="item in data.documents" :key="item.id" class="doc-row">
          <div>
            <strong>{{ item.name }}</strong>
            <small>{{ formatWhen(item.createdAt) }} · {{ item.chunkCount }} 个片段</small>
          </div>
          <StatusPill :status="item.status" />
        </div>
        <p v-if="data.documents.length === 0" class="empty">上传完成后，文件会出现在这里。</p>
      </div>
    </section>
  </AppShell>
</template>
