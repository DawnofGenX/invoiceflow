import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  // The backend routes are declared with a trailing slash; letting Next rewrite the URL
  // (308) makes FastAPI answer with a 307 back to its own origin, which drops the
  // same-site session cookie. Pass API paths through untouched.
  skipTrailingSlashRedirect: true,
  // In development the browser talks to this Next server only: /api/* is proxied to
  // the backend so the session cookie is same-site (SSE and export links cannot send a
  // bearer header). In production nginx does this and API_PROXY_TARGET is unset.
  async rewrites() {
    const target = process.env.API_PROXY_TARGET;
    if (!target) return [];
    return [{ source: "/api/:path*", destination: `${target}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
