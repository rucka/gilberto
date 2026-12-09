import { createMDX } from 'fumadocs-mdx/next'
import { redirects } from './redirects.mjs'

const withMDX = createMDX()

/** @type {import('next').NextConfig} */
const nextConfig = {
  transpilePackages: ['@gilberto/brand'],
  redirects: async () => redirects,
}

export default withMDX(nextConfig)
