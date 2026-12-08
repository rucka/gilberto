import { createMDX } from 'fumadocs-mdx/next'
import { redirects } from './redirects.mjs'

const withMDX = createMDX()

/** @type {import('next').NextConfig} */
const nextConfig = {
  redirects: async () => redirects,
}

export default withMDX(nextConfig)
