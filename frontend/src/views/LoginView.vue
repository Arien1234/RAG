<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '../api'
import { useSession } from '../stores/session'

const router = useRouter()
const session = useSession()
const username = ref('admin')
const password = ref('')
const error = ref('')
const pending = ref(false)

async function submit() {
  error.value = ''
  pending.value = true
  try {
    await session.login(username.value.trim(), password.value)
    await router.push('/')
  } catch (cause) {
    error.value = cause instanceof ApiError ? cause.message : '登录没有完成'
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <div class="login">
    <section class="login-story">
      <span class="mark light" aria-hidden="true"></span>
      <p class="eyebrow light">本地部署 · 可迁到服务器</p>
      <h1>把资料变成可以追问的知识库</h1>
      <p>文档留在这台机器上。提问时先检索原文，再由本地模型回答，并带来源。</p>
      <ol>
        <li>按知识库隔离资料</li>
        <li>上传后能看到解析状态</li>
        <li>回答可以回到页码和段落</li>
      </ol>
    </section>
    <section class="login-panel">
      <form @submit.prevent="submit">
        <h2>进入工作台</h2>
        <label>
          用户名
          <input v-model="username" autocomplete="username" required />
        </label>
        <label>
          密码
          <input v-model="password" type="password" autocomplete="current-password" required />
        </label>
        <p v-if="error" class="form-error">{{ error }}</p>
        <button class="btn" type="submit" :disabled="pending">{{ pending ? '正在进入' : '进入' }}</button>
        <p class="hint">初始账号 admin，密码见 .env 的 ADMIN_PASSWORD（本机默认 123456）</p>
      </form>
    </section>
  </div>
</template>
