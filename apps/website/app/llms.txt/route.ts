import { llmsIndex } from '@/lib/get-llm-text'
import { source } from '@/lib/source'

export const revalidate = false

export const GET = () =>
  new Response(llmsIndex(source.getPages()), {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  })
