import { RELEASES_URL, fetchReleases } from '@/lib/releases'

/** Server component: GitHub Releases at build time; empty state and fallback never fail the build. */
export async function Releases() {
  const { releases, failed } = await fetchReleases()
  if (failed)
    return (
      <p>
        Releases could not be loaded. See them on <a href={RELEASES_URL}>GitHub Releases</a>.
      </p>
    )
  if (releases.length === 0)
    return (
      <p>
        No releases yet. Follow <a href={RELEASES_URL}>GitHub Releases</a>.
      </p>
    )
  return (
    <table>
      <thead>
        <tr>
          <th>Version</th>
          <th>Date</th>
        </tr>
      </thead>
      <tbody>
        {releases.map(r => (
          <tr key={r.version}>
            <td>
              <a href={r.url}>{r.version}</a>
              {r.prerelease ? ' (prerelease)' : ''}
            </td>
            <td>{r.date}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
