import { createMDX } from 'fumadocs-mdx/next'

const withMDX = createMDX()

/** @type {import('next').NextConfig} */
const nextConfig = {
  transpilePackages: ['@gilberto/brand'],
  output: 'export',
  images: { unoptimized: true },
}

export default withMDX(nextConfig)
