/** @type {import('next').NextConfig} */

// The browser never calls *.supabase.co directly: sign-in goes through /sb/* on our own domain and is forwarded here.
// Some Indian ISPs (Jio, Airtel, ACT) have blocked supabase.co since Feb 2026; the browser then reports a CORS error
// and "Failed to fetch" on sign-in. Our own domain isn't blocked. See src/lib/supabase.ts.
const SUPABASE_URL = (process.env.NEXT_PUBLIC_SUPABASE_URL || '').replace(/\/+$/, '')

const nextConfig = {
  // A second dev server or a test build in the same folder can use its own output folder (e.g. NEXT_DIST_DIR=.next-preview)
  // instead of overwriting the one `next dev` is already using.
  distDir: process.env.NEXT_DIST_DIR || '.next',
  async rewrites() {
    return SUPABASE_URL ? [{ source: '/sb/:path*', destination: `${SUPABASE_URL}/:path*` }] : []
  },
  // Old routes from the previous version of the app.
  async redirects() {
    return [
      { source: '/dashboard/tasks', destination: '/dashboard/planner', permanent: true },
      { source: '/dashboard/progress', destination: '/dashboard/planner?tab=progress', permanent: true },
      { source: '/dashboard/chat', destination: '/dashboard/coach', permanent: true },
      { source: '/admin/:path*', destination: '/dashboard', permanent: true },
    ]
  },
}

module.exports = nextConfig
