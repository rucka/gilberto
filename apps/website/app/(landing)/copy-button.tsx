'use client'

import { useState } from 'react'

export function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // no clipboard permission: the command stays selectable
    }
  }

  return (
    <button
      type='button'
      onClick={copy}
      aria-label='Copy install command'
      className='rounded-lg border border-gilberto-border px-3 py-1 text-sm font-medium hover:bg-gilberto-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gilberto-primary'>
      {copied ? 'Copied' : 'Copy'}
    </button>
  )
}
