import mdx from 'fumadocs-mdx/vite'
import { resolve } from 'node:path'
import { defineConfig } from 'vitest/config'
import * as config from './source.config'

export default defineConfig({
  plugins: [mdx(config)],
  resolve: { alias: { '@': resolve(__dirname) } },
})
