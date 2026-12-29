import { defineConfig } from 'vite'

// 开发时：Vite 在 5273 端口提供网页（改代码自动刷新），游戏服务端在 7600 端口。
// /ws 和 /api 转发给游戏服务端，这样网页里统一用相对地址，开发和正式部署是同一套代码。
export default defineConfig({
  server: {
    port: 5273,
    host: true,
    proxy: {
      '/ws': { target: 'ws://127.0.0.1:7600', ws: true },
      '/api': { target: 'http://127.0.0.1:7600' },
    },
  },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1500,
  },
})
