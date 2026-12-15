'use client'

import { usePathname, useRouter } from 'next/navigation'
import { LanguageSelect, type LanguageOption } from './pair-language-select'
import {
  interfaceCopy,
  languageForPath,
  languageNames,
  localizedPath,
  type Language,
} from './locales'

const options: readonly LanguageOption<Language>[] = (['en', 'it', 'es', 'fr', 'de'] as const).map(
  code => ({ code, flag: code, label: languageNames[code] }),
)

export function LanguageSelector() {
  const router = useRouter()
  const path = usePathname() ?? '/'
  const language = languageForPath(path)
  const base = language === 'en' ? path : path.slice(language.length + 1) || '/'

  return (
    <LanguageSelect
      options={options}
      value={language}
      label={language === 'en' ? 'Language' : interfaceCopy[language].chooseLanguage}
      align='right'
      onChange={code =>
        router.push(localizedPath(code, base) + window.location.search + window.location.hash)
      }
    />
  )
}
