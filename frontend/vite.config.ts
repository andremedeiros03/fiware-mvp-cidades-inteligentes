import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const localServer = {
  host: 'localhost', port: 5173, strictPort: true,
  proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, '') } },
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: localServer,
  preview: localServer,
})
