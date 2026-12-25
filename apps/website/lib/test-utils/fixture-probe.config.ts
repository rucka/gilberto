import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    include: ['lib/test-utils/fixture-probe.ts'],
    setupFiles: ['./lib/test-utils/setup.ts'],
    maxWorkers: 1,
  },
})
