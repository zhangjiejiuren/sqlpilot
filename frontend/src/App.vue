<script setup>
import { nextTick, onMounted, reactive, ref } from 'vue'
import {
  MOCK,
  askStream,
  deleteSession,
  fetchMe,
  fetchSchema,
  fetchTurns,
  listSessions,
  logoutRequest,
} from './api'
import { clearToken, getToken, setCachedUser } from './auth'
import HistoryPanel from './components/HistoryPanel.vue'
import LoginPanel from './components/LoginPanel.vue'
import ProcessTimeline from './components/ProcessTimeline.vue'
import ResultTable from './components/ResultTable.vue'
import SchemaPanel from './components/SchemaPanel.vue'
import SessionList from './components/SessionList.vue'
import TurnReplay from './components/TurnReplay.vue'

const CAUSE = {
  no_data: '数据本身为空',
  condition_too_strict: '条件过严',
  other: '无法归因',
}

// 回放里的 Execution → ProcessTimeline 的 step
const STAGE_LABEL = {
  generate: '生成 SQL',
  guard: '安全校验',
  execute: '执行查询',
  attribute: '空结果归因',
}

const STATUS_MAP = {
  ok: 'done',
  blocked: 'error',
  error: 'error',
  empty: 'done',
}

const user = ref(null)
const showHistory = ref(false)
const booting = ref(true)
const sessionId = ref(getSessionId())
const turns = ref([])
const input = ref('')
const running = ref(false)
const error = ref('')
const scroller = ref(null)

const view = ref('chat')
const history = ref([])
const historyLoading = ref(false)
const historyError = ref('')
const activeSessionId = ref('')
const replayTurns = ref([])
const replayLoading = ref(false)
const schema = ref({ role: '', tables: [] })
const schemaError = ref('')

const suggestions = [
  '上个月下单超过 3 次但没有复购的用户有多少',
  '最近 30 天各品类的退款率是多少',
  '本月客单价最高的 5 个城市',
  '近半年新增用户的首单转化率',
]

function getSessionId() {
  const key = 'sqlpilot_session_id'
  const saved = localStorage.getItem(key)
  if (saved) return saved
  const id = crypto.randomUUID()
  localStorage.setItem(key, id)
  return id
}

function newChat() {
  if (running.value) return
  const id = crypto.randomUUID()
  localStorage.setItem('sqlpilot_session_id', id)
  sessionId.value = id
  turns.value = []
  error.value = ''
  activeSessionId.value = ''
  view.value = 'chat'
}

async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    history.value = await listSessions()
  } catch (e) {
    if (e.status === 401) return onLogout()
    historyError.value = e.message || String(e)
  } finally {
    historyLoading.value = false
  }
}

async function loadSchema() {
  schemaError.value = ''
  try {
    schema.value = await fetchSchema()
  } catch (e) {
    if (e.status === 401) return onLogout()
    schemaError.value = e.message || String(e)
  }
}

async function openSession(id) {
  view.value = 'replay'
  activeSessionId.value = id
  replayTurns.value = []
  replayLoading.value = true
  historyError.value = ''
  try {
    const data = await fetchTurns(id)
    replayTurns.value = data.turns || []
  } catch (e) {
    if (e.status === 401) return onLogout()
    historyError.value = e.message || String(e)
  } finally {
    replayLoading.value = false
  }
}

async function removeSession(id) {
  if (running.value) return
  if (!window.confirm('删除这个会话？相关轮次和执行记录会一起删除。')) return
  try {
    await deleteSession(id)
    if (activeSessionId.value === id) backToChat()
    await loadHistory()
  } catch (e) {
    if (e.status === 401) return onLogout()
    historyError.value = e.message || String(e)
  }
}

function backToChat() {
  view.value = 'chat'
  activeSessionId.value = ''
  replayTurns.value = []
}

// 历史轮次只有执行记录，没有结果行；转成聊天流时 result 留空并标记 historical
function replayTurnToChat(turn) {
  const steps = (turn.executions || []).map((exec, index) => {
    const detail = []
    if (exec.row_count != null) detail.push(`${exec.row_count} 行`)
    if (exec.elapsed_ms != null) detail.push(`${exec.elapsed_ms} ms`)
    return {
      key: `exec-${index}`,
      label: `${STAGE_LABEL[exec.stage] || exec.stage} · 第 ${exec.attempt} 次`,
      status: STATUS_MAP[exec.status] || 'done',
      detail: exec.error_raw || detail.join(' · '),
      sql: exec.sql_text || '',
    }
  })
  return reactive({
    question: turn.question,
    steps,
    result: null,
    answer: turn.answer || '',
    meta: {
      attempts: turn.attempts || null,
      elapsed: turn.elapsed_ms || null,
    },
    historical: true,
  })
}

