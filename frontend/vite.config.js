import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const port = Number(env.FRONTEND_DEV_PORT || env.VITE_DEV_SERVER_PORT || 5173)
  const proxyTarget =
    env.VITE_API_PROXY_TARGET || env.VITE_API_BASE_URL || 'http://localhost:9000'

  return {
    plugins: [react()],
    build: {
      target: 'es2018'
    },
    server: {
      port,
      proxy: {
        '/chat': {
          target: proxyTarget,
          changeOrigin: true
        }
      }
    }
  }
})
