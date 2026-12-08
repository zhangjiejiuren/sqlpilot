<script setup>
defineProps({
  turns: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['back', 'continue'])

const STAGE = {
  generate: '生成 SQL',
  guard: '安全校验',
  execute: '执行查询',
  attribute: '空结果归因',
}

const STATUS = {
  ok: '成功',
  blocked: '拦截',
  error: '失败',
  empty: '空结果',
}

const CAUSE = {
  no_data: '数据本身为空',
  condition_too_strict: '条件过严',
  other: '无法归因',
}

function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <section class="replay-view">
    <header class="replay-head">
      <div>
        <h2>会话回放</h2>
        <p>按轮次查看问题、每次尝试与最终回答</p>
      </div>
      <div class="replay-actions">
        <button class="ghost" @click="emit('continue')">继续此会话</button>
        <button class="ghost" @click="emit('back')">返回对话</button>
      </div>
    </header>

    <p v-if="loading" class="side-empty">加载回放…</p>
    <p v-else-if="!turns.length" class="side-empty">这个会话还没有提问记录</p>

    <template v-else>
      <article v-for="turn in turns" :key="turn.id" class="turn-card">
        <p class="turn-question">{{ turn.question }}</p>

        <ol class="exec-list">
          <li v-for="(exec, index) in turn.executions" :key="index" class="exec-row">
            <div class="exec-line">
              <span class="exec-badge" :class="exec.status">
                {{ STATUS[exec.status] || exec.status }}
              </span>
              <span class="exec-stage">{{ STAGE[exec.stage] || exec.stage }}</span>
              <span class="exec-attempt">第 {{ exec.attempt }} 次</span>
              <span v-if="exec.row_count != null" class="exec-meta">{{ exec.row_count }} 行</span>
              <span v-if="exec.elapsed_ms != null" class="exec-meta">{{ exec.elapsed_ms }} ms</span>
            </div>
            <pre v-if="exec.sql_text" class="step-sql">{{ exec.sql_text }}</pre>
            <p v-if="exec.error_raw" class="exec-error">
              {{ exec.error_type ? `[${exec.error_type}] ` : '' }}{{ exec.error_raw }}
            </p>
            <p v-if="exec.empty_cause" class="exec-meta">
              归因：{{ CAUSE[exec.empty_cause] || exec.empty_cause }}
              <span v-if="exec.relaxed"> · 放宽后有数据</span>
            </p>
          </li>
        </ol>

        <p v-if="turn.answer" class="turn-answer">{{ turn.answer }}</p>

        <footer class="turn-foot">
          <span v-if="turn.attempts">{{ turn.attempts }} 次尝试</span>
          <span v-if="turn.elapsed_ms">{{ turn.elapsed_ms }} ms</span>
          <span>{{ formatTime(turn.created_at) }}</span>
        </footer>
      </article>
    </template>
  </section>
</template>