// 复用该会话的 session_id 继续提问，后端会追加到同一个 ChatSession
function continueSession(id) {
  if (running.value || !id) return
  sessionId.value = id
  localStorage.setItem('sqlpilot_session_id', id)
  turns.value = replayTurns.value.map(replayTurnToChat)
  activeSessionId.value = id
  error.value = ''
  view.value = 'chat'
  scrollToBottom()
}

// 刷新后：有 token 就用 /auth/me 恢复身份，失败则回登录页
onMounted(async () => {
  if (!getToken()) {
    booting.value = false
    return
  }
  try {
    user.value = await fetchMe()
    setCachedUser(user.value)
    await Promise.all([loadHistory(), loadSchema()])
  } catch {
    clearToken()
    user.value = null
  } finally {
    booting.value = false
  }
})

function handleLogin(nextUser) {
  user.value = nextUser
  setCachedUser(nextUser)
  error.value = ''
  loadHistory()
  loadSchema()
}

async function onLogout() {
  await logoutRequest()
  clearToken()
  user.value = null
  turns.value = []
  error.value = ''
  history.value = []
  schema.value = { role: '', tables: [] }
  showHistory.value = false
  backToChat()
  // 换账号必须换会话 id，否则新问题会写进上一个账号的会话
  sessionId.value = crypto.randomUUID()
  localStorage.setItem('sqlpilot_session_id', sessionId.value)
}

function pushStep(turn, key, label, extra = {}) {
  const step = { key, label, status: 'running', detail: '', sql: '', ...extra }
  turn.steps.push(step)
  return step
}

function lastByKey(turn, key) {
  for (let i = turn.steps.length - 1; i >= 0; i -= 1) {
    if (turn.steps[i].key === key) return turn.steps[i]
  }
  return null
}

function start(turn, key, label) {
  pushStep(turn, key, label)
}

function finish(turn, key, patch = {}) {
  const step = lastByKey(turn, key)
  if (!step) return
  step.status = 'done'
  Object.assign(step, patch)
}

function fail(turn, key, detail) {
  const step = lastByKey(turn, key)
  if (!step) return
  step.status = 'error'
  step.detail = detail
}

// 后端可能返回数组行，也可能返回对象行，统一成「列 + 数组行」
function toResult(evt) {
  let columns = evt.columns || []
  let rows = evt.rows || []
  if (rows.length && !Array.isArray(rows[0])) {
    if (!columns.length) columns = Object.keys(rows[0])
    rows = rows.map((row) => columns.map((col) => row[col]))
  }
  return { columns, rows, truncated: Boolean(evt.truncated) }
}

function apply(turn, evt) {
  switch (evt.event) {
    case 'schema_recalled': {
      finish(turn, 'plan')
      pushStep(turn, 'schema', '检索表结构', {
        status: 'done',
        detail: `${(evt.tables || []).join(' / ')}${evt.columns ? ` · ${evt.columns} 个字段` : ''}`,
      })
      start(turn, 'generate', '生成 SQL')
      break
    }
    case 'sql_generated': {
      const step = lastByKey(turn, 'generate')
      if (step && step.status === 'running') {
        step.status = 'done'
        step.sql = evt.sql || ''
      } else {
        pushStep(turn, 'generate', `重写 SQL · 第 ${evt.attempt || 2} 次`, {
          status: 'done',
          sql: evt.sql || '',
        })
      }
      start(turn, 'validate', '安全校验')
      break
    }
    case 'sql_validated': {
      if (evt.passed === false) {
        fail(turn, 'validate', evt.reason || '未通过校验，已拦截')
        start(turn, 'generate', '按校验意见重写')
      } else {
        finish(turn, 'validate', {
          detail: evt.limit_applied ? '通过：单条只读 SELECT，已补 LIMIT' : '通过：单条只读 SELECT',
        })
        start(turn, 'execute', '执行查询')
      }
      break
    }
    case 'sql_failed': {
      fail(turn, 'execute', evt.error_raw || '执行失败')
      start(turn, 'generate', `回喂错误重写 · 第 ${(evt.attempt || 1) + 1} 次`)
      break
    }
    case 'sql_executed': {
      turn.result = toResult(evt)
      finish(turn, 'execute', {
        detail: `${turn.result.rows.length} 行${evt.elapsed_ms != null ? ` · ${evt.elapsed_ms} ms` : ''}`,
      })
      const empty = turn.result.rows.length === 0
      start(turn, empty ? 'attribute' : 'explain', empty ? '空结果归因' : '生成结论')
      break
    }
    case 'empty_attributed': {
      finish(turn, 'attribute', {
        detail: `${CAUSE[evt.cause] || evt.cause || '已完成归因'}${evt.detail ? `：${evt.detail}` : ''}`,
        warn: Boolean(evt.relaxed),
      })
      // 归因之后可能是重试的 sql_generated，也可能是 error；不在这里起“生成结论”
      break
    }
    case 'final': {
      // 意图不符时没有召回/生成步骤，直接把"理解问题"收尾
      finish(turn, 'plan')
      finish(turn, 'explain')
      turn.answer = evt.answer || ''
      turn.meta = { attempts: evt.attempts ?? null, elapsed: evt.elapsed_ms ?? null }
      break
    }
    case 'error': {
      error.value = evt.message || '服务端返回错误'
      break
    }
    default:
      break
  }
}

