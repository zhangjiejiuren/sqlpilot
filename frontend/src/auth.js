const TOKEN_KEY = 'sqlpilot_token'
const USER_KEY = 'sqlpilot_user'
const SESSION_KEY = 'sqlpilot_session_id'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function getCachedUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

export function setCachedUser(user) {
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  // 会话 id 跟着账号走：不清会被下个账号复用，历史归属会乱
  localStorage.removeItem(SESSION_KEY)
}
