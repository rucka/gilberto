import { RootProvider } from 'fumadocs-ui/provider'
import type { Metadata } from 'next'
import { JetBrains_Mono, Plus_Jakarta_Sans } from 'next/font/google'
import type { ReactNode } from 'react'
import { SITE_URL } from '@/lib/site'
import './global.css'

const sans = Plus_Jakarta_Sans({ subsets: ['latin'], variable: '--font-jakarta', display: 'swap' })
const mono = JetBrains_Mono({ subsets: ['latin'], variable: '--font-jetbrains', display: 'swap' })

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: 'gilberto', template: '%s | gilberto' },
  description: 'Personal AI-native second brain: a markdown vault operated by portable skills.',
  manifest: '/site.webmanifest',
  icons: {
    icon: [{ url: '/favicon.svg', type: 'image/svg+xml' }, { url: '/favicon.ico' }],
    apple: '/apple-touch-icon.png',
  },
  openGraph: { images: [{ url: '/social-preview.png', width: 1200, height: 630 }] },
  twitter: { card: 'summary_large_image', images: ['/social-preview.png'] },
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang='en' className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <body>
        <RootProvider
          theme={{ attribute: 'class', defaultTheme: 'system', enableSystem: true }}
          search={{ options: { type: 'static', api: '/search.json' } }}>
          {children}
        </RootProvider>
      </body>
    </html>
  )
}
