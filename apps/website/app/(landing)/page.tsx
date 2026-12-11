import { ThemeToggle } from '@gilberto/brand'
import type { Metadata } from 'next'
import { LanguageLinks } from '@/lib/language-links'
import { localeAlternates } from '@/lib/locale-metadata'
import { Architecture } from './architecture'
import { META } from './constants'
import { Cta } from './cta'
import { Hero } from './hero'
import { HowItWorks } from './how-it-works'
import { OpenSource } from './open-source'
import { Philosophy } from './philosophy'
import { UseCases } from './use-cases'
import { WhatWhy } from './what-why'

export const metadata: Metadata = {
  title: { absolute: `gilberto | ${META.title}` },
  description: META.description,
  alternates: localeAlternates('/', 'en'),
  openGraph: {
    title: META.title,
    description: META.description,
    images: [{ url: '/social-preview.png', width: 1200, height: 630 }],
  },
  twitter: { card: 'summary_large_image', images: ['/social-preview.png'] },
}

export default function Landing() {
  return (
    <main>
      <ThemeToggle />
      <LanguageLinks />
      <Hero />
      <WhatWhy />
      <Philosophy />
      <Architecture />
      <HowItWorks />
      <UseCases />
      <Cta />
      <OpenSource />
    </main>
  )
}
