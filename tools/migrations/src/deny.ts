import { globToRegExp } from './glob.js'

export const DENY_LIST: readonly string[] = ['credentials*.json', '*.pem', '*.key', '.env*']

export function isDenied(relPath: string, extra: string[] = []): boolean {
  const base = relPath.split('/').pop() ?? relPath
  return [...DENY_LIST, ...extra].some(g => {
    const re = globToRegExp(g, 'i')
    return re.test(base) || re.test(relPath)
  })
}
