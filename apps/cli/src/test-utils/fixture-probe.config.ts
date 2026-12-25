import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    include: ['src/test-utils/fixture-probe.ts'],
    setupFiles: ['./src/test-utils/setup.ts'],
    maxWorkers: 1,
  },
})
