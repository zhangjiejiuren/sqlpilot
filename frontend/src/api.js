import { getToken } from './auth'

const BASE = '/api/v1'

// 没有后端时，用 ?mock=1 进入演示模式（仅开发环境生效，接好后端即可删除）
export const MOCK = import.meta.env.DEV && new URLSearchParams(location.search).has('mock')

async function readError(res) {
  try {
    const data = await res.json()
    return data.detail ? JSON.stringify(data.detail) : JSON.stringify(data)
  } catch {
    return res.statusText || `HTTP ${res.status}`
  }
}

function authHeaders(extra = {}) {
  const token = getToken()
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra
}

/** 登录，返回 { access_token, token_type, user } */
export async function login(username, password) {
  if (MOCK) {
    const { mockLogin } = await import('./mock')
    return mockLogin(username)
  }
  const res = await fetch(`${BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 注册，返回 UserOut */
export async function register(username, password) {
  if (MOCK) {
    const { mockLogin } = await import('./mock')
    return (await mockLogin(username)).user
  }
  const res = await fetch(`${BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 用当前 token 换取用户信息；token 无效时抛错 */
export async function fetchMe() {
  if (MOCK) {
    const { mockMe } = await import('./mock')
    return mockMe()
  }
  const res = await fetch(`${BASE}/auth/me`, { headers: authHeaders() })
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 通知服务端登出；无状态 JWT 下不会失败，忽略异常即可 */
export async function logoutRequest() {
  if (MOCK) return
  try {
    await fetch(`${BASE}/auth/logout`, { method: 'POST', headers: authHeaders() })
  } catch {
    // 忽略：前端清理 token 才是关键
  }
}

function unauthorized() {
  const err = new Error('登录已失效，请重新登录')
  err.status = 401
  return err
}

/** 当前用户的会话列表 */
export async function listSessions() {
  if (MOCK) return []
  const res = await fetch(`${BASE}/sessions`, { headers: authHeaders() })
  if (res.status === 401) throw unauthorized()
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 某个会话的轮次与执行记录 */
export async function fetchTurns(sessionId) {
  if (MOCK) return { session_id: sessionId, turns: [] }
  const res = await fetch(`${BASE}/sessions/${sessionId}/turns`, { headers: authHeaders() })
  if (res.status === 401) throw unauthorized()
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 删除会话及其轮次、执行记录 */
export async function deleteSession(sessionId) {
  if (MOCK) return { deleted: true, session_id: sessionId }
  const res = await fetch(`${BASE}/sessions/${sessionId}`, { method: 'DELETE', headers: authHeaders() })
  if (res.status === 401) throw unauthorized()
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

/** 当前角色可见的表结构 */
export async function fetchSchema() {
  if (MOCK) {
    const { mockSchema } = await import('./mock')
    return mockSchema()
  }
  const res = await fetch(`${BASE}/schema`, { headers: authHeaders() })
  if (res.status === 401) throw unauthorized()
  if (!res.ok) throw new Error(await readError(res))
  return res.json()
}

// 兼容早期命名：sql_rejected 等价于 sql_validated(passed=false)
function normalize(evt) {
  if (evt.event === 'sql_rejected') {
    return {
      event: 'sql_validated',
      attempt: evt.attempt,
      passed: false,
      reason: evt.reason || evt.detail,
    }
  }
  return evt
}

/**
 * 逐条读取问数过程事件。
 * 后端约定：POST /api/v1/chat/stream，返回 text/event-stream，
 * 每个 data 行是一个 JSON：{ event: "...", ...payload }
 */
export async function* askStream({ question, sessionId, signal }) {
  if (MOCK) {
    const { mockStream } = await import('./mock')
    yield* mockStream({ question })
    return
  }

  const res = await fetch(`${BASE}/chat/stream`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ question, session_id: sessionId }),
    signal,
  })

  if (res.status === 401) {
    const err = new Error('登录已失效，请重新登录')
    err.status = 401
    throw err
  }
  if (!res.ok || !res.body) throw new Error(await readError(res))

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() ?? ''
    for (const chunk of chunks) {
      const line = chunk.split('\n').find((item) => item.startsWith('data:'))
      if (!line) continue
      const payload = line.slice(5).trim()
      if (!payload || payload === '[DONE]') continue
      try {
        yield normalize(JSON.parse(payload))
      } catch {
        // 忽略心跳或非 JSON 行
      }
    }
  }
}
