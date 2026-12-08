import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    // 与 LangChainlearn 的 5173 错开，两个项目可以同时起
    port: 5174,
    proxy: {
      // 开发时把 /api 转发给 FastAPI，避免跨域
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  build: {
    // 构建产物直接输出到 FastAPI 的静态目录
    outDir: fileURLToPath(new URL('../src/app/static', import.meta.url)),
    emptyOutDir: true,
  },
})
