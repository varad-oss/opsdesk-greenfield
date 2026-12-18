import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  envDir: '..', // the repository's single .env file
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 5173, strictPort: true },
  preview: { port: 5173, strictPort: true },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/mocks/setup-tests.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    passWithNoTests: true,
    env: { VITE_API_BASE_URL: 'http://localhost:8000' },
  },
})
