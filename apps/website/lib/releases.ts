export const RELEASES_URL = 'https://github.com/rucka/gilberto/releases'
const API = 'https://api.github.com/repos/rucka/gilberto/releases?per_page=30'

export interface Release {
  version: string
  date: string
  url: string
  prerelease: boolean
}

export interface ReleasesResult {
  releases: Release[]
  /** true when the fetch failed (offline, rate limit, bad payload): page falls back to the GitHub link */
  failed: boolean
}

interface Options {
  fetch?: typeof fetch
  token?: string
  timeoutMs?: number
}

interface GhRelease {
  tag_name: string
  html_url: string
  published_at: string | null
  prerelease: boolean
  draft: boolean
}

const isRelease = (r: unknown): r is GhRelease =>
  typeof r === 'object' &&
  r !== null &&
  typeof (r as GhRelease).tag_name === 'string' &&
  typeof (r as GhRelease).html_url === 'string'

/** Build-time GitHub Releases list; never throws, never carries release notes (linked, not copied). */
export const fetchReleases = async ({
  fetch: f = fetch,
  token = process.env['GITHUB_TOKEN'],
  timeoutMs = 5000,
}: Options = {}): Promise<ReleasesResult> => {
  try {
    const res = await f(API, {
      headers: {
        Accept: 'application/vnd.github+json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal: AbortSignal.timeout(timeoutMs),
    })
    if (!res.ok) return { releases: [], failed: true }
    const data: unknown = await res.json()
    if (!Array.isArray(data)) return { releases: [], failed: true }
    return {
      failed: false,
      releases: data
        .filter(isRelease)
        .filter(r => !r.draft)
        .map(r => ({
          version: r.tag_name,
          date: (r.published_at ?? '').slice(0, 10),
          url: r.html_url,
          prerelease: r.prerelease === true,
        })),
    }
  } catch {
    return { releases: [], failed: true }
  }
}
