<script setup>
import { ref } from 'vue'
import { login, register } from '../api'
import { setToken } from '../auth'

const emit = defineEmits(['success'])

const mode = ref('login')
const username = ref('')
const password = ref('')
const confirm = ref('')
const loading = ref(false)
const error = ref('')

function switchMode(next) {
  mode.value = next
  error.value = ''
}

async function submit() {
  if (loading.value) return

  error.value = ''
  const name = username.value.trim()
  const pwd = password.value

  if (name.length < 3) {
    error.value = '用户名至少 3 位'
    return
  }
  if (pwd.length < 6) {
    error.value = '密码至少 6 位'
    return
  }
  if (mode.value === 'register' && pwd !== confirm.value) {
    error.value = '两次输入的密码不一致'
    return
  }

  loading.value = true
  try {
    if (mode.value === 'register') {
      await register(name, pwd)
    }
    const data = await login(name, pwd)
    setToken(data.access_token)
    emit('success', data.user)
  } catch (e) {
    error.value = e.message || '操作失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="auth-screen">
    <form class="auth-card" @submit.prevent="submit">
      <div class="auth-brand">
        <h1>DataPilot</h1>
        <p>自然语言问数 · 登录后开始提问</p>
      </div>

      <div class="auth-tabs">
        <button
          type="button"
          class="auth-tab"
          :class="{ active: mode === 'login' }"
          @click="switchMode('login')"
        >
          登录
        </button>
        <button
          type="button"
          class="auth-tab"
          :class="{ active: mode === 'register' }"
          @click="switchMode('register')"
        >
          注册
        </button>
      </div>

      <label class="auth-field">
        <span>用户名</span>
        <input v-model="username" autocomplete="username" placeholder="例如 analyst" />
      </label>

      <label class="auth-field">
        <span>密码</span>
        <input
          v-model="password"
          type="password"
          :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
          placeholder="至少 6 位"
        />
      </label>

      <label v-if="mode === 'register'" class="auth-field">
        <span>确认密码</span>
        <input v-model="confirm" type="password" autocomplete="new-password" placeholder="再输一次" />
      </label>

      <p v-if="error" class="auth-error">{{ error }}</p>

      <button class="auth-submit" type="submit" :disabled="loading">
        {{ loading ? '处理中…' : mode === 'login' ? '登录' : '注册并登录' }}
      </button>

      <p class="auth-hint">
        <template v-if="mode === 'login'">演示账号：analyst / analyst123</template>
        <template v-else>注册后默认角色为 guest</template>
      </p>
    </form>
  </div>
</template>
