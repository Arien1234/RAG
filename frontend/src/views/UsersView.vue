<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, type UserProfile } from '../api'
import AppShell from '../layouts/AppShell.vue'

const users = ref<UserProfile[]>([])
const error = ref('')
const saving = ref(false)
const form = reactive({
  username: '',
  password: '',
  displayName: '',
  role: 'user' as 'admin' | 'user',
})

async function load() {
  users.value = await api<UserProfile[]>('/api/users')
}

async function createUser() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await api('/api/users', {
      method: 'POST',
      body: JSON.stringify(form),
    })
    form.username = ''
    form.password = ''
    form.displayName = ''
    form.role = 'user'
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建用户失败'
  } finally {
    saving.value = false
  }
}

async function toggleActive(user: UserProfile) {
  error.value = ''
  try {
    await api(`/api/users/${user.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ active: !user.active }),
    })
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '更新失败'
  }
}

async function setRole(user: UserProfile, role: 'admin' | 'user') {
  error.value = ''
  try {
    await api(`/api/users/${user.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    })
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '更新失败'
  }
}

onMounted(async () => {
  try {
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '加载用户失败'
  }
})
</script>

<template>
  <AppShell title="用户管理" lede="管理员可创建账号、调整角色与启用状态。知识库仍按所有者隔离。">
    <section class="panel-grid">
      <form class="card-form" @submit.prevent="createUser">
        <h2>新建用户</h2>
        <label>
          用户名
          <input v-model="form.username" required minlength="2" maxlength="64" />
        </label>
        <label>
          显示名
          <input v-model="form.displayName" maxlength="64" />
        </label>
        <label>
          密码
          <input v-model="form.password" type="password" required minlength="6" maxlength="128" />
        </label>
        <label>
          角色
          <select v-model="form.role">
            <option value="user">普通用户</option>
            <option value="admin">管理员</option>
          </select>
        </label>
        <button type="submit" :disabled="saving">创建</button>
      </form>

      <div class="card-list">
        <h2>账号列表</h2>
        <p v-if="error" class="form-error">{{ error }}</p>
        <article v-for="user in users" :key="user.id" class="user-row">
          <div>
            <strong>{{ user.displayName }}</strong>
            <small>{{ user.username }} · {{ user.role }} · {{ user.active ? '启用' : '停用' }}</small>
          </div>
          <div class="user-actions">
            <button type="button" @click="setRole(user, user.role === 'admin' ? 'user' : 'admin')">
              {{ user.role === 'admin' ? '降为用户' : '升为管理员' }}
            </button>
            <button type="button" @click="toggleActive(user)">
              {{ user.active ? '停用' : '启用' }}
            </button>
          </div>
        </article>
      </div>
    </section>
  </AppShell>
</template>
