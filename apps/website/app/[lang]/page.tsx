import { Button, Logo, ThemeToggle } from '@gilberto/brand'
import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { COMMAND, GITHUB_URL } from '@/app/(landing)/constants'
import { landingCopy } from '@/lib/landing-copy'
import { LanguageLinks } from '@/lib/language-links'
import { localeAlternates } from '@/lib/locale-metadata'
import {
  isLocalizedLanguage,
  localizedLanguages,
  localizedPath,
  type LocalizedLanguage,
} from '@/lib/locales'

interface PageProps {
  params: Promise<{ lang: string }>
}

export function generateStaticParams() {
  return localizedLanguages.map(lang => ({ lang }))
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { lang } = await params
  if (!isLocalizedLanguage(lang)) notFound()
  const { title, description } = landingCopy[lang]
  return {
    title,
    description,
    alternates: localeAlternates('/', lang),
    openGraph: { title, description, images: ['/social-preview.png'] },
  }
}

export default async function Landing({ params }: PageProps) {
  const { lang } = await params
  if (!isLocalizedLanguage(lang)) notFound()
  const copy = landingCopy[lang]
  return (
    <main lang={lang}>
      <ThemeToggle />
      <LanguageLinks />
      <section className='mx-auto flex max-w-5xl flex-col items-center gap-6 px-6 py-16 text-center md:py-24'>
        <Logo variant='full' size={64} />
        <h1 className='text-4xl font-bold md:text-6xl'>{copy.title}</h1>
        <p className='max-w-2xl text-lg text-gilberto-muted'>{copy.description}</p>
        <code className='max-w-full select-all break-all rounded-lg border border-gilberto-border px-4 py-3 font-mono'>
          {COMMAND}
        </code>
        <div className='flex flex-wrap justify-center gap-3'>
          <Button as='a' href={localizedPath(lang, '/docs/getting-started')}>
            {copy.start}
          </Button>
          <Button as='a' variant='outline' href={localizedPath(lang, '/docs')}>
            {copy.docs}
          </Button>
        </div>
      </section>
      <section className='mx-auto grid max-w-5xl gap-x-8 gap-y-10 px-6 py-12 md:grid-cols-2'>
        {copy.sections.map(([title, body]) => (
          <section key={title}>
            <h2 className='text-2xl font-bold'>{title}</h2>
            <p className='mt-3 text-gilberto-muted'>{body}</p>
          </section>
        ))}
      </section>
      <LandingLinks lang={lang} />
    </main>
  )
}

function LandingLinks({ lang }: { lang: LocalizedLanguage }) {
  const copy = landingCopy[lang]
  return (
    <footer className='mx-auto flex max-w-5xl flex-wrap justify-center gap-3 px-6 py-12'>
      <Button as='a' href={localizedPath(lang, '/docs/getting-started/install')}>
        {copy.install}
      </Button>
      <Button
        as='a'
        variant='outline'
        href={localizedPath(lang, '/docs/getting-started/quickstart')}>
        {copy.quickstart}
      </Button>
      <Button as='a' variant='outline' href={GITHUB_URL}>
        GitHub
      </Button>
      <Button as='a' variant='outline' href={localizedPath(lang, '/docs/contributing')}>
        {copy.contribute}
      </Button>
    </footer>
  )
}
