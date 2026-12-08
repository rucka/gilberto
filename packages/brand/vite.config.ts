import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Gallery for manual review: `pnpm --filter @gilberto/brand dev`
export default defineConfig({
  plugins: [react()],
  root: 'dev',
  server: { port: 5173 },
})
