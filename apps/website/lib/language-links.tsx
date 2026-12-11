'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { interfaceCopy, languageForPath, languageNames, languages, localizedPath } from './locales'

export function LanguageLinks() {
  const path = usePathname() ?? '/'
  const language = languageForPath(path)
  const base = language === 'en' ? path : path.slice(language.length + 1) || '/'

  return (
    <nav
      aria-label={language === 'en' ? 'Language' : interfaceCopy[language].chooseLanguage}
      className='flex flex-wrap justify-center gap-x-3 gap-y-1 px-2 py-2 text-sm text-fd-muted-foreground'>
      {languages.map(option => (
        <Link
          key={option}
          href={localizedPath(option, base)}
          hrefLang={option}
          lang={option}
          aria-current={option === language ? 'page' : undefined}
          className='underline-offset-4 hover:underline aria-current:font-semibold aria-current:text-fd-foreground'>
          {languageNames[option]}
        </Link>
      ))}
    </nav>
  )
}