async function scrollToBottom() {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}

async function send() {
  const question = input.value.trim()
  if (running.value || !question) return

  error.value = ''
  running.value = true
  // 必须是响应式对象：push 之后仍用这个引用持续写入事件
  const turn = reactive({ question, steps: [], result: null, answer: '', meta: null })
  turns.value.push(turn)
  input.value = ''
  start(turn, 'plan', '理解问题')
  scrollToBottom()

  try {
    for await (const evt of askStream({ question, sessionId: sessionId.value })) {
      apply(turn, evt)
      scrollToBottom()
    }
  } catch (e) {
    if (e.status === 401) {
      await onLogout()
      return
    }
    error.value = e.message || String(e)
    const step = turn.steps[turn.steps.length - 1]
    if (step && step.status === 'running') {
      step.status = 'error'
      step.detail = error.value
    }
  } finally {
    running.value = false
    scrollToBottom()
    loadHistory()
  }
}

function ask(text) {
  if (running.value) return
  view.value = 'chat'
  input.value = text
  send()
}

function onClear() {
  if (running.value) return
  if (!window.confirm('确定清空当前对话？')) return
  turns.value = []
  error.value = ''
}
</script>

<template>
  <div v-if="booting" class="boot">正在恢复登录态…</div>

  <LoginPanel v-else-if="!user" @success="handleLogin" />

  <div v-else class="app">
    <header class="topbar">
      <div class="brand">
        <svg class="logo" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm2 4v2h10V8H7Zm0 4v2h6v-2H7Zm0 4v2h4v-2H7Z"
            fill="currentColor"
          />
        </svg>
        <div class="brand-text">
          <h1>DataPilot</h1>
          <p>自然语言问数 · 检索 → 生成 → 校验 → 执行 → 自愈</p>
        </div>
      </div>
      <div class="actions">
        <span v-if="MOCK" class="mode-badge">演示数据</span>
        <span class="user-chip">
          {{ user.username }}
          <span class="role-badge">{{ user.role }}</span>
        </span>
        <button class="ghost history-toggle" @click="showHistory = true">历史</button>
        <button class="ghost" :disabled="running || !turns.length" @click="onClear">清空</button>
        <button class="ghost" @click="onLogout">登出</button>
      </div>
    </header>

    <HistoryPanel
      :sessions="history"
      :active-id="activeSessionId"
      :loading="historyLoading"
      :error="historyError"
      @select="openSession"
      @delete="removeSession"
      @new-chat="newChat"
    />

    <div class="main-col">
      <template v-if="view === 'chat'">
        <main ref="scroller" class="thread">
          <section v-if="!turns.length" class="empty">
            <h2>用一句中文，问出你要的数</h2>
            <p>会先检索相关表结构，再生成 SQL，经安全校验后执行；出错自动重写，查不到会先归因再决定是否放宽。</p>
            <div class="chips">
              <button v-for="item in suggestions" :key="item" class="chip" @click="ask(item)">
                {{ item }}
              </button>
            </div>
          </section>

          <div v-for="(turn, index) in turns" :key="index" class="turn">
            <div class="row user">
              <p class="question">{{ turn.question }}</p>
            </div>
            <article class="panel">
              <p v-if="turn.historical" class="history-note">
                历史轮次，仅还原过程与回答，未保存结果明细
              </p>
              <ProcessTimeline :steps="turn.steps" />
              <ResultTable v-if="turn.result" :result="turn.result" />
              <p v-if="turn.answer" class="answer">{{ turn.answer }}</p>
              <footer v-if="turn.meta" class="panel-foot">
                <span v-if="turn.meta.attempts">共 {{ turn.meta.attempts }} 次尝试</span>
                <span v-if="turn.meta.elapsed">{{ turn.meta.elapsed }} ms</span>
              </footer>
            </article>
          </div>

          <p v-if="error" class="error-bar">{{ error }}</p>
        </main>

        <footer class="composer">
          <textarea
            v-model="input"
            rows="1"
            placeholder="例如：上个月下单超过 3 次但没有复购的用户有多少"
            @keydown.enter.exact.prevent="send"
          ></textarea>
          <button class="send" :disabled="running || !input.trim()" @click="send">
            {{ running ? '分析中' : '问一下' }}
          </button>
        </footer>
      </template>

      <TurnReplay
        v-else
        :turns="replayTurns"
        :loading="replayLoading"
        @continue="continueSession(activeSessionId)"
        @back="backToChat"
      />
    </div>

    <SchemaPanel
      :role="schema.role || user.role"
      :tables="schema.tables"
      :error="schemaError"
      @ask="ask"
    />

    <SessionList v-if="showHistory" @close="showHistory = false" @unauthorized="onLogout" />
  </div>
</template>
