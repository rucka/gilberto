import { chmodSync, cpSync, existsSync, renameSync, rmSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

chmodSync(fileURLToPath(new URL('../dist/cli.js', import.meta.url)), 0o755)

const dest = fileURLToPath(new URL('../plugins', import.meta.url))
const tmp = `${dest}.${process.pid}.${Date.now()}.tmp`
const previous = `${tmp}.old.tmp`
try {
  cpSync(fileURLToPath(new URL('../../../plugins', import.meta.url)), tmp, {
    recursive: true,
    filter: src =>
      !src.endsWith('.DS_Store') &&
      !/\.eval\.ya?ml$/.test(src) &&
      !/(^|[\\/])(__pycache__|\.pytest_cache)([\\/]|$)|\.py[co]$/.test(src),
  })
  // Retire the old tree before deleting it. A concurrent build can then publish safely.
  try {
    renameSync(dest, previous)
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
  }
  try {
    renameSync(tmp, dest)
  } catch (error) {
    const windowsCollision =
      process.platform === 'win32' && error.code === 'EPERM' && existsSync(dest)
    if (!windowsCollision && !['EEXIST', 'ENOTEMPTY'].includes(error.code)) throw error
  }
} finally {
  rmSync(tmp, { recursive: true, force: true })
  rmSync(previous, { recursive: true, force: true })
}
