import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // Evidence retrieval + structured extraction can exceed Next's default
    // 30s rewrite proxy timeout. Keep a finite ceiling instead of resetting
    // the socket while the backend is still working.
    // Matches the browser's own 150 s limit per step (lib/brain.ts): a dig can take over two minutes.
    proxyTimeout: 150_000,
  },
  async rewrites() {
    const backendTarget = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
    return [
      {
        source: "/api/backend/:path*",
        destination: `${backendTarget}/:path*`,
      },
    ];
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
