import type { NextConfig } from "next";

// The browser only talks to Next.js. Next.js passes /api calls on to the Python backend.
const config: NextConfig = {
  devIndicators: false,
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.BACKEND_URL ?? "http://127.0.0.1:8000"}/api/:path*` }];
  },
};
export default config;
