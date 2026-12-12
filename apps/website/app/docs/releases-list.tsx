import { RELEASES_URL, fetchReleases } from '@/lib/releases'

import type { Language } from '@/lib/locales'

const copy = {
  en: {
    empty: 'No releases yet. Follow',
    unavailable: 'Releases could not be loaded. See them on',
    version: 'Version',
    date: 'Date',
    prerelease: 'prerelease',
  },
  it: {
    empty: 'Nessuna versione pubblicata. Segui',
    unavailable: 'Impossibile caricare le versioni. Consultale su',
    version: 'Versione',
    date: 'Data',
    prerelease: 'prerelease',
  },
  es: {
    empty: 'Todavía no hay versiones publicadas. Sigue',
    unavailable: 'No se pudieron cargar las versiones. Consúltalas en',
    version: 'Versión',
    date: 'Fecha',
    prerelease: 'versión preliminar',
  },
  de: {
    empty: 'Es gibt noch keine Veröffentlichungen. Folge',
    unavailable: 'Die Veröffentlichungen konnten nicht geladen werden. Siehe',
    version: 'Version',
    date: 'Datum',
    prerelease: 'Vorabversion',
  },
  fr: {
    empty: 'Aucune version publiée pour le moment. Suivez',
    unavailable: 'Impossible de charger les versions. Consultez',
    version: 'Version',
    date: 'Date',
    prerelease: 'préversion',
  },
}

/** Server component fetching GitHub Releases at build time. */
export async function Releases({ language = 'en' }: { language?: Language } = {}) {
  const { releases, failed } = await fetchReleases()
  const labels = copy[language]
  if (failed || releases.length === 0)
    return (
      <p>
        {failed ? labels.unavailable : labels.empty} <a href={RELEASES_URL}>GitHub Releases</a>.
      </p>
    )

  return (
    <table>
      <thead>
        <tr>
          <th>{labels.version}</th>
          <th>{labels.date}</th>
        </tr>
      </thead>
      <tbody>
        {releases.map(r => (
          <tr key={r.version}>
            <td>
              <a href={r.url}>{r.version}</a>
              {r.prerelease ? ` (${labels.prerelease})` : ''}
            </td>
            <td>{r.date}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
