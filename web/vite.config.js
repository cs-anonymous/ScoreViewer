import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const target = process.env.SCOREVIEWER_DEV_BACKEND || 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [vue({ template: { compilerOptions: { isCustomElement: tag => tag === 'openai-chatkit' } } })],
  // Open tabs may still request the previous build's hashed lazy chunks.
  build: { emptyOutDir: false },
  server: {
    proxy: {
      '/api': target,
      '/vhv': target,
    },
  },
})
