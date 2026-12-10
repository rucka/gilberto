import { createFromSource } from 'fumadocs-core/search/server'
import { source } from '@/lib/source'

export const dynamic = 'force-static'

// Build-time Orama index, fetched and queried client-side (static export: no search API).
export const { staticGET: GET } = createFromSource(source)
