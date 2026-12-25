import react from '@vitejs/plugin-react'
import mdx from 'fumadocs-mdx/vite'
import { resolve } from 'node:path'
import { configDefaults, defineConfig } from 'vitest/config'
import * as config from './source.config'

export default defineConfig({
  plugins: [mdx(config), react()],
  resolve: { alias: { '@': resolve(__dirname) } },
  test: {
    setupFiles: ['./lib/test-utils/setup.ts'],
    exclude: [...configDefaults.exclude, '**/*.ct.test.tsx', '**/*.e2e.test.ts'],
  },
})
