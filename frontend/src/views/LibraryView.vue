<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api, type KnowledgeBase } from '../api'
import AppShell from '../layouts/AppShell.vue'

const libraries = ref<KnowledgeBase[]>([])
const open = ref(false)
const name = ref('')
const description = ref('')
const error = ref('')
const pending = ref(false)

async function load() {
  libraries.value = await api<KnowledgeBase[]>('/api/knowledge-bases')
}

async function create() {
  error.value = ''
  pending.value = true
  try {
    await api('/api/knowledge-bases', {
      method: 'POST',
      body: JSON.stringify({ name: name.value, description: description.value }),
    })
    name.value = ''
    description.value = ''
    open.value = false
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建失败'
  } finally {
    pending.value = false
  }
}

onMounted(() => {
  void load().catch((cause: unknown) => {
    error.value = cause instanceof Error ? cause.message : '加载失败'
  })
})
</script>

<template>
  <AppShell title="知识库" lede="一个知识库是一组可以一起检索的资料。">
    <template #actions>
      <button class="btn" type="button" @click="open = true">新建知识库</button>
    </template>
    <p v-if="error && !open" class="form-error">{{ error }}</p>
    <section class="cards">
      <RouterLink v-for="item in libraries" :key="item.id" class="library-card" :to="`/libraries/${item.id}`">
        <h2>{{ item.name }}</h2>
        <p>{{ item.description || '还没有简介' }}</p>
        <footer>
          <span>{{ item.documentCount }} 个文件</span>
          <span>{{ item.chunkCount }} 个片段</span>
          <span v-if="item.processingCount">{{ item.processingCount }} 个处理中</span>
        </footer>
      </RouterLink>
      <button v-if="libraries.length === 0" class="library-card ghost" type="button" @click="open = true">
        <h2>建立第一个知识库</h2>
        <p>例如：产品文档、课程资料、项目备忘。</p>
      </button>
    </section>
    <div v-if="open" class="modal" @click.self="open = false">
      <form class="dialog" @submit.prevent="create">
        <h2>新建知识库</h2>
        <label>
          名称
          <input v-model="name" maxlength="80" required placeholder="例如：课程讲义" />
        </label>
        <label>
          简介
          <textarea v-model="description" maxlength="400" rows="3" placeholder="这组资料用来回答什么问题"></textarea>
        </label>
        <p v-if="error" class="form-error">{{ error }}</p>
        <div class="dialog-actions">
          <button class="btn quiet" type="button" @click="open = false">取消</button>
          <button class="btn" type="submit" :disabled="pending">创建</button>
        </div>
      </form>
    </div>
  </AppShell>
</template>
