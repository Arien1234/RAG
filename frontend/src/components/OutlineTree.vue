<script setup lang="ts">
export interface OutlineNode {
  text: string
  level: number
  page: number | null
  children: OutlineNode[]
}

defineProps<{ nodes: OutlineNode[] }>()
</script>

<template>
  <ul class="outline">
    <li v-for="node in nodes" :key="`${node.level}-${node.text}`">
      <span>{{ node.text }}</span>
      <OutlineTree v-if="node.children.length" :nodes="node.children" />
    </li>
  </ul>
</template>
