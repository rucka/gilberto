import * as nodeFs from 'node:fs'
import { dirname } from 'node:path'

export interface Fs {
  readdir(dir: string): { name: string; isDir: boolean; isSymlink: boolean }[]
  realpath(p: string): string
  isDir(p: string): boolean
  exists(p: string): boolean
  read(p: string): string
  readBytes(p: string): Buffer
  mtime(p: string): Date
  write(p: string, content: string | Buffer): void
}

export const nodeFsImpl: Fs = {
  readdir: d =>
    nodeFs.readdirSync(d, { withFileTypes: true }).map(e => ({
      name: e.name,
      isDir: e.isDirectory(),
      isSymlink: e.isSymbolicLink(),
    })),
  realpath: p => nodeFs.realpathSync(p),
  isDir: p => nodeFs.existsSync(p) && nodeFs.statSync(p).isDirectory(),
  exists: p => nodeFs.existsSync(p),
  read: p => nodeFs.readFileSync(p, 'utf8'),
  readBytes: p => nodeFs.readFileSync(p),
  mtime: p => nodeFs.statSync(p).mtime,
  write: (p, c) => {
    nodeFs.mkdirSync(dirname(p), { recursive: true })
    nodeFs.writeFileSync(p, c)
  },
}
