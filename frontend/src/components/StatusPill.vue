<script setup lang="ts">
defineProps<{ status: 'pending' | 'processing' | 'completed' | 'failed' }>()

const labels = {
  pending: '等待处理',
  processing: '解析中',
  completed: '已完成',
  failed: '失败',
}
</script>

<template>
  <span class="pill" :data-status="status">{{ labels[status] }}</span>
</template>
