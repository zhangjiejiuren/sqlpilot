<script setup>
defineProps({
  sessions: { type: Array, default: () => [] },
  activeId: { type: String, default: '' },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

const emit = defineEmits(['select', 'delete', 'new-chat'])

function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <aside class="side-panel history-panel">
    <div class="side-head">
      <span class="side-title">历史会话</span>
      <button class="mini" @click="emit('new-chat')">新对话</button>
    </div>

    <p v-if="error" class="side-error">{{ error }}</p>
    <p v-if="loading" class="side-empty">加载中…</p>
    <p v-else-if="!sessions.length" class="side-empty">还没有历史会话，问一句试试</p>

    <ul v-else class="side-list">
      <li
        v-for="item in sessions"
        :key="item.id"
        class="history-item"
        :class="{ active: item.id === activeId }"
        @click="emit('select', item.id)"
      >
        <span class="history-title">{{ item.title || '未命名会话' }}</span>
        <span class="history-meta">{{ item.turn_count }} 轮 · {{ formatTime(item.created_at) }}</span>
        <button class="history-del" title="删除会话" @click.stop="emit('delete', item.id)">删除</button>
      </li>
    </ul>
  </aside>
</template>
