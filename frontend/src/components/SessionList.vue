<script setup>
import { onMounted, ref } from 'vue'
import { deleteSession, fetchTurns, listSessions } from '../api'

const emit = defineEmits(['close', 'unauthorized'])

const sessions = ref([])
const turns = ref([])
const activeId = ref('')
const loading = ref(false)
const turnsLoading = ref(false)
const error = ref('')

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

async function load() {
  loading.value = true
  error.value = ''
  try {
    sessions.value = await listSessions()
  } catch (e) {
    if (e.status === 401) {
      emit('unauthorized')
      return
    }
    error.value = e.message || String(e)
  } finally {
    loading.value = false
  }
}

async function openSession(id) {
  if (activeId.value === id && turns.value.length) return
  activeId.value = id
  turns.value = []
  turnsLoading.value = true
  error.value = ''
  try {
    const data = await fetchTurns(id)
    turns.value = data.turns || []
  } catch (e) {
    if (e.status === 401) {
      emit('unauthorized')
      return
    }
    error.value = e.message || String(e)
  } finally {
    turnsLoading.value = false
  }
}

async function remove(id) {
  if (!window.confirm('删除这个会话？相关轮次和执行记录会一起删除。')) return
  error.value = ''
  try {
    await deleteSession(id)
    if (activeId.value === id) {
      activeId.value = ''
      turns.value = []
    }
    await load()
  } catch (e) {
    if (e.status === 401) {
      emit('unauthorized')
      return
    }
    error.value = e.message || String(e)
  }
}

onMounted(load)
</script>

<template>
  <div class="drawer-mask" @click.self="emit('close')">
    <aside class="drawer">
      <header class="drawer-head">
        <div>
          <h2>历史会话</h2>
          <p>点开可回放每一轮的执行过程</p>
        </div>
        <button class="ghost" @click="emit('close')">关闭</button>
      </header>

      <p v-if="error" class="error-bar">{{ error }}</p>

      <div class="drawer-body">
        <ul class="session-list">
          <li v-if="loading" class="drawer-empty">加载中…</li>
          <li v-else-if="!sessions.length" class="drawer-empty">还没有历史会话</li>
          <template v-else>
          <li
            v-for="item in sessions"
            :key="item.id"
            class="session-item"
            :class="{ active: item.id === activeId }"
            @click="openSession(item.id)"
          >
            <div class="session-main">
              <span class="session-title">{{ item.title || '未命名会话' }}</span>
              <span class="session-meta">
                {{ item.turn_count }} 轮 · {{ formatTime(item.created_at) }}
              </span>
            </div>
            <button class="session-del" title="删除会话" @click.stop="remove(item.id)">删除</button>
          </li>
          </template>
        </ul>

        <section class="replay">
          <p v-if="!activeId" class="drawer-empty">选择左侧会话查看回放</p>
          <p v-else-if="turnsLoading" class="drawer-empty">加载回放…</p>
          <p v-else-if="!turns.length" class="drawer-empty">这个会话还没有提问记录</p>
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
      </div>
    </aside>
  </div>
</template>
